#!/usr/bin/env python3
"""Build the V10 offline media preview & parent-audition bundle.

Exports three complete, unapproved (`approved=false`,
`status="draft_for_parent_audition"`) media collections outside the firmware
repository for the V9-V10 interactive preview portal:

1. `courses/` + `courses_manifest.json`:
   All 9 KPG1 enlightenment courses (3 pilot courses + 6 V10 courses) with
   course metadata, opening guidance text & WAV, all 5 session feedback slots
   (`right`, `try_again`, `reveal`, `bye`, `completed`) text & WAV, per-round
   question card PNG, option card PNGs, simulated pure-visual 800x480 ePaper
   screen PNG (half-body tabby TuanTuan + stem icon card + progress dots +
   pure-icon option cards, zero text crammed onto e-ink), correct answer index,
   and Mandarin prompt/option WAVs.
2. `books/` + `books_manifest.json`:
   All 11 original Tuantuan Chinese picture books (5 V8/pilot + 6 V10) plus the
   KPB2 v4 in-page interactive demo book (`shake`, `face_down`, `dial_turn`
   with `before` & `after_reveal` 800x480 PNGs and action cues), automatically
   extracting KPB2 v4 interactions across ALL books that define in-page magic
   mechanisms, including 4-greyscale & 1-bit monochrome 800x480 PNGs, page
   narration WAVs, branching links, and comprehension/preference question icons.
3. `voices/` + `voices_manifest.json`:
   Full parent-audition Mandarin neural TTS library across 4 groups with
   role-matched expressive voices (`zh-CN-XiaoshuangNeural` child partner,
   `zh-CN-XiaoyiNeural` lively story sister, `zh-CN-XiaoxiaoNeural` gentle
   bedtime voice):
   - Action guidance phrases: 19 clips (KPS1 IDs 750..799, `tools/guide_phrases.py`)
   - Built-in game & routine spoken rules: 40 clips covering all 31 built-in
     games + 10 routine/parrot/song prompts (`tools/game_prompts.py` + `sound_extras.py`)
   - Daily companion warmth: 84 clips (3 temperaments x 7 moments + hot/cold
     care tips from `personality.cc`)
   - Care, seasonal, growth & Sunday weekly review full set: 165 clips
     (`tools/care_phrases.py`)

Usage:
  python -m tools.build_v10_media_bundle --output <dir> --tts <sapi|edge|tone> [--quick]
"""
from __future__ import annotations

import argparse
import array
import asyncio
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
import wave
import xml.etree.ElementTree as ET
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from content_pipeline import bedtime_audio, game_review, speech  # noqa: E402
from content_pipeline.game_lessons import ANIMAL_PROMPTS, validate_lesson  # noqa: E402
from content_pipeline.game_review import SESSION_CUES, SKILL_ICONS  # noqa: E402
from tools import (  # noqa: E402
    care_phrases,
    game_pack,
    game_prompts,
    guide_phrases,
    kpb2,
    make_interactive_test_book,
    sound_extras,
    tuantuan_series,
)

RATE = 24000
SCREEN_W, SCREEN_H = 800, 480
Q_CARD_W, Q_CARD_H = 320, 180
OPT_CARD_W, OPT_CARD_H = 220, 160
DRAFT_STATUS = "draft_for_parent_audition"

# Multi-role neural voice profiles (Edge TTS + pure-Python miniaudio 24kHz PCM16)
VOICE_ROLE_PROFILES: dict[str, dict[str, Any]] = {
    "child_partner": {
        "requested_voice": "zh-CN-XiaoshuangNeural",
        "fallback_edge_voice": "zh-CN-XiaoyiNeural",
        "fallback_edge_pitch": "+12Hz",
        "rate": "-5%",
        "pitch": "+0Hz",
        "sapi_rate": 1,
        "label_zh": "灵动儿童伙伴声线",
    },
    "story_sister": {
        "requested_voice": "zh-CN-XiaoyiNeural",
        "fallback_edge_voice": "zh-CN-XiaoyiNeural",
        "fallback_edge_pitch": "+0Hz",
        "rate": "-6%",
        "pitch": "+0Hz",
        "sapi_rate": 0,
        "label_zh": "亲切少儿故事姐姐声线",
    },
    "bedtime_warm": {
        "requested_voice": "zh-CN-XiaoxiaoNeural",
        "fallback_edge_voice": "zh-CN-XiaoxiaoNeural",
        "fallback_edge_pitch": "+0Hz",
        "rate": "-12%",
        "pitch": "+0Hz",
        "sapi_rate": -2,
        "label_zh": "温柔舒缓睡前声线",
    },
}

COURSE_SPECS: tuple[tuple[str, bool], ...] = (
    ("post_office_cards", False),
    ("animal_sounds", False),
    ("picture_count", False),
    ("shapes_and_stars", True),
    ("big_small_compare", True),
    ("counting_1_to_5_plus", True),
    ("animal_friends_habits", True),
    ("block_tower_math", True),
    ("daily_good_habits", True),
)

PILOT_GUIDANCE_SUPPLEMENTS: dict[str, dict[str, str]] = {
    "post_office_cards": {
        "opening": "你好呀，欢迎来到团团的小小邮局！看看上面的卡片或印章，转转拨轮选出配对的图卡吧。",
        "right": "选对啦！这张小卡片配对得真准。",
        "try_again": "再看看题图，我们可以换一张卡再试一次。",
        "reveal": "原来是这一张卡片呀，记住它的样子，看下一题吧。",
        "bye": "先停在这里，想帮小邮局分卡片时再来选哦。",
        "completed": "这局邮局卡片顺利完成啦！还想再玩一局，还是先回家呢？",
    },
    "animal_sounds": {
        "opening": "你好呀！竖起小耳朵仔细听一听，是谁在叫呢？转转拨轮把小动物找出来吧。",
        "right": "听出来啦，耳朵真灵！就是这个可爱的小动物。",
        "try_again": "没关系，再仔细回想一下刚才的声音，换一张图卡试试吧。",
        "reveal": "原来是它在叫呀，我们跟它打个招呼，继续听下一题吧。",
        "bye": "小动物们先去休息啦，下次再一起来听声音吧。",
        "completed": "太棒啦，听声找动物全部闯关成功！想再听一遍还是回首页呢？",
    },
    "picture_count": {
        "opening": "你好呀！今天和团团一起看图数一数，小手指点一点，选出数量一样多的图卡吧。",
        "right": "数对啦，真棒！两边不多不少刚刚好。",
        "try_again": "别着急，我们一个一个慢慢重数一遍，再选一次试试。",
        "reveal": "一起来数一数，原来是这张图卡呀，继续挑战下一题吧。",
        "bye": "今天数数真认真，先歇一歇眼睛，下次再来玩吧。",
        "completed": "耶，看图数一数顺利通关啦！想再玩一局还是回首页呢？",
    },
}

V10_BOOK_IDS = frozenset({
    "tuantuan_garden",
    "tuantuan_rain",
    "tuantuan_market",
    "tuantuan_doctor",
    "tuantuan_share",
    "tuantuan_moon",
})

INTERACTIVE_ACTION_META: dict[str, dict[str, str]] = {
    "shake": {
        "button_label_zh": "模拟摇一摇",
        "instruction_zh": "轻轻晃动机身（睡前/关体感时也可转拨轮），触发神奇画面变化与轻快音效！",
        "clean_text": "树上有红苹果，轻轻摇一摇。",
    },
    "face_down": {
        "button_label_zh": "模拟翻转扣下",
        "instruction_zh": "把绘本轻轻扣下再翻回正面（或转拨轮），揭晓夜空与藏起来的惊喜画面！",
        "clean_text": "天要黑啦，扣下来再翻开看星星。",
    },
    "dial_turn": {
        "button_label_zh": "模拟转拨轮",
        "instruction_zh": "轻轻上下拨动右侧三向拨轮（点击按钮模拟转拨轮），揭晓页内机关变化！",
        "clean_text": "草丛动了动，转转拨轮找一找。",
    },
}

BOOK_INTERACTION_HINTS_ZH: dict[str, dict[str, tuple[str, str]]] = {
    "tuantuan_garden": {
        "shake": ("模拟摇一摇洒水壶", "轻轻摇一摇机身给花苗浇水，看花苞绽放出大花朵与小蝴蝶！"),
    },
    "tuantuan_rain": {
        "shake": ("模拟摇一摇小雨伞", "轻轻摇一摇小雨伞弹开晶莹水珠，看天空露出弯弯彩虹！"),
    },
    "tuantuan_market": {
        "dial_turn": ("模拟转拨轮挑果子", "轻轻转动右侧拨轮挑果子，把空竹篮装满红苹果与黄香蕉！"),
    },
    "tuantuan_doctor": {
        "dial_turn": ("模拟转拨轮移动听诊器", "轻轻转动右侧拨轮移动听诊器，听小熊胸口亮起温暖小爱心节拍！"),
    },
    "tuantuan_share": {
        "dial_turn": ("模拟转拨轮分点心", "轻轻转动右侧拨轮分点心，把点心整齐分进小伙伴碗里冒出开心音符！"),
    },
    "tuantuan_moon": {
        "face_down": ("模拟翻转扣下躲猫猫", "把团团轻轻扣过去再翻回来躲猫猫，厚云朵飘开露出笑眯眯的弯月亮！"),
    },
    "interactive_test": {
        "shake": ("模拟摇一摇", "轻轻晃动机身（点击按钮模拟摇一摇），树上的红苹果会咕噜噜落到草地上！"),
        "face_down": ("模拟翻转扣下", "把绘本轻轻扣下再翻回正面（点击按钮模拟翻转），白天天空变成满天亮晶晶的小星星！"),
        "dial_turn": ("模拟转拨轮", "轻轻拨动右侧拨轮找一找（点击按钮模拟转拨轮），草丛后面的小猫咪探出头来啦！"),
    },
}

TEMPERAMENT_ZH = {
    "curious": "好奇型",
    "gentle": "温柔型",
    "lively": "活泼型",
    "all": "通用",
    "": "通用",
}

MOMENT_ZH = {
    "Pickup": "抱起团团唤醒互动",
    "GentleShake": "轻轻摇晃撒娇回应",
    "AfterFeed": "喂食饱餐后满足回味",
    "AfterBook": "读完绘本返回首页",
    "AfterGame": "玩完游戏返回首页",
    "PhaseIdle": "早/中/晚日常陪伴轻语",
    "Milestone": "成长与默契里程碑纪念",
    "HotTip": "室温偏高贴心喝水叮嘱",
    "ColdTip": "室温偏凉贴心添衣叮嘱",
}

PHASE_ZH = {
    "kAnyPhase": "全时段",
    "kMorning": "清晨",
    "kDay": "白天",
    "kEvening": "傍晚",
}


def _pil():
    from PIL import Image, ImageDraw, ImageFont

    return Image, ImageDraw, ImageFont


_load_cjk_font = tuantuan_series._load_cjk_font
_load_cjk_bold_font = tuantuan_series._load_cjk_bold_font


def _normalize_tts_mode(tts: str) -> str:
    mapping = {
        "sapi": "sapi",
        "windows-sapi": "sapi",
        "edge": "edge",
        "edge-tts": "edge",
        "tone": "tone",
    }
    if tts not in mapping:
        raise ValueError(f"unsupported --tts backend: {tts!r}")
    return mapping[tts]


