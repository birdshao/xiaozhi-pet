"""Read-only, browser-based adult review and clue-icon renderer for KPG1 lessons.

The visual symbols here provide clear big-silhouette clue & option illustrations
for both adult HTML review (`_schematic`) and Pillow ePaper preview cards
(`draw_course_art` / `draw_course_tuantuan`), unified with firmware tabby TuanTuan.
All audio references point to local staged WAVs; no network code, scoring,
submission, self-approval or public upload is contained in this file.
"""
from __future__ import annotations

from html import escape
import json
import math
from pathlib import Path

from content_pipeline.game_lessons import validate_lesson, audio_key
from content_pipeline.audio_qc import analyze_wav
from content_pipeline.game_packaging import _manifest, MAX_GAME_WAV
from content_pipeline.schema import ContentError, canonical_json, write_json
from content_pipeline.packaging import _hash, _asset, _sha_file
from tools.game_pack import SIZED_ART

GAME_ICONS = {
    "match_shape": "认形状与线索配对",
    "count": "数数",
    "big_small": "比较大小",
    "animal_sound": "听声找动物",
}
SKILL_ICONS = {
    "math.shapes_basic": "认识图形与实物线索配对",
    "math.count_1_5": "数数与数量对应",
    "math.size_compare": "大小比较与视觉推理",
    "math.more_less": "多一个与少一个",
    "science.animal_sounds": "听声找动物",
    "science.animal_habits": "动物线索与生活习性推理",
    "social.daily_habits": "日常好习惯因果推理",
}
CLUE_ICON_LABELS = {
    "clue_cat_paw": "梅花猫爪印与小毛线球",
    "clue_rabbit_carrot": "大胡萝卜与草丛长耳剪影",
    "clue_bird_nest": "树枝鸟窝与小鸟蛋",
    "clue_bee_flower": "盛开花朵与六角蜂巢",
    "clue_frog_lily": "圆荷叶露珠与池塘水波",
    "clue_dog_bone": "肉骨头与尖顶小狗屋",
    "clue_fish_bubbles": "水草波纹与一串水泡泡",
    "clue_dirty_hands": "沾满泥巴点点的小脏手",
    "clue_sweet_bedtime": "吃完甜点与睡前弯月亮",
    "clue_messy_toys": "玩具积木散落一地",
    "clue_sneeze_nose": "打喷嚏飞沫点点",
    "clue_hot_sun": "烈日当空晒得热乎乎",
    "clue_morning_sun": "清晨太阳升起小闹钟",
    "clue_sweaty_cup": "运动流汗与口渴空杯",
    "clue_sleepy_moon": "夜深弯月星星亮起",
    "clue_shape_wheel": "圆溜溜小车轮",
    "clue_shape_window": "四四方方田字窗",
    "clue_shape_tent": "三个尖角小帐篷",
    "clue_shape_night_star": "星轨闪烁魔法棒",
    "clue_shape_gift_heart": "丝带心形信封卡",
    "clue_size_big": "找大的（向外放大提示框）",
    "clue_size_small": "找小的（向内缩小提示框）",
}
SESSION_CUES = {
    "right": "答对任一道题",
    "try_again": "答错且本题还能重试",
    "reveal": "重试用完并显示答案",
    "bye": "完成一局、主动退出或闲置超时",
    "completed": "试点课程完成后显示再玩和回家图卡",
}

# Unified tabby cat (3 forehead stripes + double-layered ears + double eye highlights + blush + collar bell)
ANIMAL_DRAWINGS = {
    "cat": (
        '<polygon points="31,35 28,9 49,23" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<polygon points="34,32 32,15 45,24" fill="#bdbdbd" stroke="#252525" stroke-width="1.8"/>'
        '<polygon points="89,35 92,9 71,23" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<polygon points="86,32 88,15 75,24" fill="#bdbdbd" stroke="#252525" stroke-width="1.8"/>'
        '<rect x="42" y="63" width="36" height="6" rx="3" fill="#666" stroke="#252525" stroke-width="2.4"/>'
        '<circle cx="60" cy="70" r="5" fill="#fff" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="60" cy="71" r="1.5" fill="#252525"/>'
        '<ellipse cx="60" cy="43" rx="31" ry="25" fill="#fff" stroke="#252525" stroke-width="3.2"/>'
        '<line x1="52" y1="20" x2="54" y2="29" stroke="#252525" stroke-width="3" stroke-linecap="round"/>'
        '<line x1="60" y1="19" x2="60" y2="30" stroke="#252525" stroke-width="3.2" stroke-linecap="round"/>'
        '<line x1="68" y1="20" x2="66" y2="29" stroke="#252525" stroke-width="3" stroke-linecap="round"/>'
        '<ellipse cx="39" cy="50" rx="6" ry="3.5" fill="#bdbdbd" stroke="none"/>'
        '<ellipse cx="81" cy="50" rx="6" ry="3.5" fill="#bdbdbd" stroke="none"/>'
        '<ellipse cx="47" cy="42" rx="5.2" ry="6.2" fill="#252525" stroke="none"/>'
        '<circle cx="45.3" cy="39.8" r="2" fill="#fff" stroke="none"/>'
        '<circle cx="48.8" cy="44.2" r="1" fill="#fff" stroke="none"/>'
        '<ellipse cx="73" cy="42" rx="5.2" ry="6.2" fill="#252525" stroke="none"/>'
        '<circle cx="71.3" cy="39.8" r="2" fill="#fff" stroke="none"/>'
        '<circle cx="74.8" cy="44.2" r="1" fill="#fff" stroke="none"/>'
        '<polygon points="56.5,48 63.5,48 60,52.5" fill="#666" stroke="#252525" stroke-width="1.6"/>'
        '<path d="M53 53 Q56.5 57.5 60 53 Q63.5 57.5 67 53" fill="none" stroke="#252525" stroke-width="2.4"/>'
        '<path d="M31 47 L15 44 M31 53 L15 56 M89 47 L105 44 M89 53 L105 56" stroke="#252525" stroke-width="2.2"/>'
    ),
    "dog": (
        '<ellipse cx="31" cy="41" rx="10" ry="20" fill="#9e9e9e" stroke="#252525" stroke-width="3"/>'
        '<ellipse cx="89" cy="41" rx="10" ry="20" fill="#9e9e9e" stroke="#252525" stroke-width="3"/>'
        '<ellipse cx="60" cy="43" rx="26" ry="26" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<circle cx="49" cy="39" r="4.5" fill="#252525" stroke="none"/><circle cx="47.5" cy="37.5" r="1.6" fill="#fff" stroke="none"/>'
        '<circle cx="71" cy="39" r="4.5" fill="#252525" stroke="none"/><circle cx="69.5" cy="37.5" r="1.6" fill="#fff" stroke="none"/>'
        '<ellipse cx="60" cy="50" rx="6.5" ry="4.5" fill="#252525" stroke="none"/>'
        '<path d="M52 56 Q60 63 68 56" fill="none" stroke="#252525" stroke-width="2.6"/>'
    ),
    "bird": (
        '<path d="M31 45 L12 35 L27 58 Q43 75 69 60 Q81 54 82 40 Q102 36 103 31 L89 26 Q83 13 71 18 Q62 20 59 35 Q43 34 31 45Z" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M39 44 Q53 62 68 45" fill="none" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="77" cy="27" r="3.5" fill="#252525" stroke="none"/><circle cx="76" cy="26" r="1.2" fill="#fff" stroke="none"/>'
    ),
    "fish": (
        '<path d="M84 35 L106 19 L105 60 L84 45 Z" fill="#cfcfcf" stroke="#252525" stroke-width="3"/>'
        '<ellipse cx="56" cy="40" rx="30" ry="19" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M52 24 Q63 40 52 56" fill="none" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="38" cy="36" r="4" fill="#252525" stroke="none"/><circle cx="36.8" cy="34.8" r="1.4" fill="#fff" stroke="none"/>'
    ),
    "rabbit": (
        '<ellipse cx="48" cy="21" rx="6.5" ry="16" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<ellipse cx="48" cy="22" rx="3" ry="10" fill="#bdbdbd" stroke="none"/>'
        '<ellipse cx="72" cy="21" rx="6.5" ry="16" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<ellipse cx="72" cy="22" rx="3" ry="10" fill="#bdbdbd" stroke="none"/>'
        '<ellipse cx="60" cy="50" rx="25" ry="21" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<circle cx="50" cy="46" r="4.2" fill="#252525" stroke="none"/><circle cx="48.6" cy="44.6" r="1.5" fill="#fff" stroke="none"/>'
        '<circle cx="70" cy="46" r="4.2" fill="#252525" stroke="none"/><circle cx="68.6" cy="44.6" r="1.5" fill="#fff" stroke="none"/>'
        '<polygon points="57,53 63,53 60,57" fill="#666" stroke="none"/>'
        '<path d="M54 58 Q57 62 60 58 Q63 62 66 58" fill="none" stroke="#252525" stroke-width="2.4"/>'
    ),
    "frog": (
        '<ellipse cx="60" cy="48" rx="28" ry="20" fill="#cfcfcf" stroke="#252525" stroke-width="3"/>'
        '<circle cx="45" cy="27" r="9.5" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<circle cx="75" cy="27" r="9.5" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<circle cx="45" cy="27" r="4.2" fill="#252525" stroke="none"/><circle cx="43.8" cy="25.6" r="1.5" fill="#fff" stroke="none"/>'
        '<circle cx="75" cy="27" r="4.2" fill="#252525" stroke="none"/><circle cx="73.8" cy="25.6" r="1.5" fill="#fff" stroke="none"/>'
        '<path d="M44 50 Q60 62 76 50" fill="none" stroke="#252525" stroke-width="3" stroke-linecap="round"/>'
    ),
    "bee": (
        '<ellipse cx="48" cy="24" rx="11" ry="13" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<ellipse cx="68" cy="24" rx="11" ry="13" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<ellipse cx="58" cy="46" rx="26" ry="18" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M49 30 L49 62 M61 29 L61 63 M72 33 L72 59" stroke="#252525" stroke-width="5"/>'
        '<polygon points="84,43 95,46 84,49" fill="#252525" stroke="none"/>'
        '<circle cx="40" cy="42" r="3.5" fill="#252525" stroke="none"/>'
        '<path d="M36 32 Q31 21 26 23 M42 30 Q39 19 34 20" fill="none" stroke="#252525" stroke-width="2.4"/>'
    ),
}

