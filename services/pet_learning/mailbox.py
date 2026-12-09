"""Parent-to-child voice mailbox and per-device weather/TTS preferences (V15 Phase 2)."""
from __future__ import annotations

import sqlite3
import time
import unicodedata
from typing import Any, Callable

from . import chat_rules
from .db import connect

CITIES: dict[str, tuple[float, float]] = {
    "上海": (31.23, 121.47),
    "北京": (39.90, 116.41),
    "深圳": (22.54, 114.06),
    "广州": (23.13, 113.26),
    "杭州": (30.27, 120.15),
    "南京": (32.06, 118.80),
    "苏州": (31.30, 120.58),
    "成都": (30.57, 104.07),
    "重庆": (29.56, 106.55),
    "武汉": (30.59, 114.31),
    "西安": (34.34, 108.94),
    "天津": (39.08, 117.20),
    "青岛": (36.07, 120.38),
    "厦门": (24.48, 118.09),
    "长沙": (28.23, 112.94),
    "郑州": (34.75, 113.62),
    "济南": (36.65, 117.12),
    "沈阳": (41.80, 123.43),
    "大连": (38.91, 121.61),
    "哈尔滨": (45.80, 126.53),
    "宁波": (29.87, 121.54),
    "无锡": (31.49, 120.31),
    "合肥": (31.82, 117.23),
    "福州": (26.07, 119.30),
    "昆明": (24.88, 102.83),
    "贵阳": (26.65, 106.63),
    "南宁": (22.82, 108.37),
    "海口": (20.04, 110.20),
    "三亚": (18.25, 109.51),
    "香港": (22.32, 114.17),
}

VOICES: tuple[tuple[str, str], ...] = (
    ("zh-CN-XiaoyiNeural", "小艺（温柔姐姐）"),
    ("zh-CN-YunxiaNeural", "云夏（可爱童声）"),
    ("zh-CN-XiaoxiaoNeural", "晓晓（清脆自然）"),
)

DEFAULT_TTS_VOICE = "zh-CN-XiaoyiNeural"
_VOICE_IDS = frozenset(voice_id for voice_id, _ in VOICES)

SENDER_LABELS = ("爸爸妈妈", "妈妈", "爸爸", "爷爷奶奶", "外公外婆")
MAX_MESSAGE_LEN = 140
_CONTROL_CATS = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})


