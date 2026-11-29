"""Check the voice pilot route draft against firmware and curriculum sources.

Run from the repo root with python -m tools.tuantuan_voice_slots.
Use --markdown to show the line-by-line mapping with the audition numbering.
"""
from __future__ import annotations

import argparse
from collections import Counter
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import sys

from content_pipeline.game_lessons import validate_lesson
from content_pipeline.schema import canonical_json, safe_relpath
from tools.care_phrases import table as care_table
from tools.game_pack import SESSION_CLIPS
from tools.tuantuan_voice_review import read_script


ROOT = Path(__file__).resolve().parent.parent
VOICE_DIR = "curriculum/voice"
DEFAULT_MANIFEST = ROOT / VOICE_DIR / "tuantuan_content_pilot.slots.json"
DRAFT = f"{VOICE_DIR}/tuantuan_content_pilot.draft.json"
KID_APP = "firmware/components/kid_app"
STATUSES = {
    "existing_slot": "沿用语音槽",
    "needs_trigger": "需新增触发",
    "rewrite_or_trigger": "需改词或补动作",
    "manual_activity": "亲子活动提示",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@cache
def repo_text(relative: str) -> str:
    path = (ROOT / safe_relpath(relative, "repo path")).resolve()
    require(path.is_relative_to(ROOT), f"outside repository: {relative}")
    return path.read_text(encoding="utf-8")


@cache
def personality_slots() -> dict:
    source = repo_text(f"{KID_APP}/src/personality.cc")
    rows = re.findall(r"\{(\d+),\s*T::(\w+),\s*C::(\w+),\s*S::(\w+),", source)
    result = {int(number): (temperament, context, slot) for number, temperament, context, slot in rows}
    require(bool(rows) and len(result) == len(rows), "personality table IDs are missing or duplicated")
    return result


@cache
def care_slots() -> dict:
    return {row.id: (row.temperament, row.line, row.arg) for row in care_table()}


def check_kps(route: dict) -> list[str]:
    table, context = route["table"], route["context"]
    require(table in ("care", "personality"), f"unknown KPS1 table: {table}")
    slots = route["slots"]
    require(isinstance(slots, list) and bool(slots), "KPS1 slots must be nonempty")
    ids = []
    for slot in slots:
        number = slot["id"]
        require(type(number) is int, f"invalid KPS1 ID: {number}")
        if table == "care":
            arg = slot["arg"]
            require(type(arg) is int, f"invalid care selector arg: {arg}")
            actual = care_slots().get(number)
            expected = (slot["temperament"], context, arg)
        else:
            actual = personality_slots().get(number)
            expected = (slot["temperament"], context, "None")
        require(actual == expected, f"KPS1 {number} selector is {actual}, expected {expected}")
        ids.append(f"KPS1/{number}")
    return ids


def check_kpb(route: dict) -> list[str]:
    require((route["clip"], route["phase"], route["use"]) ==
            ("prompt", "question", "prefix_original_prompt"),
            "KPB2 route must keep the original question")
    reader = repo_text(f"{KID_APP}/src/book_reader.cc")
    require("phase_ == Phase::Question && !prompted_" in reader and
            "if (!bedtime_ && next_question_ < info->question_count)" in reader,
            "KPB2 question playback changed")
    ids = []
    for target in route["targets"]:
        book_id, content_id, page = target["book_id"], target["content_id"], target["page"]
        story = json.loads(repo_text(f"curriculum/stories/tuantuan/specials/{book_id}.story.json"))
        require(type(content_id) is int and (story["book_id"], story["content_id"]) ==
                (book_id, content_id), f"KPB2 {book_id} content identity changed")
        pages = story["pages"]
        require(type(page) is int and 1 <= page <= len(pages), f"KPB2 {book_id} page missing")
        question = pages[page - 1].get("question", {})
        destinations = [option.get("goto") for option in question.get("options", [])]
        require(bool(question.get("prompt")) and len(destinations) == 2 and
                all(type(next_page) is int and page < next_page <= len(pages)
                    for next_page in destinations) and destinations[0] != destinations[1],
                f"KPB2 {book_id} page {page} must have a prompt and two distinct later pages")
        ids.append(f"KPB2/{content_id}/{page}/prompt")
    return ids


def check_kpg(route: dict) -> list[str]:
    clip, number, scope = route["clip"], route["id"], route["scope"]
    route_info = {"try_again": ("kGameClipTryAgain", "visual_rounds_only"),
                  "bye": ("kGameClipBye", "all_spoken_game_ends"),
                  "completed": ("kGameClipCompleted", "named_course_result")}
    require(clip in route_info, f"unsupported KPG1 candidate: {clip}")
    symbol, expected_scope = route_info[clip]
    require(type(number) is int and SESSION_CLIPS[clip] == number and scope == expected_scope,
            f"KPG1 {clip} ID or scope changed")
    header = repo_text(f"{KID_APP}/include/kid_app/mini_game.h")
    require(bool(re.search(rf"\b{symbol}\s*=\s*{number}\s*;", header)),
            f"firmware KPG1 {clip} ID changed")
    session = repo_text(f"{KID_APP}/src/mini_game.cc")
    if clip == "try_again":
        require("else if (++tries_ >= kMaxTries)" in session and "out.clip = kGameClipTryAgain" in session,
                "game retry condition changed")
    elif clip == "bye":
        require("out->clip = kGameClipBye" in session and all(
            f"Finish(GameEnd::{end}," in session for end in ("Completed", "Home", "Idle")),
            "spoken game exit conditions changed")
    else:
        board = repo_text("scripts/p1_integrate.py")
        complete = board.split("void ApplyGameOutput(", 1)[1].split("void ApplyQuizResult(", 1)[0]
        require(all(anchor in complete for anchor in (
            "out.finished && game_.Result().end == kid_app::GameEnd::Completed",
            "kid_app::PilotCourseBit(quiz_course_)", "game_mode_ = GameMode::QuizResult",
            "quiz_result_voice_pending_ = true")),
            "spoken pilot course completion condition changed")
        update = board.split("void UpdateQuizResult()", 1)[1].split("void HandleGameInput(", 1)[0]
        require("quiz_result_shown_.load() == quiz_result_frame_" in update and
                "PostGameClip(kid_app::kGameClipCompleted, quiz_course_)" in update,
                "spoken pilot course result no longer waits for the display")
    ids = []
    for target in route["targets"]:
        game_id, content_id = target["game_id"], target["content_id"]
        lesson = validate_lesson(json.loads(repo_text(f"curriculum/games/{target['lesson']}.lesson.json")))
        require(type(content_id) is int and (lesson["game_id"], lesson["content_id"]) ==
                (game_id, content_id), f"KPG1 {game_id} content identity changed")
        if scope == "visual_rounds_only":
            require(all(round_["question_art"] != "listen" for round_ in lesson["rounds"]),
                    f"KPG1 {game_id} has a listening question")
        ids.append(f"KPG1/{content_id}/{number}")
    return ids


def validate(manifest_path: Path) -> tuple[list[dict], list[tuple[str, str]], dict[int, list[str]]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    require((manifest["schema"], manifest["status"], manifest["source"]) ==
            ("tuantuan-voice-slots/1", "draft", DRAFT), "unexpected route schema, status or source")
    script = read_script(repo_text(DRAFT).encode("utf-8"))
    digest = hashlib.sha256(canonical_json(script)).hexdigest()
    require(manifest["source_json_sha256"] == digest, "audition script changed; review the mapping again")
    script_lines = [(section["scene"], text)
                    for section in script["scenes"] for text in section["lines"]]
    rows = manifest["lines"]
    require(len(rows) == len(script_lines) == 24, "expect one route decision for each of the 24 lines")
    validate_route = {"KPS1": check_kps, "KPB2": check_kpb, "KPG1": check_kpg}
    used_slots = set()
    routes = {}
    for number, (row, (scene, _text)) in enumerate(zip(rows, script_lines), 1):
        status = row["status"]
        require(type(row["number"]) is int and (row["number"], row["scene"]) == (number, scene),
                f"line {number:02}: number or scene does not match the audition")
        require(status in STATUSES and bool(row["condition"].strip()) and bool(row["evidence"]),
                f"line {number:02}: status, trigger condition and evidence required")
        for relative, anchor in row["evidence"]:
            require(bool(anchor.strip()) and anchor in repo_text(relative),
                    f"line {number:02}: missing anchor {anchor!r} in {relative}")
        require(("route" in row) == (status == "existing_slot"),
                f"line {number:02}: only an existing slot can have a route")
        if status == "existing_slot":
            route = row["route"]
            slots = validate_route[route["format"]](route)
            require(bool(slots) and len(slots) == len(set(slots)) and used_slots.isdisjoint(slots),
                    f"line {number:02}: missing or conflicting target slot")
            used_slots.update(slots)
            routes[number] = slots
    return rows, script_lines, routes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--markdown", action="store_true", help="show the numbered audition lines")
    args = parser.parse_args()
    try:
        rows, script_lines, routes = validate(args.manifest)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        parser.exit(1, f"voice slot check failed: {exc}\n")
    counts = Counter(row["status"] for row in rows)
    print(f"Validated {len(rows)} lines. " + ", ".join(f"{key}={counts[key]}" for key in STATUSES))
    if args.markdown:
        sys.stdout.reconfigure(encoding="utf-8")
        for row, (scene, text) in zip(rows, script_lines):
            number = row["number"]
            slots = ", ".join(routes.get(number, []))
            destination = f" [{slots}]" if slots else ""
            print(f'- **{number:02} {scene}**｜{text}（{STATUSES[row["status"]]}） '
                  f'{row["condition"]}{destination}')


if __name__ == "__main__":
    main()
