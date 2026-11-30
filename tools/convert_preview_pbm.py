#!/usr/bin/env python3
"""Convert firmware-rendered 800x480 P4 PBM frames into crisp e-Paper PNGs
and emit the validated V10 firmware preview manifest.json.

Usage:
    python tools/convert_preview_pbm.py --dir build/v10-preview --clean-pbm
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import wave
from pathlib import Path

from PIL import Image

EXPECTED_WIDTH = 800
EXPECTED_HEIGHT = 480

# High-contrast Waveshare 3.97" e-Paper warm paper & carbon ink palette:
PAPER_RGB = (246, 244, 236)  # #F6F4EC warm matte e-paper background
INK_RGB = (22, 24, 26)       # #16181A deep crisp carbon e-ink

CATEGORY_META = [
    {
        "id": "action_guide",
        "tab_group": "tab1_firmware",
        "title_zh": "操作引导与防卡壳角标（12 类特写）",
        "description_zh": "覆盖 ActionHint 全部 12 种状态与连续误操作温和纠偏胶囊高亮框",
    },
    {
        "id": "home_growth",
        "tab_group": "tab1_firmware",
        "title_zh": "首页成长阶段 · 装扮 · 应季心愿 · 状态贴士",
        "description_zh": "小小团团至团长团团 4 阶成长、穿戴布置、饺子/粽子/月饼心愿及早安充电冷热贴士",
    },
    {
        "id": "care_and_ritual",
        "tab_group": "tab1_firmware",
        "title_zh": "日常照顾 · 周日 7×4 回顾 · 25 贴纸相册 · 睡前仪式",
        "description_zh": "泥点洗澡、梳毛毛结、挠痒、周日 7×4 矩阵、5 页全亮贴纸相册、3 卡睡前仪式与书架",
    },
    {
        "id": "parent_menu",
        "tab_group": "tab1_firmware",
        "title_zh": "防误触家长菜单全部 3 页",
        "description_zh": "第 1 页作息音量、第 2 页年龄段 P1 与麦克风开关 P2、第 3 页本周只读成长概览 P3",
    },
    {
        "id": "games_menu",
        "tab_group": "tab2_games",
        "title_zh": "游戏菜单与 0~3 星双层金边卡片",
        "description_zh": "双层分类导航、今日推荐智能卡片、0/1/2/3 星晋级角标与 3 星双层荣耀边框",
    },
    {
        "id": "games_v10_brain",
        "tab_group": "tab2_games",
        "title_zh": "V10 新增 8 款认知/数感/逻辑/情绪/安全游戏",
        "description_zh": "加减启蒙、比多少、找异类、对称拼图、先后顺序、空间方位、情绪共情、日常安全（入门+高阶）",
    },
    {
        "id": "games_classic",
        "tab_group": "tab2_games",
        "title_zh": "经典扩充卡片与棋盘体感游戏",
        "description_zh": "9 款 36+ 题库卡片代表题、实时时钟/天气、6 牌翻牌、6×5 大迷宫、滚球、木头人、天黑天亮",
    },
    {
        "id": "rhythm_and_sound",
        "tab_group": "tab2_games",
        "title_zh": "节奏乐队三阶段 & 声音猜猜看四大主题",
        "description_zh": "鼓与沙锤示范/跟拍/欢呼三阶段、动物/交通/乐器/生活四主题与内置儿歌点播器",
    },
]


def parse_p4_pbm(pbm_bytes: bytes) -> tuple[int, int, bytes]:
    """Parse binary P4 PBM header and return (width, height, packed_1bit_rows)."""
    if not pbm_bytes.startswith(b"P4"):
        raise ValueError("not a binary P4 PBM file")
    idx = 2
    n = len(pbm_bytes)
    tokens: list[int] = []
    while len(tokens) < 2:
        while idx < n and pbm_bytes[idx] in b" \t\r\n":
            idx += 1
        if idx < n and pbm_bytes[idx : idx + 1] == b"#":
            while idx < n and pbm_bytes[idx] not in b"\r\n":
                idx += 1
            continue
        start = idx
        while idx < n and pbm_bytes[idx] not in b" \t\r\n#":
            idx += 1
        if start == idx:
            raise ValueError("truncated P4 PBM header")
        tokens.append(int(pbm_bytes[start:idx].decode("ascii")))
    if idx >= n or pbm_bytes[idx] not in b" \t\r\n":
        raise ValueError("missing single whitespace delimiter after P4 dimensions")
    idx += 1  # P4 spec: exactly one whitespace byte precedes raw raster data
    width, height = tokens
    row_bytes = (width + 7) // 8
    expected_len = row_bytes * height
    raster = pbm_bytes[idx:]
    if len(raster) != expected_len:
        raise ValueError(f"P4 raster length {len(raster)} != expected {expected_len}")
    return width, height, raster


def pbm_to_epaper_png(pbm_path: Path, png_path: Path) -> tuple[int, int]:
    """Convert a 1-bit P4 PBM (1=black, 0=white) to an indexed e-Paper PNG."""
    width, height, raster = parse_p4_pbm(pbm_path.read_bytes())
    if (width, height) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
        raise ValueError(
            f"{pbm_path}: expected {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}, got {width}x{height}"
        )
    # In PIL mode '1' frombytes: bit 1 = white (255), bit 0 = black (0).
    # In P4 PBM: bit 1 = black, bit 0 = white. Invert bytes for exact mapping:
    inverted = bytes((~b) & 0xFF for b in raster)
    mono = Image.frombytes("1", (width, height), inverted)
    # Convert to 2-color palette ('P') with authentic e-Paper warm paper & deep ink:
    pal_img = mono.convert("L").point(lambda v: 1 if v > 127 else 0, mode="P")
    palette = list(INK_RGB) + list(PAPER_RGB) + [0] * (768 - 6)
    pal_img.putpalette(palette)

    png_path.parent.mkdir(parents=True, exist_ok=True)
    pal_img.save(png_path, format="PNG", optimize=True)
    return width, height


def verify_wav(wav_path: Path) -> dict[str, int]:
    """Validate RIFF WAV file is non-empty mono 16-bit PCM and return stats."""
    if not wav_path.is_file():
        raise FileNotFoundError(f"missing WAV file: {wav_path}")
    size = wav_path.stat().st_size
    if size <= 44:
        raise ValueError(f"WAV file too small ({size} bytes): {wav_path}")
    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        nframes = wf.getnframes()
        if channels != 1 or sampwidth != 2 or framerate not in (16000, 24000) or nframes <= 0:
            raise ValueError(
                f"unexpected WAV format in {wav_path}: ch={channels}, width={sampwidth}, "
                f"rate={framerate}, frames={nframes}"
            )
    return {
        "bytes": size,
        "sample_rate_hz": framerate,
        "samples": nframes,
        "duration_ms": int(round(nframes * 1000.0 / framerate)),
    }


def verify_png(png_path: Path) -> int:
    if not png_path.is_file():
        raise FileNotFoundError(f"missing PNG file: {png_path}")
    size = png_path.stat().st_size
    if size <= 0:
        raise ValueError(f"empty PNG file: {png_path}")
    with Image.open(png_path) as im:
        if im.size != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
            raise ValueError(f"{png_path}: expected 800x480, got {im.size}")
    return size


def convert_directory(asset_dir: Path, *, clean_pbm: bool = False) -> dict:
    raw_manifest_path = asset_dir / "manifest_raw.json"
    if not raw_manifest_path.is_file():
        raise FileNotFoundError(f"manifest_raw.json not found in {asset_dir}")

    raw = json.loads(raw_manifest_path.read_text(encoding="utf-8"))
    scenes_in = raw.get("scenes", [])
    audios_in = raw.get("audios", [])
    if not scenes_in or not audios_in:
        raise ValueError("manifest_raw.json must contain non-empty scenes and audios")

    seen_scene_ids: set[str] = set()
    scenes_out: list[dict] = []
    for s in scenes_in:
        sid = s["id"]
        if sid in seen_scene_ids:
            raise ValueError(f"duplicate scene id: {sid}")
        seen_scene_ids.add(sid)

        pbm_path = asset_dir / s["pbm"]
        png_path = asset_dir / s["image"]
        pbm_to_epaper_png(pbm_path, png_path)
        png_bytes = verify_png(png_path)

        audio_rel = s.get("audio", "")
        if audio_rel:
            verify_wav(asset_dir / audio_rel)

        entry = {k: v for k, v in s.items() if k != "pbm"}
        entry["png_bytes"] = png_bytes
        if entry.get("action_hint_id", 0) > 0:
            is_diary = sid.startswith("care_diary")
            entry["badge_bbox"] = [30, 52, 78, 104] if is_diary else [742, 54, 790, 106]
        else:
            entry["badge_bbox"] = None
        scenes_out.append(entry)

    seen_audio_ids: set[str] = set()
    audios_out: list[dict] = []
    audio_by_cat: dict[str, int] = {}
    for a in audios_in:
        aid = a["id"]
        if aid in seen_audio_ids:
            raise ValueError(f"duplicate audio id: {aid}")
        seen_audio_ids.add(aid)

        wav_stats = verify_wav(asset_dir / a["audio"])
        img_rel = a.get("image", "")
        if img_rel:
            verify_png(asset_dir / img_rel)

        entry = dict(a)
        entry["wav_bytes"] = wav_stats["bytes"]
        audios_out.append(entry)
        cat = entry["category"]
        audio_by_cat[cat] = audio_by_cat.get(cat, 0) + 1

    if clean_pbm:
        pbm_dir = asset_dir / "pbm"
        if pbm_dir.exists():
            shutil.rmtree(pbm_dir)
        raw_manifest_path.unlink(missing_ok=True)

    manifest = {
        "schema": "xiaozhi-pet-v10-firmware-preview/1",
        "generated_by": "tools/export_v10_preview_assets.cc + tools/convert_preview_pbm.py",
        "resolution": {"width": EXPECTED_WIDTH, "height": EXPECTED_HEIGHT},
        "palette": {
            "paper_hex": "#F6F4EC",
            "ink_hex": "#16181A",
        },
        "counts": {
            "scenes": len(scenes_out),
            "audios": len(audios_out),
            "melody_songs": audio_by_cat.get("melody_song", 0),
            "rhythm_demos": audio_by_cat.get("rhythm_demo", 0),
            "instrument_synths": audio_by_cat.get("instrument_synth", 0),
            "guide_tones": audio_by_cat.get("guide_tone", 0),
            "ui_tones": audio_by_cat.get("ui_tone", 0),
        },
        "categories": CATEGORY_META,
        "scenes": scenes_out,
        "audios": audios_out,
    }
    out_manifest = asset_dir / "manifest.json"
    out_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, required=True, help="Export directory containing manifest_raw.json")
    parser.add_argument("--clean-pbm", action="store_true", help="Remove temporary pbm/ directory and manifest_raw.json")
    args = parser.parse_args(argv)
    try:
        manifest = convert_directory(args.dir, clean_pbm=args.clean_pbm)
        counts = manifest["counts"]
        print(
            f"Converted & verified {counts['scenes']} PNGs (800x480) and "
            f"{counts['audios']} WAVs -> {args.dir / 'manifest.json'}"
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
