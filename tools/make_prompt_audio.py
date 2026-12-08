#!/usr/bin/env python3
"""Home-rail option prompts (V2-07): one short clip per rail item.

The firmware embeds firmware/components/kid_app/assets/prompts/prompt_<item>.wav
(24 kHz, mono, 16-bit PCM, <= 2 s) and plays the one the child stops on.

  tones                 write the placeholder melodies (no speech, deterministic)
  convert <dir>         turn a parent's recordings <dir>/<item>.<ext> into clips
                        with ffmpeg (mono, 24 kHz, trimmed silence, normalized)

Recordings are content: a parent listens to every clip before committing it.
"""
from __future__ import annotations

import argparse
import array
import math
import struct
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT_DIR = ROOT / "firmware/components/kid_app/assets/prompts"
ITEMS = ("chat", "story", "game", "feed", "sleep")  # HomeItem order
RATE = 24000

# Gentle, distinct pentatonic motifs (Hz, seconds) as placeholders.
MOTIFS = {
    "chat": [(784, 0.12), (1047, 0.18)],
    "story": [(659, 0.16), (587, 0.16), (523, 0.24)],
    "game": [(523, 0.09), (659, 0.09), (784, 0.09), (1047, 0.16)],
    "feed": [(523, 0.11), (523, 0.11), (784, 0.22)],
    "sleep": [(392, 0.26), (330, 0.26), (262, 0.40)],
}


def _write(path: Path, pcm: array.array) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def tones(out_dir: Path = PROMPT_DIR) -> None:
    for item in ITEMS:
        pcm = array.array("h")
        for freq, seconds in MOTIFS[item]:
            n = int(RATE * seconds)
            for i in range(n):
                t = i / RATE
                # 8 ms attack, 40 ms release: no clicks at note edges.
                env = min(1.0, i / (0.008 * RATE), (n - i) / (0.040 * RATE))
                s = math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(4 * math.pi * freq * t)
                pcm.append(int(0.22 * 32767 * env * s / 1.25))
            pcm.extend([0] * int(RATE * 0.03))  # short gap between notes
        _write(out_dir / f"prompt_{item}.wav", pcm)


def ffmpeg_command(src: Path, dst: Path, seconds: int = 2) -> list[str]:
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
            "-af", "silenceremove=start_periods=1:start_threshold=-45dB:"
                   "stop_periods=1:stop_threshold=-45dB,loudnorm=I=-24:TP=-9",
            "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", "-t", str(seconds), str(dst)]


def convert(recordings: Path, out_dir: Path = PROMPT_DIR) -> None:
    for item in ITEMS:
        found = sorted(recordings.glob(f"{item}.*"))
        if not found:
            raise SystemExit(f"missing recording for {item!r} in {recordings}")
        subprocess.run(ffmpeg_command(found[0], out_dir / f"prompt_{item}.wav"), check=True)


IMA_INDEX_TABLE = (
    -1, -1, -1, -1, 2, 4, 6, 8,
    -1, -1, -1, -1, 2, 4, 6, 8,
)
IMA_STEP_TABLE = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
)


def encode_ima_adpcm_wav(pcm: array.array, sample_rate: int = RATE,
                         block_align: int = 256) -> bytes:
    """Encode mono 16-bit PCM samples as standard RIFF WAV IMA-ADPCM (0x0011)."""
    if block_align < 8:
        raise ValueError(f"block_align must be >= 8, got {block_align}")
    total_samples = len(pcm)
    if total_samples == 0:
        raise ValueError("cannot encode empty PCM")
    samples_per_block = 1 + (block_align - 4) * 2
    payload = bytearray()
    step_index = 0
    for start in range(0, total_samples, samples_per_block):
        end = min(start + samples_per_block, total_samples)
        predictor = int(pcm[start])
        payload.extend(struct.pack("<hBB", predictor, step_index, 0))
        nibbles_needed = samples_per_block - 1
        out_byte = 0
        has_low = False
        for k in range(1, nibbles_needed + 1):
            sample = int(pcm[start + k]) if (start + k) < end else 0
            delta = sample - predictor
            code = 8 if delta < 0 else 0
            if delta < 0:
                delta = -delta
            step = IMA_STEP_TABLE[step_index]
            vpdiff = step >> 3
            if delta >= step:
                code |= 4
                delta -= step
                vpdiff += step
            if delta >= (step >> 1):
                code |= 2
                delta -= (step >> 1)
                vpdiff += (step >> 1)
            if delta >= (step >> 2):
                code |= 1
                vpdiff += (step >> 2)
            if code & 8:
                predictor -= vpdiff
            else:
                predictor += vpdiff
            if predictor > 32767:
                predictor = 32767
            elif predictor < -32768:
                predictor = -32768
            step_index += IMA_INDEX_TABLE[code]
            if step_index < 0:
                step_index = 0
            elif step_index > 88:
                step_index = 88
            if not has_low:
                out_byte = code & 0x0F
                has_low = True
            else:
                payload.append(out_byte | ((code & 0x0F) << 4))
                has_low = False
    avg_bytes_per_sec = (sample_rate * block_align) // samples_per_block
    fmt_body = struct.pack(
        "<HHIIHHHH",
        0x0011,             # WAVE_FORMAT_IMA_ADPCM
        1,                  # mono
        sample_rate,
        avg_bytes_per_sec,
        block_align,
        4,                  # bits per sample
        2,                  # cbSize
        samples_per_block,
    )
    fact_body = struct.pack("<I", total_samples)
    body = (
        b"WAVE"
        + b"fmt " + struct.pack("<I", len(fmt_body)) + fmt_body
        + b"fact" + struct.pack("<I", len(fact_body)) + fact_body
        + b"data" + struct.pack("<I", len(payload)) + bytes(payload)
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def compress_wav_file(path: Path, block_align: int = 256) -> tuple[int, int]:
    """Transcode a 24 kHz mono PCM16 WAV file in place to 4-bit IMA-ADPCM WAV.

    Returns (before_bytes, after_bytes). Already-compressed WAVs are untouched.
    """
    raw = path.read_bytes()
    if len(raw) >= 22 and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        # Check fmt tag; leave non-PCM16 WAVs untouched.
        if raw[12:16] == b"fmt " and struct.unpack_from("<H", raw, 20)[0] == 0x0011:
            return len(raw), len(raw)
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise ValueError(f"unsupported prompt WAV format in {path}")
        pcm = array.array("h")
        pcm.frombytes(w.readframes(w.getnframes()))
        if sys.byteorder != "little":
            pcm.byteswap()
    encoded = encode_ima_adpcm_wav(pcm, sample_rate=RATE, block_align=block_align)
    path.write_bytes(encoded)
    return len(raw), len(encoded)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tones")
    c = sub.add_parser("convert")
    c.add_argument("recordings", type=Path)
    a = sub.add_parser("adpcm")
    a.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.cmd == "tones":
        tones()
    elif args.cmd == "convert":
        convert(args.recordings)
    else:
        before = after = 0
        for item in ITEMS:
            p = args.directory / f"prompt_{item}.wav"
            if p.exists():
                b, af = compress_wav_file(p)
                before += b
                after += af
        print(f"compressed prompts in {args.directory}: {before} -> {after} bytes "
              f"(saved {before - after} bytes)")
        return 0
    print(f"prompts written to {PROMPT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