def _valid_wav_file(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size <= 44:
        return False
    try:
        with wave.open(str(path), "rb") as wf:
            return (
                wf.getnchannels() == 1
                and wf.getsampwidth() == 2
                and wf.getframerate() == RATE
                and wf.getcomptype() == "NONE"
                and wf.getnframes() >= 1200
            )
    except (OSError, wave.Error, EOFError):
        return False


def _write_pcm16_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(pcm)


def _read_pcm16_wav(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        if (wf.getnchannels(), wf.getsampwidth(), wf.getframerate()) != (1, 2, RATE):
            raise ValueError(f"{path}: expected 24 kHz mono PCM16 WAV")
        return wf.readframes(wf.getnframes())


def _decode_mp3_bytes_to_pcm16_24k(mp3_bytes: bytes) -> bytes:
    """Pure-Python MP3 -> 24 kHz 16-bit mono little-endian PCM via miniaudio."""
    import miniaudio

    if not mp3_bytes:
        raise ValueError("empty MP3 byte stream")
    decoded = miniaudio.decode(
        mp3_bytes,
        output_format=miniaudio.SampleFormat.SIGNED16,
        nchannels=1,
        sample_rate=RATE,
    )
    samples = decoded.samples
    if sys.byteorder != "little":
        arr = array.array("h", samples)
        arr.byteswap()
        return arr.tobytes()
    return samples.tobytes()


def _trim_tail_silence(pcm: bytes, *, min_ms: int = 160, tail_ms: int = 120) -> bytes:
    samples = array.array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    last_voiced = -1
    for idx in range(len(samples) - 1, -1, -1):
        if abs(samples[idx]) >= 60:
            last_voiced = idx
            break
    min_frames = RATE * min_ms // 1000
    if last_voiced < 0:
        keep = max(min_frames, min(len(samples), min_frames))
    else:
        keep = min(len(samples), max(min_frames, last_voiced + 1 + RATE * tail_ms // 1000))
    trimmed = samples[:keep]
    if len(trimmed) < min_frames:
        trimmed.extend([0] * (min_frames - len(trimmed)))
    if sys.byteorder != "little":
        trimmed.byteswap()
    return trimmed.tobytes()


def _synth_tone_pcm(text: str, *, quick: bool = False, role: str = "story_sister") -> bytes:
    digest = hashlib.sha256(f"{role}|{text}".encode("utf-8")).digest()
    base_hz = 396 if role == "child_partner" else 296 if role == "bedtime_warm" else 340
    f1 = base_hz + (digest[0] % 9) * 20
    f2 = f1 + 82 + (digest[1] % 4) * 28
    duration = 0.14 if quick else max(0.24, min(0.75, 0.03 * len(text) + 0.18))
    total = max(2400, int(RATE * duration))
    half = total // 2
    attack = max(1, int(0.010 * RATE))
    release = max(1, int(0.025 * RATE))
    out = array.array("h")
    for i in range(total):
        freq = f1 if i < half else f2
        local = i if i < half else i - half
        seg = half if i < half else total - half
        env = min(1.0, local / attack, (seg - local) / release)
        val = math.sin(math.tau * freq * local / RATE) + 0.2 * math.sin(
            math.tau * 2.0 * freq * local / RATE
        )
        out.append(int(3600 * max(0.0, env) * val / 1.2))
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def _synth_animal_sfx_pcm(animal: str) -> bytes:
    """Short friendly procedural animal call cue so listening rounds never spoil answers."""
    frames = int(RATE * 0.48)
    out = array.array("h")
    for i in range(frames):
        t = i / RATE
        if animal == "cat":
            freq = 520 + 210 * math.sin(math.pi * t / 0.48)
            env = min(1.0, t / 0.05, (0.48 - t) / 0.09)
            sig = 0.65 * math.sin(math.tau * freq * t) + 0.35 * math.sin(math.tau * 2 * freq * t)
        elif animal == "dog":
            in_first = 0.02 <= t <= 0.19
            in_second = 0.25 <= t <= 0.43
            if in_first or in_second:
                lt = (t - 0.02) if in_first else (t - 0.25)
                freq = 310 - 95 * (lt / 0.17)
                env = min(1.0, lt / 0.015) * max(0.0, 1.0 - lt / 0.18)
                sig = (
                    0.55 * math.sin(math.tau * freq * lt)
                    + 0.30 * math.sin(math.tau * 2 * freq * lt)
                    + 0.15 * math.sin(math.tau * 3 * freq * lt)
                )
            else:
                env, sig = 0.0, 0.0
        else:
            slot = int(t / 0.15)
            lt = t - slot * 0.15
            if slot < 3 and lt <= 0.10:
                freq = 1480 + 520 * (lt / 0.10)
                env = min(1.0, lt / 0.012, (0.10 - lt) / 0.025)
                sig = math.sin(math.tau * freq * lt)
            else:
                env, sig = 0.0, 0.0
        out.append(int(5800 * max(0.0, env) * sig))
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def _synth_reveal_chime_pcm(action: str) -> bytes:
    notes = {
        "shake": ((587, 90), (659, 90), (784, 170)),
        "face_down": ((523, 110), (659, 110), (784, 130), (1046, 200)),
        "dial_turn": ((440, 90), (554, 90), (659, 180)),
    }.get(action, ((523, 120), (659, 160)))
    out = array.array("h")
    for hz, ms in notes:
        n = RATE * ms // 1000
        for i in range(n):
            env = min(1.0, i / (0.008 * RATE), (n - i) / (0.030 * RATE))
            val = math.sin(math.tau * hz * i / RATE) + 0.25 * math.sin(math.tau * 2 * hz * i / RATE)
            out.append(int(4800 * max(0.0, env) * val / 1.25))
        out.extend([0] * (RATE * 25 // 1000))
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


class BatchSpeechEngine:
    """Multi-role batch TTS synthesizer supporting `edge` (miniaudio), `sapi`, and `tone`.

    Features:
    - Role-based neural Chinese voices (`zh-CN-XiaoshuangNeural` `-5%`,
      `zh-CN-XiaoyiNeural` `-6%`, `zh-CN-XiaoxiaoNeural` `-12%`)
    - Pure-Python MP3 -> 24 kHz PCM16 mono WAV decoding via `miniaudio` (zero ffmpeg needed)
    - `asyncio.Semaphore(8)` concurrent synthesis + per-clip retry + per-clip SAPI fallback
    - Persistent SHA256 `(text + voice + rate)` disk cache with per-clip provenance sidecars
    """

    def __init__(
        self,
        mode: str,
        cache_dir: Path,
        *,
        quick: bool = False,
        concurrency: int = 12,
        reuse_existing_wavs: bool = False,
    ) -> None:
        self.mode = _normalize_tts_mode(mode)
        self.cache_dir = Path(cache_dir)
        self.quick = quick
        self.concurrency = max(1, concurrency)
        self.reuse_existing_wavs = bool(reuse_existing_wavs)
        self.cache_hits = 0
        self.reused_target_wavs = 0
        self.synthesized_clips = 0
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.tts_engine_label = (
            "edge-tts+miniaudio"
            if self.mode == "edge"
            else "windows-sapi"
            if self.mode == "sapi"
            else "synthetic-tone"
        )
        self.voice_name = (
            speech.WINDOWS_MANDARIN_VOICE
            if self.mode == "sapi"
            else "zh-CN-XiaoshuangNeural / zh-CN-XiaoyiNeural / zh-CN-XiaoxiaoNeural"
            if self.mode == "edge"
            else "synthetic-preview-tone"
        )
        self._pending: dict[str, dict[str, Any]] = {}
        self._targets: list[tuple[str, Path]] = []
        self._meta_by_target: dict[Path, dict[str, str]] = {}
        self._key_by_target: dict[Path, str] = {}
        self._resolved_meta: dict[str, dict[str, str]] = {}
        self._available_edge_voices: set[str] | None = None

    def _profile_for_role(self, role: str) -> dict[str, Any]:
        return VOICE_ROLE_PROFILES.get(role, VOICE_ROLE_PROFILES["story_sister"])

    def _cache_key(self, text: str, role: str, voice: str, rate_str: str, pitch_str: str) -> str:
        raw = f"v2|{self.mode}|q={int(self.quick)}|role={role}|v={voice}|r={rate_str}|p={pitch_str}|{text}".encode(
            "utf-8"
        )
        return hashlib.sha256(raw).hexdigest()[:24]

    def _sidecar_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.meta.json"

    def _default_meta_for_role(self, role: str) -> dict[str, str]:
        prof = self._profile_for_role(role)
        if self.mode == "edge":
            return {
                "tts_engine": "edge-tts",
                "voice_name": str(prof["requested_voice"]),
                "requested_voice": str(prof["requested_voice"]),
                "voice_role": role,
                "rate": str(prof["rate"]),
            }
        if self.mode == "sapi":
            return {
                "tts_engine": "windows-sapi",
                "voice_name": self.voice_name,
                "requested_voice": self.voice_name,
                "voice_role": role,
                "rate": str(prof["sapi_rate"]),
            }
        return {
            "tts_engine": "tone",
            "voice_name": "synthetic-preview-tone",
            "requested_voice": str(prof["requested_voice"]),
            "voice_role": role,
            "rate": str(prof["rate"]),
        }

    def enqueue(
        self,
        text: str,
        target: Path,
        *,
        role: str = "story_sister",
        rate_override: str | None = None,
    ) -> Path:
        clean = text.strip()
        if not clean:
            raise ValueError(f"empty TTS text for {target}")
        prof = self._profile_for_role(role)
        req_voice = str(prof["requested_voice"])
        rate_str = rate_override if rate_override is not None else str(prof["rate"])
        pitch_str = str(prof["pitch"])
        key = self._cache_key(clean, role, req_voice, rate_str, pitch_str)
        cached_wav = self.cache_dir / f"{key}.wav"
        sidecar = self._sidecar_path(key)

        if _valid_wav_file(cached_wav):
            self.cache_hits += 1
            if sidecar.is_file():
                try:
                    self._resolved_meta[key] = json.loads(sidecar.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    self._resolved_meta[key] = self._default_meta_for_role(role)
            else:
                self._resolved_meta[key] = self._default_meta_for_role(role)
        elif self.reuse_existing_wavs and _valid_wav_file(target):
            self.reused_target_wavs += 1
            self._resolved_meta[key] = self._default_meta_for_role(role)
        elif key not in self._pending:
            self._pending[key] = {
                "key": key,
                "text": clean,
                "role": role,
                "requested_voice": req_voice,
                "fallback_edge_voice": str(prof["fallback_edge_voice"]),
                "fallback_edge_pitch": str(prof["fallback_edge_pitch"]),
                "rate": rate_str,
                "pitch": pitch_str,
                "sapi_rate": int(prof["sapi_rate"]),
                "out_path": cached_wav,
            }

        target_res = target.resolve()
        self._targets.append((key, target))
        self._key_by_target[target_res] = key
        self._meta_by_target[target_res] = self._resolved_meta.get(key) or self._default_meta_for_role(role)
        return cached_wav

    def meta_for(self, target: Path, *, default_role: str = "story_sister") -> dict[str, str]:
        target_res = target.resolve()
        key = self._key_by_target.get(target_res)
        if key and key in self._resolved_meta:
            return dict(self._resolved_meta[key])
        if target_res in self._meta_by_target:
            return dict(self._meta_by_target[target_res])
        return self._default_meta_for_role(default_role)

    def flush(self) -> int:
        synthesized = len(self._pending)
        self.synthesized_clips += synthesized
        if self._pending:
            items = list(self._pending.values())
            if self.mode == "tone":
                for item in items:
                    pcm = _synth_tone_pcm(item["text"], quick=self.quick, role=item["role"])
                    _write_pcm16_wav(item["out_path"], pcm)
                    meta = self._default_meta_for_role(item["role"])
                    self._resolved_meta[item["key"]] = meta
                    self._sidecar_path(item["key"]).write_text(
                        json.dumps(meta, ensure_ascii=False), encoding="utf-8"
                    )
            elif self.mode == "sapi":
                self._run_sapi_batch(items)
            elif self.mode == "edge":
                asyncio.run(self._run_edge_batch_async(items))
            self._pending.clear()

        for key, target in self._targets:
            src = self.cache_dir / f"{key}.wav"
            if not _valid_wav_file(src):
                if self.reuse_existing_wavs and _valid_wav_file(target):
                    if key in self._resolved_meta:
                        self._meta_by_target[target.resolve()] = self._resolved_meta[key]
                    continue
                raise RuntimeError(f"cached audio missing or invalid: {src}")
            if key in self._resolved_meta:
                self._meta_by_target[target.resolve()] = self._resolved_meta[key]
            if src.resolve() != target.resolve():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
        self._targets.clear()
        return synthesized

    def synth_immediate(self, text: str, target: Path, *, role: str = "story_sister") -> None:
        self.enqueue(text, target, role=role)
        self.flush()

    async def _probe_edge_voices(self, edge_tts_mod: Any) -> set[str] | None:
        if self._available_edge_voices is not None:
            return self._available_edge_voices
        list_fn = getattr(edge_tts_mod, "list_voices", None)
        if not callable(list_fn):
            return None
        try:
            voices = await asyncio.wait_for(list_fn(), timeout=10.0)
            names = {
                str(v.get("ShortName", "")).strip()
                for v in voices
                if isinstance(v, dict) and v.get("ShortName")
            }
            if names:
                self._available_edge_voices = names
                return names
        except Exception:
            return None
        return None

    async def _run_edge_batch_async(self, items: list[dict[str, Any]]) -> None:
        import edge_tts

        available = await self._probe_edge_voices(edge_tts)
        sem = asyncio.Semaphore(self.concurrency)
        sapi_fallbacks: list[dict[str, Any]] = []

        async def _synth_one(item: dict[str, Any]) -> None:
            async with sem:
                req_voice = item["requested_voice"]
                fb_voice = item["fallback_edge_voice"]
                active_voice = req_voice
                active_pitch = item["pitch"]
                if available is not None and req_voice not in available and fb_voice in available:
                    active_voice = fb_voice
                    active_pitch = item["fallback_edge_pitch"]

                last_exc: Exception | None = None
                for attempt in range(3):
                    try:
                        comm_kwargs: dict[str, str] = {"rate": item["rate"]}
                        if active_pitch and active_pitch != "+0Hz":
                            comm_kwargs["pitch"] = active_pitch
                        comm = edge_tts.Communicate(item["text"], active_voice, **comm_kwargs)
                        chunks: list[bytes] = []
                        async for msg in comm.stream():
                            if msg.get("type") == "audio" and msg.get("data"):
                                chunks.append(msg["data"])
                        mp3_bytes = b"".join(chunks)
                        pcm = _decode_mp3_bytes_to_pcm16_24k(mp3_bytes)
                        pcm = _trim_tail_silence(pcm)
                        _write_pcm16_wav(item["out_path"], pcm)
                        meta = {
                            "tts_engine": "edge-tts",
                            "voice_name": active_voice,
                            "requested_voice": req_voice,
                            "voice_role": item["role"],
                            "rate": item["rate"],
                        }
                        if active_pitch and active_pitch != "+0Hz":
                            meta["pitch"] = active_pitch
                        self._resolved_meta[item["key"]] = meta
                        self._sidecar_path(item["key"]).write_text(
                            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
                        )
                        return
                    except Exception as exc:
                        last_exc = exc
                        # If primary child voice is unavailable on live endpoint, switch immediately
                        if active_voice != fb_voice:
                            active_voice = fb_voice
                            active_pitch = item["fallback_edge_pitch"]
                        if attempt < 2:
                            await asyncio.sleep(0.35 * (attempt + 1))

                # Offline / single-sentence failure fallback to Windows SAPI
                sapi_fallbacks.append({**item, "last_exc": last_exc})

        await asyncio.gather(*(_synth_one(it) for it in items))

        if sapi_fallbacks:
            self._run_sapi_fallback_for_failed_edge_items(sapi_fallbacks)

    def _run_sapi_fallback_for_failed_edge_items(self, failed_items: list[dict[str, Any]]) -> None:
        if sys.platform != "win32":
            first_err = failed_items[0].get("last_exc")
            raise RuntimeError(
                f"edge-tts failed for {len(failed_items)} clip(s) and Windows SAPI fallback is unavailable"
            ) from first_err
        self._run_sapi_batch(failed_items, engine_tag="windows-sapi-fallback")

    def _run_sapi_batch(
        self,
        items: list[dict[str, Any]],
        *,
        engine_tag: str = "windows-sapi",
    ) -> None:
        payload = [
            {
                "text": item["text"],
                "rate": item["sapi_rate"],
                "output": str(Path(item["out_path"]).resolve()),
            }
            for item in items
        ]
        ps_script = """
$ErrorActionPreference = 'Stop'
$jsonPath = $args[0]
$items = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$synth = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $voices = $synth.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'zh-CN' }
    if (-not $voices) {
        throw 'No enabled zh-CN SAPI voice found on this Windows machine.'
    }
    $preferred = $voices | Where-Object { $_.VoiceInfo.Name -eq 'Microsoft Huihui Desktop' } | Select-Object -First 1
    if ($preferred) {
        $synth.SelectVoice($preferred.VoiceInfo.Name)
    } else {
        $synth.SelectVoice(($voices | Select-Object -First 1).VoiceInfo.Name)
    }
    Write-Output ("SELECTED_VOICE=" + $synth.Voice.Name)
    $fmt = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
        24000,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono
    )
    foreach ($item in @($items)) {
        $synth.Rate = [int]$item.rate
        $synth.SetOutputToWaveFile([string]$item.output, $fmt)
        $synth.Speak([string]$item.text)
    }
    $synth.SetOutputToNull()
} finally {
    $synth.Dispose()
}
"""
        selected_sapi = speech.WINDOWS_MANDARIN_VOICE
        with tempfile.TemporaryDirectory(prefix="v10_sapi_") as tmp:
            req_file = Path(tmp) / "batch.json"
            ps_file = Path(tmp) / "run_sapi.ps1"
            req_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            ps_file.write_text(ps_script, encoding="utf-8")
            proc = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(ps_file),
                    str(req_file),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
                timeout=300,
            )
            for line in proc.stdout.splitlines():
                if line.startswith("SELECTED_VOICE="):
                    selected_sapi = line.split("=", 1)[1].strip()
                    if self.mode == "sapi":
                        self.voice_name = selected_sapi
        for item in items:
            out_path = Path(item["out_path"])
            pcm = _trim_tail_silence(_read_pcm16_wav(out_path))
            _write_pcm16_wav(out_path, pcm)
            meta = {
                "tts_engine": engine_tag,
                "voice_name": selected_sapi,
                "requested_voice": item["requested_voice"],
                "voice_role": item["role"],
                "rate": str(item["sapi_rate"]),
            }
            self._resolved_meta[item["key"]] = meta
            self._sidecar_path(item["key"]).write_text(
                json.dumps(meta, ensure_ascii=False), encoding="utf-8"
            )

    def voice_summary_dict(self) -> dict[str, Any]:
        used_voices = sorted({m["voice_name"] for m in self._resolved_meta.values() if m.get("voice_name")})
        used_engines = sorted({m["tts_engine"] for m in self._resolved_meta.values() if m.get("tts_engine")})
        return {
            "tts_backend": self.mode,
            "tts_engine": "+".join(used_engines) if used_engines else self.tts_engine_label,
            "voice": " / ".join(used_voices) if used_voices else self.voice_name,
            "voice_name": " / ".join(used_voices) if used_voices else self.voice_name,
            "voices_used": used_voices,
            "cache_hits": self.cache_hits,
            "reused_target_wavs": self.reused_target_wavs,
            "synthesized_clips": self.synthesized_clips,
            "voice_profiles": {
                role: {
                    "requested_voice": prof["requested_voice"],
                    "rate": prof["rate"],
                    "label_zh": prof["label_zh"],
                }
                for role, prof in VOICE_ROLE_PROFILES.items()
            },
        }


# ------------------------------------------------------------------ course art & ePaper mascot


def _fill_dither_ellipse(
    img,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    *,
    dark: int = 45,
    light: int = 245,
    step: int = 2,
) -> None:
    """Draw an authentic e-Paper stippled/dithered oval (blush, belly, inner shadow)."""
    if rx <= 0 or ry <= 0:
        return
    w, h = img.size
    x0 = max(0, int(cx - rx))
    x1 = min(w - 1, int(cx + rx))
    y0 = max(0, int(cy - ry))
    y1 = min(h - 1, int(cy + ry))
    px = img.load()
    for y in range(y0, y1 + 1):
        dy = (y - cy) / ry
        dy2 = dy * dy
        for x in range(x0, x1 + 1):
            dx = (x - cx) / rx
            if dx * dx + dy2 <= 1.0:
                px[x, y] = dark if ((x + y) % step == 0) else light


def _draw_tabby_cat_head(
    img,
    draw,
    cx: float,
    cy: float,
    hr: float,
    *,
    ink: int = 18,
    paper: int = 255,
) -> None:
    """Draw TuanTuan's signature tabby head: 3 forehead stripes, double-sparkle eyes, blush."""
    # Pointed outer ears + stippled inner ear窝
    for sx in (-1, 1):
        ear_outer = [
            (cx + sx * hr * 0.90, cy - hr * 0.22),
            (cx + sx * hr * 0.84, cy - hr * 1.24),
            (cx + sx * hr * 0.18, cy - hr * 0.78),
        ]
        draw.polygon(ear_outer, fill=ink, outline=ink)
        ear_inner = [
            (cx + sx * hr * 0.76, cy - hr * 0.34),
            (cx + sx * hr * 0.73, cy - hr * 0.98),
            (cx + sx * hr * 0.30, cy - hr * 0.68),
        ]
        draw.polygon(ear_inner, fill=165, outline=ink)

    # Round head contour
    draw.ellipse(
        (cx - hr, cy - hr * 0.82, cx + hr, cy + hr * 0.86),
        fill=paper,
        outline=ink,
        width=max(5, int(round(hr * 0.085))),
    )

    # 3 iconic forehead tabby stripes (额头三道虎斑纹)
    stripe_w = max(4, int(round(hr * 0.095)))
    for dx_mul, len_mul in ((-0.20, 0.27), (0.0, 0.34), (0.20, 0.27)):
        sx0 = cx + dx_mul * hr
        sy0 = cy - hr * 0.78 + abs(dx_mul) * hr * 0.10
        sx1 = cx + dx_mul * hr * 0.75
        sy1 = sy0 + hr * len_mul
        draw.line((sx0, sy0, sx1, sy1), fill=ink, width=stripe_w)

    # Soulful dark eyes with dual pure-white highlights (一大一小双高光眼)
    erx = max(6.0, hr * 0.175)
    ery = max(7.0, hr * 0.205)
    ey = cy - hr * 0.06
    for sx in (-1, 1):
        ex = cx + sx * hr * 0.38
        draw.ellipse((ex - erx, ey - ery, ex + erx, ey + ery), fill=ink)
        # Big upper-left sparkle + small lower-right sparkle
        b_r = max(2.0, erx * 0.35)
        s_r = max(1.2, erx * 0.19)
        bx, by = ex - erx * 0.28, ey - ery * 0.30
        lx, ly = ex + erx * 0.30, ey + ery * 0.30
        draw.ellipse((bx - b_r, by - b_r, bx + b_r, by + b_r), fill=255)
        draw.ellipse((lx - s_r, ly - s_r, lx + s_r, ly + s_r), fill=255)

    # Dithered oval cheek blushes (双颊腮红)
    if img is not None:
        for sx in (-1, 1):
            _fill_dither_ellipse(
                img,
                cx + sx * hr * 0.62,
                cy + hr * 0.22,
                hr * 0.20,
                hr * 0.11,
                dark=75,
                light=paper,
                step=2,
            )

    # Inverted triangle nose & W cat mouth
    ny = cy + hr * 0.14
    nw = max(4.5, hr * 0.115)
    nh = max(4.0, hr * 0.095)
    draw.polygon([(cx - nw, ny), (cx + nw, ny), (cx, ny + nh)], fill=ink)
    mw = max(6.5, hr * 0.185)
    mh = max(5.5, hr * 0.155)
    lw = max(3, int(round(hr * 0.065)))
    draw.arc((cx - mw, ny + nh * 0.4, cx, ny + nh * 0.4 + mh), 15, 170, fill=ink, width=lw)
    draw.arc((cx, ny + nh * 0.4, cx + mw, ny + nh * 0.4 + mh), 10, 165, fill=ink, width=lw)

    # Whiskers
    for sx in (-1, 1):
        draw.line(
            (cx + sx * hr * 0.72, cy + hr * 0.12, cx + sx * hr * 1.18, cy + hr * 0.04),
            fill=ink,
            width=max(3, lw),
        )
        draw.line(
            (cx + sx * hr * 0.72, cy + hr * 0.25, cx + sx * hr * 1.18, cy + hr * 0.30),
            fill=ink,
            width=max(3, lw),
        )


def _draw_halfbody_tuantuan(img, draw, cx: int, head_cy: int, hr: float = 64.0) -> None:
    """Draw half-body TuanTuan on the left of the simulated 800x480 ePaper course screen."""
    ink = 18
    paper = 255
    body_top = head_cy + hr * 0.68
    body_bot = head_cy + hr * 1.92
    bw_top = hr * 0.68
    bw_bot = hr * 0.88

    # Soft dithered ground shadow
    _fill_dither_ellipse(
        img, cx + 6, body_bot + 4, hr * 1.18, hr * 0.18, dark=85, light=245, step=2
    )

    # Curved tabby tail on the right with stripe notches
    tx0, ty0 = cx + bw_bot * 0.65, body_bot - 10
    draw.arc(
        (tx0 - 12, body_top + 14, tx0 + hr * 0.82, body_bot + 8),
        -75,
        115,
        fill=ink,
        width=14,
    )
    draw.arc(
        (tx0 - 9, body_top + 17, tx0 + hr * 0.78, body_bot + 5),
        -72,
        112,
        fill=paper,
        width=7,
    )
    for ang_deg in (-35, 5, 45):
        ang = math.radians(ang_deg)
        scx = tx0 + hr * 0.35 + math.cos(ang) * hr * 0.42
        scy = (body_top + body_bot) * 0.52 + math.sin(ang) * hr * 0.34
        draw.ellipse((scx - 4, scy - 4, scx + 4, scy + 4), fill=ink)

    # Rounded chubby oval torso
    draw.ellipse(
        (cx - hr * 0.82, head_cy + hr * 0.54, cx + hr * 0.82, body_bot + 2),
        fill=paper,
        outline=ink,
        width=4,
    )

    # Dithered light-grey round belly
    _fill_dither_ellipse(
        img,
        cx,
        (body_top + body_bot) * 0.55,
        hr * 0.42,
        hr * 0.34,
        dark=110,
        light=paper,
        step=2,
    )

    # Waving / pointing right arm inviting the child to look at the stem card
    arm_pts = [
        (cx + hr * 0.42, body_top + 22),
        (cx + hr * 1.02, head_cy + hr * 0.48),
        (cx + hr * 1.15, head_cy + hr * 0.68),
        (cx + hr * 0.56, body_top + 42),
    ]
    draw.polygon(arm_pts, fill=paper, outline=ink)
    draw.line(arm_pts + [arm_pts[0]], fill=ink, width=4)
    paw_x, paw_y, paw_r = cx + hr * 1.08, head_cy + hr * 0.56, hr * 0.21
    draw.ellipse((paw_x - paw_r, paw_y - paw_r, paw_x + paw_r, paw_y + paw_r), fill=paper, outline=ink, width=4)
    for td in (-0.36, 0.0, 0.36):
        tx = paw_x + td * paw_r
        draw.line((tx, paw_y - paw_r * 0.85, tx, paw_y - paw_r * 0.35), fill=ink, width=2)

    # Resting front paws at bottom
    for sx in (-1, 1):
        px = cx + sx * hr * 0.38
        py = body_bot - 4
        draw.ellipse((px - 18, py - 11, px + 18, py + 9), fill=paper, outline=ink, width=4)
        draw.line((px - 5, py + 1, px - 5, py + 8), fill=ink, width=2)
        draw.line((px + 5, py + 1, px + 5, py + 8), fill=ink, width=2)

    # Collar & little golden/grey bell (项圈小铃铛)
    collar_y = head_cy + hr * 0.78
    draw.arc(
        (cx - hr * 0.62, head_cy + hr * 0.50, cx + hr * 0.62, collar_y + 10),
        18,
        162,
        fill=ink,
        width=6,
    )
    bell_r = hr * 0.17
    bell_cy = collar_y + bell_r * 0.75
    draw.ellipse(
        (cx - bell_r, bell_cy - bell_r, cx + bell_r, bell_cy + bell_r),
        fill=175,
        outline=ink,
        width=3,
    )
    draw.line((cx - bell_r + 2, bell_cy - 2, cx + bell_r - 2, bell_cy - 2), fill=ink, width=2)
    draw.ellipse((cx - 2.5, bell_cy + 1, cx + 2.5, bell_cy + 6), fill=ink)

    # Head drawn on top of collar
    _draw_tabby_cat_head(img, draw, cx, head_cy, hr, ink=ink, paper=paper)


def _sample_svg_path_points(d_attr: str) -> list[tuple[list[tuple[float, float]], bool]]:
    """Lightweight SVG path tokenizer supporting M/L/H/V/Q/C/Z for schematic fallback."""
    tokens = re.findall(r"[MLHVQCZmlhvqcz]|-?\d+(?:\.\d+)?", d_attr)
    subpaths: list[tuple[list[tuple[float, float]], bool]] = []
    cur: list[tuple[float, float]] = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    idx = 0
    cmd = ""
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.isalpha():
            cmd = tok
            idx += 1
            if cmd in ("Z", "z"):
                if cur:
                    subpaths.append((cur, True))
                    cur = []
                cx, cy = sx, sy
            continue
        rel = cmd.islower()
        u = cmd.upper()
        if u == "M":
            x, y = float(tokens[idx]), float(tokens[idx + 1])
            idx += 2
            if rel:
                x += cx
                y += cy
            if cur:
                subpaths.append((cur, False))
            cur = [(x, y)]
            cx, cy = x, y
            sx, sy = x, y
            cmd = "l" if rel else "L"
        elif u == "L":
            x, y = float(tokens[idx]), float(tokens[idx + 1])
            idx += 2
            if rel:
                x += cx
                y += cy
            cur.append((x, y))
            cx, cy = x, y
        elif u == "H":
            x = float(tokens[idx])
            idx += 1
            if rel:
                x += cx
            cur.append((x, cy))
            cx = x
        elif u == "V":
            y = float(tokens[idx])
            idx += 1
            if rel:
                y += cy
            cur.append((cx, y))
            cy = y
        elif u == "Q":
            x1, y1 = float(tokens[idx]), float(tokens[idx + 1])
            x2, y2 = float(tokens[idx + 2]), float(tokens[idx + 3])
            idx += 4
            if rel:
                x1, y1 = cx + x1, cy + y1
                x2, y2 = cx + x2, cy + y2
            p0x, p0y = cx, cy
            for step in range(1, 9):
                t = step / 8.0
                mt = 1.0 - t
                px = mt * mt * p0x + 2 * mt * t * x1 + t * t * x2
                py = mt * mt * p0y + 2 * mt * t * y1 + t * t * y2
                cur.append((px, py))
            cx, cy = x2, y2
        elif u == "C":
            x1, y1 = float(tokens[idx]), float(tokens[idx + 1])
            x2, y2 = float(tokens[idx + 2]), float(tokens[idx + 3])
            x3, y3 = float(tokens[idx + 4]), float(tokens[idx + 5])
            idx += 6
            if rel:
                x1, y1 = cx + x1, cy + y1
                x2, y2 = cx + x2, cy + y2
                x3, y3 = cx + x3, cy + y3
            p0x, p0y = cx, cy
            for step in range(1, 11):
                t = step / 10.0
                mt = 1.0 - t
                px = (mt ** 3) * p0x + 3 * (mt ** 2) * t * x1 + 3 * mt * (t ** 2) * x2 + (t ** 3) * x3
                py = (mt ** 3) * p0y + 3 * (mt ** 2) * t * y1 + 3 * mt * (t ** 2) * y2 + (t ** 3) * y3
                cur.append((px, py))
            cx, cy = x3, y3
        else:
            idx += 1
    if cur:
        subpaths.append((cur, False))
    return subpaths


def _try_render_from_game_review_svg(draw, art_name: str, cx: int, cy: int, radius: float) -> bool:
    """Fallback rasterizer: if `game_review._schematic(art_name)` knows a new clue SVG, draw it."""
    schematic_fn = getattr(game_review, "_schematic", None)
    if not callable(schematic_fn):
        return False
    try:
        svg_markup = schematic_fn(art_name)
    except Exception:
        return False
    if not isinstance(svg_markup, str) or "<svg" not in svg_markup:
        return False
    try:
        root = ET.fromstring(svg_markup)
    except ET.ParseError:
        return False

    # Map viewBox 120x80 centered at (60, 40) -> target centered at (cx, cy) with radius
    scale = radius / 36.0
    ink = 20
    light = 225

    def _tx(x: float, y: float) -> tuple[float, float]:
        return cx + (x - 60.0) * scale, cy + (y - 40.0) * scale

    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        fill_attr = (elem.attrib.get("fill") or "").strip().lower()
        has_dark_fill = fill_attr not in ("", "none", "#fff", "#ffffff", "white")
        fill_val = ink if fill_attr in ("#252525", "#000", "#000000", "black") else (light if has_dark_fill else None)
        if tag == "circle":
            x, y = _tx(float(elem.attrib["cx"]), float(elem.attrib["cy"]))
            rr = float(elem.attrib["r"]) * scale
            draw.ellipse((x - rr, y - rr, x + rr, y + rr), fill=fill_val, outline=ink, width=3)
        elif tag == "ellipse":
            x, y = _tx(float(elem.attrib["cx"]), float(elem.attrib["cy"]))
            rx = float(elem.attrib["rx"]) * scale
            ry = float(elem.attrib["ry"]) * scale
            draw.ellipse((x - rx, y - ry, x + rx, y + ry), fill=fill_val, outline=ink, width=3)
        elif tag == "rect":
            x0, y0 = _tx(float(elem.attrib["x"]), float(elem.attrib["y"]))
            w = float(elem.attrib["width"]) * scale
            h = float(elem.attrib["height"]) * scale
            draw.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=4, fill=fill_val, outline=ink, width=3)
        elif tag == "line":
            x1, y1 = _tx(float(elem.attrib["x1"]), float(elem.attrib["y1"]))
            x2, y2 = _tx(float(elem.attrib["x2"]), float(elem.attrib["y2"]))
            draw.line((x1, y1, x2, y2), fill=ink, width=3)
        elif tag in ("polygon", "polyline"):
            nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", elem.attrib.get("points", ""))]
            pts = [_tx(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                if tag == "polygon":
                    draw.polygon(pts, fill=fill_val or light, outline=ink, width=3)
                else:
                    draw.line(pts, fill=ink, width=3)
        elif tag == "path" and elem.attrib.get("d"):
            for pts_raw, closed in _sample_svg_path_points(elem.attrib["d"]):
                pts = [_tx(px, py) for px, py in pts_raw]
                if len(pts) >= 3 and closed:
                    draw.polygon(pts, fill=fill_val, outline=ink, width=3)
                elif len(pts) >= 2:
                    draw.line(pts, fill=ink, width=3)
    return True


def _draw_course_symbol(draw, art_name: str, cx: int, cy: int, radius: float, *, img=None) -> None:
    scale = 1.0
    base = art_name
    if art_name in game_pack.SIZED_ART or re.search(r"_(small|medium|large)$", art_name):
        cand_base, size_tag = art_name.rsplit("_", 1)
        if size_tag in ("small", "medium", "large") and cand_base in ("circle", "square", "triangle", "star", "heart"):
            base = cand_base
            scale = {"small": 0.54, "medium": 0.78, "large": 1.0}[size_tag]
    r = float(radius) * scale
    ink = 18
    mid = 120
    light = 216
    lw = max(5, min(7, round(r * 0.078)))
    lw_sub = max(4, lw - 1)
    lw_heavy = min(8, lw + 1)

    if base == "circle":
        cr = r * 0.88
        draw.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=light, outline=ink, width=lw)
    elif base == "square":
        s = r * 0.82
        draw.rounded_rectangle((cx - s, cy - s, cx + s, cy + s), radius=max(7, round(r * 0.12)), fill=light, outline=ink, width=lw)
    elif base == "triangle":
        pts = [(cx, cy - r * 0.88), (cx + r * 0.92, cy + r * 0.80), (cx - r * 0.92, cy + r * 0.80)]
        draw.polygon(pts, fill=light, outline=ink, width=lw)
    elif base == "star":
        sr = r * 0.92
        pts = []
        for k in range(10):
            rr = sr if k % 2 == 0 else sr * 0.45
            ang = -math.pi / 2 + k * math.pi / 5
            pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
        draw.polygon(pts, fill=light, outline=ink, width=lw)
    elif base == "heart":
        hr = r * 0.92
        pts = []
        for deg in range(0, 360, 6):
            t = math.radians(deg)
            x = 16 * (math.sin(t) ** 3)
            y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x * (hr / 17.5), cy + r * 0.04 + y * (hr / 17.5)))
        draw.polygon(pts, fill=light, outline=ink, width=lw)
    elif base.startswith("dots") and base[4:].isdigit():
        n = int(base[4:])
        layouts = {
            1: [(0.0, 0.0)],
            2: [(-0.48, 0.0), (0.48, 0.0)],
            3: [(-0.54, 0.34), (0.0, -0.38), (0.54, 0.34)],
            4: [(-0.46, -0.44), (0.46, -0.44), (-0.46, 0.44), (0.46, 0.44)],
            5: [(-0.54, -0.50), (0.54, -0.50), (0.0, 0.0), (-0.54, 0.50), (0.54, 0.50)],
            6: [(-0.52, -0.46), (0.0, -0.46), (0.52, -0.46), (-0.52, 0.46), (0.0, 0.46), (0.52, 0.46)],
        }
        dr = max(11.0, r * 0.27)
        hl = max(2.5, dr * 0.26)
        for dx, dy in layouts[n]:
            px, py = cx + dx * r, cy + dy * r
            draw.ellipse((px - dr, py - dr, px + dr, py + dr), fill=ink, outline=ink)
            draw.ellipse((px - dr * 0.38 - hl, py - dr * 0.38 - hl, px - dr * 0.38 + hl, py - dr * 0.38 + hl), fill=255)
    elif base.startswith("blocks") and base[6:].isdigit():
        n = int(base[6:])
        bw = r * 1.12
        gap = max(3.0, r * 0.05)
        bh = max(15.0, min(r * 0.44, (r * 1.72 - (n - 1) * gap) / max(n, 2)))
        total_h = n * bh + (n - 1) * gap
        top_y = cy - total_h / 2
        stud_r = max(4.0, bh * 0.18)
        for idx in range(n):
            y0 = top_y + idx * (bh + gap)
            fill_col = 180 if idx % 2 == 0 else 234
            draw.rounded_rectangle(
                (cx - bw / 2, y0, cx + bw / 2, y0 + bh),
                radius=max(5, round(bh * 0.22)),
                fill=fill_col,
                outline=ink,
                width=lw_sub,
            )
            draw.ellipse((cx - stud_r, y0 + bh / 2 - stud_r, cx + stud_r, y0 + bh / 2 + stud_r), fill=ink)
    elif base in ("ball_big", "ball_small"):
        br = r * (0.90 if base == "ball_big" else 0.50)
        draw.ellipse((cx - br, cy - br, cx + br, cy + br), fill=light, outline=ink, width=lw)
        draw.pieslice((cx - br, cy - br, cx + br, cy + br), 200, 340, fill=176, outline=ink, width=lw_sub)
        draw.arc((cx - br, cy - br * 0.35, cx + br, cy + br * 0.35), 0, 180, fill=ink, width=lw_sub)
        draw.ellipse((cx - br * 0.36, cy - br * 0.56, cx - br * 0.12, cy - br * 0.32), fill=255)
    elif base == "cat":
        _draw_tabby_cat_head(img, draw, cx, cy + r * 0.08, r * 0.78, ink=ink, paper=255)
    elif base == "dog":
        hr = r * 0.80
        for sx in (-1, 1):
            draw.ellipse((cx + sx * hr * 0.86 - hr * 0.30, cy - hr * 0.46, cx + sx * hr * 0.86 + hr * 0.30, cy + hr * 0.68), fill=mid, outline=ink, width=lw_sub)
        draw.ellipse((cx - hr * 0.86, cy - hr * 0.74, cx + hr * 0.86, cy + hr * 0.86), fill=255, outline=ink, width=lw)
        er = max(6.0, hr * 0.18)
        for sx in (-1, 1):
            ex, ey = cx + sx * hr * 0.34, cy - hr * 0.12
            draw.ellipse((ex - er * 0.9, ey - er, ex + er * 0.9, ey + er), fill=ink)
            draw.ellipse((ex - er * 0.5, ey - er * 0.6, ex - er * 0.05, ey - er * 0.15), fill=255)
        draw.ellipse((cx - hr * 0.20, cy + hr * 0.08, cx + hr * 0.20, cy + hr * 0.32), fill=ink)
        draw.arc((cx - hr * 0.34, cy + hr * 0.20, cx + hr * 0.34, cy + hr * 0.58), 15, 165, fill=ink, width=lw_sub)
    elif base == "bird":
        br = r * 0.78
        draw.polygon([(cx - br * 1.18, cy - br * 0.08), (cx - br * 0.58, cy + br * 0.12), (cx - br * 1.04, cy + br * 0.56)], fill=mid, outline=ink, width=lw_sub)
        draw.ellipse((cx - br * 0.78, cy - br * 0.42, cx + br * 0.68, cy + br * 0.72), fill=255, outline=ink, width=lw)
        draw.arc((cx - br * 0.46, cy - br * 0.06, cx + br * 0.28, cy + br * 0.50), 15, 168, fill=ink, width=lw_sub)
        draw.ellipse((cx + br * 0.12, cy - br * 0.86, cx + br * 0.92, cy - br * 0.08), fill=255, outline=ink, width=lw)
        draw.polygon([(cx + br * 0.86, cy - br * 0.56), (cx + br * 1.24, cy - br * 0.40), (cx + br * 0.86, cy - br * 0.24)], fill=ink)
        er = max(5.0, br * 0.14)
        ex, ey = cx + br * 0.54, cy - br * 0.52
        draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=ink)
        draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.10, ey), fill=255)
    elif base == "fish":
        fr = r * 0.82
        draw.polygon([(cx - fr * 0.72, cy), (cx - fr * 1.22, cy - fr * 0.56), (cx - fr * 1.22, cy + fr * 0.56)], fill=light, outline=ink, width=lw_sub)
        draw.ellipse((cx - fr * 0.80, cy - fr * 0.58, cx + fr * 0.98, cy + fr * 0.58), fill=255, outline=ink, width=lw)
        er = max(5.5, fr * 0.15)
        ex, ey = cx + fr * 0.44, cy - fr * 0.12
        draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=ink)
        draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.10, ey), fill=255)
        draw.arc((cx - fr * 0.20, cy - fr * 0.38, cx + fr * 0.22, cy + fr * 0.38), 110, 250, fill=ink, width=lw_sub)
    elif base in ("rabbit", "bunny"):
        rr = r * 0.70
        cy_r = cy + r * 0.18
        for sx in (-1, 1):
            draw.ellipse((cx + sx * rr * 0.40 - rr * 0.24, cy_r - rr * 1.50, cx + sx * rr * 0.40 + rr * 0.24, cy_r - rr * 0.18), fill=255, outline=ink, width=lw_sub)
            draw.ellipse((cx + sx * rr * 0.40 - rr * 0.11, cy_r - rr * 1.28, cx + sx * rr * 0.40 + rr * 0.11, cy_r - rr * 0.38), fill=178)
        draw.ellipse((cx - rr * 0.94, cy_r - rr * 0.44, cx + rr * 0.94, cy_r + rr * 0.94), fill=255, outline=ink, width=lw)
        er = max(5.5, rr * 0.17)
        for sx in (-1, 1):
            ex, ey = cx + sx * rr * 0.36, cy_r + rr * 0.12
            draw.ellipse((ex - er * 0.88, ey - er, ex + er * 0.88, ey + er), fill=ink)
            draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.12, ey - er * 0.05), fill=255)
        draw.polygon([(cx - rr * 0.13, cy_r + rr * 0.32), (cx + rr * 0.13, cy_r + rr * 0.32), (cx, cy_r + rr * 0.46)], fill=ink)
        draw.arc((cx - rr * 0.24, cy_r + rr * 0.38, cx, cy_r + rr * 0.62), 15, 170, fill=ink, width=lw_sub)
        draw.arc((cx, cy_r + rr * 0.38, cx + rr * 0.24, cy_r + rr * 0.62), 10, 165, fill=ink, width=lw_sub)
    elif base == "frog":
        fr = r * 0.80
        cy_f = cy + r * 0.06
        draw.ellipse((cx - fr * 0.96, cy_f - fr * 0.34, cx + fr * 0.96, cy_f + fr * 0.86), fill=light, outline=ink, width=lw)
        er = max(5.5, fr * 0.16)
        for sx in (-1, 1):
            ex, ey = cx + sx * fr * 0.50, cy_f - fr * 0.48
            draw.ellipse((ex - fr * 0.34, ey - fr * 0.34, ex + fr * 0.34, ey + fr * 0.34), fill=255, outline=ink, width=lw_sub)
            draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=ink)
            draw.ellipse((ex - er * 0.45, ey - er * 0.55, ex + er * 0.15, ey), fill=255)
        draw.arc((cx - fr * 0.56, cy_f - fr * 0.02, cx + fr * 0.56, cy_f + fr * 0.54), 12, 168, fill=ink, width=lw)
    elif base == "bee":
        br = r * 0.78
        cy_b = cy + r * 0.06
        for sx in (-1, 1):
            draw.ellipse((cx + sx * br * 0.25 - br * 0.38, cy_b - br * 0.96, cx + sx * br * 0.25 + br * 0.38, cy_b - br * 0.16), fill=255, outline=ink, width=lw_sub)
        draw.ellipse((cx - br * 0.90, cy_b - br * 0.46, cx + br * 0.90, cy_b + br * 0.56), fill=light, outline=ink, width=lw)
        for sx in (-0.28, 0.18):
            draw.line((cx + sx * br, cy_b - br * 0.42, cx + sx * br, cy_b + br * 0.52), fill=ink, width=lw_heavy)
        draw.polygon([(cx - br * 0.90, cy_b + br * 0.04), (cx - br * 1.18, cy_b - br * 0.08), (cx - br * 1.18, cy_b + br * 0.16)], fill=ink)
        er = max(5.0, br * 0.14)
        draw.ellipse((cx + br * 0.50 - er, cy_b - br * 0.08 - er, cx + br * 0.50 + er, cy_b - br * 0.08 + er), fill=ink)
        draw.line((cx + br * 0.55, cy_b - br * 0.42, cx + br * 0.78, cy_b - br * 0.80), fill=ink, width=lw_sub)
    elif base == "listen":
        sr = r * 0.74
        draw.polygon(
            [
                (cx - sr * 0.95, cy - sr * 0.34),
                (cx - sr * 0.44, cy - sr * 0.34),
                (cx + sr * 0.14, cy - sr * 0.86),
                (cx + sr * 0.14, cy + sr * 0.86),
                (cx - sr * 0.44, cy + sr * 0.34),
                (cx - sr * 0.95, cy + sr * 0.34),
            ],
            fill=light,
            outline=ink,
            width=lw,
        )
        for mul in (0.54, 0.92, 1.28):
            wr = sr * mul
            draw.arc((cx - wr * 0.2, cy - wr, cx + wr * 1.22, cy + wr), -48, 48, fill=ink, width=lw)
    elif _try_delegate_game_review_draw(draw, art_name, cx, cy, radius):
        return
    elif _draw_semantic_clue_symbol(draw, base.lower(), cx, cy, r, ink=ink, mid=mid, light=light):
        return
    elif _try_render_from_game_review_svg(draw, art_name, cx, cy, radius):
        return
    else:
        raise ValueError(f"unsupported course art: {art_name!r}")


