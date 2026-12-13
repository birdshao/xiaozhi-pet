"""Unit tests for V22 Phase B: 3yo Thinking Courses voice launch, sync & panel card."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import unittest

from services.pet_learning import intent, persona, policy

try:
    from services.pet_learning import open_chat
except ModuleNotFoundError:
    open_chat = None

try:
    from services.pet_learning.panel import render
except ModuleNotFoundError:
    _render_path = Path(__file__).resolve().parents[1] / "services/pet_learning/panel/render.py"
    _spec = importlib.util.spec_from_file_location("panel_render_standalone", str(_render_path))
    assert _spec and _spec.loader
    render = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(render)

ROOT = Path(__file__).resolve().parents[1]


class PhaseBThinkingVoiceAndPanelTests(unittest.TestCase):
    def test_open_thinking_matches_natural_toddler_phrases_and_homophones(self):
        cases = {
            "我要上思维课": "OPEN_THINKING",
            "思维课": "OPEN_THINKING",
            "玩动脑筋": "OPEN_THINKING",
            "做加减法": "COURSE_ADDSUB",
            "找规律": "COURSE_PATTERN",
            "拼一半": "COURSE_HALF",
            "四维课": "OPEN_THINKING",
            "思维科": "OPEN_THINKING",
        }
        for phrase, expected_action in cases.items():
            m = intent.match_fixed(phrase)
            self.assertIsNotNone(m, phrase)
            self.assertEqual(m.action, expected_action, phrase)

    def test_firmware_and_server_voice_action_whitelists_match(self):
        vc = (ROOT / "firmware/components/kid_app/src/voice_command.cc").read_text(encoding="utf-8")
        m = re.search(r"kRequestActions\[\]\s*=\s*\{([^}]+)\}", vc, re.S)
        self.assertIsNotNone(m)
        fw_actions = set(re.findall(r'"([A-Z_]+)"', m.group(1)))
        self.assertEqual(fw_actions, set(intent.ACTIONS))
        self.assertIn("OPEN_THINKING", policy.LLM_ACTIONS)
        if open_chat is not None:
            self.assertIn("OPEN_THINKING", open_chat.LLM_ACTIONS)
        else:
            oc_src = (ROOT / "services/pet_learning/open_chat.py").read_text(encoding="utf-8")
            self.assertIn('"OPEN_THINKING": "上思维课"', oc_src)

    def test_migration_013_exists(self):
        sql = (ROOT / "services/pet_learning/migrations/013_thinking_progress.sql").read_text(
            encoding="utf-8"
        )
        self.assertIn("thinking_json", sql)

    def test_persona_praises_thinking_progress_and_3yo_tone(self):
        prompt = persona.system_prompt(
            {"name": "团团", "trait": "gentle", "thinking": {"levels_cleared": 4, "total_stars": 11, "age_band": 0}},
            None,
            ["上思维课"],
        )
        self.assertIn("闯过4关", prompt)
        self.assertIn("11颗思维小星星", prompt)
        self.assertIn("3岁", prompt)

    def test_thinking_progress_card_renders_csp_safe_inline_svg(self):
        html = str(render.thinking_progress_card({
            "levels_cleared": 5,
            "total_stars": 14,
            "courses_started": 3,
            "age_band": 0,
            "domains": [2, 1, 1, 1, 0, 0],
        }))
        self.assertIn("思维课闯关概览", html)
        self.assertIn("3岁启蒙模式", html)
        self.assertIn("<svg ", html)
        self.assertNotIn("<script", html.lower())


if __name__ == "__main__":
    unittest.main()
