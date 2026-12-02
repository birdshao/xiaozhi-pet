import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.auto_idf_gate import (
    evaluate_pre_push,
    evaluate_stop_hook,
    is_firmware_path,
    is_hash_verified,
    record_verified_hash,
)
from tools.local_idf_build import build_lock, firmware_source_digest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_fake_idf(root: Path) -> Path:
    idf = root / "esp-idf-v6.1"
    (idf / "tools").mkdir(parents=True)
    (idf / "tools" / "idf.py").write_text("# stub\n", encoding="utf-8")
    return idf


def _make_fake_repo(root: Path) -> Path:
    repo = root / "repo"
    (repo / "firmware" / "components" / "kid_app" / "src").mkdir(parents=True)
    (repo / "scripts").mkdir(parents=True)
    (repo / "version-lock.json").write_text('{"esp_idf":"6.1"}\n', encoding="utf-8")
    (repo / "firmware" / "components" / "kid_app" / "src" / "a.cc").write_text("int x=1;\n", encoding="utf-8")
    return repo


class AutoIdfGateTest(unittest.TestCase):
    def test_is_firmware_path_filtering(self):
        self.assertTrue(is_firmware_path("firmware/components/kid_app/src/action_guide.cc"))
        self.assertTrue(is_firmware_path("scripts/p1_integrate.py"))
        self.assertTrue(is_firmware_path("scripts/p1_epd_bench_patch.py"))
        self.assertFalse(is_firmware_path("docs/README.md"))
        self.assertFalse(is_firmware_path("tools/build_v10_media_bundle.py"))

    def test_stop_hook_skips_non_normal_or_non_idle_or_continuation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            idf = _make_fake_idf(tmp_p)
            repo = _make_fake_repo(tmp_p)
            called = []

            def runner(r, i, c):
                called.append(1)
                return True, "ok"

            for bad_payload in (
                {"terminationReason": "USER_CANCELED", "fullyIdle": True, "continuationActive": False, "cwd": str(repo)},
                {"terminationReason": "NO_TOOL_CALL", "fullyIdle": False, "continuationActive": False, "cwd": str(repo)},
                {"terminationReason": "NO_TOOL_CALL", "fullyIdle": True, "continuationActive": True, "cwd": str(repo)},
            ):
                res = evaluate_stop_hook(
                    bad_payload,
                    idf_path=idf,
                    cache_root=tmp_p / "cache",
                    runner=runner,
                    changed_fn=lambda _: ["firmware/components/kid_app/src/a.cc"],
                )
                self.assertEqual(res["decision"], "allow")
            self.assertEqual(called, [])

    def test_stop_hook_blocks_on_compile_error_and_dedups_on_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            idf = _make_fake_idf(tmp_p)
            repo = _make_fake_repo(tmp_p)
            cache = tmp_p / "cache"
            payload = {
                "terminationReason": "NO_TOOL_CALL",
                "fullyIdle": True,
                "continuationActive": False,
                "cwd": str(repo),
            }

            # 1) Compile error -> decision=continue with compiler diagnostic
            fail_res = evaluate_stop_hook(
                payload,
                idf_path=idf,
                cache_root=cache,
                runner=lambda r, i, c: (False, "error: invalid conversion from int* to esp_err_t*"),
                changed_fn=lambda _: ["firmware/components/kid_app/src/a.cc"],
            )
            self.assertEqual(fail_res["decision"], "continue")
            self.assertIn("esp_err_t", fail_res["reason"])

            # 2) Compile passes -> hash recorded, subsequent call deduplicates without calling runner
            calls = []

            def ok_runner(r, i, c):
                calls.append(1)
                return True, "OK"

            res1 = evaluate_stop_hook(
                payload,
                idf_path=idf,
                cache_root=cache,
                runner=ok_runner,
                changed_fn=lambda _: ["firmware/components/kid_app/src/a.cc"],
            )
            res2 = evaluate_stop_hook(
                payload,
                idf_path=idf,
                cache_root=cache,
                runner=ok_runner,
                changed_fn=lambda _: ["firmware/components/kid_app/src/a.cc"],
            )
            self.assertEqual(res1["decision"], "allow")
            self.assertEqual(res2["decision"], "allow")
            self.assertEqual(len(calls), 1)
            self.assertTrue(is_hash_verified(cache, firmware_source_digest(repo)))

    def test_pre_push_skip_and_block_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            idf = _make_fake_idf(tmp_p)
            repo = _make_fake_repo(tmp_p)
            cache = tmp_p / "cache"

            # Non-firmware change -> exit 0 without calling runner
            code, _ = evaluate_pre_push(
                repo, [], idf_path=idf, cache_root=cache,
                runner=lambda r, i, c: self.fail("should not build"),
                changed_fn=lambda r, l: [],
            )
            self.assertEqual(code, 0)

            # Firmware change + build failure -> exit 1
            code, msg = evaluate_pre_push(
                repo, [], idf_path=idf, cache_root=cache,
                runner=lambda r, i, c: (False, "ld: undefined reference"),
                changed_fn=lambda r, l: ["firmware/components/kid_app/src/a.cc"],
            )
            self.assertEqual(code, 1)
            self.assertIn("BLOCKED", msg)

            # SKIP_LOCAL_IDF=1 -> exit 0
            with patch.dict(os.environ, {"SKIP_LOCAL_IDF": "1"}):
                code, msg = evaluate_pre_push(
                    repo, [], idf_path=idf, cache_root=cache,
                    runner=lambda r, i, c: self.fail("should skip"),
                    changed_fn=lambda r, l: ["firmware/components/kid_app/src/a.cc"],
                )
                self.assertEqual(code, 0)
                self.assertIn("SKIP_LOCAL_IDF", msg)

            # Verified hash -> cached instant exit 0
            record_verified_hash(cache, firmware_source_digest(repo))
            code, msg = evaluate_pre_push(
                repo, [], idf_path=idf, cache_root=cache,
                runner=lambda r, i, c: self.fail("should reuse verified hash"),
                changed_fn=lambda r, l: ["firmware/components/kid_app/src/a.cc"],
            )
            self.assertEqual(code, 0)
            self.assertIn("cached", msg)

    def test_hooks_json_and_build_lock(self):
        hooks_path = REPO_ROOT / ".agents" / "hooks.json"
        doc = json.loads(hooks_path.read_text(encoding="utf-8"))
        self.assertIn("local-idf-build-gate", doc)
        stop_handlers = doc["local-idf-build-gate"]["Stop"]
        self.assertEqual(stop_handlers[0]["type"], "command")
        self.assertGreaterEqual(stop_handlers[0]["timeout"], 90)
        with tempfile.TemporaryDirectory() as tmp:
            with build_lock(Path(tmp), timeout_s=5.0):
                self.assertTrue((Path(tmp) / ".build.lock").is_file())


if __name__ == "__main__":
    unittest.main()
