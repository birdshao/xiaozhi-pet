#!/usr/bin/env python3
"""Build neural TTS audio clips and KPS1 sound pack for Categorized English Flashcards.

Reads `kWords[]` directly from `firmware/components/kid_app/src/english_cards.cc`
(single source of truth) and synthesizes 24 kHz mono PCM16 audio via Edge TTS:
  - 10..14   : English quiz session cues (en-US-AnaNeural)
  - 100..147 : Pure English word + short playful phrase (auto-play on card flip)
  - 200..247 : Chinese meaning (zh-CN-XiaoshuangNeural, on Dial Short Press)
  - 300..347 : English Listen & Pick quiz prompt ("Where is the ...?")

Outputs:
  - `<kps-out>` (default `build/english_cards.kps`) ready for `/sdcard/sounds/english_cards.kps`
    or live USB TUP1 upload (`tools/tuantuan_usb_update.py`)
  - Optional `--preview-wavs <dir>` exporting audition WAVs + `english_manifest.json`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import struct
import sys
import wave
import zlib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import sound_pack  # noqa: E402
from tools.build_v10_media_bundle import (  # noqa: E402
    _decode_mp3_bytes_to_pcm16_24k,
    _trim_tail_silence,
    _write_pcm16_wav,
)

ENGLISH_H = ROOT / "firmware" / "components" / "kid_app" / "include" / "kid_app" / "english_cards.h"

SESSION_CLIPS: tuple[tuple[int, str, str, str], ...] = (
    (10, "quiz_invite", "en", "Quiz time! Press the button to play!"),
    (11, "quiz_right", "en", "Great job! You got it!"),
    (12, "quiz_try_again", "en", "Hmm, listen again and try another one!"),
    (13, "quiz_reveal", "en", "Look, here it is!"),
    (14, "quiz_done", "en", "Awesome! You finished the English quiz!"),
)

_WORD_RE = re.compile(
    r'MakeEnglishWord\(\s*(\d+)\s*,\s*EnglishCategory::(\w+)\s*,\s*[^,]+,\s*'
    r'"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\)'
)

CATEGORY_TITLES_ZH = {
    "Animals": "动物朋友",
    "Food": "美味食物",
    "Vehicles": "交通工具",
    "Daily": "日常物品",
    "Nature": "自然天气",
    "NumShape": "数字形状",
}


@dataclass(frozen=True)
class WordRow:
    index: int
    category: str
    word_en: str
    phrase_en: str
    word_zh: str
    quiz_en: str


def parse_words(src_path: Path = ENGLISH_H) -> list[WordRow]:
    text = src_path.read_text(encoding="utf-8")
    rows = [
        WordRow(
            index=int(m.group(1)),
            category=m.group(2),
            word_en=m.group(3),
            phrase_en=m.group(4),
            word_zh=m.group(5),
            quiz_en=m.group(6),
        )
        for m in _WORD_RE.finditer(text)
    ]
    if len(rows) != 48:
        raise ValueError(f"Expected 48 English words in {src_path}, parsed {len(rows)}")
    return rows


def build_kps1(clips: list[tuple[int, bytes]], revision: int = 1) -> bytes:
    """Pack (clip_id, raw_pcm16_bytes) sorted by clip_id into verified KPS1 binary."""
    ordered = sorted(clips, key=lambda x: x[0])
    if not ordered or len(ordered) > sound_pack.MAX_CLIPS:
        raise ValueError(f"Invalid clip count: {len(ordered)}")
    data_offset = sound_pack.HEADER.size + len(ordered) * sound_pack.RECORD.size
    table = bytearray()
    payload = bytearray()
    cur = data_offset
    for cid, pcm in ordered:
        if len(pcm) % 2 != 0:
            pcm = pcm + b"\x00"
        pad = (-len(pcm)) & 3
        table.extend(sound_pack.RECORD.pack(cid, 0, cur, len(pcm), zlib.crc32(pcm) & 0xFFFFFFFF))
        payload.extend(pcm)
        if pad:
            payload.extend(b"\x00" * pad)
        cur += len(pcm) + pad

    total_bytes = data_offset + len(payload)
    table_crc = zlib.crc32(table) & 0xFFFFFFFF
    head_prefix = struct.pack(
        "<4sHHIIIII",
        sound_pack.MAGIC,
        sound_pack.VERSION,
        len(ordered),
        sound_pack.RATE,
        revision,
        data_offset,
        total_bytes,
        table_crc,
    )
    head_crc = zlib.crc32(head_prefix) & 0xFFFFFFFF
    header = head_prefix + struct.pack("<I", head_crc)
    return header + bytes(table) + bytes(payload)


async def synth_all(jobs: list[dict], concurrency: int = 8) -> None:
    import edge_tts

    sem = asyncio.Semaphore(concurrency)

    async def _one(job: dict) -> None:
        out_wav: Path = job["wav"]
        if out_wav.exists() and out_wav.stat().st_size > 1000:
            return
        async with sem:
            voices = (
                ("en-US-AnaNeural", "en-US-JennyNeural")
                if job["lang"] == "en"
                else ("zh-CN-XiaoshuangNeural", "zh-CN-XiaoyiNeural")
            )
            rate = "-10%" if job["lang"] == "en" else "-5%"
            last_err = None
            for attempt in range(4):
                voice = voices[0] if attempt < 2 else voices[1]
                try:
                    comm = edge_tts.Communicate(job["text"], voice, rate=rate)
                    chunks: list[bytes] = []
                    async for msg in comm.stream():
                        if msg.get("type") == "audio" and msg.get("data"):
                            chunks.append(msg["data"])
                    mp3 = b"".join(chunks)
                    if not mp3:
                        raise RuntimeError("Empty audio stream from edge_tts")
                    pcm = _decode_mp3_bytes_to_pcm16_24k(mp3)
                    pcm = _trim_tail_silence(pcm)
                    out_wav.parent.mkdir(parents=True, exist_ok=True)
                    _write_pcm16_wav(out_wav, pcm)
                    return
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(0.4 * (attempt + 1))
            raise RuntimeError(f"Failed TTS for clip {job['id']} ({job['text']!r}): {last_err}")

    await asyncio.gather(*(_one(j) for j in jobs))


def read_wav_pcm(wav_path: Path) -> bytes:
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == sound_pack.RATE
        return wf.readframes(wf.getnframes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kps-out", type=Path, default=ROOT / "build" / "english_cards.kps")
    parser.add_argument("--wav-dir", type=Path, default=ROOT / "build" / "english_wavs")
    parser.add_argument("--preview-dir", type=Path, default=None)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()

    words = parse_words()
    jobs: list[dict] = []
    for cid, slug, lang, text in SESSION_CLIPS:
        jobs.append({"id": cid, "slug": slug, "lang": lang, "text": text,
                     "wav": args.wav_dir / f"{cid:03d}_{slug}.wav"})
    for w in words:
        stem = re.sub(r"[^a-z0-9]+", "_", w.word_en.lower()).strip("_")
        jobs.append({"id": 100 + w.index, "slug": f"en_{stem}", "lang": "en", "text": w.phrase_en,
                     "wav": args.wav_dir / f"{100 + w.index:03d}_en_{stem}.wav"})
        jobs.append({"id": 200 + w.index, "slug": f"zh_{stem}", "lang": "zh", "text": w.word_zh,
                     "wav": args.wav_dir / f"{200 + w.index:03d}_zh_{stem}.wav"})
        jobs.append({"id": 300 + w.index, "slug": f"quiz_{stem}", "lang": "en", "text": w.quiz_en,
                     "wav": args.wav_dir / f"{300 + w.index:03d}_quiz_{stem}.wav"})

    print(f"Synthesizing {len(jobs)} English/Chinese neural TTS clips into {args.wav_dir}...")
    asyncio.run(synth_all(jobs, concurrency=args.concurrency))

    clips = [(j["id"], read_wav_pcm(j["wav"])) for j in jobs]
    kps_bytes = build_kps1(clips, revision=1)
    args.kps_out.parent.mkdir(parents=True, exist_ok=True)
    args.kps_out.write_bytes(kps_bytes)
    print(f"Packed {len(clips)} clips into {args.kps_out} ({len(kps_bytes)} bytes, {len(kps_bytes)/1024/1024:.2f} MB)")

    if args.preview_dir is not None:
        args.preview_dir.mkdir(parents=True, exist_ok=True)
        manifest_words = []
        for w in words:
            stem = re.sub(r"[^a-z0-9]+", "_", w.word_en.lower()).strip("_")
            en_dst = args.preview_dir / f"{100 + w.index:03d}_en_{stem}.wav"
            zh_dst = args.preview_dir / f"{200 + w.index:03d}_zh_{stem}.wav"
            qz_dst = args.preview_dir / f"{300 + w.index:03d}_quiz_{stem}.wav"
            en_dst.write_bytes((args.wav_dir / en_dst.name).read_bytes())
            zh_dst.write_bytes((args.wav_dir / zh_dst.name).read_bytes())
            qz_dst.write_bytes((args.wav_dir / qz_dst.name).read_bytes())
            manifest_words.append({
                "index": w.index,
                "category": w.category,
                "category_zh": CATEGORY_TITLES_ZH[w.category],
                "word_en": w.word_en,
                "phrase_en": w.phrase_en,
                "word_zh": w.word_zh,
                "quiz_en": w.quiz_en,
                "en_wav": en_dst.name,
                "zh_wav": zh_dst.name,
                "quiz_wav": qz_dst.name,
            })
        (args.preview_dir / "english_manifest.json").write_text(
            json.dumps({"clips": len(clips), "kps_bytes": len(kps_bytes), "words": manifest_words},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"Exported audition WAVs + manifest to {args.preview_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
