from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from content_pipeline.game_lessons import audio_map, audio_script
from content_pipeline.game_packaging import stage_game
from content_pipeline.schema import ContentError, write_json
from tools import game_pack, kpb2, tuantuan_post_office, tuantuan_series


ROOT = Path(__file__).resolve().parents[1]
STORY = ROOT / "curriculum/stories/tuantuan/specials/rainy_post_office.story.json"
LESSON = ROOT / "curriculum/games/post_office_cards.lesson.json"


def review_for_fixture(template: Path, output: Path) -> None:
    review = json.loads(template.read_text(encoding="utf-8"))
    review.update(status="reviewed", reviewer="CI only")
    review["attestations"] = dict.fromkeys(review["attestations"], True)
    write_json(output, review)


class ThemeReleaseTests(unittest.TestCase):
    def test_review_gates_and_pair_compilation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            story = json.loads(STORY.read_text(encoding="utf-8"))
            book = root / "book-source"
            tuantuan_series.build_source(story, book, "tone")
            lesson = json.loads(LESSON.read_text(encoding="utf-8"))
            audio_dir = root / "audio"
            mapping = audio_map(lesson)
            write_json(audio_dir / "audio_map.json", mapping)
            for key in audio_script(lesson)["clips"]:
                game_pack.write_wav(audio_dir / mapping["clips"][key], game_pack.tone([440]))
            game = root / "game-source"
            stage_game(LESSON, audio_dir / "audio_map.json", game)
            pending = root / "pending"
            tuantuan_post_office.prepare(book, game, pending)
            self.assertIn('href="#p5"', (pending / "book/index.html").read_text(encoding="utf-8"))
            self.assertEqual(len(list((pending / "book/preview").glob("*.png"))), 18)
            self.assertFalse(list(pending.rglob("*.kpb")))
            self.assertFalse(list(pending.rglob("*.kpg")))
            book_template = pending / "book/review.template.json"
            game_template = pending / "game/review.template.json"
            output = root / "release"
            with self.assertRaisesRegex(ContentError, "adult review"):
                tuantuan_post_office.build(pending, book_template, game_template, output)
            book_review, game_review = root / "book-review.json", root / "game-review.json"
            review_for_fixture(book_template, book_review)
            review_for_fixture(game_template, game_review)
            with self.assertRaisesRegex(ContentError, "test tones"):
                tuantuan_post_office.build(pending, book_review, game_review, output)

            # Model a reviewed media source and attestations in isolated CI fixtures only.
            status_file = book / "DRAFT_STATUS.json"
            status = json.loads(status_file.read_text(encoding="utf-8"))
            status["audio"] = "isolated CI stand-in for a recording"
            write_json(status_file, status)
            staged = root / "ci-only"
            tuantuan_post_office.prepare(book, game, staged)
            with self.assertRaisesRegex(ContentError, "adult review"):
                tuantuan_post_office.build(staged, book_review, game_review, output)
            review_for_fixture(staged / "book/review.template.json", book_review)
            with self.assertRaisesRegex(ContentError, "explicit reviewed status"):
                tuantuan_post_office.build(staged, book_review, game_template, output)
            self.assertFalse(output.exists())
            report = tuantuan_post_office.build(staged, book_review, game_review, output)
            for entry in report.values():
                self.assertEqual(sha256((output / entry["path"]).read_bytes()).hexdigest(), entry["sha256"])
            self.assertTrue(kpb2.parse((output / report["book"]["path"]).read_bytes())["branching"])
            self.assertEqual(len(game_pack.parse((output / report["game"]["path"]).read_bytes())["rounds"]), 12)
            self.assertFalse(json.loads((staged / "book/book.json").read_text(encoding="utf-8"))["approved"])


if __name__ == "__main__":
    unittest.main()
