import collections
import glob
import os
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter

ART_SRC = Path(r"C:\Users\bird\.gemini\antigravity\brain\d965af40-5dd4-4459-9cd7-3b67a6d59328")
OUT_DIR = Path(r"C:\Users\bird\.gemini\antigravity\scratch\tuantuan-tv\app\src\main\assets\art")
OUT_DIR.mkdir(parents=True, exist_ok=True)
PREVIEW_OUT = ART_SRC / "scratch" / "v2_art_contact_sheet.jpg"
PREVIEW_OUT.parent.mkdir(parents=True, exist_ok=True)


def find_latest(prefix: str) -> Path:
    matches = sorted(ART_SRC.glob(f"{prefix}_*.jpg"))
    if not matches:
        raise FileNotFoundError(f"Missing generated asset for prefix: {prefix}")
    return matches[-1]


def remove_white_bg_floodfill(img: Image.Image, white_thresh: int = 236, chroma_thresh: int = 20, close_gaps: bool = True) -> Image.Image:
    """
    Border-seeded flood-fill background removal with optional 2px contour closing
    so tiny gaps in soft watercolor pencil outlines NEVER leak into cream-white bodies!
    """
    rgb = img.convert("RGB")
    arr = np.array(rgb, dtype=np.int16)
    h, w, _ = arr.shape

    min_c = arr.min(axis=2)
    max_c = arr.max(axis=2)
    is_bg_raw = (min_c >= white_thresh) & ((max_c - min_c) <= chroma_thresh)

    if close_gaps:
        # Slightly thicken foreground ink contour by 2px when building BFS barrier so pencil gaps seal
        fg_barrier = (~is_bg_raw).astype(np.uint8) * 255
        barrier_img = Image.fromarray(fg_barrier, mode="L").filter(ImageFilter.MaxFilter(5))
        is_bg_candidate = (np.array(barrier_img) == 0)
    else:
        is_bg_candidate = is_bg_raw

    bg_mask = np.zeros((h, w), dtype=bool)
    q = collections.deque()

    for x in range(w):
        if is_bg_candidate[0, x] and not bg_mask[0, x]:
            bg_mask[0, x] = True
            q.append((0, x))
        if is_bg_candidate[h - 1, x] and not bg_mask[h - 1, x]:
            bg_mask[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_bg_candidate[y, 0] and not bg_mask[y, 0]:
            bg_mask[y, 0] = True
            q.append((y, 0))
        if is_bg_candidate[y, w - 1] and not bg_mask[y, w - 1]:
            bg_mask[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not bg_mask[ny, nx] and is_bg_candidate[ny, nx]:
                bg_mask[ny, nx] = True
                q.append((ny, nx))

    # Expand bg_mask back by 2px into strictly is_bg_raw pixels to undo the 2px barrier halo
    for _ in range(2):
        padded_b = np.pad(bg_mask, 1, mode="constant", constant_values=True)
        adj = padded_b[:-2, 1:-1] | padded_b[2:, 1:-1] | padded_b[1:-1, :-2] | padded_b[1:-1, 2:]
        bg_mask = bg_mask | (adj & is_bg_raw)

    # Build alpha channel: 0 for bg_mask, 255 for foreground
    alpha = np.where(bg_mask, 0, 255).astype(np.uint8)

    # Identify 2px outer fringe adjacent to background to eliminate white JPEG halo cleanly
    padded = np.pad(bg_mask, 1, mode="constant", constant_values=True)
    adj1 = (
        padded[:-2, 1:-1] | padded[2:, 1:-1] | padded[1:-1, :-2] | padded[1:-1, 2:] |
        padded[:-2, :-2] | padded[:-2, 2:] | padded[2:, :-2] | padded[2:, 2:]
    )
    fringe = (~bg_mask) & adj1

    # Soft luminance-based alpha on fringe pixels that are bright/near-white
    luma = (arr[:, :, 0] * 0.299 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.114)
    fringe_bright = fringe & (luma > 200)
    soft_alpha = np.clip((252.0 - luma) / 52.0 * 255.0, 0, 255).astype(np.uint8)
    alpha = np.where(fringe_bright, np.minimum(alpha, soft_alpha), alpha)

    # Slight anti-alias blur on alpha only along edges
    alpha_img = Image.fromarray(alpha, mode="L").filter(ImageFilter.GaussianBlur(radius=0.6))
    alpha_smooth = np.array(alpha_img, dtype=np.uint8)
    # Keep interior solid (do not blur away interior pixels)
    alpha_final = np.where(bg_mask, 0, np.where(fringe, alpha_smooth, 255)).astype(np.uint8)

    rgba = np.dstack([arr.astype(np.uint8), alpha_final])
    return Image.fromarray(rgba, mode="RGBA")


def trim_and_center(rgba: Image.Image, target_size: int, margin_ratio: float = 0.06) -> Image.Image:
    alpha = np.array(rgba)[:, :, 3]
    ys, xs = np.where(alpha > 20)
    if len(xs) == 0:
        return rgba.resize((target_size, target_size), Image.LANCZOS)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    cropped = rgba.crop((x0, y0, x1, y1))

    inner = int(target_size * (1.0 - 2.0 * margin_ratio))
    cw, ch = cropped.size
    scale = min(inner / max(cw, 1), inner / max(ch, 1))
    nw, nh = max(1, int(cw * scale)), max(1, int(ch * scale))
    resized = cropped.resize((nw, nh), Image.LANCZOS)

    canvas = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    canvas.paste(resized, ((target_size - nw) // 2, (target_size - nh) // 2), resized)
    return canvas


def process_backgrounds():
    bg_names = [
        "bg_treehouse_day",
        "bg_treehouse_evening",
        "bg_treehouse_night",
        "bg_bookshelf",
        "bg_care_room",
    ]
    for name in bg_names:
        src = find_latest(name)
        im = Image.open(src).convert("RGB")
        # Crop to exact 16:9 center if aspect differs slightly
        w, h = im.size
        target_ratio = 16.0 / 9.0
        cur_ratio = w / h
        if abs(cur_ratio - target_ratio) > 0.02:
            if cur_ratio > target_ratio:
                nw = int(h * target_ratio)
                x0 = (w - nw) // 2
                im = im.crop((x0, 0, x0 + nw, h))
            else:
                nh = int(w / target_ratio)
                y0 = (h - nh) // 2
                im = im.crop((0, y0, w, y0 + nh))
        im = im.resize((1920, 1080), Image.LANCZOS)
        dst = OUT_DIR / f"{name}.jpg"
        im.save(dst, "JPEG", quality=88, optimize=True)
        print(f"Saved BG: {dst.name} ({dst.stat().st_size // 1024} KB)")


def process_tuantuan_poses():
    poses = [
        "tuantuan_idle",
        "tuantuan_happy",
        "tuantuan_eat",
        "tuantuan_sleep",
        "tuantuan_cover_eyes",
        "tuantuan_listen",
    ]
    out_imgs = {}
    for name in poses:
        src = find_latest(name)
        im = Image.open(src)
        matted = remove_white_bg_floodfill(im, white_thresh=234, chroma_thresh=24)
        final = trim_and_center(matted, target_size=600, margin_ratio=0.05)
        dst = OUT_DIR / f"{name}.png"
        final.save(dst, "PNG", optimize=True)
        out_imgs[name] = final
        print(f"Saved Pose: {dst.name} ({dst.stat().st_size // 1024} KB)")
    return out_imgs


def process_nav_icons():
    src = find_latest("icons_nav_sheet")
    im = Image.open(src)
    w, h = im.size
    hw, hh = w // 2, h // 2
    cells = [
        ("icon_books", (0, 0, hw, hh)),
        ("icon_sport", (hw, 0, w, hh)),
        ("icon_care", (0, hh, hw, h)),
        ("icon_journey", (hw, hh, w, h)),
    ]
    out_imgs = {}
    for name, box in cells:
        crop = im.crop(box)
        matted = remove_white_bg_floodfill(crop, white_thresh=232, chroma_thresh=26)
        final = trim_and_center(matted, target_size=280, margin_ratio=0.06)
        dst = OUT_DIR / f"{name}.png"
        final.save(dst, "PNG", optimize=True)
        out_imgs[name] = final
        print(f"Saved Icon: {dst.name} ({dst.stat().st_size // 1024} KB)")
    return out_imgs


def process_food_icons():
    src = find_latest("foods_sheet")
    im = Image.open(src)
    w, h = im.size
    cw, ch = w // 3, h // 2
    cells = [
        ("food_fish", (0, 0, cw, ch)),
        ("food_milk", (cw, 0, cw * 2, ch)),
        ("food_apple", (cw * 2, 0, w, ch)),
        ("food_carrot", (0, ch, cw, h)),
        ("food_cookie", (cw, ch, cw * 2, h)),
        ("food_onigiri", (cw * 2, ch, w, h)),
    ]
    out_imgs = {}
    for name, box in cells:
        crop = im.crop(box)
        matted = remove_white_bg_floodfill(crop, white_thresh=230, chroma_thresh=28)
        final = trim_and_center(matted, target_size=240, margin_ratio=0.07)
        dst = OUT_DIR / f"{name}.png"
        final.save(dst, "PNG", optimize=True)
        out_imgs[name] = final
        print(f"Saved Food: {dst.name} ({dst.stat().st_size // 1024} KB)")
    return out_imgs


def process_series_covers():
    src = find_latest("series_covers_sheet")
    im = Image.open(src).convert("RGB")
    w, h = im.size
    hw, hh = w // 2, h // 2
    quads = [
        (0, 0, hw, hh),
        (hw, 0, w, hh),
        (0, hh, hw, h),
        (hw, hh, w, h),
    ]
    for i, box in enumerate(quads):
        crop = im.crop(box)
        arr = np.array(crop)
        # Auto-trim any pure white margin rows/cols on all 4 sides + 3px safety inset
        non_white = (arr.min(axis=2) < 238)
        row_ok = non_white.mean(axis=1) > 0.35
        col_ok = non_white.mean(axis=0) > 0.35
        ys = np.where(row_ok)[0]
        xs = np.where(col_ok)[0]
        if len(xs) > 20 and len(ys) > 20:
            x0, x1 = min(int(xs[0]) + 4, crop.width - 10), max(int(xs[-1]) - 3, 10)
            y0, y1 = min(int(ys[0]) + 4, crop.height - 10), max(int(ys[-1]) - 3, 10)
            crop = crop.crop((x0, y0, x1, y1))
        crop = crop.resize((480, 480), Image.LANCZOS)
        dst = OUT_DIR / f"cover_series_{i}.jpg"
        crop.save(dst, "JPEG", quality=88, optimize=True)
        print(f"Saved Series Cover: {dst.name} ({dst.stat().st_size // 1024} KB)")


def build_contact_sheet(poses, icons, foods):
    # Composite preview on meadow & night swatches to inspect matting edge cleanliness!
    sheet = Image.new("RGB", (1500, 920), (242, 232, 214))
    bg_day = Image.open(OUT_DIR / "bg_treehouse_day.jpg").resize((720, 405), Image.LANCZOS)
    bg_night = Image.open(OUT_DIR / "bg_treehouse_night.jpg").resize((720, 405), Image.LANCZOS)

    # Preview Tuantuan idle on day meadow & sleep on night meadow
    day_comp = bg_day.copy()
    idle_s = poses["tuantuan_idle"].resize((210, 210), Image.LANCZOS)
    day_comp.paste(idle_s, (255, 130), idle_s)
    sheet.paste(day_comp, (20, 20))

    night_comp = bg_night.copy()
    sleep_s = poses["tuantuan_sleep"].resize((210, 210), Image.LANCZOS)
    night_comp.paste(sleep_s, (255, 145), sleep_s)
    sheet.paste(night_comp, (760, 20))

    # Row 2: remaining 4 poses on sage green swatch to verify alpha edges
    swatch = Image.new("RGB", (1460, 230), (140, 186, 152))
    for i, k in enumerate(["tuantuan_happy", "tuantuan_eat", "tuantuan_cover_eyes", "tuantuan_listen"]):
        p = poses[k].resize((200, 200), Image.LANCZOS)
        swatch.paste(p, (30 + i * 225, 15), p)
    for i, k in enumerate(["icon_books", "icon_sport", "icon_care", "icon_journey"]):
        ic = icons[k].resize((120, 120), Image.LANCZOS)
        swatch.paste(ic, (950 + (i % 2) * 140, 10 + (i // 2) * 105), ic)
    sheet.paste(swatch, (20, 445))

    # Row 3: 6 foods + 4 series covers
    row3 = Image.new("RGB", (1460, 210), (250, 243, 230))
    for i, k in enumerate(["food_fish", "food_milk", "food_apple", "food_carrot", "food_cookie", "food_onigiri"]):
        fd = foods[k].resize((140, 140), Image.LANCZOS)
        row3.paste(fd, (15 + i * 145, 35), fd)
    for i in range(4):
        cv = Image.open(OUT_DIR / f"cover_series_{i}.jpg").resize((130, 130), Image.LANCZOS)
        row3.paste(cv, (900 + i * 138, 40))
    sheet.paste(row3, (20, 695))

    sheet.save(PREVIEW_OUT, "JPEG", quality=88)
    print(f"Saved contact sheet: {PREVIEW_OUT}")


if __name__ == "__main__":
    process_backgrounds()
    poses = process_tuantuan_poses()
    icons = process_nav_icons()
    foods = process_food_icons()
    process_series_covers()
    build_contact_sheet(poses, icons, foods)
    print("ALL V2.0 WATERCOLOR ART ASSETS PROCESSED SUCCESSFULLY!")
