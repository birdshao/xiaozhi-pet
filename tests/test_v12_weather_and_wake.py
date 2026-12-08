"""Tests for V12 live weather intent and wake-latency optimizations."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from services.pet_learning.chat_provider import GlmProvider
from services.pet_learning.config import Settings
from services.pet_learning.intent import match_fixed
from services.pet_learning.store import PetStore
from services.pet_learning.voice import NO_WEATHER, VoiceTurns
from services.pet_learning.weather import OpenMeteoWeather, format_weather


SAMPLE_OPEN_METEO = {
    "current": {"temperature_2m": 16.4, "weather_code": 2},
    "daily": {
        "weather_code": [2, 61],
        "temperature_2m_max": [20.2, 17.8],
        "temperature_2m_min": [11.6, 10.1],
    },
}


class WeatherTests(unittest.TestCase):
    def test_intent_matches_today_and_tomorrow_only_on_exact_phrases(self):
        m_today = match_fixed("今天天气怎么样啊？")
        self.assertIsNotNone(m_today)
        self.assertEqual((m_today.kind, m_today.reason, m_today.action, m_today.tts_text),
                         ("weather", "tell_weather", None, "today"))
        m_tomorrow = match_fixed("明天下雨吗")
        self.assertIsNotNone(m_tomorrow)
        self.assertEqual((m_tomorrow.kind, m_tomorrow.reason, m_tomorrow.action, m_tomorrow.tts_text),
                         ("weather", "tell_weather", None, "tomorrow"))
        # Wake-word prefixed sentence must stay no_match (preserves S5 contract).
        self.assertIsNone(match_fixed("你好小智今天天气怎么样"))

    def test_format_weather_today_and_tomorrow(self):
        today = format_weather(SAMPLE_OPEN_METEO, "上海", tomorrow=False)
        self.assertIn("今天上海多云", today)
        self.assertIn("现在16度", today)
        self.assertIn("12到20度", today)
        self.assertIn("小外套", today)
        tomorrow = format_weather(SAMPLE_OPEN_METEO, "上海", tomorrow=True)
        self.assertIn("明天上海有小雨", tomorrow)
        self.assertIn("小雨伞", tomorrow)

    def test_open_meteo_caches_and_fails_closed(self):
        calls = 0

        def ok_handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json=SAMPLE_OPEN_METEO)

        now = [100.0]
        settings = Settings(weather_city="杭州", weather_lat=30.27, weather_lon=120.15)
        provider = OpenMeteoWeather(settings, clock=lambda: now[0], ttl=600.0,
                                    transport=httpx.MockTransport(ok_handler))
        first = provider.report(tomorrow=False)
        second = provider.report(tomorrow=True)
        self.assertEqual(calls, 1)
        self.assertIn("今天杭州多云", first)
        self.assertIn("明天杭州有小雨", second)
        now[0] += 700.0
        provider.report(tomorrow=False)
        self.assertEqual(calls, 2)

        def fail_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timeout")

        broken = OpenMeteoWeather(settings, transport=httpx.MockTransport(fail_handler))
        self.assertIsNone(broken.report())

    def test_voice_turns_weather_reply_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.db"
            store = PetStore(str(db_path))
            store.enroll_device("dev-1", "secret-token-1234567890abcdef123456")
            settings = Settings(database=str(db_path), voice_token="t" * 32,
                                weather_city="上海", weather_lat=31.23, weather_lon=121.47)
            provider = OpenMeteoWeather(
                settings,
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=SAMPLE_OPEN_METEO)),
            )
            turns = VoiceTurns(store, str(db_path), settings, weather=provider)
            body = json.dumps({"text": "今天天气怎么样", "turn_id": "turn12345"}).encode("utf-8")
            ans = turns.turn("dev-1", body)
            self.assertEqual((ans["kind"], ans["reason"]), ("fixed", "tell_weather"))
            self.assertIn("今天上海多云", ans["tts_text"])

            broken = OpenMeteoWeather(
                settings,
                transport=httpx.MockTransport(lambda req: httpx.Response(503)),
            )
            turns_broken = VoiceTurns(store, str(db_path), settings, weather=broken)
            ans_broken = turns_broken.turn("dev-1", body)
            self.assertEqual((ans_broken["kind"], ans_broken["reason"], ans_broken["tts_text"]),
                             ("fixed", "weather_unavailable", NO_WEATHER))

    def test_settings_weather_env_parsing(self):
        with patch.dict(os.environ, {
            "KID_PET_WEATHER_CITY": "苏州",
            "KID_PET_WEATHER_LAT": "31.30",
            "KID_PET_WEATHER_LON": "120.58",
        }):
            s = Settings.load(env_file="/nonexistent/.env")
            self.assertEqual((s.weather_city, s.weather_lat, s.weather_lon), ("苏州", 31.30, 120.58))
        with patch.dict(os.environ, {"KID_PET_WEATHER_LAT": "999.0", "KID_PET_WEATHER_LON": "bad"}):
            s = Settings.load(env_file="/nonexistent/.env")
            self.assertEqual((s.weather_lat, s.weather_lon), (31.23, 121.47))

    def test_glm_429_falls_back_to_glm_4_flash(self):
        seen_models = []

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            seen_models.append(payload["model"])
            if payload["model"] == "glm-4.7-flash":
                return httpx.Response(429, json={"error": {"code": "1305", "message": "busy"}})
            self.assertNotIn("thinking", payload)
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": "星星是很远的太阳哦。"}}],
            })

        s = Settings(glm_api_key="test-key-1234567890", glm_model="glm-4.7-flash")
        p = GlmProvider(s, transport=httpx.MockTransport(handler))
        ans = p.complete("你是团团", "天上为什么有星星", [])
        self.assertEqual(seen_models, ["glm-4.7-flash", "glm-4-flash"])
        self.assertEqual(ans.text, "星星是很远的太阳哦。")


if __name__ == "__main__":
    unittest.main()
