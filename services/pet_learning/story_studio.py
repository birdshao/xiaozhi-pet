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
from functools import lru_cache
import json
import math
from pathlib import Path
import re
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
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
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


def _render_page_pil(page_index: int, title: str, text: str) -> bytes:
    """Render an 800x480 8-bit grayscale storybook page using Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    w, h = kpb2.WIDTH, kpb2.HEIGHT
    img = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(img)

    # Outer and inner storybook frame
    draw.rectangle((14, 14, w - 15, h - 15), outline=0, width=4)
    draw.rectangle((24, 24, w - 25, h - 25), outline=85, width=2)

    # Top header band and page progress dots
    draw.line((24, 62, w - 25, 62), fill=170, width=2)
    dot_y = 43
    for i in range(PAGE_COUNT):
        dot_x = w - 190 + i * 24
        fill = 0 if i <= page_index else 255
        draw.ellipse((dot_x - 6, dot_y - 6, dot_x + 6, dot_y + 6), fill=fill, outline=0, width=2)

    # Scene canvas area (y=68..318)
    scene_bottom = 316
    draw.rectangle((34, 70, w - 35, scene_bottom), fill=255, outline=170, width=2)
    # Soft rolling ground horizon
    draw.pieslice((-80, 245, 520, 440), 180, 360, fill=170, outline=85, width=2)
    draw.pieslice((320, 255, 900, 450), 180, 360, fill=170, outline=85, width=2)
    draw.rectangle((36, scene_bottom, w - 37, h - 27), fill=255)
    draw.line((34, scene_bottom, w - 35, scene_bottom), fill=85, width=2)

    # Scene motif per page
    motif = page_index % PAGE_COUNT
    if motif == 0:
        # Rising sun with rays
        sx, sy = 155, 145
        draw.ellipse((sx - 34, sy - 34, sx + 34, sy + 34), fill=170, outline=0, width=3)
        for angle_deg in range(0, 360, 45):
            rad = math.radians(angle_deg)
            x1 = sx + int(44 * math.cos(rad))
            y1 = sy + int(44 * math.sin(rad))
            x2 = sx + int(60 * math.cos(rad))
            y2 = sy + int(60 * math.sin(rad))
            draw.line((x1, y1, x2, y2), fill=85, width=3)
    elif motif == 1:
        # Fluffy clouds
        for cx, cy in ((150, 130), (630, 125)):
            draw.ellipse((cx - 42, cy - 18, cx + 10, cy + 20), fill=170, outline=85, width=2)
            draw.ellipse((cx - 12, cy - 28, cx + 36, cy + 16), fill=170, outline=85, width=2)
            draw.ellipse((cx + 12, cy - 16, cx + 52, cy + 20), fill=170, outline=85, width=2)
    elif motif == 2:
        # Trees on left and right
        for tx in (145, 655):
            draw.rectangle((tx - 10, 200, tx + 10, 275), fill=85, outline=0, width=2)
            draw.ellipse((tx - 46, 130, tx + 46, 214), fill=170, outline=0, width=3)
    elif motif == 3:
        # Warm hearts
        for hx, hy, hr in ((165, 155, 22), (635, 150, 20)):
            draw.ellipse((hx - hr, hy - hr, hx + 2, hy + 2), fill=170, outline=0, width=2)
            draw.ellipse((hx - 2, hy - hr, hx + hr, hy + 2), fill=170, outline=0, width=2)
            draw.polygon([(hx - hr, hy - 4), (hx + hr, hy - 4), (hx, hy + hr + 10)], fill=170, outline=0)
    elif motif == 4:
        # Celebratory stars
        for sx, sy, sr in ((150, 135, 24), (235, 115, 15), (645, 135, 24), (565, 115, 15)):
            pts = []
            for k in range(10):
                ang = math.radians(-90 + k * 36)
                rad = sr if k % 2 == 0 else sr // 2
                pts.append((sx + int(rad * math.cos(ang)), sy + int(rad * math.sin(ang))))
            draw.polygon(pts, fill=170, outline=0)
    else:
        # Crescent moon and twinkling stars
        mx, my = 155, 140
        draw.ellipse((mx - 34, my - 34, mx + 34, my + 34), fill=85, outline=0, width=3)
        draw.ellipse((mx - 14, my - 38, mx + 44, my + 24), fill=255)
        for sx, sy in ((230, 115), (610, 118), (665, 150), (575, 160)):
            draw.line((sx - 10, sy, sx + 10, sy), fill=0, width=2)
            draw.line((sx, sy - 10, sx, sy + 10), fill=0, width=2)

    # TuanTuan cat face emblem in the center of the scene
    cx, cy, cr = 400, 196, 62
    # Ears
    draw.polygon([(cx - 52, cy - 30), (cx - 42, cy - 86), (cx - 10, cy - 56)], fill=170, outline=0)
    draw.polygon([(cx + 52, cy - 30), (cx + 42, cy - 86), (cx + 10, cy - 56)], fill=170, outline=0)
    # Head
    draw.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=255, outline=0, width=4)
    # Eyes (sleepy arcs on final page, bright circles otherwise)
    if motif == 5:
        draw.arc((cx - 34, cy - 16, cx - 10, cy + 4), 0, 180, fill=0, width=3)
        draw.arc((cx + 10, cy - 16, cx + 34, cy + 4), 0, 180, fill=0, width=3)
    else:
        draw.ellipse((cx - 28, cy - 18, cx - 12, cy - 2), fill=0)
        draw.ellipse((cx + 12, cy - 18, cx + 28, cy - 2), fill=0)
        draw.ellipse((cx - 24, cy - 15, cx - 19, cy - 10), fill=255)
        draw.ellipse((cx + 16, cy - 15, cx + 21, cy - 10), fill=255)
    # Nose and smile
    draw.polygon([(cx - 6, cy + 4), (cx + 6, cy + 4), (cx, cy + 12)], fill=0)
    draw.arc((cx - 16, cy + 6, cx, cy + 22), 0, 180, fill=0, width=3)
    draw.arc((cx, cy + 6, cx + 16, cy + 22), 0, 180, fill=0, width=3)
    # Whiskers
    for dy in (-4, 8):
        draw.line((cx - 76, cy + dy, cx - 44, cy + dy + 2), fill=85, width=2)
        draw.line((cx + 44, cy + dy + 2, cx + 76, cy + dy), fill=85, width=2)

    # Text rendering
    font_path = _find_cjk_font_path()
    page_tag = f"{page_index + 1}/{PAGE_COUNT}"
    if font_path:
        try:
            header_font = ImageFont.truetype(font_path, 22)
            body_font = ImageFont.truetype(font_path, 26)
            draw.text((40, 31), title[:24], fill=0, font=header_font)
            draw.text((w - 50, 31), page_tag, fill=85, font=header_font, anchor="ra")
            lines = _wrap_text(text, 25, max_lines=3)
            for idx, line in enumerate(lines):
                draw.text((44, 334 + idx * 38), line, fill=0, font=body_font)
            return img.tobytes()
        except OSError:
            pass

    default_font = ImageFont.load_default()
    draw.text((w - 76, 36), page_tag, fill=0, font=default_font)
    # Decorative text-area guide lines when no CJK font is available
    for idx in range(3):
        ly = 356 + idx * 32
        draw.line((54, ly, w - 55, ly), fill=170, width=2)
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
    ) -> None:
        self.database = database
        self.catalog = catalog
        self.distribution = distribution
        self.provider_getter = provider_getter
        self.clock = clock
        self.audio_synthesizer = audio_synthesizer
        self._alloc_lock = threading.Lock()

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

    def _synthesize_audio(self, page_number: int, text: str) -> bytes:
        if self.audio_synthesizer is not None:
            pcm = self.audio_synthesizer(page_number, text)
            if not isinstance(pcm, (bytes, bytearray)) or len(pcm) < 2 or len(pcm) % 2 != 0:
                raise StudioError(500, "STUDIO_AUDIO_INVALID")
            if len(pcm) > kpb2.MAX_PAGE_PCM:
                raise StudioError(500, "STUDIO_AUDIO_INVALID")
            return bytes(pcm)
        return _default_page_chime(page_number - 1)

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

        rendered_pages = []
        for idx, page_text in enumerate(pages_text):
            mono, grey = render_page_frames(idx, title, page_text)
            pcm = self._synthesize_audio(idx + 1, page_text)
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

        return {
            "package_id": pkg["package_id"],
            "content_id": content_id,
            "revision": pkg["revision"],
            "title": pkg["title"],
            "sha256": pkg["sha256"],
            "bytes": pkg["bytes"],
            "pages": pages_text,
            "used_llm": used_llm,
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
