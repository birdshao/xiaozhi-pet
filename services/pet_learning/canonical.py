"""V30.1 Canonical Strong Master ("one pet, two screens") & SSE Event Broker.

Single source of truth for Tuantuan's state, idempotent event journal, shared
cross-terminal episodes, unified gallery, spaced-repetition mastery, TV policy,
and real-time SSE broadcast (zero external WebSocket dependency).
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone as dt_timezone
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable
import uuid

from .db import connect, migrate

log = logging.getLogger("pet_learning.canonical")

PET_ID = "tuantuan-main"
PRESENCE_TTL_S = 15.0
RING_MAX = 128
MAX_GALLERY_ITEMS = 500
VALID_ITEM_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")
VALID_DOMAIN_RE = re.compile(r"^[a-z_]{2,24}$")
VALID_REMOTE_KEYS = frozenset({
    "NEXT", "PREV", "CONFIRM", "BACK", "PAUSE", "REPLAY", "HOME",
    "VOL_UP", "VOL_DOWN", "CHOICE_1", "CHOICE_2", "CHOICE_3",
})
OUTFIT_SLOTS = ("head", "neck", "face", "bed", "lamp")
STICKER_BITS = {
    "first_book": 0, "five_books": 1, "ten_books": 2,
    "first_game": 3, "ten_games": 4, "first_like": 5,
    "seven_days": 6, "first_feed": 7, "ten_feeds": 8,
    "first_bath": 9, "first_brush": 10, "first_tickle": 11,
    "first_lull": 12, "habit_3": 13, "habit_7": 14,
    "habit_14": 15, "care_star": 18, "first_tooth": 19,
    "tooth_7": 20, "ten_stars": 21, "explorer": 24,
}
TERMINAL_LABELS = {
    "tv": "大电视",
    "tv-aris780d": "大电视",
    "board_565": "墨水屏",
    "board": "墨水屏",
    "tt-84c7bb763880-ed57": "墨水屏",
    "board_397": "小墨水屏",
    "parent": "家长端",
}


def _today_ymd(epoch_s: float, tz_name: str) -> str:
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = dt_timezone(timedelta(hours=8))
    return datetime.fromtimestamp(epoch_s, tz).strftime("%Y-%m-%d")


def _parse_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return default


def _unlock_milestones(row: dict[str, Any]) -> int:
    mask = int(row.get("stickers_mask") or 0)
    if row["books_finished"] >= 1:
        mask |= 1 << STICKER_BITS["first_book"]
    if row["books_finished"] >= 5:
        mask |= 1 << STICKER_BITS["five_books"]
    if row["books_finished"] >= 10:
        mask |= 1 << STICKER_BITS["ten_books"]
    if row["games_completed"] >= 1:
        mask |= 1 << STICKER_BITS["first_game"]
    if row["games_completed"] >= 10:
        mask |= 1 << STICKER_BITS["ten_games"]
    if row["active_days"] >= 7:
        mask |= 1 << STICKER_BITS["seven_days"]
    if row["total_feeds"] >= 1:
        mask |= 1 << STICKER_BITS["first_feed"]
    if row["total_feeds"] >= 10:
        mask |= 1 << STICKER_BITS["ten_feeds"]
    if row["total_baths"] >= 1:
        mask |= 1 << STICKER_BITS["first_bath"]
    if row["total_brushes"] >= 1:
        mask |= 1 << STICKER_BITS["first_brush"]
    if row["total_tickles"] >= 1:
        mask |= 1 << STICKER_BITS["first_tickle"]
    if row["total_lulls"] >= 1:
        mask |= 1 << STICKER_BITS["first_lull"]
    total_care = (
        row["total_feeds"] + row["total_baths"] + row["total_brushes"]
        + row["total_tickles"] + row["total_lulls"]
    )
    if total_care >= 20:
        mask |= 1 << STICKER_BITS["care_star"]
    if row["habit_streak"] >= 3:
        mask |= 1 << STICKER_BITS["habit_3"]
    if row["habit_streak"] >= 7:
        mask |= 1 << STICKER_BITS["habit_7"]
    if row["habit_streak"] >= 14:
        mask |= 1 << STICKER_BITS["habit_14"]
    if row["total_stars"] >= 10:
        mask |= 1 << STICKER_BITS["ten_stars"]
    if row["eye_care_stars"] >= 5:
        mask |= 1 << STICKER_BITS["explorer"]
    return mask


def _mask_to_ids(mask: int) -> list[int]:
    return [bit for bit in range(32) if (mask & (1 << bit)) != 0]


def _serialize_state(row: dict[str, Any], presence: dict[str, Any]) -> dict[str, Any]:
    mask = int(row["stickers_mask"] or 0)
    outfit = _parse_json(row.get("outfit_json"), {})
    if not isinstance(outfit, dict):
        outfit = {}
    clean_outfit = {k: int(outfit.get(k) or 0) for k in OUTFIT_SLOTS}
    return {
        "pet_id": row["pet_id"],
        "revision": int(row["revision"]),
        "child_name": row["child_name"],
        "birth_year": int(row["birth_year"]),
        "birth_month": int(row["birth_month"]),
        "temperament": row["temperament"],
        "mood": row["mood"],
        "active_need": row["active_need"],
        "need_level": int(row["need_level"]),
        "stickers_mask": mask,
        "sticker_ids": _mask_to_ids(mask),
        "outfit": clean_outfit,
        "books_finished": int(row["books_finished"]),
        "games_completed": int(row["games_completed"]),
        "total_feeds": int(row["total_feeds"]),
        "total_baths": int(row["total_baths"]),
        "total_brushes": int(row["total_brushes"]),
        "total_tickles": int(row["total_tickles"]),
        "total_lulls": int(row["total_lulls"]),
        "total_stars": int(row["total_stars"]),
        "wisdom_fruits": int(row["wisdom_fruits"]),
        "eye_care_stars": int(row["eye_care_stars"]),
        "active_days": int(row["active_days"]),
        "last_active_date": row["last_active_date"],
        "habit_streak": int(row["habit_streak"]),
        "habit_best": int(row["habit_best"]),
        "last_habit_date": row["last_habit_date"],
        "updated_at": int(row["updated_at"]),
        "updated_by_terminal": row["updated_by_terminal"],
        "presence": presence,
    }


def _bump_active_day(row: dict[str, Any], today: str) -> None:
    if row["last_active_date"] != today:
        row["active_days"] += 1
        row["last_active_date"] = today


def _mime_ext(mime_type: str) -> str:
    return {"image/png": ".png", "image/webp": ".webp"}.get(mime_type, ".jpg")


class SseBroker:
    """Thread-safe in-memory SSE broker with ring buffer for Last-Event-ID replay."""

    def __init__(self, ring_size: int = RING_MAX) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._ring: deque[tuple[int, str, str]] = deque(maxlen=ring_size)
        self._subs: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[tuple[int, str, str]]]] = []

    def publish(self, event_type: str, data: dict[str, Any]) -> int:
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._seq += 1
            eid = self._seq
            item = (eid, event_type, payload)
            self._ring.append(item)
            subs = list(self._subs)
        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(_safe_put, queue, item)
            except RuntimeError:
                pass
        return eid

    def subscribe(self, last_event_id: int = 0) -> tuple[
        asyncio.Queue[tuple[int, str, str]], list[tuple[int, str, str]]
    ]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[int, str, str]] = asyncio.Queue(maxsize=64)
        with self._lock:
            replay = [it for it in self._ring if it[0] > last_event_id] if last_event_id > 0 else []
            self._subs.append((loop, queue))
        return queue, replay

    def unsubscribe(self, queue: asyncio.Queue[tuple[int, str, str]]) -> None:
        with self._lock:
            self._subs = [(lp, q) for lp, q in self._subs if q is not queue]


def _safe_put(queue: asyncio.Queue[tuple[int, str, str]], item: tuple[int, str, str]) -> None:
    if queue.full():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        queue.put_nowait(item)
    except asyncio.QueueFull:
        pass


class CanonicalPetHub:
    def __init__(
        self,
        db_path: str | Path,
        gallery_dir: str | Path,
        *,
        timezone: str = "Asia/Shanghai",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db_path = str(db_path)
        self.gallery_dir = Path(gallery_dir)
        self.timezone = timezone
        self.clock = clock
        self.broker = SseBroker()
        self._presence_lock = threading.Lock()
        self._presence: dict[str, dict[str, Any]] = {}
        self._mic_owner: str = ""
        self._mic_ts: float = 0.0
        # S6 privacy invariant: keep raw chat summaries in RAM only (never persisted in SQLite).
        self._chat_lock = threading.Lock()
        self._chat_episodes: deque[dict[str, Any]] = deque(maxlen=24)
        migrate(self.db_path)

    # -- canonical state -----------------------------------------------------

    def _ensure_row(self, db) -> dict[str, Any]:
        db.execute("INSERT OR IGNORE INTO pet_canonical_state(pet_id) VALUES(?)", (PET_ID,))
        row = db.execute("SELECT * FROM pet_canonical_state WHERE pet_id=?", (PET_ID,)).fetchone()
        return dict(row)

    def get_state(self) -> dict[str, Any]:
        with connect(self.db_path) as db:
            row = self._ensure_row(db)
        return _serialize_state(row, self.get_presence())

    def apply_event(
        self,
        terminal_id: str,
        event_id: str,
        kind: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_term = (terminal_id or "unknown").strip()[:48]
        clean_ev = (event_id or "").strip()[:96]
        clean_kind = (kind or "").strip().upper()[:32]
        body = payload if isinstance(payload, dict) else {}
        if not clean_ev or not clean_kind:
            raise ValueError("INVALID_EVENT")

        now_s = float(self.clock())
        now_i = int(now_s)
        today = _today_ymd(now_s, self.timezone)
        delta_stars = 0
        episode_text = ""

        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT 1 FROM pet_event_journal WHERE event_id=?", (clean_ev,)
            ).fetchone()
            if existing is not None:
                row = self._ensure_row(db)
                db.commit()
                return {"duplicate": True, "state": _serialize_state(row, self.get_presence())}

            row = self._ensure_row(db)
            _bump_active_day(row, today)
            label = TERMINAL_LABELS.get(clean_term, clean_term)

            if clean_kind == "FEED":
                row["total_feeds"] += 1
                row["mood"] = "HAPPY"
                delta_stars = 1
                food = str(body.get("food") or "小点心")[:16]
                episode_text = f"在{label}给团团喂了{food}"
            elif clean_kind == "BATH":
                row["total_baths"] += 1
                row["mood"] = "HAPPY"
                delta_stars = 1
                episode_text = f"在{label}给团团洗了泡泡澡"
            elif clean_kind == "BRUSH":
                row["total_brushes"] += 1
                row["mood"] = "HAPPY"
                delta_stars = 1
                episode_text = f"在{label}帮团团梳了毛"
            elif clean_kind == "TICKLE":
                row["total_tickles"] += 1
                row["mood"] = "HAPPY"
                episode_text = f"在{label}给团团挠了痒痒"
            elif clean_kind == "LULL":
                row["total_lulls"] += 1
                row["mood"] = "SLEEPY"
                delta_stars = 1
                episode_text = f"在{label}哄团团睡觉"
            elif clean_kind == "BOOK_FINISH":
                row["books_finished"] += 1
                row["wisdom_fruits"] += 1
                delta_stars = 2
                title = str(body.get("title") or "一本绘本")[:32]
                episode_text = f"在{label}读完了绘本《{title}》"
            elif clean_kind == "BOOK_PAGE":
                title = str(body.get("title") or "")[:32]
                page = int(body.get("page") or 0)
                if body.get("book_id"):
                    db.execute(
                        "UPDATE book_library_index SET last_page=?, last_terminal=?, updated_at=? WHERE book_id=?",
                        (max(0, page), clean_term, now_i, str(body["book_id"])[:64]),
                    )
                if title:
                    episode_text = f"在{label}翻到了《{title}》第{page}页"
            elif clean_kind == "GAME_DONE":
                row["games_completed"] += 1
                delta_stars = max(1, min(5, int(body.get("stars") or 2)))
                gname = str(body.get("name") or "互动小游戏")[:24]
                episode_text = f"在{label}完成了{gname}"
            elif clean_kind == "HABIT_CHECK":
                if row["last_habit_date"] != today:
                    row["habit_streak"] += 1
                    row["habit_best"] = max(row["habit_best"], row["habit_streak"])
                    row["last_habit_date"] = today
                    delta_stars = 2
                    hname = str(body.get("habit") or "好习惯")[:20]
                    episode_text = f"今天完成了{hname}打卡（连胜{row['habit_streak']}天）"
            elif clean_kind == "EYE_CARE_SAFE":
                row["eye_care_stars"] += 1
                delta_stars = 1
                episode_text = "主动退后保持安全距离护眼"
            elif clean_kind == "OUTFIT_SET":
                outfit = _parse_json(row.get("outfit_json"), {})
                if not isinstance(outfit, dict):
                    outfit = {}
                for slot in OUTFIT_SLOTS:
                    if slot in body:
                        outfit[slot] = max(0, min(99, int(body[slot] or 0)))
                row["outfit_json"] = json.dumps(outfit, separators=(",", ":"))
                episode_text = f"在{label}给团团换了新装扮"
            elif clean_kind == "PROFILE_SET":
                if isinstance(body.get("child_name"), str) and body["child_name"].strip():
                    row["child_name"] = body["child_name"].strip()[:16]
                if body.get("temperament") in ("curious", "gentle", "lively"):
                    row["temperament"] = body["temperament"]
            elif clean_kind == "STICKER_UNLOCK":
                bit = int(body.get("bit") if body.get("bit") is not None else -1)
                if 0 <= bit < 32:
                    row["stickers_mask"] = int(row["stickers_mask"]) | (1 << bit)
            elif clean_kind == "SYNC_BOOTSTRAP":
                for fld in (
                    "total_stars", "books_finished", "games_completed",
                    "total_feeds", "total_baths", "total_brushes",
                    "total_tickles", "total_lulls", "eye_care_stars",
                ):
                    if fld in body and body[fld] is not None:
                        row[fld] = max(int(row[fld] or 0), max(0, int(body[fld])))
                if "stickers_mask" in body and body["stickers_mask"] is not None:
                    row["stickers_mask"] = int(row["stickers_mask"] or 0) | (int(body["stickers_mask"]) & 0xFFFFFFFF)
                cname = body.get("child_name")
                if row["child_name"] == "宝宝" and isinstance(cname, str) and cname.strip():
                    row["child_name"] = cname.strip()[:16]
                inc_outfit = body.get("outfit")
                if isinstance(inc_outfit, dict):
                    cur_outfit = _parse_json(row.get("outfit_json"), {})
                    if not isinstance(cur_outfit, dict):
                        cur_outfit = {}
                    if all(int(cur_outfit.get(s) or 0) == 0 for s in OUTFIT_SLOTS):
                        for s in OUTFIT_SLOTS:
                            if s in inc_outfit:
                                cur_outfit[s] = max(0, min(99, int(inc_outfit[s] or 0)))
                        row["outfit_json"] = json.dumps(cur_outfit, separators=(",", ":"))
                episode_text = "同步了电视历史成长档案"
            else:
                raise ValueError("UNKNOWN_EVENT_KIND")

            row["total_stars"] += delta_stars
            row["stickers_mask"] = _unlock_milestones(row)
            row["revision"] = int(row["revision"]) + 1
            row["updated_at"] = now_i
            row["updated_by_terminal"] = clean_term

            db.execute(
                "INSERT INTO pet_event_journal(event_id, terminal_id, kind, payload_json, delta_stars, created_at) "
                "VALUES(?,?,?,?,?,?)",
                (clean_ev, clean_term, clean_kind, json.dumps(body, ensure_ascii=False)[:512], delta_stars, now_i),
            )
            db.execute(
                "UPDATE pet_canonical_state SET "
                "revision=?, child_name=?, birth_year=?, birth_month=?, temperament=?, mood=?, "
                "active_need=?, need_level=?, stickers_mask=?, outfit_json=?, "
                "books_finished=?, games_completed=?, total_feeds=?, total_baths=?, "
                "total_brushes=?, total_tickles=?, total_lulls=?, total_stars=?, "
                "wisdom_fruits=?, eye_care_stars=?, active_days=?, last_active_date=?, "
                "habit_streak=?, habit_best=?, last_habit_date=?, updated_at=?, updated_by_terminal=? "
                "WHERE pet_id=?",
                (
                    row["revision"], row["child_name"], row["birth_year"], row["birth_month"],
                    row["temperament"], row["mood"], row["active_need"], row["need_level"],
                    row["stickers_mask"], row["outfit_json"], row["books_finished"],
                    row["games_completed"], row["total_feeds"], row["total_baths"],
                    row["total_brushes"], row["total_tickles"], row["total_lulls"],
                    row["total_stars"], row["wisdom_fruits"], row["eye_care_stars"],
                    row["active_days"], row["last_active_date"], row["habit_streak"],
                    row["habit_best"], row["last_habit_date"], row["updated_at"],
                    row["updated_by_terminal"], PET_ID,
                ),
            )
            if episode_text:
                db.execute(
                    "INSERT INTO shared_episodes(day_ymd, source_terminal, kind, summary, created_at) "
                    "VALUES(?,?,?,?,?)",
                    (today, clean_term, clean_kind.lower(), episode_text[:100], now_i),
                )
            db.commit()

        state = _serialize_state(row, self.get_presence())
        self.broker.publish("state.updated", {
            "revision": state["revision"],
            "kind": clean_kind,
            "by": clean_term,
            "state": state,
        })
        return {"duplicate": False, "state": state}

    # -- 3.97" legacy HWM delta bridge --------------------------------------

    def absorb_legacy_snapshot(
        self,
        db,
        device_id: str,
        memory: Any,
        stickers: list[int] | None,
        now_i: int,
    ) -> None:
        """Called inside StateSync._project() transaction; zero double counting."""
        row = self._ensure_row(db)
        hwm_all = _parse_json(row.get("legacy_hwm_json"), {})
        if not isinstance(hwm_all, dict):
            hwm_all = {}
        prev = hwm_all.get(device_id, {})
        if not isinstance(prev, dict):
            prev = {}

        growth = getattr(memory, "growth", None)
        today_obj = getattr(memory, "today", None)
        cur_books = int(getattr(growth, "books_finished", 0) or 0)
        cur_games = int(getattr(growth, "games_completed", 0) or 0)
        cur_day = int(getattr(today_obj, "day", 0) or 0)
        cur_feeds = int(getattr(today_obj, "feeds", 0) or 0)

        prev_books = int(prev.get("books") or 0)
        prev_games = int(prev.get("games") or 0)
        prev_day = int(prev.get("feed_day") or 0)
        prev_feeds = int(prev.get("feeds") or 0) if prev_day == cur_day else 0

        d_books = max(0, cur_books - prev_books)
        d_games = max(0, cur_games - prev_games)
        d_feeds = max(0, cur_feeds - prev_feeds) if cur_day > 0 else 0

        new_mask = int(row["stickers_mask"] or 0)
        if stickers:
            for bit in stickers:
                if 0 <= int(bit) < 32:
                    new_mask |= 1 << int(bit)

        changed = bool(d_books or d_games or d_feeds or new_mask != int(row["stickers_mask"] or 0))
        hwm_all[device_id] = {
            "books": max(prev_books, cur_books),
            "games": max(prev_games, cur_games),
            "feed_day": cur_day,
            "feeds": max(prev_feeds, cur_feeds) if cur_day > 0 else prev_feeds,
        }
        if not changed:
            db.execute(
                "UPDATE pet_canonical_state SET legacy_hwm_json=? WHERE pet_id=?",
                (json.dumps(hwm_all, separators=(",", ":")), PET_ID),
            )
            return

        row["books_finished"] += d_books
        row["games_completed"] += d_games
        row["total_feeds"] += d_feeds
        row["stickers_mask"] = new_mask
        row["stickers_mask"] = _unlock_milestones(row)
        row["revision"] = int(row["revision"]) + 1
        row["updated_at"] = now_i
        row["updated_by_terminal"] = "board_397"

        db.execute(
            "UPDATE pet_canonical_state SET revision=?, books_finished=?, games_completed=?, "
            "total_feeds=?, stickers_mask=?, legacy_hwm_json=?, updated_at=?, updated_by_terminal=? "
            "WHERE pet_id=?",
            (
                row["revision"], row["books_finished"], row["games_completed"],
                row["total_feeds"], row["stickers_mask"],
                json.dumps(hwm_all, separators=(",", ":")),
                now_i, "board_397", PET_ID,
            ),
        )
        # Note: publish happens after caller commits; fire-and-forget notification is safe here.
        self.broker.publish("state.updated", {
            "revision": row["revision"],
            "kind": "LEGACY_HWM_SYNC",
            "by": "board_397",
        })

    # -- shared cross-terminal episodes --------------------------------------

    def record_episode(self, source_terminal: str, kind: str, summary: str) -> None:
        clean = " ".join((summary or "").strip().split())[:100]
        if not clean:
            return
        now_s = float(self.clock())
        today = _today_ymd(now_s, self.timezone)
        clean_src = (source_terminal or "unknown")[:32]
        clean_kind = (kind or "chat")[:24]
        if clean_kind == "chat":
            with self._chat_lock:
                self._chat_episodes.append({
                    "id": 0,
                    "day_ymd": today,
                    "source_terminal": clean_src,
                    "kind": clean_kind,
                    "summary": clean,
                    "created_at": int(now_s),
                })
            return
        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO shared_episodes(day_ymd, source_terminal, kind, summary, created_at) "
                "VALUES(?,?,?,?,?)",
                (today, clean_src, clean_kind, clean, int(now_s)),
            )

    def recent_episodes(self, limit: int = 6, *, today_only: bool = True) -> list[dict[str, Any]]:
        limit = max(1, min(20, limit))
        now_s = float(self.clock())
        today = _today_ymd(now_s, self.timezone)
        with connect(self.db_path) as db:
            if today_only:
                rows = db.execute(
                    "SELECT id, day_ymd, source_terminal, kind, summary, created_at "
                    "FROM shared_episodes WHERE day_ymd=? ORDER BY id DESC LIMIT ?",
                    (today, limit),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT id, day_ymd, source_terminal, kind, summary, created_at "
                    "FROM shared_episodes ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        merged = [dict(r) for r in rows]
        with self._chat_lock:
            for item in self._chat_episodes:
                if not today_only or item["day_ymd"] == today:
                    merged.append(item)
        merged.sort(key=lambda x: int(x.get("created_at") or 0))
        return merged[-limit:]

    def recent_episodes_prompt(self, limit: int = 6) -> str:
        items = self.recent_episodes(limit=limit, today_only=True)
        if not items:
            return ""
        lines = [f"- {it['summary']}" for it in items]
        return "今天你们刚一起发生过的事（自然引用，不要生硬复读）：\n" + "\n".join(lines)

    # -- unified gallery -----------------------------------------------------

    def save_gallery_item(
        self,
        source_terminal: str,
        title: str,
        ai_comment: str,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
    ) -> dict[str, Any]:
        if not image_bytes:
            raise ValueError("EMPTY_IMAGE")
        now_s = float(self.clock())
        now_i = int(now_s)
        ym = _today_ymd(now_s, self.timezone)[:7].replace("-", "")
        item_id = f"g_{now_i}_{uuid.uuid4().hex[:10]}"
        ext = _mime_ext(mime_type)
        relpath = f"{ym}/{item_id}{ext}"
        full = self.gallery_dir / relpath
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(image_bytes)

        clean_title = (title or "团团的小发现").strip()[:48]
        clean_comment = (ai_comment or "").strip()[:200]
        clean_src = (source_terminal or "board_photo").strip()[:32]

        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO unified_gallery(item_id, source_terminal, title, ai_comment, file_relpath, mime_type, created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (item_id, clean_src, clean_title, clean_comment, relpath, mime_type, now_i),
            )
            # Prune oldest rows beyond MAX_GALLERY_ITEMS
            old_rows = db.execute(
                "SELECT item_id, file_relpath FROM unified_gallery ORDER BY created_at DESC LIMIT -1 OFFSET ?",
                (MAX_GALLERY_ITEMS,),
            ).fetchall()
            for r in old_rows:
                db.execute("DELETE FROM unified_gallery WHERE item_id=?", (r["item_id"],))
                try:
                    (self.gallery_dir / r["file_relpath"]).unlink(missing_ok=True)
                except OSError:
                    pass

        label = "电视涂鸦" if "draw" in clean_src or "tv" in clean_src else "随身拍"
        self.record_episode(clean_src, "gallery", f"{label}留下了「{clean_title}」：{clean_comment[:36]}")
        entry = {
            "item_id": item_id,
            "source_terminal": clean_src,
            "title": clean_title,
            "ai_comment": clean_comment,
            "mime_type": mime_type,
            "created_at": now_i,
            "image_url": f"/v1/gallery/{item_id}/image",
        }
        self.broker.publish("gallery.added", entry)
        return entry

    def list_gallery(self, limit: int = 30) -> list[dict[str, Any]]:
        limit = max(1, min(100, limit))
        with connect(self.db_path) as db:
            rows = db.execute(
                "SELECT item_id, source_terminal, title, ai_comment, mime_type, created_at "
                "FROM unified_gallery ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["image_url"] = f"/v1/gallery/{d['item_id']}/image"
            out.append(d)
        return out

    def get_gallery_file(self, item_id: str) -> tuple[Path, str] | None:
        if not VALID_ITEM_ID_RE.fullmatch(item_id or ""):
            return None
        with connect(self.db_path) as db:
            row = db.execute(
                "SELECT file_relpath, mime_type FROM unified_gallery WHERE item_id=?",
                (item_id,),
            ).fetchone()
        if row is None:
            return None
        root = self.gallery_dir.resolve()
        full = (root / row["file_relpath"]).resolve()
        if root not in full.parents or not full.is_file():
            return None
        return full, row["mime_type"]

    # -- spaced-repetition mastery -------------------------------------------

    def upsert_mastery(self, items: list[dict[str, Any]]) -> int:
        now_i = int(self.clock())
        count = 0
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            for raw in items[:100]:
                if not isinstance(raw, dict):
                    continue
                card_id = str(raw.get("card_id") or "").strip()[:64]
                domain = str(raw.get("domain") or "english").strip().lower()
                if not card_id or not VALID_DOMAIN_RE.fullmatch(domain):
                    continue
                theme = str(raw.get("theme") or "").strip()[:32]
                seen = max(0, int(raw.get("seen_count") or 0))
                hits = max(0, int(raw.get("quiz_hits") or 0))
                misses = max(0, int(raw.get("quiz_misses") or 0))
                score = max(0, min(100, int(raw.get("mastery_score") or 0)))
                last_seen = str(raw.get("last_seen_date") or "")[:10]
                next_rev = str(raw.get("next_review_date") or "")[:10]
                db.execute(
                    "INSERT INTO learning_mastery(card_id, domain, theme, seen_count, quiz_hits, quiz_misses, "
                    "mastery_score, last_seen_date, next_review_date, updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(card_id) DO UPDATE SET "
                    "theme=CASE WHEN excluded.theme!='' THEN excluded.theme ELSE learning_mastery.theme END, "
                    "seen_count=MAX(learning_mastery.seen_count, excluded.seen_count), "
                    "quiz_hits=MAX(learning_mastery.quiz_hits, excluded.quiz_hits), "
                    "quiz_misses=MAX(learning_mastery.quiz_misses, excluded.quiz_misses), "
                    "mastery_score=excluded.mastery_score, "
                    "last_seen_date=MAX(learning_mastery.last_seen_date, excluded.last_seen_date), "
                    "next_review_date=excluded.next_review_date, "
                    "updated_at=excluded.updated_at",
                    (card_id, domain, theme, seen, hits, misses, score, last_seen, next_rev, now_i),
                )
                count += 1
            db.commit()
        if count:
            self.broker.publish("mastery.updated", {"count": count})
        return count

    def list_mastery(self, domain: str | None = None, due_only: bool = False) -> list[dict[str, Any]]:
        today = _today_ymd(float(self.clock()), self.timezone)
        clauses: list[str] = []
        args: list[Any] = []
        if domain and VALID_DOMAIN_RE.fullmatch(domain.lower()):
            clauses.append("domain=?")
            args.append(domain.lower())
        if due_only:
            clauses.append("(next_review_date='' OR next_review_date<=?)")
            args.append(today)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with connect(self.db_path) as db:
            rows = db.execute(
                f"SELECT * FROM learning_mastery {where} ORDER BY next_review_date ASC, card_id ASC LIMIT 300",
                tuple(args),
            ).fetchall()
        return [dict(r) for r in rows]

    # -- presence & wake arbitration -----------------------------------------

    def update_presence(self, terminal_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        clean = (terminal_id or "unknown").strip()[:48]
        now_s = float(self.clock())
        entry = {
            "terminal_id": clean,
            "scene": str(payload.get("scene") or "Home")[:40],
            "foreground": bool(payload.get("foreground", True)),
            "speaking": bool(payload.get("speaking", False)),
            "book_id": str(payload.get("book_id") or "")[:64],
            "page": max(0, int(payload.get("page") or 0)),
            "session_minutes": max(0, min(600, int(payload.get("session_minutes") or 0))),
            "remote_ready": bool(payload.get("remote_ready", False)),
            "ts": now_s,
        }
        with self._presence_lock:
            self._presence[clean] = entry
        snap = self.get_presence()
        self.broker.publish("presence.update", snap)
        return snap

    def get_presence(self) -> dict[str, Any]:
        now_s = float(self.clock())
        with self._presence_lock:
            alive = {
                tid: {k: v for k, v in info.items() if k != "ts"}
                for tid, info in self._presence.items()
                if now_s - info["ts"] <= PRESENCE_TTL_S
            }
        tv_info = next(
            (v for k, v in alive.items() if k.startswith("tv")),
            None,
        )
        tv_fg = bool(tv_info and tv_info.get("foreground"))
        tv_speaking = bool(tv_info and tv_info.get("speaking"))
        return {
            "terminals": alive,
            "tv_foreground": tv_fg,
            "tv_speaking": tv_speaking,
            "wake_owner": "tv" if tv_fg else "board_565",
        }

    def arbitrate_mic(self, terminal_id: str, speech_energy: int = 0) -> dict[str, Any]:
        """Short-window mutual-exclusion mic arbitration across TV and 5.65-inch board."""
        clean = (terminal_id or "board_565").strip()[:48]
        is_tv = clean.startswith("tv")
        now_s = float(self.clock())
        pres = self.get_presence()
        with self._presence_lock:
            if not is_tv and pres.get("tv_speaking"):
                return {"allow": False, "owner": "tv", "reason": "tv_speaking", "window_s": 4.5}
            if self._mic_owner and self._mic_owner != clean and (now_s - self._mic_ts) < 4.5:
                return {"allow": False, "owner": self._mic_owner, "reason": "recent_claim", "window_s": 4.5}
            self._mic_owner = clean
            self._mic_ts = now_s
        return {
            "allow": True,
            "owner": clean,
            "reason": "granted",
            "energy": max(0, int(speech_energy or 0)),
        }

    # -- remote control & handoff --------------------------------------------

    def dispatch_remote(self, from_terminal: str, key: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        clean_key = (key or "").strip().upper()
        if clean_key not in VALID_REMOTE_KEYS:
            raise ValueError("INVALID_REMOTE_KEY")
        msg = {
            "from": (from_terminal or "board_565")[:48],
            "key": clean_key,
            "payload": payload if isinstance(payload, dict) else {},
            "at": int(self.clock()),
        }
        eid = self.broker.publish("remote.key", msg)
        return {"ok": True, "event_id": eid, **msg}

    def dispatch_handoff(
        self,
        from_terminal: str,
        to_terminal: str,
        kind: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        msg = {
            "from": (from_terminal or "unknown")[:48],
            "to": (to_terminal or "board_565")[:48],
            "kind": (kind or "book")[:24],
            "payload": payload if isinstance(payload, dict) else {},
            "at": int(self.clock()),
        }
        eid = self.broker.publish("handoff.deliver", msg)
        return {"ok": True, "event_id": eid, **msg}

    # -- TV eye-care & policy ------------------------------------------------

    def get_tv_policy(self) -> dict[str, Any]:
        today = _today_ymd(float(self.clock()), self.timezone)
        with connect(self.db_path) as db:
            db.execute("INSERT OR IGNORE INTO tv_policy(policy_id) VALUES('default')")
            row = dict(db.execute("SELECT * FROM tv_policy WHERE policy_id='default'").fetchone())
            if row["today_ymd"] != today:
                row["today_ymd"] = today
                row["today_used_min"] = 0
                row["extra_granted_min"] = 0
        row["eye_care_enabled"] = bool(row["eye_care_enabled"])
        return row

    def update_tv_policy(self, patch: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_tv_policy()
        now_i = int(self.clock())
        if "session_limit_min" in patch:
            cur["session_limit_min"] = max(5, min(120, int(patch["session_limit_min"])))
        if "today_used_min" in patch:
            cur["today_used_min"] = max(0, min(600, int(patch["today_used_min"])))
        if "extra_granted_min" in patch:
            cur["extra_granted_min"] = max(0, min(120, int(patch["extra_granted_min"])))
        if "add_extra_min" in patch:
            cur["extra_granted_min"] = max(0, min(120, cur["extra_granted_min"] + int(patch["add_extra_min"])))
        if "eye_care_enabled" in patch:
            cur["eye_care_enabled"] = bool(patch["eye_care_enabled"])
        if isinstance(patch.get("quiet_start"), str) and len(patch["quiet_start"]) == 5:
            cur["quiet_start"] = patch["quiet_start"]
        if isinstance(patch.get("quiet_end"), str) and len(patch["quiet_end"]) == 5:
            cur["quiet_end"] = patch["quiet_end"]
        if patch.get("ai_focus_mode") in ("balanced", "english", "sport", "habit", "math"):
            cur["ai_focus_mode"] = patch["ai_focus_mode"]
        if patch.get("daily_plan_pace") in ("gentle", "standard", "challenge"):
            cur["daily_plan_pace"] = patch["daily_plan_pace"]
        cur["updated_at"] = now_i

        with connect(self.db_path) as db:
            db.execute(
                "UPDATE tv_policy SET session_limit_min=?, today_used_min=?, today_ymd=?, "
                "extra_granted_min=?, quiet_start=?, quiet_end=?, eye_care_enabled=?, "
                "ai_focus_mode=?, daily_plan_pace=?, updated_at=? WHERE policy_id='default'",
                (
                    cur["session_limit_min"], cur["today_used_min"], cur["today_ymd"],
                    cur["extra_granted_min"], cur["quiet_start"], cur["quiet_end"],
                    int(cur["eye_care_enabled"]), cur["ai_focus_mode"], cur["daily_plan_pace"],
                    now_i,
                ),
            )
        self.broker.publish("policy.updated", cur)
        return cur
