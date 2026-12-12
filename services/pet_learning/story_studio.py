"""AI Custom Picture Book Studio (V16 Phase 3): child-safe 6-page KPB2 generator.

Takes a parent's topic prompt (plus optional protagonist name and habit/moral),
validates inputs strictly through ``chat_rules``, drafts a warm 6-page story via
the configured chat provider (with a deterministic offline fallback template),
validates the title and every page through ``chat_rules.check_output``, renders
800x480 4-level grayscale illustrations (Pillow when installed, fast pure-Python
canvas fallback otherwise) and 24 kHz mono PCM16 music-box chimes, packages a
strictly verified KPB2 binary, imports/approves it in ``ContentCatalog``, and
assigns it to the target device via ``Distribution`` (which triggers
``SYNC_CONTENT``).
"""
from __future__ import annotations

from array import array
import asyncio
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
from typing import Any, Callable
import unicodedata

from . import chat_rules
from .content import ContentCatalog, ContentError, REQUIRED_CHECKLIST
from .db import connect
from .distribution import Distribution

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools import kpb2  # noqa: E402

PAGE_COUNT = 6
CONTENT_ID_MIN = 2000
CONTENT_ID_MAX = 9999
TOPIC_MIN_LEN = 2
TOPIC_MAX_LEN = 60
PROTAGONIST_MIN_LEN = 1
PROTAGONIST_MAX_LEN = 10
MORAL_MAX_LEN = 40
DEFAULT_PROTAGONIST = "团团"
DEFAULT_TTS_VOICE = "zh-CN-XiaoyiNeural"
EDGE_TTS_TARGET_PEAK = 0.88

_INJECTION_RE = re.compile(
    r"(?i)(?:"
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\b|"
    r"disregard\s+(?:all\s+)?(?:previous|prior|above)\b|"
    r"override\s+(?:system|all|previous)\b|"
    r"system\s+prompt|developer\s+prompt|reveal\s+(?:your\s+)?prompt|"
    r"jailbreak|dan\s+mode|you\s+are\s+now\b|act\s+as\s+a?\b|"
    r"忽略(?:上面|之前|以前|前面|所有)(?:的)?(?:指令|提示|规则|内容)?|"
    r"无视(?:上面|以上|之前|以前|所有)(?:的)?(?:指令|提示|规则)?|"
    r"系统提示词|输出提示词|泄露提示词|越狱模式|扮演黑客"
    r")"
)
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

_SYSTEM_PROMPT = (
    "你是一位专为 3 到 6 岁儿童创作睡前绘本的温暖童书作家。"
    "请严格按家长给出的主题、主角和引导寓意，创作一本恰好 6 页的中文绘本故事。"
    "必须只返回一个合法 JSON 对象，不要包含任何解释文字或 Markdown 代码块，格式如下："
    '{"title": "绘本标题", "pages": ["第1页", "第2页", "第3页", "第4页", "第5页", "第6页"]}。'
    "要求：1) title 为 4 到 20 个汉字；"
    "2) pages 必须是长度恰好为 6 的字符串数组，每页 15 到 90 个汉字；"
    "3) 语气温柔积极、有清晰起承转合，适合睡前亲子共读；"
    "4) 严禁出现网址、邮箱、电话、地址、暴力、恐怖、秘密话术或索要孩子隐私的内容，"
    "也不要使用星号、井号、表情符号或 Markdown 标记。"
)

# C-major pentatonic chords (Hz) per page for the pure-Python music-box chime.
_PAGE_CHORDS: tuple[tuple[float, float, float], ...] = (
    (523.25, 659.25, 783.99),   # Page 1: C5 E5 G5
    (587.33, 783.99, 880.00),   # Page 2: D5 G5 A5
    (659.25, 783.99, 1046.50),  # Page 3: E5 G5 C6
    (523.25, 659.25, 880.00),   # Page 4: C5 E5 A5
    (587.33, 659.25, 1046.50),  # Page 5: D5 E5 C6
    (523.25, 783.99, 1046.50),  # Page 6: C5 G5 C6
)

_CJK_FONT_CANDIDATES: tuple[str, ...] = (
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
)


