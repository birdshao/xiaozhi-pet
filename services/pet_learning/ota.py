"""V17 Phase C Track C1: Safe Wi-Fi OTA release channel metadata and API.

Hardware Flash Redline:
- ONLY target application slot ``ota_1`` at offset ``0x410000`` (max ``0x3F0000`` =
  4,128,768 bytes) may ever be targeted.
- Bootloader (0x0), partition table (0x8000), NVS (0x9000), otadata (0xd000),
  and ota_0 (0x20000) are strictly protected and never writable via this channel.
"""
from __future__ import annotations

import re
import sqlite3
import time
from typing import Any, Callable
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import Field, StrictInt

from . import commands
from .auth import AuthError, CSRF_COOKIE, SESSION_COOKIE
from .db import connect, migrate
from .models import StrictModel
from .pairing import device_auth
from .profile import Reauth
from .routers.parent import check_origin, client_ip

OTA_SLOT = "ota_1"
OTA_OFFSET = 0x410000
OTA_MAX_BYTES = 0x3F0000  # 4,128,768 bytes
OTA_MIN_BATTERY_PCT = 40
OTA_NOTES_MAX_LEN = 200
OTA_URL_MAX_LEN = 512

NO_STORE = {"Cache-Control": "no-store"}

SEMVER_RE = re.compile(r"^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$", re.ASCII)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$", re.ASCII)
CHANNEL_RE = re.compile(r"^[a-z0-9_-]{1,32}$", re.ASCII)
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$", re.ASCII)


class OtaError(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code
        super().__init__(code)


def parse_semver(version: str) -> tuple[int, int, int]:
    """Strictly parse MAJOR.MINOR.PATCH with no leading zeros, prefixes, or suffixes."""
    if not isinstance(version, str):
        raise ValueError("INVALID_SEMVER")
    match = SEMVER_RE.fullmatch(version)
    if match is None:
        raise ValueError("INVALID_SEMVER")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def _validate_https_url(url: str) -> str:
    if not isinstance(url, str) or not url.startswith("https://") or len(url) > OTA_URL_MAX_LEN:
        raise OtaError(422, "OTA_URL_INVALID")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch.isspace() for ch in url):
        raise OtaError(422, "OTA_URL_INVALID")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise OtaError(422, "OTA_URL_INVALID") from None
    if parsed.scheme != "https" or not parsed.netloc:
        raise OtaError(422, "OTA_URL_INVALID")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise OtaError(422, "OTA_URL_INVALID")
    host = parsed.hostname or ""
    if not host or not HOST_RE.fullmatch(host) or ".." in host:
        raise OtaError(422, "OTA_URL_INVALID")
    if port is not None and not (1 <= port <= 65535):
        raise OtaError(422, "OTA_URL_INVALID")
    return url


def _validate_notes(notes: str) -> str:
    if not isinstance(notes, str) or len(notes) > OTA_NOTES_MAX_LEN:
        raise OtaError(422, "OTA_NOTES_INVALID")
    if any((ord(ch) < 0x20 and ch != "\n") or ord(ch) == 0x7F for ch in notes):
        raise OtaError(422, "OTA_NOTES_INVALID")
    return notes


def _validate_channel(channel: str) -> str:
    if not isinstance(channel, str) or not CHANNEL_RE.fullmatch(channel):
        raise OtaError(422, "OTA_CHANNEL_INVALID")
    return channel


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "channel": row["channel"],
        "version": row["version"],
        "sha256": row["sha256"],
        "size_bytes": row["size_bytes"],
        "target_slot": row["target_slot"],
        "target_offset": OTA_OFFSET,
        "max_bytes": OTA_MAX_BYTES,
        "min_battery_pct": row["min_battery_pct"],
        "download_url": row["download_url"],
        "notes": row["notes"],
        "active": bool(row["active"]),
        "created_at": row["created_at"],
        "created_by": row["created_by"],
    }


class OtaPublishBody(StrictModel):
    version: str = Field(min_length=5, max_length=32)
    sha256: str = Field(min_length=1, max_length=128)
    size_bytes: StrictInt
    download_url: str = Field(min_length=1, max_length=OTA_URL_MAX_LEN)
    notes: str = Field(default="", max_length=OTA_NOTES_MAX_LEN)
    min_battery_pct: StrictInt = Field(default=OTA_MIN_BATTERY_PCT)
    target_slot: str = Field(default=OTA_SLOT, max_length=32)
    channel: str = Field(default="stable", max_length=32)
    reauth: Reauth | None = None


