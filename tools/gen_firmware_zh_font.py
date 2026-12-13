"""Deterministic generator for firmware dual-size 1-bit Bold Chinese font.

Extracts all Chinese characters and punctuation used across the C++ firmware
scene renderer (`firmware/components/kid_app/src/*.cc` and `*.inc`) plus the
canonical parent-hint vocabulary, rasterizes crisp 18x18 (Medium) and 22x22
(Large) 1-bit bold glyphs from Microsoft YaHei Bold (`msyhbd.ttc` on Windows),
and writes a pure C++17 `constexpr` header
`firmware/components/kid_app/src/parent_zh_font.inc` (zero heap allocation).
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC_DIR = ROOT / "firmware" / "components" / "kid_app" / "src"
DEFAULT_OUTPUT = DEFAULT_SRC_DIR / "parent_zh_font.inc"

CELL_MEDIUM = 18
FONT_PX_MEDIUM = 17
BASE_THRESH_MEDIUM = 122
MAX_FILL_MEDIUM = 0.38

CELL_LARGE = 22
FONT_PX_LARGE = 21
BASE_THRESH_LARGE = 136
MAX_FILL_LARGE = 0.44

# Kept as alias for callers inspecting primary display size.
CELL_SIZE = CELL_LARGE

FONT_CANDIDATES = [
    Path("C:/Windows/Fonts/msyhbd.ttc"),
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("C:/Windows/Fonts/simsun.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
]

SPARSE_CHARS: frozenset[str] = frozenset(
    {"一", "二", "十", "七", "八", "人", "入", "几", "儿", "了", "卜", "小"}
)

# Complete canonical firmware parent-hint corpus so first-pass generation
# already covers every UI string before or after C++ edits.
BUILTIN_HINT_STRINGS: tuple[str, ...] = (
    # 1. Home action rail (5 cards)
    "对话",
    "绘本",
    "游戏",
    "照顾",
    "晚安",
    # 2. Corner ActionHint 1-line & 2-line bold labels
    "拨轮选卡",
    "短按确认",
    "长按返回",
    "选卡·返回",
    "按侧键说",
    "按住侧键",
    "开口对话",
    "按住说话",
    "按住拨轮",
    "说话学舌",
    "轻按开始",
    "轻按拨轮",
    "立即开始",
    "敲击跟拍",
    "左右倾斜",
    "操控移动",
    "轻轻摇晃",
    "翻面朝下",
    "翻回正面",
    "吹一口气",
    "拍拍小手",
    # 3. Upper-band Game / Sound / Rhythm parent companion hints
    "拨轮选卡片 · 短按进入",
    "上下选分类 · 短按进入",
    "挑一款游戏 · 长按返回",
    "再玩一次 · 或回主页",
    "答对啦 · 真棒",
    "太棒啦 · 挑战成功",
    "别急 · 换一张试试",
    "看看正确是这一张",
    "算一算合起来是几",
    "算一算还剩几个",
    "数一数哪边更多",
    "数一数哪边更少",
    "找出不同类的一个",
    "找出配对的另一半",
    "看看接着排什么",
    "看看小家伙在哪里",
    "猜猜现在什么心情",
    "选一选怎样更安全",
    "看天气选合适物品",
    "想一想哪张最合适",
    "找一找哪一格不同",
    "按大小排队补空缺",
    "看看这个时间做什么",
    "按箭头方向选位置",
    "找一找哪个可以吃",
    "找一找哪个不能吃",
    "数一数一共有几个",
    "观察大图选配对卡",
    "仔细听是哪种声音",
    "翻牌找相同配对",
    "左右倾斜走出迷宫",
    "倾斜让小球进圈",
    "把团团翻面躲猫猫",
    "翻回正面找到团团",
    "轻轻摇晃再数一数",
    "数一数骰子有几点",
    "数一数掉下几个果子",
    "音乐响摇晃 · 停下不动",
    "木头人定格 · 保持不动",
    "翻面切换白天黑夜",
    "翻回正面迎接白天",
    "对着麦克风吹一口气",
    "跟着拍拍小手",
    "按住拨轮说话学舌",
    "正在听说话 · 松手学舌",
    "团团正在变声学舌",
    "再按久一点点说话哦",
    "短按小房子返回主页",
    "上下选儿歌 · 短按播放",
    "拨轮选时长 · 短按开始",
    "正在打开儿歌",
    "摇篮曲轻柔伴睡中",
    "儿歌播放中 · 短按选歌",
    "按一下开始两分钟计时",
    "跟着沙漏刷满两分钟",
    "小牙齿刷得真干净",
    "按一下开始洗手计时",
    "搓搓小手洗满二十秒",
    "小手洗得真干净",
    "先听团团打节奏",
    "按拨轮或轻摇跟拍",
    "节奏跟得真棒",
    # 4. Menu / Care / Bedtime card bottom short titles
    "今日推荐",
    "动脑筋",
    "思维课",
    "下一关",
    "换一门课",
    "综合挑战",
    "思维课  短按选关开始",
    "闯关成功  短按进下一关",
    "本课通关  再练或换课",
    "第一关",
    "第二关",
    "第三关",
    "第四关",
    "第五关",
    "第六关",
    "第七关",
    "第八关",
    "第九关",
    "第十关",
    "第十一关",
    "第十二关",
    "动一动",
    "听声音",
    "小课堂",
    "贴纸册",
    "再玩一次",
    "回主页",
    "小问答",
    "滚小球",
    "躲猫猫",
    "吹蜡烛",
    "拍拍手",
    "找形状",
    "数一数",
    "昼与夜",
    "翻翻乐",
    "找宝宝",
    "分一分",
    "摇果树",
    "找影子",
    "木头人",
    "看天气",
    "辨左右",
    "找不同",
    "摇骰子",
    "六牌记忆",
    "排大小",
    "找规律",
    "走迷宫",
    "认时钟",
    "学说话",
    "儿歌台",
    "小邮局",
    "听动物",
    "猜动物",
    "猜车声",
    "猜乐器",
    "猜声音",
    "节奏队",
    "猜心情",
    "找不同类",
    "在哪里",
    "讲安全",
    "比多少",
    "拼一半",
    "排顺序",
    "加减法",
    "喂食",
    "洗澡",
    "梳毛",
    "挠痒痒",
    "换新衣",
    "好习惯",
    "刷牙",
    "洗手",
    "摇篮曲",
    "睡前书",
    "直接睡",
    "小鱼",
    "牛奶",
    "苹果",
    "胡萝卜",
    "小饼干",
    "饭团",
    "热饺子",
    "甜粽子",
    "圆月饼",
    "小帽子",
    "蝴蝶结",
    "小皇冠",
    "小花朵",
    "暖围巾",
    "小领结",
    "星奖章",
    "圆眼镜",
    "太阳镜",
    "小窝床",
    "小台灯",
    "星星灯",
    "待解锁",
    "收玩具",
    "喝温水",
    "自己穿",
    "吃蔬菜",
    "早睡觉",
    "读绘本",
    # 5. Care / Diary / Album / Shelf upper-band hints
    "轻轻摇晃搓泡泡",
    "翻面朝下冲干净",
    "洗得干净香喷喷",
    "拨轮挑选今日美食",
    "团团吃得好开心",
    "往复拨轮帮团团梳顺",
    "按一下帮团团梳顺",
    "毛发梳得真蓬松",
    "移羽毛再轻摇挠痒",
    "轻轻摇晃或按一下",
    "轻轻摇晃逗团团笑",
    "逗得团团哈哈笑",
    "小衣柜 · 拨轮试穿",
    "新装扮真好看",
    "按一下完成今日打卡",
    "按一下完成打卡",
    "今日好习惯已打卡",
    "按一下收好玩具",
    "玩具全都收好啦",
    "平放安静哄团团入睡",
    "轻轻放平哄团团睡",
    "团团快要睡着啦",
    "睡前仪式 · 挑一项准备晚安",
    "今日陪伴日记",
    "本周陪伴回顾",
    "喂食 · 洗护 · 游戏 · 习惯",
    "本周陪伴回顾：喂食·洗护·游戏·习惯",
    "贴纸收藏册 · 拨轮翻页",
    "绘本书架 · 拨轮挑书阅读",
    "睡前绘本架 · 安静伴读",
    "续读",
    "书签",
    # 6. Parent menu pages 1..3 (including V10 save archive slots & SD backup/restore)
    "早起时间",
    "晚睡时间",
    "安静时段",
    "安静开始",
    "安静结束",
    "午休开关",
    "音量上限",
    "夜间音量",
    "体感开关",
    "服务配对",
    "习惯提醒",
    "生日月份",
    "生日日期",
    "孩子年龄",
    "麦克风",
    "存档槽位",
    "备份到卡",
    "从卡恢复",
    "直接对话",
    "短按备份",
    "短按恢复",
    "已备份",
    "已恢复",
    "失败",
    "洗护",
    "星星",
    "成长",
    "近七天陪伴打卡 · 累计成长统计",
    # 7. V11 D2 Song titles, Diary badges, Parent page/habit/request headers
    "上下选儿歌 短按播放",
    "拨轮选时长 短按开始",
    "儿歌播放中 短按选歌",
    "小星星",
    "两只老虎",
    "小羊羔",
    "小鸭子",
    "轻柔摇篮曲",
    "伦敦桥",
    "欢乐颂",
    "划小船",
    "王老先生",
    "晚安摇篮曲",
    "精选儿歌",
    "伴睡摇篮曲",
    "开心喂食",
    "听读绘本",
    "互动游戏",
    "洗护照顾",
    "习惯打卡",
    "今天一起去玩吧",
    "时间与音量",
    "成长与存档",
    "七天统计",
    "整理",
    "喝水",
    "穿衣",
    "蔬菜",
    "早睡",
    "阅读",
    "清空成长记忆",
    "切换团团性格",
    # 8. V11 D3 English review & echo-compare hints (pre-added)
    "今日复习",
    "跟读对比",
    "正在录音 松手对比",
    "先听自己 再听示范",
    "跟读真棒",
)

_COMMENT_RE = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/")
_STRING_LITERAL_RE = re.compile(r'(?:u8)?"((?:\\.|[^"\\])*)"')


def strip_cpp_comments(source: str) -> str:
    return _COMMENT_RE.sub("", source)


def extract_cpp_non_ascii_strings(src_dir: Path) -> list[str]:
    """Return all UTF-8 string literals containing non-ASCII chars in scene renderer sources."""
    target_files = [
        src_dir / "scene_model.cc",
        src_dir / "guide_draw.inc",
        src_dir / "menu_draw.inc",
        src_dir / "stars_draw_v9.inc",
        src_dir / "care_draw_v9.inc",
        src_dir / "care_week_draw.inc",
        src_dir / "parent_draw_v9.inc",
        src_dir / "rhythm_draw.inc",
        src_dir / "sound_draw_v9.inc",
        src_dir / "shelf_draw.inc",
        src_dir / "english_draw.inc",
        src_dir.parent / "include" / "kid_app" / "english_cards.h",
    ]
    found: list[str] = []
    for path in target_files:
        if not path.is_file():
            continue
        cleaned = strip_cpp_comments(path.read_text(encoding="utf-8"))
        for match in _STRING_LITERAL_RE.finditer(cleaned):
            raw = match.group(1)
            text = (
                bytes(raw, "utf-8")
                .decode("unicode_escape")
                .encode("latin1")
                .decode("utf-8", errors="ignore")
                if "\\x" in raw
                else raw
            )
            if any(ord(ch) > 127 for ch in text):
                found.append(text)
    return found


def resolve_font_path(explicit: Path | None = None) -> Path:
    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(f"Font file not found: {explicit}")
        return explicit
    for candidate in FONT_CANDIDATES:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("No CJK TrueType/OpenType font found on system")


def compute_baseline_offset(font: ImageFont.FreeTypeFont, cell: int) -> int:
    probe = Image.new("L", (96, 96), 255)
    draw = ImageDraw.Draw(probe)
    ref_chars = "国永量算起警绘照"
    top = min(draw.textbbox((24, 24), ch, font=font)[1] for ch in ref_chars) - 24
    bottom = max(draw.textbbox((24, 24), ch, font=font)[3] for ch in ref_chars) - 24
    span = bottom - top
    return (cell - span) // 2 - top


def rasterize_bold_glyph(
    ch: str,
    font: ImageFont.FreeTypeFont,
    cell: int,
    baseline_oy: int,
    base_threshold: int,
    max_fill_ratio: float,
) -> tuple[int, list[int]]:
    """Return (advance_px, `cell` uint32 row masks with MSB bit 31 = x=0)."""
    if ch == "·":
        rows = [0] * cell
        dot = 3 if cell >= 20 else 2
        adv = 9 if cell >= 20 else 7
        x0 = (adv - dot) // 2
        y0 = (cell - dot) // 2
        mask = 0
        for dx in range(dot):
            mask |= 1 << (31 - (x0 + dx))
        for dy in range(dot):
            rows[y0 + dy] = mask
        return adv, rows

    if ch in ("：", ":"):
        rows = [0] * cell
        dot = 3 if cell >= 20 else 2
        adv = 9 if cell >= 20 else 7
        x0 = (adv - dot) // 2
        y1 = cell * 3 // 10
        y2 = cell * 65 // 100
        mask = 0
        for dx in range(dot):
            mask |= 1 << (31 - (x0 + dx))
        for y0 in (y1, y2):
            for dy in range(dot):
                rows[y0 + dy] = mask
        return adv, rows

    canvas = Image.new("L", (cell * 2, cell * 2), 255)
    draw = ImageDraw.Draw(canvas)
    bbox = draw.textbbox((0, 0), ch, font=font)
    gw = bbox[2] - bbox[0]
    ox = (cell - gw) // 2 - bbox[0]
    draw.text((ox, baseline_oy), ch, fill=0, font=font)
    crop = canvas.crop((0, 0, cell, cell))

    def build_rows(thr: int) -> tuple[list[int], int]:
        out_rows: list[int] = []
        ink_count = 0
        for y in range(cell):
            row_mask = 0
            for x in range(cell):
                val = crop.getpixel((x, y))
                assert isinstance(val, int)
                if val < thr:
                    row_mask |= 1 << (31 - x)
                    ink_count += 1
            out_rows.append(row_mask)
        return out_rows, ink_count

    min_ink = (cell * 2) if ch in SPARSE_CHARS else (cell * 3)
    max_ink = int(cell * cell * max_fill_ratio)

    rows, ink = build_rows(base_threshold)
    if ink < min_ink:
        for boost_thr in (base_threshold + 18, base_threshold + 36, 192, 212):
            cand_rows, cand_ink = build_rows(boost_thr)
            rows, ink = cand_rows, cand_ink
            if ink >= min_ink:
                break
    elif ink > max_ink:
        for sharper_thr in (base_threshold - 12, base_threshold - 24, base_threshold - 34):
            if sharper_thr < 80:
                break
            cand_rows, cand_ink = build_rows(sharper_thr)
            if cand_ink >= min_ink:
                rows, ink = cand_rows, cand_ink
            if ink <= max_ink:
                break

    return cell, rows


def collect_codepoints(extra_strings: Iterable[str] = (), include_builtin: bool = False) -> list[str]:
    chars: set[str] = {"·", "："}
    corpus = (*BUILTIN_HINT_STRINGS, *extra_strings) if include_builtin else tuple(extra_strings)
    for text in corpus:
        for ch in text:
            if ch in (" ", "\t", "\n", "\r"):
                continue
            if ord(ch) > 127 or ch in (":",):
                if ord(ch) > 0xFFFF:
                    raise ValueError(f"Non-BMP codepoint U+{ord(ch):X} unsupported in uint16 glyph table")
                chars.add(ch)
    return sorted(chars, key=ord)


def format_cpp_escape_utf8(text: str) -> str:
    return "".join(f"\\x{b:02X}" for b in text.encode("utf-8"))


def render_inc_header(
    glyphs_18: list[tuple[str, int, list[int]]],
    glyphs_22: list[tuple[str, int, list[int]]],
    verified_strings: list[str],
    font_name: str,
) -> str:
    assert len(glyphs_18) == len(glyphs_22)
    lines: list[str] = [
        "// Auto-generated by tools/gen_firmware_zh_font.py -- DO NOT EDIT BY HAND.",
        f"// Source font: {font_name} (dual-size {CELL_MEDIUM}x{CELL_MEDIUM} Medium + {CELL_LARGE}x{CELL_LARGE} Large 1-bit Bold, {len(glyphs_22)} glyphs).",
        "// Included inside scene_model.cc anonymous namespace. Pure C++17 constexpr, 0 heap.",
        "",
        "enum class ZhSize : uint8_t {",
        "    Medium = 0,  // 18x18 Microsoft YaHei Bold",
        "    Large = 1,   // 22x22 Microsoft YaHei Bold",
        "};",
        "",
        f"constexpr int kZhMediumHeight = {CELL_MEDIUM};",
        f"constexpr int kZhLargeHeight = {CELL_LARGE};",
        "",
        "constexpr int ZhFontHeight(ZhSize size) {",
        "    return size == ZhSize::Large ? kZhLargeHeight : kZhMediumHeight;",
        "}",
        "",
        "constexpr int ZhSpaceWidth(ZhSize size) {",
        "    return size == ZhSize::Large ? 6 : 5;",
        "}",
        "",
        "struct ZhGlyph18 {",
        "    uint16_t codepoint;",
        "    uint16_t advance;",
        "    uint32_t rows[kZhMediumHeight];",
        "};",
        "",
        "struct ZhGlyph22 {",
        "    uint16_t codepoint;",
        "    uint16_t advance;",
        "    uint32_t rows[kZhLargeHeight];",
        "};",
        "",
        f"constexpr ZhGlyph18 kParentZhGlyphs18[{len(glyphs_18)}] = {{",
    ]

    for ch, advance, rows in glyphs_18:
        cp = ord(ch)
        row_hex = ", ".join(f"0x{r:08X}u" for r in rows)
        lines.append(f"    {{0x{cp:04X}u, {advance}u, {{{row_hex}}}}},  // U+{cp:04X}")

    lines.extend(
        [
            "};",
            "",
            f"constexpr ZhGlyph22 kParentZhGlyphs22[{len(glyphs_22)}] = {{",
        ]
    )

    for ch, advance, rows in glyphs_22:
        cp = ord(ch)
        row_hex = ", ".join(f"0x{r:08X}u" for r in rows)
        lines.append(f"    {{0x{cp:04X}u, {advance}u, {{{row_hex}}}}},  // U+{cp:04X}")

    lines.extend(
        [
            "};",
            "",
            "constexpr const ZhGlyph18* FindZhGlyph18(uint32_t cp) {",
            "    if (cp > 0xFFFFu) return nullptr;",
            "    size_t lo = 0;",
            "    size_t hi = sizeof(kParentZhGlyphs18) / sizeof(kParentZhGlyphs18[0]);",
            "    while (lo < hi) {",
            "        const size_t mid = lo + (hi - lo) / 2;",
            "        if (kParentZhGlyphs18[mid].codepoint == cp) return &kParentZhGlyphs18[mid];",
            "        if (kParentZhGlyphs18[mid].codepoint < cp) lo = mid + 1;",
            "        else hi = mid;",
            "    }",
            "    return nullptr;",
            "}",
            "",
            "constexpr const ZhGlyph22* FindZhGlyph22(uint32_t cp) {",
            "    if (cp > 0xFFFFu) return nullptr;",
            "    size_t lo = 0;",
            "    size_t hi = sizeof(kParentZhGlyphs22) / sizeof(kParentZhGlyphs22[0]);",
            "    while (lo < hi) {",
            "        const size_t mid = lo + (hi - lo) / 2;",
            "        if (kParentZhGlyphs22[mid].codepoint == cp) return &kParentZhGlyphs22[mid];",
            "        if (kParentZhGlyphs22[mid].codepoint < cp) lo = mid + 1;",
            "        else hi = mid;",
            "    }",
            "    return nullptr;",
            "}",
            "",
            "constexpr bool NextUtf8Codepoint(const char*& p, uint32_t* out_cp) {",
            "    if (!p || *p == '\\0') return false;",
            "    const uint8_t b0 = static_cast<uint8_t>(*p++);",
            "    if (b0 < 0x80u) {",
            "        *out_cp = b0;",
            "        return true;",
            "    }",
            "    if ((b0 & 0xE0u) == 0xC0u) {",
            "        const uint8_t b1 = static_cast<uint8_t>(*p);",
            "        if ((b1 & 0xC0u) != 0x80u) return false;",
            "        ++p;",
            "        *out_cp = ((static_cast<uint32_t>(b0 & 0x1Fu) << 6) | (b1 & 0x3Fu));",
            "        return true;",
            "    }",
            "    if ((b0 & 0xF0u) == 0xE0u) {",
            "        const uint8_t b1 = static_cast<uint8_t>(p[0]);",
            "        const uint8_t b2 = static_cast<uint8_t>(p[1]);",
            "        if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u) return false;",
            "        p += 2;",
            "        *out_cp = ((static_cast<uint32_t>(b0 & 0x0Fu) << 12) |",
            "                   (static_cast<uint32_t>(b1 & 0x3Fu) << 6) |",
            "                   static_cast<uint32_t>(b2 & 0x3Fu));",
            "        return true;",
            "    }",
            "    if ((b0 & 0xF8u) == 0xF0u) {",
            "        const uint8_t b1 = static_cast<uint8_t>(p[0]);",
            "        const uint8_t b2 = static_cast<uint8_t>(p[1]);",
            "        const uint8_t b3 = static_cast<uint8_t>(p[2]);",
            "        if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u || (b3 & 0xC0u) != 0x80u)",
            "            return false;",
            "        p += 3;",
            "        *out_cp = ((static_cast<uint32_t>(b0 & 0x07u) << 18) |",
            "                   (static_cast<uint32_t>(b1 & 0x3Fu) << 12) |",
            "                   (static_cast<uint32_t>(b2 & 0x3Fu) << 6) |",
            "                   static_cast<uint32_t>(b3 & 0x3Fu));",
            "        return true;",
            "    }",
            "    return false;",
            "}",
            "",
            "constexpr bool ZhGlyph18HasInk(const ZhGlyph18& g) {",
            "    for (int r = 0; r < kZhMediumHeight; ++r) {",
            "        if (g.rows[r] != 0u) return true;",
            "    }",
            "    return false;",
            "}",
            "",
            "constexpr bool ZhGlyph22HasInk(const ZhGlyph22& g) {",
            "    for (int r = 0; r < kZhLargeHeight; ++r) {",
            "        if (g.rows[r] != 0u) return true;",
            "    }",
            "    return false;",
            "}",
            "",
            "constexpr bool HasAllZhGlyphs(const char* utf8) {",
            "    if (!utf8) return false;",
            "    const char* p = utf8;",
            "    uint32_t cp = 0;",
            "    bool saw_any = false;",
            "    while (*p != '\\0') {",
            "        if (!NextUtf8Codepoint(p, &cp)) return false;",
            "        if (cp == ' ') continue;",
            "        const ZhGlyph18* g18 = FindZhGlyph18(cp);",
            "        const ZhGlyph22* g22 = FindZhGlyph22(cp);",
            "        if (!g18 || !ZhGlyph18HasInk(*g18) || !g22 || !ZhGlyph22HasInk(*g22)) return false;",
            "        saw_any = true;",
            "    }",
            "    return saw_any;",
            "}",
            "",
            "constexpr int MeasureZhTextWidth(const char* utf8, int tracking = 1,",
            "                                 ZhSize size = ZhSize::Medium) {",
            "    if (!utf8 || *utf8 == '\\0') return 0;",
            "    const char* p = utf8;",
            "    uint32_t cp = 0;",
            "    int width = 0;",
            "    bool first = true;",
            "    const int space_w = ZhSpaceWidth(size);",
            "    while (*p != '\\0') {",
            "        if (!NextUtf8Codepoint(p, &cp)) break;",
            "        if (cp == ' ') {",
            "            width += space_w;",
            "            first = true;",
            "            continue;",
            "        }",
            "        uint16_t adv = 0;",
            "        if (size == ZhSize::Large) {",
            "            const ZhGlyph22* g = FindZhGlyph22(cp);",
            "            if (!g) continue;",
            "            adv = g->advance;",
            "        } else {",
            "            const ZhGlyph18* g = FindZhGlyph18(cp);",
            "            if (!g) continue;",
            "            adv = g->advance;",
            "        }",
            "        if (!first) width += tracking;",
            "        first = false;",
            "        width += static_cast<int>(adv);",
            "    }",
            "    return width;",
            "}",
            "",
            "inline void DrawZhText(MonoFrame& f, int x, int y, const char* utf8, bool ink = true,",
            "                       int tracking = 1, ZhSize size = ZhSize::Medium) {",
            "    if (!utf8 || *utf8 == '\\0') return;",
            "    const char* p = utf8;",
            "    uint32_t cp = 0;",
            "    int cur_x = x;",
            "    bool first = true;",
            "    const int space_w = ZhSpaceWidth(size);",
            "    const int h = ZhFontHeight(size);",
            "    while (*p != '\\0') {",
            "        if (!NextUtf8Codepoint(p, &cp)) break;",
            "        if (cp == ' ') {",
            "            cur_x += space_w;",
            "            first = true;",
            "            continue;",
            "        }",
            "        const uint32_t* rows = nullptr;",
            "        int adv = 0;",
            "        if (size == ZhSize::Large) {",
            "            const ZhGlyph22* g = FindZhGlyph22(cp);",
            "            if (!g) continue;",
            "            rows = g->rows;",
            "            adv = static_cast<int>(g->advance);",
            "        } else {",
            "            const ZhGlyph18* g = FindZhGlyph18(cp);",
            "            if (!g) continue;",
            "            rows = g->rows;",
            "            adv = static_cast<int>(g->advance);",
            "        }",
            "        if (!first) cur_x += tracking;",
            "        first = false;",
            "        for (int dy = 0; dy < h; ++dy) {",
            "            const uint32_t row = rows[dy];",
            "            if (!row) continue;",
            "            for (int dx = 0; dx < adv; ++dx) {",
            "                if ((row & (0x80000000u >> dx)) != 0u) {",
            "                    f.SetPixel(cur_x + dx, y + dy, ink);",
            "                }",
            "            }",
            "        }",
            "        cur_x += adv;",
            "    }",
            "}",
            "",
            "inline void DrawZhCentered(MonoFrame& f, int cx, int y, const char* utf8, bool ink = true,",
            "                           bool clear_pad = false, int tracking = 1,",
            "                           ZhSize size = ZhSize::Medium) {",
            "    if (!utf8 || *utf8 == '\\0') return;",
            "    const int w = MeasureZhTextWidth(utf8, tracking, size);",
            "    if (w <= 0) return;",
            "    const int h = ZhFontHeight(size);",
            "    int x0 = cx - w / 2;",
            "    if (x0 < 4) x0 = 4;",
            "    if (x0 + w > MonoFrame::kWidth - 4) x0 = MonoFrame::kWidth - 4 - w;",
            "    if (clear_pad) {",
            "        FillRoundRect(f, x0 - 3, y - 1, w + 6, h + 2, 4, !ink);",
            "    }",
            "    DrawZhText(f, x0, y, utf8, ink, tracking, size);",
            "}",
            "",
            "inline void DrawZhVertical(MonoFrame& f, int cx, int cy, const char* utf8, bool ink = true,",
            "                           int row_gap = 4, ZhSize size = ZhSize::Large) {",
            "    if (!utf8 || *utf8 == '\\0') return;",
            "    uint32_t cps[8]{};",
            "    int count = 0;",
            "    const char* p = utf8;",
            "    uint32_t cp = 0;",
            "    while (*p != '\\0' && count < 8) {",
            "        if (!NextUtf8Codepoint(p, &cp)) break;",
            "        if (cp == ' ') continue;",
            "        cps[count++] = cp;",
            "    }",
            "    if (count == 0) return;",
            "    const int h = ZhFontHeight(size);",
            "    const int total_h = count * h + (count - 1) * row_gap;",
            "    int cur_y = cy - total_h / 2;",
            "    for (int i = 0; i < count; ++i) {",
            "        const uint32_t* rows = nullptr;",
            "        int adv = 0;",
            "        if (size == ZhSize::Large) {",
            "            const ZhGlyph22* g = FindZhGlyph22(cps[i]);",
            "            if (!g) continue;",
            "            rows = g->rows;",
            "            adv = static_cast<int>(g->advance);",
            "        } else {",
            "            const ZhGlyph18* g = FindZhGlyph18(cps[i]);",
            "            if (!g) continue;",
            "            rows = g->rows;",
            "            adv = static_cast<int>(g->advance);",
            "        }",
            "        const int x0 = cx - adv / 2;",
            "        for (int dy = 0; dy < h; ++dy) {",
            "            const uint32_t row = rows[dy];",
            "            if (!row) continue;",
            "            for (int dx = 0; dx < adv; ++dx) {",
            "                if ((row & (0x80000000u >> dx)) != 0u) {",
            "                    f.SetPixel(x0 + dx, cur_y + dy, ink);",
            "                }",
            "            }",
            "        }",
            "        cur_y += h + row_gap;",
            "    }",
            "}",
            "",
            "constexpr bool VerifyAllParentZhStrings() {",
            "    constexpr const char* kAllStrings[] = {",
        ]
    )

    for s in sorted(set(verified_strings)):
        lines.append(f'        "{format_cpp_escape_utf8(s)}",')

    lines.extend(
        [
            "    };",
            "    constexpr size_t kN18 = sizeof(kParentZhGlyphs18) / sizeof(kParentZhGlyphs18[0]);",
            "    constexpr size_t kN22 = sizeof(kParentZhGlyphs22) / sizeof(kParentZhGlyphs22[0]);",
            "    if (kN18 == 0 || kN18 != kN22) return false;",
            "    for (size_t i = 0; i < kN18; ++i) {",
            "        if (kParentZhGlyphs18[i].codepoint != kParentZhGlyphs22[i].codepoint) return false;",
            "        if (i > 0 && kParentZhGlyphs18[i - 1].codepoint >= kParentZhGlyphs18[i].codepoint)",
            "            return false;",
            "    }",
            "    for (const char* s : kAllStrings) {",
            "        if (!HasAllZhGlyphs(s)) return false;",
            "    }",
            "    return true;",
            "}",
            "static_assert(VerifyAllParentZhStrings(),",
            '              "Every firmware Chinese hint string must have 100% non-empty 18x18 & 22x22 bold glyphs in parent_zh_font.inc");',
            "",
        ]
    )
    return "\n".join(lines)


def generate_header(
    src_dir: Path = DEFAULT_SRC_DIR,
    output_path: Path = DEFAULT_OUTPUT,
    font_path: Path | None = None,
) -> dict[str, int]:
    resolved_font = resolve_font_path(font_path)
    font_18 = ImageFont.truetype(str(resolved_font), FONT_PX_MEDIUM)
    font_22 = ImageFont.truetype(str(resolved_font), FONT_PX_LARGE)
    boy_18 = compute_baseline_offset(font_18, CELL_MEDIUM)
    boy_22 = compute_baseline_offset(font_22, CELL_LARGE)

    cpp_strings = extract_cpp_non_ascii_strings(src_dir)
    all_strings = list(dict.fromkeys((*BUILTIN_HINT_STRINGS, *cpp_strings)))
    chars = collect_codepoints(all_strings, include_builtin=True)

    glyphs_18: list[tuple[str, int, list[int]]] = []
    glyphs_22: list[tuple[str, int, list[int]]] = []
    for ch in chars:
        adv18, rows18 = rasterize_bold_glyph(
            ch, font_18, CELL_MEDIUM, boy_18, BASE_THRESH_MEDIUM, MAX_FILL_MEDIUM
        )
        adv22, rows22 = rasterize_bold_glyph(
            ch, font_22, CELL_LARGE, boy_22, BASE_THRESH_LARGE, MAX_FILL_LARGE
        )
        if not any(rows18):
            raise RuntimeError(f"18x18 Glyph U+{ord(ch):04X} ({ch!r}) produced an empty bitmap")
        if not any(rows22):
            raise RuntimeError(f"22x22 Glyph U+{ord(ch):04X} ({ch!r}) produced an empty bitmap")
        glyphs_18.append((ch, adv18, rows18))
        glyphs_22.append((ch, adv22, rows22))

    header_text = render_inc_header(glyphs_18, glyphs_22, all_strings, resolved_font.name)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header_text, encoding="utf-8", newline="\n")
    rom_bytes = len(glyphs_18) * (4 + CELL_MEDIUM * 4) + len(glyphs_22) * (4 + CELL_LARGE * 4)
    return {
        "glyph_count": len(glyphs_22),
        "string_count": len(all_strings),
        "rom_bytes": rom_bytes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate firmware/components/kid_app/src/parent_zh_font.inc")
    parser.add_argument("--src-dir", type=Path, default=DEFAULT_SRC_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--font", type=Path, default=None)
    args = parser.parse_args()
    stats = generate_header(src_dir=args.src_dir, output_path=args.output, font_path=args.font)
    print(
        f"Generated {args.output} ({stats['glyph_count']} dual-size bold glyphs, "
        f"{stats['string_count']} strings, ~{stats['rom_bytes']} B ROM)"
    )


if __name__ == "__main__":
    main()
