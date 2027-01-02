"""Tests for V31 Phase 1: GeminiModelRouter, DualMemoryStore, CrossTerminalAgent & /parent/hub."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.pet_learning.agent_brain import CrossTerminalAgent
from services.pet_learning.book_pipeline import BookPipeline
from services.pet_learning.canonical import CanonicalPetHub
from services.pet_learning.db import connect, migrate
from services.pet_learning.gemini_router import GeminiModelRouter
from services.pet_learning.memory_store import DualMemoryStore


class _DummySettings:
    gemini_api_key = "AQ.test_dummy_key_1234567890"
    gemini_base_url = "https://mock.local"
    gemini_model = "gemini-4-hydrogen"
    timezone = "Asia/Shanghai"


def _make_mock_transport(seen: list[str] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if seen is not None:
            seen.append(path)
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        if path.endswith(":embedContent"):
            txt = body["content"]["parts"][0]["text"]
            if any(k in txt for k in ("恐龙", "乐高", "积木")):
                vec = [1.0, 0.0, 0.0, 0.0]
            else:
                vec = [0.0, 1.0, 0.0, 0.0]
            return httpx.Response(200, json={"embedding": {"values": vec}})
        if "gemini-4-neon" in path:
            usr = body["contents"][0]["parts"][0]["text"]
            if "家长" in usr or "刷牙" in usr or "海洋馆" in usr:
                payload = {
                    "policy_patch": {"session_limit_min": 25, "quiet_start": "20:30", "ai_focus_mode": "habit"},
                    "pinned_memories": [{"category": "parent_note", "content": "周六去海洋馆", "pinned": True}],
                    "tv_action": None,
                    "summary": "已更新护眼与刷牙重点，并记住周六去海洋馆",
                }
            else:
                payload = {
                    "cards": [{"category": "interest", "content": "喜欢绿色乐高小恐龙"}],
                }
            return httpx.Response(200, json={
                "candidates": [{"content": {"parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}}],
            })
        # gemini-4-hydrogen tool calling (includes intentional duplicate to verify dedup)
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [
                {"text": "好呀，团团马上把绘本送到墨水屏！"},
                {"functionCall": {"name": "handoff_book_to_board", "args": {"book_query": "月亮"}}},
                {"functionCall": {"name": "handoff_book_to_board", "args": {"book_query": "月亮"}}},
            ]}}],
        })

    return httpx.MockTransport(handler)


class V31Phase1SmartBrainTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.db = self.base / "pet.db"
        migrate(self.db)
        self.seen: list[str] = []
        self.now_ts = datetime(2026, 12, 23, 21, 0, tzinfo=timezone(timedelta(hours=8))).timestamp()
        self.router = GeminiModelRouter(
            self.db,
            _DummySettings(),
            transport=_make_mock_transport(self.seen),
            clock=lambda: self.now_ts,
            daily_limits={"agent": 2, "neon": 5, "embed": 10, "image": 2, "tts": 2, "audio": 2},
        )
        self.hub = CanonicalPetHub(self.db, self.base / "gallery", timezone="Asia/Shanghai", clock=lambda: self.now_ts)
        self.books = BookPipeline(self.db, self.base / "books", broker=self.hub.broker)
        self.mem = DualMemoryStore(self.db, lambda: self.router, timezone="Asia/Shanghai", retention_days=90, clock=lambda: self.now_ts)
        self.agent = CrossTerminalAgent(
            self.db, self.hub, self.books, self.mem, lambda: self.router,
            timezone="Asia/Shanghai", clock=lambda: self.now_ts,
        )

    def tearDown(self) -> None:
        self.router.close()
        self._tmp.cleanup()

    def test_migration_015_tables_exist(self) -> None:
        with connect(self.db) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            self.assertTrue({"pet_memory_cards", "pet_memory_episodes", "gemini_daily_quota", "parent_nl_audit"}.issubset(tables))
            ver = db.execute("PRAGMA user_version").fetchone()[0]
            self.assertGreaterEqual(ver, 15)

    def test_router_quota_guard_and_tool_parsing(self) -> None:
        r1 = self.router.generate_with_tools("sys", "hi", [])
        r2 = self.router.generate_with_tools("sys", "hi", [])
        r3 = self.router.generate_with_tools("sys", "hi", [])
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["function_calls"][0]["name"], "handoff_book_to_board")
        self.assertTrue(r2["ok"])
        self.assertFalse(r3["ok"])
        self.assertEqual(r3["reason"], "quota_exhausted")
        snap = {row["bucket"]: row for row in self.router.quota_snapshot()}
        self.assertEqual(snap["agent"]["used"], 2)
        self.assertEqual(snap["agent"]["remaining"], 0)

    def test_dual_memory_vector_recall_distill_and_prune(self) -> None:
        self.mem.record_episode("tv", "chat", "今天用乐高拼了绿色小恐龙")
        self.mem.record_episode("board_565", "vision", "拍到了一只红色的苹果")
        recalled = self.mem.recall("恐龙积木在哪里", top_episodes=2)
        self.assertTrue(recalled["used_vector"])
        self.assertTrue(any("恐龙" in e["summary"] for e in recalled["episodes"]))
        self.assertEqual(recalled["episodes"][0]["mode"], "vector")

        # Insert an expired episode and ensure pruning cleans it
        with connect(self.db) as db:
            db.execute(
                "INSERT INTO pet_memory_episodes(id, terminal_id, kind, summary, embedding, created_at, expires_at) "
                "VALUES('ep_old', 'tv', 'chat', '很久以前的事', NULL, 100, 200)"
            )
        removed = self.mem.prune_expired(int(self.now_ts))
        self.assertEqual(removed, 1)

        distilled = self.mem.distill_recent_memories(self.hub.get_state())
        self.assertEqual(len(distilled), 1)
        self.assertIn("恐龙", distilled[0]["content"])

    def test_agent_tool_execution_guardian_and_parent_nl_rollback(self) -> None:
        # Insert a ready book so handoff_book_to_board finds it
        self.books.upsert_index([{
            "book_id": "demo_tts_moon",
            "title": "有声月亮晚安",
            "page_count": 2,
        }])
        with connect(self.db) as db:
            db.execute("UPDATE book_library_index SET kpb2_status='ready' WHERE book_id='demo_tts_moon'")
        turn = self.agent.run_child_turn("tv-aris780d", "把月亮绘本推给墨水屏吧")
        self.assertTrue(turn["ok"])
        self.assertEqual(turn["source"], "ct108_agent")
        self.assertEqual(len(turn["executed_tools"]), 1)
        self.assertEqual(turn["executed_tools"][0]["tool"], "handoff_book_to_board")
        self.assertEqual(turn["executed_tools"][0]["book_id"], "demo_tts_moon")

        # Guardian triggers bedtime inside 20:30-07:00 window (now is 21:00)
        self.hub.update_tv_policy({"quiet_start": "20:30", "quiet_end": "07:00", "session_limit_min": 20})
        self.hub.update_presence("tv-aris780d", {"scene": "BookReader", "foreground": True, "session_minutes": 25})
        taken = self.agent.evaluate_autonomy_tick(self.now_ts)
        self.assertEqual(len(taken), 1)
        self.assertEqual(taken[0]["rule"], "bedtime_quiet")
        # Cooldown prevents immediate duplicate firing
        self.assertEqual(self.agent.evaluate_autonomy_tick(self.now_ts + 60), [])

        # Parent NL apply & rollback
        res = self.agent.apply_parent_nl("这周重点练刷牙，单次限制25分钟，每晚20:30睡，周六去海洋馆")
        self.assertTrue(res["ok"])
        self.assertEqual(self.hub.get_tv_policy()["session_limit_min"], 25)
        self.assertTrue(any("海洋馆" in c["content"] for c in self.mem.list_cards()))
        rb = self.agent.rollback_parent_nl(res["audit_id"])
        self.assertTrue(rb["rolled_back"])
        self.assertEqual(self.hub.get_tv_policy()["session_limit_min"], 20)
        self.assertFalse(any("海洋馆" in c["content"] for c in self.mem.list_cards()))

    def test_panel_render_hygiene(self) -> None:
        from services.pet_learning.panel import render

        html = str(render.hub_page(
            self.hub.get_state(),
            self.hub.get_tv_policy(),
            [],
            "Asia/Shanghai",
            "csrf-tok",
            memory_cards=[{"id": "mc_1", "category_label": "家长备忘", "content": "周六去动物园", "source": "parent", "pinned": True}],
            quota_rows=self.router.quota_snapshot(),
            nl_audits=[{"id": "nl_1", "instruction": "重点练刷牙", "summary": "已生效", "rolled_back": False}],
        ))
        self.assertNotIn("\u00b7", html)
        self.assertNotIn("style=", html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("onclick=", html.lower())
        for rel in (
            "services/pet_learning/panel/views.py",
            "services/pet_learning/panel/static/panel.css",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("\u00b7", src, rel)


if __name__ == "__main__":
    unittest.main()
