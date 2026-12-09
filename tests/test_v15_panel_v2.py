"""Tests for Parent Panel 2.0: Growth Dashboard, Parent Mailbox UI, and City/Voice Prefs."""
from __future__ import annotations

import base64
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s3_support import DEVICE, PASSWORD, S3Base  # noqa: E402
from services.pet_learning.auth import ParentAuth  # noqa: E402
from services.pet_learning.db import connect  # noqa: E402
from services.pet_learning.mailbox import CITIES, SENDER_LABELS, VOICES, MailboxStore  # noqa: E402
from services.pet_learning.memory_codec import Day, Growth, Memory  # noqa: E402
from services.pet_learning.panel import render  # noqa: E402
from services.pet_learning.totp import code_at  # noqa: E402

BASE = f"/parent/devices/{DEVICE}"
XSS = "<script>alert(1)</script>"
SAMPLE_ENGLISH = {
    "learned": 42,
    "mastered": 18,
    "total": 500,
    "units_done": 4,
    "review_due": 3,
    "review_words": ["apple", "tiger", "bus"],
}


def field(html: str, name: str) -> str:
    match = re.search(rf'name="{name}" value="([^"]*)"', html)
    assert match is not None, f"missing field {name}"
    return match.group(1)


class PanelV2Base(S3Base):
    def setUp(self):
        super().setUp()
        self.app.state.parent_panel.clock = lambda: self.now
        if not hasattr(self.app.state, "mailbox"):
            self.app.state.mailbox = MailboxStore(self.path, self.settings, clock=lambda: self.now)
        else:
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
                "csrf": field(page.text, "csrf"),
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

    def upload_activity(self, *, feeds: int = 3, books: int = 2, games: int = 4, english=None):
        snap = self.snapshot()
        mem = Memory(1, Day(20761, feeds, 1, books, games, 0, 1002, 0), Day(), Growth(2, 4, 0, 5, 0), (), (1002,))
        snap["memory_b64"] = base64.b64encode(mem.encode()).decode()
        if english is not None:
            snap["english"] = english
        self.put_state(snap)


class GrowthDashboardTests(PanelV2Base):
    def setUp(self):
        super().setUp()
        self.signin()

    def test_growth_dashboard_renders_kpis_english_bar_mailbox_link_and_city(self):
        self.upload_activity(feeds=3, books=2, games=4, english=SAMPLE_ENGLISH)
        self.app.state.mailbox.send(DEVICE, "妈妈", "晚上一起读绘本吧")

        res = self.get(BASE)
        self.assertEqual(res.status_code, 200)
        html = res.text
        self.assertIn("成长概览", html)
        self.assertIn("kpi-grid", html)
        self.assertIn("今日喂食", html)
        self.assertIn("今日绘本", html)
        self.assertIn("今日游戏", html)
        self.assertIn("未读留言", html)
        self.assertIn('<span class="kpi-val">3</span><span class="kpi-label">今日喂食</span>', html)
        self.assertIn('<span class="kpi-val">2</span><span class="kpi-label">今日绘本</span>', html)
        self.assertIn('<span class="kpi-val">4</span><span class="kpi-label">今日游戏</span>', html)
        self.assertIn(f'<a class="kpi" href="{BASE}/mailbox"><span class="kpi-val">1</span><span class="kpi-label">未读留言</span></a>', html)
        self.assertIn('<progress value="42" max="500">8%</progress>', html)
        self.assertIn("已学 42 / 500 词", html)
        self.assertIn("已掌握 18 词", html)
        self.assertIn("天气城市", html)
        self.assertIn("上海", html)
        self.assertIn(f"{BASE}/profile#prefs", html)
        # Unread pill badge shown in tab bar
        self.assertIn('<span class="pill-count">1</span>', html)
        self.assertIn("留言条", html)
        # Strictly CSP compliant: zero inline style= attributes
        self.assertNotIn("style=", html)

    def test_growth_dashboard_without_state_or_english_is_graceful(self):
        res = self.get(BASE)
        self.assertEqual(res.status_code, 200)
        html = res.text
        self.assertIn("成长概览", html)
        self.assertIn("英语学习进度尚未同步。", html)
        self.assertNotIn("pill-count", html)
        self.assertNotIn("style=", html)

    def test_device_overview_backward_compatible_signature(self):
        # Calling device_overview with original 4 positional arguments still works.
        d = {
            "device": {
                "device_id": DEVICE,
                "status": "active",
                "last_seen_at": self.now,
                "enrolled_at": self.now - 100,
                "fw_version": "pet-2026.11.04",
            },
            "state": None,
            "commands": [],
        }
        rendered = str(render.device_overview(d, self.now, "Asia/Shanghai", "csrf-tok"))
        self.assertIn("成长概览", rendered)
        self.assertIn("上海", rendered)


