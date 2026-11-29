#!/usr/bin/env python3
"""V10 child action guidance lines (KPS1 ids 750..799): checklist, manifest & drafts.

Reads the single-source Mandarin guidance table from
firmware/components/kid_app/src/action_guide.cc and its id / fallback-tone
definitions from firmware/components/kid_app/include/kid_app/action_guide.h.

All generated manifests and synthesized WAV sets stay `approved=false`
(`status="draft_needs_audition"`) until an adult listens to and approves every
clip. When no KPS1 pack (or clip) is present on the TF card, the firmware's
PromptTaskLoop automatically falls back to a gentle built-in two-syllable synth
cue (`SoundBank::LoadGuideClip` -> `GuideTone`).

Commands:
  checklist                         Markdown adult-review table
  manifest [--output FILE]          JSON mapping table (approved=false)
  synth --output DIR [--voice V]    Draft 24 kHz mono PCM16 WAVs + manifest.json
        [--only ID ...] [--replace] [--tts edge|tone]
"""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import re
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDE_H = ROOT / "firmware/components/kid_app/include/kid_app/action_guide.h"
GUIDE_CC = ROOT / "firmware/components/kid_app/src/action_guide.cc"

KPS_FIRST = 750
KPS_LAST = 799
ICON_FIRST = 210
ICON_LAST = 249
RATE = 24000
MAX_SECONDS = 6
DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"

HINT_ORDER = (
    "None",
    "DialSelectPress",
    "DialPressHoldBack",
    "BootTalk",
    "HoldDialRecord",
    "PressToStart",
    "TiltBoard",
    "ShakeGentle",
    "FlipFaceDown",
    "FlipFaceUp",
    "MicBlow",
    "MicClap",
)

HINT_ZH = {
    "DialSelectPress": "上下选 + 短按确定",
    "DialPressHoldBack": "选卡 + 短按进入 + 长按返回",
    "BootTalk": "按侧边小圆键说话",
    "HoldDialRecord": "按住中间录音、松开播放",
    "PressToStart": "短按一下开始沙漏 / 翻页",
    "TiltBoard": "左右 / 四向歪一歪",
    "ShakeGentle": "轻轻摇一摇",
    "FlipFaceDown": "翻过来趴下",
    "FlipFaceUp": "翻回来正面朝上",
    "MicBlow": "对着小孔轻轻吹气",
    "MicClap": "跟着节奏拍拍小手",
}

KIND_ZH = {
    "FirstEntry": "首次进入该操作模式",
    "WrongInput": "连续 2 次误拨/误按拨轮温和纠偏（>=10s 冷却）",
    "IdleRemind": "菜单 / 书架 / 照顾选择 10s 空闲温和提醒",
}

WHEN_BY_SLUG = {
    "first_dial_select": "首次进入单层选卡/答题界面",
    "first_dial_hold_back": "首次打开游戏/照顾菜单或书架",
    "first_boot_talk": "首页切到聊天图标且麦克风可用时",
    "first_hold_record": "首次进入鹦鹉学舌待录音界面",
    "first_press_start": "首次进入刷牙/洗手沙漏待开始或轻按继续页",
    "first_tilt_board": "首次进入体感滚球或倾斜迷宫",
    "first_shake_gentle": "首次进入摇骰子、摇果树或搓泡泡洗澡",
    "first_flip_down": "首次进入躲猫猫、天黑睡觉或翻面冲水",
    "first_flip_up": "躲猫猫或天亮阶段首次提示翻回正面",
    "first_mic_blow": "首次进入吹蜡烛麦克风游戏",
    "first_mic_clap": "首次进入拍手跟节奏麦克风游戏",
    "correct_tilt": "倾斜游戏里连续 2 次误拨/误按拨轮",
    "correct_shake": "轻摇场景里连续 2 次误拨/误按拨轮",
    "correct_flip_down": "待扣下翻面场景里连续 2 次误拨/误按拨轮",
    "correct_flip_up": "趴下待翻回场景里连续 2 次误拨/误按拨轮",
    "correct_mic_blow": "吹蜡烛里连续 2 次误拨/误按拨轮",
    "correct_mic_clap": "拍手游戏里连续 2 次误拨/误按拨轮",
    "idle_select_card": "游戏/照顾菜单或喂食/换装选卡空闲满 10s",
    "idle_pick_book": "绘本书架空闲满 10s",
}

FORBIDDEN_WORDS = (
    "设备", "按键", "屏幕", "家长", "模式", "系统", "固件", "硬件",
    "笨", "真差", "不对", "错啦", "惩罚", "扣星", "失败",
)

_CONST_RE = re.compile(r"constexpr\s+uint16_t\s+(kGuideClip\w+)\s*=\s*(\d+)\s*;")
_ROW_RE = re.compile(
    r'\{\s*(kGuideClip\w+|\d+)\s*,\s*H::(\w+)\s*,\s*K::(\w+)\s*,\s*"([^"]+)"\s*,\s*\n?\s*"([^"]+)"\s*\}'
)
_TONE_BLOCK_RE = re.compile(
    r"((?:case\s+kGuideClip\w+\s*:\s*)+)return\s*\{\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\}\s*;"
)


