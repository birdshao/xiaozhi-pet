#!/usr/bin/env python3
"""One-click zero-secret TV deploy & CT 108 token injection script (V30.2).

1. Connects ADB to the TV (default 192.168.1.152:5555)
2. Installs the latest debug APK with `-r`
3. Launches TreehouseActivity
4. Waits for `http://<tv-ip>:8080/api/status` and confirms secrets are masked (`***`)
5. Reads `TV_ARIS780D_TOKEN` from CT 108 `/root/pet-upgrade-20261223/device_tokens.env`
   via SSH strictly in memory (NEVER prints the token!)
6. POSTs Hub config to `http://<tv-ip>:8080/api/config`
7. Confirms CT 108 `/v1/pet/state` shows `tv-aris780d` online (`wake_owner=tv`)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

DEFAULT_APK = (
    Path(__file__).resolve().parents[1]
    / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
)
DEFAULT_HUB = "http://192.168.1.110:8780"


def _read_tv_token_from_ct108() -> str:
    cmd = (
        "pct exec 108 -- sh -c "
        "\"grep '^TV_ARIS780D_TOKEN=' /root/pet-upgrade-20261223/device_tokens.env | cut -d= -f2-\""
    )
    proc = subprocess.run(
        ["ssh.exe", "-o", "BatchMode=yes", "pve", cmd],
        capture_output=True,
        timeout=20,
    )
    if proc.returncode != 0:
        raise RuntimeError("Failed to read TV_ARIS780D_TOKEN from CT 108 via SSH")
    tok = proc.stdout.decode("utf-8", errors="replace").strip()
    if len(tok) < 32:
        raise RuntimeError("TV_ARIS780D_TOKEN missing or too short")
    return tok


def _read_voice_token_from_ct108() -> str:
    cmd = (
        "pct exec 108 -- sh -c "
        "\"grep '^KID_PET_VOICE_TOKEN=' /opt/pet/app/deploy/.env | cut -d= -f2-\""
    )
    proc = subprocess.run(
        ["ssh.exe", "-o", "BatchMode=yes", "pve", cmd],
        capture_output=True,
        timeout=20,
    )
    if proc.returncode != 0:
        raise RuntimeError("Failed to read KID_PET_VOICE_TOKEN from CT 108 via SSH")
    return proc.stdout.decode("utf-8", errors="replace").strip()


def _http_json(url: str, *, data: dict | None = None, headers: dict | None = None, timeout: int = 8) -> tuple[int, dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    hdr = dict(headers or {})
    raw = None
    method = "GET"
    if data is not None:
        raw = json.dumps(data).encode("utf-8")
        hdr["Content-Type"] = "application/json"
        method = "POST"
    req = urllib.request.Request(url, data=raw, headers=hdr, method=method)
    with opener.open(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description="One-click TV APK install and zero-secret Hub provisioning")
    ap.add_argument("--tv-ip", default="192.168.1.152", help="TV IP address")
    ap.add_argument("--hub-url", default=DEFAULT_HUB, help="CT 108 LAN Hub URL")
    ap.add_argument("--apk", default=str(DEFAULT_APK), help="Path to app-debug.apk")
    ap.add_argument("--skip-install", action="store_true", help="Skip adb install and only inject Hub config")
    ap.add_argument("--dry-run", action="store_true", help="Print plan without touching TV or reading tokens")
    args = ap.parse_args()

    apk_path = Path(args.apk)
    if not apk_path.is_file() and not args.skip_install:
        print(f"ERROR: APK not found: {apk_path}", file=sys.stderr)
        return 2

    target = f"{args.tv_ip}:5555"
    print(f"[PLAN] target={target} hub={args.hub_url} apk={apk_path.name} skip_install={args.skip_install}")
    if args.dry_run:
        print("[DRY_RUN] OK: ready to connect ADB, install APK, launch TreehouseActivity, inject masked config, and verify presence.")
        return 0

    if not args.skip_install:
        subprocess.run(["adb", "connect", target], check=True)
        subprocess.run(["adb", "-s", target, "install", "-r", str(apk_path)], check=True)
        subprocess.run(
            ["adb", "-s", target, "shell", "am", "start", "-n", "com.family.tuantuantv/.ui.TreehouseActivity"],
            check=True,
        )

    status_url = f"http://{args.tv_ip}:8080/api/status"
    status_data = None
    for attempt in range(15):
        try:
            code, body = _http_json(status_url, timeout=5)
            if code == 200:
                status_data = body
                break
        except Exception:
            time.sleep(2.0)
    if status_data is None:
        print(f"ERROR: TV admin server unreachable at {status_url}", file=sys.stderr)
        return 1

    cfg_snap = status_data.get("config") or {}
    for secret_key in ("petDeviceToken", "geminiApiKey", "smbPassword", "aiLlmApiKey"):
        val = str(cfg_snap.get(secret_key) or "")
        if val and val != "***":
            print(f"WARNING: secret field {secret_key} is not masked in /api/status!")

    tv_tok = _read_tv_token_from_ct108()
    patch = {
        "petServerUrl": args.hub_url,
        "petDeviceId": "tv-aris780d",
        "petDeviceToken": tv_tok,
        "petServerSyncEnabled": True,
    }
    code, resp = _http_json(f"http://{args.tv_ip}:8080/api/config", data=patch, timeout=8)
    print(f"[CONFIG_INJECT] status={code} ok={resp.get('ok', True)} (token kept strictly in RAM)")

    time.sleep(4.0)
    vtok = _read_voice_token_from_ct108()
    _, state = _http_json(
        f"{args.hub_url.rstrip('/')}/v1/pet/state",
        headers={"Authorization": f"Bearer {vtok}", "X-Pet-Device-Id": "deploy-check"},
        timeout=8,
    )
    pres = state.get("presence") or {}
    terms = list((pres.get("terminals") or {}).keys())
    has_tv = any(t.startswith("tv") for t in terms)
    has_board = any("84c7bb763880" in t or t == "board_565" for t in terms)
    print(
        f"[VERIFY_PRESENCE] rev={state.get('revision')} tv_foreground={pres.get('tv_foreground')} "
        f"wake_owner={pres.get('wake_owner')} has_tv={has_tv} has_board={has_board} terminals={terms}"
    )

    _, brain = _http_json(
        f"{args.hub_url.rstrip('/')}/v1/brain/task",
        data={"task_kind": "bedtime_diary", "context": {"child_name": state.get("child_name") or "圆圆"}},
        headers={"Authorization": f"Bearer {vtok}", "X-Pet-Device-Id": "deploy-check"},
        timeout=20,
    )
    print(f"[VERIFY_BRAIN] ok={brain.get('ok')} source={brain.get('source')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