def _try_delegate_game_review_draw(draw, art_name: str, cx: int, cy: int, radius: float) -> bool:
    """Use `game_review.draw_course_art` directly when available on merged main."""
    fn = getattr(game_review, "draw_course_art", None)
    if not callable(fn):
        return False
    try:
        res = fn(draw, art_name, cx, cy, radius)
        return res is not False
    except Exception:
        return False


def _draw_semantic_clue_symbol(
    draw,
    key: str,
    cx: int,
    cy: int,
    r: float,
    *,
    ink: int = 20,
    mid: int = 125,
    light: int = 225,
) -> bool:
    """Bespoke clue & habit illustrations covering all V10 non-spoiling course icons."""
    # Shape real-world clues (`shapes_and_stars`)
    if key == "clue_shape_wheel" or "wheel" in key:
        wr = r * 0.78
        draw.ellipse((cx - wr, cy - wr, cx + wr, cy + wr), fill=255, outline=ink, width=5)
        draw.ellipse((cx - wr * 0.72, cy - wr * 0.72, cx + wr * 0.72, cy + wr * 0.72), outline=ink, width=3)
        for k in range(6):
            a = k * math.pi / 3
            draw.line((cx, cy, cx + math.cos(a) * wr * 0.72, cy + math.sin(a) * wr * 0.72), fill=ink, width=3)
        draw.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=ink)
        return True

    if key == "clue_shape_window" or "shape_window" in key:
        s = r * 0.76
        draw.rounded_rectangle((cx - s, cy - s, cx + s, cy + s), radius=6, fill=light, outline=ink, width=5)
        draw.line((cx, cy - s, cx, cy + s), fill=ink, width=4)
        draw.line((cx - s, cy, cx + s, cy), fill=ink, width=4)
        draw.line((cx - s * 1.12, cy + s, cx + s * 1.12, cy + s), fill=ink, width=5)
        return True

    if key == "clue_shape_tent" or "tent" in key:
        pts = [(cx, cy - r * 0.85), (cx + r * 0.92, cy + r * 0.72), (cx - r * 0.92, cy + r * 0.72)]
        draw.polygon(pts, fill=light, outline=ink, width=4)
        draw.polygon([(cx, cy - r * 0.05), (cx + r * 0.30, cy + r * 0.72), (cx - r * 0.30, cy + r * 0.72)], fill=ink)
        draw.line((cx, cy - r * 0.85, cx - r * 0.16, cy - r * 1.04), fill=ink, width=3)
        draw.line((cx, cy - r * 0.85, cx + r * 0.16, cy - r * 1.04), fill=ink, width=3)
        return True

    if key == "clue_shape_night_star" or "night_star" in key:
        draw.line((cx - r * 0.78, cy + r * 0.68, cx + r * 0.16, cy - r * 0.18), fill=ink, width=5)
        sx, sy, sr = cx + r * 0.34, cy - r * 0.34, r * 0.44
        pts = [
            (sx + math.cos(-math.pi / 2 + k * math.pi / 5) * (sr if k % 2 == 0 else sr * 0.44),
             sy + math.sin(-math.pi / 2 + k * math.pi / 5) * (sr if k % 2 == 0 else sr * 0.44))
            for k in range(10)
        ]
        draw.polygon(pts, fill=light, outline=ink, width=4)
        draw.arc((cx - r * 0.80, cy - r * 0.30, cx + r * 0.25, cy + r * 0.65), 160, 290, fill=mid, width=3)
        return True

    if key == "clue_shape_gift_heart" or "gift_heart" in key:
        draw.rounded_rectangle((cx - r * 0.76, cy - r * 0.50, cx + r * 0.76, cy + r * 0.54), radius=8, fill=255, outline=ink, width=4)
        draw.line((cx - r * 0.72, cy - r * 0.46, cx, cy + r * 0.06, cx + r * 0.72, cy - r * 0.46), fill=ink, width=3)
        hr = r * 0.28
        hpts = [
            (cx + 16 * (math.sin(math.radians(d)) ** 3) * (hr / 18.0),
             cy + r * 0.06 - (13 * math.cos(math.radians(d)) - 5 * math.cos(math.radians(2 * d)) - 2 * math.cos(math.radians(3 * d)) - math.cos(math.radians(4 * d))) * (hr / 18.0))
            for d in range(0, 360, 12)
        ]
        draw.polygon(hpts, fill=ink)
        return True

    # Size compare visual cues (`big_small_compare`)
    if key == "clue_size_big" or "size_big" in key:
        s_sm = r * 0.34
        s_lg = r * 0.68
        draw.rounded_rectangle((cx - r * 0.86, cy - s_sm, cx - r * 0.86 + s_sm * 2, cy + s_sm), radius=5, fill=255, outline=mid, width=3)
        draw.line((cx - r * 0.10, cy, cx + r * 0.14, cy), fill=ink, width=4)
        draw.polygon([(cx + r * 0.22, cy), (cx + r * 0.08, cy - 9), (cx + r * 0.08, cy + 9)], fill=ink)
        draw.rounded_rectangle((cx + r * 0.28, cy - s_lg * 0.85, cx + r * 0.28 + s_lg * 1.15, cy + s_lg * 0.85), radius=8, fill=light, outline=ink, width=5)
        return True

    if key == "clue_size_small" or "size_small" in key:
        s_lg = r * 0.66
        s_sm = r * 0.30
        draw.rounded_rectangle((cx - r * 0.92, cy - s_lg * 0.85, cx - r * 0.92 + s_lg * 1.15, cy + s_lg * 0.85), radius=8, fill=255, outline=mid, width=3)
        draw.line((cx - r * 0.06, cy, cx + r * 0.20, cy), fill=ink, width=4)
        draw.polygon([(cx + r * 0.28, cy), (cx + r * 0.14, cy - 9), (cx + r * 0.14, cy + 9)], fill=ink)
        draw.rounded_rectangle((cx + r * 0.36, cy - s_sm, cx + r * 0.36 + s_sm * 1.8, cy + s_sm), radius=5, fill=light, outline=ink, width=5)
        return True

    # Bee flower + honeycomb clue (`clue_bee_flower`)
    if "bee_flower" in key or "honey" in key or "hive" in key:
        fx, fy, fr = cx - r * 0.38, cy + r * 0.08, r * 0.36
        for k in range(6):
            a = k * math.pi / 3
            px, py = fx + math.cos(a) * fr * 0.65, fy + math.sin(a) * fr * 0.65
            draw.ellipse((px - fr * 0.36, py - fr * 0.36, px + fr * 0.36, py + fr * 0.36), fill=255, outline=ink, width=3)
        draw.ellipse((fx - fr * 0.28, fy - fr * 0.28, fx + fr * 0.28, fy + fr * 0.28), fill=ink)
        draw.line((fx, fy + fr * 0.68, fx, cy + r * 0.72), fill=ink, width=4)
        # Hexagon honeycomb cells on right
        for hx, hy in ((cx + r * 0.42, cy - r * 0.24), (cx + r * 0.42, cy + r * 0.26), (cx + r * 0.74, cy + 0.01)):
            hr_c = r * 0.24
            hex_pts = [(hx + math.cos(k * math.pi / 3) * hr_c, hy + math.sin(k * math.pi / 3) * hr_c) for k in range(6)]
            draw.polygon(hex_pts, fill=light, outline=ink, width=3)
        return True

    # Fish waterweeds + bubbles (`clue_fish_bubbles`)
    if "fish_bubble" in key:
        for wx, h_mul in ((cx - r * 0.48, 0.72), (cx - r * 0.16, 0.56)):
            draw.arc((wx - 16, cy - r * h_mul, wx + 16, cy + r * 0.70), 90, 270, fill=ink, width=5)
        for bx, by, br in ((cx + r * 0.32, cy + r * 0.26, 9), (cx + r * 0.48, cy - r * 0.08, 12), (cx + r * 0.28, cy - r * 0.44, 15)):
            draw.ellipse((bx - br, by - br, bx + br, by + br), fill=255, outline=ink, width=3)
        return True

    # Contrast distractor habits (`daily_good_habits`)
    if key == "habit_mud_apple":
        ar = r * 0.48
        draw.ellipse((cx - ar, cy - ar * 0.82, cx + ar, cy + ar * 0.92), fill=light, outline=ink, width=4)
        draw.line((cx, cy - ar * 0.82, cx + 6, cy - ar * 1.18), fill=ink, width=4)
        for mx, my, mr in ((-0.22, 0.05, 8), (0.18, 0.28, 9), (-0.58, -0.35, 6), (0.58, -0.25, 7)):
            draw.ellipse((cx + mx * r - mr, cy + my * r - mr, cx + mx * r + mr, cy + my * r + mr), fill=ink)
        return True

    if key == "habit_candy_jar":
        draw.rounded_rectangle((cx - r * 0.52, cy - r * 0.38, cx + r * 0.52, cy + r * 0.66), radius=12, fill=255, outline=ink, width=4)
        draw.rounded_rectangle((cx - r * 0.38, cy - r * 0.58, cx + r * 0.38, cy - r * 0.36), radius=4, fill=mid, outline=ink, width=3)
        for dx, dy in ((-0.20, 0.05), (0.18, 0.08), (-0.02, 0.36)):
            draw.ellipse((cx + dx * r - 11, cy + dy * r - 11, cx + dx * r + 11, cy + dy * r + 11), fill=light, outline=ink, width=3)
        return True

    if key == "habit_kick_ball":
        br = r * 0.38
        draw.ellipse((cx + r * 0.30 - br, cy - r * 0.15 - br, cx + r * 0.30 + br, cy - r * 0.15 + br), fill=light, outline=ink, width=4)
        draw.rounded_rectangle((cx - r * 0.78, cy + r * 0.08, cx - r * 0.22, cy + r * 0.42), radius=8, fill=ink)
        draw.line((cx - r * 0.16, cy - r * 0.05, cx - r * 0.02, cy - r * 0.22), fill=ink, width=3)
        draw.line((cx - r * 0.14, cy + r * 0.18, cx + r * 0.02, cy + r * 0.28), fill=ink, width=3)
        return True

    if key == "habit_ice_cone":
        draw.polygon([(cx - r * 0.42, cy - r * 0.02), (cx + r * 0.42, cy - r * 0.02), (cx, cy + r * 0.82)], fill=light, outline=ink, width=4)
        draw.ellipse((cx - r * 0.44, cy - r * 0.66, cx + r * 0.44, cy + r * 0.10), fill=255, outline=ink, width=4)
        draw.line((cx - r * 0.68, cy - r * 0.35, cx - r * 0.54, cy - r * 0.35), fill=ink, width=3)
        draw.line((cx + r * 0.54, cy - r * 0.35, cx + r * 0.68, cy - r * 0.35), fill=ink, width=3)
        return True

    if key == "habit_loud_drum":
        draw.rounded_rectangle((cx - r * 0.62, cy - r * 0.10, cx + r * 0.62, cy + r * 0.64), radius=8, fill=light, outline=ink, width=4)
        draw.ellipse((cx - r * 0.62, cy - r * 0.24, cx + r * 0.62, cy + r * 0.08), fill=255, outline=ink, width=4)
        draw.line((cx - r * 0.55, cy - r * 0.62, cx - r * 0.10, cy - r * 0.12), fill=ink, width=5)
        draw.line((cx + r * 0.55, cy - r * 0.62, cx + r * 0.10, cy - r * 0.12), fill=ink, width=5)
        return True

    if key == "habit_sun_hat" or ("hat" in key and "sun_hat" in key):
        draw.ellipse((cx - r * 0.88, cy + r * 0.06, cx + r * 0.88, cy + r * 0.44), fill=light, outline=ink, width=4)
        draw.pieslice((cx - r * 0.52, cy - r * 0.52, cx + r * 0.52, cy + r * 0.32), 180, 360, fill=255, outline=ink, width=4)
        return True

    if key == "clue_sneeze_nose":
        draw.arc((cx - r * 0.55, cy - r * 0.55, cx + r * 0.08, cy + r * 0.28), -65, 115, fill=ink, width=5)
        for dx, dy in ((0.28, -0.10), (0.56, -0.26), (0.58, 0.08), (0.38, 0.26)):
            draw.ellipse((cx + dx * r - 5, cy + dy * r - 5, cx + dx * r + 5, cy + dy * r + 5), fill=ink)
        return True

    if key == "habit_sleep_bed":
        draw.rounded_rectangle((cx - r * 0.82, cy - r * 0.08, cx + r * 0.82, cy + r * 0.58), radius=10, fill=light, outline=ink, width=4)
        draw.rounded_rectangle((cx - r * 0.74, cy - r * 0.34, cx - r * 0.20, cy + r * 0.02), radius=8, fill=255, outline=ink, width=3)
        draw.arc((cx - r * 0.56, cy - r * 0.22, cx - r * 0.36, cy - r * 0.06), 15, 165, fill=ink, width=3)
        return True

    # 1) Cat clue: plum-blossom paw prints + yarn ball / fishbone
    if any(k in key for k in ("paw", "yarn", "wool", "whisker", "clue_cat", "cat_clue", "fishbone")):
        # Big plum paw pad on left
        px, py = cx - r * 0.42, cy + r * 0.14
        draw.ellipse((px - r * 0.28, py - r * 0.22, px + r * 0.28, py + r * 0.24), fill=ink)
        for dx, dy in ((-0.26, -0.34), (-0.09, -0.44), (0.09, -0.44), (0.26, -0.34)):
            draw.ellipse((px + dx * r - r * 0.09, py + dy * r - r * 0.11, px + dx * r + r * 0.09, py + dy * r + r * 0.11), fill=ink)
        # Cute yarn ball on right
        yx, yy, yr = cx + r * 0.42, cy + r * 0.06, r * 0.38
        draw.ellipse((yx - yr, yy - yr, yx + yr, yy + yr), fill=light, outline=ink, width=4)
        draw.arc((yx - yr * 0.85, yy - yr * 0.5, yx + yr * 0.85, yy + yr * 0.7), 15, 165, fill=ink, width=3)
        draw.arc((yx - yr * 0.7, yy - yr * 0.85, yx + yr * 0.7, yy + yr * 0.4), 195, 345, fill=ink, width=3)
        draw.arc((yx, yy + yr * 0.4, yx + yr * 1.15, yy + yr * 1.05), 0, 160, fill=ink, width=3)
        return True

    # 2) Dog clue: bone + cozy doghouse
    if any(k in key for k in ("bone", "kennel", "doghouse", "clue_dog", "dog_clue", "leash")):
        # Doghouse roof & door
        hx, hy = cx - r * 0.34, cy + r * 0.06
        draw.polygon([(hx - r * 0.48, hy - r * 0.12), (hx, hy - r * 0.62), (hx + r * 0.48, hy - r * 0.12)], fill=mid, outline=ink, width=3)
        draw.rectangle((hx - r * 0.38, hy - r * 0.12, hx + r * 0.38, hy + r * 0.52), fill=255, outline=ink, width=3)
        draw.pieslice((hx - r * 0.18, hy + r * 0.06, hx + r * 0.18, hy + r * 0.56), 180, 360, fill=ink)
        # Chew bone on right
        bx, by = cx + r * 0.46, cy + r * 0.24
        for sx in (-1, 1):
            for sy in (-1, 1):
                draw.ellipse((bx + sx * r * 0.28 - 9, by + sy * 8 - 9, bx + sx * r * 0.28 + 9, by + sy * 8 + 9), fill=255, outline=ink, width=3)
        draw.rectangle((bx - r * 0.26, by - 7, bx + r * 0.26, by + 7), fill=255, outline=ink, width=3)
        return True

    # 3) Bird clue: branch + cozy woven nest with eggs / feather
    if any(k in key for k in ("nest", "branch", "feather", "worm", "wing", "clue_bird", "bird_clue")):
        draw.line((cx - r * 0.95, cy + r * 0.36, cx + r * 0.95, cy + r * 0.16), fill=ink, width=6)
        # Leaves on branch
        draw.ellipse((cx - r * 0.85, cy + r * 0.04, cx - r * 0.50, cy + r * 0.26), fill=mid, outline=ink, width=3)
        # Nest bowl + 2 eggs
        draw.ellipse((cx - r * 0.30, cy - r * 0.38, cx + r * 0.02, cy + r * 0.02), fill=255, outline=ink, width=3)
        draw.ellipse((cx - r * 0.02, cy - r * 0.40, cx + r * 0.30, cy + r * 0.02), fill=255, outline=ink, width=3)
        draw.chord((cx - r * 0.52, cy - r * 0.36, cx + r * 0.52, cy + r * 0.38), 0, 180, fill=light, outline=ink, width=4)
        draw.line((cx - r * 0.42, cy + r * 0.08, cx + r * 0.42, cy + r * 0.08), fill=ink, width=2)
        return True

    # 4) Fish / Frog / Pond clue: lotus leaf + water ripples + bubbles
    if any(k in key for k in ("pond", "lotus", "lily", "ripple", "bubble", "wave", "river", "water_pond", "clue_fish", "fish_clue", "clue_frog", "frog_clue")):
        # Lotus pad with notch
        draw.pieslice((cx - r * 0.72, cy - r * 0.28, cx + r * 0.48, cy + r * 0.42), 25, 345, fill=light, outline=ink, width=4)
        # Bubbles rising
        for bx, by, br in ((cx + r * 0.50, cy - r * 0.05, 8), (cx + r * 0.62, cy - r * 0.34, 11), (cx + r * 0.42, cy - r * 0.60, 7)):
            draw.ellipse((bx - br, by - br, bx + br, by + br), fill=255, outline=ink, width=3)
        # Ripples below
        draw.arc((cx - r * 0.85, cy + r * 0.42, cx + r * 0.85, cy + r * 0.76), 195, 345, fill=ink, width=3)
        return True

    # 5) Rabbit clue: crunchy carrot + grass blades
    if any(k in key for k in ("carrot", "radish", "clue_rabbit", "rabbit_clue")):
        draw.polygon([(cx - r * 0.25, cy - r * 0.28), (cx + r * 0.32, cy - r * 0.12), (cx - r * 0.18, cy + r * 0.78)], fill=light, outline=ink, width=4)
        for sx in (-0.20, 0.0, 0.20):
            draw.line((cx + r * 0.04, cy - r * 0.22, cx + r * (0.08 + sx * 1.4), cy - r * 0.68), fill=ink, width=4)
        return True

    # 6) Dirty / muddy hands clue
    if any(k in key for k in ("dirty", "mud", "messy_hand")):
        # Palm + 5 fingers + mud splatters
        draw.rounded_rectangle((cx - r * 0.42, cy - r * 0.12, cx + r * 0.42, cy + r * 0.62), radius=14, fill=255, outline=ink, width=4)
        for fx, fy in ((-0.34, -0.58), (-0.14, -0.72), (0.08, -0.72), (0.28, -0.58), (0.52, -0.10)):
            draw.rounded_rectangle((cx + fx * r - 8, cy + fy * r, cx + fx * r + 8, cy + 4), radius=6, fill=255, outline=ink, width=3)
        for mx, my, mr in ((-0.15, 0.18, 9), (0.16, 0.32, 11), (0.02, -0.02, 7), (-0.56, -0.22, 6), (0.62, 0.25, 6)):
            draw.ellipse((cx + mx * r - mr, cy + my * r - mr, cx + mx * r + mr, cy + my * r + mr), fill=ink)
        return True

    # 7) Soap / handwashing / faucet clue
    if any(k in key for k in ("soap", "wash", "sink", "faucet", "clean_hand")):
        # Faucet on top + water drop + soap bar with bubbles
        draw.line((cx - r * 0.65, cy - r * 0.55, cx + r * 0.05, cy - r * 0.55), fill=ink, width=8)
        draw.line((cx + r * 0.05, cy - r * 0.55, cx + r * 0.05, cy - r * 0.32), fill=ink, width=8)
        draw.rounded_rectangle((cx - r * 0.52, cy + r * 0.08, cx + r * 0.42, cy + r * 0.58), radius=14, fill=light, outline=ink, width=4)
        for bx, by, br in ((cx + r * 0.48, cy - r * 0.08, 12), (cx + r * 0.62, cy + r * 0.22, 9), (cx + r * 0.05, cy - r * 0.12, 7)):
            draw.ellipse((bx - br, by - br, bx + br, by + br), fill=255, outline=ink, width=3)
        return True

    # 8) Toothbrush / brushing teeth / morning wash
    if any(k in key for k in ("tooth", "brush", "paste")):
        # Toothbrush handle + bristles + clean tooth/sparkle
        draw.line((cx - r * 0.78, cy + r * 0.52, cx + r * 0.58, cy - r * 0.38), fill=ink, width=8)
        draw.polygon([(cx + r * 0.24, cy - r * 0.22), (cx + r * 0.58, cy - r * 0.44), (cx + r * 0.42, cy - r * 0.68), (cx + r * 0.08, cy - r * 0.46)], fill=255, outline=ink, width=3)
        draw.ellipse((cx - r * 0.45, cy - r * 0.58, cx - r * 0.05, cy - r * 0.18), fill=255, outline=ink, width=3)
        return True

    # 9) Scattered messy toys vs tidy toy box
    if any(k in key for k in ("scatter", "mess", "untidy", "floor_toy")):
        draw.rounded_rectangle((cx - r * 0.68, cy + r * 0.08, cx - r * 0.26, cy + r * 0.50), radius=4, fill=light, outline=ink, width=3)
        draw.polygon([(cx + r * 0.10, cy + r * 0.52), (cx + r * 0.48, cy + r * 0.52), (cx + r * 0.29, cy + r * 0.14)], fill=mid, outline=ink, width=3)
        draw.ellipse((cx - r * 0.12, cy - r * 0.45, cx + r * 0.28, cy - r * 0.05), fill=255, outline=ink, width=3)
        return True

    if any(k in key for k in ("tidy", "toy_box", "toybox", "basket", "storage")):
        draw.rounded_rectangle((cx - r * 0.68, cy - r * 0.06, cx + r * 0.68, cy + r * 0.62), radius=10, fill=light, outline=ink, width=4)
        draw.rectangle((cx - r * 0.42, cy - r * 0.42, cx - r * 0.06, cy - r * 0.06), fill=255, outline=ink, width=3)
        draw.ellipse((cx + r * 0.04, cy - r * 0.44, cx + r * 0.44, cy - r * 0.04), fill=mid, outline=ink, width=3)
        return True

    # 10) Sweets / cake / candy before bedtime
    if any(k in key for k in ("sweet", "candy", "cake", "dessert", "cookie", "biscuit")):
        # Wrapped candy / cupcake
        draw.polygon([(cx - r * 0.75, cy - r * 0.24), (cx - r * 0.38, cy), (cx - r * 0.75, cy + r * 0.24)], fill=mid, outline=ink, width=3)
        draw.polygon([(cx + r * 0.75, cy - r * 0.24), (cx + r * 0.38, cy), (cx + r * 0.75, cy + r * 0.24)], fill=mid, outline=ink, width=3)
        draw.ellipse((cx - r * 0.42, cy - r * 0.36, cx + r * 0.42, cy + r * 0.36), fill=light, outline=ink, width=4)
        return True

    # 11) Sun / sunrise / hat / sweat / water cup / moon bedtime
    if any(k in key for k in ("sunrise", "morning_sun", "sun")):
        sr = r * 0.44
        for k in range(8):
            a = k * math.pi / 4
            draw.line((cx + math.cos(a) * sr * 1.3, cy + math.sin(a) * sr * 1.3, cx + math.cos(a) * sr * 1.8, cy + math.sin(a) * sr * 1.8), fill=ink, width=4)
        draw.ellipse((cx - sr, cy - sr, cx + sr, cy + sr), fill=light, outline=ink, width=4)
        return True

    if any(k in key for k in ("cup", "water", "drink", "kettle")):
        draw.polygon([(cx - r * 0.42, cy - r * 0.48), (cx + r * 0.42, cy - r * 0.48), (cx + r * 0.32, cy + r * 0.58), (cx - r * 0.32, cy + r * 0.58)], fill=255, outline=ink, width=4)
        draw.arc((cx + r * 0.26, cy - r * 0.26, cx + r * 0.66, cy + r * 0.28), -90, 90, fill=ink, width=4)
        draw.line((cx - r * 0.34, cy - r * 0.04, cx + r * 0.34, cy - r * 0.04), fill=mid, width=3)
        return True

    if any(k in key for k in ("moon", "sleep", "bed", "night", "pillow")):
        draw.ellipse((cx - r * 0.58, cy - r * 0.58, cx + r * 0.58, cy + r * 0.58), fill=light, outline=ink, width=4)
        draw.ellipse((cx - r * 0.12, cy - r * 0.68, cx + r * 0.78, cy + r * 0.36), fill=255)
        draw.arc((cx - r * 0.12, cy - r * 0.68, cx + r * 0.78, cy + r * 0.36), 115, 265, fill=ink, width=4)
        return True

    if any(k in key for k in ("tissue", "napkin", "sneeze", "wipe")):
        draw.rounded_rectangle((cx - r * 0.62, cy + r * 0.02, cx + r * 0.62, cy + r * 0.58), radius=8, fill=light, outline=ink, width=4)
        draw.polygon([(cx - r * 0.26, cy + r * 0.04), (cx - r * 0.42, cy - r * 0.52), (cx + r * 0.05, cy - r * 0.36), (cx + r * 0.36, cy - r * 0.56), (cx + r * 0.26, cy + r * 0.04)], fill=255, outline=ink, width=3)
        return True

    if any(k in key for k in ("hat", "cap", "shade")):
        draw.ellipse((cx - r * 0.85, cy + r * 0.06, cx + r * 0.85, cy + r * 0.42), fill=light, outline=ink, width=4)
        draw.pieslice((cx - r * 0.52, cy - r * 0.52, cx + r * 0.52, cy + r * 0.32), 180, 360, fill=255, outline=ink, width=4)
        return True

    if any(k in key for k in ("envelope", "letter", "mail", "stamp", "post")):
        draw.rounded_rectangle((cx - r * 0.72, cy - r * 0.48, cx + r * 0.72, cy + r * 0.48), radius=8, fill=255, outline=ink, width=4)
        draw.line((cx - r * 0.68, cy - r * 0.44, cx, cy + r * 0.12, cx + r * 0.68, cy - r * 0.44), fill=ink, width=3)
        return True

    if any(k in key for k in ("hello", "wave", "friend", "thank", "sorry", "polite", "share")):
        # Two friendly hands / warm heart badge
        draw.ellipse((cx - r * 0.64, cy - r * 0.28, cx + r * 0.04, cy + r * 0.44), fill=255, outline=ink, width=4)
        draw.ellipse((cx - r * 0.04, cy - r * 0.28, cx + r * 0.64, cy + r * 0.44), fill=light, outline=ink, width=4)
        pts = [(cx, cy - r * 0.30), (cx - r * 0.22, cy - r * 0.58), (cx, cy - r * 0.46), (cx + r * 0.22, cy - r * 0.58)]
        draw.polygon(pts, fill=ink)
        return True

    return False


