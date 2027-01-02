#!/usr/bin/env python3
"""One-command Wi-Fi OTA publisher for Waveshare ESP32-S3 ePaper 3.97 ("TuanTuan").

Validates an app-only ESP32-S3 firmware binary (magic byte, OTA slot size limit,
embedded esp_app_desc_t SemVer), uploads it atomically to CT 108 xiaozhi-server
data/bin/, prunes old builds (keeping latest 3), and verifies both POST
/xiaozhi/ota/ metadata and full GET /xiaozhi/ota/download/<file> SHA-256.

Usage:
  py -m tools.ota_publish                        # publish already-built release bin
  py -m tools.ota_publish --build                # build with --epd-window then publish
  py -m tools.ota_publish --build --version 2.6.1
  py -m tools.ota_publish --status               # list hosted OTA bins and test endpoint
  py -m tools.ota_publish --clear                # remove hosted OTA bins to pause upgrades
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BIN = Path.home() / "esp" / "xiaozhi-pet-build-cache" / "release" / "xiaozhi-pet-esp32s3-app.bin"
DEFAULT_BIN_AUDIO565 = (
    Path.home() / "esp" / "xiaozhi-pet-build-cache" / "xiaozhi-esp32" / "build_audio_ed057" / "xiaozhi.bin"
)
DEFAULT_BOARD_MODEL = "esp32-s3-epaper-3.97"
AUDIO565_BOARD_MODEL = "esp32-s3-audio-board"
DEFAULT_SSH_HOST = "pve"
DEFAULT_CTID = "108"
DEFAULT_CONTAINER = "pet-server-xiaozhi-server-1"
DEFAULT_OTA_ENDPOINT = "http://192.168.1.110:8780/xiaozhi/ota/"

APP_DESC_MAGIC = b"\x32\x54\xcd\xab"  # 0xABCD5432 little-endian
MAX_APP_BYTES = 0x3EF000  # 4,124,672 B (4 MiB OTA slot minus 4 KiB selftest tail)
MIN_APP_BYTES = 256 * 1024
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$")


def inspect_firmware_binary(bin_path: Path) -> dict:
    """Validate an ESP32-S3 app-only image and extract embedded esp_app_desc_t metadata."""
    data = bin_path.read_bytes()
    size = len(data)
    if size < MIN_APP_BYTES or size > MAX_APP_BYTES:
        raise ValueError(
            f"Firmware size {size} B outside safe app-only bounds [{MIN_APP_BYTES}, {MAX_APP_BYTES}]"
        )
    if data[0] != 0xE9:
        raise ValueError(f"Invalid ESP32 app magic 0x{data[0]:02x}; expected 0xE9 (app-only image)")
    idx = data.find(APP_DESC_MAGIC, 0, 512)
    if idx < 0:
        raise ValueError("Missing esp_app_desc_t magic (0xABCD5432) in firmware header")
    version = data[idx + 16 : idx + 48].split(b"\x00", 1)[0].decode("ascii", errors="strict")
    project = data[idx + 48 : idx + 80].split(b"\x00", 1)[0].decode("ascii", errors="replace")
    if not SEMVER_RE.fullmatch(version):
        raise ValueError(f"Embedded app version {version!r} is not strict MAJOR.MINOR.PATCH SemVer")
    return {
        "path": str(bin_path.resolve()),
        "size": size,
        "sha256": hashlib.sha256(data).hexdigest(),
        "version": version,
        "project": project,
    }


def _docker_python_cmd(ssh_host: str, ctid: str, container: str, python_code: str, *, interactive: bool = False) -> list[str]:
    b64 = base64.b64encode(python_code.encode("utf-8")).decode("ascii")
    flag = "-i " if interactive else ""
    remote = f"pct exec {ctid} -- docker exec {flag}{container} python3 -c \"import base64; exec(base64.b64decode('{b64}'))\""
    return ["ssh", "-o", "BatchMode=yes", ssh_host, remote]


def upload_to_ct(
    bin_path: Path,
    *,
    board_model: str,
    version: str,
    ssh_host: str,
    ctid: str,
    container: str,
    keep: int = 3,
) -> dict:
    """Atomically write {board_model}_{version}.bin into xiaozhi-server's data/bin/."""
    fname = f"{board_model}_{version}.bin"
    raw = bin_path.read_bytes()
    expected_sha = hashlib.sha256(raw).hexdigest()

    # Stream raw bytes into container via docker exec -i so binary transfers cleanly over SSH stdin.
    remote_inner = (
        "import hashlib, os, pathlib, re, sys\n"
        f"bin_dir = pathlib.Path('/opt/xiaozhi-esp32-server/data/bin')\n"
        "bin_dir.mkdir(parents=True, exist_ok=True)\n"
        "data = sys.stdin.buffer.read()\n"
        f"if hashlib.sha256(data).hexdigest() != {expected_sha!r}:\n"
        "    raise SystemExit('SHA256 mismatch on upload')\n"
        f"dst = bin_dir / {fname!r}\n"
        "tmp = dst.with_suffix('.bin.tmp')\n"
        "tmp.write_bytes(data)\n"
        "os.chmod(tmp, 0o644)\n"
        "os.replace(tmp, dst)\n"
        "os.utime(bin_dir, None)\n"
        f"prefix = {board_model + '_'!r}\n"
        "def ver_key(p):\n"
        "    return tuple(int(x) for x in re.findall(r'\\d+', p.name[len(prefix):]))\n"
        "hosted = sorted([p for p in bin_dir.glob(prefix + '*.bin') if not p.name.endswith('.tmp')], key=ver_key, reverse=True)\n"
        f"pruned = []\n"
        f"for old in hosted[{max(1, int(keep))}:]:\n"
        "    old.unlink(missing_ok=True)\n"
        "    pruned.append(old.name)\n"
        "kept = [p.name for p in hosted[:3]]\n"
        "import json\n"
        "print(json.dumps({'uploaded': dst.name, 'size': len(data), 'kept': kept, 'pruned': pruned}))\n"
    )
    cmd = _docker_python_cmd(ssh_host, ctid, container, remote_inner, interactive=True)
    res = subprocess.run(cmd, input=raw, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"Upload failed (rc={res.returncode}): {res.stderr.decode('utf-8', errors='replace').strip()}"
        )
    return json.loads(res.stdout.decode("utf-8", errors="replace").strip().splitlines()[-1])


