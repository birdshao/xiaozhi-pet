"""V30.1 Book library index & KPB2 compilation pipeline.

Builds strictly validated KPB2 picture-book binaries (800x480 4-level grey +
1-bit fallback + 24 kHz mono PCM16 audio) from either TV-rendered pages or
prebuilt KPB2 uploads (e.g. nas189 read-only offline fallback), indexes them in
`book_library_index`, and announces readiness on the unified hub SSE broker.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import time
from typing import Any
import zlib

from PIL import Image, ImageFilter, ImageOps

from .db import connect

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools import kpb2  # noqa: E402

MAX_PREBUILT_BYTES = 16 * 1024 * 1024
MAX_BUILD_PAGES = kpb2.MAX_PAGES  # 32
MAX_PAGE_IMAGE_BYTES = 1 * 1024 * 1024
MAX_TTS_BOOK_BYTES = int(4.4 * 1024 * 1024)
MAX_TTS_PAGE_PCM_BYTES = kpb2.SAMPLE_RATE * 2 * 12  # 12 s @ 24 kHz mono PCM16
_SLUG_RE = re.compile(r"[^a-z0-9_-]+")
_GENERIC_PAGE_STUB_RE = re.compile(r"^.{0,80}\s*第\d+页(\s*\[t=\d+s\])?$")
_PAGE_CHIMES_HZ = (523.25, 587.33, 659.25, 783.99, 880.00, 1046.50)


def _build_eink_4grey_palette() -> Image.Image:
    pal = Image.new("P", (1, 1))
    # 4 exact grey stops (0, 85, 170, 255) matching kpb2.grey_levels + 5.65" ED057TC2 panel.
    entries = [0, 0, 0, 85, 85, 85, 170, 170, 170, 255, 255, 255] + [255, 255, 255] * 252
    pal.putpalette(entries)
    return pal


_EINK_4GREY_PALETTE = _build_eink_4grey_palette()


def trim_pcm_with_fade(pcm: bytes, max_bytes: int, fade_ms: int = 80) -> bytes:
    """Ensure even-length PCM16; if truncated at max_bytes, apply a smooth linear fade-out."""
    if not pcm:
        return b""
    limit = max(2, int(max_bytes) - (int(max_bytes) % 2))
    truncated = len(pcm) > limit
    out = pcm[:limit] if truncated else pcm
    if len(out) % 2:
        out = out[:-1]
    if not truncated or len(out) < 4:
        return out
    from array import array

    samples = array("h")
    samples.frombytes(out)
    fade_samples = min(len(samples), max(16, int(kpb2.SAMPLE_RATE * fade_ms / 1000)))
    start = len(samples) - fade_samples
    for i in range(fade_samples):
        scale = (fade_samples - 1 - i) / float(max(1, fade_samples - 1))
        samples[start + i] = int(samples[start + i] * scale)
    return samples.tobytes()


def _is_meaningful_narration(text: str) -> bool:
    clean = re.sub(r"\s*\[t=\d+s\]", "", (text or "").strip()).strip()
    if len(clean) < 6:
        return False
    if _GENERIC_PAGE_STUB_RE.fullmatch(clean):
        return False
    return True


def _synthesize_page_tts(text: str, voice: str = "zh-CN-XiaoyiNeural", timeout_s: float = 8.0) -> bytes | None:
    """Reuse story_studio.synthesize_edge_tts_pcm and bound length cleanly with fade-out."""
    try:
        from . import story_studio
        pcm = story_studio.synthesize_edge_tts_pcm(text, voice=voice, timeout_s=timeout_s)
    except Exception:  # noqa: BLE001 - always fall back to soft chime
        return None
    if not pcm or len(pcm) < 2:
        return None
    pcm = trim_pcm_with_fade(pcm, MAX_TTS_PAGE_PCM_BYTES)
    return pcm if len(pcm) >= 2 else None


def sanitize_book_id(raw_id: str) -> str:
    """Normalize any book identifier into a strict kpb2.BOOK_RE slug."""
    cleaned = _SLUG_RE.sub("_", (raw_id or "").strip().lower()).strip("_-")
    if len(cleaned) < 3 or not cleaned[0].isalnum():
        digest = hashlib.sha256((raw_id or "book").encode("utf-8")).hexdigest()[:10]
        cleaned = f"b_{digest}"
    return cleaned[:63]


def _allocate_content_id(safe_book_id: str) -> int:
    # Deterministic range 30000..59999 avoids story_studio (2000..9999) and factory packs.
    return 30000 + (zlib.crc32(safe_book_id.encode("utf-8")) % 30000)


def _soft_chime_pcm(page_idx: int) -> bytes:
    """Generate a gentle 0.25 s 24 kHz mono PCM16 chime (non-empty for kpb2.parse)."""
    sr = kpb2.SAMPLE_RATE
    n = sr // 4  # 6000 samples = 12000 bytes
    freq = _PAGE_CHIMES_HZ[page_idx % len(_PAGE_CHIMES_HZ)]
    samples = []
    for i in range(n):
        t = i / sr
        env = math.sin(math.pi * i / max(1, n - 1)) * 0.18
        val = math.sin(2.0 * math.pi * freq * t) * env
        samples.append(max(-32767, min(32767, int(val * 32767.0))))
    return struct.pack(f"<{len(samples)}h", *samples)


def _image_bytes_to_frames(raw: bytes) -> tuple[bytes, bytes]:
    """Decode JPEG/PNG/WEBP -> smart 4:3 framing -> autocontrast + outline boost -> 4-grey Floyd-Steinberg."""
    with Image.open(io.BytesIO(raw)) as img:
        img = ImageOps.exif_transpose(img).convert("L")
        w, h = img.size
        target_aspect = kpb2.WIDTH / float(kpb2.HEIGHT)
        src_aspect = w / float(max(1, h))
        aspect_ratio = src_aspect / target_aspect
        if 0.80 <= aspect_ratio <= 1.50:
            canvas = ImageOps.fit(
                img,
                (kpb2.WIDTH, kpb2.HEIGHT),
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
        else:
            fitted = ImageOps.contain(img, (kpb2.WIDTH, kpb2.HEIGHT), method=Image.Resampling.LANCZOS)
            canvas = Image.new("L", (kpb2.WIDTH, kpb2.HEIGHT), color=255)
            ox = (kpb2.WIDTH - fitted.width) // 2
            oy = (kpb2.HEIGHT - fitted.height) // 2
            canvas.paste(fitted, (ox, oy))
        lo, hi = canvas.getextrema()
        if hi > lo:
            enhanced = ImageOps.autocontrast(canvas, cutoff=2)
            enhanced = enhanced.filter(ImageFilter.UnsharpMask(radius=1.2, percent=115, threshold=4))
            quantized = (
                enhanced.convert("RGB")
                .quantize(palette=_EINK_4GREY_PALETTE, dither=Image.Dither.FLOYDSTEINBERG)
                .convert("L")
            )
            lum = quantized.tobytes()
        else:
            lum = canvas.tobytes()
    levels = kpb2.grey_levels(lum)
    return kpb2.mono_dither(levels, kpb2.WIDTH), kpb2.pack_grey(levels)


def _safe_title(title: str, fallback: str) -> str:
    clean = "".join(ch for ch in (title or "").strip() if ord(ch) >= 32 and ch != "\u202e")
    clean = clean[:80].strip()
    return clean or fallback[:80]


def _safe_page_text(text: str, page_no: int, title: str) -> str:
    clean = "".join(ch for ch in (text or "").strip() if ord(ch) >= 32 and ch != "\u202e")
    clean = clean[:280].strip()
    return clean or f"{title} 第{page_no}页"


class BookPipeline:
    def __init__(
        self,
        db_path: str | Path,
        books_dir: str | Path,
        *,
        broker: Any = None,
        clock=time.time,
    ) -> None:
        self.db_path = str(db_path)
        self.books_dir = Path(books_dir)
        self.broker = broker
        self.clock = clock
        self.books_dir.mkdir(parents=True, exist_ok=True)

    def _publish_ready(self, book_id: str, title: str, page_count: int, size_bytes: int) -> None:
        if self.broker is not None and callable(getattr(self.broker, "publish", None)):
            self.broker.publish("book.ready", {
                "book_id": book_id,
                "title": title,
                "page_count": page_count,
                "bytes": size_bytes,
                "download_url": f"/v1/books/{book_id}/kpb2",
            })

    def _write_atomic(self, safe_id: str, blob: bytes) -> Path:
        self.books_dir.mkdir(parents=True, exist_ok=True)
        dest = self.books_dir / f"{safe_id}.kpb"
        tmp = self.books_dir / f".{safe_id}.{os.getpid()}.{time.monotonic_ns()}.tmp"
        tmp.write_bytes(blob)
        os.replace(tmp, dest)
        return dest

    def upsert_index(self, items: list[dict[str, Any]]) -> int:
        now_i = int(self.clock())
        count = 0
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            for raw in items[:200]:
                if not isinstance(raw, dict):
                    continue
                safe_id = sanitize_book_id(str(raw.get("book_id") or ""))
                title = _safe_title(str(raw.get("title") or ""), safe_id)
                category = str(raw.get("category") or "")[:40]
                sub_category = str(raw.get("sub_category") or "")[:40]
                media_type = str(raw.get("media_type") or "IMAGE_FOLDER")[:24]
                audio_mode = str(raw.get("audio_mode") or "NONE")[:24]
                page_count = max(1, min(500, int(raw.get("page_count") or 1)))
                smb_relpath = str(raw.get("smb_relpath") or "")[:240]
                audio_relpath = str(raw.get("audio_relpath") or "")[:240]
                last_page = max(0, int(raw.get("last_page") or 0))
                last_terminal = str(raw.get("last_terminal") or "")[:32]
                ts_json = json.dumps(raw.get("page_timestamps") or {}, separators=(",", ":"))[:2048]
                db.execute(
                    "INSERT INTO book_library_index("
                    "book_id, title, category, sub_category, media_type, audio_mode, page_count, "
                    "smb_relpath, audio_relpath, last_page, last_terminal, page_timestamps_json, updated_at"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(book_id) DO UPDATE SET "
                    "title=excluded.title, category=excluded.category, sub_category=excluded.sub_category, "
                    "media_type=excluded.media_type, audio_mode=excluded.audio_mode, "
                    "page_count=MAX(book_library_index.page_count, excluded.page_count), "
                    "smb_relpath=CASE WHEN excluded.smb_relpath!='' THEN excluded.smb_relpath ELSE book_library_index.smb_relpath END, "
                    "audio_relpath=CASE WHEN excluded.audio_relpath!='' THEN excluded.audio_relpath ELSE book_library_index.audio_relpath END, "
                    "last_page=MAX(book_library_index.last_page, excluded.last_page), "
                    "last_terminal=CASE WHEN excluded.last_terminal!='' THEN excluded.last_terminal ELSE book_library_index.last_terminal END, "
                    "page_timestamps_json=CASE WHEN excluded.page_timestamps_json!='{}' THEN excluded.page_timestamps_json ELSE book_library_index.page_timestamps_json END, "
                    "updated_at=excluded.updated_at",
                    (
                        safe_id, title, category, sub_category, media_type, audio_mode, page_count,
                        smb_relpath, audio_relpath, last_page, last_terminal, ts_json, now_i,
                    ),
                )
                count += 1
            db.commit()
        return count

    def list_index(self, *, limit: int = 50, ready_only: bool = False) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        where = "WHERE kpb2_status='ready'" if ready_only else ""
        with connect(self.db_path) as db:
            rows = db.execute(
                f"SELECT * FROM book_library_index {where} ORDER BY updated_at DESC, book_id ASC LIMIT ?",
                (lim,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["page_timestamps"] = json.loads(d.pop("page_timestamps_json") or "{}")
            except ValueError:
                d["page_timestamps"] = {}
            if d.get("kpb2_status") == "ready":
                d["download_url"] = f"/v1/books/{d['book_id']}/kpb2"
            out.append(d)
        return out

    def build_kpb2_from_pages(
        self,
        book_id: str,
        title: str,
        pages: list[dict[str, Any]],
        *,
        category: str = "",
        sub_category: str = "",
        media_type: str = "PDF",
        audio_mode: str = "NONE",
        last_page: int = 0,
        page_timestamps: dict[str, Any] | None = None,
        terminal_id: str = "tv-aris780d",
        synthesize_tts: bool = True,
        tts_voice: str = "zh-CN-XiaoyiNeural",
    ) -> dict[str, Any]:
        safe_id = sanitize_book_id(book_id)
        if not kpb2.BOOK_RE.fullmatch(safe_id):
            raise ValueError("INVALID_BOOK_ID")
        if not isinstance(pages, list) or not (1 <= len(pages) <= MAX_BUILD_PAGES):
            raise ValueError("INVALID_PAGE_COUNT")

        clean_title = _safe_title(title, safe_id)
        built_pages = []
        est_bytes = 4096
        tts_pages = 0
        for idx, p in enumerate(pages):
            if not isinstance(p, dict):
                raise ValueError(f"INVALID_PAGE_{idx + 1}")
            img_b64 = str(p.get("image_b64") or "").strip()
            if not img_b64:
                raise ValueError(f"MISSING_IMAGE_PAGE_{idx + 1}")
            if "," in img_b64 and img_b64.startswith("data:"):
                img_b64 = img_b64.split(",", 1)[1]
            try:
                img_raw = base64.b64decode(img_b64, validate=True)
            except ValueError as err:
                raise ValueError(f"INVALID_IMAGE_B64_PAGE_{idx + 1}") from err
            if len(img_raw) == 0 or len(img_raw) > MAX_PAGE_IMAGE_BYTES:
                raise ValueError(f"IMAGE_SIZE_INVALID_PAGE_{idx + 1}")

            mono, grey = _image_bytes_to_frames(img_raw)
            page_text = _safe_page_text(str(p.get("text") or ""), idx + 1, clean_title)

            pcm_b64 = str(p.get("pcm_b64") or "").strip()
            if pcm_b64:
                try:
                    pcm = base64.b64decode(pcm_b64, validate=True)
                except ValueError as err:
                    raise ValueError(f"INVALID_PCM_B64_PAGE_{idx + 1}") from err
                if len(pcm) == 0 or (len(pcm) % 2) != 0 or len(pcm) > kpb2.MAX_PAGE_PCM:
                    raise ValueError(f"PCM_SIZE_INVALID_PAGE_{idx + 1}")
            else:
                pcm = None
                if (
                    synthesize_tts
                    and _is_meaningful_narration(page_text)
                    and est_bytes + len(mono) + len(grey) + MAX_TTS_PAGE_PCM_BYTES <= MAX_TTS_BOOK_BYTES
                ):
                    spoken_text = re.sub(r"\s*\[t=\d+s\]", "", page_text).strip()
                    pcm = _synthesize_page_tts(spoken_text, voice=tts_voice, timeout_s=6.0)
                    if pcm is not None:
                        tts_pages += 1
                if pcm is None:
                    pcm = _soft_chime_pcm(idx)

            est_bytes += len(mono) + len(grey) + len(pcm) + 512
            built_pages.append({
                "mono": mono,
                "grey": grey,
                "pcm": pcm,
                "text": page_text,
                "next": 0,
                "action": 0,
                "questions": [],
            })

        book = {
            "title": clean_title,
            "content_id": _allocate_content_id(safe_id),
            "revision": 1,
            "branching": False,
            "interactive": False,
            "series": (0, 0, 0, 0),
            "pages": built_pages,
        }
        blob = kpb2.build(book)
        parsed = kpb2.parse(blob)
        if len(parsed["pages"]) != len(built_pages):
            raise ValueError("KPB2_SELF_CHECK_FAILED")

        sha = hashlib.sha256(blob).hexdigest()
        pkg_id = sha[:16]
        self._write_atomic(safe_id, blob)
        now_i = int(self.clock())
        ts_json = json.dumps(page_timestamps or {}, separators=(",", ":"))[:2048]

        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO book_library_index("
                "book_id, title, category, sub_category, media_type, audio_mode, page_count, "
                "kpb2_package_id, kpb2_status, last_page, last_terminal, page_timestamps_json, updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(book_id) DO UPDATE SET "
                "title=excluded.title, category=excluded.category, sub_category=excluded.sub_category, "
                "media_type=excluded.media_type, audio_mode=excluded.audio_mode, "
                "page_count=excluded.page_count, kpb2_package_id=excluded.kpb2_package_id, "
                "kpb2_status='ready', last_page=MAX(book_library_index.last_page, excluded.last_page), "
                "last_terminal=excluded.last_terminal, "
                "page_timestamps_json=CASE WHEN excluded.page_timestamps_json!='{}' THEN excluded.page_timestamps_json ELSE book_library_index.page_timestamps_json END, "
                "updated_at=excluded.updated_at",
                (
                    safe_id, clean_title, category[:40], sub_category[:40], media_type[:24],
                    audio_mode[:24], len(built_pages), pkg_id, "ready", max(0, int(last_page)),
                    terminal_id[:32], ts_json, now_i,
                ),
            )

        self._publish_ready(safe_id, clean_title, len(built_pages), len(blob))
        return {
            "ok": True,
            "book_id": safe_id,
            "title": clean_title,
            "page_count": len(built_pages),
            "bytes": len(blob),
            "sha256": sha,
            "kpb2_package_id": pkg_id,
            "kpb2_status": "ready",
            "tts_pages": tts_pages,
            "download_url": f"/v1/books/{safe_id}/kpb2",
        }

    def ingest_prebuilt_kpb2(
        self,
        book_id: str,
        title: str,
        blob: bytes,
        *,
        category: str = "",
        sub_category: str = "",
        media_type: str = "PDF",
        audio_mode: str = "SINGLE_TRACK",
        terminal_id: str = "nas189",
    ) -> dict[str, Any]:
        safe_id = sanitize_book_id(book_id)
        if not kpb2.BOOK_RE.fullmatch(safe_id):
            raise ValueError("INVALID_BOOK_ID")
        if not blob or len(blob) > MAX_PREBUILT_BYTES:
            raise ValueError("INVALID_KPB2_SIZE")
        parsed = kpb2.parse(blob)
        clean_title = _safe_title(title or parsed.get("title") or "", safe_id)
        page_count = len(parsed["pages"])
        sha = hashlib.sha256(blob).hexdigest()
        pkg_id = sha[:16]
        self._write_atomic(safe_id, blob)
        now_i = int(self.clock())

        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO book_library_index("
                "book_id, title, category, sub_category, media_type, audio_mode, page_count, "
                "kpb2_package_id, kpb2_status, last_terminal, updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(book_id) DO UPDATE SET "
                "title=excluded.title, page_count=excluded.page_count, "
                "kpb2_package_id=excluded.kpb2_package_id, kpb2_status='ready', "
                "last_terminal=excluded.last_terminal, updated_at=excluded.updated_at",
                (
                    safe_id, clean_title, category[:40], sub_category[:40],
                    media_type[:24], audio_mode[:24], page_count, pkg_id,
                    "ready", terminal_id[:32], now_i,
                ),
            )

        self._publish_ready(safe_id, clean_title, page_count, len(blob))
        return {
            "ok": True,
            "book_id": safe_id,
            "title": clean_title,
            "page_count": page_count,
            "bytes": len(blob),
            "sha256": sha,
            "kpb2_package_id": pkg_id,
            "kpb2_status": "ready",
            "download_url": f"/v1/books/{safe_id}/kpb2",
        }

    def get_kpb2_file(self, book_id: str) -> Path | None:
        if not kpb2.BOOK_RE.fullmatch(book_id or ""):
            return None
        root = self.books_dir.resolve()
        full = (root / f"{book_id}.kpb").resolve()
        if root not in full.parents or not full.is_file():
            return None
        return full

    def delete_book(self, book_id: str) -> bool:
        if not kpb2.BOOK_RE.fullmatch(book_id or ""):
            return False
        removed = False
        root = self.books_dir.resolve()
        full = (root / f"{book_id}.kpb").resolve()
        if root in full.parents and full.is_file():
            try:
                full.unlink()
                removed = True
            except OSError:
                pass
        with connect(self.db_path) as db:
            cur = db.execute("DELETE FROM book_library_index WHERE book_id=?", (book_id,))
            if cur.rowcount > 0:
                removed = True
        return removed
