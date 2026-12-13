"""V23 autonomous upgrade tests: voice hands-free commands, sync fallback, SD retry, panel card."""
import importlib.util
from pathlib import Path
import unittest

from services.pet_learning import intent, policy

ROOT = Path(__file__).resolve().parents[1]


def _load_panel_render():
    spec = importlib.util.spec_from_file_location(
        "v23_panel_render", ROOT / "services/pet_learning/panel/render.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class V23UpgradeTests(unittest.TestCase):
    def test_hands_free_voice_commands_and_toddler_phrases(self):
        self.assertIn("HANDS_FREE_ON", intent.ACTIONS)
        self.assertIn("HANDS_FREE_OFF", intent.ACTIONS)
        self.assertIn("HANDS_FREE_OFF", intent.QUIET_OK)
        self.assertIn("HANDS_FREE_ON", policy.LLM_ACTIONS)
        self.assertIn("HANDS_FREE_OFF", policy.LLM_ACTIONS)
        try:
            from services.pet_learning import open_chat
            self.assertEqual(tuple(open_chat.LLM_ACTIONS), policy.LLM_ACTIONS)
        except ModuleNotFoundError:
            oc_src = (ROOT / "services/pet_learning/open_chat.py").read_text(encoding="utf-8")
            self.assertIn('"HANDS_FREE_ON":', oc_src)
            self.assertIn('"HANDS_FREE_OFF":', oc_src)

        for phrase in ("开启免唤醒", "打开直接对话", "不用叫名字"):
            m = intent.match_fixed(phrase)
            self.assertIsNotNone(m, phrase)
            self.assertEqual(m.action, "HANDS_FREE_ON", phrase)

        for phrase in ("关闭免唤醒", "关掉直接对话", "要叫团团才说话"):
            m = intent.match_fixed(phrase)
            self.assertIsNotNone(m, phrase)
            self.assertEqual(m.action, "HANDS_FREE_OFF", phrase)

        m_count = intent.match_fixed("学数数")
        self.assertIsNotNone(m_count)
        self.assertEqual(m_count.action, "OPEN_THINKING")

    def test_parent_panel_voice_duplex_card_csp_safe(self):
        render = _load_panel_render()
        html = str(render.voice_duplex_card())
        self.assertIn("语音交互与免唤醒直聊", html)
        self.assertIn("全双工实时", html)
        self.assertIn("开启免唤醒", html)
        self.assertIn("关闭免唤醒", html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("onclick", html.lower())

    def test_firmware_v23_resilience_contracts(self):
        sync_cc = (ROOT / "firmware/components/kid_app/src/freertos_server_sync_worker.cc").read_text(encoding="utf-8")
        self.assertIn("PET_SYNC_LEGACY_RETRY reason=422_drop_thinking", sync_cc)
        self.assertIn("server_rejects_thinking_", sync_cc)

        sd_cc = (ROOT / "firmware/components/kid_app/src/waveshare_story_sd.cc").read_text(encoding="utf-8")
        self.assertIn("PET_SD_MOUNT_OK", sd_cc)
        self.assertIn("kAttemptFreqKhz", sd_cc)

        qa_py = (ROOT / "tools/hw_e2e_qa.py").read_text(encoding="utf-8")
        self.assertIn("PET_SYNC_HTTP_FAILED what=state status=422", qa_py)
        self.assertIn("MAX_FULL_REFRESHES", qa_py)


if __name__ == "__main__":
    unittest.main()
