#!/usr/bin/env python3
"""Build the V10 offline media preview & parent-audition bundle.

Exports three complete, unapproved (`approved=false`,
`status="draft_for_parent_audition"`) media collections outside the firmware
repository for the V9-V10 interactive preview portal:

1. `courses/` + `courses_manifest.json`:
   All 9 KPG1 enlightenment courses (3 pilot courses + 6 V10 courses) with
   course metadata, opening guidance text & WAV, all 5 session feedback slots
   (`right`, `try_again`, `reveal`, `bye`, `completed`) text & WAV, per-round
   question card PNG, option card PNGs, simulated 800x480 ePaper screen PNG,
   correct answer index, and Mandarin prompt/option WAVs.
2. `books/` + `books_manifest.json`:
   All 11 original Tuantuan Chinese picture books (5 V8/pilot + 6 V10) plus the
   KPB2 v4 in-page interactive demo book (`shake`, `face_down`, `dial_turn`
   with `before` & `after_reveal` 800x480 PNGs and action cues), including
   4-greyscale & 1-bit monochrome 800x480 PNGs, page narration WAVs, branching
   links, and comprehension/preference question icons & audio.
3. `voices/` + `voices_manifest.json`:
   Full parent-audition Mandarin TTS library across 4 groups:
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
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from content_pipeline import bedtime_audio, speech  # noqa: E402
from content_pipeline.catalog import load_skills  # noqa: E402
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
        "instruction_zh": "轻轻晃动机身（点击按钮模拟摇一摇），树上的红苹果会咕噜噜落到草地上！",
        "clean_text": "树上有红苹果，轻轻摇一摇。",
    },
    "face_down": {
        "button_label_zh": "模拟翻转扣下",
        "instruction_zh": "把绘本轻轻扣下再翻回正面（点击按钮模拟翻转），白天天空会变成满天亮晶晶的小星星！",
        "clean_text": "天要黑啦，扣下来再翻开看星星。",
    },
    "dial_turn": {
        "button_label_zh": "模拟转拨轮",
        "instruction_zh": "轻轻拨动右侧拨轮找一找（点击按钮模拟转拨轮），草丛后面的小猫咪探出头来啦！",
        "clean_text": "草丛动了动，转转拨轮找一找。",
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


def _load_cjk_font(size: int):
    _, _, font_mod = _pil()
    candidates = (
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyhbd.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    )
    for path in candidates:
        if path.is_file():
            try:
                return font_mod.truetype(str(path), size=size)
            except OSError:
                continue
    return None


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


def _synth_tone_pcm(text: str, *, quick: bool = False) -> bytes:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    f1 = 330 + (digest[0] % 11) * 22
    f2 = f1 + 88 + (digest[1] % 4) * 33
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
            # Soft rising-then-falling meow formant contour
            freq = 520 + 210 * math.sin(math.pi * t / 0.48)
            env = min(1.0, t / 0.05, (0.48 - t) / 0.09)
            sig = 0.65 * math.sin(math.tau * freq * t) + 0.35 * math.sin(math.tau * 2 * freq * t)
        elif animal == "dog":
            # Two crisp playful barks ("woof-woof")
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
            # Three bright sparrow-like chirps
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
        "shake": ((587, 90), (494, 90), (392, 160)),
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
    """Deduplicating batch TTS synthesizer supporting `sapi`, `edge`, and `tone`."""

    def __init__(self, mode: str, cache_dir: Path, *, quick: bool = False) -> None:
        self.mode = _normalize_tts_mode(mode)
        self.cache_dir = cache_dir
        self.quick = quick
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.voice_name = (
            speech.WINDOWS_MANDARIN_VOICE
            if self.mode == "sapi"
            else "zh-CN-XiaoxiaoNeural"
            if self.mode == "edge"
            else "synthetic-preview-tone"
        )
        self._pending: dict[str, tuple[str, int, Path]] = {}
        self._targets: list[tuple[str, Path]] = []

    def _cache_key(self, text: str, rate: int) -> str:
        raw = f"{self.mode}|q={int(self.quick)}|r={rate}|{text}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:20]

    def enqueue(self, text: str, target: Path, *, rate: int = 0) -> Path:
        clean = text.strip()
        if not clean:
            raise ValueError(f"empty TTS text for {target}")
        key = self._cache_key(clean, rate)
        cached = self.cache_dir / f"{key}.wav"
        if key not in self._pending and not _valid_wav_file(cached):
            self._pending[key] = (clean, rate, cached)
        self._targets.append((key, target))
        return cached

    def flush(self) -> int:
        synthesized = len(self._pending)
        if self._pending:
            items = list(self._pending.values())
            if self.mode == "tone":
                for text, _, out_path in items:
                    _write_pcm16_wav(out_path, _synth_tone_pcm(text, quick=self.quick))
            elif self.mode == "sapi":
                self._run_sapi_batch(items)
            elif self.mode == "edge":
                for text, _, out_path in items:
                    speech._edge_backend(text, out_path, self.voice_name)
                    pcm = _trim_tail_silence(_read_pcm16_wav(out_path))
                    _write_pcm16_wav(out_path, pcm)
            self._pending.clear()

        for key, target in self._targets:
            src = self.cache_dir / f"{key}.wav"
            if not _valid_wav_file(src):
                raise RuntimeError(f"cached audio missing or invalid: {src}")
            if src.resolve() != target.resolve():
                target.parent.mkdir(parents=True, exist_ok=True)
                if not _valid_wav_file(target) or target.stat().st_size != src.stat().st_size:
                    shutil.copyfile(src, target)
        self._targets.clear()
        return synthesized

    def synth_immediate(self, text: str, target: Path, *, rate: int = 0) -> None:
        self.enqueue(text, target, rate=rate)
        self.flush()

    def _run_sapi_batch(self, items: list[tuple[str, int, Path]]) -> None:
        payload = [
            {"text": text, "rate": rate, "output": str(out_path.resolve())}
            for text, rate, out_path in items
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
    foreach ($item in $items) {
        $synth.Rate = [int]$item.rate
        $synth.SetOutputToWaveFile([string]$item.output, $fmt)
        $synth.Speak([string]$item.text)
    }
    $synth.SetOutputToNull()
} finally {
    $synth.Dispose()
}
"""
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
                    self.voice_name = line.split("=", 1)[1].strip()
        for _, _, out_path in items:
            pcm = _trim_tail_silence(_read_pcm16_wav(out_path))
            _write_pcm16_wav(out_path, pcm)


