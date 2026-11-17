"""Prepare the three Tuantuan courses for adult review with feedback WAVs."""

from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from content_pipeline.bookdash_preview import write_review_zip
from content_pipeline.game_packaging import MAX_GAME_WAV, _attach_session_audio, _manifest
from content_pipeline.game_review import make_game_review_packet
from content_pipeline.packaging import _asset, _hash
from content_pipeline.review_templates import make_review_template
from content_pipeline.schema import ContentError, canonical_json, write_json
from tools.tuantuan_voice_slots import DEFAULT_MANIFEST, ROOT, validate


COURSES = {
    "post_office": ("post_office_cards", 20021, {"try_again": 13, "bye": 23}),
    "animal_listen": ("animal_sounds", 20022, {"bye": 23}),
    "picture_count": ("picture_count", 20023, {"bye": 23}),
}
COMPLETION_LINE = 14


def _read(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ContentError(f"expected a JSON object at {path.name}")
    return value


def _voice_bundle(directory: Path, *, with_completion: bool) -> tuple[dict, dict[int, dict]]:
    rows, script_lines, _ = validate(DEFAULT_MANIFEST)
    manifest = _read(directory / "audio.manifest.json")
    fingerprint = manifest.get("checked_hash")
    payload = {key: val for key, val in manifest.items() if key != "checked_hash"}
    if not (manifest.get("schema") == "TUANTUAN_VOICE_REVIEW1"
            and manifest.get("status") == "review_pending"
            and manifest.get("locale") == "zh-Hans"
            and manifest.get("provider") == "windows-sapi"
            and fingerprint == _hash(canonical_json(payload))):
        raise ContentError("Tuantuan voice source manifest is invalid or changed")
    draft = "tuantuan_content_pilot.draft.json"
    source = (ROOT / "curriculum/voice" / draft).read_bytes()
    if (manifest.get("source") != draft or manifest.get("source_sha256") != _hash(source)
            or (directory / draft).read_bytes() != source):
        raise ContentError("Tuantuan voice source does not match the routed script")
    clips = manifest.get("clips")
    if not isinstance(clips, list) or len(clips) != len(script_lines):
        raise ContentError("Tuantuan voice manifest expects 24 audition lines")
    for line, ((scene, text), record) in enumerate(zip(script_lines, clips), 1):
        if (not isinstance(record, dict) or type(record.get("number")) is not int
                or (record["number"], record.get("scene"), record.get("text"),
                    record.get("path")) != (line, scene, text, f"audio/line-{line:02}.wav")):
            raise ContentError(f"Tuantuan audition metadata differs at line {line:02}")
    game_routes = {}
    for row in rows:
        route = row.get("route", {})
        if route.get("format") == "KPG1":
            for target in route["targets"]:
                ident = target["lesson"], target["content_id"]
                game_routes.setdefault(ident, {})[route["clip"]] = row["number"]
    expected_routes = {(lesson, ident): {**slots, "completed": COMPLETION_LINE}
                       for lesson, ident, slots in COURSES.values()}
    if game_routes != expected_routes:
        raise ContentError("Tuantuan course feedback routes changed")
    selected = (13, COMPLETION_LINE, 23) if with_completion else (13, 23)
    return manifest, {record["number"]: record for record in clips if record["number"] in selected}


def _candidate(directory: Path) -> dict:
    record = _manifest(directory)
    record["checked_hash"] = _hash(canonical_json(record))
    return record


def _prepare_course(base: Path, target: Path, session_file: Path,
                    slug: str, provider: str, clips: dict[int, dict]) -> dict:
    lesson_name, content_id, assignments = COURSES[slug]
    if COMPLETION_LINE in clips:
        assignments = {**assignments, "completed": COMPLETION_LINE}
    lesson = _read(base / "lesson.json")
    if lesson != _read(ROOT / "curriculum/games" / f"{lesson_name}.lesson.json"):
        raise ContentError(f"{slug}: base lesson differs from the current source")
    game = _read(base / "game.json")
    attribution = _read(base / "attribution.json")
    if ("session_audio" in game or "session_audio" in attribution
            or attribution.get("audio_test_only") is True):
        raise ContentError(f"{slug}: expected a baseline draft with no feedback audio")
    original = _candidate(base)
    if original != _read(base / "candidate.json"):
        raise ContentError(f"{slug}: base candidate changed")
    for name in ("lesson.json", *original["audio_files"]):
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / name, destination)
    write_json(session_file, {
        "schema_version": "GAMESESSION1", "lesson_uid": lesson["lesson_uid"],
        "status": "draft", "provider": provider,
        "clips": {slot: {"path": clips[line]["path"], "sha256": clips[line].get("sha256"),
                         "spoken_text": clips[line]["text"]}
                  for slot, line in assignments.items()},
    })
    _attach_session_audio(target, session_file, lesson["lesson_uid"], game, attribution)
    write_json(target / "game.json", game)
    write_json(target / "attribution.json", attribution)
    current = _candidate(target)
    if (current["checked_hash"] == original["checked_hash"]
            or current["lesson_sha256"] != original["lesson_sha256"]
            or any(current["audio_files"].get(name) != sha
                   for name, sha in original["audio_files"].items())):
        raise ContentError(f"{slug}: baseline lesson or round audio changed")
    write_json(target / "candidate.json", current)
    review = make_game_review_packet(target)
    make_review_template(target, kind="game")
    return {
        "course": slug, "title": lesson["title"], "content_id": content_id,
        "rounds": len(review["rounds"]), "feedback_lines": assignments,
        "base_checked_hash": original["checked_hash"], "checked_hash": current["checked_hash"],
    }


