import collections
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ART_SRC = Path(r"C:\Users\bird\.gemini\antigravity\brain\d965af40-5dd4-4459-9cd7-3b67a6d59328")
OUT_DIR = Path(r"C:\Users\bird\.gemini\antigravity\scratch\tuantuan-tv\app\src\main\assets\art")
DRAWABLE_NODPI = Path(r"C:\Users\bird\.gemini\antigravity\scratch\tuantuan-tv\app\src\main\res\drawable-nodpi")
PREVIEW_OUT = ART_SRC / "scratch" / "cat_tuantuan_sheet.jpg"


def find_latest(prefix: str) -> Path:
    matches = sorted(ART_SRC.glob(f"{prefix}_*.jpg"))
    if not matches:
        raise FileNotFoundError(f"Missing generated asset for prefix: {prefix}")
    return matches[-1]


def remove_white_bg_sealed(img: Image.Image, white_thresh: int = 236, chroma_thresh: int = 20) -> Image.Image:
    rgb = img.convert("RGB")
    arr = np.array(rgb, dtype=np.int16)
    h, w, _ = arr.shape

    min_c = arr.min(axis=2)
    max_c = arr.max(axis=2)
    is_bg_raw = (min_c >= white_thresh) & ((max_c - min_c) <= chroma_thresh)

    # 2px contour seal so tiny pencil outline gaps never leak into cream-white kitten fur
    fg_barrier = (~is_bg_raw).astype(np.uint8) * 255
    barrier_img = Image.fromarray(fg_barrier, mode="L").filter(ImageFilter.MaxFilter(5))
    is_bg_candidate = (np.array(barrier_img) == 0)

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

    for _ in range(2):
        padded_b = np.pad(bg_mask, 1, mode="constant", constant_values=True)
        adj = padded_b[:-2, 1:-1] | padded_b[2:, 1:-1] | padded_b[1:-1, :-2] | padded_b[1:-1, 2:]
        bg_mask = bg_mask | (adj & is_bg_raw)

    alpha = np.where(bg_mask, 0, 255).astype(np.uint8)
    padded = np.pad(bg_mask, 1, mode="constant", constant_values=True)
    adj1 = (
        padded[:-2, 1:-1] | padded[2:, 1:-1] | padded[1:-1, :-2] | padded[1:-1, 2:] |
        padded[:-2, :-2] | padded[:-2, 2:] | padded[2:, :-2] | padded[2:, 2:]
    )
    fringe = (~bg_mask) & adj1
    luma = (arr[:, :, 0] * 0.299 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.114)
    fringe_bright = fringe & (luma > 202)
    soft_alpha = np.clip((252.0 - luma) / 50.0 * 255.0, 0, 255).astype(np.uint8)
    alpha = np.where(fringe_bright, np.minimum(alpha, soft_alpha), alpha)

    alpha_smooth = np.array(Image.fromarray(alpha, mode="L").filter(ImageFilter.GaussianBlur(radius=0.6)), dtype=np.uint8)
    alpha_final = np.where(bg_mask, 0, np.where(fringe, alpha_smooth, 255)).astype(np.uint8)

    rgba = np.dstack([arr.astype(np.uint8), alpha_final])
    return Image.fromarray(rgba, mode="RGBA")


def trim_and_center(rgba: Image.Image, target_size: int = 600, margin_ratio: float = 0.05) -> Image.Image:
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


def main():
    poses = ["idle", "happy", "eat", "sleep", "cover_eyes", "listen"]
    processed = {}
    for p in poses:
        src = find_latest(f"cat_tuantuan_{p}")
        im = Image.open(src)
        matted = remove_white_bg_sealed(im)
        final = trim_and_center(matted, 600, 0.05)
        dst = OUT_DIR / f"tuantuan_{p}.png"
        final.save(dst, "PNG", optimize=True)
        processed[p] = final
        print(f"Saved Cat Tuantuan: {dst.name} ({dst.stat().st_size // 1024} KB) <- {src.name}")

    # 重建桌面水彩小猫图标与电视横幅
    bg = Image.open(OUT_DIR / "bg_treehouse_day.jpg").convert("RGBA")
    pet = processed["idle"]
    bw, bh = bg.size
    crop_sq = bg.crop(((bw - bh) // 2, 0, (bw + bh) // 2, bh)).resize((512, 512), Image.LANCZOS)
    pet_sq = pet.resize((370, 370), Image.LANCZOS)
    crop_sq.paste(pet_sq, (71, 88), pet_sq)
    mask = Image.new("L", (512, 512), 0)
    ImageDraw.Draw(mask).rounded_rectangle([12, 12, 500, 500], radius=108, fill=255)
    icon_out = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    icon_out.paste(crop_sq, (0, 0), mask)
    ImageDraw.Draw(icon_out).rounded_rectangle([14, 14, 498, 498], radius=106, outline=(255, 250, 238, 220), width=10)
    icon_out.save(DRAWABLE_NODPI / "ic_launcher_tuantuan.png", "PNG", optimize=True)

    banner = bg.resize((640, 360), Image.LANCZOS)
    pet_b = pet.resize((250, 250), Image.LANCZOS)
    banner.paste(pet_b, (195, 70), pet_b)
    banner.convert("RGB").save(DRAWABLE_NODPI / "tv_banner_tuantuan.png", "PNG", optimize=True)

    # 拼合 3x2 质检图（铺在鼠尾草绿底上直观检验边缘和白毛完整性）
    sheet = Image.new("RGB", (960, 640), (138, 182, 150))
    for i, p in enumerate(poses):
        thumb = processed[p].resize((290, 290), Image.LANCZOS)
        sheet.paste(thumb, (20 + (i % 3) * 310, 20 + (i // 3) * 310), thumb)
    sheet.save(PREVIEW_OUT, "JPEG", quality=88)
    print(f"Saved cat preview sheet: {PREVIEW_OUT}")


if __name__ == "__main__":
    main()