class MailboxPanelTests(PanelV2Base):
    def test_anonymous_mailbox_routes_redirect_to_login(self):
        self.assertEqual((self.get(f"{BASE}/mailbox").status_code,
                          self.get(f"{BASE}/mailbox").headers["location"]), (303, "/parent/login"))
        for url in (f"{BASE}/mailbox", f"{BASE}/mailbox/1/delete", f"{BASE}/prefs"):
            res = self.client.post(url, data={"csrf": "x"}, follow_redirects=False)
            self.assertEqual((res.status_code, res.headers["location"]), (303, "/parent/login"), url)

    def test_mailbox_send_list_read_and_delete_flow(self):
        self.signin()
        empty = self.get(f"{BASE}/mailbox")
        self.assertEqual(empty.status_code, 200)
        self.assertIn("家长留言条", empty.text)
        self.assertIn("来信", empty.text)
        self.assertIn("听留言", empty.text)
        self.assertIn("暂无留言", empty.text)
        for label in SENDER_LABELS:
            self.assertIn(label, empty.text)

        # Send a message
        sent = self.post(f"{BASE}/mailbox", {"sender": "妈妈", "text": "宝贝记得按时喝水，晚上给你讲故事"})
        self.assertEqual(sent.status_code, 303)
        self.assertEqual(sent.headers["location"], f"{BASE}/mailbox?msg=mail_sent")

        page = self.get(f"{BASE}/mailbox?msg=mail_sent")
        self.assertEqual(page.status_code, 200)
        self.assertIn("留言已发送", page.text)
        self.assertIn("宝贝记得按时喝水，晚上给你讲故事", page.text)
        self.assertIn("mail-unread", page.text)
        self.assertIn("未读", page.text)
        self.assertIn('<span class="pill-count">1</span>', page.text)

        msgs = self.app.state.mailbox.list_messages(DEVICE)
        self.assertEqual(len(msgs), 1)
        msg_id = msgs[0]["id"]

        # Child reads the message on device
        popped = self.app.state.mailbox.pop_next_unread(DEVICE, now=self.now + 10)
        self.assertIsNotNone(popped)

        after_read = self.get(f"{BASE}/mailbox").text
        self.assertIn("mail-read", after_read)
        self.assertIn("已听", after_read)
        self.assertNotIn("pill-count", after_read)

        # Delete the message
        deleted = self.post(f"{BASE}/mailbox/{msg_id}/delete")
        self.assertEqual(deleted.status_code, 303)
        self.assertEqual(deleted.headers["location"], f"{BASE}/mailbox?msg=mail_deleted")
        self.assertIn("留言已删除", self.get(f"{BASE}/mailbox?msg=mail_deleted").text)
        self.assertEqual(self.app.state.mailbox.list_messages(DEVICE), [])

        # Deleting missing or malformed msg_id returns 404
        self.assertEqual(self.post(f"{BASE}/mailbox/{msg_id}/delete").status_code, 404)
        self.assertEqual(self.post(f"{BASE}/mailbox/not-a-num/delete").status_code, 404)
        self.assertEqual(self.post(f"{BASE}/mailbox/0/delete").status_code, 404)

    def test_mailbox_csrf_and_origin_enforcement(self):
        self.signin()
        for url in (f"{BASE}/mailbox", f"{BASE}/mailbox/1/delete", f"{BASE}/prefs"):
            for data in ({}, {"csrf": "wrong"}, {"csrf": self.csrf[:-1] + "x"}):
                res = self.client.post(url, data=data, follow_redirects=False)
                self.assertEqual(res.status_code, 403, (url, data))
        evil = self.post(f"{BASE}/mailbox", {"sender": "妈妈", "text": "你好"},
                         headers={"Origin": "https://evil.example"})
        self.assertEqual(evil.status_code, 403)
        self.assertEqual(self.app.state.mailbox.list_messages(DEVICE), [])

    def test_mailbox_safety_block_and_validation(self):
        self.signin()
        bad_texts = [
            "",
            "   ",
            "字" * 141,
            "打我电话 13812345678",
            "去看看 https://evil.example",
            "bad\x00char",
        ]
        for text in bad_texts:
            res = self.post(f"{BASE}/mailbox", {"sender": "爸爸", "text": text})
            self.assertEqual(res.status_code, 422, repr(text))
            self.assertNotIn("13812345678", res.text)
            self.assertNotIn("evil.example", res.text)
        self.assertEqual(self.app.state.mailbox.list_messages(DEVICE), [])

    def test_mailbox_xss_is_escaped(self):
        self.signin()
        # Even if a message containing HTML chars is stored directly in SQLite, render.py escapes it.
        with connect(self.path) as db:
            db.execute(
                "INSERT INTO parent_mailbox(device_id, sender, message_text, created_at, read_at) "
                "VALUES(?, ?, ?, ?, NULL)",
                (DEVICE, "<b>妈妈</b>", XSS, self.now),
            )
        html = self.get(f"{BASE}/mailbox").text
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<b>妈妈</b>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&lt;b&gt;妈妈&lt;/b&gt;", html)

    def test_revoked_device_cannot_send_or_change_prefs_but_can_delete(self):
        self.signin()
        msg = self.app.state.mailbox.send(DEVICE, "妈妈", "早点睡觉")
        self.assertEqual(self.post(f"{BASE}/revoke").status_code, 303)
        self.assertEqual(self.post(f"{BASE}/mailbox", {"sender": "妈妈", "text": "你好"}).status_code, 409)
        self.assertEqual(
            self.post(f"{BASE}/prefs", {"weather_city": "杭州", "tts_voice": VOICES[0][0]}).status_code, 409
        )
        self.assertIn("设备已撤销", self.get(f"{BASE}/mailbox").text)
        self.assertEqual(self.post(f"{BASE}/mailbox/{msg['id']}/delete").status_code, 303)