EXTRA_SCHEMATICS = {
    # Animal clues
    "clue_cat_paw": (
        '<ellipse cx="38" cy="48" rx="13" ry="11" fill="#666" stroke="#252525" stroke-width="2.8"/>'
        '<circle cx="24" cy="33" r="5.5" fill="#666" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="34" cy="27" r="5.5" fill="#666" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="45" cy="27" r="5.5" fill="#666" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="53" cy="34" r="5.5" fill="#666" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="84" cy="44" r="18" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M70 37 Q84 48 98 37 M72 51 Q85 40 97 51 M78 27 Q88 44 79 61" fill="none" stroke="#252525" stroke-width="2.2"/>'
        '<path d="M98 56 Q109 64 114 58" fill="none" stroke="#252525" stroke-width="2.6" stroke-linecap="round"/>'
    ),
    "clue_rabbit_carrot": (
        '<polygon points="28,28 50,28 41,69 37,69" fill="#bdbdbd" stroke="#252525" stroke-width="3"/>'
        '<path d="M39 28 L31 12 M39 28 L39 10 M39 28 L47 12" stroke="#252525" stroke-width="3" stroke-linecap="round"/>'
        '<line x1="33" y1="39" x2="45" y2="39" stroke="#252525" stroke-width="2.2"/>'
        '<line x1="35" y1="50" x2="43" y2="50" stroke="#252525" stroke-width="2.2"/>'
        '<ellipse cx="78" cy="36" rx="5.5" ry="17" fill="#dcdcdc" stroke="#252525" stroke-width="2.6" stroke-dasharray="4 2"/>'
        '<ellipse cx="93" cy="36" rx="5.5" ry="17" fill="#dcdcdc" stroke="#252525" stroke-width="2.6" stroke-dasharray="4 2"/>'
        '<path d="M62 66 L70 48 L77 62 L85 45 L93 62 L101 49 L108 66 Z" fill="#9e9e9e" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_bird_nest": (
        '<line x1="12" y1="58" x2="108" y2="48" stroke="#252525" stroke-width="5" stroke-linecap="round"/>'
        '<line x1="72" y1="52" x2="96" y2="68" stroke="#252525" stroke-width="4" stroke-linecap="round"/>'
        '<ellipse cx="48" cy="36" rx="8" ry="10" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<ellipse cx="64" cy="35" rx="8" ry="10" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<path d="M28 38 Q56 68 84 38 Z" fill="#bdbdbd" stroke="#252525" stroke-width="3"/>'
        '<path d="M33 44 L79 44 M38 50 L74 50" stroke="#252525" stroke-width="2"/>'
    ),
    "clue_bee_flower": (
        '<line x1="34" y1="42" x2="34" y2="70" stroke="#252525" stroke-width="3.2"/>'
        '<circle cx="34" cy="26" r="7" fill="#fff" stroke="#252525" stroke-width="2.4"/>'
        '<circle cx="46" cy="35" r="7" fill="#fff" stroke="#252525" stroke-width="2.4"/>'
        '<circle cx="41" cy="48" r="7" fill="#fff" stroke="#252525" stroke-width="2.4"/>'
        '<circle cx="27" cy="48" r="7" fill="#fff" stroke="#252525" stroke-width="2.4"/>'
        '<circle cx="22" cy="35" r="7" fill="#fff" stroke="#252525" stroke-width="2.4"/>'
        '<circle cx="34" cy="37" r="6" fill="#666" stroke="#252525" stroke-width="2.4"/>'
        '<polygon points="78,16 90,23 90,36 78,43 66,36 66,23" fill="#dcdcdc" stroke="#252525" stroke-width="2.6"/>'
        '<polygon points="92,38 104,45 104,58 92,65 80,58 80,45" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<polygon points="66,38 78,45 78,58 66,65 54,58 54,45" fill="#bdbdbd" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_frog_lily": (
        '<path d="M60 40 L94 28 A36 22 0 1 1 88 54 Z" fill="#cfcfcf" stroke="#252525" stroke-width="3"/>'
        '<circle cx="44" cy="36" r="5" fill="#fff" stroke="#252525" stroke-width="2.2"/>'
        '<path d="M18 65 Q38 59 58 65 T98 65" fill="none" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_dog_bone": (
        '<polygon points="18,34 44,14 70,34" fill="#bdbdbd" stroke="#252525" stroke-width="3"/>'
        '<rect x="24" y="34" width="40" height="32" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M36 66 L36 48 A8 8 0 0 1 52 48 L52 66 Z" fill="#666" stroke="#252525" stroke-width="2.4"/>'
        '<rect x="78" y="45" width="22" height="9" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="76" cy="45" r="5.5" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="76" cy="54" r="5.5" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="102" cy="45" r="5.5" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="102" cy="54" r="5.5" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_fish_bubbles": (
        '<path d="M26 70 Q20 50 28 34 Q34 22 26 14" fill="none" stroke="#252525" stroke-width="3.6" stroke-linecap="round"/>'
        '<path d="M40 70 Q46 52 38 38 Q32 26 40 18" fill="none" stroke="#252525" stroke-width="3.2" stroke-linecap="round"/>'
        '<circle cx="66" cy="54" r="5.5" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="78" cy="38" r="8" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
        '<circle cx="68" cy="20" r="10.5" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M52 64 Q74 56 98 64" fill="none" stroke="#252525" stroke-width="2.6"/>'
    ),
    # Habit clues
    "clue_dirty_hands": (
        '<rect x="38" y="34" width="44" height="34" rx="12" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<rect x="40" y="14" width="8" height="24" rx="4" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<rect x="51" y="10" width="8" height="26" rx="4" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<rect x="62" y="12" width="8" height="24" rx="4" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<rect x="73" y="18" width="8" height="20" rx="4" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="52" cy="46" r="5" fill="#555"/><circle cx="67" cy="53" r="6" fill="#555"/><circle cx="56" cy="60" r="4" fill="#555"/>'
        '<circle cx="26" cy="30" r="3" fill="#555"/><circle cx="94" cy="36" r="3.5" fill="#555"/>'
    ),
    "clue_sweet_bedtime": (
        '<rect x="20" y="42" width="42" height="24" rx="5" fill="#dcdcdc" stroke="#252525" stroke-width="3"/>'
        '<path d="M20 46 Q30 54 41 46 Q52 54 62 46" fill="none" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="41" cy="35" r="6" fill="#666" stroke="#252525" stroke-width="2.4"/>'
        '<path d="M88 16 A18 18 0 1 0 104 44 A14 14 0 1 1 88 16 Z" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
    ),
    "clue_messy_toys": (
        '<rect x="20" y="42" width="20" height="20" transform="rotate(-18 30 52)" fill="#dcdcdc" stroke="#252525" stroke-width="2.8"/>'
        '<polygon points="58,34 74,60 42,60" transform="rotate(15 58 50)" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
        '<circle cx="90" cy="52" r="12" fill="#bdbdbd" stroke="#252525" stroke-width="2.8"/>'
        '<line x1="12" y1="68" x2="108" y2="68" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_sneeze_nose": (
        '<circle cx="42" cy="40" r="22" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M35 34 Q40 29 45 34" fill="none" stroke="#252525" stroke-width="2.6"/>'
        '<path d="M64 38 L74 43 L64 47" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
        '<line x1="78" y1="38" x2="98" y2="28" stroke="#252525" stroke-width="2.6" stroke-dasharray="4 3"/>'
        '<line x1="80" y1="44" x2="104" y2="44" stroke="#252525" stroke-width="2.6" stroke-dasharray="4 3"/>'
        '<line x1="78" y1="50" x2="98" y2="60" stroke="#252525" stroke-width="2.6" stroke-dasharray="4 3"/>'
    ),
    "clue_hot_sun": (
        '<circle cx="60" cy="40" r="19" fill="#fff" stroke="#252525" stroke-width="3.4"/>'
        '<path d="M60 10 L60 17 M60 63 L60 70 M26 40 L34 40 M86 40 L94 40 M36 18 L42 24 M78 56 L84 62 M84 18 L78 24 M42 56 L36 62" stroke="#252525" stroke-width="3.4" stroke-linecap="round"/>'
    ),
    "clue_morning_sun": (
        '<line x1="14" y1="58" x2="106" y2="58" stroke="#252525" stroke-width="3"/>'
        '<path d="M26 58 A22 22 0 0 1 70 58 Z" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<circle cx="88" cy="40" r="14" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
        '<path d="M88 32 L88 40 L94 43" fill="none" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_sweaty_cup": (
        '<polygon points="44,24 80,24 74,66 50,66" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<line x1="48" y1="56" x2="76" y2="56" stroke="#999" stroke-width="2" stroke-dasharray="4 3"/>'
        '<path d="M26 22 Q20 34 26 40 Q32 34 26 22 Z" fill="#666" stroke="#252525" stroke-width="2.2"/>'
        '<path d="M96 30 Q90 42 96 48 Q102 42 96 30 Z" fill="#666" stroke="#252525" stroke-width="2.2"/>'
    ),
    "clue_sleepy_moon": (
        '<path d="M64 14 A24 24 0 1 0 86 52 A19 19 0 1 1 64 14 Z" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<polygon points="30,22 33,29 40,30 35,35 36,42 30,38 24,42 25,35 20,30 27,29" fill="#fff" stroke="#252525" stroke-width="2.2"/>'
        '<text x="94" y="28" fill="#252525" font-size="16" font-weight="bold">Z</text>'
    ),
    # Shape clues
    "clue_shape_wheel": (
        '<circle cx="60" cy="40" r="27" fill="#fff" stroke="#252525" stroke-width="4"/>'
        '<circle cx="60" cy="40" r="8" fill="#bdbdbd" stroke="#252525" stroke-width="2.6"/>'
        '<path d="M60 13 L60 32 M60 48 L60 67 M33 40 L52 40 M68 40 L87 40" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_shape_window": (
        '<rect x="31" y="11" width="58" height="58" fill="#fff" stroke="#252525" stroke-width="4"/>'
        '<path d="M60 11 L60 69 M31 40 L89 40" stroke="#252525" stroke-width="3"/>'
    ),
    "clue_shape_tent": (
        '<polygon points="60,10 98,66 22,66" fill="#fff" stroke="#252525" stroke-width="3.6"/>'
        '<polygon points="60,36 73,66 47,66" fill="#9e9e9e" stroke="#252525" stroke-width="2.6"/>'
        '<line x1="60" y1="10" x2="68" y2="4" stroke="#252525" stroke-width="2.6"/>'
    ),
    "clue_shape_night_star": (
        '<line x1="24" y1="66" x2="64" y2="36" stroke="#252525" stroke-width="4" stroke-linecap="round"/>'
        '<polygon points="72,12 78,25 92,27 82,37 84,51 72,44 60,51 62,37 52,27 66,25" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<circle cx="38" cy="24" r="2.5" fill="#252525"/><circle cx="96" cy="54" r="2.5" fill="#252525"/>'
    ),
    "clue_shape_gift_heart": (
        '<rect x="24" y="18" width="72" height="46" rx="6" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M24 22 L60 44 L96 22" fill="none" stroke="#252525" stroke-width="2.6"/>'
        '<path d="M60 53 C46 42 47 30 55 30 C58 30 60 33 60 35 C60 33 62 30 65 30 C73 30 74 42 60 53 Z" fill="#9e9e9e" stroke="#252525" stroke-width="2.4"/>'
    ),
    # Size comparison clues
    "clue_size_big": (
        '<rect x="16" y="34" width="20" height="20" fill="none" stroke="#777" stroke-width="2.4" stroke-dasharray="4 3"/>'
        '<path d="M41 44 L56 44 M50 38 L57 44 L50 50" fill="none" stroke="#252525" stroke-width="3" stroke-linecap="round"/>'
        '<rect x="64" y="14" width="42" height="52" rx="6" fill="#dcdcdc" stroke="#252525" stroke-width="4"/>'
    ),
    "clue_size_small": (
        '<rect x="14" y="14" width="42" height="52" rx="6" fill="none" stroke="#777" stroke-width="2.4" stroke-dasharray="4 3"/>'
        '<path d="M62 44 L77 44 M71 38 L78 44 L71 50" fill="none" stroke="#252525" stroke-width="3" stroke-linecap="round"/>'
        '<rect x="85" y="35" width="18" height="18" rx="3" fill="#dcdcdc" stroke="#252525" stroke-width="4"/>'
    ),
    # Habit options (positive + contrast distractors)
    "habit_wash_soap": (
        '<path d="M24 22 L54 22 Q62 22 62 30 L62 36" fill="none" stroke="#252525" stroke-width="5" stroke-linecap="round"/>'
        '<path d="M56 42 L54 58 M62 42 L62 60 M68 42 L70 58" stroke="#252525" stroke-width="2.6" stroke-dasharray="4 3"/>'
        '<rect x="74" y="44" width="28" height="18" rx="7" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<circle cx="80" cy="35" r="5" fill="#fff" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="92" cy="32" r="6.5" fill="#fff" stroke="#252525" stroke-width="2.2"/>'
    ),
    "habit_toothbrush": (
        '<rect x="18" y="46" width="84" height="9" rx="4" fill="#bdbdbd" stroke="#252525" stroke-width="3"/>'
        '<rect x="22" y="32" width="26" height="14" rx="2" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
        '<path d="M30 32 L30 46 M39 32 L39 46" stroke="#252525" stroke-width="2"/>'
        '<circle cx="35" cy="23" r="6" fill="#fff" stroke="#252525" stroke-width="2.2"/>'
        '<polygon points="84,18 87,25 94,26 89,31 90,38 84,34 78,38 79,31 74,26 81,25" fill="#fff" stroke="#252525" stroke-width="2.2"/>'
    ),
    "habit_toy_box": (
        '<rect x="26" y="34" width="68" height="36" rx="6" fill="#fff" stroke="#252525" stroke-width="3.2"/>'
        '<rect x="34" y="20" width="18" height="14" fill="#dcdcdc" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="68" cy="26" r="10" fill="#bdbdbd" stroke="#252525" stroke-width="2.6"/>'
        '<path d="M48 50 Q60 60 72 50" fill="none" stroke="#252525" stroke-width="3" stroke-linecap="round"/>'
    ),
    "habit_tissue": (
        '<rect x="28" y="40" width="64" height="28" rx="6" fill="#dcdcdc" stroke="#252525" stroke-width="3"/>'
        '<ellipse cx="60" cy="40" rx="18" ry="4" fill="#252525"/>'
        '<path d="M46 40 Q42 14 60 18 Q76 12 74 40 Z" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
    ),
    "habit_sun_hat": (
        '<ellipse cx="60" cy="52" rx="44" ry="11" fill="#fff" stroke="#252525" stroke-width="3.2"/>'
        '<path d="M34 50 A26 26 0 0 1 86 50 Z" fill="#dcdcdc" stroke="#252525" stroke-width="3.2"/>'
        '<path d="M35 45 L85 45" stroke="#252525" stroke-width="4"/>'
    ),
    "habit_warm_water": (
        '<rect x="36" y="30" width="40" height="38" rx="6" fill="#fff" stroke="#252525" stroke-width="3.2"/>'
        '<path d="M76 38 A10 10 0 0 1 76 58" fill="none" stroke="#252525" stroke-width="3.2"/>'
        '<path d="M48 24 Q44 16 49 10 M62 24 Q58 16 63 10" fill="none" stroke="#252525" stroke-width="2.6" stroke-linecap="round"/>'
    ),
    "habit_sleep_bed": (
        '<rect x="18" y="38" width="84" height="28" rx="6" fill="#dcdcdc" stroke="#252525" stroke-width="3"/>'
        '<rect x="22" y="28" width="24" height="12" rx="5" fill="#fff" stroke="#252525" stroke-width="2.6"/>'
        '<polygon points="74,46 77,51 82,52 78,55 79,60 74,57 69,60 70,55 66,52 71,51" fill="#fff" stroke="#252525" stroke-width="2"/>'
    ),
    "habit_share_hands": (
        '<circle cx="60" cy="30" r="14" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M26 58 Q42 66 54 48 M94 58 Q78 66 66 48" fill="none" stroke="#252525" stroke-width="4" stroke-linecap="round"/>'
        '<path d="M60 36 C52 29 53 22 57 22 C59 22 60 24 60 25 C60 24 61 22 63 22 C67 22 68 29 60 36 Z" fill="#9e9e9e" stroke="#252525" stroke-width="2"/>'
    ),
    "habit_mud_apple": (
        '<circle cx="60" cy="44" r="20" fill="#dcdcdc" stroke="#252525" stroke-width="3"/>'
        '<path d="M60 24 L64 14" stroke="#252525" stroke-width="3"/>'
        '<circle cx="50" cy="40" r="4.5" fill="#444"/><circle cx="68" cy="48" r="5" fill="#444"/><circle cx="56" cy="54" r="3.5" fill="#444"/>'
    ),
    "habit_candy_jar": (
        '<rect x="36" y="24" width="48" height="44" rx="8" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<rect x="42" y="16" width="36" height="8" rx="3" fill="#9e9e9e" stroke="#252525" stroke-width="2.6"/>'
        '<circle cx="50" cy="52" r="7" fill="#bdbdbd" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="68" cy="52" r="7" fill="#666" stroke="#252525" stroke-width="2.2"/>'
        '<circle cx="59" cy="39" r="7" fill="#dcdcdc" stroke="#252525" stroke-width="2.2"/>'
    ),
    "habit_kick_ball": (
        '<circle cx="78" cy="30" r="13" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M22 60 L54 44 M30 42 L58 34" stroke="#252525" stroke-width="3.2" stroke-dasharray="5 3"/>'
        '<rect x="24" y="54" width="16" height="14" transform="rotate(-24 32 61)" fill="#bdbdbd" stroke="#252525" stroke-width="2.6"/>'
    ),
    "habit_ice_cone": (
        '<polygon points="44,40 76,40 60,70" fill="#dcdcdc" stroke="#252525" stroke-width="3"/>'
        '<circle cx="52" cy="31" r="11" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
        '<circle cx="68" cy="31" r="11" fill="#fff" stroke="#252525" stroke-width="2.8"/>'
        '<circle cx="60" cy="20" r="11" fill="#bdbdbd" stroke="#252525" stroke-width="2.8"/>'
    ),
    "habit_loud_drum": (
        '<ellipse cx="60" cy="36" rx="26" ry="9" fill="#fff" stroke="#252525" stroke-width="3"/>'
        '<path d="M34 36 L34 60 A26 9 0 0 0 86 60 L86 36" fill="#dcdcdc" stroke="#252525" stroke-width="3"/>'
        '<path d="M34 44 L48 62 L62 44 L76 62 L86 46" fill="none" stroke="#252525" stroke-width="2.4"/>'
        '<line x1="26" y1="16" x2="52" y2="32" stroke="#252525" stroke-width="3.4"/>'
        '<line x1="94" y1="16" x2="68" y2="32" stroke="#252525" stroke-width="3.4"/>'
    ),
}


