"""V31 Phase 2: Progressive AI Illustrated Audiobook Studio (Color TV + 4-Grey KPB2).

Generates a 2..6 page illustrated, narrated storybook in two phases:
1. Fast synchronous planning (~2-4s via ``gemini-4-neon``) writes the full
   story script, art style bible, per-page image prompts, and voice casting,
   immediately placing Page 1 (using the child's original drawing/photo when
   provided, or a warm pastel cover) so the TV can open and play at T+0s.
2. Background concurrent pool (3 workers) calls ``gemini-3.1-flash-image``
   (keeping the child's reference image for consistent character style) and
   ``gemini-3.8-flash-tts`` (with seamless ``edge-tts`` / soft-chime fallback),
   publishing ``storybook.page`` SSE events as each page finishes. Once all
   pages finish, packages a strict ``.kpb2`` binary (600x448 4-grey + 24 kHz
   PCM16) into ``BookPipeline`` and emits ``storybook.ready``.
"""
from __future__ import annotations

from array import array
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import json
import logging
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from typing import Any, Callable
import uuid
import wave

from . import book_pipeline, chat_rules

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools import kpb2  # noqa: E402

log = logging.getLogger("pet_learning.progressive_studio")

ALLOWED_VOICES = ("Aoede", "Puck", "Kore", "Charon", "Leda")
DEFAULT_MAX_PAGES = 6
MIN_PAGES = 2
MAX_PAGES = 6
PAGE_IMG_MAX_SIDE = 960


def _sanitize_short(raw: str, max_chars: int) -> str:
    txt = re.sub(r"[\x00-\x1f\x7f<>]", " ", str(raw or ""))
    return re.sub(r"\s+", " ", txt).strip()[:max_chars]


def _pcm16_to_wav_bytes(pcm: bytes, sample_rate: int = kpb2.SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def _wav_bytes_to_pcm24k_mono(audio_bytes: bytes, max_bytes: int | None = None) -> bytes | None:
    """Convert WAV/PCM bytes (any common rate, mono/stereo) to 24 kHz mono PCM16 with fade-out cap."""
    if not audio_bytes:
        return None
    limit_bytes = book_pipeline.MAX_TTS_PAGE_PCM_BYTES if max_bytes is None else int(max_bytes)
    raw_pcm: bytes | None = None
    sr = kpb2.SAMPLE_RATE
    ch = 1
    sw = 2
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            if sw == 2 and ch in (1, 2) and sr >= 8000:
                raw_pcm = wf.readframes(wf.getnframes())
    except Exception:
        raw_pcm = None

    if raw_pcm is None:
        # Fallback decoder for MP3/OGG/non-standard WAV using pre-installed miniaudio.
        try:
            import miniaudio  # type: ignore

            decoded = miniaudio.decode(
                audio_bytes,
                output_format=miniaudio.SampleFormat.SIGNED16,
                nchannels=1,
                sample_rate=kpb2.SAMPLE_RATE,
            )
            pcm = book_pipeline.trim_pcm_with_fade(decoded.samples.tobytes(), limit_bytes)
            return pcm if len(pcm) >= 2 else None
        except Exception:
            return None

    samples = array("h")
    samples.frombytes(raw_pcm[: len(raw_pcm) - (len(raw_pcm) % 2)])
    if ch == 2:
        mono = array("h")
        for i in range(0, len(samples) - 1, 2):
            mono.append((samples[i] + samples[i + 1]) // 2)
        samples = mono

    if sr != kpb2.SAMPLE_RATE and len(samples) > 1:
        ratio = sr / float(kpb2.SAMPLE_RATE)
        out_len = max(1, int(len(samples) / ratio))
        resampled = array("h")
        n_in = len(samples)
        for i in range(out_len):
            pos = i * ratio
            idx = int(pos)
            if idx >= n_in - 1:
                resampled.append(samples[-1])
            else:
                frac = pos - idx
                v = samples[idx] * (1.0 - frac) + samples[idx + 1] * frac
                resampled.append(max(-32768, min(32767, int(v))))
        samples = resampled

    pcm = book_pipeline.trim_pcm_with_fade(samples.tobytes(), limit_bytes)
    return pcm if len(pcm) >= 2 else None


def _reencode_rgb_jpeg(img_bytes: bytes, max_side: int = PAGE_IMG_MAX_SIDE, quality: int = 84) -> bytes | None:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(img_bytes)) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if max(w, h) > max_side:
                scale = max_side / float(max(w, h))
                rgb = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=quality, optimize=True)
            return out.getvalue()
    except Exception:
        return None