@dataclass(frozen=True)
class GuideLine:
    id: int
    hint: str
    icon_id: int
    kind: str
    slug: str
    text: str
    hz1: int
    ms1: int
    hz2: int
    ms2: int
    gap_ms: int
    approved: bool = False


def icon_id_for_hint(hint: str) -> int:
    if hint not in HINT_ORDER or hint == "None":
        raise ValueError(f"unknown ActionHint: {hint!r}")
    art_id = ICON_FIRST + HINT_ORDER.index(hint) - 1
    if not ICON_FIRST <= art_id <= ICON_LAST:
        raise ValueError(f"icon id {art_id} outside {ICON_FIRST}..{ICON_LAST}")
    return art_id


def _parse_header_constants(header_text: str) -> tuple[dict[str, int], dict[int, tuple[int, int, int, int, int]]]:
    consts = {name: int(val) for name, val in _CONST_RE.findall(header_text)}
    if not consts:
        raise ValueError("no kGuideClip* constants found in action_guide.h")
    tones: dict[int, tuple[int, int, int, int, int]] = {}
    for cases_blob, hz1, ms1, hz2, ms2, gap_ms in _TONE_BLOCK_RE.findall(header_text):
        names = re.findall(r"case\s+(kGuideClip\w+)\s*:", cases_blob)
        for name in names:
            if name not in consts:
                raise ValueError(f"unknown clip constant in GuideFallbackTones: {name}")
            tones[consts[name]] = (int(hz1), int(ms1), int(hz2), int(ms2), int(gap_ms))
    return consts, tones


def table(header_path: Path = GUIDE_H, source_path: Path = GUIDE_CC) -> list[GuideLine]:
    header_text = header_path.read_text(encoding="utf-8")
    source_text = source_path.read_text(encoding="utf-8")
    consts, tones = _parse_header_constants(header_text)

    rows: list[GuideLine] = []
    for raw_id, hint, kind, slug, text in _ROW_RE.findall(source_text):
        clip_id = int(raw_id) if raw_id.isdigit() else consts[raw_id]
        if not KPS_FIRST <= clip_id <= KPS_LAST:
            raise ValueError(f"guide clip id {clip_id} outside {KPS_FIRST}..{KPS_LAST}")
        if hint not in HINT_ZH:
            raise ValueError(f"hint {hint!r} missing Chinese description")
        if kind not in KIND_ZH:
            raise ValueError(f"kind {kind!r} missing Chinese description")
        if slug not in WHEN_BY_SLUG:
            raise ValueError(f"slug {slug!r} missing review scenario note")
        if clip_id not in tones:
            raise ValueError(f"clip {clip_id} missing two-syllable fallback tones")
        if not 4 <= len(text) <= 24:
            raise ValueError(f"clip {clip_id} text length out of 4..24 chars: {text!r}")
        for bad in FORBIDDEN_WORDS:
            if bad in text:
                raise ValueError(f"clip {clip_id} contains forbidden word {bad!r}: {text!r}")
        hz1, ms1, hz2, ms2, gap_ms = tones[clip_id]
        rows.append(
            GuideLine(
                id=clip_id,
                hint=hint,
                icon_id=icon_id_for_hint(hint),
                kind=kind,
                slug=slug,
                text=text,
                hz1=hz1,
                ms1=ms1,
                hz2=hz2,
                ms2=ms2,
                gap_ms=gap_ms,
                approved=False,
            )
        )

    if not 16 <= len(rows) <= 20:
        raise ValueError(f"expected 16..20 guide phrases, got {len(rows)}")
    ids = [r.id for r in rows]
    slugs = [r.slug for r in rows]
    if len(ids) != len(set(ids)) or ids != sorted(ids):
        raise ValueError("guide clip ids must be strictly ascending and unique")
    if len(slugs) != len(set(slugs)):
        raise ValueError("guide phrase slugs must be unique")
    return rows