def _schematic(art: str) -> str:
    """Bold eye-friendly SVG diagrams for adult review; unified with clue & habit art."""
    first = (
        '<svg viewBox="0 0 120 80" width="168" height="112" role="img" aria-label="'
        + escape(art, quote=True)
        + '" xmlns="http://www.w3.org/2000/svg">'
    )
    last = "</svg>"
    stroke = 'stroke="#252525" stroke-width="4" fill="#ededed"'
    scale = 1
    if art in SIZED_ART:
        art, size = art.rsplit("_", 1)
        scale = {"small": 0.6, "medium": 0.8, "large": 1}[size]
    if art == "circle":
        shape = f'<circle cx="60" cy="40" r="31" {stroke}/>'
    elif art == "square":
        shape = f'<rect x="29" y="9" width="62" height="62" rx="6" {stroke}/>'
    elif art == "triangle":
        shape = f'<polygon points="60,6 99,70 21,70" {stroke}/>'
    elif art == "star":
        shape = f'<polygon points="60,5 74,29 103,33 81,52 88,76 60,62 32,76 39,52 17,33 46,29" {stroke}/>'
    elif art == "heart":
        shape = f'<path d="M60 70 C16 44 18 14 40 14 C52 14 58 22 60 26 C70 7 98 11 101 31 C103 50 84 60 60 70Z" {stroke}/>'
    elif art.startswith("dots") and art[4:].isdigit():
        count = int(art[4:])
        if not 1 <= count <= 5:
            raise ContentError("review: unsupported dot count")
        positions = [(20 + 20 * i, 40) for i in range(count)]
        shape = "".join(f'<circle cx="{x}" cy="{y}" r="8.5" fill="#252525"/>' for x, y in positions)
    elif art.startswith("blocks") and art[6:].isdigit():
        count = int(art[6:])
        if not 1 <= count <= 5:
            raise ContentError("review: unsupported block count")
        shape = "".join(
            f'<rect x="{10 + i * 21}" y="25" width="19" height="28" rx="3" {stroke}/>'
            for i in range(count)
        )
    elif art == "ball_big":
        shape = f'<circle cx="60" cy="40" r="34" {stroke}/>'
    elif art == "ball_small":
        shape = f'<circle cx="60" cy="40" r="18" {stroke}/>'
    elif art == "listen":
        shape = '<text x="60" y="48" fill="#252525" font-size="28" font-weight="bold" text-anchor="middle">♫</text>'
    elif art in ANIMAL_DRAWINGS:
        shape = f"<g>{ANIMAL_DRAWINGS[art]}</g>"
    elif art in EXTRA_SCHEMATICS:
        shape = f"<g>{EXTRA_SCHEMATICS[art]}</g>"
    else:
        raise ContentError("review: unsupported GameArt for math lesson")
    if scale != 1:
        shape = f'<g transform="translate(60 40) scale({scale}) translate(-60 -40)">{shape}</g>'
    return first + shape + last


# ------------------------------------------------------ Pillow ePaper renderers


