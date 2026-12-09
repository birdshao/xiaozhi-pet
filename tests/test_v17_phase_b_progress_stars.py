"""V17 Phase B Track B2 tests: Follow-along star motivation & unified Hanzi/Poetry/English sync."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s3_support import DEVICE, S3Base, TOKEN  # noqa: E402
from services.pet_learning.sync import EnglishProgress, parse_english_json  # noqa: E402

SAMPLE_LEGACY = {
    "learned": 24,
    "mastered": 10,
    "total": 500,
    "units_done": 2,
    "review_due": 4,
    "review_words": ["cat", "sun"],
}

SAMPLE_UNIFIED = {
    **SAMPLE_LEGACY,
    "hanzi_learned": 15,
    "poetry_learned": 6,
    "stars": 42,
}


class V17PhaseBProgressStarsTests(S3Base):
    def setUp(self):
        super().setUp()
        self.app.state.parent_panel.clock = lambda: self.now
        self.login()

    def put_raw(self, body, *, advance=11):
        self.now += advance
        return self.client.put(
            f"/v1/devices/{DEVICE}/state",
            json=body,
            headers={"Authorization": f"Bearer {TOKEN}"},
        )

    def test_english_progress_model_defaults_and_bounds(self):
        legacy = EnglishProgress.model_validate(SAMPLE_LEGACY)
        self.assertEqual(legacy.hanzi_learned, 0)
        self.assertEqual(legacy.poetry_learned, 0)
        self.assertEqual(legacy.stars, 0)

        unified = EnglishProgress.model_validate(SAMPLE_UNIFIED)
        self.assertEqual(unified.hanzi_learned, 15)
        self.assertEqual(unified.poetry_learned, 6)
        self.assertEqual(unified.stars, 42)

        ceiling = EnglishProgress.model_validate({
            **SAMPLE_LEGACY,
            "hanzi_learned": 5000,
            "poetry_learned": 5000,
            "stars": 50000,
        })
        self.assertEqual(ceiling.hanzi_learned, 5000)
        self.assertEqual(ceiling.poetry_learned, 5000)
        self.assertEqual(ceiling.stars, 50000)

        bad_cases = [
            {**SAMPLE_LEGACY, "hanzi_learned": -1},
            {**SAMPLE_LEGACY, "hanzi_learned": 5001},
            {**SAMPLE_LEGACY, "hanzi_learned": True},
            {**SAMPLE_LEGACY, "hanzi_learned": 1.5},
            {**SAMPLE_LEGACY, "hanzi_learned": "10"},
            {**SAMPLE_LEGACY, "poetry_learned": -1},
            {**SAMPLE_LEGACY, "poetry_learned": 5001},
            {**SAMPLE_LEGACY, "poetry_learned": False},
            {**SAMPLE_LEGACY, "stars": -1},
            {**SAMPLE_LEGACY, "stars": 50001},
            {**SAMPLE_LEGACY, "stars": True},
            {**SAMPLE_LEGACY, "stars": "42"},
        ]
        for idx, bad in enumerate(bad_cases):
            with self.subTest(idx=idx, bad=bad):
                snap = self.snapshot()
                snap["english"] = bad
                res = self.put_raw(snap)
                self.assertEqual(res.status_code, 422, bad)
                self.assertEqual(res.json()["detail"], "INVALID_STATE")

    def test_parse_english_json_preserves_valid_and_strips_malformed_fields(self):
        parsed = parse_english_json(json.dumps(SAMPLE_UNIFIED))
        self.assertEqual(parsed, SAMPLE_UNIFIED)

        parsed_legacy = parse_english_json(json.dumps(SAMPLE_LEGACY))
        self.assertEqual(parsed_legacy, SAMPLE_LEGACY)

        corrupt = {
            **SAMPLE_LEGACY,
            "hanzi_learned": 5001,
            "poetry_learned": "bad",
            "stars": True,
        }
        cleaned = parse_english_json(json.dumps(corrupt))
        self.assertEqual(cleaned, SAMPLE_LEGACY)

    def test_sync_and_voice_context_preserve_unified_progress_and_backward_compat(self):
        # 1. Legacy snapshot without hanzi/poetry/stars omits those keys in storage and voice summary.
        snap1 = self.snapshot()
        snap1["english"] = dict(SAMPLE_LEGACY)
        self.assertEqual(self.put_state(snap1)["result"], "accepted")

        stored1 = json.loads(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])
        self.assertEqual(stored1, SAMPLE_LEGACY)

        voice1 = self.app.state.state_sync.summary(DEVICE)
        self.assertEqual(voice1["english"], {"learned": 24, "mastered": 10})

        # 2. Unified snapshot persists hanzi_learned, poetry_learned, stars & exposes them in voice summary.
        snap2 = self.snapshot()
        snap2["english"] = dict(SAMPLE_UNIFIED)
        self.assertEqual(self.put_state(snap2)["result"], "accepted")

        stored2 = json.loads(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])
        self.assertEqual(stored2, SAMPLE_UNIFIED)

        mem_api = self.client.get(f"/v1/parent/devices/{DEVICE}/memories").json()
        self.assertEqual(mem_api["english"], SAMPLE_UNIFIED)

        voice2 = self.app.state.state_sync.summary(DEVICE)
        self.assertEqual(
            voice2["english"],
            {
                "learned": 24,
                "mastered": 10,
                "hanzi_learned": 15,
                "poetry_learned": 6,
                "stars": 42,
            },
        )

        # 3. Partial non-zero fields (only stars > 0) omit zero hanzi_learned / poetry_learned.
        snap3 = self.snapshot()
        snap3["english"] = {**SAMPLE_LEGACY, "hanzi_learned": 0, "poetry_learned": 0, "stars": 9}
        self.assertEqual(self.put_state(snap3)["result"], "accepted")

        stored3 = json.loads(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])
        self.assertEqual(stored3, {**SAMPLE_LEGACY, "stars": 9})

        voice3 = self.app.state.state_sync.summary(DEVICE)
        self.assertEqual(voice3["english"], {"learned": 24, "mastered": 10, "stars": 9})

        # 4. Memory clear removes unified progress from storage and voice summary.
        cleared = self.parent("DELETE", f"/v1/parent/devices/{DEVICE}/memories")
        self.assertEqual(cleared.status_code, 200)
        voice4 = self.app.state.state_sync.summary(DEVICE)
        self.assertNotIn("english", voice4)

    def test_zero_middle_dot_in_track_b2_files(self):
        owned = [
            "firmware/components/kid_app/include/kid_app/english_cards.h",
            "firmware/components/kid_app/src/english_cards.cc",
            "firmware/components/kid_app/src/english_draw.inc",
            "firmware/components/kid_app/include/kid_app/server_sync.h",
            "firmware/components/kid_app/src/server_sync.cc",
            "services/pet_learning/sync.py",
            "tests/cpp/test_english_cards.cc",
            "tests/cpp/test_server_sync.cc",
            "tests/test_v17_phase_b_progress_stars.py",
        ]
        for rel in owned:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("\u00b7", text, f"Unexpected U+00B7 in {rel}")


if __name__ == "__main__":
    unittest.main()