class PrefsPanelTests(PanelV2Base):
    def setUp(self):
        super().setUp()
        self.signin()

    def test_profile_renders_prefs_and_saves_city_and_voice(self):
        html = self.get(f"{BASE}/profile").text
        self.assertIn("城市天气与播报音色", html)
        self.assertIn(f'action="{BASE}/prefs"', html)
        for city in ("上海", "北京", "杭州", "成都"):
            self.assertIn(city, html)
        for voice_id, label in VOICES:
            self.assertIn(voice_id, html)
            self.assertIn(label, html)
        # Must not re-introduce forbidden firmware-unsupported phrasing
        self.assertNotIn("声音包", html)

        saved = self.post(f"{BASE}/prefs", {"weather_city": "杭州", "tts_voice": "zh-CN-YunxiaNeural"})
        self.assertEqual(saved.status_code, 303)
        self.assertEqual(saved.headers["location"], f"{BASE}/profile?msg=prefs_saved")

        prefs = self.app.state.mailbox.get_prefs(DEVICE)
        self.assertEqual(prefs["weather_city"], "杭州")
        self.assertEqual(prefs["tts_voice"], "zh-CN-YunxiaNeural")
        self.assertAlmostEqual(prefs["weather_lat"], CITIES["杭州"][0], places=2)

        after = self.get(f"{BASE}/profile?msg=prefs_saved").text
        self.assertIn("天气城市与播报音色已保存", after)
        self.assertIn('<option value="杭州" selected>杭州</option>', after)
        self.assertIn('<option value="zh-CN-YunxiaNeural" selected>', after)

        # Overview growth card reflects updated weather city
        overview = self.get(BASE).text
        self.assertIn('<span class="badge wait">杭州</span>', overview)

    def test_invalid_city_or_voice_rejected_without_reflection(self):
        for payload in (
            {"weather_city": "火星", "tts_voice": VOICES[0][0]},
            {"weather_city": "上海", "tts_voice": XSS},
            {"weather_city": XSS, "tts_voice": "bad"},
        ):
            res = self.post(f"{BASE}/prefs", payload)
            self.assertEqual(res.status_code, 422, payload)
            self.assertNotIn("alert(1)", res.text)
            self.assertNotIn("火星", res.text)
        self.assertEqual(self.app.state.mailbox.get_prefs(DEVICE)["weather_city"], "上海")