class OtaStore:
    def __init__(self, filename, *, clock: Callable[[], float] = time.time) -> None:
        self.filename = filename
        self.clock = clock
        migrate(filename)

    @staticmethod
    def validate_release(
        *,
        version: str,
        sha256: str,
        size_bytes: int,
        download_url: str,
        notes: str = "",
        min_battery_pct: int = OTA_MIN_BATTERY_PCT,
        target_slot: str = OTA_SLOT,
        channel: str = "stable",
    ) -> None:
        _validate_channel(channel)
        try:
            parse_semver(version)
        except ValueError:
            raise OtaError(422, "OTA_VERSION_INVALID") from None
        if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
            raise OtaError(422, "OTA_SHA256_INVALID")
        if (
            isinstance(size_bytes, bool)
            or not isinstance(size_bytes, int)
            or size_bytes <= 0
            or size_bytes > OTA_MAX_BYTES
        ):
            raise OtaError(422, "OTA_SIZE_INVALID")
        if target_slot != OTA_SLOT:
            raise OtaError(422, "OTA_SLOT_FORBIDDEN")
        if (
            isinstance(min_battery_pct, bool)
            or not isinstance(min_battery_pct, int)
            or min_battery_pct < OTA_MIN_BATTERY_PCT
            or min_battery_pct > 100
        ):
            raise OtaError(422, "OTA_BATTERY_THRESHOLD_INVALID")
        _validate_https_url(download_url)
        _validate_notes(notes)

    def publish_release(
        self,
        *,
        version: str,
        sha256: str,
        size_bytes: int,
        download_url: str,
        notes: str = "",
        min_battery_pct: int = OTA_MIN_BATTERY_PCT,
        target_slot: str = OTA_SLOT,
        channel: str = "stable",
        actor: str | None = None,
        ip: str | None = None,
    ) -> dict[str, Any]:
        self.validate_release(
            version=version,
            sha256=sha256,
            size_bytes=size_bytes,
            download_url=download_url,
            notes=notes,
            min_battery_pct=min_battery_pct,
            target_slot=target_slot,
            channel=channel,
        )
        now = int(self.clock())
        with connect(self.filename) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE ota_releases SET active=0 WHERE channel=? AND active=1",
                (channel,),
            )
            cursor = db.execute(
                "INSERT INTO ota_releases("
                "channel,version,sha256,size_bytes,target_slot,min_battery_pct,"
                "download_url,notes,active,created_at,created_by"
                ") VALUES(?,?,?,?,?,?,?,?,1,?,?)",
                (
                    channel,
                    version,
                    sha256,
                    size_bytes,
                    target_slot,
                    min_battery_pct,
                    download_url,
                    notes,
                    now,
                    actor,
                ),
            )
            row = db.execute(
                "SELECT * FROM ota_releases WHERE id=?",
                (cursor.lastrowid,),
            ).fetchone()
            commands.audit(
                db,
                now,
                actor or "parent",
                "ota.publish",
                f"{channel}:{version}",
                "success",
                ip,
            )
            db.commit()
        return _row_to_dict(row)

    def latest_release(self, channel: str = "stable") -> dict[str, Any] | None:
        _validate_channel(channel)
        with connect(self.filename) as db:
            row = db.execute(
                "SELECT * FROM ota_releases WHERE channel=? AND active=1 ORDER BY id DESC LIMIT 1",
                (channel,),
            ).fetchone()
        return _row_to_dict(row) if row is not None else None

    def list_releases(self, limit: int = 20, channel: str | None = None) -> list[dict[str, Any]]:
        clamped = max(1, min(100, int(limit)))
        with connect(self.filename) as db:
            if channel is not None:
                _validate_channel(channel)
                rows = db.execute(
                    "SELECT * FROM ota_releases WHERE channel=? ORDER BY id DESC LIMIT ?",
                    (channel, clamped),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM ota_releases ORDER BY id DESC LIMIT ?",
                    (clamped,),
                ).fetchall()
        return [_row_to_dict(r) for r in rows]

    def _device_fw_version(self, device_id: str) -> str:
        with connect(self.filename) as db:
            state = db.execute(
                "SELECT fw_version FROM device_state WHERE device_id=?",
                (device_id,),
            ).fetchone()
            if state is not None and state["fw_version"]:
                return str(state["fw_version"])
            dev = db.execute(
                "SELECT fw_version FROM devices WHERE device_id=?",
                (device_id,),
            ).fetchone()
            if dev is not None and dev["fw_version"]:
                return str(dev["fw_version"])
        return ""

    def check_for_device(
        self,
        device_id: str,
        current_version: str | None = None,
        battery_pct: int | None = None,
        channel: str = "stable",
    ) -> dict[str, Any]:
        _validate_channel(channel)
        resolved_version = (
            current_version if current_version is not None and current_version != ""
            else self._device_fw_version(device_id)
        )
        latest = self.latest_release(channel=channel)
        if latest is None:
            return {
                "update_available": False,
                "blocked_reason": None,
                "current_version": resolved_version,
                "latest": None,
            }

        latest_sv = parse_semver(latest["version"])
        is_newer = True
        if resolved_version == latest["version"]:
            is_newer = False
        elif resolved_version:
            try:
                cur_sv = parse_semver(resolved_version)
                is_newer = latest_sv > cur_sv
            except ValueError:
                # Non-semver legacy firmware tag (e.g. "pet-2026.11.04"): eligible for semver upgrade.
                is_newer = True

        if not is_newer:
            return {
                "update_available": False,
                "blocked_reason": None,
                "current_version": resolved_version,
                "latest": latest,
            }

        min_battery = max(OTA_MIN_BATTERY_PCT, int(latest["min_battery_pct"]))
        if battery_pct is not None and battery_pct < min_battery:
            return {
                "update_available": False,
                "blocked_reason": "LOW_BATTERY",
                "current_version": resolved_version,
                "latest": latest,
            }

        return {
            "update_available": True,
            "blocked_reason": None,
            "current_version": resolved_version,
            "latest": latest,
        }