def verify_ota_endpoint(
    *,
    ota_url: str,
    board_model: str,
    expected_version: str,
    expected_sha256: str,
    expected_size: int,
    probe_from_version: str = "2.5.2",
) -> dict:
    """Verify POST /xiaozhi/ota/ returns expected version+URL and download matches SHA-256."""
    payload = json.dumps(
        {
            "application": {"version": probe_from_version},
            "board": {"type": board_model, "name": board_model},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        ota_url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Device-Id": "00:00:00:00:00:01",
            "Client-Id": "ota-publish-probe",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        if resp.status != 200:
            raise RuntimeError(f"POST {ota_url} returned HTTP {resp.status}")
        body = json.loads(resp.read().decode("utf-8"))

    fw = body.get("firmware") or {}
    got_ver = fw.get("version", "")
    got_url = fw.get("url", "")
    if got_ver != expected_version:
        raise RuntimeError(f"OTA endpoint returned version={got_ver!r}, expected {expected_version!r}")
    if not got_url or "/xiaozhi/ota/download/" not in got_url:
        raise RuntimeError(f"OTA endpoint returned invalid firmware.url={got_url!r}")
    if "172.28." in got_url or "127.0.0.1" in got_url:
        raise RuntimeError(f"OTA download URL points to unreachable internal IP: {got_url!r}")

    with urllib.request.urlopen(got_url, timeout=60) as dl:
        if dl.status != 200:
            raise RuntimeError(f"GET {got_url} returned HTTP {dl.status}")
        downloaded = dl.read()
    dl_sha = hashlib.sha256(downloaded).hexdigest()
    if len(downloaded) != expected_size or dl_sha != expected_sha256:
        raise RuntimeError(
            f"Downloaded firmware mismatch: size={len(downloaded)}/{expected_size}, sha={dl_sha}/{expected_sha256}"
        )
    return {
        "ota_url": ota_url,
        "download_url": got_url,
        "version": got_ver,
        "verified_bytes": len(downloaded),
        "verified_sha256": dl_sha,
    }


def list_hosted(ssh_host: str, ctid: str, container: str) -> list[dict]:
    inner = (
        "import hashlib, json, pathlib\n"
        "d = pathlib.Path('/opt/xiaozhi-esp32-server/data/bin')\n"
        "out = []\n"
        "if d.is_dir():\n"
        "    for p in sorted(d.glob('*.bin')):\n"
        "        b = p.read_bytes()\n"
        "        out.append({'name': p.name, 'size': len(b), 'sha256': hashlib.sha256(b).hexdigest()[:16]})\n"
        "print(json.dumps(out))\n"
    )
    cmd = _docker_python_cmd(ssh_host, ctid, container, inner)
    res = subprocess.run(cmd, capture_output=True, check=True)
    return json.loads(res.stdout.decode("utf-8", errors="replace").strip() or "[]")


def clear_hosted(ssh_host: str, ctid: str, container: str, board_model: str) -> list[str]:
    inner = (
        "import json, os, pathlib\n"
        "d = pathlib.Path('/opt/xiaozhi-esp32-server/data/bin')\n"
        "removed = []\n"
        f"if d.is_dir():\n"
        f"    for p in sorted(d.glob({board_model + '_*.bin'!r})):\n"
        "        p.unlink(missing_ok=True)\n"
        "        removed.append(p.name)\n"
        "    os.utime(d, None)\n"
        "print(json.dumps(removed))\n"
    )
    cmd = _docker_python_cmd(ssh_host, ctid, container, inner)
    res = subprocess.run(cmd, capture_output=True, check=True)
    return json.loads(res.stdout.decode("utf-8", errors="replace").strip() or "[]")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=None, help="App-only .bin path")
    parser.add_argument("--board-model", default=DEFAULT_BOARD_MODEL)
    parser.add_argument("--audio565", action="store_true", help="Shortcut for 5.65-inch esp32-s3-audio-board OTA")
    parser.add_argument("--build", action="store_true", help="Build firmware before publishing")
    parser.add_argument("--version", default=None, help="Version override when used with --build")
    parser.add_argument("--ssh-host", default=DEFAULT_SSH_HOST)
    parser.add_argument("--ctid", default=DEFAULT_CTID)
    parser.add_argument("--container", default=DEFAULT_CONTAINER)
    parser.add_argument("--ota-url", default=DEFAULT_OTA_ENDPOINT)
    parser.add_argument("--keep", type=int, default=3, help="Keep latest N firmware files on server")
    parser.add_argument("--status", action="store_true", help="List hosted OTA firmware files")
    parser.add_argument("--clear", action="store_true", help="Remove hosted OTA files for this board")
    parser.add_argument("--no-verify", action="store_true", help="Skip live HTTP download verification")
    args = parser.parse_args(argv)

    if args.audio565:
        args.board_model = AUDIO565_BOARD_MODEL

    if args.status:
        print(json.dumps({"hosted": list_hosted(args.ssh_host, args.ctid, args.container)}, indent=2))
        return 0

    if args.clear:
        removed = clear_hosted(args.ssh_host, args.ctid, args.container, args.board_model)
        print(json.dumps({"cleared": removed}, indent=2))
        return 0

    bin_path = args.bin or (
        DEFAULT_BIN_AUDIO565 if args.board_model == AUDIO565_BOARD_MODEL else DEFAULT_BIN
    )
    if args.build:
        if args.board_model == AUDIO565_BOARD_MODEL:
            ninja_dir = DEFAULT_BIN_AUDIO565.parent
            subprocess.run(["ninja", "-C", str(ninja_dir), "app"], check=True)
        else:
            build_cmd = [sys.executable, "-m", "tools.local_idf_build", "--epd-window"]
            if args.version:
                build_cmd += ["--version", args.version]
            subprocess.run(build_cmd, cwd=REPO_ROOT, check=True)

    meta = inspect_firmware_binary(bin_path)
    upload_res = upload_to_ct(
        bin_path,
        board_model=args.board_model,
        version=meta["version"],
        ssh_host=args.ssh_host,
        ctid=args.ctid,
        container=args.container,
        keep=args.keep,
    )
    report = {"firmware": meta, "upload": upload_res}
    if not args.no_verify:
        report["verify"] = verify_ota_endpoint(
            ota_url=args.ota_url,
            board_model=args.board_model,
            expected_version=meta["version"],
            expected_sha256=meta["sha256"],
            expected_size=meta["size"],
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