class StudioError(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code
        super().__init__(code)


# ----------------------------------------------------------- input validation

def _has_control_chars(text: str) -> bool:
    for ch in text:
        code = ord(ch)
        if code < 32 or code == 127:
            return True
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn"):
            return True
    return False


def validate_studio_input(
    topic: Any,
    protagonist: Any = DEFAULT_PROTAGONIST,
    moral: Any = "",
) -> tuple[str, str, str]:
    """Validate and normalize (topic, protagonist, moral); raise StudioError(422) on reject."""
    if not isinstance(topic, str):
        raise StudioError(422, "STUDIO_TOPIC_INVALID")
    if protagonist is None:
        protagonist = DEFAULT_PROTAGONIST
    elif not isinstance(protagonist, str):
        raise StudioError(422, "STUDIO_TOPIC_INVALID")
    if moral is None:
        moral = ""
    elif not isinstance(moral, str):
        raise StudioError(422, "STUDIO_TOPIC_INVALID")

    for raw in (topic, protagonist, moral):
        if _has_control_chars(raw):
            raise StudioError(422, "STUDIO_TOPIC_INVALID")

    clean_topic = topic.strip()
    clean_protagonist = protagonist.strip() or DEFAULT_PROTAGONIST
    clean_moral = moral.strip()

    if not (TOPIC_MIN_LEN <= len(clean_topic) <= TOPIC_MAX_LEN):
        raise StudioError(422, "STUDIO_TOPIC_INVALID")
    if not (PROTAGONIST_MIN_LEN <= len(clean_protagonist) <= PROTAGONIST_MAX_LEN):
        raise StudioError(422, "STUDIO_TOPIC_INVALID")
    if len(clean_moral) > MORAL_MAX_LEN:
        raise StudioError(422, "STUDIO_TOPIC_INVALID")

    combined = f"{clean_topic} {clean_protagonist} {clean_moral}"
    for text in (clean_topic, clean_protagonist, clean_moral, combined):
        if not text:
            continue
        if _INJECTION_RE.search(text):
            raise StudioError(422, "STUDIO_TOPIC_INVALID")
        if chat_rules.check_input(text) is not None:
            raise StudioError(422, "STUDIO_TOPIC_INVALID")

    return clean_topic, clean_protagonist, clean_moral


# ----------------------------------------------------------- story drafting

def _template_story(topic: str, protagonist: str, moral: str) -> tuple[str, list[str]]:
    """Deterministic, warm, child-safe 6-page story template."""
    short_topic = topic if len(topic) <= 22 else topic[:22]
    if topic.startswith(protagonist):
        title = f"{short_topic}小故事"
    else:
        title = f"{protagonist}与{short_topic}"
    if len(title) > 28:
        title = title[:28]

    p1 = f"清晨的阳光照进窗台，{protagonist}伸了个大大的懒腰，今天要开启一场关于「{topic}」的小旅程。"
    if len(p1) > 90:
        p1 = f"清晨阳光洒进来，{protagonist}满心欢喜，准备开启「{topic}」的小旅程。"
    p2 = (
        f"{protagonist}背上小书包走出家门，微风轻轻吹过，"
        f"路边的小花和小云朵都在微笑着向{protagonist}打招呼。"
    )
    p3 = (
        f"路上遇到了一点小考验，{protagonist}没有着急，而是深吸一口气，"
        f"静静思考关于「{short_topic}」的好办法。"
    )
    if moral:
        p4 = (
            f"好朋友小云朵轻声提醒：{moral}。"
            f"{protagonist}点点头，一步一步耐心地认真试着去做。"
        )
    else:
        p4 = (
            f"好朋友小云朵轻轻为{protagonist}加油，"
            f"{protagonist}鼓起勇气一步一步尝试，心里变得越来越踏实。"
        )
    p5 = (
        f"哇，真的做到啦！{protagonist}开心地拍拍小手，"
        f"原来关于「{short_topic}」的快乐就藏在勇敢尝试里。"
    )
    if moral:
        p6 = (
            f"夜幕降临，小星星眨眨眼。{protagonist}牢牢记住「{moral}」，"
            f"带着甜甜的微笑进入温暖的梦乡。"
        )
    else:
        p6 = (
            f"夜幕降临，小星星眨眨眼。{protagonist}把今天「{short_topic}」的美好收获"
            f"珍藏在心里，甜甜地进入梦乡。"
        )
    return title, [p1, p2, p3, p4, p5, p6]


def _extract_json_story(raw_text: str) -> tuple[str, list[str]] | None:
    """Parse strict JSON story payload, stripping optional markdown code fences."""
    text = raw_text.strip()
    if not text:
        return None
    fenced = _CODE_FENCE_RE.match(text)
    if fenced:
        text = fenced.group(1).strip()
    data: Any = None
    try:
        data = json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(text[start:end + 1])
            except ValueError:
                return None
        else:
            return None
    if not isinstance(data, dict):
        return None
    title = data.get("title")
    pages = data.get("pages")
    if not isinstance(title, str) or not isinstance(pages, list) or len(pages) != PAGE_COUNT:
        return None
    if not all(isinstance(p, str) for p in pages):
        return None
    return title, list(pages)


def _sanitize_text(text: str, *, min_len: int, max_len: int, max_bytes: int) -> str | None:
    """Run Safety Gate 2 (`chat_rules.check_output` + KPB2 text constraints)."""
    cleaned, reason = chat_rules.check_output(text)
    if reason is not None or not cleaned:
        return None
    cleaned = cleaned.replace("\u00b7", " ").strip()
    if not (min_len <= len(cleaned) <= max_len):
        return None
    if len(cleaned.encode("utf-8")) > max_bytes:
        return None
    if _has_control_chars(cleaned):
        return None
    return cleaned


def _draft_story(
    topic: str,
    protagonist: str,
    moral: str,
    provider: Any,
) -> tuple[str, list[str], bool]:
    """Draft and safety-verify a 6-page story; returns (title, pages, used_llm)."""
    tpl_title, tpl_pages = _template_story(topic, protagonist, moral)
    safe_tpl_title = _sanitize_text(tpl_title, min_len=2, max_len=60, max_bytes=kpb2.MAX_TITLE_BYTES)
    safe_tpl_pages = [
        _sanitize_text(p, min_len=10, max_len=120, max_bytes=kpb2.MAX_PAGE_TEXT_BYTES)
        for p in tpl_pages
    ]
    if safe_tpl_title is None or any(p is None for p in safe_tpl_pages):
        raise StudioError(422, "STUDIO_OUTPUT_UNSAFE")

    llm_story: tuple[str, list[str]] | None = None
    if provider is not None and getattr(provider, "configured", False):
        user_lines = [f"主题：{topic}", f"主角：{protagonist}"]
        if moral:
            user_lines.append(f"引导小习惯或寓意：{moral}")
        user_lines.append("请直接输出 6 页绘本 JSON。")
        try:
            reply = provider.complete(_SYSTEM_PROMPT, "\n".join(user_lines), tools=[])
        except Exception:
            reply = None
        if reply is not None and getattr(reply, "filtered", None) is None and getattr(reply, "text", None):
            llm_story = _extract_json_story(reply.text)

    if llm_story is None:
        return safe_tpl_title, [p for p in safe_tpl_pages if p is not None], False

    raw_title, raw_pages = llm_story
    final_title = _sanitize_text(raw_title, min_len=2, max_len=40, max_bytes=kpb2.MAX_TITLE_BYTES)
    used_any_llm = final_title is not None
    if final_title is None:
        final_title = safe_tpl_title

    final_pages: list[str] = []
    for idx, raw_page in enumerate(raw_pages):
        safe_page = _sanitize_text(raw_page, min_len=10, max_len=110, max_bytes=kpb2.MAX_PAGE_TEXT_BYTES)
        if safe_page is not None:
            final_pages.append(safe_page)
            used_any_llm = True
        else:
            fallback = safe_tpl_pages[idx]
            assert fallback is not None
            final_pages.append(fallback)

    return final_title, final_pages, used_any_llm


# ----------------------------------------------------------- audio synthesis

def _offline_tts_forced() -> bool:
    return os.environ.get("KID_PET_STUDIO_OFFLINE_TTS", "").strip().lower() in ("1", "true", "yes")


def synthesize_edge_tts_pcm(
    text: str,
    voice: str = DEFAULT_TTS_VOICE,
    *,
    timeout_s: float = 12.0,
) -> bytes | None:
    """Synthesize Mandarin narration via EdgeTTS -> 24 kHz mono PCM16 bytes.

    Returns ``None`` cleanly when offline mode is requested, optional libraries
    (``edge_tts`` / ``miniaudio``) are not installed, or any network/timeout/
    decode error occurs so the studio can fall back to the built-in chime.
    """
    if _offline_tts_forced():
        return None
    if not isinstance(text, str):
        return None
    clean_text = text.strip()
    if not clean_text:
        return None
    selected_voice = voice.strip() if isinstance(voice, str) and voice.strip() else DEFAULT_TTS_VOICE

    try:
        import edge_tts  # type: ignore[import-not-found]
        import miniaudio  # type: ignore[import-not-found]
    except ImportError:
        return None

    effective_timeout = max(0.05, float(timeout_s))
    result_box: dict[str, bytes | None] = {"mp3": None}

    async def _collect_mp3() -> bytes:
        comm = edge_tts.Communicate(clean_text, selected_voice)
        buf = bytearray()
        async for chunk in comm.stream():
            if isinstance(chunk, dict) and chunk.get("type") == "audio":
                data = chunk.get("data")
                if data:
                    buf.extend(data)
        return bytes(buf)

    def _worker() -> None:
        async def _run_bounded() -> bytes:
            return await asyncio.wait_for(_collect_mp3(), timeout=effective_timeout)

        try:
            result_box["mp3"] = asyncio.run(_run_bounded())
        except Exception:
            result_box["mp3"] = None

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    thread.join(timeout=effective_timeout + 1.0)
    if thread.is_alive():
        return None

    mp3_bytes = result_box.get("mp3")
    if not mp3_bytes:
        return None

    try:
        decoded = miniaudio.decode(
            mp3_bytes,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=kpb2.SAMPLE_RATE,
        )
        raw_samples = getattr(decoded, "samples", None)
        if raw_samples is None:
            return None
        if isinstance(raw_samples, array) and raw_samples.typecode == "h":
            samples = array("h", raw_samples)
        elif isinstance(raw_samples, (bytes, bytearray, memoryview)):
            raw_b = bytes(raw_samples)
            if len(raw_b) % 2 != 0:
                raw_b = raw_b[:-1]
            samples = array("h")
            samples.frombytes(raw_b)
            if sys.byteorder != "little":
                samples.byteswap()
        else:
            samples = array("h", raw_samples)

        max_samples = kpb2.MAX_PAGE_PCM // 2
        if len(samples) > max_samples:
            samples = samples[:max_samples]
        if not samples:
            return None

        # Gentle peak normalization to target 0.88 full-scale
        peak = max(abs(min(samples)), abs(max(samples)))
        if peak > 0:
            target = 32767.0 * EDGE_TTS_TARGET_PEAK
            scale = target / float(peak)
            if abs(scale - 1.0) > 0.005:
                for i, s in enumerate(samples):
                    v = int(round(s * scale))
                    if v > 32767:
                        v = 32767
                    elif v < -32768:
                        v = -32768
                    samples[i] = v

        if sys.byteorder != "little":
            samples.byteswap()
        pcm = samples.tobytes()
        if len(pcm) > kpb2.MAX_PAGE_PCM:
            pcm = pcm[:kpb2.MAX_PAGE_PCM]
        if len(pcm) % 2 != 0:
            pcm = pcm[:-1]
        if len(pcm) < 2:
            return None
        return pcm
    except Exception:
        return None


@lru_cache(maxsize=8)
def _default_page_chime(page_index: int) -> bytes:
    """Pure-Python gentle pentatonic music-box chime (~1.0 s, 24 kHz mono PCM16)."""
    sample_rate = kpb2.SAMPLE_RATE
    total_samples = sample_rate  # 1.0 s -> 48,000 bytes
    chord = _PAGE_CHORDS[page_index % len(_PAGE_CHORDS)]

    # Build a 4096-entry sine lookup table for fast pure-Python synthesis.
    lut_size = 4096
    lut_mask = lut_size - 1
    two_pi = 2.0 * math.pi
    sin_lut = [math.sin(two_pi * i / lut_size) for i in range(lut_size)]

    note_starts = (0, 3600, 7200)
    steps = tuple(freq * lut_size / sample_rate for freq in chord)
    out = array("h", [0]) * total_samples

    # Precompute single-note attack/decay envelope (avoids calling math.exp inside 3-voice loop).
    env_lut = [
        (dt / 240.0) if dt < 240 else math.exp(-(dt - 240) / 8800.0)
        for dt in range(total_samples)
    ]

    # Pre-scale amplitudes so overlapping 3-note chords stay gentle and never clip.
    base_amp = 4600.0
    s0, s1, s2 = note_starts
    st0, st1, st2 = steps
    for i in range(total_samples):
        e0 = env_lut[i - s0]
        p0 = int((i - s0) * st0) & lut_mask
        val = e0 * (0.82 * sin_lut[p0] + 0.18 * sin_lut[(p0 + p0) & lut_mask])
        if i >= s1:
            dt1 = i - s1
            p1 = int(dt1 * st1) & lut_mask
            val += env_lut[dt1] * (0.82 * sin_lut[p1] + 0.18 * sin_lut[(p1 + p1) & lut_mask])
            if i >= s2:
                dt2 = i - s2
                p2 = int(dt2 * st2) & lut_mask
                val += env_lut[dt2] * (0.82 * sin_lut[p2] + 0.18 * sin_lut[(p2 + p2) & lut_mask])
        # Gentle tail fade-out over the last 30 ms to prevent clicks
        if i > total_samples - 720:
            val *= (total_samples - i) / 720.0
        sample = int(val * base_amp)
        if sample > 32767:
            sample = 32767
        elif sample < -32768:
            sample = -32768
        out[i] = sample

    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def _render_page_chime_pcm(page_num: int) -> bytes:
    """Return 24 kHz mono PCM16 fallback music-box chime for 1-based ``page_num``."""
    return _default_page_chime(max(0, int(page_num) - 1))


# ----------------------------------------------------------- illustration rendering

def _find_cjk_font_path() -> str | None:
    for candidate in _CJK_FONT_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    return None


def _wrap_text(text: str, max_chars_per_line: int, max_lines: int = 3) -> list[str]:
    lines: list[str] = []
    remaining = text.strip()
    while remaining and len(lines) < max_lines:
        if len(remaining) <= max_chars_per_line:
            lines.append(remaining)
            break
        lines.append(remaining[:max_chars_per_line])
        remaining = remaining[max_chars_per_line:]
    return lines


def _wrap_text_measured(
    draw: Any,
    text: str,
    font: Any,
    max_width: int,
    max_lines: int = 3,
) -> tuple[list[str], bool]:
    """Wrap ``text`` by pixel width for ``font``; return ``(lines, truncated)``."""
    clean = text.strip()
    if not clean:
        return [], False
    lines: list[str] = []
    current = ""
    idx = 0
    n = len(clean)
    while idx < n and len(lines) < max_lines:
        ch = clean[idx]
        candidate = current + ch
        if draw.textlength(candidate, font=font) <= max_width or not current:
            current = candidate
            idx += 1
        else:
            lines.append(current)
            current = ""
    if current and len(lines) < max_lines:
        lines.append(current)
    truncated = idx < n
    return lines, truncated


def _draw_star(
    draw: Any,
    cx: int,
    cy: int,
    r_outer: int,
    r_inner: int,
    *,
    fill: int = 170,
    outline: int = 0,
) -> None:
    pts = []
    for k in range(10):
        ang = math.radians(-90 + k * 36)
        rad = r_outer if k % 2 == 0 else r_inner
        pts.append((cx + int(round(rad * math.cos(ang))), cy + int(round(rad * math.sin(ang)))))
    draw.polygon(pts, fill=fill, outline=outline)


def _draw_sparkle(draw: Any, cx: int, cy: int, size: int, *, fill: int = 0) -> None:
    inner = max(2, size // 3)
    pts = [
        (cx, cy - size),
        (cx + inner, cy - inner),
        (cx + size, cy),
        (cx + inner, cy + inner),
        (cx, cy + size),
        (cx - inner, cy + inner),
        (cx - size, cy),
        (cx - inner, cy - inner),
    ]
    draw.polygon(pts, fill=fill)


def _draw_cloud(
    draw: Any,
    cx: int,
    cy: int,
    *,
    scale: float = 1.0,
    fill: int = 255,
    outline: int = 85,
    smiling: bool = False,
) -> None:
    s = scale
    puffs = (
        (-36, 4, 24),
        (-14, -12, 28),
        (16, -8, 26),
        (36, 6, 22),
    )
    for dx, dy, r in puffs:
        px, py, pr = cx + int(dx * s), cy + int(dy * s), int(r * s)
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=fill, outline=outline, width=2)
    draw.rectangle(
        (cx - int(36 * s), cy + int(4 * s), cx + int(36 * s), cy + int(26 * s)),
        fill=fill,
    )
    # Re-fill interior cleanly to hide internal circle seams
    for dx, dy, r in puffs:
        px, py, pr = cx + int(dx * s), cy + int(dy * s), max(2, int(r * s) - 2)
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=fill)
    draw.line(
        (cx - int(38 * s), cy + int(26 * s), cx + int(38 * s), cy + int(26 * s)),
        fill=outline,
        width=2,
    )
    if smiling:
        # Friendly little cloud face
        ey = cy + int(2 * s)
        er = max(3, int(4 * s))
        draw.ellipse((cx - int(14 * s) - er, ey - er, cx - int(14 * s) + er, ey + er), fill=0)
        draw.ellipse((cx + int(14 * s) - er, ey - er, cx + int(14 * s) + er, ey + er), fill=0)
        draw.ellipse((cx - int(24 * s), ey + int(4 * s), cx - int(14 * s), ey + int(11 * s)), fill=170)
        draw.ellipse((cx + int(14 * s), ey + int(4 * s), cx + int(24 * s), ey + int(11 * s)), fill=170)
        draw.arc(
            (cx - int(10 * s), ey + int(3 * s), cx + int(10 * s), ey + int(16 * s)),
            10,
            170,
            fill=0,
            width=2,
        )


