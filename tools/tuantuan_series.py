"""团团系列绘本（V8–V10）：从故事脚本生成 KPB2（含 v4 页内机关）书源目录，再用现有流水线编译。

故事脚本在 curriculum/stories/tuantuan/*.story.json（原创、3–5 岁、状态草稿）。
本工具做三件事，全部离线可复现，**不替成人审核**：

1. 插画：用 Pillow 画 800x480 的四灰阶精致插图（统一固件虎斑团团标准形象与丰富场景细节，兼容 1-bit 单色墨水屏）；
2. 朗读与机关音效：`--tts edge` 走现有流水线 content_pipeline.speech 的 Edge TTS 草稿；
   `--tts windows-sapi` 用已安装的 Windows 普通话语音；
   `--tts tone` 只生成轻柔的占位音（测试用，不是朗读）；
   若页面含 KPB2 v4 页内互动机关（`shake` / `face_down` / `dial_turn`），同步渲染 `page_XX_reveal.png` 与清脆揭晓音效 `reveal_XX.wav`；
3. 写出 book.json 和 DRAFT_STATUS.json。**默认 approved 全为 false**：成人逐页、
   逐题、逐段录音审核后手工改成 true，再 `python -m tools.story_pack pack --reviewed`。

用法：
  python -m tools.tuantuan_series build --output research_content/stories --tts edge
  python -m tools.tuantuan_series build --output build/tuantuan --tts tone      # 测试
  python -m tools.tuantuan_series pack-draft --output build/tuantuan-books     # CI：占位音、
      # 仅用于验证流水线，产出的 .kpb 不是给孩子的成品
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import wave

from tools import kpb2

ROOT = Path(__file__).resolve().parents[1]
STORY_DIR = ROOT / "curriculum" / "stories" / "tuantuan"
VOICE = "zh-CN-XiaoxiaoNeural"
RATE = 24000
W, H = 800, 480
ICON_SIZE = 96
CAPTION_BAR_BOX = (12, 430, W - 12, 478)  # y in [430..478], height 48px x width 776px

CJK_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/Deng.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
)
CJK_BOLD_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyhbd.ttf",
    "C:/Windows/Fonts/Dengb.ttf",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    *CJK_FONT_CANDIDATES,
)
_CJK_FONT_CACHE: dict[tuple[str, int], object] = {}


def _pil():
    from PIL import Image, ImageDraw

    return Image, ImageDraw


def _load_cjk_font(size: int):
    """Load a crisp CJK font (preferring Windows YaHei, then Ubuntu Noto CJK).

    Returns ``None`` gracefully on minimal CI containers without CJK fonts so
    callers skip caption text cleanly rather than crashing or drawing tofu boxes.
    """
    from PIL import ImageFont

    env_override = os.environ.get("LCP_CJK_FONT", "").strip()
    if env_override == "__none__":
        return None
    candidates = ([env_override] if env_override else []) + list(CJK_FONT_CANDIDATES)
    for raw_path in candidates:
        cache_key = (raw_path, size)
        if cache_key in _CJK_FONT_CACHE:
            return _CJK_FONT_CACHE[cache_key]
        p = Path(raw_path)
        if p.is_file():
            try:
                font = ImageFont.truetype(str(p), size)
                _CJK_FONT_CACHE[cache_key] = font
                return font
            except OSError:
                continue
    return None


def _load_cjk_bold_font(size: int):
    """Load a bold CJK font (preferring Microsoft YaHei Bold / NotoSansCJK Bold).

    Falls back cleanly through SimHei / YaHei Regular / Linux CJK fonts, or
    returns ``None`` when ``LCP_CJK_FONT=__none__`` or no CJK font is installed.
    """
    from PIL import ImageFont

    env_override = os.environ.get("LCP_CJK_FONT", "").strip()
    if env_override == "__none__":
        return None
    candidates = ([env_override] if env_override else []) + list(CJK_BOLD_FONT_CANDIDATES)
    for raw_path in candidates:
        cache_key = (f"bold:{raw_path}", size)
        if cache_key in _CJK_FONT_CACHE:
            return _CJK_FONT_CACHE[cache_key]
        p = Path(raw_path)
        if p.is_file():
            try:
                font = ImageFont.truetype(str(p), size)
                _CJK_FONT_CACHE[cache_key] = font
                return font
            except OSError:
                continue
    return None


def _draw_mini_sparkle(draw, cx: float, cy: float, r: float = 5.5) -> None:
    """Draw a crisp 4-point vector sparkle (avoids missing emoji glyphs across OSes)."""
    pts = []
    for k in range(8):
        rr = r if k % 2 == 0 else r * 0.34
        ang = -math.pi / 2 + k * math.pi / 4
        pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
    draw.polygon(pts, fill=255, outline=0, width=2)
    draw.ellipse((cx - 1, cy - 1, cx + 1, cy + 1), fill=0)


def _draw_vcentered_text(draw, x: float, y_mid: float, text: str, *, font, fill: int = 0) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    ty = round(y_mid - (bbox[1] + bbox[3]) / 2.0)
    draw.text((round(x), ty), text, fill=fill, font=font)


def _fit_single_line_zh(draw, text: str, font, max_px: float) -> str:
    clean = " ".join(text.replace("\n", " ").split()).strip()
    if not clean:
        return ""
    if draw.textlength(clean, font=font) <= max_px:
        return clean
    # Gentle condensation before ellipsis truncation
    compact = (
        clean.replace("“", "")
        .replace("”", "")
        .replace("——", "·")
        .replace("，", " ")
        .replace("。", " ")
    )
    compact = " ".join(compact.split()).strip()
    if compact and draw.textlength(compact, font=font) <= max_px:
        return compact
    src = clean
    ell = "…"
    lo, hi = 1, len(src)
    best = ell
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = src[:mid].rstrip(" ，。、！？：；“”") + ell
        if draw.textlength(cand, font=font) <= max_px:
            best = cand
            lo = mid + 1
        else:
            hi = mid - 1
    return best


BOOK_ACTION_BADGE_ZH: dict[tuple[str, str], str] = {
    ("tuantuan_garden", "shake"): "陪读：轻摇浇花",
    ("tuantuan_rain", "shake"): "陪读：轻摇雨伞",
    ("tuantuan_market", "dial_turn"): "陪读：转拨轮装果",
    ("tuantuan_doctor", "dial_turn"): "陪读：转拨轮听心跳",
    ("tuantuan_share", "dial_turn"): "陪读：转拨轮分点心",
    ("tuantuan_moon", "face_down"): "扣下翻开找月亮",
    ("interactive_test", "shake"): "陪读：轻摇落果",
    ("interactive_test", "face_down"): "扣下翻开看星星",
    ("interactive_test", "dial_turn"): "转拨轮开八音盒",
}

ACTION_BADGE_FALLBACK_ZH: dict[str, str] = {
    "shake": "陪读：轻轻摇一摇",
    "face_down": "陪读：扣下再翻开",
    "dial_turn": "陪读：轻轻转拨轮",
}

BOOK_REVEAL_CAPTION_ZH: dict[tuple[str, int], tuple[str, str]] = {
    ("tuantuan_garden", 8): ("水珠洒在花坛里，大花朵盛开啦，小蝴蝶也飞来跳舞！", "花儿开啦！"),
    ("tuantuan_rain", 5): ("晶莹的水珠弹开，雨停后的天空露出了弯弯彩虹！", "彩虹出来啦！"),
    ("tuantuan_market", 7): ("红苹果和黄香蕉整整齐齐装满了小竹篮！", "竹篮装满啦！"),
    ("tuantuan_doctor", 4): ("听到温暖心跳节拍啦 · 小熊医生用什么听心跳？", ""),
    ("tuantuan_share", 6): ("美味点心分进好朋友碗里，大家开心地唱起歌！", "点心分好啦！"),
    ("tuantuan_moon", 2): ("厚云朵轻轻飘开，笑眯眯的弯月亮出来啦！", "找到弯月亮啦！"),
    ("interactive_test", 1): ("红彤彤的大苹果咕噜噜落到草地上啦！", "苹果落下来啦！"),
    ("interactive_test", 2): ("团团松开小爪子，夜空亮起满天星星与弯月亮！", "星星亮起来啦！"),
    ("interactive_test", 3): ("八音盒转出动听音符啦 · 你最喜欢哪个小动物？", ""),
}

BOOK_ACTION_BEFORE_LEFT_OVERRIDES: dict[tuple[str, int], str] = {
    ("tuantuan_garden", 8): "花坛冒出圆鼓鼓花苞，轻摇洒水壶看花朵盛开吧！",
    ("tuantuan_rain", 5): "小雨快停啦！轻摇小雨伞弹开水珠看看天空吧！",
    ("tuantuan_market", 7): "妈妈带团团挑水果，转转拨轮装满小竹篮吧！",
    ("tuantuan_doctor", 4): "轮到团团当小医生，转拨轮移动听诊器听心跳吧！",
    ("tuantuan_share", 6): "铺开野餐垫，转转拨轮把点心分给好朋友吧！",
    ("tuantuan_moon", 2): "厚云朵藏住月亮啦，扣下再翻开躲猫猫找月亮吧！",
    ("interactive_test", 2): "团团捂眼睛躲猫猫，扣下来再翻开看星星吧！",
    ("interactive_test", 3): "星星八音盒静悄悄，转拨轮听音符跳出来吧！",
}

BOOK_QUESTION_LEFT_OVERRIDES: dict[tuple[str, int], str] = {
    ("rainy_post_office", 2): "圆卡送小鸟，方卡送小狗 · 你想先给谁送卡？",
    ("turn_taking_wagon", 2): "他们都想先推小木车 · 先邀请还是停下商量？",
    ("tuantuan_road", 2): "左边是花园，右边是小河 · 团团走哪条路呢？",
    ("tuantuan_garden", 2): "篮里有胡萝卜籽和苹果苗 · 今天先种哪一样？",
    ("tuantuan_market", 2): "左边果果摊，右边蔬菜摊 · 先去哪边帮忙呢？",
    ("tuantuan_market", 3): "妈妈请团团数出三个红苹果 · 哪张卡是三个？",
    ("tuantuan_market", 5): "妈妈请团团数出两根胡萝卜 · 哪张卡是两个？",
    ("tuantuan_rain", 3): "小青蛙举着荷叶伞唱歌 · 它拿什么当雨伞呀？",
    ("tuantuan_rain", 6): "蓝天架起弯弯彩虹桥 · 雨停后天上出现了什么？",
    ("tuantuan_share", 3): "滑梯口小小的 · 大家一起玩滑梯应该怎么做？",
    ("tuantuan_sleep", 3): "团团把床边玩具安顿好 · 娃娃和小球更喜欢哪个？",
}

BOOK_OPT_SHORT_MAP: dict[str, str] = {
    "排好队轮流玩": "排好队",
    "挤在一起抢着上": "挤着抢",
    "爱心听诊器": "听诊器",
}

BOOK_SHORT_TITLES_ZH: dict[str, str] = {
    "tuantuan_road": "走哪条路",
    "tuantuan_star": "小星星",
    "tuantuan_sleep": "睡觉啦",
    "tuantuan_garden": "小菜园",
    "tuantuan_rain": "下雨天",
    "tuantuan_market": "去买菜",
    "tuantuan_doctor": "勇敢团团",
    "tuantuan_share": "轮流玩",
    "tuantuan_moon": "小月亮",
    "rainy_post_office": "雨天邮局",
    "turn_taking_wagon": "推小木车",
    "interactive_test": "互动绘本",
}

BOOK_DEFAULT_TOTAL_PAGES: dict[str, int] = {
    "tuantuan_road": 8,
    "tuantuan_star": 6,
    "tuantuan_sleep": 6,
    "tuantuan_garden": 8,
    "tuantuan_rain": 7,
    "tuantuan_market": 8,
    "tuantuan_doctor": 7,
    "tuantuan_share": 7,
    "tuantuan_moon": 6,
    "rainy_post_office": 9,
    "turn_taking_wagon": 9,
    "interactive_test": 4,
}


def _short_book_title_zh(book_id: str, raw_title: str = "") -> str:
    if book_id in BOOK_SHORT_TITLES_ZH:
        return BOOK_SHORT_TITLES_ZH[book_id]
    clean = raw_title.strip().rstrip("？?！!")
    for prefix in ("团团的", "团团和", "团团"):
        if clean.startswith(prefix) and len(clean) > len(prefix) + 1:
            clean = clean[len(prefix):]
            break
    for suffix in ("机关书", "绘本"):
        if clean.endswith(suffix) and len(clean) > len(suffix) + 1:
            clean = clean[:-len(suffix)]
    if clean:
        return clean[:4]
    return "绘本"


def _format_question_badge_zh(question: dict) -> str:
    options = question.get("options") or []
    opt_labels = []
    for opt in options:
        raw_lbl = str(opt.get("label", "")).strip()
        short_lbl = BOOK_OPT_SHORT_MAP.get(raw_lbl, raw_lbl)
        if len(short_lbl) > 4:
            short_lbl = short_lbl[:4]
        if short_lbl:
            opt_labels.append(short_lbl)
    joined = " / ".join(opt_labels)
    if any("goto" in o for o in options):
        prefix = "选路："
    elif "answer" in question:
        prefix = "问答："
    else:
        prefix = "选一选："
    return f"{prefix}{joined}" if joined else prefix.rstrip("：")


def _resolve_book_caption_parts(
    *,
    caption_text: str,
    book_id: str = "",
    page_number: int = 0,
    action: str | None = None,
    revealed: bool = False,
    question: dict | None = None,
) -> tuple[str, str, bool]:
    """Return ``(left_story_text, right_badge_text, badge_has_sparkle)``."""
    base_text = caption_text.strip()
    norm_action = action.strip().lower() if isinstance(action, str) and action.strip() else None

    # 1) In-page KPB2 v4 action BEFORE reveal: guide parent on the gesture/dial cue
    if norm_action and not revealed:
        left_before = BOOK_ACTION_BEFORE_LEFT_OVERRIDES.get((book_id, page_number), base_text)
        badge = (
            BOOK_ACTION_BADGE_ZH.get((book_id, norm_action))
            or ACTION_BADGE_FALLBACK_ZH.get(norm_action, "陪读：互动试一试")
        )
        return left_before, badge, False

    # 2) In-page KPB2 v4 action AFTER reveal
    if norm_action and revealed:
        rev_pair = BOOK_REVEAL_CAPTION_ZH.get((book_id, page_number))
        if question:
            left_txt = rev_pair[0] if rev_pair and rev_pair[0] else f"{base_text} · {question.get('prompt', '')}"
            return left_txt, _format_question_badge_zh(question), False
        if rev_pair:
            return rev_pair[0], rev_pair[1], True
        fallback_reveal = {
            "shake": "花儿与惊喜变出来啦！",
            "face_down": "神秘画面揭晓啦！",
            "dial_turn": "机关打开啦！",
        }.get(norm_action, "惊喜揭晓啦！")
        return base_text, fallback_reveal, True

    # 3) Branching / comprehension / preference question page
    if question:
        override_left = BOOK_QUESTION_LEFT_OVERRIDES.get((book_id, page_number))
        if override_left:
            left_txt = override_left
        else:
            q_prompt = str(question.get("prompt", "")).strip()
            if q_prompt and "？" not in base_text and "?" not in base_text:
                left_txt = f"{base_text.rstrip('。！')} · {q_prompt}"
            else:
                left_txt = base_text
        return left_txt, _format_question_badge_zh(question), False

    # 4) Plain narration page
    return base_text, "", False


class Art:
    """Warm 4-greyscale illustration kit aligned with the firmware tabby TuanTuan.

    Shades strictly anchor around the 4 ePaper grey levels (0, 85, 170, 255)
    with bold black outlines so both 4-grey and 1-bit threshold/dither modes
    preserve clear silhouettes, depth, and facial expressions.
    """

    def __init__(self, width: int = W, height: int = H, bg_lum: int = 255) -> None:
        image, draw = _pil()
        self.w = width
        self.h = height
        self.bg_kind = "day"
        self._bg_snapshot = None
        self.image = image.new("L", (width, height), bg_lum)
        self.d = draw.Draw(self.image)

    # helpers -------------------------------------------------------
    def _grass_tuft(self, x: float, y: float, s: float = 14) -> None:
        d = self.d
        for dx, tip_x, tip_y in ((-0.45, -0.75, -0.85), (0.0, 0.05, -1.05), (0.45, 0.78, -0.82)):
            d.line((x + dx * s * 0.4, y, x + tip_x * s, y + tip_y * s), fill=0, width=3)

    def _tiny_blossom(self, x: float, y: float, r: float = 7) -> None:
        d = self.d
        for k in range(5):
            ang = k * math.tau / 5
            px, py = x + math.cos(ang) * r, y + math.sin(ang) * r
            d.ellipse((px - r * 0.55, py - r * 0.55, px + r * 0.55, py + r * 0.55),
                      fill=255, outline=0, width=2)
        d.ellipse((x - r * 0.35, y - r * 0.35, x + r * 0.35, y + r * 0.35), fill=85, outline=0, width=1)

    def _fence_row(self, y_top: int, y_bot: int, x0: int = 24, x1: int = W - 24, step: int = 58) -> None:
        d = self.d
        # Horizontal rails
        for ry in (y_top + (y_bot - y_top) * 0.34, y_top + (y_bot - y_top) * 0.72):
            d.rectangle((x0, ry - 5, x1, ry + 5), fill=170, outline=0, width=2)
        # Pointed white pickets with wood grain line
        pw = 18
        for px in range(x0 + 8, x1 - 8, step):
            pts = [
                (px - pw // 2, y_bot),
                (px - pw // 2, y_top + 14),
                (px, y_top),
                (px + pw // 2, y_top + 14),
                (px + pw // 2, y_bot),
            ]
            d.polygon(pts, fill=255, outline=0, width=2)
            d.line((px, y_top + 16, px, y_bot - 6), fill=170, width=1)

    # backgrounds ---------------------------------------------------
    def background(self, kind: str) -> None:
        self.bg_kind = kind
        d = self.d
        if kind == "day":
            d.rectangle((0, 0, W, 326), fill=255)
            # Soft distant rolling hills
            d.chord((-90, 250, 430, 430), 180, 360, fill=170, outline=85, width=2)
            d.chord((340, 262, 890, 440), 180, 360, fill=170, outline=85, width=2)
            d.rectangle((0, 326, W, H), fill=170)
            d.line((0, 326, W, 326), fill=0, width=4)
            for gx, gy in ((72, 366), (168, 414), (488, 362), (698, 412), (748, 365)):
                self._grass_tuft(gx, gy, 14)
            for fx, fy in ((118, 392), (642, 390)):
                self._tiny_blossom(fx, fy, 8)
        elif kind == "night":
            d.rectangle((0, 0, W, H), fill=85)
            # Soft glowing cloud layers drifting above horizon
            for cx, cy, cr in ((130, 338, 46), (220, 348, 38), (580, 334, 48), (685, 346, 40)):
                d.ellipse((cx - cr * 1.3, cy - cr * 0.65, cx + cr * 1.3, cy + cr * 0.65),
                          fill=170, outline=0, width=2)
            for sx, sy in ((64, 54), (248, 46), (446, 58), (736, 52), (96, 168), (728, 184)):
                d.line((sx - 6, sy, sx + 6, sy), fill=255, width=3)
                d.line((sx, sy - 6, sx, sy + 6), fill=255, width=3)
            d.rectangle((0, 382, W, H), fill=0)
            d.line((0, 382, W, 382), fill=170, width=3)
            d.line((0, 386, W, 386), fill=255, width=1)
        elif kind == "room":
            d.rectangle((0, 0, W, 352), fill=255)
            # Cozy subtle wallpaper stripe & wainscoting trim
            for wx in range(56, W, 96):
                d.line((wx, 18, wx, 292), fill=170, width=1)
            d.rectangle((0, 296, W, 352), fill=170, outline=0, width=3)
            d.line((0, 304, W, 304), fill=255, width=2)
            # Warm wooden floorboards
            d.rectangle((0, 352, W, H), fill=170)
            d.line((0, 352, W, 352), fill=0, width=4)
            for fy in (386, 420):
                d.line((0, fy, W, fy), fill=85, width=2)
            for fx, fy0, fy1 in ((140, 352, 386), (420, 386, 420), (660, 352, 386)):
                d.line((fx, fy0, fx, fy1), fill=85, width=2)
        elif kind == "water":
            d.rectangle((0, 0, W, 248), fill=255)
            d.chord((-60, 198, 360, 310), 180, 360, fill=170, outline=0, width=2)
            d.chord((450, 204, 860, 312), 180, 360, fill=170, outline=0, width=2)
            d.rectangle((0, 248, W, H), fill=170)
            d.line((0, 248, W, 248), fill=0, width=4)
            # Reeds at pond edge & shimmering water ripples
            for rx in (58, 74, 728, 744):
                d.line((rx, 252, rx - 4, 200), fill=0, width=4)
                d.ellipse((rx - 7, 194, rx + 2, 214), fill=85, outline=0, width=2)
            for y in (282, 326, 370):
                d.arc((64, y, 212, y + 28), 195, 345, fill=255, width=4)
                d.arc((64, y + 3, 212, y + 31), 200, 340, fill=0, width=2)
                d.arc((430, y + 10, 586, y + 38), 195, 345, fill=255, width=4)
                d.arc((430, y + 13, 586, y + 41), 200, 340, fill=0, width=2)
        elif kind == "garden":
            d.rectangle((0, 0, W, 286), fill=255)
            # Charming garden picket fence
            self._fence_row(216, 294, 18, W - 18, 62)
            # Lush grass band with flower clusters
            d.rectangle((0, 294, W, 366), fill=170)
            d.line((0, 294, W, 294), fill=0, width=4)
            for gx in (58, 152, 342, 468, 736):
                self._grass_tuft(gx, 342, 13)
            for fx, fy in ((96, 326), (702, 324)):
                self._tiny_blossom(fx, fy, 8)
            # Rich tilled soil bed
            d.rectangle((0, 366, W, H), fill=85)
            d.line((0, 366, W, 366), fill=0, width=4)
            for y in (392, 418):
                d.line((36, y, W - 36, y), fill=170, width=3)
                for dot_x in range(80, W - 60, 110):
                    d.ellipse((dot_x - 3, y - 8, dot_x + 3, y - 4), fill=255)
        elif kind == "rain":
            d.rectangle((0, 0, W, 330), fill=170)
            # Soft layered rain cloud valence at top
            for cx, cw in ((110, 95), (270, 110), (450, 105), (640, 115), (760, 85)):
                d.ellipse((cx - cw, -36, cx + cw, 44), fill=255, outline=85, width=2)
            for rx in range(54, W - 40, 92):
                ry = 74 + (rx * 17) % 140
                d.line((rx, ry, rx - 10, ry + 24), fill=85, width=3)
            d.rectangle((0, 330, W, H), fill=85)
            d.line((0, 330, W, 330), fill=0, width=4)
            for px, py in ((168, 396), (618, 402)):
                d.ellipse((px - 78, py - 16, px + 78, py + 16), fill=255, outline=0, width=3)
                d.arc((px - 46, py - 8, px + 46, py + 8), 10, 170, fill=85, width=2)
        elif kind == "clinic":
            d.rectangle((0, 0, W, 350), fill=255)
            # Warm clinic wall dado rail & friendly cross emblem
            d.rectangle((0, 298, W, 350), fill=170)
            d.line((0, 298, W, 298), fill=0, width=3)
            d.line((0, 350, W, 350), fill=0, width=4)
            d.rounded_rectangle((54, 54, 118, 118), radius=12, fill=255, outline=0, width=4)
            d.rectangle((81, 66, 91, 106), fill=85, outline=0, width=2)
            d.rectangle((66, 81, 106, 91), fill=85, outline=0, width=2)
            d.rectangle((0, 350, W, H), fill=170)
            for tx in range(80, W, 120):
                d.line((tx, 350, tx - 24, 424), fill=255, width=2)
            d.line((0, 404, W, 404), fill=255, width=2)
        elif kind == "park":
            d.rectangle((0, 0, W, 308), fill=255)
            # Distant park bushes along horizon
            for bx in (70, 150, 640, 730):
                d.chord((bx - 56, 266, bx + 56, 348), 180, 360, fill=170, outline=0, width=3)
            d.rectangle((0, 308, W, H), fill=170)
            d.line((0, 308, W, 308), fill=0, width=4)
            d.polygon([(0, 402), (W, 376), (W, 420), (0, 422)], fill=255, outline=0, width=3)
            for gx, gy in ((86, 362), (312, 352), (694, 364)):
                self._grass_tuft(gx, gy, 13)
            self._tiny_blossom(196, 372, 8)
        elif kind == "market":
            d.rectangle((0, 0, W, 326), fill=255)
            # Festive market bunting flags across top sky
            d.line((20, 36, W - 20, 52), fill=0, width=3)
            for idx, fx in enumerate(range(60, W - 60, 76)):
                fy = 36 + (fx - 20) * 16 // (W - 40)
                shade = 85 if idx % 2 == 0 else 170
                d.polygon([(fx - 19, fy), (fx + 19, fy + 1), (fx, fy + 30)],
                          fill=shade, outline=0, width=3)
            d.rectangle((0, 326, W, H), fill=170)
            d.line((0, 326, W, 326), fill=0, width=4)
            for cx in range(60, W - 40, 110):
                d.rounded_rectangle((cx - 26, 362, cx + 26, 378), radius=4, fill=255, outline=85, width=2)
        else:
            raise ValueError(f"unknown background {kind}")
        self._bg_snapshot = self.image.copy()

    # props ---------------------------------------------------------
    def sun(self, x, y, s):
        d = self.d
        for k in range(10):
            a = k * math.tau / 10
            r1 = s * (1.58 if k % 2 == 0 else 1.40)
            d.line((x + math.cos(a) * s * 1.16, y + math.sin(a) * s * 1.16,
                    x + math.cos(a) * r1, y + math.sin(a) * r1), fill=0, width=5)
        d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=5)
        d.ellipse((x - s * 0.72, y - s * 0.72, x + s * 0.72, y + s * 0.72), fill=170)
        d.ellipse((x - s * 0.56, y - s * 0.56, x + s * 0.56, y + s * 0.56), fill=255)

    def moon(self, x, y, s):
        d_off, r2, tilt = 0.55, 0.85, -0.22
        ix = (1.0 + d_off * d_off - r2 * r2) / (2.0 * d_off)
        iy = math.sqrt(max(0.0, 1.0 - ix * ix))
        t1_a = math.atan2(iy, ix)
        t1_b = math.tau - t1_a
        t2_a = math.tau + math.atan2(-iy, ix - d_off)
        t2_b = math.atan2(iy, ix - d_off)
        ct, st = math.cos(tilt), math.sin(tilt)
        pts = []
        for k in range(25):
            a = t1_a + (t1_b - t1_a) * k / 24.0
            px, py = math.cos(a), math.sin(a)
            pts.append((x + (px * ct - py * st) * s, y + (px * st + py * ct) * s))
        for k in range(1, 24):
            a = t2_a + (t2_b - t2_a) * k / 24.0
            px, py = d_off + r2 * math.cos(a), r2 * math.sin(a)
            pts.append((x + (px * ct - py * st) * s, y + (px * st + py * ct) * s))
        self.d.polygon(pts, fill=255, outline=0, width=5)

    def smiling_moon(self, x, y, s):
        self.moon(x, y, s)
        d = self.d
        # Gentle smiling closed eye & rosy cheek centered inside the plump white crescent
        d.arc((x - s * 0.76, y - s * 0.12, x - s * 0.44, y + s * 0.12), 15, 165, fill=0, width=4)
        d.ellipse((x - s * 0.80, y + s * 0.14, x - s * 0.54, y + s * 0.30), fill=170)
        d.arc((x - s * 0.62, y + s * 0.18, x - s * 0.32, y + s * 0.40), 20, 155, fill=0, width=4)

    def star(self, x, y, s, *, outline=0, width=4):
        pts = []
        for k in range(10):
            r = s if k % 2 == 0 else s * 0.45
            a = -math.pi / 2 + k * math.pi / 5
            pts.append((x + math.cos(a) * r, y + math.sin(a) * r))
        self.d.polygon(pts, fill=255, outline=outline, width=max(4, width))

    def cloud(self, x, y, s):
        d = self.d
        lobes = ((-s * 0.85, s * 0.08, s * 0.56), (0, -s * 0.12, s * 0.76), (s * 0.85, s * 0.10, s * 0.54))
        for dx, dy, r in lobes:
            d.ellipse((x + dx - r - 5, y + dy - r - 5, x + dx + r + 5, y + dy + r + 5), fill=0)
        d.rounded_rectangle((x - s * 1.33, y - s * 0.13, x + s * 1.31, y + s * 0.63), radius=16, fill=0)
        for dx, dy, r in lobes:
            d.ellipse((x + dx - r, y + dy - r, x + dx + r, y + dy + r), fill=255)
        d.rounded_rectangle((x - s * 1.26, y - s * 0.08, x + s * 1.24, y + s * 0.56), radius=14, fill=255)
        d.arc((x - s * 0.55, y + s * 0.05, x + s * 0.25, y + s * 0.42), 20, 160, fill=170, width=4)

    def thick_cloud_curtain(self, x, y, s):
        # Overlapping dense clouds with a tiny moon tip peeking behind
        self.moon(x + s * 0.18, y - s * 0.42, s * 0.52)
        self.cloud(x - s * 0.55, y - s * 0.08, s * 0.78)
        self.cloud(x + s * 0.52, y + s * 0.06, s * 0.82)
        self.sleepy_cloud(x, y + s * 0.18, s * 0.86)

    def tree(self, x, y, s):
        d = self.d
        # Trunk with bark lines & roots
        d.polygon([
            (x - s * 0.16, y - s * 0.05),
            (x + s * 0.16, y - s * 0.05),
            (x + s * 0.24, y + s),
            (x - s * 0.24, y + s),
        ], fill=85, outline=0, width=5)
        d.line((x - s * 0.03, y + s * 0.18, x - s * 0.05, y + s * 0.82), fill=0, width=3)
        # Layered leafy crown
        for dx, dy, rx, ry in ((-0.42, -0.22, 0.52, 0.44), (0.42, -0.20, 0.52, 0.44), (0.0, -0.52, 0.66, 0.54)):
            d.ellipse((x + s * (dx - rx), y + s * (dy - ry), x + s * (dx + rx), y + s * (dy + ry)),
                      fill=170, outline=0, width=5)
        d.arc((x - s * 0.42, y - s * 0.86, x + s * 0.28, y - s * 0.32), 200, 320, fill=255, width=4)

    def flower(self, x, y, s):
        d = self.d
        d.line((x, y, x, y + s * 1.50), fill=0, width=5)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.34 - s * 0.28, y + s * 0.62,
                       x + sx * s * 0.34 + s * 0.28, y + s * 0.96), fill=170, outline=0, width=4)
        for k in range(6):
            a = k * math.pi / 3
            cx, cy = x + math.cos(a) * s * 0.58, y + math.sin(a) * s * 0.58
            d.ellipse((cx - s * 0.38, cy - s * 0.38, cx + s * 0.38, cy + s * 0.38),
                      fill=255, outline=0, width=4)
        d.ellipse((x - s * 0.32, y - s * 0.32, x + s * 0.32, y + s * 0.32), fill=85, outline=0, width=4)
        d.ellipse((x - s * 0.12, y - s * 0.16, x - s * 0.02, y - s * 0.06), fill=255)

    def flower_bud(self, x, y, s):
        d = self.d
        d.line((x, y + s * 0.15, x, y + s * 1.42), fill=0, width=6)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.40 - s * 0.34, y + s * 0.60,
                       x + sx * s * 0.40 + s * 0.34, y + s * 1.00), fill=170, outline=0, width=4)
        # Closed plump tulip-like bud with calyx leaves
        d.ellipse((x - s * 0.46, y - s * 0.64, x + s * 0.46, y + s * 0.32),
                  fill=255, outline=0, width=5)
        d.arc((x - s * 0.22, y - s * 0.56, x + s * 0.22, y + s * 0.16), 70, 270, fill=85, width=4)
        d.polygon([(x - s * 0.48, y + s * 0.24), (x, y - s * 0.06), (x + s * 0.48, y + s * 0.24),
                   (x, y + s * 0.38)], fill=85, outline=0, width=4)

    def blooming_flower(self, x, y, s):
        d = self.d
        d.line((x, y + s * 0.15, x, y + s * 1.56), fill=0, width=6)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.48 - s * 0.38, y + s * 0.74,
                       x + sx * s * 0.48 + s * 0.38, y + s * 1.14), fill=170, outline=0, width=4)
        for k in range(8):
            a = k * math.pi / 4
            cx, cy = x + math.cos(a) * s * 0.72, y + math.sin(a) * s * 0.72
            shade = 255 if k % 2 == 0 else 170
            d.ellipse((cx - s * 0.43, cy - s * 0.43, cx + s * 0.43, cy + s * 0.43),
                      fill=shade, outline=0, width=4)
        d.ellipse((x - s * 0.45, y - s * 0.45, x + s * 0.45, y + s * 0.45), fill=85, outline=0, width=5)
        # Happy smiling blossom center + sparkle
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.15 - 3.5, y - s * 0.10 - 3.5,
                       x + sx * s * 0.15 + 3.5, y - s * 0.10 + 3.5), fill=255)
        d.arc((x - s * 0.18, y - s * 0.02, x + s * 0.18, y + s * 0.20), 15, 165, fill=255, width=3)
        self.star(x - s * 1.05, y - s * 0.85, s * 0.22, outline=0, width=3)
        self.star(x + s * 1.08, y - s * 0.72, s * 0.18, outline=0, width=3)

    def butterfly(self, x, y, s):
        d = self.d
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.72 - s * 0.68, y - s * 0.88,
                       x + sx * s * 0.72 + s * 0.68, y + s * 0.12), fill=255, outline=0, width=4)
            d.ellipse((x + sx * s * 0.56 - s * 0.48, y - s * 0.05,
                       x + sx * s * 0.56 + s * 0.48, y + s * 0.72), fill=170, outline=0, width=4)
            d.ellipse((x + sx * s * 0.72 - s * 0.20, y - s * 0.52,
                       x + sx * s * 0.72 + s * 0.20, y - s * 0.18), fill=85, outline=0, width=3)
        d.rounded_rectangle((x - s * 0.13, y - s * 0.58, x + s * 0.13, y + s * 0.72),
                            radius=5, fill=0)
        for sx in (-1, 1):
            d.arc((x + (0 if sx > 0 else -s * 0.55), y - s * 1.05,
                   x + (s * 0.55 if sx > 0 else 0), y - s * 0.45),
                  200 if sx > 0 else 220, 340, fill=0, width=4)

    def ball(self, x, y, s):
        d = self.d
        d.ellipse((x - s * 0.85, y + s * 0.80, x + s * 0.85, y + s * 1.06), fill=170)
        d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=5)
        d.pieslice((x - s, y - s, x + s, y + s), 200, 340, fill=170, outline=0, width=4)
        d.arc((x - s, y - s * 0.42, x + s, y + s * 0.42), 0, 180, fill=0, width=4)
        d.ellipse((x - s * 0.36, y - s * 0.58, x - s * 0.12, y - s * 0.36), fill=255)

    def path(self, x, y, s):
        self.d.polygon([(x - s * 0.28, 422), (x + s * 0.28, 422), (x + s * 0.22, min(420, y + s * 0.5)),
                        (x + s * 1.92, y - s * 0.4), (x + s * 1.60, y - s * 0.58),
                        (x, y + s * 0.18), (x - s * 1.60, y - s * 0.58), (x - s * 1.92, y - s * 0.4),
                        (x - s * 0.22, min(420, y + s * 0.5))], fill=255, outline=0, width=5)

    def bunny(self, x, y, s):
        d = self.d
        lw = max(4, min(6, round(s * 0.068)))
        d.ellipse((x - s * 0.82, y + s * 0.98, x + s * 0.82, y + s * 1.24), fill=170)
        d.ellipse((x + s * 0.65, y + s * 0.55, x + s * 1.12, y + s * 1.00), fill=255, outline=0, width=lw - 1)
        d.ellipse((x - s * 0.86, y - s * 0.12, x + s * 0.86, y + s * 1.16), fill=255, outline=0, width=lw)
        d.ellipse((x - s * 0.50, y + s * 0.22, x + s * 0.50, y + s * 1.00), fill=170)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.34 - s * 0.21, y - s * 2.00,
                       x + sx * s * 0.34 + s * 0.21, y - s * 0.66), fill=255, outline=0, width=lw)
            d.ellipse((x + sx * s * 0.34 - s * 0.10, y - s * 1.76,
                       x + sx * s * 0.34 + s * 0.10, y - s * 0.84), fill=170)
        d.ellipse((x - s * 0.66, y - s * 0.98, x + s * 0.66, y + s * 0.22), fill=255, outline=0, width=lw)
        for sx in (-1, 1):
            ex, ey = x + sx * s * 0.25, y - s * 0.46
            r = max(5, s * 0.12)
            d.ellipse((ex - r, ey - r * 1.15, ex + r, ey + r * 1.15), fill=0)
            d.ellipse((ex - r * 0.45, ey - r * 0.65, ex + r * 0.15, ey - r * 0.05), fill=255)
            d.ellipse((ex + sx * s * 0.18 - s * 0.11, y - s * 0.26,
                       ex + sx * s * 0.18 + s * 0.11, y - s * 0.12), fill=170)
        d.polygon([(x - s * 0.09, y - s * 0.30), (x + s * 0.09, y - s * 0.30),
                   (x, y - s * 0.18)], fill=85, outline=0, width=2)
        d.arc((x - s * 0.18, y - s * 0.20, x, y - s * 0.04), 10, 170, fill=0, width=max(3, lw - 1))
        d.arc((x, y - s * 0.20, x + s * 0.18, y - s * 0.04), 10, 170, fill=0, width=max(3, lw - 1))

    def duck(self, x, y, s):
        d = self.d
        lw = max(4, min(6, round(s * 0.072)))
        d.ellipse((x - s * 0.85, y + s * 0.66, x + s * 0.85, y + s * 0.92), fill=170)
        d.ellipse((x - s, y - s * 0.36, x + s * 0.92, y + s * 0.80), fill=255, outline=0, width=lw)
        d.arc((x - s * 0.55, y - s * 0.10, x + s * 0.38, y + s * 0.52), 15, 170, fill=0, width=lw)
        d.ellipse((x + s * 0.32, y - s * 1.02, x + s * 1.26, y - s * 0.08), fill=255, outline=0, width=lw)
        d.polygon([(x + s * 1.20, y - s * 0.66), (x + s * 1.78, y - s * 0.50),
                   (x + s * 1.20, y - s * 0.34)], fill=85, outline=0, width=max(3, lw - 1))
        ex, ey = x + s * 0.84, y - s * 0.64
        d.ellipse((ex - s * 0.11, ey - s * 0.12, ex + s * 0.11, ey + s * 0.12), fill=0)
        d.ellipse((ex - s * 0.04, ey - s * 0.06, ex + s * 0.03, ey + s * 0.01), fill=255)

    def fish(self, x, y, s):
        d = self.d
        d.polygon([(x - s * 0.88, y), (x - s * 1.66, y - s * 0.54), (x - s * 1.66, y + s * 0.54)],
                  fill=170, outline=0, width=5)
        d.ellipse((x - s, y - s * 0.54, x + s, y + s * 0.54), fill=255, outline=0, width=5)
        d.arc((x - s * 0.22, y - s * 0.36, x + s * 0.18, y + s * 0.36), 110, 250, fill=0, width=4)
        ex, ey = x + s * 0.48, y - s * 0.12
        d.ellipse((ex - s * 0.12, ey - s * 0.12, ex + s * 0.12, ey + s * 0.12), fill=0)
        d.ellipse((ex - s * 0.04, ey - s * 0.06, ex + s * 0.03, ey + s * 0.01), fill=255)

    def doll(self, x, y, s):
        d = self.d
        d.ellipse((x - s * 0.52, y - s * 1.42, x + s * 0.52, y - s * 0.38), fill=255, outline=0, width=5)
        d.rounded_rectangle((x - s * 0.72, y - s * 0.40, x + s * 0.72, y + s * 0.90), s * 0.22,
                            fill=170, outline=0, width=5)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.18 - s * 0.08, y - s * 0.98,
                       x + sx * s * 0.18 + s * 0.08, y - s * 0.82), fill=0)
        d.arc((x - s * 0.18, y - s * 0.82, x + s * 0.18, y - s * 0.62), 15, 165, fill=0, width=4)
        self.star(x, y + s * 0.24, s * 0.24, outline=0, width=3)

    def window(self, x, y, s):
        d = self.d
        glass_fill = 85 if self.bg_kind == "night" else 170
        d.rounded_rectangle((x - s, y - s * 0.88, x + s, y + s * 0.88),
                            radius=10, fill=glass_fill, outline=0, width=6)
        # Muntin crossbars
        d.line((x, y - s * 0.88, x, y + s * 0.88), fill=0, width=5)
        d.line((x - s, y, x + s, y), fill=0, width=5)
        # Draped side curtains with tie-backs
        for sx in (-1, 1):
            cx = x + sx * s * 0.88
            d.rounded_rectangle((cx - s * 0.22, y - s * 0.92, cx + s * 0.22, y + s * 0.88),
                                radius=10, fill=255, outline=0, width=4)
            d.line((cx - s * 0.20, y + s * 0.18, cx + s * 0.20, y + s * 0.24), fill=85, width=4)
        # Windowsill + cute mini potted sprout on sill
        d.rounded_rectangle((x - s * 1.14, y + s * 0.86, x + s * 1.14, y + s * 1.02),
                            radius=5, fill=255, outline=0, width=4)
        px, py = x - s * 0.42, y + s * 0.86
        ps = max(14, s * 0.22)
        d.polygon([(px - ps, py - ps * 0.95), (px + ps, py - ps * 0.95),
                   (px + ps * 0.72, py), (px - ps * 0.72, py)], fill=85, outline=0, width=3)
        d.line((px, py - ps * 0.95, px, py - ps * 1.55), fill=0, width=3)
        for lx in (-1, 1):
            d.ellipse((px + lx * ps * 0.42 - ps * 0.36, py - ps * 1.78,
                       px + lx * ps * 0.42 + ps * 0.36, py - ps * 1.28),
                      fill=255, outline=0, width=2)

    def bed(self, x, y, s):
        d = self.d
        # Headboard & bedframe (kept vertically compact <= y + s*0.82 so caption bar stays clear)
        d.rounded_rectangle((x - s * 1.58, y - s * 0.42, x - s * 1.28, y + s * 0.82),
                            radius=10, fill=170, outline=0, width=5)
        d.rounded_rectangle((x - s * 1.55, y, x + s * 1.58, y + s * 0.74), s * 0.18, fill=255,
                            outline=0, width=5)
        d.rounded_rectangle((x - s * 1.46, y + s * 0.28, x + s * 1.50, y + s * 0.82), s * 0.20,
                            fill=170, outline=0, width=5)
        d.rounded_rectangle((x - s * 1.38, y - s * 0.18, x - s * 0.46, y + s * 0.32), s * 0.18,
                            fill=255, outline=0, width=4)

    def basin(self, x, y, s):
        self.d.ellipse((x - s, y, x + s, y + s * 0.62), fill=170, outline=0, width=5)
        self.d.ellipse((x - s * 0.84, y + s * 0.08, x + s * 0.84, y + s * 0.46), fill=255, outline=0, width=3)
        for k in range(3):
            self.d.ellipse((x - s * 0.5 + k * s * 0.4, y - s * 0.3 - k * s * 0.15,
                            x - s * 0.5 + k * s * 0.4 + s * 0.25, y - s * 0.05 - k * s * 0.15),
                           fill=255, outline=0, width=3)

    def postbox(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .66, x + s, y + s * .66),
                            s * .12, fill=170, outline=0, width=5)
        d.rounded_rectangle((x - s * .59, y - s * .42, x + s * .59, y - s * .24),
                            s * .06, fill=0)
        d.rectangle((x - s * .35, y - s * .01, x + s * .35, y + s * .45),
                    fill=255, outline=0, width=3)
        d.line((x - s * .35, y, x, y + s * .24, x + s * .35, y), fill=0, width=3)

    def night_window(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .72, x + s, y + s * .72),
                            radius=14, fill=85, outline=0, width=5)
        self.moon(x + s * .36, y - s * .06, s * .34)
        self.star(x - s * .48, y - s * .30, s * .14, outline=0, width=2)
        self.star(x - s * .16, y + s * .26, s * .11, outline=0, width=2)
        for sx in (-1, 1):
            cx = x + sx * s * .88
            d.rounded_rectangle((cx - s * .18, y - s * .74, cx + s * .18, y + s * .74),
                                radius=8, fill=255, outline=0, width=3)
        d.rounded_rectangle((x - s * 1.14, y + s * .72, x + s * 1.14, y + s * .86),
                            radius=4, fill=255, outline=0, width=4)

    def folded_towel(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .42, x + s, y + s * .42),
                            radius=8, fill=255, outline=0, width=4)
        d.line((x - s * .77, y + s * .18, x + s * .77, y + s * .18), fill=85, width=4)

    def toy_basket(self, x, y, s):
        d = self.d
        d.arc((x - s * .75, y - s * .85, x + s * .75, y + s * .50), 175, 365, fill=0, width=5)
        d.rounded_rectangle((x - s, y - s * .2, x + s, y + s * .60),
                            radius=10, fill=255, outline=0, width=4)
        d.line((x - s * .92, y + s * .02, x + s * .92, y + s * .02), fill=0, width=3)
        for offset in (-.55, -.18, .18, .55):
            d.line((x + s * offset, y + s * .06, x + s * offset, y + s * .48),
                   fill=85, width=4)

    def empty_basket(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .95, y + s * .46, x + s * .95, y + s * .70), fill=170)
        d.arc((x - s * .76, y - s * .95, x + s * .76, y + s * .42), 180, 360, fill=0, width=6)
        d.ellipse((x - s, y - s * .30, x + s, y + s * .06), fill=170, outline=0, width=5)
        d.polygon([(x - s, y - s * .12), (x + s, y - s * .12),
                   (x + s * .78, y + s * .60), (x - s * .78, y + s * .60)],
                  fill=255, outline=0, width=5)
        for wy in (0.12, 0.36):
            d.line((x - s * .84, y + s * wy, x + s * .84, y + s * wy), fill=85, width=4)
        for wx in (-0.48, 0.0, 0.48):
            d.line((x + s * wx, y - s * .08, x + s * wx * .82, y + s * .56), fill=85, width=4)

    def banana_bunch(self, x, y, s):
        d = self.d
        for idx, offset in enumerate((-0.24, 0.04, 0.30)):
            bx = x + s * offset
            by = y + idx * s * 0.06
            pts = [
                (bx - s * .52, by - s * .34),
                (bx - s * .18, by + s * .24),
                (bx + s * .46, by + s * .36),
                (bx + s * .62, by + s * .14),
                (bx + s * .08, by + s * .02),
                (bx - s * .32, by - s * .46),
            ]
            d.polygon(pts, fill=255 if idx % 2 == 0 else 170, outline=0, width=4)
        d.rounded_rectangle((x - s * .62, y - s * .56, x - s * .34, y - s * .34),
                            radius=4, fill=85, outline=0, width=4)

    def fruit_basket_full(self, x, y, s):
        # Overflowing red apples & yellow bananas tucked into woven bamboo basket
        self.apple(x - s * .44, y - s * .30, s * .42)
        self.apple(x + s * .02, y - s * .40, s * .44)
        self.banana_bunch(x + s * .44, y - s * .26, s * .60)
        self.empty_basket(x, y + s * .10, s)
        self.star(x - s * 1.02, y - s * .58, s * .22, outline=0, width=3)
        self.star(x + s * 1.06, y - s * .52, s * .20, outline=0, width=3)

    def bed_cover(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * 1.46, y - s * .21, x + s * 1.46, y + s * .54),
                            radius=17, fill=255, outline=0, width=5)
        d.rounded_rectangle((x - s * 1.46, y - s * .21, x + s * 1.46, y + s * .02),
                            radius=8, fill=170, outline=0, width=4)
        for offset in (-.72, 0, .72):
            self.star(x + s * offset, y + s * .26, s * .14, outline=0, width=3)

    def wagon(self, x, y, s):
        d = self.d
        d.line((x - s * .82, y - s * .64, x - s * .60, y + s * .10), fill=0, width=6)
        d.line((x - s * 1.04, y - s * .64, x - s * .64, y - s * .64), fill=0, width=6)
        d.rounded_rectangle((x - s * .83, y - s * .13, x + s, y + s * .42),
                            radius=s * .13, fill=255, outline=0, width=5)
        d.line((x - s * .64, y + s * .13, x + s * .80, y + s * .13), fill=85, width=4)
        for offset in (-.48, .59):
            cx = x + s * offset
            d.ellipse((cx - s * .21, y + s * .29, cx + s * .21, y + s * .69),
                      fill=0, outline=255, width=2)
            d.ellipse((cx - s * .072, y + s * .41, cx + s * .072, y + s * .55), fill=255)

    def leaf(self, x, y, s):
        d = self.d
        d.polygon(((x - s, y + s * .62), (x - s * .85, y - s * .05),
                   (x - s * .38, y - s * .63), (x + s, y - s * .86),
                   (x + s * .71, y + s * .17), (x + s * .20, y + s * .56)),
                  fill=255, outline=0, width=5)
        d.line((x - s, y + s * .62, x + s * .66, y - s * .59), fill=0, width=4)
        d.line((x - s * .05, y - s * .05, x - s * .12, y - s * .43), fill=0, width=3)

    def pup(self, x, y, s):
        self.d.ellipse((x - s * .78, y + s * 1.44, x + s * .78, y + s * 1.70), fill=170)
        self.d.ellipse((x - s * .69, y + s * .38, x + s * .69, y + s * 1.62),
                       fill=255, outline=0, width=5)
        self.d.ellipse((x - s * .40, y + s * .68, x + s * .40, y + s * 1.44), fill=170)
        self.d.arc((x + s * .38, y + s * .47, x + s * 1.20, y + s * 1.39),
                   320, 100, fill=0, width=6)
        self.d.line((x - s * .44, y + s * .74, x + s * .44, y + s * .74), fill=85, width=5)
        self.dog(x, y, s)

    def paw_right(self, x, y, s):
        self._reach(x, y, s, 1)

    def paw_left(self, x, y, s):
        self._reach(x, y, s, -1)

    def _reach(self, x, y, s, direction):
        d = self.d
        d.line((x - direction * s * .71, y + s * .26,
                x + direction * s * .53, y - s * .18), fill=0, width=9)
        d.line((x - direction * s * .71, y + s * .26,
                x + direction * s * .53, y - s * .18), fill=255, width=4)
        end = x + direction * s * .60
        d.ellipse((end - s * .24, y - s * .40, end + s * .24, y + s * .06),
                  fill=255, outline=0, width=5)

    def speech_bubble(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .58, x + s, y + s * .48),
                            radius=14, fill=255, outline=0, width=5)
        d.polygon(((x - s * .46, y + s * .43), (x - s * .55, y + s * .75),
                   (x - s * .08, y + s * .43)), fill=255, outline=0, width=4)
        for offset in (-.43, 0, .43):
            dot = x + offset * s
            d.ellipse((dot - 5, y - 6, dot + 5, y + 4), fill=0)

    def round_card(self, x, y, s):
        self.d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=6)

    def square_card(self, x, y, s):
        self.d.rectangle((x - s, y - s, x + s, y + s), fill=255, outline=0, width=6)

    def stamp(self, x, y, s):
        self.star(x, y, s, outline=0, width=5)

    def raindrop(self, x, y, s):
        self.d.polygon([(x, y - s), (x - s * .44, y + s * .05), (x + s * .44, y + s * .05)], fill=0)
        self.d.ellipse((x - s * .44, y - s * .28, x + s * .44, y + s * .56), fill=0)
        self.d.ellipse((x - s * .18, y - s * .12, x - s * .02, y + s * .12), fill=255)

    def splash_droplets(self, x, y, s):
        d = self.d
        for sx in (-1, 1):
            d.arc((x + (0 if sx > 0 else -s * 1.45), y - s * 0.95,
                   x + (s * 1.45 if sx > 0 else 0), y + s * 0.35),
                  200 if sx > 0 else 210, 335, fill=0, width=4)
            for dx, dy, scale in ((0.85, -0.62, 0.26), (1.28, -0.22, 0.30), (1.06, 0.22, 0.24)):
                self.raindrop(x + sx * s * dx, y + s * dy, s * scale)

    def pot(self, x, y, s):
        d = self.d
        d.polygon([(x - s, y), (x - s * .67, y + s), (x + s * .67, y + s),
                   (x + s, y)], fill=170, outline=0, width=5)
        d.ellipse((x - s, y - s * .22, x + s, y + s * .22), fill=255, outline=0, width=5)

    def bird(self, x, y, s):
        d = self.d
        d.polygon([(x - s * .5, y + s * .1), (x - s, y - s * .2),
                   (x - s * .55, y + s * .52)], fill=170, outline=0, width=4)
        d.ellipse((x - s * .65, y - s * .3, x + s * .66, y + s * .65),
                  fill=255, outline=0, width=5)
        d.ellipse((x + s * .08, y - s * .67, x + s * .77, y + s * .05),
                  fill=255, outline=0, width=5)
        d.polygon([(x + s * .73, y - s * .37), (x + s * 1.04, y - s * .23),
                   (x + s * .73, y - s * .13)], fill=85, outline=0, width=3)
        ex, ey = x + s * .50, y - s * .36
        d.ellipse((ex - s * .09, ey - s * .10, ex + s * .09, ey + s * .10), fill=0)
        d.ellipse((ex - s * .03, ey - s * .05, ex + s * .02, ey), fill=255)
        d.arc((x - s * .48, y - s * .05, x + s * .22, y + s * .44),
              12, 169, fill=0, width=4)

    def dog(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .73, y - s * .65, x + s * .73, y + s * .72),
                  fill=255, outline=0, width=5)
        for direction in (-1, 1):
            cx = x + direction * s * .68
            d.ellipse((cx - s * .24, y - s * .48, cx + s * .24, y + s * .48),
                      fill=85, outline=0, width=4)
            ex, ey = x + direction * s * .28, y - s * .08
            d.ellipse((ex - s * .10, ey - s * .12, ex + s * .10, ey + s * .12), fill=0)
            d.ellipse((ex - s * .04, ey - s * .06, ex + s * .02, ey), fill=255)
        d.ellipse((x - s * .17, y + s * .09, x + s * .17, y + s * .28), fill=0)
        d.arc((x - s * .24, y + s * .16, x + s * .24, y + s * .48),
              12, 168, fill=0, width=4)

    def awning(self, x, y, s):
        d = self.d
        # Striped sun canopy with scalloped bottom edge
        stripes = 6
        sw = (2 * s) / stripes
        for idx in range(stripes):
            x0 = x - s + idx * sw
            shade = 255 if idx % 2 == 0 else 85
            d.rectangle((x0, y - s * .18, x0 + sw, y + s * .10), fill=shade, outline=0, width=4)
            d.chord((x0, y - s * .02, x0 + sw, y + s * .22), 0, 180, fill=shade, outline=0, width=4)
        d.line((x - s * .88, y + s * .18, x - s * .88, 422), fill=85, width=6)

    def tile(self, x, y, s):
        self.d.polygon([(x - s * .7, y - s * .22), (x + s * .7, y - s * .22),
                        (x + s, y + s * .22), (x - s, y + s * .22)],
                       fill=255, outline=0, width=4)

    def garden_bed(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * 1.4, y - s * .30, x + s * 1.4, y + s * .36),
                            radius=10, fill=170, outline=0, width=5)
        d.rectangle((x - s * 1.25, y - s * .16, x + s * 1.25, y + s * .22),
                    fill=85, outline=0, width=4)
        for dy in (-0.04, 0.09):
            d.line((x - s * 1.1, y + s * dy, x + s * 1.1, y + s * dy), fill=255, width=2)

    def sprout(self, x, y, s):
        d = self.d
        d.pieslice((x - s * .7, y + s * .1, x + s * .7, y + s * .78), 180, 360,
                   fill=85, outline=0, width=4)
        d.line((x, y + s * .2, x, y - s * .46), fill=0, width=6)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * .42 - s * .38, y - s * .74,
                       x + sx * s * .42 + s * .38, y - s * .22),
                      fill=255, outline=0, width=5)

    def watering_can(self, x, y, s):
        d = self.d
        d.arc((x - s * .65, y - s * .85, x + s * .45, y + s * .15), 160, 30, fill=0, width=6)
        d.line((x + s * .42, y + s * .05, x + s * 1.05, y - s * .42), fill=0, width=8)
        d.ellipse((x + s * .92, y - s * .58, x + s * 1.20, y - s * .28),
                  fill=170, outline=0, width=4)
        d.rounded_rectangle((x - s * .62, y - s * .35, x + s * .52, y + s * .52),
                            radius=10, fill=255, outline=0, width=5)
        self.star(x - s * .05, y + s * .08, s * .22, outline=0, width=3)
        for dx, dy in ((1.28, -0.10), (1.42, 0.14), (1.18, 0.22)):
            self.raindrop(x + s * dx, y + s * dy, s * .20)

    def carrot(self, x, y, s):
        d = self.d
        for angle in (-0.45, 0.0, 0.45):
            lx = x + math.sin(angle) * s * .38
            d.ellipse((lx - s * .18, y - s * 1.05, lx + s * .18, y - s * .35),
                      fill=85, outline=0, width=4)
        d.polygon([(x - s * .48, y - s * .42), (x + s * .48, y - s * .42),
                   (x + s * .12, y + s * .86), (x - s * .12, y + s * .86)],
                  fill=170, outline=0, width=5)
        for ry in (-0.12, 0.18, 0.48):
            w = s * (0.28 - ry * 0.22)
            d.line((x - w, y + s * ry, x + w, y + s * ry), fill=0, width=4)

    def apple(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .78, y - s * .58, x + s * .78, y + s * .78),
                  fill=170, outline=0, width=5)
        d.arc((x - s * .48, y - s * .32, x - s * .08, y + s * .22), 110, 250, fill=255, width=4)
        d.line((x, y - s * .55, x + s * .08, y - s * .92), fill=0, width=6)
        d.ellipse((x + s * .06, y - s * .95, x + s * .52, y - s * .62),
                  fill=255, outline=0, width=4)

    def apple_tree(self, x, y, s):
        d = self.d
        d.polygon([(x - s * .18, y), (x + s * .18, y),
                   (x + s * .26, y + s * 1.02), (x - s * .26, y + s * 1.02)],
                  fill=85, outline=0, width=5)
        for dx, dy, rx, ry in ((-0.46, -0.28, 0.56, 0.48), (0.46, -0.26, 0.56, 0.48), (0.0, -0.58, 0.72, 0.56)):
            d.ellipse((x + s * (dx - rx), y + s * (dy - ry), x + s * (dx + rx), y + s * (dy + ry)),
                      fill=170, outline=0, width=5)
        for ax, ay in ((-0.40, -0.45), (0.38, -0.38), (0.02, -0.04)):
            self.apple(x + s * ax, y + s * ay, s * .27)

    def harvest_basket(self, x, y, s):
        self.carrot(x - s * .36, y - s * .28, s * .48)
        self.apple(x + s * .32, y - s * .22, s * .40)
        self.toy_basket(x, y + s * .10, s)

    def lotus_umbrella(self, x, y, s):
        d = self.d
        d.line((x, y - s * .15, x - s * .12, y + s * 1.05), fill=0, width=6)
        d.arc((x - s * .36, y + s * .82, x - s * .04, y + s * 1.18), 0, 180, fill=0, width=6)
        d.pieslice((x - s * 1.05, y - s * .75, x + s * 1.05, y + s * .45),
                   180, 360, fill=255, outline=0, width=5)
        for dx in (-0.52, 0.0, 0.52):
            d.line((x, y - s * .15, x + s * dx, y - s * .58), fill=85, width=4)

    def rain_umbrella(self, x, y, s):
        d = self.d
        d.line((x, y - s * .18, x, y + s * 1.06), fill=0, width=6)
        d.arc((x - s * .32, y + s * .84, x + s * .02, y + s * 1.20), 0, 180, fill=0, width=6)
        d.pieslice((x - s * 1.10, y - s * .82, x + s * 1.10, y + s * .42),
                   180, 360, fill=255, outline=0, width=5)
        d.pieslice((x - s * .46, y - s * .82, x + s * .46, y + s * .42),
                   180, 360, fill=170, outline=0, width=4)
        d.line((x, y - s * .82, x, y - s * .98), fill=0, width=6)

    def puddle(self, x, y, s):
        d = self.d
        d.ellipse((x - s * 1.2, y - s * .25, x + s * 1.2, y + s * .25),
                  fill=255, outline=0, width=4)
        d.arc((x - s * .7, y - s * .12, x + s * .7, y + s * .12), 10, 170, fill=85, width=3)

    def frog(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .95, y + s * .24, x + s * .95, y + s * .68),
                  fill=255, outline=0, width=4)
        d.ellipse((x - s * .68, y - s * .42, x + s * .68, y + s * .48),
                  fill=170, outline=0, width=5)
        for sx in (-1, 1):
            cx = x + sx * s * .34
            d.ellipse((cx - s * .22, y - s * .72, cx + s * .22, y - s * .28),
                      fill=255, outline=0, width=5)
            d.ellipse((cx - s * .11, y - s * .58, cx + s * .11, y - s * .38), fill=0)
            d.ellipse((cx - s * .04, y - s * .54, cx + s * .02, y - s * .48), fill=255)
        d.arc((x - s * .35, y - s * .15, x + s * .35, y + s * .25), 15, 165, fill=0, width=4)

    def rainbow(self, x, y, s):
        d = self.d
        bg_clear = 255 if self.bg_kind != "rain" else 170
        for radius, shade in ((1.0, 85), (0.82, 170), (0.64, 255), (0.46, bg_clear)):
            r = s * radius
            d.pieslice((x - r, y - r, x + r, y + r), 180, 360, fill=shade, outline=0, width=4)
        d.line((x - s * 1.04, y, x + s * 1.04, y), fill=bg_clear, width=6)

    def music_note(self, x, y, s):
        d = self.d
        for dx in (-0.36, 0.36):
            nx = x + s * dx
            d.ellipse((nx - s * .22, y + s * .18, nx + s * .18, y + s * .48), fill=0)
            d.line((nx + s * .14, y + s * .30, nx + s * .14, y - s * .48), fill=0, width=5)
        d.line((x - s * .22, y - s * .48, x + s * .50, y - s * .62), fill=0, width=6)

    def market_stall(self, x, y, s):
        d = self.d
        for post in (-0.88, 0.88):
            d.line((x + s * post, y - s * .55, x + s * post, y + s * .68), fill=0, width=5)
        # Striped market awning with scalloped trim
        for idx in range(5):
            x0 = x - s * 1.05 + idx * s * 0.42
            shade = 255 if idx % 2 == 0 else 85
            d.rectangle((x0, y - s * .86, x0 + s * 0.42, y - s * .50),
                        fill=shade, outline=0, width=4)
            d.chord((x0, y - s * .60, x0 + s * 0.42, y - s * .38), 0, 180,
                    fill=shade, outline=0, width=4)
        d.rounded_rectangle((x - s, y + s * .05, x + s, y + s * .70),
                            radius=8, fill=170, outline=0, width=5)
        d.line((x - s * .94, y + s * .36, x + s * .94, y + s * .36), fill=85, width=4)

    def mama_cat(self, x, y, s):
        self.tuantuan(x, y, s, "curious", 1, "wave")
        d = self.d
        d.polygon([(x - s * .72, y + s * .92), (x + s * .72, y + s * .92),
                   (x + s * .92, y + s * 1.90), (x - s * .92, y + s * 1.90)],
                  fill=170, outline=0, width=5)
        d.rounded_rectangle((x - s * .34, y + s * 1.18, x + s * .34, y + s * 1.64),
                            radius=8, fill=255, outline=0, width=4)
        self.star(x, y + s * 1.41, s * .18, outline=0, width=3)

    def shopping_bag(self, x, y, s):
        d = self.d
        d.arc((x - s * .42, y - s * .88, x + s * .42, y - s * .05), 180, 360, fill=0, width=6)
        d.rounded_rectangle((x - s * .68, y - s * .38, x + s * .68, y + s * .66),
                            radius=10, fill=255, outline=0, width=5)
        self.star(x, y + s * .15, s * .28, outline=0, width=4)

    def bear_vendor(self, x, y, s):
        d = self.d
        lw = max(4, min(6, round(s * 0.062)))
        d.ellipse((x - s * .86, y + s * 1.54, x + s * .86, y + s * 1.82), fill=170)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * .58 - s * .27, y - s * .92,
                       x + sx * s * .58 + s * .27, y - s * .40),
                      fill=170, outline=0, width=lw)
            d.ellipse((x + sx * s * .58 - s * .13, y - s * .78,
                       x + sx * s * .58 + s * .13, y - s * .52), fill=85)
        d.ellipse((x - s * .78, y + s * .45, x + s * .78, y + s * 1.72),
                  fill=255, outline=0, width=lw)
        d.ellipse((x - s * .78, y - s * .75, x + s * .78, y + s * .68),
                  fill=170, outline=0, width=lw)
        d.ellipse((x - s * .36, y - s * .05, x + s * .36, y + s * .48),
                  fill=255, outline=0, width=max(3, lw - 1))
        for sx in (-1, 1):
            ex, ey = x + sx * s * .28, y - s * .17
            d.ellipse((ex - s * .10, ey - s * .11, ex + s * .10, ey + s * .11), fill=0)
            d.ellipse((ex - s * .04, ey - s * .05, ex + s * .02, ey + s * .01), fill=255)
        d.ellipse((x - s * .13, y + s * .02, x + s * .13, y + s * .18), fill=0)
        d.arc((x - s * .22, y + s * .12, x + s * .22, y + s * .38), 15, 165, fill=0, width=4)

    def doctor_bear(self, x, y, s):
        self.bear_vendor(x, y, s)
        d = self.d
        d.line((x - s * .62, y - s * .52, x + s * .62, y - s * .52), fill=0, width=5)
        d.ellipse((x - s * .24, y - s * .76, x + s * .24, y - s * .28),
                  fill=255, outline=0, width=5)
        d.line((x, y + s * .68, x, y + s * 1.66), fill=0, width=4)

    def bear_cub(self, x, y, s):
        self.bear_vendor(x, y, s)
        self.d.ellipse((x - s * .44, y + s * .72, x + s * .44, y + s * 1.48),
                       fill=170, outline=0, width=3)

    def heart_pulse(self, x, y, s):
        d = self.d
        # Glowing warm heart with rhythmic pulse rings on bear cub's chest
        for mul in (1.35, 1.05):
            r = s * mul
            d.arc((x - r, y - r * .85, x + r, y + r * .95), 205, 335, fill=0, width=4)
            d.arc((x - r, y - r * .85, x + r, y + r * .95), 25, 155, fill=0, width=4)
        pts = []
        for deg in range(0, 360, 8):
            t = math.radians(deg)
            hx = 16 * (math.sin(t) ** 3)
            hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((x + hx * (s / 19.0), y + hy * (s / 19.0)))
        d.polygon(pts, fill=255, outline=0, width=5)
        # Inner heartbeat line
        d.line([
            (x - s * .48, y + s * .04),
            (x - s * .18, y + s * .04),
            (x - s * .06, y - s * .28),
            (x + s * .10, y + s * .28),
            (x + s * .22, y + s * .04),
            (x + s * .48, y + s * .04),
        ], fill=0, width=4)
        self.star(x + s * 1.15, y - s * .75, s * .24, outline=0, width=3)

    def stethoscope(self, x, y, s):
        d = self.d
        d.arc((x - s * .65, y - s * .85, x + s * .65, y + s * .15), 0, 180, fill=0, width=6)
        for sx in (-1, 1):
            d.line((x + sx * s * .65, y - s * .35, x + sx * s * .48, y - s * .78), fill=0, width=6)
            d.ellipse((x + sx * s * .48 - s * .11, y - s * .89,
                       x + sx * s * .48 + s * .11, y - s * .67), fill=0)
        d.line((x, y + s * .15, x, y + s * .45), fill=0, width=6)
        d.ellipse((x - s * .44, y + s * .32, x + s * .44, y + s * .98),
                  fill=255, outline=0, width=5)
        d.polygon([(x, y + s * .84), (x - s * .22, y + s * .60),
                   (x - s * .10, y + s * .46), (x, y + s * .56),
                   (x + s * .10, y + s * .46), (x + s * .22, y + s * .60)],
                  fill=85, outline=0, width=3)

    def height_chart(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * .28, y - s * 1.2, x + s * .28, y + s * 1.2),
                            radius=8, fill=255, outline=0, width=4)
        for idx in range(7):
            ty = y - s * 0.95 + idx * s * 0.32
            w = s * (0.20 if idx % 2 == 0 else 0.12)
            d.line((x - s * .26, ty, x - s * .26 + w * 2, ty), fill=0, width=3)
        self.star(x, y - s * 1.42, s * .26, outline=0, width=3)

    def check_light(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * .65, y - s * .18, x + s * .25, y + s * .18),
                            radius=6, fill=255, outline=0, width=4)
        for angle in (-0.35, 0.0, 0.35):
            d.line((x + s * .32, y, x + s * .88, y + math.sin(angle) * s * .55),
                   fill=0, width=3)

    def brave_badge(self, x, y, s):
        d = self.d
        d.polygon([(x - s * .35, y + s * .30), (x - s * .55, y + s * .98),
                   (x - s * .12, y + s * .72)], fill=170, outline=0, width=3)
        d.polygon([(x + s * .35, y + s * .30), (x + s * .55, y + s * .98),
                   (x + s * .12, y + s * .72)], fill=170, outline=0, width=3)
        d.ellipse((x - s * .68, y - s * .68, x + s * .68, y + s * .68),
                  fill=255, outline=0, width=4)
        self.star(x, y, s * .46, outline=0, width=4)

    def slide(self, x, y, s):
        d = self.d
        d.line((x - s * .95, y + s * .85, x - s * .48, y - s * .68), fill=0, width=5)
        d.line((x - s * .65, y + s * .85, x - s * .18, y - s * .68), fill=0, width=5)
        for step in range(4):
            t = (step + 1) / 5
            ly = y + s * .85 - t * s * 1.53
            lx = x - s * .95 + t * s * .47
            d.line((lx, ly, lx + s * .30, ly), fill=0, width=4)
        d.rectangle((x - s * .52, y - s * .78, x + s * .02, y - s * .60),
                    fill=170, outline=0, width=4)
        d.arc((x - s * .50, y - s * 1.05, x, y - s * .55), 180, 360, fill=0, width=4)
        d.polygon([(x - s * .04, y - s * .72), (x + s * 1.08, y + s * .72),
                   (x + s * .82, y + s * .88), (x - s * .22, y - s * .54)],
                  fill=255, outline=0, width=5)

    def seesaw(self, x, y, s):
        d = self.d
        d.polygon([(x, y - s * .05), (x - s * .34, y + s * .52), (x + s * .34, y + s * .52)],
                  fill=85, outline=0, width=4)
        d.polygon([(x - s * 1.25, y - s * .32), (x + s * 1.25, y + s * .12),
                   (x + s * 1.22, y + s * .28), (x - s * 1.28, y - s * .16)],
                  fill=255, outline=0, width=4)
        d.line((x - s * .88, y - s * .26, x - s * .84, y - s * .52), fill=0, width=4)
        d.line((x + s * .88, y + s * .06, x + s * .92, y - s * .20), fill=0, width=4)

    def snack_platter(self, x, y, s):
        d = self.d
        # Picnic mat + central full platter + two empty bowls beside it
        d.rounded_rectangle((x - s * 1.65, y - s * .12, x + s * 1.65, y + s * .58),
                            radius=14, fill=255, outline=0, width=4)
        for bx in (-1.15, 1.15):
            cx = x + s * bx
            d.pieslice((cx - s * .40, y - s * .04, cx + s * .40, y + s * .46),
                       0, 180, fill=170, outline=0, width=4)
            d.ellipse((cx - s * .40, y + s * .12, cx + s * .40, y + s * .28),
                      fill=255, outline=0, width=4)
        d.ellipse((x - s * .70, y - s * .10, x + s * .70, y + s * .42),
                  fill=170, outline=0, width=5)
        for dx, dy in ((-0.26, 0.04), (0.26, 0.04), (-0.18, -0.18), (0.18, -0.18)):
            cx, cy = x + s * dx, y + s * dy
            d.ellipse((cx - s * .20, cy - s * .16, cx + s * .20, cy + s * .16),
                      fill=255, outline=0, width=4)
            d.ellipse((cx - 2.5, cy - 2.5, cx + 2.5, cy + 2.5), fill=85)

    def shared_bowls(self, x, y, s):
        d = self.d
        # Picnic mat + empty center plate + two bowls neatly filled with treats & happy notes!
        d.rounded_rectangle((x - s * 1.65, y - s * .12, x + s * 1.65, y + s * .58),
                            radius=14, fill=255, outline=0, width=4)
        d.ellipse((x - s * .44, y + s * .08, x + s * .44, y + s * .34),
                  fill=255, outline=85, width=4)
        for bx in (-1.02, 1.02):
            cx = x + s * bx
            for pdx in (-0.15, 0.15):
                px, py = cx + s * pdx, y - s * .02
                d.ellipse((px - s * .20, py - s * .16, px + s * .20, py + s * .16),
                          fill=255, outline=0, width=4)
                d.ellipse((px - 2.5, py - 2.5, px + 2.5, py + 2.5), fill=85)
            d.pieslice((cx - s * .46, y - s * .02, cx + s * .46, y + s * .50),
                       0, 180, fill=170, outline=0, width=5)
        self.music_note(x - s * .62, y - s * .72, s * .46)
        self.music_note(x + s * .64, y - s * .78, s * .44)
        self.star(x, y - s * .52, s * .24, outline=0, width=3)

    def crescent_cradle(self, x, y, s):
        self.smiling_moon(x, y, s)

    def sleepy_cloud(self, x, y, s):
        self.cloud(x, y, s)
        for sx in (-0.32, 0.32):
            cx = x + sx * s
            self.d.arc((cx - s * .16, y - s * .04, cx + s * .16, y + s * .16),
                       15, 165, fill=0, width=4)

    def lantern_glow(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .95, y - s * .92, x + s * .95, y + s * .72), fill=255, outline=170, width=3)
        d.pieslice((x - s * .60, y - s * .64, x + s * .60, y + s * .44),
                   180, 360, fill=255, outline=0, width=5)
        d.rounded_rectangle((x - s * .70, y - s * .10, x + s * .70, y + s * .18),
                            radius=6, fill=85, outline=0, width=5)
        self.star(x, y - s * .28, s * .20, outline=0, width=3)

    def curtain_window(self, x, y, s):
        self.night_window(x, y, s)

    # the cat (unified firmware tabby TuanTuan) ---------------------
    def tuantuan(self, x, y, s, mood="happy", turn=0, pose=None):
        """Unified tabby TuanTuan matching firmware CatHead + lively half/full body."""
        d = self.d
        lw = max(4, min(7, round(s * 0.064)))
        facing = 1 if turn >= 0 else -1
        if pose is None:
            if mood == "peekaboo":
                pose = "cover_eyes"
            elif mood == "sleepy":
                pose = "rest"
            elif mood == "curious" and turn != 0:
                pose = "point"
            elif mood == "happy":
                pose = "wave"
            else:
                pose = "hold"

        # 0. Soft elliptical ground shadow (white halo on dark night ground so silhouette pops)
        shadow_fill = 170
        if self.bg_kind == "night":
            d.ellipse((x - s * 1.16, y + s * 1.78, x + s * 1.16, y + s * 2.12), fill=170)
            shadow_fill = 85
        d.ellipse((x - s * 1.04, y + s * 1.82, x + s * 1.04, y + s * 2.08), fill=shadow_fill)

        # Optional subtle white rim halo on dark night background so black outline stays crisp
        if self.bg_kind == "night":
            d.ellipse((x - s * 1.14, y - s * 0.98, x + s * 1.14, y + s * 0.98), fill=255)

        # 1. Curved tabby tail with stripes (behind torso, opposite to facing direction)
        tside = -facing
        tx0 = x + tside * s * 0.62
        ty0 = y + s * 1.60
        tail_pts = [
            (tx0, ty0 - s * 0.14),
            (tx0 + tside * s * 0.56, ty0 - s * 0.42),
            (tx0 + tside * s * 0.82, ty0 - s * 0.86),
            (tx0 + tside * s * 0.96, ty0 - s * 0.72),
            (tx0 + tside * s * 0.68, ty0 - s * 0.20),
            (tx0, ty0 + s * 0.14),
        ]
        d.polygon(tail_pts, fill=255, outline=0, width=lw)
        d.ellipse((tx0 + tside * s * 0.88 - s * 0.15, ty0 - s * 0.94,
                   tx0 + tside * s * 0.88 + s * 0.15, ty0 - s * 0.64),
                  fill=170, outline=0, width=lw)
        for frac in (0.38, 0.66):
            sx_t = tx0 + tside * s * (0.82 * frac)
            sy_t = ty0 - s * (0.72 * frac)
            d.line((sx_t - s * 0.08, sy_t - s * 0.10, sx_t + s * 0.08, sy_t + s * 0.10),
                   fill=0, width=max(4, lw))

        # 2. Rounded trapezoid body + soft grey belly + cute bottom feet pads
        body_pts = [
            (x - s * 0.68, y + s * 0.72),
            (x + s * 0.68, y + s * 0.72),
            (x + s * 0.92, y + s * 1.84),
            (x - s * 0.92, y + s * 1.84),
        ]
        d.polygon(body_pts, fill=255, outline=0, width=lw)
        d.rounded_rectangle((x - s * 0.88, y + s * 1.52, x + s * 0.88, y + s * 1.92),
                            radius=max(8, round(s * 0.22)), fill=255, outline=0, width=lw)
        # Light-grey round tummy patch
        d.ellipse((x - s * 0.52, y + s * 0.96, x + s * 0.52, y + s * 1.80), fill=170)
        # Little feet pads
        for sx in (-1, 1):
            fx = x + sx * s * 0.48
            fy = y + s * 1.88
            d.ellipse((fx - s * 0.26, fy - s * 0.14, fx + s * 0.26, fy + s * 0.14),
                      fill=255, outline=0, width=max(3, lw - 1))
            d.line((fx - s * 0.07, fy + s * 0.02, fx - s * 0.07, fy + s * 0.11), fill=0, width=2)
            d.line((fx + s * 0.07, fy + s * 0.02, fx + s * 0.07, fy + s * 0.11), fill=0, width=2)

        # 3. Collar & golden/grey bell under chin
        d.rounded_rectangle((x - s * 0.66, y + s * 0.76, x + s * 0.66, y + s * 0.96),
                            radius=max(4, round(s * 0.08)), fill=85, outline=0, width=max(3, lw - 1))
        bell_r = max(6.5, s * 0.18)
        bx, by = x + turn * s * 0.06, y + s * 1.00
        d.ellipse((bx - bell_r, by - bell_r, bx + bell_r, by + bell_r),
                  fill=255, outline=0, width=max(3, lw - 1))
        d.line((bx - bell_r * 0.78, by - bell_r * 0.12, bx + bell_r * 0.78, by - bell_r * 0.12),
               fill=0, width=2)
        d.ellipse((bx - max(2, bell_r * 0.22), by + bell_r * 0.05,
                   bx + max(2, bell_r * 0.22), by + bell_r * 0.45), fill=0)

        # 4. Double-layered pointed ears with grey inner ear hollows
        tilt_dy = s * 0.08 if mood == "curious" else 0.0
        for sx in (-1, 1):
            ear_lift = (tilt_dy if sx == facing else -tilt_dy * 0.5)
            outer_ear = [
                (x + sx * s * 0.98, y - s * 0.08 + ear_lift * 0.3),
                (x + sx * s * 0.84, y - s * 1.30 - ear_lift),
                (x + sx * s * 0.18, y - s * 0.80),
            ]
            inner_ear = [
                (x + sx * s * 0.82, y - s * 0.26 + ear_lift * 0.2),
                (x + sx * s * 0.76, y - s * 1.02 - ear_lift * 0.8),
                (x + sx * s * 0.36, y - s * 0.72),
            ]
            d.polygon(outer_ear, fill=255, outline=0, width=lw)
            d.polygon(inner_ear, fill=170, outline=0, width=max(3, lw - 2))

        # 5. Plump cat head (slightly wider than tall, matching firmware CatHead 124:100)
        rx = s * 1.08
        ry = s * 0.92
        d.ellipse((x - rx, y - ry, x + rx, y + ry), fill=255, outline=0, width=lw)

        # 6. Three signature forehead tabby stripes
        ex = turn * s * 0.11
        stripe_w = max(4, round(s * 0.095))
        d.line((x + ex * 0.5 - s * 0.22, y - ry * 0.92,
                x + ex * 0.5 - s * 0.15, y - ry * 0.62), fill=0, width=stripe_w)
        d.line((x + ex * 0.5, y - ry * 0.96,
                x + ex * 0.5, y - ry * 0.56), fill=0, width=stripe_w)
        d.line((x + ex * 0.5 + s * 0.22, y - ry * 0.92,
                x + ex * 0.5 + s * 0.15, y - ry * 0.62), fill=0, width=stripe_w)

        # 7. Warm blush ovals + dither accents (visible in both 4-grey and 1-bit) + whiskers
        for sx in (-1, 1):
            chx = x + ex + sx * s * 0.66
            chy = y + s * 0.28
            d.ellipse((chx - s * 0.20, chy - s * 0.11, chx + s * 0.20, chy + s * 0.11), fill=170)
            for bdx in (-0.06, 0.06):
                d.line((chx + s * (bdx - 0.03), chy + s * 0.04,
                        chx + s * (bdx + 0.03), chy - s * 0.04), fill=85, width=2)
            for k in (-1, 1):
                d.line((x + ex * 0.4 + sx * s * 0.80, y + s * 0.20 + k * s * 0.10,
                        x + ex * 0.4 + sx * s * 1.24, y + s * 0.14 + k * s * 0.18),
                       fill=0, width=max(3, round(s * 0.045)))

        # 8. Soulful eyes (double white highlights when open!)
        if mood != "peekaboo":
            for sx in (-1, 1):
                cx = x + sx * s * 0.40 + ex
                cy = y - s * 0.04 + (tilt_dy * 0.25 * sx * facing if mood == "curious" else 0.0)
                if mood in ("sleepy", "yawn"):
                    d.arc((cx - s * 0.20, cy - s * 0.10, cx + s * 0.20, cy + s * 0.16),
                          15, 165, fill=0, width=max(4, lw))
                    d.line((cx + sx * s * 0.17, cy + s * 0.08,
                            cx + sx * s * 0.27, cy + s * 0.17), fill=0, width=max(3, lw - 1))
                    d.line((cx + sx * s * 0.09, cy + s * 0.14,
                            cx + sx * s * 0.15, cy + s * 0.23), fill=0, width=max(2, lw - 2))
                elif mood == "laugh":
                    d.arc((cx - s * 0.20, cy - s * 0.08, cx + s * 0.20, cy + s * 0.22),
                          195, 345, fill=0, width=max(5, lw + 1))
                elif mood == "happy":
                    erx = s * 0.185
                    ery = s * 0.215
                    d.ellipse((cx - erx, cy - ery, cx + erx, cy + ery), fill=0)
                    hl1 = max(2.8, s * 0.070)
                    hl2 = max(1.6, s * 0.036)
                    d.ellipse((cx - erx * 0.38 - hl1, cy - ery * 0.36 - hl1,
                               cx - erx * 0.38 + hl1, cy - ery * 0.36 + hl1), fill=255)
                    d.ellipse((cx + erx * 0.34 - hl2, cy + ery * 0.32 - hl2,
                               cx + erx * 0.34 + hl2, cy + ery * 0.32 + hl2), fill=255)
                    d.arc((cx - erx * 0.95, cy + ery * 0.45, cx + erx * 0.95, cy + ery * 1.45),
                          205, 335, fill=255, width=max(2, round(s * 0.04)))
                else:
                    erx = s * (0.205 if mood in ("curious", "surprised") else 0.185)
                    ery = s * (0.245 if mood in ("curious", "surprised") else 0.215)
                    d.ellipse((cx - erx, cy - ery, cx + erx, cy + ery), fill=0)
                    gaze = turn * s * 0.025
                    hl1 = max(2.8, s * 0.074)
                    hl2 = max(1.6, s * 0.038)
                    d.ellipse((cx + gaze - erx * 0.34 - hl1, cy - ery * 0.36 - hl1,
                               cx + gaze - erx * 0.34 + hl1, cy - ery * 0.36 + hl1), fill=255)
                    d.ellipse((cx + gaze + erx * 0.34 - hl2, cy + ery * 0.34 - hl2,
                               cx + gaze + erx * 0.34 + hl2, cy + ery * 0.34 + hl2), fill=255)

        # 9. Inverted triangle little nose + W cat mouth (or O surprised / yawn mouth)
        nx, ny = x + ex, y + s * 0.21
        d.polygon([(nx - s * 0.10, ny - s * 0.05),
                   (nx + s * 0.10, ny - s * 0.05),
                   (nx, ny + s * 0.08)], fill=85, outline=0, width=max(2, lw - 2))
        mw = max(3, round(s * 0.052))
        if mood == "surprised":
            d.ellipse((nx - s * 0.10, ny + s * 0.14, nx + s * 0.10, ny + s * 0.36),
                      fill=170, outline=0, width=mw)
        elif mood == "yawn":
            d.ellipse((nx - s * 0.16, ny + s * 0.12, nx + s * 0.16, ny + s * 0.44),
                      fill=85, outline=0, width=mw)
        else:
            if mood in ("happy", "laugh"):
                d.pieslice((nx - s * 0.14, ny + s * 0.06, nx + s * 0.14, ny + s * 0.34),
                           0, 180, fill=170, outline=0, width=max(2, mw - 1))
            d.arc((nx - s * 0.22, ny + s * 0.02, nx, ny + s * 0.24), 15, 170, fill=0, width=mw)
            d.arc((nx, ny + s * 0.02, nx + s * 0.22, ny + s * 0.24), 10, 165, fill=0, width=mw)

        # 10. Expressive little paws (drawn in front of torso/head depending on pose)
        def _paw_at(px0, py0, px1, py1, paw_r):
            d.line((px0, py0, px1, py1), fill=0, width=max(7, round(paw_r * 2.15)))
            d.line((px0, py0, px1, py1), fill=255, width=max(3, round(paw_r * 1.18)))
            d.ellipse((px1 - paw_r, py1 - paw_r, px1 + paw_r, py1 + paw_r),
                      fill=255, outline=0, width=max(3, lw - 1))
            for tdx in (-0.38, 0.0, 0.38):
                d.line((px1 + tdx * paw_r, py1 - paw_r * 0.75,
                        px1 + tdx * paw_r, py1 - paw_r * 0.32), fill=0, width=2)

        pr = max(6.5, s * 0.19)
        if pose == "cover_eyes":
            for sx in (-1, 1):
                _paw_at(x + sx * s * 0.62, y + s * 0.95,
                        x + sx * s * 0.34 + ex, y - s * 0.04, pr * 1.15)
        elif pose == "cheer":
            for sx in (-1, 1):
                _paw_at(x + sx * s * 0.58, y + s * 0.98,
                        x + sx * s * 0.98, y + s * 0.18, pr)
        elif pose == "wave":
            _paw_at(x + facing * s * 0.56, y + s * 1.02,
                    x + facing * s * 0.98, y + s * 0.42, pr)
            _paw_at(x - facing * s * 0.56, y + s * 1.06,
                    x - facing * s * 0.52, y + s * 1.36, pr * 0.92)
        elif pose == "point":
            _paw_at(x + facing * s * 0.56, y + s * 1.02,
                    x + facing * s * 1.06, y + s * 0.72, pr)
            _paw_at(x - facing * s * 0.54, y + s * 1.06,
                    x - facing * s * 0.38, y + s * 0.68, pr * 0.90)
        elif pose == "rest":
            for sx in (-1, 1):
                _paw_at(x + sx * s * 0.52, y + s * 1.08,
                        x + sx * s * 0.28, y + s * 1.34, pr * 0.90)
        else:  # "hold"
            for sx in (-1, 1):
                _paw_at(x + sx * s * 0.56, y + s * 1.05,
                        x + sx * s * 0.30, y + s * 1.24, pr * 0.94)

    cat = tuantuan

    def draw_sky_corner_badge(
        self,
        *,
        book_id: str = "",
        book_title: str = "",
        page_number: int = 0,
        page_total: int = 0,
    ) -> bool:
        """Place an 18px bold rounded book-title + page-number badge in the emptiest sky corner.

        Automatically inspects top-left / top-right / top-sky candidate boxes after
        all props and characters are drawn so it avoids suns, moons, clouds, windows,
        and TuanTuan's ears completely.
        """
        if page_number <= 0:
            return False
        font_sky = _load_cjk_bold_font(18)
        if font_sky is None:
            return False
        short_title = _short_book_title_zh(book_id, book_title)
        resolved_total = page_total if page_total > 0 else BOOK_DEFAULT_TOTAL_PAGES.get(book_id, 0)
        label = (
            f"{short_title} · {page_number}/{resolved_total}"
            if resolved_total > 0
            else f"{short_title} · {page_number}"
        )
        d = self.d
        pill_h = 28
        pill_w = math.ceil(d.textlength(label, font=font_sky) + 22.0)

        candidates = (
            (18, 10),
            (self.w - 18 - pill_w, 10),
            (14, 5),
            (self.w - 14 - pill_w, 5),
            (520 - pill_w // 2, 5),
            ((self.w - pill_w) // 2, 8),
            (56, 38),
            ((self.w - pill_w) // 2, 38),
        )
        best: tuple[int, int, int, int, int] | None = None
        for prio, (cx0, cy0) in enumerate(candidates):
            x0 = max(6, min(self.w - 6 - pill_w, int(cx0)))
            y0 = max(4, int(cy0))
            x1, y1 = x0 + pill_w, y0 + pill_h
            pad_box = (max(0, x0 - 4), max(0, y0 - 3), min(self.w, x1 + 4), min(self.h, y1 + 4))
            cur_px = list(self.image.crop(pad_box).getdata())
            if self._bg_snapshot is not None:
                bg_px = list(self._bg_snapshot.crop(pad_box).getdata())
                prop_diff = sum(1 for a, b in zip(bg_px, cur_px) if a != b)
            else:
                prop_diff = 0
            dark_ink = sum(1 for v in cur_px if v < 60)
            score = (prop_diff, dark_ink, prio, x0, y0)
            if best is None or score < best:
                best = score
                if prop_diff == 0 and dark_ink == 0 and prio == 0:
                    break

        if best is None or best[0] > 40 or best[1] > 40:
            return False
        _, _, _, bx0, by0 = best
        bx1, by1 = bx0 + pill_w, by0 + pill_h
        if self.bg_kind in ("night", "rain"):
            d.rounded_rectangle(
                (max(0, bx0 - 2), max(0, by0 - 2), min(self.w - 1, bx1 + 2), by1 + 2),
                radius=12,
                fill=255,
            )
        d.rounded_rectangle((bx0, by0, bx1, by1), radius=10, fill=255, outline=0, width=2)
        _draw_vcentered_text(d, bx0 + 11.0, (by0 + by1) / 2.0, label, font=font_sky, fill=0)
        return True

    def draw_parent_caption(
        self,
        caption_text: str,
        *,
        book_id: str = "",
        book_title: str = "",
        page_number: int = 0,
        page_total: int = 0,
        action: str | None = None,
        revealed: bool = False,
        question: dict | None = None,
    ) -> bool:
        """Render a bold, eye-friendly parent co-reading bar in y=[430..478] + sky corner badge.

        Uses 21px-23px (auto 20px) Microsoft YaHei Bold / Noto CJK Bold story text
        and a 19px-20px bold high-contrast right interaction pill without touching
        any illustration pixel at y<=422.
        """
        if not caption_text or not caption_text.strip():
            return False
        font_23 = _load_cjk_bold_font(23)
        font_22 = _load_cjk_bold_font(22)
        font_21 = _load_cjk_bold_font(21)
        font_20 = _load_cjk_bold_font(20)
        font_pill_20 = _load_cjk_bold_font(20)
        font_pill_19 = _load_cjk_bold_font(19)
        if font_20 is None or font_pill_19 is None:
            return False

        if page_number > 0:
            self.draw_sky_corner_badge(
                book_id=book_id,
                book_title=book_title,
                page_number=page_number,
                page_total=page_total,
            )

        left_raw, badge_raw, badge_sparkle = _resolve_book_caption_parts(
            caption_text=caption_text,
            book_id=book_id,
            page_number=page_number,
            action=action,
            revealed=revealed,
            question=question,
        )
        d = self.d
        x0, y0, x1, y1 = CAPTION_BAR_BOX
        y_mid = (y0 + y1) / 2.0

        # Subtle white outer halo on dark ground so the black border never merges into night/soil
        if self.bg_kind in ("night", "garden", "rain"):
            d.rounded_rectangle(
                (x0 - 2, y0 - 2, x1 + 2, min(self.h - 1, y1 + 1)),
                radius=16,
                fill=255,
            )
        d.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=255, outline=0, width=3)

        right_limit = x1 - 14
        norm_action = action.strip().lower() if isinstance(action, str) and action.strip() else None
        if badge_raw:
            font_pill = (
                font_pill_20
                if (font_pill_20 is not None and len(badge_raw) <= 7)
                else font_pill_19
            )
            max_badge_text_px = 296.0
            fitted_badge = _fit_single_line_zh(d, badge_raw, font_pill, max_badge_text_px)
            sparkle_pad = 20.0 if badge_sparkle else 0.0
            badge_text_w = d.textlength(fitted_badge, font=font_pill)
            pill_w = math.ceil(badge_text_w + sparkle_pad + 26.0)
            pill_x1 = x1 - 8
            pill_x0 = pill_x1 - pill_w
            is_dark_action_pill = bool(norm_action and not revealed)
            if is_dark_action_pill:
                # High-contrast black capsule + pure white bold text for pre-action prompt
                d.rounded_rectangle((pill_x0, y0 + 6, pill_x1, y1 - 6), radius=11, fill=0, outline=0, width=2)
                _draw_vcentered_text(d, pill_x0 + 13.0, y_mid, fitted_badge, font=font_pill, fill=255)
            else:
                # Crisp thick-bordered white capsule + bold black text for reveal / question cue
                d.rounded_rectangle((pill_x0, y0 + 6, pill_x1, y1 - 6), radius=11, fill=255, outline=0, width=3)
                tx = pill_x0 + 13.0
                if badge_sparkle:
                    _draw_mini_sparkle(d, tx + 6.0, y_mid, r=5.8)
                    tx += sparkle_pad
                _draw_vcentered_text(d, tx, y_mid, fitted_badge, font=font_pill, fill=0)
            right_limit = pill_x0 - 12

        max_left_px = max(140.0, float(right_limit - (x0 + 16)))
        chosen_font = font_20
        for cand_font in (font_23, font_22, font_21, font_20):
            if cand_font is not None and d.textlength(left_raw, font=cand_font) <= max_left_px:
                chosen_font = cand_font
                break
        fitted_left = _fit_single_line_zh(d, left_raw, chosen_font, max_left_px)
        if fitted_left:
            _draw_vcentered_text(d, x0 + 16, y_mid, fitted_left, font=chosen_font, fill=0)
        return True

    def save(self, path: Path) -> None:
        self.image.save(path, format="PNG")


PROP_NAMES = (
    "sun", "moon", "smiling_moon", "star", "cloud", "thick_cloud_curtain",
    "tree", "flower", "flower_bud", "blooming_flower", "butterfly", "ball", "path",
    "bunny", "duck", "fish", "doll", "window", "bed", "basin", "postbox",
    "round_card", "square_card", "stamp", "raindrop", "splash_droplets",
    "pot", "bird", "dog", "awning", "tile", "night_window", "folded_towel",
    "toy_basket", "empty_basket", "banana_bunch", "fruit_basket_full",
    "bed_cover", "wagon", "leaf", "pup", "paw_right", "paw_left", "speech_bubble",
    "garden_bed", "sprout", "watering_can", "carrot", "apple", "apple_tree",
    "harvest_basket", "lotus_umbrella", "rain_umbrella", "puddle", "frog",
    "rainbow", "music_note", "market_stall", "mama_cat", "shopping_bag",
    "bear_vendor", "doctor_bear", "bear_cub", "heart_pulse", "stethoscope",
    "height_chart", "check_light", "brave_badge", "slide", "seesaw",
    "snack_platter", "shared_bowls", "crescent_cradle", "sleepy_cloud",
    "lantern_glow", "curtain_window",
)


_PROP_BOUNDS: dict[str, tuple[float, float, float, float]] = {
    "apple": (-0.80, -0.96, 0.80, 0.80),
    "apple_tree": (-1.04, -1.16, 1.04, 1.04),
    "awning": (-1.01, -0.80, 1.01, 0.25),
    "ball": (-1.02, -1.02, 1.02, 1.08),
    "banana_bunch": (-0.78, -0.58, 0.95, 0.52),
    "basin": (-1.02, -0.62, 1.02, 0.65),
    "bear_cub": (-0.88, -0.94, 0.88, 1.85),
    "bear_vendor": (-0.88, -0.94, 0.88, 1.85),
    "bed": (-1.60, -0.44, 1.60, 0.84),
    "bed_cover": (-1.48, -0.23, 1.48, 0.56),
    "bird": (-1.02, -0.69, 1.06, 0.68),
    "blooming_flower": (-1.28, -1.17, 1.28, 1.58),
    "brave_badge": (-0.70, -0.70, 0.70, 1.01),
    "bunny": (-0.88, -2.02, 1.15, 1.27),
    "butterfly": (-1.42, -1.07, 1.42, 0.75),
    "carrot": (-0.50, -1.07, 0.50, 0.89),
    "check_light": (-0.67, -0.22, 0.91, 0.22),
    "cloud": (-1.48, -0.95, 1.48, 0.72),
    "crescent_cradle": (-1.02, -1.02, 0.72, 1.02),
    "curtain_window": (-1.16, -0.76, 1.16, 0.89),
    "doctor_bear": (-0.88, -0.94, 0.88, 1.85),
    "dog": (-0.94, -0.67, 0.94, 0.75),
    "doll": (-0.74, -1.44, 0.74, 0.93),
    "duck": (-1.02, -1.04, 1.81, 0.95),
    "empty_basket": (-1.02, -0.97, 1.02, 0.73),
    "fish": (-1.68, -0.56, 1.03, 0.57),
    "flower": (-0.98, -0.91, 0.98, 1.53),
    "flower_bud": (-0.76, -0.66, 0.76, 1.45),
    "folded_towel": (-1.02, -0.44, 1.02, 0.45),
    "frog": (-0.97, -0.74, 0.97, 0.71),
    "fruit_basket_full": (-1.25, -0.87, 1.28, 0.83),
    "garden_bed": (-1.42, -0.32, 1.42, 0.39),
    "harvest_basket": (-1.02, -0.81, 1.02, 0.73),
    "heart_pulse": (-1.24, -1.17, 1.40, 1.31),
    "height_chart": (-0.30, -1.70, 0.30, 1.23),
    "lantern_glow": (-0.97, -0.94, 0.97, 0.75),
    "leaf": (-1.03, -0.88, 1.03, 0.67),
    "lotus_umbrella": (-1.07, -0.77, 1.07, 1.21),
    "mama_cat": (-1.66, -1.40, 1.31, 2.10),
    "market_stall": (-1.07, -0.88, 1.07, 0.73),
    "moon": (-1.02, -1.02, 0.72, 1.02),
    "music_note": (-0.60, -0.66, 0.57, 0.51),
    "night_window": (-1.16, -0.76, 1.16, 0.89),
    "path": (-1.94, -0.82, 1.94, 0.21),
    "paw_left": (-0.86, -0.42, 0.75, 0.33),
    "paw_right": (-0.74, -0.42, 0.87, 0.33),
    "postbox": (-1.02, -0.68, 1.02, 0.69),
    "pot": (-1.02, -0.24, 1.02, 1.03),
    "puddle": (-1.22, -0.27, 1.22, 0.28),
    "pup": (-0.94, -0.67, 1.23, 1.73),
    "rain_umbrella": (-1.12, -1.00, 1.12, 1.23),
    "rainbow": (-1.02, -1.02, 1.02, 0.0),
    "raindrop": (-0.46, -1.02, 0.46, 0.59),
    "round_card": (-1.02, -1.02, 1.02, 1.02),
    "seesaw": (-1.30, -0.54, 1.28, 0.55),
    "shared_bowls": (-1.67, -1.10, 1.67, 0.61),
    "shopping_bag": (-0.70, -0.90, 0.70, 0.69),
    "sleepy_cloud": (-1.48, -0.95, 1.48, 0.72),
    "slide": (-0.99, -1.07, 1.11, 0.91),
    "smiling_moon": (-1.02, -1.02, 0.72, 1.02),
    "snack_platter": (-1.67, -0.36, 1.67, 0.61),
    "speech_bubble": (-1.02, -0.60, 1.02, 0.78),
    "splash_droplets": (-1.44, -0.97, 1.44, 0.38),
    "sprout": (-0.82, -0.76, 0.82, 0.49),
    "square_card": (-1.02, -1.02, 1.02, 1.02),
    "stamp": (-0.98, -1.02, 0.98, 0.83),
    "star": (-0.98, -1.02, 0.98, 0.83),
    "stethoscope": (-0.70, -0.91, 0.70, 1.01),
    "sun": (-1.42, -1.54, 1.60, 1.54),
    "thick_cloud_curtain": (-1.72, -0.96, 1.72, 0.81),
    "tile": (-1.02, -0.24, 1.02, 0.25),
    "toy_basket": (-1.02, -0.87, 1.02, 0.63),
    "tree": (-0.96, -1.08, 0.96, 1.03),
    "wagon": (-1.06, -0.68, 1.03, 0.70),
    "watering_can": (-0.67, -0.87, 1.53, 0.55),
    "window": (-1.16, -0.94, 1.16, 1.05),
}

_HERO_PROP_NAMES = frozenset({
    "watering_can", "flower_bud", "blooming_flower", "flower", "sprout",
    "carrot", "apple", "banana_bunch", "empty_basket", "fruit_basket_full",
    "harvest_basket", "toy_basket", "shopping_bag", "lotus_umbrella",
    "rain_umbrella", "rainbow", "stethoscope", "heart_pulse", "brave_badge",
    "check_light", "moon", "smiling_moon", "crescent_cradle", "star",
    "lantern_glow", "music_note", "ball", "doll", "wagon", "pot", "basin",
    "folded_towel", "postbox", "round_card", "square_card", "stamp",
    "snack_platter", "shared_bowls", "speech_bubble", "splash_droplets",
    "butterfly", "leaf",
})
_COMPANION_PROP_NAMES = frozenset({
    "bunny", "duck", "fish", "bird", "dog", "pup", "frog",
    "mama_cat", "bear_vendor", "doctor_bear", "bear_cub",
})
_WIDE_BG_PROP_NAMES = frozenset({"path", "awning", "thick_cloud_curtain", "tile"})

BOOK_SAFE_TOP = 24.0
BOOK_SAFE_BOTTOM = 422.0


def _clamp_box(
    x: float,
    y: float,
    s: float,
    bounds: tuple[float, float, float, float],
    *,
    x_min: float = 18.0,
    x_max: float = 782.0,
    y_min: float = BOOK_SAFE_TOP,
    y_max: float = BOOK_SAFE_BOTTOM,
) -> tuple[float, float, float]:
    lx, ty, rx, by = bounds
    span_y = max(0.05, by - ty)
    span_x = max(0.05, rx - lx)
    s = min(s, (y_max - y_min) / span_y, (x_max - x_min) / span_x)
    min_cx = x_min - lx * s
    max_cx = x_max - rx * s
    cx = (min_cx + max_cx) * 0.5 if min_cx > max_cx else max(min_cx, min(max_cx, float(x)))
    min_cy = y_min - ty * s
    max_cy = y_max - by * s
    cy = (min_cy + max_cy) * 0.5 if min_cy > max_cy else max(min_cy, min(max_cy, float(y)))
    return cx, cy, s


def _question_safe_bottom(question: dict | None) -> float:
    if not question or not question.get("options"):
        return BOOK_SAFE_BOTTOM
    min_opt_y = min(float(opt.get("y", BOOK_SAFE_BOTTOM)) for opt in question["options"])
    return min(BOOK_SAFE_BOTTOM, max(240.0, min_opt_y - 8.0))


def _fit_cat_spec(cat_spec: list, *, y_max: float) -> list:
    cx, cy, s = float(cat_spec[0]), float(cat_spec[1]), float(cat_spec[2])
    mood = cat_spec[3] if len(cat_spec) > 3 else "curious"
    facing = cat_spec[4] if len(cat_spec) > 4 else 1
    pose = cat_spec[5] if len(cat_spec) > 5 else "sit"
    cat_bounds = (-1.31, -1.31, 1.66, 2.10) if facing == -1 else (-1.66, -1.31, 1.31, 2.10)
    nx, ny, ns = _clamp_box(cx, cy, s * 1.22, cat_bounds, y_max=y_max)
    return [nx, ny, ns, mood, facing, pose]


def _fit_prop_spec(
    name: str,
    x: float,
    y: float,
    s: float,
    *,
    y_max: float,
    bed_anchor: tuple[float, float, float, float] | None = None,
) -> tuple[float, float, float]:
    scale = (
        1.25 if name in _HERO_PROP_NAMES
        else 1.21 if name in _COMPANION_PROP_NAMES
        else 1.18
    )
    bounds = _PROP_BOUNDS.get(name, (-1.05, -1.05, 1.05, 1.05))
    x_pad = 8.0 if name in _WIDE_BG_PROP_NAMES else 18.0
    target_y = float(y)
    if name == "bed_cover" and bed_anchor is not None:
        orig_bed_y, orig_bed_s, final_bed_y, final_bed_s = bed_anchor
        if orig_bed_s > 0:
            target_y = final_bed_y + (float(y) - orig_bed_y) * (final_bed_s / orig_bed_s)
    return _clamp_box(
        float(x),
        target_y,
        float(s) * scale,
        bounds,
        x_min=x_pad,
        x_max=800.0 - x_pad,
        y_max=y_max,
    )


def render_page(
    art_spec: dict,
    target: Path,
    *,
    caption_text: str | None = None,
    book_id: str = "",
    book_title: str = "",
    page_number: int = 0,
    page_total: int = 0,
    action: str | None = None,
    revealed: bool = False,
    question: dict | None = None,
) -> None:
    art = Art()
    art.background(art_spec["bg"])
    safe_y_max = _question_safe_bottom(question)
    bed_anchor: tuple[float, float, float, float] | None = None
    for layer in ("props", "foreground"):
        if layer == "foreground" and art_spec.get("cat"):
            fitted_cat = _fit_cat_spec(art_spec["cat"], y_max=safe_y_max)
            if bed_anchor is not None and len(art_spec["cat"]) >= 3:
                orig_bed_y, orig_bed_s, final_bed_y, _ = bed_anchor
                bed_dy = final_bed_y - orig_bed_y
                if bed_dy < -2.0:
                    _, ny, ns = _clamp_box(
                        fitted_cat[0],
                        float(art_spec["cat"][1]) + bed_dy * 0.65,
                        fitted_cat[2],
                        (-1.66, -1.31, 1.66, 2.10),
                        y_max=safe_y_max,
                    )
                    fitted_cat[1], fitted_cat[2] = ny, ns
            art.tuantuan(*fitted_cat)
        for name, x, y, s in art_spec.get(layer, []):
            if name not in PROP_NAMES:
                raise ValueError(f"unknown prop {name}")
            nx, ny, ns = _fit_prop_spec(
                name, x, y, s, y_max=safe_y_max, bed_anchor=bed_anchor,
            )
            if name == "bed":
                bed_anchor = (float(y), float(s), ny, ns)
            getattr(art, name)(nx, ny, ns)
    if caption_text:
        art.draw_parent_caption(
            caption_text,
            book_id=book_id,
            book_title=book_title,
            page_number=page_number,
            page_total=page_total,
            action=action,
            revealed=revealed,
            question=question,
        )
    art.save(target)


def render_icon(kind: str, target: Path, size: int = ICON_SIZE) -> None:
    image_mod, draw_mod = _pil()
    image = image_mod.new("L", (size, size), 255)
    d = draw_mod.Draw(image)
    d.rectangle((0, 0, size - 1, size - 1), outline=0, width=5)
    c = size // 2
    if kind == "left":
        d.polygon([(11, c), (c + 2, 13), (c + 2, size - 13)], fill=0)
        d.rectangle((c + 2, c - 12, size - 11, c + 12), fill=0)
    elif kind == "right":
        d.polygon([(size - 11, c), (c - 2, 13), (c - 2, size - 13)], fill=0)
        d.rectangle((11, c - 12, c - 2, c + 12), fill=0)
    elif kind == "invite":
        d.rounded_rectangle((13, 18, size - 13, size - 28), radius=12, outline=0, width=5)
        d.line((32, size - 27, 27, size - 14, 48, size - 27), fill=0, width=5)
        for delta in (-15, 0, 15):
            d.ellipse((c + delta - 4, c - 9, c + delta + 4, c - 1), fill=0)
    elif kind == "pause":
        for delta in (-13, 13):
            d.rounded_rectangle((c + delta - 6, 18, c + delta + 6, size - 18),
                                radius=4, fill=0)
    elif kind in ("cat", "tuantuan"):
        art = Art(size, size)
        art.image = image
        art.d = d
        art.tuantuan(c + 3, c - 10, 27, "curious")
    elif kind in ("bunny", "rabbit"):
        art = Art(size, size)
        art.image = image
        art.d = d
        art.bunny(c, c + 15, 25)
    elif kind in ("ball", "doll", "bird", "dog", "wagon", "leaf", "carrot", "apple",
                  "lotus_umbrella", "rainbow", "stethoscope", "slide", "crescent_cradle"):
        art = Art(size, size)
        art.image = image
        art.d = d
        radii = {"ball": 34, "doll": 33, "wagon": 38, "leaf": 38, "carrot": 36, "apple": 37,
                 "lotus_umbrella": 36, "rainbow": 40, "stethoscope": 37, "slide": 36,
                 "crescent_cradle": 36, "bird": 36, "dog": 38}
        dy = 10 if kind == "doll" else 18 if kind == "rainbow" else 6 if kind == "carrot" else 0
        getattr(art, kind)(c, c + dy, radii.get(kind, 38))
    elif kind == "moon":
        art = Art(size, size)
        art.image = image
        art.d = d
        art.crescent_cradle(c + 4, c, 36)
    elif kind in ("two", "three"):
        offsets = (-19, 19) if kind == "two" else (-26, 0, 26)
        for dx in offsets:
            d.ellipse((c + dx - 10, c - 10, c + dx + 10, c + 10), fill=0)
    else:
        raise ValueError(f"unknown icon {kind}")
    image.save(target, format="PNG")


# --------------------------------------------------------------- the voice & chimes


def tone(text: str, target: Path) -> None:
    """Soft placeholder tone, length follows the text. NOT narration."""
    seconds = max(0.6, min(14.0, 0.28 * len(text)))
    samples = int(RATE * seconds)
    pcm = bytearray()
    for n in range(samples):
        ramp = min(1.0, n / 720, (samples - 1 - n) / 720)
        value = round(0.10 * max(0.0, ramp) * math.sin(2 * math.pi * 392 * n / RATE) * 32767)
        pcm.extend(struct.pack("<h", value))
    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(bytes(pcm))


def reveal_chime(action: str, target: Path) -> None:
    """Light, cheerful KPB2 v4 reveal chime WAV (24 kHz mono PCM16)."""
    if action not in kpb2.PAGE_ACTIONS:
        raise ValueError(f"unknown interactive action {action!r}")
    motifs = {
        "shake": ((523, 85), (659, 85), (784, 110), (1047, 160)),
        "face_down": ((494, 95), (659, 95), (784, 120), (988, 180)),
        "dial_turn": ((440, 85), (554, 85), (659, 105), (880, 165)),
    }
    pcm = bytearray()
    gap = b"\x00\x00" * (RATE * 20 // 1000)
    for idx, (hz, ms) in enumerate(motifs[action]):
        if idx:
            pcm.extend(gap)
        n_frames = RATE * ms // 1000
        attack = max(1, int(0.008 * RATE))
        release = max(1, int(0.032 * RATE))
        for i in range(n_frames):
            env = min(1.0, i / attack, (n_frames - 1 - i) / release)
            sig = (
                0.76 * math.sin(math.tau * hz * i / RATE)
                + 0.24 * math.sin(math.tau * 2.0 * hz * i / RATE)
            )
            val = round(0.18 * max(0.0, env) * sig * 32767)
            pcm.extend(struct.pack("<h", val))
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(bytes(pcm))


def speak(text: str, target: Path, backend: str, max_seconds: int, *, slow: bool = False) -> None:
    if backend == "tone":
        tone(text, target)
        return
    from content_pipeline import speech

    if backend == "windows-sapi":
        from functools import partial

        synthesize = partial(speech._windows_sapi_backend, rate=-2 if slow else 0)
        voice = speech.WINDOWS_MANDARIN_VOICE
    else:
        synthesize, voice = None, VOICE
    speech._generate(text, target, voice, synthesize=synthesize, replace=True, max_seconds=max_seconds)


# ------------------------------------------------------------- the sources


def load_stories(directory: Path = STORY_DIR) -> list[dict]:
    stories = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.story.json"))]
    return sorted(stories, key=kpb2.shelf_key)


def _check_art_spec(art_spec: object, where: str) -> None:
    if not isinstance(art_spec, dict) or "bg" not in art_spec:
        raise ValueError(f"{where}: art spec requires 'bg'")
    for layer in ("props", "foreground"):
        for item in art_spec.get(layer, []):
            if not isinstance(item, list) or len(item) != 4 or item[0] not in PROP_NAMES:
                raise ValueError(f"{where}: invalid prop {item!r}")


def check_story(story: dict) -> None:
    """Script-level checks (the compiler and kpb2.parse repeat the hard ones)."""
    book_id = story["book_id"]
    if not isinstance(book_id, str) or len(book_id) > 63 or not kpb2.BOOK_RE.fullmatch(book_id):
        raise ValueError("invalid story book_id")
    pages = story["pages"]
    if not 5 <= len(pages) <= kpb2.MAX_PAGES:
        raise ValueError(f"{book_id}: a story has 5..{kpb2.MAX_PAGES} pages")
    if not 5 <= len(story["title"]) <= 20:
        raise ValueError("title length")
    revision = story.get("revision", 1)
    if type(revision) is not int or not 1 <= revision <= 65535:
        raise ValueError(f"{book_id}: invalid revision")
    for number, page in enumerate(pages, 1):
        if not page["text"].strip() or len(page["text"]) > 60:
            raise ValueError(f"{book_id} page {number}: text must be 1..60 characters")
        _check_art_spec(page["art"], f"{book_id} page {number} art")
        action = page.get("action")
        has_reveal = "reveal_art" in page
        if action is None and has_reveal:
            raise ValueError(f"{book_id} page {number}: reveal_art requires action")
        if action is not None:
            if action not in kpb2.PAGE_ACTIONS or not has_reveal:
                raise ValueError(f"{book_id} page {number}: invalid action or missing reveal_art")
            _check_art_spec(page["reveal_art"], f"{book_id} page {number} reveal_art")
            if page["reveal_art"] == page["art"]:
                raise ValueError(f"{book_id} page {number}: reveal_art must differ from art")
            if "interaction" in page:
                inter = page["interaction"]
                if not isinstance(inter, dict) or inter.get("action") != action:
                    raise ValueError(f"{book_id} page {number}: interaction metadata mismatch")
        if "narration" in page:
            from content_pipeline.bedtime_audio import check_cues

            check_cues(page["text"], page["narration"])
        if "question" in page:
            question = page["question"]
            options = question["options"]
            keys = [opt["key"] for opt in options]
            for option in options:
                kpb2._check_box(option["x"], option["y"], ICON_SIZE, ICON_SIZE)
            if "answer" in question:
                if question["answer"] not in keys or "like_topic" in question or any("goto" in o for o in options):
                    raise ValueError(f"{book_id} page {number}: invalid comprehension answer")
    if "series" in story:
        series = story["series"]
        kpb2.check_series(story["content_id"], (series["id"], series["index"], series["count"],
                                                series["next_content_id"]))


def build_source(story: dict, out: Path, tts: str, approve: bool = False) -> Path:
    check_story(story)
    out.mkdir(parents=True, exist_ok=True)
    book_id = story["book_id"]
    book_title = story.get("title", "")
    total_pages = len(story["pages"])
    pages = []
    timing = {}
    icons: dict[str, str] = {}
    for number, page in enumerate(story["pages"], 1):
        page_action = page.get("action")
        page_question = page.get("question")
        render_page(
            page["art"],
            out / f"page_{number:02d}.png",
            caption_text=page["text"],
            book_id=book_id,
            book_title=book_title,
            page_number=number,
            page_total=total_pages,
            action=page_action,
            revealed=False,
            question=page_question,
        )
        audio = out / f"page_{number:02d}.wav"
        if "narration" in page:
            from content_pipeline.bedtime_audio import render_cues

            timing[str(number)] = render_cues(
                page["text"], page["narration"], audio,
                lambda text, line: speak(text, line, tts, 60, slow=True),
            )
        else:
            speak(page["text"], audio, tts, 60)
        entry = {"number": number, "text": page["text"], "approved": approve,
                 "image": f"page_{number:02d}.png", "image_mode": "grey",
                 "audio": f"page_{number:02d}.wav"}
        if "action" in page:
            action = page["action"]
            reveal_img = f"page_{number:02d}_reveal.png"
            reveal_wav = f"reveal_{number:02d}.wav"
            render_page(
                page["reveal_art"],
                out / reveal_img,
                caption_text=page["text"],
                book_id=book_id,
                book_title=book_title,
                page_number=number,
                page_total=total_pages,
                action=action,
                revealed=True,
                question=page_question,
            )
            reveal_chime(action, out / reveal_wav)
            entry["action"] = action
            entry["reveal_image"] = reveal_img
            entry["reveal_audio"] = reveal_wav
        if "next" in page:
            entry["next"] = page["next"]
        question = page.get("question")
        if question:
            speak(question["prompt"], out / f"q_{number:02d}.wav", tts, 15)
            options = []
            for option in question["options"]:
                icon = option["icon"]
                if icon not in icons:
                    render_icon(icon, out / f"icon_{icon}.png")
                    icons[icon] = f"icon_{icon}.png"
                speak(option["label"], out / f"name_{option['key']}_{number:02d}.wav", tts, 5)
                item = {"key": option["key"], "label": option["label"], "icon": icons[icon],
                        "audio": f"name_{option['key']}_{number:02d}.wav",
                        "x": option["x"], "y": option["y"]}
                for extra in ("goto", "like"):
                    if extra in option:
                        item[extra] = option[extra]
                options.append(item)
            q = {"prompt": question["prompt"], "prompt_audio": f"q_{number:02d}.wav",
                 "approved": approve, "options": options}
            for q_extra in ("like_topic", "answer", "voice_answer"):
                if q_extra in question:
                    q[q_extra] = question[q_extra]
            entry["questions"] = [q]
        pages.append(entry)
    book = {"schema_version": 2, "package_type": "book", "book_id": story["book_id"],
            "content_id": story["content_id"], "revision": story.get("revision", 1), "title": story["title"],
            "reviewer": "待成人审核" if not approve else "CI 草稿（未审核）",
            "approved": approve, "pages": pages}
    if "series" in story:
        book["series"] = story["series"]
    (out / "book.json").write_text(json.dumps(book, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    audio_source = "tone_placeholder" if tts == "tone" else f"edge_tts_draft:{VOICE}"
    if tts == "windows-sapi":
        from content_pipeline.speech import WINDOWS_MANDARIN_VOICE

        audio_source = f"windows_sapi_draft:{WINDOWS_MANDARIN_VOICE}"
    if timing:
        from content_pipeline.schema import write_json

        write_json(out / "NARRATION_TIMING.json", {"pages": timing})
    status = {
        "status": "draft", "needs_adult_review": True,
        "images": "procedural_draft_needs_illustrator_polish",
        "audio": audio_source,
        "approved_flags_set": approve,
        "next": "docs/V8_STORY_REVIEW.md 的清单逐项过完，再把 book.json 里的 approved 改成 true",
    }
    (out / "DRAFT_STATUS.json").write_text(json.dumps(status, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    return out / "book.json"


def build_all(output: Path, tts: str, approve: bool = False) -> list[Path]:
    return [build_source(s, output / s["book_id"], tts, approve) for s in load_stories()]


def pack_drafts(output: Path) -> list[dict]:
    """CI: placeholder audio + approved flags, only to prove the pipeline and
    the story graph compile. The result is NOT a finished book."""
    from tools.story_pack import make_pack

    results = []
    with tempfile.TemporaryDirectory(prefix="tuantuan_") as work:
        for story in load_stories():
            source = build_source(story, Path(work) / story["book_id"], "tone", approve=True)
            target = output / f"{story['book_id']}.kpb"
            results.append(make_pack(source, target, reviewed=True))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    build = sub.add_parser("build")
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--tts", choices=("edge", "windows-sapi", "tone"), default="edge")
    build.add_argument("--story", type=Path, help="Build a single standalone or series story source")
    pack = sub.add_parser("pack-draft")
    pack.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.cmd == "build":
        if args.story:
            story = json.loads(args.story.read_text(encoding="utf-8"))
            paths = [build_source(story, args.output / story["book_id"], args.tts)]
        else:
            paths = build_all(args.output, args.tts)
        for path in paths:
            print("DRAFT_SOURCE", path)
    else:
        for result in pack_drafts(args.output):
            print("DRAFT_PACK_NOT_REVIEWED", result["sha256"], result["package_bytes"])


if __name__ == "__main__":
    main()