# ------------------------------------------------------------------ course art


def _draw_course_symbol(draw, art_name: str, cx: int, cy: int, radius: float) -> None:
    scale = 1.0
    base = art_name
    if art_name in game_pack.SIZED_ART:
        base, size_tag = art_name.rsplit("_", 1)
        scale = {"small": 0.48, "medium": 0.74, "large": 1.0}[size_tag]
    r = radius * scale
    ink = 20
    mid = 120
    light = 225

    if base == "circle":
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=light, outline=ink, width=4)
    elif base == "square":
        s = r * 0.88
        draw.rounded_rectangle((cx - s, cy - s, cx + s, cy + s), radius=6, fill=light, outline=ink, width=4)
    elif base == "triangle":
        pts = [(cx, cy - r), (cx + r * 0.95, cy + r * 0.82), (cx - r * 0.95, cy + r * 0.82)]
        draw.polygon(pts, fill=light, outline=ink, width=4)
    elif base == "star":
        pts = []
        for k in range(10):
            rr = r if k % 2 == 0 else r * 0.44
            ang = -math.pi / 2 + k * math.pi / 5
            pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
        draw.polygon(pts, fill=light, outline=ink, width=4)
    elif base == "heart":
        pts = []
        for deg in range(0, 360, 6):
            t = math.radians(deg)
            x = 16 * (math.sin(t) ** 3)
            y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x * (r / 18.0), cy + y * (r / 18.0)))
        draw.polygon(pts, fill=light, outline=ink, width=4)
    elif base.startswith("dots") and base[4:].isdigit():
        n = int(base[4:])
        layouts = {
            1: [(0.0, 0.0)],
            2: [(-0.48, 0.0), (0.48, 0.0)],
            3: [(-0.56, 0.34), (0.0, -0.36), (0.56, 0.34)],
            4: [(-0.46, -0.42), (0.46, -0.42), (-0.46, 0.42), (0.46, 0.42)],
            5: [(-0.52, -0.48), (0.52, -0.48), (0.0, 0.0), (-0.52, 0.48), (0.52, 0.48)],
        }
        dr = max(9.0, r * 0.24)
        for dx, dy in layouts[n]:
            px, py = cx + dx * r, cy + dy * r
            draw.ellipse((px - dr, py - dr, px + dr, py + dr), fill=ink, outline=ink)
    elif base.startswith("blocks") and base[6:].isdigit():
        n = int(base[6:])
        bw = r * 0.92
        bh = max(14.0, min(22.0, (r * 1.75) / max(n, 3)))
        total_h = n * bh + (n - 1) * 3
        top_y = cy - total_h / 2
        for idx in range(n):
            y0 = top_y + idx * (bh + 3)
            fill_col = 185 if idx % 2 == 0 else 230
            draw.rounded_rectangle(
                (cx - bw / 2, y0, cx + bw / 2, y0 + bh),
                radius=4,
                fill=fill_col,
                outline=ink,
                width=3,
            )
            draw.ellipse((cx - 4, y0 + bh / 2 - 4, cx + 4, y0 + bh / 2 + 4), fill=ink)
    elif base in ("ball_big", "ball_small"):
        br = r * (1.02 if base == "ball_big" else 0.46)
        draw.ellipse((cx - br, cy - br, cx + br, cy + br), fill=light, outline=ink, width=4)
        draw.arc((cx - br, cy - br * 0.35, cx + br, cy + br * 0.35), 0, 180, fill=ink, width=3)
        draw.ellipse((cx - br * 0.35, cy - br * 0.55, cx - br * 0.12, cy - br * 0.32), fill=255, outline=mid, width=2)
    elif base == "cat":
        hr = r * 0.72
        draw.polygon([(cx - hr * 0.85, cy - hr * 0.25), (cx - hr * 0.95, cy - hr * 1.18), (cx - hr * 0.22, cy - hr * 0.72)], fill=light, outline=ink, width=3)
        draw.polygon([(cx + hr * 0.85, cy - hr * 0.25), (cx + hr * 0.95, cy - hr * 1.18), (cx + hr * 0.22, cy - hr * 0.72)], fill=light, outline=ink, width=3)
        draw.ellipse((cx - hr, cy - hr * 0.78, cx + hr, cy + hr * 0.92), fill=255, outline=ink, width=4)
        for sx in (-1, 1):
            draw.ellipse((cx + sx * hr * 0.36 - 5, cy - 6, cx + sx * hr * 0.36 + 5, cy + 4), fill=ink)
            draw.line((cx + sx * hr * 0.55, cy + 8, cx + sx * hr * 1.18, cy + 4), fill=ink, width=3)
            draw.line((cx + sx * hr * 0.55, cy + 16, cx + sx * hr * 1.18, cy + 20), fill=ink, width=3)
        draw.polygon([(cx - 6, cy + 10), (cx + 6, cy + 10), (cx, cy + 18)], fill=ink)
    elif base == "dog":
        hr = r * 0.72
        for sx in (-1, 1):
            draw.ellipse((cx + sx * hr * 0.88 - hr * 0.28, cy - hr * 0.45, cx + sx * hr * 0.88 + hr * 0.28, cy + hr * 0.65), fill=mid, outline=ink, width=3)
        draw.ellipse((cx - hr * 0.85, cy - hr * 0.72, cx + hr * 0.85, cy + hr * 0.85), fill=255, outline=ink, width=4)
        for sx in (-1, 1):
            draw.ellipse((cx + sx * hr * 0.34 - 5, cy - 8, cx + sx * hr * 0.34 + 5, cy + 2), fill=ink)
        draw.ellipse((cx - 9, cy + 6, cx + 9, cy + 18), fill=ink)
        draw.arc((cx - 16, cy + 12, cx + 16, cy + 32), 15, 165, fill=ink, width=3)
    elif base == "bird":
        br = r * 0.70
        draw.polygon([(cx - br * 1.25, cy - br * 0.1), (cx - br * 0.65, cy + br * 0.1), (cx - br * 1.1, cy + br * 0.55)], fill=mid, outline=ink, width=3)
        draw.ellipse((cx - br * 0.8, cy - br * 0.45, cx + br * 0.65, cy + br * 0.68), fill=255, outline=ink, width=4)
        draw.ellipse((cx + br * 0.15, cy - br * 0.88, cx + br * 0.92, cy - br * 0.12), fill=255, outline=ink, width=4)
        draw.polygon([(cx + br * 0.88, cy - br * 0.58), (cx + br * 1.32, cy - br * 0.42), (cx + br * 0.88, cy - br * 0.28)], fill=ink)
        draw.ellipse((cx + br * 0.55 - 4, cy - br * 0.58 - 4, cx + br * 0.55 + 4, cy - br * 0.58 + 4), fill=ink)
    elif base == "fish":
        fr = r * 0.78
        draw.polygon([(cx - fr * 0.75, cy), (cx - fr * 1.32, cy - fr * 0.52), (cx - fr * 1.32, cy + fr * 0.52)], fill=light, outline=ink, width=3)
        draw.ellipse((cx - fr * 0.85, cy - fr * 0.55, cx + fr * 0.95, cy + fr * 0.55), fill=255, outline=ink, width=4)
        draw.ellipse((cx + fr * 0.42 - 5, cy - 10, cx + fr * 0.42 + 5, cy), fill=ink)
        draw.arc((cx - fr * 0.2, cy - fr * 0.35, cx + fr * 0.2, cy + fr * 0.35), 110, 250, fill=ink, width=3)
    elif base == "listen":
        sr = r * 0.65
        draw.polygon(
            [
                (cx - sr * 0.95, cy - sr * 0.32),
                (cx - sr * 0.45, cy - sr * 0.32),
                (cx + sr * 0.12, cy - sr * 0.82),
                (cx + sr * 0.12, cy + sr * 0.82),
                (cx - sr * 0.45, cy + sr * 0.32),
                (cx - sr * 0.95, cy + sr * 0.32),
            ],
            fill=light,
            outline=ink,
            width=4,
        )
        for mul in (0.55, 0.95, 1.32):
            wr = sr * mul
            draw.arc((cx - wr * 0.2, cy - wr, cx + wr * 1.25, cy + wr), -48, 48, fill=ink, width=4)
    else:
        raise ValueError(f"unsupported course art: {art_name!r}")


