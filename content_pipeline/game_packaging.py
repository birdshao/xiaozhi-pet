"""Stage 15 original math game rounds and build KPG1 after adult review.

Never silently synthesize speech or approve a pack. 24 kHz PCM16 speech WAVs
must be provided for every utterance listed by game_lessons.audio_script().
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
import shutil

from content_pipeline.audio_qc import analyze_wav
from content_pipeline.game_lessons import audio_key, audio_script, validate_lesson
from content_pipeline.packaging import VOICE_PROVENANCE_OPEN, _asset, _hash, _sha_file
from content_pipeline.schema import ContentError, canonical_json, write_json
from tools import game_pack

MAX_GAME_WAV = game_pack.MAX_CLIP_BYTES + 1024


def _session_audio(value: object, lesson_uid: str) -> dict:
    if not isinstance(value, dict) or set(value) != {
            "schema_version", "lesson_uid", "status", "provider", "clips"} \
            or value["schema_version"] != "GAMESESSION1" or value["lesson_uid"] != lesson_uid \
            or value["status"] not in ("draft", "test_only") \
            or value["provider"] not in (None, "recorded", "edge-tts", "windows-sapi"):
        raise ContentError("game session audio: invalid schema, lesson, status or provider")
    clips = value["clips"]
    if not isinstance(clips, dict) or not clips or set(clips) - set(game_pack.SESSION_CLIPS):
        raise ContentError("game session audio: expected one or more KPG1 session slots")
    for slot, clip in clips.items():
        if not isinstance(clip, dict) or set(clip) != {"path", "spoken_text", "sha256"}:
            raise ContentError(f"game session audio {slot}: expected path, spoken_text and sha256")
        text = clip["spoken_text"]
        sha = clip["sha256"]
        if not isinstance(clip["path"], str) or not isinstance(text, str) or \
                not 1 <= len(text.strip()) <= 200 or not isinstance(sha, str) or \
                not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ContentError(f"game session audio {slot}: invalid path, spoken text or SHA-256")
    return value


def _session_paths(manifest: dict) -> dict[str, str]:
    return {slot: f"clips/session-{slot}.wav" for slot in sorted(manifest["clips"])}


def requires_game_voice_terms(attribution: dict) -> bool:
    session = attribution.get("session_audio")
    return attribution.get("audio_provider") in VOICE_PROVENANCE_OPEN or (
        session is not None and session["provider"] in VOICE_PROVENANCE_OPEN
    )


def _attach_session_audio(stage_dir: Path, session_audio_file: Path, lesson_uid: str,
                          game: dict, attribution: dict) -> None:
    session_audio_file = Path(session_audio_file)
    output_root = stage_dir.resolve()
    session = _session_audio(json.loads(session_audio_file.read_text(encoding="utf-8")),
                             lesson_uid)
    paths = _session_paths(session)
    for slot, rel in paths.items():
        record = session["clips"][slot]
        source = _asset(session_audio_file.parent, record["path"], max_size=MAX_GAME_WAV)
        if source.is_relative_to(output_root):
            raise ContentError("session audio source cannot be inside stage directory")
        if _sha_file(source, MAX_GAME_WAV) != record["sha256"]:
            raise ContentError(f"game session audio {slot}: source SHA-256 mismatch")
        game_pack.read_wav(source, record["spoken_text"])
        analyze_wav(source, max_seconds=10)
        shutil.copyfile(source, stage_dir / rel)
    game["session_audio"] = paths
    attribution["session_audio"] = session
    attribution["audio_test_only"] = (attribution.get("audio_test_only") is True or
                                      session["status"] == "test_only")


def _audio_map(mapping: object, required: set[str]) -> dict[str, str]:
    if not isinstance(mapping, dict) or set(mapping) != {"schema_version", "clips"} or \
            mapping["schema_version"] != 1 or not isinstance(mapping["clips"], dict):
        raise ContentError("game audio map: schema_version=1 and clips required")
    clips = mapping["clips"]
    if set(clips) != required:
        raise ContentError("game audio map: clip keys missing or extra")
    return clips


def _manifest(stage_dir: Path) -> dict:
    lesson_file = stage_dir / "lesson.json"
    game_file = stage_dir / "game.json"
    attr_file = stage_dir / "attribution.json"
    lesson = validate_lesson(json.loads(lesson_file.read_text(encoding="utf-8")))
    game = json.loads(game_file.read_text(encoding="utf-8"))
    attr = json.loads(attr_file.read_text(encoding="utf-8"))
    if not isinstance(game, dict) or game.get("approved") is not False or \
            game.get("schema_version") != 1 or \
            game.get("package_type") != "game" or \
            game.get("content_id") != lesson["content_id"] or \
            game.get("revision") != lesson["revision"] or \
            game.get("game_id") != lesson["game_id"]:
        raise ContentError("game: staged header or review status conflicts with lesson")
    expected = set(audio_script(lesson)["clips"])
    used = set()
    if len(game.get("rounds", [])) != len(lesson["rounds"]):
        raise ContentError("game: staged round count mismatch")
    for index, (item, source) in enumerate(zip(game["rounds"], lesson["rounds"]), 1):
        options = source["options"]
        expected_round = {
            "kind": source["kind"],
            "prompt": source["prompt"],
            "prompt_audio": f"clips/{audio_key(source['prompt'])}.wav",
            "question_art": source["question_art"],
            "answer": source["answer"],
            "approved": False,
            "options": [{
                "art": option["art"],
                "label": option["label"],
                "audio": f"clips/{audio_key(option['label'])}.wav",
            } for option in options],
        }
        if item != expected_round:
            raise ContentError(f"game: staged round {index} differs from validated lesson")
        used.add(item["prompt_audio"])
        for option in item["options"]:
            used.add(option["audio"])
    required_files = {f"clips/{key}.wav" for key in expected}
    if used != required_files or len(game["rounds"]) != len(lesson["rounds"]):
        raise ContentError("game: staged clip/round mismatch")
    session_hashes = {}
    if "session_audio" in attr:
        session = _session_audio(attr["session_audio"], lesson["lesson_uid"])
        paths = _session_paths(session)
        if game.get("session_audio") != paths:
            raise ContentError("game: staged session slots differ from attribution")
        session_hashes = {rel: session["clips"][slot]["sha256"] for slot, rel in paths.items()}
        used.update(session_hashes)
    elif "session_audio" in game:
        raise ContentError("game: staged session audio needs source attribution")
    files = {}
    for rel in sorted(used):
        f = _asset(stage_dir, rel, max_size=MAX_GAME_WAV)
        files[rel] = _sha_file(f, MAX_GAME_WAV)
        if rel in session_hashes and files[rel] != session_hashes[rel]:
            raise ContentError(f"game: staged session audio changed at {rel}")
        game_pack.read_wav(f, rel)
        analyze_wav(f, max_seconds=10)
    return {
        "schema_version": 1,
        "lesson_sha256": _hash(lesson_file.read_bytes()),
        "game_sha256": _hash(game_file.read_bytes()),
        "attribution_sha256": _hash(attr_file.read_bytes()),
        "audio_files": files,
    }


def stage_game(lesson_file: Path, audio_map_file: Path, stage_dir: Path,
               *, session_audio_file: Path | None = None) -> dict:
    """Stage recorded WAVs and unapproved game.json. Never creates .kpg."""
    lesson_file, audio_map_file, stage_dir = map(
        Path, (lesson_file, audio_map_file, stage_dir))
    lesson = validate_lesson(json.loads(lesson_file.read_text(encoding="utf-8")))
    script = audio_script(lesson)
    clips = _audio_map(json.loads(audio_map_file.read_text(encoding="utf-8")),
                       set(script["clips"]))
    asset_root = audio_map_file.parent.resolve(strict=True)
    output_root = stage_dir.resolve()
    if output_root == asset_root or asset_root.is_relative_to(output_root):
        raise ContentError("stage must not overwrite original audio directory")
    stage_dir.mkdir(parents=True, exist_ok=True)
    (stage_dir / "clips").mkdir(exist_ok=True)
    provenance = []
    for key, text in script["clips"].items():
        ref = clips[key]
        source = _asset(audio_map_file.parent, ref, max_size=MAX_GAME_WAV)
        if source.is_relative_to(output_root):
            raise ContentError("source audio cannot be inside stage directory")
        # Existing KPG1 reader is the single authority for audio duration.
        game_pack.read_wav(source, text)
        analyze_wav(source, max_seconds=10)
        target = stage_dir / "clips" / f"{key}.wav"
        shutil.copyfile(source, target)
        provenance.append({
            "clip_key": key, "spoken_text": text, "source_path": ref,
            "source_sha256": _sha_file(source, MAX_GAME_WAV),
        })
    audio_test_only = False
    audio_provider = None
    spoken_manifest_file = audio_map_file.parent / "audio.manifest.json"
    if spoken_manifest_file.exists():
        spoken = json.loads(spoken_manifest_file.read_text(encoding="utf-8"))
        if spoken.get("schema_version") != "GAMEAUDIO1" or \
                spoken.get("status") not in ("draft", "test_only") or \
                spoken.get("lesson_uid") != lesson["lesson_uid"] or \
                spoken.get("lesson_sha256") != _hash(lesson_file.read_bytes()):
            raise ContentError("game: generated audio manifest stale or invalid")
        entries = spoken.get("audio")
        if not isinstance(entries, list) or len(entries) != len(provenance):
            raise ContentError("game: audio manifest incomplete")
        by_key = {entry.get("clip_key"): entry for entry in entries if isinstance(entry, dict)}
        if len(by_key) != len(provenance):
            raise ContentError("game: audio manifest duplicate clips")
        for record in provenance:
            manifest_record = by_key.get(record["clip_key"])
            if manifest_record is None or \
                    manifest_record.get("path") != record["source_path"] or \
                    manifest_record.get("sha256") != record["source_sha256"] or \
                    manifest_record.get("spoken_text") != record["spoken_text"]:
                raise ContentError("game: TTS clip mismatched or tampered")
        audio_test_only = spoken["status"] == "test_only"
        audio_provider = spoken.get("provider")
    rounds = []
    for r in lesson["rounds"]:
        rounds.append({
            "kind": r["kind"], "prompt": r["prompt"],
            "prompt_audio": f"clips/{audio_key(r['prompt'])}.wav",
            "question_art": r["question_art"],
            "answer": r["answer"], "approved": False,
            "options": [{
                "art": option["art"], "label": option["label"],
                "audio": f"clips/{audio_key(option['label'])}.wav",
            } for option in r["options"]],
        })
    game = {
        "schema_version": 1, "package_type": "game",
        "game_id": lesson["game_id"], "content_id": lesson["content_id"],
        "revision": lesson["revision"], "title": lesson["title"],
        "reviewer": "pending", "approved": False, "rounds": rounds,
    }
    attribution = {
        "lesson_uid": lesson["lesson_uid"], "source": lesson["source"],
        "audio_sources": provenance, "audio_test_only": audio_test_only,
        "audio_provider": audio_provider,
        "notice": (
            "Original game prompts and builtin artwork. WAV recordings and "
            "educational content must be reviewed by an adult."),
    }
    auto_session = audio_map_file.parent / "session_audio.json"
    if session_audio_file is None and "guidance" in lesson and auto_session.is_file():
        session_audio_file = auto_session
    if session_audio_file is not None:
        _attach_session_audio(stage_dir, session_audio_file, lesson["lesson_uid"], game, attribution)
    write_json(stage_dir / "lesson.json", lesson)
    write_json(stage_dir / "game.json", game)
    write_json(stage_dir / "attribution.json", attribution)
    candidate = _manifest(stage_dir)
    candidate["checked_hash"] = _hash(canonical_json(candidate))
    write_json(stage_dir / "candidate.json", candidate)
    return candidate


def build_reviewed_game(stage_dir: Path, review_file: Path, output: Path,
                        *, smoke_only: bool = False) -> dict:
    """Use the existing KPG1 encoder only after review bound to staged bytes."""
    stage_dir, review_file, output = map(Path, (stage_dir, review_file, output))
    # LCP-10: the boot selector accepts short pack basenames from active.txt.
    # Keep precisely the same ASCII limit here so an approved pack can
    # always be found by the real firmware (and cannot escape /games).
    if output.suffix != ".kpg" or not re.fullmatch(
            r"[a-z0-9][a-z0-9_-]{2,14}", output.stem):
        raise ContentError("game: unsafe /games KPG1 basename (3..15 ASCII characters)")
    candidate = json.loads((stage_dir / "candidate.json").read_text(encoding="utf-8"))
    current = _manifest(stage_dir)
    current["checked_hash"] = _hash(canonical_json(current))
    if candidate != current:
        raise ContentError("staged game content changed since candidate generation")
    review = json.loads(review_file.read_text(encoding="utf-8"))
    if not isinstance(review, dict) or set(review) != {
            "status", "reviewer", "checked_hash", "attestations"}:
        raise ContentError("review: expected status, reviewer, checked_hash, attestations")
    if review["status"] != "reviewed" or review["checked_hash"] != current["checked_hash"]:
        raise ContentError("review: explicit reviewed status with current hash required")
    reviewer = review["reviewer"]
    if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 40:
        raise ContentError("review: adult name required")
    attests = review["attestations"]
    required = {"educational_accuracy", "answer_uniqueness", "audio",
                "age_safety", "source"}
    # Providers with unresolved voice terms require an explicit attestation.
    allowed = required | {"voice_terms_cleared"}
    if not isinstance(attests, dict) or not required <= set(attests) <= allowed or any(
            attests[item] is not True for item in attests):
        raise ContentError("review: five explicit checks required")
    attribution = json.loads((stage_dir / "attribution.json").read_text(encoding="utf-8"))
    session = attribution.get("session_audio")
    if not smoke_only and requires_game_voice_terms(attribution) and \
            attests.get("voice_terms_cleared") is not True:
        raise ContentError(
            "review: attestations.voice_terms_cleared is required for this narration provider")
    if not smoke_only and (attribution.get("audio_test_only") is True or
                           (session is not None and session["status"] == "test_only")):
        raise ContentError("game: synthetic test-only TTS requires smoke_only packaging")
    game = copy.deepcopy(json.loads((stage_dir / "game.json").read_text(encoding="utf-8")))
    game["approved"] = True
    game["reviewer"] = reviewer.strip()
    for round_ in game["rounds"]:
        round_["approved"] = True
    temporary = stage_dir / "__reviewed_game_temp.json"
    if temporary.exists():
        raise ContentError("reviewed temporary source already exists")
    try:
        write_json(temporary, game)
        result = game_pack.make_pack(temporary, output,
                                     reviewed=True, placeholder=smoke_only,
                                checked_hash=current["checked_hash"])
    finally:
        temporary.unlink(missing_ok=True)
    return {
        "checked_hash": current["checked_hash"],
        "sha256": result["sha256"],
        "rounds": len(result["rounds"]),
        "clips": len(result["clips"]),
        "package_bytes": result["bytes"],
        "sd_path": result["sd_path"],
        "placeholder": result["placeholder"],
    }
