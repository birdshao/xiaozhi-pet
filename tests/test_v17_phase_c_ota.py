"""Tests for V17 Phase C Track C1: Safe Wi-Fi OTA release channel, API auth, and panel card."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s3_support import DEVICE, PASSWORD, TOKEN, S3Base  # noqa: E402
from services.pet_learning.auth import ParentAuth  # noqa: E402
from services.pet_learning.db import MIGRATIONS, connect, migrate  # noqa: E402
from services.pet_learning.ota import (  # noqa: E402
    OTA_MAX_BYTES,
    OTA_MIN_BATTERY_PCT,
    OTA_OFFSET,
    OTA_SLOT,
    OtaError,
    OtaStore,
    parse_semver,
)
from services.pet_learning.panel import render  # noqa: E402
from services.pet_learning.store import PetStore  # noqa: E402
from services.pet_learning.totp import code_at  # noqa: E402

VALID_SHA = "0123456789abcdef" * 4
VALID_URL = "https://ota.example.com/fw/2.6.0.bin"
XSS = "<script>alert(1)</script>"


class Migration012Tests(unittest.TestCase):
    def test_012_upgrades_pre_012_db_and_enforces_hardware_check_constraints(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pre012.sqlite3"
            with connect(db_path) as db:
                for sql_file in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
                    if int(sql_file.name[:3]) <= 11:
                        text = sql_file.read_text(encoding="utf-8")
                        if text.startswith("-- fk_off"):
                            db.execute("PRAGMA foreign_keys=OFF")
                        db.executescript(text)
                        db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA user_version=11")

            migrate(db_path)
            with connect(db_path) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                cols = {r[1] for r in db.execute("PRAGMA table_info(ota_releases)").fetchall()}
            self.assertGreaterEqual(version, 12)
            self.assertTrue(
                {
                    "id", "channel", "version", "sha256", "size_bytes", "target_slot",
                    "min_battery_pct", "download_url", "notes", "active", "created_at", "created_by",
                } <= cols
            )

            # SQLite-level redline guards: non-ota_1 slot, low battery floor, oversized binary.
            with connect(db_path) as db:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(
                        "INSERT INTO ota_releases(channel,version,sha256,size_bytes,target_slot,"
                        "min_battery_pct,download_url,notes,active,created_at) "
                        "VALUES('stable','2.6.0',?,1024,'ota_0',40,?,'',1,100)",
                        (VALID_SHA, VALID_URL),
                    )
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(
                        "INSERT INTO ota_releases(channel,version,sha256,size_bytes,target_slot,"
                        "min_battery_pct,download_url,notes,active,created_at) "
                        "VALUES('stable','2.6.0',?,1024,'ota_1',39,?,'',1,100)",
                        (VALID_SHA, VALID_URL),
                    )
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(
                        "INSERT INTO ota_releases(channel,version,sha256,size_bytes,target_slot,"
                        "min_battery_pct,download_url,notes,active,created_at) "
                        "VALUES('stable','2.6.0',?,?, 'ota_1',40,?,'',1,100)",
                        (VALID_SHA, OTA_MAX_BYTES + 1, VALID_URL),
                    )


class OtaStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "ota.sqlite3"
        self.now = 1_793_600_000
        self.store = OtaStore(self.db_path, clock=lambda: self.now)
        self.pet_store = PetStore(str(self.db_path))
        self.pet_store.enroll_device(DEVICE, TOKEN)

    def test_constants_and_semver_parser(self):
        self.assertEqual(OTA_SLOT, "ota_1")
        self.assertEqual(OTA_OFFSET, 0x410000)
        self.assertEqual(OTA_MAX_BYTES, 0x3F0000)
        self.assertEqual(OTA_MAX_BYTES, 4_128_768)
        self.assertEqual(OTA_MIN_BATTERY_PCT, 40)

        self.assertEqual(parse_semver("2.6.0"), (2, 6, 0))
        self.assertEqual(parse_semver("0.0.1"), (0, 0, 1))
        self.assertEqual(parse_semver("10.20.30"), (10, 20, 30))

        for bad in ("", "2.6", "2.6.0.1", "v2.6.0", "2.6.0-rc1", "01.2.3", "1.02.3", "1.2.03", " 2.6.0", 123):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_semver(bad)  # type: ignore[arg-type]

    def test_publish_validation_rejects_unsafe_inputs(self):
        base = dict(
            version="2.6.0",
            sha256=VALID_SHA,
            size_bytes=1843200,
            download_url=VALID_URL,
            notes="Safe update",
            min_battery_pct=45,
            target_slot="ota_1",
            channel="stable",
            actor="parent:1",
        )
        bad_cases = [
            {"version": "v2.6.0"},
            {"version": "02.6.0"},
            {"sha256": VALID_SHA.upper()},
            {"sha256": VALID_SHA[:-1]},
            {"sha256": "g" * 64},
            {"size_bytes": 0},
            {"size_bytes": -10},
            {"size_bytes": OTA_MAX_BYTES + 1},
            {"size_bytes": True},
            {"target_slot": "ota_0"},
            {"target_slot": "nvs"},
            {"target_slot": "bootloader"},
            {"min_battery_pct": 39},
            {"min_battery_pct": 101},
            {"min_battery_pct": True},
            {"download_url": "http://ota.example.com/fw/2.6.0.bin"},
            {"download_url": "https://ota.example.com/fw/2.6.0.bin bad"},
            {"download_url": "https://ota.example.com/fw\n2.6.0.bin"},
            {"download_url": "https://user:pass@ota.example.com/fw.bin"},
            {"download_url": "https:///fw.bin"},
            {"notes": "a" * 201},
            {"notes": "bad\x00note"},
            {"channel": "BAD CHANNEL!"},
        ]
        for override in bad_cases:
            with self.subTest(override=override):
                with self.assertRaises(OtaError) as ctx:
                    self.store.publish_release(**{**base, **override})
                self.assertEqual(ctx.exception.status, 422)
        self.assertIsNone(self.store.latest_release())

    def test_publish_deactivates_previous_active_in_same_channel_only(self):
        r1 = self.store.publish_release(
            version="2.6.0", sha256=VALID_SHA, size_bytes=1_000_000,
            download_url=VALID_URL, notes="First", actor="parent:1",
        )
        self.assertTrue(r1["active"])
        self.assertEqual(r1["target_slot"], "ota_1")
        self.assertEqual(r1["target_offset"], 0x410000)

        beta = self.store.publish_release(
            version="2.7.0", sha256="a" * 64, size_bytes=1_100_000,
            download_url="https://ota.example.com/fw/2.7.0.bin", channel="beta", actor="parent:1",
        )
        self.now += 60
        r2 = self.store.publish_release(
            version="2.6.1", sha256="b" * 64, size_bytes=1_200_000,
            download_url="https://ota.example.com/fw/2.6.1.bin", notes="Second", actor="parent:1",
        )
        self.assertEqual(self.store.latest_release("stable")["id"], r2["id"])
        self.assertEqual(self.store.latest_release("beta")["id"], beta["id"])

        releases = self.store.list_releases(limit=10)
        by_id = {r["id"]: r for r in releases}
        self.assertFalse(by_id[r1["id"]]["active"])
        self.assertTrue(by_id[r2["id"]]["active"])
        self.assertTrue(by_id[beta["id"]]["active"])

    def test_check_for_device_semver_and_battery_gates(self):
        empty = self.store.check_for_device(DEVICE, current_version="2.5.0", battery_pct=80)
        self.assertEqual(empty, {
            "update_available": False,
            "blocked_reason": None,
            "current_version": "2.5.0",
            "latest": None,
        })

        self.store.publish_release(
            version="2.6.0", sha256=VALID_SHA, size_bytes=OTA_MAX_BYTES,
            download_url=VALID_URL, min_battery_pct=50, actor="parent:1",
        )

        # Older version + adequate battery -> update available.
        ok = self.store.check_for_device(DEVICE, current_version="2.5.9", battery_pct=50)
        self.assertTrue(ok["update_available"])
        self.assertIsNone(ok["blocked_reason"])
        self.assertEqual(ok["latest"]["version"], "2.6.0")

        # Older version + low battery -> blocked with LOW_BATTERY.
        low = self.store.check_for_device(DEVICE, current_version="2.5.9", battery_pct=49)
        self.assertFalse(low["update_available"])
        self.assertEqual(low["blocked_reason"], "LOW_BATTERY")

        # Up-to-date or newer device -> no update available, not blocked.
        same = self.store.check_for_device(DEVICE, current_version="2.6.0", battery_pct=20)
        self.assertFalse(same["update_available"])
        self.assertIsNone(same["blocked_reason"])

        newer = self.store.check_for_device(DEVICE, current_version="2.7.0", battery_pct=80)
        self.assertFalse(newer["update_available"])
        self.assertIsNone(newer["blocked_reason"])

        # Legacy non-semver firmware string is eligible for upgrade.
        legacy = self.store.check_for_device(DEVICE, current_version="pet-2026.11.04", battery_pct=60)
        self.assertTrue(legacy["update_available"])
        self.assertIsNone(legacy["blocked_reason"])


class OtaApiSecurityTests(S3Base):
    def setUp(self):
        super().setUp()
        self.app.state.ota_store.clock = lambda: self.now
        self.login()

    def _release_body(self, *, reauth=None, **overrides):
        body = {
            "version": "2.6.0",
            "sha256": VALID_SHA,
            "size_bytes": 1_843_200,
            "download_url": VALID_URL,
            "notes": "Fix Wi-Fi reconnect",
            "min_battery_pct": 45,
            "target_slot": "ota_1",
            "channel": "stable",
        }
        body.update(overrides)
        if reauth is not None:
            body["reauth"] = reauth
        return body

    def test_parent_routes_enforce_session_csrf_origin_and_step_up_totp(self):
        anon = type(self.client)(self.app, base_url="https://testserver")
        self.addCleanup(anon.close)

        # Anonymous and device bearer tokens are refused on parent OTA routes.
        for method in ("GET", "POST"):
            self.assertEqual(anon.request(method, "/v1/parent/ota/releases", json={}).status_code, 401)
            self.assertEqual(
                anon.request(
                    method, "/v1/parent/ota/releases", json={},
                    headers={"Authorization": f"Bearer {TOKEN}"},
                ).status_code,
                401,
            )

        # Foreign Origin refused.
        self.assertEqual(
            self.client.get("/v1/parent/ota/releases", headers={"Origin": "https://evil.example"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/v1/parent/ota/releases",
                json=self._release_body(reauth=self.proof()),
                headers={"X-CSRF-Token": self.csrf, "Origin": "https://evil.example"},
            ).status_code,
            403,
        )

        # Missing CSRF refused.
        self.assertEqual(
            self.client.post("/v1/parent/ota/releases", json=self._release_body()).status_code,
            403,
        )

        # Missing step-up reauth -> 403 PARENT_REAUTH_REQUIRED.
        no_reauth = self.parent("POST", "/v1/parent/ota/releases", json=self._release_body())
        self.assertEqual(no_reauth.status_code, 403)
        self.assertEqual(no_reauth.json()["detail"], "PARENT_REAUTH_REQUIRED")

        # Invalid release payload fails 422 BEFORE consuming the TOTP proof!
        fresh_proof = self.proof()
        bad_slot = self.parent(
            "POST", "/v1/parent/ota/releases",
            json=self._release_body(target_slot="ota_0", reauth=fresh_proof),
        )
        self.assertEqual(bad_slot.status_code, 422)

        # Bad TOTP fails 401.
        bad_otp = self.parent(
            "POST", "/v1/parent/ota/releases",
            json=self._release_body(reauth={"password": PASSWORD, "otp": "000000"}),
        )
        self.assertEqual(bad_otp.status_code, 401)

        # The unspent fresh_proof still succeeds for a valid publish!
        published = self.parent(
            "POST", "/v1/parent/ota/releases",
            json=self._release_body(reauth=fresh_proof),
        )
        self.assertEqual(published.status_code, 201, published.text)
        self.assertEqual(published.headers["cache-control"], "no-store")
        rel = published.json()["release"]
        self.assertEqual((rel["version"], rel["target_slot"], rel["target_offset"]), ("2.6.0", "ota_1", 0x410000))

        # Replaying the same TOTP proof is refused.
        replay = self.parent(
            "POST", "/v1/parent/ota/releases",
            json=self._release_body(version="2.6.1", reauth=fresh_proof),
        )
        self.assertEqual(replay.status_code, 401)

        # Parent GET returns the published release with Cache-Control: no-store.
        listed = self.client.get("/v1/parent/ota/releases")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.headers["cache-control"], "no-store")
        self.assertEqual(len(listed.json()["releases"]), 1)
        self.assertEqual(listed.json()["releases"][0]["version"], "2.6.0")

        # Audit log recorded ota.publish.
        actions = [r[0] for r in self.table("SELECT action FROM audit_log")]
        self.assertIn("ota.publish", actions)

    def test_device_ota_latest_auth_and_state_fallback(self):
        # Parent cookie does NOT authorize device route; anonymous gets 401.
        self.assertEqual(self.client.get(f"/v1/devices/{DEVICE}/ota/latest").status_code, 401)

        # Upload device snapshot with fw_version = "pet-2026.11.04".
        self.put_state(self.snapshot())

        # Publish release via parent API.
        pub = self.parent(
            "POST", "/v1/parent/ota/releases",
            json=self._release_body(min_battery_pct=50, reauth=self.proof()),
        )
        self.assertEqual(pub.status_code, 201)

        # Device fetches latest omitting current_version -> falls back to device_state.fw_version.
        resp = self.client.get(
            f"/v1/devices/{DEVICE}/ota/latest",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        data = resp.json()
        self.assertTrue(data["update_available"])
        self.assertIsNone(data["blocked_reason"])
        self.assertEqual(data["current_version"], "pet-2026.11.04")
        self.assertEqual(data["latest"]["target_slot"], "ota_1")

        # Low battery query param blocks update.
        low = self.client.get(
            f"/v1/devices/{DEVICE}/ota/latest?current_version=2.5.0&battery_pct=35",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        self.assertEqual(low.status_code, 200)
        self.assertFalse(low.json()["update_available"])
        self.assertEqual(low.json()["blocked_reason"], "LOW_BATTERY")

        # Revoking the device immediately rejects OTA check with 401.
        rev = self.parent("POST", f"/v1/parent/devices/{DEVICE}/revoke")
        self.assertEqual(rev.status_code, 200)
        denied = self.client.get(
            f"/v1/devices/{DEVICE}/ota/latest",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        self.assertEqual(denied.status_code, 401)


class OtaPanelCardTests(S3Base):
    def setUp(self):
        super().setUp()
        self.app.state.parent_panel.clock = lambda: self.now
        self.app.state.ota_store.clock = lambda: self.now
        auth = ParentAuth(self.path, self.settings, clock=lambda: self.now)
        auth.create_account("parent", PASSWORD, self.secret, code_at(self.secret, self.now))
        self.app.state.parent_auth = auth
        self.now += 30
        login = self.client.post("/v1/parent/login", json={
            "username": "parent", "password": PASSWORD, "otp": code_at(self.secret, self.now),
        })
        self.assertEqual(login.status_code, 200)
        self.csrf = login.json()["csrf_token"]
        self.put_state(self.snapshot())

    def test_overview_ota_card_renders_latest_release_safely_and_cleanly(self):
        # Without release: baseline card still works.
        before = self.client.get(f"/parent/devices/{DEVICE}")
        self.assertEqual(before.status_code, 200)
        self.assertIn("固件与安全升级 (OTA)", before.text)
        self.assertNotIn("style=", before.text)

        # Publish a release with XSS payload in notes to verify HTML escaping.
        self.app.state.ota_store.publish_release(
            version="2.6.0",
            sha256=VALID_SHA,
            size_bytes=1_843_200,  # 1800 KiB
            download_url=VALID_URL,
            notes=f"优化唤醒 {XSS}",
            min_battery_pct=45,
            actor="parent:1",
        )

        after = self.client.get(f"/parent/devices/{DEVICE}")
        self.assertEqual(after.status_code, 200)
        html = after.text
        self.assertIn("2.6.0", html)
        self.assertIn("1800 KiB", html)
        self.assertIn(VALID_SHA[:12], html)
        self.assertIn("45%", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("style=", html)

        # Forbidden strings absent from overview page.
        for word in ("声音包", "内容包", "open_chat", "SELECT_VOICE_PACK", "SET_PARENT_SETTINGS"):
            self.assertNotIn(word, html.replace("<title>", ""), word)

        # Direct helper check: read-only, zero style=, zero U+00B7.
        card_html = str(render.ota_status_card(
            {"device_id": DEVICE, "status": "active", "last_seen_at": self.now, "fw_version": "2.5.0"},
            None,
            self.now,
            latest_ota=self.app.state.ota_store.latest_release(),
        ))
        self.assertNotIn("<form", card_html)
        self.assertNotIn("style=", card_html)
        self.assertNotIn("\u00b7", card_html)

    def test_zero_middle_dot_in_new_and_edited_track_c1_files(self):
        for rel in (
            "services/pet_learning/migrations/012_ota_releases.sql",
            "services/pet_learning/ota.py",
            "services/pet_learning/api.py",
            "services/pet_learning/panel/views.py",
            "firmware/components/kid_app/include/kid_app/ota_guard.h",
            "firmware/components/kid_app/src/ota_guard.cc",
            "firmware/components/kid_app/CMakeLists.txt",
            "tests/cpp/test_ota_guard.cc",
            "tests/test_v17_phase_c_ota.py",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("\u00b7", src, rel)


if __name__ == "__main__":
    unittest.main()