def draw_course_tuantuan(draw, cx: int, cy: int, radius: float = 52.0, mood: str = "curious") -> None:
    """Draw half-body firmware tabby TuanTuan on a Pillow ImageDraw (`L` mode)."""
    s = float(radius)
    lw = max(4, round(s * 0.08))
    # Soft cushion shadow
    draw.ellipse((cx - s * 1.05, cy + s * 1.62, cx + s * 1.05, cy + s * 1.92), fill=170)
    # Curved striped tail on left
    draw.arc((cx - s * 1.32, cy + s * 0.85, cx - s * 0.46, cy + s * 1.68), 110, 290, fill=0, width=max(5, lw * 2))
    # Trapezoid body + light grey belly
    draw.polygon([
        (cx - s * 0.66, cy + s * 0.72),
        (cx + s * 0.66, cy + s * 0.72),
        (cx + s * 0.86, cy + s * 1.72),
        (cx - s * 0.86, cy + s * 1.72),
    ], fill=255, outline=0, width=lw)
    draw.ellipse((cx - s * 0.46, cy + s * 0.96, cx + s * 0.46, cy + s * 1.66), fill=170)
    # Collar & bell
    draw.rounded_rectangle((cx - s * 0.62, cy + s * 0.74, cx + s * 0.62, cy + s * 0.92),
                           radius=4, fill=85, outline=0, width=max(2, lw - 1))
    br = max(5.0, s * 0.17)
    draw.ellipse((cx - br, cy + s * 0.96 - br, cx + br, cy + s * 0.96 + br),
                 fill=255, outline=0, width=max(2, lw - 1))
    draw.ellipse((cx - 2, cy + s * 0.97, cx + 2, cy + s * 1.03), fill=0)
    # Double-layered pointed ears
    for sx in (-1, 1):
        draw.polygon([
            (cx + sx * s * 0.96, cy - s * 0.08),
            (cx + sx * s * 0.84, cy - s * 1.28),
            (cx + sx * s * 0.20, cy - s * 0.78),
        ], fill=255, outline=0, width=lw)
        draw.polygon([
            (cx + sx * s * 0.80, cy - s * 0.24),
            (cx + sx * s * 0.75, cy - s * 1.00),
            (cx + sx * s * 0.36, cy - s * 0.70),
        ], fill=170, outline=0, width=max(1, lw - 1))
    # Head + 3 forehead tabby stripes
    rx, ry = s * 1.06, s * 0.90
    draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255, outline=0, width=lw)
    sw = max(3, round(s * 0.085))
    draw.line((cx - s * 0.22, cy - ry * 0.92, cx - s * 0.15, cy - ry * 0.60), fill=0, width=sw)
    draw.line((cx, cy - ry * 0.96, cx, cy - ry * 0.54), fill=0, width=sw)
    draw.line((cx + s * 0.22, cy - ry * 0.92, cx + s * 0.15, cy - ry * 0.60), fill=0, width=sw)
    # Cheek blush + whiskers
    for sx in (-1, 1):
        chx, chy = cx + sx * s * 0.65, cy + s * 0.28
        draw.ellipse((chx - s * 0.19, chy - s * 0.10, chx + s * 0.19, chy + s * 0.10), fill=170)
        draw.line((cx + sx * s * 0.78, cy + s * 0.18, cx + sx * s * 1.22, cy + s * 0.10), fill=0, width=2)
        draw.line((cx + sx * s * 0.78, cy + s * 0.32, cx + sx * s * 1.22, cy + s * 0.38), fill=0, width=2)
    # Soulful double-highlight eyes
    for sx in (-1, 1):
        ex, ey = cx + sx * s * 0.39, cy - s * 0.03
        erx, ery = s * 0.18, s * 0.22
        draw.ellipse((ex - erx, ey - ery, ex + erx, ey + ery), fill=0)
        hl1, hl2 = max(2.2, s * 0.07), max(1.2, s * 0.035)
        draw.ellipse((ex - erx * 0.35 - hl1, ey - ery * 0.35 - hl1,
                      ex - erx * 0.35 + hl1, ey - ery * 0.35 + hl1), fill=255)
        draw.ellipse((ex + erx * 0.35 - hl2, ey + ery * 0.35 - hl2,
                      ex + erx * 0.35 + hl2, ey + ery * 0.35 + hl2), fill=255)
    # Nose & W cat mouth
    draw.polygon([(cx - s * 0.10, cy + s * 0.17), (cx + s * 0.10, cy + s * 0.17),
                  (cx, cy + s * 0.28)], fill=85, outline=0, width=2)
    draw.arc((cx - s * 0.22, cy + s * 0.22, cx, cy + s * 0.42), 15, 170, fill=0, width=max(2, lw - 1))
    draw.arc((cx, cy + s * 0.22, cx + s * 0.22, cy + s * 0.42), 10, 165, fill=0, width=max(2, lw - 1))
    # Pointing right paw + resting left paw
    pr = max(5.0, s * 0.18)
    draw.line((cx + s * 0.56, cy + s * 1.02, cx + s * 1.04, cy + s * 0.72), fill=0, width=round(pr * 2))
    draw.line((cx + s * 0.56, cy + s * 1.02, cx + s * 1.04, cy + s * 0.72), fill=255, width=round(pr * 1.1))
    draw.ellipse((cx + s * 1.04 - pr, cy + s * 0.72 - pr, cx + s * 1.04 + pr, cy + s * 0.72 + pr),
                 fill=255, outline=0, width=2)
    draw.ellipse((cx - s * 0.48 - pr, cy + s * 1.24 - pr, cx - s * 0.48 + pr, cy + s * 1.24 + pr),
                 fill=255, outline=0, width=2)


