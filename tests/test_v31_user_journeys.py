"""Real user-perspective end-to-end journey tests for V31 (Parent + Child + Dual-Screen)."""
from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from services.pet_learning.adaptive_plan import ALLOWED_STEP_ACTIONS
from services.pet_learning.agent_brain import _fallback_parse_parent_nl
from services.pet_learning.book_pipeline import (
    MAX_TTS_PAGE_PCM_BYTES,
    _image_bytes_to_frames,
    trim_pcm_with_fade,
)
from services.pet_learning.open_chat import OpenChat
from services.pet_learning.progressive_studio import _make_fallback_cover_jpg
from tools import kpb2
from test_v15_panel_v2 import PanelV2Base


class _RecordingProvider:
    configured = True

    def __init__(self) -> None:
        self.last_system = ""

    def complete(self, system: str, user: str, tools: list, history=(), **kwargs):
        from services.pet_learning.chat_provider import ChatReply
        self.last_system = system
        return ChatReply(text="好呀，团团记得周末要去动物园看大熊猫呢！")


class V31UserJourneysTest(PanelV2Base):
    def setUp(self) -> None:
        super().setUp()
        self.signin()

    def tearDown(self) -> None:
        for t in threading.enumerate():
            if (t.name.startswith("memory-episode") or t.name.startswith("plan-")) and t.is_alive():
                t.join(timeout=2.0)
        super().tearDown()

    def test_j1_parent_hub_cold_load_non_blocking_and_csp_clean(self) -> None:
        t0 = time.monotonic()
        res = self.get("/parent/hub")
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        self.assertEqual(res.status_code, 200)
        self.assertLess(elapsed_ms, 800.0, f"/parent/hub blocked for {elapsed_ms:.1f}ms")
        html = res.text
        self.assertIn("AI 自适应今日 10 分钟领学计划", html)
        self.assertIn("AI 插画有声绘本工坊", html)
        self.assertIn("团团记住的事", html)
        self.assertIn("家长一句话控场", html)
        self.assertIn('<details class="card fold">', html)
        main_html = html.split('<main class="main">', 1)[1] if '<main class="main">' in html else html
        self.assertNotIn("\u00b7", main_html)
        self.assertNotIn("<script>", main_html.lower())
        self.assertNotIn("style=", html)
        self.assertNotIn("onclick=", html.lower())
        csp = res.headers.get("Content-Security-Policy", "")
        self.assertNotIn("unsafe-inline", csp)

    def test_j2_parent_nl_apply_visible_and_rollback(self) -> None:
        initial_limit = self.app.state.canonical_hub.get_tv_policy()["session_limit_min"]
        res = self.post("/parent/hub/nl", {"instruction": "单次限制25分钟，每晚20:30睡，周末去动物园"})
        self.assertEqual(res.status_code, 303)
        self.assertEqual(self.app.state.canonical_hub.get_tv_policy()["session_limit_min"], 25)
        hub_html = self.get("/parent/hub").text
        self.assertIn("动物园", hub_html)
        audits = self.app.state.agent_brain.list_parent_nl_audit(limit=5)
        self.assertEqual(len(audits), 1)
        rb = self.post(f"/parent/hub/nl/{audits[0]['id']}/rollback")
        self.assertEqual(rb.status_code, 303)
        self.assertEqual(self.app.state.canonical_hub.get_tv_policy()["session_limit_min"], initial_limit)

    def test_j3_memory_crud_and_board_open_chat_injection(self) -> None:
        add = self.post("/parent/hub/memory/add", {
            "category": "parent_note",
            "content": "周六去动物园看大熊猫",
            "pinned": "1",
        })
        self.assertEqual(add.status_code, 303)
        cards = self.app.state.memory_store.list_cards()
        self.assertEqual(len(cards), 1)
        cid = cards[0]["id"]

        # Verify the REAL wired 5.65" board OpenChat receives this pinned parent memory!
        oc = self.app.state.voice_turns.open_chat
        sys_text = oc._inject_episodes("基础人设", "周末去哪里玩")
        self.assertIn("大熊猫", sys_text)

        pin = self.post(f"/parent/hub/memory/{cid}/pin")
        self.assertEqual(pin.status_code, 303)
        self.assertFalse(self.app.state.memory_store.list_cards()[0]["pinned"])
        dele = self.post(f"/parent/hub/memory/{cid}/delete")
        self.assertEqual(dele.status_code, 303)
        self.assertEqual(len(self.app.state.memory_store.list_cards()), 0)

    def test_j4_parent_progressive_book_and_gallery_to_book(self) -> None:
        jpg = _make_fallback_cover_jpg("彩虹猫", "测试", 1)
        saved = self.app.state.canonical_hub.save_gallery_item("tv-draw", "彩虹猫", "真好看", jpg, "image/jpeg")
        r1 = self.post("/parent/hub/progressive-book", {
            "topic": "小猫看星星",
            "protagonist": "团团",
            "page_count": "2",
            "auto_push_board": "1",
        })
        self.assertEqual(r1.status_code, 303)
        r2 = self.post(f"/parent/hub/gallery/{saved['item_id']}/to-book", {"title": "彩虹猫"})
        self.assertEqual(r2.status_code, 303)
        items = self.app.state.progressive_studio.list_books(limit=10)
        self.assertGreaterEqual(len(items), 2)

    def test_j5_all_daily_plan_actions_launchable_from_parent_hub(self) -> None:
        for action in sorted(ALLOWED_STEP_ACTIONS):
            r = self.post("/parent/hub/launch", {"action": action})
            self.assertEqual(r.status_code, 303, f"launch rejected {action}: {r.status_code}")

    def test_j6_audio_12s_no_cut_and_smooth_fade_out(self) -> None:
        from array import array
        import math

        sr = kpb2.SAMPLE_RATE
        # 9s tone must pass through completely uncut.
        pcm_9s = array("h", [int(12000 * math.sin(2 * math.pi * 440 * i / sr)) for i in range(sr * 9)]).tobytes()
        kept = trim_pcm_with_fade(pcm_9s, MAX_TTS_PAGE_PCM_BYTES)
        self.assertEqual(len(kept), len(pcm_9s))

        # 15s tone must cap at 12s and smoothly fade tail near zero.
        pcm_15s = array("h", [int(18000 * math.sin(2 * math.pi * 440 * i / sr)) for i in range(sr * 15)]).tobytes()
        capped = trim_pcm_with_fade(pcm_15s, MAX_TTS_PAGE_PCM_BYTES)
        self.assertEqual(len(capped), MAX_TTS_PAGE_PCM_BYTES)
        tail = array("h")
        tail.frombytes(capped[-96:])  # last 2 ms
        tail_rms = math.sqrt(sum(s * s for s in tail) / len(tail))
        self.assertLess(tail_rms, 500.0)
        self.assertEqual(abs(tail[-1]), 0)

    def test_j7_eink_16_9_fills_screen_and_uses_dithered_4grey(self) -> None:
        import io
        from PIL import Image

        img = Image.new("RGB", (960, 540))
        px = img.load()
        for y in range(540):
            for x in range(960):
                val = int((x * 0.6 + y * 0.4) * 255 / 960)
                px[x, y] = (val, int(val * 0.9), int(val * 0.8))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        mono, grey = _image_bytes_to_frames(buf.getvalue())
        self.assertEqual(len(mono), kpb2.MONO_BYTES)
        self.assertEqual(len(grey), kpb2.GREY_BYTES)
        levels = kpb2.unpack_grey(grey)
        counts = [levels.count(i) for i in range(4)]
        # All 4 grey stops should appear with real black/white range.
        for i, c in enumerate(counts):
            self.assertGreater(c, 5000, f"grey level {i} underrepresented: {counts}")
        # Top edge row must not be a solid blank white letterbox bar.
        top_row = levels[: kpb2.WIDTH]
        self.assertLess(top_row.count(3) / float(kpb2.WIDTH), 0.90)

    def test_j8_agent_empathy_reply_multitool_and_chinese_numerals(self) -> None:
        agent = self.app.state.agent_brain

        class _MockRouter:
            configured = True
            fast_model = "gemini-4-hydrogen"

            def generate_with_tools(self, system, user, declarations, **kwargs):
                return {
                    "ok": True,
                    "text": "",
                    "model": "mock",
                    "function_calls": [{
                        "name": "remember_fact",
                        "args": {
                            "category": "episode",
                            "content": "宝宝摔倒了膝盖好痛",
                            "reply_to_child": "呼呼痛痛飞走啦，团团抱抱你，快让爸爸妈妈看看膝盖哦！",
                        },
                    }],
                }

        orig_getter = agent._router_getter
        agent._router_getter = lambda: _MockRouter()
        try:
            turn = agent.run_child_turn("tv-aris780d", "我今天摔倒了膝盖好痛")
        finally:
            agent._router_getter = orig_getter
        self.assertTrue(turn["ok"])
        self.assertIn("抱抱", turn["reply"])
        self.assertNotIn("记在小脑袋里啦", turn["reply"])

        merged = agent._synthesize_tool_reply([
            {"tool": "trigger_pet_care", "ok": True, "care_kind": "FEED"},
            {"tool": "switch_tv_scene", "ok": True, "action": "OpenLogicMath"},
        ])
        self.assertIn("喂团团", merged)
        self.assertIn("数感逻辑", merged)

        fb = _fallback_parse_parent_nl("每天最多看半小时，晚上八点半准时睡觉")
        self.assertEqual(fb["policy_patch"].get("session_limit_min"), 30)
        self.assertEqual(fb["policy_patch"].get("quiet_start"), "20:30")

    def test_j9_parent_hub_delete_progressive_book(self) -> None:
        ps = self.app.state.progressive_studio
        man = ps.start_book("小猫种太阳", protagonist="团团", page_count=2, source_terminal="parent:test")
        bid = man["book_id"]
        # Mark generating explicitly to test auto-refresh banner safely.
        cur = ps.get_manifest(bid) or man
        cur["status"] = "generating"
        ps._write_manifest(bid, cur)
        hub_html = self.get("/parent/hub").text
        self.assertIn('data-auto-refresh="6"', hub_html)
        self.assertIn(f"/parent/hub/progressive-book/{bid}/delete", hub_html)

        del_res = self.post(f"/parent/hub/progressive-book/{bid}/delete")
        self.assertEqual(del_res.status_code, 303)
        self.assertIsNone(ps.get_manifest(bid))
        self.assertEqual(self.post(f"/parent/hub/progressive-book/{bid}/delete").status_code, 404)


if __name__ == "__main__":
    unittest.main()
