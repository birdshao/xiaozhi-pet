#!/usr/bin/env python3
"""Static Xtensa ELF/object stack-frame budget auditor for FreeRTOS pet tasks.

Prevents regressions where large structs (e.g. EnglishDeckSummary, CareContext,
SongCatalog, or PCM chunk buffers) silently inflate a stack frame past the
FreeRTOS task stack limit and cause stack-canary / InstrFetchProhibited panics.

Usage:
  python tools/audit_stack_frames.py
  python tools/audit_stack_frames.py --build-dir ~/esp/xiaozhi-pet-build-cache/xiaozhi-esp32/build
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


DEFAULT_OBJDUMP = Path.home() / ".espressif/tools/xtensa-esp-elf/esp-15.2.0_20251204/xtensa-esp-elf/bin/xtensa-esp32s3-elf-objdump.exe"
DEFAULT_BUILD_DIR = Path.home() / "esp/xiaozhi-pet-build-cache/xiaozhi-esp32/build"

# Functions that execute on pet_input / pet_rsnd / english_cards MUST stay strictly below 1024 B.
STRICT_OBJ_LIMITS = {
    "english_cards.cc.obj": 1024,
    "scene_model.cc.obj": 1024,
    "game_course_loader.cc.obj": 1024,
    "custom_lcd_display.cc.obj": 1024,
}

# Optional objects audited when present in kid_dir (server_sync runs on the 10 KiB kid_srv task).
OPTIONAL_OBJ_LIMITS = {
    "server_sync.cc.obj": 1536,
    "care_scene.cc.obj": 1024,
    "care_session.cc.obj": 1024,
}

# Specific board functions invoked on pet_input or pet_rsnd.
STRICT_BOARD_FUNCTIONS = (
    "StartCare",
    "LullabyOnCard",
    "RhythmSoundAudioLoop",
    "StartEnglishCards",
    "ApplyEnglishCardsOutput",
    "InputTaskLoop",
    "HandleGameInput",
    "HandleMenuOutput",
)
STRICT_BOARD_LIMIT = 1024


def find_objdump(explicit: Path | None = None) -> Path | None:
    """Locate xtensa-esp32s3-elf-objdump across Linux/macOS CI and Windows dev hosts."""
    if explicit is not None:
        return explicit if explicit.is_file() else None

    for name in ("xtensa-esp32s3-elf-objdump", "xtensa-esp32s3-elf-objdump.exe"):
        found = shutil.which(name)
        if found:
            return Path(found)

    tools_env = os.environ.get("IDF_TOOLS_PATH", "").strip()
    tools_root = Path(tools_env) if tools_env else (Path.home() / ".espressif")
    candidates = sorted(
        (
            p
            for p in tools_root.glob("tools/xtensa-esp-elf/*/xtensa-esp-elf/bin/xtensa-esp32s3-elf-objdump*")
            if p.is_file()
        ),
        reverse=True,
    )
    if candidates:
        return candidates[0]

    if DEFAULT_OBJDUMP.is_file():
        return DEFAULT_OBJDUMP
    return None


def parse_disassembly(text: str) -> list[tuple[int, str]]:
    """Parse objdump -d -C text and return (stack_bytes, symbol_header) sorted descending."""
    frames: list[tuple[int, str]] = []
    cur = ""
    lines: list[str] = []

    def flush() -> None:
        if not cur:
            return
        for i, line in enumerate(lines[:20]):
            m = re.search(r"entry\s+(?:a1|sp),\s*(0x[0-9a-fA-F]+|\d+)", line)
            if m:
                ent = int(m.group(1), 0)
                extra = 0
                for j in range(i + 1, min(i + 16, len(lines))):
                    if re.search(r"\b(?:sub|add)\s+(?:a1|sp),\s*(?:a1|sp),\s*a\d+", lines[j]):
                        extra += 10000
                frames.append((ent + extra, cur))
                break

    for line in text.splitlines():
        if line.rstrip().endswith(">:"):
            flush()
            cur = line.rstrip()
            lines = []
        else:
            lines.append(line)
    flush()
    frames.sort(reverse=True)
    return frames


def scan_object(objdump: Path, obj_path: Path) -> list[tuple[int, str]]:
    out = subprocess.check_output([str(objdump), "-d", "-C", str(obj_path)], text=True, errors="ignore")
    return parse_disassembly(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--objdump", type=Path, default=None)
    parser.add_argument("--build-dir", type=Path, default=DEFAULT_BUILD_DIR)
    args = parser.parse_args()

    objdump = find_objdump(args.objdump)
    if objdump is None:
        hint = str(args.objdump) if args.objdump is not None else "PATH / IDF_TOOLS_PATH / ~/.espressif"
        print(f"objdump not found: {hint}", file=sys.stderr)
        return 2

    failures: list[str] = []
    kid_dir = args.build_dir / "esp-idf/kid_app/CMakeFiles/__idf_kid_app.dir/src"
    board_dir = args.build_dir / "esp-idf/main/CMakeFiles/__idf_main.dir/boards/waveshare/esp32-s3-epaper-3.97"

    for obj_name, limit in STRICT_OBJ_LIMITS.items():
        obj_path = (board_dir / obj_name) if "custom_lcd" in obj_name else (kid_dir / obj_name)
        if not obj_path.is_file():
            failures.append(f"missing object: {obj_path}")
            continue
        frames = scan_object(objdump, obj_path)
        top = frames[0] if frames else (0, "<none>")
        print(f"[{obj_name:28s}] max_frame={top[0]:5d} B (limit={limit} B)  {top[1][:80]}")
        for sz, fn in frames:
            if sz >= limit:
                failures.append(f"{obj_name}: {sz} B >= {limit} B in {fn}")

    for obj_name, limit in OPTIONAL_OBJ_LIMITS.items():
        obj_path = kid_dir / obj_name
        if not obj_path.is_file():
            continue
        frames = scan_object(objdump, obj_path)
        top = frames[0] if frames else (0, "<none>")
        print(f"[{obj_name:28s}] max_frame={top[0]:5d} B (limit={limit} B)  {top[1][:80]}")
        for sz, fn in frames:
            if sz >= limit:
                failures.append(f"{obj_name}: {sz} B >= {limit} B in {fn}")

    board_obj = board_dir / "waveshare-s3-epaper-3.97.cc.obj"
    if board_obj.is_file():
        frames = scan_object(objdump, board_obj)
        for sz, fn in frames:
            if any(name in fn for name in STRICT_BOARD_FUNCTIONS):
                status = "FAIL" if sz >= STRICT_BOARD_LIMIT else "OK"
                print(f"[board {status:4s}] frame={sz:5d} B (limit={STRICT_BOARD_LIMIT} B)  {fn[:85]}")
                if sz >= STRICT_BOARD_LIMIT:
                    failures.append(f"waveshare-s3-epaper-3.97.cc.obj: {sz} B >= {STRICT_BOARD_LIMIT} B in {fn}")

    if failures:
        print("\nSTACK FRAME BUDGET AUDIT FAILED:", file=sys.stderr)
        for f in failures:
            print("  -", f, file=sys.stderr)
        return 1
    print("\nSTACK FRAME BUDGET AUDIT PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
