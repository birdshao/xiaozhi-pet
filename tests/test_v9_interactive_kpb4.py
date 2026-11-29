"""V9 3D: KPB2 v4 interactive books, server catalog import, board contracts,
and daily companion warmth pool.

Everything here is synthetic test material, NOT child content.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.p1_integrate import BOARD_WORKER  # noqa: E402
from services.pet_learning import content  # noqa: E402
from tools import kpb2, make_branch_test_book, make_interactive_test_book, sound_pack  # noqa: E402
from tools.story_pack import make_pack  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "kpb2"
PERSONALITY_CC = (ROOT / "firmware/components/kid_app/src/personality.cc").read_text(
    encoding="utf-8"
)


def reseal(blob: bytearray) -> bytearray:
    data_start = struct.unpack_from("<I", blob, 40)[0]
    struct.pack_into("<I", blob, 60, zlib.crc32(blob[96:data_start]) & 0xFFFFFFFF)
    struct.pack_into("<I", blob, 92, zlib.crc32(blob[:92]) & 0xFFFFFFFF)
    return blob


def _body(source: str, start: str) -> str:
    body = source[source.index(start):]
    return body[:body.index("\n    }\n")]


class InteractiveKpb4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name)
        cls.meta = make_interactive_test_book.build(cls.out)
        cls.blob = (cls.out / "books" / "interactive_test.kpb").read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def patched(self, *edits) -> bytes:
        blob = bytearray(self.blob)
        for at, value, size in edits:
            fmt = {1: "<B", 2: "<H", 4: "<I"}[size]
            struct.pack_into(fmt, blob, at, value)
        return bytes(reseal(blob))

    def test_v4_header_pages_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            second = make_interactive_test_book.build(Path(tmp))
            self.assertEqual(second["sha256"], self.meta["sha256"])
            self.assertEqual(
                (Path(tmp) / "books" / "interactive_test.kpb").read_bytes(), self.blob
            )
        head = kpb2.HEADER.unpack_from(self.blob)
        self.assertEqual(head[:5], (b"KPB2", 4, 96, 1, kpb2.HEADER_FLAG_INTERACTIVE))
        info = kpb2.parse(self.blob)
        self.assertEqual((info["version"], info["branching"], info["interactive"]), (4, False, True))
        self.assertEqual(info["content_id"], make_interactive_test_book.CONTENT_ID)
        self.assertEqual([p["action_name"] for p in info["pages"]],
                         ["shake", "face_down", "dial_turn", None])
        self.assertEqual([p["action"] for p in info["pages"]], [1, 2, 3, 0])
        for idx in (0, 1, 2):
            self.assertEqual(len(info["pages"][idx]["reveal_mono"]), kpb2.MONO_BYTES)
            self.assertNotEqual(info["pages"][idx]["reveal_mono"], info["pages"][idx]["mono"])
        self.assertIsNone(info["pages"][3]["reveal_mono"])
        self.assertIsNotNone(info["pages"][0]["reveal_pcm"])
        self.assertIsNone(info["pages"][1]["reveal_pcm"])
        self.assertIsNotNone(info["pages"][2]["reveal_pcm"])
        self.assertIsNone(info["pages"][3]["reveal_pcm"])
        self.assertEqual(len(info["pages"][2]["questions"]), 1)

    def test_backward_compatibility_with_kpb1_v2_and_v3_golden_fixtures(self):
        golden_v2 = (FIXTURES / "golden_book.kpb").read_bytes()
        info_v2 = kpb2.parse(golden_v2)
        self.assertEqual((info_v2["version"], info_v2["interactive"], info_v2["branching"]),
                         (2, False, False))
        self.assertEqual([p["action"] for p in info_v2["pages"]], [0, 0])

        golden_v1 = (FIXTURES / "golden_kpb1.kpb").read_bytes()
        self.assertEqual(kpb2.parse(golden_v1)["format"], "KPB1")

        with tempfile.TemporaryDirectory() as tmp:
            make_branch_test_book.build(Path(tmp))
            v3_blob = (Path(tmp) / "books" / "branch_test.kpb").read_bytes()
        info_v3 = kpb2.parse(v3_blob)
        self.assertEqual((info_v3["version"], info_v3["branching"], info_v3["interactive"]),
                         (3, True, False))

    def test_v4_combined_with_branching_and_series(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = make_branch_test_book.write_source(root)
            doc = json.loads(src.read_text(encoding="utf-8"))
            lum = bytearray(b"\xff" * 800 * 480)
            lum[200 * 800 + 200:200 * 800 + 600] = b"\0" * 400
            kpb2.write_pgm(root / "p1_after.pgm", 800, 480, bytes(lum))
            doc["pages"][0]["action"] = "shake"
            doc["pages"][0]["reveal_image"] = "p1_after.pgm"
            src.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            blob, side, _ = kpb2.compile_book(src)
        info = kpb2.parse(blob)
        self.assertEqual((info["version"], info["branching"], info["interactive"]),
                         (4, True, True))
        self.assertEqual(info["series"]["id"], 7)
        self.assertTrue(side["interactive"] and side["branching"])

    def test_tampered_v4_packages_rejected(self):
        page1_tail = 96 + 64  # page 1 record tail (next, action, reserved, reveal_mono, reveal_pcm, res)
        page4_tail = 96 + 3 * 96 + 64
        cases = {
            "v4 without interactive flag": [(10, 0, 2)],
            "v3 carrying v4 action": [(4, 3, 2), (10, 0, 2)],
            "unknown header flag": [(10, 0x0006, 2)],
            "unknown action code 4": [(page1_tail + 2, 4, 1)],
            "non-zero action reserved byte": [(page1_tail + 3, 1, 1)],
            "non-zero page tail reserved byte": [(page1_tail + 28, 1, 1)],
            "wrong reveal_mono byte length": [(page1_tail + 8, 47999, 4)],
            "odd reveal_pcm byte length": [(page1_tail + 20, 101, 4)],
            "plain page carrying reveal_mono": [(page4_tail + 8, 48000, 4)],
            "plain page carrying reveal_pcm": [(page4_tail + 20, 480, 4)],
            "action cleared while reveal_mono stays": [(page1_tail + 2, 0, 1)],
        }
        for name, edits in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                kpb2.parse(self.patched(*edits))

    def test_source_validation_rejects_bad_interactive_fields(self):
        def check_bad(mutate, pattern):
            with tempfile.TemporaryDirectory() as tmp:
                src = make_interactive_test_book.write_source(Path(tmp))
                doc = json.loads(src.read_text(encoding="utf-8"))
                mutate(doc)
                src.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, pattern):
                    kpb2.compile_book(src)

        check_bad(lambda d: d["pages"][0].update(action="jump"), "action")
        check_bad(lambda d: d["pages"][0].update(action="none"), "action")
        check_bad(lambda d: d["pages"][0].pop("reveal_image"), "reveal_image")
        check_bad(lambda d: d["pages"][3].update(reveal_image="page1_reveal.pgm"),
                  "require an action")
        check_bad(lambda d: d["pages"][3].update(reveal_audio="reveal1.wav"),
                  "require an action")

    def test_preview_and_validate_cli_support_v4(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = self.out / "books" / "interactive_test.kpb"
            written = kpb2.preview(pkg, Path(tmp) / "prev")
            names = {p.name for p in written}
            for expected in ("page01_reveal.png", "page02_reveal.png", "page03_reveal.png"):
                self.assertIn(expected, names)
            self.assertNotIn("page04_reveal.png", names)
            res = subprocess.run(
                [sys.executable, "-m", "tools.story_pack", "validate", "--package", str(pkg)],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("interactive=1", res.stdout)

    def test_server_catalog_imports_and_approves_v4_book(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.sqlite3"
            cat = content.ContentCatalog(db_path)
            meta = content.inspect(self.blob)
            self.assertEqual((meta["kind"], meta["version"], meta["interactive"]),
                             ("book", 4, True))
            pkg, created = cat.import_blob(self.blob)
            self.assertTrue(created)
            self.assertEqual((pkg["status"], pkg["path"]), ("draft", "/books/c905.kpb"))
            checklist = {k: True for k in content.REQUIRED_CHECKLIST["book"]}
            approved = cat.approve(pkg["package_id"], pkg["sha256"], checklist, "妈妈")
            self.assertEqual(approved["status"], "approved")
            self.assertIn("红苹果", cat.page_text(905, 1, 1, approved["header_crc"]))
            self.assertEqual(cat.like_names()[1]["options"][1], "小猫")

            # Tampered v4 book is rejected with PACK_INVALID.
            bad = self.patched((10, 0, 2))
            with self.assertRaises(content.ContentError) as ctx:
                cat.import_blob(bad)
            self.assertEqual((ctx.exception.status, ctx.exception.code), (422, "PACK_INVALID"))


class BoardAndCompanionContractTests(unittest.TestCase):
    def test_board_book_reader_gesture_and_reveal_wiring(self):
        gesture = _body(BOARD_WORKER, "void HandleGesture(")
        self.assertIn("book_motion_.load()", gesture)
        self.assertIn("book_gesture_.store(", gesture)
        self.assertEqual(gesture.count("PostLocal("), 1)

        update = _body(BOARD_WORKER, "void UpdateBook()")
        self.assertIn("book_.Open(&book_outline_, now, book_missing_, bedtime);", update)
        self.assertIn("book_.SetMotionEnabled(motion_enabled_.load());", update)
        self.assertIn("book_.OnGesture(", update)

        apply = _body(BOARD_WORKER, "void ApplyBookStep(")
        self.assertEqual(re.findall(r"pet_service_\.\w+\(", apply), ["pet_service_.PostLocal("])
        self.assertIn("PET_BOOK_REVEAL", apply)

        draw = _body(BOARD_WORKER, "bool DrawBookLocked(")
        self.assertIn("ReadRevealFrame(view.page, *book_base_)", draw)
        self.assertIn("ComposeBookActionHint(view.action_hint, *book_next_)", draw)
        self.assertIn("ForceBookActionHint(*book_next_, *book_panel_frame_)", draw)

    def test_companion_pool_and_sound_pack_budget(self):
        rows = re.findall(
            r'\{(\d+),\s*T::(Curious|Gentle|Lively),\s*M::(\w+),', PERSONALITY_CC
        )
        self.assertGreaterEqual(len(rows), 72)
        ids = [int(i) for i, _, _ in rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(401 <= i <= 499 for i in ids))
        for t in ("Curious", "Gentle", "Lively"):
            moments = {m for _, temp, m in rows if temp == t}
            self.assertEqual(
                moments,
                {"Pickup", "GentleShake", "AfterFeed", "AfterBook", "AfterGame",
                 "PhaseIdle", "Milestone"},
            )
        # KPS1 default catalog stays strictly within MAX_CLIPS (leaves room for sibling slices).
        cat_ids = [c.id for c in sound_pack.catalog()]
        self.assertLessEqual(len(cat_ids), sound_pack.MAX_CLIPS)


if __name__ == "__main__":
    unittest.main()
