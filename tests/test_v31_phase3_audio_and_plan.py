"""Tests for V31 Phase 3: NativeAudioPipeline, AdaptiveDailyPlanner, and /parent/hub."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.pet_learning.adaptive_plan import AdaptiveDailyPlanner
from services.pet_learning.book_pipeline import BookPipeline
from services.pet_learning.canonical import CanonicalPetHub
from services.pet_learning.db import migrate
from services.pet_learning.memory_store import DualMemoryStore
from services.pet_learning.native_audio import NativeAudioPipeline


def _make_wav(sr: int = 24000, n: int = 2400) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"".join(struct.pack("<h", 1200 if (i % 40) < 20 else -1200) for i in range(n)))
    return buf.getvalue()


class _FakeRouter:
    def __init__(self) -> None:
        self.configured = True
        self.fast_model = "gemini-4-hydrogen"
        self.planner_model = "gemini-4-neon"
        self.tts_model = "gemini-3.8-flash-tts"
        self.tts_calls = 0
        self.plan_calls = 0
        self._wav = _make_wav(24000, 4800)

    def try_consume(self, bucket: str) -> bool:
        return True

    def embed_text(self, text: str, **kwargs):
        return [0.1, 0.9, 0.0, 0.0]

    def _post_model(self, model: str, action: str, payload: dict, timeout_s: float):
        gen = payload.get("generationConfig") or {}
        if gen.get("responseModalities") == ["AUDIO"]:
            self.tts_calls += 1
            return {
                "candidates": [{"content": {"parts": [{
                    "inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(self._wav).decode()}
                }]}}]
            }
        ans = {
            "transcript": "我想看月亮绘本",
            "emotion": "happy",
            "pronunciation_score": 92,
            "pronunciation_tip": "吐字很清晰哦",
            "reply": "好呀，团团陪你一起看月亮绘本！",
            "action_hint": "OpenBookShelf",
        }
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(ans, ensure_ascii=False)}]}}]}

    def generate_json(self, system: str, user: str, **kwargs):
        self.plan_calls += 1
        return {
            "headline": "圆圆的 10 分钟星光探索",
            "voice_summary": "今天先读月亮绘本，再去找杯子寻宝，最后玩数感游戏！",
            "parent_tip": "多引导孩子说出画面颜色和数量。",
            "board_handoff_hint": "睡前把月亮绘本推到床头墨水屏重听。",
            "total_minutes": 10,
            "steps": [
                {"slot": "第1步", "title": "读月亮绘本", "detail": "共读2页", "minutes": 4, "tv_action": "OpenBookShelf", "target_en": "", "voice_cmd": "打开绘本"},
                {"slot": "第2步", "title": "寻宝找 cup", "detail": "找水杯拍给团团", "minutes": 3, "tv_action": "OpenTreasureHunt", "target_en": "cup", "voice_cmd": "去寻宝"},
                {"slot": "第3步", "title": "非法动作回落", "detail": "趣味数感", "minutes": 3, "tv_action": "HACK_DROP_DB", "target_en": "", "voice_cmd": "数感"},
            ],
        }


class V31Phase3AudioAndPlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.db = self.base / "pet.db"
        migrate(self.db)
        self.hub = CanonicalPetHub(self.db, self.base / "gallery", timezone="Asia/Shanghai")
        self.books = BookPipeline(self.db, self.base / "books", broker=self.hub.broker)
        self.router = _FakeRouter()
        self.mem = DualMemoryStore(self.db, lambda: self.router, timezone="Asia/Shanghai")
        self.na = NativeAudioPipeline(self.base / "tts_cache", self.hub, self.mem, lambda: self.router)
        self.planner = AdaptiveDailyPlanner(
            self.base / "daily_plans", self.hub, self.books, self.mem, lambda: self.router, timezone="Asia/Shanghai",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_native_audio_turn_and_cached_expressive_tts(self) -> None:
        wav = _make_wav(16000, 3200)
        res = self.na.understand_audio_turn(wav, "audio/wav", scene="Home", expected_english="moon")
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "gemini_native_audio")
        self.assertEqual(res["transcript"], "我想看月亮绘本")
        self.assertEqual(res["emotion"], "happy")
        self.assertEqual(res["pronunciation_score"], 92)

        w1, src1 = self.na.synthesize_expressive_wav("圆圆晚安，明天见！", voice_name="Aoede", style="bedtime")
        w2, src2 = self.na.synthesize_expressive_wav("圆圆晚安，明天见！", voice_name="Aoede", style="bedtime")
        self.assertEqual(src1, "gemini_tts_lite")
        self.assertEqual(src2, "cache")
        self.assertEqual(w1, w2)
        self.assertEqual(self.router.tts_calls, 1)

    def test_adaptive_plan_caches_and_allowlists_actions(self) -> None:
        p1 = self.planner.get_or_build_plan(force_refresh=False)
        p2 = self.planner.get_or_build_plan(force_refresh=False)
        self.assertEqual(p1["source"], "neon")
        self.assertEqual(self.router.plan_calls, 1)
        self.assertEqual(p1["headline"], p2["headline"])
        self.assertEqual(len(p1["steps"]), 3)
        # Disallowed action must be replaced safely with fallback action
        self.assertNotEqual(p1["steps"][2]["tv_action"], "HACK_DROP_DB")
        p3 = self.planner.get_or_build_plan(force_refresh=True)
        self.assertEqual(self.router.plan_calls, 2)
        self.assertEqual(p3["source"], "neon")

    def test_panel_phase3_hygiene(self) -> None:
        from services.pet_learning.panel import render

        plan = self.planner.get_or_build_plan()
        html = str(render.hub_page(
            self.hub.get_state(),
            self.hub.get_tv_policy(),
            [],
            "Asia/Shanghai",
            "csrf-tok",
            daily_plan=plan,
        ))
        self.assertIn("AI 自适应今日 10 分钟领学计划", html)
        self.assertIn("刷新今日计划", html)
        self.assertNotIn("\u00b7", html)
        self.assertNotIn("style=", html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("onclick=", html.lower())


if __name__ == "__main__":
    unittest.main()
