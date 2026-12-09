"""Unit tests for tools/audit_stack_frames.py and its CI workflow integration."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import audit_stack_frames as asf  # noqa: E402


class TestParseDisassembly(unittest.TestCase):
    def test_parses_decimal_and_hex_entry_frames(self) -> None:
        disasm = """
00000000 <kid_app::SmallFunc()>:
   0:   004136          entry   sp, 80
   3:   f01d            retw.n

00000010 <kid_app::HexFunc()>:
  10:   004136          entry   a1, 0x100
  13:   f01d            retw.n

00000020 <kid_app::HugeFunc()>:
  20:   004136          entry   a1, 0x420
  23:   f01d            retw.n
"""
        frames = asf.parse_disassembly(disasm)
        self.assertEqual(
            frames,
            [
                (1056, "00000020 <kid_app::HugeFunc()>:"),
                (256, "00000010 <kid_app::HexFunc()>:"),
                (80, "00000000 <kid_app::SmallFunc()>:"),
            ],
        )
        oversized = [fn for sz, fn in frames if sz >= asf.STRICT_BOARD_LIMIT]
        self.assertEqual(oversized, ["00000020 <kid_app::HugeFunc()>:"])

    def test_flags_dynamic_stack_allocation(self) -> None:
        disasm = """
00000000 <kid_app::DynamicSubA1()>:
   0:   004136          entry   a1, 64
   3:   123456          sub     a1, a1, a8
   6:   f01d            retw.n

00000010 <kid_app::DynamicAddSp()>:
  10:   004136          entry   sp, 96
  13:   654321          add     sp, sp, a9
  16:   f01d            retw.n

00000020 <kid_app::DynamicSubSp()>:
  20:   004136          entry   sp, 48
  23:   777777          sub     sp, sp, a8
  26:   f01d            retw.n
"""
        frames = asf.parse_disassembly(disasm)
        by_fn = {fn: sz for sz, fn in frames}
        self.assertEqual(by_fn["00000000 <kid_app::DynamicSubA1()>:"], 10064)
        self.assertEqual(by_fn["00000010 <kid_app::DynamicAddSp()>:"], 10096)
        self.assertEqual(by_fn["00000020 <kid_app::DynamicSubSp()>:"], 10048)
        for sz, _ in frames:
            self.assertGreaterEqual(sz, 10000)


class TestFindObjdump(unittest.TestCase):
    def test_explicit_existing_and_missing_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            existing = Path(td) / "xtensa-esp32s3-elf-objdump"
            existing.write_text("#!/bin/sh\n", encoding="utf-8")
            missing = Path(td) / "does-not-exist"
            self.assertEqual(asf.find_objdump(existing), existing)
            self.assertIsNone(asf.find_objdump(missing))

    def test_discovers_objdump_from_path(self) -> None:
        fake_path = "/opt/espressif/bin/xtensa-esp32s3-elf-objdump"
        with mock.patch("audit_stack_frames.shutil.which", side_effect=[fake_path]):
            self.assertEqual(asf.find_objdump(), Path(fake_path))

    def test_discovers_newest_objdump_from_idf_tools_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            old_bin = (
                Path(td)
                / "tools/xtensa-esp-elf/esp-14.2.0_20241119/xtensa-esp-elf/bin/xtensa-esp32s3-elf-objdump"
            )
            new_bin = (
                Path(td)
                / "tools/xtensa-esp-elf/esp-15.2.0_20251204/xtensa-esp-elf/bin/xtensa-esp32s3-elf-objdump"
            )
            old_bin.parent.mkdir(parents=True)
            new_bin.parent.mkdir(parents=True)
            old_bin.write_text("old", encoding="utf-8")
            new_bin.write_text("new", encoding="utf-8")
            with (
                mock.patch("audit_stack_frames.shutil.which", return_value=None),
                mock.patch.dict(os.environ, {"IDF_TOOLS_PATH": td}, clear=False),
            ):
                self.assertEqual(asf.find_objdump(), new_bin)

    def test_returns_none_gracefully_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing_default = Path(td) / "missing-default-objdump"
            with (
                mock.patch("audit_stack_frames.shutil.which", return_value=None),
                mock.patch.dict(os.environ, {"IDF_TOOLS_PATH": td}, clear=False),
                mock.patch.object(asf, "DEFAULT_OBJDUMP", missing_default),
            ):
                self.assertIsNone(asf.find_objdump())


class TestCiWorkflowWiring(unittest.TestCase):
    def test_workflow_invokes_stack_audit_and_watches_paths(self) -> None:
        workflow_path = REPO_ROOT / ".github/workflows/p1-integrated-firmware.yml"
        content = workflow_path.read_text(encoding="utf-8")

        self.assertIn("tools/audit_stack_frames.py --build-dir", content)
        self.assertIn("test_v16_stack_frame_audit.py", content)

        push_block = content.split("pull_request:", 1)[0]
        pr_block = content.split("pull_request:", 1)[1].split("workflow_dispatch:", 1)[0]
        self.assertIn("'tools/audit_stack_frames.py'", push_block)
        self.assertIn("'tools/audit_stack_frames.py'", pr_block)
        self.assertIn("'tests/test_v16_stack_frame_audit.py'", pr_block)


if __name__ == "__main__":
    unittest.main()
