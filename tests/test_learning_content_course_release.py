"""Course release contract. All generated data here is disposable CI media."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from content_pipeline.game_lessons import audio_map
from content_pipeline.game_packaging import stage_game
from content_pipeline.review_templates import make_review_template
from content_pipeline.schema import ContentError, write_json
from tools import game_pack
from tools.tuantuan_course_release import build_release
from tools.tuantuan_usb_update import PILOT_COURSES, prepare_pilot_batch


LESSONS = Path(__file__).resolve().parents[1] / "curriculum/games"
LESSON_FILES = {
    "post_office": "post_office_cards.lesson.json",
    "animal_listen": "animal_sounds.lesson.json",
    "picture_count": "picture_count.lesson.json",
}


class ReviewedCourseRelease(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.stage = self.root / "review-packet"
        self.reviews = self.root / "adult-reviews"
        self.release = self.root / "release"
        self.reviews.mkdir()
        for name, filename in LESSON_FILES.items():
            lesson = LESSONS / filename
            draft = json.loads(lesson.read_text(encoding="utf-8"))
            sources = self.root / "audio" / name
            mapping = audio_map(draft)
            write_json(sources / "audio_map.json", mapping)
            for ref in mapping["clips"].values():
                game_pack.write_wav(sources / ref, game_pack.tone([490], note_s=0.10))
            stage_game(lesson, sources / "audio_map.json", self.stage / name)
            make_review_template(self.stage / name, kind="game")

    def review(self, name):
        """Model a completed adult review in test-only inputs in this temp directory."""
        record = json.loads((self.stage / name / "review.template.json").read_text(encoding="utf-8"))
        record.update(status="reviewed", reviewer="CI fixture only")
        record["attestations"] = dict.fromkeys(record["attestations"], True)
        return record

    def test_all_three_pass_same_preflight_as_usb_without_changing_drafts(self):
        before = {path: path.read_bytes() for path in self.stage.rglob("*") if path.is_file()}
        for name in LESSON_FILES:
            write_json(self.reviews / f"{name}.json", self.review(name))
        result = build_release(self.stage, self.reviews, self.release)
        self.assertEqual(json.loads((self.release / "course-release.json").read_text(encoding="utf-8")),
                         result)
        names = [row["file"] for row in result["courses"]]
        packages = prepare_pilot_batch([self.release / name for name in names])
        self.assertEqual([pack.name for pack in packages], list(PILOT_COURSES))
        for row, package in zip(result["courses"], packages):
            self.assertEqual(row["sha256"], sha256(package.payload).hexdigest())
            self.assertEqual(row["content_id"], PILOT_COURSES[package.name][0])
        self.assertEqual({path: path.read_bytes() for path in self.stage.rglob("*")
                          if path.is_file()}, before)
        with self.assertRaisesRegex(ContentError, "new output directory"):
            build_release(self.stage, self.reviews, self.release)

    def test_missing_review_and_stale_last_review_publish_nothing(self):
        with self.assertRaisesRegex(ContentError, "missing adult review files"):
            build_release(self.stage, self.reviews, self.release)
        for name in LESSON_FILES:
            record = self.review(name)
            if name == "picture_count":
                record["checked_hash"] = "0" * 64
            write_json(self.reviews / f"{name}.json", record)
        with self.assertRaisesRegex(ContentError, "picture_count.*current hash"):
            build_release(self.stage, self.reviews, self.release)
        self.assertFalse(self.release.exists())
        self.assertEqual(sorted(path.name for path in self.root.iterdir()),
                         ["adult-reviews", "audio", "review-packet"])


if __name__ == "__main__":
    unittest.main()
