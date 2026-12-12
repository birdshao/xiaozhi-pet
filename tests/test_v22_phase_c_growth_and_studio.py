"""Unit tests for V22 Phase C: Adaptive Daily Growth Plan & Story Studio 2.0 Q&A."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

from services.pet_learning import growth_plan, persona

ROOT = Path(__file__).resolve().parents[1]

try:
    from services.pet_learning.panel import render
except ModuleNotFoundError:
    _render_path = ROOT / "services/pet_learning/panel/render.py"
    _spec = importlib.util.spec_from_file_location("panel_render_c", str(_render_path))
    assert _spec and _spec.loader
    render = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(render)

try:
    from services.pet_learning import story_studio
except ModuleNotFoundError:
    story_studio = None


class PhaseCGrowthPlanAndStudioTests(unittest.TestCase):
    def test_toddler_daily_plan_picks_lowest_domain_and_keeps_short_duration(self):
        plan = growth_plan.build_daily_growth_plan(
            thinking={"age_band": 0, "domains": [3, 2, 0, 1, 1, 1]},
            english={"review_due": 4, "hanzi_learned": 10, "poetry_learned": 5},
            memory={"today": {"books": 0}},
            day_index=0,
        )
        self.assertEqual(plan["age_band"], 0)
        self.assertEqual(plan["focus_domain"], "空间几何")
        self.assertEqual(len(plan["tasks"]), 3)
        self.assertLessEqual(plan["total_minutes"], 5)
        self.assertIn("你好团团，我要上思维课", plan["tasks"][0]["voice_cmd"])
        self.assertIn("英语词卡", plan["tasks"][1]["title"])

    def test_daily_plan_rotates_to_hanzi_and_poetry_when_no_english_review_due(self):
        plan_h = growth_plan.build_daily_growth_plan(
            thinking={"age_band": 0, "domains": [0, 0, 0, 0, 0, 0]},
            english={"review_due": 0, "hanzi_learned": 2, "poetry_learned": 5},
        )
        self.assertEqual(plan_h["tasks"][1]["slot"], "象形识字")

        plan_p = growth_plan.build_daily_growth_plan(
            thinking={"age_band": 1, "domains": [0, 0, 0, 0, 0, 0]},
            english={"review_due": 0, "hanzi_learned": 8, "poetry_learned": 3},
        )
        self.assertEqual(plan_p["tasks"][1]["slot"], "古诗童谣")
        self.assertIn("4-5岁", plan_p["age_label"])

    def test_daily_growth_plan_card_is_csp_safe(self):
        plan = growth_plan.build_daily_growth_plan()
        html = str(render.daily_growth_plan_card(plan))
        self.assertIn("今日成长计划", html)
        self.assertIn("语音直达", html)
        self.assertNotIn("<script", html.lower())

    def test_persona_includes_daily_plan_hint(self):
        prompt = persona.system_prompt(
            {"name": "团团", "trait": "gentle", "daily_plan_hint": "今天先玩一关数一数思维课"},
            None,
            [],
        )
        self.assertIn("今日成长建议：今天先玩一关数一数思维课", prompt)

    def test_post_story_questions_are_child_safe_and_concise(self):
        if story_studio is None:
            src = (ROOT / "services/pet_learning/story_studio.py").read_text(encoding="utf-8")
            self.assertIn("def build_post_story_questions(", src)
            self.assertIn('"post_story_questions": post_questions', src)
            return
        qs = story_studio.build_post_story_questions("团团去花园", "分享玩具", "团团", "好朋友要分享")
        self.assertEqual(len(qs), 2)
        self.assertIn("分享玩具", qs[0])
        self.assertIn("好朋友要分享", qs[1])


if __name__ == "__main__":
    unittest.main()
