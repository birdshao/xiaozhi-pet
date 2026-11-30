"""Batch narration of licensed story text and original preschool game prompts.

Default backend: optional edge-tts online service + ffmpeg conversion. Generated
WAV is a *draft* needing adult audition and provider terms review. Tests inject
an offline synthetic backend marked test_only. No child microphone data is used.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from typing import Callable

from content_pipeline.schema import ContentError, content_digest, validate_document, write_json
from content_pipeline.game_lessons import audio_map, audio_script, validate_lesson
from content_pipeline.packaging import _asset, _sha_file

VOICE = re.compile(r"^(zh-CN|en-US)-[A-Za-z]+Neural$")
MAX_WAV = 3 * 1024 * 1024
SpeechFn = Callable[[str, Path, str], None]


def _check_voice(locale: str, voice: str) -> None:
    expected = "zh-CN" if locale == "zh-Hans" else "en-US" if locale == "en" else None
    if expected is None or not isinstance(voice, str) or not VOICE.fullmatch(voice) \
            or not voice.startswith(expected + "-"):
        raise ContentError("speech: voice must match zh-Hans or en locale")


def _ffmpeg_binary() -> str:
    """Prefer OS ffmpeg; also support the self-contained imageio-ffmpeg wheel."""
    system = shutil.which("ffmpeg")
    if system:
        return system
    try:
        import imageio_ffmpeg
        portable = imageio_ffmpeg.get_ffmpeg_exe()
        if portable and Path(portable).is_file():
            return str(portable)
    except (ImportError, OSError, RuntimeError):
        pass
    raise ContentError(
        "speech: install ffmpeg or the optional imageio-ffmpeg Python package")


def _decode_mp3_miniaudio(mp3_bytes: bytes, output: Path) -> None:
    """Decode MP3 bytes in memory to exact 24 kHz mono PCM16 WAV via miniaudio."""
    try:
        import miniaudio
    except ImportError as exc:
        raise ContentError(
            "speech: install ffmpeg, imageio-ffmpeg, or miniaudio to decode MP3"
        ) from exc
    if not mp3_bytes:
        raise ContentError("speech: empty MP3 payload from edge-tts")
    try:
        decoded = miniaudio.decode(
            mp3_bytes,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=24000,
        )
        samples = decoded.samples
        if sys.byteorder != "little":
            import array

            arr = array.array("h", samples)
            arr.byteswap()
            pcm = arr.tobytes()
        else:
            pcm = samples.tobytes()
    except Exception as exc:
        raise ContentError(f"speech: miniaudio decode failed: {type(exc).__name__}") from exc
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(pcm)


def _edge_backend(
    text: str,
    output: Path,
    voice: str,
    *,
    rate: str = "+0%",
    pitch: str = "+0Hz",
) -> None:
    """Generate MP3 using edge-tts then transcode to exact 24 kHz PCM16 WAV."""
    try:
        import edge_tts
    except ImportError as exc:
        raise ContentError("speech: install optional edge-tts package") from exc

    ffmpeg_bin: str | None = None
    ffmpeg_err: ContentError | None = None
    try:
        ffmpeg_bin = _ffmpeg_binary()
    except ContentError as exc:
        ffmpeg_err = exc

    comm_kwargs: dict[str, str] = {}
    if rate != "+0%":
        comm_kwargs["rate"] = rate
    if pitch != "+0Hz":
        comm_kwargs["pitch"] = pitch

    if ffmpeg_bin is None:
        try:
            import miniaudio  # noqa: F401
        except ImportError:
            assert ffmpeg_err is not None
            raise ffmpeg_err from None

        async def _stream_mp3() -> bytes:
            comm = edge_tts.Communicate(text, voice, **comm_kwargs)
            chunks: list[bytes] = []
            async for msg in comm.stream():
                if msg.get("type") == "audio" and msg.get("data"):
                    chunks.append(msg["data"])
            return b"".join(chunks)

        try:
            mp3_bytes = asyncio.run(_stream_mp3())
        except Exception as exc:
            raise ContentError(f"speech: edge-tts stream failed: {type(exc).__name__}") from exc
        _decode_mp3_miniaudio(mp3_bytes, output)
        return

    with tempfile.TemporaryDirectory(prefix="lcp-tts-") as t:
        work = Path(t)
        mp3, wav = work / "voice.mp3", work / "voice.wav"
        try:
            asyncio.run(edge_tts.Communicate(text, voice, **comm_kwargs).save(str(mp3)))
            subprocess.run(
                [ffmpeg_bin, "-nostdin", "-hide_banner", "-loglevel", "error",
                 "-y", "-i", str(mp3), "-ar", "24000", "-ac", "1",
                 "-c:a", "pcm_s16le", str(wav)],
                check=True, capture_output=True, timeout=90,
            )
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired,
                RuntimeError) as exc:
            raise ContentError(f"speech: backend or ffmpeg failed: {type(exc).__name__}") from exc
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(wav, output)


WINDOWS_MANDARIN_VOICE = "Microsoft Huihui Desktop"


def _windows_sapi_backend(text: str, output: Path, voice: str, *, rate: int = 0) -> None:
    """Use an installed Mandarin voice through Windows System.Speech."""
    script = """
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$synth = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $synth.SelectVoice($request.voice)
    if ($synth.Voice.Culture.Name -ne 'zh-CN') { throw 'Mandarin voice required' }
    $synth.Rate = [int]$request.rate
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
        24000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $synth.SetOutputToWaveFile($request.output, $format)
    $synth.Speak([string]$request.text)
} finally {
    $synth.Dispose()
}
"""
    try:
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            input=json.dumps({"text": text, "output": str(output.resolve()), "voice": voice,
                              "rate": rate}),
            encoding="utf-8", capture_output=True, check=True, timeout=30,
        )
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ContentError(f"speech: Windows synthesis failed for installed voice {voice!r}") from exc


def _windows_sapi_game_clip(text: str, output: Path, voice: str) -> None:
    """Keep a short game clip responsive while retaining every audible sample."""
    from tools import game_pack

    _windows_sapi_backend(text, output, voice)
    pcm = game_pack.read_wav(output, text)
    nonzero_bytes = len(pcm.rstrip(b"\0"))
    # Restore alignment if the high byte of the last nonzero sample was zero.
    voiced_bytes = ((nonzero_bytes + 1) // 2) * 2
    tail_bytes = game_pack.RATE * 2 * 120 // 1000
    if voiced_bytes and voiced_bytes + tail_bytes < len(pcm):
        game_pack.write_wav(output, pcm[:voiced_bytes + tail_bytes])


def _validate_wav(path: Path, max_seconds: int) -> None:
    from tools import game_pack
    _asset(path.parent, path.name, max_size=MAX_WAV)
    try:
        if max_seconds == 10:
            game_pack.read_wav(path, path.name)
            return
        with wave.open(str(path), "rb") as w:
            if w.getframerate() != 24000 or w.getnchannels() != 1 or \
                    w.getsampwidth() != 2 or w.getcomptype() != "NONE" or \
                    not 1 <= w.getnframes() <= 24000 * max_seconds:
                raise ContentError("speech: WAV must be 24 kHz mono PCM16 and within limit")
            if len(w.readframes(w.getnframes())) != w.getnframes() * 2:
                raise ContentError("speech: WAV truncated")
    except (OSError, wave.Error, EOFError) as exc:
        raise ContentError("speech: invalid WAV") from exc


def _generate(text: str, target: Path, voice: str, *, synthesize: SpeechFn | None,
              replace: bool, max_seconds: int) -> str:
    if target.exists() and not replace:
        raise ContentError(f"speech: {target.name} already exists; use --replace")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".tts-") as temp:
        scratch = Path(temp) / "voice.wav"
        backend = synthesize or _edge_backend
        backend(text, scratch, voice)
        _validate_wav(scratch, max_seconds)
        shutil.copyfile(scratch, target)
    return _sha_file(target, MAX_WAV)


def _speech_backend(locale: str, voice: str, provider: str,
                    synthesize: SpeechFn | None) -> SpeechFn | None:
    if provider == "edge-tts":
        _check_voice(locale, voice)
        return synthesize
    if provider == "windows-sapi":
        if locale != "zh-Hans" or not isinstance(voice, str) or not voice.strip():
            raise ContentError("speech: Windows SAPI requires zh-Hans and an installed Mandarin voice name")
        return _windows_sapi_backend if synthesize is None else synthesize
    raise ContentError("speech: unsupported provider")


def narrate_book(lcir_file: Path, output_dir: Path, *, voice: str,
                 synthesize: SpeechFn | None = None,
                 test_only: bool = False, replace: bool = False,
                 provider: str = "edge-tts") -> dict:
    """Create one per-page narration and an auditable byte manifest."""
    if synthesize is not None and not test_only:
        raise ContentError("speech: injected synthesis must be explicitly test_only")
    doc = validate_document(json.loads(Path(lcir_file).read_text(encoding="utf-8")))
    backend = _speech_backend(doc["locale"], voice, provider, synthesize)
    base = Path(output_dir)
    manifest_path = base / "audio.manifest.json"
    if manifest_path.exists() and not replace:
        raise ContentError("speech: audio manifest already exists; use --replace")
    entries = []
    for p in doc["pages"]:
        n = p["number"]
        text = p["text"]
        if len(text) > 320:
            raise ContentError(f"speech: page {n} exceeds KPB2 320-char limit")
        rel = f"audio/page_{n:02d}.wav"
        digest = _generate(text, base / rel, voice, synthesize=backend,
                           replace=replace, max_seconds=60)
        entries.append({
            "page": n, "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "path": rel, "sha256": digest,
        })
    manifest = {
        "schema_version": "BOOKAUDIO1",
        "status": "test_only" if test_only else "draft",
        "provider": "offline_synthetic_fixture" if test_only else provider,
        "voice": voice, "item_uid": doc["item_uid"],
        "content_digest": content_digest(doc), "audio": entries,
        "note": "Speech is unreviewed; verify age suitability, pronunciation and provider terms.",
    }
    write_json(manifest_path, manifest)
    return manifest


def narrate_game(lesson_file: Path, output_dir: Path, *, voice: str,
                 synthesize: SpeechFn | None = None,
                 test_only: bool = False, replace: bool = False,
                 provider: str = "edge-tts") -> dict:
    """Create de-duplicated WAVs and the existing stage_game audio_map.json."""
    if synthesize is not None and not test_only:
        raise ContentError("speech: injected synthesis must be explicitly test_only")
    lesson = validate_lesson(json.loads(Path(lesson_file).read_text(encoding="utf-8")))
    backend = _speech_backend(lesson["locale"], voice, provider, synthesize)
    if provider == "windows-sapi" and synthesize is None:
        backend = _windows_sapi_game_clip
    script = audio_script(lesson)
    base = Path(output_dir)
    manifest_path = base / "audio.manifest.json"
    if manifest_path.exists() and not replace:
        raise ContentError("speech: audio manifest already exists; use --replace")
    entries = []
    for clip_id, text in script["clips"].items():
        rel = f"clips/{clip_id}.wav"
        digest = _generate(text, base / rel, voice,
                           synthesize=backend, replace=replace, max_seconds=10)
        entries.append({"clip_key": clip_id, "spoken_text": text,
                        "path": rel, "sha256": digest})
    manifest = {
        "schema_version": "GAMEAUDIO1",
        "status": "test_only" if test_only else "draft",
        "provider": "offline_synthetic_fixture" if test_only else provider,
        "voice": voice, "lesson_uid": lesson["lesson_uid"],
        "lesson_sha256": hashlib.sha256(Path(lesson_file).read_bytes()).hexdigest(),
        "audio": entries,
        "note": "Listen to every recording; generated voices are not approved automatically.",
    }
    write_json(manifest_path, manifest)
    write_json(base / "audio_map.json", audio_map(lesson))
    if "guidance" in lesson:
        from tools import game_pack

        session_clips = {}
        for slot in sorted(game_pack.SESSION_CLIPS):
            if slot in lesson["guidance"]:
                text = lesson["guidance"][slot]
                rel = f"session_clips/{slot}.wav"
                digest = _generate(text, base / rel, voice,
                                   synthesize=backend, replace=replace, max_seconds=10)
                session_clips[slot] = {"path": rel, "spoken_text": text, "sha256": digest}
        if session_clips:
            write_json(base / "session_audio.json", {
                "schema_version": "GAMESESSION1",
                "lesson_uid": lesson["lesson_uid"],
                "status": "test_only" if test_only else "draft",
                "provider": None if test_only else provider,
                "clips": session_clips,
            })
    return manifest
