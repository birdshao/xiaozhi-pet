"""Comprehensive unit and contract tests for the V13 voice interaction upgrade."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.pet_learning import open_chat, persona, policy  # noqa: E402
from services.pet_learning.chat_provider import ChatReply, FakeChatProvider, GlmProvider  # noqa: E402
from services.pet_learning.config import Settings  # noqa: E402
from services.pet_learning.db import connect  # noqa: E402
from services.pet_learning.intent import ACTIONS, match_fixed  # noqa: E402
from services.pet_learning.store import PetStore  # noqa: E402
from services.pet_learning.voice import VoiceTurns  # noqa: E402
from services.pet_learning.weather import OpenMeteoWeather  # noqa: E402
from services.pet_learning.xz_checklist import check_xiaozhi_config  # noqa: E402


SAMPLE_WEATHER = {
    "current": {"temperature_2m": 15.0, "weather_code": 0},
    "daily": {
        "weather_code": [0, 3],
        "temperature_2m_max": [19.0, 17.0],
        "temperature_2m_min": [10.0, 9.0],
    },
}


class VoiceUpgradeTests(unittest.TestCase):
    def test_date_intent_today_and_tomorrow(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.db"
            store = PetStore(str(db_path))
            store.enroll_device("dev-1", "secret-token-1234567890abcdef123456")
            settings = Settings(database=str(db_path), voice_token="v" * 32, timezone="Asia/Shanghai")
            ts = datetime(2026, 12, 9, 9, 15, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
            turns = VoiceTurns(store, str(db_path), settings, clock=lambda: ts)

            r1 = turns.turn("dev-1", json.dumps({"text": "今天星期几", "turn_id": "turn123456"}).encode())
            self.assertEqual((r1["kind"], r1["reason"], r1["action"]), ("fixed", "tell_date", None))
            self.assertEqual(r1["tts_text"], "今天是12月9日，星期三。")

            r2 = turns.turn("dev-1", json.dumps({"text": "明天几号", "turn_id": "turn123457"}).encode())
            self.assertEqual((r2["kind"], r2["reason"], r2["action"]), ("fixed", "tell_date", None))
            self.assertEqual(r2["tts_text"], "明天是12月10日，星期四。")

            r3 = turns.turn("dev-1", json.dumps({"text": "星期几啊", "turn_id": "turn123458"}).encode())
            self.assertEqual((r3["kind"], r3["reason"], r3["action"]), ("fixed", "tell_date", None))
            self.assertEqual(r3["tts_text"], "今天是12月9日，星期三。")

            r4 = turns.turn("dev-1", json.dumps({"text": "我们回首页吧", "turn_id": "turn123459"}).encode())
            self.assertEqual((r4["kind"], r4["reason"], r4["action"]), ("local_command", "fixed_command", "GO_HOME"))

            r5 = turns.turn("dev-1", json.dumps({"text": "下次再聊拜拜", "turn_id": "turn123460"}).encode())
            self.assertEqual((r5["kind"], r5["reason"], r5["action"]), ("fixed", "goodbye", None))

    def test_open_english_in_fixed_and_llm_actions(self):
        self.assertIn("OPEN_ENGLISH", ACTIONS)
        self.assertIn("OPEN_ENGLISH", policy.LLM_ACTIONS)
        self.assertIn("OPEN_ENGLISH", open_chat.LLM_ACTIONS)
        self.assertEqual(open_chat.LLM_ACTIONS["OPEN_ENGLISH"], "学英语")
        m = match_fixed("团团教我学英语")
        self.assertIsNotNone(m)
        self.assertEqual((m.kind, m.action), ("local_command", "OPEN_ENGLISH"))

    def test_open_chat_injects_date_and_cached_weather_without_network(self):
        net_calls = 0

        def weather_handler(req: httpx.Request) -> httpx.Response:
            nonlocal net_calls
            net_calls += 1
            return httpx.Response(200, json=SAMPLE_WEATHER)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.db"
            store = PetStore(str(db_path))
            store.enroll_device("dev-1", "secret-token-1234567890abcdef123456")
            settings = Settings(database=str(db_path), voice_token="v" * 32,
                                weather_city="上海", timezone="Asia/Shanghai")
            ts = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
            weather = OpenMeteoWeather(settings, clock=lambda: 100.0,
                                       transport=httpx.MockTransport(weather_handler))
            fake = FakeChatProvider()
            fake.script(ChatReply(text="现在是上午哦。"), ChatReply(text="今天晴天，可以去公园玩！"))
            oc = open_chat.OpenChat(str(db_path), settings, lambda: fake,
                                    weather_cached=lambda: weather.cached_report(), clock=lambda: ts)
            with connect(str(db_path)) as db:
                policy.update(db, "dev-1", base_rev=0, changes={}, open_chat=True,
                              llm_actions=list(policy.DEFAULT_LLM_ACTIONS) + ["OPEN_ENGLISH"],
                              now=int(ts), ip="127.0.0.1")
                db.commit()

            # Before weather cache is populated: open_chat must NOT trigger network I/O.
            ans1 = oc.answer("dev-1", "现在是上午还是下午", lambda: None, lambda: "笑话")
            self.assertEqual(net_calls, 0)
            self.assertEqual(ans1["kind"], "open_chat")
            self.assertIn("2026年12月9日星期三上午", fake.calls[0][0])
            self.assertIn("学英语", fake.calls[0][0])
            self.assertNotIn("今天的天气参考", fake.calls[0][0])

            # Warm weather cache, then verify open_chat sees cached weather with zero extra network call.
            self.assertIn("今天上海晴天", weather.report())
            self.assertEqual(net_calls, 1)
            ans2 = oc.answer("dev-1", "今天适合去公园玩吗", lambda: None, lambda: "笑话")
            self.assertEqual(net_calls, 1)
            self.assertEqual(ans2["kind"], "open_chat")
            self.assertIn("今天的天气参考：今天上海晴天", fake.calls[1][0])

    def test_glm_provider_reuses_persistent_http_client(self):
        calls = 0

        def handler(req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": f"第{calls}次回答。"}}],
            })

        settings = Settings(glm_api_key="test-key-1234567890", glm_model="glm-4-flash")
        provider = GlmProvider(settings, transport=httpx.MockTransport(handler))
        r1 = provider.complete("SYS", "你好", [])
        c1 = provider._client
        r2 = provider.complete("SYS", "再见", [])
        c2 = provider._client
        self.assertIsNotNone(c1)
        self.assertIs(c1, c2)
        self.assertEqual((r1.text, r2.text), ("第1次回答。", "第2次回答。"))

    def test_child_config_vad_tuned_and_passes_checklist(self):
        cfg = yaml.safe_load((ROOT / "deploy" / "xiaozhi" / "child.config.yaml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["VAD"]["SileroVAD"]["min_silence_duration_ms"], 450)
        cfg["server"]["auth_key"] = "a" * 40
        cfg["server"]["websocket"] = "wss://pet.myhome.cn:8443/xiaozhi/v1/"
        self.assertEqual(check_xiaozhi_config(cfg), [])

    def test_persona_promotes_science_accuracy(self):
        p = persona.system_prompt({"name": "团团", "trait": "curious"}, None, ["学英语"],
                                  now_line="现在是2026年12月9日星期三上午。",
                                  weather_line="今天上海晴天，10到19度。")
        self.assertIn("科普问题要讲准确", p)
        self.assertIn("2026年12月9日星期三上午", p)
        self.assertIn("今天上海晴天", p)


if __name__ == "__main__":
    unittest.main()
