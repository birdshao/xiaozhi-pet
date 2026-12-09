"""Tests for V17 Phase B Track B3: 7-day SVG growth trend chart and gentle daily habit reminders."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
import re
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s3_support import DEVICE, PASSWORD, S3Base  # noqa: E402
from services.pet_learning import persona, policy  # noqa: E402
from services.pet_learning.api import create_app  # noqa: E402
from services.pet_learning.auth import ParentAuth  # noqa: E402
from services.pet_learning.chat_provider import ChatReply, FakeChatProvider  # noqa: E402
from services.pet_learning.config import Settings  # noqa: E402
from services.pet_learning.db import MIGRATIONS, connect, migrate  # noqa: E402
from services.pet_learning.mailbox import (  # noqa: E402
    HABIT_HINTS,
    HABIT_KEYS,
    HABIT_LABELS,
    MailboxStore,
    VoicePrefsStore,
)
from services.pet_learning.panel import render  # noqa: E402
from services.pet_learning.store import PetStore  # noqa: E402
from services.pet_learning.totp import code_at  # noqa: E402

BASE = f"/parent/devices/{DEVICE}"
XSS = "<script>alert(1)</script>"
VOICE_TOKEN = "v17-b3-voice-token-never-deploy-0123456789"
DEVICE_TOKEN_1 = "v17-b3-device-token-1-never-deploy-0123456789"
DEVICE_TOKEN_2 = "v17-b3-device-token-2-never-deploy-0123456789"


def _field(html: str, name: str) -> str:
    match = re.search(rf'name="{name}" value="([^"]*)"', html)
    assert match is not None, f"missing field {name}"
    return match.group(1)


class Migration011Tests(unittest.TestCase):
    def test_011_upgrades_pre_011_database_and_defaults_habits_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pre011.sqlite3"
            with connect(db_path) as db:
                for sql_file in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
                    if int(sql_file.name[:3]) <= 10:
                        text = sql_file.read_text(encoding="utf-8")
                        if text.startswith("-- fk_off"):
                            db.execute("PRAGMA foreign_keys=OFF")
                        db.executescript(text)
                        db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA user_version=10")

            # Missing column before 011 fails safe cleanly.
            pre_store = VoicePrefsStore(str(db_path))
            self.assertEqual(pre_store.get_habits("pet-pre-01"), {k: "" for k in HABIT_KEYS})
            self.assertIsNone(pre_store.active_habit_hint("pet-pre-01", "07:30"))

            migrate(db_path)
            with connect(db_path) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                cols = {r[1] for r in db.execute("PRAGMA table_info(device_voice_prefs)").fetchall()}
            self.assertGreaterEqual(version, 11)
            self.assertIn("habit_reminders_json", cols)

            pet_store = PetStore(str(db_path))
            pet_store.enroll_device("pet-pre-01", DEVICE_TOKEN_1)
            store = VoicePrefsStore(str(db_path))
            store.set_habits("pet-pre-01", {"brush_morning": "07:30"}, now=2000)
            self.assertEqual(store.get_habits("pet-pre-01")["brush_morning"], "07:30")

            # Cascade delete cleans up device_voice_prefs row.
            with connect(db_path) as db:
                db.execute("DELETE FROM devices WHERE device_id=?", ("pet-pre-01",))
                db.commit()
                remaining = db.execute("SELECT COUNT(*) FROM device_voice_prefs").fetchone()[0]
            self.assertEqual(remaining, 0)


class HabitRemindersStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "pet.sqlite3"
        self.pet_store = PetStore(str(self.db_path))
        self.pet_store.enroll_device("pet-h1", DEVICE_TOKEN_1)
        self.pet_store.enroll_device("pet-h2", DEVICE_TOKEN_2)
        self.settings = Settings(database=str(self.db_path))
        self.store = VoicePrefsStore(str(self.db_path), self.settings, clock=lambda: 1_793_600_000.0)

    def test_alias_and_constants(self):
        self.assertIs(VoicePrefsStore, MailboxStore)
        self.assertEqual(HABIT_KEYS, ("brush_morning", "brush_evening", "story_bedtime", "english_daily"))
        self.assertEqual(HABIT_LABELS["brush_morning"], "早起刷牙")
        self.assertEqual(HABIT_LABELS["brush_evening"], "睡前刷牙")
        self.assertEqual(HABIT_LABELS["story_bedtime"], "睡前绘本")
        self.assertEqual(HABIT_LABELS["english_daily"], "每日学词")

    def test_get_set_habits_validation_and_prefs_preservation(self):
        self.assertEqual(self.store.get_habits("pet-h1"), {k: "" for k in HABIT_KEYS})

        self.store.set_prefs("pet-h1", weather_city="成都", tts_voice="zh-CN-YunxiaNeural", now=100)
        saved = self.store.set_habits(
            "pet-h1",
            {
                "brush_morning": "07:30",
                "brush_evening": "20:45",
                "story_bedtime": "21:00",
                "english_daily": "",
            },
            now=200,
        )
        self.assertEqual(
            saved,
            {
                "brush_morning": "07:30",
                "brush_evening": "20:45",
                "story_bedtime": "21:00",
                "english_daily": "",
            },
        )
        self.assertEqual(self.store.get_habits("pet-h1"), saved)
        # City and voice prefs stay intact after set_habits.
        prefs = self.store.get_prefs("pet-h1")
        self.assertEqual(prefs["weather_city"], "成都")
        self.assertEqual(prefs["tts_voice"], "zh-CN-YunxiaNeural")

        # Updating city/voice prefs preserves saved habits.
        self.store.set_prefs("pet-h1", weather_city="杭州", tts_voice="zh-CN-XiaoxiaoNeural", now=300)
        self.assertEqual(self.store.get_habits("pet-h1"), saved)

        # Device isolation.
        self.assertEqual(self.store.get_habits("pet-h2"), {k: "" for k in HABIT_KEYS})

        # Invalid times and unknown keys rejected.
        for bad in (
            {"brush_morning": "7:30"},
            {"brush_morning": "24:00"},
            {"brush_morning": "12:60"},
            {"brush_morning": "07:30:00"},
            {"brush_morning": "not-a-time"},
            {"brush_morning": 730},
            {"brush_morning": True},
            {"unknown_habit": "08:00"},
        ):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.store.set_habits("pet-h1", bad)

    def test_active_habit_hint_window_midnight_wrap_and_disabled(self):
        # Disabled returns None.
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "07:30"))

        self.store.set_habits("pet-h1", {"brush_morning": "07:30", "english_daily": ""})
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "07:24"))
        self.assertEqual(self.store.active_habit_hint("pet-h1", "07:25"), HABIT_HINTS["brush_morning"])
        self.assertEqual(self.store.active_habit_hint("pet-h1", "07:30"), HABIT_HINTS["brush_morning"])
        self.assertEqual(self.store.active_habit_hint("pet-h1", "07:50"), HABIT_HINTS["brush_morning"])
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "07:51"))

        # Custom window_min.
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "07:41", window_min=10))
        self.assertEqual(self.store.active_habit_hint("pet-h1", "07:40", window_min=10), HABIT_HINTS["brush_morning"])

        # Midnight wrap forward: habit at 23:55, now at 00:05 (+10) / 00:15 (+20) / 00:16 (+21).
        self.store.set_habits("pet-h1", {"story_bedtime": "23:55"})
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "23:49"))
        self.assertEqual(self.store.active_habit_hint("pet-h1", "23:50"), HABIT_HINTS["story_bedtime"])
        self.assertEqual(self.store.active_habit_hint("pet-h1", "00:05"), HABIT_HINTS["story_bedtime"])
        self.assertEqual(self.store.active_habit_hint("pet-h1", "00:15"), HABIT_HINTS["story_bedtime"])
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "00:16"))

        # Midnight wrap backward: habit at 00:02, now at 23:57 (-5) / 23:58 (-4) / 23:56 (-6).
        self.store.set_habits("pet-h1", {"brush_evening": "00:02"})
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "23:56"))
        self.assertEqual(self.store.active_habit_hint("pet-h1", "23:57"), HABIT_HINTS["brush_evening"])
        self.assertEqual(self.store.active_habit_hint("pet-h1", "23:58"), HABIT_HINTS["brush_evening"])
        self.assertEqual(self.store.active_habit_hint("pet-h1", "00:22"), HABIT_HINTS["brush_evening"])
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "00:23"))

        # Invalid local_hhmm fails safely.
        self.assertIsNone(self.store.active_habit_hint("pet-h1", "bad"))


class PersonaAndVoiceHabitTests(unittest.TestCase):
    def test_persona_build_system_prompt_extended_english_and_habit_hint(self):
        summary = {
            "name": "团团",
            "trait": "gentle",
            "english": {
                "learned": 30,
                "mastered": 12,
                "hanzi_learned": 18,
                "poetry_learned": 5,
                "stars": 24,
            },
        }
        hint = HABIT_HINTS["brush_morning"]
        prompt = persona.build_system_prompt(summary, None, ["讲故事"], habit_hint=hint)
        self.assertIn("小朋友已经学了30个英语单词，掌握了12个。", prompt)
        self.assertIn("认识了18个汉字", prompt)
        self.assertIn("读过5首古诗", prompt)
        self.assertIn("集齐了24颗小星星", prompt)
        self.assertIn(hint, prompt)

        # Zero, negative, and bool values are ignored cleanly.
        zero_summary = {
            "name": "团团",
            "trait": "gentle",
            "english": {
                "learned": 10,
                "mastered": 2,
                "hanzi_learned": 0,
                "poetry_learned": -3,
                "stars": True,
            },
        }
        base = persona.build_system_prompt(zero_summary, None, [], habit_hint="   ")
        self.assertIn("小朋友已经学了10个英语单词，掌握了2个。", base)
        self.assertNotIn("汉字", base)
        self.assertNotIn("古诗", base)
        self.assertNotIn("小星星", base)
        self.assertNotIn("日常习惯提醒", base)

    def test_voice_open_chat_injects_active_habit_hint_and_clears_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.sqlite3"
            settings = Settings(database=str(db_path), voice_token=VOICE_TOKEN, timezone="Asia/Shanghai")
            app = create_app(db_path, settings=settings)
            app.state.pet_store.enroll_device("pet-v17-h", DEVICE_TOKEN_1)

            now = [datetime(2026, 12, 9, 7, 35, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()]
            app.state.voice_turns.clock = lambda: now[0]
            app.state.voice_turns.open_chat.clock = lambda: now[0]
            app.state.mailbox.set_habits("pet-v17-h", {"brush_morning": "07:30"})

            with connect(str(db_path)) as db:
                policy.update(
                    db, "pet-v17-h", base_rev=0, changes={}, open_chat=True,
                    llm_actions=list(policy.DEFAULT_LLM_ACTIONS), now=int(now[0]), ip="127.0.0.1",
                )
                db.commit()

            fake = FakeChatProvider()
            fake.script(
                ChatReply(text="早上好呀，我们先去刷刷亮晶晶的小牙齿吧。"),
                ChatReply(text="太阳公公出来啦，今天天气真舒服。"),
                ChatReply(text="小兔子最爱吃脆脆的胡萝卜。"),
            )
            app.state.chat_provider = fake

            # Turn 1 (07:35): within [-5, +20] of 07:30 -> habit hint injected.
            r1 = app.state.voice_turns.turn(
                "pet-v17-h", json.dumps({"text": "早上好呀团团", "turn_id": "v17habit001"}).encode(),
            )
            self.assertEqual(r1["kind"], "open_chat")
            self.assertIn(HABIT_HINTS["brush_morning"], fake.calls[0][0])

            # Turn 2 via turn_stream (07:45): still within window -> habit hint injected.
            now[0] = datetime(2026, 12, 9, 7, 45, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
            streamed = list(app.state.voice_turns.turn_stream(
                "pet-v17-h", json.dumps({"text": "今天会很暖和吗", "turn_id": "v17habit002"}).encode(),
            ))
            self.assertEqual(streamed[0]["kind"], "open_chat")
            self.assertIn(HABIT_HINTS["brush_morning"], fake.calls[1][0])

            # Turn 3 (10:00): outside window -> no habit hint, and no leftover context.
            now[0] = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
            r3 = app.state.voice_turns.turn(
                "pet-v17-h", json.dumps({"text": "小兔子喜欢吃什么", "turn_id": "v17habit003"}).encode(),
            )
            self.assertEqual(r3["kind"], "open_chat")
            self.assertNotIn("日常习惯提醒", fake.calls[2][0])


class ParentPanelTrendsAndHabitsTests(S3Base):
    def setUp(self):
        super().setUp()
        self.app.state.parent_panel.clock = lambda: self.now
        self.app.state.mailbox.clock = lambda: self.now
        self.auth = ParentAuth(self.path, self.settings, clock=lambda: self.now)
        self.auth.create_account("parent", PASSWORD, self.secret, code_at(self.secret, self.now))
        self.app.state.parent_auth = self.auth
        self.now += 30

    def get(self, url: str, **kw):
        return self.client.get(url, follow_redirects=False, **kw)

    def signin(self):
        page = self.get("/parent/login")
        self.assertEqual(page.status_code, 200)
        res = self.client.post(
            "/parent/login",
            data={
                "username": "parent",
                "password": PASSWORD,
                "otp": code_at(self.secret, self.now),
                "csrf": _field(page.text, "csrf"),
            },
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 303, res.text)
        self.csrf = self.client.cookies.get("__Host-pet_csrf")
        self.assertTrue(self.csrf)

    def post(self, url: str, data=None, *, csrf: bool = True, headers=None):
        payload = dict(data or {})
        if csrf:
            payload.setdefault("csrf", self.csrf)
        return self.client.post(url, data=payload, follow_redirects=False, headers=headers or {})

    def test_overview_empty_trend_and_7_day_svg_chart_and_extended_english(self):
        self.signin()
        # Empty state before any daily_summaries.
        empty_res = self.get(BASE)
        self.assertEqual(empty_res.status_code, 200)
        self.assertIn("成长趋势", empty_res.text)
        self.assertIn("暂无近 7 日成长记录", empty_res.text)
        self.assertNotIn("<svg", empty_res.text)
        self.assertNotIn("style=", empty_res.text)

        # Upload state and populate 9 daily_summaries rows (only newest 7 should be plotted).
        self.put_state(self.snapshot())
        with connect(self.path) as db:
            db.execute("DELETE FROM daily_summaries WHERE device_id=?", (DEVICE,))
            for offset in range(9):
                day_num = 20753 + offset
                db.execute(
                    "INSERT INTO daily_summaries(device_id,day,feeds,greetings,books,games,choices,last_book,last_game) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (DEVICE, day_num, offset + 1, 1, offset % 3 + 1, 2, 0, 1002, 0),
                )
            extended_eng = {
                "learned": 45,
                "mastered": 20,
                "total": 500,
                "units_done": 5,
                "review_due": 2,
                "review_words": ["apple"],
                "hanzi_learned": 16,
                "poetry_learned": 4,
                "stars": 33,
            }
            db.execute(
                "UPDATE device_state SET english_json=? WHERE device_id=?",
                (json.dumps(extended_eng), DEVICE),
            )
            db.commit()

        res = self.get(BASE)
        self.assertEqual(res.status_code, 200)
        csp = res.headers["content-security-policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertIn("style-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)

        html = res.text
        self.assertIn("成长趋势", html)
        self.assertIn('<svg class="trend-svg" viewBox="0 0 560 190"', html)
        self.assertEqual(html.count('class="trend-label"'), 7)
        self.assertEqual(html.count('class="trend-bar-care"'), 7)
        self.assertEqual(html.count('class="trend-bar-play"'), 7)
        self.assertIn("互动/照顾", html)
        self.assertIn("阅读/游戏", html)
        # Extended learning fields shown cleanly on Overview.
        self.assertIn("识字 16 字", html)
        self.assertIn("古诗 4 首", html)
        self.assertIn("星星 33 颗", html)
        # Strict CSP: zero inline style=, zero inline script, zero onclick/onload.
        self.assertNotIn("style=", html)
        self.assertNotIn("onclick=", html.lower())
        self.assertNotIn("onload=", html.lower())
        self.assertNotIn("<script>", html.lower())

    def test_profile_habits_form_round_trip_csrf_and_validation(self):
        # Anonymous POST redirects to login.
        anon = self.client.post(f"{BASE}/habits", data={"csrf": "x"}, follow_redirects=False)
        self.assertEqual((anon.status_code, anon.headers["location"]), (303, "/parent/login"))

        self.signin()
        prof = self.get(f"{BASE}/profile")
        self.assertEqual(prof.status_code, 200)
        self.assertIn("日常习惯温柔提醒", prof.text)
        self.assertIn(f'action="{BASE}/habits"', prof.text)
        for key in HABIT_KEYS:
            self.assertIn(f'name="{key}"', prof.text)
        self.assertNotIn("style=", prof.text)

        # Missing or bad CSRF and cross-origin rejected with 403.
        for data in ({}, {"csrf": "wrong"}, {"csrf": self.csrf[:-1] + "x"}):
            self.assertEqual(self.client.post(f"{BASE}/habits", data=data, follow_redirects=False).status_code, 403)
        self.assertEqual(
            self.post(f"{BASE}/habits", {"brush_morning": "07:30"}, headers={"Origin": "https://evil.example"}).status_code,
            403,
        )

        # Save valid habits.
        saved = self.post(
            f"{BASE}/habits",
            {
                "brush_morning": "07:30",
                "brush_evening": "20:30",
                "story_bedtime": "21:00",
                "english_daily": "17:15",
            },
        )
        self.assertEqual(saved.status_code, 303)
        self.assertEqual(saved.headers["location"], f"{BASE}/profile?msg=habits_saved")

        after = self.get(f"{BASE}/profile?msg=habits_saved")
        self.assertEqual(after.status_code, 200)
        self.assertIn("日常习惯温柔提醒已保存", after.text)
        self.assertIn('name="brush_morning" value="07:30"', after.text)
        self.assertIn('name="brush_evening" value="20:30"', after.text)
        self.assertIn('name="story_bedtime" value="21:00"', after.text)
        self.assertIn('name="english_daily" value="17:15"', after.text)
        self.assertNotIn("style=", after.text)

        # Invalid time rejected with 422 without reflecting input.
        bad = self.post(f"{BASE}/habits", {"brush_morning": XSS, "brush_evening": "25:99"})
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn("alert(1)", bad.text)
        self.assertNotIn("25:99", bad.text)

        # Disabling by clearing values works.
        cleared = self.post(
            f"{BASE}/habits",
            {"brush_morning": "", "brush_evening": "", "story_bedtime": "", "english_daily": ""},
        )
        self.assertEqual(cleared.status_code, 303)
        self.assertEqual(self.app.state.mailbox.get_habits(DEVICE), {k: "" for k in HABIT_KEYS})

        # Revoked device cannot update habits (409).
        self.assertEqual(self.post(f"{BASE}/revoke").status_code, 303)
        self.assertEqual(self.post(f"{BASE}/habits", {"brush_morning": "07:30"}).status_code, 409)

    def test_parent_panel_contracts_and_zero_middle_dot(self):
        self.signin()
        self.put_state(self.snapshot())
        for url in ("/parent/devices", BASE, f"{BASE}/profile", f"{BASE}/memory", f"{BASE}/notes", "/parent/audit"):
            res = self.get(url)
            self.assertEqual(res.status_code, 200, url)
            text = res.text
            for word in ("声音包", "内容包", "open_chat", "SELECT_VOICE_PACK", "SET_PARENT_SETTINGS"):
                self.assertNotIn(word, text.replace("<title>", ""), (url, word))
        for url in (f"{BASE}/voice", f"{BASE}/content", f"{BASE}/settings", f"{BASE}/policy"):
            self.assertEqual(self.get(url).status_code, 404, url)

        # Zero U+00B7 in all newly created / modified files (excluding legacy V5 lines in render.py).
        checked_files = (
            "services/pet_learning/migrations/011_habit_reminders.sql",
            "services/pet_learning/mailbox.py",
            "services/pet_learning/persona.py",
            "services/pet_learning/voice.py",
            "services/pet_learning/panel/views.py",
            "services/pet_learning/panel/static/panel.css",
            "tests/test_v17_phase_b_trends_and_habits.py",
        )
        for rel in checked_files:
            content = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("\u00b7", content, f"U+00B7 found in {rel}")

        # Zero U+00B7 in all new/updated render helpers.
        trend_html = str(render.growth_trend_card([{"day": 20761, "feeds": 2, "greetings": 1, "books": 1, "games": 2}]))
        self.assertNotIn("\u00b7", trend_html)
        self.assertNotIn("style=", trend_html)
        dash_html = str(render.growth_dashboard_card(
            DEVICE,
            {
                "state": {
                    "english": {
                        "learned": 10, "mastered": 5, "total": 100,
                        "hanzi_learned": 8, "poetry_learned": 2, "stars": 11,
                    },
                },
                "today": {"feeds": 1, "books": 2, "games": 3},
            },
            unread_mail=0,
            prefs={"weather_city": "上海"},
        ))
        self.assertNotIn("\u00b7", dash_html)
        self.assertNotIn("style=", dash_html)


if __name__ == "__main__":
    unittest.main()
