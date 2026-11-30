"""Unit tests for the embedded firmware dual-size (18x18 Medium + 22x22 Large)
1-bit Bold Chinese font subset (`parent_zh_font.inc`)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tools.gen_firmware_zh_font import (
    CELL_LARGE,
    CELL_MEDIUM,
    DEFAULT_OUTPUT,
    DEFAULT_SRC_DIR,
    extract_cpp_non_ascii_strings,
    format_cpp_escape_utf8,
    generate_header,
    strip_cpp_comments,
)

_TABLE_18_RE = re.compile(
    r"constexpr\s+ZhGlyph18\s+kParentZhGlyphs18\[\d+\]\s*=\s*\{([\s\S]*?)\n\};"
)
_TABLE_22_RE = re.compile(
    r"constexpr\s+ZhGlyph22\s+kParentZhGlyphs22\[\d+\]\s*=\s*\{([\s\S]*?)\n\};"
)
_GLYPH_LINE_RE = re.compile(
    r"\{\s*0x([0-9A-Fa-f]+)u\s*,\s*(\d+)u\s*,\s*\{([^}]+)\}\s*\}"
)


def _parse_glyph_block(block: str) -> list[tuple[int, int, list[int]]]:
    glyphs: list[tuple[int, int, list[int]]] = []
    for match in _GLYPH_LINE_RE.finditer(block):
        cp = int(match.group(1), 16)
        adv = int(match.group(2))
        rows = [int(tok.strip().rstrip("u"), 16) for tok in match.group(3).split(",")]
        glyphs.append((cp, adv, rows))
    return glyphs


def _parse_committed_dual_tables(
    inc_path: Path,
) -> tuple[list[tuple[int, int, list[int]]], list[tuple[int, int, list[int]]]]:
    text = inc_path.read_text(encoding="utf-8")
    m18 = _TABLE_18_RE.search(text)
    m22 = _TABLE_22_RE.search(text)
    assert m18 is not None, "Missing kParentZhGlyphs18 table in parent_zh_font.inc"
    assert m22 is not None, "Missing kParentZhGlyphs22 table in parent_zh_font.inc"
    return _parse_glyph_block(m18.group(1)), _parse_glyph_block(m22.group(1))


def _measure_zh_width(
    text: str,
    glyph_map: dict[int, tuple[int, list[int]]],
    tracking: int = 1,
    space_w: int = 5,
) -> int:
    width = 0
    first = True
    for ch in text:
        if ch == " ":
            width += space_w
            first = True
            continue
        adv, _ = glyph_map[ord(ch)]
        if not first:
            width += tracking
        first = False
        width += adv
    return width


def _simulate_draw_zh(
    text: str,
    glyph_map: dict[int, tuple[int, list[int]]],
    cell_h: int,
    tracking: int = 1,
    space_w: int = 5,
) -> tuple[int, int]:
    """Return (advance_span_px, total_ink_pixels) matching DrawZhText."""
    cur_x = 0
    first = True
    ink_pixels = 0
    for ch in text:
        if ch == " ":
            cur_x += space_w
            first = True
            continue
        adv, rows = glyph_map[ord(ch)]
        if not first:
            cur_x += tracking
        first = False
        for dy in range(cell_h):
            row = rows[dy]
            if not row:
                continue
            for dx in range(adv):
                if row & (0x80000000 >> dx):
                    ink_pixels += 1
        cur_x += adv
    return cur_x, ink_pixels


def test_parent_zh_font_header_exists_and_sorted() -> None:
    assert DEFAULT_OUTPUT.is_file(), f"Missing {DEFAULT_OUTPUT}"
    glyphs_18, glyphs_22 = _parse_committed_dual_tables(DEFAULT_OUTPUT)
    assert 200 <= len(glyphs_18) <= 520, f"Unexpected 18x18 glyph count: {len(glyphs_18)}"
    assert len(glyphs_18) == len(glyphs_22), "18x18 and 22x22 tables must cover identical codepoints"

    cps_18 = [cp for cp, _, _ in glyphs_18]
    cps_22 = [cp for cp, _, _ in glyphs_22]
    assert cps_18 == cps_22, "Codepoint order mismatch between 18x18 and 22x22 tables"
    assert cps_22 == sorted(cps_22), "Glyph tables must be sorted for constexpr binary search"
    assert len(cps_22) == len(set(cps_22)), "Duplicate codepoints in glyph tables"

    # ROM budget check (~50-75 KB dual-size constexpr tables in 16 MB Flash, zero RAM)
    rom_bytes = len(glyphs_18) * (4 + CELL_MEDIUM * 4) + len(glyphs_22) * (4 + CELL_LARGE * 4)
    assert rom_bytes <= 90112, f"Dual-size font tables exceed 88 KB ROM budget: {rom_bytes} B"


@pytest.mark.parametrize(
    ("size_label", "cell_size", "min_punct_ink", "min_cjk_ink"),
    [
        ("18x18 Medium Bold", CELL_MEDIUM, 4, 28),
        ("22x22 Large Bold", CELL_LARGE, 9, 40),
    ],
)
def test_every_glyph_has_non_empty_valid_bold_bitmap(
    size_label: str, cell_size: int, min_punct_ink: int, min_cjk_ink: int
) -> None:
    glyphs_18, glyphs_22 = _parse_committed_dual_tables(DEFAULT_OUTPUT)
    glyphs = glyphs_22 if cell_size == CELL_LARGE else glyphs_18

    for cp, adv, rows in glyphs:
        ch = chr(cp)
        assert len(rows) == cell_size, (
            f"[{size_label}] U+{cp:04X} ({ch}) has {len(rows)} rows, expected {cell_size}"
        )
        assert 6 <= adv <= cell_size, f"[{size_label}] U+{cp:04X} ({ch}) has invalid advance={adv}"
        ink_bits = sum(bin(r).count("1") for r in rows)
        req_ink = min_punct_ink if ch in ("·", "：", ":") else min_cjk_ink
        assert ink_bits >= req_ink, (
            f"[{size_label}] U+{cp:04X} ({ch}) bitmap is too thin/empty ({ink_bits} px < {req_ink} px)"
        )
        trailing_mask = (1 << (32 - adv)) - 1
        for dy, r in enumerate(rows):
            assert (r & trailing_mask) == 0, (
                f"[{size_label}] U+{cp:04X} ({ch}) row {dy} has ink bits past advance={adv}: 0x{r:08X}"
            )


def test_22x22_large_glyphs_strictly_larger_than_18x18_medium() -> None:
    glyphs_18, glyphs_22 = _parse_committed_dual_tables(DEFAULT_OUTPUT)
    total_ink_18 = sum(sum(bin(r).count("1") for r in rows) for _, _, rows in glyphs_18)
    total_ink_22 = sum(sum(bin(r).count("1") for r in rows) for _, _, rows in glyphs_22)
    assert total_ink_22 > int(total_ink_18 * 1.35), (
        f"22x22 Large table should carry >=35% more ink than 18x18 Medium: {total_ink_22} vs {total_ink_18}"
    )


def test_100_percent_firmware_strings_covered_zero_missing_glyphs() -> None:
    glyphs_18, glyphs_22 = _parse_committed_dual_tables(DEFAULT_OUTPUT)
    map_18 = {cp: (adv, rows) for cp, adv, rows in glyphs_18}
    map_22 = {cp: (adv, rows) for cp, adv, rows in glyphs_22}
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
            if ord(ch) not in map_18 or ord(ch) not in map_22:
                missing.append((s, ch, f"U+{ord(ch):04X}"))

    assert not missing, f"Missing glyphs in parent_zh_font.inc: {missing}"

    for s in set(cpp_strings):
        w18 = _measure_zh_width(s, map_18, tracking=1, space_w=5)
        span18, ink18 = _simulate_draw_zh(s, map_18, CELL_MEDIUM, tracking=1, space_w=5)
        assert w18 == span18 and ink18 > 0
        assert w18 <= 340, f"18x18 string {s!r} too wide ({w18}px > 340px)"

        w22 = _measure_zh_width(s, map_22, tracking=1, space_w=6)
        span22, ink22 = _simulate_draw_zh(s, map_22, CELL_LARGE, tracking=1, space_w=6)
        assert w22 == span22 and ink22 > ink18
        assert w22 <= 380, f"22x22 string {s!r} exceeds 380px safe top band ({w22}px > 380px)"

    # V10 save-archive & bookshelf-resume vocabulary verified in both sizes
    for archive_term in ("存档槽位", "备份到卡", "从卡恢复", "已备份", "已恢复", "续读", "书签"):
        escaped = f'"{format_cpp_escape_utf8(archive_term)}"'
        assert escaped in inc_text
        w22 = _measure_zh_width(archive_term, map_22, tracking=2, space_w=6)
        assert w22 <= 100


def test_micro_labels_and_card_titles_fit_safe_boxes() -> None:
    glyphs_18, glyphs_22 = _parse_committed_dual_tables(DEFAULT_OUTPUT)
    map_18 = {cp: (adv, rows) for cp, adv, rows in glyphs_18}
    map_22 = {cp: (adv, rows) for cp, adv, rows in glyphs_22}

    guide_src = strip_cpp_comments((DEFAULT_SRC_DIR / "guide_draw.inc").read_text(encoding="utf-8"))
    guide_strings = [
        m.group(1) for m in re.finditer(r'"([^"]+)"', guide_src) if any(ord(c) > 127 for c in m.group(1))
    ]
    assert len(guide_strings) >= 15
    for s in guide_strings:
        w = _measure_zh_width(s, map_18, tracking=1, space_w=5)
        assert w <= 86, f"Corner badge 18x18 label {s!r} too wide ({w}px > 86px)"

    menu_src = strip_cpp_comments((DEFAULT_SRC_DIR / "menu_draw.inc").read_text(encoding="utf-8"))
    menu_strings = [
        m.group(1) for m in re.finditer(r'"([^"]+)"', menu_src) if any(ord(c) > 127 for c in m.group(1))
    ]
    assert len(menu_strings) >= 50
    for s in menu_strings:
        w = _measure_zh_width(s, map_18, tracking=2, space_w=5)
        assert w <= 120, f"Menu card 18x18 title {s!r} too wide for 238px card ({w}px > 120px)"

    # Verify all Game/Sound/Care top-band hints fit cleanly in [250..630] (width <= 380px) at 22x22 Bold
    scene_src = strip_cpp_comments((DEFAULT_SRC_DIR / "scene_model.cc").read_text(encoding="utf-8"))
    for m in re.finditer(r'"([^"]+)"', scene_src):
        s = m.group(1)
        if any(ord(c) > 127 for c in s):
            w22 = _measure_zh_width(s, map_22, tracking=1, space_w=6)
            assert w22 <= 380, f"22x22 top-safe hint {s!r} exceeds 380px ({w22}px)"


@pytest.mark.skipif(
    not Path("C:/Windows/Fonts/msyhbd.ttc").is_file(),
    reason="Deterministic regeneration check requires Windows Microsoft YaHei Bold font (msyhbd.ttc)",
)
def test_deterministic_regeneration_matches_committed_header(tmp_path: Path) -> None:
    out = tmp_path / "parent_zh_font.inc"
    generate_header(
        src_dir=DEFAULT_SRC_DIR,
        output_path=out,
        font_path=Path("C:/Windows/Fonts/msyhbd.ttc"),
    )
    assert out.read_text(encoding="utf-8") == DEFAULT_OUTPUT.read_text(encoding="utf-8")
