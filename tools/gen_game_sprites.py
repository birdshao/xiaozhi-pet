#!/usr/bin/env python3
"""Generate PackBits-RLE 120x96 1-bit halftone C++ sprite table for built-in firmware games.

Reads realistic encyclopedia illustrations from `assets/english_art/animals/` and
`assets/game_art/`, applies contour-preserving Atkinson halftone dithering at 120x96,
compresses each sprite with PackBits RLE, round-trip verifies every byte, and writes
`firmware/components/kid_app/src/game_sprites_v19.inc`.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.halftone_epd import (
    decode_packbits,
    encode_packbits,
    fit_gray_into_halftone_mask,
    pack_1bit_msb,
)

SPRITE_W = 120
SPRITE_H = 96
SPRITE_ROW_BYTES = SPRITE_W // 8  # 15
SPRITE_RAW_BYTES = SPRITE_ROW_BYTES * SPRITE_H  # 1440

OUT_INC = ROOT / "firmware" / "components" / "kid_app" / "src" / "game_sprites_v19.inc"

# Mapping: (sprite_name, rel_path_from_assets, [GameArt / PlayArt uint16 IDs])
SPRITE_SPECS: tuple[tuple[str, str, tuple[int, ...]], ...] = (
    # ---- Animals (GameArt 41..44 + PlayArt 408..413, 514..519, 568, 570) ----
    ("cat", "english_art/animals/cat.png", (41,)),
    ("dog", "english_art/animals/dog.png", (42,)),
    ("bird", "english_art/animals/bird.png", (43,)),
    ("fish", "english_art/animals/fish.png", (44,)),
    ("rabbit", "english_art/animals/rabbit.png", (408, 0x3E41)),
    ("duck", "english_art/animals/duck.png", (409,)),
    ("kitten", "english_art/animals/kitten.png", (411,)),
    ("puppy", "english_art/animals/puppy.png", (412,)),
    ("chick", "english_art/animals/chick.png", (413,)),
    ("cow", "english_art/animals/cow.png", (514,)),
    ("pig", "english_art/animals/pig.png", (515,)),
    ("rooster", "english_art/animals/rooster.png", (516,)),
    ("sheep", "english_art/animals/sheep.png", (517,)),
    ("frog", "english_art/animals/frog.png", (518, 0x3E42)),
    ("horse", "english_art/animals/horse.png", (519,)),
    ("caterpillar", "english_art/animals/caterpillar.png", (568,)),
    ("butterfly", "english_art/animals/butterfly.png", (570,)),
    ("parrot", "english_art/animals/parrot.png", (701,)),
    ("bee", "english_art/animals/bee.png", (0x3E43,)),
    # ---- Vehicles (PlayArt 520..527 + V10 aliases 554..557) ----
    ("car", "game_art/car.png", (520, 554)),
    ("train", "game_art/train.png", (521,)),
    ("bus", "game_art/bus.png", (522, 555)),
    ("ambulance", "game_art/ambulance.png", (523,)),
    ("plane", "game_art/plane.png", (524, 557)),
    ("boat", "game_art/boat.png", (525, 556)),
    ("bike", "game_art/bike.png", (526,)),
    ("fire_truck", "game_art/fire_truck.png", (527,)),
    # ---- Musical Instruments (PlayArt 528..537) ----
    ("inst_drum", "game_art/inst_drum.png", (528,)),
    ("inst_piano", "game_art/inst_piano.png", (529,)),
    ("inst_violin", "game_art/inst_violin.png", (530,)),
    ("inst_guitar", "game_art/inst_guitar.png", (531,)),
    ("inst_trumpet", "game_art/inst_trumpet.png", (532,)),
    ("inst_bell", "game_art/inst_bell.png", (533,)),
    ("inst_flute", "game_art/inst_flute.png", (534,)),
    ("inst_xylophone", "game_art/inst_xylophone.png", (535,)),
    ("inst_triangle", "game_art/inst_triangle.png", (536,)),
    ("inst_windchime", "game_art/inst_windchime.png", (537,)),
    # ---- SoundGuess Home & Daily (PlayArt 538..544, 597) ----
    ("doorbell", "game_art/doorbell.png", (538,)),
    ("phone", "game_art/phone.png", (539,)),
    ("faucet", "game_art/faucet.png", (540,)),
    ("alarm_clock", "game_art/alarm_clock.png", (541,)),
    ("door_knock", "game_art/door_knock.png", (542,)),
    ("clap_hands", "game_art/clap_hands.png", (543,)),
    ("kettle", "game_art/kettle.png", (544, 597)),
    # ---- Foods, Fruits, Clothes & Nature (PlayArt 401..407, 471..475, 552, 553, 560) ----
    ("apple", "game_art/apple.png", (401,)),
    ("carrot", "game_art/carrot.png", (402,)),
    ("cake", "game_art/cake.png", (403,)),
    ("bread", "game_art/bread.png", (404,)),
    ("shoe", "game_art/shoe.png", (405,)),
    ("hat", "game_art/hat.png", (406,)),
    ("cup", "game_art/cup.png", (407,)),
    ("tshirt", "game_art/tshirt.png", (471,)),
    ("scarf", "game_art/scarf.png", (472,)),
    ("umbrella", "game_art/umbrella.png", (473,)),
    ("gloves", "game_art/gloves.png", (474,)),
    ("sunglasses", "game_art/sunglasses.png", (475,)),
    ("banana", "game_art/banana.png", (552,)),
    ("grapes", "game_art/grapes.png", (553,)),
    ("flower", "game_art/flower.png", (560,)),
)


def _format_u8_array(blob: bytes, indent: str = "    ", cols: int = 16) -> str:
    lines: list[str] = []
    for i in range(0, len(blob), cols):
        chunk = blob[i : i + cols]
        lines.append(indent + ", ".join(f"0x{b:02x}" for b in chunk) + ",")
    return "\n".join(lines)


def generate_game_sprites_inc(out_path: Path = OUT_INC) -> dict[str, int]:
    assets_root = ROOT / "assets"
    blob = bytearray()
    entries: list[tuple[int, int, int, str]] = []  # (art_id, offset, length, name)
    unique_count = 0

    for name, rel_path, art_ids in SPRITE_SPECS:
        src = assets_root / rel_path
        if not src.is_file():
            raise FileNotFoundError(f"Missing sprite source PNG: {src}")
        with Image.open(src) as im:
            gray = np.asarray(im.convert("L"), dtype=np.uint8)
        mask = fit_gray_into_halftone_mask(gray, SPRITE_W, SPRITE_H, pad=3)
        raw = pack_1bit_msb(mask)
        assert len(raw) == SPRITE_RAW_BYTES
        rle = encode_packbits(raw)
        # Round-trip verify every sprite before writing C++ header!
        if decode_packbits(rle, SPRITE_RAW_BYTES) != raw:
            raise ValueError(f"PackBits round-trip verification failed for {name}")
        off = len(blob)
        blob.extend(rle)
        unique_count += 1
        for aid in art_ids:
            entries.append((aid, off, len(rle), name))

    entries.sort(key=lambda e: e[0])

    lines: list[str] = [
        "// Auto-generated by tools/gen_game_sprites.py (DO NOT EDIT BY HAND).",
        "// V19 realistic encyclopedia halftone 1-bit sprites (120x96 PackBits RLE in flash .rodata).",
        "",
        f"constexpr int kGameSpriteW = {SPRITE_W};",
        f"constexpr int kGameSpriteH = {SPRITE_H};",
        f"constexpr int kGameSpriteRowBytes = {SPRITE_ROW_BYTES};",
        "",
        "struct GameSpriteEntry {",
        "    uint16_t art_id;",
        "    uint32_t offset;",
        "    uint16_t length;",
        "};",
        "",
        f"static const uint8_t kGameSpriteBlob[{len(blob)}] = {{",
        _format_u8_array(bytes(blob)),
        "};",
        "",
        f"static const GameSpriteEntry kGameSpriteTable[{len(entries)}] = {{",
    ]
    for aid, off, length, name in entries:
        lines.append(f"    {{{aid}u, {off}u, {length}u}},  // {name}")
    lines.extend(
        [
            "};",
            "",
            "struct RleRowDecoder {",
            "    const uint8_t* ptr;",
            "    const uint8_t* end;",
            "    uint8_t mode;",
            "    uint8_t left;",
            "    uint8_t val;",
            "",
            "    void Init(const uint8_t* data, uint16_t len) {",
            "        ptr = data;",
            "        end = data + len;",
            "        mode = 0;",
            "        left = 0;",
            "        val = 0;",
            "    }",
            "",
            "    void NextRow(uint8_t* dst, int nbytes) {",
            "        int out = 0;",
            "        while (out < nbytes) {",
            "            if (left == 0) {",
            "                if (ptr >= end) {",
            "                    dst[out++] = 0;",
            "                    continue;",
            "                }",
            "                uint8_t hdr = *ptr++;",
            "                if (hdr & 0x80u) {",
            "                    mode = 1;",
            "                    left = static_cast<uint8_t>((hdr & 0x7Fu) + 1u);",
            "                    val = (ptr < end) ? *ptr++ : 0u;",
            "                } else {",
            "                    mode = 0;",
            "                    left = static_cast<uint8_t>(hdr + 1u);",
            "                }",
            "            }",
            "            if (mode == 1) {",
            "                dst[out++] = val;",
            "                --left;",
            "            } else {",
            "                dst[out++] = (ptr < end) ? *ptr++ : 0u;",
            "                --left;",
            "            }",
            "        }",
            "    }",
            "};",
            "",
            "bool DrawGameSpriteV19(MonoFrame& f, uint16_t art, int cx, int cy, int r) {",
            "    // Binary search sorted kGameSpriteTable.",
            "    int lo = 0;",
            f"    int hi = {len(entries)} - 1;",
            "    const GameSpriteEntry* hit = nullptr;",
            "    while (lo <= hi) {",
            "        int mid = lo + ((hi - lo) >> 1);",
            "        uint16_t id = kGameSpriteTable[mid].art_id;",
            "        if (id == art) {",
            "            hit = &kGameSpriteTable[mid];",
            "            break;",
            "        }",
            "        if (id < art) lo = mid + 1;",
            "        else hi = mid - 1;",
            "    }",
            "    if (!hit) return false;",
            "",
            "    int dst_w = (r * 194) / 100;",
            "    if (dst_w < 24) dst_w = 24;",
            "    int dst_h = (dst_w * kGameSpriteH) / kGameSpriteW;",
            "    if (dst_h < 20) dst_h = 20;",
            "    const int x0 = cx - (dst_w / 2);",
            "    const int y0 = cy - (dst_h / 2);",
            "",
            "    RleRowDecoder dec;",
            "    dec.Init(kGameSpriteBlob + hit->offset, hit->length);",
            "    uint8_t row[kGameSpriteRowBytes];",
            "    int cur_sy = -1;",
            "",
            "    for (int dy = 0; dy < dst_h; ++dy) {",
            "        const int py = y0 + dy;",
            "        const int sy = (dy * kGameSpriteH) / dst_h;",
            "        while (cur_sy < sy) {",
            "            dec.NextRow(row, kGameSpriteRowBytes);",
            "            ++cur_sy;",
            "        }",
            "        if (py < 0 || py >= MonoFrame::kHeight) continue;",
            "        for (int dx = 0; dx < dst_w; ++dx) {",
            "            const int px = x0 + dx;",
            "            if (px < 0 || px >= MonoFrame::kWidth) continue;",
            "            const int sx = (dx * kGameSpriteW) / dst_w;",
            "            if (row[sx >> 3] & (0x80u >> (sx & 7))) {",
            "                f.SetPixel(px, py, true);",
            "            }",
            "        }",
            "    }",
            "    return true;",
            "}",
            "",
        ]
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "unique_sprites": unique_count,
        "mapped_ids": len(entries),
        "blob_bytes": len(blob),
        "avg_bytes": len(blob) // max(1, unique_count),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_INC)
    args = parser.parse_args()
    stats = generate_game_sprites_inc(args.out)
    print(f"Generated {args.out}: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
