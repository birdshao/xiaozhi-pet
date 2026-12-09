"""V17 Phase C Track C2 tests: offline resilience, power policy contract, and V17 upgrade guide."""
from __future__ import annotations

import os
from pathlib import Path
import re
import socket
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s3_support import DEVICE, S3Base  # noqa: E402
from services.pet_learning import intent, story_studio  # noqa: E402
from services.pet_learning.story_studio import (  # noqa: E402
    PAGE_COUNT,
    StoryStudio,
    _render_page_chime_pcm,
)
from tools import kpb2  # noqa: E402


class V17OfflineStoryStudioTests(S3Base):
    def test_story_studio_offline_produces_valid_6_page_kpb2_without_network(self):
        studio = StoryStudio(
            self.path,
            self.app.state.content_catalog,
            self.app.state.content_distribution,
            provider_getter=lambda: None,
            clock=lambda: self.now,
            enable_tts=True,
        )

        def _forbid_network(*args, **kwargs):
            raise AssertionError("offline StoryStudio must not open network sockets")

        with patch.dict(os.environ, {"KID_PET_STUDIO_OFFLINE_TTS": "1"}), patch.object(
            socket, "create_connection", side_effect=_forbid_network
        ):
            res = studio.create_and_push(
                DEVICE,
                "小熊学会整理积木",
                protagonist="团团",
                moral="玩完玩具要放回原处",
            )

        self.assertEqual(len(res["pages"]), PAGE_COUNT)
        self.assertFalse(res["used_llm"])
        self.assertEqual(res["tts_pages"], 0)
        self.assertTrue(res["sha256"])

        pkg_path = self.app.state.content_catalog.package_path(res["sha256"])
        self.assertTrue(pkg_path.is_file())
        blob = pkg_path.read_bytes()
        parsed = kpb2.parse(blob)
        self.assertEqual(len(parsed["pages"]), PAGE_COUNT)
        for idx, page in enumerate(parsed["pages"], start=1):
            self.assertEqual(len(page["mono"]), kpb2.MONO_BYTES)
            self.assertEqual(len(page["grey"]), kpb2.GREY_BYTES)
            self.assertIn(_render_page_chime_pcm(idx), blob)

        # Verify the package was assigned to the device for SYNC_CONTENT delivery.
        manifest = self.app.state.content_distribution.manifest(DEVICE)
        shas = {item["sha256"] for item in manifest["install"]}
        self.assertIn(res["sha256"], shas)

    def test_story_studio_offline_with_default_tts_flag_and_offline_env(self):
        studio = StoryStudio(
            self.path,
            self.app.state.content_catalog,
            self.app.state.content_distribution,
            provider_getter=lambda: None,
            clock=lambda: self.now,
        )
        with patch.dict(os.environ, {"KID_PET_STUDIO_OFFLINE_TTS": "1"}), patch.object(
            story_studio,
            "synthesize_edge_tts_pcm",
            side_effect=AssertionError("EdgeTTS must be skipped in offline mode"),
        ):
            res = studio.create_and_push(DEVICE, "睡前听风声")

        self.assertEqual(len(res["pages"]), PAGE_COUNT)
        self.assertFalse(res["used_llm"])
        self.assertEqual(res["tts_pages"], 0)
        blob = self.app.state.content_catalog.package_path(res["sha256"]).read_bytes()
        parsed = kpb2.parse(blob)
        self.assertEqual(len(parsed["pages"]), PAGE_COUNT)


class V17OfflineIntentContractTests(unittest.TestCase):
    def test_core_v17_commands_and_funasr_homophones_match_offline(self):
        action_cases = {
            "OPEN_ENGLISH": ("学英语", "我要学英语", "打开英语卡片", "english"),
            "OPEN_HANZI": ("识字", "学汉字", "象形识字", "我想学象形识字"),
            "OPEN_POETRY": ("古诗", "背古诗", "读一首古诗", "我想背一首古诗"),
            "GO_HOME": ("回家", "回首页", "团团我们回首页吧", "返回主页"),
        }
        topic_cases = (
            ("read_mailbox", "mailbox", ("听留言", "听妈妈留言", "听爸爸留言", "有留言吗")),
            ("tell_date", "date", ("今天几号", "今天星期几", "今天星期几啊", "明天星期几")),
            ("tell_weather", "weather", ("今天天气怎么样", "外面冷不冷", "明天会下雨吗", "查天气")),
        )
        goodbye_phrases = ("拜拜", "团团再见", "下次再聊吧拜拜", "团团下次再聊")
        homophone_cases = (
            ("我想学校行识字", "local_command", "fixed_command", "OPEN_HANZI"),
            ("请妈妈留言", "mailbox", "read_mailbox", None),
            ("请爸爸留言", "mailbox", "read_mailbox", None),
            ("打开书下", "local_command", "fixed_command", "OPEN_READER"),
            ("文团讲故事", "local_command", "fixed_command", "OPEN_READER"),
            ("团睡觉", "local_command", "fixed_command", "SLEEP_REQUEST"),
            ("团讲个笑话", "local_command", "fixed_command", "TELL_JOKE"),
            ("团现在几点了", "time", "tell_time", None),
        )

        def _forbid_network(*args, **kwargs):
            raise AssertionError("intent matching must have zero network dependency")

        with patch.object(socket, "create_connection", side_effect=_forbid_network):
            for expected_action, phrases in action_cases.items():
                for phrase in phrases:
                    with self.subTest(expected_action=expected_action, phrase=phrase):
                        m = intent.match_fixed(phrase)
                        self.assertIsNotNone(m)
                        assert m is not None
                        self.assertEqual(m.kind, "local_command")
                        self.assertEqual(m.reason, "fixed_command")
                        self.assertEqual(m.action, expected_action)

            for expected_reason, expected_kind, phrases in topic_cases:
                for phrase in phrases:
                    with self.subTest(expected_reason=expected_reason, phrase=phrase):
                        m = intent.match_fixed(phrase)
                        self.assertIsNotNone(m)
                        assert m is not None
                        self.assertEqual(m.kind, expected_kind)
                        self.assertEqual(m.reason, expected_reason)

            for phrase in goodbye_phrases:
                with self.subTest(goodbye=phrase):
                    self.assertEqual(intent.match_goodbye(phrase), intent.GOODBYE_REPLY)

            for phrase, kind, reason, action in homophone_cases:
                with self.subTest(homophone=phrase):
                    m = intent.match_fixed(phrase)
                    self.assertIsNotNone(m)
                    assert m is not None
                    self.assertEqual((m.kind, m.reason, m.action), (kind, reason, action))

            # Question punctuation guard remains active offline.
            self.assertIsNone(intent.match_fixed("学英语？"))
            self.assertIsNone(intent.match_fixed("学识字？"))
            self.assertIsNone(intent.match_fixed("背古诗？"))
            self.assertIsNone(intent.match_fixed("喂，团团！"))


