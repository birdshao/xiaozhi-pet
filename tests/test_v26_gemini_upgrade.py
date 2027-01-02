"""V26 Gemini Interactions API upgrade tests (100% offline via MockTransport)."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.pet_learning.ai_insights import AiInsightsService  # noqa: E402
from services.pet_learning.chat_provider import (  # noqa: E402
    ChatReply,
    FallbackChatProvider,
    GeminiInteractionsProvider,
    GlmProvider,
    ProviderError,
    from_settings,
    parse_gemini_interaction,
    resolve_gemini_interactions_url,
)
from services.pet_learning.config import Settings  # noqa: E402
from services.pet_learning.open_chat import tool_schema  # noqa: E402
from integrations.xiaozhi_server import child_voice_guard as guard  # noqa: E402


class _FakeClock:
    def __init__(self, now: float = 1700000000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class GeminiProviderTests(unittest.TestCase):
    def test_resolve_endpoint_url(self) -> None:
        self.assertEqual(
            resolve_gemini_interactions_url(""),
            "https://generativelanguage.googleapis.com/v1beta/interactions",
        )
        self.assertEqual(
            resolve_gemini_interactions_url("http://192.168.1.189:8848"),
            "http://192.168.1.189:8848/v1beta/interactions",
        )
        self.assertEqual(
            resolve_gemini_interactions_url("http://192.168.1.189:8848/v1beta"),
            "http://192.168.1.189:8848/v1beta/interactions",
        )
        self.assertEqual(
            resolve_gemini_interactions_url("https://proxy.example.com/v1beta/interactions"),
            "https://proxy.example.com/v1beta/interactions",
        )

    def test_parse_steps_skips_thought_and_strips_markdown(self) -> None:
        data = {
            "id": "int_001",
            "steps": [
                {"type": "thought", "text": "内部思考不应播报"},
                {"type": "model_output", "content": [{"type": "text", "text": "**喵～**你好呀！"}]},
            ],
        }
        reply, iid = parse_gemini_interaction(data)
        self.assertEqual(iid, "int_001")
        self.assertEqual(reply.text, "喵～你好呀！")

    def test_parse_tool_json_fallback(self) -> None:
        data = {
            "id": "int_tool",
            "outputs": [{"type": "text", "text": '```json\n{"tool":"self_pet_request","action":"OPEN_READER"}\n```'}],
        }
        reply, _ = parse_gemini_interaction(data, allowed_actions={"OPEN_READER", "GO_HOME"})
        self.assertEqual(reply.tool_action, "OPEN_READER")

    def test_multiturn_previous_interaction_id_and_stateless_retry(self) -> None:
        seen: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            seen.append(body)
            self.assertEqual(request.headers.get("x-goog-api-key"), "AQ.test-key-1234567890")
            if body.get("previous_interaction_id") == "stale_1":
                return httpx.Response(404, json={"error": {"message": "not found"}})
            return httpx.Response(
                200,
                json={
                    "id": f"int_{len(seen)}",
                    "steps": [{"type": "model_output", "content": [{"type": "text", "text": "喵～记住了。"}]}],
                },
            )

        settings = Settings(gemini_api_key="AQ.test-key-1234567890", gemini_model="gemini-4-hydrogen")
        provider = GeminiInteractionsProvider(settings, transport=httpx.MockTransport(handler))
        r1 = provider.complete("sys", "你好", [], session_key="dev1")
        self.assertEqual(r1.text, "喵～记住了。")
        self.assertNotIn("previous_interaction_id", seen[0])

        provider.complete("sys", "刚才我说什么", [], session_key="dev1")
        self.assertEqual(seen[1].get("previous_interaction_id"), "int_1")

        # Force stale session id -> triggers stateless retry
        provider._save_session_id("dev1", "stale_1")
        r3 = provider.complete("sys", "重试一下", [], session_key="dev1")
        self.assertEqual(r3.text, "喵～记住了。")
        self.assertEqual(seen[2].get("previous_interaction_id"), "stale_1")
        self.assertNotIn("previous_interaction_id", seen[3])

    def test_vision_request_payload(self) -> None:
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured.update(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                200,
                json={"id": "vis_1", "outputs": [{"type": "text", "text": "这是一只可爱的小红苹果呀！"}]},
            )

        settings = Settings(gemini_api_key="AQ.test-key-1234567890", gemini_vision_enabled=True)
        provider = GeminiInteractionsProvider(settings, transport=httpx.MockTransport(handler))
        reply = provider.complete_vision("sys", "看看这是什么", "AAAA", mime_type="image/jpeg")
        self.assertEqual(reply.text, "这是一只可爱的小红苹果呀！")
        self.assertIsInstance(captured["input"], list)
        self.assertEqual(captured["input"][1]["type"], "image")
        self.assertEqual(captured["input"][1]["data"], "AAAA")

    def test_from_settings_keeps_glm_when_no_gemini_key(self) -> None:
        glm_only = Settings(glm_api_key="glm-key-1234567890abcdef")
        self.assertIsInstance(from_settings(glm_only), GlmProvider)

        both = Settings(
            gemini_api_key="AQ.test-key-1234567890",
            glm_api_key="glm-key-1234567890abcdef",
        )
        p = from_settings(both)
        self.assertIsInstance(p, FallbackChatProvider)
        self.assertTrue(p.configured)

    def test_fallback_breaker_trips_and_recovers(self) -> None:
        clock = _FakeClock()
        gem_calls = 0
        glm_calls = 0

        def gem_handler(request: httpx.Request) -> httpx.Response:
            nonlocal gem_calls
            gem_calls += 1
            return httpx.Response(503, json={"error": {"message": "down"}})

        def glm_handler(request: httpx.Request) -> httpx.Response:
            nonlocal glm_calls
            glm_calls += 1
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "GLM兜底回复。"}, "finish_reason": "stop"}]},
            )

        settings = Settings(
            gemini_api_key="AQ.test-key-1234567890",
            glm_api_key="glm-key-1234567890abcdef",
        )
        gem = GeminiInteractionsProvider(settings, transport=httpx.MockTransport(gem_handler), clock=clock)
        glm = GlmProvider(settings, transport=httpx.MockTransport(glm_handler))
        fb = FallbackChatProvider(gem, glm, clock=clock, cooldown_s=180.0, threshold=3)

        for _ in range(3):
            res = fb.complete("sys", "你好", tool_schema(["GO_HOME"]))
            self.assertEqual(res.text, "GLM兜底回复。")
        self.assertEqual(gem_calls, 3)
        self.assertEqual(glm_calls, 3)
        self.assertTrue(fb.engine_status()["breaker_open"])

        # While breaker open, Gemini is skipped completely
        res = fb.complete("sys", "你好", [])
        self.assertEqual(res.text, "GLM兜底回复。")
        self.assertEqual(gem_calls, 3)
        self.assertEqual(glm_calls, 4)

        fb.reset_breaker()
        self.assertFalse(fb.engine_status()["breaker_open"])


class ConfigValidationTests(unittest.TestCase):
    def test_gemini_base_url_validation(self) -> None:
        Settings(gemini_base_url="http://192.168.1.189:8848").validate()
        Settings(gemini_base_url="https://proxy.example.com").validate()
        with self.assertRaises(ValueError):
            Settings(gemini_base_url="http://public.example.com").validate()
        with self.assertRaises(ValueError):
            Settings(gemini_base_url="https://user:pass@proxy.example.com").validate()

    def test_key_not_in_repr(self) -> None:
        secret = "AQ.super-secret-key-9876543210"
        s = Settings(gemini_api_key=secret)
        p = GeminiInteractionsProvider(s)
        self.assertNotIn(secret, repr(s))
        self.assertNotIn(secret, repr(p))


class AiInsightsTests(unittest.TestCase):
    def test_daily_cache_hits_once(self) -> None:
        calls = 0

        class _Stub:
            configured = True

            def complete(self, system, user, tools):
                nonlocal calls
                calls += 1
                return ChatReply(text="本周宝宝进步真棒，下周可以多读绘本哦。")

        svc = AiInsightsService(lambda: _Stub())
        days = [{"books": 2, "games": 1, "cares": 3}]
        r1 = svc.get_weekly_insight("dev1", days, {}, "默认建议", async_refresh=False)
        r2 = svc.get_weekly_insight("dev1", days, {}, "默认建议", async_refresh=False)
        self.assertEqual(r1["source"], "gemini")
        self.assertEqual(r2["text"], r1["text"])
        self.assertEqual(calls, 1)


class VisionRouterAndGuardTests(unittest.TestCase):
    def test_vision_endpoint_auth_and_reply(self) -> None:
        from fastapi.testclient import TestClient
        from services.pet_learning.api import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "pet.sqlite3")
            vtok = "v" * 40
            settings = Settings(database=db, voice_token=vtok)
            app = create_app(db, settings=settings)

            class _VisionStub:
                configured = True

                def complete_vision(self, system, prompt, image_b64, mime_type="image/jpeg"):
                    return ChatReply(text="哇，我看到一个红彤彤的小苹果！")

            app.state.chat_provider = _VisionStub()
            client = TestClient(app)

            unauth = client.post("/v1/vision/explain", files={"file": ("a.jpg", b"\xff\xd8\xff\xd9", "image/jpeg")})
            self.assertEqual(unauth.status_code, 401)

            ok = client.post(
                "/v1/vision/explain",
                headers={"Authorization": f"Bearer {vtok}"},
                data={"question": "看看这是什么"},
                files={"file": ("a.jpg", b"\xff\xd8\xff\xd9", "image/jpeg")},
            )
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()["success"], True)
            self.assertIn("小苹果", ok.json()["text"])

            # Device bearer token with MAC in Device-Id (as sent by EspVideo::Explain)
            dtok = "d" * 40
            app.state.pet_store.enroll_device("tt-84c7bb763880-0001", dtok)
            mac_ok = client.post(
                "/v1/vision/explain",
                headers={"Authorization": f"Bearer {dtok}", "Device-Id": "84:c7:bb:76:38:80"},
                data={"question": "看看这是什么"},
                files={"file": ("a.jpg", b"\xff\xd8\xff\xd9", "image/jpeg")},
            )
            self.assertEqual(mac_ok.status_code, 200)
            self.assertIn("小苹果", mac_ok.json()["text"])

            bad_tok = client.post(
                "/v1/vision/explain",
                headers={"Authorization": f"Bearer {'x' * 40}", "Device-Id": "84:c7:bb:76:38:80"},
                files={"file": ("a.jpg", b"\xff\xd8\xff\xd9", "image/jpeg")},
            )
            self.assertEqual(bad_tok.status_code, 401)

            missing = client.post(
                "/v1/vision/explain",
                headers={"Authorization": f"Bearer {vtok}"},
                data={"question": "只有问题没图"},
                files={"other": ("a.txt", b"hi", "text/plain")},
            )
            self.assertEqual(missing.status_code, 400)

            too_big = client.post(
                "/v1/vision/explain",
                headers={"Authorization": f"Bearer {vtok}"},
                files={"file": ("big.jpg", b"\xff" * (512 * 1024 + 10), "image/jpeg")},
            )
            self.assertEqual(too_big.status_code, 413)

    def test_guard_multi_device_and_camera_explain(self) -> None:
        class _FakeMcp:
            def has_tool(self, name: str) -> bool:
                return name == "self_camera_take_photo"

        class _FakeConn:
            def __init__(self, dev_id: str) -> None:
                self.device_id = dev_id
                self.mcp_client = _FakeMcp()
                self.child_guard_turn = 1
                self.client_abort = False

        spoken: list[str] = []

        async def fake_call(conn, client, tool, args, timeout=18.0):
            self.assertEqual(tool, "self_camera_take_photo")
            return json.dumps({"success": True, "text": "这是一只小恐龙！"})

        async def fake_speak(conn, text, turn, **kwargs):
            spoken.append(text)

        env = {"KID_PET_UPSTREAM_DEVICE_ID": "aa:bb:cc:dd:ee:01, 84:C7:BB:76:38:80"}
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(guard, "_speak", fake_speak):
            self.assertTrue(guard._is_bound_upstream_device(_FakeConn("84:c7:bb:76:38:80")))
            self.assertTrue(guard._is_bound_upstream_device(_FakeConn("AA:BB:CC:DD:EE:01")))
            self.assertFalse(guard._is_bound_upstream_device(_FakeConn("11:22:33:44:55:66")))
            fake_mod = type("M", (), {"call_mcp_tool": fake_call})
            fake_pkg = type("P", (), {"mcp_handler": fake_mod})
            with mock.patch.dict(sys.modules, {
                "core": type("C", (), {})(),
                "core.providers": type("CP", (), {})(),
                "core.providers.tools": type("CPT", (), {})(),
                "core.providers.tools.device_mcp": fake_pkg,
                "core.providers.tools.device_mcp.mcp_handler": fake_mod,
            }):
                handled = asyncio.run(guard._try_handle_camera_explain(_FakeConn("84:c7:bb:76:38:80"), "团团看看这是什么", 1))
                self.assertTrue(handled)
                self.assertEqual(spoken, ["这是一只小恐龙！"])


if __name__ == "__main__":
    unittest.main()
