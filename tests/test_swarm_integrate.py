import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.swarm_integrate import detect_overlaps, merge_into_integration_branch


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


class SwarmIntegrateTest(unittest.TestCase):
    def test_detect_overlaps_and_hotspots(self):
        report = detect_overlaps({
            "feat/a": ["a.py", "scripts/p1_integrate.py"],
            "feat/b": ["b.py"],
            "feat/c": ["c.py", "scripts/p1_integrate.py"],
        })
        self.assertEqual(report["overlap_count"], 1)
        self.assertEqual(report["overlaps"], {"scripts/p1_integrate.py": ["feat/a", "feat/c"]})
        self.assertIn("scripts/p1_integrate.py", report["hotspot_hits"])
        # Zero-overlap branch is ordered first.
        self.assertEqual(report["recommended_order"][0], "feat/b")

    def test_merge_disjoint_branches_into_single_integration_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _git(repo, "init", "-b", "main")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Test")
            (repo / "base.txt").write_text("base\n", encoding="utf-8")
            _git(repo, "add", "base.txt")
            _git(repo, "commit", "-m", "init")

            for name in ("feat/one", "feat/two"):
                _git(repo, "checkout", "-b", name, "main")
                (repo / f"{name.split('/')[-1]}.txt").write_text(name + "\n", encoding="utf-8")
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", f"add {name}")

            res = merge_into_integration_branch(
                repo,
                base="main",
                target="integrate/round-test",
                branches=["feat/one", "feat/two"],
            )
            self.assertTrue(res["ok"])
            self.assertEqual(set(res["merged"]), {"feat/one", "feat/two"})
            self.assertTrue((repo / "one.txt").is_file())
            self.assertTrue((repo / "two.txt").is_file())

    def test_merge_conflict_aborts_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _git(repo, "init", "-b", "main")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Test")
            (repo / "shared.txt").write_text("line1\n", encoding="utf-8")
            _git(repo, "add", "shared.txt")
            _git(repo, "commit", "-m", "init")

            for name, content in (("feat/x", "xxx\n"), ("feat/y", "yyy\n")):
                _git(repo, "checkout", "-b", name, "main")
                (repo / "shared.txt").write_text(content, encoding="utf-8")
                _git(repo, "add", "shared.txt")
                _git(repo, "commit", "-m", name)

            res = merge_into_integration_branch(
                repo,
                base="main",
                target="integrate/conflict-test",
                branches=["feat/x", "feat/y"],
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["conflicts"], ["shared.txt"])
            self.assertEqual(_git(repo, "status", "--short"), "")


if __name__ == "__main__":
    unittest.main()
