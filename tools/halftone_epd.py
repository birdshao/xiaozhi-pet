"""Contour-preserving Atkinson halftone dithering and PackBits RLE for e-Paper sprites.

Shared by:
  - `tools/build_english_media.py` (KEP1 240x192 hero & 144x112 quiz cards)
  - `tools/gen_game_sprites.py` (firmware 120x96 RLE-compressed GameArt/PlayArt icons)
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter


def has_grayscale_shading(gray: np.ndarray) -> bool:
    """Return True if a grayscale image contains genuine midtone shading rather than binary 1-bit art."""
    non_white = gray < 240
    total = int(non_white.sum())
    if total < 32:
        return False
    midtones = (gray >= 35) & (gray <= 220)
    return (int(midtones.sum()) / total) >= 0.08


def atkinson_dither(
    gray: np.ndarray,
    *,
    ink_cut: int = 72,
    paper_cut: int = 238,
    threshold: float = 132.0,
) -> np.ndarray:
    """Edge-preserving Atkinson error-diffusion dithering returning a boolean ink mask (True = ink)."""
    arr = gray.astype(np.float32).copy()
    hh, ww = arr.shape
    out = np.zeros((hh, ww), dtype=bool)
    for y in range(hh):
        for x in range(ww):
            g0 = int(gray[y, x])
            if g0 >= paper_cut:
                out[y, x] = False
                continue
            if g0 <= ink_cut:
                out[y, x] = True
                continue
            v = float(arr[y, x])
            new_v = 0.0 if v < threshold else 255.0
            out[y, x] = new_v == 0.0
            err = (v - new_v) * 0.125
            if x + 1 < ww:
                arr[y, x + 1] += err
            if x + 2 < ww:
                arr[y, x + 2] += err
            if y + 1 < hh:
                if x - 1 >= 0:
                    arr[y + 1, x - 1] += err
                arr[y + 1, x] += err
                if x + 1 < ww:
                    arr[y + 1, x + 1] += err
            if y + 2 < hh:
                arr[y + 2, x] += err
    return out


def fit_gray_into_halftone_mask(
    gray: np.ndarray,
    width: int,
    height: int,
    pad: int = 6,
) -> np.ndarray:
    """Crop, contour-reinforce, aspect-fit, and Atkinson-dither a shaded illustration to 1-bit."""
    ys, xs = np.where(gray < 236)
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

    # Preserve delicate dark ink contours when downscaling so white-furred animals stay crisp.
    min_img = crop.filter(ImageFilter.MinFilter(3))
    a_orig = np.asarray(crop, dtype=np.float32)
    a_min = np.asarray(min_img, dtype=np.float32)
    if width <= 150:
        stroke_w = np.clip((200.0 - a_min) / 140.0, 0.0, 1.0) * 0.52
        ink_cut = 90
    else:
        stroke_w = np.clip((180.0 - a_min) / 140.0, 0.0, 1.0) * 0.24
        ink_cut = 72
    blended = np.clip(a_orig * (1.0 - stroke_w) + a_min * stroke_w, 0, 255).astype(np.uint8)
    crop_proc = Image.fromarray(blended, mode="L")

    resized = crop_proc.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("L", (width, height), 255)
    canvas.paste(resized, ((width - nw) // 2, (height - nh) // 2))

    # Gentle linear contrast normalization keeping paper clean white and ink rich black.
    arr = np.asarray(canvas, dtype=np.float32)
    arr = np.clip((arr - 10.0) * (255.0 / 238.0), 0.0, 255.0).astype(np.uint8)
    return atkinson_dither(arr, ink_cut=ink_cut, paper_cut=238, threshold=132.0)


def pack_1bit_msb(mask: np.ndarray) -> bytes:
    """Pack boolean (H, W) ink mask (W multiple of 8) MSB-first where bit 1 = ink."""
    h, w = mask.shape
    if w % 8 != 0:
        raise ValueError(f"Width must be multiple of 8, got {w}")
    return np.packbits(mask.astype(np.uint8), axis=1, bitorder="big").tobytes()


def encode_packbits(raw: bytes) -> bytes:
    """Encode bytes using standard 1-byte header PackBits RLE (0x80|n-1 = run, n-1 = literal)."""
    out = bytearray()
    n = len(raw)
    i = 0
    while i < n:
        run = 1
        while i + run < n and raw[i + run] == raw[i] and run < 128:
            run += 1
        if run >= 3:
            out.append(0x80 | (run - 1))
            out.append(raw[i])
            i += run
        else:
            lit_start = i
            lit = 0
            while i < n and lit < 128:
                r2 = 1
                while i + r2 < n and raw[i + r2] == raw[i] and r2 < 3:
                    r2 += 1
                if r2 >= 3:
                    break
                i += 1
                lit += 1
            out.append(lit - 1)
            out.extend(raw[lit_start : lit_start + lit])
    return bytes(out)


def decode_packbits(data: bytes, expected_len: int) -> bytes:
    """Decode PackBits RLE stream (used for round-trip verification)."""
    out = bytearray()
    i = 0
    n = len(data)
    while i < n and len(out) < expected_len:
        hdr = data[i]
        i += 1
        if hdr & 0x80:
            count = (hdr & 0x7F) + 1
            val = data[i]
            i += 1
            out.extend([val] * count)
        else:
            count = hdr + 1
            out.extend(data[i : i + count])
            i += count
    if len(out) != expected_len:
        raise ValueError(f"PackBits decoded {len(out)} B != expected {expected_len} B")
    return bytes(out)
