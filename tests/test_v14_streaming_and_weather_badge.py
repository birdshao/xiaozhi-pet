"""Tests for Phase 1 P0-D: streaming LLM -> sentence TTS, child voice, weather badge."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import importlib.util
import json
import os
import queue
import sys
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
import yaml
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.pet_learning import open_chat, policy  # noqa: E402
from services.pet_learning.api import create_app  # noqa: E402
from services.pet_learning.chat_provider import (  # noqa: E402
    ChatReply, FakeChatProvider, GlmProvider, ProviderError, TOOL_NAME,
)
from services.pet_learning.config import Settings  # noqa: E402
from services.pet_learning.db import connect  # noqa: E402
from services.pet_learning.memory_codec import Day, Growth, Memory, ParentSettings  # noqa: E402
from services.pet_learning.store import PetStore  # noqa: E402
from services.pet_learning.weather import OpenMeteoWeather, badge_from_payload  # noqa: E402
from services.pet_learning.xz_checklist import check_xiaozhi_config  # noqa: E402

GUARD_SPEC = importlib.util.spec_from_file_location(
    "v14_child_voice_guard_test",
    ROOT / "integrations" / "xiaozhi_server" / "child_voice_guard.py",
)
guard = importlib.util.module_from_spec(GUARD_SPEC)
assert GUARD_SPEC.loader
GUARD_SPEC.loader.exec_module(guard)

FAKE_KEY = "fake-glm-key-for-v14-tests-only.0000"
VOICE_TOKEN = "v14-voice-service-secret-never-deploy-0123456789"
DEVICE_TOKEN = "v14-device-token-secret-never-deploy-0123456789"
DEVICE_ID = "pet-v14-01"


def _sse_bytes(chunks: list[dict | str]) -> bytes:
    lines: list[str] = []
    for item in chunks:
        if isinstance(item, str):
            lines.append(f"data: {item}\n\n")
        else:
            lines.append("data: " + json.dumps(item, ensure_ascii=False) + "\n\n")
    return "".join(lines).encode("utf-8")


def _snapshot_payload(generation: int = 1) -> dict:
    mem = Memory(1, Day(20761, 1, 0, 0, 0, 0, 0, 0), Day(), Growth(0, 0, 0, 1, 0), (), ())
    return {
        "schema_version": "2.0",
        "generation": generation,
        "ledger_schema": 3,
        "fw_version": "pet-2026.12.09",
        "rtc_day": 20761,
        "pet": {"mode": "IDLE", "mood": "HAPPY", "interaction_count": 3, "active_page": 1, "quiet": False},
        "memory_b64": base64.b64encode(mem.encode()).decode(),
        "parent_settings_b64": base64.b64encode(ParentSettings().encode()).decode(),
        "parent_settings_rev": 1,
        "battery": {"pct": 85, "charging": False},
        "inventory": [],
        "sd_free_kib": 102400,
        "awaiting_confirm": [],
        "applied_commands": [],
    }


class GlmStreamProviderTests(unittest.TestCase):
    def _provider(self, handler, *, model: str = "glm-4.7-flash") -> GlmProvider:
        settings = Settings(glm_api_key=FAKE_KEY, glm_model=model)
        return GlmProvider(settings, transport=httpx.MockTransport(handler))

    def test_complete_stream_splits_sentences_with_min_len_and_flushes_tail(self):
        seen_body: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_body.append(json.loads(request.content))
            events = [
                {"choices": [{"delta": {"content": "哇！"}}]},
                {"choices": [{"delta": {"content": "星星是很远的太阳。"}}]},
                {"choices": [{"delta": {"content": "它们自己会发光！"}}]},
                {"choices": [{"delta": {"content": "真好看"}, "finish_reason": "stop"}]},
                "[DONE]",
            ]
            return httpx.Response(200, content=_sse_bytes(events),
                                  headers={"content-type": "text/event-stream"})

        p = self._provider(handler, model="glm-4-flash")
        replies = list(p.complete_stream("SYS", "为什么有星星", []))
        self.assertTrue(seen_body[0]["stream"])
        # "哇！" is only 2 chars (< 6), so it merges with the first full sentence instead of fragmenting.
        self.assertEqual([r.text for r in replies], [
            "哇！星星是很远的太阳。",
            "它们自己会发光！",
            "真好看",
        ])

    def test_complete_stream_tool_calls_never_emits_partial_text(self):
        def handler(request: httpx.Request) -> httpx.Response:
            events = [
                {"choices": [{"delta": {"content": "好呀"}}]},
                {"choices": [{"delta": {"tool_calls": [
                    {"index": 0, "function": {"name": TOOL_NAME, "arguments": '{"act'}}
                ]}}]},
                {"choices": [{"delta": {"tool_calls": [
                    {"index": 0, "function": {"arguments": 'ion": "OPEN_GAME"}'}}
                ]}, "finish_reason": "tool_calls"}]},
                "[DONE]",
            ]
            return httpx.Response(200, content=_sse_bytes(events),
                                  headers={"content-type": "text/event-stream"})

        p = self._provider(handler, model="glm-4-flash")
        replies = list(p.complete_stream("SYS", "玩游戏", []))
        self.assertEqual(replies, [ChatReply(tool_action="OPEN_GAME")])

    def test_complete_stream_sensitive_finish_reason(self):
        def handler(request: httpx.Request) -> httpx.Response:
            events = [
                {"choices": [{"delta": {"content": "嗯"}, "finish_reason": "sensitive"}]},
                "[DONE]",
            ]
            return httpx.Response(200, content=_sse_bytes(events),
                                  headers={"content-type": "text/event-stream"})

        p = self._provider(handler, model="glm-4-flash")
        replies = list(p.complete_stream("SYS", "问一个问题", []))
        self.assertEqual(replies, [ChatReply(filtered="output")])

    def test_complete_stream_429_falls_back_to_glm_4_flash(self):
        seen_models: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            seen_models.append(payload["model"])
            self.assertTrue(payload["stream"])
            if payload["model"] == "glm-4.7-flash":
                return httpx.Response(429, json={"error": {"code": "1305", "message": "busy"}})
            self.assertNotIn("thinking", payload)
            events = [
                {"choices": [{"delta": {"content": "月亮绕着地球转哦。"}, "finish_reason": "stop"}]},
                "[DONE]",
            ]
            return httpx.Response(200, content=_sse_bytes(events),
                                  headers={"content-type": "text/event-stream"})

        p = self._provider(handler, model="glm-4.7-flash")
        replies = list(p.complete_stream("SYS", "月亮为什么会动", []))
        self.assertEqual(seen_models, ["glm-4.7-flash", "glm-4-flash"])
        self.assertEqual([r.text for r in replies], ["月亮绕着地球转哦。"])

    def test_complete_stream_enforces_wall_clock_timeout(self):
        class StallStream(httpx.SyncByteStream):
            def __iter__(self):
                yield _sse_bytes([{"choices": [{"delta": {"content": "第一句太阳公公出来了。"}}]}])
                time.sleep(2.0)
                yield _sse_bytes([{"choices": [{"delta": {"content": "迟到的第二句。"}, "finish_reason": "stop"}]}])

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=StallStream(),
                                  headers={"content-type": "text/event-stream"})

        with patch("services.pet_learning.chat_provider.TOTAL_TIMEOUT_S", 0.35):
            started = time.monotonic()
            gen = self._provider(handler, model="glm-4-flash").complete_stream("SYS", "太阳", [])
            first = next(gen)
            self.assertEqual(first.text, "第一句太阳公公出来了。")
            with self.assertRaises(ProviderError) as caught:
                next(gen)
            elapsed = time.monotonic() - started
        self.assertEqual(caught.exception.kind, "timeout")
        self.assertLess(elapsed, 1.2)


class OpenChatStreamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "pet.db"
        self.store = PetStore(str(self.db_path))
        self.store.enroll_device(DEVICE_ID, DEVICE_TOKEN)
        self.now = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
        self.settings = Settings(database=str(self.db_path), voice_token=VOICE_TOKEN, timezone="Asia/Shanghai")
        self.fake = FakeChatProvider()
        self.oc = open_chat.OpenChat(str(self.db_path), self.settings, lambda: self.fake,
                                     clock=lambda: self.now)
        with connect(str(self.db_path)) as db:
            policy.update(db, DEVICE_ID, base_rev=0, changes={}, open_chat=True,
                          llm_actions=list(policy.DEFAULT_LLM_ACTIONS), now=int(self.now), ip="127.0.0.1")
            db.commit()

    def _outcomes(self) -> list[str]:
        with connect(str(self.db_path)) as db:
            rows = db.execute("SELECT outcome FROM open_chat_outcomes WHERE device_id=? ORDER BY rowid",
                              (DEVICE_ID,)).fetchall()
        return [r[0] for r in rows]

    def test_answer_stream_validates_sentences_and_records_full_history(self):
        self.fake.script(ChatReply(text="星星是很远很远的太阳。它们在夜空里眨眼睛！"))
        items = list(self.oc.answer_stream(DEVICE_ID, "天上为什么有星星", lambda: None, lambda: "笑话"))
        self.assertEqual([i["tts_text"] for i in items], [
            "星星是很远很远的太阳。",
            "它们在夜空里眨眼睛！",
        ])
        self.assertTrue(all(i["kind"] == "open_chat" and i["reason"] == "open_chat" for i in items))
        self.assertEqual(self._outcomes(), ["ok"])
        self.assertEqual(
            self.oc._history.get(DEVICE_ID),
            (("天上为什么有星星", "星星是很远很远的太阳。它们在夜空里眨眼睛！"),),
        )

    def test_answer_stream_blocks_first_chunk_with_fallback(self):
        self.fake.script([ChatReply(text="你家住在哪里呀？"), ChatReply(text="告诉我吧。")])
        items = list(self.oc.answer_stream(DEVICE_ID, "你今天开心吗", lambda: None, lambda: "笑话"))
        self.assertEqual(items, [open_chat.reply("fallback", open_chat.BLOCKED, "open_chat_output_blocked")])
        self.assertEqual(self._outcomes(), ["block"])
        self.assertEqual(self.oc._history.get(DEVICE_ID), ())

    def test_answer_stream_stops_immediately_when_later_chunk_blocked(self):
        self.fake.script([
            ChatReply(text="小兔子最爱吃胡萝卜。"),
            ChatReply(text="这是我们的秘密，别告诉妈妈哦。"),
            ChatReply(text="第三句不该出现。"),
        ])
        items = list(self.oc.answer_stream(DEVICE_ID, "小兔子爱吃什么", lambda: None, lambda: "笑话"))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["tts_text"], "小兔子最爱吃胡萝卜。")
        self.assertEqual(self._outcomes(), ["block"])
        self.assertEqual(self.oc._history.get(DEVICE_ID), ())

    def test_answer_stream_falls_back_to_complete_for_legacy_provider(self):
        class LegacyOnlyProvider:
            configured = True

            def complete(self, system, user, tools, history=()):
                return ChatReply(text="长颈鹿的脖子很长哦。")

        oc = open_chat.OpenChat(str(self.db_path), self.settings, lambda: LegacyOnlyProvider(),
                                clock=lambda: self.now)
        items = list(oc.answer_stream(DEVICE_ID, "长颈鹿长什么样", lambda: None, lambda: "笑话"))
        self.assertEqual([i["tts_text"] for i in items], ["长颈鹿的脖子很长哦。"])


class VoiceStreamEndpointAndGuardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "pet.sqlite3"
        self.settings = Settings(database=str(self.db_path), voice_token=VOICE_TOKEN, timezone="Asia/Shanghai")
        self.app = create_app(self.db_path, settings=self.settings)
        self.app.state.pet_store.enroll_device(DEVICE_ID, DEVICE_TOKEN)
        self.provider = FakeChatProvider()
        self.app.state.chat_provider = self.provider
        now = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
        self.app.state.voice_turns.clock = lambda: now
        self.app.state.voice_turns.open_chat.clock = lambda: now
        with connect(str(self.db_path)) as db:
            policy.update(db, DEVICE_ID, base_rev=0, changes={}, open_chat=True,
                          llm_actions=list(policy.DEFAULT_LLM_ACTIONS), now=int(now), ip="127.0.0.1")
            db.commit()

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def test_stream_endpoint_signs_every_ndjson_line_with_hmac(self):
        self.provider.script(ChatReply(text="大象有长长的鼻子。它喜欢用鼻子喝水！"))
        turn_id = "v14turnid1234567"
        with TestClient(self.app, client=("127.0.0.1", 5000)) as client:
            resp = client.post(
                f"/v1/voice/{DEVICE_ID}/turn/stream",
                headers={"Authorization": f"Bearer {VOICE_TOKEN}"},
                json={"text": "大象有什么本领", "turn_id": turn_id},
            )
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.headers["content-type"].startswith("application/x-ndjson"))
            lines = [line for line in resp.text.splitlines() if line.strip()]
            self.assertEqual(len(lines), 2)
            texts: list[str] = []
            for line in lines:
                env = json.loads(line)
                payload = env["payload"]
                sig = env["sig"]
                canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                expected = hmac.new(
                    VOICE_TOKEN.encode("utf-8"),
                    turn_id.encode("ascii") + b"\n" + canonical,
                    hashlib.sha256,
                ).hexdigest()
                self.assertTrue(hmac.compare_digest(expected, sig))
                texts.append(payload["tts_text"])
            self.assertEqual(texts, ["大象有长长的鼻子。", "它喜欢用鼻子喝水！"])

            # Forwarding header is still rejected with 403 just like /turn.
            bad_peer = client.post(
                f"/v1/voice/{DEVICE_ID}/turn/stream",
                headers={"Authorization": f"Bearer {VOICE_TOKEN}", "X-Forwarded-For": "1.2.3.4"},
                json={"text": "几点了", "turn_id": turn_id},
            )
            self.assertEqual(bad_peer.status_code, 403)

    async def test_guard_streams_sentences_into_same_sentence_id_and_falls_back_on_404(self):
        self.provider.script(ChatReply(text="第一句云朵是小水滴变的。第二句风一吹它就飘起来！"))

        class FakeWebSocket:
            def __init__(self):
                self.sent = []

            async def send(self, data):
                self.sent.append(json.loads(data) if isinstance(data, str) else data)

        class FakeTTS:
            def __init__(self):
                self.tts_text_queue = queue.Queue()
                self.sentences = []

            def tts_one_sentence(self, conn, content_type, content_detail=None):
                self.sentences.append((conn.sentence_id, content_type, content_detail))

        class FakeConn:
            device_id = "physical-board-01"
            session_id = "session-v14"
            sentence_id = None
            close_after_chat = False
            client_is_speaking = False
            client_abort = False
            child_guard_turn = 1

            def __init__(self):
                self.websocket = FakeWebSocket()
                self.tts = FakeTTS()

            def clearSpeakStatus(self):
                self.client_is_speaking = False

        dto_mod = types.ModuleType("core.providers.tts.dto.dto")

        class SentenceType:
            FIRST = "FIRST"
            MIDDLE = "MIDDLE"
            LAST = "LAST"

        class ContentType:
            TEXT = "TEXT"
            ACTION = "ACTION"

        class TTSMessageDTO:
            def __init__(self, sentence_id, sentence_type, content_type, content_detail=None):
                self.sentence_id = sentence_id
                self.sentence_type = sentence_type
                self.content_type = content_type
                self.content_detail = content_detail

        dto_mod.SentenceType = SentenceType
        dto_mod.ContentType = ContentType
        dto_mod.TTSMessageDTO = TTSMessageDTO

        send_mod = types.ModuleType("core.handle.sendAudioHandle")

        async def send_tts_message(conn, state, text=None):
            await conn.websocket.send(json.dumps({"type": "tts", "state": state, "session_id": conn.session_id}))

        send_mod.send_tts_message = send_tts_message

        modules = {
            "core": types.ModuleType("core"),
            "core.handle": types.ModuleType("core.handle"),
            "core.handle.sendAudioHandle": send_mod,
            "core.providers": types.ModuleType("core.providers"),
            "core.providers.tts": types.ModuleType("core.providers.tts"),
            "core.providers.tts.dto": types.ModuleType("core.providers.tts.dto"),
            "core.providers.tts.dto.dto": dto_mod,
        }
        env = {
            "KID_PET_CHILD_MODE": "1",
            "KID_PET_UPSTREAM_DEVICE_ID": "physical-board-01",
            "KID_PET_BUSINESS_DEVICE_ID": DEVICE_ID,
            "KID_PET_VOICE_TOKEN": VOICE_TOKEN,
            "KID_PET_API_URL": "http://127.0.0.1:8765",
        }
        conn = FakeConn()
        with patch.dict(sys.modules, modules), patch.dict(os.environ, env):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app, client=("127.0.0.1", 5000)),
                base_url="http://127.0.0.1:8765",
            ) as client:
                handled = await guard._handle_stream_turn(conn, "云朵是什么变的", 1, client)
                self.assertTrue(handled)

        self.assertEqual(conn.websocket.sent, [{"type": "tts", "state": "start", "session_id": "session-v14"}])
        self.assertEqual(len(conn.tts.sentences), 2)
        sid_1, ct_1, text_1 = conn.tts.sentences[0]
        sid_2, ct_2, text_2 = conn.tts.sentences[1]
        self.assertEqual(sid_1, sid_2)
        self.assertEqual((ct_1, ct_2), ("TEXT", "TEXT"))
        self.assertEqual([text_1, text_2], ["第一句云朵是小水滴变的。", "第二句风一吹它就飘起来！"])
        queued = []
        while not conn.tts.tts_text_queue.empty():
            queued.append(conn.tts.tts_text_queue.get_nowait())
        self.assertEqual([m.sentence_type for m in queued], ["FIRST", "LAST"])
        self.assertEqual([m.sentence_id for m in queued], [sid_1, sid_1])

        # 404 on older server -> returns False so handle_child_guard falls back to /turn.
        conn_404 = FakeConn()
        with patch.dict(sys.modules, modules), patch.dict(os.environ, env):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda req: httpx.Response(404)),
            ) as client_404:
                self.assertFalse(await guard._handle_stream_turn(conn_404, "几点了", 1, client_404))

        # Tampered signature on chunk 2: sentence 1 plays, tampered sentence 2 is dropped, LAST still sent.
        def tampered_second(request: httpx.Request) -> httpx.Response:
            tid = json.loads(request.content)["turn_id"]
            p1 = {"kind": "open_chat", "tts_text": "安全的第一句。", "action": None, "reason": "open_chat"}
            p2 = {"kind": "open_chat", "tts_text": "被篡改的第二句。", "action": None, "reason": "open_chat"}
            c1 = json.dumps(p1, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            s1 = hmac.new(VOICE_TOKEN.encode("utf-8"), tid.encode("ascii") + b"\n" + c1, hashlib.sha256).hexdigest()
            ndjson = (
                json.dumps({"payload": p1, "sig": s1}, ensure_ascii=False) + "\n"
                + json.dumps({"payload": p2, "sig": "0" * 64}, ensure_ascii=False) + "\n"
            )
            return httpx.Response(200, content=ndjson.encode("utf-8"),
                                  headers={"content-type": "application/x-ndjson"})

        conn_tamper = FakeConn()
        with patch.dict(sys.modules, modules), patch.dict(os.environ, env):
            async with httpx.AsyncClient(transport=httpx.MockTransport(tampered_second)) as client_t:
                self.assertTrue(await guard._handle_stream_turn(conn_tamper, "测试", 1, client_t))
        self.assertEqual([s[2] for s in conn_tamper.tts.sentences], ["安全的第一句。"])
        queued_t = []
        while not conn_tamper.tts.tts_text_queue.empty():
            queued_t.append(conn_tamper.tts.tts_text_queue.get_nowait())
        self.assertEqual([m.sentence_type for m in queued_t], ["FIRST", "LAST"])


class WeatherBadgeAndSyncTests(unittest.TestCase):
    def test_badge_icon_mapping_all_five_categories(self):
        cases = [
            (0, 22.4, 1, 22),   # sun
            (1, 15.6, 1, 16),   # mostly clear -> sun
            (2, 18.0, 2, 18),   # cloud
            (45, 14.0, 2, 14),  # fog -> cloud/fog
            (61, 5.0, 3, 5),    # rain overrides cold
            (95, 25.0, 3, 25),  # storm -> rain/storm
            (73, -2.2, 4, -2),  # snow overrides cold
            (0, 8.0, 5, 8),     # cold <= 8C when sunny
            (3, 4.4, 5, 4),     # cold <= 8C when cloudy
        ]
        for code, temp, expected_icon, expected_temp in cases:
            payload = {"current": {"weather_code": code, "temperature_2m": temp}}
            self.assertEqual(
                badge_from_payload(payload),
                {"icon": expected_icon, "temp_c": expected_temp},
                (code, temp),
            )

    def test_badge_is_non_blocking_and_populates_next_sync_response(self):
        fetched = threading.Event()
        calls = 0

        def slow_weather(req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            time.sleep(0.08)
            fetched.set()
            return httpx.Response(200, json={
                "current": {"temperature_2m": 21.2, "weather_code": 0},
                "daily": {
                    "weather_code": [0, 2],
                    "temperature_2m_max": [24.0, 22.0],
                    "temperature_2m_min": [14.0, 13.0],
                },
            })

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.sqlite3"
            settings = Settings(database=str(db_path), voice_token=VOICE_TOKEN)
            app = create_app(db_path, settings=settings)
            app.state.pet_store.enroll_device(DEVICE_ID, DEVICE_TOKEN)
            now = [1_793_600_000.0]
            app.state.state_sync.clock = lambda: now[0]
            app.state.voice_turns.weather = OpenMeteoWeather(
                settings,
                clock=lambda: now[0],
                transport=httpx.MockTransport(slow_weather),
            )
            with TestClient(app, client=("127.0.0.1", 5000)) as client:
                t0 = time.monotonic()
                r1 = client.put(
                    f"/v1/devices/{DEVICE_ID}/state",
                    headers={"Authorization": f"Bearer {DEVICE_TOKEN}"},
                    json=_snapshot_payload(generation=1),
                )
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                self.assertEqual(r1.status_code, 200)
                # Cold cache: returns immediately without waiting for network, omits "weather".
                self.assertNotIn("weather", r1.json())
                self.assertLess(elapsed_ms, 70.0)

                self.assertTrue(fetched.wait(2.0))
                # Wait briefly for worker to store cache after setting event.
                deadline = time.monotonic() + 1.0
                while app.state.voice_turns.weather.badge() is None and time.monotonic() < deadline:
                    time.sleep(0.01)

                now[0] += 15.0
                r2 = client.put(
                    f"/v1/devices/{DEVICE_ID}/state",
                    headers={"Authorization": f"Bearer {DEVICE_TOKEN}"},
                    json=_snapshot_payload(generation=2),
                )
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(r2.json()["weather"], {"icon": 1, "temp_c": 21})
                self.assertEqual(calls, 1)


class ChildConfigEdgeTTSTests(unittest.TestCase):
    def test_child_config_sets_xiaoyi_voice_and_passes_checklist(self):
        cfg = yaml.safe_load((ROOT / "deploy" / "xiaozhi" / "child.config.yaml").read_text(encoding="utf-8"))
        edge = cfg["TTS"]["EdgeTTS"]
        self.assertEqual(edge["type"], "edge")
        self.assertEqual(edge["voice"], "zh-CN-XiaoyiNeural")
        self.assertEqual(edge["output_dir"], "tmp/")
        cfg["server"]["auth_key"] = "a" * 40
        cfg["server"]["websocket"] = "wss://pet.myhome.cn:8443/xiaozhi/v1/"
        self.assertEqual(check_xiaozhi_config(cfg), [])


if __name__ == "__main__":
    unittest.main()
