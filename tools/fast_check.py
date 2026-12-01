#!/usr/bin/env python3
"""Parallel local Python unittest runner for fast pre-PR and Swarm verification.

Runs `tests/test_*.py` concurrently across worker processes using `unittest discover`
so site-packages `tests` modules (e.g. ultralytics on Windows) never shadow repo tests.

Usage:
  python -m tools.fast_check
  python -m tools.fast_check --pattern "test_p1_*.py" "test_swarm_*.py"
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import fnmatch
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "tests"


def discover_test_files(
    tests_dir: Path,
    patterns: list[str] | None = None,
    excludes: list[str] | None = None,
) -> list[Path]:
    pats = patterns or ["test_*.py"]
    excs = excludes or []
    found: list[Path] = []
    for path in sorted(tests_dir.glob("*.py")):
        if not any(fnmatch.fnmatch(path.name, p) for p in pats):
            continue
        if any(fnmatch.fnmatch(path.name, e) for e in excs):
            continue
        found.append(path)
    return found


def _run_one(test_file: Path, timeout_s: int) -> dict:
    t0 = time.monotonic()
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", test_file.name, "-q"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
    )
    dt = time.monotonic() - t0
    return {
        "file": test_file.name,
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "elapsed_s": round(dt, 2),
        "stderr": proc.stderr.strip() if proc.returncode != 0 else "",
        "stdout": proc.stdout.strip() if proc.returncode != 0 else "",
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pattern", nargs="*", default=["test_*.py"], help="Glob patterns inside tests/")
    parser.add_argument("--exclude", nargs="*", default=[], help="Glob patterns to skip")
    parser.add_argument("--workers", type=int, default=min(8, max(2, os.cpu_count() or 4)))
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)

    files = discover_test_files(TESTS_DIR, args.pattern, args.exclude)
    if not files:
        print("No matching test files found.", file=sys.stderr)
        return 2

    t_all = time.monotonic()
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(_run_one, f, args.timeout): f for f in files}
        for fut in as_completed(futs):
            results.append(fut.result())

    wall_s = time.monotonic() - t_all
    cpu_sum_s = sum(r["elapsed_s"] for r in results)
    failed = [r for r in results if not r["ok"]]
    for r in sorted(results, key=lambda x: (-x["elapsed_s"], x["file"])):
        status = "PASS" if r["ok"] else "FAIL"
        print(f"  [{status}] {r['file']:42s} {r['elapsed_s']:5.2f}s")
        if not r["ok"]:
            if r["stdout"]:
                print(r["stdout"][-1200:])
            if r["stderr"]:
                print(r["stderr"][-1200:])

    print(
        f"\nSUMMARY: {len(results) - len(failed)}/{len(results)} passed | "
        f"wall={wall_s:.2f}s vs serial_sum={cpu_sum_s:.2f}s "
        f"(speedup={cpu_sum_s / max(wall_s, 0.01):.1f}x)"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