def draw_course_art(draw, art_name: str, cx: int, cy: int, radius: float) -> None:
    """Draw any classic or V10 clue/habit course symbol onto a Pillow ImageDraw (`L` 4-grey)."""
    scale = 1.0
    base = art_name
    if art_name in SIZED_ART:
        base, size_tag = art_name.rsplit("_", 1)
        scale = {"small": 0.54, "medium": 0.78, "large": 1.0}[size_tag]
    r = float(radius) * scale
    ink = 0
    dark = 85
    mid = 170
    white = 255
    lw = max(4, min(7, round(r * 0.076)))
    lw_sub = max(3, lw - 1)
    lw_heavy = min(8, lw + 1)

    def _star(sx, sy, sr, fill_c=white, width_c=None):
        wc = lw_sub if width_c is None else width_c
        pts = []
        for k in range(10):
            rr = sr if k % 2 == 0 else sr * 0.45
            ang = -math.pi / 2 + k * math.pi / 5
            pts.append((sx + math.cos(ang) * rr, sy + math.sin(ang) * rr))
        draw.polygon(pts, fill=fill_c, outline=ink, width=wc)

    def _heart(hx, hy, hr, fill_c=mid, width_c=None):
        wc = lw_sub if width_c is None else width_c
        pts = []
        for deg in range(0, 360, 8):
            t = math.radians(deg)
            px = 16 * (math.sin(t) ** 3)
            py = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((hx + px * (hr / 17.5), hy + py * (hr / 17.5)))
        draw.polygon(pts, fill=fill_c, outline=ink, width=wc)

    def _crescent(mx, my, mr, width_c=None):
        wc = lw_sub if width_c is None else width_c
        d_off, r2, tilt = 0.55, 0.85, -0.22
        ix = (1.0 + d_off * d_off - r2 * r2) / (2.0 * d_off)
        iy = math.sqrt(max(0.0, 1.0 - ix * ix))
        t1_a, t1_b = math.atan2(iy, ix), math.tau - math.atan2(iy, ix)
        t2_a, t2_b = math.tau + math.atan2(-iy, ix - d_off), math.atan2(iy, ix - d_off)
        ct, st = math.cos(tilt), math.sin(tilt)
        pts = []
        for k in range(21):
            a = t1_a + (t1_b - t1_a) * k / 20.0
            px, py = math.cos(a), math.sin(a)
            pts.append((mx + (px * ct - py * st) * mr, my + (px * st + py * ct) * mr))
        for k in range(1, 20):
            a = t2_a + (t2_b - t2_a) * k / 20.0
            px, py = d_off + r2 * math.cos(a), r2 * math.sin(a)
            pts.append((mx + (px * ct - py * st) * mr, my + (px * st + py * ct) * mr))
        draw.polygon(pts, fill=white, outline=ink, width=wc)

    if base == "circle":
        cr = r * 0.88
        draw.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=mid, outline=ink, width=lw)
    elif base == "square":
        s = r * 0.82
        draw.rounded_rectangle((cx - s, cy - s, cx + s, cy + s), radius=max(6, round(r * 0.12)), fill=mid, outline=ink, width=lw)
    elif base == "triangle":
        pts = [(cx, cy - r * 0.88), (cx + r * 0.92, cy + r * 0.80), (cx - r * 0.92, cy + r * 0.80)]
        draw.polygon(pts, fill=mid, outline=ink, width=lw)
    elif base == "star":
        _star(cx, cy, r * 0.92, fill_c=mid, width_c=lw)
    elif base == "heart":
        _heart(cx, cy + r * 0.04, r * 0.92, fill_c=mid, width_c=lw)
    elif base.startswith("dots") and base[4:].isdigit():
        n = int(base[4:])
        layouts = {
            1: [(0.0, 0.0)],
            2: [(-0.48, 0.0), (0.48, 0.0)],
            3: [(-0.54, 0.34), (0.0, -0.38), (0.54, 0.34)],
            4: [(-0.46, -0.44), (0.46, -0.44), (-0.46, 0.44), (0.46, 0.44)],
            5: [(-0.54, -0.50), (0.54, -0.50), (0.0, 0.0), (-0.54, 0.50), (0.54, 0.50)],
        }
        dr = max(10.0, r * 0.27)
        hl = max(2.5, dr * 0.26)
        for dx, dy in layouts[n]:
            px, py = cx + dx * r, cy + dy * r
            draw.ellipse((px - dr, py - dr, px + dr, py + dr), fill=ink, outline=ink)
            draw.ellipse((px - dr * 0.38 - hl, py - dr * 0.38 - hl, px - dr * 0.38 + hl, py - dr * 0.38 + hl), fill=white)
    elif base.startswith("blocks") and base[6:].isdigit():
        n = int(base[6:])
        bw = r * 1.12
        gap = max(3.0, r * 0.05)
        bh = max(14.0, min(r * 0.44, (r * 1.72 - (n - 1) * gap) / max(n, 2)))
        total_h = n * bh + (n - 1) * gap
        top_y = cy - total_h / 2
        stud_r = max(3.5, bh * 0.18)
        for idx in range(n):
            y0 = top_y + idx * (bh + gap)
            draw.rounded_rectangle(
                (cx - bw / 2, y0, cx + bw / 2, y0 + bh),
                radius=max(5, round(bh * 0.22)),
                fill=mid if idx % 2 == 0 else white,
                outline=ink,
                width=lw_sub,
            )
            draw.ellipse((cx - stud_r, y0 + bh / 2 - stud_r, cx + stud_r, y0 + bh / 2 + stud_r), fill=ink)
    elif base in ("ball_big", "ball_small"):
        br = r * (0.90 if base == "ball_big" else 0.50)
        draw.ellipse((cx - br, cy - br, cx + br, cy + br), fill=white, outline=ink, width=lw)
        draw.pieslice((cx - br, cy - br, cx + br, cy + br), 200, 340, fill=mid, outline=ink, width=lw_sub)
        draw.arc((cx - br, cy - br * 0.35, cx + br, cy + br * 0.35), 0, 180, fill=ink, width=lw_sub)
    elif base == "cat":
        hr = r * 0.74
        cy_c = cy + r * 0.05
        for sx in (-1, 1):
            draw.polygon([
                (cx + sx * hr * 0.94, cy_c - hr * 0.10),
                (cx + sx * hr * 0.84, cy_c - hr * 1.18),
                (cx + sx * hr * 0.18, cy_c - hr * 0.72),
            ], fill=white, outline=ink, width=lw_sub)
            draw.polygon([
                (cx + sx * hr * 0.78, cy_c - hr * 0.24),
                (cx + sx * hr * 0.73, cy_c - hr * 0.92),
                (cx + sx * hr * 0.34, cy_c - hr * 0.64),
            ], fill=mid, outline=ink, width=max(2, lw_sub - 1))
        draw.rounded_rectangle((cx - hr * 0.62, cy_c + hr * 0.72, cx + hr * 0.62, cy_c + hr * 0.94),
                               radius=4, fill=dark, outline=ink, width=lw_sub)
        draw.ellipse((cx - hr * 0.19, cy_c + hr * 0.80, cx + hr * 0.19, cy_c + hr * 1.14),
                     fill=white, outline=ink, width=max(2, lw_sub - 1))
        draw.ellipse((cx - hr * 1.04, cy_c - hr * 0.80, cx + hr * 1.04, cy_c + hr * 0.84),
                     fill=white, outline=ink, width=lw)
        for dx, top_f in ((-0.22, -0.76), (0.0, -0.80), (0.22, -0.76)):
            draw.line((cx + hr * dx, cy_c + hr * top_f, cx + hr * dx * 0.72, cy_c - hr * 0.44), fill=ink, width=lw_sub)
        for sx in (-1, 1):
            ex, ey = cx + sx * hr * 0.38, cy_c - hr * 0.04
            er = max(5.5, hr * 0.21)
            draw.ellipse((ex - er * 0.88, ey - er, ex + er * 0.88, ey + er), fill=ink)
            draw.ellipse((ex - er * 0.55, ey - er * 0.65, ex - er * 0.05, ey - er * 0.15), fill=white)
            draw.ellipse((ex + er * 0.15, ey + er * 0.15, ex + er * 0.45, ey + er * 0.45), fill=white)
            draw.ellipse((cx + sx * hr * 0.64 - hr * 0.19, cy_c + hr * 0.20,
                          cx + sx * hr * 0.64 + hr * 0.19, cy_c + hr * 0.38), fill=mid)
            draw.line((cx + sx * hr * 0.76, cy_c + hr * 0.16, cx + sx * hr * 1.20, cy_c + hr * 0.08), fill=ink, width=max(3, lw_sub - 1))
            draw.line((cx + sx * hr * 0.76, cy_c + hr * 0.32, cx + sx * hr * 1.20, cy_c + hr * 0.40), fill=ink, width=max(3, lw_sub - 1))
        draw.polygon([(cx - hr * 0.12, cy_c + hr * 0.15), (cx + hr * 0.12, cy_c + hr * 0.15),
                      (cx, cy_c + hr * 0.28)], fill=dark, outline=ink, width=max(2, lw_sub - 1))
        draw.arc((cx - hr * 0.25, cy_c + hr * 0.20, cx, cy_c + hr * 0.44), 15, 170, fill=ink, width=lw_sub)
        draw.arc((cx, cy_c + hr * 0.20, cx + hr * 0.25, cy_c + hr * 0.44), 10, 165, fill=ink, width=lw_sub)
    elif base == "dog":
        hr = r * 0.80
        for sx in (-1, 1):
            draw.ellipse((cx + sx * hr * 0.86 - hr * 0.30, cy - hr * 0.46,
                          cx + sx * hr * 0.86 + hr * 0.30, cy + hr * 0.68), fill=dark, outline=ink, width=lw_sub)
        draw.ellipse((cx - hr * 0.86, cy - hr * 0.74, cx + hr * 0.86, cy + hr * 0.86), fill=white, outline=ink, width=lw)
        er = max(6.0, hr * 0.18)
        for sx in (-1, 1):
            ex, ey = cx + sx * hr * 0.34, cy - hr * 0.12
            draw.ellipse((ex - er * 0.9, ey - er, ex + er * 0.9, ey + er), fill=ink)
            draw.ellipse((ex - er * 0.5, ey - er * 0.6, ex - er * 0.05, ey - er * 0.15), fill=white)
        draw.ellipse((cx - hr * 0.20, cy + hr * 0.08, cx + hr * 0.20, cy + hr * 0.32), fill=ink)
        draw.arc((cx - hr * 0.34, cy + hr * 0.20, cx + hr * 0.34, cy + hr * 0.58), 15, 165, fill=ink, width=lw_sub)
    elif base == "bird":
        br = r * 0.78
        draw.polygon([(cx - br * 1.18, cy - br * 0.08), (cx - br * 0.58, cy + br * 0.12),
                      (cx - br * 1.04, cy + br * 0.56)], fill=mid, outline=ink, width=lw_sub)
        draw.ellipse((cx - br * 0.78, cy - br * 0.42, cx + br * 0.68, cy + br * 0.72), fill=white, outline=ink, width=lw)
        draw.arc((cx - br * 0.46, cy - br * 0.06, cx + br * 0.28, cy + br * 0.50), 15, 168, fill=ink, width=lw_sub)
        draw.ellipse((cx + br * 0.12, cy - br * 0.86, cx + br * 0.92, cy - br * 0.08), fill=white, outline=ink, width=lw)
        draw.polygon([(cx + br * 0.86, cy - br * 0.56), (cx + br * 1.24, cy - br * 0.40),
                      (cx + br * 0.86, cy - br * 0.24)], fill=dark, outline=ink, width=lw_sub)
        er = max(4.5, br * 0.13)
        ex, ey = cx + br * 0.54, cy - br * 0.52
        draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=ink)
        draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.10, ey), fill=white)
    elif base == "fish":
        fr = r * 0.82
        draw.polygon([(cx - fr * 0.72, cy), (cx - fr * 1.22, cy - fr * 0.56),
                      (cx - fr * 1.22, cy + fr * 0.56)], fill=mid, outline=ink, width=lw_sub)
        draw.ellipse((cx - fr * 0.80, cy - fr * 0.58, cx + fr * 0.98, cy + fr * 0.58), fill=white, outline=ink, width=lw)
        er = max(5.5, fr * 0.15)
        ex, ey = cx + fr * 0.44, cy - fr * 0.12
        draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=ink)
        draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.10, ey), fill=white)
        draw.arc((cx - fr * 0.20, cy - fr * 0.38, cx + fr * 0.22, cy + fr * 0.38), 110, 250, fill=ink, width=lw_sub)
    elif base == "rabbit":
        rr = r * 0.70
        cy_r = cy + r * 0.18
        for sx in (-1, 1):
            draw.ellipse((cx + sx * rr * 0.40 - rr * 0.24, cy_r - rr * 1.50,
                          cx + sx * rr * 0.40 + rr * 0.24, cy_r - rr * 0.18), fill=white, outline=ink, width=lw_sub)
            draw.ellipse((cx + sx * rr * 0.40 - rr * 0.11, cy_r - rr * 1.28,
                          cx + sx * rr * 0.40 + rr * 0.11, cy_r - rr * 0.38), fill=mid)
        draw.ellipse((cx - rr * 0.94, cy_r - rr * 0.44, cx + rr * 0.94, cy_r + rr * 0.94), fill=white, outline=ink, width=lw)
        er = max(5.0, rr * 0.17)
        for sx in (-1, 1):
            ex, ey = cx + sx * rr * 0.36, cy_r + rr * 0.12
            draw.ellipse((ex - er * 0.88, ey - er, ex + er * 0.88, ey + er), fill=ink)
            draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.12, ey - er * 0.05), fill=white)
        draw.polygon([(cx - rr * 0.13, cy_r + rr * 0.32), (cx + rr * 0.13, cy_r + rr * 0.32), (cx, cy_r + rr * 0.46)], fill=dark)
        draw.arc((cx - rr * 0.24, cy_r + rr * 0.38, cx, cy_r + rr * 0.62), 15, 170, fill=ink, width=lw_sub)
        draw.arc((cx, cy_r + rr * 0.38, cx + rr * 0.24, cy_r + rr * 0.62), 10, 165, fill=ink, width=lw_sub)
    elif base == "frog":
        fr = r * 0.80
        cy_f = cy + r * 0.06
        draw.ellipse((cx - fr * 0.98, cy_f - fr * 0.30, cx + fr * 0.98, cy_f + fr * 0.88), fill=mid, outline=ink, width=lw)
        er = max(5.0, fr * 0.16)
        for sx in (-1, 1):
            ex, ey = cx + sx * fr * 0.48, cy_f - fr * 0.46
            draw.ellipse((ex - fr * 0.34, ey - fr * 0.34, ex + fr * 0.34, ey + fr * 0.34), fill=white, outline=ink, width=lw_sub)
            draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=ink)
            draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.15, ey), fill=white)
        draw.arc((cx - fr * 0.58, cy_f - fr * 0.02, cx + fr * 0.58, cy_f + fr * 0.58), 15, 165, fill=ink, width=lw)
    elif base == "bee":
        br = r * 0.78
        cy_b = cy + r * 0.06
        for dx in (-0.22, 0.22):
            draw.ellipse((cx + br * dx - br * 0.36, cy_b - br * 0.98,
                          cx + br * dx + br * 0.36, cy_b - br * 0.14), fill=white, outline=ink, width=lw_sub)
        draw.ellipse((cx - br * 0.94, cy_b - br * 0.42, cx + br * 0.90, cy_b + br * 0.68), fill=white, outline=ink, width=lw)
        for sx_line in (-0.28, 0.12, 0.48):
            lx = cx + br * sx_line
            draw.line((lx, cy_b - br * 0.36, lx, cy_b + br * 0.62), fill=ink, width=lw_heavy)
        draw.polygon([(cx + br * 0.88, cy_b + br * 0.02), (cx + br * 1.22, cy_b + br * 0.14),
                      (cx + br * 0.88, cy_b + br * 0.26)], fill=ink)
        er = max(4.5, br * 0.13)
        draw.ellipse((cx - br * 0.58 - er, cy_b + br * 0.04 - er, cx - br * 0.58 + er, cy_b + br * 0.04 + er), fill=ink)
    elif base == "listen":
        sr = r * 0.74
        draw.polygon([
            (cx - sr * 0.95, cy - sr * 0.34), (cx - sr * 0.44, cy - sr * 0.34),
            (cx + sr * 0.14, cy - sr * 0.86), (cx + sr * 0.14, cy + sr * 0.86),
            (cx - sr * 0.44, cy + sr * 0.34), (cx - sr * 0.95, cy + sr * 0.34),
        ], fill=mid, outline=ink, width=lw)
        for mul in (0.54, 0.92, 1.28):
            wr = sr * mul
            draw.arc((cx - wr * 0.2, cy - wr, cx + wr * 1.22, cy + wr), -48, 48, fill=ink, width=lw)
    # ---- Animal clues ----
    elif base == "clue_cat_paw":
        px, py = cx - r * 0.48, cy + r * 0.18
        draw.ellipse((px - r * 0.38, py - r * 0.28, px + r * 0.38, py + r * 0.30), fill=dark, outline=ink, width=lw_sub)
        for tdx, tdy in ((-0.38, -0.40), (-0.13, -0.56), (0.15, -0.56), (0.38, -0.38)):
            tx, ty = px + r * tdx, py + r * tdy
            draw.ellipse((tx - r * 0.15, ty - r * 0.17, tx + r * 0.15, ty + r * 0.17), fill=dark, outline=ink, width=lw_sub)
        yx, yy, yr = cx + r * 0.48, cy + r * 0.04, r * 0.50
        draw.ellipse((yx - yr, yy - yr, yx + yr, yy + yr), fill=white, outline=ink, width=lw)
        draw.arc((yx - yr * 0.82, yy - yr * 0.62, yx + yr * 0.82, yy + yr * 0.62), 15, 175, fill=ink, width=lw_sub)
        draw.arc((yx - yr * 0.62, yy - yr * 0.82, yx + yr * 0.62, yy + yr * 0.82), 110, 260, fill=ink, width=lw_sub)
        draw.arc((yx + yr * 0.35, yy + yr * 0.28, yx + yr * 1.18, yy + yr * 0.96), 0, 160, fill=ink, width=lw_sub)
    elif base == "clue_rabbit_carrot":
        kx, ky = cx - r * 0.44, cy + r * 0.08
        for ang in (-0.42, 0.0, 0.42):
            lx = kx + math.sin(ang) * r * 0.25
            draw.ellipse((lx - r * 0.12, ky - r * 0.88, lx + r * 0.12, ky - r * 0.28), fill=dark, outline=ink, width=lw_sub)
        draw.polygon([(kx - r * 0.34, ky - r * 0.34), (kx + r * 0.34, ky - r * 0.34),
                      (kx + r * 0.09, ky + r * 0.82), (kx - r * 0.09, ky + r * 0.82)],
                     fill=mid, outline=ink, width=lw)
        gx, gy = cx + r * 0.46, cy + r * 0.50
        for sx in (-1, 1):
            draw.ellipse((gx + sx * r * 0.22 - r * 0.15, gy - r * 1.24,
                          gx + sx * r * 0.22 + r * 0.15, gy - r * 0.16), fill=white, outline=ink, width=lw_sub)
        draw.polygon([(gx - r * 0.56, gy + r * 0.32), (gx - r * 0.34, gy - r * 0.24),
                      (gx - r * 0.10, gy + r * 0.14), (gx + r * 0.12, gy - r * 0.28),
                      (gx + r * 0.34, gy + r * 0.14), (gx + r * 0.54, gy - r * 0.20),
                      (gx + r * 0.58, gy + r * 0.32)], fill=dark, outline=ink, width=lw_sub)
    elif base == "clue_bird_nest":
        draw.line((cx - r * 1.04, cy + r * 0.50, cx + r * 1.04, cy + r * 0.28), fill=ink, width=lw_heavy)
        for edx in (-0.24, 0.20):
            draw.ellipse((cx + r * edx - r * 0.24, cy - r * 0.44,
                          cx + r * edx + r * 0.24, cy + r * 0.14), fill=white, outline=ink, width=lw_sub)
        draw.pieslice((cx - r * 0.78, cy - r * 0.46, cx + r * 0.78, cy + r * 0.48),
                      0, 180, fill=mid, outline=ink, width=lw)
    elif base == "clue_bee_flower":
        fx, fy = cx - r * 0.48, cy - r * 0.04
        draw.line((fx, fy, fx, cy + r * 0.82), fill=ink, width=lw)
        for k in range(5):
            ang = k * math.tau / 5
            px, py = fx + math.cos(ang) * r * 0.32, fy + math.sin(ang) * r * 0.32
            draw.ellipse((px - r * 0.20, py - r * 0.20, px + r * 0.20, py + r * 0.20),
                         fill=white, outline=ink, width=lw_sub)
        draw.ellipse((fx - r * 0.16, fy - r * 0.16, fx + r * 0.16, fy + r * 0.16), fill=dark, outline=ink, width=lw_sub)
        for hx, hy in ((0.40, -0.30), (0.70, 0.20), (0.16, 0.20)):
            pts = [
                (cx + r * hx + math.cos(math.pi / 6 + k * math.pi / 3) * r * 0.31,
                 cy + r * hy + math.sin(math.pi / 6 + k * math.pi / 3) * r * 0.31)
                for k in range(6)
            ]
            draw.polygon(pts, fill=mid, outline=ink, width=lw_sub)
    elif base == "clue_frog_lily":
        draw.pieslice((cx - r * 0.94, cy - r * 0.56, cx + r * 0.94, cy + r * 0.52),
                      25, 335, fill=mid, outline=ink, width=lw)
        draw.ellipse((cx - r * 0.36, cy - r * 0.22, cx - r * 0.08, cy + r * 0.06), fill=white, outline=ink, width=lw_sub)
        draw.arc((cx - r * 0.96, cy + r * 0.48, cx + r * 0.96, cy + r * 0.86), 10, 170, fill=ink, width=lw_sub)
    elif base == "clue_dog_bone":
        hx, hy = cx - r * 0.40, cy + r * 0.08
        draw.polygon([(hx - r * 0.60, hy - r * 0.18), (hx, hy - r * 0.74), (hx + r * 0.60, hy - r * 0.18)],
                     fill=mid, outline=ink, width=lw)
        draw.rectangle((hx - r * 0.48, hy - r * 0.18, hx + r * 0.48, hy + r * 0.64), fill=white, outline=ink, width=lw)
        draw.pieslice((hx - r * 0.20, hy + r * 0.12, hx + r * 0.20, hy + r * 1.04), 180, 360, fill=dark, outline=ink, width=lw_sub)
        bx, by = cx + r * 0.56, cy + r * 0.24
        for sx in (-1, 1):
            for sy in (-1, 1):
                draw.ellipse((bx + sx * r * 0.30 - r * 0.14, by + sy * r * 0.11 - r * 0.14,
                              bx + sx * r * 0.30 + r * 0.14, by + sy * r * 0.11 + r * 0.14),
                             fill=white, outline=ink, width=lw_sub)
        draw.rectangle((bx - r * 0.28, by - r * 0.12, bx + r * 0.28, by + r * 0.12), fill=white, outline=ink, width=lw_sub)
    elif base == "clue_fish_bubbles":
        for wx in (-0.58, -0.24):
            x0 = cx + r * wx
            draw.arc((x0 - r * 0.20, cy - r * 0.78, x0 + r * 0.20, cy + r * 0.04), 90, 270, fill=ink, width=lw)
            draw.arc((x0 - r * 0.20, cy - r * 0.04, x0 + r * 0.20, cy + r * 0.78), 270, 90, fill=ink, width=lw)
        for bx, by, br_mul in ((0.22, 0.38, 0.17), (0.50, -0.02, 0.23), (0.26, -0.48, 0.29)):
            rr = r * br_mul
            draw.ellipse((cx + r * bx - rr, cy + r * by - rr, cx + r * bx + rr, cy + r * by + rr),
                         fill=white, outline=ink, width=lw_sub)
    # ---- Habit clues & options ----
    elif base == "clue_dirty_hands":
        for fdx, ftop in ((-0.38, -0.82), (-0.13, -0.90), (0.13, -0.86), (0.38, -0.72)):
            draw.rounded_rectangle((cx + r * fdx - r * 0.11, cy + r * ftop,
                                    cx + r * fdx + r * 0.11, cy + r * 0.05),
                                   radius=max(5, round(r * 0.08)), fill=white, outline=ink, width=lw_sub)
        draw.rounded_rectangle((cx - r * 0.54, cy - r * 0.18, cx + r * 0.54, cy + r * 0.76),
                               radius=max(12, round(r * 0.20)), fill=white, outline=ink, width=lw)
        for mdx, mdy, mr in ((-0.22, 0.16, 0.14), (0.20, 0.30, 0.16), (-0.06, 0.50, 0.12), (-0.74, -0.18, 0.09), (0.76, 0.04, 0.10)):
            draw.ellipse((cx + r * mdx - r * mr, cy + r * mdy - r * mr,
                          cx + r * mdx + r * mr, cy + r * mdy + r * mr), fill=dark, outline=ink, width=max(2, lw_sub - 1))
    elif base == "clue_sweet_bedtime":
        draw.rounded_rectangle((cx - r * 0.92, cy - r * 0.02, cx - r * 0.02, cy + r * 0.68),
                               radius=8, fill=mid, outline=ink, width=lw)
        draw.ellipse((cx - r * 0.60, cy - r * 0.30, cx - r * 0.32, cy - r * 0.02), fill=dark, outline=ink, width=lw_sub)
        _crescent(cx + r * 0.54, cy - r * 0.14, r * 0.54, width_c=lw)
    elif base == "clue_messy_toys":
        draw.line((cx - r * 0.98, cy + r * 0.72, cx + r * 0.98, cy + r * 0.72), fill=ink, width=lw)
        draw.rectangle((cx - r * 0.86, cy + r * 0.08, cx - r * 0.34, cy + r * 0.62), fill=mid, outline=ink, width=lw)
        draw.polygon([(cx + r * 0.02, cy - r * 0.18), (cx + r * 0.36, cy + r * 0.60),
                      (cx - r * 0.28, cy + r * 0.60)], fill=white, outline=ink, width=lw)
        draw.ellipse((cx + r * 0.42, cy + r * 0.10, cx + r * 0.94, cy + r * 0.64), fill=dark, outline=ink, width=lw)
    elif base == "clue_sneeze_nose":
        draw.ellipse((cx - r * 0.86, cy - r * 0.60, cx + r * 0.16, cy + r * 0.60), fill=white, outline=ink, width=lw)
        draw.polygon([(cx + r * 0.16, cy - r * 0.10), (cx + r * 0.40, cy + r * 0.06),
                      (cx + r * 0.16, cy + r * 0.20)], fill=white, outline=ink, width=lw_sub)
        dr = max(4.0, r * 0.07)
        for dy in (-0.34, 0.04, 0.42):
            draw.line((cx + r * 0.48, cy + r * 0.06, cx + r * 0.94, cy + r * dy), fill=ink, width=lw_sub)
            draw.ellipse((cx + r * 0.94 - dr, cy + r * dy - dr, cx + r * 0.94 + dr, cy + r * dy + dr), fill=dark, outline=ink, width=2)
    elif base == "clue_hot_sun":
        for k in range(8):
            a = k * math.pi / 4
            draw.line((cx + math.cos(a) * r * 0.64, cy + math.sin(a) * r * 0.64,
                       cx + math.cos(a) * r * 0.96, cy + math.sin(a) * r * 0.96), fill=ink, width=lw)
        draw.ellipse((cx - r * 0.54, cy - r * 0.54, cx + r * 0.54, cy + r * 0.54), fill=white, outline=ink, width=lw)
    elif base == "clue_morning_sun":
        draw.line((cx - r * 0.96, cy + r * 0.48, cx + r * 0.96, cy + r * 0.48), fill=ink, width=lw)
        draw.pieslice((cx - r * 0.86, cy - r * 0.18, cx + r * 0.20, cy + r * 0.98), 180, 360, fill=white, outline=ink, width=lw)
        ax, ay, ar = cx + r * 0.52, cy - r * 0.06, r * 0.42
        draw.ellipse((ax - ar, ay - ar, ax + ar, ay + ar), fill=white, outline=ink, width=lw)
        draw.line((ax, ay, ax, ay - ar * 0.58), fill=ink, width=lw_sub)
        draw.line((ax, ay, ax + ar * 0.48, ay + ar * 0.22), fill=ink, width=lw_sub)
    elif base == "clue_sweaty_cup":
        draw.polygon([(cx - r * 0.40, cy - r * 0.50), (cx + r * 0.40, cy - r * 0.50),
                      (cx + r * 0.28, cy + r * 0.72), (cx - r * 0.28, cy + r * 0.72)],
                     fill=white, outline=ink, width=lw)
        for sx in (-0.74, 0.74):
            dx = cx + r * sx
            draw.polygon([(dx, cy - r * 0.42), (dx - r * 0.16, cy), (dx + r * 0.16, cy)], fill=dark, outline=ink, width=2)
            draw.ellipse((dx - r * 0.16, cy - r * 0.12, dx + r * 0.16, cy + r * 0.22), fill=dark, outline=ink, width=2)
    elif base == "clue_sleepy_moon":
        _star(cx - r * 0.52, cy - r * 0.30, r * 0.30, fill_c=white, width_c=lw_sub)
        _crescent(cx + r * 0.36, cy + r * 0.04, r * 0.68, width_c=lw)
    elif base == "clue_shape_wheel":
        draw.ellipse((cx - r * 0.88, cy - r * 0.88, cx + r * 0.88, cy + r * 0.88), fill=white, outline=ink, width=lw_heavy)
        for k in range(4):
            a = k * math.pi / 4
            draw.line((cx - math.cos(a) * r * 0.82, cy - math.sin(a) * r * 0.82,
                       cx + math.cos(a) * r * 0.82, cy + math.sin(a) * r * 0.82), fill=ink, width=lw_sub)
        draw.ellipse((cx - r * 0.26, cy - r * 0.26, cx + r * 0.26, cy + r * 0.26), fill=mid, outline=ink, width=lw_sub)
    elif base == "clue_shape_window":
        s = r * 0.84
        draw.rectangle((cx - s, cy - s, cx + s, cy + s), fill=white, outline=ink, width=lw_heavy)
        draw.line((cx, cy - s, cx, cy + s), fill=ink, width=lw)
        draw.line((cx - s, cy, cx + s, cy), fill=ink, width=lw)
    elif base == "clue_shape_tent":
        draw.polygon([(cx, cy - r * 0.88), (cx + r * 0.96, cy + r * 0.80), (cx - r * 0.96, cy + r * 0.80)],
                     fill=white, outline=ink, width=lw)
        draw.polygon([(cx, cy + r * 0.04), (cx + r * 0.32, cy + r * 0.80), (cx - r * 0.32, cy + r * 0.80)],
                     fill=dark, outline=ink, width=lw_sub)
    elif base == "clue_shape_night_star":
        draw.line((cx - r * 0.80, cy + r * 0.80, cx + r * 0.18, cy - r * 0.12), fill=ink, width=lw_heavy)
        _star(cx + r * 0.34, cy - r * 0.28, r * 0.56, fill_c=white, width_c=lw)
    elif base == "clue_shape_gift_heart":
        draw.rounded_rectangle((cx - r * 0.90, cy - r * 0.62, cx + r * 0.90, cy + r * 0.64),
                               radius=10, fill=white, outline=ink, width=lw)
        draw.line((cx - r * 0.86, cy - r * 0.56, cx, cy + r * 0.06, cx + r * 0.86, cy - r * 0.56), fill=ink, width=lw_sub)
        _heart(cx, cy + r * 0.14, r * 0.42, fill_c=mid, width_c=lw_sub)
    elif base == "clue_size_big":
        draw.rectangle((cx - r * 0.94, cy - r * 0.26, cx - r * 0.42, cy + r * 0.26), fill=white, outline=dark, width=lw_sub)
        draw.line((cx - r * 0.30, cy, cx + r * 0.08, cy), fill=ink, width=lw)
        draw.polygon([(cx + r * 0.16, cy), (cx - r * 0.04, cy - r * 0.18), (cx - r * 0.04, cy + r * 0.18)], fill=ink)
        draw.rounded_rectangle((cx + r * 0.22, cy - r * 0.78, cx + r * 1.02, cy + r * 0.78),
                               radius=10, fill=mid, outline=ink, width=lw_heavy)
    elif base == "clue_size_small":
        draw.rounded_rectangle((cx - r * 1.02, cy - r * 0.78, cx - r * 0.22, cy + r * 0.78),
                               radius=10, fill=white, outline=dark, width=lw_sub)
        draw.line((cx - r * 0.10, cy, cx + r * 0.28, cy), fill=ink, width=lw)
        draw.polygon([(cx + r * 0.36, cy), (cx + r * 0.16, cy - r * 0.18), (cx + r * 0.16, cy + r * 0.18)], fill=ink)
        draw.rounded_rectangle((cx + r * 0.44, cy - r * 0.26, cx + r * 0.94, cy + r * 0.26),
                               radius=6, fill=mid, outline=ink, width=lw_heavy)
    elif base == "habit_wash_soap":
        draw.line((cx - r * 0.86, cy - r * 0.58, cx - r * 0.10, cy - r * 0.58), fill=ink, width=lw_heavy)
        draw.line((cx - r * 0.10, cy - r * 0.58, cx - r * 0.10, cy - r * 0.26), fill=ink, width=lw_heavy)
        for dx in (-0.26, -0.10, 0.06):
            draw.line((cx + r * dx, cy - r * 0.14, cx + r * dx, cy + r * 0.52), fill=ink, width=lw_sub)
        draw.rounded_rectangle((cx + r * 0.18, cy + r * 0.04, cx + r * 0.94, cy + r * 0.62),
                               radius=12, fill=white, outline=ink, width=lw)
        for bx, by, br_m in ((0.36, -0.20, 0.16), (0.68, -0.28, 0.20)):
            draw.ellipse((cx + r * bx - r * br_m, cy + r * by - r * br_m,
                          cx + r * bx + r * br_m, cy + r * by + r * br_m), fill=white, outline=ink, width=lw_sub)
    elif base == "habit_toothbrush":
        draw.rounded_rectangle((cx - r * 0.94, cy + r * 0.12, cx + r * 0.94, cy + r * 0.40),
                               radius=8, fill=mid, outline=ink, width=lw)
        draw.rectangle((cx - r * 0.84, cy - r * 0.28, cx - r * 0.22, cy + r * 0.12), fill=white, outline=ink, width=lw)
        for bdx in (-0.64, -0.44):
            draw.line((cx + r * bdx, cy - r * 0.26, cx + r * bdx, cy + r * 0.10), fill=ink, width=max(2, lw_sub - 1))
        _star(cx + r * 0.54, cy - r * 0.34, r * 0.34, fill_c=white, width_c=lw_sub)
    elif base == "habit_toy_box":
        draw.rectangle((cx - r * 0.56, cy - r * 0.62, cx - r * 0.06, cy - r * 0.12), fill=mid, outline=ink, width=lw_sub)
        draw.ellipse((cx + r * 0.08, cy - r * 0.62, cx + r * 0.60, cy - r * 0.10), fill=white, outline=ink, width=lw_sub)
        draw.rounded_rectangle((cx - r * 0.84, cy - r * 0.14, cx + r * 0.84, cy + r * 0.76),
                               radius=10, fill=white, outline=ink, width=lw)
        draw.arc((cx - r * 0.32, cy + r * 0.12, cx + r * 0.32, cy + r * 0.52), 15, 165, fill=ink, width=lw)
    elif base == "habit_tissue":
        draw.polygon([(cx - r * 0.40, cy + r * 0.05), (cx - r * 0.14, cy - r * 0.72),
                      (cx + r * 0.30, cy - r * 0.62), (cx + r * 0.42, cy + r * 0.05)],
                     fill=white, outline=ink, width=lw)
        draw.rounded_rectangle((cx - r * 0.82, cy + r * 0.02, cx + r * 0.82, cy + r * 0.72),
                               radius=10, fill=mid, outline=ink, width=lw)
    elif base == "habit_sun_hat":
        draw.ellipse((cx - r * 0.96, cy + r * 0.12, cx + r * 0.96, cy + r * 0.50), fill=white, outline=ink, width=lw)
        draw.pieslice((cx - r * 0.66, cy - r * 0.56, cx + r * 0.66, cy + r * 0.68), 180, 360, fill=mid, outline=ink, width=lw)
        draw.line((cx - r * 0.64, cy + r * 0.06, cx + r * 0.64, cy + r * 0.06), fill=ink, width=lw)
    elif base == "habit_warm_water":
        draw.rounded_rectangle((cx - r * 0.52, cy - r * 0.26, cx + r * 0.40, cy + r * 0.76),
                               radius=10, fill=white, outline=ink, width=lw)
        draw.arc((cx + r * 0.22, cy - r * 0.06, cx + r * 0.72, cy + r * 0.54), 270, 90, fill=ink, width=lw)
        for sx in (-0.22, 0.12):
            draw.arc((cx + r * sx - r * 0.12, cy - r * 0.76, cx + r * sx + r * 0.12, cy - r * 0.36), 90, 270, fill=ink, width=lw_sub)
    elif base == "habit_sleep_bed":
        draw.rounded_rectangle((cx - r * 0.92, cy - r * 0.06, cx + r * 0.92, cy + r * 0.70),
                               radius=10, fill=mid, outline=ink, width=lw)
        draw.rounded_rectangle((cx - r * 0.82, cy - r * 0.36, cx - r * 0.22, cy + r * 0.02),
                               radius=8, fill=white, outline=ink, width=lw_sub)
        _star(cx + r * 0.36, cy + r * 0.32, r * 0.26, fill_c=white, width_c=lw_sub)
    elif base == "habit_share_hands":
        draw.ellipse((cx - r * 0.40, cy - r * 0.62, cx + r * 0.40, cy + r * 0.16), fill=white, outline=ink, width=lw)
        _heart(cx, cy - r * 0.22, r * 0.24, fill_c=mid, width_c=lw_sub)
        draw.arc((cx - r * 0.90, cy - r * 0.06, cx - r * 0.06, cy + r * 0.70), 20, 165, fill=ink, width=lw_heavy)
        draw.arc((cx + r * 0.06, cy - r * 0.06, cx + r * 0.90, cy + r * 0.70), 15, 160, fill=ink, width=lw_heavy)
    elif base == "habit_mud_apple":
        draw.ellipse((cx - r * 0.66, cy - r * 0.46, cx + r * 0.66, cy + r * 0.74), fill=mid, outline=ink, width=lw)
        draw.line((cx, cy - r * 0.46, cx + r * 0.14, cy - r * 0.80), fill=ink, width=lw)
        mr = max(5.0, r * 0.10)
        for mdx, mdy in ((-0.24, 0.02), (0.22, 0.24), (-0.06, 0.42)):
            draw.ellipse((cx + r * mdx - mr, cy + r * mdy - mr, cx + r * mdx + mr, cy + r * mdy + mr), fill=ink)
    elif base == "habit_candy_jar":
        draw.rounded_rectangle((cx - r * 0.62, cy - r * 0.38, cx + r * 0.62, cy + r * 0.76),
                               radius=12, fill=white, outline=ink, width=lw)
        draw.rounded_rectangle((cx - r * 0.46, cy - r * 0.62, cx + r * 0.46, cy - r * 0.36),
                               radius=5, fill=dark, outline=ink, width=lw_sub)
        for cdx, cdy in ((-0.24, 0.36), (0.24, 0.36), (0.0, 0.02)):
            draw.ellipse((cx + r * cdx - r * 0.20, cy + r * cdy - r * 0.20,
                          cx + r * cdx + r * 0.20, cy + r * cdy + r * 0.20), fill=mid, outline=ink, width=lw_sub)
    elif base == "habit_kick_ball":
        draw.ellipse((cx + r * 0.14, cy - r * 0.62, cx + r * 0.86, cy + r * 0.10), fill=white, outline=ink, width=lw)
        draw.line((cx - r * 0.86, cy + r * 0.50, cx + r * 0.06, cy - r * 0.06), fill=ink, width=lw)
        draw.rectangle((cx - r * 0.80, cy + r * 0.22, cx - r * 0.32, cy + r * 0.68), fill=mid, outline=ink, width=lw_sub)
    elif base == "habit_ice_cone":
        draw.polygon([(cx - r * 0.42, cy - r * 0.02), (cx + r * 0.42, cy - r * 0.02),
                      (cx, cy + r * 0.82)], fill=mid, outline=ink, width=lw)
        for sdx, sdy in ((-0.22, -0.22), (0.22, -0.22), (0.0, -0.48)):
            draw.ellipse((cx + r * sdx - r * 0.28, cy + r * sdy - r * 0.28,
                          cx + r * sdx + r * 0.28, cy + r * sdy + r * 0.28), fill=white, outline=ink, width=lw_sub)
    elif base == "habit_loud_drum":
        draw.rounded_rectangle((cx - r * 0.68, cy - r * 0.12, cx + r * 0.68, cy + r * 0.70),
                               radius=10, fill=mid, outline=ink, width=lw)
        draw.ellipse((cx - r * 0.68, cy - r * 0.26, cx + r * 0.68, cy + r * 0.06), fill=white, outline=ink, width=lw)
        draw.line((cx - r * 0.78, cy - r * 0.68, cx - r * 0.14, cy - r * 0.14), fill=ink, width=lw)
        draw.line((cx + r * 0.78, cy - r * 0.68, cx + r * 0.14, cy - r * 0.14), fill=ink, width=lw)
    else:
        raise ValueError(f"unsupported course art: {art_name!r}")


