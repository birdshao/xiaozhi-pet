import copy
import json
from pathlib import Path
import tempfile
import unittest

from content_pipeline.game_lessons import audio_map, audio_script, validate_lesson
from content_pipeline.game_packaging import build_reviewed_game, stage_game
from content_pipeline.game_review import make_game_review_packet
from content_pipeline.schema import ContentError, write_json
from tools import game_pack, kpb2, tuantuan_series, tuantuan_turn_taking
from tools.story_pack import make_pack
from tools.learning_live_animal_sounds import LESSON as ANIMAL_LESSON, scale_pcm


ROOT = Path(__file__).resolve().parents[1]
STORY = ROOT / "curriculum/stories/tuantuan/specials/rainy_post_office.story.json"
LESSON = ROOT / "curriculum/games/post_office_cards.lesson.json"


class PilotBookTests(unittest.TestCase):
    def test_turn_taking_theme_stages_both_routes_and_two_pairs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "theme"
            report = tuantuan_turn_taking.prepare(target, tts="tone")
            self.assertEqual((report["story_pages"], report["activity_clips"], report["board_game"]),
                             (9, 3, "Memory4"))
            book_stage = target / "book"
            review = book_stage / "review.template.json"
            with self.assertRaisesRegex(ContentError, "complete adult review"):
                tuantuan_turn_taking.build(target, review, root / "release")
            book = json.loads((book_stage / "book.json").read_text(encoding="utf-8"))
            self.assertFalse(book["approved"])
            option_links = [option["goto"] for option in book["pages"][1]["questions"][0]["options"]]
            self.assertEqual(option_links, [3, 5])
            for branch in option_links:
                self.assertEqual(book["pages"][branch]["next"], 7)
            self.assertEqual(book["pages"][-1]["next"], "end")
            html = (target / "index.html").read_text(encoding="utf-8")
            self.assertEqual(html.count('<button type="button"><span'), 4)
            self.assertEqual({f.stem for f in (target / "cards").iterdir()}, {"wagon", "leaf"})

            # Compile only the synthetic test assets through the real reader format.
            book.update(approved=True, reviewer="CI synthetic fixture")
            for page in book["pages"]:
                page["approved"] = True
                for item in page.get("questions", []):
                    item["approved"] = True
            source = book_stage / "fixture.json"
            write_json(source, book)
            fixture = root / "fixture.kpb"
            make_pack(source, fixture, reviewed=True)
            parsed = kpb2.parse(fixture.read_bytes())
            self.assertTrue(parsed["branching"])
            self.assertEqual(parsed["content_id"], 1012)

    def test_post_office_draft_and_branching_book(self):
        story = json.loads(STORY.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = tuantuan_series.build_source(story, root / "draft", "tone")
            draft = json.loads(source.read_text(encoding="utf-8"))
            self.assertFalse(draft["approved"])
            self.assertEqual(len(draft["pages"]), 9)
            for page in draft["pages"]:
                self.assertFalse(page["approved"])
                self.assertTrue((source.parent / page["image"]).is_file())
            question = draft["pages"][1]["questions"][0]
            self.assertFalse(question["approved"])
            self.assertEqual([o["goto"] for o in question["options"]], [3, 5])
            self.assertEqual([draft["pages"][i]["next"] for i in (3, 5, 8)], [7, 7, "end"])
            with self.assertRaisesRegex(ValueError, "approved"):
                kpb2.load_source(source)

            # The packable copy lives only in this test directory and uses test tones.
            fixture = tuantuan_series.build_source(story, root / "fixture", "tone", approve=True)
            board_pack = root / "fixture.kpb"
            make_pack(fixture, board_pack, reviewed=True)
            decoded = kpb2.parse(board_pack.read_bytes())
            self.assertTrue(decoded["branching"])


class PilotGameTests(unittest.TestCase):
    def test_animal_sound_draft_matches_recordings_to_answers(self):
        lesson = validate_lesson(json.loads(ANIMAL_LESSON.read_text(encoding="utf-8")))
        self.assertEqual(len(lesson["rounds"]), 12)
        self.assertEqual({r["answer"] for r in lesson["rounds"]}, {"cat", "dog", "bird"})
        self.assertEqual(len(audio_script(lesson)["clips"]), 7)
        bad = copy.deepcopy(lesson)
        bad["rounds"][0]["prompt"] = next(r["prompt"] for r in lesson["rounds"] if r["answer"] == "dog")
        with self.assertRaisesRegex(ContentError, "animal call"):
            validate_lesson(bad)
        self.assertEqual(scale_pcm(b"\x00\x00\x00\x40\x00\xc0", 8192),
                         b"\x00\x00\x00\x20\x00\xe0")

    def test_post_office_tones_round_trip_and_review(self):
        lesson = validate_lesson(json.loads(LESSON.read_text(encoding="utf-8")))
        self.assertEqual(len(lesson["rounds"]), 12)
        self.assertEqual({r["answer"] for r in lesson["rounds"] if r["kind"] == "count"},
                         {"dots1", "dots2", "dots3", "dots4", "dots5"})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index = root / "audio_map.json"
            mapping = audio_map(lesson)
            write_json(index, mapping)
            for key in audio_script(lesson)["clips"]:
                game_pack.write_wav(root / mapping["clips"][key], game_pack.tone([440]))
            stage = root / "stage"
            candidate = stage_game(LESSON, index, stage)
            make_game_review_packet(stage)
            review_page = (stage / "review/index.html").read_text(encoding="utf-8")
            self.assertIn("邮局卡片 · 12 道题 · 待审核", review_page)
            self.assertIn('scale(0.6)', review_page)
            self.assertIn('scale(0.8)', review_page)
            review_file = root / "fixture-review.json"
            write_json(review_file, {
                "status": "reviewed", "reviewer": "CI synthetic fixture",
                "checked_hash": candidate["checked_hash"],
                "attestations": dict.fromkeys(
                    ("educational_accuracy", "answer_uniqueness", "audio", "age_safety", "source"),
                    True),
            })
            output = root / "fixture.kpg"
            self.assertTrue(build_reviewed_game(stage, review_file, output, smoke_only=True)["placeholder"])
            decoded = game_pack.parse(output.read_bytes())
            self.assertEqual(len(decoded["rounds"]), 12)

        lesson["rounds"][-1]["answer"] = "triangle_small"
        with self.assertRaisesRegex(ContentError, "big/small"):
            validate_lesson(lesson)
