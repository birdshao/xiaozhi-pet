"""Render short narration cues in the book's native 24 kHz PCM format."""

from array import array
import math
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from typing import Callable
import wave

from content_pipeline.audio_qc import analyze_wav


RATE = 24000
SOUNDS = {"water": 550, "purr": 1050}


def check_cues(text: str, cues: list[dict]) -> None:
    if not isinstance(cues, list) or not cues:
        raise ValueError("narration cues must be a nonempty list")
    parts = []
    for cue in cues:
        if not isinstance(cue, dict):
            raise ValueError("invalid narration cue")
        if set(cue) == {"text"} and isinstance(cue["text"], str) and cue["text"].strip():
            parts.append(cue["text"])
        elif set(cue) == {"pause_ms"} and type(cue["pause_ms"]) is int and 100 <= cue["pause_ms"] <= 900:
            continue
        elif set(cue) == {"sound"} and isinstance(cue["sound"], str) and cue["sound"] in SOUNDS:
            continue
        else:
            raise ValueError("invalid narration cue")
    if "".join(parts) != text:
        raise ValueError("narration text must match the page")


def read_pcm(path: Path) -> array:
    with wave.open(str(path), "rb") as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(),
                stream.getcomptype()) != (1, 2, RATE, "NONE"):
            raise ValueError("expected 24 kHz mono PCM16 narration")
        frames = stream.getnframes()
        payload = stream.readframes(frames)
        if len(payload) != frames * 2:
            raise ValueError("truncated narration")
    samples = array("h")
    samples.frombytes(payload)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def write_pcm(path: Path, samples: array) -> None:
    if sys.byteorder != "little":
        samples = samples[:]
        samples.byteswap()
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())


def silence(ms: int) -> array:
    return array("h", [0]) * (RATE * ms // 1000)


def softened_speech(path: Path) -> array:
    raw = read_pcm(path)
    # Keep a margin around utterances and let the authored cues control longer pauses.
    first = next((i for i, sample in enumerate(raw) if abs(sample) >= 90), None)
    last = next((i for i, sample in enumerate(reversed(raw)) if abs(sample) >= 90), None)
    if first is None or last is None:
        raise ValueError("narration sentence has no speech")
    core = raw[max(0, first - 1200):min(len(raw), len(raw) - last + 1920)]
    return array("h", (round(sample * 0.7) for sample in core))


def effect(name: str) -> array:
    """Original, deterministic foley, softly gated to avoid a sharp onset."""
    size = RATE * SOUNDS[name] // 1000
    random = Random(1003)
    out = array("h")
    for i in range(size):
        t = i / RATE
        if name == "water":
            value = 0.0
            for start in (0.035, 0.178, 0.315):
                age = t - start
                if 0 <= age <= 0.14:
                    envelope = min(1, age / 0.012) * (1 - age / 0.14) ** 2
                    value += envelope * (0.025 * math.sin(math.tau * (860 * age - 900 * age**2))
                                         + 0.010 * random.uniform(-1, 1))
        else:
            edge = min(1, t / 0.19, (size - 1 - i) / (RATE * 0.23))
            pulse = 0.58 + 0.42 * math.sin(math.tau * 7.2 * t)
            value = edge * pulse * (0.034 * math.sin(math.tau * 104 * t)
                                    + 0.012 * math.sin(math.tau * 156 * t))
        out.append(round(32767 * value))
    return out


def render_cues(text: str, cues: list[dict], target: Path,
                speak: Callable[[str, Path], None]) -> list[dict]:
    check_cues(text, cues)
    samples = array("h")
    timeline = []
    with TemporaryDirectory(dir=target.parent) as temp:
        line = Path(temp) / "sentence.wav"
        for cue in cues:
            start = len(samples)
            if "text" in cue:
                speak(cue["text"], line)
                samples.extend(softened_speech(line))
            elif "pause_ms" in cue:
                samples.extend(silence(cue["pause_ms"]))
            else:
                samples.extend(effect(cue["sound"]))
            timeline.append({**cue, "start_ms": round(start * 1000 / RATE),
                             "end_ms": round(len(samples) * 1000 / RATE)})
    write_pcm(target, samples)
    analyze_wav(target)
    return timeline
