"""V31 Phase 1: Unified Gemini Multi-Model Router & Daily Quota Guard.

Routes specialized capabilities directly to verified Gemini REST endpoints on
the configured base URL (or Google's official API), strictly enforcing per-day
SQLite quotas and degrading cleanly to ``None`` / ``{"ok": False}`` on quota
exhaustion, missing key, HTTP errors, or timeouts.

API keys are passed exclusively in the ``x-goog-api-key`` header and never
logged or included in returned dicts or exception messages.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone as dt_timezone
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable

import httpx

from .db import connect, migrate

log = logging.getLogger("pet_learning.gemini_router")

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com"
DEFAULT_FAST_MODEL = "gemini-4-hydrogen"
DEFAULT_PLANNER_MODEL = "gemini-4-neon"
DEFAULT_IMAGE_MODEL = "gemini-3.1-flash-image"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_EMBED_MODEL = "gemini-embedding-2"

DEFAULT_DAILY_LIMITS: dict[str, int] = {
    "agent": 300,
    "neon": 80,
    "embed": 500,
    "image": 24,
    "tts": 120,
    "audio": 200,
}

BUCKET_LABELS: dict[str, str] = {
    "agent": "原生对话与工具",
    "neon": "深度规划与记忆提炼",
    "embed": "语义记忆向量",
    "image": "绘本彩色插画",
    "tts": "情感语音合成",
    "audio": "原生听音理解",
}

MAX_JSON_RESPONSE_BYTES = 8 * 1024 * 1024
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def _local_day_ymd(epoch_s: float, tz_name: str) -> str:
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(tz_name)
    except Exception:
        tz = dt_timezone(timedelta(hours=8))
    return datetime.fromtimestamp(epoch_s, tz).strftime("%Y-%m-%d")


def _strip_models_base(base_url: str | None) -> str:
    raw = (base_url or "").strip().rstrip("/")
    if not raw:
        return DEFAULT_GEMINI_BASE_URL
    for suffix in ("/v1beta/interactions", "/interactions", "/v1beta"):
        if raw.endswith(suffix):
            raw = raw[: -len(suffix)].rstrip("/")
    return raw or DEFAULT_GEMINI_BASE_URL


def _extract_candidate_parts(data: dict[str, Any]) -> list[dict[str, Any]]:
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return []
    first = candidates[0]
    if not isinstance(first, dict):
        return []
    content = first.get("content")
    if not isinstance(content, dict):
        return []
    parts = content.get("parts")
    if not isinstance(parts, list):
        return []
    return [p for p in parts if isinstance(p, dict)]


class GeminiModelRouter:
    """Multi-model Gemini REST router backed by atomic daily SQLite quotas."""

    def __init__(
        self,
        db_path: str | Path,
        settings: Any,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        daily_limits: dict[str, int] | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self._key = str(getattr(settings, "gemini_api_key", "") or "").strip()
        self.base_url = _strip_models_base(getattr(settings, "gemini_base_url", ""))
        self.fast_model = str(getattr(settings, "gemini_model", "") or DEFAULT_FAST_MODEL).strip()
        self.planner_model = str(getattr(settings, "gemini_planner_model", "") or DEFAULT_PLANNER_MODEL).strip()
        self.image_model = str(getattr(settings, "gemini_image_model", "") or DEFAULT_IMAGE_MODEL).strip()
        self.tts_model = str(getattr(settings, "gemini_tts_model", "") or DEFAULT_TTS_MODEL).strip()
        self.embed_model = str(getattr(settings, "gemini_embed_model", "") or DEFAULT_EMBED_MODEL).strip()
        self.timezone = str(getattr(settings, "timezone", "Asia/Shanghai") or "Asia/Shanghai")
        self._transport = transport
        self._clock = clock
        self.daily_limits = dict(DEFAULT_DAILY_LIMITS)
        if daily_limits:
            for k, v in daily_limits.items():
                if k in self.daily_limits:
                    self.daily_limits[k] = max(0, int(v))
        self._client_lock = threading.Lock()
        self._client: httpx.Client | None = None
        migrate(self.db_path)

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def __repr__(self) -> str:
        return (
            f"GeminiModelRouter(configured={self.configured}, "
            f"fast={self.fast_model!r}, planner={self.planner_model!r})"
        )

    def _http_client(self) -> httpx.Client:
        with self._client_lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    follow_redirects=False,
                    trust_env=False,
                    transport=self._transport,
                    limits=httpx.Limits(max_connections=12, max_keepalive_connections=6, keepalive_expiry=60.0),
                )
            return self._client

    def close(self) -> None:
        with self._client_lock:
            if self._client is not None and not self._client.is_closed:
                self._client.close()
                self._client = None

    # -- daily quota guard ---------------------------------------------------

    def _today(self) -> str:
        return _local_day_ymd(float(self._clock()), self.timezone)

    def try_consume(self, bucket: str) -> bool:
        if bucket not in self.daily_limits:
            return False
        limit_val = self.daily_limits[bucket]
        if limit_val <= 0:
            return False
        day = self._today()
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT OR IGNORE INTO gemini_daily_quota(day_ymd, bucket, used, limit_val) VALUES(?, ?, 0, ?)",
                (day, bucket, limit_val),
            )
            db.execute(
                "UPDATE gemini_daily_quota SET limit_val=? WHERE day_ymd=? AND bucket=?",
                (limit_val, day, bucket),
            )
            cur = db.execute(
                "UPDATE gemini_daily_quota SET used = used + 1 WHERE day_ymd=? AND bucket=? AND used < limit_val",
                (day, bucket),
            )
            changed = cur.rowcount == 1
            db.execute("COMMIT")
        return changed

    def quota_snapshot(self) -> list[dict[str, Any]]:
        day = self._today()
        rows_map: dict[str, int] = {}
        with connect(self.db_path) as db:
            for row in db.execute(
                "SELECT bucket, used FROM gemini_daily_quota WHERE day_ymd=?",
                (day,),
            ).fetchall():
                rows_map[str(row["bucket"])] = int(row["used"] or 0)
        out: list[dict[str, Any]] = []
        for bucket, limit_val in self.daily_limits.items():
            used = rows_map.get(bucket, 0)
            out.append({
                "bucket": bucket,
                "label": BUCKET_LABELS.get(bucket, bucket),
                "used": used,
                "limit": limit_val,
                "remaining": max(0, limit_val - used),
                "day_ymd": day,
            })
        return out

    # -- HTTP helper ---------------------------------------------------------

    def _post_model(self, model: str, action: str, payload: dict[str, Any], timeout_s: float) -> dict[str, Any] | None:
        if not self._key:
            return None
        url = f"{self.base_url}/v1beta/models/{model}:{action}"
        timeout = httpx.Timeout(timeout_s, connect=min(4.0, timeout_s), read=timeout_s)
        try:
            resp = self._http_client().post(
                url,
                headers={"x-goog-api-key": self._key, "Content-Type": "application/json"},
                json=payload,
                timeout=timeout,
            )
        except httpx.HTTPError as err:
            log.warning("gemini_router model=%s action=%s http_err=%s", model, action, type(err).__name__)
            return None
        if resp.status_code != 200:
            log.warning("gemini_router model=%s action=%s status=%d", model, action, resp.status_code)
            return None
        if len(resp.content) > MAX_JSON_RESPONSE_BYTES:
            log.warning("gemini_router model=%s action=%s response_too_large", model, action)
            return None
        try:
            data = resp.json()
        except ValueError:
            log.warning("gemini_router model=%s action=%s invalid_json", model, action)
            return None
        return data if isinstance(data, dict) else None

    # -- verified primitives -------------------------------------------------

    def generate_with_tools(
        self,
        system: str,
        user: str,
        declarations: list[dict[str, Any]],
        *,
        model: str | None = None,
        timeout: float = 10.0,
        bucket: str = "agent",
    ) -> dict[str, Any]:
        if not self.configured:
            return {"ok": False, "reason": "unconfigured", "text": "", "function_calls": [], "model": ""}
        if not self.try_consume(bucket):
            return {"ok": False, "reason": "quota_exhausted", "text": "", "function_calls": [], "model": ""}
        use_model = model or self.fast_model
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.4},
        }
        if system.strip():
            payload["systemInstruction"] = {"parts": [{"text": system.strip()}]}
        if declarations:
            payload["tools"] = [{"functionDeclarations": declarations}]
        data = self._post_model(use_model, "generateContent", payload, timeout)
        if data is None:
            return {"ok": False, "reason": "upstream_error", "text": "", "function_calls": [], "model": use_model}
        parts = _extract_candidate_parts(data)
        texts: list[str] = []
        calls: list[dict[str, Any]] = []
        for pt in parts:
            if isinstance(pt.get("text"), str) and pt["text"].strip():
                texts.append(pt["text"].strip())
            fc = pt.get("functionCall")
            if isinstance(fc, dict) and fc.get("name"):
                args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                calls.append({"name": str(fc["name"]).strip(), "args": args})
        return {
            "ok": True,
            "text": "\n".join(texts).strip(),
            "function_calls": calls,
            "model": use_model,
        }

    def generate_json(
        self,
        system: str,
        user: str,
        *,
        model: str | None = None,
        timeout: float = 18.0,
        bucket: str = "neon",
    ) -> dict[str, Any] | None:
        if not self.configured or not self.try_consume(bucket):
            return None
        use_model = model or self.planner_model
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
        }
        if system.strip():
            payload["systemInstruction"] = {"parts": [{"text": system.strip()}]}
        data = self._post_model(use_model, "generateContent", payload, timeout)
        if data is None:
            return None
        raw = "".join(
            str(pt["text"])
            for pt in _extract_candidate_parts(data)
            if isinstance(pt.get("text"), str)
        ).strip()
        if not raw:
            return None
        match = _CODE_FENCE_RE.fullmatch(raw)
        if match:
            raw = match.group(1).strip()
        try:
            parsed = json.loads(raw)
        except ValueError:
            log.warning("gemini_router model=%s json_parse_failed", use_model)
            return None
        return parsed if isinstance(parsed, dict) else None

    def embed_text(self, text: str, *, dims: int = 256, timeout: float = 8.0) -> list[float] | None:
        clean = (text or "").strip()[:600]
        if not clean or not self.configured or not self.try_consume("embed"):
            return None
        payload = {
            "content": {"parts": [{"text": clean}]},
            "outputDimensionality": int(dims),
        }
        data = self._post_model(self.embed_model, "embedContent", payload, timeout)
        if data is None:
            return None
        emb = data.get("embedding")
        if not isinstance(emb, dict):
            return None
        vals = emb.get("values")
        if not isinstance(vals, list) or not vals:
            return None
        try:
            return [float(x) for x in vals]
        except (TypeError, ValueError):
            return None

    def generate_image(
        self,
        prompt: str,
        *,
        ref_image_b64: str | None = None,
        ref_mime: str = "image/jpeg",
        timeout: float = 35.0,
    ) -> tuple[bytes, str] | None:
        if not (prompt or "").strip() or not self.configured or not self.try_consume("image"):
            return None
        parts: list[dict[str, Any]] = []
        if ref_image_b64:
            parts.append({"inlineData": {"mimeType": ref_mime, "data": ref_image_b64}})
        parts.append({"text": prompt.strip()})
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
        }
        data = self._post_model(self.image_model, "generateContent", payload, timeout)
        if data is None:
            return None
        for pt in _extract_candidate_parts(data):
            inl = pt.get("inlineData") or pt.get("inline_data")
            if isinstance(inl, dict) and inl.get("data"):
                try:
                    raw = base64.b64decode(str(inl["data"]))
                    mime = str(inl.get("mimeType") or inl.get("mime_type") or "image/jpeg")
                    if raw:
                        return raw, mime
                except ValueError:
                    return None
        return None

    def synthesize_tts(
        self,
        text: str,
        *,
        voice_name: str = "Aoede",
        timeout: float = 20.0,
    ) -> tuple[bytes, str] | None:
        if not (text or "").strip() or not self.configured or not self.try_consume("tts"):
            return None
        payload = {
            "contents": [{"parts": [{"text": text.strip()}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
            },
        }
        data = self._post_model(self.tts_model, "generateContent", payload, timeout)
        if data is None:
            return None
        for pt in _extract_candidate_parts(data):
            inl = pt.get("inlineData") or pt.get("inline_data")
            if isinstance(inl, dict) and inl.get("data"):
                try:
                    raw = base64.b64decode(str(inl["data"]))
                    mime = str(inl.get("mimeType") or inl.get("mime_type") or "audio/wav")
                    if raw:
                        return raw, mime
                except ValueError:
                    return None
        return None

    def understand_audio(
        self,
        system: str,
        audio_b64: str,
        mime_type: str = "audio/wav",
        prompt: str = "",
        *,
        timeout: float = 18.0,
    ) -> str | None:
        if not audio_b64 or not self.configured or not self.try_consume("audio"):
            return None
        parts: list[dict[str, Any]] = [
            {"inlineData": {"mimeType": mime_type, "data": audio_b64}},
        ]
        if prompt.strip():
            parts.append({"text": prompt.strip()})
        payload: dict[str, Any] = {"contents": [{"parts": parts}]}
        if system.strip():
            payload["systemInstruction"] = {"parts": [{"text": system.strip()}]}
        data = self._post_model(self.fast_model, "generateContent", payload, timeout)
        if data is None:
            return None
        texts = [
            str(pt["text"]).strip()
            for pt in _extract_candidate_parts(data)
            if isinstance(pt.get("text"), str) and str(pt["text"]).strip()
        ]
        return "\n".join(texts).strip() or None
