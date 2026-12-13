"""V24 autonomous upgrade tests: SD book auto-discovery, adaptive noise floor, daily-plan voice & weekly digest."""
import importlib.util
from pathlib import Path
import unittest

from services.pet_learning import growth_plan, intent

ROOT = Path(__file__).resolve().parents[1]


def _load_panel_render():
    spec = importlib.util.spec_from_file_location(
        "v24_panel_render", ROOT / "services/pet_learning/panel/render.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class V24UpgradeTests(unittest.TestCase):
    def test_daily_plan_fixed_voice_intent(self):
        for phrase in ("今天玩什么", "今天学什么", "今日计划", "团团今天玩什么", "推荐玩什么"):
            m = intent.match_fixed(phrase)
            self.assertIsNotNone(m, phrase)
            self.assertEqual(m.kind, "daily_plan", phrase)
            self.assertEqual(m.reason, "daily_plan", phrase)

    def test_weekly_growth_digest_and_card(self):
        empty = growth_plan.build_weekly_growth_digest([], None, None)
        self.assertEqual(empty["active_days"], 0)
        self.assertIn("给我讲个故事", empty["parent_tip"])

        days = [
            {"books": 1, "games": 2, "feeds": 1, "greetings": 1},
            {"books": 2, "games": 1, "feeds": 2, "greetings": 0},
            {"books": 0, "games": 0, "feeds": 0, "greetings": 0},
            {"books": 1, "games": 3, "feeds": 1, "greetings": 1},
            {"books": 1, "games": 1, "feeds": 1, "greetings": 1},
            {"books": 1, "games": 2, "feeds": 1, "greetings": 1},
        ]
        digest = growth_plan.build_weekly_growth_digest(
            days=days,
            thinking={"levels_cleared": 4, "total_stars": 11},
            english={"learned": 25, "mastered": 12},
        )
        self.assertEqual(digest["active_days"], 5)
        self.assertEqual(digest["total_books"], 6)
        self.assertEqual(digest["total_games"], 9)
        self.assertEqual(digest["levels_cleared"], 4)
        self.assertEqual(digest["eng_mastered"], 12)
        self.assertIn("坚持陪伴 5 天", digest["headline"])

        # Verify voice.py routes daily_plan cleanly
        voice_src = (ROOT / "services/pet_learning/voice.py").read_text(encoding="utf-8")
        self.assertIn('if match.kind == "daily_plan":', voice_src)
        self.assertIn("def _daily_plan(", voice_src)

    def test_firmware_v24_contracts(self):
        sd_cc = (ROOT / "firmware/components/kid_app/src/waveshare_story_sd.cc").read_text(encoding="utf-8")
        self.assertIn("PET_SD_BOOK_AUTOPICK", sd_cc)
        self.assertIn('std::strcmp(book_id, "forest_friends") == 0', sd_cc)
        self.assertIn("active_book_id_", sd_cc)

        sd_h = (ROOT / "firmware/components/kid_app/include/kid_app/waveshare_story_sd.h").read_text(encoding="utf-8")
        self.assertIn("ActiveBookId", sd_h)

        p1_py = (ROOT / "scripts/p1_integrate.py").read_text(encoding="utf-8")
        self.assertIn("story_sd_.ActiveBookId()", p1_py)

        gate_h = (ROOT / "firmware/components/kid_app/include/kid_app/voice_duplex_gate.h").read_text(encoding="utf-8")
        self.assertIn("DynamicHandsFreeThreshold", gate_h)
        self.assertIn("kHandsFreeMinRmsFloor", gate_h)
        self.assertIn("kHandsFreeMaxRmsCeil", gate_h)

        qa_py = (ROOT / "tools/hw_e2e_qa.py").read_text(encoding="utf-8")
        self.assertIn("Offline story ready", qa_py)


if __name__ == "__main__":
    unittest.main()