class MailboxStore:
    """SQLite-backed parent mailbox and per-device weather/TTS preferences."""

    def __init__(self, filename: str, settings=None, *,
                 clock: Callable[[], float] = time.time) -> None:
        self.filename = str(filename)
        self.settings = settings
        self.clock = clock

    def send(self, device_id: str, sender: str, text: str,
             now: int | None = None) -> dict[str, Any]:
        if not isinstance(text, str):
            raise ValueError("MESSAGE_INVALID")
        cleaned = text.strip()
        if not 1 <= len(cleaned) <= MAX_MESSAGE_LEN:
            raise ValueError("MESSAGE_INVALID")
        if any(unicodedata.category(c) in _CONTROL_CATS for c in cleaned):
            raise ValueError("MESSAGE_INVALID")
        if chat_rules.check_input(cleaned) is not None:
            raise ValueError("MESSAGE_BLOCKED")
        sender_clean = sender.strip() if isinstance(sender, str) else ""
        if sender_clean not in SENDER_LABELS:
            sender_clean = "爸爸妈妈"
        ts = int(self.clock()) if now is None else int(now)
        with connect(self.filename) as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                "INSERT INTO parent_mailbox(device_id, sender, message_text, created_at, read_at) "
                "VALUES(?, ?, ?, ?, NULL)",
                (device_id, sender_clean, cleaned, ts),
            )
            msg_id = int(cur.lastrowid)
            db.commit()
        return {
            "id": msg_id,
            "sender": sender_clean,
            "text": cleaned,
            "created_at": ts,
            "read_at": None,
        }

    def list_messages(self, device_id: str, limit: int = 20) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 100))
        try:
            with connect(self.filename) as db:
                rows = db.execute(
                    "SELECT id, sender, message_text, created_at, read_at "
                    "FROM parent_mailbox WHERE device_id=? ORDER BY id DESC LIMIT ?",
                    (device_id, safe_limit),
                ).fetchall()
        except sqlite3.Error:
            return []
        return [
            {
                "id": int(row["id"]),
                "sender": row["sender"],
                "text": row["message_text"],
                "created_at": int(row["created_at"]),
                "read_at": int(row["read_at"]) if row["read_at"] is not None else None,
            }
            for row in rows
        ]

    def delete(self, device_id: str, msg_id: int) -> bool:
        try:
            with connect(self.filename) as db:
                db.execute("BEGIN IMMEDIATE")
                cur = db.execute(
                    "DELETE FROM parent_mailbox WHERE device_id=? AND id=?",
                    (device_id, int(msg_id)),
                )
                db.commit()
                return cur.rowcount > 0
        except sqlite3.Error:
            return False

    def unread_count(self, device_id: str) -> int:
        try:
            with connect(self.filename) as db:
                row = db.execute(
                    "SELECT COUNT(*) FROM parent_mailbox WHERE device_id=? AND read_at IS NULL",
                    (device_id,),
                ).fetchone()
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    def pop_next_unread(self, device_id: str, now: int | None = None) -> dict[str, Any] | None:
        ts = int(self.clock()) if now is None else int(now)
        try:
            with connect(self.filename) as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT id, sender, message_text, created_at FROM parent_mailbox "
                    "WHERE device_id=? AND read_at IS NULL ORDER BY id ASC LIMIT 1",
                    (device_id,),
                ).fetchone()
                if row is None:
                    db.commit()
                    return None
                db.execute(
                    "UPDATE parent_mailbox SET read_at=? WHERE id=? AND device_id=?",
                    (ts, row["id"], device_id),
                )
                db.commit()
        except sqlite3.Error:
            return None
        return {
            "id": int(row["id"]),
            "sender": row["sender"],
            "text": row["message_text"],
            "created_at": int(row["created_at"]),
        }

    def _default_prefs(self) -> dict[str, Any]:
        city = getattr(self.settings, "weather_city", "上海") or "上海"
        lat = float(getattr(self.settings, "weather_lat", 31.23))
        lon = float(getattr(self.settings, "weather_lon", 121.47))
        return {
            "weather_city": city,
            "weather_lat": lat,
            "weather_lon": lon,
            "tts_voice": DEFAULT_TTS_VOICE,
        }

    def get_prefs(self, device_id: str) -> dict[str, Any]:
        defaults = self._default_prefs()
        try:
            with connect(self.filename) as db:
                row = db.execute(
                    "SELECT weather_city, weather_lat, weather_lon, tts_voice, updated_at "
                    "FROM device_voice_prefs WHERE device_id=?",
                    (device_id,),
                ).fetchone()
        except sqlite3.Error:
            return defaults
        if row is None:
            return defaults
        return {
            "weather_city": row["weather_city"],
            "weather_lat": float(row["weather_lat"]),
            "weather_lon": float(row["weather_lon"]),
            "tts_voice": row["tts_voice"],
            "updated_at": int(row["updated_at"]),
        }

    def set_prefs(self, device_id: str, *, weather_city: str, tts_voice: str,
                  now: int | None = None) -> dict[str, Any]:
        if not isinstance(weather_city, str) or weather_city not in CITIES:
            raise ValueError("INVALID_CITY")
        if not isinstance(tts_voice, str) or tts_voice not in _VOICE_IDS:
            raise ValueError("INVALID_TTS_VOICE")
        lat, lon = CITIES[weather_city]
        ts = int(self.clock()) if now is None else int(now)
        with connect(self.filename) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO device_voice_prefs(device_id, weather_city, weather_lat, weather_lon, "
                "tts_voice, updated_at) VALUES(?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(device_id) DO UPDATE SET "
                "weather_city=excluded.weather_city, "
                "weather_lat=excluded.weather_lat, "
                "weather_lon=excluded.weather_lon, "
                "tts_voice=excluded.tts_voice, "
                "updated_at=excluded.updated_at",
                (device_id, weather_city, lat, lon, tts_voice, ts),
            )
            db.commit()
        return {
            "weather_city": weather_city,
            "weather_lat": lat,
            "weather_lon": lon,
            "tts_voice": tts_voice,
            "updated_at": ts,
        }