def _render_course_card(art_name: str, width: int, height: int, *, is_question: bool) -> bytes:
    image_mod, draw_mod, _ = _pil()
    img = image_mod.new("L", (width, height), 255)
    d = draw_mod.Draw(img)
    bg = 246 if is_question else 253
    d.rounded_rectangle((3, 3, width - 4, height - 4), radius=18, fill=bg, outline=18, width=5)
    if is_question:
        d.rounded_rectangle((11, 11, width - 12, height - 12), radius=12, outline=162, width=2)
    radius = min(width, height) * (0.445 if is_question else 0.45)
    _draw_course_symbol(d, art_name, width // 2, height // 2, radius, img=img)
    buf = tempfile.SpooledTemporaryFile()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.read()


def _draw_dial_select_guide_icon(draw, cx: int, cy: int, ink: int = 18) -> None:
    """Draw the firmware's amplified right-rail DialSelectPress ActionHint badge."""
    # Up arrow ▲
    draw.polygon([(cx, cy - 30), (cx - 11, cy - 17), (cx + 11, cy - 17)], fill=ink)
    # Concentric press ring ⦿
    draw.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=255, outline=ink, width=4)
    draw.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=ink)
    # Down arrow ▼
    draw.polygon([(cx, cy + 30), (cx - 11, cy + 17), (cx + 11, cy + 17)], fill=ink)


