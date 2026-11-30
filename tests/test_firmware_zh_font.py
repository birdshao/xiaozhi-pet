"""Unit tests for the embedded firmware 1-bit Chinese parent-hint font subset."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tools.gen_firmware_zh_font import (
    CELL_SIZE,
    DEFAULT_OUTPUT,
    DEFAULT_SRC_DIR,
    extract_cpp_non_ascii_strings,
    format_cpp_escape_utf8,
    generate_header,
     strip_cpp_comments,
)

_GLYPH_LINE_RE = re.compile(
    r"\{\s*0x([0-9A-Fa-f]+)u\s*,\s*(\d+)u\s*,\s*\{([^}]+)\}\s*\}"
)


def _parse_committed_glyph_table(inc_path: Path) -> list[tuple[int, int, list[int]]]:
    text = inc_path.read_text(encoding="utf-8")
    glyphs: list[tuple[int, int, list[int]]] = []
    for match in _GLYPH_LINE_RE.finditer(text):
        cp = int(match.group(1), 16)
        adv = int(match.group(2))
        rows = [int(tok.strip().rstrip("u"), 16) for tok in match.group(3).split(",")]
        glyphs.append((cp, adv, rows))
    return glyphs


def _measure_zh_width(text: str, glyph_map: dict[int, tuple[int, list[int]]], tracking: int = 1) -> int:
    width = 0
    first = True
    for ch in text:
        if ch == " ":
            width += 4
            first = True
            continue
        adv, _ = glyph_map[ord(ch)]
        if not first:
            width += tracking
        first = False
        width += adv
    return width


def _simulate_draw_zh(text: str, glyph_map: dict[int, tuple[int, list[int]]], tracking: int = 1) -> tuple[int, int]:
    """Return (advance_span_px, total_ink_pixels) matching DrawZhText."""
    cur_x = 0
    first = True
    ink_pixels = 0
    for ch in text:
        if ch == " ":
            cur_x += 4
            first = True
            continue
        adv, rows = glyph_map[ord(ch)]
        if not first:
            cur_x += tracking
        first = False
        for dy in range(CELL_SIZE):
            row = rows[dy]
            if not row:
                continue
            for dx in range(adv):
                if row & (0x8000 >> dx):
                    ink_pixels += 1
        cur_x += adv
    return cur_x, ink_pixels


def test_parent_zh_font_header_exists_and_sorted() -> None:
    assert DEFAULT_OUTPUT.is_file(), f"Missing {DEFAULT_OUTPUT}"
    glyphs = _parse_committed_glyph_table(DEFAULT_OUTPUT)
    assert 200 <= len(glyphs) <= 500, f"Unexpected glyph count: {len(glyphs)}"

    codepoints = [cp for cp, _, _ in glyphs]
    assert codepoints == sorted(codepoints), "kParentZhGlyphs must be sorted for binary search"
    assert len(codepoints) == len(set(codepoints)), "Duplicate codepoints in kParentZhGlyphs"

    # ROM budget check (~8-15 KB constexpr table, zero heap)
    rom_bytes = len(glyphs) * 32
    assert rom_bytes <= 16384, f"Font table exceeds 16 KB ROM budget: {rom_bytes} B"


def test_every_glyph_has_non_empty_valid_14x14_bitmap() -> None:
    glyphs = _parse_committed_glyph_table(DEFAULT_OUTPUT)
    for cp, adv, rows in glyphs:
        ch = chr(cp)
        assert len(rows) == CELL_SIZE, f"U+{cp:04X} ({ch}) has {len(rows)} rows, expected {CELL_SIZE}"
        assert 4 <= adv <= CELL_SIZE, f"U+{cp:04X} ({ch}) has invalid advance={adv}"
        ink_bits = sum(bin(r).count("1") for r in rows)
        assert ink_bits >= 4, f"U+{cp:04X} ({ch}) bitmap is empty or nearly empty ({ink_bits} px)"
        # Ensure no stray bits fall outside [0..adv-1] from MSB
        trailing_mask = (1 << (16 - adv)) - 1
        for dy, r in enumerate(rows):
            assert (r & trailing_mask) == 0, (
                f"U+{cp:04X} ({ch}) row {dy} has ink bits past advance={adv}: 0x{r:04X}"
            )


def test_100_percent_firmware_strings_covered_zero_missing_glyphs() -> None:
    glyphs = _parse_committed_glyph_table(DEFAULT_OUTPUT)
    glyph_map = {cp: (adv, rows) for cp, adv, rows in glyphs}
    inc_text = DEFAULT_OUTPUT.read_text(encoding="utf-8")
    assert "static_assert(VerifyAllParentZhStrings()" in inc_text

    cpp_strings = extract_cpp_non_ascii_strings(DEFAULT_SRC_DIR)
    assert len(cpp_strings) >= 180, f"Expected >= 180 firmware hint strings, got {len(cpp_strings)}"

    missing: list[tuple[str, str, str]] = []
    for s in cpp_strings:
        escaped = f'"{format_cpp_escape_utf8(s)}"'
        assert escaped in inc_text, f"Firmware string {s!r} missing from VerifyAllParentZhStrings()"
        for ch in s:
            if ch == " ":
                continue
            if ord(ch) not in glyph_map:
                missing.append((s, ch, f"U+{ord(ch):04X}"))

    assert not missing, f"Missing glyphs in parent_zh_font.inc: {missing}"

    for s in set(cpp_strings):
        measured = _measure_zh_width(s, glyph_map, tracking=1)
        drawn_span, ink = _simulate_draw_zh(s, glyph_map, tracking=1)
        assert measured == drawn_span, f"Width mismatch on {s!r}: measured={measured}, drawn={drawn_span}"
        assert ink > 0, f"String {s!r} rendered 0 black pixels"
        assert measured <= 284, f"String {s!r} is too wide ({measured}px > 284px)"

    # V10 save-archive & bookshelf-resume vocabulary pre-staged in parent_zh_font.inc
    for archive_term in ("存档槽位", "备份到卡", "从卡恢复", "已备份", "已恢复", "续读", "书签"):
        escaped = f'"{format_cpp_escape_utf8(archive_term)}"'
        assert escaped in inc_text, f"Archive/bookmark string {archive_term!r} missing from VerifyAllParentZhStrings()"
        measured = _measure_zh_width(archive_term, glyph_map, tracking=1)
        _, ink = _simulate_draw_zh(archive_term, glyph_map, tracking=1)
        assert ink > 0 and measured <= 80


def test_micro_labels_and_card_titles_fit_safe_boxes() -> None:
    glyphs = _parse_committed_glyph_table(DEFAULT_OUTPUT)
    glyph_map = {cp: (adv, rows) for cp, adv, rows in glyphs}

    guide_src = strip_cpp_comments((DEFAULT_SRC_DIR / "guide_draw.inc").read_text(encoding="utf-8"))
    guide_strings = [m.group(1) for m in re.finditer(r'"([^"]+)"', guide_src) if any(ord(c) > 127 for c in m.group(1))]
    assert len(guide_strings) >= 11
    for s in guide_strings:
        w = _measure_zh_width(s, glyph_map, tracking=1)
        assert w <= 72, f"Corner badge micro-label {s!r} too wide ({w}px > 72px)"

    menu_src = strip_cpp_comments((DEFAULT_SRC_DIR / "menu_draw.inc").read_text(encoding="utf-8"))
    menu_strings = [m.group(1) for m in re.finditer(r'"([^"]+)"', menu_src) if any(ord(c) > 127 for c in m.group(1))]
    assert len(menu_strings) >= 50
    for s in menu_strings:
        w = _measure_zh_width(s, glyph_map, tracking=1)
        assert w <= 120, f"Menu card title {s!r} too wide for 200px card ({w}px > 120px)"


@pytest.mark.skipif(
    not Path("C:/Windows/Fonts/msyh.ttc").is_file(),
    reason="Deterministic regeneration check requires Windows Microsoft YaHei font",
)
def test_deterministic_regeneration_matches_committed_header(tmp_path: Path) -> None:
    out = tmp_path / "parent_zh_font.inc"
    generate_header(src_dir=DEFAULT_SRC_DIR, output_path=out, font_path=Path("C:/Windows/Fonts/msyh.ttc"))
    assert out.read_text(encoding="utf-8") == DEFAULT_OUTPUT.read_text(encoding="utf-8")
