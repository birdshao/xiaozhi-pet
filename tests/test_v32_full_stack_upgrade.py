"""V32 Full-Stack Upgrade tests: per-board OTA, mic arbitration, V32 Agent tools,
native-audio emotion/agent bridge, vision treasure bridge, and mobile-first PWA console."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from integrations.xiaozhi_server import child_voice_guard
from test_v15_panel_v2 import PanelV2Base


class _FakeClock:
    def __init__(self, now: float = 1_767_300_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class _FakeRouter:
    configured = True
    fast_model = "gemini-4-hydrogen"
    tts_model = "gemini-3.8-flash-tts"

    def __init__(self) -> None:
        self.native_resp: dict = {}
        self.tool_resp: dict = {}

    def try_consume(self, bucket: str) -> bool:
        return True

    def _post_model(self, model: str, method: str, payload: dict, timeout: float) -> dict:
        return self.native_resp

    def generate_with_tools(self, system: str, text: str, tools: list, timeout: float = 10.0, bucket: str = "agent") -> dict:
        return self.tool_resp

    def quota_snapshot(self) -> list[dict]:
        return [{"bucket": "agent", "label": "Agent", "used": 1, "limit": 100, "remaining": 99}]


class TestV32PerBoardOta(unittest.TestCase):
    def test_resolve_ota_board_model_isolates_565_and_397(self) -> None:
        conn_397 = SimpleNamespace(device_id="aa:bb:cc:dd:ee:01", mcp_client=SimpleNamespace(has_tool=lambda n: False))
        self.assertEqual(child_voice_guard._resolve_ota_board_model(conn_397), "esp32-s3-epaper-3.97")

        conn_565_cam = SimpleNamespace(
            device_id="84:c7:bb:76:38:80",
            mcp_client=SimpleNamespace(has_tool=lambda n: n == "self_camera_take_photo"),
        )
        self.assertEqual(child_voice_guard._resolve_ota_board_model(conn_565_cam), "esp32-s3-audio-board")

        conn_mapped = SimpleNamespace(device_id="84:c7:bb:76:38:80", mcp_client=None)
        with patch.dict(os.environ, {"PET_OTA_BOARD_MAP": "84:c7:bb:76:38:80=esp32-s3-audio-board"}):
            self.assertEqual(child_voice_guard._resolve_ota_board_model(conn_mapped), "esp32-s3-audio-board")


class TestV32HubAndPwa(PanelV2Base):
    def setUp(self) -> None:
        super().setUp()
        self.signin()
        self.clock = _FakeClock()
        self.app.state.canonical_hub.clock = self.clock
        # Ensure voice token is set for Bearer-authenticated Hub & Vision calls
        self.voice_token = self.app.state.settings.voice_token or "v32-test-voice-token-0123456789abcdef0123456789abcdef"
        if not self.app.state.settings.voice_token:
            object.__setattr__(self.app.state.settings, "voice_token", self.voice_token)
        self.auth_hdr = {"Authorization": f"Bearer {self.voice_token}"}

    def tearDown(self) -> None:
        for t in threading.enumerate():
            if (t.name.startswith("memory-episode") or t.name.startswith("plan-")) and t.is_alive():
                t.join(timeout=2.0)
        super().tearDown()

    def test_mic_arbitration_and_health_endpoint(self) -> None:
        r1 = self.client.post("/v1/hub/mic-arbitrate", json={"terminal_id": "board_565", "speech_energy": 420}, headers=self.auth_hdr)
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["allow"])

        # Another terminal inside 4.5s window is denied
        r2 = self.client.post("/v1/hub/mic-arbitrate", json={"terminal_id": "tv-aris780d"}, headers=self.auth_hdr)
        self.assertFalse(r2.json()["allow"])
        self.assertEqual(r2.json()["reason"], "recent_claim")

        # After window expires & TV is speaking, board is denied
        self.clock.now += 6.0
        self.client.post("/v1/hub/presence", json={"terminal_id": "tv-aris780d", "foreground": True, "speaking": True}, headers=self.auth_hdr)
        r3 = self.client.post("/v1/hub/mic-arbitrate", json={"terminal_id": "board_565"}, headers=self.auth_hdr)
        self.assertFalse(r3.json()["allow"])
        self.assertEqual(r3.json()["reason"], "tv_speaking")

        rh = self.client.get("/v1/hub/health", headers=self.auth_hdr)
        self.assertEqual(rh.status_code, 200)
        self.assertTrue(rh.json()["ok"])
        self.assertIn("presence", rh.json())

    def test_v32_agent_tools_and_native_audio_bridge(self) -> None:
        fake_rt = _FakeRouter()
        self.app.state.gemini_router = fake_rt
        ag = self.app.state.agent_brain

        r_cast = ag._execute_tool("cast_to_tv", {"target": "gallery"}, actor="board_565")
        self.assertTrue(r_cast["ok"])
        self.assertEqual(r_cast["target"], "gallery")

        r_hunt = ag._execute_tool("start_board_treasure_hunt", {"mode": "color"}, actor="board_565")
        self.assertTrue(r_hunt["ok"])
        self.assertEqual(r_hunt["mode"], "color")

        fake_rt.native_resp = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "transcript": "把这本投到电视上看",
                            "emotion": "sleepy",
                            "pronunciation_score": 0,
                            "pronunciation_tip": "",
                            "reply": "好的呀",
                            "action_hint": "cast_to_tv",
                        }, ensure_ascii=False)
                    }]
                }
            }]
        }
        fake_rt.tool_resp = {
            "ok": True,
            "text": "",
            "function_calls": [{"name": "cast_to_tv", "args": {"target": "book", "reply_to_child": "已经帮你投到客厅大电视啦！"}}],
        }
        na = self.app.state.native_audio
        out = na.understand_audio_turn(b"RIFF" + b"\x00" * 200, "audio/wav", terminal_id="tv-aris780d", run_agent=True)
        self.assertTrue(out["ok"])
        self.assertEqual(out["tts_style"], "bedtime")
        self.assertEqual(len(out["executed_tools"]), 1)
        self.assertEqual(out["executed_tools"][0]["tool"], "cast_to_tv")
        self.assertIn("大电视", out["reply"])

    def test_vision_treasure_bridge(self) -> None:
        start = self.app.state.treasure_hunt.start_challenge("board_565")
        cid = start["challenge_id"]
        with patch.object(
            self.app.state.treasure_hunt,
            "verify_photo",
            return_value={
                "matched": True,
                "detected_item": "红苹果",
                "praise_spoken": "哇，找到甜甜的红苹果啦！",
                "stars_awarded": 2,
            },
        ):
            boundary = "----V32BOUNDARY"
            body = (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="question"\r\n\r\n[TREASURE:{cid}]\r\n'
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="cam.jpg"\r\n'
                f"Content-Type: image/jpeg\r\n\r\n"
            ).encode("utf-8") + b"\xff\xd8\xff\xe0FAKEJPEG" + f"\r\n--{boundary}--\r\n".encode("utf-8")
            resp = self.client.post(
                "/v1/vision/explain",
                content=body,
                headers={
                    **self.auth_hdr,
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "X-Pet-Device-Id": "board_565",
                },
            )
            self.assertEqual(resp.status_code, 200)
            js = resp.json()
            self.assertTrue(js["matched"])
            self.assertTrue(js["treasure"])
            self.assertIn("红苹果", js["text"])

    def test_parent_pwa_manifest_tabs_and_remote_actions(self) -> None:
        m = self.get("/parent/static/manifest.webmanifest")
        self.assertEqual(m.status_code, 200)
        self.assertEqual(m.json()["short_name"], "团团家长")

        ic = self.get("/parent/static/icon.svg")
        self.assertEqual(ic.status_code, 200)
        self.assertIn("<svg", ic.text)

        hub_res = self.get("/parent/hub")
        self.assertEqual(hub_res.status_code, 200)
        self.assertIn('data-hub-console="1"', hub_res.text)
        self.assertIn('data-hub-tab="studio"', hub_res.text)
        self.assertIn("manifest.webmanifest", hub_res.text)
        self.assertNotIn("unsafe-inline", hub_res.headers.get("Content-Security-Policy", ""))

        rem = self.post("/parent/hub/remote", {"key": "PAUSE"})
        self.assertEqual(rem.status_code, 303)

        tr = self.post("/parent/hub/board-treasure", {"mode": "color"})
        self.assertEqual(tr.status_code, 303)


if __name__ == "__main__":
    unittest.main()