def _make_fallback_cover_jpg(title: str, text: str, page_no: int) -> bytes:
    """Warm pastel storybook placeholder JPEG (zero external dependency failure)."""
    palettes = (
        ((255, 244, 219), (242, 169, 107)),
        ((226, 240, 255), (120, 173, 224)),
        ((232, 248, 236), (118, 191, 142)),
        ((246, 233, 255), (171, 134, 214)),
    )
    bg, accent = palettes[(page_no - 1) % len(palettes)]
    try:
        from PIL import Image, ImageDraw, ImageFont

        img = Image.new("RGB", (800, 600), bg)
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([32, 32, 768, 568], radius=36, fill=(255, 252, 246), outline=accent, width=6)
        draw.ellipse([290, 95, 510, 315], fill=accent)
        draw.ellipse([325, 130, 475, 280], fill=bg)
        font_lg = None
        font_sm = None
        for cand in (
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/simhei.ttf",
        ):
            if Path(cand).is_file():
                try:
                    font_lg = ImageFont.truetype(cand, 34)
                    font_sm = ImageFont.truetype(cand, 24)
                    break
                except OSError:
                    continue
        if font_lg is None:
            font_lg = ImageFont.load_default()
            font_sm = font_lg
        draw.text((400, 370), title[:18], fill=(74, 52, 42), font=font_lg, anchor="mm")
        snippet = text[:28] + ("…" if len(text) > 28 else "")
        draw.text((400, 445), snippet, fill=(108, 82, 70), font=font_sm, anchor="mm")
        draw.text((400, 520), f"Page {page_no}", fill=accent, font=font_sm, anchor="mm")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=82)
        return buf.getvalue()
    except Exception:
        # Minimal valid 1x1 JPEG bytes as ultimate fallback
        return base64.b64decode(
            "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="
        )


def _fallback_story_plan(topic: str, protagonist: str, page_count: int) -> dict[str, Any]:
    clean_topic = _sanitize_short(topic, 24) or "星星与月亮"
    hero = _sanitize_short(protagonist, 10) or "团团"
    title = f"{hero}的{clean_topic[:8]}"[:18]
    templates = [
        f"在一个温暖的下午，小橘猫{hero}发现了关于「{clean_topic}」的神奇秘密。",
        f"{hero}背上小书包轻轻出发，一路上小鸟和大树都在为它加油。",
        f"哇，前方出现了一道亮晶晶的光，{hero}好奇地睁大了圆圆的眼睛。",
        f"原来只要用心观察、勇敢尝试，困难就会变成好玩的小游戏。",
        f"{hero}开心地把今天的新发现画下来，打算回家分享给最爱的人。",
        f"夜幕降临，星星眨着眼睛，{hero}抱着甜蜜的回忆准备安心睡觉啦。",
    ]
    pages = []
    for i in range(page_count):
        txt = templates[i % len(templates)]
        pages.append({
            "text": txt,
            "image_prompt": f"Warm children watercolor storybook illustration, cute tiny orange kitten {hero}, theme: {clean_topic}, scene {i + 1}, soft pastel colors, no text",
            "voice_name": ALLOWED_VOICES[i % 2],
        })
    return {
        "title": title,
        "style_bible": f"Soft pastel watercolor children picture book featuring adorable round orange kitten {hero}.",
        "pages": pages,
        "source": "fallback",
    }