def _render_course_card(art_name: str, width: int, height: int, *, is_question: bool) -> bytes:
    image_mod, draw_mod, _ = _pil()
    img = image_mod.new("L", (width, height), 255)
    d = draw_mod.Draw(img)
    bg = 242 if is_question else 252
    d.rounded_rectangle((4, 4, width - 5, height - 5), radius=16, fill=bg, outline=20, width=4)
    if is_question:
        d.rounded_rectangle((12, 12, width - 13, height - 13), radius=12, outline=150, width=2)
    radius = min(width, height) * 0.34
    _draw_course_symbol(d, art_name, width // 2, height // 2, radius)
    buf = tempfile.SpooledTemporaryFile()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.read()


def _render_course_screen(
    title: str,
    round_idx: int,
    round_total: int,
    prompt: str,
    question_art: str,
    options: list[dict],
    font_title,
    font_body,
) -> bytes:
    image_mod, draw_mod, _ = _pil()
    img = image_mod.new("L", (SCREEN_W, SCREEN_H), 246)
    d = draw_mod.Draw(img)
    # Outer bezel line & top status header
    d.rectangle((0, 0, SCREEN_W - 1, SCREEN_H - 1), outline=20, width=3)
    d.rectangle((0, 0, SCREEN_W - 1, 50), fill=228, outline=20, width=2)
    # Progress dots on top-right
    dots_n = min(round_total, 12)
    for k in range(dots_n):
        px = SCREEN_W - 28 - (dots_n - 1 - k) * 18
        py = 25
        filled = 20 if k < round_idx else 255
        d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=filled, outline=20, width=2)
    if font_title is not None:
        d.text((20, 11), f"{title} · 第 {round_idx}/{round_total} 题", fill=20, font=font_title)

    # Top question card panel
    qx0, qy0, qx1, qy1 = 44, 68, SCREEN_W - 44, 246
    d.rounded_rectangle((qx0, qy0, qx1, qy1), radius=18, fill=255, outline=20, width=3)
    _draw_course_symbol(d, question_art, 168, (qy0 + qy1) // 2, 56)
    d.line((282, qy0 + 20, 282, qy1 - 20), fill=180, width=2)
    if font_body is not None:
        # Simple 2-line wrap at 18 chars
        line1 = prompt[:19]
        line2 = prompt[19:38]
        d.text((308, qy0 + 50), line1, fill=20, font=font_body)
        if line2:
            d.text((308, qy0 + 92), line2, fill=55, font=font_body)

    # Bottom option cards (2 or 3)
    count = len(options)
    gap = 28
    card_w = 216
    total_w = count * card_w + (count - 1) * gap
    start_x = (SCREEN_W - total_w) // 2
    oy0, oy1 = 270, 452
    for idx, opt in enumerate(options):
        x0 = start_x + idx * (card_w + gap)
        x1 = x0 + card_w
        border_w = 5 if idx == 0 else 3
        d.rounded_rectangle((x0, oy0, x1, oy1), radius=16, fill=255, outline=20, width=border_w)
        sym_cy = (oy0 + oy1) // 2 - (14 if font_body is not None else 0)
        _draw_course_symbol(d, opt["art"], (x0 + x1) // 2, sym_cy, 44)
        if font_body is not None:
            lbl = opt["label"][:10]
            d.text((x0 + 22, oy1 - 38), lbl, fill=20, font=font_body)

    buf = tempfile.SpooledTemporaryFile()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.read()


# --------------------------------------------------------------- exporters


def export_courses(output_dir: Path, engine: BatchSpeechEngine) -> dict:
    skills = load_skills(ROOT / "curriculum" / "skills.v1.json")
    games_dir = ROOT / "curriculum" / "games"
    cards_dir = output_dir / "courses" / "cards"
    clips_dir = output_dir / "courses" / "clips"
    cards_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)

    font_title = _load_cjk_font(22)
    font_body = _load_cjk_font(20)
    rendered_arts: set[str] = set()
    animal_call_map = {text: animal for animal, text in ANIMAL_PROMPTS.items()}
    base_question_wav = clips_dir / "listen_who_is_calling.wav"
    engine.enqueue("听一听，是谁在叫？", base_question_wav)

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
        engine.enqueue(guidance["opening"], output_dir / opening_rel)

        feedback_out: dict[str, dict] = {}
        for slot_name, slot_id in game_pack.SESSION_CLIPS.items():
            fb_text = guidance[slot_name]
            fb_rel = f"courses/{slug}/feedback_{slot_name}.wav"
            engine.enqueue(fb_text, output_dir / fb_rel)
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
                engine.enqueue(prompt_text, output_dir / prompt_rel)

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
                engine.enqueue(lbl, output_dir / opt_audio_rel)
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
            screen_file = output_dir / screen_rel
            if not screen_file.is_file():
                screen_file.write_bytes(
                    _render_course_screen(
                        lesson["title"],
                        r_idx,
                        total_rounds,
                        prompt_text,
                        q_art,
                        rnd["options"],
                        font_title,
                        font_body,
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

    return {
        "schema": "v10-media-courses/1",
        "asset_root": "media_assets",
        "status": DRAFT_STATUS,
        "approved": False,
        "tts_backend": engine.mode,
        "voice": engine.voice_name,
        "course_count": len(courses_out),
        "total_rounds": sum(c["round_count"] for c in courses_out),
        "courses": courses_out,
    }


def _quantize_4grey_and_mono(src_png: Path, grey_png: Path, mono_png: Path) -> None:
    image_mod, _, _ = _pil()
    with image_mod.open(src_png) as raw_img:
        lum = raw_img.convert("L")
        if lum.size != (SCREEN_W, SCREEN_H):
            lum = lum.resize((SCREEN_W, SCREEN_H))
        grey = lum.point(lambda p: 0 if p < 43 else 85 if p < 128 else 170 if p < 213 else 255)
        mono = lum.point(lambda p: 0 if p < 150 else 255)
        grey_png.parent.mkdir(parents=True, exist_ok=True)
        grey.save(grey_png, format="PNG")
        mono.save(mono_png, format="PNG")


def _pgm_to_grey_and_mono_png(pgm_path: Path, grey_png: Path, mono_png: Path) -> None:
    image_mod, _, _ = _pil()
    w, h, raw = kpb2.read_pgm(pgm_path)
    img = image_mod.frombytes("L", (w, h), raw)
    grey = img.point(lambda p: 0 if p < 43 else 85 if p < 128 else 170 if p < 213 else 255)
    mono = img.point(lambda p: 0 if p < 150 else 255)
    grey_png.parent.mkdir(parents=True, exist_ok=True)
    grey.save(grey_png, format="PNG")
    mono.save(mono_png, format="PNG")


def _render_animal_choice_icon(kind: str, out_png: Path) -> None:
    image_mod, draw_mod, _ = _pil()
    img = image_mod.new("L", (96, 96), 255)
    d = draw_mod.Draw(img)
    d.rounded_rectangle((2, 2, 93, 93), radius=12, fill=250, outline=0, width=4)
    if kind == "cat":
        _draw_course_symbol(d, "cat", 48, 52, 34)
    else:
        # Cute bunny icon for "rabbit"
        art = tuantuan_series.Art()
        art.image = img
        art.d = d
        art.bunny(48, 58, 22)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")


def export_books(output_dir: Path, engine: BatchSpeechEngine) -> dict:
    stories_root = ROOT / "curriculum" / "stories" / "tuantuan"
    story_paths = [
        *sorted(stories_root.glob("*.story.json")),
        *sorted((stories_root / "specials").glob("*.story.json")),
    ]
    stories = [json.loads(p.read_text(encoding="utf-8")) for p in story_paths]
    stories.sort(key=kpb2.shelf_key)

    books_out: list[dict] = []
    cues_jobs: list[tuple[str, list[dict], Path]] = []

    for story in stories:
        tuantuan_series.check_story(story)
        book_id = story["book_id"]
        book_dir = output_dir / "books" / book_id
        book_dir.mkdir(parents=True, exist_ok=True)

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
        elif bedtime_ready or book_id == "tuantuan_sleep":
            category, category_zh = "bedtime", "睡前轻柔绘本"
        else:
            category, category_zh = "story", "亲子共读绘本"

        badges: list[str] = []
        if is_v10_new:
            badges.append("V10 新书")
        if branching:
            badges.append("分支选路")
        if has_comp:
            badges.append("页内理解题")
        if has_like:
            badges.append("喜好记忆互动")
        if bedtime_ready:
            badges.append("睡前无题轻柔")

        rendered_icons: set[str] = set()
        pages_out: list[dict] = []
        page_total = len(pages)

        for p_num, page in enumerate(pages, 1):
            grey_rel = f"books/{book_id}/page_{p_num:02d}_grey.png"
            mono_rel = f"books/{book_id}/page_{p_num:02d}_mono.png"
            grey_file = output_dir / grey_rel
            mono_file = output_dir / mono_rel
            if not (grey_file.is_file() and mono_file.is_file()):
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                    raw_tmp = Path(tf.name)
                try:
                    tuantuan_series.render_page(page["art"], raw_tmp)
                    _quantize_4grey_and_mono(raw_tmp, grey_file, mono_file)
                finally:
                    raw_tmp.unlink(missing_ok=True)

            audio_rel = f"books/{book_id}/page_{p_num:02d}.wav"
            audio_file = output_dir / audio_rel
            if "narration" in page and not engine.quick:
                cues_jobs.append((page["text"], page["narration"], audio_file))
                for cue in page["narration"]:
                    if "text" in cue:
                        engine.enqueue(cue["text"], engine.cache_dir / f"cue_{hashlib.sha256(cue['text'].encode('utf-8')).hexdigest()[:16]}.wav", rate=-2)
            else:
                rate = -2 if (bedtime_ready or "narration" in page) else 0
                engine.enqueue(page["text"], audio_file, rate=rate)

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
                engine.enqueue(q["prompt"], output_dir / q_audio_rel)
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
                        tuantuan_series.render_icon(icon_kind, output_dir / icon_rel)
                        rendered_icons.add(icon_kind)
                    opt_wav_rel = f"books/{book_id}/opt_{p_num:02d}_{opt['key']}.wav"
                    engine.enqueue(opt["label"], output_dir / opt_wav_rel)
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

            pages_out.append({
                "number": p_num,
                "text": page["text"],
                "image": grey_rel,
                "mono_image": mono_rel,
                "audio": audio_rel,
                "next_page": next_page,
                "is_ending": is_ending,
                "interaction": None,
                "question": q_out,
            })

        books_out.append({
            "id": book_id,
            "book_id": book_id,
            "content_id": story["content_id"],
            "title": story["title"],
            "is_v10_new": is_v10_new,
            "is_demo_fixture": False,
            "kpb_version": 3 if (branching or story.get("series")) else 2,
            "category": category,
            "category_zh": category_zh,
            "badges": badges,
            "bedtime_b4_ready": bedtime_ready,
            "branching": branching,
            "interactive": False,
            "series": story.get("series"),
            "note": story.get("note", ""),
            "status": DRAFT_STATUS,
            "approved": False,
            "cover_image": f"books/{book_id}/page_01_grey.png",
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
            _pgm_to_grey_and_mono_png(ws / p_item["image"], output_dir / before_rel, output_dir / mono_rel)

            action = p_item.get("action")
            if action:
                spoken_text = INTERACTIVE_ACTION_META[action]["clean_text"]
            else:
                spoken_text = "大家都出来啦，故事讲完喽。"
            page_wav_rel = f"books/{demo_book_id}/page_{p_num:02d}.wav"
            engine.enqueue(spoken_text, output_dir / page_wav_rel)

            interaction_out = None
            if action:
                after_rel = f"books/{demo_book_id}/page_{p_num:02d}_after_reveal.png"
                after_mono = output_dir / f"books/{demo_book_id}/page_{p_num:02d}_after_mono.png"
                _pgm_to_grey_and_mono_png(ws / p_item["reveal_image"], output_dir / after_rel, after_mono)
                after_mono.unlink(missing_ok=True)

                reveal_wav_rel = f"books/{demo_book_id}/page_{p_num:02d}_reveal.wav"
                _write_pcm16_wav(output_dir / reveal_wav_rel, _synth_reveal_chime_pcm(action))
                meta = INTERACTIVE_ACTION_META[action]
                interaction_out = {
                    "action": action,
                    "action_code": {"shake": 1, "face_down": 2, "dial_turn": 3}[action],
                    "button_label_zh": meta["button_label_zh"],
                    "instruction_zh": meta["instruction_zh"],
                    "before_image": before_rel,
                    "after_reveal_image": after_rel,
                    "reveal_audio": reveal_wav_rel,
                }

            q_out = None
            if p_item.get("questions"):
                q0 = p_item["questions"][0]
                q_wav_rel = f"books/{demo_book_id}/q_{p_num:02d}.wav"
                engine.enqueue(q0["prompt"], output_dir / q_wav_rel)
                q_opts = []
                for o_idx, opt in enumerate(q0["options"]):
                    icon_rel = f"books/{demo_book_id}/icon_{opt['key']}.png"
                    _render_animal_choice_icon(opt["key"], output_dir / icon_rel)
                    opt_wav_rel = f"books/{demo_book_id}/opt_{p_num:02d}_{opt['key']}.wav"
                    engine.enqueue(opt["label"], output_dir / opt_wav_rel)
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
        "badges": ["KPB2 v4 互动", "摇一摇 / 翻转 / 转拨轮", "演示样本"],
        "bedtime_b4_ready": False,
        "branching": False,
        "interactive": True,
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
    for full_text, cues, out_wav in cues_jobs:
        if _valid_wav_file(out_wav):
            continue

        def _copy_cached_sentence(line_text: str, dest: Path) -> None:
            key = engine._cache_key(line_text.strip(), -2)
            src = engine.cache_dir / f"{key}.wav"
            if not _valid_wav_file(src):
                engine.synth_immediate(line_text, src, rate=-2)
            shutil.copyfile(src, dest)

        bedtime_audio.render_cues(full_text, cues, out_wav, _copy_cached_sentence)

    return {
        "schema": "v10-media-books/1",
        "asset_root": "media_assets",
        "status": DRAFT_STATUS,
        "approved": False,
        "tts_backend": engine.mode,
        "voice": engine.voice_name,
        "book_count": len(books_out),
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
    # 1. Action guidance phrases (19 clips, IDs 750..799)
    guide_items: list[dict] = []
    for r in guide_phrases.table():
        rel = f"voices/action_guide/{r.id}.wav"
        engine.enqueue(r.text, output_dir / rel)
        guide_items.append({
            "id": r.id,
            "kps_id": r.id,
            "group": "action_guide",
            "sub_category": r.kind,
            "sub_category_zh": guide_phrases.KIND_ZH[r.kind],
            "temperament": "all",
            "temperament_zh": "通用",
            "scene": f"{guide_phrases.HINT_ZH[r.hint]}（图标 {r.icon_id}）",
            "trigger_zh": guide_phrases.WHEN_BY_SLUG[r.slug],
            "text": r.text,
            "audio": rel,
            "status": DRAFT_STATUS,
            "approved": False,
        })

    # 2. Built-in game & routine spoken rules (30 game_prompts covering 31 games + 10 routines = 40 clips)
    rule_items: list[dict] = []
    game_rule_by_key: dict[str, dict] = {}
    v10_brain_keys = {
        "AddSub", "CountCompare", "OddOneOut", "HalfMatch",
        "SequenceNext", "WhereIsIt", "EmotionMatch", "DailySafety",
    }
    sound_keys = {"SoundAnimals", "SoundVehicles", "SoundMusic", "SoundHome", "RhythmBand"}

    for rule in game_prompts.table():
        rel = f"voices/game_rules/{rule.id}.wav"
        engine.enqueue(rule.text, output_dir / rel)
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
        engine.enqueue(item.text, output_dir / rel)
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
            "status": DRAFT_STATUS,
            "approved": False,
        })

    # 3. Three temperaments x 7 moments + hot/cold tips (84 clips)
    companion_items: list[dict] = []
    for row in _extract_companion_84():
        rel = f"voices/daily_companion/{row['id']}.wav"
        engine.enqueue(row["text"], output_dir / rel)
        companion_items.append({
            **row,
            "audio": rel,
            "status": DRAFT_STATUS,
            "approved": False,
        })

    # 4. Care, seasonal, growth & weekly review full set (165 clips)
    care_items: list[dict] = []
    for c in care_phrases.table():
        rel = f"voices/care_and_weekly/{c.id}.wav"
        engine.enqueue(c.text, output_dir / rel)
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
            "status": DRAFT_STATUS,
            "approved": False,
        })

    engine.flush()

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

    return {
        "schema": "v10-media-voices/1",
        "asset_root": "media_assets",
        "status": DRAFT_STATUS,
        "approved": False,
        "tts_backend": engine.mode,
        "voice": engine.voice_name,
        "total_clips": sum(g["count"] for g in groups),
        "game_rule_by_key": game_rule_by_key,
        "groups": groups,
    }


def verify_bundle(output_dir: Path) -> dict:
    """Strictly verify every referenced PNG and WAV across all 3 manifests."""
    image_mod, _, _ = _pil()
    courses_m = json.loads((output_dir / "courses_manifest.json").read_text(encoding="utf-8"))
    books_m = json.loads((output_dir / "books_manifest.json").read_text(encoding="utf-8"))
    voices_m = json.loads((output_dir / "voices_manifest.json").read_text(encoding="utf-8"))

    for doc in (courses_m, books_m, voices_m):
        if doc.get("approved") is not False or doc.get("status") != DRAFT_STATUS:
            raise ValueError("manifest must remain unapproved draft_for_parent_audition")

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
        "voice_clips": voices_m["total_clips"],
        "unique_pngs": len(png_paths),
        "unique_wavs": len(wav_paths),
    }


def build_bundle(output_dir: Path, *, tts: str = "tone", quick: bool = False) -> dict:
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = output_dir / ".tts_cache"
    engine = BatchSpeechEngine(tts, cache_dir, quick=quick)

    courses_manifest = export_courses(output_dir, engine)
    books_manifest = export_books(output_dir, engine)
    voices_manifest = export_voices(output_dir, engine)

    # Remove internal scratch cache after copying all target WAVs cleanly
    shutil.rmtree(cache_dir, ignore_errors=True)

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
    return {
        "output": str(output_dir),
        "tts_backend": engine.mode,
        "voice": engine.voice_name,
        "status": DRAFT_STATUS,
        "approved": False,
        **stats,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Target media_assets directory")
    parser.add_argument(
        "--tts",
        choices=("sapi", "windows-sapi", "edge", "edge-tts", "tone"),
        default="tone",
        help="TTS backend (`sapi` on Windows, `edge` online draft, `tone` fast CI test)",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Fast deterministic mode for unit tests / CI",
    )
    args = parser.parse_args(argv)
    summary = build_bundle(args.output, tts=args.tts, quick=args.quick)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