def checklist(rows: list[GuideLine] | None = None) -> str:
    items = rows if rows is not None else table()
    lines = [
        "| KPS1 ID | 文件名 | 动作图标 | 触发类型 | 播放时机 | 中文引导文案 | 无包双音节回退 | 审核状态 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in items:
        fallback = f"{r.hz1}Hz({r.ms1}ms) -> {r.hz2}Hz({r.ms2}ms)"
        lines.append(
            f"| {r.id} | {r.id}.wav | {r.icon_id} ({HINT_ZH[r.hint]}) | {KIND_ZH[r.kind]} | "
            f"{WHEN_BY_SLUG[r.slug]} | {r.text} | {fallback} | approved=false（待成人试听） |"
        )
    return "\n".join(lines)


def manifest_dict(rows: list[GuideLine] | None = None) -> dict:
    items = rows if rows is not None else table()
    return {
        "schema": "kid-action-guide-lines/1",
        "format": "KPS1",
        "kps_id_range": [KPS_FIRST, KPS_LAST],
        "icon_id_range": [ICON_FIRST, ICON_LAST],
        "approved": False,
        "status": "draft_needs_audition",
        "count": len(items),
        "lines": [
            {
                "id": r.id,
                "slug": r.slug,
                "hint": r.hint,
                "hint_zh": HINT_ZH[r.hint],
                "icon_id": r.icon_id,
                "kind": r.kind,
                "when": WHEN_BY_SLUG[r.slug],
                "text": r.text,
                "fallback_two_syllable": {
                    "hz1": r.hz1,
                    "ms1": r.ms1,
                    "gap_ms": r.gap_ms,
                    "hz2": r.hz2,
                    "ms2": r.ms2,
                },
                "max_seconds": MAX_SECONDS,
                "approved": False,
            }
            for r in items
        ],
    }


def render_two_syllable_pcm(line: GuideLine) -> bytes:
    """Deterministic 24 kHz mono PCM16 two-syllable soft chime matching C++ fallback."""
    samples = array.array("h")
    attack = 0.010 * RATE
    release = 0.042 * RATE
    for idx, (hz, ms) in enumerate(((line.hz1, line.ms1), (line.hz2, line.ms2))):
        n = RATE * ms // 1000
        for i in range(n):
            env = min(1.0, i / attack, (n - i) / release)
            phase = 2.0 * math.pi * hz * i / RATE
            wave_val = math.sin(phase) + 0.22 * math.sin(2.0 * phase)
            samples.append(int(0.18 * 32767.0 * env * wave_val / 1.22))
        if idx == 0:
            samples.extend([0] * (RATE * line.gap_ms // 1000))
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


def _write_tone_wav(line: GuideLine, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = render_two_syllable_pcm(line)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def synth(
    output: Path,
    *,
    voice: str = DEFAULT_VOICE,
    only: set[int] | None = None,
    replace: bool = False,
    tts: str = "edge",
    synthesize=None,
) -> dict:
    """Generate unapproved draft WAVs + manifest.json (`approved=false`)."""
    if tts not in ("edge", "tone"):
        raise ValueError(f"unsupported tts mode: {tts!r}")
    rows = [r for r in table() if not only or r.id in only]
    if not rows:
        raise ValueError("no matching guide phrase ids selected")

    output.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "kid-action-guide-lines/1",
        "format": "KPS1",
        "voice": voice if tts == "edge" else "builtin-two-syllable-tone",
        "tts": tts,
        "approved": False,
        "status": "draft_needs_audition",
        "kps_id_range": [KPS_FIRST, KPS_LAST],
        "icon_id_range": [ICON_FIRST, ICON_LAST],
        "lines": [],
    }

    if tts == "edge":
        from content_pipeline import speech

        speech._check_voice("zh-Hans", voice)
        for r in rows:
            sha = speech._generate(
                r.text,
                output / f"{r.id}.wav",
                voice,
                synthesize=synthesize,
                replace=replace,
                max_seconds=MAX_SECONDS,
            )
            manifest["lines"].append(
                {
                    "id": r.id,
                    "slug": r.slug,
                    "hint": r.hint,
                    "icon_id": r.icon_id,
                    "kind": r.kind,
                    "text": r.text,
                    "sha256": sha,
                    "approved": False,
                }
            )
    else:
        for r in rows:
            wav_path = output / f"{r.id}.wav"
            if wav_path.exists() and not replace:
                sha = hashlib.sha256(wav_path.read_bytes()).hexdigest()
            else:
                sha = _write_tone_wav(r, wav_path)
            manifest["lines"].append(
                {
                    "id": r.id,
                    "slug": r.slug,
                    "hint": r.hint,
                    "icon_id": r.icon_id,
                    "kind": r.kind,
                    "text": r.text,
                    "sha256": sha,
                    "approved": False,
                }
            )

    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("checklist")

    m_parser = sub.add_parser("manifest")
    m_parser.add_argument("--output", type=Path, default=None)

    s_parser = sub.add_parser("synth")
    s_parser.add_argument("--output", type=Path, required=True)
    s_parser.add_argument("--voice", default=DEFAULT_VOICE)
    s_parser.add_argument("--only", type=int, nargs="*")
    s_parser.add_argument("--replace", action="store_true")
    s_parser.add_argument("--tts", choices=("edge", "tone"), default="edge")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "checklist":
            print(checklist())
        elif args.cmd == "manifest":
            payload = json.dumps(manifest_dict(), ensure_ascii=False, indent=2) + "\n"
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(payload, encoding="utf-8")
            else:
                sys.stdout.write(payload)
        else:
            out = synth(
                args.output,
                voice=args.voice,
                only=set(args.only or []) or None,
                replace=args.replace,
                tts=args.tts,
            )
            print(
                f"wrote {len(out['lines'])} draft guide clips to {args.output} "
                f"(approved={out['approved']})"
            )
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
