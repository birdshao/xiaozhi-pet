"""Build the draft listening game from pinned animal recordings and spoken labels."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener

from content_pipeline.assets import _NoRedirect
from content_pipeline.audio_qc import analyze_wav
from content_pipeline.game_lessons import ANIMAL_PROMPTS, audio_map, audio_script, validate_lesson
from content_pipeline.game_packaging import stage_game
from content_pipeline.game_review import make_game_review_packet
from content_pipeline.review_templates import make_review_template
from content_pipeline.schema import ContentError, write_json
from content_pipeline.speech import _ffmpeg_binary, _generate
from tools.game_pack import read_wav, write_wav

LESSON = Path(__file__).resolve().parents[1] / "curriculum/games/animal_sounds.lesson.json"
VOICE = "zh-CN-XiaoxiaoNeural"
QUESTION = "听一听，是谁在叫？"
MAX_RECORDING_BYTES = 500_000
QUESTION_GAP_PCM_BYTES = 24000 * 180 // 1000 * 2


def _recording_pcm(recording: dict, ffmpeg: str) -> bytes:
    request = Request(recording["url"], headers={
        "User-Agent": "XiaozhiPetContentDevelopment/1.0 (open-source educational prototype)",
    })
    with build_opener(_NoRedirect).open(request, timeout=25) as response:
        raw = response.read(MAX_RECORDING_BYTES + 1)
    if len(raw) > MAX_RECORDING_BYTES or hashlib.sha256(raw).hexdigest() != recording["sha256"]:
        raise ContentError("animal recording bytes differ from the pinned source")
    return subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-i", "pipe:0",
         "-ss", str(recording["start_ms"] / 1000), "-t", str(recording["limit_ms"] / 1000),
         "-vn", "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1"],
        input=raw, capture_output=True, check=True, timeout=25,
    ).stdout


def scale_pcm(samples: bytes, peak_limit: int) -> bytes:
    """Scale to the chosen peak, preserving the authentic waveform."""
    pcm = array.array("h")
    pcm.frombytes(samples)
    if sys.byteorder != "little":
        pcm.byteswap()
    peak = max(map(abs, pcm), default=0)
    if not peak:
        raise ContentError("animal sound clip has no usable audio")
    pcm = array.array("h", (round(sample * peak_limit / peak) for sample in pcm))
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def build_preview(output: Path) -> dict:
    if output.exists():
        raise ContentError("animal sound preview needs a new output directory")
    lesson = validate_lesson(json.loads(LESSON.read_text(encoding="utf-8")))
    ffmpeg = _ffmpeg_binary()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp) / "preview"
        audio = root / "audio"
        audio.mkdir(parents=True)
        intro_file = audio / "intro.wav"
        _generate(QUESTION, intro_file, VOICE, synthesize=None, replace=False, max_seconds=8)
        intro = scale_pcm(read_wav(intro_file, QUESTION), 10000)
        calls = {text: art for art, text in ANIMAL_PROMPTS.items()}
        mapping = audio_map(lesson)
        entries = []
        for key, text in audio_script(lesson)["clips"].items():
            rel = mapping["clips"][key]
            wav = audio / rel
            if text in calls:
                recording = lesson["source"]["recordings"][calls[text]]
                # Leave 180 ms between narration and the recording, and lower the bark peak.
                call = scale_pcm(_recording_pcm(recording, ffmpeg), 8200)
                write_wav(wav, intro + bytes(QUESTION_GAP_PCM_BYTES) + call)
                analyze_wav(wav, max_seconds=10)
            else:
                _generate(text, wav, VOICE, synthesize=None, replace=False, max_seconds=8)
            entries.append({"clip_key": key, "path": rel, "spoken_text": text,
                            "sha256": hashlib.sha256(wav.read_bytes()).hexdigest()})
        write_json(audio / "audio_map.json", mapping)
        write_json(audio / "audio.manifest.json", {
            "schema_version": "GAMEAUDIO1", "status": "draft", "provider": "edge-tts",
            "voice": VOICE, "lesson_uid": lesson["lesson_uid"],
            "lesson_sha256": hashlib.sha256(LESSON.read_bytes()).hexdigest(), "audio": entries,
            "note": "Spoken labels and three genuine animal calls; pending adult review.",
        })
        stage = root / "staged"
        stage_game(LESSON, audio / "audio_map.json", stage)
        review = make_game_review_packet(stage)
        make_review_template(stage, kind="game")
        report = {
            "status": review["status"], "rounds": len(review["rounds"]),
            "unique_audio_clips": review["unique_audio_clips"],
            "checked_hash": review["checked_hash"],
        }
        write_json(root / "preview-report.json", report)
        root.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build_preview(args.output_dir), ensure_ascii=False))


if __name__ == "__main__":
    main()