class ProgressiveBookStudio:
    """Manages progressive multi-page illustrated audiobook jobs (Color TV + KPB2)."""

    def __init__(
        self,
        db_path: str | Path,
        books_dir: str | Path,
        book_pipeline: Any,
        hub: Any,
        memory_store: Any,
        router_getter: Callable[[], Any],
        *,
        timezone: str = "Asia/Shanghai",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db_path = str(db_path)
        self.root_dir = Path(books_dir).resolve() / "progressive"
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.book_pipeline = book_pipeline
        self.hub = hub
        self.memory_store = memory_store
        self._router_getter = router_getter
        self.timezone = timezone
        self._clock = clock
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="pbook-gen")

    def _router(self) -> Any:
        try:
            return self._router_getter()
        except Exception:  # noqa: BLE001
            return None

    def _book_dir(self, book_id: str) -> Path | None:
        if not kpb2.BOOK_RE.fullmatch(book_id or ""):
            return None
        d = (self.root_dir / book_id).resolve()
        if self.root_dir not in d.parents:
            return None
        return d

    def _write_manifest(self, book_id: str, data: dict[str, Any]) -> None:
        d = self._book_dir(book_id)
        if d is None:
            return
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "manifest.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(d / "manifest.json")

    def get_manifest(self, book_id: str) -> dict[str, Any] | None:
        d = self._book_dir(book_id)
        if d is None:
            return None
        fp = d / "manifest.json"
        if not fp.is_file():
            return None
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def list_books(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.root_dir.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for sub in self.root_dir.iterdir():
            if not sub.is_dir():
                continue
            fp = sub / "manifest.json"
            if not fp.is_file():
                continue
            try:
                items.append(json.loads(fp.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        items.sort(key=lambda x: int(x.get("created_at") or 0), reverse=True)
        return items[: max(1, min(100, int(limit)))]

    def get_page_file(self, book_id: str, page_no: int, kind: str) -> tuple[Path, str] | None:
        d = self._book_dir(book_id)
        if d is None or not (1 <= int(page_no) <= MAX_PAGES):
            return None
        if kind == "image":
            fp = d / f"page_{int(page_no)}.jpg"
            return (fp, "image/jpeg") if fp.is_file() else None
        if kind == "audio":
            fp = d / f"page_{int(page_no)}.wav"
            return (fp, "audio/wav") if fp.is_file() else None
        return None

    def delete_book(self, book_id: str) -> bool:
        d = self._book_dir(book_id)
        if d is None or not d.is_dir():
            return False
        shutil.rmtree(d, ignore_errors=True)
        if self.book_pipeline is not None and callable(getattr(self.book_pipeline, "delete_book", None)):
            try:
                self.book_pipeline.delete_book(book_id)
            except Exception:  # noqa: BLE001
                pass
        return True

    def _plan_story(self, topic: str, protagonist: str, page_count: int) -> dict[str, Any]:
        router = self._router()
        if router is None or not getattr(router, "configured", False):
            return _fallback_story_plan(topic, protagonist, page_count)
        mem_ctx = self.memory_store.format_prompt_context(topic) if self.memory_store is not None else ""
        sys_prompt = (
            f"你是专为3到6岁儿童创作绘本的童书作家。请围绕主题和主角「{protagonist}」创作恰好{page_count}页连贯绘本。"
            "只输出严格JSON（不要解释或代码块）："
            '{"title":"4到16字中文标题","style_bible":"英文统一画风与角色外观描述（必须锁定主角固定特征，例如orange tabby kitten with cream chest, white-tipped tail, warm amber eyes, soft clean pastel background, bold smooth dark ink outlines）",'
            '"pages":[{"text":"每页18到32个汉字的简短温柔朗读文本（约5到8秒可完整读完，绝不拖沓）","image_prompt":"英文插画提示词，居中安全构图、简洁明快背景、强明暗对比，不要出现任何文字","voice_name":"Aoede|Puck|Kore"}]}。'
            "绝不使用Markdown、表情符号、网址或电话。"
            + (f"\n{mem_ctx}" if mem_ctx else "")
        )
        parsed = router.generate_json(
            sys_prompt,
            f"绘本主题：{topic}",
            model=router.fast_model,
            timeout=12.0,
            bucket="agent",
        )
        if not isinstance(parsed, dict) or not isinstance(parsed.get("pages"), list):
            return _fallback_story_plan(topic, protagonist, page_count)

        fb = _fallback_story_plan(topic, protagonist, page_count)
        raw_title = _sanitize_short(str(parsed.get("title") or ""), 20)
        clean_title, _ = chat_rules.check_output(raw_title, truncated=False) if raw_title else (None, "empty")
        title = clean_title or fb["title"]
        style = _sanitize_short(str(parsed.get("style_bible") or ""), 240) or fb["style_bible"]
        pages: list[dict[str, Any]] = []
        raw_pages = parsed["pages"]
        for i in range(page_count):
            rp = raw_pages[i] if i < len(raw_pages) and isinstance(raw_pages[i], dict) else {}
            rtxt = _sanitize_short(str(rp.get("text") or ""), 65)
            ctxt, _ = chat_rules.check_output(rtxt, truncated=False) if rtxt else (None, "empty")
            voice = str(rp.get("voice_name") or "Aoede").strip()
            if voice not in ALLOWED_VOICES:
                voice = "Aoede"
            img_prompt = _sanitize_short(str(rp.get("image_prompt") or ""), 260) or fb["pages"][i]["image_prompt"]
            pages.append({
                "text": ctxt or fb["pages"][i]["text"],
                "image_prompt": img_prompt,
                "voice_name": voice,
            })
        return {"title": title, "style_bible": style, "pages": pages, "source": "neon"}

    def start_book(
        self,
        topic: str,
        *,
        protagonist: str = "团团",
        ref_image_bytes: bytes | None = None,
        ref_mime: str = "image/jpeg",
        source_terminal: str = "tv-aris780d",
        page_count: int = DEFAULT_MAX_PAGES,
        auto_push_board: bool = False,
    ) -> dict[str, Any]:
        clean_topic = _sanitize_short(topic, 80)
        if len(clean_topic) < 2:
            raise ValueError("INVALID_TOPIC")
        if chat_rules.check_input(clean_topic):
            raise ValueError("BLOCKED_TOPIC")
        clean_hero = _sanitize_short(protagonist, 12) or "团团"
        if chat_rules.check_input(clean_hero):
            clean_hero = "团团"
        n_pages = max(MIN_PAGES, min(MAX_PAGES, int(page_count)))

        now_i = int(self._clock())
        book_id = f"ai_{now_i}_{uuid.uuid4().hex[:6]}"
        bdir = self._book_dir(book_id)
        assert bdir is not None
        bdir.mkdir(parents=True, exist_ok=True)

        plan = self._plan_story(clean_topic, clean_hero, n_pages)
        title = plan["title"]
        style_bible = plan["style_bible"]
        planned_pages = plan["pages"]

        # Re-encode optional reference image cleanly and use as instant Page 1 cover!
        cover_jpg: bytes | None = None
        ref_b64: str | None = None
        if ref_image_bytes:
            cover_jpg = _reencode_rgb_jpeg(ref_image_bytes, max_side=800, quality=84)
            if cover_jpg:
                ref_b64 = base64.b64encode(cover_jpg).decode("ascii")
                ref_mime = "image/jpeg"

        first_jpg = cover_jpg or _make_fallback_cover_jpg(title, planned_pages[0]["text"], 1)
        (bdir / "page_1.jpg").write_bytes(first_jpg)

        manifest: dict[str, Any] = {
            "ok": True,
            "book_id": book_id,
            "title": title,
            "topic": clean_topic,
            "protagonist": clean_hero,
            "status": "generating",
            "page_count": n_pages,
            "ready_pages": 1,
            "kpb2_ready": False,
            "kpb2_download_url": "",
            "plan_source": plan["source"],
            "source_terminal": source_terminal[:32],
            "auto_push_board": bool(auto_push_board),
            "created_at": now_i,
            "pages": [
                {
                    "page": i + 1,
                    "text": pg["text"],
                    "voice_name": pg["voice_name"],
                    "image_ready": (i == 0),
                    "audio_ready": False,
                    "image_source": "ref_cover" if (i == 0 and cover_jpg) else ("placeholder" if i == 0 else "pending"),
                    "audio_source": "pending",
                    "image_url": f"/v1/books/progressive/{book_id}/page/{i + 1}/image",
                    "audio_url": f"/v1/books/progressive/{book_id}/page/{i + 1}/audio",
                }
                for i, pg in enumerate(planned_pages)
            ],
        }
        self._write_manifest(book_id, manifest)

        threading.Thread(
            target=self._run_generation_job,
            args=(book_id, title, style_bible, planned_pages, ref_b64, ref_mime, cover_jpg is not None, source_terminal, auto_push_board),
            name=f"pbook-{book_id}",
            daemon=True,
        ).start()
        return manifest

    def _generate_one_page(
        self,
        book_id: str,
        title: str,
        style_bible: str,
        idx: int,
        pg: dict[str, Any],
        ref_b64: str | None,
        ref_mime: str,
        keep_first_cover: bool,
    ) -> dict[str, Any]:
        bdir = self._book_dir(book_id)
        assert bdir is not None
        page_no = idx + 1
        page_text = pg["text"]
        voice = pg["voice_name"]
        router = self._router()

        # 1. Image (keep child's original drawing/photo on Page 1 if supplied)
        img_source = "ref_cover"
        img_path = bdir / f"page_{page_no}.jpg"
        if page_no == 1 and keep_first_cover and img_path.is_file():
            img_bytes = img_path.read_bytes()
        else:
            img_bytes = None
            img_source = "fallback"
            if router is not None and getattr(router, "configured", False):
                full_prompt = (
                    f"{style_bible}. Scene: {pg['image_prompt']}. "
                    "4:3 storybook composition with main subjects framed inside the center 75% safe area, "
                    "airy uncluttered background with clear light-dark separation behind the main character, "
                    "bold smooth dark ink outlines, strictly NO text, NO letters, NO numbers, NO watermark, "
                    "warm kid-friendly picture book illustration."
                )
                res_img = router.generate_image(full_prompt, ref_image_b64=ref_b64, ref_mime=ref_mime, timeout=35.0)
                if res_img:
                    reenc = _reencode_rgb_jpeg(res_img[0], max_side=PAGE_IMG_MAX_SIDE, quality=84)
                    if reenc:
                        img_bytes = reenc
                        img_source = "gemini_image"
            if img_bytes is None:
                img_bytes = _make_fallback_cover_jpg(title, page_text, page_no)
            img_path.write_bytes(img_bytes)

        # 2. Audio (gemini-3.8-flash-tts -> edge-tts -> soft chime)
        audio_source = "chime"
        pcm24: bytes | None = None
        wav_bytes: bytes | None = None
        if router is not None and getattr(router, "configured", False):
            # Pass clean narration only so Gemini TTS never reads instruction prefixes aloud.
            tts_res = router.synthesize_tts(
                page_text,
                voice_name=voice,
                timeout=22.0,
            )
            if tts_res:
                conv = _wav_bytes_to_pcm24k_mono(tts_res[0])
                if conv:
                    pcm24 = conv
                    wav_bytes = _pcm16_to_wav_bytes(conv, kpb2.SAMPLE_RATE)
                    audio_source = "gemini_tts"
        if pcm24 is None:
            edge_pcm = book_pipeline._synthesize_page_tts(page_text, timeout_s=6.0)
            if edge_pcm:
                pcm24 = edge_pcm
                wav_bytes = _pcm16_to_wav_bytes(edge_pcm, kpb2.SAMPLE_RATE)
                audio_source = "edge_tts"
        if pcm24 is None or wav_bytes is None:
            pcm24 = book_pipeline._soft_chime_pcm(idx)
            wav_bytes = _pcm16_to_wav_bytes(pcm24, kpb2.SAMPLE_RATE)
            audio_source = "chime"

        (bdir / f"page_{page_no}.wav").write_bytes(wav_bytes)
        return {
            "page": page_no,
            "idx": idx,
            "img_bytes": img_bytes,
            "pcm24": pcm24,
            "text": page_text,
            "image_source": img_source,
            "audio_source": audio_source,
        }

    def _run_generation_job(
        self,
        book_id: str,
        title: str,
        style_bible: str,
        planned_pages: list[dict[str, Any]],
        ref_b64: str | None,
        ref_mime: str,
        keep_first_cover: bool,
        source_terminal: str,
        auto_push_board: bool,
    ) -> None:
        results_by_idx: dict[int, dict[str, Any]] = {}
        try:
            futures = [
                self._pool.submit(
                    self._generate_one_page,
                    book_id, title, style_bible, idx, pg, ref_b64, ref_mime, keep_first_cover,
                )
                for idx, pg in enumerate(planned_pages)
            ]
            for fut in as_completed(futures):
                r = fut.result()
                results_by_idx[r["idx"]] = r
                with self._lock:
                    cur = self.get_manifest(book_id) or {}
                    pages = cur.get("pages") or []
                    if r["idx"] < len(pages):
                        pages[r["idx"]]["image_ready"] = True
                        pages[r["idx"]]["audio_ready"] = True
                        pages[r["idx"]]["image_source"] = r["image_source"]
                        pages[r["idx"]]["audio_source"] = r["audio_source"]
                    cur["ready_pages"] = sum(1 for p in pages if p.get("image_ready") and p.get("audio_ready"))
                    cur["pages"] = pages
                    self._write_manifest(book_id, cur)
                if self.hub is not None:
                    self.hub.broker.publish("storybook.page", {
                        "book_id": book_id,
                        "page": r["page"],
                        "total_pages": len(planned_pages),
                        "ready_pages": cur.get("ready_pages", 1),
                        "image_url": f"/v1/books/progressive/{book_id}/page/{r['page']}/image",
                        "audio_url": f"/v1/books/progressive/{book_id}/page/{r['page']}/audio",
                        "text": r["text"],
                    })

            kpb_pages = []
            for idx in range(len(planned_pages)):
                r = results_by_idx[idx]
                kpb_pages.append({
                    "image_b64": base64.b64encode(r["img_bytes"]).decode("ascii"),
                    "pcm_b64": base64.b64encode(r["pcm24"]).decode("ascii"),
                    "text": r["text"],
                })
            kpb_res = self.book_pipeline.build_kpb2_from_pages(
                book_id,
                title,
                kpb_pages,
                category="AI绘本",
                media_type="AI_BOOK",
                audio_mode="EMBEDDED",
                terminal_id=source_terminal,
                synthesize_tts=False,
            )
            with self._lock:
                cur = self.get_manifest(book_id) or {}
                cur["status"] = "ready"
                cur["ready_pages"] = len(planned_pages)
                cur["kpb2_ready"] = True
                cur["kpb2_bytes"] = int(kpb_res.get("bytes") or 0)
                cur["kpb2_download_url"] = f"/v1/books/{book_id}/kpb2"
                self._write_manifest(book_id, cur)
            if self.hub is not None:
                self.hub.broker.publish("storybook.ready", {
                    "book_id": book_id,
                    "title": title,
                    "page_count": len(planned_pages),
                    "kpb2_bytes": int(kpb_res.get("bytes") or 0),
                    "download_url": f"/v1/books/{book_id}/kpb2",
                })
                if auto_push_board:
                    self.hub.dispatch_handoff(
                        source_terminal,
                        "board_565",
                        "book",
                        {"book_id": book_id, "title": title, "page": 1},
                    )
            if self.memory_store is not None:
                self.memory_store.record_episode_async(
                    source_terminal,
                    "storybook",
                    f"创作了AI有声绘本《{title}》（{len(planned_pages)}页）",
                )
        except Exception as err:  # noqa: BLE001 - preserve failure status for UI polling
            log.warning("progressive_book error=%s book=%s", type(err).__name__, book_id)
            with self._lock:
                cur = self.get_manifest(book_id) or {}
                cur["status"] = "error"
                cur["error"] = type(err).__name__
                self._write_manifest(book_id, cur)