def _landing_page(target: Path, courses: list[dict], *, with_completion: bool) -> None:
    entries = []
    for course in courses:
        slug, title = course["course"], escape(course["title"])
        count = len(course["feedback_lines"])
        entries.append(
            f'<section><h2>{title}</h2><p>{course["rounds"]} 道题，{count} 句反馈语音</p>'
            f'<p><a href="{slug}/review/index.html">逐题试听</a> · '
            f'<a href="{slug}/review/index.html#session-audio">试听反馈语音</a> · '
            f'<a href="{slug}/review.template.json">打开审核模板</a></p></section>')
    (target / "开始审阅.html").write_text(
        '<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>团团三门课 · 反馈语音审阅</title>'
        '<style>body{font:17px/1.6 system-ui,sans-serif;max-width:700px;margin:2rem auto;'
        'padding:0 1rem;color:#203431}a{color:#21584f}section{border-top:1px solid #b3cbc5;'
        'margin-top:18px}</style><h1>团团三门课 · 反馈语音审阅</h1>'
        '<p>请逐题试听，并核对反馈语音是否适合对应场景。'
        '《邮局卡片》加入重试提示，三门课都加入通用退场提示。</p>'
        + ('<p>三门课也加入完成一局的提示，在再玩与回家图卡打开时使用。'
           '安装后需要支持课程结果页和完成语音槽的固件。</p>' if with_completion else '')
        + '<p>本批候选待成人审核。题目及原语音沿用现有草稿，'
        '新增反馈语音已纳入各自的候选指纹。</p>'
        + "".join(entries) + '<p><a href="review-report.json">候选清单</a></p></html>',
        encoding="utf-8",
    )


def build_preview(bases: dict[str, Path], voice: Path, output: Path,
                  *, with_completion: bool = False) -> dict:
    if output.exists():
        raise ContentError("course feedback review needs a new output directory")
    manifest, clips = _voice_bundle(voice, with_completion=with_completion)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        temporary = Path(temporary)
        working = temporary / "review"
        audio_sources = temporary / "sources"
        for clip in clips.values():
            source = _asset(voice, clip["path"], max_size=MAX_GAME_WAV)
            target = audio_sources / clip["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        courses = [_prepare_course(bases[slug], working / slug, audio_sources / f"{slug}.json",
                                   slug, manifest["provider"], clips)
                   for slug in COURSES]
        report = {
            "status": "review_pending", "voice_manifest_checked_hash": manifest["checked_hash"],
            "unique_feedback_lines": len(clips), "courses": courses,
        }
        write_json(working / "review-report.json", report)
        _landing_page(working, courses, with_completion=with_completion)
        working.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--post-office", type=Path, required=True, help="base postal stage")
    parser.add_argument("--animal-listen", type=Path, required=True, help="base animal stage")
    parser.add_argument("--picture-count", type=Path, required=True, help="base counting stage")
    parser.add_argument("--voice", type=Path, required=True, help="Tuantuan voice audition directory")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--with-completion", action="store_true",
                        help="include slot 6 for firmware with Replay/Home course results")
    args = parser.parse_args()
    if args.zip and (args.zip.exists() or args.zip.resolve().is_relative_to(args.output_dir.resolve())):
        parser.error("use a new ZIP destination outside the output directory")
    try:
        result = build_preview({slug: getattr(args, slug) for slug in COURSES},
                               args.voice, args.output_dir, with_completion=args.with_completion)
        if args.zip:
            write_review_zip(args.output_dir, args.zip)
    except (ContentError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
