#!/usr/bin/env python3
"""Build 15 KEP1 English flashcard packs (540 words, 54 units x 10 words, V18 storybook art).

Pipeline:
  1. Loads curated 540-word curriculum from `tools/english_500_catalogue.py`
  2. Loads high-res 1-bit storybook PNGs from `assets/english_art/` and caches OpenMoji Black SVGs
     (`v17.0.0`) in `build/cache/openmoji-svg-black.zip`
  3. Rasterizes crisp 1-bit high-contrast e-Paper illustrations at 240x192 (hero) and
     144x112 (shelf/unit/quiz card), plus 22px bold Microsoft YaHei Chinese labels
  4. Synthesizes neural TTS clips (en-US-AnaNeural + zh-CN-XiaoshuangNeural)
     with disk caching and 24 kHz 4-bit IMA ADPCM encoding
  5. Packs & validates `build/english_packs/01_animals.kep` .. `15_people_places.kep` (revision=2)
     plus `english_500_manifest.json` and optional preview audition WAVs.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import re
import struct
import sys
import urllib.request
import zipfile
from pathlib import Path

try:
    import fitz  # PyMuPDF native fast SVG rasterizer (optional when only PNG art is rendered)
except ImportError:  # pragma: no cover
    fitz = None  # type: ignore[assignment]
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_v10_media_bundle import (  # noqa: E402
    _decode_mp3_bytes_to_pcm16_24k,
    _write_pcm16_wav,
)
from tools.english_500_catalogue import CATEGORIES, CategorySpec, validate_catalogue  # noqa: E402
from tools.halftone_epd import fit_gray_into_halftone_mask, has_grayscale_shading  # noqa: E402
from tools.english_pack import (  # noqa: E402
    CARD_H,
    CARD_W,
    CODEC_IMA_ADPCM,
    HERO_H,
    HERO_W,
    TITLE_ZH_H,
    TITLE_ZH_W,
    WORD_ZH_H,
    WORD_ZH_W,
    KepWordInput,
    build_kep_pack,
    parse_kep_pack,
)

OPENMOJI_URL = "https://github.com/hfg-gmuend/openmoji/releases/download/17.0.0/openmoji-svg-black.zip"
ART_ROOT = ROOT / "assets" / "english_art"

SESSION_CUES: tuple[tuple[str, str], ...] = (
    ("quiz_invite", "Quiz time! Press the button to play!"),
    ("quiz_right", "Great job! You got it!"),
    ("quiz_try_again", "Hmm, listen again and try another one!"),
    ("quiz_reveal", "Look, here it is!"),
    ("quiz_done", "Awesome! You finished this English unit!"),
)

ZH_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/msyhbd.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
)

EN_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/comicbd.ttf"),
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
)


def _find_font(candidates: tuple[Path, ...], size: int) -> ImageFont.FreeTypeFont:
    for p in candidates:
        if p.is_file():
            return ImageFont.truetype(str(p), size=size)
    return ImageFont.load_default()


def ensure_openmoji_zip(cache_path: Path) -> Path:
    if cache_path.is_file() and cache_path.stat().st_size > 1_000_000:
        return cache_path
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(OPENMOJI_URL, headers={"User-Agent": "xiaozhi-pet"})
    with urllib.request.urlopen(req, timeout=60) as resp, cache_path.open("wb") as f:
        f.write(resp.read())
    return cache_path


def _pack_1bit_msb(mask_bool: np.ndarray) -> bytes:
    """Pack HxW boolean array (True = black ink) into MSB-first bytes."""
    h, w = mask_bool.shape
    assert w % 8 == 0
    packed = np.packbits(mask_bool.astype(np.uint8), axis=1, bitorder="big")
    return packed.tobytes()


def _dilate_cross(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def _render_svg_to_gray(svg_bytes: bytes) -> np.ndarray:
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) is required to rasterize OpenMoji SVGs")
    doc = fitz.open(stream=svg_bytes, filetype="svg")
    pix = doc[0].get_pixmap(matrix=fitz.Matrix(8, 8), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n >= 3:
        gray = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]).astype(np.uint8)
    else:
        gray = arr[:, :, 0]
    return gray


def _fit_gray_into_mask(gray: np.ndarray, width: int, height: int, pad: int) -> np.ndarray:
    ys, xs = np.where(gray < 235)
    if ys.size == 0:
        return np.zeros((height, width), dtype=bool)
    y0 = max(0, int(ys.min()) - 4)
    y1 = min(gray.shape[0], int(ys.max()) + 5)
    x0 = max(0, int(xs.min()) - 4)
    x1 = min(gray.shape[1], int(xs.max()) + 5)
    crop = Image.fromarray(gray[y0:y1, x0:x1], mode="L")

    avail_w = max(8, width - 2 * pad)
    avail_h = max(8, height - 2 * pad)
    scale = min(avail_w / crop.width, avail_h / crop.height)
    nw = max(1, int(round(crop.width * scale)))
    nh = max(1, int(round(crop.height * scale)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("L", (width, height), 255)
    canvas.paste(resized, ((width - nw) // 2, (height - nh) // 2))
    mask = np.asarray(canvas) < 210
    # Slightly bolden sparse vector line-art on hero size so thin lines stay crisp on SSD1677.
    ink_ratio = float(mask.mean())
    if width >= 200 and ink_ratio < 0.15:
        mask = _dilate_cross(mask)
    elif width < 200 and ink_ratio < 0.10:
        mask = _dilate_cross(mask)
    return mask


def _draw_star(draw: ImageDraw.ImageDraw, cx: float, cy: float, outer_r: float, fill: int = 0) -> None:
    inner_r = outer_r * 0.44
    pts: list[tuple[float, float]] = []
    for k in range(10):
        ang = math.radians(-90.0 + k * 36.0)
        r = outer_r if (k % 2 == 0) else inner_r
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    draw.polygon(pts, fill=fill)


def _render_num_badge(digits: str, stars: int, width: int, height: int) -> np.ndarray:
    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    is_hero = width >= 200
    if stars > 0:
        f_sz = (110 if len(digits) == 1 else 78) if is_hero else (64 if len(digits) == 1 else 44)
        font = _find_font(EN_FONT_CANDIDATES, f_sz)
        bbox = draw.textbbox((0, 0), digits, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        num_cx = int(width * 0.30)
        draw.text((num_cx - tw // 2 - bbox[0], height // 2 - th // 2 - bbox[1]), digits, fill=0, font=font)

        # Neat grid of solid stars on the right half
        cols = 1 if stars <= 2 else (2 if stars <= 6 else 3)
        rows = (stars + cols - 1) // cols
        area_x0 = int(width * 0.56)
        area_x1 = width - (12 if is_hero else 6)
        area_y0 = 16 if is_hero else 8
        area_y1 = height - (16 if is_hero else 8)
        cell_w = (area_x1 - area_x0) / cols
        cell_h = (area_y1 - area_y0) / rows
        sr = min(cell_w, cell_h) * 0.40
        for idx in range(stars):
            r_i = idx // cols
            c_i = idx % cols
            scx = area_x0 + (c_i + 0.5) * cell_w
            scy = area_y0 + (r_i + 0.5) * cell_h
            _draw_star(draw, scx, scy, sr, fill=0)
    else:
        # Rounded badge frame with oversized bold numeral (0, 11, 12, 20, 123)
        pad = 12 if is_hero else 6
        bw = 5 if is_hero else 3
        draw.rounded_rectangle([pad, pad, width - pad, height - pad], radius=24 if is_hero else 14, outline=0, width=bw)
        f_sz = (122 if len(digits) == 1 else (96 if len(digits) == 2 else 74)) if is_hero else (68 if len(digits) == 1 else (52 if len(digits) == 2 else 38))
        font = _find_font(EN_FONT_CANDIDATES, f_sz)
        bbox = draw.textbbox((0, 0), digits, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((width // 2 - tw // 2 - bbox[0], height // 2 - th // 2 - bbox[1]), digits, fill=0, font=font)
    return np.asarray(img) < 180


def _render_shape_badge(kind: str, width: int, height: int) -> np.ndarray:
    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    cx, cy = width / 2.0, height / 2.0
    r = min(width, height) * 0.40
    sw = 8 if width >= 200 else 5

    if kind == "circle":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)
    elif kind == "ring":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)
        ir = r * 0.52
        draw.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=255)
    elif kind == "square":
        s = r * 0.92
        draw.rounded_rectangle([cx - s, cy - s, cx + s, cy + s], radius=10 if width >= 200 else 6, fill=0)
    elif kind == "rectangle":
        rw, rh = r * 1.28, r * 0.72
        draw.rounded_rectangle([cx - rw, cy - rh, cx + rw, cy + rh], radius=10 if width >= 200 else 6, fill=0)
    elif kind == "oval":
        draw.ellipse([cx - r * 1.25, cy - r * 0.78, cx + r * 1.25, cy + r * 0.78], fill=0)
    elif kind == "triangle":
        pts = [(cx, cy - r), (cx - r * 1.08, cy + r * 0.86), (cx + r * 1.08, cy + r * 0.86)]
        draw.polygon(pts, fill=0)
    elif kind == "diamond":
        pts = [(cx, cy - r), (cx + r * 0.84, cy), (cx, cy + r), (cx - r * 0.84, cy)]
        draw.polygon(pts, fill=0)
    elif kind == "star":
        _draw_star(draw, cx, cy, r * 1.06, fill=0)
    elif kind == "heart":
        hr = r * 0.50
        draw.ellipse([cx - hr * 1.85, cy - hr * 1.35, cx + hr * 0.15, cy + hr * 0.65], fill=0)
        draw.ellipse([cx - hr * 0.15, cy - hr * 1.35, cx + hr * 1.85, cy + hr * 0.65], fill=0)
        draw.polygon([(cx - hr * 1.72, cy + hr * 0.05), (cx + hr * 1.72, cy + hr * 0.05), (cx, cy + hr * 1.95)], fill=0)
    elif kind == "cross":
        t = r * 0.34
        draw.rounded_rectangle([cx - t, cy - r, cx + t, cy + r], radius=8, fill=0)
        draw.rounded_rectangle([cx - r, cy - t, cx + r, cy + t], radius=8, fill=0)
    elif kind == "crescent":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)
        draw.ellipse([cx - r * 0.35, cy - r * 0.95, cx + r * 1.30, cy + r * 0.75], fill=255)
    elif kind == "hexagon":
        pts = [(cx + r * math.cos(math.radians(60 * k)), cy + r * math.sin(math.radians(60 * k))) for k in range(6)]
        draw.polygon(pts, fill=0)
    elif kind == "half":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=0, width=sw)
        draw.pieslice([cx - r, cy - r, cx + r, cy + r], start=90, end=270, fill=0)
    return np.asarray(img) < 180


def _resolve_art_image_path(rel: str) -> Path:
    if rel.startswith("game/"):
        return ROOT / "assets" / "game_art" / rel[5:]
    return ART_ROOT / rel


def _render_color_badge(
    tag: str,
    width: int,
    height: int,
    *,
    svg_bytes: bytes | None = None,
    img_path: Path | None = None,
) -> np.ndarray:
    """Iconic object on left + bold labeled paint-drop swatch on right."""
    is_hero = width >= 200
    left_w = int(width * 0.56)
    if img_path is not None:
        with Image.open(img_path) as im:
            gray = np.asarray(im.convert("L"), dtype=np.uint8)
        if has_grayscale_shading(gray):
            left_mask = fit_gray_into_halftone_mask(gray, left_w, height, pad=6 if is_hero else 3)
        else:
            left_mask = _fit_gray_into_mask(gray, left_w, height, pad=8 if is_hero else 4)
    else:
        assert svg_bytes is not None
        gray = _render_svg_to_gray(svg_bytes)
        left_mask = _fit_gray_into_mask(gray, left_w, height, pad=8 if is_hero else 4)

    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    bx0 = left_w + (6 if is_hero else 3)
    bx1 = width - (10 if is_hero else 5)
    by0 = int(height * 0.18)
    by1 = int(height * 0.82)
    rad = 18 if is_hero else 10
    if tag == "BLK":
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=rad, fill=0)
        text_fill = 255
    elif tag == "WHT":
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=rad, fill=255, outline=0, width=4 if is_hero else 3)
        text_fill = 0
    else:
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=rad, fill=255, outline=0, width=4 if is_hero else 3)
        # Subtle decorative paint-drop circle at top of swatch
        dcx = (bx0 + bx1) / 2.0
        dcy = by0 + (by1 - by0) * 0.28
        dr = (bx1 - bx0) * 0.22
        draw.ellipse([dcx - dr, dcy - dr, dcx + dr, dcy + dr], fill=0)
        text_fill = 0
    f_sz = 26 if is_hero else 15
    font = _find_font(EN_FONT_CANDIDATES, f_sz)
    bbox = draw.textbbox((0, 0), tag, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    ty = by0 + int((by1 - by0) * (0.50 if tag in ("BLK", "WHT") else 0.72)) - th // 2 - bbox[1]
    draw.text(((bx0 + bx1) // 2 - tw // 2 - bbox[0], ty), tag, fill=text_fill, font=font)

    mask = np.asarray(img) < 180
    mask[:, :left_w] |= left_mask
    return mask


def render_art_pair(spec: str, zf: zipfile.ZipFile, cache: dict[str, tuple[bytes, bytes]]) -> tuple[bytes, bytes]:
    if spec in cache:
        return cache[spec]
    if spec.startswith("num:"):
        _, digits, stars_s = spec.split(":")
        hero = _pack_1bit_msb(_render_num_badge(digits, int(stars_s), HERO_W, HERO_H))
        card = _pack_1bit_msb(_render_num_badge(digits, int(stars_s), CARD_W, CARD_H))
    elif spec.startswith("shape:"):
        kind = spec.split(":", 1)[1]
        hero = _pack_1bit_msb(_render_shape_badge(kind, HERO_W, HERO_H))
        card = _pack_1bit_msb(_render_shape_badge(kind, CARD_W, CARD_H))
    elif spec.startswith("img:"):
        img_path = _resolve_art_image_path(spec[4:])
        with Image.open(img_path) as im:
            gray = np.asarray(im.convert("L"), dtype=np.uint8)
        if has_grayscale_shading(gray):
            hero = _pack_1bit_msb(fit_gray_into_halftone_mask(gray, HERO_W, HERO_H, pad=6))
            card = _pack_1bit_msb(fit_gray_into_halftone_mask(gray, CARD_W, CARD_H, pad=4))
        else:
            hero = _pack_1bit_msb(_fit_gray_into_mask(gray, HERO_W, HERO_H, pad=8))
            card = _pack_1bit_msb(_fit_gray_into_mask(gray, CARD_W, CARD_H, pad=5))
    elif spec.startswith("color:"):
        parts = spec.split(":", 2)
        tag = parts[1]
        ref = parts[2]
        if ref.startswith("img:"):
            c_img = _resolve_art_image_path(ref[4:])
            hero = _pack_1bit_msb(_render_color_badge(tag, HERO_W, HERO_H, img_path=c_img))
            card = _pack_1bit_msb(_render_color_badge(tag, CARD_W, CARD_H, img_path=c_img))
        else:
            svg_bytes = zf.read(f"{ref}.svg")
            hero = _pack_1bit_msb(_render_color_badge(tag, HERO_W, HERO_H, svg_bytes=svg_bytes))
            card = _pack_1bit_msb(_render_color_badge(tag, CARD_W, CARD_H, svg_bytes=svg_bytes))
    else:
        svg_bytes = zf.read(f"{spec}.svg")
        gray = _render_svg_to_gray(svg_bytes)
        hero = _pack_1bit_msb(_fit_gray_into_mask(gray, HERO_W, HERO_H, pad=10))
        card = _pack_1bit_msb(_fit_gray_into_mask(gray, CARD_W, CARD_H, pad=6))
    cache[spec] = (hero, card)
    return hero, card


def render_zh_bitmap(text: str, max_w: int, max_h: int = 24) -> tuple[int, bytes]:
    """Rasterize crisp 22px Microsoft YaHei Bold Chinese string into MSB-first 1-bit bytes."""
    font = _find_font(ZH_FONT_CANDIDATES, 20)
    probe = Image.new("L", (max_w + 32, max_h + 16), 255)
    draw = ImageDraw.Draw(probe)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])
    if tw > max_w:
        # Shrink slightly only for rare 5+ char meanings
        font = _find_font(ZH_FONT_CANDIDATES, 17)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = min(max_w, max(1, bbox[2] - bbox[0]))
        th = max(1, bbox[3] - bbox[1])

    img = Image.new("L", (max_w, max_h), 255)
    d2 = ImageDraw.Draw(img)
    y0 = max(0, (max_h - th) // 2) - bbox[1]
    d2.text((-bbox[0], y0), text, fill=0, font=font)
    mask = np.asarray(img) < 142
    xs = np.where(mask.any(axis=0))[0]
    actual_w = int(xs.max()) + 1 if xs.size > 0 else min(max_w, tw)
    actual_w = max(1, min(max_w, actual_w))
    return actual_w, _pack_1bit_msb(mask)


def trim_silence_pcm16(pcm: bytes, threshold: int = 320, pad_ms: int = 35, rate: int = 24000) -> bytes:
    """Trim leading and trailing silence cleanly from 24 kHz mono PCM16."""
    n = len(pcm) // 2
    if n < 200:
        return pcm
    arr = np.frombuffer(pcm[: n * 2], dtype=np.int16)
    active = np.where(np.abs(arr) >= threshold)[0]
    if active.size == 0:
        return pcm[: min(len(pcm), rate // 2)]
    pad = int(rate * pad_ms / 1000)
    s0 = max(0, int(active[0]) - pad)
    s1 = min(n, int(active[-1]) + 1 + pad)
    return arr[s0:s1].tobytes()


async def synthesize_all_cached(
    jobs: list[tuple[str, str]], cache_dir: Path, concurrency: int = 16
) -> dict[tuple[str, str], bytes]:
    """Synthesize unique (lang, text) pairs to 24 kHz mono PCM16 with SHA1 disk cache."""
    import edge_tts

    cache_dir.mkdir(parents=True, exist_ok=True)
    unique_jobs = list(dict.fromkeys(jobs))
    results: dict[tuple[str, str], bytes] = {}
    pending: list[tuple[str, str, Path]] = []

    for lang, text in unique_jobs:
        key = hashlib.sha1(f"{lang}|v2|{text}".encode("utf-8")).hexdigest()[:16]
        p = cache_dir / f"{lang}_{key}.pcm"
        if p.is_file() and p.stat().st_size >= 400:
            results[(lang, text)] = p.read_bytes()
        else:
            pending.append((lang, text, p))

    print(
        f"TTS clips: {len(unique_jobs)} unique ({len(results)} cached, {len(pending)} to synthesize)...",
        flush=True,
    )
    if not pending:
        return results

    sem = asyncio.Semaphore(concurrency)
    done_count = 0

    async def _one(lang: str, text: str, dst: Path) -> None:
        nonlocal done_count
        voices = (
            ("en-US-AnaNeural", "en-US-JennyNeural")
            if lang == "en"
            else ("zh-CN-XiaoshuangNeural", "zh-CN-XiaoyiNeural")
        )
        rate = "-8%" if lang == "en" else "-5%"
        last_err: Exception | None = None
        async with sem:
            for attempt in range(5):
                voice = voices[0] if attempt < 3 else voices[1]
                try:
                    comm = edge_tts.Communicate(text, voice, rate=rate)
                    chunks: list[bytes] = []
                    async for msg in comm.stream():
                        if msg.get("type") == "audio" and msg.get("data"):
                            chunks.append(msg["data"])
                    mp3 = b"".join(chunks)
                    if not mp3:
                        raise RuntimeError("Empty audio stream")
                    pcm = trim_silence_pcm16(_decode_mp3_bytes_to_pcm16_24k(mp3))
                    dst.write_bytes(pcm)
                    results[(lang, text)] = pcm
                    done_count += 1
                    if done_count % 100 == 0 or done_count == len(pending):
                        print(f"  Synthesized {done_count}/{len(pending)} clips...", flush=True)
                    return
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(0.5 * (attempt + 1))
        raise RuntimeError(f"TTS failed for ({lang}, {text!r}): {last_err}")

    await asyncio.gather(*(_one(l, t, p) for l, t, p in pending))
    return results


def build_all_packs(
    out_dir: Path,
    cache_dir: Path,
    openmoji_zip: Path,
    concurrency: int = 16,
    preview_dir: Path | None = None,
    only: list[str] | None = None,
) -> dict:
    tw, tu, errs = validate_catalogue(openmoji_zip)
    if errs:
        raise RuntimeError(f"Catalogue validation failed ({len(errs)} errors): {errs[:5]}")

    if only:
        only_set = set(only)
        valid_ids = {c.pack_id for c in CATEGORIES} | {c.slug for c in CATEGORIES}
        unknown = sorted(only_set - valid_ids)
        if unknown:
            raise ValueError(f"Unknown pack(s) in --only: {unknown}")
        selected_cats = tuple(cat for cat in CATEGORIES if cat.pack_id in only_set or cat.slug in only_set)
    else:
        selected_cats = CATEGORIES

    # Collect TTS synthesis jobs for selected packs
    jobs: list[tuple[str, str]] = []
    for _slug, cue_text in SESSION_CUES:
        jobs.append(("en", cue_text))
    for cat in selected_cats:
        jobs.append(("en", cat.intro_en))
        for w in cat.words:
            jobs.append(("en", w.spoken_en()))
            jobs.append(("zh", w.word_zh))
            jobs.append(("en", w.spoken_quiz()))

    pcm_map = asyncio.run(synthesize_all_cached(jobs, cache_dir / "english_tts", concurrency=concurrency))

    cue_pcms = [pcm_map[("en", cue_text)] for _, cue_text in SESSION_CUES]
    out_dir.mkdir(parents=True, exist_ok=True)
    art_cache: dict[str, tuple[bytes, bytes]] = {}
    pack_summaries: list[dict] = []
    total_bytes = 0

    with zipfile.ZipFile(openmoji_zip) as zf:
        for cat in selected_cats:
            title_zh_w, title_zh_bits = render_zh_bitmap(cat.title_zh, TITLE_ZH_W, TITLE_ZH_H)
            cover_hero, cover_card = render_art_pair(cat.cover_art, zf, art_cache)
            word_inputs: list[KepWordInput] = []
            for w in cat.words:
                hero_bits, card_bits = render_art_pair(w.art, zf, art_cache)
                zh_w, zh_bits = render_zh_bitmap(w.word_zh, WORD_ZH_W, WORD_ZH_H)
                word_inputs.append(
                    KepWordInput(
                        word_en=w.word_en,
                        sub_en=w.sub_en,
                        zh_w=zh_w,
                        hero_bits=hero_bits,
                        card_bits=card_bits,
                        zh_bits=zh_bits,
                        en_pcm16=pcm_map[("en", w.spoken_en())],
                        zh_pcm16=pcm_map[("zh", w.word_zh)],
                        quiz_pcm16=pcm_map[("en", w.spoken_quiz())],
                    )
                )

            kep_bytes = build_kep_pack(
                category_order=cat.order,
                slug=cat.slug,
                title_en=cat.title_en,
                title_zh_w=title_zh_w,
                title_zh_bits=title_zh_bits,
                cover_hero_bits=cover_hero,
                cover_card_bits=cover_card,
                intro_pcm16=pcm_map[("en", cat.intro_en)],
                cue_pcm16s=cue_pcms,
                words=word_inputs,
                audio_codec=CODEC_IMA_ADPCM,
                revision=2,
            )
            # Round-trip self-verify every generated pack!
            parsed = parse_kep_pack(kep_bytes, verify_payloads=True)
            assert parsed["word_count"] == len(cat.words)
            kep_path = out_dir / f"{cat.pack_id}.kep"
            kep_path.write_bytes(kep_bytes)
            total_bytes += len(kep_bytes)
            pack_summaries.append(
                {
                    "order": cat.order,
                    "pack_id": cat.pack_id,
                    "file": kep_path.name,
                    "slug": cat.slug,
                    "title_en": cat.title_en,
                    "title_zh": cat.title_zh,
                    "words": len(cat.words),
                    "units": len(cat.words) // 10,
                    "bytes": len(kep_bytes),
                    "sample_words": [w.word_en for w in cat.words[:10]],
                }
            )
            print(
                f"  Built {kep_path.name:24s} ({len(cat.words):2d} words, {len(cat.words)//10} units, "
                f"{len(kep_bytes)/1024/1024:.2f} MB)",
                flush=True,
            )

    manifest_path = out_dir / "english_500_manifest.json"
    if only and manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        by_id = {p["pack_id"]: p for p in existing.get("packs", [])}
        for p in pack_summaries:
            by_id[p["pack_id"]] = p
        merged_packs = sorted(by_id.values(), key=lambda p: p["order"])
        manifest = {
            "format": "KEP1",
            "codec": "IMA_ADPCM_24K_MONO",
            "categories": len(merged_packs),
            "units": sum(p["units"] for p in merged_packs),
            "words": sum(p["words"] for p in merged_packs),
            "total_bytes": sum(p["bytes"] for p in merged_packs),
            "packs": merged_packs,
        }
    else:
        manifest = {
            "format": "KEP1",
            "codec": "IMA_ADPCM_24K_MONO",
            "categories": len(selected_cats),
            "units": sum(p["units"] for p in pack_summaries),
            "words": sum(p["words"] for p in pack_summaries),
            "total_bytes": total_bytes,
            "packs": pack_summaries,
        }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Done! {len(selected_cats)} pack(s) built ({manifest['units']} units, {manifest['words']} words, "
        f"{manifest['total_bytes']/1024/1024:.2f} MB total) -> {out_dir}",
        flush=True,
    )

    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
        # Export sample audition WAVs (2 words per category + intro) + full manifest
        wav_entries = []
        for cat in selected_cats:
            for w in cat.words[:2]:
                stem = re.sub(r"[^a-z0-9]+", "_", w.word_en.lower()).strip("_")
                en_name = f"{cat.pack_id}_{stem}_en.wav"
                zh_name = f"{cat.pack_id}_{stem}_zh.wav"
                _write_pcm16_wav(preview_dir / en_name, pcm_map[("en", w.spoken_en())])
                _write_pcm16_wav(preview_dir / zh_name, pcm_map[("zh", w.word_zh)])
                wav_entries.append(
                    {
                        "category": cat.title_zh,
                        "title_en": cat.title_en,
                        "word_en": w.word_en,
                        "word_zh": w.word_zh,
                        "sub_en": w.sub_en,
                        "en_wav": en_name,
                        "zh_wav": zh_name,
                    }
                )
        (preview_dir / "english_500_manifest.json").write_text(
            json.dumps({**manifest, "audition_samples": wav_entries}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "build" / "english_packs")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "build" / "cache")
    parser.add_argument("--preview-dir", type=Path, default=None)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument(
        "--only",
        nargs="+",
        default=None,
        help="Optional pack_id(s) or slug(s) to rebuild (e.g. --only 01_animals 02_fruits_veg)",
    )
    args = parser.parse_args()

    openmoji_zip = ensure_openmoji_zip(args.cache_dir / "openmoji-svg-black.zip")
    build_all_packs(
        out_dir=args.out_dir,
        cache_dir=args.cache_dir,
        openmoji_zip=openmoji_zip,
        concurrency=args.concurrency,
        preview_dir=args.preview_dir,
        only=args.only,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