class V17PowerPolicyAndUpgradeGuideContractTests(unittest.TestCase):
    def test_power_manager_wifi_ps_policy_symbols_and_zero_heap(self):
        hdr = (ROOT / "firmware/components/kid_app/include/kid_app/power_manager.h").read_text(
            encoding="utf-8"
        )
        src = (ROOT / "firmware/components/kid_app/src/power_manager.cc").read_text(
            encoding="utf-8"
        )

        for token in (
            "enum class WifiPowerHint : uint8_t",
            "Performance = 0",
            "MinModem = 1",
            "MaxModem = 2",
            "struct WifiPowerContext",
            "kWifiPsCooldownMs = 15u * 1000u",
            "RecommendWifiPowerMode(uint32_t now_ms, const WifiPowerContext& ctx)",
            "WifiPowerHintName(WifiPowerHint hint)",
        ):
            self.assertIn(token, hdr)

        for token in (
            "WifiPowerHint RecommendWifiPowerMode(",
            "ctx.voice_active || ctx.sync_active",
            "!ctx.online",
            "ctx.low_battery",
            "now_ms - ctx.last_burst_end_ms",
            "kWifiPsCooldownMs",
            "const char* WifiPowerHintName(",
        ):
            self.assertIn(token, src)

        # Ensure zero dynamic memory allocation in power_manager.h/.cc.
        for label, text in (("power_manager.h", hdr), ("power_manager.cc", src)):
            code = re.sub(r"//[^\n]*", "", text)
            for forbidden in (r"\bmalloc\b", r"\bcalloc\b", r"\bnew\b", r"\bstd::vector\b", r"\bstd::string\b"):
                self.assertIsNone(re.search(forbidden, code), f"{forbidden} found in {label}")

    def test_v17_upgrade_guide_exists_covers_phases_redlines_and_has_no_middle_dot(self):
        guide_path = ROOT / "docs" / "V17_UPGRADE_GUIDE.md"
        self.assertTrue(guide_path.is_file(), "docs/V17_UPGRADE_GUIDE.md must exist")
        guide = guide_path.read_text(encoding="utf-8")

        required_tokens = (
            # Phases and PRs
            "Phase A",
            "Phase B",
            "Phase C",
            "#185",
            "#186",
            "#187",
            # Phase A details
            "OPEN_HANZI",
            "OPEN_POETRY",
            "TriggerSyncNow",
            "kBootSyncDelayMs",
            "19000",
            "EdgeTTS",
            "Pillow",
            # Phase B details
            "KEP1",
            "010_kep_content_kind.sql",
            "011_habit_reminders.sql",
            "10W",
            "SVG",
            "CSP",
            # Phase C details
            "012_ota_releases.sql",
            "40%",
            "SHA-256",
            "SemVer",
            "RecommendWifiPowerMode",
            "kWifiPsCooldownMs",
            # Hardware flash redlines
            "0x410000",
            "0x3F0000",
            "ota_1",
            "0x0",
            "0x8000",
            "0x9000",
            "0xd000",
            "0x20000",
            "0x7FF000",
        )
        for token in required_tokens:
            self.assertIn(token, guide, f"missing expected token in V17_UPGRADE_GUIDE.md: {token}")

        # Hygiene invariant: ZERO U+00B7 characters across all Track C2 files.
        owned_files = (
            "docs/V17_UPGRADE_GUIDE.md",
            "firmware/components/kid_app/include/kid_app/power_manager.h",
            "firmware/components/kid_app/src/power_manager.cc",
            "tests/cpp/test_power_manager.cc",
            "tests/test_v17_phase_c_offline_and_power.py",
        )
        for rel in owned_files:
            content = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("\u00b7", content, f"forbidden U+00B7 found in {rel}")


if __name__ == "__main__":
    unittest.main()
