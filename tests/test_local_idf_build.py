import os
import tempfile
import time
import unittest
from pathlib import Path

from tools.local_idf_build import sync_tree_by_content, write_bytes_if_changed


class LocalIdfBuildTest(unittest.TestCase):
    def test_write_bytes_if_changed_preserves_mtime_when_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "a.cc"
            self.assertTrue(write_bytes_if_changed(target, b"int x = 1;\n"))
            old_mtime = target.stat().st_mtime - 60.0
            os.utime(target, (old_mtime, old_mtime))

            # Identical bytes must not rewrite or bump mtime.
            self.assertFalse(write_bytes_if_changed(target, b"int x = 1;\n"))
            self.assertAlmostEqual(target.stat().st_mtime, old_mtime, delta=0.05)

            # Changed bytes must rewrite.
            self.assertTrue(write_bytes_if_changed(target, b"int x = 2;\n"))
            self.assertEqual(target.read_bytes(), b"int x = 2;\n")

    def test_sync_tree_by_content_only_touches_changed_and_deletes_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            dst = Path(tmp) / "dst"
            (src / "sub").mkdir(parents=True)
            (src / "keep.h").write_bytes(b"// keep\n")
            (src / "sub" / "edit.cc").write_bytes(b"int a = 1;\n")

            r1 = sync_tree_by_content(src, dst)
            self.assertEqual(set(r1["updated"]), {"keep.h", "sub/edit.cc"})
            self.assertEqual(r1["removed"], [])

            # Set old mtimes and plant a stale file in dst.
            keep_dst = dst / "keep.h"
            old_t = time.time() - 120.0
            os.utime(keep_dst, (old_t, old_t))
            (dst / "stale.cc").write_bytes(b"// stale\n")

            # Modify only one file in src.
            (src / "sub" / "edit.cc").write_bytes(b"int a = 2;\n")
            r2 = sync_tree_by_content(src, dst)
            self.assertEqual(r2["updated"], ["sub/edit.cc"])
            self.assertEqual(r2["removed"], ["stale.cc"])
            self.assertFalse((dst / "stale.cc").exists())
            self.assertAlmostEqual(keep_dst.stat().st_mtime, old_t, delta=0.05)


if __name__ == "__main__":
    unittest.main()
