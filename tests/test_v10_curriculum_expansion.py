"""V10 curriculum & picture-book expansion contract tests.

Verifies:
1. Six new 3-5yo KPG1 lessons (shapes_and_stars, big_small_compare,
   counting_1_to_5_plus, animal_friends_habits, block_tower_math,
   daily_good_habits): draft status, >=10 progressive rounds, session guidance
   clips (right/try_again/reveal/bye/completed), strict semantic validation,
   review-gate enforcement, and binary KPG1 round-trip.
2. Six new original Tuantuan Chinese stories (tuantuan_garden, tuantuan_rain,
   tuantuan_market, tuantuan_doctor, tuantuan_share, tuantuan_moon): 6-8 pages,
   4-grey + 1-bit ePaper contrast, branching & comprehension & B4 calm bedtime
   contracts, default approved=False, and KPB2 compilation via pack-draft.
3. Full catalog review index (tuantuan_review_index --curriculum-catalog),
   9-course release gate (tuantuan_course_release --include-v10), full 9-game +
   11-book pilot TF card (tuantuan_pilot_card), and zero network calls.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from content_pipeline.catalog import build_index, load_course, load_skills  # noqa: E402
from content_pipeline.game_lessons import (  # noqa: E402
    V10_COURSES, audio_map, audio_script, validate_lesson,
)
from content_pipeline.game_packaging import build_reviewed_game, stage_game  # noqa: E402
from content_pipeline.game_review import make_game_review_packet  # noqa: E402
from content_pipeline.review_templates import GAME_CHECKS, make_review_template  # noqa: E402
from content_pipeline.schema import ContentError, write_json  # noqa: E402
from content_pipeline.speech import narrate_game  # noqa: E402
from tools import (  # noqa: E402
    game_pack, kpb2, story_pack, tuantuan_course_release,
    tuantuan_pilot_card, tuantuan_review_index, tuantuan_series,
)

CURRICULUM = ROOT / "curriculum"
GAMES_DIR = CURRICULUM / "games"
STORIES_DIR = CURRICULUM / "stories" / "tuantuan"

V10_LESSON_FILES = {
    "shapes_stars": ("shapes_and_stars.lesson.json", 20031),
    "size_compare": ("big_small_compare.lesson.json", 20032),
    "count_plus": ("counting_1_to_5_plus.lesson.json", 20033),
    "animal_habits": ("animal_friends_habits.lesson.json", 20034),
    "block_tower": ("block_tower_math.lesson.json", 20035),
    "good_habits": ("daily_good_habits.lesson.json", 20036),
}

V10_STORY_FILES = {
    "tuantuan_garden": 1021,
    "tuantuan_rain": 1022,
    "tuantuan_market": 1023,
    "tuantuan_doctor": 1024,
    "tuantuan_share": 1025,
    "tuantuan_moon": 1026,
}


def _offline_tone(text: str, output: Path, voice: str) -> None:
    game_pack.write_wav(output, game_pack.tone([380 + sum(map(ord, text)) % 220], note_s=0.10))


def _forbid_network(*args, **kwargs):
    raise AssertionError("network access is forbidden in curriculum expansion pipeline")


class V10LessonsTests(unittest.TestCase):
    def test_six_v10_lessons_validate_and_stay_unapproved_drafts(self):
        skills = load_skills(CURRICULUM / "skills.v1.json")
        self.assertEqual(set(V10_COURSES), set(V10_LESSON_FILES))
        for slug, (filename, expected_id) in V10_LESSON_FILES.items():
            path = GAMES_DIR / filename
            self.assertTrue(path.is_file(), filename)
            raw = json.loads(path.read_text(encoding="utf-8"))
            lesson = validate_lesson(raw)
            self.assertEqual(lesson["content_id"], expected_id)
            self.assertEqual(lesson["game_id"], slug)
            self.assertEqual(lesson["review"], {"status": "draft"})
            self.assertIs(lesson["source"]["copied_assets"], False)
            self.assertIsNone(lesson["source"]["reference_url"])
            self.assertGreaterEqual(len(lesson["rounds"]), 10, filename)
            self.assertEqual(
                set(lesson["guidance"]),
                {"opening", "right", "try_again", "reveal", "completed", "bye"},
            )
            for rnd in lesson["rounds"]:
                self.assertIn(rnd["skill"], skills)
                self.assertIn(rnd["kind"], game_pack.KINDS)
                self.assertIn(rnd["answer"], [o["art"] for o in rnd["options"]])

    def test_all_six_lessons_compile_to_kpg1_with_session_guidance_clips(self):
        with patch.object(urllib.request, "urlopen", side_effect=_forbid_network), \
                tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packages = []
            for slug, (filename, expected_id) in V10_LESSON_FILES.items():
                lesson_path = GAMES_DIR / filename
                audio_dir = root / slug / "audio"
                stage_dir = root / slug / "stage"
                manifest = narrate_game(
                    lesson_path, audio_dir, voice="zh-CN-XiaoxiaoNeural",
                    synthesize=_offline_tone, test_only=True,
                )
                self.assertEqual(manifest["status"], "test_only")
                self.assertTrue((audio_dir / "session_audio.json").is_file())

                candidate = stage_game(lesson_path, audio_dir / "audio_map.json", stage_dir)
                staged_game = json.loads((stage_dir / "game.json").read_text(encoding="utf-8"))
                self.assertIs(staged_game["approved"], False)
                self.assertTrue(all(r["approved"] is False for r in staged_game["rounds"]))

                # Unreviewed template must fail closed.
                make_review_template(stage_dir, kind="game")
                with self.assertRaisesRegex(ContentError, "explicit reviewed status"):
                    build_reviewed_game(
                        stage_dir, stage_dir / "review.template.json",
                        root / f"{slug}.kpg", smoke_only=True,
                    )

                review_packet = make_game_review_packet(stage_dir)
                self.assertEqual(review_packet["content_id"], expected_id)
                html = (stage_dir / "review/index.html").read_text(encoding="utf-8")
                self.assertIn("开场教学引导语", html)
                self.assertIn("全局游戏反馈语音", html)

                review_file = root / slug / "adult-review.json"
                write_json(review_file, {
                    "status": "reviewed",
                    "reviewer": "CI synthetic fixture",
                    "checked_hash": candidate["checked_hash"],
                    "attestations": dict.fromkeys(GAME_CHECKS, True),
                })
                with self.assertRaisesRegex(ContentError, "voice_terms_cleared"):
                    build_reviewed_game(stage_dir, review_file, root / f"{slug}.kpg")

                write_json(review_file, {
                    "status": "reviewed",
                    "reviewer": "CI synthetic fixture",
                    "checked_hash": candidate["checked_hash"],
                    "attestations": {**dict.fromkeys(GAME_CHECKS, True), "voice_terms_cleared": True},
                })
                # Synthetic test-only audio must never build as production child content.
                with self.assertRaisesRegex(ContentError, "synthetic test-only"):
                    build_reviewed_game(stage_dir, review_file, root / f"{slug}.kpg")

                out_kpg = root / f"{slug}.kpg"
                built = build_reviewed_game(stage_dir, review_file, out_kpg, smoke_only=True)
                self.assertTrue(built["placeholder"])
                decoded = game_pack.parse(out_kpg.read_bytes())
                self.assertEqual(decoded["content_id"], expected_id)
                self.assertGreaterEqual(len(decoded["rounds"]), 10)
                # Verify all 5 KPG1 session feedback clips (right/try_again/reveal/bye/completed).
                for slot_id in game_pack.SESSION_CLIPS.values():
                    self.assertIn(slot_id, decoded["clips"])
                packages.append(out_kpg)

            index = build_index(
                CURRICULUM / "courses/v10_enlightenment.v1.json",
                CURRICULUM / "skills.v1.json",
                packages,
                root / "v10-index.json",
                allow_test_artifacts=True,
            )
            self.assertEqual(len(index["units"]), 6)
            self.assertEqual({p["content_id"] for p in index["packages"]},
                             set(cid for _, cid in V10_LESSON_FILES.values()))

    def test_v10_semantic_validator_rejects_bad_pedagogy_and_auto_approval(self):
        tower = json.loads((GAMES_DIR / "block_tower_math.lesson.json").read_text(encoding="utf-8"))
        bad_tower = copy.deepcopy(tower)
        bad_tower["rounds"][0]["answer"] = "blocks3"
        with self.assertRaisesRegex(ContentError, "block tower math answer mismatch"):
            validate_lesson(bad_tower)

        ambiguous_tower = copy.deepcopy(tower)
        ambiguous_tower["rounds"][0]["prompt"] = "多一块还是少一块？"
        with self.assertRaisesRegex(ContentError, "unambiguously"):
            validate_lesson(ambiguous_tower)

        habits = json.loads((GAMES_DIR / "daily_good_habits.lesson.json").read_text(encoding="utf-8"))
        dup_habits = copy.deepcopy(habits)
        dup_habits["rounds"][0]["options"][1]["label"] = dup_habits["rounds"][0]["options"][0]["label"]
        with self.assertRaisesRegex(ContentError, "distinct"):
            validate_lesson(dup_habits)

        no_guidance = copy.deepcopy(habits)
        no_guidance.pop("guidance")
        with self.assertRaisesRegex(ContentError, "guidance"):
            validate_lesson(no_guidance)

        too_short = copy.deepcopy(habits)
        too_short["rounds"] = too_short["rounds"][:5]
        with self.assertRaisesRegex(ContentError, "at least 8"):
            validate_lesson(too_short)

        auto_approved = copy.deepcopy(habits)
        auto_approved["review"] = {"status": "reviewed"}
        with self.assertRaisesRegex(ContentError, "auto-approval forbidden"):
            validate_lesson(auto_approved)


class V10StoriesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name)
        with patch.object(urllib.request, "urlopen", side_effect=_forbid_network):
            cls.results = tuantuan_series.pack_drafts(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def _walk_paths(self, parsed: dict) -> list[list[int]]:
        links = {}
        for page in parsed["pages"]:
            branch = [q for q in page["questions"] if q["branch"]]
            links[page["number"]] = (
                page["next"],
                [o["goto"] for o in branch[0]["options"]] if branch else None,
            )

        def walk(p: int) -> list[list[int]]:
            nxt, gotos = links[p]
            if gotos:
                return [[p] + rest for g in gotos for rest in walk(g)]
            if nxt == kpb2.NEXT_END or (nxt == 0 and p == len(links)):
                return [[p]]
            return [[p] + rest for rest in walk(nxt or p + 1)]

        return walk(1)

    def test_six_new_stories_compile_have_contrast_and_respect_review_gates(self):
        for book_id, expected_id in V10_STORY_FILES.items():
            story_path = STORIES_DIR / f"{book_id}.story.json"
            self.assertTrue(story_path.is_file(), book_id)
            story = json.loads(story_path.read_text(encoding="utf-8"))
            self.assertEqual(story["status"], "draft")
            self.assertTrue(6 <= len(story["pages"]) <= 8, book_id)

            kpb_path = self.out / f"{book_id}.kpb"
            self.assertTrue(kpb_path.is_file(), book_id)
            parsed = kpb2.parse(kpb_path.read_bytes())
            self.assertEqual(parsed["content_id"], expected_id)
            self.assertEqual(len(parsed["pages"]), len(story["pages"]))

            # Verify 4-greyscale & 1-bit ePaper contrast (non-blank foreground + background).
            for page in parsed["pages"]:
                levels = set(kpb2.unpack_grey(page["grey"]))
                self.assertGreaterEqual(len(levels), 3, f"{book_id} p{page['number']} grey contrast")
                bits = set(kpb2.unpack_bits(page["mono"]))
                self.assertEqual(bits, {0, 1}, f"{book_id} p{page['number']} 1-bit contrast")

        # Default build_source never sets approved=True and refuses unreviewed packing.
        with tempfile.TemporaryDirectory() as draft_tmp:
            sample = json.loads((STORIES_DIR / "tuantuan_garden.story.json").read_text(encoding="utf-8"))
            src = tuantuan_series.build_source(sample, Path(draft_tmp) / "garden", "tone")
            book_doc = json.loads(src.read_text(encoding="utf-8"))
            self.assertIs(book_doc["approved"], False)
            self.assertTrue(all(p["approved"] is False for p in book_doc["pages"]))
            with self.assertRaisesRegex(ValueError, "approved"):
                story_pack.make_pack(src, Path(draft_tmp) / "garden.kpb", reviewed=True)

    def test_branching_comprehension_and_b4_bedtime_moon_contracts(self):
        garden = kpb2.parse((self.out / "tuantuan_garden.kpb").read_bytes())
        self.assertTrue(garden["branching"])
        self.assertEqual(self._walk_paths(garden),
                         [[1, 2, 3, 4, 7, 8], [1, 2, 5, 6, 7, 8]])

        market = kpb2.parse((self.out / "tuantuan_market.kpb").read_bytes())
        self.assertTrue(market["branching"])
        self.assertEqual(self._walk_paths(market),
                         [[1, 2, 3, 4, 7, 8], [1, 2, 5, 6, 7, 8]])
        # Pages 3 and 5 in market carry counting comprehension questions.
        self.assertEqual(market["pages"][2]["questions"][0]["correct"], 2)  # three apples
        self.assertEqual(market["pages"][4]["questions"][0]["correct"], 1)  # two carrots

        rain = kpb2.parse((self.out / "tuantuan_rain.kpb").read_bytes())
        self.assertFalse(rain["branching"])
        self.assertEqual(rain["question_count"], 2)
        self.assertEqual(rain["pages"][2]["questions"][0]["correct"], 1)
        self.assertEqual(rain["pages"][5]["questions"][0]["correct"], 2)

        doctor = kpb2.parse((self.out / "tuantuan_doctor.kpb").read_bytes())
        self.assertEqual(doctor["question_count"], 1)
        self.assertEqual(doctor["pages"][3]["questions"][0]["correct"], 1)

        share = kpb2.parse((self.out / "tuantuan_share.kpb").read_bytes())
        self.assertEqual(share["question_count"], 1)
        self.assertEqual(share["pages"][2]["questions"][0]["correct"], 1)

        # B4 bedtime shelf picker contract for tuantuan_moon:
        # standalone (series_id == 0), 6 pages (<= 8), 0 questions, non-branching, KPB2 v2.
        moon = kpb2.parse((self.out / "tuantuan_moon.kpb").read_bytes())
        self.assertEqual(moon["version"], 2)
        self.assertFalse(moon["branching"])
        self.assertEqual(moon["question_count"], 0)
        self.assertEqual(len(moon["pages"]), 6)
        self.assertEqual(moon["series"]["id"], 0)


class FullCatalogAndPilotCardTests(unittest.TestCase):
    def test_curriculum_catalog_pilot_card_and_full_course_index(self):
        with patch.object(urllib.request, "urlopen", side_effect=_forbid_network), \
                tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Standalone curriculum review catalog index.
            cat_dir = root / "catalog"
            cat_report = tuantuan_review_index.build_curriculum_catalog(cat_dir)
            self.assertIs(cat_report["approved"], False)
            self.assertEqual(cat_report["lesson_count"], 9)
            self.assertEqual(cat_report["story_count"], 11)
            self.assertGreaterEqual(cat_report["course_count"], 5)
            cat_json = json.loads(
                (cat_dir / tuantuan_review_index.CURRICULUM_INDEX_JSON).read_text(encoding="utf-8")
            )
            self.assertEqual(cat_json["schema"], "TUANTUAN_CURRICULUM_CATALOG1")
            self.assertTrue(all(item["approved"] is False for item in cat_json["lessons"]))
            self.assertTrue(all(item["approved"] is False for item in cat_json["stories"]))
            b4_books = [s["book_id"] for s in cat_json["stories"] if s["bedtime_b4_ready"]]
            self.assertIn("tuantuan_moon", b4_books)
            self.assertIn("tuantuan_star", b4_books)
            html = (cat_dir / tuantuan_review_index.CURRICULUM_INDEX_HTML).read_text(encoding="utf-8")
            self.assertIn("晚安小月亮", html)
            self.assertIn("团团好习惯课堂", html)

            # 2. Full pilot TF card (9 KPG1 games + 11 KPB2 books + review catalog).
            card_dir = root / "pilot_card"
            card_report = tuantuan_pilot_card.build_card(card_dir)
            self.assertEqual(card_report["status"], "test_only")
            self.assertEqual(card_report["active"], "animal_listen")
            self.assertEqual(len(card_report["packages"]), 9)
            self.assertEqual(len(card_report["books"]), 11)
            self.assertTrue((card_dir / card_report["catalog_review"]["html"]).is_file())

            all_packages = [
                *sorted((card_dir / "games").glob("*.kpg")),
                *sorted((card_dir / "books").glob("*.kpb")),
            ]
            self.assertEqual(len(all_packages), 20)

            # Production build_index must reject test-only placeholders.
            with self.assertRaisesRegex(ContentError, "placeholder"):
                build_index(
                    CURRICULUM / "courses/tuantuan_full_catalog.v1.json",
                    CURRICULUM / "skills.v1.json",
                    all_packages,
                    root / "prod-index.json",
                )
            full_index = build_index(
                CURRICULUM / "courses/tuantuan_full_catalog.v1.json",
                CURRICULUM / "skills.v1.json",
                all_packages,
                root / "test-index.json",
                allow_test_artifacts=True,
            )
            self.assertEqual(len(full_index["packages"]), 20)

    def test_nine_course_release_gate_with_include_v10(self):
        all_files = {
            "post_office": "post_office_cards.lesson.json",
            "animal_listen": "animal_sounds.lesson.json",
            "picture_count": "picture_count.lesson.json",
            **{slug: fname for slug, (fname, _) in V10_LESSON_FILES.items()},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage_root = root / "stage"
            reviews_root = root / "reviews"
            reviews_root.mkdir()
            for slug, filename in all_files.items():
                lesson_path = GAMES_DIR / filename
                lesson = json.loads(lesson_path.read_text(encoding="utf-8"))
                audio_dir = root / "audio" / slug
                mapping = audio_map(lesson)
                write_json(audio_dir / "audio_map.json", mapping)
                for rel in mapping["clips"].values():
                    game_pack.write_wav(audio_dir / rel, game_pack.tone([460], note_s=0.10))
                stage_game(lesson_path, audio_dir / "audio_map.json", stage_root / slug)
                make_review_template(stage_root / slug, kind="game")
                template = json.loads(
                    (stage_root / slug / "review.template.json").read_text(encoding="utf-8")
                )
                template.update(status="reviewed", reviewer="CI adult fixture")
                template["attestations"] = dict.fromkeys(template["attestations"], True)
                write_json(reviews_root / f"{slug}.json", template)

            release_dir = root / "release-all"
            report = tuantuan_course_release.build_release(
                stage_root, reviews_root, release_dir, include_v10=True
            )
            self.assertEqual(len(report["courses"]), 9)
            self.assertEqual(
                {c["content_id"] for c in report["courses"]},
                {20021, 20022, 20023, 20031, 20032, 20033, 20034, 20035, 20036},
            )


if __name__ == "__main__":
    unittest.main()
