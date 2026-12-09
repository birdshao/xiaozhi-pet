"""V17 Phase B Track B1: Wireless KEP1 flashcard pack distribution tests."""
from __future__ import annotations

import hashlib
import math
import shutil
import sqlite3
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from services.pet_learning import content
from services.pet_learning.api import create_app
from services.pet_learning.auth import ParentAuth
from services.pet_learning.config import Settings
from services.pet_learning.db import MIGRATIONS, connect, migrate
from services.pet_learning.totp import code_at, new_secret
from tools import english_pack

PASSWORD = "correct-test-password-1234"
TOKEN_A, TOKEN_B = "a" * 40, "b" * 40


def _sine_pcm16(freq_hz: float = 440.0, seconds: float = 0.05, rate: int = 24000) -> bytes:
    n = int(rate * seconds)
    samples = [int(round(12000.0 * math.sin(2.0 * math.pi * freq_hz * i / rate))) for i in range(n)]
    return struct.pack(f"<{n}h", *samples)


def make_kep(
    *,
    slug: str = "animals",
    title_en: str = "Animals",
    revision: int = 1,
    category_order: int = 1,
    word_count: int = 2,
    audio_codec: int = english_pack.CODEC_IMA_ADPCM,
) -> bytes:
    pcm_en = _sine_pcm16(523.25, 0.04)
    pcm_zh = _sine_pcm16(659.25, 0.03)
    pcm_qz = _sine_pcm16(783.99, 0.03)
    words = [
        english_pack.KepWordInput(
            word_en=f"Word{i}",
            sub_en=f"Sample phrase {i}",
            zh_w=64,
            hero_bits=bytes([(0xAA + i) & 0xFF]) * english_pack.HERO_BYTES,
            card_bits=bytes([(0x55 + i) & 0xFF]) * english_pack.CARD_BYTES,
            zh_bits=bytes([(0xF0 + i) & 0xFF]) * english_pack.WORD_ZH_BYTES,
            en_pcm16=pcm_en,
            zh_pcm16=pcm_zh,
            quiz_pcm16=pcm_qz,
        )
        for i in range(word_count)
    ]
    return english_pack.build_kep_pack(
        category_order=category_order,
        slug=slug,
        title_en=title_en,
        title_zh_w=96,
        title_zh_bits=bytes([0x0F]) * english_pack.TITLE_ZH_BYTES,
        cover_hero_bits=bytes([0xCC]) * english_pack.HERO_BYTES,
        cover_card_bits=bytes([0x33]) * english_pack.CARD_BYTES,
        intro_pcm16=pcm_en,
        cue_pcm16s=[pcm_zh] * 5,
        words=words,
        audio_codec=audio_codec,
        revision=revision,
    )


def kep_crc(blob: bytes) -> int:
    return struct.unpack_from("<I", blob, english_pack.DIRECTORY_OFFSET - 4)[0]


def sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def english_checklist() -> dict[str, bool]:
    return {key: True for key in content.REQUIRED_CHECKLIST["english"]}


def _recompute_kep_dir_crc(buf: bytearray) -> bytes:
    word_count = struct.unpack_from("<H", buf, 8)[0]
    table_end = english_pack.DIRECTORY_OFFSET + word_count * english_pack.WORD_REC_BYTES
    crc = zlib.crc32(buf[: english_pack.DIRECTORY_OFFSET - 4])
    crc = zlib.crc32(buf[english_pack.DIRECTORY_OFFSET : min(len(buf), table_end)], crc) & 0xFFFFFFFF
    struct.pack_into("<I", buf, english_pack.DIRECTORY_OFFSET - 4, crc)
    return bytes(buf)