COURSE_OPTION_PAIR_TAGS_ZH: dict[tuple[str, str], str] = {
    ("habit_wash_soap", "用香皂流动水洗净手"): "洗手",
    ("habit_wash_soap", "搓出泡泡把小手洗干净"): "勤洗手",
    ("habit_mud_apple", "脏着小手直接抓东西"): "抓苹果",
    ("habit_mud_apple", "不洗手直接拿苹果啃"): "直接啃",
    ("habit_mud_apple", "往衣服袖子上乱蹭"): "蹭袖子",
    ("habit_toothbrush", "拿起小牙刷认真刷牙"): "刷牙",
    ("habit_toothbrush", "早起刷牙洗脸精神好"): "刷牙洗脸",
    ("habit_candy_jar", "抱着糖果罐去睡觉"): "抱糖罐",
    ("habit_candy_jar", "赖床先吃一大把糖果"): "吃糖果",
    ("habit_candy_jar", "只吃甜甜硬糖不喝水"): "吃硬糖",
    ("habit_toy_box", "把玩具收进收纳箱"): "收玩具",
    ("habit_kick_ball", "在屋里乱踢乱丢玩具"): "乱踢球",
    ("habit_kick_ball", "在床上蹦蹦跳不肯睡"): "蹦蹦跳",
    ("habit_kick_ball", "把球踢远谁也不给碰"): "踢走球",
    ("habit_kick_ball", "拿着食物到处跑着吃"): "跑着吃",
    ("habit_tissue", "抽出干净纸巾捂嘴擦鼻"): "用纸巾",
    ("habit_sun_hat", "戴好宽檐遮阳帽"): "遮阳帽",
    ("habit_ice_cone", "空着肚子猛吃大冰块"): "吃冰块",
    ("habit_ice_cone", "一口气吞下好多冰块"): "吞冰块",
    ("habit_loud_drum", "大中午在烈日下疯跑"): "烈日疯跑",
    ("habit_loud_drum", "闭着眼乱敲鼓发脾气"): "发脾气",
    ("habit_loud_drum", "大声吵闹把朋友推开"): "吵闹推人",
    ("habit_loud_drum", "半夜敲小鼓大喊大叫"): "敲小鼓",
    ("habit_warm_water", "慢慢喝杯温白开水"): "喝温水",
    ("habit_share_hands", "双手递过去友爱轮流玩"): "轮流玩",
    ("habit_sleep_bed", "盖好星星被子安静入睡"): "盖被睡",
}

COURSE_ART_TAGS_ZH: dict[str, str] = {
    "cat": "小猫",
    "dog": "小狗",
    "bird": "小鸟",
    "fish": "小鱼",
    "rabbit": "小兔",
    "bunny": "小兔",
    "frog": "小青蛙",
    "bee": "小蜜蜂",
    "circle": "圆形",
    "square": "正方形",
    "triangle": "三角形",
    "star": "星星",
    "heart": "爱心",
    "ball_big": "大球",
    "ball_small": "小球",
    "circle_small": "小圆",
    "circle_medium": "中圆",
    "circle_large": "大圆",
    "square_small": "小方",
    "square_medium": "中方",
    "square_large": "大方",
    "triangle_small": "小三角",
    "triangle_medium": "中三角",
    "triangle_large": "大三角",
    "star_small": "小星",
    "star_medium": "中星",
    "star_large": "大星",
    "heart_small": "小爱心",
    "heart_medium": "中爱心",
    "heart_large": "大爱心",
    "blocks1": "一块积木",
    "blocks2": "两块积木",
    "blocks3": "三块积木",
    "blocks4": "四块积木",
    "blocks5": "五块积木",
    "dots1": "一个圆点",
    "dots2": "两个圆点",
    "dots3": "三个圆点",
    "dots4": "四个圆点",
    "dots5": "五个圆点",
    "habit_wash_soap": "洗手",
    "habit_mud_apple": "抓苹果",
    "habit_toothbrush": "刷牙",
    "habit_candy_jar": "抱糖罐",
    "habit_toy_box": "收玩具",
    "habit_kick_ball": "乱踢球",
    "habit_tissue": "用纸巾",
    "habit_sun_hat": "遮阳帽",
    "habit_ice_cone": "吃冰块",
    "habit_loud_drum": "敲小鼓",
    "habit_warm_water": "喝温水",
    "habit_share_hands": "轮流玩",
    "habit_sleep_bed": "盖被睡",
}

COURSE_CLUE_FALLBACK_HINTS_ZH: dict[str, str] = {
    "clue_cat_paw": "梅花肉垫脚印和小毛线球，走路静悄悄的是谁？",
    "clue_rabbit_carrot": "草丛边放着大胡萝卜和长耳朵剪影，是谁藏在里面？",
    "clue_bird_nest": "高高树枝上搭着圆草窝和小蛋宝宝，这是谁的家？",
    "clue_dog_bone": "小木屋门口放着香喷喷的肉骨头，帮家里看门的是谁？",
    "clue_fish_bubbles": "摇晃水草旁冒出圆圆小水泡，住在水里游呀游的是谁？",
    "clue_bee_flower": "花朵旁挂着六角形蜂巢，勤劳采花蜜的是谁？",
    "clue_frog_lily": "池塘里飘着大荷叶，爱蹲在上面呱呱唱歌的是谁？",
    "clue_dirty_hands": "小手沾满泥巴脏兮兮，开饭前应该先做什么？",
}

_COURSE_OPENING_PREFIX_RE = re.compile(
    r"^(?:动物侦探出发啦！|好习惯课堂开课啦！|图形小课堂热身开始！|欢迎一起比一比！|"
    r"搭高塔开始啦！|数感课堂开始啦！|进阶找线索喽！|进阶到三张卡喽！|"
    r"圆点小挑战：|最后一题大挑战：|最后一题[！：]|再看线索图：)"
)


def _short_course_option_tag_zh(art_name: str, raw_label: str = "") -> str:
    lbl = raw_label.strip()
    if (art_name, lbl) in COURSE_OPTION_PAIR_TAGS_ZH:
        return COURSE_OPTION_PAIR_TAGS_ZH[(art_name, lbl)]
    if art_name in COURSE_ART_TAGS_ZH:
        return COURSE_ART_TAGS_ZH[art_name]
    if lbl and len(lbl) <= 4:
        return lbl
    return lbl[:3] if lbl else art_name[:4]


def _concise_course_prompt_zh(prompt_text: str, question_art: str = "") -> str:
    clean = prompt_text.strip()
    if not clean:
        return COURSE_CLUE_FALLBACK_HINTS_ZH.get(question_art, "看一看上方线索图，选出对应的卡片吧")
    if "【小猫叫声" in clean:
        return "听小猫“喵喵”叫声，找一找是谁在叫？"
    if "【小狗叫声" in clean:
        return "听小狗“汪汪”叫声，找一找是谁在叫？"
    if "【小鸟叫声" in clean:
        return "听小鸟“啾啾”叫声，找一找是谁在叫？"
    clean = re.sub(r"^【[^】]+】", "", clean).strip()
    clean = _COURSE_OPENING_PREFIX_RE.sub("", clean).strip()
    # Join two short sentences cleanly on one line
    if "。" in clean[:-1]:
        clean = clean[:-1].replace("。", "，") + clean[-1]
    # Gently condense multi-clause prompts > 27 chars while keeping clue + question intact
    if len(clean) > 27 and "，" in clean:
        clauses = [c.strip() for c in clean.split("，") if c.strip()]
        if len(clauses) >= 3:
            tail2 = "，".join(clauses[-2:])
            if len(tail2) >= 12:
                clean = tail2
    # Condense extra-long 2-clause prompts (> 27 chars) so 21px-22px Bold fits cleanly on one line
    if len(clean) > 27:
        for verbose, compact_phrase in (
            ("尖顶小木屋门口放着香喷喷的大肉骨头，帮家里看门的好朋友是谁？", "木屋门口放着香喷喷肉骨头，帮家里看门的是谁？"),
            ("摇晃的水草旁边冒出一串圆圆的小水泡，住在清清河水里游呀游的是谁？", "水草旁冒出圆圆小水泡，住在河水里游呀游的是谁？"),
            ("香香的花朵旁边挂着六角形小蜂巢，飞来飞去勤劳采花蜜的是谁呀？", "花朵旁挂着六角形小蜂巢，飞来飞去采花蜜的是谁？"),
            ("阿嚏！鼻子痒痒打喷嚏流鼻涕的时候，用什么轻轻捂住擦干净最有礼貌？", "阿嚏！打喷嚏流鼻涕时，用什么捂住擦干净最有礼貌？"),
            ("跑完步满头大汗、水杯空空口渴啦，喝什么对小朋友的肚子最健康？", "跑完步满头大汗口渴啦，喝什么对小肚子最健康？"),
            ("夏天大太阳晒得热乎乎，出门去公园散步时戴上什么不怕晒伤呢？", "大太阳晒得热乎乎，出门散步戴上什么不怕晒伤？"),
            ("四条边整整齐齐，请从下面两张卡里找出和上面一样的正方形。", "四条边整整齐齐，请从下面找出一样的正方形。"),
            ("地板上散落着搭完的积木和小球，玩好玩具以后应该怎么做呢？", "地板上散落着积木和小球，玩好玩具后应该怎么做？"),
        ):
            if clean == verbose:
                clean = compact_phrase
                break
    return clean


