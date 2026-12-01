#!/usr/bin/env python3
"""Single-integration-branch coordinator for multi-branch Swarm rounds.

Eliminates the N-PR serial rebase / CI cascade by:
1. Checking file overlap across candidate branches against a base ref (`check-overlap`)
   and flagging high-contention hotspot files upfront.
2. Merging N candidate branches into ONE integration branch (`merge`) so GitHub Actions
   runs once for the whole Swarm round instead of N serial rebase waves.

Usage:
  python -m tools.swarm_integrate check-overlap --base origin/main branchA branchB ...
  python -m tools.swarm_integrate merge --base origin/main --target integrate/round8 branchA branchB ...
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys

HOTSPOT_FILES = frozenset({
    "scripts/p1_integrate.py",
    "scripts/p1_epd_bench_patch.py",
    "firmware/components/kid_app/CMakeLists.txt",
    "firmware/components/kid_app/include/kid_app/scene_composer.h",
    "tools/build_v10_media_bundle.py",
})


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def changed_files(repo: Path, base: str, ref: str) -> list[str]:
    res = _git(repo, "diff", "--name-only", f"{base}...{ref}")
    return sorted(line.strip() for line in res.stdout.splitlines() if line.strip())


def detect_overlaps(branch_files: dict[str, list[str]]) -> dict:
    file_to_branches: dict[str, list[str]] = defaultdict(list)
    for branch, files in branch_files.items():
        for path in files:
            file_to_branches[path].append(branch)
    overlaps = {
        path: sorted(branches)
        for path, branches in sorted(file_to_branches.items())
        if len(branches) > 1
    }
    hotspot_hits = {
        path: sorted(branches)
        for path, branches in sorted(file_to_branches.items())
        if path in HOTSPOT_FILES
    }
    return {
        "branches": {b: len(fs) for b, fs in branch_files.items()},
        "overlap_count": len(overlaps),
        "overlaps": overlaps,
        "hotspot_hits": hotspot_hits,
        "recommended_order": sorted(
            branch_files.keys(),
            key=lambda b: (
                sum(1 for f in branch_files[b] if f in overlaps),
                len(branch_files[b]),
                b,
            ),
        ),
    }


def merge_into_integration_branch(
    repo: Path,
    *,
    base: str,
    target: str,
    branches: list[str],
    dry_run: bool = False,
) -> dict:
    branch_files = {b: changed_files(repo, base, b) for b in branches}
    report = detect_overlaps(branch_files)
    order = report["recommended_order"]
    if dry_run:
        return {"dry_run": True, "target": target, "base": base, **report}

    _git(repo, "checkout", "-B", target, base)
    merged: list[str] = []
    for branch in order:
        res = _git(
            repo,
            "merge",
            "--no-ff",
            "--no-edit",
            "-m",
            f"merge({target}): integrate {branch}",
            branch,
            check=False,
        )
        if res.returncode != 0:
            conflicts = _git(repo, "diff", "--name-only", "--diff-filter=U", check=False).stdout.splitlines()
            _git(repo, "merge", "--abort", check=False)
            return {
                "ok": False,
                "target": target,
                "base": base,
                "merged": merged,
                "failed_branch": branch,
                "conflicts": [c.strip() for c in conflicts if c.strip()],
                "stderr": res.stderr.strip(),
                **report,
            }
        merged.append(branch)

    head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    return {
        "ok": True,
        "target": target,
        "base": base,
        "head": head,
        "merged": merged,
        **report,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ov = sub.add_parser("check-overlap", help="Inspect file overlap & hotspot contention across branches")
    p_ov.add_argument("--base", default="origin/main")
    p_ov.add_argument("branches", nargs="+")

    p_mg = sub.add_parser("merge", help="Merge all branches into a single integration branch")
    p_mg.add_argument("--base", default="origin/main")
    p_mg.add_argument("--target", required=True)
    p_mg.add_argument("--dry-run", action="store_true")
    p_mg.add_argument("branches", nargs="+")

    args = parser.parse_args(argv)
    if args.cmd == "check-overlap":
        branch_files = {b: changed_files(args.repo, args.base, b) for b in args.branches}
        report = detect_overlaps(branch_files)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    result = merge_into_integration_branch(
        args.repo,
        base=args.base,
        target=args.target,
        branches=args.branches,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