class Migration010Tests(unittest.TestCase):
    def test_migration_010_preserves_existing_rows_and_fks(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "pet.sqlite3"
            migs_v9 = tmp_path / "migs_v9"
            migs_v9.mkdir()
            for sql_file in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
                if int(sql_file.name[:3]) <= 9:
                    shutil.copy2(sql_file, migs_v9 / sql_file.name)

            migrate(db_path, directory=migs_v9)
            with connect(db_path) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 9)
                db.execute(
                    "INSERT INTO devices(device_id, token_sha, enrolled_at) VALUES(?, ?, ?)",
                    ("pet-legacy", "h" * 64, 1700000000),
                )
                db.execute(
                    "INSERT INTO content_packages("
                    "package_id, kind, content_id, revision, sha256, header_crc, bytes, "
                    "path, title, status, created_at, reviewed_by, reviewed_at, checklist_json"
                    ") VALUES(1, 'book', 101, 1, ?, 12345, 4096, '/books/c101.kpb', "
                    "'Legacy Book', 'approved', 1700000001, 'parent', 1700000002, '{}')",
                    ("1" * 64,),
                )
                db.execute(
                    "INSERT INTO content_packages("
                    "package_id, kind, content_id, revision, sha256, header_crc, bytes, "
                    "path, title, status, created_at"
                    ") VALUES(2, 'soundpack', NULL, 3, ?, 54321, 2048, '/sounds/default.kps', "
                    "'Legacy Sound', 'approved', 1700000003)",
                    ("2" * 64,),
                )
                db.execute(
                    "INSERT INTO device_content(device_id, package_id, wanted, state, updated_at) "
                    "VALUES('pet-legacy', 1, 'install', 'installed', 1700000005)"
                )
                db.execute(
                    "INSERT INTO content_pages(package_id, page, text) VALUES(1, 1, 'Page one text')"
                )
                db.execute(
                    "INSERT INTO like_topics(package_id, slot, key, label) "
                    "VALUES(1, 1, 'favorite_animal', 'Favorite animal')"
                )
                db.execute(
                    "INSERT INTO like_options(package_id, slot, option, key, label) "
                    "VALUES(1, 1, 3, 'rabbit', 'Little rabbit')"
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(
                        "INSERT INTO content_packages("
                        "kind, content_id, revision, sha256, header_crc, bytes, path, title, created_at"
                        ") VALUES('english', NULL, 1, ?, 99, 1000, '/english/a.kep', 'A', 1700000009)",
                        ("3" * 64,),
                    )

            # Run full migrations including 010_kep_content_kind.sql.
            migrate(db_path)

            with connect(db_path) as db:
                self.assertGreaterEqual(db.execute("PRAGMA user_version").fetchone()[0], 10)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

                pkgs = [dict(r) for r in db.execute("SELECT * FROM content_packages ORDER BY package_id")]
                self.assertEqual(len(pkgs), 2)
                self.assertEqual((pkgs[0]["kind"], pkgs[0]["title"], pkgs[0]["status"]),
                                 ("book", "Legacy Book", "approved"))
                self.assertEqual((pkgs[1]["kind"], pkgs[1]["path"]), ("soundpack", "/sounds/default.kps"))

                dc = db.execute("SELECT * FROM device_content").fetchall()
                self.assertEqual(len(dc), 1)
                self.assertEqual((dc[0]["device_id"], dc[0]["package_id"], dc[0]["state"]),
                                 ("pet-legacy", 1, "installed"))

                pages = db.execute("SELECT * FROM content_pages").fetchall()
                self.assertEqual([(r["package_id"], r["page"], r["text"]) for r in pages],
                                 [(1, 1, "Page one text")])

                topics = db.execute("SELECT * FROM like_topics").fetchall()
                self.assertEqual([(r["package_id"], r["slot"], r["key"]) for r in topics],
                                 [(1, 1, "favorite_animal")])

                options = db.execute("SELECT * FROM like_options").fetchall()
                self.assertEqual([(r["package_id"], r["slot"], r["option"], r["key"]) for r in options],
                                 [(1, 1, 3, "rabbit")])

                # New 'english' kind is now accepted by CHECK constraint.
                db.execute(
                    "INSERT INTO content_packages("
                    "kind, content_id, revision, sha256, header_crc, bytes, path, title, created_at"
                    ") VALUES('english', NULL, 1, ?, 7777, 10000, '/english/animals.kep', 'Animals', 1700000010)",
                    ("4" * 64,),
                )
                # Foreign key enforcement remains active on rebuilt table.
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("DELETE FROM content_packages WHERE package_id=1")


class KepDistributionBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "data" / "pet.sqlite3"
        self.now = 1800000000
        settings = Settings(totp_key=Fernet.generate_key().decode())
        auth = ParentAuth(self.path, settings, clock=lambda: self.now)
        secret = new_secret()
        auth.create_account("parent", PASSWORD, secret, code_at(secret, self.now))
        self.now += 30
        self.app = create_app(self.path, settings=settings)
        self.app.state.parent_auth = auth
        self.client = TestClient(self.app, base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.csrf = self.client.post(
            "/v1/parent/login",
            json=dict(username="parent", password=PASSWORD, otp=code_at(secret, self.now)),
        ).json()["csrf_token"]
        store = self.app.state.pet_store
        store.enroll_device("pet-a", TOKEN_A)
        store.enroll_device("pet-b", TOKEN_B)
        self.catalog = self.app.state.content_catalog

    def upload(self, blob: bytes, query: str = ""):
        headers = {"X-CSRF-Token": self.csrf, "Content-Type": "application/octet-stream"}
        return self.client.post("/v1/parent/content" + query, content=blob, headers=headers)

    def approve(self, package_id: int, blob: bytes, checklist: dict | None = None):
        return self.client.post(
            f"/v1/parent/content/{package_id}/approve",
            headers={"X-CSRF-Token": self.csrf},
            json={"sha256": sha(blob), "checklist": english_checklist() if checklist is None else checklist},
        )

    def publish(self, blob: bytes, query: str = "") -> int:
        res = self.upload(blob, query)
        self.assertIn(res.status_code, (200, 201), res.text)
        package_id = res.json()["package"]["package_id"]
        app_res = self.approve(package_id, blob)
        self.assertEqual(app_res.status_code, 200, app_res.text)
        return package_id

    def assign(self, device: str, *items: tuple[int, str]):
        return self.client.put(
            f"/v1/parent/devices/{device}/content",
            headers={"X-CSRF-Token": self.csrf},
            json={"items": [{"package_id": i, "wanted": w} for i, w in items]},
        )

    def auth(self, token: str = TOKEN_A) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def manifest(self, device: str = "pet-a", token: str = TOKEN_A):
        return self.client.get(f"/v1/devices/{device}/content/manifest", headers=self.auth(token))

    def fetch(self, blob: bytes, device: str = "pet-a", token: str = TOKEN_A, **headers):
        return self.client.get(
            f"/v1/content/packages/{sha(blob)}",
            headers={**self.auth(token), "X-Device-Id": device, **headers},
        )


class KepInspectAndUploadTests(KepDistributionBase):
    def test_inspect_valid_kep_and_title_fallback(self):
        self.assertIn("english", content.FINGERPRINT_KINDS)
        self.assertEqual(
            content.REQUIRED_CHECKLIST["english"],
            content._COMMON | {"cards_text_safe", "cards_audio_matches_text"},
        )

        for codec in (english_pack.CODEC_IMA_ADPCM, english_pack.CODEC_PCM16):
            blob = make_kep(slug="animals", title_en="Animals", revision=2, audio_codec=codec)
            meta = content.inspect(blob)
            self.assertEqual(meta["kind"], "english")
            self.assertIsNone(meta["content_id"])
            self.assertEqual(meta["revision"], 2)
            self.assertEqual(meta["header_crc"], kep_crc(blob))
            self.assertEqual(meta["title"], "Animals")
            self.assertEqual(meta["path"], "/english/animals.kep")
            self.assertEqual(meta["parsed"]["word_count"], 2)

        # Empty title_en falls back to deck slug.
        no_title = make_kep(slug="fruits_veg", title_en="", revision=1)
        meta_no_title = content.inspect(no_title)
        self.assertEqual(meta_no_title["title"], "fruits_veg")
        self.assertEqual(meta_no_title["path"], "/english/fruits_veg.kep")

        # Explicit pack_id overrides destination filename slug.
        override = content.inspect(no_title, pack_id="02_fruits_veg")
        self.assertEqual(override["path"], "/english/02_fruits_veg.kep")

    def test_corrupt_truncated_and_invalid_slug_kep_rejected(self):
        good = make_kep(slug="animals", title_en="Animals", revision=1)

        bad_dir_crc = bytearray(good)
        bad_dir_crc[20] ^= 0x01

        bad_payload_crc = bytearray(good)
        bad_payload_crc[-8] ^= 0x80

        zero_words = bytearray(good)
        struct.pack_into("<H", zero_words, 8, 0)
        zero_words_bytes = _recompute_kep_dir_crc(zero_words)

        bad_version = bytearray(good)
        struct.pack_into("<H", bad_version, 4, 2)
        bad_version_bytes = _recompute_kep_dir_crc(bad_version)

        bad_codec = bytearray(good)
        struct.pack_into("<H", bad_codec, 10, 9)
        bad_codec_bytes = _recompute_kep_dir_crc(bad_codec)

        for bad_blob in (
            b"KEP1" + b"\x00" * 32,
            good[: english_pack.DIRECTORY_OFFSET - 1],
            good[: english_pack.DIRECTORY_OFFSET + 64],
            good[:-4],
            bytes(bad_dir_crc),
            bytes(bad_payload_crc),
            zero_words_bytes,
            bad_version_bytes,
            bad_codec_bytes,
        ):
            with self.assertRaises(content.ContentError) as ctx:
                content.inspect(bad_blob)
            self.assertEqual((ctx.exception.status, ctx.exception.code), (422, "PACK_INVALID"))
            resp = self.upload(bad_blob)
            self.assertEqual((resp.status_code, resp.json()["detail"]), (422, "PACK_INVALID"))

        # Invalid slug inside KEP1 header (e.g. path traversal or empty) is rejected.
        for bad_slug in ("", "../evil", "BadSlug", "ab"):
            bad_slug_blob = make_kep(slug=bad_slug, title_en="Bad")
            resp = self.upload(bad_slug_blob)
            self.assertEqual((resp.status_code, resp.json()["detail"]), (422, "PACK_ID_INVALID"))

        # Invalid explicit pack_id query param is rejected.
        resp = self.upload(good, "?pack_id=../escape")
        self.assertEqual((resp.status_code, resp.json()["detail"]), (422, "PACK_ID_INVALID"))

        # Nothing stored on disk or in DB.
        self.assertEqual(self.client.get("/v1/parent/content").json()["packages"], [])
        self.assertEqual(list(self.catalog.packages_dir.iterdir()), [])


class KepWorkflowAndDistributionTests(KepDistributionBase):
    def test_upload_approve_assign_manifest_range_download_inventory_and_remove(self):
        kep_v1 = make_kep(slug="animals", title_en="Animals", revision=1, word_count=3)
        crc_v1 = kep_crc(kep_v1)

        # 1. Upload draft.
        up = self.upload(kep_v1)
        self.assertEqual(up.status_code, 201, up.text)
        pkg = up.json()["package"]
        pkg_id = pkg["package_id"]
        self.assertEqual(pkg["kind"], "english")
        self.assertIsNone(pkg["content_id"])
        self.assertEqual(pkg["revision"], 1)
        self.assertEqual(pkg["header_crc"], crc_v1)
        self.assertEqual(pkg["path"], "/english/animals.kep")
        self.assertEqual(pkg["title"], "Animals")
        self.assertEqual(pkg["status"], "draft")
        self.assertEqual(self.upload(kep_v1).json()["created"], False)

        # Unapproved KEP1 cannot be assigned, downloaded, or matched by fingerprint.
        self.assertEqual(self.assign("pet-a", (pkg_id, "install")).json()["detail"], "PACKAGE_NOT_APPROVED")
        self.assertEqual(self.fetch(kep_v1).status_code, 404)
        self.assertIsNone(self.catalog.approved_by_fingerprint("english", 1, crc_v1))

        # 2. Checklist validation & approval.
        missing_card_check = dict(english_checklist())
        missing_card_check.pop("cards_audio_matches_text")
        for bad_cl in (
            missing_card_check,
            {**english_checklist(), "cards_text_safe": False},
            {key: True for key in content.REQUIRED_CHECKLIST["soundpack"]},
        ):
            self.assertEqual(
                self.approve(pkg_id, kep_v1, checklist=bad_cl).json()["detail"],
                "CHECKLIST_INCOMPLETE",
            )

        approved = self.approve(pkg_id, kep_v1)
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["package"]["status"], "approved")

        # _derive must not crash and must not create content_pages rows for english packs.
        with connect(self.path) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM content_pages WHERE package_id=?", (pkg_id,)).fetchone()[0],
                0,
            )

        # approved_by_fingerprint works for english packs.
        fp = self.catalog.approved_by_fingerprint("english", 1, crc_v1)
        self.assertIsNotNone(fp)
        self.assertEqual(fp["package_id"], pkg_id)
        self.assertIsNone(self.catalog.approved_by_fingerprint("english", 1, crc_v1 ^ 1))
        self.assertIsNone(self.catalog.approved_by_fingerprint("english", 2, crc_v1))

        # 3. Assign to pet-a and verify sync hook + manifest.
        notified: list[str] = []
        self.catalog.on_sync_needed(notified.append)
        assign_res = self.assign("pet-a", (pkg_id, "install"))
        self.assertEqual(assign_res.status_code, 200, assign_res.text)
        self.assertEqual(notified, ["pet-a"])

        manifest_a = self.manifest("pet-a", TOKEN_A).json()
        self.assertEqual(
            manifest_a["install"],
            [
                {
                    "kind": "english",
                    "content_id": None,
                    "revision": 1,
                    "sha256": sha(kep_v1),
                    "header_crc": crc_v1,
                    "bytes": len(kep_v1),
                    "path": "/english/animals.kep",
                    "url": f"/v1/content/packages/{sha(kep_v1)}",
                }
            ],
        )
        self.assertEqual(self.manifest("pet-b", TOKEN_B).json()["install"], [])
        self.assertEqual(self.fetch(kep_v1, "pet-b", TOKEN_B).status_code, 404)

        # 4. HEAD, full GET, and multi-chunk Range resume download.
        head = self.client.head(
            f"/v1/content/packages/{sha(kep_v1)}",
            headers={**self.auth(), "X-Device-Id": "pet-a"},
        )
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head.headers["content-length"], str(len(kep_v1)))
        self.assertEqual(head.headers["etag"], f'"{sha(kep_v1)}"')

        full = self.fetch(kep_v1)
        self.assertEqual(full.status_code, 200)
        self.assertEqual(sha(full.content), sha(kep_v1))

        p1 = self.fetch(kep_v1, Range="bytes=0-4095", **{"If-Range": f'"{sha(kep_v1)}"'})
        p2 = self.fetch(kep_v1, Range="bytes=4096-16383")
        p3 = self.fetch(kep_v1, Range="bytes=16384-")
        self.assertEqual((p1.status_code, p2.status_code, p3.status_code), (206, 206, 206))
        self.assertEqual(p1.headers["content-range"], f"bytes 0-4095/{len(kep_v1)}")
        self.assertEqual(sha(p1.content + p2.content + p3.content), sha(kep_v1))
        self.assertEqual(self.fetch(kep_v1, Range=f"bytes={len(kep_v1)}-").status_code, 416)

        # 5. Inventory reconciliation marks approved KEP1 as approved & installed.
        inv = self.client.put(
            "/v1/devices/pet-a/content/inventory",
            headers=self.auth(),
            json={
                "items": [
                    {"kind": "english", "revision": 1, "header_crc": crc_v1, "bytes": len(kep_v1)},
                    {"kind": "english", "content_id": 1, "revision": 1, "header_crc": crc_v1},
                    {"kind": "english", "revision": 1, "header_crc": crc_v1 ^ 0x55},
                ],
                "sd_free_kib": 65536,
            },
        )
        self.assertEqual(inv.status_code, 200, inv.text)
        self.assertEqual([i["review"] for i in inv.json()["items"]], ["approved", "approved", "unreviewed"])
        view = self.client.get("/v1/parent/devices/pet-a/content").json()
        self.assertEqual(view["assignments"][0]["state"], "installed")

        # Card removed -> assignment flips back to pending.
        self.client.put(
            "/v1/devices/pet-a/content/inventory",
            headers=self.auth(),
            json={"items": [], "sd_free_kib": 65536},
        )
        view = self.client.get("/v1/parent/devices/pet-a/content").json()
        self.assertEqual(view["assignments"][0]["state"], "pending")

        # 6. Revision upgrade supersedes rev 1 and upgrades pet-a automatically.
        kep_v2 = make_kep(slug="animals", title_en="Animals v2", revision=2, word_count=3)
        crc_v2 = kep_crc(kep_v2)
        notified.clear()
        pkg_v2_id = self.publish(kep_v2)
        self.assertEqual(notified, ["pet-a"])
        self.assertEqual(self.catalog.get(pkg_id)["status"], "retired")
        self.assertEqual(self.fetch(kep_v1).status_code, 404)
        self.assertEqual(self.fetch(kep_v2).status_code, 200)
        self.assertEqual(
            [(e["sha256"], e["revision"], e["path"]) for e in self.manifest().json()["install"]],
            [(sha(kep_v2), 2, "/english/animals.kep")],
        )

        # Old rev 1 on card reports as outdated.
        inv_old = self.client.put(
            "/v1/devices/pet-a/content/inventory",
            headers=self.auth(),
            json={"items": [{"kind": "english", "revision": 1, "header_crc": crc_v1}], "sd_free_kib": 65536},
        ).json()["items"]
        self.assertEqual(inv_old[0]["review"], "outdated")

        # Older revision cannot be re-approved over rev 2.
        kep_v1_alt = make_kep(slug="animals", title_en="Animals old", revision=1, word_count=2)
        alt_id = self.upload(kep_v1_alt).json()["package"]["package_id"]
        self.assertEqual(self.approve(alt_id, kep_v1_alt).json()["detail"], "REVISION_NOT_NEWER")

        # 7. Install + remove report lifecycle.
        self.assertEqual(
            self.client.post(
                "/v1/devices/pet-a/content/report",
                headers=self.auth(),
                json={"sha256": sha(kep_v2), "state": "downloading", "attempts": 1},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/v1/devices/pet-a/content/report",
                headers=self.auth(),
                json={"sha256": sha(kep_v2), "state": "installed"},
            ).status_code,
            200,
        )
        self.assertEqual(self.assign("pet-a", (pkg_v2_id, "remove")).status_code, 200)
        rem_manifest = self.manifest().json()
        self.assertEqual(rem_manifest["install"], [])
        self.assertEqual(len(rem_manifest["remove"]), 1)
        self.assertEqual(rem_manifest["remove"][0]["path"], "/english/animals.kep")
        self.assertEqual(rem_manifest["remove"][0]["header_crc"], crc_v2)
        self.assertNotIn("url", rem_manifest["remove"][0])

        self.assertEqual(
            self.client.post(
                "/v1/devices/pet-a/content/report",
                headers=self.auth(),
                json={"sha256": sha(kep_v2), "state": "removed"},
            ).status_code,
            200,
        )
        self.assertEqual(self.client.get("/v1/parent/devices/pet-a/content").json()["assignments"], [])

    def test_no_space_withholds_kep_pack(self):
        kep = make_kep(slug="nature_space", title_en="Nature", revision=1, word_count=4)
        pkg_id = self.publish(kep)
        self.assign("pet-a", (pkg_id, "install"))
        # Reserve is 1024 KiB, so sd_free_kib=1024 leaves 0 bytes budget.
        self.client.put(
            "/v1/devices/pet-a/content/inventory",
            headers=self.auth(),
            json={"items": [], "sd_free_kib": 1024},
        )
        manifest = self.manifest().json()
        self.assertEqual(manifest["install"], [])
        self.assertEqual(manifest["withheld"], [{"sha256": sha(kep), "reason": "NO_SPACE", "bytes": len(kep)}])


if __name__ == "__main__":
    unittest.main()
