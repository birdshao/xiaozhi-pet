"""Tests for 500-word English learning progress sync, validation, clear, and parent panel rendering."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s3_support import DEVICE, S3Base, TOKEN  # noqa: E402
from services.pet_learning import commands  # noqa: E402
from services.pet_learning.db import connect  # noqa: E402
from services.pet_learning.panel import render  # noqa: E402

BASE = f"/parent/devices/{DEVICE}"
SAMPLE_ENGLISH = {
    "learned": 42,
    "mastered": 18,
    "total": 500,
    "units_done": 4,
    "review_due": 3,
    "review_words": ["apple", "tiger", "bus"],
}


class EnglishSyncAndPanelTests(S3Base):
    def setUp(self):
        super().setUp()
        self.app.state.parent_panel.clock = lambda: self.now
        self.login()

    def put_raw(self, body, *, advance=11):
        self.now += advance
        return self.client.put(
            f"/v1/devices/{DEVICE}/state",
            json=body,
            headers={"Authorization": f"Bearer {TOKEN}"},
        )

    def get_html(self, url):
        res = self.client.get(url, follow_redirects=False)
        self.assertEqual(res.status_code, 200, url)
        return res.text

    def test_sync_without_english_is_backward_compatible(self):
        self.put_state(self.snapshot())
        self.assertEqual(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE), [(None,)])
        mem_api = self.client.get(f"/v1/parent/devices/{DEVICE}/memories").json()
        self.assertIsNone(mem_api["english"])

        memory_html = self.get_html(f"{BASE}/memory")
        self.assertIn("英语学习进度", memory_html)
        self.assertIn("设备尚未同步英语学习进度。", memory_html)

        overview_html = self.get_html(BASE)
        self.assertIn("英语进度", overview_html)
        self.assertIn("尚未同步", overview_html)

        # Explicit null is also accepted cleanly.
        snap_null = self.snapshot()
        snap_null["english"] = None
        self.assertEqual(self.put_state(snap_null)["result"], "accepted")
        self.assertEqual(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE), [(None,)])

    def test_omitting_english_preserves_existing_progress(self):
        first = self.snapshot()
        first["english"] = dict(SAMPLE_ENGLISH)
        self.put_state(first)

        # Later upload from older firmware (without "english") preserves stored progress.
        second = self.snapshot()
        self.put_state(second)
        row = self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0]
        self.assertIsNotNone(row)
        self.assertEqual(json.loads(row), SAMPLE_ENGLISH)

    def test_sync_valid_english_persists_and_renders_panel(self):
        snap = self.snapshot()
        snap["english"] = {
            "learned": 42,
            "mastered": 18,
            "total": 500,
            "units_done": 4,
            "review_due": 3,
            "review_words": ["  apple  ", "ice cream", "t-shirt", "it's"],
        }
        reply = self.put_state(snap)
        self.assertEqual(reply["result"], "accepted")

        stored = json.loads(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])
        self.assertEqual(stored["learned"], 42)
        self.assertEqual(stored["mastered"], 18)
        self.assertEqual(stored["total"], 500)
        self.assertEqual(stored["units_done"], 4)
        self.assertEqual(stored["review_due"], 3)
        self.assertEqual(stored["review_words"], ["apple", "ice cream", "t-shirt", "it's"])

        mem_api = self.client.get(f"/v1/parent/devices/{DEVICE}/memories").json()
        self.assertEqual(mem_api["english"], stored)

        # Volatile update under the same generation updates english_json without conflict.
        same_gen = dict(snap, english=dict(SAMPLE_ENGLISH))
        self.assertEqual(self.put_state(same_gen, advance=1)["result"], "duplicate")
        stored2 = json.loads(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])
        self.assertEqual(stored2, SAMPLE_ENGLISH)

        # Parent Memory page rendering.
        html = self.get_html(f"{BASE}/memory")
        self.assertIn("英语学习进度", html)
        self.assertIn('<progress value="42" max="500">8%</progress>', html)
        self.assertIn("已学 42 / 500 词", html)
        self.assertIn("8%", html)
        self.assertIn("已掌握 18 词", html)
        self.assertIn("已完成 4 单元", html)
        self.assertIn("待复习 3 词", html)
        self.assertIn("今日待复习词", html)
        for word in ("apple", "tiger", "bus"):
            self.assertIn(f'<span class="badge wait">{word}</span>', html)

        # Parent Device Overview page compact summary.
        overview = self.get_html(BASE)
        self.assertIn("英语进度", overview)
        self.assertIn("已学 42 / 500 词", overview)
        self.assertIn("已掌握 18 词", overview)
        self.assertIn("待复习 3 词", overview)

        # Zero middle-dot characters in rendered English UI components.
        card_html = str(render.english_progress_card(SAMPLE_ENGLISH))
        summary_html = str(render.english_summary({"english": SAMPLE_ENGLISH}))
        self.assertNotIn("\u00b7", card_html)
        self.assertNotIn("\u00b7", summary_html)
        self.assertNotIn("style=", card_html)

    def test_english_optional_review_words_and_boundary_percentages(self):
        snap = self.snapshot()
        snap["english"] = {
            "learned": 0,
            "mastered": 0,
            "total": 0,
            "units_done": 0,
            "review_due": 0,
        }
        self.put_state(snap)
        html = self.get_html(f"{BASE}/memory")
        self.assertIn("已学 0 / 0 词", html)
        self.assertIn("0%", html)
        self.assertIn("暂无待复习词", html)

        # Clamps progress bar percentage safely when learned > total.
        snap2 = self.snapshot()
        snap2["english"] = {
            "learned": 600,
            "mastered": 500,
            "total": 500,
            "units_done": 25,
            "review_due": 0,
            "review_words": [],
        }
        self.put_state(snap2)
        html2 = self.get_html(f"{BASE}/memory")
        self.assertIn('<progress value="500" max="500">100%</progress>', html2)
        self.assertIn("已学 600 / 500 词", html2)
        self.assertIn("100%", html2)

    def test_malformed_english_payloads_rejected(self):
        bad_cases = [
            "not-an-object",
            [],
            123,
            {},
            {**SAMPLE_ENGLISH, "learned": -1},
            {**SAMPLE_ENGLISH, "mastered": -5},
            {**SAMPLE_ENGLISH, "total": 10001},
            {**SAMPLE_ENGLISH, "units_done": 10001},
            {**SAMPLE_ENGLISH, "review_due": -1},
            {**SAMPLE_ENGLISH, "learned": True},
            {**SAMPLE_ENGLISH, "learned": 42.5},
            {**SAMPLE_ENGLISH, "total": "500"},
            {**SAMPLE_ENGLISH, "extra": 1},
            {k: v for k, v in SAMPLE_ENGLISH.items() if k != "review_due"},
            {**SAMPLE_ENGLISH, "review_words": "apple"},
            {**SAMPLE_ENGLISH, "review_words": None},
            {**SAMPLE_ENGLISH, "review_words": [123]},
            {**SAMPLE_ENGLISH, "review_words": [""]},
            {**SAMPLE_ENGLISH, "review_words": ["   "]},
            {**SAMPLE_ENGLISH, "review_words": ["a" * 25]},
            {**SAMPLE_ENGLISH, "review_words": ["word"] * 9},
            {**SAMPLE_ENGLISH, "review_words": ["<script>alert(1)</script>"]},
            {**SAMPLE_ENGLISH, "review_words": ['"><img src=x>']},
            {**SAMPLE_ENGLISH, "review_words": ["苹果"]},
            {**SAMPLE_ENGLISH, "review_words": ["bad\nword"]},
            {**SAMPLE_ENGLISH, "review_words": ["bad\u00b7word"]},
        ]
        for idx, bad in enumerate(bad_cases):
            with self.subTest(idx=idx, bad=bad):
                snap = self.snapshot()
                snap["english"] = bad
                res = self.put_raw(snap)
                self.assertEqual(res.status_code, 422, bad)
                self.assertEqual(res.json()["detail"], "INVALID_STATE")
        self.assertEqual(self.table("SELECT COUNT(*) FROM device_state"), [(0,)])

    def test_review_words_xss_escaped_in_panel_html(self):
        # First confirm normal ingest rejects XSS strings in review_words.
        bad = self.snapshot()
        bad["english"] = {**SAMPLE_ENGLISH, "review_words": ["<script>alert(1)</script>"]}
        self.assertEqual(self.put_raw(bad).status_code, 422)

        # Defense-in-depth: even if tampered JSON exists in SQLite, render.py escapes it via e().
        self.put_state(self.snapshot())
        tampered = {
            "learned": 10,
            "mastered": 5,
            "total": 500,
            "units_done": 1,
            "review_due": 2,
            "review_words": ["<script>alert(1)</script>", '"><img src=x onerror=alert(2)>'],
        }
        with connect(self.path) as db:
            db.execute("UPDATE device_state SET english_json=? WHERE device_id=?",
                       (json.dumps(tampered), DEVICE))

        html = self.get_html(f"{BASE}/memory")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&quot;&gt;&lt;img src=x onerror=alert(2)&gt;", html)

    def test_memory_clear_clears_english_json_and_respects_tombstone(self):
        snap1 = self.snapshot()
        snap1["english"] = dict(SAMPLE_ENGLISH)
        self.put_state(snap1)
        self.assertIsNotNone(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])

        # Parent triggers memory clear: english_json is immediately cleared.
        cleared = self.parent("DELETE", f"/v1/parent/devices/{DEVICE}/memories")
        self.assertEqual(cleared.status_code, 200, cleared.text)
        cid = cleared.json()["memory_clear"]["command"]["command_id"]
        self.assertEqual(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE), [(None,)])
        self.assertIn("设备尚未同步英语学习进度。", self.get_html(f"{BASE}/memory"))

        # Pending tombstone: subsequent snapshot carrying old english must not resurrect it.
        snap2 = self.snapshot()
        snap2["english"] = dict(SAMPLE_ENGLISH)
        self.put_state(snap2)
        self.assertEqual(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE), [(None,)])

        # Device confirms MEMORY_CLEAR applied: even if the receipt snapshot carried english, it stays cleared.
        snap3 = self.snapshot(receipts=[(cid, "applied")])
        snap3["english"] = dict(SAMPLE_ENGLISH)
        self.put_state(snap3)
        self.assertEqual(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE), [(None,)])
        self.assertIsNone(self.client.get(f"/v1/parent/devices/{DEVICE}/memories").json()["english"])

        # Next generation after applied receipt is accepted again.
        snap4 = self.snapshot()
        snap4["english"] = {
            "learned": 1,
            "mastered": 0,
            "total": 500,
            "units_done": 0,
            "review_due": 1,
            "review_words": ["cat"],
        }
        self.put_state(snap4)
        stored = json.loads(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])
        self.assertEqual(stored["learned"], 1)
        self.assertEqual(stored["review_words"], ["cat"])

    def test_late_applied_clear_after_resume_clears_english_json(self):
        snap1 = self.snapshot()
        snap1["english"] = dict(SAMPLE_ENGLISH)
        self.put_state(snap1)

        cid = self.parent("DELETE", f"/v1/parent/devices/{DEVICE}/memories").json()["memory_clear"]["command"]["command_id"]
        self.now += commands.CONFIRM_TTL + 1
        resumed = self.app.state.state_sync.resume(DEVICE, None)
        self.assertEqual(resumed, {"status": "resumed"})

        # Resumed sync repopulates english_json.
        snap2 = self.snapshot()
        snap2["english"] = dict(SAMPLE_ENGLISH)
        self.put_state(snap2)
        self.assertIsNotNone(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE)[0][0])

        # Late applied receipt arrives from device: english_json is cleared.
        snap3 = self.snapshot(receipts=[(cid, "applied")])
        self.put_state(snap3)
        self.assertEqual(self.table("SELECT english_json FROM device_state WHERE device_id=?", DEVICE), [(None,)])

    def test_008_migration_upgrades_pre_008_database(self):
        from services.pet_learning.db import MIGRATIONS, migrate
        old_db = Path(self.tmp.name) / "pre008.sqlite3"
        with connect(old_db) as db:
            for sql_file in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
                if int(sql_file.name[:3]) <= 7:
                    db.executescript(sql_file.read_text(encoding="utf-8"))
            db.execute("PRAGMA user_version=7")
        migrate(old_db)
        with connect(old_db) as db:
            cols = {r[1] for r in db.execute("PRAGMA table_info(device_state)").fetchall()}
            version = db.execute("PRAGMA user_version").fetchone()[0]
        self.assertIn("english_json", cols)
        self.assertGreaterEqual(version, 8)


if __name__ == "__main__":
    unittest.main()