class SecurityAndHygieneTests(PanelV2Base):
    def test_css_is_self_contained_and_has_v2_classes(self):
        css = (ROOT / "services" / "pet_learning" / "panel" / "static" / "panel.css").read_text(encoding="utf-8")
        for token in (".kpi-grid", ".kpi", ".bar-track", ".bar-fill", ".mail-item", ".mail-unread",
                      ".mail-read", ".pill-count", "progress"):
            self.assertIn(token, css)
        self.assertNotIn("http://", css)
        self.assertNotIn("https://", css)
        self.assertNotIn("@import", css)
        self.assertNotIn("\u00b7", css)

    def test_csp_headers_and_zero_inline_styles_or_new_middle_dots(self):
        self.signin()
        self.upload_activity(feeds=1, books=2, games=3, english=SAMPLE_ENGLISH)
        self.app.state.mailbox.send(DEVICE, "爸爸", "今天真棒")
        for url in (BASE, f"{BASE}/mailbox", f"{BASE}/profile"):
            res = self.get(url)
            self.assertEqual(res.status_code, 200, url)
            self.assertEqual(res.headers["cache-control"], "no-store")
            self.assertEqual(res.headers["x-frame-options"], "DENY")
            csp = res.headers["content-security-policy"]
            self.assertIn("default-src 'none'", csp)
            self.assertIn("style-src 'self'", csp)
            self.assertNotIn("unsafe-inline", csp)
            self.assertNotIn("style=", res.text, url)

        # Verify zero U+00B7 in views.py, panel.css, and newly added render helpers
        views_src = (ROOT / "services" / "pet_learning" / "panel" / "views.py").read_text(encoding="utf-8")
        self.assertNotIn("\u00b7", views_src)
        self.assertNotIn("\u00b7", str(render.device_tabs(DEVICE, "mailbox", unread_mail=2)))
        self.assertNotIn("\u00b7", str(render.growth_dashboard_card(
            DEVICE, {"state": {"english": SAMPLE_ENGLISH}, "today": {"feeds": 1, "books": 2, "games": 3}},
            unread_mail=1, prefs={"weather_city": "上海"})))
        self.assertNotIn("\u00b7", str(render.mailbox_page(
            {"device_id": DEVICE, "status": "active"},
            [{"id": 1, "sender": "妈妈", "text": "加油", "created_at": self.now, "read_at": None}],
            "Asia/Shanghai", "tok", SENDER_LABELS)))


if __name__ == "__main__":
    unittest.main()
