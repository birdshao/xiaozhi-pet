"""Tests for V15 Phase 2: parent mailbox, per-device weather/TTS prefs, intents, persona, sync."""
from __future__ import annotations

import base64
import json
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.pet_learning import persona, policy  # noqa: E402
from services.pet_learning.api import create_app  # noqa: E402
from services.pet_learning.chat_provider import ChatReply, FakeChatProvider  # noqa: E402
from services.pet_learning.config import Settings  # noqa: E402
from services.pet_learning.db import MIGRATIONS, connect, migrate  # noqa: E402
from services.pet_learning.intent import FixedMatch, match_fixed  # noqa: E402
from services.pet_learning.mailbox import CITIES, SENDER_LABELS, VOICES, MailboxStore  # noqa: E402
from services.pet_learning.memory_codec import Day, Growth, Memory, ParentSettings  # noqa: E402
from services.pet_learning.store import PetStore  # noqa: E402
from services.pet_learning.voice import PageContext, VoiceTurns  # noqa: E402
from services.pet_learning.weather import OpenMeteoWeather  # noqa: E402

VOICE_TOKEN = "v15-voice-service-secret-never-deploy-0123456789"
DEVICE_TOKEN_1 = "v15-device-token-one-never-deploy-0123456789"
DEVICE_TOKEN_2 = "v15-device-token-two-never-deploy-0123456789"
DEVICE_1 = "pet-v15-01"
DEVICE_2 = "pet-v15-02"


def _weather_payload(temp: float, code: int = 0) -> dict:
    return {
        "current": {"temperature_2m": temp, "weather_code": code},
        "daily": {
            "weather_code": [code, 2],
            "temperature_2m_max": [temp + 3.0, temp + 2.0],
            "temperature_2m_min": [temp - 4.0, temp - 3.0],
        },
    }