def create_router(app, database) -> APIRouter:
    store = OtaStore(database)
    app.state.ota_store = store
    router = APIRouter(tags=["ota"])

    def parent_session(request: Request, *, write: bool) -> int:
        check_origin(request)
        try:
            return request.app.state.parent_auth.session(
                request.cookies.get(SESSION_COOKIE),
                csrf=(request.headers.get("x-csrf-token") or "") if write else None,
                csrf_cookie=request.cookies.get(CSRF_COOKIE),
                ip=client_ip(request),
            )
        except AuthError as error:
            raise HTTPException(error.status, error.code, headers=NO_STORE) from None

    def parent_read(request: Request) -> int:
        return parent_session(request, write=False)

    def parent_write(request: Request) -> int:
        return parent_session(request, write=True)

    def step_up(request: Request, account_id: int, proof: Reauth) -> None:
        try:
            request.app.state.parent_auth.reauth(
                account_id, proof.password, proof.otp, client_ip(request)
            )
        except AuthError as error:
            raise HTTPException(error.status, error.code, headers=NO_STORE) from None

    @router.get("/v1/devices/{device_id}/ota/latest")
    def device_ota_latest(
        device_id: str = Depends(device_auth),
        current_version: str | None = Query(default=None, max_length=64),
        battery_pct: int | None = Query(default=None, ge=0, le=100),
        channel: str = Query(default="stable", max_length=32),
    ):
        try:
            payload = store.check_for_device(
                device_id,
                current_version=current_version,
                battery_pct=battery_pct,
                channel=channel,
            )
        except OtaError as error:
            raise HTTPException(error.status, error.code, headers=NO_STORE) from None
        return JSONResponse(payload, headers=NO_STORE)

    @router.get("/v1/parent/ota/releases")
    def list_ota_releases(
        request: Request,
        limit: int = Query(default=20, ge=1, le=100),
        channel: str | None = Query(default=None, max_length=32),
        _: int = Depends(parent_read),
    ):
        try:
            releases = store.list_releases(limit=limit, channel=channel)
        except OtaError as error:
            raise HTTPException(error.status, error.code, headers=NO_STORE) from None
        return JSONResponse({"releases": releases}, headers=NO_STORE)

    @router.post("/v1/parent/ota/releases")
    def publish_ota_release(
        body: OtaPublishBody,
        request: Request,
        account: int = Depends(parent_write),
    ):
        if body.reauth is None:
            raise HTTPException(403, "PARENT_REAUTH_REQUIRED", headers=NO_STORE)
        # Validate release metadata first so malformed input never spends a TOTP step.
        try:
            store.validate_release(
                version=body.version,
                sha256=body.sha256,
                size_bytes=body.size_bytes,
                download_url=body.download_url,
                notes=body.notes,
                min_battery_pct=body.min_battery_pct,
                target_slot=body.target_slot,
                channel=body.channel,
            )
        except OtaError as error:
            raise HTTPException(error.status, error.code, headers=NO_STORE) from None
        step_up(request, account, body.reauth)
        try:
            release = store.publish_release(
                version=body.version,
                sha256=body.sha256,
                size_bytes=body.size_bytes,
                download_url=body.download_url,
                notes=body.notes,
                min_battery_pct=body.min_battery_pct,
                target_slot=body.target_slot,
                channel=body.channel,
                actor=f"parent:{account}",
                ip=client_ip(request),
            )
        except OtaError as error:
            raise HTTPException(error.status, error.code, headers=NO_STORE) from None
        return JSONResponse({"release": release}, status_code=201, headers=NO_STORE)

    return router
