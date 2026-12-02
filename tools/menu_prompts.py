#!/usr/bin/env python3
"""V10+ spoken menu, card, bookshelf, song, home-wish & celebration prompts (KPS1 800..949).

Single source of truth is `kMenuPromptTable[]` in
`firmware/components/kid_app/src/action_guide.cc` and its constants in
`firmware/components/kid_app/include/kid_app/action_guide.h`.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
GUIDE_H = ROOT / "firmware/components/kid_app/include/kid_app/action_guide.h"
GUIDE_CC = ROOT / "firmware/components/kid_app/src/action_guide.cc"

KPS_FIRST = 800
KPS_LAST = 949
MAX_SECONDS = 6

_CONST_RE = re.compile(r"constexpr\s+uint16_t\s+(kMenuClip\w+)\s*=\s*(\d+)\s*;")
_TABLE_RE = re.compile(
    r"constexpr\s+MenuPromptPhrase\s+kMenuPromptTable\[\]\s*=\s*\{(.*?)\};",
    re.DOTALL,
)
_ROW_RE = re.compile(r'\{\s*(kMenuClip\w+|\d+)\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\}')


@dataclass(frozen=True)
class MenuPromptLine:
    id: int
    slug: str
    text: str


def _constants(header: Path = GUIDE_H) -> dict[str, int]:
    return {m.group(1): int(m.group(2)) for m in _CONST_RE.finditer(header.read_text(encoding="utf-8"))}


def table(source: Path = GUIDE_CC, header: Path = GUIDE_H) -> list[MenuPromptLine]:
    """Parse kMenuPromptTable[] from action_guide.cc."""
    consts = _constants(header)
    src = source.read_text(encoding="utf-8")
    match = _TABLE_RE.search(src)
    if not match:
        raise ValueError(f"kMenuPromptTable not found in {source}")
    rows: list[MenuPromptLine] = []
    seen_ids: set[int] = set()
    seen_slugs: set[str] = set()
    for m in _ROW_RE.finditer(match.group(1)):
        raw_id, slug, text = m.groups()
        cid = int(raw_id) if raw_id.isdigit() else consts[raw_id]
        if not (KPS_FIRST <= cid <= KPS_LAST):
            raise ValueError(f"menu prompt id {cid} outside {KPS_FIRST}..{KPS_LAST}")
        if cid in seen_ids or slug in seen_slugs:
            raise ValueError(f"duplicate menu prompt id={cid} slug={slug}")
        seen_ids.add(cid)
        seen_slugs.add(slug)
        rows.append(MenuPromptLine(cid, slug, text))
    if not rows:
        raise ValueError(f"no menu prompts parsed from {source}")
    return sorted(rows, key=lambda r: r.id)


def checklist() -> str:
    lines = ["| ID | 文件名 | Slug | 儿童语音文案 |", "|---|---|---|---|"]
    for row in table():
        lines.append(f"| {row.id} | {row.id}.wav | {row.slug} | {row.text} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("checklist")
    m = sub.add_parser("manifest")
    m.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.cmd == "checklist":
        print(checklist())
    else:
        payload = {
            "kps_id_range": [KPS_FIRST, KPS_LAST],
            "count": len(table()),
            "lines": [{"id": r.id, "file": f"{r.id}.wav", "slug": r.slug, "text": r.text} for r in table()],
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(text, encoding="utf-8")
        else:
            print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