def _validated(stage: Path) -> tuple[dict, dict, dict]:
    candidate = json.loads((stage / "candidate.json").read_text(encoding="utf-8"))
    current = _manifest(stage)
    current["checked_hash"] = _hash(canonical_json(current))
    if candidate != current:
        raise ContentError("game review: staged WAVs or JSON changed after staging")
    lesson = validate_lesson(json.loads((stage / "lesson.json").read_text(encoding="utf-8")))
    game = json.loads((stage / "game.json").read_text(encoding="utf-8"))
    if game.get("approved") is not False or any(
            r.get("approved") is not False for r in game["rounds"]):
        raise ContentError("game review: expected unapproved draft game")
    if len(game["rounds"]) != len(lesson["rounds"]):
        raise ContentError("game review: original and staged rounds differ")
    return candidate, lesson, game


def _audio_metrics(stage: Path, rel: str, spoken: str) -> dict:
    wav = _asset(stage, rel, max_size=MAX_GAME_WAV)
    quality = analyze_wav(wav, max_seconds=10)
    return {
        "path": rel, "spoken_text": spoken, "duration_ms": quality["duration_ms"],
        "sha256": _sha_file(wav, MAX_GAME_WAV), "quality": quality,
    }


def make_game_review_packet(stage_dir: Path) -> dict:
    """Prepare local HTML + duration/sha checks; never change approval state."""
    stage = Path(stage_dir)
    candidate, lesson, game = _validated(stage)
    output = stage / "review"
    output.mkdir(parents=True, exist_ok=True)
    attributes = json.loads((stage / "attribution.json").read_text(encoding="utf-8"))
    is_test = attributes.get("audio_test_only") is True
    rows = []
    pages = []

    for i, (source, item) in enumerate(zip(lesson["rounds"], game["rounds"]), 1):
        if source["kind"] != item["kind"] or source["answer"] != item["answer"] \
                or source["prompt"] != item["prompt"] or \
                source["question_art"] != item["question_art"] or \
                [(o["art"], o["label"]) for o in source["options"]] != \
                [(o["art"], o["label"]) for o in item["options"]]:
            raise ContentError(f"game review: round {i} does not match the original draft")
        clips = [(item["prompt_audio"], source["prompt"])]
        for opt in item["options"]:
            clips.append((opt["audio"], opt["label"]))
        metrics = []
        for rel, spoken in clips:
            expected = f"clips/{audio_key(spoken)}.wav"
            if rel != expected:
                raise ContentError(f"game review: round {i} has incorrect speech mapping")
            metrics.append(_audio_metrics(stage, rel, spoken))
        rows.append({
            "round": i, "kind": source["kind"], "skill": source["skill"],
            "prompt": source["prompt"],
            "question_art": source["question_art"],
            "answer_art": source["answer"],
            "answer_label": next(o["label"] for o in source["options"]
                                  if o["art"] == source["answer"]),
            "audio": metrics,
        })
        options = []
        for n, opt in enumerate(item["options"], 1):
            match = opt["art"] == item["answer"]
            options.append(
                '<div class="option"><div>' + _schematic(opt["art"]) + '</div>'
                '<div>' + escape(opt["label"]) + ' (' + escape(opt["art"]) + ')</div>'
                '<div><audio controls preload="none" src="../' +
                escape(opt["audio"], quote=True) + '"></audio></div>' +
                ('<strong>✓ 正确选项（仅审核者可见）</strong>' if match else '') +
                '</div>')
        clue_desc = CLUE_ICON_LABELS.get(source["question_art"], source["question_art"])
        pages.append(
            '<section id="round-' + str(i) + '"><h2>第 ' + str(i) + ' 题 · ' +
            escape(SKILL_ICONS.get(source["skill"], GAME_ICONS[source["kind"]])) + '</h2>' +
            '<div class="hint">教学目标：' + escape(source["skill"]) +
            ' · 题干线索图：' + escape(clue_desc) + '</div>'
            '<div class="question">' + _schematic(source["question_art"]) +
            '<div><strong>' + escape(item["prompt"]) +
            '</strong><audio controls preload="none" src="../' +
            escape(item["prompt_audio"], quote=True) + '"></audio></div></div>' +
            '<div class="options">' + ''.join(options) + '</div></section>')
    opening_note = ""
    if "guidance" in lesson:
        opening_note = (
            '<section id="lesson-opening"><h2>开场教学引导语</h2><p>'
            + escape(lesson["guidance"]["opening"]) + '</p></section>'
        )
    session_clips = []
    for slot, rel in game.get("session_audio", {}).items():
        spoken = attributes["session_audio"]["clips"][slot]["spoken_text"]
        clip = _audio_metrics(stage, rel, spoken)
        trigger = ("试点课程中途退出或闲置超时"
                   if slot == "bye" and "completed" in game["session_audio"]
                   else SESSION_CUES[slot])
        session_clips.append({**clip, "slot": slot, "trigger": trigger})
    session_html = ""
    if session_clips:
        session_html = ('<section id="session-audio"><h2>全局游戏反馈语音</h2>'
                        '<p>同一题包的全部题目共用这些提示。请试听每句并核对播放场景。</p>' +
                        ''.join('<article><h3>' + escape(clip["trigger"]) + '</h3><p>'
                                + escape(clip["spoken_text"]) +
                                '</p><audio controls preload="none" src="../'
                                + escape(clip["path"], quote=True) + '"></audio></article>'
                                for clip in session_clips) + '</section>')
    all_clips = {clip["path"]: clip for row in rows for clip in row["audio"]}
    all_clips.update((clip["path"], clip) for clip in session_clips)
    warning_clips = {
        path: clip["quality"]["warnings"]
        for path, clip in all_clips.items()
        if clip["quality"]["warnings"]
    }
    warning_list = ('<ul class="clipwarnings">' + ''.join(
        '<li><code>' + escape(path) + '</code> “' + escape(all_clips[path]["spoken_text"]) +
        '”：' + escape('、'.join(flags)) + '</li>'
        for path, flags in sorted(warning_clips.items())) + '</ul>'
        if warning_clips else '')
    title = escape(lesson["title"])
    recordings = lesson["source"].get("recordings", {})
    credits = ""
    if recordings:
        credits = "<p>动物原声来源</p><ul>" + "".join(
            '<li><a href="' + escape(record["source_page"], quote=True) + '">' +
            escape(art) + "</a> · " + escape(record["author"]) + " · " +
            escape(record["license"]) + "</li>" for art, record in sorted(recordings.items())
        ) + "</ul>"
    mascot_badge = _schematic("cat")
    html = (
        '<!doctype html><html lang="zh-Hans"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title} · 待审核</title>'
        '<style>body{font:16px/1.6 system-ui,sans-serif;max-width:1050px;margin:24px auto;padding:0 14px}'
        'header.hero{display:flex;align-items:center;gap:14px;margin-bottom:12px}'
        'section{border-top:2px solid #ccc;margin-top:24px;padding-top:16px}.hint{color:#555}'
        '.warning{padding:16px;background:#eee;border:2px solid #444;overflow-wrap:anywhere}'
        '.question{display:flex;flex-wrap:wrap;gap:20px;align-items:center}.question audio{display:block;width:280px;max-width:100%}'
        '.options{display:flex;gap:12px;flex-wrap:wrap;margin-top:14px}'
        '.option{border:1px solid #aaa;padding:10px;min-width:170px;flex:1}'
        '.option audio{width:100%;max-width:240px}strong{display:block}</style></head><body>'
        f'<header class="hero">{mascot_badge}<h1>{title} · {len(rows)} 道题 · 待审核</h1></header>'
        '<div class="warning">'
        '<strong>NOT APPROVED / 未审核</strong>'
        '<p>本页面是成人用审核界面：正确答案会直接显示，请勿当成孩子的游戏界面。</p>'
        '<p>插图仅是原创矢量示意，并非固件内置 GameArt 的实际像素，必须另做实机验证。</p>'
        '<p>' + ('这些音频是合成测试音调，不是真人/中文朗读。' if is_test else
                 '这些中文合成语音尚未经真人完整试听与审核。') + '</p>'
        '<p>声音技术警告片段：' + str(len(warning_clips)) +
        ' / ' + str(len(all_clips)) +
        '（低音量、削波、长静音等指标只供参考，仍须逐句试听）。</p>'
        + warning_list +
        '<p>候选哈希：<code>' + candidate["checked_hash"] + '</code></p></div>' + credits
        + opening_note + session_html + ''.join(pages) + '</body></html>')
    (output / "index.html").write_text(html, encoding="utf-8")
    report = {
        "schema_version": "GAMEREVIEW1",
        "status": "test_only" if is_test else "unreviewed",
        "lesson_uid": lesson["lesson_uid"],
        "content_id": lesson["content_id"],
        "checked_hash": candidate["checked_hash"],
        "rounds": rows,
        "unique_audio_clips": len(all_clips),
        "technical_warnings": warning_clips,
        "total_audio_ms": sum(clip["duration_ms"] for clip in all_clips.values()),
        "warning": "Illustrations are schematic, not device screenshots. NOT APPROVED.",
    }
    if session_clips:
        report["session_audio"] = session_clips
    write_json(output / "review-summary.json", report)
    return report
