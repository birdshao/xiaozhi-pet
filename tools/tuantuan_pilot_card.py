"""Prepare a test-only TF card tree without distributing the candidate recordings."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from content_pipeline.game_packaging import build_reviewed_game, stage_game
from content_pipeline.review_templates import GAME_CHECKS
from content_pipeline.schema import ContentError, write_json
from content_pipeline.speech import narrate_game
from tools import game_pack, story_pack, tuantuan_review_index, tuantuan_series
from tools.learning_course_sd import stage_course_card

ROOT = Path(__file__).resolve().parents[1]
CURRICULUM = ROOT / "curriculum"

FULL_CARD_LESSONS = (
    ("default", "post_office_cards"),
    ("animal_listen", "animal_sounds"),
    ("picture_count", "picture_count"),
    ("shapes_stars", "shapes_and_stars"),
    ("size_compare", "big_small_compare"),
    ("count_plus", "counting_1_to_5_plus"),
    ("animal_habits", "animal_friends_habits"),
    ("block_tower", "block_tower_math"),
    ("good_habits", "daily_good_habits"),
)


def _fixture_signal(text: str, output: Path, voice: str) -> None:
    game_pack.write_wav(output, game_pack.tone([360 + sum(map(ord, text)) % 240]))


def _pack_story(story: dict, work_root: Path, books_dir: Path) -> dict:
    book_source = tuantuan_series.build_source(
        story, work_root / story["book_id"], "tone", approve=True
    )
    book_path = books_dir / f"{story['book_id']}.kpb"
    book = story_pack.make_pack(book_source, book_path, reviewed=True)
    write_json(book_path.with_suffix(".manifest.json"), {**book, "placeholder": True})
    return {
        "name": book_path.name,
        "content_id": story["content_id"],
        "sha256": book["sha256"],
        "placeholder": True,
    }


def build_card(output: Path) -> dict:
    if output.exists():
        raise ContentError("pilot test card needs a new output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        packages = []
        for pack_name, lesson_name in FULL_CARD_LESSONS:
            lesson = CURRICULUM / "games" / (lesson_name + ".lesson.json")
            audio = root / pack_name / "audio"
            stage = root / pack_name / "staged"
            narrate_game(lesson, audio, voice="zh-CN-XiaoxiaoNeural",
                         synthesize=_fixture_signal, test_only=True)
            candidate = stage_game(lesson, audio / "audio_map.json", stage)
            fixture_review = root / pack_name / "fixture-review.json"
            write_json(fixture_review, {
                "status": "reviewed", "reviewer": "Synthetic test fixture",
                "checked_hash": candidate["checked_hash"],
                "attestations": dict.fromkeys(GAME_CHECKS, True),
            })
            package = root / (pack_name + ".kpg")
            build_reviewed_game(stage, fixture_review, package, smoke_only=True)
            packages.append(package)

        card = root / "card"
        report = stage_course_card(
            course_file=CURRICULUM / "courses/home_full_games.v1.json",
            skills_file=CURRICULUM / "skills.v1.json", packages=packages,
            active="animal_listen", output=card, test_only=True,
        )

        books_dir = card / "books"
        books_work = root / "books_work"
        book_records = []

        post_office = json.loads(
            (CURRICULUM / "stories/tuantuan/specials/rainy_post_office.story.json")
            .read_text(encoding="utf-8")
        )
        post_office["title"] = "联调测试·雨天邮局"
        book_records.append(_pack_story(post_office, books_work, books_dir))

        wagon = json.loads(
            (CURRICULUM / "stories/tuantuan/specials/turn_taking_wagon.story.json")
            .read_text(encoding="utf-8")
        )
        wagon["title"] = "联调测试·推小车"
        book_records.append(_pack_story(wagon, books_work, books_dir))

        for story in tuantuan_series.load_stories():
            book_records.append(_pack_story(story, books_work, books_dir))

        catalog_summary = tuantuan_review_index.build_curriculum_catalog(
            card / "review-catalog", curriculum_root=CURRICULUM
        )
        report["books"] = book_records
        report["catalog_review"] = {
            "html": "review-catalog/" + tuantuan_review_index.CURRICULUM_INDEX_HTML,
            "manifest": "review-catalog/" + tuantuan_review_index.CURRICULUM_INDEX_JSON,
            "lesson_count": catalog_summary["lesson_count"],
            "story_count": catalog_summary["story_count"],
        }
        write_json(card / "card-report.json", report)
        (card / "仅供台架测试.txt").write_text(
            "所有书和题包都使用测试音调，仅检查读取和交互。请用专用测试 TF 卡。\n"
            "启动默认读 animal_listen，移除 games/active.txt 后读 default。\n"
            "卡内含全量 9 门启蒙课程与 11 本团团绘本测试包，目录总览见 review-catalog/。\n"
            "通过实体墨水屏、拨轮、扬声器和 TF 卡验收后，再用经人工审核的真实内容。\n",
            encoding="utf-8",
        )
        card.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build_card(args.output_dir), ensure_ascii=False))


if __name__ == "__main__":
    main()