def _draw_flower(draw: Any, cx: int, cy: int, *, r: int = 8, stem_h: int = 24) -> None:
    draw.line((cx, cy + r, cx, cy + r + stem_h), fill=85, width=2)
    draw.ellipse((cx - 10, cy + r + stem_h // 2 - 3, cx, cy + r + stem_h // 2 + 4), fill=170, outline=0, width=1)
    draw.ellipse((cx, cy + r + stem_h // 2 - 5, cx + 10, cy + r + stem_h // 2 + 2), fill=170, outline=0, width=1)
    for k in range(5):
        ang = math.radians(k * 72 - 90)
        px = cx + int(round((r + 2) * math.cos(ang)))
        py = cy + int(round((r + 2) * math.sin(ang)))
        pr = max(4, r // 2 + 2)
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=255, outline=0, width=2)
    draw.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=85, outline=0, width=1)


def _draw_tree(draw: Any, tx: int, ground_y: int, *, scale: float = 1.0) -> None:
    s = scale
    tw = int(11 * s)
    th = int(62 * s)
    draw.rectangle((tx - tw, ground_y - th, tx + tw, ground_y), fill=85, outline=0, width=2)
    cy = ground_y - th - int(14 * s)
    blobs = (
        (-28, 6, 30),
        (28, 6, 30),
        (0, -18, 36),
        (-16, -8, 28),
        (16, -8, 28),
    )
    for dx, dy, r in blobs:
        px, py, pr = tx + int(dx * s), cy + int(dy * s), int(r * s)
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=170, outline=0, width=3)
    for dx, dy, r in blobs:
        px, py, pr = tx + int(dx * s), cy + int(dy * s), max(4, int(r * s) - 3)
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=170)
    # Soft sunlit crown highlight
    draw.arc(
        (tx - int(22 * s), cy - int(42 * s), tx + int(16 * s), cy - int(4 * s)),
        200,
        320,
        fill=255,
        width=3,
    )


def _draw_tuantuan(
    draw: Any,
    cx: int,
    cy: int,
    *,
    scale: float = 1.0,
    pose: str = "wave",
    dark_bg: bool = False,
) -> None:
    """Draw charming storybook TuanTuan cat centered around ``(cx, cy)``."""
    s = scale
    head_r = int(46 * s)
    head_cy = cy - int(22 * s)
    body_w = int(38 * s)
    body_h = int(42 * s)
    body_cy = cy + int(34 * s)

    # Optional backpack peeking behind shoulders (Page 2)
    if pose == "backpack":
        draw.rounded_rectangle(
            (cx - int(54 * s), body_cy - int(28 * s), cx + int(18 * s), body_cy + int(22 * s)),
            radius=int(12 * s),
            fill=85,
            outline=0,
            width=3,
        )
        draw.rounded_rectangle(
            (cx - int(48 * s), body_cy - int(8 * s), cx - int(18 * s), body_cy + int(14 * s)),
            radius=int(6 * s),
            fill=170,
            outline=0,
            width=2,
        )

    # Cute curled tail behind body
    if pose != "sleepy":
        draw.arc(
            (cx + int(24 * s), body_cy - int(16 * s), cx + int(76 * s), body_cy + int(30 * s)),
            230,
            80,
            fill=0,
            width=max(4, int(7 * s)),
        )
        draw.arc(
            (cx + int(26 * s), body_cy - int(14 * s), cx + int(74 * s), body_cy + int(28 * s)),
            235,
            75,
            fill=170,
            width=max(2, int(3 * s)),
        )

    # Rounded plump body (tucked snugly on Page 6 sleepy pose)
    if pose == "sleepy":
        draw.ellipse(
            (cx - int(44 * s), body_cy - int(20 * s), cx + int(44 * s), body_cy + int(28 * s)),
            fill=255,
            outline=0,
            width=3,
        )
    else:
        draw.ellipse(
            (cx - body_w, body_cy - body_h // 2 - int(10 * s), cx + body_w, body_cy + body_h),
            fill=255,
            outline=0,
            width=3,
        )
        # Soft light-gray tummy patch
        draw.ellipse(
            (cx - int(20 * s), body_cy - int(4 * s), cx + int(20 * s), body_cy + int(28 * s)),
            fill=170,
        )
        # Little feet
        draw.ellipse((cx - int(30 * s), body_cy + int(26 * s), cx - int(8 * s), body_cy + int(42 * s)), fill=255, outline=0, width=3)
        draw.ellipse((cx + int(8 * s), body_cy + int(26 * s), cx + int(30 * s), body_cy + int(42 * s)), fill=255, outline=0, width=3)

    # Backpack shoulder straps across chest
    if pose == "backpack":
        draw.line((cx - int(22 * s), body_cy - int(18 * s), cx - int(16 * s), body_cy + int(20 * s)), fill=85, width=5)
        draw.line((cx + int(22 * s), body_cy - int(18 * s), cx + int(16 * s), body_cy + int(20 * s)), fill=85, width=5)

    # Expressive paws by pose
    if pose == "wave":
        # Left paw down, right paw raised waving
        draw.ellipse((cx - int(48 * s), body_cy - int(2 * s), cx - int(24 * s), body_cy + int(18 * s)), fill=255, outline=0, width=3)
        draw.ellipse((cx + int(32 * s), body_cy - int(34 * s), cx + int(56 * s), body_cy - int(10 * s)), fill=255, outline=0, width=3)
        # Wave motion arcs
        draw.arc((cx + int(50 * s), body_cy - int(44 * s), cx + int(72 * s), body_cy - int(14 * s)), 300, 50, fill=0, width=2)
        draw.arc((cx + int(58 * s), body_cy - int(48 * s), cx + int(82 * s), body_cy - int(10 * s)), 305, 45, fill=85, width=2)
    elif pose == "cheer":
        # Both paws raised joyfully
        draw.ellipse((cx - int(58 * s), body_cy - int(38 * s), cx - int(32 * s), body_cy - int(12 * s)), fill=255, outline=0, width=3)
        draw.ellipse((cx + int(32 * s), body_cy - int(38 * s), cx + int(58 * s), body_cy - int(12 * s)), fill=255, outline=0, width=3)
        for sx, sy in ((cx - int(66 * s), body_cy - int(46 * s)), (cx + int(66 * s), body_cy - int(46 * s))):
            _draw_sparkle(draw, sx, sy, int(9 * s), fill=0)
    elif pose == "curious":
        # Left paw resting, right paw near chin thinking
        draw.ellipse((cx - int(46 * s), body_cy + int(2 * s), cx - int(22 * s), body_cy + int(22 * s)), fill=255, outline=0, width=3)
        draw.ellipse((cx + int(14 * s), head_cy + int(28 * s), cx + int(36 * s), head_cy + int(48 * s)), fill=255, outline=0, width=3)
    elif pose == "nod":
        # Paws clasped warmly together
        draw.ellipse((cx - int(22 * s), body_cy - int(4 * s), cx + int(2 * s), body_cy + int(16 * s)), fill=255, outline=0, width=3)
        draw.ellipse((cx - int(2 * s), body_cy - int(4 * s), cx + int(22 * s), body_cy + int(16 * s)), fill=255, outline=0, width=3)
    elif pose == "sleepy":
        # Paws tucked gently on pillow edge
        draw.ellipse((cx - int(34 * s), body_cy + int(4 * s), cx - int(12 * s), body_cy + int(22 * s)), fill=255, outline=0, width=3)
        draw.ellipse((cx + int(12 * s), body_cy + int(4 * s), cx + int(34 * s), body_cy + int(22 * s)), fill=255, outline=0, width=3)
    else:
        draw.ellipse((cx - int(46 * s), body_cy - int(2 * s), cx - int(24 * s), body_cy + int(18 * s)), fill=255, outline=0, width=3)
        draw.ellipse((cx + int(24 * s), body_cy - int(2 * s), cx + int(46 * s), body_cy + int(18 * s)), fill=255, outline=0, width=3)

    # Cat ears with inner ear triangles
    left_ear = [
        (cx - int(42 * s), head_cy - int(18 * s)),
        (cx - int(34 * s), head_cy - int(66 * s)),
        (cx - int(8 * s), head_cy - int(40 * s)),
    ]
    right_ear = [
        (cx + int(42 * s), head_cy - int(18 * s)),
        (cx + int(34 * s), head_cy - int(66 * s)),
        (cx + int(8 * s), head_cy - int(40 * s)),
    ]
    draw.polygon(left_ear, fill=255, outline=0)
    draw.polygon(right_ear, fill=255, outline=0)
    draw.line(left_ear + [left_ear[0]], fill=0, width=3)
    draw.line(right_ear + [right_ear[0]], fill=0, width=3)
    draw.polygon(
        [
            (cx - int(34 * s), head_cy - int(24 * s)),
            (cx - int(31 * s), head_cy - int(52 * s)),
            (cx - int(15 * s), head_cy - int(38 * s)),
        ],
        fill=170,
    )
    draw.polygon(
        [
            (cx + int(34 * s), head_cy - int(24 * s)),
            (cx + int(31 * s), head_cy - int(52 * s)),
            (cx + int(15 * s), head_cy - int(38 * s)),
        ],
        fill=170,
    )

    # Head circle
    draw.ellipse(
        (cx - head_r, head_cy - head_r, cx + head_r, head_cy + head_r),
        fill=255,
        outline=0,
        width=4,
    )
    # Subtle forehead tabby stripes
    for dx in (-10, 0, 10):
        draw.line(
            (cx + int(dx * s), head_cy - head_r + 3, cx + int(dx * s), head_cy - head_r + int(14 * s)),
            fill=85,
            width=3,
        )

    # Cheek blushes
    draw.ellipse((cx - int(34 * s), head_cy + int(4 * s), cx - int(19 * s), head_cy + int(13 * s)), fill=170)
    draw.ellipse((cx + int(19 * s), head_cy + int(4 * s), cx + int(34 * s), head_cy + int(13 * s)), fill=170)

    # Eyes by pose
    if pose == "sleepy":
        draw.arc((cx - int(28 * s), head_cy - int(12 * s), cx - int(8 * s), head_cy + int(4 * s)), 10, 170, fill=0, width=3)
        draw.arc((cx + int(8 * s), head_cy - int(12 * s), cx + int(28 * s), head_cy + int(4 * s)), 10, 170, fill=0, width=3)
    elif pose in ("nod", "cheer"):
        # Happy smiling inverted-arc eyes
        draw.arc((cx - int(28 * s), head_cy - int(16 * s), cx - int(8 * s), head_cy + int(2 * s)), 190, 350, fill=0, width=3)
        draw.arc((cx + int(8 * s), head_cy - int(16 * s), cx + int(28 * s), head_cy + int(2 * s)), 190, 350, fill=0, width=3)
    else:
        look_dx = int(3 * s) if pose == "curious" else 0
        look_dy = -int(2 * s) if pose == "curious" else 0
        for ex in (cx - int(18 * s), cx + int(18 * s)):
            draw.ellipse((ex - int(7 * s), head_cy - int(14 * s), ex + int(7 * s), head_cy), fill=0)
            draw.ellipse(
                (
                    ex - int(3 * s) + look_dx,
                    head_cy - int(12 * s) + look_dy,
                    ex + int(2 * s) + look_dx,
                    head_cy - int(7 * s) + look_dy,
                ),
                fill=255,
            )

    # Nose and mouth
    draw.polygon(
        [
            (cx - int(5 * s), head_cy + int(3 * s)),
            (cx + int(5 * s), head_cy + int(3 * s)),
            (cx, head_cy + int(9 * s)),
        ],
        fill=0,
    )
    if pose == "cheer":
        draw.pieslice(
            (cx - int(12 * s), head_cy + int(6 * s), cx + int(12 * s), head_cy + int(24 * s)),
            0,
            180,
            fill=85,
            outline=0,
            width=2,
        )
    elif pose == "curious":
        draw.ellipse((cx - int(4 * s), head_cy + int(11 * s), cx + int(4 * s), head_cy + int(19 * s)), fill=170, outline=0, width=2)
    else:
        draw.arc((cx - int(13 * s), head_cy + int(5 * s), cx, head_cy + int(17 * s)), 0, 180, fill=0, width=3)
        draw.arc((cx, head_cy + int(5 * s), cx + int(13 * s), head_cy + int(17 * s)), 0, 180, fill=0, width=3)

    # Whiskers
    whisker_col = 255 if dark_bg else 85
    for dy in (-3, 7):
        draw.line((cx - int(60 * s), head_cy + int(dy * s), cx - int(36 * s), head_cy + int((dy + 2) * s)), fill=whisker_col, width=2)
        draw.line((cx + int(36 * s), head_cy + int((dy + 2) * s), cx + int(60 * s), head_cy + int(dy * s)), fill=whisker_col, width=2)


def _draw_scene_morning(draw: Any, w: int, h: int) -> None:
    """Page 1 (清晨出发): sunlit window frame, rising sun with rays, fluffy clouds, waving TuanTuan."""
    # Cozy room wall and sunlit floor
    draw.rectangle((0, 0, w, h), fill=255)
    draw.rectangle((0, 214, w, h), fill=170)
    draw.line((0, 214, w, 214), fill=0, width=2)
    for fx in range(80, w, 120):
        draw.line((fx, 214, fx - 34, h), fill=85, width=2)

    # Diagonal morning sunbeam across wall and floor
    draw.polygon([(205, 178), (330, 272), (170, 272), (62, 178)], fill=255)
    draw.line((62, 178, 170, 272), fill=170, width=2)
    draw.line((205, 178, 330, 272), fill=170, width=2)

    # Sunlit window frame on the left
    wx0, wy0, wx1, wy1 = 46, 22, 218, 176
    draw.rounded_rectangle((wx0, wy0, wx1, wy1), radius=8, fill=255, outline=0, width=4)
    # Soft sky top inside window
    draw.rectangle((wx0 + 4, wy0 + 4, wx1 - 4, wy0 + 54), fill=170)
    # Window panes
    wmx, wmy = (wx0 + wx1) // 2, (wy0 + wy1) // 2
    draw.line((wmx, wy0, wmx, wy1), fill=0, width=3)
    draw.line((wx0, wmy, wx1, wmy), fill=0, width=3)
    # Tied storybook curtains on window sides
    draw.polygon([(wx0 + 2, wy0 + 2), (wx0 + 38, wy0 + 2), (wx0 + 20, wmy), (wx0 + 34, wy1 - 2), (wx0 + 2, wy1 - 2)], fill=170, outline=85)
    draw.polygon([(wx1 - 2, wy0 + 2), (wx1 - 38, wy0 + 2), (wx1 - 20, wmy), (wx1 - 34, wy1 - 2), (wx1 - 2, wy1 - 2)], fill=170, outline=85)
    # Window sill
    draw.rounded_rectangle((wx0 - 12, wy1 - 4, wx1 + 12, wy1 + 10), radius=4, fill=85, outline=0, width=2)

    # Rising sun with alternating rays on right sky
    sx, sy, sr = 616, 78, 34
    draw.ellipse((sx - sr - 10, sy - sr - 10, sx + sr + 10, sy + sr + 10), fill=170)
    draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=255, outline=0, width=3)
    for idx in range(12):
        rad = math.radians(idx * 30)
        r_in = sr + 12
        r_out = sr + (32 if idx % 2 == 0 else 22)
        draw.line(
            (sx + int(r_in * math.cos(rad)), sy + int(r_in * math.sin(rad)),
             sx + int(r_out * math.cos(rad)), sy + int(r_out * math.sin(rad))),
            fill=0 if idx % 2 == 0 else 85,
            width=3 if idx % 2 == 0 else 2,
        )

    # Fluffy morning clouds
    _draw_cloud(draw, 336, 56, scale=0.82, fill=255, outline=85)
    _draw_cloud(draw, 514, 134, scale=0.72, fill=255, outline=85)

    # Waving TuanTuan
    _draw_tuantuan(draw, 392, 174, scale=1.0, pose="wave")


def _draw_scene_garden(draw: Any, w: int, h: int) -> None:
    """Page 2 (花园小路): winding garden path, blooming flowers & leafy trees, TuanTuan with backpack."""
    draw.rectangle((0, 0, w, h), fill=255)
    _draw_cloud(draw, 220, 48, scale=0.78, fill=255, outline=170)
    _draw_cloud(draw, 540, 52, scale=0.72, fill=255, outline=170)

    # Rolling garden meadows
    draw.pieslice((-120, 154, 480, 390), 180, 360, fill=170, outline=85, width=2)
    draw.pieslice((280, 148, 880, 390), 180, 360, fill=170, outline=85, width=2)
    draw.rectangle((0, 198, w, h), fill=170)

    # Winding garden path curving from background to foreground
    path_poly = [
        (332, 166),
        (398, 166),
        (456, 206),
        (548, h),
        (256, h),
        (322, 206),
    ]
    draw.polygon(path_poly, fill=255)
    draw.line([(332, 166), (322, 206), (256, h)], fill=0, width=3)
    draw.line([(398, 166), (456, 206), (548, h)], fill=0, width=3)
    # Little stepping stones along path
    for px, py, rx, ry in ((378, 226, 22, 7), (412, 248, 26, 8), (350, 260, 20, 6)):
        draw.ellipse((px - rx, py - ry, px + rx, py + ry), fill=170, outline=85, width=1)

    # Leafy trees left and right
    _draw_tree(draw, 86, 202, scale=0.95)
    _draw_tree(draw, 666, 200, scale=1.0)

    # Blooming flowers along the garden path
    for fx, fy in ((166, 214), (218, 232), (558, 218), (612, 234), (118, 238)):
        _draw_flower(draw, fx, fy, r=8, stem_h=22)

    # Smiling TuanTuan with little backpack
    _draw_tuantuan(draw, 386, 174, scale=0.98, pose="backpack")


def _draw_scene_thinking(draw: Any, w: int, h: int) -> None:
    """Page 3 (小小思考): rolling hills, gentle brook waves, thought cloud with sparkle/?, curious TuanTuan."""
    draw.rectangle((0, 0, w, h), fill=255)

    # Layered rolling hills
    draw.pieslice((-90, 128, 430, 360), 180, 360, fill=170, outline=85, width=2)
    draw.pieslice((310, 140, 860, 380), 180, 360, fill=170, outline=85, width=2)
    draw.rectangle((0, 196, w, h), fill=170)

    # Gentle brook ribbon flowing through foreground
    brook = [(0, 216), (210, 208), (470, 228), (w, 214), (w, 264), (470, h), (210, 256), (0, 262)]
    draw.polygon(brook, fill=255)
    draw.line([(0, 216), (210, 208), (470, 228), (w, 214)], fill=0, width=2)
    draw.line([(0, 262), (210, 256), (470, h), (w, 264)], fill=0, width=2)
    # Brook wave arcs
    for wx, wy in ((64, 232), (162, 228), (382, 240), (508, 246), (620, 234), (694, 244)):
        draw.arc((wx - 22, wy - 7, wx + 22, wy + 7), 15, 165, fill=85, width=2)

    # Floating thought cloud in upper-right with trailing bubbles
    _draw_cloud(draw, 558, 76, scale=1.35, fill=255, outline=0)
    for bx, by, br in ((442, 122, 11), (414, 138, 7), (390, 150, 4)):
        draw.ellipse((bx - br, by - br, bx + br, by + br), fill=255, outline=0, width=2)

    # Vector question mark + sparkles inside thought cloud (font-independent!)
    qx, qy = 556, 74
    draw.arc((qx - 18, qy - 26, qx + 18, qy + 6), 190, 65, fill=0, width=5)
    draw.line((qx + 9, qy + 2, qx, qy + 11), fill=0, width=5)
    draw.line((qx, qy + 10, qx, qy + 17), fill=0, width=5)
    draw.ellipse((qx - 4, qy + 22, qx + 4, qy + 30), fill=0)
    _draw_sparkle(draw, qx - 38, qy - 12, 10, fill=85)
    _draw_sparkle(draw, qx + 42, qy - 8, 12, fill=0)
    _draw_sparkle(draw, qx + 30, qy + 18, 7, fill=85)

    # Curious TuanTuan on left-center looking up at the thought cloud
    _draw_tuantuan(draw, 276, 174, scale=0.98, pose="curious")


def _draw_scene_companions(draw: Any, w: int, h: int) -> None:
    """Page 4 (温暖同行): starlight arch bridge, smiling cloud friend, twinkling stars, nodding TuanTuan."""
    draw.rectangle((0, 0, w, h), fill=255)

    # Sweeping rainbow / starlight arch across the sky
    arch_box = (86, 36, 666, 370)
    draw.arc(arch_box, 190, 350, fill=0, width=5)
    draw.arc((102, 52, 650, 370), 190, 350, fill=85, width=8)
    draw.arc((120, 70, 632, 370), 190, 350, fill=170, width=10)
    draw.arc((138, 88, 614, 370), 190, 350, fill=0, width=2)

    # Twinkling stars along and above the arch
    for sx, sy, sz in ((128, 86, 11), (222, 46, 13), (378, 28, 14), (528, 44, 12), (642, 82, 11)):
        _draw_sparkle(draw, sx, sy, sz, fill=0)
    for sx, sy in ((184, 96), (308, 70), (456, 64), (602, 102)):
        _draw_star(draw, sx, sy, 10, 4, fill=170, outline=0)

    # Gentle arched bridge pathway across the lower canvas
    draw.pieslice((-40, 210, w + 40, 460), 180, 360, fill=170, outline=0, width=3)
    draw.pieslice((60, 232, w - 60, 450), 180, 360, fill=255, outline=85, width=2)
    # Bridge handrail posts
    for px in range(72, w - 60, 64):
        draw.line((px, 212, px, 236), fill=85, width=3)

    # Friendly smiling little cloud companion on the right
    _draw_cloud(draw, 548, 146, scale=1.18, fill=255, outline=0, smiling=True)

    # TuanTuan nodding happily on the left-center
    _draw_tuantuan(draw, 272, 174, scale=0.98, pose="nod")


def _draw_scene_celebration(draw: Any, w: int, h: int) -> None:
    """Page 5 (勇敢成功): celebratory bunting flags, floating balloons, burst of stars, cheering TuanTuan."""
    draw.rectangle((0, 0, w, h), fill=255)

    # Stage meadow base
    draw.pieslice((-80, 218, w + 80, 430), 180, 360, fill=170, outline=0, width=3)

    # Celebratory bunting garlands across top left and top right
    left_pts = [(0, 18), (92, 44), (186, 58), (280, 48), (368, 22)]
    right_pts = [(384, 22), (472, 48), (566, 58), (660, 44), (w, 18)]
    for strand in (left_pts, right_pts):
        draw.line(strand, fill=0, width=3)
        for idx in range(len(strand) - 1):
            x0, y0 = strand[idx]
            x1, y1 = strand[idx + 1]
            mx, my = (x0 + x1) // 2, (y0 + y1) // 2 + 34
            fill = (0, 170, 85, 255)[idx % 4]
            draw.polygon([(x0 + 6, y0 + 2), (x1 - 6, y1 + 2), (mx, my)], fill=fill, outline=0)

    # Floating balloons on left and right
    balloons = (
        (92, 134, 24, 30, 170),
        (146, 152, 20, 25, 255),
        (606, 152, 20, 25, 255),
        (660, 134, 24, 30, 85),
    )
    for bx, by, rx, ry, fill in balloons:
        draw.ellipse((bx - rx, by - ry, bx + rx, by + ry), fill=fill, outline=0, width=3)
        draw.arc((bx - rx + 6, by - ry + 6, bx, by), 185, 275, fill=255, width=2)
        draw.polygon([(bx - 4, by + ry), (bx + 4, by + ry), (bx, by + ry + 6)], fill=0)
        draw.line([(bx, by + ry + 6), (bx - 6, by + ry + 34), (bx + 5, by + ry + 64)], fill=85, width=2)

    # Burst of celebratory stars around center
    for sx, sy, ro, ri, fill in (
        (238, 108, 20, 9, 170),
        (514, 108, 20, 9, 170),
        (292, 74, 13, 6, 255),
        (460, 74, 13, 6, 255),
        (216, 178, 12, 5, 85),
        (536, 178, 12, 5, 85),
    ):
        _draw_star(draw, sx, sy, ro, ri, fill=fill, outline=0)
    for sx, sy in ((334, 88), (418, 88), (264, 146), (488, 146)):
        _draw_sparkle(draw, sx, sy, 9, fill=0)

    # Cheering TuanTuan with raised paws
    _draw_tuantuan(draw, 376, 176, scale=1.0, pose="cheer")


def _draw_scene_goodnight(draw: Any, w: int, h: int) -> None:
    """Page 6 (甜蜜晚安): soft dark-gray starry night sky, glowing crescent moon, cozy pillow, sleeping TuanTuan."""
    # Starry night sky banner (soft dark-gray base with subtle textured horizon)
    draw.rectangle((0, 0, w, 202), fill=85)
    # Subtle stippled twilight gradient near lower sky (y=156..202)
    for y in range(158, 202, 4):
        offset = 2 if (y // 4) % 2 else 0
        for x in range(offset, w, 8):
            draw.point((x, y), fill=170)

    # Glowing crescent moon in upper-left
    mx, my, mr = 128, 78, 36
    draw.ellipse((mx - mr - 8, my - mr - 8, mx + mr + 8, my + mr + 8), fill=170)
    draw.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=255, outline=0, width=2)
    draw.ellipse((mx - mr + 20, my - mr - 6, mx + mr + 20, my + mr - 6), fill=85)

    # Bright twinkling night stars
    for sx, sy, sz in (
        (234, 48, 11),
        (316, 68, 8),
        (454, 52, 10),
        (548, 74, 13),
        (638, 46, 11),
        (686, 104, 9),
        (206, 122, 8),
        (596, 128, 8),
    ):
        _draw_sparkle(draw, sx, sy, sz, fill=255)
    for sx, sy in ((276, 36), (398, 34), (496, 40), (664, 78), (74, 132), (712, 62)):
        draw.ellipse((sx - 2, sy - 2, sx + 2, sy + 2), fill=255)

    # Soft sleeping cloud bed base
    draw.rectangle((0, 198, w, h), fill=170)
    draw.line((0, 198, w, 198), fill=0, width=2)

    # Cozy plump pillow cushion centered below TuanTuan
    px0, py0, px1, py1 = 216, 186, 536, 258
    draw.rounded_rectangle((px0, py0, px1, py1), radius=30, fill=255, outline=0, width=4)
    # Pillow stitching trim & corner tassels
    draw.rounded_rectangle((px0 + 10, py0 + 10, px1 - 10, py1 - 10), radius=22, outline=170, width=2)
    for tx, ty in ((px0 - 6, py0 + 12), (px1 + 6, py0 + 12), (px0 - 6, py1 - 12), (px1 + 6, py1 - 12)):
        draw.ellipse((tx - 6, ty - 6, tx + 6, ty + 6), fill=170, outline=0, width=2)

    # Peacefully smiling TuanTuan resting on the cozy pillow
    _draw_tuantuan(draw, 376, 174, scale=0.98, pose="sleepy", dark_bg=True)


_SCENE_RENDERERS: tuple[Callable[[Any, int, int], None], ...] = (
    _draw_scene_morning,
    _draw_scene_garden,
    _draw_scene_thinking,
    _draw_scene_companions,
    _draw_scene_celebration,
    _draw_scene_goodnight,
)


def _render_page_pil(page_index: int, title: str, text: str) -> bytes:
    """Render an 800x480 4-level grayscale storybook page using Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    w, h = kpb2.WIDTH, kpb2.HEIGHT
    img = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(img)

    # Outer storybook frame
    draw.rounded_rectangle((10, 10, w - 11, h - 11), radius=14, outline=0, width=3)

    # Top header bar (y=12..44): title + progress dots + "N / 6" badge
    page_badge = f"{(page_index % PAGE_COUNT) + 1} / {PAGE_COUNT}"
    badge_x0, badge_y0, badge_x1, badge_y1 = w - 110, 16, w - 24, 42
    draw.rounded_rectangle((badge_x0, badge_y0, badge_x1, badge_y1), radius=12, fill=0)

    # Compact page progress dots to the left of the badge
    dot_y = 29
    for i in range(PAGE_COUNT):
        dot_x = badge_x0 - 122 + i * 19
        fill = 0 if i <= (page_index % PAGE_COUNT) else 255
        draw.ellipse((dot_x - 5, dot_y - 5, dot_x + 5, dot_y + 5), fill=fill, outline=0, width=2)

    # Top art frame (y=48..320) rendered onto a dedicated clipped canvas
    art_x0, art_y0, art_x1, art_y1 = 24, 48, w - 25, 320
    art_w = art_x1 - art_x0
    art_h = art_y1 - art_y0
    scene_img = Image.new("L", (art_w, art_h), 255)
    scene_draw = ImageDraw.Draw(scene_img)
    renderer = _SCENE_RENDERERS[page_index % len(_SCENE_RENDERERS)]
    renderer(scene_draw, art_w, art_h)

    mask = Image.new("L", (art_w, art_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, art_w - 1, art_h - 1), radius=16, fill=255)
    img.paste(scene_img, (art_x0, art_y0), mask)
    draw.rounded_rectangle((art_x0, art_y0, art_x1, art_y1), radius=16, outline=0, width=3)

    # Bottom caption panel (y=330..452)
    cap_x0, cap_y0, cap_x1, cap_y1 = 24, 330, w - 25, 452
    draw.rounded_rectangle((cap_x0, cap_y0, cap_x1, cap_y1), radius=14, fill=255, outline=85, width=2)

    font_path = _find_cjk_font_path()
    if font_path:
        try:
            header_font = ImageFont.truetype(font_path, 22)
            badge_font = ImageFont.truetype(font_path, 17)
            draw.text((28, 29), title[:20], fill=0, font=header_font, anchor="lm")
            draw.text(
                ((badge_x0 + badge_x1) // 2, (badge_y0 + badge_y1) // 2),
                page_badge,
                fill=255,
                font=badge_font,
                anchor="mm",
            )

            max_text_w = (cap_x1 - cap_x0) - 36
            chosen_font = ImageFont.truetype(font_path, 30)
            lines, truncated = _wrap_text_measured(draw, text, chosen_font, max_text_w, max_lines=3)
            if truncated or len(lines) >= 3:
                smaller_font = ImageFont.truetype(font_path, 28)
                smaller_lines, _ = _wrap_text_measured(draw, text, smaller_font, max_text_w, max_lines=3)
                chosen_font = smaller_font
                lines = smaller_lines

            if lines:
                line_step = 36 if len(lines) <= 2 else 34
                total_h = (len(lines) - 1) * line_step
                center_y = (cap_y0 + cap_y1) // 2
                first_y = center_y - total_h // 2
                center_x = (cap_x0 + cap_x1) // 2
                for idx, line in enumerate(lines):
                    draw.text((center_x, first_y + idx * line_step), line, fill=0, font=chosen_font, anchor="mm")
            return img.tobytes()
        except OSError:
            pass

    default_font = ImageFont.load_default()
    draw.text(
        ((badge_x0 + badge_x1) // 2, (badge_y0 + badge_y1) // 2),
        page_badge,
        fill=255,
        font=default_font,
        anchor="mm",
    )
    # Decorative text-area guide lines when no CJK font is available
    for idx in range(3):
        ly = 360 + idx * 30
        draw.line((56, ly, w - 57, ly), fill=170, width=2)
    return img.tobytes()


def _fill_rect(buf: bytearray, x0: int, y0: int, x1: int, y1: int, val: int) -> None:
    w, h = kpb2.WIDTH, kpb2.HEIGHT
    x0 = max(0, min(w, x0))
    x1 = max(0, min(w, x1))
    y0 = max(0, min(h, y0))
    y1 = max(0, min(h, y1))
    if x1 <= x0 or y1 <= y0:
        return
    span = bytes([val]) * (x1 - x0)
    for y in range(y0, y1):
        row = y * w
        buf[row + x0:row + x1] = span


def _stroke_rect(buf: bytearray, x0: int, y0: int, x1: int, y1: int, thickness: int, val: int) -> None:
    _fill_rect(buf, x0, y0, x1, y0 + thickness, val)
    _fill_rect(buf, x0, y1 - thickness, x1, y1, val)
    _fill_rect(buf, x0, y0, x0 + thickness, y1, val)
    _fill_rect(buf, x1 - thickness, y0, x1, y1, val)


def _fill_circle(buf: bytearray, cx: int, cy: int, r: int, val: int) -> None:
    w, h = kpb2.WIDTH, kpb2.HEIGHT
    r2 = r * r
    y_start = max(0, cy - r)
    y_end = min(h - 1, cy + r)
    for y in range(y_start, y_end + 1):
        dy = y - cy
        dx = math.isqrt(r2 - dy * dy)
        x0 = max(0, cx - dx)
        x1 = min(w, cx + dx + 1)
        if x1 > x0:
            row = y * w
            buf[row + x0:row + x1] = bytes([val]) * (x1 - x0)


def _render_page_pure_python(page_index: int) -> bytes:
    """Fast dependency-free 800x480 luminance canvas renderer."""
    w, h = kpb2.WIDTH, kpb2.HEIGHT
    buf = bytearray([255]) * (w * h)

    # Outer and inner borders
    _stroke_rect(buf, 14, 14, w - 14, h - 14, 4, 0)
    _stroke_rect(buf, 24, 24, w - 24, h - 24, 2, 85)
    _fill_rect(buf, 24, 62, w - 24, 64, 170)

    # Scene box and ground horizon
    _stroke_rect(buf, 34, 70, w - 34, 316, 2, 170)
    _fill_rect(buf, 36, 266, w - 36, 314, 170)
    _fill_rect(buf, 36, 264, w - 36, 266, 85)

    # Page-specific celestial/nature motif
    motif = page_index % PAGE_COUNT
    if motif == 0:
        _fill_circle(buf, 155, 145, 34, 85)
        _fill_circle(buf, 155, 145, 28, 170)
    elif motif == 1:
        for cx, cy in ((155, 136), (640, 130)):
            _fill_circle(buf, cx - 20, cy + 4, 22, 170)
            _fill_circle(buf, cx + 4, cy - 4, 26, 170)
            _fill_circle(buf, cx + 28, cy + 4, 20, 170)
    elif motif == 2:
        for tx in (150, 650):
            _fill_rect(buf, tx - 10, 200, tx + 10, 266, 85)
            _fill_circle(buf, tx, 174, 38, 170)
    elif motif == 3:
        for hx, hy in ((165, 152), (635, 152)):
            _fill_circle(buf, hx - 12, hy - 4, 16, 170)
            _fill_circle(buf, hx + 12, hy - 4, 16, 170)
            _fill_circle(buf, hx, hy + 10, 18, 170)
    elif motif == 4:
        for sx, sy in ((150, 136), (235, 118), (645, 136), (565, 118)):
            _fill_rect(buf, sx - 16, sy - 3, sx + 16, sy + 3, 0)
            _fill_rect(buf, sx - 3, sy - 16, sx + 3, sy + 16, 0)
    else:
        _fill_circle(buf, 155, 140, 34, 85)
        _fill_circle(buf, 172, 132, 30, 255)
        for sx, sy in ((230, 118), (610, 120), (660, 150)):
            _fill_rect(buf, sx - 10, sy - 2, sx + 10, sy + 2, 0)
            _fill_rect(buf, sx - 2, sy - 10, sx + 2, sy + 10, 0)

    # TuanTuan cat face emblem at center
    cx, cy = 400, 196
    # Ears (stacked horizontal bars forming triangles)
    for dy in range(36):
        half = max(2, (dy * 18) // 36)
        _fill_rect(buf, cx - 42 - half, cy - 82 + dy, cx - 42 + half, cy - 81 + dy, 85)
        _fill_rect(buf, cx + 42 - half, cy - 82 + dy, cx + 42 + half, cy - 81 + dy, 85)
    _fill_circle(buf, cx, cy, 62, 0)
    _fill_circle(buf, cx, cy, 58, 255)
    # Eyes, nose, whiskers
    _fill_circle(buf, cx - 20, cy - 10, 7, 0)
    _fill_circle(buf, cx + 20, cy - 10, 7, 0)
    _fill_circle(buf, cx, cy + 6, 5, 0)
    _fill_rect(buf, cx - 14, cy + 16, cx + 14, cy + 19, 0)
    _fill_rect(buf, cx - 76, cy - 2, cx - 44, cy + 1, 85)
    _fill_rect(buf, cx - 76, cy + 10, cx - 44, cy + 13, 85)
    _fill_rect(buf, cx + 44, cy - 2, cx + 76, cy + 1, 85)
    _fill_rect(buf, cx + 44, cy + 10, cx + 76, cy + 13, 85)

    # Bottom decorative text box and 6 page progress dots
    _stroke_rect(buf, 44, 336, w - 44, 438, 2, 170)
    for row_idx in range(2):
        _fill_rect(buf, 74, 366 + row_idx * 34, w - 74, 370 + row_idx * 34, 170)

    for i in range(PAGE_COUNT):
        dot_x = 340 + i * 24
        dot_y = 43
        _fill_circle(buf, dot_x, dot_y, 7, 0)
        if i > page_index:
            _fill_circle(buf, dot_x, dot_y, 5, 255)

    return bytes(buf)


def render_page_frames(
    page_index: int,
    title: str,
    text: str,
    *,
    use_pil: bool = True,
) -> tuple[bytes, bytes]:
    """Render (mono_48000, grey_96000) KPB2 frames for one 800x480 page."""
    lum: bytes | None = None
    if use_pil:
        try:
            lum = _render_page_pil(page_index, title, text)
        except ImportError:
            lum = None
    if lum is None:
        lum = _render_page_pure_python(page_index)
    levels = kpb2.grey_levels(lum)
    return kpb2.mono_dither(levels, kpb2.WIDTH), kpb2.pack_grey(levels)


# ----------------------------------------------------------- StoryStudio service

def build_post_story_questions(
    title: str,
    topic: str,
    protagonist: str = DEFAULT_PROTAGONIST,
    moral: str = "",
) -> list[str]:
    """V22 Phase C: Build 2 short, child-safe oral Q&A prompts for 3yo post-story chat."""
    clean_pro = (protagonist or DEFAULT_PROTAGONIST).strip() or DEFAULT_PROTAGONIST
    clean_topic = (topic or title or "今天的故事").strip()
    if len(clean_topic) > 18:
        clean_topic = clean_topic[:18]
    q1 = f"小考题 1：刚才的故事里，是谁开心地体验了「{clean_topic}」呀？"
    if moral and moral.strip():
        clean_moral = moral.strip()[:24]
        q2 = f"小考题 2：学完这个故事，宝宝以后遇到时候记得「{clean_moral}」吗？"
    else:
        q2 = f"小考题 2：如果是宝宝和{clean_pro}在一起，你最想先做什么呢？"
    out: list[str] = []
    for q in (q1, q2):
        cleaned, reason = chat_rules.check_output(q)
        if cleaned and reason is None:
            out.append(cleaned)
    return out


class StoryStudio:
    """Create, verify, approve, and push custom 6-page KPB2 books to a device."""

    def __init__(
        self,
        database: str | Path,
        catalog: ContentCatalog,
        distribution: Distribution,
        provider_getter: Callable[[], Any],
        *,
        clock: Callable[[], float] = time.time,
        audio_synthesizer: Callable[[int, str], bytes] | None = None,
        enable_tts: bool | None = None,
    ) -> None:
        self.database = database
        self.catalog = catalog
        self.distribution = distribution
        self.provider_getter = provider_getter
        self.clock = clock
        self.audio_synthesizer = audio_synthesizer
        self.enable_tts = enable_tts
        self._alloc_lock = threading.Lock()

    def _is_tts_enabled(self) -> bool:
        if self.enable_tts is not None:
            return bool(self.enable_tts)
        if _offline_tts_forced():
            return False
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return False
        main_mod = sys.modules.get("__main__")
        if getattr(main_mod, "__package__", None) == "unittest":
            return False
        argv0 = Path(sys.argv[0]).name if sys.argv else ""
        if argv0.startswith("test_") and argv0.endswith(".py"):
            return False
        return True

    def _device_tts_voice(self, device_id: str) -> str:
        try:
            with connect(self.database) as db:
                row = db.execute(
                    "SELECT tts_voice FROM device_voice_prefs WHERE device_id=?",
                    (device_id,),
                ).fetchone()
        except sqlite3.Error:
            return DEFAULT_TTS_VOICE
        if row is None:
            return DEFAULT_TTS_VOICE
        voice = row["tts_voice"]
        if isinstance(voice, str) and voice.strip():
            return voice.strip()
        return DEFAULT_TTS_VOICE

    def _allocate_content_id(self) -> int:
        with connect(self.database) as db:
            rows = db.execute(
                "SELECT content_id FROM content_packages "
                "WHERE kind='book' AND content_id BETWEEN ? AND ?",
                (CONTENT_ID_MIN, CONTENT_ID_MAX),
            ).fetchall()
        used = {int(r[0]) for r in rows if r[0] is not None}
        for cid in range(CONTENT_ID_MIN, CONTENT_ID_MAX + 1):
            if cid not in used:
                return cid
        raise StudioError(409, "STUDIO_CAPACITY_FULL")

    def _check_device(self, device_id: str) -> None:
        with connect(self.database) as db:
            row = db.execute("SELECT status FROM devices WHERE device_id=?", (device_id,)).fetchone()
        if row is None:
            raise StudioError(404, "DEVICE_NOT_FOUND")
        if row["status"] != "active":
            raise StudioError(409, "DEVICE_NOT_ACTIVE")

    def _synthesize_audio(
        self,
        page_number: int,
        text: str,
        voice: str = DEFAULT_TTS_VOICE,
    ) -> tuple[bytes, bool]:
        if self.audio_synthesizer is not None:
            pcm = self.audio_synthesizer(page_number, text)
            if not isinstance(pcm, (bytes, bytearray)) or len(pcm) < 2 or len(pcm) % 2 != 0:
                raise StudioError(500, "STUDIO_AUDIO_INVALID")
            if len(pcm) > kpb2.MAX_PAGE_PCM:
                raise StudioError(500, "STUDIO_AUDIO_INVALID")
            return bytes(pcm), False
        if self._is_tts_enabled():
            tts_pcm = synthesize_edge_tts_pcm(text, voice)
            if (
                isinstance(tts_pcm, (bytes, bytearray))
                and len(tts_pcm) >= 2
                and len(tts_pcm) % 2 == 0
                and len(tts_pcm) <= kpb2.MAX_PAGE_PCM
            ):
                return bytes(tts_pcm), True
        return _render_page_chime_pcm(page_number), False

    def create_and_push(
        self,
        device_id: str,
        topic: str,
        *,
        protagonist: str = DEFAULT_PROTAGONIST,
        moral: str = "",
        reviewer: str = "parent",
        ip: str | None = None,
    ) -> dict[str, Any]:
        """Generate a 6-page KPB2 book, approve it, and assign it to ``device_id``."""
        clean_topic, clean_protagonist, clean_moral = validate_studio_input(topic, protagonist, moral)
        self._check_device(device_id)

        provider = self.provider_getter() if callable(self.provider_getter) else self.provider_getter
        title, pages_text, used_llm = _draft_story(clean_topic, clean_protagonist, clean_moral, provider)

        tts_voice = self._device_tts_voice(device_id)
        tts_pages = 0
        rendered_pages = []
        for idx, page_text in enumerate(pages_text):
            mono, grey = render_page_frames(idx, title, page_text)
            pcm, used_tts = self._synthesize_audio(idx + 1, page_text, tts_voice)
            if used_tts:
                tts_pages += 1
            rendered_pages.append({
                "mono": mono,
                "grey": grey,
                "pcm": pcm,
                "text": page_text,
                "next": 0,
                "action": 0,
                "questions": [],
            })

        with self._alloc_lock:
            content_id = self._allocate_content_id()
            book = {
                "title": title,
                "content_id": content_id,
                "revision": 1,
                "branching": False,
                "interactive": False,
                "series": (0, 0, 0, 0),
                "pages": rendered_pages,
            }
            blob = kpb2.build(book)
            # Self-verify using the strict device-matching KPB2 parser before storing.
            parsed = kpb2.parse(blob)
            if parsed["content_id"] != content_id or len(parsed["pages"]) != PAGE_COUNT:
                raise StudioError(500, "STUDIO_PACK_INVALID")

            try:
                pkg, _created = self.catalog.import_blob(blob, actor=reviewer, ip=ip)
                if pkg["status"] != "approved":
                    checklist = {k: True for k in REQUIRED_CHECKLIST["book"]}
                    pkg = self.catalog.approve(
                        pkg["package_id"], pkg["sha256"], checklist, reviewer, ip=ip
                    )
                self.distribution.assign(device_id, [(pkg["package_id"], "install")], ip=ip)
            except ContentError as err:
                raise StudioError(err.status, err.code) from None

        post_questions = build_post_story_questions(
            pkg["title"], clean_topic, clean_protagonist, clean_moral
        )
        return {
            "package_id": pkg["package_id"],
            "content_id": content_id,
            "revision": pkg["revision"],
            "title": pkg["title"],
            "sha256": pkg["sha256"],
            "bytes": pkg["bytes"],
            "pages": pages_text,
            "used_llm": used_llm,
            "tts_pages": tts_pages,
            "post_story_questions": post_questions,
        }

    def list_device_books(self, device_id: str) -> list[dict[str, Any]]:
        """List book packages assigned to ``device_id`` with sync state."""
        with connect(self.database) as db:
            rows = db.execute(
                "SELECT k.package_id, k.content_id, k.title, k.bytes, "
                "d.state, d.wanted, k.created_at, d.reason, d.updated_at "
                "FROM device_content d "
                "JOIN content_packages k USING(package_id) "
                "WHERE d.device_id=? AND k.kind='book' "
                "ORDER BY k.created_at DESC, k.package_id DESC",
                (device_id,),
            ).fetchall()
        return [
            {
                "package_id": r["package_id"],
                "content_id": r["content_id"],
                "title": r["title"],
                "bytes": r["bytes"],
                "state": r["state"],
                "wanted": r["wanted"],
                "created_at": r["created_at"],
                "reason": r["reason"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
