#!/usr/bin/env python3
"""Build KEP1 packs for Hanzi Pictograms (16) and Tang Poetry (17).

Outputs into `--out` (default: `build/tf_full_bundle/english`):
  - `16_hanzi_nature.kep`    (30 pictographic Hanzi = 3 units x 10 cards)
  - `17_poetry_classics.kep` (20 classic children's Tang poems = 2 units x 10 cards)

Supports:
  - Default online mode using EdgeTTS (`zh-CN-XiaoyiNeural` / `zh-CN-XiaoshuangNeural`)
    with SHA1 disk cache under `build/cache/hanzi_poetry_tts/` and graceful per-clip
    retry/fallback so a transient TTS error never aborts a build.
  - `--offline` mode generating gentle pentatonic chime 24 kHz PCM16 clips and pure
    Pillow vector pictograms so unit tests and offline builds finish in <3s with zero
    network access.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import math
import struct
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.english_pack import (  # noqa: E402
    CARD_H,
    CARD_W,
    CODEC_IMA_ADPCM,
    HERO_H,
    HERO_W,
    SAMPLE_RATE,
    TITLE_ZH_H,
    TITLE_ZH_W,
    WORD_ZH_H,
    WORD_ZH_W,
    KepWordInput,
    build_kep_pack,
    parse_kep_pack,
)

HANZI_CATEGORY_ORDER = 16
HANZI_SLUG = "hanzi_nature"
HANZI_TITLE_EN = "Hanzi Pictograms"
HANZI_TITLE_ZH = "象形识字"
HANZI_FILENAME = "16_hanzi_nature.kep"

POETRY_CATEGORY_ORDER = 17
POETRY_SLUG = "poetry_classics"
POETRY_TITLE_EN = "Tang Poetry"
POETRY_TITLE_ZH = "古诗童谣"
POETRY_FILENAME = "17_poetry_classics.kep"

ZH_FONT_CANDIDATES: tuple[Path, ...] = (
    Path("C:/Windows/Fonts/msyhbd.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
)

HANZI_INTRO_TEXT = "欢迎来到象形识字乐园！看一看可爱的图画，一起认识神奇的中国汉字吧！"
HANZI_CUES: tuple[tuple[str, str], ...] = (
    ("quiz_invite", "识字小闯关开始啦！按下按键来听题吧！"),
    ("quiz_right", "答对啦！你真棒！"),
    ("quiz_try_again", "差一点点哦，再听一遍，选另一个试试吧！"),
    ("quiz_reveal", "答案揭晓，看这里，就是这个字！"),
    ("quiz_done", "太厉害了！你完成了这一组象形识字挑战！"),
)

POETRY_INTRO_TEXT = "欢迎来到古诗童谣小书院！一起来读朗朗上口的经典唐诗吧！"
POETRY_CUES: tuple[tuple[str, str], ...] = (
    ("quiz_invite", "古诗小擂台开始啦！按下按键来挑战吧！"),
    ("quiz_right", "真厉害！全答对啦！"),
    ("quiz_try_again", "再想一想哦，听完诗句再选一个吧！"),
    ("quiz_reveal", "正确答案在这里，一起来读一读吧！"),
    ("quiz_done", "太棒了！你真是一位小小诗人！"),
)


@dataclass(frozen=True)
class HanziCard:
    key: str
    char: str
    word_en: str
    sub_en: str
    word_zh: str
    openmoji: str
    vector_kind: str
    en_tts: str
    zh_tts: str
    quiz_tts: str


@dataclass(frozen=True)
class PoetryCard:
    key: str
    title_zh: str
    poet_zh: str
    word_en: str
    sub_en: str
    word_zh: str
    motif: str
    lines: tuple[str, ...]
    recite_tts: str
    meaning_tts: str
    quiz_tts: str


# 30 foundational pictographic Hanzi characters (3 units x 10 cards)
HANZI_CARDS: tuple[HanziCard, ...] = (
    # Unit 1: Nature & Sky (天地自然)
    HanziCard(
        key="hz_ri",
        char="日",
        word_en="ri (Sun)",
        sub_en="Sun rises in the east",
        word_zh="日 太阳",
        openmoji="2600",
        vector_kind="sun",
        en_tts="日，太阳的日，红红的大太阳。",
        zh_tts="日字像圆圆的太阳，中间一横代表太阳的光芒。",
        quiz_tts="小朋友，听一听，哪一个是太阳的日字呢？",
    ),
    HanziCard(
        key="hz_yue",
        char="月",
        word_en="yue (Moon)",
        sub_en="Crescent moon in night sky",
        word_zh="月 月亮",
        openmoji="1F319",
        vector_kind="moon",
        en_tts="月，月亮的月，弯弯的小月亮。",
        zh_tts="月字像夜空中弯弯的月牙，挂在天上亮晶晶。",
        quiz_tts="小朋友，找一找，哪一个是月亮的月字呢？",
    ),
    HanziCard(
        key="hz_shan",
        char="山",
        word_en="shan (Mountain)",
        sub_en="Three tall mountain peaks",
        word_zh="山 高山",
        openmoji="26F0",
        vector_kind="mountain",
        en_tts="山，高山的山，高高的大青山。",
        zh_tts="山字像三座连在一起的山峰，中间那座最高。",
        quiz_tts="听一听，选一选，哪一个是高山的山字呢？",
    ),
    HanziCard(
        key="hz_shui",
        char="水",
        word_en="shui (Water)",
        sub_en="Clear flowing river water",
        word_zh="水 河水",
        openmoji="1F4A7",
        vector_kind="water",
        en_tts="水，河水的水，清清的小河水。",
        zh_tts="水字像哗啦啦流动的河水，旁边是溅起的小水花。",
        quiz_tts="小朋友，哪一个是河水的水字呢？",
    ),
    HanziCard(
        key="hz_huo",
        char="火",
        word_en="huo (Fire)",
        sub_en="Warm dancing campfire",
        word_zh="火 火焰",
        openmoji="1F525",
        vector_kind="fire",
        en_tts="火，火焰的火，暖暖的小火苗。",
        zh_tts="火字像向上跳动的火苗，左右两点像飞出的火星。",
        quiz_tts="听一听，哪一个是火焰的火字呢？",
    ),
    HanziCard(
        key="hz_yun",
        char="云",
        word_en="yun (Cloud)",
        sub_en="Soft white clouds float",
        word_zh="云 白云",
        openmoji="2601",
        vector_kind="cloud",
        en_tts="云，白云的云，软软的大白云。",
        zh_tts="云字像天上卷卷飘动的云朵，轻飘飘的真好看。",
        quiz_tts="找一找，哪一个是白云的云字呢？",
    ),
    HanziCard(
        key="hz_yu_rain",
        char="雨",
        word_en="yu (Rain)",
        sub_en="Raindrops fall from clouds",
        word_zh="雨 下雨",
        openmoji="1F327",
        vector_kind="rain",
        en_tts="雨，下雨的雨，滴答滴答小雨点。",
        zh_tts="雨字上面像乌云，里面四个点就像落下来的小雨滴。",
        quiz_tts="小朋友，哪一个是下雨的雨字呢？",
    ),
    HanziCard(
        key="hz_feng",
        char="风",
        word_en="feng (Wind)",
        sub_en="Gentle breeze blows leaves",
        word_zh="风 微风",
        openmoji="1F4A8",
        vector_kind="wind",
        en_tts="风，微风的风，呼呼吹过的春风。",
        zh_tts="风字像吹得鼓起来的帆布，能把树叶吹得沙沙响。",
        quiz_tts="听一听，哪一个是微风的风字呢？",
    ),
    HanziCard(
        key="hz_shi",
        char="石",
        word_en="shi (Stone)",
        sub_en="Solid rock under the cliff",
        word_zh="石 石头",
        openmoji="1FAA8",
        vector_kind="stone",
        en_tts="石，石头的石，硬硬的大石头。",
        zh_tts="石字上面像陡陡的山崖，下面的口就像山崖下的石块。",
        quiz_tts="小朋友，哪一个是石头的石字呢？",
    ),
    HanziCard(
        key="hz_tian",
        char="田",
        word_en="tian (Field)",
        sub_en="Neat square farm fields",
        word_zh="田 农田",
        openmoji="vector:field",
        vector_kind="field",
        en_tts="田，农田的田，方方正正的稻田。",
        zh_tts="田字像一块块划分得整整齐齐的方格农田。",
        quiz_tts="找一找，哪一个是农田的田字呢？",
    ),
    # Unit 2: Plants & Animals (草木生灵)
    HanziCard(
        key="hz_mu_tree",
        char="木",
        word_en="mu (Tree)",
        sub_en="Tall tree with roots",
        word_zh="木 树木",
        openmoji="1F333",
        vector_kind="tree",
        en_tts="木，树木的木，高高的大树。",
        zh_tts="木字中间是树干，上面是树枝，下面是向泥土伸展的树根。",
        quiz_tts="小朋友，哪一个是树木的木字呢？",
    ),
    HanziCard(
        key="hz_he",
        char="禾",
        word_en="he (Grain)",
        sub_en="Golden rice stalk bends",
        word_zh="禾 禾苗",
        openmoji="1F33E",
        vector_kind="grain",
        en_tts="禾，禾苗的禾，金黄色的稻穗。",
        zh_tts="禾字比木字多了一撇，像沉甸甸低着头的稻穗。",
        quiz_tts="听一听，哪一个是禾苗的禾字呢？",
    ),
    HanziCard(
        key="hz_zhu",
        char="竹",
        word_en="zhu (Bamboo)",
        sub_en="Green bamboo stands tall",
        word_zh="竹 竹子",
        openmoji="1F38B",
        vector_kind="bamboo",
        en_tts="竹，竹子的竹，翠绿的小竹子。",
        zh_tts="竹字像两根笔直的竹竿，上面挂着垂下来的竹叶。",
        quiz_tts="找一找，哪一个是竹子的竹字呢？",
    ),
    HanziCard(
        key="hz_hua",
        char="花",
        word_en="hua (Flower)",
        sub_en="Blooming spring flower",
        word_zh="花 花朵",
        openmoji="1F338",
        vector_kind="flower",
        en_tts="花，花朵的花，香香的小红花。",
        zh_tts="花字上面是草字头，代表植物开出漂漂亮亮的花朵。",
        quiz_tts="小朋友，哪一个是花朵的花字呢？",
    ),
    HanziCard(
        key="hz_niao",
        char="鸟",
        word_en="niao (Bird)",
        sub_en="Little bird sings happily",
        word_zh="鸟 小鸟",
        openmoji="1F426",
        vector_kind="bird",
        en_tts="鸟，小鸟的鸟，叽叽喳喳的小鸟。",
        zh_tts="鸟字像一只停在枝头的小鸟，里面的小点就是亮亮的眼睛。",
        quiz_tts="听一听，哪一个是小鸟的鸟字呢？",
    ),
    HanziCard(
        key="hz_yu_fish",
        char="鱼",
        word_en="yu (Fish)",
        sub_en="Fish swims with its tail",
        word_zh="鱼 小鱼",
        openmoji="1F41F",
        vector_kind="fish",
        en_tts="鱼，小鱼的鱼，游来游去的小鱼。",
        zh_tts="鱼字上面像鱼头，中间像带鳞片的鱼身，下面一横像鱼尾。",
        quiz_tts="找一找，哪一个是小鱼的鱼字呢？",
    ),
    HanziCard(
        key="hz_chong",
        char="虫",
        word_en="chong (Bug)",
        sub_en="Little crawling insect",
        word_zh="虫 昆虫",
        openmoji="1F41B",
        vector_kind="bug",
        en_tts="虫，昆虫的虫，爬来爬去的小虫。",
        zh_tts="虫字像一条弯弯身体的小虫子，正慢慢向前爬。",
        quiz_tts="小朋友，哪一个是昆虫的虫字呢？",
    ),
    HanziCard(
        key="hz_ma",
        char="马",
        word_en="ma (Horse)",
        sub_en="Swift horse runs fast",
        word_zh="马 骏马",
        openmoji="1F40E",
        vector_kind="horse",
        en_tts="马，骏马的马，跑得飞快的小马。",
        zh_tts="马字像昂着头奔跑的小马，一横是它稳稳迈开的四条腿。",
        quiz_tts="听一听，哪一个是骏马的马字呢？",
    ),
    HanziCard(
        key="hz_niu",
        char="牛",
        word_en="niu (Ox)",
        sub_en="Strong ox with curved horns",
        word_zh="牛 水牛",
        openmoji="1F404",
        vector_kind="ox",
        en_tts="牛，水牛的牛，力气大大的黄牛。",
        zh_tts="牛字像大水牛的脑袋，上面翘起来的是弯弯的牛角。",
        quiz_tts="找一找，哪一个是水牛的牛字呢？",
    ),
    HanziCard(
        key="hz_yang",
        char="羊",
        word_en="yang (Sheep)",
        sub_en="Fluffy sheep with horns",
        word_zh="羊 小羊",
        openmoji="1F411",
        vector_kind="sheep",
        en_tts="羊，小羊的羊，咩咩叫的小白羊。",
        zh_tts="羊字上面两点像一对弯弯的羊角，下面像小羊的脸和耳朵。",
        quiz_tts="小朋友，哪一个是小羊的羊字呢？",
    ),
    # Unit 3: People & Objects (人身器物)
    HanziCard(
        key="hz_ren",
        char="人",
        word_en="ren (Person)",
        sub_en="Person walking on two legs",
        word_zh="人 人类",
        openmoji="1F6B6",
        vector_kind="person",
        en_tts="人，人类的人，大步走路的人。",
        zh_tts="人字一撇一捺互相撑着，就像两条迈开大步走路的腿。",
        quiz_tts="听一听，哪一个是人类的人字呢？",
    ),
    HanziCard(
        key="hz_kou",
        char="口",
        word_en="kou (Mouth)",
        sub_en="Open mouth speaks and eats",
        word_zh="口 嘴巴",
        openmoji="1F444",
        vector_kind="mouth",
        en_tts="口，嘴巴的口，爱笑爱说话的小口。",
        zh_tts="口字方方圆圆的，就像张得大大的嘴巴。",
        quiz_tts="找一找，哪一个是嘴巴的口字呢？",
    ),
    HanziCard(
        key="hz_mu_eye",
        char="目",
        word_en="mu (Eye)",
        sub_en="Bright eye looks around",
        word_zh="目 眼睛",
        openmoji="1F441",
        vector_kind="eye",
        en_tts="目，眼睛的目，亮晶晶的大眼睛。",
        zh_tts="目字像竖起来的大眼睛，中间两横就像眼珠子。",
        quiz_tts="小朋友，哪一个是眼睛的目字呢？",
    ),
    HanziCard(
        key="hz_er",
        char="耳",
        word_en="er (Ear)",
        sub_en="Listening ear hears music",
        word_zh="耳 耳朵",
        openmoji="1F442",
        vector_kind="ear",
        en_tts="耳，耳朵的耳，认真听声音的耳朵。",
        zh_tts="耳字弯弯的轮廓，就像我们长在头两边的小耳朵。",
        quiz_tts="听一听，哪一个是耳朵的耳字呢？",
    ),
    HanziCard(
        key="hz_shou",
        char="手",
        word_en="shou (Hand)",
        sub_en="Five fingers on one hand",
        word_zh="手 小手",
        openmoji="270B",
        vector_kind="hand",
        en_tts="手，小手的手，能画画写字的小手。",
        zh_tts="手字像张开的五根手指头，弯弯的竖钩是手腕。",
        quiz_tts="找一找，哪一个是小手的手字呢？",
    ),
    HanziCard(
        key="hz_zu",
        char="足",
        word_en="zu (Foot)",
        sub_en="Foot steps forward lightly",
        word_zh="足 小脚",
        openmoji="1F9B6",
        vector_kind="foot",
        en_tts="足，小脚的足，跑跑跳跳的小脚丫。",
        zh_tts="足字上面像膝盖，下面像迈开脚步的小脚丫。",
        quiz_tts="小朋友，哪一个是小脚的足字呢？",
    ),
    HanziCard(
        key="hz_xin",
        char="心",
        word_en="xin (Heart)",
        sub_en="Warm loving little heart",
        word_zh="心 爱心",
        openmoji="2764",
        vector_kind="heart",
        en_tts="心，爱心的心，温暖善良的小心心。",
        zh_tts="心字像一颗扑通扑通跳动的小心脏，装满了爱心。",
        quiz_tts="听一听，哪一个是爱心的心字呢？",
    ),
    HanziCard(
        key="hz_men",
        char="门",
        word_en="men (Door)",
        sub_en="Two wooden doors open wide",
        word_zh="门 大门",
        openmoji="1F6AA",
        vector_kind="door",
        en_tts="门，大门的门，高高宽宽的大木门。",
        zh_tts="门字方方正正的，就像左右两扇可以推开的大门。",
        quiz_tts="找一找，哪一个是大门的门字呢？",
    ),
    HanziCard(
        key="hz_che",
        char="车",
        word_en="che (Cart)",
        sub_en="Rolling cart with wheels",
        word_zh="车 小车",
        openmoji="1F697",
        vector_kind="cart",
        en_tts="车，小车的车，嘀嘀嘀跑得快的小车。",
        zh_tts="车字像古代带两个大轮子和车轴的小马车。",
        quiz_tts="小朋友，哪一个是小车的车字呢？",
    ),
    HanziCard(
        key="hz_zhou",
        char="舟",
        word_en="zhou (Boat)",
        sub_en="Little wooden boat floats",
        word_zh="舟 小船",
        openmoji="26F5",
        vector_kind="boat",
        en_tts="舟，小船的舟，水上摇呀摇的小木舟。",
        zh_tts="舟字像一艘两头尖尖的小木船，中间一横是船桨。",
        quiz_tts="听一听，哪一个是小船的舟字呢？",
    ),
)

# 20 classic children's Tang Dynasty poems (2 units x 10 cards)
POETRY_CARDS: tuple[PoetryCard, ...] = (
    # Unit 1: Nature, Moon & Seasons (山水明月)
    PoetryCard(
        key="poem_jingyesi",
        title_zh="静夜思",
        poet_zh="李白",
        word_en="Jing Ye Si",
        sub_en="Li Bai - Quiet Night",
        word_zh="静夜思 李白",
        motif="moon",
        lines=("床前明月光，", "疑是地上霜。", "举头望明月，", "低头思故乡。"),
        recite_tts="静夜思，唐代，李白。床前明月光，疑是地上霜。举头望明月，低头思故乡。",
        meaning_tts="这首诗写明亮的月光照在床前，像一层白霜，诗人抬头看月亮，想念远方的家乡。",
        quiz_tts="听诗句找古诗：床前明月光，疑是地上霜。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_chunxiao",
        title_zh="春晓",
        poet_zh="孟浩然",
        word_en="Chun Xiao",
        sub_en="Meng Haoran - Spring Dawn",
        word_zh="春晓 孟浩然",
        motif="plum",
        lines=("春眠不觉晓，", "处处闻啼鸟。", "夜来风雨声，", "花落知多少。"),
        recite_tts="春晓，唐代，孟浩然。春眠不觉晓，处处闻啼鸟。夜来风雨声，花落知多少。",
        meaning_tts="春天的早晨睡得真香，醒来听见小鸟叽叽喳喳叫，想起昨晚刮风下雨，不知落了多少花瓣。",
        quiz_tts="听诗句找古诗：春眠不觉晓，处处闻啼鸟。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_yonge",
        title_zh="咏鹅",
        poet_zh="骆宾王",
        word_en="Yong E",
        sub_en="Luo Binwang - Ode to Goose",
        word_zh="咏鹅 骆宾王",
        motif="cloud",
        lines=("鹅，鹅，鹅，", "曲项向天歌。", "白毛浮绿水，", "红掌拨清波。"),
        recite_tts="咏鹅，唐代，骆宾王。鹅，鹅，鹅，曲项向天歌。白毛浮绿水，红掌拨清波。",
        meaning_tts="大白鹅弯着长脖子对着天空唱歌，雪白的羽毛浮在绿水上，红红的脚掌拨动清清的水波。",
        quiz_tts="听诗句找古诗：白毛浮绿水，红掌拨清波。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_guanquelou",
        title_zh="登鹳雀楼",
        poet_zh="王之涣",
        word_en="Deng Guan Que Lou",
        sub_en="Wang Zhihuan - Stork Tower",
        word_zh="登鹳雀楼 王之涣",
        motif="mountain",
        lines=("白日依山尽，", "黄河入海流。", "欲穷千里目，", "更上一层楼。"),
        recite_tts="登鹳雀楼，唐代，王之涣。白日依山尽，黄河入海流。欲穷千里目，更上一层楼。",
        meaning_tts="夕阳慢慢落到青山后面，黄河滚滚奔向大海；想看到更远的风景，就要再登上一层楼。",
        quiz_tts="听诗句找古诗：欲穷千里目，更上一层楼。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_lushanpubu",
        title_zh="望庐山瀑布",
        poet_zh="李白",
        word_en="Wang Lu Shan Pu Bu",
        sub_en="Li Bai - Mount Lu Falls",
        word_zh="望庐山瀑布 李白",
        motif="mountain",
        lines=("日照香炉生紫烟，", "遥看瀑布挂前川。", "飞流直下三千尺，", "疑是银河落九天。"),
        recite_tts="望庐山瀑布，唐代，李白。日照香炉生紫烟，遥看瀑布挂前川。飞流直下三千尺，疑是银河落九天。",
        meaning_tts="阳光照在香炉峰上升起紫色的云雾，远远看见高高的瀑布飞流直下，像银河从天上落下来。",
        quiz_tts="听诗句找古诗：飞流直下三千尺，疑是银河落九天。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_jueju",
        title_zh="绝句",
        poet_zh="杜甫",
        word_en="Jue Ju",
        sub_en="Du Fu - Golden Orioles",
        word_zh="绝句 杜甫",
        motif="mountain",
        lines=("两个黄鹂鸣翠柳，", "一行白鹭上青天。", "窗含西岭千秋雪，", "门泊东吴万里船。"),
        recite_tts="绝句，唐代，杜甫。两个黄鹂鸣翠柳，一行白鹭上青天。窗含西岭千秋雪，门泊东吴万里船。",
        meaning_tts="两只小黄鹂在翠绿的柳枝上唱歌，一行白鹭飞上蓝天，窗口看得见雪山，门前停着远方来的船。",
        quiz_tts="听诗句找古诗：两个黄鹂鸣翠柳，一行白鹭上青天。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_yongliu",
        title_zh="咏柳",
        poet_zh="贺知章",
        word_en="Yong Liu",
        sub_en="He Zhizhang - Willow Tree",
        word_zh="咏柳 贺知章",
        motif="plum",
        lines=("碧玉妆成一树高，", "万条垂下绿丝绦。", "不知细叶谁裁出，", "二月春风似剪刀。"),
        recite_tts="咏柳，唐代，贺知章。碧玉妆成一树高，万条垂下绿丝绦。不知细叶谁裁出，二月春风似剪刀。",
        meaning_tts="高高的柳树像碧玉装扮出来一样，千条绿色的柳枝随风飘荡，原来是二月的春风剪出了嫩绿的叶子。",
        quiz_tts="听诗句找古诗：不知细叶谁裁出，二月春风似剪刀。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_jiangxue",
        title_zh="江雪",
        poet_zh="柳宗元",
        word_en="Jiang Xue",
        sub_en="Liu Zongyuan - River Snow",
        word_zh="江雪 柳宗元",
        motif="mountain",
        lines=("千山鸟飞绝，", "万径人踪灭。", "孤舟蓑笠翁，", "独钓寒江雪。"),
        recite_tts="江雪，唐代，柳宗元。千山鸟飞绝，万径人踪灭。孤舟蓑笠翁，独钓寒江雪。",
        meaning_tts="冬天大雪纷飞，山里安静极了，江面上只有一位戴着斗笠的老爷爷，独自坐在小船上钓鱼。",
        quiz_tts="听诗句找古诗：孤舟蓑笠翁，独钓寒江雪。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_luzhai",
        title_zh="鹿柴",
        poet_zh="王维",
        word_en="Lu Zhai",
        sub_en="Wang Wei - Deer Park",
        word_zh="鹿柴 王维",
        motif="mountain",
        lines=("空山不见人，", "但闻人语响。", "返景入深林，", "复照青苔上。"),
        recite_tts="鹿柴，唐代，王维。空山不见人，但闻人语响。返景入深林，复照青苔上。",
        meaning_tts="安静的山林里看不见人影，却隐约听见说话声，傍晚的阳光穿过树林，照在绿绿的青苔上。",
        quiz_tts="听诗句找古诗：空山不见人，但闻人语响。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_shanxing",
        title_zh="山行",
        poet_zh="杜牧",
        word_en="Shan Xing",
        sub_en="Du Mu - Mountain Walk",
        word_zh="山行 杜牧",
        motif="plum",
        lines=("远上寒山石径斜，", "白云生处有人家。", "停车坐爱枫林晚，", "霜叶红于二月花。"),
        recite_tts="山行，唐代，杜牧。远上寒山石径斜，白云生处有人家。停车坐爱枫林晚，霜叶红于二月花。",
        meaning_tts="沿着弯曲的小路登上秋天的山峰，白云深处有几户人家，经霜的红枫叶比春天的花儿还要红艳。",
        quiz_tts="听诗句找古诗：停车坐爱枫林晚，霜叶红于二月花。这是哪一首诗呢？",
    ),
    # Unit 2: Childhood, Diligence & Friendship (童趣惜时)
    PoetryCard(
        key="poem_minnong",
        title_zh="悯农",
        poet_zh="李绅",
        word_en="Min Nong",
        sub_en="Li Shen - Pity the Farmer",
        word_zh="悯农 李绅",
        motif="cloud",
        lines=("锄禾日当午，", "汗滴禾下土。", "谁知盘中餐，", "粒粒皆辛苦。"),
        recite_tts="悯农，唐代，李绅。锄禾日当午，汗滴禾下土。谁知盘中餐，粒粒皆辛苦。",
        meaning_tts="烈日炎炎的中午，农民伯伯辛苦耕种，我们碗里香喷喷的每一粒米饭都来之不易，要爱惜粮食。",
        quiz_tts="听诗句找古诗：谁知盘中餐，粒粒皆辛苦。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_youziyin",
        title_zh="游子吟",
        poet_zh="孟郊",
        word_en="You Zi Yin",
        sub_en="Meng Jiao - Mother Love",
        word_zh="游子吟 孟郊",
        motif="moon",
        lines=("慈母手中线，", "游子身上衣。", "临行密密缝，", "意恐迟迟归。"),
        recite_tts="游子吟，唐代，孟郊。慈母手中线，游子身上衣。临行密密缝，意恐迟迟归。谁言寸草心，报得三春晖。",
        meaning_tts="慈爱的妈妈一针一线细心缝补孩子远行的衣服，母爱就像春天温暖的阳光一样无私伟大。",
        quiz_tts="听诗句找古诗：慈母手中线，游子身上衣。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_xunyinzhe",
        title_zh="寻隐者不遇",
        poet_zh="贾岛",
        word_en="Xun Yin Zhe Bu Yu",
        sub_en="Jia Dao - Seeking Hermit",
        word_zh="寻隐者不遇 贾岛",
        motif="cloud",
        lines=("松下问童子，", "言师采药去。", "只在此山中，", "云深不知处。"),
        recite_tts="寻隐者不遇，唐代，贾岛。松下问童子，言师采药去。只在此山中，云深不知处。",
        meaning_tts="在大松树下问小童子，他说师父上山采药去了，就在这座大山里，可是云雾太浓找不到在哪里。",
        quiz_tts="听诗句找古诗：只在此山中，云深不知处。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_chishang",
        title_zh="池上",
        poet_zh="白居易",
        word_en="Chi Shang",
        sub_en="Bai Juyi - On the Pond",
        word_zh="池上 白居易",
        motif="plum",
        lines=("小娃撑小艇，", "偷采白莲回。", "不解藏踪迹，", "浮萍一道开。"),
        recite_tts="池上，唐代，白居易。小娃撑小艇，偷采白莲回。不解藏踪迹，浮萍一道开。",
        meaning_tts="可爱的小娃娃划着小船偷偷采回白莲蓬，不知道怎么藏起行踪，小船把水面上的浮萍划开了一条路。",
        quiz_tts="听诗句找古诗：小娃撑小艇，偷采白莲回。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_guyuancao",
        title_zh="草",
        poet_zh="白居易",
        word_en="Gu Yuan Cao",
        sub_en="Bai Juyi - Wild Grass",
        word_zh="草 白居易",
        motif="cloud",
        lines=("离离原上草，", "一岁一枯荣。", "野火烧不尽，", "春风吹又生。"),
        recite_tts="赋得古原草送别，唐代，白居易。离离原上草，一岁一枯荣。野火烧不尽，春风吹又生。",
        meaning_tts="草原上茂盛的小草每年秋天枯萎、春天茂盛，顽强的小草只要春风一吹，又会重新绿油油地长出来。",
        quiz_tts="听诗句找古诗：野火烧不尽，春风吹又生。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_baidicheng",
        title_zh="早发白帝城",
        poet_zh="李白",
        word_en="Zao Fa Bai Di",
        sub_en="Li Bai - Baidi Town",
        word_zh="早发白帝城 李白",
        motif="mountain",
        lines=("朝辞白帝彩云间，", "千里江陵一日还。", "两岸猿声啼不住，", "轻舟已过万重山。"),
        recite_tts="早发白帝城，唐代，李白。朝辞白帝彩云间，千里江陵一日还。两岸猿声啼不住，轻舟已过万重山。",
        meaning_tts="清晨乘着小船离开云雾缭绕的白帝城，伴着两岸小猴子的叫声，轻快的小船飞快驶过重重青山。",
        quiz_tts="听诗句找古诗：两岸猿声啼不住，轻舟已过万重山。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_zengwanglun",
        title_zh="赠汪伦",
        poet_zh="李白",
        word_en="Zeng Wang Lun",
        sub_en="Li Bai - To Wang Lun",
        word_zh="赠汪伦 李白",
        motif="plum",
        lines=("李白乘舟将欲行，", "忽闻岸上踏歌声。", "桃花潭水深千尺，", "不及汪伦送我情。"),
        recite_tts="赠汪伦，唐代，李白。李白乘舟将欲行，忽闻岸上踏歌声。桃花潭水深千尺，不及汪伦送我情。",
        meaning_tts="李白坐船准备出发时，好朋友汪伦在岸上唱歌送别；桃花潭水虽然很深，也比不上朋友之间深厚的情谊。",
        quiz_tts="听诗句找古诗：桃花潭水深千尺，不及汪伦送我情。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_chuidiao",
        title_zh="小儿垂钓",
        poet_zh="胡令能",
        word_en="Xiao Er Chui Diao",
        sub_en="Hu Lingneng - Little Angler",
        word_zh="小儿垂钓 胡令能",
        motif="cloud",
        lines=("蓬头稚子学垂纶，", "侧坐莓苔草映身。", "路人借问遥招手，", "怕得鱼惊不应人。"),
        recite_tts="小儿垂钓，唐代，胡令能。蓬头稚子学垂纶，侧坐莓苔草映身。路人借问遥招手，怕得鱼惊不应人。",
        meaning_tts="一个天真的小孩坐在青草边专心学钓鱼，有路人向他问路，他赶紧摆摆手不敢大声回答，怕把小鱼吓跑。",
        quiz_tts="听诗句找古诗：路人借问遥招手，怕得鱼惊不应人。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_huixiang",
        title_zh="回乡偶书",
        poet_zh="贺知章",
        word_en="Hui Xiang Ou Shu",
        sub_en="He Zhizhang - Coming Home",
        word_zh="回乡偶书 贺知章",
        motif="moon",
        lines=("少小离家老大回，", "乡音无改鬓毛衰。", "儿童相见不相识，", "笑问客从何处来。"),
        recite_tts="回乡偶书，唐代，贺知章。少小离家老大回，乡音无改鬓毛衰。儿童相见不相识，笑问客从何处来。",
        meaning_tts="年轻时离开家乡，老了才回来，家乡话没变，头发却白了；村里的小朋友笑着问：老爷爷您从哪儿来呀？",
        quiz_tts="听诗句找古诗：儿童相见不相识，笑问客从何处来。这是哪一首诗呢？",
    ),
    PoetryCard(
        key="poem_xiangsi",
        title_zh="相思",
        poet_zh="王维",
        word_en="Xiang Si",
        sub_en="Wang Wei - Red Beans",
        word_zh="相思 王维",
        motif="plum",
        lines=("红豆生南国，", "春来发几枝。", "愿君多采撷，", "此物最相思。"),
        recite_tts="相思，唐代，王维。红豆生南国，春来发几枝。愿君多采撷，此物最相思。",
        meaning_tts="圆圆红红的相思豆长在温暖的南方，春天长出好多新枝芽，送给好朋友代表深深的想念和祝福。",
        quiz_tts="听诗句找古诗：红豆生南国，春来发几枝。这是哪一首诗呢？",
    ),
)


def _find_zh_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in ZH_FONT_CANDIDATES:
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _pack_1bit_msb(mask_bool: np.ndarray) -> bytes:
    """Pack HxW boolean array (True = black ink) into MSB-first bytes."""
    _h, w = mask_bool.shape
    assert w % 8 == 0
    packed = np.packbits(mask_bool.astype(np.uint8), axis=1, bitorder="big")
    return packed.tobytes()


def _dilate_cross(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def render_zh_bitmap(text: str, max_w: int, max_h: int = 24) -> tuple[int, bytes]:
    """Rasterize bold CJK label into MSB-first 1-bit bytes."""
    font = _find_zh_font(20)
    probe = Image.new("L", (max_w + 64, max_h + 16), 255)
    draw = ImageDraw.Draw(probe)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])
    for shrink_sz in (17, 14, 12):
        if tw <= max_w:
            break
        font = _find_zh_font(shrink_sz)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])

    img = Image.new("L", (max_w, max_h), 255)
    d2 = ImageDraw.Draw(img)
    y0 = max(0, (max_h - th) // 2) - bbox[1]
    d2.text((-bbox[0], y0), text, fill=0, font=font)
    mask = np.asarray(img) < 145
    xs = np.where(mask.any(axis=0))[0]
    actual_w = int(xs.max()) + 1 if xs.size > 0 else min(max_w, tw)
    actual_w = max(1, min(max_w, actual_w))
    return actual_w, _pack_1bit_msb(mask)


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    dash: int = 4,
    gap: int = 4,
    width: int = 1,
) -> None:
    dx = x1 - x0
    dy = y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 1:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    while pos < dist:
        end = min(dist, pos + dash)
        draw.line(
            [(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)],
            fill=0,
            width=width,
        )
        pos += dash + gap


def _draw_tianzige(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    size: int,
    char: str,
    border_w: int = 2,
) -> None:
    x1 = x0 + size
    y1 = y0 + size
    cx = x0 + size // 2
    cy = y0 + size // 2
    draw.rectangle([x0, y0, x1, y1], outline=0, width=border_w)
    dash = 5 if size >= 90 else 3
    gap = 4 if size >= 90 else 3
    _draw_dashed_line(draw, x0 + 3, cy, x1 - 3, cy, dash=dash, gap=gap, width=1)
    _draw_dashed_line(draw, cx, y0 + 3, cx, y1 - 3, dash=dash, gap=gap, width=1)

    font_sz = int(round(size * 0.72))
    font = _find_zh_font(font_sz)
    bbox = draw.textbbox((0, 0), char, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = cx - tw // 2 - bbox[0]
    ty = cy - th // 2 - bbox[1]
    draw.text((tx, ty), char, fill=0, font=font)


def _render_openmoji_into_box(
    zf: zipfile.ZipFile | None,
    code: str,
    box_w: int,
    box_h: int,
    pad: int,
) -> np.ndarray | None:
    if zf is None or not code or code.startswith("vector:"):
        return None
    svg_name = f"{code}.svg"
    if svg_name not in zf.namelist():
        return None
    try:
        import fitz  # PyMuPDF SVG rasterizer
    except ImportError:
        return None

    svg_bytes = zf.read(svg_name)
    doc = fitz.open(stream=svg_bytes, filetype="svg")
    pix = doc[0].get_pixmap(matrix=fitz.Matrix(6, 6), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n >= 3:
        gray = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]).astype(np.uint8)
    else:
        gray = arr[:, :, 0]
    ys, xs = np.where(gray < 235)
    if ys.size == 0:
        return None
    y0 = max(0, int(ys.min()) - 4)
    y1 = min(gray.shape[0], int(ys.max()) + 5)
    x0 = max(0, int(xs.min()) - 4)
    x1 = min(gray.shape[1], int(xs.max()) + 5)
    crop = Image.fromarray(gray[y0:y1, x0:x1], mode="L")

    avail_w = max(8, box_w - 2 * pad)
    avail_h = max(8, box_h - 2 * pad)
    scale = min(avail_w / crop.width, avail_h / crop.height)
    nw = max(1, int(round(crop.width * scale)))
    nh = max(1, int(round(crop.height * scale)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("L", (box_w, box_h), 255)
    canvas.paste(resized, ((box_w - nw) // 2, (box_h - nh) // 2))
    mask = np.asarray(canvas) < 208
    if float(mask.mean()) < 0.12:
        mask = _dilate_cross(mask)
    return mask


def _draw_vector_pictogram(kind: str, box_w: int, box_h: int) -> np.ndarray:
    """Crisp pure-Pillow 1-bit pictogram fallback for all 30 Hanzi characters."""
    img = Image.new("L", (box_w, box_h), 255)
    d = ImageDraw.Draw(img)
    cx, cy = box_w / 2.0, box_h / 2.0
    r = min(box_w, box_h) * 0.36
    sw = 3 if box_w >= 72 else 2

    if kind == "sun":
        cr = r * 0.52
        d.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=0)
        for k in range(8):
            ang = math.radians(k * 45)
            d.line(
                [
                    (cx + r * 0.68 * math.cos(ang), cy + r * 0.68 * math.sin(ang)),
                    (cx + r * 1.05 * math.cos(ang), cy + r * 1.05 * math.sin(ang)),
                ],
                fill=0,
                width=sw,
            )
    elif kind == "moon":
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)
        d.ellipse([cx - r * 0.35, cy - r * 0.92, cx + r * 1.25, cy + r * 0.72], fill=255)
    elif kind == "mountain":
        base_y = cy + r * 0.75
        d.polygon([(cx - r * 1.1, base_y), (cx - r * 0.45, cy - r * 0.35), (cx + r * 0.15, base_y)], fill=0)
        d.polygon([(cx - r * 0.45, base_y), (cx + r * 0.12, cy - r * 0.95), (cx + r * 0.75, base_y)], fill=0)
        d.polygon([(cx + r * 0.2, base_y), (cx + r * 0.7, cy - r * 0.25), (cx + r * 1.1, base_y)], fill=0)
    elif kind == "water":
        for row in (-0.55, 0.0, 0.55):
            yy = cy + r * row
            pts = []
            for step in range(9):
                t = step / 8.0
                px = cx - r + t * 2 * r
                py = yy + math.sin(t * 2 * math.pi) * (r * 0.20)
                pts.append((px, py))
            d.line(pts, fill=0, width=sw + 1)
    elif kind == "fire":
        d.polygon(
            [
                (cx, cy - r * 1.05),
                (cx + r * 0.72, cy + r * 0.15),
                (cx + r * 0.45, cy + r * 0.90),
                (cx - r * 0.45, cy + r * 0.90),
                (cx - r * 0.72, cy + r * 0.15),
            ],
            fill=0,
        )
        d.ellipse([cx - r * 0.28, cy + r * 0.05, cx + r * 0.28, cy + r * 0.75], fill=255)
    elif kind == "cloud":
        d.ellipse([cx - r * 0.95, cy - r * 0.20, cx - r * 0.05, cy + r * 0.65], fill=0)
        d.ellipse([cx - r * 0.48, cy - r * 0.70, cx + r * 0.48, cy + r * 0.45], fill=0)
        d.ellipse([cx + r * 0.05, cy - r * 0.28, cx + r * 0.95, cy + r * 0.65], fill=0)
        d.rectangle([cx - r * 0.55, cy + r * 0.15, cx + r * 0.55, cy + r * 0.65], fill=0)
    elif kind == "rain":
        top_cy = cy - r * 0.35
        cr = r * 0.75
        d.ellipse([cx - cr * 0.95, top_cy - cr * 0.3, cx - cr * 0.05, top_cy + cr * 0.55], fill=0)
        d.ellipse([cx - cr * 0.45, top_cy - cr * 0.72, cx + cr * 0.45, top_cy + cr * 0.45], fill=0)
        d.ellipse([cx + cr * 0.05, top_cy - cr * 0.3, cx + cr * 0.95, top_cy + cr * 0.55], fill=0)
        for dx in (-0.55, 0.0, 0.55):
            d.line([(cx + r * dx, cy + r * 0.25), (cx + r * dx - r * 0.18, cy + r * 0.85)], fill=0, width=sw)
    elif kind == "wind":
        for dy, length in ((-0.45, 0.95), (0.0, 1.05), (0.45, 0.80)):
            yy = cy + r * dy
            d.line([(cx - r * 0.95, yy), (cx + r * length * 0.65, yy)], fill=0, width=sw)
            d.arc(
                [cx + r * length * 0.35, yy - r * 0.28, cx + r * length * 0.95, yy + r * 0.18],
                start=200,
                end=90,
                fill=0,
                width=sw,
            )
    elif kind == "stone":
        d.polygon(
            [
                (cx - r * 0.95, cy + r * 0.65),
                (cx - r * 0.72, cy - r * 0.45),
                (cx + r * 0.05, cy - r * 0.78),
                (cx + r * 0.85, cy - r * 0.20),
                (cx + r * 0.95, cy + r * 0.65),
            ],
            fill=0,
        )
        d.line([(cx - r * 0.3, cy - r * 0.35), (cx + r * 0.2, cy + r * 0.25)], fill=255, width=sw)
    elif kind == "field":
        s = r * 0.88
        d.rectangle([cx - s, cy - s, cx + s, cy + s], outline=0, width=sw + 1)
        d.line([(cx, cy - s), (cx, cy + s)], fill=0, width=sw)
        d.line([(cx - s, cy), (cx + s, cy)], fill=0, width=sw)
        # Tiny seedling lines inside quadrants
        for qx in (-0.45, 0.45):
            for qy in (-0.45, 0.45):
                d.line([(cx + s * qx - 3, cy + s * qy + 3), (cx + s * qx + 3, cy + s * qy - 3)], fill=0, width=2)
    elif kind == "tree":
        d.ellipse([cx - r * 0.85, cy - r * 0.95, cx + r * 0.85, cy + r * 0.25], fill=0)
        d.rectangle([cx - r * 0.20, cy + r * 0.10, cx + r * 0.20, cy + r * 0.95], fill=0)
    elif kind == "grain":
        d.line([(cx, cy + r * 0.95), (cx, cy - r * 0.65)], fill=0, width=sw + 1)
        d.arc([cx - r * 0.1, cy - r * 0.95, cx + r * 0.9, cy - r * 0.05], start=180, end=350, fill=0, width=sw + 1)
        for k in range(3):
            yy = cy - r * 0.45 + k * r * 0.35
            d.ellipse([cx - r * 0.55, yy, cx - r * 0.08, yy + r * 0.24], fill=0)
            d.ellipse([cx + r * 0.08, yy, cx + r * 0.55, yy + r * 0.24], fill=0)
    elif kind == "bamboo":
        for bx in (-0.36, 0.36):
            x = cx + r * bx
            d.line([(x, cy - r * 0.92), (x, cy + r * 0.92)], fill=0, width=sw + 2)
            for ny in (-0.35, 0.25):
                d.line([(x - r * 0.18, cy + r * ny), (x + r * 0.18, cy + r * ny)], fill=0, width=sw)
        d.polygon([(cx + r * 0.38, cy - r * 0.45), (cx + r * 0.95, cy - r * 0.72), (cx + r * 0.68, cy - r * 0.20)], fill=0)
    elif kind == "flower":
        pr = r * 0.38
        for k in range(5):
            ang = math.radians(-90 + k * 72)
            px = cx + r * 0.52 * math.cos(ang)
            py = cy + r * 0.52 * math.sin(ang)
            d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=0)
        ir = r * 0.26
        d.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=255, outline=0, width=2)
    elif kind == "bird":
        d.ellipse([cx - r * 0.75, cy - r * 0.25, cx + r * 0.55, cy + r * 0.65], fill=0)
        d.ellipse([cx + r * 0.15, cy - r * 0.78, cx + r * 0.78, cy - r * 0.15], fill=0)
        d.polygon([(cx + r * 0.72, cy - r * 0.52), (cx + r * 1.08, cy - r * 0.40), (cx + r * 0.72, cy - r * 0.28)], fill=0)
        d.polygon([(cx - r * 0.65, cy + r * 0.10), (cx - r * 1.08, cy - r * 0.20), (cx - r * 0.95, cy + r * 0.35)], fill=0)
        d.ellipse([cx + r * 0.42, cy - r * 0.58, cx + r * 0.56, cy - r * 0.44], fill=255)
    elif kind == "fish":
        d.ellipse([cx - r * 0.55, cy - r * 0.52, cx + r * 0.92, cy + r * 0.52], fill=0)
        d.polygon([(cx - r * 0.45, cy), (cx - r * 1.02, cy - r * 0.55), (cx - r * 1.02, cy + r * 0.55)], fill=0)
        d.ellipse([cx + r * 0.45, cy - r * 0.18, cx + r * 0.62, cy - r * 0.01], fill=255)
    elif kind == "bug":
        for idx, dx in enumerate((-0.62, -0.20, 0.22, 0.62)):
            sr = r * (0.28 if idx < 3 else 0.32)
            yy = cy + (r * 0.12 if idx % 2 == 0 else -r * 0.08)
            d.ellipse([cx + r * dx - sr, yy - sr, cx + r * dx + sr, yy + sr], fill=0)
        d.line([(cx + r * 0.72, cy - r * 0.32), (cx + r * 0.95, cy - r * 0.72)], fill=0, width=sw)
        d.line([(cx + r * 0.55, cy - r * 0.35), (cx + r * 0.62, cy - r * 0.78)], fill=0, width=sw)
    elif kind == "horse":
        d.rounded_rectangle([cx - r * 0.65, cy - r * 0.25, cx + r * 0.55, cy + r * 0.32], radius=6, fill=0)
        d.polygon([(cx + r * 0.25, cy - r * 0.20), (cx + r * 0.65, cy - r * 0.85), (cx + r * 0.95, cy - r * 0.55), (cx + r * 0.58, cy + r * 0.05)], fill=0)
        for lx in (-0.52, -0.22, 0.18, 0.44):
            d.line([(cx + r * lx, cy + r * 0.25), (cx + r * lx, cy + r * 0.90)], fill=0, width=sw + 1)
    elif kind == "ox":
        d.ellipse([cx - r * 0.55, cy - r * 0.35, cx + r * 0.55, cy + r * 0.75], fill=0)
        d.arc([cx - r * 0.95, cy - r * 0.95, cx + r * 0.95, cy + r * 0.05], start=15, end=165, fill=0, width=sw + 2)
        d.ellipse([cx - r * 0.25, cy + r * 0.05, cx - r * 0.10, cy + r * 0.20], fill=255)
        d.ellipse([cx + r * 0.10, cy + r * 0.05, cx + r * 0.25, cy + r * 0.20], fill=255)
    elif kind == "sheep":
        for dx, dy in ((-0.5, 0.0), (0.0, -0.35), (0.5, 0.0), (-0.3, 0.4), (0.3, 0.4)):
            d.ellipse([cx + r * dx - r * 0.42, cy + r * dy - r * 0.42, cx + r * dx + r * 0.42, cy + r * dy + r * 0.42], fill=0)
        d.ellipse([cx - r * 0.30, cy - r * 0.12, cx + r * 0.30, cy + r * 0.50], fill=255, outline=0, width=2)
    elif kind == "person":
        hr = r * 0.28
        d.ellipse([cx - hr, cy - r * 0.95, cx + hr, cy - r * 0.95 + 2 * hr], fill=0)
        d.line([(cx, cy - r * 0.38), (cx, cy + r * 0.25)], fill=0, width=sw + 2)
        d.line([(cx - r * 0.55, cy - r * 0.12), (cx + r * 0.55, cy - r * 0.12)], fill=0, width=sw + 1)
        d.line([(cx, cy + r * 0.22), (cx - r * 0.48, cy + r * 0.92)], fill=0, width=sw + 2)
        d.line([(cx, cy + r * 0.22), (cx + r * 0.48, cy + r * 0.92)], fill=0, width=sw + 2)
    elif kind == "mouth":
        d.ellipse([cx - r * 0.90, cy - r * 0.52, cx + r * 0.90, cy + r * 0.52], outline=0, width=sw + 2)
        d.arc([cx - r * 0.55, cy - r * 0.25, cx + r * 0.55, cy + r * 0.32], start=10, end=170, fill=0, width=sw)
    elif kind == "eye":
        d.arc([cx - r, cy - r * 0.65, cx + r, cy + r * 0.65], start=195, end=345, fill=0, width=sw + 1)
        d.arc([cx - r, cy - r * 0.65, cx + r, cy + r * 0.65], start=15, end=165, fill=0, width=sw + 1)
        ir = r * 0.38
        d.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=0)
        d.ellipse([cx - ir * 0.35, cy - ir * 0.35, cx + ir * 0.15, cy + ir * 0.15], fill=255)
    elif kind == "ear":
        d.arc([cx - r * 0.58, cy - r * 0.85, cx + r * 0.65, cy + r * 0.85], start=230, end=120, fill=0, width=sw + 2)
        d.arc([cx - r * 0.25, cy - r * 0.48, cx + r * 0.38, cy + r * 0.42], start=240, end=110, fill=0, width=sw)
    elif kind == "hand":
        d.rounded_rectangle([cx - r * 0.52, cy - r * 0.08, cx + r * 0.52, cy + r * 0.82], radius=8, fill=0)
        for fx, fh in ((-0.44, 0.72), (-0.16, 0.92), (0.14, 0.90), (0.42, 0.70)):
            d.line([(cx + r * fx, cy), (cx + r * fx, cy - r * fh)], fill=0, width=sw + 2)
        d.line([(cx - r * 0.48, cy + r * 0.35), (cx - r * 0.88, cy + r * 0.05)], fill=0, width=sw + 2)
    elif kind == "foot":
        d.ellipse([cx - r * 0.45, cy - r * 0.45, cx + r * 0.45, cy + r * 0.88], fill=0)
        for idx, dx in enumerate((-0.45, -0.22, 0.0, 0.22, 0.42)):
            tr = r * (0.16 if idx == 0 else 0.12)
            d.ellipse([cx + r * dx - tr, cy - r * 0.78 - tr, cx + r * dx + tr, cy - r * 0.78 + tr], fill=0)
    elif kind == "heart":
        hr = r * 0.52
        d.ellipse([cx - hr * 1.75, cy - hr * 1.25, cx + hr * 0.15, cy + hr * 0.65], fill=0)
        d.ellipse([cx - hr * 0.15, cy - hr * 1.25, cx + hr * 1.75, cy + hr * 0.65], fill=0)
        d.polygon([(cx - hr * 1.65, cy + hr * 0.05), (cx + hr * 1.65, cy + hr * 0.05), (cx, cy + hr * 1.85)], fill=0)
    elif kind == "door":
        d.rectangle([cx - r * 0.78, cy - r * 0.92, cx + r * 0.78, cy + r * 0.92], outline=0, width=sw + 1)
        d.line([(cx, cy - r * 0.92), (cx, cy + r * 0.92)], fill=0, width=sw)
        d.ellipse([cx - r * 0.28, cy - r * 0.08, cx - r * 0.12, cy + r * 0.08], fill=0)
        d.ellipse([cx + r * 0.12, cy - r * 0.08, cx + r * 0.28, cy + r * 0.08], fill=0)
    elif kind == "cart":
        d.rounded_rectangle([cx - r * 0.92, cy - r * 0.35, cx + r * 0.92, cy + r * 0.35], radius=6, fill=0)
        d.polygon([(cx - r * 0.55, cy - r * 0.35), (cx - r * 0.30, cy - r * 0.78), (cx + r * 0.35, cy - r * 0.78), (cx + r * 0.60, cy - r * 0.35)], fill=0)
        wr = r * 0.28
        for wx in (-0.52, 0.52):
            d.ellipse([cx + r * wx - wr, cy + r * 0.32 - wr, cx + r * wx + wr, cy + r * 0.32 + wr], fill=0, outline=255, width=2)
    elif kind == "boat":
        d.polygon([(cx - r * 0.98, cy + r * 0.25), (cx + r * 0.98, cy + r * 0.25), (cx + r * 0.68, cy + r * 0.78), (cx - r * 0.68, cy + r * 0.78)], fill=0)
        d.line([(cx, cy + r * 0.25), (cx, cy - r * 0.88)], fill=0, width=sw)
        d.polygon([(cx + 2, cy - r * 0.82), (cx + r * 0.78, cy + r * 0.12), (cx + 2, cy + r * 0.12)], fill=0)
    else:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=0, width=sw + 1)

    return np.asarray(img) < 180


def _render_hanzi_canvas(
    char: str,
    openmoji_code: str,
    vector_kind: str,
    width: int,
    height: int,
    openmoji_zf: zipfile.ZipFile | None,
) -> bytes:
    is_hero = width >= 200
    img = Image.new("L", (width, height), 255)
    d = ImageDraw.Draw(img)

    if is_hero:
        # Subtle decorative outer corner brackets
        d.rectangle([4, 4, width - 5, height - 5], outline=0, width=1)
        tz_size = 118
        tz_x = 14
        tz_y = (height - tz_size) // 2
        _draw_tianzige(d, tz_x, tz_y, tz_size, char, border_w=2)
        icon_x = tz_x + tz_size + 10
        icon_w = width - icon_x - 10
        icon_y = 28
        icon_h = height - 56
        pad = 6
    else:
        d.rectangle([2, 2, width - 3, height - 3], outline=0, width=1)
        tz_size = 72
        tz_x = 8
        tz_y = (height - tz_size) // 2
        _draw_tianzige(d, tz_x, tz_y, tz_size, char, border_w=2)
        icon_x = tz_x + tz_size + 6
        icon_w = width - icon_x - 6
        icon_y = 16
        icon_h = height - 32
        pad = 3

    mask = np.asarray(img) < 160
    icon_mask = _render_openmoji_into_box(openmoji_zf, openmoji_code, icon_w, icon_h, pad=pad)
    if icon_mask is None:
        icon_mask = _draw_vector_pictogram(vector_kind, icon_w, icon_h)
    mask[icon_y : icon_y + icon_h, icon_x : icon_x + icon_w] |= icon_mask
    return _pack_1bit_msb(mask)


def render_hanzi_art(card: HanziCard, openmoji_zf: zipfile.ZipFile | None) -> tuple[bytes, bytes]:
    hero = _render_hanzi_canvas(card.char, card.openmoji, card.vector_kind, HERO_W, HERO_H, openmoji_zf)
    card_bits = _render_hanzi_canvas(card.char, card.openmoji, card.vector_kind, CARD_W, CARD_H, openmoji_zf)
    return hero, card_bits


def render_hanzi_cover(openmoji_zf: zipfile.ZipFile | None) -> tuple[bytes, bytes]:
    hero = _render_hanzi_canvas("字", "2600", "sun", HERO_W, HERO_H, openmoji_zf)
    card_bits = _render_hanzi_canvas("字", "2600", "sun", CARD_W, CARD_H, openmoji_zf)
    return hero, card_bits


def _draw_poetry_corner_motif(d: ImageDraw.ImageDraw, motif: str, width: int, height: int) -> None:
    is_hero = width >= 200
    if motif == "moon":
        mr = 13 if is_hero else 8
        mx = width - (26 if is_hero else 17)
        my = 24 if is_hero else 16
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=0)
        d.ellipse([mx - mr * 0.25, my - mr * 0.95, mx + mr * 1.25, my + mr * 0.65], fill=255)
        # Subtle ripple lines at bottom-left
        by = height - (17 if is_hero else 12)
        bx0 = 16 if is_hero else 10
        d.line([(bx0, by), (bx0 + (28 if is_hero else 16), by)], fill=0, width=1)
        d.line([(bx0 + 6, by + 4), (bx0 + (24 if is_hero else 14), by + 4)], fill=0, width=1)
    elif motif == "mountain":
        by = height - (11 if is_hero else 8)
        scale = 1.0 if is_hero else 0.58
        bx = 14 if is_hero else 9
        d.polygon([(bx, by), (bx + 14 * scale, by - 16 * scale), (bx + 28 * scale, by)], fill=0)
        d.polygon([(bx + 18 * scale, by), (bx + 30 * scale, by - 11 * scale), (bx + 42 * scale, by)], fill=0)
        rx = width - (14 if is_hero else 9)
        d.polygon([(rx, by), (rx - 14 * scale, by - 14 * scale), (rx - 28 * scale, by)], fill=0)
    elif motif == "plum":
        # Stylized plum blossom petals in top-right and bottom-left corners
        spots = [(width - 22, 22), (22, height - 22)] if is_hero else [(width - 15, 15)]
        pr = 4 if is_hero else 3
        rad = 6 if is_hero else 4
        for cx, cy in spots:
            for k in range(5):
                ang = math.radians(-90 + k * 72)
                px = cx + rad * math.cos(ang)
                py = cy + rad * math.sin(ang)
                d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=0)
            d.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=255)
    else:  # cloud
        scale = 1.0 if is_hero else 0.62
        cx0 = 18 if is_hero else 11
        cy0 = 22 if is_hero else 15
        d.arc([cx0, cy0 - 6 * scale, cx0 + 14 * scale, cy0 + 6 * scale], start=180, end=360, fill=0, width=2)
        d.arc([cx0 + 10 * scale, cy0 - 9 * scale, cx0 + 26 * scale, cy0 + 6 * scale], start=180, end=360, fill=0, width=2)
        d.line([(cx0, cy0 + 1), (cx0 + 26 * scale, cy0 + 1)], fill=0, width=2)
        rx = width - (42 if is_hero else 26)
        ry = height - (18 if is_hero else 12)
        d.arc([rx, ry - 6 * scale, rx + 14 * scale, ry + 6 * scale], start=180, end=360, fill=0, width=2)
        d.arc([rx + 10 * scale, ry - 8 * scale, rx + 24 * scale, ry + 6 * scale], start=180, end=360, fill=0, width=2)
        d.line([(rx, ry + 1), (rx + 24 * scale, ry + 1)], fill=0, width=2)


def _draw_ink_frame(d: ImageDraw.ImageDraw, width: int, height: int) -> None:
    is_hero = width >= 200
    if is_hero:
        d.rectangle([4, 4, width - 5, height - 5], outline=0, width=2)
        d.rectangle([9, 9, width - 10, height - 10], outline=0, width=1)
        # Classical scroll corner ticks
        for x, y in ((9, 9), (width - 15, 9), (9, height - 15), (width - 15, height - 15)):
            d.rectangle([x, y, x + 5, y + 5], outline=0, width=1)
    else:
        d.rectangle([3, 3, width - 4, height - 4], outline=0, width=2)
        d.rectangle([7, 7, width - 8, height - 8], outline=0, width=1)


def _draw_centered_cjk(
    d: ImageDraw.ImageDraw,
    text: str,
    cx: int,
    cy: int,
    max_w: int,
    pref_size: int,
    min_size: int = 12,
) -> int:
    size = pref_size
    font = _find_zh_font(size)
    bbox = d.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    while tw > max_w and size > min_size:
        size -= 1
        font = _find_zh_font(size)
        bbox = d.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    d.text((cx - tw // 2 - bbox[0], cy - th // 2 - bbox[1]), text, fill=0, font=font)
    return th


def render_poetry_art(card: PoetryCard) -> tuple[bytes, bytes]:
    # Hero (240x192): traditional ink frame + title/poet header + crisp centered poem lines
    hero_img = Image.new("L", (HERO_W, HERO_H), 255)
    hd = ImageDraw.Draw(hero_img)
    _draw_ink_frame(hd, HERO_W, HERO_H)
    _draw_poetry_corner_motif(hd, card.motif, HERO_W, HERO_H)

    header_text = f"{card.title_zh}  {card.poet_zh}"
    _draw_centered_cjk(hd, header_text, HERO_W // 2, 27, max_w=HERO_W - 60, pref_size=16, min_size=12)
    hd.line([(36, 42), (HERO_W - 36, 42)], fill=0, width=1)

    max_chars = max(len(line) for line in card.lines)
    line_font_sz = 23 if max_chars <= 6 else 19
    body_top = 56
    body_bottom = HERO_H - 24
    n_lines = len(card.lines)
    step = (body_bottom - body_top) / max(1, n_lines)
    for idx, line in enumerate(card.lines):
        ly = int(round(body_top + (idx + 0.5) * step))
        _draw_centered_cjk(hd, line, HERO_W // 2, ly, max_w=HERO_W - 36, pref_size=line_font_sz, min_size=13)

    hero_bits = _pack_1bit_msb(np.asarray(hero_img) < 155)

    # Card (144x112): ink frame + bold title + poet + motif
    card_img = Image.new("L", (CARD_W, CARD_H), 255)
    cd = ImageDraw.Draw(card_img)
    _draw_ink_frame(cd, CARD_W, CARD_H)
    _draw_poetry_corner_motif(cd, card.motif, CARD_W, CARD_H)
    _draw_centered_cjk(cd, card.title_zh, CARD_W // 2, 42, max_w=CARD_W - 24, pref_size=22, min_size=14)
    cd.line([(34, 62), (CARD_W - 34, 62)], fill=0, width=1)
    _draw_centered_cjk(cd, card.poet_zh, CARD_W // 2, 78, max_w=CARD_W - 30, pref_size=15, min_size=12)

    card_bits = _pack_1bit_msb(np.asarray(card_img) < 155)
    return hero_bits, card_bits


def render_poetry_cover() -> tuple[bytes, bytes]:
    def _make(width: int, height: int) -> bytes:
        is_hero = width >= 200
        img = Image.new("L", (width, height), 255)
        d = ImageDraw.Draw(img)
        _draw_ink_frame(d, width, height)
        _draw_poetry_corner_motif(d, "moon", width, height)
        _draw_poetry_corner_motif(d, "mountain", width, height)
        r = 52 if is_hero else 30
        cx, cy = width // 2, height // 2
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=0, width=3 if is_hero else 2)
        _draw_centered_cjk(d, "唐诗", cx, cy, max_w=int(r * 1.7), pref_size=40 if is_hero else 22, min_size=14)
        return _pack_1bit_msb(np.asarray(img) < 155)

    return _make(HERO_W, HERO_H), _make(CARD_W, CARD_H)


def synthesize_offline_chime_pcm16(seed_text: str, duration_s: float = 0.22) -> bytes:
    """Generate a clean gentle C-major pentatonic chime as 24 kHz mono PCM16."""
    notes = (523.25, 587.33, 659.25, 783.99, 880.00, 1046.50)
    digest = hashlib.sha1(seed_text.encode("utf-8")).digest()
    f1 = notes[digest[0] % len(notes)]
    f2 = notes[(digest[1] % len(notes))]
    n = max(240, int(round(SAMPLE_RATE * duration_s)))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    half = n // 2
    env1 = np.exp(-t * 10.0) * np.minimum(1.0, t / 0.01)
    wave1 = np.sin(2.0 * math.pi * f1 * t) * 0.55 + np.sin(2.0 * math.pi * (f1 * 2.0) * t) * 0.12
    t2 = np.maximum(0.0, t - (half / SAMPLE_RATE))
    env2 = np.where(t >= half / SAMPLE_RATE, np.exp(-t2 * 11.0) * np.minimum(1.0, t2 / 0.01), 0.0)
    wave2 = np.sin(2.0 * math.pi * f2 * t2) * 0.50
    sig = (wave1 * env1 + wave2 * env2) * 14000.0
    pcm = np.clip(np.round(sig), -32767, 32767).astype("<i2")
    return pcm.tobytes()


def trim_silence_pcm16(pcm: bytes, threshold: int = 320, pad_ms: int = 35, rate: int = SAMPLE_RATE) -> bytes:
    n = len(pcm) // 2
    if n < 200:
        return pcm
    arr = np.frombuffer(pcm[: n * 2], dtype=np.int16)
    active = np.where(np.abs(arr) >= threshold)[0]
    if active.size == 0:
        return pcm[: min(len(pcm), rate // 2)]
    pad = int(rate * pad_ms / 1000)
    s0 = max(0, int(active[0]) - pad)
    s1 = min(n, int(active[-1]) + 1 + pad)
    return arr[s0:s1].tobytes()


async def synthesize_mandarin_clips(
    jobs: Sequence[tuple[str, str]],
    cache_dir: Path,
    *,
    offline: bool = False,
    concurrency: int = 12,
) -> tuple[dict[tuple[str, str], bytes], int]:
    """Synthesize unique (style, text) clips to 24 kHz mono PCM16.

    Returns (pcm_map, fallback_count). Never raises on individual TTS failures.
    """
    unique_jobs = list(dict.fromkeys(jobs))
    results: dict[tuple[str, str], bytes] = {}
    if offline:
        for style, text in unique_jobs:
            results[(style, text)] = synthesize_offline_chime_pcm16(f"{style}|{text}")
        return results, 0

    from tools.build_v10_media_bundle import _decode_mp3_bytes_to_pcm16_24k

    try:
        import edge_tts
    except ImportError as exc:
        print(f"[warn] edge_tts unavailable ({exc}); falling back to offline chimes.", flush=True)
        for style, text in unique_jobs:
            results[(style, text)] = synthesize_offline_chime_pcm16(f"{style}|{text}")
        return results, len(unique_jobs)

    cache_dir.mkdir(parents=True, exist_ok=True)
    pending: list[tuple[str, str, Path]] = []
    for style, text in unique_jobs:
        key = hashlib.sha1(f"{style}|v1|{text}".encode("utf-8")).hexdigest()[:16]
        p = cache_dir / f"{style}_{key}.pcm"
        if p.is_file() and p.stat().st_size >= 400:
            results[(style, text)] = p.read_bytes()
        else:
            pending.append((style, text, p))

    print(
        f"Mandarin TTS clips: {len(unique_jobs)} unique ({len(results)} cached, {len(pending)} to synthesize)...",
        flush=True,
    )
    if not pending:
        return results, 0

    sem = asyncio.Semaphore(concurrency)
    done_count = 0
    fallback_count = 0

    async def _one(style: str, text: str, dst: Path) -> None:
        nonlocal done_count, fallback_count
        voices = ("zh-CN-XiaoyiNeural", "zh-CN-XiaoshuangNeural")
        rate = "-10%" if style == "poem" else "-5%"
        last_err: Exception | None = None
        async with sem:
            for attempt in range(5):
                voice = voices[0] if attempt < 3 else voices[1]
                try:
                    comm = edge_tts.Communicate(text, voice, rate=rate)
                    chunks: list[bytes] = []
                    async for msg in comm.stream():
                        if msg.get("type") == "audio" and msg.get("data"):
                            chunks.append(msg["data"])
                    mp3 = b"".join(chunks)
                    if not mp3:
                        raise RuntimeError("Empty audio stream")
                    pcm = trim_silence_pcm16(_decode_mp3_bytes_to_pcm16_24k(mp3))
                    dst.write_bytes(pcm)
                    results[(style, text)] = pcm
                    done_count += 1
                    if done_count % 25 == 0 or done_count == len(pending):
                        print(f"  Synthesized {done_count}/{len(pending)} clips...", flush=True)
                    return
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(0.5 * (attempt + 1))

        # Graceful fallback so build never aborts halfway
        print(f"  [warn] TTS fallback for ({style}, {text[:24]!r}): {last_err}", flush=True)
        results[(style, text)] = synthesize_offline_chime_pcm16(f"{style}|{text}")
        fallback_count += 1
        done_count += 1

    await asyncio.gather(*(_one(s, t, p) for s, t, p in pending))
    return results, fallback_count


def _validate_ascii_limit(value: str, max_bytes: int, label: str, errors: list[str]) -> None:
    try:
        raw = value.encode("ascii")
    except UnicodeEncodeError:
        errors.append(f"{label} is not pure ASCII: {value!r}")
        return
    if not raw or len(raw) > max_bytes:
        errors.append(f"{label} byte length {len(raw)} not in 1..{max_bytes}: {value!r}")


def validate_datasets() -> list[str]:
    """Validate counts, unique keys, pure-ASCII limits, and no U+00B7 characters."""
    errors: list[str] = []
    if len(HANZI_CARDS) != 30:
        errors.append(f"Expected 30 Hanzi cards, got {len(HANZI_CARDS)}")
    if len(POETRY_CARDS) != 20:
        errors.append(f"Expected 20 Poetry cards, got {len(POETRY_CARDS)}")

    seen_hanzi_keys: set[str] = set()
    seen_hanzi_chars: set[str] = set()
    for idx, c in enumerate(HANZI_CARDS):
        if c.key in seen_hanzi_keys:
            errors.append(f"Duplicate Hanzi key: {c.key}")
        seen_hanzi_keys.add(c.key)
        if c.char in seen_hanzi_chars:
            errors.append(f"Duplicate Hanzi char: {c.char}")
        seen_hanzi_chars.add(c.char)
        _validate_ascii_limit(c.word_en, 23, f"hanzi[{idx}].word_en", errors)
        _validate_ascii_limit(c.sub_en, 39, f"hanzi[{idx}].sub_en", errors)
        for field_val in (c.key, c.char, c.word_en, c.sub_en, c.word_zh, c.en_tts, c.zh_tts, c.quiz_tts):
            if "\u00b7" in field_val:
                errors.append(f"Forbidden U+00B7 found in hanzi[{idx}]: {field_val!r}")

    seen_poetry_keys: set[str] = set()
    seen_poetry_titles: set[str] = set()
    for idx, p in enumerate(POETRY_CARDS):
        if p.key in seen_poetry_keys:
            errors.append(f"Duplicate Poetry key: {p.key}")
        seen_poetry_keys.add(p.key)
        if p.title_zh in seen_poetry_titles:
            errors.append(f"Duplicate Poetry title: {p.title_zh}")
        seen_poetry_titles.add(p.title_zh)
        if not 2 <= len(p.lines) <= 4:
            errors.append(f"poetry[{idx}] expected 2..4 display lines, got {len(p.lines)}")
        _validate_ascii_limit(p.word_en, 23, f"poetry[{idx}].word_en", errors)
        _validate_ascii_limit(p.sub_en, 39, f"poetry[{idx}].sub_en", errors)
        for field_val in (
            p.key,
            p.title_zh,
            p.poet_zh,
            p.word_en,
            p.sub_en,
            p.word_zh,
            p.recite_tts,
            p.meaning_tts,
            p.quiz_tts,
            *p.lines,
        ):
            if "\u00b7" in field_val:
                errors.append(f"Forbidden U+00B7 found in poetry[{idx}]: {field_val!r}")

    _validate_ascii_limit(HANZI_SLUG, 23, "HANZI_SLUG", errors)
    _validate_ascii_limit(HANZI_TITLE_EN, 23, "HANZI_TITLE_EN", errors)
    _validate_ascii_limit(POETRY_SLUG, 23, "POETRY_SLUG", errors)
    _validate_ascii_limit(POETRY_TITLE_EN, 23, "POETRY_TITLE_EN", errors)
    return errors


def _collect_all_tts_jobs() -> list[tuple[str, str]]:
    jobs: list[tuple[str, str]] = [("hanzi", HANZI_INTRO_TEXT)]
    for _k, text in HANZI_CUES:
        jobs.append(("hanzi", text))
    for c in HANZI_CARDS:
        jobs.append(("hanzi", c.en_tts))
        jobs.append(("hanzi", c.zh_tts))
        jobs.append(("hanzi", c.quiz_tts))

    jobs.append(("hanzi", POETRY_INTRO_TEXT))
    for _k, text in POETRY_CUES:
        jobs.append(("hanzi", text))
    for p in POETRY_CARDS:
        jobs.append(("poem", p.recite_tts))
        jobs.append(("hanzi", p.meaning_tts))
        jobs.append(("poem", p.quiz_tts))
    return jobs


def build_hanzi_pack_bytes(
    pcm_map: dict[tuple[str, str], bytes],
    openmoji_zf: zipfile.ZipFile | None,
) -> bytes:
    title_zh_w, title_zh_bits = render_zh_bitmap(HANZI_TITLE_ZH, TITLE_ZH_W, TITLE_ZH_H)
    cover_hero, cover_card = render_hanzi_cover(openmoji_zf)
    cue_pcms = [pcm_map[("hanzi", text)] for _, text in HANZI_CUES]

    word_inputs: list[KepWordInput] = []
    for c in HANZI_CARDS:
        hero_bits, card_bits = render_hanzi_art(c, openmoji_zf)
        zh_w, zh_bits = render_zh_bitmap(c.word_zh, WORD_ZH_W, WORD_ZH_H)
        word_inputs.append(
            KepWordInput(
                word_en=c.word_en,
                sub_en=c.sub_en,
                zh_w=zh_w,
                hero_bits=hero_bits,
                card_bits=card_bits,
                zh_bits=zh_bits,
                en_pcm16=pcm_map[("hanzi", c.en_tts)],
                zh_pcm16=pcm_map[("hanzi", c.zh_tts)],
                quiz_pcm16=pcm_map[("hanzi", c.quiz_tts)],
            )
        )

    kep_bytes = build_kep_pack(
        category_order=HANZI_CATEGORY_ORDER,
        slug=HANZI_SLUG,
        title_en=HANZI_TITLE_EN,
        title_zh_w=title_zh_w,
        title_zh_bits=title_zh_bits,
        cover_hero_bits=cover_hero,
        cover_card_bits=cover_card,
        intro_pcm16=pcm_map[("hanzi", HANZI_INTRO_TEXT)],
        cue_pcm16s=cue_pcms,
        words=word_inputs,
        audio_codec=CODEC_IMA_ADPCM,
        revision=1,
    )
    parsed = parse_kep_pack(kep_bytes, verify_payloads=True)
    assert parsed["word_count"] == len(HANZI_CARDS)
    return kep_bytes


def build_poetry_pack_bytes(pcm_map: dict[tuple[str, str], bytes]) -> bytes:
    title_zh_w, title_zh_bits = render_zh_bitmap(POETRY_TITLE_ZH, TITLE_ZH_W, TITLE_ZH_H)
    cover_hero, cover_card = render_poetry_cover()
    cue_pcms = [pcm_map[("hanzi", text)] for _, text in POETRY_CUES]

    word_inputs: list[KepWordInput] = []
    for p in POETRY_CARDS:
        hero_bits, card_bits = render_poetry_art(p)
        zh_w, zh_bits = render_zh_bitmap(p.word_zh, WORD_ZH_W, WORD_ZH_H)
        word_inputs.append(
            KepWordInput(
                word_en=p.word_en,
                sub_en=p.sub_en,
                zh_w=zh_w,
                hero_bits=hero_bits,
                card_bits=card_bits,
                zh_bits=zh_bits,
                en_pcm16=pcm_map[("poem", p.recite_tts)],
                zh_pcm16=pcm_map[("hanzi", p.meaning_tts)],
                quiz_pcm16=pcm_map[("poem", p.quiz_tts)],
            )
        )

    kep_bytes = build_kep_pack(
        category_order=POETRY_CATEGORY_ORDER,
        slug=POETRY_SLUG,
        title_en=POETRY_TITLE_EN,
        title_zh_w=title_zh_w,
        title_zh_bits=title_zh_bits,
        cover_hero_bits=cover_hero,
        cover_card_bits=cover_card,
        intro_pcm16=pcm_map[("hanzi", POETRY_INTRO_TEXT)],
        cue_pcm16s=cue_pcms,
        words=word_inputs,
        audio_codec=CODEC_IMA_ADPCM,
        revision=1,
    )
    parsed = parse_kep_pack(kep_bytes, verify_payloads=True)
    assert parsed["word_count"] == len(POETRY_CARDS)
    return kep_bytes


def build_packs(
    out_dir: Path,
    cache_dir: Path,
    *,
    openmoji_zip: Path | None = None,
    offline: bool = False,
    concurrency: int = 12,
) -> dict:
    errs = validate_datasets()
    if errs:
        raise ValueError(f"Dataset validation failed ({len(errs)} errors): {errs[:5]}")

    jobs = _collect_all_tts_jobs()
    pcm_map, fallback_count = asyncio.run(
        synthesize_mandarin_clips(
            jobs,
            cache_dir / "hanzi_poetry_tts",
            offline=offline,
            concurrency=concurrency,
        )
    )

    if openmoji_zip is None:
        candidate = cache_dir / "openmoji-svg-black.zip"
        if candidate.is_file():
            openmoji_zip = candidate

    out_dir.mkdir(parents=True, exist_ok=True)
    zf_ctx = zipfile.ZipFile(openmoji_zip) if (not offline and openmoji_zip is not None and openmoji_zip.is_file()) else None
    try:
        hanzi_bytes = build_hanzi_pack_bytes(pcm_map, zf_ctx)
    finally:
        if zf_ctx is not None:
            zf_ctx.close()

    poetry_bytes = build_poetry_pack_bytes(pcm_map)

    hanzi_path = out_dir / HANZI_FILENAME
    poetry_path = out_dir / POETRY_FILENAME
    hanzi_path.write_bytes(hanzi_bytes)
    poetry_path.write_bytes(poetry_bytes)

    hanzi_clips = 1 + len(HANZI_CUES) + 3 * len(HANZI_CARDS)
    poetry_clips = 1 + len(POETRY_CUES) + 3 * len(POETRY_CARDS)

    summary = {
        "offline": offline,
        "unique_clips": len(pcm_map),
        "fallback_clips": fallback_count,
        "packs": [
            {
                "file": str(hanzi_path),
                "category_order": HANZI_CATEGORY_ORDER,
                "slug": HANZI_SLUG,
                "title_en": HANZI_TITLE_EN,
                "title_zh": HANZI_TITLE_ZH,
                "words": len(HANZI_CARDS),
                "units": len(HANZI_CARDS) // 10,
                "clips": hanzi_clips,
                "bytes": len(hanzi_bytes),
            },
            {
                "file": str(poetry_path),
                "category_order": POETRY_CATEGORY_ORDER,
                "slug": POETRY_SLUG,
                "title_en": POETRY_TITLE_EN,
                "title_zh": POETRY_TITLE_ZH,
                "words": len(POETRY_CARDS),
                "units": len(POETRY_CARDS) // 10,
                "clips": poetry_clips,
                "bytes": len(poetry_bytes),
            },
        ],
    }
    for info in summary["packs"]:
        print(
            f"  Built {Path(info['file']).name:24s} ({info['words']:2d} cards, {info['units']} units, "
            f"{info['clips']:3d} clips, {info['bytes'] / 1024:.1f} KB)",
            flush=True,
        )
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        "--out-dir",
        dest="out_dir",
        type=Path,
        default=ROOT / "build" / "tf_full_bundle" / "english",
        help="Output directory for generated .kep packs",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=ROOT / "build" / "cache",
        help="Cache directory for OpenMoji zip and Mandarin TTS PCM cache",
    )
    parser.add_argument(
        "--openmoji-zip",
        type=Path,
        default=None,
        help="Optional explicit path to openmoji-svg-black.zip",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Generate gentle pentatonic chimes and vector pictograms with zero network",
    )
    parser.add_argument("--concurrency", type=int, default=12)
    args = parser.parse_args(argv)

    build_packs(
        out_dir=args.out_dir,
        cache_dir=args.cache_dir,
        openmoji_zip=args.openmoji_zip,
        offline=args.offline,
        concurrency=args.concurrency,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