def _draw_centered_text(draw, cx: float, y_mid: float, text: str, *, font, fill: int) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    tx = round(cx - tw / 2.0 - bbox[0])
    ty = round(y_mid - (bbox[1] + bbox[3]) / 2.0)
    draw.text((tx, ty), text, fill=fill, font=font)


COURSE_SHORT_TITLES_ZH: dict[str, str] = {
    "邮局卡片": "邮局卡片",
    "小小邮局分卡片": "小小邮局",
    "听声找动物": "听声找动物",
    "看图数一数": "看图数数",
    "认识图形与配对进阶": "认识图形",
    "图形星星找朋友": "图形配对",
    "大小比较与观察力": "大小比较",
    "大大小小比一比": "比比大小",
    "数感进阶：点数与对应": "数感点数",
    "一到五数一数": "数数课堂",
    "小动物朋友与生活习性": "动物习性",
    "积木高塔：多一个与少一个": "积木高塔",
    "搭积木算多一少一": "积木加减",
    "团团好习惯课堂": "好习惯",
}


def _short_course_title_zh(raw_title: str) -> str:
    clean = raw_title.strip()
    if clean in COURSE_SHORT_TITLES_ZH:
        return COURSE_SHORT_TITLES_ZH[clean]
    if "：" in clean:
        clean = clean.split("：", 1)[0].strip()
    return clean if len(clean) <= 5 else clean[:4]


def _render_course_screen(
    round_idx: int,
    round_total: int,
    question_art: str,
    options: list[dict],
    *,
    course_title: str = "",
    prompt_text: str = "",
) -> bytes:
    """Render an eye-friendly 800x480 ePaper course screen with bold 20-24px CJK & unshrunk large icons."""
    image_mod, draw_mod, _ = _pil()
    # Warm off-white e-ink paper background ( luminance 245 )
    img = image_mod.new("L", (SCREEN_W, SCREEN_H), 245)
    d = draw_mod.Draw(img)
    ink = 18

    font_badge_20 = _load_cjk_bold_font(20)
    font_top_22 = _load_cjk_bold_font(22)
    font_top_21 = _load_cjk_bold_font(21)
    font_top_20 = _load_cjk_bold_font(20)
    font_opt_24 = _load_cjk_bold_font(24)
    font_opt_23 = _load_cjk_bold_font(23)
    font_opt_22 = _load_cjk_bold_font(22)
    font_rail_19 = _load_cjk_bold_font(19)

    # 0. Top header y in [4..38]:
    #    - Left high-contrast badge above TuanTuan's head (`20px` Bold, e.g. `动物习性 1/10`)
    #    - Right wide co-learning question bar (`21px-22px` Bold, single-line without shrinking stem box!)
    if font_badge_20 is not None and font_top_20 is not None:
        short_title = _short_course_title_zh(course_title or "启蒙课")
        badge_txt = f"{short_title} {round_idx}/{max(round_total, 1)}"
        badge_w = math.ceil(d.textlength(badge_txt, font=font_badge_20) + 24.0)
        bx0, by0, by1 = 16, 4, 38
        bx1 = bx0 + badge_w
        d.rounded_rectangle((bx0, by0, bx1, by1), radius=11, fill=ink, outline=ink, width=2)
        _draw_centered_text(d, (bx0 + bx1) / 2.0, 21.0, badge_txt, font=font_badge_20, fill=255)

        qx_bar0 = bx1 + 8
        qx_bar1 = 786
        avail_q_px = float(qx_bar1 - qx_bar0 - 24)
        concise_q = _concise_course_prompt_zh(prompt_text, question_art)
        chosen_top_font = font_top_20
        for cand_f in (font_top_22, font_top_21, font_top_20):
            if cand_f is not None and d.textlength(concise_q, font=cand_f) <= avail_q_px:
                chosen_top_font = cand_f
                break
        fitted_q = tuantuan_series._fit_single_line_zh(d, concise_q, chosen_top_font, avail_q_px)
        d.rounded_rectangle((qx_bar0, by0, qx_bar1, by1), radius=11, fill=253, outline=ink, width=3)
        _draw_centered_text(d, (qx_bar0 + qx_bar1) / 2.0, 21.0, fitted_q, font=chosen_top_font, fill=0)

    # 1. Left: bold half-body tabby TuanTuan (100% unshrunk: cx=148, head_cy=132, hr=66.0)
    _draw_halfbody_tuantuan(img, d, cx=148, head_cy=132, hr=66.0)

    # 2. Center: enlarged visual question stem box (100% unshrunk: 304, 42, w=376, h=224 -> bottom 266, radius=96.0)
    qx0, qy0, qx1, qy1 = 304, 42, 680, 266
    d.rounded_rectangle((qx0, qy0, qx1, qy1), radius=26, fill=253, outline=ink, width=6)
    d.rounded_rectangle((qx0 + 9, qy0 + 9, qx1 - 9, qy1 - 9), radius=18, outline=178, width=2)
    _draw_course_symbol(
        d,
        question_art,
        (qx0 + qx1) // 2,
        (qy0 + qy1) // 2,
        radius=96.0,
        img=img,
    )

    # 3. Right rail: full-size progress dots + DialSelectPress icon in y=[46..188],
    #    freeing pure blank space y=[196..254] right below for 19px Bold `拨轮选卡 / 短按确认`!
    dots_n = min(max(round_total, 1), 12)
    cols = 2 if dots_n > 6 else 1
    rows_per_col = math.ceil(dots_n / cols)
    row_step = 29 if rows_per_col <= 5 else 25
    start_py = 56 if rows_per_col <= 5 else 54
    for k in range(dots_n):
        col = k // rows_per_col
        row = k % rows_per_col
        px = (706 + col * 30) if cols == 2 else 720
        py = start_py + row * row_step
        r_num = k + 1
        if r_num < round_idx:
            d.ellipse((px - 8, py - 8, px + 8, py + 8), fill=ink, outline=ink)
        elif r_num == round_idx:
            d.ellipse((px - 11, py - 11, px + 11, py + 11), fill=255, outline=ink, width=3)
            d.ellipse((px - 5, py - 5, px + 5, py + 5), fill=ink)
        else:
            d.ellipse((px - 8, py - 8, px + 8, py + 8), fill=255, outline=ink, width=3)

    _draw_dial_select_guide_icon(d, cx=772, cy=118, ink=ink)
    if font_rail_19 is not None:
        _draw_centered_text(d, 745.0, 211.0, "拨轮选卡", font=font_rail_19, fill=0)
        _draw_centered_text(d, 745.0, 238.0, "短按确认", font=font_rail_19, fill=0)

    # Note: y in [266..284] is preserved as a clean 18px pure paper breathing band!

    # 4. Bottom: enlarged option cards y in [284..470] (height 186px; w=280 for 2 opts, w=242 for 3 opts)
    #    Option artwork keeps 100% full radius (74.0 / 72.0) while bottom blank band displays 23-24px Bold Chinese!
    count = len(options)
    if count <= 2:
        card_w = 280
        gap = 48
    else:
        card_w = 242
        gap = 20
    total_w = count * card_w + (count - 1) * gap
    start_x = (SCREEN_W - total_w) // 2
    oy0, oy1 = 284, 470
    if font_opt_22 is not None:
        sym_cy = 358
        sym_radius = 74.0 if count <= 2 else 72.0
    else:
        sym_cy = (oy0 + oy1) // 2
        sym_radius = 76.0

    for idx, opt in enumerate(options):
        x0 = start_x + idx * (card_w + gap)
        x1 = x0 + card_w
        if idx == 0:
            # Firmware's signature double-rounded highlight ring around the active dial card
            d.rounded_rectangle((x0 - 7, oy0 - 7, x1 + 7, oy1 + 7), radius=26, fill=245, outline=ink, width=6)
            d.rounded_rectangle((x0 + 2, oy0 + 2, x1 - 2, oy1 - 2), radius=18, fill=253, outline=ink, width=4)
        else:
            d.rounded_rectangle((x0, oy0, x1, oy1), radius=20, fill=253, outline=ink, width=5)
        _draw_course_symbol(
            d,
            opt["art"],
            (x0 + x1) // 2,
            sym_cy,
            radius=sym_radius,
            img=img,
        )
        if font_opt_22 is not None:
            short_tag = _short_course_option_tag_zh(str(opt.get("art", "")), str(opt.get("label", "")))
            preferred_opt_font = (
                font_opt_24
                if (count <= 2 and font_opt_24 is not None and len(short_tag) <= 4)
                else font_opt_23
                if (font_opt_23 is not None and len(short_tag) <= 4)
                else font_opt_22
            )
            short_tag = tuantuan_series._fit_single_line_zh(d, short_tag, preferred_opt_font, float(card_w - 28))
            if short_tag:
                _draw_centered_text(d, (x0 + x1) / 2.0, 446.0, short_tag, font=preferred_opt_font, fill=0)

    buf = tempfile.SpooledTemporaryFile()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.read()


# --------------------------------------------------------------- exporters


