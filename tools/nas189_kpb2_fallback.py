#!/usr/bin/env python3
"""Read-only offline KPB2 fallback builder for nas189 (V30.1 Phase 4).

Strictly read-only on source picture-book directories, PDFs, and audio files.
Converts an image folder (JPG/PNG/WEBP) or PDF (when pdftoppm is installed) into
800x480 pages, optionally slices 24 kHz mono PCM16 audio via ffmpeg using a
JSON page-start timestamp map, and pushes the compiled book to CT 108 Hub
(`POST /v1/books/build`).

Usage:
  python3 nas189_kpb2_fallback.py --self-test
  python3 nas189_kpb2_fallback.py --input /path/to/book --book-id bear_moon --title "小熊晚安"
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PAGES = 32
DEFAULT_HUB = "http://192.168.1.110:8780"
_SLUG_RE = re.compile(r"[^a-z0-9_-]+")


def sanitize_book_id(raw: str) -> str:
    s = _SLUG_RE.sub("_", (raw or "").strip().lower()).strip("_-")
    if len(s) < 3 or not s[0].isalnum():
        s = "b_" + hashlib.sha256((raw or "book").encode("utf-8")).hexdigest()[:10]
    return s[:63]


def self_test(hub_url: str) -> int:
    ok = True
    try:
        from PIL import Image  # noqa: F401
        print("CHECK_PIL: OK")
    except Exception as err:
        print(f"CHECK_PIL: FAIL ({err})")
        ok = False

    ff = shutil.which("ffmpeg")
    print(f"CHECK_FFMPEG: {'OK ' + ff if ff else 'MISSING'}")
    if not ff:
        ok = False

    pdftoppm = shutil.which("pdftoppm")
    print(f"CHECK_PDFTOPPM: {'OK ' + pdftoppm if pdftoppm else 'OPTIONAL_MISSING'}")

    url = hub_url.rstrip("/") + "/healthz"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=5) as r:
            body = r.read().decode("utf-8", errors="replace").strip()
            print(f"CHECK_HUB: OK {r.status} {body}")
            if r.status != 200:
                ok = False
    except Exception as err:
        print(f"CHECK_HUB: FAIL ({err})")
        ok = False
    return 0 if ok else 1


def _natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def _load_page_images(src: Path, max_pages: int, work_dir: Path) -> list[Path]:
    if src.is_dir():
        imgs = [p for p in src.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
        imgs.sort(key=_natural_key)
        return imgs[:max_pages]
    if src.is_file() and src.suffix.lower() == ".pdf":
        if not shutil.which("pdftoppm"):
            raise RuntimeError("PDF input requires pdftoppm (poppler-utils) on nas189")
        prefix = work_dir / "page"
        subprocess.run(
            ["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", str(max_pages), str(src), str(prefix)],
            check=True,
        )
        imgs = sorted(work_dir.glob("page-*.png"), key=_natural_key)
        return imgs[:max_pages]
    raise RuntimeError(f"Unsupported input path: {src}")


def _encode_jpeg_800x480(img_path: Path) -> str:
    from PIL import Image, ImageOps

    with Image.open(img_path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        fitted = ImageOps.contain(im, (800, 480))
        canvas = Image.new("RGB", (800, 480), (255, 255, 255))
        canvas.paste(fitted, ((800 - fitted.width) // 2, (480 - fitted.height) // 2))
        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=78)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _slice_audio_pcm24k(audio_path: Path, start_ms: int, end_ms: int | None) -> str:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{max(0, start_ms) / 1000.0:.3f}", "-i", str(audio_path)]
    if end_ms is not None and end_ms > start_ms:
        dur_s = min(58.0, (end_ms - start_ms) / 1000.0)
        cmd += ["-t", f"{dur_s:.3f}"]
    else:
        cmd += ["-t", "30.0"]
    cmd += ["-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    pcm = proc.stdout
    if len(pcm) % 2:
        pcm = pcm[:-1]
    return base64.b64encode(pcm).decode("ascii") if pcm else ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only offline KPB2 fallback builder for nas189")
    ap.add_argument("--self-test", action="store_true", help="Check PIL, ffmpeg, and CT 108 reachability")
    ap.add_argument("--input", help="Read-only source directory of images or PDF file")
    ap.add_argument("--book-id", help="Logical book id")
    ap.add_argument("--title", default="", help="Display title")
    ap.add_argument("--audio", default="", help="Optional read-only narration audio file")
    ap.add_argument("--timestamps", default="", help="Optional JSON file mapping page index -> start ms")
    ap.add_argument("--max-pages", type=int, default=16, help="Max pages (1..32)")
    ap.add_argument("--hub-url", default=DEFAULT_HUB, help="CT 108 Hub base URL")
    ap.add_argument("--token-env", default="KID_PET_HUB_TOKEN", help="Env var holding Bearer token")
    ap.add_argument("--dry-run", action="store_true", help="Validate and prepare pages without uploading")
    args = ap.parse_args()

    if args.self_test:
        return self_test(args.hub_url)

    if not args.input or not args.book_id:
        ap.error("--input and --book-id are required unless --self-test is used")

    src = Path(args.input)
    if not src.exists():
        print(f"ERROR: source not found: {src}", file=sys.stderr)
        return 2

    safe_id = sanitize_book_id(args.book_id)
    title = (args.title or src.stem).strip()[:80]
    max_pages = max(1, min(MAX_PAGES, args.max_pages))
    ts_map: dict[int, int] = {}
    if args.timestamps:
        raw_ts = json.loads(Path(args.timestamps).read_text(encoding="utf-8"))
        ts_map = {int(k): int(v) for k, v in raw_ts.items()}

    audio_path = Path(args.audio) if args.audio else None
    with tempfile.TemporaryDirectory(prefix="kpb2_nas_") as tmp:
        img_paths = _load_page_images(src, max_pages, Path(tmp))
        if not img_paths:
            print("ERROR: no readable pages found", file=sys.stderr)
            return 2

        pages = []
        for idx, img_p in enumerate(img_paths):
            page: dict[str, str] = {
                "image_b64": _encode_jpeg_800x480(img_p),
                "text": f"{title} 第{idx + 1}页",
            }
            if audio_path and audio_path.is_file() and idx in ts_map:
                start_ms = ts_map[idx]
                end_ms = ts_map.get(idx + 1)
                pcm_b64 = _slice_audio_pcm24k(audio_path, start_ms, end_ms)
                if pcm_b64:
                    page["pcm_b64"] = pcm_b64
            pages.append(page)

    print(f"PREPARED: book_id={safe_id} title={title} pages={len(pages)}")
    if args.dry_run:
        return 0

    token = os.environ.get(args.token_env, "").strip()
    if not token:
        print(f"ERROR: missing Bearer token in env {args.token_env}", file=sys.stderr)
        return 2

    payload = {
        "book_id": safe_id,
        "title": title,
        "media_type": "PDF" if src.is_file() else "IMAGE_FOLDER",
        "audio_mode": "SINGLE_TRACK" if audio_path else "NONE",
        "page_timestamps": {str(k): v for k, v in ts_map.items()},
        "pages": pages,
        "terminal_id": "nas189",
    }
    req = urllib.request.Request(
        args.hub_url.rstrip("/") + "/v1/books/build",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "X-Pet-Device-Id": "nas189",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=60) as r:
        print(f"HUB_BUILD: {r.status} {r.read().decode('utf-8', errors='replace')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