def _snapshot_payload(generation: int = 1, *, english: dict | None = None) -> dict:
    mem = Memory(1, Day(20761, 1, 0, 0, 0, 0, 0, 0), Day(), Growth(0, 0, 0, 1, 0), (), ())
    payload = {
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
    if english is not None:
        payload["english"] = english
    return payload


class Migration009Tests(unittest.TestCase):
    def test_009_upgrades_pre_009_database_and_enforces_cascade(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pre009.sqlite3"
            with connect(db_path) as db:
                for sql_file in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
                    if int(sql_file.name[:3]) <= 8:
                        db.executescript(sql_file.read_text(encoding="utf-8"))
                db.execute("PRAGMA user_version=8")
            # Missing table before migration -> unread_count returns 0 safely.
            pre_store = MailboxStore(str(db_path))
            self.assertEqual(pre_store.unread_count(DEVICE_1), 0)

            migrate(db_path)
            with connect(db_path) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                indexes = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
            self.assertGreaterEqual(version, 9)
            self.assertIn("parent_mailbox", tables)
            self.assertIn("device_voice_prefs", tables)
            self.assertIn("idx_parent_mailbox_device", indexes)

            # Foreign key ON DELETE CASCADE clears mailbox and prefs when device is removed.
            pet_store = PetStore(str(db_path))
            pet_store.enroll_device(DEVICE_1, DEVICE_TOKEN_1)
            mb = MailboxStore(str(db_path))
            mb.send(DEVICE_1, "妈妈", "记得多喝温水哦", now=1000)
            mb.set_prefs(DEVICE_1, weather_city="北京", tts_voice="zh-CN-YunxiaNeural", now=1000)
            with connect(db_path) as db:
                db.execute("DELETE FROM devices WHERE device_id=?", (DEVICE_1,))
                db.commit()
                mail_rows = db.execute("SELECT COUNT(*) FROM parent_mailbox").fetchone()[0]
                pref_rows = db.execute("SELECT COUNT(*) FROM device_voice_prefs").fetchone()[0]
            self.assertEqual((mail_rows, pref_rows), (0, 0))


class MailboxStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "pet.sqlite3"
        self.pet_store = PetStore(str(self.db_path))
        self.pet_store.enroll_device(DEVICE_1, DEVICE_TOKEN_1)
        self.pet_store.enroll_device(DEVICE_2, DEVICE_TOKEN_2)
        self.now = [1_793_600_000]
        self.settings = Settings(
            database=str(self.db_path),
            weather_city="杭州",
            weather_lat=30.27,
            weather_lon=120.15,
        )
        self.mailbox = MailboxStore(str(self.db_path), self.settings, clock=lambda: float(self.now[0]))

    def test_constants_match_contract(self):
        self.assertEqual(len(CITIES), 30)
        self.assertEqual(CITIES["上海"], (31.23, 121.47))
        self.assertEqual(CITIES["北京"], (39.90, 116.41))
        self.assertEqual(CITIES["香港"], (22.32, 114.17))
        self.assertEqual(VOICES, (
            ("zh-CN-XiaoyiNeural", "小艺（温柔姐姐）"),
            ("zh-CN-YunxiaNeural", "云夏（可爱童声）"),
            ("zh-CN-XiaoxiaoNeural", "晓晓（清脆自然）"),
        ))
        self.assertEqual(SENDER_LABELS, ("爸爸妈妈", "妈妈", "爸爸", "爷爷奶奶", "外公外婆"))

    def test_send_validation_and_safety_filters(self):
        for bad in ("", "   ", "a" * 141, "第一行\n第二行", "hello\x00world", "tab\there"):
            with self.assertRaisesRegex(ValueError, "MESSAGE_INVALID"):
                self.mailbox.send(DEVICE_1, "妈妈", bad)

        for blocked in (
            "打我电话13812345678",
            "看看这个 https://example.com",
            "我们家住在阳光小区3号楼",
            "这个故事很恐怖",
        ):
            with self.assertRaisesRegex(ValueError, "MESSAGE_BLOCKED"):
                self.mailbox.send(DEVICE_1, "妈妈", blocked)

        # Invalid sender normalizes to default "爸爸妈妈".
        m = self.mailbox.send(DEVICE_1, "陌生人", "  晚上回来带草莓给你吃！  ")
        self.assertEqual(m["sender"], "爸爸妈妈")
        self.assertEqual(m["text"], "晚上回来带草莓给你吃！")
        self.assertIsNone(m["read_at"])
        self.assertEqual(m["created_at"], self.now[0])

    def test_fifo_pop_list_delete_and_isolation(self):
        m1 = self.mailbox.send(DEVICE_1, "妈妈", "第一条留言", now=100)
        m2 = self.mailbox.send(DEVICE_1, "爸爸", "第二条留言", now=200)
        m3 = self.mailbox.send(DEVICE_2, "爷爷奶奶", "另一台设备的留言", now=300)

        self.assertEqual(self.mailbox.unread_count(DEVICE_1), 2)
        self.assertEqual(self.mailbox.unread_count(DEVICE_2), 1)

        listed = self.mailbox.list_messages(DEVICE_1, limit=10)
        self.assertEqual([m["id"] for m in listed], [m2["id"], m1["id"]])

        # Cross-device delete must fail.
        self.assertFalse(self.mailbox.delete(DEVICE_1, m3["id"]))
        self.assertEqual(self.mailbox.unread_count(DEVICE_2), 1)

        # FIFO pop_next_unread.
        p1 = self.mailbox.pop_next_unread(DEVICE_1, now=400)
        self.assertEqual(p1, {"id": m1["id"], "sender": "妈妈", "text": "第一条留言", "created_at": 100})
        self.assertEqual(self.mailbox.unread_count(DEVICE_1), 1)

        p2 = self.mailbox.pop_next_unread(DEVICE_1, now=500)
        self.assertEqual(p2, {"id": m2["id"], "sender": "爸爸", "text": "第二条留言", "created_at": 200})
        self.assertEqual(self.mailbox.unread_count(DEVICE_1), 0)
        self.assertIsNone(self.mailbox.pop_next_unread(DEVICE_1, now=600))

        listed_after = self.mailbox.list_messages(DEVICE_1)
        self.assertEqual([m["read_at"] for m in listed_after], [500, 400])

        self.assertTrue(self.mailbox.delete(DEVICE_1, m1["id"]))
        self.assertEqual([m["id"] for m in self.mailbox.list_messages(DEVICE_1)], [m2["id"]])

    def test_pop_next_unread_is_atomic_under_concurrency(self):
        self.mailbox.send(DEVICE_1, "妈妈", "只能读一次的留言", now=100)
        results: list[dict | None] = []
        lock = threading.Lock()
        barrier = threading.Barrier(4)

        def worker():
            barrier.wait()
            item = self.mailbox.pop_next_unread(DEVICE_1, now=200)
            with lock:
                results.append(item)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        non_none = [r for r in results if r is not None]
        self.assertEqual(len(non_none), 1)
        self.assertEqual(non_none[0]["text"], "只能读一次的留言")

    def test_prefs_defaults_upsert_and_validation(self):
        defaults = self.mailbox.get_prefs(DEVICE_1)
        self.assertEqual(defaults["weather_city"], "杭州")
        self.assertAlmostEqual(defaults["weather_lat"], 30.27)
        self.assertAlmostEqual(defaults["weather_lon"], 120.15)
        self.assertEqual(defaults["tts_voice"], "zh-CN-XiaoyiNeural")

        saved = self.mailbox.set_prefs(
            DEVICE_1, weather_city="成都", tts_voice="zh-CN-YunxiaNeural", now=1234,
        )
        self.assertEqual(saved, {
            "weather_city": "成都",
            "weather_lat": 30.57,
            "weather_lon": 104.07,
            "tts_voice": "zh-CN-YunxiaNeural",
            "updated_at": 1234,
        })
        self.assertEqual(self.mailbox.get_prefs(DEVICE_1), saved)
        # Other device still sees settings defaults.
        self.assertEqual(self.mailbox.get_prefs(DEVICE_2)["weather_city"], "杭州")

        with self.assertRaises(ValueError):
            self.mailbox.set_prefs(DEVICE_1, weather_city="火星", tts_voice="zh-CN-XiaoyiNeural")
        with self.assertRaises(ValueError):
            self.mailbox.set_prefs(DEVICE_1, weather_city="北京", tts_voice="zh-CN-FakeVoice")


class IntentAndPersonaTests(unittest.TestCase):
    def test_mailbox_and_english_topic_intents(self):
        mailbox_phrases = (
            "听留言", "听妈妈留言", "听爸爸留言", "妈妈留言", "爸爸留言", "爸爸妈妈留言",
            "有留言吗？", "有什么留言？", "听信", "收信", "读留言", "看看留言", "爸爸妈妈说什么？",
        )
        for phrase in mailbox_phrases:
            self.assertEqual(match_fixed(phrase), FixedMatch("mailbox", "read_mailbox"), phrase)

        topic_phrases = {
            "学动物英语": "ENG_ANIMALS",
            "学水果英语": "ENG_FRUITS",
            "学颜色英语": "ENG_COLORS",
            "学数字英语": "ENG_NUMBERS",
            "学食物英语": "ENG_FOOD",
            "学身体英语": "ENG_BODY",
            "学交通英语": "ENG_VEHICLES",
            "学家庭英语": "ENG_FAMILY",
        }
        for phrase, expected_action in topic_phrases.items():
            m = match_fixed(phrase)
            self.assertIsNotNone(m, phrase)
            self.assertEqual((m.kind, m.action), ("local_command", expected_action), phrase)

    def test_persona_picture_book_guidance_and_english_summary(self):
        base = persona.system_prompt({"name": "团团", "trait": "gentle"}, None, [])
        self.assertNotIn("绘本伴读提示", base)
        self.assertNotIn("英语单词", base)

        enriched = persona.system_prompt(
            {"name": "团团", "trait": "curious", "english": {"learned": 35, "mastered": 12}},
            "小熊在森林里找到了一篮甜甜的蓝莓。",
            ["讲故事"],
        )
        self.assertIn("小朋友已经学了35个英语单词，掌握了12个。", enriched)
        self.assertIn("小朋友正在看的绘本这一页写着：小熊在森林里找到了一篮甜甜的蓝莓。", enriched)
        self.assertIn("绘本伴读提示", enriched)

        # Rejects bool or negative english counts safely.
        bad_eng = persona.system_prompt(
            {"name": "团团", "trait": "gentle", "english": {"learned": True, "mastered": -1}},
            None,
            [],
        )
        self.assertNotIn("英语单词", bad_eng)


class PerLocationWeatherTests(unittest.TestCase):
    def test_weather_caches_independently_per_location_and_preserves_zero_arg(self):
        requests_seen: list[tuple[str, str]] = []

        def handler(req: httpx.Request) -> httpx.Response:
            lat = req.url.params["latitude"]
            lon = req.url.params["longitude"]
            requests_seen.append((lat, lon))
            if lat.startswith("39.90"):
                return httpx.Response(200, json=_weather_payload(5.0, code=0))
            return httpx.Response(200, json=_weather_payload(22.0, code=61))

        settings = Settings(weather_city="上海", weather_lat=31.23, weather_lon=121.47)
        clock = [100.0]
        weather = OpenMeteoWeather(settings, clock=lambda: clock[0], transport=httpx.MockTransport(handler))

        # Zero-arg default Shanghai.
        sh = weather.report()
        self.assertIn("今天上海有小雨", sh)
        self.assertEqual(len(requests_seen), 1)
        self.assertEqual(weather.cached_report(), sh)

        # Explicit Beijing uses separate cache slot.
        bj = weather.report(city="北京", lat=39.90, lon=116.41)
        self.assertIn("今天北京晴天", bj)
        self.assertEqual(len(requests_seen), 2)
        self.assertEqual(weather.cached_report(city="北京", lat=39.90, lon=116.41), bj)

        # Repeat calls hit cache with zero extra requests.
        self.assertEqual(weather.report(), sh)
        self.assertEqual(weather.report(city="北京", lat=39.90, lon=116.41), bj)
        self.assertEqual(len(requests_seen), 2)

        # Badge reflects each location independently.
        self.assertEqual(weather.badge(), {"icon": 3, "temp_c": 22})
        self.assertEqual(weather.badge(city="北京", lat=39.90, lon=116.41), {"icon": 5, "temp_c": 5})


class EndToEndIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "pet.sqlite3"
        self.settings = Settings(database=str(self.db_path), voice_token=VOICE_TOKEN, timezone="Asia/Shanghai")
        self.app = create_app(self.db_path, settings=self.settings)
        self.app.state.pet_store.enroll_device(DEVICE_1, DEVICE_TOKEN_1)
        self.app.state.pet_store.enroll_device(DEVICE_2, DEVICE_TOKEN_2)
        self.now = [datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()]
        self.app.state.state_sync.clock = lambda: self.now[0]
        self.app.state.voice_turns.clock = lambda: self.now[0]
        self.app.state.voice_turns.open_chat.clock = lambda: self.now[0]
        self.app.state.mailbox.clock = lambda: self.now[0]

    def test_voice_mailbox_turn_and_stream_and_quiet_hours(self):
        mb: MailboxStore = self.app.state.mailbox
        turns: VoiceTurns = self.app.state.voice_turns

        # Empty mailbox.
        r0 = turns.turn(DEVICE_1, json.dumps({"text": "有留言吗？", "turn_id": "turn150001"}).encode())
        self.assertEqual((r0["kind"], r0["reason"]), ("fixed", "mailbox_empty"))
        self.assertEqual(r0["tts_text"], "现在还没有爸爸妈妈的新留言哦。")

        # Send two messages and read them via turn() and turn_stream().
        mb.send(DEVICE_1, "妈妈", "放学记得吃苹果哦", now=int(self.now[0]))
        mb.send(DEVICE_1, "爸爸", "晚上一起拼积木", now=int(self.now[0]) + 1)

        r1 = turns.turn(DEVICE_1, json.dumps({"text": "听妈妈留言", "turn_id": "turn150002"}).encode())
        self.assertEqual((r1["kind"], r1["reason"]), ("fixed", "read_mailbox"))
        self.assertEqual(r1["tts_text"], "妈妈给你留言啦：放学记得吃苹果哦")

        stream_items = list(turns.turn_stream(DEVICE_1, json.dumps({"text": "听留言", "turn_id": "turn150003"}).encode()))
        self.assertEqual(len(stream_items), 1)
        self.assertEqual((stream_items[0]["kind"], stream_items[0]["reason"]), ("fixed", "read_mailbox"))
        self.assertEqual(stream_items[0]["tts_text"], "爸爸给你留言啦：晚上一起拼积木")
        self.assertEqual(mb.unread_count(DEVICE_1), 0)

        # Quiet hours blocks reading and preserves unread message.
        mb.send(DEVICE_1, "妈妈", "明天早上见", now=int(self.now[0]) + 2)
        with connect(str(self.db_path)) as db:
            db.execute("UPDATE devices SET quiet=1 WHERE device_id=?", (DEVICE_1,))
            db.commit()
        rq = turns.turn(DEVICE_1, json.dumps({"text": "听留言", "turn_id": "turn150004"}).encode())
        self.assertEqual((rq["kind"], rq["reason"]), ("fixed", "quiet_hours"))
        self.assertEqual(mb.unread_count(DEVICE_1), 1)

    def test_sync_weather_badge_per_device_unread_mail_and_english_summary(self):
        seen_coords: list[str] = []

        def weather_handler(req: httpx.Request) -> httpx.Response:
            lat = req.url.params["latitude"]
            seen_coords.append(lat)
            if lat.startswith("39.90"):
                return httpx.Response(200, json=_weather_payload(4.0, code=0))
            return httpx.Response(200, json=_weather_payload(24.0, code=0))

        self.app.state.voice_turns.weather = OpenMeteoWeather(
            self.settings,
            clock=lambda: self.now[0],
            transport=httpx.MockTransport(weather_handler),
        )
        # Set DEVICE_1 to Beijing and pre-warm Beijing weather cache.
        self.app.state.mailbox.set_prefs(DEVICE_1, weather_city="北京", tts_voice="zh-CN-YunxiaNeural")
        voice_weather = self.app.state.voice_turns.turn(
            DEVICE_1, json.dumps({"text": "今天天气怎么样", "turn_id": "turn150010"}).encode(),
        )
        self.assertIn("今天北京晴天", voice_weather["tts_text"])
        self.assertEqual(seen_coords, ["39.9000"])

        with TestClient(self.app, client=("127.0.0.1", 5000)) as client:
            # No unread mail -> omit unread_mail; weather badge uses Beijing (icon=5 cold, temp=4).
            r1 = client.put(
                f"/v1/devices/{DEVICE_1}/state",
                headers={"Authorization": f"Bearer {DEVICE_TOKEN_1}"},
                json=_snapshot_payload(generation=1),
            )
            self.assertEqual(r1.status_code, 200)
            body1 = r1.json()
            self.assertNotIn("unread_mail", body1)
            self.assertEqual(body1["weather"], {"icon": 5, "temp_c": 4})

            # Without english synced, summary omits "english".
            s1 = self.app.state.state_sync.summary(DEVICE_1)
            self.assertNotIn("english", s1)

            # Queue 2 unread messages and sync English progress -> unread_mail=2 and summary includes english.
            self.app.state.mailbox.send(DEVICE_1, "妈妈", "第一条")
            self.app.state.mailbox.send(DEVICE_1, "爸爸", "第二条")
            self.now[0] += 15
            r2 = client.put(
                f"/v1/devices/{DEVICE_1}/state",
                headers={"Authorization": f"Bearer {DEVICE_TOKEN_1}"},
                json=_snapshot_payload(
                    generation=2,
                    english={
                        "learned": 42, "mastered": 18, "total": 500,
                        "units_done": 4, "review_due": 3, "review_words": ["apple"],
                    },
                ),
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["unread_mail"], 2)

            s2 = self.app.state.state_sync.summary(DEVICE_1)
            self.assertEqual(s2["english"], {"learned": 42, "mastered": 18})

            # Cap unread_mail at 99.
            for idx in range(105):
                self.app.state.mailbox.send(DEVICE_1, "妈妈", f"留言第{idx}条")
            self.now[0] += 15
            r3 = client.put(
                f"/v1/devices/{DEVICE_1}/state",
                headers={"Authorization": f"Bearer {DEVICE_TOKEN_1}"},
                json=_snapshot_payload(generation=3),
            )
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()["unread_mail"], 99)

    def test_open_chat_uses_per_device_cached_weather_english_and_reader_companion(self):
        net_calls = 0

        def weather_handler(req: httpx.Request) -> httpx.Response:
            nonlocal net_calls
            net_calls += 1
            if req.url.params["latitude"].startswith("39.90"):
                return httpx.Response(200, json=_weather_payload(6.0, code=0))
            return httpx.Response(200, json=_weather_payload(25.0, code=61))

        self.app.state.voice_turns.weather = OpenMeteoWeather(
            self.settings,
            clock=lambda: self.now[0],
            transport=httpx.MockTransport(weather_handler),
        )
        fake = FakeChatProvider()
        fake.script(ChatReply(text="小熊找到蓝莓好开心呀，你觉得它最想分给谁吃呢？"))
        self.app.state.chat_provider = fake

        # Configure DEVICE_1 -> Beijing, warm both Beijing and Shanghai caches.
        self.app.state.mailbox.set_prefs(DEVICE_1, weather_city="北京", tts_voice="zh-CN-XiaoyiNeural")
        self.app.state.voice_turns.weather.report(city="上海", lat=31.23, lon=121.47)
        self.app.state.voice_turns.weather.report(city="北京", lat=39.90, lon=116.41)
        self.assertEqual(net_calls, 2)

        # Enable open_chat, sync English progress, and set READER page context.
        with connect(str(self.db_path)) as db:
            policy.update(
                db, DEVICE_1, base_rev=0, changes={}, open_chat=True,
                llm_actions=list(policy.DEFAULT_LLM_ACTIONS), now=int(self.now[0]), ip="127.0.0.1",
            )
            db.commit()
        self.app.state.pet_store.add_approved_page(
            "book_bear", "小熊找蓝莓", 1, "小熊在树下发现了一篮亮晶晶的蓝莓。", approved=True,
        )
        self.app.state.voice_turns.contexts.put(DEVICE_1, PageContext(scene="READER", page=1, book_id="book_bear"))
        with TestClient(self.app, client=("127.0.0.1", 5000)) as client:
            client.put(
                f"/v1/devices/{DEVICE_1}/state",
                headers={"Authorization": f"Bearer {DEVICE_TOKEN_1}"},
                json=_snapshot_payload(
                    generation=1,
                    english={
                        "learned": 25, "mastered": 10, "total": 500,
                        "units_done": 2, "review_due": 1, "review_words": ["bear"],
                    },
                ),
            )

        ans = self.app.state.voice_turns.turn(
            DEVICE_1, json.dumps({"text": "小熊为什么这么开心呀", "turn_id": "turn150020"}).encode(),
        )
        self.assertEqual(ans["kind"], "open_chat")
        self.assertEqual(net_calls, 2)  # zero extra weather network call
        system = fake.calls[0][0]
        self.assertIn("今天北京晴天", system)
        self.assertNotIn("今天上海", system)
        self.assertIn("小朋友已经学了25个英语单词，掌握了10个。", system)
        self.assertIn("绘本伴读提示", system)
        self.assertIn("小熊在树下发现了一篮亮晶晶的蓝莓。", system)

    def test_zero_middle_dot_in_all_owned_files(self):
        owned = (
            "services/pet_learning/migrations/009_parent_mailbox_and_prefs.sql",
            "services/pet_learning/mailbox.py",
            "services/pet_learning/intent.py",
            "services/pet_learning/voice.py",
            "services/pet_learning/weather.py",
            "services/pet_learning/persona.py",
            "services/pet_learning/sync.py",
            "services/pet_learning/api.py",
            "tests/test_v15_phase2_mailbox_and_prefs.py",
        )
        for rel in owned:
            content = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("\u00b7", content, f"U+00B7 found in {rel}")


if __name__ == "__main__":
    unittest.main()