def export_courses(output_dir: Path, engine: BatchSpeechEngine) -> dict:
    games_dir = ROOT / "curriculum" / "games"
    cards_dir = output_dir / "courses" / "cards"
    clips_dir = output_dir / "courses" / "clips"
    cards_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)

    rendered_arts: set[str] = set()
    animal_call_map = {text: animal for animal, text in ANIMAL_PROMPTS.items()}
    base_question_wav = clips_dir / "listen_who_is_calling.wav"
    engine.enqueue("听一听，是谁在叫？", base_question_wav, role="story_sister")

    courses_out: list[dict] = []
    deferred_animal_prompts: list[tuple[str, Path]] = []

    for slug, is_v10_new in COURSE_SPECS:
        lesson_path = games_dir / f"{slug}.lesson.json"
        lesson = validate_lesson(json.loads(lesson_path.read_text(encoding="utf-8")))
        course_dir = output_dir / "courses" / slug
        course_dir.mkdir(parents=True, exist_ok=True)

        guidance = lesson.get("guidance") or PILOT_GUIDANCE_SUPPLEMENTS[slug]
        guidance_source = "lesson_json" if "guidance" in lesson else "preview_supplement_draft"

        opening_rel = f"courses/{slug}/opening.wav"
        opening_target = output_dir / opening_rel
        engine.enqueue(guidance["opening"], opening_target, role="story_sister")

        feedback_out: dict[str, dict] = {}
        for slot_name, slot_id in game_pack.SESSION_CLIPS.items():
            fb_text = guidance[slot_name]
            fb_rel = f"courses/{slug}/feedback_{slot_name}.wav"
            engine.enqueue(fb_text, output_dir / fb_rel, role="story_sister")
            feedback_out[slot_name] = {
                "slot_id": slot_id,
                "trigger_zh": SESSION_CUES[slot_name],
                "text": fb_text,
                "audio": fb_rel,
            }

        lesson_skills = sorted({r["skill"] for r in lesson["rounds"]})
        rounds_out: list[dict] = []
        total_rounds = len(lesson["rounds"])

        for r_idx, rnd in enumerate(lesson["rounds"], 1):
            q_art = rnd.get("question_art", "listen")
            if q_art not in rendered_arts:
                (cards_dir / f"q_{q_art}.png").write_bytes(
                    _render_course_card(q_art, Q_CARD_W, Q_CARD_H, is_question=True)
                )
                if q_art != "listen":
                    (cards_dir / f"opt_{q_art}.png").write_bytes(
                        _render_course_card(q_art, OPT_CARD_W, OPT_CARD_H, is_question=False)
                    )
                rendered_arts.add(q_art)

            prompt_text = rnd["prompt"]
            prompt_hash = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()[:16]
            prompt_rel = f"courses/clips/p_{prompt_hash}.wav"
            if prompt_text in animal_call_map:
                deferred_animal_prompts.append((animal_call_map[prompt_text], output_dir / prompt_rel))
            else:
                engine.enqueue(prompt_text, output_dir / prompt_rel, role="story_sister")

            opts_out: list[dict] = []
            correct_idx = -1
            for o_idx, opt in enumerate(rnd["options"]):
                o_art = opt["art"]
                if o_art not in rendered_arts:
                    (cards_dir / f"q_{o_art}.png").write_bytes(
                        _render_course_card(o_art, Q_CARD_W, Q_CARD_H, is_question=True)
                    )
                    (cards_dir / f"opt_{o_art}.png").write_bytes(
                        _render_course_card(o_art, OPT_CARD_W, OPT_CARD_H, is_question=False)
                    )
                    rendered_arts.add(o_art)
                is_right = o_art == rnd["answer"]
                if is_right:
                    correct_idx = o_idx
                lbl = opt["label"]
                lbl_hash = hashlib.sha256(lbl.encode("utf-8")).hexdigest()[:16]
                opt_audio_rel = f"courses/clips/o_{lbl_hash}.wav"
                engine.enqueue(lbl, output_dir / opt_audio_rel, role="story_sister")
                opts_out.append({
                    "index": o_idx,
                    "art": o_art,
                    "label": lbl,
                    "image": f"courses/cards/opt_{o_art}.png",
                    "audio": opt_audio_rel,
                    "is_correct": is_right,
                })

            if correct_idx < 0:
                raise ValueError(f"{slug} round {r_idx}: answer {rnd['answer']} missing in options")

            screen_rel = f"courses/{slug}/round_{r_idx:02d}_screen.png"
            (output_dir / screen_rel).write_bytes(
                _render_course_screen(
                    r_idx,
                    total_rounds,
                    q_art,
                    rnd["options"],
                    course_title=lesson["title"],
                    prompt_text=prompt_text,
                )
            )

            rounds_out.append({
                "index": r_idx,
                "kind": rnd["kind"],
                "skill": rnd["skill"],
                "skill_zh": SKILL_ICONS.get(rnd["skill"], rnd["skill"]),
                "prompt": prompt_text,
                "prompt_audio": prompt_rel,
                "question_art": q_art,
                "question_image": f"courses/cards/q_{q_art}.png",
                "screen_image": screen_rel,
                "answer_art": rnd["answer"],
                "correct_index": correct_idx,
                "correct_option_1based": correct_idx + 1,
                "options": opts_out,
            })

        courses_out.append({
            "id": slug,
            "lesson_slug": slug,
            "game_id": lesson["game_id"],
            "lesson_uid": lesson["lesson_uid"],
            "content_id": lesson["content_id"],
            "title": lesson["title"],
            "age_band": lesson["age_band"],
            "is_v10_new": is_v10_new,
            "tier": "v10" if is_v10_new else "pilot",
            "guidance_source": guidance_source,
            "skills": lesson_skills,
            "skill_labels_zh": [SKILL_ICONS.get(s, s) for s in lesson_skills],
            "status": DRAFT_STATUS,
            "approved": False,
            "opening": {
                "text": guidance["opening"],
                "audio": opening_rel,
            },
            "feedback": feedback_out,
            "round_count": len(rounds_out),
            "rounds": rounds_out,
        })

    engine.flush()

    # Attach resolved per-clip TTS provenance
    for course in courses_out:
        open_meta = engine.meta_for(output_dir / course["opening"]["audio"], default_role="story_sister")
        course["tts_engine"] = open_meta["tts_engine"]
        course["voice_name"] = open_meta["voice_name"]
        course["opening"]["tts_engine"] = open_meta["tts_engine"]
        course["opening"]["voice_name"] = open_meta["voice_name"]
        for fb in course["feedback"].values():
            m = engine.meta_for(output_dir / fb["audio"], default_role="story_sister")
            fb["tts_engine"] = m["tts_engine"]
            fb["voice_name"] = m["voice_name"]

    # Compose non-spoiling animal sound call + spoken "听一听，是谁在叫？"
    ask_pcm = _read_pcm16_wav(base_question_wav)
    gap_pcm = b"\x00\x00" * (RATE * 160 // 1000)
    seen_calls: set[Path] = set()
    for animal, out_wav in deferred_animal_prompts:
        if out_wav in seen_calls and _valid_wav_file(out_wav):
            continue
        sfx_pcm = _synth_animal_sfx_pcm(animal)
        _write_pcm16_wav(out_wav, sfx_pcm + gap_pcm + ask_pcm)
        seen_calls.add(out_wav)

    summary_voice = engine.voice_summary_dict()
    return {
        "schema": "v10-media-courses/1",
        "asset_root": "media_assets",
        "status": DRAFT_STATUS,
        "approved": False,
        **summary_voice,
        "course_count": len(courses_out),
        "total_rounds": sum(c["round_count"] for c in courses_out),
        "courses": courses_out,
    }


def _quantize_4grey_and_mono(src_img: Path, grey_png: Path, mono_png: Path | None = None) -> None:
    if src_img.suffix.lower() == ".pgm":
        _pgm_to_grey_and_mono_png(src_img, grey_png, mono_png)
        return
    image_mod, _, _ = _pil()
    with image_mod.open(src_img) as raw_img:
        lum = raw_img.convert("L")
        if lum.size != (SCREEN_W, SCREEN_H):
            lum = lum.resize((SCREEN_W, SCREEN_H))
        grey = lum.point(lambda p: 0 if p < 43 else 85 if p < 128 else 170 if p < 213 else 255)
        grey_png.parent.mkdir(parents=True, exist_ok=True)
        grey.save(grey_png, format="PNG")
        if mono_png is not None:
            mono = lum.point(lambda p: 0 if p < 150 else 255)
            mono_png.parent.mkdir(parents=True, exist_ok=True)
            mono.save(mono_png, format="PNG")


def _pgm_to_grey_and_mono_png(pgm_path: Path, grey_png: Path, mono_png: Path | None = None) -> None:
    image_mod, _, _ = _pil()
    w, h, raw = kpb2.read_pgm(pgm_path)
    img = image_mod.frombytes("L", (w, h), raw)
    grey = img.point(lambda p: 0 if p < 43 else 85 if p < 128 else 170 if p < 213 else 255)
    grey_png.parent.mkdir(parents=True, exist_ok=True)
    grey.save(grey_png, format="PNG")
    if mono_png is not None:
        mono = img.point(lambda p: 0 if p < 150 else 255)
        mono_png.parent.mkdir(parents=True, exist_ok=True)
        mono.save(mono_png, format="PNG")


def _render_animal_choice_icon(kind: str, out_png: Path) -> None:
    image_mod, draw_mod, _ = _pil()
    img = image_mod.new("L", (96, 96), 255)
    d = draw_mod.Draw(img)
    d.rounded_rectangle((2, 2, 93, 93), radius=12, fill=250, outline=0, width=5)
    if kind == "cat":
        _draw_course_symbol(d, "cat", 48, 50, 40, img=img)
    else:
        _draw_course_symbol(d, "rabbit", 48, 49, 40, img=img)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")


def _fast_stub_speak(_text: str, target: Path, *_args: Any, **_kwargs: Any) -> None:
    """Instant 0.12s placeholder WAV so `tuantuan_series.build_source` compiles images/v4 fast."""
    _write_pcm16_wav(target, b"\x00\x00" * 2880)


def _resolve_interaction_labels(book_id: str, action: str, story_page: dict, compiled_page: dict) -> tuple[str, str]:
    inter_dict = story_page.get("interaction") if isinstance(story_page.get("interaction"), dict) else {}
    btn_lbl = (
        story_page.get("button_label_zh")
        or story_page.get("action_label_zh")
        or inter_dict.get("button_label_zh")
        or inter_dict.get("label_zh")
        or compiled_page.get("button_label_zh")
    )
    inst_lbl = (
        story_page.get("instruction_zh")
        or story_page.get("action_hint_zh")
        or inter_dict.get("instruction_zh")
        or inter_dict.get("hint_zh")
        or compiled_page.get("instruction_zh")
    )
    book_specific = BOOK_INTERACTION_HINTS_ZH.get(book_id, {}).get(action)
    fallback_meta = INTERACTIVE_ACTION_META.get(action, INTERACTIVE_ACTION_META["shake"])
    if not btn_lbl:
        btn_lbl = book_specific[0] if book_specific else fallback_meta["button_label_zh"]
    if not inst_lbl:
        inst_lbl = book_specific[1] if book_specific else fallback_meta["instruction_zh"]
    return str(btn_lbl), str(inst_lbl)


def _extract_story_page_interaction(
    *,
    book_id: str,
    book_title: str = "",
    p_num: int,
    page_total: int = 0,
    story_page: dict,
    compiled_page: dict,
    compiled_dir: Path,
    before_grey_file: Path,
    output_dir: Path,
) -> dict[str, Any] | None:
    """Generic KPB2 v4 interaction extractor supporting both compiled `book.json` and raw story dicts."""
    inter_dict = story_page.get("interaction") if isinstance(story_page.get("interaction"), dict) else {}
    raw_action = (
        compiled_page.get("action")
        or story_page.get("action")
        or inter_dict.get("action")
        or inter_dict.get("kind")
        or inter_dict.get("type")
    )
    if not raw_action or not isinstance(raw_action, str):
        return None
    action = raw_action.strip().lower()
    if action in ("flip", "flip_down", "facedown"):
        action = "face_down"
    elif action in ("dial", "turn", "wheel", "dialturn"):
        action = "dial_turn"
    if action not in kpb2.PAGE_ACTIONS:
        raise ValueError(f"{book_id} page {p_num}: unsupported v4 action {action!r}")

    before_rel = f"books/{book_id}/page_{p_num:02d}_before.png"
    after_rel = f"books/{book_id}/page_{p_num:02d}_after_reveal.png"
    reveal_wav_rel = f"books/{book_id}/page_{p_num:02d}_reveal.wav"

    before_out = output_dir / before_rel
    after_out = output_dir / after_rel
    reveal_wav_out = output_dir / reveal_wav_rel
    before_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(before_grey_file, before_out)

    # 1) Prefer compiled `reveal_image` produced by `tuantuan_series.build_source`
    compiled_reveal_img = compiled_page.get("reveal_image") or compiled_page.get("after_reveal_image")
    rendered_after = False
    if isinstance(compiled_reveal_img, str) and (compiled_dir / compiled_reveal_img).is_file():
        _quantize_4grey_and_mono(compiled_dir / compiled_reveal_img, after_out)
        rendered_after = True
    else:
        # 2) Fallback: direct art spec in `story_page` (e.g. `reveal_art`, `after_art`, `interaction.reveal_art`)
        reveal_art_spec = (
            story_page.get("reveal_art")
            or story_page.get("after_reveal_art")
            or story_page.get("after_art")
            or inter_dict.get("reveal_art")
            or inter_dict.get("after_reveal_art")
            or inter_dict.get("after_art")
            or inter_dict.get("art")
        )
        if isinstance(reveal_art_spec, dict):
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                tmp_after = Path(tf.name)
            try:
                tuantuan_series.render_page(
                    reveal_art_spec,
                    tmp_after,
                    caption_text=str(story_page.get("text", "")),
                    book_id=book_id,
                    book_title=book_title,
                    page_number=p_num,
                    page_total=page_total,
                    action=action,
                    revealed=True,
                    question=story_page.get("question"),
                )
                _quantize_4grey_and_mono(tmp_after, after_out)
                rendered_after = True
            finally:
                tmp_after.unlink(missing_ok=True)

    if not rendered_after:
        raise ValueError(f"{book_id} page {p_num}: action {action!r} missing reveal_image / reveal_art")

    # Reveal audio: prefer compiled `reveal_audio` WAV if valid, else procedural chime
    compiled_reveal_aud = compiled_page.get("reveal_audio") or inter_dict.get("reveal_audio")
    if isinstance(compiled_reveal_aud, str) and _valid_wav_file(compiled_dir / compiled_reveal_aud):
        shutil.copyfile(compiled_dir / compiled_reveal_aud, reveal_wav_out)
    else:
        _write_pcm16_wav(reveal_wav_out, _synth_reveal_chime_pcm(action))

    btn_lbl, inst_lbl = _resolve_interaction_labels(book_id, action, story_page, compiled_page)
    return {
        "action": action,
        "action_code": kpb2.PAGE_ACTIONS[action],
        "button_label_zh": btn_lbl,
        "instruction_zh": inst_lbl,
        "before_image": before_rel,
        "after_reveal_image": after_rel,
        "reveal_audio": reveal_wav_rel,
    }


def export_books(
    output_dir: Path,
    engine: BatchSpeechEngine,
    *,
    extra_stories: list[dict] | None = None,
) -> dict:
    stories_root = ROOT / "curriculum" / "stories" / "tuantuan"
    story_paths = [
        *sorted(stories_root.glob("*.story.json")),
        *sorted((stories_root / "specials").glob("*.story.json")),
    ]
    stories = [json.loads(p.read_text(encoding="utf-8")) for p in story_paths]
    if extra_stories:
        stories.extend(extra_stories)
    stories.sort(key=kpb2.shelf_key)

    books_out: list[dict] = []
    cues_jobs: list[tuple[str, list[dict], Path, str]] = []

    with tempfile.TemporaryDirectory(prefix="v10_tuantuan_src_") as src_ws_str:
        src_ws = Path(src_ws_str)
        for story in stories:
            tuantuan_series.check_story(story)
            book_id = story["book_id"]
            book_dir = output_dir / "books" / book_id
            book_dir.mkdir(parents=True, exist_ok=True)

            compiled_book_dir = src_ws / book_id
            compiled_pages_by_num: dict[int, dict] = {}
            try:
                with patch.object(tuantuan_series, "speak", _fast_stub_speak):
                    compiled_json = tuantuan_series.build_source(
                        story, compiled_book_dir, "tone", approve=False
                    )
                compiled_doc = json.loads(compiled_json.read_text(encoding="utf-8"))
                for cp in compiled_doc.get("pages", []):
                    if isinstance(cp, dict) and isinstance(cp.get("number"), int):
                        compiled_pages_by_num[cp["number"]] = cp
            except Exception:
                compiled_pages_by_num = {}

            pages = story["pages"]
            questions_all = [p["question"] for p in pages if "question" in p]
            branching = any("goto" in o for q in questions_all for o in q["options"])
            has_comp = any("answer" in q for q in questions_all)
            has_like = any("like_topic" in q for q in questions_all)
            bedtime_ready = len(questions_all) == 0 and not branching and len(pages) <= 8
            is_v10_new = book_id in V10_BOOK_IDS

            if branching:
                category, category_zh = "branching", "分支选择绘本"
            elif has_comp:
                category, category_zh = "comprehension", "阅读理解绘本"
            elif bedtime_ready or book_id in ("tuantuan_sleep", "tuantuan_moon"):
                category, category_zh = "bedtime", "睡前轻柔绘本"
            else:
                category, category_zh = "story", "亲子共读绘本"

            book_voice_role = (
                "bedtime_warm"
                if (category == "bedtime" or book_id in ("tuantuan_sleep", "tuantuan_moon"))
                else "story_sister"
            )

            rendered_icons: set[str] = set()
            pages_out: list[dict] = []
            page_total = len(pages)
            has_interactive = False

            for p_num, page in enumerate(pages, 1):
                compiled_page = compiled_pages_by_num.get(p_num, {})
                grey_rel = f"books/{book_id}/page_{p_num:02d}_grey.png"
                mono_rel = f"books/{book_id}/page_{p_num:02d}_mono.png"
                grey_file = output_dir / grey_rel
                mono_file = output_dir / mono_rel

                compiled_img_name = compiled_page.get("image")
                if isinstance(compiled_img_name, str) and (compiled_book_dir / compiled_img_name).is_file():
                    _quantize_4grey_and_mono(compiled_book_dir / compiled_img_name, grey_file, mono_file)
                else:
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                        raw_tmp = Path(tf.name)
                    try:
                        tuantuan_series.render_page(
                            page["art"],
                            raw_tmp,
                            caption_text=str(page.get("text", "")),
                            book_id=book_id,
                            book_title=str(story.get("title", "")),
                            page_number=p_num,
                            page_total=page_total,
                            action=page.get("action"),
                            revealed=False,
                            question=page.get("question"),
                        )
                        _quantize_4grey_and_mono(raw_tmp, grey_file, mono_file)
                    finally:
                        raw_tmp.unlink(missing_ok=True)

                interaction_out = _extract_story_page_interaction(
                    book_id=book_id,
                    book_title=str(story.get("title", "")),
                    p_num=p_num,
                    page_total=page_total,
                    story_page=page,
                    compiled_page=compiled_page,
                    compiled_dir=compiled_book_dir,
                    before_grey_file=grey_file,
                    output_dir=output_dir,
                )
                if interaction_out is not None:
                    has_interactive = True

                audio_rel = f"books/{book_id}/page_{p_num:02d}.wav"
                audio_file = output_dir / audio_rel
                page_role = "bedtime_warm" if ("narration" in page or book_voice_role == "bedtime_warm") else book_voice_role
                if "narration" in page and not engine.quick:
                    cues_jobs.append((page["text"], page["narration"], audio_file, page_role))
                    for cue in page["narration"]:
                        if "text" in cue:
                            cue_target = engine.cache_dir / f"cue_{hashlib.sha256(cue['text'].encode('utf-8')).hexdigest()[:16]}.wav"
                            engine.enqueue(cue["text"], cue_target, role=page_role)
                else:
                    engine.enqueue(page["text"], audio_file, role=page_role)

                raw_next = page.get("next")
                if raw_next in (kpb2.NEXT_END, "end") or (raw_next is None and p_num == page_total):
                    next_page = None
                    is_ending = True
                else:
                    next_page = int(raw_next) if raw_next else (p_num + 1)
                    is_ending = False

                q_out = None
                if "question" in page:
                    q = page["question"]
                    q_audio_rel = f"books/{book_id}/q_{p_num:02d}.wav"
                    engine.enqueue(q["prompt"], output_dir / q_audio_rel, role=book_voice_role)
                    if any("goto" in o for o in q["options"]):
                        q_kind = "branch"
                    elif "answer" in q:
                        q_kind = "comprehension"
                    else:
                        q_kind = "preference"

                    correct_key = q.get("answer")
                    correct_index = None
                    q_opts_out: list[dict] = []
                    for o_idx, opt in enumerate(q["options"]):
                        icon_kind = opt["icon"]
                        icon_rel = f"books/{book_id}/icon_{icon_kind}.png"
                        if icon_kind not in rendered_icons:
                            compiled_icon = compiled_book_dir / f"icon_{icon_kind}.png"
                            if compiled_icon.is_file():
                                (output_dir / icon_rel).parent.mkdir(parents=True, exist_ok=True)
                                shutil.copyfile(compiled_icon, output_dir / icon_rel)
                            else:
                                tuantuan_series.render_icon(icon_kind, output_dir / icon_rel)
                            rendered_icons.add(icon_kind)
                        opt_wav_rel = f"books/{book_id}/opt_{p_num:02d}_{opt['key']}.wav"
                        engine.enqueue(opt["label"], output_dir / opt_wav_rel, role=book_voice_role)
                        is_right = (correct_key is not None and opt["key"] == correct_key)
                        if is_right:
                            correct_index = o_idx
                        goto_val = opt.get("goto")
                        goto_page = 1 if goto_val == "restart" else (int(goto_val) if goto_val else None)
                        q_opts_out.append({
                            "index": o_idx,
                            "key": opt["key"],
                            "label": opt["label"],
                            "icon": icon_rel,
                            "audio": opt_wav_rel,
                            "x": opt["x"],
                            "y": opt["y"],
                            "goto": goto_page,
                            "is_correct": is_right,
                            "like": bool(opt.get("like", False)),
                        })

                    q_out = {
                        "kind": q_kind,
                        "prompt": q["prompt"],
                        "prompt_audio": q_audio_rel,
                        "correct_key": correct_key,
                        "correct_index": correct_index,
                        "like_topic": q.get("like_topic"),
                        "options": q_opts_out,
                    }
                    if q_kind == "branch":
                        next_page = None

                page_image_rel = interaction_out["before_image"] if interaction_out else grey_rel
                pages_out.append({
                    "number": p_num,
                    "text": page["text"],
                    "image": page_image_rel,
                    "mono_image": mono_rel,
                    "audio": audio_rel,
                    "voice_role": page_role,
                    "next_page": next_page,
                    "is_ending": is_ending,
                    "interaction": interaction_out,
                    "question": q_out,
                })

            badges: list[str] = []
            if has_interactive:
                badges.append("✨ 机关互动")
            if is_v10_new:
                badges.append("V10 新书")
            if branching:
                badges.append("分支选路")
            if has_comp:
                badges.append("页内理解题")
            if has_like:
                badges.append("喜好记忆互动")
            if bedtime_ready or category == "bedtime":
                badges.append("睡前轻柔")

            kpb_ver = 4 if has_interactive else (3 if (branching or story.get("series")) else 2)
            books_out.append({
                "id": book_id,
                "book_id": book_id,
                "content_id": story["content_id"],
                "title": story["title"],
                "is_v10_new": is_v10_new,
                "is_demo_fixture": False,
                "kpb_version": kpb_ver,
                "category": category,
                "category_zh": category_zh,
                "badges": badges,
                "bedtime_b4_ready": bedtime_ready and not has_interactive,
                "branching": branching,
                "interactive": has_interactive,
                "voice_role": book_voice_role,
                "series": story.get("series"),
                "note": story.get("note", ""),
                "status": DRAFT_STATUS,
                "approved": False,
                "cover_image": pages_out[0]["image"],
                "page_count": len(pages_out),
                "pages": pages_out,
            })

    # Book #12: KPB2 v4 in-page interactive demo book via make_interactive_test_book.py
    demo_book_id = make_interactive_test_book.BOOK_ID
    demo_dir = output_dir / "books" / demo_book_id
    demo_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="v10_kpb4_") as tmp:
        ws = Path(tmp)
        src_json = make_interactive_test_book.write_source(ws)
        blob, _, _ = kpb2.compile_book(src_json)
        parsed_v4 = kpb2.parse(blob)
        if parsed_v4["version"] != 4 or not parsed_v4["interactive"]:
            raise RuntimeError("KPB2 v4 demo verification failed")
        src_doc = json.loads(src_json.read_text(encoding="utf-8"))

        demo_pages_out: list[dict] = []
        total_demo = len(src_doc["pages"])
        for p_item in src_doc["pages"]:
            p_num = p_item["number"]
            before_rel = f"books/{demo_book_id}/page_{p_num:02d}_before.png"
            mono_rel = f"books/{demo_book_id}/page_{p_num:02d}_mono.png"
            _quantize_4grey_and_mono(ws / p_item["image"], output_dir / before_rel, output_dir / mono_rel)

            action = p_item.get("action")
            if action:
                spoken_text = INTERACTIVE_ACTION_META[action]["clean_text"]
            else:
                spoken_text = "大家都出来啦，故事讲完喽。"
            page_wav_rel = f"books/{demo_book_id}/page_{p_num:02d}.wav"
            engine.enqueue(spoken_text, output_dir / page_wav_rel, role="story_sister")

            interaction_out = None
            if action:
                after_rel = f"books/{demo_book_id}/page_{p_num:02d}_after_reveal.png"
                _quantize_4grey_and_mono(ws / p_item["reveal_image"], output_dir / after_rel)
                reveal_wav_rel = f"books/{demo_book_id}/page_{p_num:02d}_reveal.wav"
                _write_pcm16_wav(output_dir / reveal_wav_rel, _synth_reveal_chime_pcm(action))
                btn_lbl, inst_lbl = _resolve_interaction_labels(demo_book_id, action, p_item, p_item)
                interaction_out = {
                    "action": action,
                    "action_code": kpb2.PAGE_ACTIONS[action],
                    "button_label_zh": btn_lbl,
                    "instruction_zh": inst_lbl,
                    "before_image": before_rel,
                    "after_reveal_image": after_rel,
                    "reveal_audio": reveal_wav_rel,
                }

            q_out = None
            if p_item.get("questions"):
                q0 = p_item["questions"][0]
                q_wav_rel = f"books/{demo_book_id}/q_{p_num:02d}.wav"
                engine.enqueue(q0["prompt"], output_dir / q_wav_rel, role="story_sister")
                q_opts = []
                for o_idx, opt in enumerate(q0["options"]):
                    icon_rel = f"books/{demo_book_id}/icon_{opt['key']}.png"
                    _render_animal_choice_icon(opt["key"], output_dir / icon_rel)
                    opt_wav_rel = f"books/{demo_book_id}/opt_{p_num:02d}_{opt['key']}.wav"
                    engine.enqueue(opt["label"], output_dir / opt_wav_rel, role="story_sister")
                    q_opts.append({
                        "index": o_idx,
                        "key": opt["key"],
                        "label": opt["label"],
                        "icon": icon_rel,
                        "audio": opt_wav_rel,
                        "x": opt["x"],
                        "y": opt["y"],
                        "goto": None,
                        "is_correct": False,
                        "like": bool(opt.get("like", False)),
                    })
                q_out = {
                    "kind": "preference",
                    "prompt": q0["prompt"],
                    "prompt_audio": q_wav_rel,
                    "correct_key": None,
                    "correct_index": None,
                    "like_topic": q0.get("like_topic"),
                    "options": q_opts,
                }

            demo_pages_out.append({
                "number": p_num,
                "text": spoken_text,
                "raw_fixture_text": p_item["text"],
                "image": before_rel,
                "mono_image": mono_rel,
                "audio": page_wav_rel,
                "voice_role": "story_sister",
                "next_page": (p_num + 1) if p_num < total_demo else None,
                "is_ending": p_num == total_demo,
                "interaction": interaction_out,
                "question": q_out,
            })

    books_out.append({
        "id": demo_book_id,
        "book_id": demo_book_id,
        "content_id": make_interactive_test_book.CONTENT_ID,
        "title": "KPB2 v4 页内动作互动演示书",
        "is_v10_new": True,
        "is_demo_fixture": True,
        "kpb_version": 4,
        "category": "interactive_v4",
        "category_zh": "KPB2 v4 页内动作互动书",
        "badges": ["✨ 机关互动", "KPB2 v4 互动", "摇一摇 / 翻转 / 转拨轮"],
        "bedtime_b4_ready": False,
        "branching": False,
        "interactive": True,
        "voice_role": "story_sister",
        "series": None,
        "note": "展示 KPB2 v4 三类页内动作（摇一摇落苹果、翻转扣下看星星、转拨轮草丛找猫咪）的揭晓前后双画面与互动问题。",
        "status": DRAFT_STATUS,
        "approved": False,
        "cover_image": f"books/{demo_book_id}/page_01_before.png",
        "page_count": len(demo_pages_out),
        "pages": demo_pages_out,
    })

    engine.flush()

    # Compose bedtime foley + pause cues for full-fidelity runs
    for full_text, cues, out_wav, cue_role in cues_jobs:
        def _copy_cached_sentence(line_text: str, dest: Path, _role: str = cue_role) -> None:
            cue_target = engine.cache_dir / f"cue_{hashlib.sha256(line_text.strip().encode('utf-8')).hexdigest()[:16]}.wav"
            if not _valid_wav_file(cue_target):
                engine.synth_immediate(line_text, cue_target, role=_role)
            shutil.copyfile(cue_target, dest)

        bedtime_audio.render_cues(full_text, cues, out_wav, _copy_cached_sentence)

    # Attach per-book and per-page resolved TTS engine & voice_name
    for book in books_out:
        b_role = book.get("voice_role", "story_sister")
        first_meta = (
            engine.meta_for(output_dir / book["pages"][0]["audio"], default_role=b_role)
            if book["pages"]
            else engine._default_meta_for_role(b_role)
        )
        book["tts_engine"] = first_meta["tts_engine"]
        book["voice_name"] = first_meta["voice_name"]
        for page in book["pages"]:
            p_meta = engine.meta_for(
                output_dir / page["audio"],
                default_role=page.get("voice_role", b_role),
            )
            page["tts_engine"] = p_meta["tts_engine"]
            page["voice_name"] = p_meta["voice_name"]

    summary_voice = engine.voice_summary_dict()
    return {
        "schema": "v10-media-books/1",
        "asset_root": "media_assets",
        "status": DRAFT_STATUS,
        "approved": False,
        **summary_voice,
        "book_count": len(books_out),
        "interactive_book_count": sum(1 for b in books_out if b.get("interactive")),
        "books": books_out,
    }


