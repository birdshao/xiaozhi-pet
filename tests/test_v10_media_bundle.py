"""Unit and contract tests for `tools/build_v10_media_bundle.py`."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request
import wave

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import build_v10_media_bundle  # noqa: E402


def _forbid_network(*args, **kwargs):
    raise AssertionError("network access is forbidden during offline bundle export")


class V10MediaBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="test_v10_bundle_")
        cls.out = Path(cls._tmp.name) / "media_assets"
        with patch.object(urllib.request, "urlopen", side_effect=_forbid_network):
            cls.summary = build_v10_media_bundle.build_bundle(
                cls.out, tts="tone", quick=True
            )
        cls.courses = json.loads(
            (cls.out / "courses_manifest.json").read_text(encoding="utf-8")
        )
        cls.books = json.loads(
            (cls.out / "books_manifest.json").read_text(encoding="utf-8")
        )
        cls.voices = json.loads(
            (cls.out / "voices_manifest.json").read_text(encoding="utf-8")
        )

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _assert_valid_wav(self, rel_path: str) -> None:
        self.assertNotIn("\\", rel_path)
        full = self.out / rel_path
        self.assertTrue(full.is_file(), f"missing WAV: {rel_path}")
        self.assertGreater(full.stat().st_size, 44, f"empty WAV header: {rel_path}")
        with wave.open(str(full), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 24000)
            self.assertGreaterEqual(wf.getnframes(), 2400)

    def _assert_valid_png(self, rel_path: str, expected_size: tuple[int, int] | None = None) -> None:
        self.assertNotIn("\\", rel_path)
        full = self.out / rel_path
        self.assertTrue(full.is_file(), f"missing PNG: {rel_path}")
        self.assertGreater(full.stat().st_size, 64, f"empty PNG: {rel_path}")
        with Image.open(full) as im:
            if expected_size is not None:
                self.assertEqual(im.size, expected_size, f"unexpected size for {rel_path}")
            else:
                self.assertGreater(im.size[0], 0)
                self.assertGreater(im.size[1], 0)

    def test_all_nine_kpg1_courses_exported_with_guidance_and_feedback(self):
        self.assertEqual(self.courses["status"], "draft_for_parent_audition")
        self.assertIs(self.courses["approved"], False)
        self.assertEqual(self.courses["course_count"], 9)
        self.assertEqual(len(self.courses["courses"]), 9)

        expected_slugs = {
            "post_office_cards",
            "animal_sounds",
            "picture_count",
            "shapes_and_stars",
            "big_small_compare",
            "counting_1_to_5_plus",
            "animal_friends_habits",
            "block_tower_math",
            "daily_good_habits",
        }
        self.assertEqual({c["id"] for c in self.courses["courses"]}, expected_slugs)
        v10_new = {c["id"] for c in self.courses["courses"] if c["is_v10_new"]}
        self.assertEqual(len(v10_new), 6)

        for course in self.courses["courses"]:
            self.assertIs(course["approved"], False)
            self.assertEqual(course["status"], "draft_for_parent_audition")
            self.assertTrue(course["opening"]["text"].strip())
            self._assert_valid_wav(course["opening"]["audio"])

            self.assertEqual(
                set(course["feedback"]),
                {"right", "try_again", "reveal", "bye", "completed"},
            )
            for fb in course["feedback"].values():
                self.assertTrue(fb["text"].strip())
                self._assert_valid_wav(fb["audio"])

            self.assertGreaterEqual(len(course["rounds"]), 8)
            for rnd in course["rounds"]:
                self._assert_valid_png(rnd["question_image"], (320, 180))
                self._assert_valid_png(rnd["screen_image"], (800, 480))
                self._assert_valid_wav(rnd["prompt_audio"])
                opts = rnd["options"]
                self.assertIn(len(opts), (2, 3))
                self.assertTrue(0 <= rnd["correct_index"] < len(opts))
                self.assertTrue(opts[rnd["correct_index"]]["is_correct"])
                self.assertEqual(sum(1 for o in opts if o["is_correct"]), 1)
                for opt in opts:
                    self._assert_valid_png(opt["image"], (220, 160))
                    self._assert_valid_wav(opt["audio"])

    def test_twelve_books_including_kpb2_v4_interactive_actions(self):
        self.assertEqual(self.books["status"], "draft_for_parent_audition")
        self.assertIs(self.books["approved"], False)
        self.assertEqual(self.books["book_count"], 12)
        self.assertEqual(len(self.books["books"]), 12)

        by_id = {b["id"]: b for b in self.books["books"]}
        for required_id in (
            "tuantuan_road",
            "tuantuan_star",
            "tuantuan_sleep",
            "rainy_post_office",
            "turn_taking_wagon",
            "tuantuan_garden",
            "tuantuan_rain",
            "tuantuan_market",
            "tuantuan_doctor",
            "tuantuan_share",
            "tuantuan_moon",
            "interactive_test",
        ):
            self.assertIn(required_id, by_id)

        categories = {b["category"] for b in self.books["books"]}
        self.assertEqual(
            categories,
            {"branching", "comprehension", "bedtime", "interactive_v4"},
        )

        for book in self.books["books"]:
            self.assertIs(book["approved"], False)
            self._assert_valid_png(book["cover_image"], (800, 480))
            for page in book["pages"]:
                self._assert_valid_png(page["image"], (800, 480))
                self._assert_valid_png(page["mono_image"], (800, 480))
                self._assert_valid_wav(page["audio"])
                if page["question"]:
                    self._assert_valid_wav(page["question"]["prompt_audio"])
                    for opt in page["question"]["options"]:
                        self._assert_valid_png(opt["icon"], (96, 96))
                        self._assert_valid_wav(opt["audio"])

        v4_book = by_id["interactive_test"]
        self.assertEqual(v4_book["kpb_version"], 4)
        self.assertTrue(v4_book["interactive"])
        actions = [
            p["interaction"]["action"]
            for p in v4_book["pages"]
            if p["interaction"] is not None
        ]
        self.assertEqual(actions, ["shake", "face_down", "dial_turn"])
        for page in v4_book["pages"][:3]:
            inter = page["interaction"]
            self._assert_valid_png(inter["before_image"], (800, 480))
            self._assert_valid_png(inter["after_reveal_image"], (800, 480))
            self.assertNotEqual(
                (self.out / inter["before_image"]).read_bytes(),
                (self.out / inter["after_reveal_image"]).read_bytes(),
            )
            self._assert_valid_wav(inter["reveal_audio"])

    def test_voices_manifest_covers_all_four_audition_groups(self):
        self.assertEqual(self.voices["status"], "draft_for_parent_audition")
        self.assertIs(self.voices["approved"], False)
        groups = {g["id"]: g for g in self.voices["groups"]}
        self.assertEqual(
            set(groups),
            {"action_guide", "game_rules", "daily_companion", "care_and_weekly"},
        )
        self.assertEqual(groups["action_guide"]["count"], 19)
        self.assertGreaterEqual(groups["game_rules"]["count"], 31)
        self.assertEqual(len(self.voices["game_rule_by_key"]), 31)
        self.assertEqual(groups["daily_companion"]["count"], 84)
        self.assertEqual(groups["care_and_weekly"]["count"], 165)

        for group in self.voices["groups"]:
            self.assertEqual(len(group["items"]), group["count"])
            for item in group["items"]:
                self.assertEqual(item["status"], "draft_for_parent_audition")
                self.assertIs(item["approved"], False)
                self.assertTrue(item["text"].strip())
                self._assert_valid_wav(item["audio"])

    def test_cli_entrypoint_runs_cleanly(self):
        with tempfile.TemporaryDirectory(prefix="cli_v10_bundle_") as tmp:
            target = Path(tmp) / "out"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "tools.build_v10_media_bundle",
                    "--output",
                    str(target),
                    "--tts",
                    "tone",
                    "--quick",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            report = json.loads(proc.stdout.strip())
            self.assertEqual(report["courses"], 9)
            self.assertEqual(report["books"], 12)
            self.assertIs(report["approved"], False)


if __name__ == "__main__":
    unittest.main()
