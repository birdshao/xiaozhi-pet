#!/usr/bin/env python3
"""Automatic local ESP-IDF v6.1 incremental build gate for Antigravity Stop hook & Git pre-push.

Fast short-circuits (< 50 ms) ensure zero overhead for non-firmware edits:
1. `SKIP_LOCAL_IDF=1` immediately bypasses the gate.
2. Missing local ESP-IDF (`$IDF_PATH` or `~/esp/esp-idf-v6.1`) silently allows.
3. Only triggers when modified/pushed paths intersect firmware sources
   (`firmware/components/kid_app/**`, `scripts/p1_integrate.py`,
   `scripts/p1_epd_bench_patch.py`, or `version-lock.json`).
4. Content-hash deduplication skips re-building when the exact firmware tree
   digest already passed local ESP-IDF verification.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.local_idf_build import (  # noqa: E402
    DEFAULT_CACHE_ROOT,
    DEFAULT_IDF_PATH,
    DEFAULT_TOOLS_PATH,
    firmware_source_digest,
)

VERIFIED_HASHES_FILENAME = ".pet_verified_fw_hashes.json"
MAX_STORED_HASHES = 24
ZERO_SHA = "0" * 40

FIRMWARE_EXACT_PATHS = frozenset({
    "scripts/p1_integrate.py",
    "scripts/p1_epd_bench_patch.py",
    "scripts/p4_audio_queue_patch.py",
    "scripts/v4_mic_tap_patch.py",
    "scripts/v8_mic_frame_tap_patch.py",
    "version-lock.json",
})
FIRMWARE_PREFIXES = (
    "firmware/components/kid_app/",
)


def is_firmware_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("./")
    if norm in FIRMWARE_EXACT_PATHS:
        return True
    return any(norm.startswith(prefix) for prefix in FIRMWARE_PREFIXES)


def has_local_idf(idf_path: Path | None = None) -> bool:
    resolved = idf_path or Path(os.environ.get("IDF_PATH") or DEFAULT_IDF_PATH)
    return (resolved / "tools" / "idf.py").is_file()


def _git_lines(repo: Path, *args: str) -> list[str]:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0:
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def changed_firmware_files_working_tree(repo: Path) -> list[str]:
    """Return firmware-affecting files modified in working tree, index, or ahead of origin/main."""
    candidates: set[str] = set()
    for line in _git_lines(repo, "status", "--porcelain"):
        # Format: XY path or XY old -> new
        path_part = line[3:] if len(line) > 3 else ""
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1]
        path_part = path_part.strip().strip('"')
        if path_part:
            candidates.add(path_part)
    # Also include committed changes on current branch relative to origin/main
    for path in _git_lines(repo, "diff", "--name-only", "origin/main...HEAD"):
        candidates.add(path)
    return sorted(p for p in candidates if is_firmware_path(p))


def changed_firmware_files_for_push(repo: Path, push_lines: list[str]) -> list[str]:
    """Inspect git pre-push stdin lines (`local_ref local_sha remote_ref remote_sha`)."""
    candidates: set[str] = set()
    parsed_any = False
    for raw in push_lines:
        parts = raw.strip().split()
        if len(parts) < 4:
            continue
        parsed_any = True
        _local_ref, local_sha, _remote_ref, remote_sha = parts[:4]
        if local_sha == ZERO_SHA:
            continue  # branch deletion
        if remote_sha == ZERO_SHA:
            diff_range = f"origin/main...{local_sha}"
        else:
            diff_range = f"{remote_sha}..{local_sha}"
        for path in _git_lines(repo, "diff", "--name-only", diff_range):
            candidates.add(path)
    if not parsed_any:
        for path in _git_lines(repo, "diff", "--name-only", "origin/main...HEAD"):
            candidates.add(path)
    return sorted(p for p in candidates if is_firmware_path(p))


def _verified_hashes_file(cache_root: Path) -> Path:
    return cache_root / VERIFIED_HASHES_FILENAME


def is_hash_verified(cache_root: Path, digest: str) -> bool:
    p = _verified_hashes_file(cache_root)
    if not p.is_file():
        return False
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        return digest in (doc.get("hashes") or [])
    except (OSError, json.JSONDecodeError):
        return False


def record_verified_hash(cache_root: Path, digest: str) -> None:
    cache_root.mkdir(parents=True, exist_ok=True)
    p = _verified_hashes_file(cache_root)
    hashes: list[str] = []
    if p.is_file():
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            hashes = [str(x) for x in (doc.get("hashes") or []) if x != digest]
        except (OSError, json.JSONDecodeError):
            hashes = []
    hashes.append(digest)
    hashes = hashes[-MAX_STORED_HASHES:]
    p.write_text(json.dumps({"hashes": hashes}, indent=2) + "\n", encoding="utf-8")


def default_build_runner(source_repo: Path, idf_path: Path, cache_root: Path) -> tuple[bool, str]:
    """Run incremental local_idf_build.py as a subprocess and capture concise tail on failure."""
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "tools.local_idf_build",
        "--source-repo",
        str(source_repo),
        "--idf-path",
        str(idf_path),
        "--tools-path",
        str(Path(os.environ.get("IDF_TOOLS_PATH") or DEFAULT_TOOLS_PATH)),
        "--cache-root",
        str(cache_root),
    ]
    proc = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode == 0:
        return True, proc.stdout.strip()[-600:]
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    lines = combined.splitlines()
    tail = "\n".join(lines[-35:])
    return False, tail


def _resolve_repo_from_payload(payload: dict) -> Path | None:
    candidates: list[str] = []
    if isinstance(payload.get("cwd"), str) and payload["cwd"].strip():
        candidates.append(payload["cwd"].strip())
    for wp in payload.get("workspacePaths") or []:
        if isinstance(wp, str) and wp.strip():
            candidates.append(wp.strip())
    for cand in candidates:
        p = Path(cand)
        if (p / "version-lock.json").is_file() and (p / "firmware" / "components" / "kid_app").is_dir():
            return p
        # Walk up to git root if cwd is a subdirectory
        for parent in p.parents:
            if (parent / "version-lock.json").is_file() and (parent / "firmware" / "components" / "kid_app").is_dir():
                return parent
    return None


def evaluate_stop_hook(
    payload: dict,
    *,
    idf_path: Path | None = None,
    cache_root: Path = DEFAULT_CACHE_ROOT,
    runner: Callable[[Path, Path, Path], tuple[bool, str]] = default_build_runner,
    changed_fn: Callable[[Path], list[str]] = changed_firmware_files_working_tree,
) -> dict:
    """Evaluate Antigravity `Stop` hook payload and return JSON decision object."""
    if os.environ.get("SKIP_LOCAL_IDF", "").strip().lower() in ("1", "true", "yes"):
        return {"decision": "allow"}
    if payload.get("terminationReason") != "NO_TOOL_CALL":
        return {"decision": "allow"}
    if payload.get("fullyIdle") is False:
        return {"decision": "allow"}
    if payload.get("continuationActive") is True:
        return {"decision": "allow"}

    resolved_idf = idf_path or Path(os.environ.get("IDF_PATH") or DEFAULT_IDF_PATH)
    if not has_local_idf(resolved_idf):
        return {"decision": "allow"}

    repo = _resolve_repo_from_payload(payload)
    if repo is None:
        return {"decision": "allow"}

    fw_files = changed_fn(repo)
    if not fw_files:
        return {"decision": "allow"}

    digest = firmware_source_digest(repo)
    if is_hash_verified(cache_root, digest):
        return {"decision": "allow"}

    ok, detail = runner(repo, resolved_idf, cache_root)
    if ok:
        record_verified_hash(cache_root, digest)
        return {"decision": "allow"}

    file_list = ", ".join(fw_files[:8])
    if len(fw_files) > 8:
        file_list += f" (+{len(fw_files) - 8} more)"
    return {
        "decision": "continue",
        "reason": (
            f"[auto-local-idf] Local ESP-IDF v6.1 incremental build FAILED for modified firmware files "
            f"({file_list}). Fix the Xtensa/ESP-IDF compiler error below before finishing "
            f"(or set SKIP_LOCAL_IDF=1 to bypass):\n\n{detail}"
        ),
    }


def evaluate_pre_push(
    repo: Path,
    push_lines: list[str],
    *,
    idf_path: Path | None = None,
    cache_root: Path = DEFAULT_CACHE_ROOT,
    runner: Callable[[Path, Path, Path], tuple[bool, str]] = default_build_runner,
    changed_fn: Callable[[Path, list[str]], list[str]] = changed_firmware_files_for_push,
) -> tuple[int, str]:
    """Evaluate git pre-push hook; returns (exit_code, human_message)."""
    if os.environ.get("SKIP_LOCAL_IDF", "").strip().lower() in ("1", "true", "yes"):
        return 0, "[pre-push] SKIP_LOCAL_IDF=1 set, skipping local ESP-IDF build gate."

    resolved_idf = idf_path or Path(os.environ.get("IDF_PATH") or DEFAULT_IDF_PATH)
    if not has_local_idf(resolved_idf):
        return 0, ""

    fw_files = changed_fn(repo, push_lines)
    if not fw_files:
        return 0, ""

    digest = firmware_source_digest(repo)
    if is_hash_verified(cache_root, digest):
        return 0, f"[pre-push] Local ESP-IDF build already verified for firmware hash {digest[:10]} (cached)."

    sys.stderr.write(
        f"[pre-push] Detected {len(fw_files)} changed firmware file(s); running local ESP-IDF v6.1 incremental build...\n"
    )
    sys.stderr.flush()
    ok, detail = runner(repo, resolved_idf, cache_root)
    if ok:
        record_verified_hash(cache_root, digest)
        return 0, f"[pre-push] Local ESP-IDF incremental build PASSED ({digest[:10]})."
    return 1, (
        f"[pre-push] BLOCKED: Local ESP-IDF v6.1 incremental build FAILED.\n"
        f"Fix the error below before pushing (or bypass with SKIP_LOCAL_IDF=1 git push):\n\n{detail}"
    )


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stop-hook", help="Antigravity Stop lifecycle hook (JSON stdin -> JSON stdout)")
    p_push = sub.add_parser("pre-push", help="Git pre-push hook (reads pushed refs on stdin)")
    p_push.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)

    if args.cmd == "stop-hook":
        raw = sys.stdin.read().strip()
        payload = json.loads(raw) if raw else {}
        out = evaluate_stop_hook(payload)
        print(json.dumps(out, ensure_ascii=False))
        return 0

    if args.cmd == "pre-push":
        push_lines = sys.stdin.read().splitlines() if not sys.stdin.isatty() else []
        code, msg = evaluate_pre_push(args.repo, push_lines)
        if msg:
            print(msg, file=sys.stderr)
        return code

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
