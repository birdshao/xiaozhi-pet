"""V30.1 Unified Hub ("one pet, two screens") unit and integration tests."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from services.pet_learning.api import create_app
from services.pet_learning.canonical import CanonicalPetHub
from services.pet_learning.chat_provider import ChatReply
from services.pet_learning.config import Settings
from services.pet_learning.db import connect
from services.pet_learning.memory_codec import Day, Growth, Memory


class _Clock:
    def __init__(self, start: float = 1766450000.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class CanonicalHubTests(unittest.TestCase):
    def test_events_are_idempotent_and_unlock_stickers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "pet.sqlite3"
            clk = _Clock()
            hub = CanonicalPetHub(db, Path(tmp) / "gallery", clock=clk)

            r1 = hub.apply_event("tv-aris780d", "ev-1", "FEED", {"food": "小鱼"})
            self.assertFalse(r1["duplicate"])
            self.assertEqual(r1["state"]["total_feeds"], 1)
            self.assertEqual(r1["state"]["total_stars"], 1)
            self.assertIn(7, r1["state"]["sticker_ids"])  # first_feed
            rev = r1["state"]["revision"]

            r2 = hub.apply_event("tv-aris780d", "ev-1", "FEED", {"food": "小鱼"})
            self.assertTrue(r2["duplicate"])
            self.assertEqual(r2["state"]["total_feeds"], 1)
            self.assertEqual(r2["state"]["revision"], rev)

            r3 = hub.apply_event("tt-84c7bb763880-ed57", "ev-2", "OUTFIT_SET", {"head": 1})
            self.assertEqual(r3["state"]["outfit"]["head"], 1)
            self.assertGreater(r3["state"]["revision"], rev)
            self.assertIn("喂了小鱼", hub.recent_episodes_prompt())

    def test_legacy_hwm_delta_bridge_prevents_double_counting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.sqlite3"
            clk = _Clock()
            hub = CanonicalPetHub(db_path, Path(tmp) / "gallery", clock=clk)

            mem1 = Memory(today=Day(day=20261223, feeds=2), growth=Growth(books_finished=3, games_completed=1))
            with connect(db_path) as db:
                hub.absorb_legacy_snapshot(db, "tt-9c139eb13e18-cc77", mem1, [0], int(clk()))
            st1 = hub.get_state()
            self.assertEqual(st1["books_finished"], 3)
            self.assertEqual(st1["games_completed"], 1)
            self.assertEqual(st1["total_feeds"], 2)
            self.assertIn(0, st1["sticker_ids"])

            # Re-uploading identical legacy snapshot adds zero delta
            with connect(db_path) as db:
                hub.absorb_legacy_snapshot(db, "tt-9c139eb13e18-cc77", mem1, [0], int(clk()))
            st2 = hub.get_state()
            self.assertEqual(st2["books_finished"], 3)
            self.assertEqual(st2["total_feeds"], 2)

            # Incrementing only books by +1 adds exactly +1
            mem2 = Memory(today=Day(day=20261223, feeds=2), growth=Growth(books_finished=4, games_completed=1))
            with connect(db_path) as db:
                hub.absorb_legacy_snapshot(db, "tt-9c139eb13e18-cc77", mem2, [0, 5], int(clk()))
            st3 = hub.get_state()
            self.assertEqual(st3["books_finished"], 4)
            self.assertEqual(st3["total_feeds"], 2)
            self.assertIn(5, st3["sticker_ids"])

    def test_presence_wake_arbitration_and_ttl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clk = _Clock()
            hub = CanonicalPetHub(Path(tmp) / "pet.sqlite3", Path(tmp) / "gallery", clock=clk)
            self.assertEqual(hub.get_presence()["wake_owner"], "board_565")

            snap = hub.update_presence("tv-aris780d", {"scene": "BookReader", "foreground": True, "speaking": True})
            self.assertTrue(snap["tv_foreground"])
            self.assertTrue(snap["tv_speaking"])
            self.assertEqual(snap["wake_owner"], "tv")

            clk.advance(16.0)
            after = hub.get_presence()
            self.assertFalse(after["tv_foreground"])
            self.assertEqual(after["wake_owner"], "board_565")


class HubRouterTests(unittest.TestCase):
    def test_hub_endpoints_brain_gallery_mastery_and_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "pet.sqlite3")
            dtok = "t" * 40
            settings = Settings(database=db, voice_token="v" * 40)
            app = create_app(db, settings=settings)
            app.state.pet_store.enroll_device("tv-aris780d", dtok)

            seen_session: list[str | None] = []
            seen_system: list[str] = []

            class _StubBrain:
                configured = True

                def complete(self, system, user, tools, session_key=None):
                    seen_system.append(system)
                    seen_session.append(session_key)
                    return ChatReply(text="喵～我记得你刚才喂了我小鱼呀！")

                def complete_vision(self, system, prompt, image_b64, mime_type="image/jpeg"):
                    return ChatReply(text="哇，一只蓝色的小恐龙积木！")

            app.state.chat_provider = _StubBrain()
            client = TestClient(app)
            hdr = {"Authorization": f"Bearer {dtok}", "X-Pet-Device-Id": "tv-aris780d"}

            self.assertEqual(client.get("/v1/pet/state").status_code, 401)
            self.assertEqual(client.get("/v1/pet/state", headers=hdr).status_code, 200)

            boot = client.post(
                "/v1/pet/events",
                headers=hdr,
                json={
                    "event_id": "tv-boot-1",
                    "kind": "SYNC_BOOTSTRAP",
                    "payload": {
                        "total_stars": 88,
                        "books_finished": 12,
                        "games_completed": 9,
                        "total_feeds": 7,
                        "stickers_mask": (1 << 3) | (1 << 5),
                        "child_name": "圆圆",
                        "outfit": {"head": 2, "neck": 1},
                    },
                },
            )
            self.assertEqual(boot.status_code, 200)
            st = boot.json()["state"]
            self.assertEqual(st["total_stars"], 88)
            self.assertEqual(st["books_finished"], 12)
            self.assertEqual(st["child_name"], "圆圆")
            self.assertEqual(st["outfit"]["head"], 2)
            self.assertIn(3, st["sticker_ids"])
            self.assertIn(5, st["sticker_ids"])

            # Lower bootstrap never regresses counters
            boot2 = client.post(
                "/v1/pet/events",
                headers=hdr,
                json={"event_id": "tv-boot-2", "kind": "SYNC_BOOTSTRAP", "payload": {"total_stars": 10}},
            )
            self.assertEqual(boot2.json()["state"]["total_stars"], 88)

            ev = client.post(
                "/v1/pet/events",
                headers=hdr,
                json={"event_id": "tv-ev-1", "kind": "FEED", "payload": {"food": "小鱼"}},
            )
            self.assertEqual(ev.status_code, 200)
            self.assertEqual(ev.json()["state"]["total_feeds"], 8)

            chat = client.post(
                "/v1/brain/chat",
                headers=hdr,
                json={"question": "团团你吃饱了吗", "speaker_name": "圆圆", "emotion": "happy"},
            )
            self.assertEqual(chat.status_code, 200)
            self.assertEqual(chat.json()["source"], "ct108_gemini")
            self.assertEqual(seen_session[-1], "tuantuan-main")
            self.assertIn("喂了小鱼", seen_system[-1])

            vis = client.post(
                "/v1/vision/explain",
                headers=hdr,
                data={"question": "我的小恐龙"},
                files={"file": ("dino.jpg", b"\xff\xd8\xff\xd9", "image/jpeg")},
            )
            self.assertEqual(vis.status_code, 200)
            gid = vis.json().get("gallery_id")
            self.assertTrue(bool(gid))

            gal = client.get("/v1/gallery", headers=hdr)
            self.assertEqual(gal.status_code, 200)
            self.assertEqual(len(gal.json()["items"]), 1)

            import base64
            g_up = client.post(
                "/v1/gallery",
                headers=hdr,
                json={
                    "source_terminal": "tv_draw",
                    "title": "彩虹小猫",
                    "image_b64": base64.b64encode(b"\xff\xd8\xff\xd9").decode("ascii"),
                    "mime_type": "image/jpeg",
                    "request_ai_praise": True,
                },
            )
            self.assertEqual(g_up.status_code, 200, g_up.text)
            self.assertTrue(g_up.json()["ok"])
            self.assertIn("恐龙", g_up.json()["ai_comment"])
            self.assertEqual(len(client.get("/v1/gallery", headers=hdr).json()["items"]), 2)

            img = client.get(f"/v1/gallery/{gid}/image", headers=hdr)
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.content, b"\xff\xd8\xff\xd9")

            ms = client.post(
                "/v1/learning/mastery",
                headers=hdr,
                json={"items": [{"card_id": "en_apple", "domain": "english", "theme": "fruit", "quiz_hits": 2, "mastery_score": 80, "next_review_date": "2026-12-23"}]},
            )
            self.assertEqual(ms.status_code, 200)
            self.assertEqual(ms.json()["updated"], 1)
            ml = client.get("/v1/learning/mastery?domain=english&due_only=true", headers=hdr)
            self.assertEqual(len(ml.json()["items"]), 1)

            pol = client.post("/v1/hub/policy", headers=hdr, json={"session_limit_min": 25, "add_extra_min": 10})
            self.assertEqual(pol.status_code, 200)
            self.assertEqual(pol.json()["session_limit_min"], 25)
            self.assertEqual(pol.json()["extra_granted_min"], 10)

            rem = client.post("/v1/hub/remote", headers=hdr, json={"key": "NEXT"})
            self.assertEqual(rem.status_code, 200)
            self.assertEqual(client.post("/v1/hub/remote", headers=hdr, json={"key": "BAD"}).status_code, 422)

    def test_book_pipeline_build_upload_download_and_sse(self) -> None:
        import asyncio
        import base64
        import io
        from PIL import Image
        from tools import kpb2

        def _make_jpg(color: int) -> str:
            img = Image.new("RGB", (640, 480), (color, color, color))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=80)
            return base64.b64encode(buf.getvalue()).decode("ascii")

        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "pet.sqlite3")
            dtok = "b" * 40
            settings = Settings(database=db, voice_token="v" * 40)
            app = create_app(db, settings=settings)
            app.state.pet_store.enroll_device("tv-aris780d", dtok)
            client = TestClient(app)
            hdr = {"Authorization": f"Bearer {dtok}", "X-Pet-Device-Id": "tv-aris780d"}

            async def _run():
                q, _ = app.state.canonical_hub.broker.subscribe(0)
                try:
                    res = client.post(
                        "/v1/books/build",
                        headers=hdr,
                        json={
                            "book_id": "My Moon Book!",
                            "title": "月亮晚安",
                            "synthesize_tts": False,
                            "pages": [
                                {"image_b64": _make_jpg(40), "text": "月亮出来了"},
                                {"image_b64": _make_jpg(180), "text": "小熊睡觉啦"},
                            ],
                            "page_timestamps": {"0": 0, "1": 8500},
                        },
                    )
                    self.assertEqual(res.status_code, 200, res.text)
                    body = res.json()
                    bid = body["book_id"]
                    self.assertEqual(body["page_count"], 2)
                    self.assertEqual(body["kpb2_status"], "ready")

                    idx = client.get("/v1/books/index?ready_only=true", headers=hdr)
                    self.assertEqual(idx.status_code, 200)
                    self.assertEqual(len(idx.json()["items"]), 1)
                    self.assertEqual(idx.json()["items"][0]["book_id"], bid)

                    dl = client.get(f"/v1/books/{bid}/kpb2", headers=hdr)
                    self.assertEqual(dl.status_code, 200)
                    parsed = kpb2.parse(dl.content)
                    self.assertEqual(len(parsed["pages"]), 2)
                    self.assertEqual(parsed["title"], "月亮晚安")

                    # Re-upload prebuilt pack via PUT (query param supports UTF-8 titles cleanly)
                    up = client.put(
                        "/v1/books/moon_copy_01/kpb2",
                        params={"title": "月亮晚安备份"},
                        headers=hdr,
                        content=dl.content,
                    )
                    self.assertEqual(up.status_code, 200, up.text)
                    self.assertEqual(up.json()["book_id"], "moon_copy_01")

                    # Bad/traversal ids must 404
                    self.assertEqual(client.get("/v1/books/BAD!/kpb2", headers=hdr).status_code, 404)
                    self.assertEqual(client.get("/v1/books/missing_book_99/kpb2", headers=hdr).status_code, 404)

                    await asyncio.sleep(0)
                    evs = []
                    while not q.empty():
                        evs.append(q.get_nowait())
                    self.assertIn("book.ready", [e[1] for e in evs])
                finally:
                    app.state.canonical_hub.broker.unsubscribe(q)

            asyncio.run(_run())

    def test_brain_task_all_kinds_and_tts_fallback(self) -> None:
        import base64
        import io
        from unittest import mock
        from PIL import Image
        from services.pet_learning import book_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "pet.sqlite3")
            dtok = "c" * 40
            settings = Settings(database=db, voice_token="v" * 40)
            app = create_app(db, settings=settings)
            app.state.pet_store.enroll_device("tv-aris780d", dtok)

            class _StubTaskBrain:
                configured = True

                def complete(self, system, user, tools, session_key=None):
                    if "意图分类器" in system:
                        return ChatReply(text='```json\n{"action":"draw","channel":"","query":""}\n```')
                    return ChatReply(text="圆圆今天读完绘本真棒，晚安好梦呀！")

                def complete_vision(self, system, prompt, image_b64, mime_type="image/jpeg"):
                    return ChatReply(text="图里有一只黄色的小鸭子在游泳！")

            app.state.chat_provider = _StubTaskBrain()
            client = TestClient(app)
            hdr = {"Authorization": f"Bearer {dtok}", "X-Pet-Device-Id": "tv-aris780d"}

            # Unknown task rejected
            self.assertEqual(client.post("/v1/brain/task", headers=hdr, json={"task_kind": "evil"}).status_code, 422)

            # All 5 allowlisted tasks
            qa = client.post("/v1/brain/task", headers=hdr, json={
                "task_kind": "book_qa",
                "question": "这是谁呀",
                "image_b64": base64.b64encode(b"\xff\xd8\xff\xd9").decode("ascii"),
                "context": {"book_title": "小鸭子", "page": 1, "total_pages": 5},
            })
            self.assertEqual(qa.status_code, 200)
            self.assertIn("小鸭子", qa.json()["reply"])

            for kind in ("bedtime_diary", "post_lesson", "weekly_insight"):
                r = client.post("/v1/brain/task", headers=hdr, json={"task_kind": kind, "question": "我读完啦"})
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.json()["ok"])
                self.assertTrue(r.json()["reply"])

            fi = client.post("/v1/brain/task", headers=hdr, json={
                "task_kind": "fuzzy_intent",
                "question": "我想画彩虹",
                "context": {"series": ["小熊宝宝"]},
            })
            self.assertEqual(fi.status_code, 200)
            self.assertEqual(fi.json()["json"]["action"], "draw")

            # Smart TTS narration helper triggers only on meaningful prose and falls back gracefully
            self.assertFalse(book_pipeline._is_meaningful_narration("月亮晚安 第1页"))
            self.assertTrue(book_pipeline._is_meaningful_narration("夜晚来临了，小熊盖好温暖的小被子准备睡觉。"))
            img = Image.new("RGB", (640, 480), (200, 210, 220))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=80)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            fake_pcm = b"\x01\x00" * 16000
            with mock.patch.object(book_pipeline, "_synthesize_page_tts", return_value=fake_pcm) as m_tts:
                out = app.state.book_pipeline.build_kpb2_from_pages(
                    "tts_test_book",
                    "有声晚安",
                    [{"image_b64": b64, "text": "夜晚来临了，小熊盖好温暖的小被子准备睡觉。"}],
                    synthesize_tts=True,
                )
                self.assertEqual(m_tts.call_count, 1)
                self.assertEqual(out["tts_pages"], 1)

    def test_guard_tv_cross_launch(self) -> None:
        import asyncio
        import sys
        from unittest import mock
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integrations" / "xiaozhi_server"))
        import child_voice_guard as guard

        class _FakeConn:
            def __init__(self, dev_id: str) -> None:
                self.device_id = dev_id
                self.child_guard_turn = 1
                self.client_abort = False

        sent: list[tuple[str, dict]] = []
        spoken: list[str] = []

        class _FakeClient:
            async def post(self, url, json=None, headers=None, timeout=4.0):
                sent.append((url, json))
                return type("R", (), {"status_code": 200})()

        async def _fake_speak(conn, text, turn, **kwargs):
            spoken.append(text)

        env = {
            "KID_PET_UPSTREAM_DEVICE_ID": "9c:13:9e:b1:3e:18,84:c7:bb:76:38:80",
            "KID_PET_API_URL": "http://172.28.0.10:8765",
            "KID_PET_VOICE_TOKEN": "v" * 40,
        }
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(guard, "_shared_http_client", return_value=_FakeClient()), \
             mock.patch.object(guard, "_speak", _fake_speak):
            handled = asyncio.run(guard._try_handle_tv_cross_launch(_FakeConn("84:c7:bb:76:38:80"), "团团去电视上画画", 1))
            self.assertTrue(handled)
            self.assertEqual(sent[0][0], "http://172.28.0.10:8765/v1/hub/handoff")
            self.assertEqual(sent[0][1]["kind"], "tv_launch")
            self.assertEqual(sent[0][1]["payload"]["action"], "OpenMagicDraw")
            self.assertIn("画画", spoken[0])

            not_match = asyncio.run(guard._try_handle_tv_cross_launch(_FakeConn("84:c7:bb:76:38:80"), "今天天气怎么样", 2))
            self.assertFalse(not_match)


class HubParentPanelTests(unittest.TestCase):
    def test_parent_hub_routes_auth_csp_gallery_and_actions(self) -> None:
        import asyncio
        import re
        from test_v15_panel_v2 import PanelV2Base

        class _Harness(PanelV2Base):
            def runTest(self):
                pass

        h = _Harness()
        h.setUp()
        try:
            hub = h.app.state.canonical_hub
            hub.update_presence("tv-aris780d", {"scene": "BookReader", "foreground": True, "speaking": False, "page": 3})
            item = hub.save_gallery_item("board_photo", "红色小汽车", "真漂亮呀", b"\xff\xd8\xff\xe0test\xff\xd9", "image/jpeg")
            gid = item["item_id"]
            hub.upsert_mastery([{"card_id": "en_apple", "domain": "english", "mastery_score": 85}, {"card_id": "en_cat", "domain": "english", "mastery_score": 30}])
            from tools import kpb2
            blob = kpb2.build({
                "title": "星星小熊", "content_id": 31234, "revision": 1, "branching": False, "interactive": False, "series": (0, 0, 0, 0),
                "pages": [{"mono": b"\xff" * kpb2.MONO_BYTES, "grey": b"\xff" * kpb2.GREY_BYTES, "pcm": b"\x00\x00" * 1000, "text": "晚安", "next": 0, "action": 0, "questions": []}],
            })
            h.app.state.book_pipeline.ingest_prebuilt_kpb2("star_bear_01", "星星小熊", blob)

            # Unauthenticated access must redirect to /parent/login
            for url in ("/parent/hub", f"/parent/hub/gallery/{gid}/image"):
                res = h.get(url)
                self.assertEqual((res.status_code, res.headers["location"]), (303, "/parent/login"), url)

            h.signin()
            page = h.get("/parent/hub")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.headers["cache-control"], "no-store")
            self.assertEqual(page.headers["x-frame-options"], "DENY")
            self.assertIn("default-src 'none'", page.headers["content-security-policy"])
            self.assertNotIn("style=", page.text)
            self.assertIn("tv-aris780d", page.text)
            self.assertIn("电视优先", page.text)
            self.assertIn("红色小汽车", page.text)
            self.assertIn("AI 统一大脑状态", page.text)
            self.assertIn("星星小熊", page.text)
            self.assertIn("en_cat (30%)", page.text)
            self.assertIn(f"/parent/hub/gallery/{gid}/image", page.text)
            # Ensure zero U+00B7 in new hub page HTML
            self.assertNotIn("\u00b7", page.text.split('class="main"', 1)[-1])

            # Authenticated gallery proxy
            img = h.get(f"/parent/hub/gallery/{gid}/image")
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.headers["content-type"], "image/jpeg")
            self.assertEqual(img.content, b"\xff\xd8\xff\xe0test\xff\xd9")
            self.assertEqual(h.get("/parent/hub/gallery/bad-id/image").status_code, 404)
            self.assertEqual(h.get("/parent/hub/gallery/g_9999999999_deadbeef00/image").status_code, 404)

            # Subscribe to SSE ring buffer to confirm actions broadcast events
            async def _run_actions():
                q, _ = hub.broker.subscribe(0)
                try:
                    r_launch = h.post("/parent/hub/launch", {"action": "OpenMagicDraw"})
                    self.assertEqual(r_launch.status_code, 303)
                    self.assertIn("msg=hub_launched", r_launch.headers["location"])

                    r_bad_launch = h.post("/parent/hub/launch", {"action": "BogusAction"})
                    self.assertEqual(r_bad_launch.status_code, 422)

                    r_ho = h.post("/parent/hub/handoff", {"title": "小熊晚安"})
                    self.assertEqual(r_ho.status_code, 303)
                    self.assertIn("msg=hub_handoff_sent", r_ho.headers["location"])

                    r_bpush = h.post("/parent/hub/books/star_bear_01/push", {"title": "星星小熊"})
                    self.assertEqual(r_bpush.status_code, 303)
                    self.assertIn("msg=hub_book_pushed", r_bpush.headers["location"])
                    self.assertEqual(h.post("/parent/hub/books/no_such_book/push", {}).status_code, 404)

                    r_ext = h.post("/parent/hub/policy/extend", {})
                    self.assertEqual(r_ext.status_code, 303)
                    self.assertEqual(hub.get_tv_policy()["extra_granted_min"], 10)

                    r_pol = h.post(
                        "/parent/hub/policy",
                        {
                            "session_limit_min": "25",
                            "quiet_start": "20:30",
                            "quiet_end": "07:15",
                            "eye_care_enabled": "1",
                            "ai_focus_mode": "english",
                            "daily_plan_pace": "gentle",
                        },
                    )
                    self.assertEqual(r_pol.status_code, 303)
                    pol = hub.get_tv_policy()
                    self.assertEqual(pol["session_limit_min"], 25)
                    self.assertEqual(pol["quiet_start"], "20:30")
                    self.assertEqual(pol["ai_focus_mode"], "english")
                    self.assertEqual(pol["daily_plan_pace"], "gentle")
                    self.assertTrue(pol["eye_care_enabled"])

                    # Invalid policy rejected
                    self.assertEqual(h.post("/parent/hub/policy", {"session_limit_min": "2", "quiet_start": "20:30", "quiet_end": "07:15"}).status_code, 422)

                    await asyncio.sleep(0)
                    events = []
                    while not q.empty():
                        events.append(q.get_nowait())
                    ev_names = [e[1] for e in events]
                    self.assertIn("handoff.deliver", ev_names)
                    self.assertIn("policy.updated", ev_names)
                    self.assertTrue(re.search(r"OpenMagicDraw", " ".join(e[2] for e in events)))
                    self.assertTrue(re.search(r"小熊晚安", " ".join(e[2] for e in events)))
                finally:
                    hub.broker.unsubscribe(q)

            asyncio.run(_run_actions())
        finally:
            h.tearDown()


if __name__ == "__main__":
    unittest.main()
