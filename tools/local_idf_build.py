#!/usr/bin/env python3
"""Fast local incremental ESP-IDF v6.1 builder for Waveshare ESP32-S3 ePaper 3.97.

Maintains a persistent pinned `xiaozhi-esp32` build tree + ccache outside the Git
repository so incremental C++ edits compile and link in ~10-25 seconds instead of
waiting 3-4 minutes for cloud GitHub Actions:

1. Syncs `firmware/components/kid_app` and the 8 patched upstream files using
   content comparison (`write_if_changed`) so unchanged files keep their mtime
   and Ninja only recompiles edited translation units.
2. Tracks a configuration fingerprint (`config.json`, `kid_app/CMakeLists.txt`,
   `kid_app/Kconfig.projbuild`, `wake_word`, `epd_window`). Upstream
   `scripts/build.py` (which resets `sdkconfig` and runs `idf.py reconfigure`)
   only runs on cold bootstrap or when the config fingerprint changes; otherwise
   Ninja runs directly against the existing `build/build.ninja`.
3. Validates and packages `build/xiaozhi.bin` via `scripts/p1_app_only_artifact.py`
   (app-only, `< 0x3EF000`, never writes Flash or merged images).

Usage:
  python -m tools.local_idf_build
  python -m tools.local_idf_build --epd-window
  python -m tools.local_idf_build --source-repo C:/Users/bird/dev/xiaozhi-pet
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Iterator

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IDF_PATH = Path.home() / "esp" / "esp-idf-v6.1"
DEFAULT_TOOLS_PATH = Path.home() / ".espressif"
DEFAULT_CACHE_ROOT = Path.home() / "esp" / "xiaozhi-pet-build-cache"
STATE_FILENAME = ".pet_local_build_state.json"
BOARD_DIR = "waveshare/esp32-s3-epaper-3.97"
BOARD_NAME = "esp32-s3-epaper-3.97"
FIRMWARE_VERSION_FILE = "FIRMWARE_VERSION"
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$")


def resolve_firmware_version(source_repo: Path, override: str | None = None) -> str:
    raw = (override or "").strip()
    if not raw:
        ver_file = source_repo / FIRMWARE_VERSION_FILE
        if ver_file.is_file():
            raw = ver_file.read_text(encoding="utf-8").strip()
    if not raw:
        return "2.5.2"
    if not SEMVER_RE.fullmatch(raw):
        raise ValueError(f"Invalid firmware SemVer {raw!r}; expected MAJOR.MINOR.PATCH")
    return raw


def patch_project_ver(cmake_text: str, version: str) -> str:
    patched, count = re.subn(
        r'(?m)^set\(PROJECT_VER\s+"[^"]+"\)$',
        f'set(PROJECT_VER "{version}")',
        cmake_text,
    )
    if count != 1:
        raise RuntimeError(f"Expected 1 PROJECT_VER line in CMakeLists.txt, found {count}")
    return patched


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_bytes_if_changed(path: Path, data: bytes) -> bool:
    """Write `data` to `path` only when missing or bytes differ, preserving mtime."""
    if path.is_file():
        try:
            if path.read_bytes() == data:
                return False
        except OSError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def sync_tree_by_content(
    src: Path, dst: Path, file_transform=None
) -> dict[str, list[str]]:
    """Mirror `src` into `dst`, only modifying files whose bytes changed."""
    dst.mkdir(parents=True, exist_ok=True)
    updated: list[str] = []
    removed: list[str] = []
    expected: set[Path] = set()

    for item in sorted(src.rglob("*")):
        if "__pycache__" in item.parts or item.suffix == ".pyc":
            continue
        rel = item.relative_to(src)
        target = dst / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        expected.add(rel)
        data = item.read_bytes()
        if file_transform is not None:
            data = file_transform(rel, data)
        if write_bytes_if_changed(target, data):
            updated.append(rel.as_posix())

    for existing in sorted(dst.rglob("*"), reverse=True):
        rel = existing.relative_to(dst)
        if existing.is_file():
            if rel not in expected:
                existing.unlink()
                removed.append(rel.as_posix())
        elif existing.is_dir():
            try:
                existing.rmdir()
            except OSError:
                pass

    return {"updated": updated, "removed": removed}


def _load_module_from_file(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module {name} from {file_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _git_show_head(upstream: Path, rel_path: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(upstream), "show", f"HEAD:{rel_path}"],
        capture_output=True,
        check=True,
    )
    return res.stdout.decode("utf-8")


def sync_upstream_patches(
    source_repo: Path,
    upstream: Path,
    *,
    wake_word: str | None = None,
    epd_window: bool = False,
    firmware_version: str | None = None,
) -> dict:
    """Apply `scripts/p1_integrate.py` patches from pristine upstream HEAD via content-diff."""
    # Ensure imports inside source_repo/scripts resolve against source_repo first.
    repo_str = str(source_repo.resolve())
    if repo_str not in sys.path:
        sys.path.insert(0, repo_str)

    # Clear cached scripts modules so --source-repo edits take effect cleanly.
    for mod_name in list(sys.modules):
        if mod_name == "scripts" or mod_name.startswith("scripts."):
            del sys.modules[mod_name]

    p1 = _load_module_from_file("scripts.p1_integrate", source_repo / "scripts" / "p1_integrate.py")
    p4 = _load_module_from_file(
        "scripts.p4_audio_queue_patch", source_repo / "scripts" / "p4_audio_queue_patch.py"
    )
    v4 = _load_module_from_file("scripts.v4_mic_tap_patch", source_repo / "scripts" / "v4_mic_tap_patch.py")
    v8 = _load_module_from_file(
        "scripts.v8_mic_frame_tap_patch", source_repo / "scripts" / "v8_mic_frame_tap_patch.py"
    )

    resolved_ver = resolve_firmware_version(source_repo, firmware_version)
    board_rel = p1.BOARD_REL
    rel_map = {
        "CMakeLists.txt": lambda s: patch_project_ver(s, resolved_ver),
        "main/CMakeLists.txt": lambda s: p1.patch_main_cmake(s),
        f"{board_rel}/custom_lcd_display.h": lambda s: p1.patch_display_voice_h(
            p1.patch_display_h(p1.patch_display_transport_h(s))
        ),
        f"{board_rel}/custom_lcd_display.cc": lambda s: p1.patch_display_cc(
            p1.patch_display_transport_cc(s)
        ),
        f"{board_rel}/waveshare-s3-epaper-3.97.cc": lambda s: p1.patch_power_save_timer(p1.patch_board(s)),
        f"{board_rel}/config.json": lambda s: p1.patch_board_config(
            s, wake_word=wake_word, epd_window=epd_window
        ),
        "main/audio/audio_service.h": lambda s: v8.patch_audio_h(v4.patch_audio_h(p4.patch_audio_h(s))),
        "main/audio/audio_service.cc": lambda s: v8.patch_audio_cc(v4.patch_audio_cc(p4.patch_audio_cc(s))),
        "main/audio/engines/afe_audio_engine.cc": lambda s: p4.patch_afe_engine_cc(s),
        "main/application.cc": lambda s: p4.patch_application_cc(s),
        "main/protocols/websocket_protocol.cc": lambda s: p4.patch_websocket_protocol_cc(s),
        "main/Kconfig.projbuild": lambda s: p4.patch_kconfig_projbuild(s),
    }

    patched_outputs: dict[str, bytes] = {}
    for rel, fn in rel_map.items():
        base_text = _git_show_head(upstream, rel)
        patched_outputs[rel] = fn(base_text).encode("utf-8")

    changed_upstream: list[str] = []
    for rel, data in patched_outputs.items():
        if write_bytes_if_changed(upstream / rel, data):
            changed_upstream.append(rel)

    from tools.make_prompt_audio import ITEMS as PROMPT_ITEMS, RATE as PROMPT_RATE, encode_ima_adpcm_wav
    import io as _io
    import struct as _struct
    import wave as _wave

    prompt_names = {f"assets/prompts/prompt_{item}.wav" for item in PROMPT_ITEMS}

    def _transform_kid_app_file(rel: Path, data: bytes) -> bytes:
        if rel.as_posix() not in prompt_names:
            return data
        if len(data) >= 22 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
            if data[12:16] == b"fmt " and _struct.unpack_from("<H", data, 20)[0] == 0x0011:
                return data
        with _wave.open(_io.BytesIO(data), "rb") as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, PROMPT_RATE):
                return data
            raw = w.readframes(w.getnframes())
        samples = _struct.unpack(f"<{len(raw) // 2}h", raw)
        return encode_ima_adpcm_wav(samples, sample_rate=PROMPT_RATE)

    kid_sync = sync_tree_by_content(
        source_repo / "firmware" / "components" / "kid_app",
        upstream / "components" / "kid_app",
        file_transform=_transform_kid_app_file,
    )

    cmake_bytes = (source_repo / "firmware" / "components" / "kid_app" / "CMakeLists.txt").read_bytes()
    kconfig_bytes = (source_repo / "firmware" / "components" / "kid_app" / "Kconfig.projbuild").read_bytes()
    resolved_ww = p1.resolve_wake_word(wake_word)
    cfg_fingerprint = _sha256_bytes(
        json.dumps(
            {
                "board_config_sha": _sha256_bytes(patched_outputs[f"{board_rel}/config.json"]),
                "main_cmake_sha": _sha256_bytes(patched_outputs["main/CMakeLists.txt"]),
                "kid_cmake_sha": _sha256_bytes(cmake_bytes),
                "kid_kconfig_sha": _sha256_bytes(kconfig_bytes),
                "wake_word": resolved_ww,
                "epd_window": bool(epd_window),
            },
            sort_keys=True,
        ).encode("utf-8")
    )

    return {
        "changed_upstream": changed_upstream,
        "changed_kid_app": kid_sync["updated"],
        "removed_kid_app": kid_sync["removed"],
        "config_fingerprint": cfg_fingerprint,
        "wake_word": resolved_ww,
        "epd_window": bool(epd_window),
        "firmware_version": resolved_ver,
    }


def _capture_idf_env(idf_path: Path, tools_path: Path, ccache_dir: Path, base_dir: Path) -> dict[str, str]:
    """Export ESP-IDF environment variables (cached on disk by IDF+tools paths)."""
    idf_tools_py = idf_path / "tools" / "idf_tools.py"
    if not idf_tools_py.is_file():
        raise RuntimeError(f"ESP-IDF not found at {idf_path} (missing {idf_tools_py})")

    env = dict(os.environ)
    env["IDF_PATH"] = str(idf_path)
    env["IDF_TOOLS_PATH"] = str(tools_path)
    env["IDF_CCACHE_ENABLE"] = "1"
    env["CCACHE_DIR"] = str(ccache_dir)
    env["CCACHE_BASEDIR"] = str(base_dir)
    env["CCACHE_COMPILERCHECK"] = "content"
    env["CCACHE_COMPRESS"] = "1"
    env["CCACHE_MAXSIZE"] = "2G"
    env["PYTHONUTF8"] = "1"

    env_cache_file = base_dir / ".pet_idf_env_cache.json"
    cache_key = f"{idf_path.resolve()}|{tools_path.resolve()}|{idf_tools_py.stat().st_mtime_ns}"
    exported: dict[str, str] | None = None
    if env_cache_file.is_file():
        try:
            doc = json.loads(env_cache_file.read_text(encoding="utf-8"))
            if doc.get("key") == cache_key and isinstance(doc.get("vars"), dict):
                exported = {str(k): str(v) for k, v in doc["vars"].items()}
        except (OSError, json.JSONDecodeError):
            exported = None

    if exported is None:
        res = subprocess.run(
            [sys.executable, str(idf_tools_py), "export", "--format=key-value"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        exported = {}
        for line in res.stdout.splitlines():
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            if k:
                exported[k] = v
        try:
            env_cache_file.write_text(
                json.dumps({"key": cache_key, "vars": exported}, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    for k, v in exported.items():
        if k.upper() == "PATH":
            v = v.replace("%PATH%", env.get("PATH", "")).replace("$PATH", env.get("PATH", ""))
            env["PATH"] = v
        else:
            env[k] = v
    return env


def ensure_upstream_checkout(source_repo: Path, upstream: Path) -> str:
    manifest = json.loads((source_repo / "version-lock.json").read_text(encoding="utf-8"))
    fw = manifest["firmware"]
    expected_sha = fw["commit"]
    if not (upstream / ".git").exists():
        upstream.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "git",
                "-c",
                "core.longpaths=true",
                "clone",
                "--depth",
                "1",
                "--branch",
                fw["tag"],
                fw["repository"],
                str(upstream),
            ],
            check=True,
        )
        subprocess.run(["git", "-C", str(upstream), "switch", "--detach", expected_sha], check=True)
    actual = subprocess.check_output(["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True).strip()
    if actual != expected_sha:
        raise RuntimeError(f"Upstream {upstream} HEAD={actual}, expected {expected_sha}")
    return actual


def _find_idf_python(env: dict[str, str]) -> str:
    venv = env.get("IDF_PYTHON_ENV_PATH")
    if venv:
        for cand in (
            Path(venv) / "Scripts" / "python.exe",
            Path(venv) / "bin" / "python",
            Path(venv) / "bin" / "python3",
        ):
            if cand.is_file():
                return str(cand)
    return sys.executable


def _find_ninja(env: dict[str, str]) -> str | None:
    return shutil.which("ninja", path=env.get("PATH"))


def firmware_source_digest(
    source_repo: Path,
    *,
    wake_word: str | None = None,
    epd_window: bool = False,
) -> str:
    """Deterministic SHA256 digest of all local firmware inputs."""
    h = hashlib.sha256()
    h.update(f"ww={wake_word or 'tuantuan'}|epd={int(bool(epd_window))}\n".encode("utf-8"))
    tracked_singles = (
        source_repo / "version-lock.json",
        source_repo / FIRMWARE_VERSION_FILE,
        source_repo / "scripts" / "p1_integrate.py",
        source_repo / "scripts" / "p1_epd_bench_patch.py",
        source_repo / "scripts" / "p4_audio_queue_patch.py",
        source_repo / "scripts" / "v4_mic_tap_patch.py",
        source_repo / "scripts" / "v8_mic_frame_tap_patch.py",
    )
    for path in tracked_singles:
        if path.is_file():
            rel = path.relative_to(source_repo).as_posix()
            h.update(rel.encode("utf-8") + b"\x00")
            h.update(path.read_bytes() + b"\x00")
    kid_dir = source_repo / "firmware" / "components" / "kid_app"
    if kid_dir.is_dir():
        for item in sorted(kid_dir.rglob("*")):
            if not item.is_file() or "__pycache__" in item.parts or item.suffix == ".pyc":
                continue
            rel = item.relative_to(source_repo).as_posix()
            h.update(rel.encode("utf-8") + b"\x00")
            h.update(item.read_bytes() + b"\x00")
    return h.hexdigest()


@contextmanager
def build_lock(cache_root: Path, *, timeout_s: float = 300.0) -> Iterator[None]:
    """Cross-platform exclusive file lock serializing concurrent builds/pushes."""
    cache_root.mkdir(parents=True, exist_ok=True)
    lock_path = cache_root / ".build.lock"
    fh = lock_path.open("a+b")
    deadline = time.monotonic() + timeout_s
    acquired = False
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    if lock_path.stat().st_size == 0:
                        fh.write(b" ")
                        fh.flush()
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for local IDF build lock: {lock_path}")
                time.sleep(0.25)
        yield
    finally:
        if acquired:
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()


def run_local_build(
    *,
    source_repo: Path,
    idf_path: Path,
    tools_path: Path,
    cache_root: Path,
    out_dir: Path,
    wake_word: str | None = None,
    epd_window: bool = False,
    firmware_version: str | None = None,
    force_reconfigure: bool = False,
) -> dict:
    with build_lock(cache_root):
        return _run_local_build_locked(
            source_repo=source_repo,
            idf_path=idf_path,
            tools_path=tools_path,
            cache_root=cache_root,
            out_dir=out_dir,
            wake_word=wake_word,
            epd_window=epd_window,
            firmware_version=firmware_version,
            force_reconfigure=force_reconfigure,
        )


def _run_local_build_locked(
    *,
    source_repo: Path,
    idf_path: Path,
    tools_path: Path,
    cache_root: Path,
    out_dir: Path,
    wake_word: str | None = None,
    epd_window: bool = False,
    firmware_version: str | None = None,
    force_reconfigure: bool = False,
) -> dict:
    t_total = time.monotonic()
    source_repo = source_repo.resolve()
    upstream = cache_root / "xiaozhi-esp32"
    ccache_dir = cache_root / ".ccache"
    ccache_dir.mkdir(parents=True, exist_ok=True)

    upstream_sha = ensure_upstream_checkout(source_repo, upstream)

    t_sync0 = time.monotonic()
    sync_info = sync_upstream_patches(
        source_repo,
        upstream,
        wake_word=wake_word,
        epd_window=epd_window,
        firmware_version=firmware_version,
    )
    sync_s = round(time.monotonic() - t_sync0, 3)

    state_file = upstream / STATE_FILENAME
    prev_state = {}
    if state_file.is_file():
        try:
            prev_state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prev_state = {}

    build_ninja = upstream / "build" / "build.ninja"
    sdkconfig = upstream / "sdkconfig"
    need_full_configure = (
        force_reconfigure
        or not build_ninja.is_file()
        or not sdkconfig.is_file()
        or prev_state.get("config_fingerprint") != sync_info["config_fingerprint"]
    )

    env = _capture_idf_env(idf_path, tools_path, ccache_dir, cache_root)
    idf_python = _find_idf_python(env)
    ninja_exe = _find_ninja(env)

    t_build0 = time.monotonic()
    if need_full_configure:
        mode = "full_configure_and_build"
        cmd = [idf_python, "scripts/build.py", BOARD_DIR, "--name", BOARD_NAME]
        subprocess.run(cmd, cwd=upstream, env=env, check=True)
        state_file.write_text(
            json.dumps(
                {
                    "config_fingerprint": sync_info["config_fingerprint"],
                    "wake_word": sync_info["wake_word"],
                    "epd_window": sync_info["epd_window"],
                    "upstream_sha": upstream_sha,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    else:
        mode = "incremental_ninja_app" if ninja_exe else "incremental_idf_build"
        if ninja_exe:
            cmd = [ninja_exe, "-C", str(upstream / "build"), "app"]
        else:
            cmd = [idf_python, str(idf_path / "tools" / "idf.py"), "app"]
        subprocess.run(cmd, cwd=upstream, env=env, check=True)
    build_s = round(time.monotonic() - t_build0, 3)

    # Validate & package immutable app-only OTA image
    pet_sha = subprocess.check_output(
        ["git", "-C", str(source_repo), "rev-parse", "HEAD"], text=True
    ).strip()
    pkg = _load_module_from_file(
        "scripts.p1_app_only_artifact", source_repo / "scripts" / "p1_app_only_artifact.py"
    )
    manifest = pkg.package(
        upstream / "build" / "xiaozhi.bin",
        out_dir,
        upstream_commit=upstream_sha,
        pet_commit=pet_sha,
        run_id="0",
    )
    manifest["firmware_version"] = sync_info["firmware_version"]
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    total_s = round(time.monotonic() - t_total, 3)
    return {
        "ok": True,
        "mode": mode,
        "sync_s": sync_s,
        "build_s": build_s,
        "total_s": total_s,
        "wake_word": sync_info["wake_word"],
        "epd_window": sync_info["epd_window"],
        "firmware_version": sync_info["firmware_version"],
        "changed_upstream": sync_info["changed_upstream"],
        "changed_kid_app": sync_info["changed_kid_app"],
        "removed_kid_app": sync_info["removed_kid_app"],
        "image_size": manifest["image_size"],
        "image_sha256": manifest["image_sha256"],
        "output_bin": str((out_dir / pkg.NAME).resolve()),
        "manifest": str((out_dir / "manifest.json").resolve()),
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-repo", type=Path, default=REPO_ROOT)
    parser.add_argument(
        "--idf-path",
        type=Path,
        default=Path(os.environ.get("IDF_PATH") or DEFAULT_IDF_PATH),
    )
    parser.add_argument(
        "--tools-path",
        type=Path,
        default=Path(os.environ.get("IDF_TOOLS_PATH") or DEFAULT_TOOLS_PATH),
    )
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_CACHE_ROOT)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--wake-word", default=None, choices=("tuantuan", "xiaozhi"))
    parser.add_argument("--epd-window", action="store_true", help="Enable CONFIG_KID_PET_EPD_WINDOW=y")
    parser.add_argument("--version", default=None, help="Override FIRMWARE_VERSION (MAJOR.MINOR.PATCH)")
    parser.add_argument("--reconfigure", action="store_true", help="Force full scripts/build.py reconfigure")
    parser.add_argument("--watch", action="store_true", help="Watch firmware sources and auto-rebuild on save")
    parser.add_argument("--debounce-s", type=float, default=1.5, help="Debounce window in seconds for --watch")
    args = parser.parse_args(argv)

    out_dir = args.out or (args.cache_root / "release")
    if args.watch:
        print(
            f"[local_idf_build] Watching {args.source_repo} (debounce={args.debounce_s}s, epd_window={args.epd_window})...",
            flush=True,
        )
        last_built = ""
        pending_digest = ""
        pending_since = 0.0
        try:
            while True:
                cur = firmware_source_digest(
                    args.source_repo, wake_word=args.wake_word, epd_window=args.epd_window
                )
                if cur != last_built:
                    if cur != pending_digest:
                        pending_digest = cur
                        pending_since = time.monotonic()
                    elif time.monotonic() - pending_since >= args.debounce_s:
                        print(f"[local_idf_build] Change detected ({cur[:10]}), rebuilding...", flush=True)
                        try:
                            rep = run_local_build(
                                source_repo=args.source_repo,
                                idf_path=args.idf_path,
                                tools_path=args.tools_path,
                                cache_root=args.cache_root,
                                out_dir=out_dir,
                                wake_word=args.wake_word,
                                epd_window=args.epd_window,
                                firmware_version=args.version,
                                force_reconfigure=False,
                            )
                            last_built = cur
                            print(
                                f"[local_idf_build] OK mode={rep['mode']} total={rep['total_s']}s "
                                f"size={rep['image_size']} sha={rep['image_sha256'][:12]}",
                                flush=True,
                            )
                        except Exception as exc:
                            last_built = cur
                            print(f"[local_idf_build] FAILED: {exc}", file=sys.stderr, flush=True)
                time.sleep(0.4)
        except KeyboardInterrupt:
            return 0

    report = run_local_build(
        source_repo=args.source_repo,
        idf_path=args.idf_path,
        tools_path=args.tools_path,
        cache_root=args.cache_root,
        out_dir=out_dir,
        wake_word=args.wake_word,
        epd_window=args.epd_window,
        firmware_version=args.version,
        force_reconfigure=args.reconfigure,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
