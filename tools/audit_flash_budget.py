#!/usr/bin/env python3
"""Audit ESP32-S3 ota_1 Flash headroom and kid_app internal DIRAM .bss budget.

Parses the GNU ld map file (`xiaozhi.map`) and optional app binary (`xiaozhi.bin`)
so regressions like static .bss leaks in internal DIRAM or runaway rodata growth
are caught early during local builds and CI.

Usage:
  python -m tools.audit_flash_budget --map <path/to/xiaozhi.map> [--bin <path/to/xiaozhi.bin>]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

OTA1_LIMIT_BYTES = 0x3EF000  # 0x3F0000 partition minus 4 KiB 0x7FF000 selftest sector
DEFAULT_MIN_FREE_FLASH = 262144  # 256 KiB safety floor
DEFAULT_MAX_KID_BSS = 8192  # 8 KiB max internal DIRAM .bss for libkid_app.a

_SEC_RE = re.compile(
    r"^\s*(\.[a-zA-Z0-9_.$+-]+)\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)\s+(.+?)\s*$",
    re.MULTILINE,
)


@dataclass(frozen=True)
class SymbolEntry:
    section: str
    size: int
    source: str


def parse_map_budget(map_text: str) -> dict:
    kid_bss_entries: list[SymbolEntry] = []
    rodata_entries: list[SymbolEntry] = []
    kid_bss_total = 0
    kid_rodata_total = 0
    kid_text_total = 0

    for m in _SEC_RE.finditer(map_text):
        sec, _addr, sz_hex, src = m.group(1), m.group(2), m.group(3), m.group(4)
        sz = int(sz_hex, 16)
        if sz == 0:
            continue
        is_kid = "libkid_app.a" in src or "kid_app" in src
        if sec.startswith(".bss"):
            if is_kid:
                kid_bss_total += sz
                kid_bss_entries.append(SymbolEntry(sec, sz, src))
        elif sec.startswith(".rodata"):
            rodata_entries.append(SymbolEntry(sec, sz, src))
            if is_kid:
                kid_rodata_total += sz
        elif sec.startswith(".literal") or sec.startswith(".text"):
            if is_kid:
                kid_text_total += sz

    kid_bss_entries.sort(key=lambda e: e.size, reverse=True)
    rodata_entries.sort(key=lambda e: e.size, reverse=True)
    return {
        "kid_bss_total": kid_bss_total,
        "kid_rodata_total": kid_rodata_total,
        "kid_text_total": kid_text_total,
        "top_kid_bss": [
            {"size": e.size, "section": e.section, "source": e.source}
            for e in kid_bss_entries[:10]
        ],
        "top_rodata": [
            {"size": e.size, "section": e.section, "source": e.source}
            for e in rodata_entries[:15]
        ],
    }


def evaluate_budget(
    summary: dict,
    *,
    bin_size: int | None = None,
    max_kid_bss: int = DEFAULT_MAX_KID_BSS,
    min_free_flash: int = DEFAULT_MIN_FREE_FLASH,
) -> list[str]:
    failures: list[str] = []
    if summary["kid_bss_total"] > max_kid_bss:
        failures.append(
            f"libkid_app internal DIRAM .bss {summary['kid_bss_total']} B exceeds limit {max_kid_bss} B"
        )
    if bin_size is not None:
        free_bytes = OTA1_LIMIT_BYTES - bin_size
        if free_bytes < min_free_flash:
            failures.append(
                f"ota_1 free flash {free_bytes} B (bin={bin_size} B) is below minimum {min_free_flash} B"
            )
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, required=True, help="Path to xiaozhi.map")
    parser.add_argument("--bin", type=Path, default=None, help="Optional path to xiaozhi-pet-esp32s3-app.bin")
    parser.add_argument("--max-kid-bss", type=int, default=DEFAULT_MAX_KID_BSS)
    parser.add_argument("--min-free-flash", type=int, default=DEFAULT_MIN_FREE_FLASH)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    summary = parse_map_budget(args.map.read_text(encoding="utf-8", errors="ignore"))
    bin_size = args.bin.stat().st_size if args.bin and args.bin.is_file() else None
    failures = evaluate_budget(
        summary,
        bin_size=bin_size,
        max_kid_bss=args.max_kid_bss,
        min_free_flash=args.min_free_flash,
    )
    out = {
        "ok": len(failures) == 0,
        "bin_size": bin_size,
        "ota1_limit": OTA1_LIMIT_BYTES,
        "free_flash": (OTA1_LIMIT_BYTES - bin_size) if bin_size is not None else None,
        "kid_bss_total": summary["kid_bss_total"],
        "kid_rodata_total": summary["kid_rodata_total"],
        "kid_text_total": summary["kid_text_total"],
        "top_kid_bss": summary["top_kid_bss"][:5],
        "failures": failures,
    }
    if args.as_json:
        print(json.dumps(out, indent=2))
    else:
        print(
            f"Flash/BSS Audit: {'PASS' if out['ok'] else 'FAIL'} | "
            f"bin={bin_size} free={out['free_flash']} | "
            f"kid_bss={out['kid_bss_total']}B kid_rodata={out['kid_rodata_total']}B "
            f"kid_text={out['kid_text_total']}B"
        )
        for item in out["top_kid_bss"]:
            print(f"  kid_bss: {item['size']:6d} B  {item['section']} <- {item['source']}")
        for f in failures:
            print(f"  FAIL: {f}")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