def _extract_companion_84() -> list[dict]:
    """Extract the 84 temperament x moment/tip companion lines from personality.cc."""
    src = (ROOT / "firmware/components/kid_app/src/personality.cc").read_text(encoding="utf-8")
    comp_re = re.compile(
        r"\{\s*(\d+)\s*,\s*T::(Curious|Gentle|Lively)\s*,\s*M::(\w+)\s*,\s*(\w+)\s*,\s*(\d+)\s*,\s*MS::(\w+)\s*,[^}]*?\"([^\"]+)\"\s*\}",
        re.S,
    )
    tip_re = re.compile(
        r"\{\s*(\d+)\s*,\s*T::(Curious|Gentle|Lively)\s*,\s*C::(HotTip|ColdTip)\s*,\s*S::None\s*,\s*\d+\s*,\s*\"([^\"]+)\"\s*\}"
    )

    items: list[dict] = []
    for cid_s, temp, moment, phase, min_stage, milestone, text in comp_re.findall(src):
        cid = int(cid_s)
        temp_key = temp.lower()
        phase_label = PHASE_ZH.get(phase, phase)
        stage_note = f" · 成长阶段≥{min_stage}" if int(min_stage) > 0 else ""
        ms_note = "" if milestone == "None" else f" · 里程碑 {milestone}"
        items.append({
            "id": cid,
            "kps_id": cid,
            "group": "daily_companion",
            "sub_category": moment,
            "sub_category_zh": MOMENT_ZH.get(moment, moment),
            "phase": phase,
            "temperament": temp_key,
            "temperament_zh": TEMPERAMENT_ZH[temp_key],
            "scene": f"{TEMPERAMENT_ZH[temp_key]} · {MOMENT_ZH.get(moment, moment)}",
            "trigger_zh": f"{phase_label} · {MOMENT_ZH.get(moment, moment)}{stage_note}{ms_note}",
            "text": text,
        })

    for pid_s, temp, ctx, text in tip_re.findall(src):
        pid = int(pid_s)
        temp_key = temp.lower()
        items.append({
            "id": pid,
            "kps_id": pid,
            "group": "daily_companion",
            "sub_category": ctx,
            "sub_category_zh": MOMENT_ZH[ctx],
            "phase": "kAnyPhase",
            "temperament": temp_key,
            "temperament_zh": TEMPERAMENT_ZH[temp_key],
            "scene": f"{TEMPERAMENT_ZH[temp_key]} · {MOMENT_ZH[ctx]}",
            "trigger_zh": f"环境温度贴士 · {MOMENT_ZH[ctx]}",
            "text": text,
        })

    if len(items) != 84:
        raise ValueError(f"expected 84 companion lines from personality.cc, got {len(items)}")
    items.sort(key=lambda x: x["id"])
    return items


def export_voices(output_dir: Path, engine: BatchSpeechEngine) -> dict:
    # 1. Action guidance phrases (19 clips, IDs 750..799) -> child_partner (`XiaoshuangNeural` -5%)
    guide_items: list[dict] = []
    for r in guide_phrases.table():
        rel = f"voices/action_guide/{r.id}.wav"
        engine.enqueue(r.text, output_dir / rel, role="child_partner")
        guide_items.append({
            "id": r.id,
            "kps_id": r.id,
            "slug": r.slug,
            "hint": r.hint,
            "group": "action_guide",
            "sub_category": r.kind,
            "sub_category_zh": guide_phrases.KIND_ZH[r.kind],
            "temperament": "all",
            "temperament_zh": "通用",
            "scene": f"{guide_phrases.HINT_ZH[r.hint]}（图标 {r.icon_id}）",
            "trigger_zh": guide_phrases.WHEN_BY_SLUG[r.slug],
            "text": r.text,
            "audio": rel,
            "voice_role": "child_partner",
            "status": DRAFT_STATUS,
            "approved": False,
        })

    # 2. Built-in game & routine spoken rules (40 clips) -> child_partner (`XiaoshuangNeural` -5%)
    rule_items: list[dict] = []
    game_rule_by_key: dict[str, dict] = {}
    v10_brain_keys = {
        "AddSub", "CountCompare", "OddOneOut", "HalfMatch",
        "SequenceNext", "WhereIsIt", "EmotionMatch", "DailySafety",
    }
    sound_keys = {"SoundAnimals", "SoundVehicles", "SoundMusic", "SoundHome", "RhythmBand"}

    for rule in game_prompts.table():
        rel = f"voices/game_rules/{rule.id}.wav"
        engine.enqueue(rule.text, output_dir / rel, role="child_partner")
        names_set = set(rule.names)
        if names_set & v10_brain_keys:
            sub_cat, sub_zh = "v10_cognitive", "V10 新增认知/数感/逻辑/情绪/安全游戏"
        elif names_set & sound_keys:
            sub_cat, sub_zh = "rhythm_and_sound", "节奏乐队 & 声音猜猜看"
        else:
            sub_cat, sub_zh = "classic_play", "经典卡片与体感游戏"
        game_zh = game_prompts.where(rule)
        rule_items.append({
            "id": rule.id,
            "kps_id": rule.id,
            "game_keys": list(rule.names),
            "group": "game_rules",
            "sub_category": sub_cat,
            "sub_category_zh": sub_zh,
            "temperament": "all",
            "temperament_zh": "通用",
            "scene": game_zh,
            "trigger_zh": f"进入「{game_zh}」开局播报；12 秒无操作温和重播",
            "text": rule.text,
            "audio": rel,
            "voice_role": "child_partner",
            "status": DRAFT_STATUS,
            "approved": False,
        })
        for g_key in rule.names:
            game_rule_by_key[g_key] = {
                "id": rule.id,
                "game_zh": game_prompts.NAMES.get(g_key, g_key),
                "text": rule.text,
                "audio": rel,
            }

    for item in sound_extras.items("routines"):
        rel = f"voices/game_rules/routine_{item.id:02d}_{item.name}.wav"
        engine.enqueue(item.text, output_dir / rel, role="child_partner")
        rule_items.append({
            "id": f"routine_{item.id}",
            "kps_id": item.id,
            "pack": "routines.kps",
            "game_keys": [item.name],
            "group": "game_rules",
            "sub_category": "routines_and_parrot",
            "sub_category_zh": "刷牙/洗手沙漏·鹦鹉学舌·儿歌摇篮曲提示",
            "temperament": "all",
            "temperament_zh": "通用",
            "scene": item.note,
            "trigger_zh": item.note,
            "text": item.text,
            "audio": rel,
            "voice_role": "child_partner",
            "status": DRAFT_STATUS,
            "approved": False,
        })

    # 3. Three temperaments x 7 moments + hot/cold tips (84 clips)
    #    - lively -> child_partner (`XiaoshuangNeural` -5%)
    #    - gentle evening / goodnight calm -> bedtime_warm (`XiaoxiaoNeural` -12%)
    #    - curious / daytime gentle -> story_sister (`XiaoyiNeural` -6%)
    companion_items: list[dict] = []
    for row in _extract_companion_84():
        rel = f"voices/daily_companion/{row['id']}.wav"
        t_key = row["temperament"]
        if t_key == "lively":
            comp_role = "child_partner"
        elif t_key == "gentle" and (
            row.get("phase") == "kEvening"
            or any(w in row["text"] for w in ("晚安", "睡", "月亮", "星星"))
        ):
            comp_role = "bedtime_warm"
        else:
            comp_role = "story_sister"
        engine.enqueue(row["text"], output_dir / rel, role=comp_role)
        companion_items.append({
            **row,
            "audio": rel,
            "voice_role": comp_role,
            "status": DRAFT_STATUS,
            "approved": False,
        })

    # 4. Care, seasonal, growth & weekly review full set (165 clips)
    #    - bedtime_and_diary / goodnight -> bedtime_warm (`XiaoxiaoNeural` -12%)
    #    - lively daytime -> child_partner (`XiaoshuangNeural` -5%)
    #    - curious / gentle / generic daytime & weekly -> story_sister (`XiaoyiNeural` -6%)
    care_items: list[dict] = []
    for c in care_phrases.table():
        rel = f"voices/care_and_weekly/{c.id}.wav"
        if c.line.startswith("Week"):
            sub_cat, sub_zh = "weekly_review", "周日 7×4 一周回顾"
        elif c.line in ("GrowMorning", "GrowDiary", "StickerNew"):
            sub_cat, sub_zh = "growth_and_stickers", "成长升阶与贴纸奖励"
        elif c.line in ("FestivalHello", "WishHit", "MorningFeel", "FoodReact", "FeedPrompt"):
            sub_cat, sub_zh = "seasonal_and_food", "应季节日·今日心愿与饮食"
        elif c.line in ("BedtimeAsk", "SeriesDone", "SongAsk", "LullStart", "LullDone") or c.line.startswith("Diary"):
            sub_cat, sub_zh = "bedtime_and_diary", "睡前日记·睡前书仪式与绘本成就"
        else:
            sub_cat, sub_zh = "daily_care_and_habits", "日常清洁照顾与好习惯打卡"

        if sub_cat == "bedtime_and_diary" or "晚安" in c.text:
            care_role = "bedtime_warm"
        elif c.temperament == "lively":
            care_role = "child_partner"
        else:
            care_role = "story_sister"

        engine.enqueue(c.text, output_dir / rel, role=care_role)
        t_zh = care_phrases.TEMPERAMENT_ZH[c.temperament]
        care_items.append({
            "id": c.id,
            "kps_id": c.id,
            "group": "care_and_weekly",
            "sub_category": sub_cat,
            "sub_category_zh": sub_zh,
            "line_kind": c.line,
            "arg": c.arg,
            "temperament": c.temperament or "all",
            "temperament_zh": t_zh,
            "scene": f"{c.line}（{t_zh}）",
            "trigger_zh": care_phrases.WHEN[c.line],
            "v9_draft": care_phrases.is_draft(c),
            "human_recording_recommended": c.line in care_phrases.HUMAN,
            "text": c.text,
            "audio": rel,
            "voice_role": care_role,
            "status": DRAFT_STATUS,
            "approved": False,
        })

    engine.flush()

    all_voice_lists = (guide_items, rule_items, companion_items, care_items)
    for item_list in all_voice_lists:
        for item in item_list:
            meta = engine.meta_for(
                output_dir / item["audio"],
                default_role=item.get("voice_role", "story_sister"),
            )
            item["tts_engine"] = meta["tts_engine"]
            item["voice_name"] = meta["voice_name"]
            item["requested_voice"] = meta["requested_voice"]
            item["rate"] = meta["rate"]

    for g_info in game_rule_by_key.values():
        meta = engine.meta_for(output_dir / g_info["audio"], default_role="child_partner")
        g_info["tts_engine"] = meta["tts_engine"]
        g_info["voice_name"] = meta["voice_name"]

    groups = [
        {
            "id": "action_guide",
            "title_zh": f"操作引导（{len(guide_items)} 句）",
            "description_zh": "首次进入操作引导、连续误拨温和纠偏与 10 秒空闲提醒（KPS1 ID 750..799）",
            "count": len(guide_items),
            "items": guide_items,
        },
        {
            "id": "game_rules",
            "title_zh": f"游戏口头规则（{len(rule_items)} 句）",
            "description_zh": "全部 31 款内置认知/体感/节奏乐队/声音猜猜看开局口头规则与日常小工具提示",
            "count": len(rule_items),
            "items": rule_items,
        },
        {
            "id": "daily_companion",
            "title_zh": f"三性格日常陪伴（{len(companion_items)} 句）",
            "description_zh": "好奇型 / 温柔型 / 活泼型 × 7 类日常时刻与冷热贴心叮嘱（personality.cc）",
            "count": len(companion_items),
            "items": companion_items,
        },
        {
            "id": "care_and_weekly",
            "title_zh": f"照顾与一周回顾（{len(care_items)} 句）",
            "description_zh": "日常照顾、应季节日心愿、成长升阶、睡前仪式与周日一周回顾全集（care_phrases.py）",
            "count": len(care_items),
            "items": care_items,
        },
    ]

    summary_voice = engine.voice_summary_dict()
    return {
        "schema": "v10-media-voices/1",
        "asset_root": "media_assets",
        "status": DRAFT_STATUS,
        "approved": False,
        **summary_voice,
        "total_clips": sum(g["count"] for g in groups),
        "game_rule_by_key": game_rule_by_key,
        "groups": groups,
    }


def verify_bundle(output_dir: Path) -> dict:
    """Strictly verify every referenced PNG, WAV, TTS metadata, and unapproved draft flag."""
    image_mod, _, _ = _pil()
    courses_m = json.loads((output_dir / "courses_manifest.json").read_text(encoding="utf-8"))
    books_m = json.loads((output_dir / "books_manifest.json").read_text(encoding="utf-8"))
    voices_m = json.loads((output_dir / "voices_manifest.json").read_text(encoding="utf-8"))

    for doc in (courses_m, books_m, voices_m):
        if doc.get("approved") is not False or doc.get("status") != DRAFT_STATUS:
            raise ValueError("manifest must remain unapproved draft_for_parent_audition")
        if not doc.get("tts_engine") or not doc.get("voice_name"):
            raise ValueError("manifest must record tts_engine and voice_name")

    png_paths: set[str] = set()
    wav_paths: set[str] = set()

    for course in courses_m["courses"]:
        if course.get("approved") is not False:
            raise ValueError(f"course {course['id']} must have approved=false")
        wav_paths.add(course["opening"]["audio"])
        for fb in course["feedback"].values():
            wav_paths.add(fb["audio"])
        for rnd in course["rounds"]:
            png_paths.add(rnd["question_image"])
            png_paths.add(rnd["screen_image"])
            wav_paths.add(rnd["prompt_audio"])
            for opt in rnd["options"]:
                png_paths.add(opt["image"])
                wav_paths.add(opt["audio"])

    for book in books_m["books"]:
        if book.get("approved") is not False:
            raise ValueError(f"book {book['id']} must have approved=false")
        png_paths.add(book["cover_image"])
        for page in book["pages"]:
            png_paths.add(page["image"])
            png_paths.add(page["mono_image"])
            wav_paths.add(page["audio"])
            if page["interaction"]:
                png_paths.add(page["interaction"]["before_image"])
                png_paths.add(page["interaction"]["after_reveal_image"])
                wav_paths.add(page["interaction"]["reveal_audio"])
            if page["question"]:
                wav_paths.add(page["question"]["prompt_audio"])
                for opt in page["question"]["options"]:
                    png_paths.add(opt["icon"])
                    wav_paths.add(opt["audio"])

    for group in voices_m["groups"]:
        for item in group["items"]:
            if item.get("approved") is not False or item.get("status") != DRAFT_STATUS:
                raise ValueError(f"voice item {item['id']} must remain unapproved draft")
            if not item.get("tts_engine") or not item.get("voice_name"):
                raise ValueError(f"voice item {item['id']} missing tts_engine or voice_name")
            wav_paths.add(item["audio"])

    for rel in sorted(png_paths):
        p = output_dir / rel
        if not p.is_file() or p.stat().st_size == 0:
            raise FileNotFoundError(f"missing or empty PNG: {rel}")
        with image_mod.open(p) as im:
            w, h = im.size
            if w <= 0 or h <= 0:
                raise ValueError(f"invalid PNG dimensions for {rel}: {im.size}")

    for rel in sorted(wav_paths):
        p = output_dir / rel
        if not _valid_wav_file(p):
            raise ValueError(f"missing or invalid WAV: {rel}")

    return {
        "courses": courses_m["course_count"],
        "course_rounds": courses_m["total_rounds"],
        "books": books_m["book_count"],
        "interactive_books": books_m.get("interactive_book_count", 1),
        "voice_clips": voices_m["total_clips"],
        "unique_pngs": len(png_paths),
        "unique_wavs": len(wav_paths),
    }


def build_bundle(
    output_dir: Path,
    *,
    tts: str = "tone",
    quick: bool = False,
    cache_dir: Path | None = None,
    concurrency: int = 12,
    reuse_existing_wavs: bool = False,
) -> dict:
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    norm_mode = _normalize_tts_mode(tts)

    ephemeral_cache = False
    if cache_dir is not None:
        resolved_cache = Path(cache_dir).resolve()
    elif norm_mode == "edge":
        resolved_cache = Path(tempfile.gettempdir()) / "xiaozhi_v10_edge_tts_cache_v2"
    elif norm_mode == "sapi":
        resolved_cache = Path(tempfile.gettempdir()) / "xiaozhi_v10_sapi_tts_cache_v2"
    else:
        resolved_cache = output_dir / ".tts_cache"
        ephemeral_cache = True

    engine = BatchSpeechEngine(
        norm_mode,
        resolved_cache,
        quick=quick,
        concurrency=concurrency,
        reuse_existing_wavs=reuse_existing_wavs,
    )

    courses_manifest = export_courses(output_dir, engine)
    books_manifest = export_books(output_dir, engine)
    voices_manifest = export_voices(output_dir, engine)

    if ephemeral_cache:
        shutil.rmtree(resolved_cache, ignore_errors=True)

    (output_dir / "courses_manifest.json").write_text(
        json.dumps(courses_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "books_manifest.json").write_text(
        json.dumps(books_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "voices_manifest.json").write_text(
        json.dumps(voices_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    stats = verify_bundle(output_dir)
    summary_voice = engine.voice_summary_dict()
    return {
        "output": str(output_dir),
        **summary_voice,
        "status": DRAFT_STATUS,
        "approved": False,
        **stats,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Target media_assets directory")
    parser.add_argument(
        "--tts",
        choices=("sapi", "windows-sapi", "edge", "edge-tts", "tone"),
        default="tone",
        help="TTS backend (`edge` neural multi-voice via miniaudio, `sapi` on Windows, `tone` fast CI test)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Optional persistent disk cache directory for SHA256 text+voice WAVs",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=12,
        help="Concurrent async TTS requests for `edge` backend (default: 12)",
    )
    parser.add_argument(
        "--reuse-existing-wavs",
        "--images-only",
        dest="reuse_existing_wavs",
        action="store_true",
        help="Reuse valid WAVs already in --output and only synthesize missing clips (fast layout/font refreshes)",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Fast deterministic mode for unit tests / CI",
    )
    args = parser.parse_args(argv)
    summary = build_bundle(
        args.output,
        tts=args.tts,
        quick=args.quick,
        cache_dir=args.cache_dir,
        concurrency=args.concurrency,
        reuse_existing_wavs=args.reuse_existing_wavs,
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
