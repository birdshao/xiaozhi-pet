"""V31 Phase 1: Dual-Layer Cross-Terminal Memory Store (SQLite + 256d Vectors).

Layer 1 (``pet_memory_cards``): curated structured growth cards distilled by
``gemini-4-neon`` or pinned/added directly by parents.
Layer 2 (``pet_memory_episodes``): rolling cross-terminal episode stream with
``gemini-embedding-2`` 256-dim float32 BLOB vectors for sub-millisecond local
cosine retrieval and automatic 90-day expiry pruning.
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
import re
import struct
import threading
import time
from typing import Any, Callable
import uuid

from . import chat_rules
from .db import connect, migrate

log = logging.getLogger("pet_learning.memory_store")

VALID_CATEGORIES = ("interest", "episode", "habit", "weakness", "curiosity", "parent_note")
CATEGORY_LABELS: dict[str, str] = {
    "interest": "兴趣偏好",
    "episode": "近期小事",
    "habit": "习惯养成",
    "weakness": "学习薄弱点",
    "curiosity": "好奇心问题",
    "parent_note": "家长备忘",
}

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_MAX_CARD_CHARS = 120
_MAX_EPISODE_CHARS = 180
_MAX_PROMPT_CHARS = 460
_MIN_COSINE_SCORE = 0.25


def _sanitize_text(raw: str, max_chars: int) -> str:
    text = _HTML_TAG_RE.sub("", str(raw or ""))
    text = _CTRL_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_chars]


def _pack_vector(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack_vector(blob: bytes | None) -> tuple[float, ...] | None:
    if not blob or len(blob) % 4 != 0:
        return None
    count = len(blob) // 4
    if count <= 0:
        return None
    return struct.unpack(f"<{count}f", blob)


def _cosine(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / math.sqrt(na * nb)


def _lexical_overlap(query: str, text: str) -> float:
    q = re.sub(r"\s+", "", query.lower())
    t = re.sub(r"\s+", "", text.lower())
    if not q or not t:
        return 0.0
    q_grams = {q[i : i + 2] for i in range(max(1, len(q) - 1))}
    t_grams = {t[i : i + 2] for i in range(max(1, len(t) - 1))}
    if not q_grams:
        return 0.0
    hit_bi = len(q_grams & t_grams) / len(q_grams)
    hit_ch = len(set(q) & set(t)) / max(1, len(set(q)))
    return 0.7 * hit_bi + 0.3 * hit_ch


def _normalize_key(text: str) -> str:
    return re.sub(r"[\s，。！？、,.!?；;：:]+", "", text.lower())


class DualMemoryStore:
    """Thread-safe dual-layer memory store backed by SQLite."""

    def __init__(
        self,
        db_path: str | Path,
        router_getter: Callable[[], Any],
        *,
        timezone: str = "Asia/Shanghai",
        retention_days: int = 90,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db_path = str(db_path)
        self._router_getter = router_getter
        self.timezone = timezone
        self.retention_days = max(7, int(retention_days))
        self._clock = clock
        migrate(self.db_path)

    def _router(self) -> Any:
        try:
            return self._router_getter()
        except Exception:  # noqa: BLE001
            return None

    # -- L1 structured growth cards ------------------------------------------

    def list_cards(self, limit: int = 40) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with connect(self.db_path) as db:
            rows = db.execute(
                "SELECT id, category, content, weight, pinned, source, created_at, updated_at "
                "FROM pet_memory_cards ORDER BY pinned DESC, weight DESC, updated_at DESC LIMIT ?",
                (lim,),
            ).fetchall()
        out = []
        for r in rows:
            cat = str(r["category"])
            out.append({
                "id": str(r["id"]),
                "category": cat,
                "category_label": CATEGORY_LABELS.get(cat, cat),
                "content": str(r["content"]),
                "weight": float(r["weight"]),
                "pinned": bool(r["pinned"]),
                "source": str(r["source"]),
                "created_at": int(r["created_at"]),
                "updated_at": int(r["updated_at"]),
            })
        return out

    def add_card(
        self,
        category: str,
        content: str,
        *,
        pinned: bool = False,
        source: str = "auto",
        weight: float = 1.0,
    ) -> dict[str, Any]:
        cat = str(category or "").strip().lower()
        if cat not in VALID_CATEGORIES:
            cat = "episode"
        clean = _sanitize_text(content, _MAX_CARD_CHARS)
        if not clean:
            raise ValueError("EMPTY_MEMORY")
        blocked = chat_rules.check_input(clean)
        if blocked:
            raise ValueError("BLOCKED_MEMORY")
        now_i = int(self._clock())
        pin_i = 1 if pinned else 0
        w_val = max(0.1, min(10.0, float(weight)))
        norm_new = _normalize_key(clean)
        src = _sanitize_text(source, 24) or "auto"

        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing_rows = db.execute(
                "SELECT id, content, weight, pinned, source, created_at FROM pet_memory_cards WHERE category=?",
                (cat,),
            ).fetchall()
            match_id: str | None = None
            match_created = now_i
            match_weight = w_val
            match_pin = pin_i
            for row in existing_rows:
                if _normalize_key(str(row["content"])) == norm_new:
                    match_id = str(row["id"])
                    match_created = int(row["created_at"])
                    match_weight = max(float(row["weight"]), w_val)
                    match_pin = max(int(row["pinned"]), pin_i)
                    break
            if match_id:
                db.execute(
                    "UPDATE pet_memory_cards SET content=?, weight=?, pinned=?, source=?, updated_at=? WHERE id=?",
                    (clean, match_weight, match_pin, src, now_i, match_id),
                )
                cid = match_id
                created_at = match_created
                pin_final = bool(match_pin)
                w_final = match_weight
            else:
                cid = f"mc_{uuid.uuid4().hex[:12]}"
                db.execute(
                    "INSERT INTO pet_memory_cards(id, category, content, weight, pinned, source, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                    (cid, cat, clean, w_val, pin_i, src, now_i, now_i),
                )
                created_at = now_i
                pin_final = bool(pin_i)
                w_final = w_val
            db.execute("COMMIT")
        return {
            "id": cid,
            "category": cat,
            "category_label": CATEGORY_LABELS.get(cat, cat),
            "content": clean,
            "weight": w_final,
            "pinned": pin_final,
            "source": src,
            "created_at": created_at,
            "updated_at": now_i,
        }

    def toggle_pin(self, card_id: str) -> dict[str, Any] | None:
        cid = str(card_id or "").strip()
        if not cid:
            return None
        now_i = int(self._clock())
        with connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM pet_memory_cards WHERE id=?", (cid,)).fetchone()
            if row is None:
                db.execute("COMMIT")
                return None
            new_pin = 0 if int(row["pinned"]) else 1
            db.execute(
                "UPDATE pet_memory_cards SET pinned=?, updated_at=? WHERE id=?",
                (new_pin, now_i, cid),
            )
            db.execute("COMMIT")
        cat = str(row["category"])
        return {
            "id": cid,
            "category": cat,
            "category_label": CATEGORY_LABELS.get(cat, cat),
            "content": str(row["content"]),
            "weight": float(row["weight"]),
            "pinned": bool(new_pin),
            "source": str(row["source"]),
            "created_at": int(row["created_at"]),
            "updated_at": now_i,
        }

    def delete_card(self, card_id: str) -> bool:
        cid = str(card_id or "").strip()
        if not cid:
            return False
        with connect(self.db_path) as db:
            cur = db.execute("DELETE FROM pet_memory_cards WHERE id=?", (cid,))
            return cur.rowcount == 1

    # -- L2 semantic episodes ------------------------------------------------

    def prune_expired(self, now_i: int | None = None) -> int:
        ts = int(self._clock()) if now_i is None else int(now_i)
        with connect(self.db_path) as db:
            cur = db.execute("DELETE FROM pet_memory_episodes WHERE expires_at <= ?", (ts,))
            return cur.rowcount

    def record_episode(
        self,
        terminal_id: str,
        kind: str,
        summary: str,
        *,
        embed: bool = True,
    ) -> dict[str, Any] | None:
        clean = _sanitize_text(summary, _MAX_EPISODE_CHARS)
        if not clean:
            return None
        if chat_rules.check_input(clean):
            return None
        now_i = int(self._clock())
        expires_at = now_i + self.retention_days * 86400
        term = _sanitize_text(terminal_id or "hub", 40) or "hub"
        ep_kind = _sanitize_text(kind or "event", 24) or "event"
        eid = f"ep_{uuid.uuid4().hex[:12]}"
        blob: bytes | None = None
        if embed:
            router = self._router()
            if router is not None and getattr(router, "configured", False):
                vec = router.embed_text(clean)
                if vec:
                    blob = _pack_vector(vec)
        with connect(self.db_path) as db:
            db.execute("DELETE FROM pet_memory_episodes WHERE expires_at <= ?", (now_i,))
            db.execute(
                "INSERT INTO pet_memory_episodes(id, terminal_id, kind, summary, embedding, created_at, expires_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?)",
                (eid, term, ep_kind, clean, blob, now_i, expires_at),
            )
        return {
            "id": eid,
            "terminal_id": term,
            "kind": ep_kind,
            "summary": clean,
            "has_embedding": blob is not None,
            "created_at": now_i,
            "expires_at": expires_at,
        }

    def record_episode_async(self, terminal_id: str, kind: str, summary: str) -> None:
        def _run() -> None:
            try:
                self.record_episode(terminal_id, kind, summary, embed=True)
            except Exception as err:  # noqa: BLE001 - never crash caller on background memory
                log.warning("memory_episode_async error=%s", type(err).__name__)

        threading.Thread(target=_run, name="memory-episode", daemon=True).start()

    def recall(self, query: str, *, top_cards: int = 6, top_episodes: int = 4) -> dict[str, Any]:
        q = _sanitize_text(query, 240)
        now_i = int(self._clock())
        cards = self.list_cards(limit=max(1, top_cards))
        with connect(self.db_path) as db:
            rows = db.execute(
                "SELECT id, terminal_id, kind, summary, embedding, created_at "
                "FROM pet_memory_episodes WHERE expires_at > ? ORDER BY created_at DESC LIMIT 400",
                (now_i,),
            ).fetchall()

        q_vec: list[float] | None = None
        if q and rows:
            router = self._router()
            if router is not None and getattr(router, "configured", False):
                q_vec = router.embed_text(q)

        scored: list[tuple[float, str, dict[str, Any]]] = []
        for idx, r in enumerate(rows):
            summary = str(r["summary"])
            recency_bonus = max(0.0, 0.12 * (1.0 - idx / max(1, len(rows))))
            vec = _unpack_vector(r["embedding"])
            if q_vec and vec and len(vec) == len(q_vec):
                sim = _cosine(q_vec, vec)
                if sim >= _MIN_COSINE_SCORE:
                    scored.append((sim, "vector", {
                        "id": str(r["id"]),
                        "terminal_id": str(r["terminal_id"]),
                        "kind": str(r["kind"]),
                        "summary": summary,
                        "score": round(sim, 3),
                        "mode": "vector",
                        "created_at": int(r["created_at"]),
                    }))
                    continue
            if q:
                lex = _lexical_overlap(q, summary)
                if lex >= 0.18:
                    scored.append((lex + recency_bonus, "lexical", {
                        "id": str(r["id"]),
                        "terminal_id": str(r["terminal_id"]),
                        "kind": str(r["kind"]),
                        "summary": summary,
                        "score": round(lex, 3),
                        "mode": "lexical",
                        "created_at": int(r["created_at"]),
                    }))
            elif idx < top_episodes:
                scored.append((recency_bonus, "recent", {
                    "id": str(r["id"]),
                    "terminal_id": str(r["terminal_id"]),
                    "kind": str(r["kind"]),
                    "summary": summary,
                    "score": round(recency_bonus, 3),
                    "mode": "recent",
                    "created_at": int(r["created_at"]),
                }))

        scored.sort(key=lambda item: (1 if item[1] == "vector" else 0, item[0]), reverse=True)
        episodes = [item[2] for item in scored[: max(1, top_episodes)]]
        return {
            "query": q,
            "cards": cards,
            "episodes": episodes,
            "used_vector": bool(q_vec),
        }

    def format_prompt_context(self, query: str) -> str:
        recalled = self.recall(query, top_cards=6, top_episodes=4)
        lines: list[str] = []
        if recalled["cards"]:
            card_txt = "；".join(
                f"[{c['category_label']}]{c['content']}"
                for c in recalled["cards"]
            )
            lines.append(f"长期记忆卡片：{card_txt}")
        if recalled["episodes"]:
            ep_txt = "；".join(e["summary"] for e in recalled["episodes"])
            lines.append(f"相关过往回忆：{ep_txt}")
        combined = "\n".join(lines)
        return combined[:_MAX_PROMPT_CHARS]

    # -- L1 distillation via planner model (gemini-4-neon) -------------------

    def distill_recent_memories(self, state: dict[str, Any]) -> list[dict[str, Any]]:
        router = self._router()
        if router is None or not getattr(router, "configured", False):
            return []
        now_i = int(self._clock())
        with connect(self.db_path) as db:
            rows = db.execute(
                "SELECT terminal_id, kind, summary FROM pet_memory_episodes "
                "WHERE expires_at > ? ORDER BY created_at DESC LIMIT 25",
                (now_i,),
            ).fetchall()
        if not rows:
            return []
        existing = self.list_cards(limit=20)
        ep_block = "\n".join(f"- ({r['terminal_id']}/{r['kind']}) {r['summary']}" for r in rows)
        ex_block = "\n".join(f"- [{c['category']}] {c['content']}" for c in existing) or "（暂无）"
        sys_prompt = (
            "你是儿童早教助手团团的记忆整理模块。请从近期互动记录中提炼最多5条新的、简洁的长期成长记忆卡片。"
            "仅输出严格JSON：{\"cards\":[{\"category\":\"interest|episode|habit|weakness|curiosity\",\"content\":\"不超过40字的中文事实\"}]}。"
            "不要重复已有记忆，不记录任何真实住址、电话、学校等隐私信息。"
        )
        usr = (
            f"孩子状态：星星{state.get('total_stars', 0)}，绘本{state.get('books_finished', 0)}本，"
            f"游戏{state.get('games_completed', 0)}次。\n"
            f"已有记忆：\n{ex_block}\n近期记录：\n{ep_block}"
        )
        parsed = router.generate_json(sys_prompt, usr, timeout=18.0, bucket="neon")
        if not isinstance(parsed, dict):
            return []
        raw_cards = parsed.get("cards")
        if not isinstance(raw_cards, list):
            return []
        saved: list[dict[str, Any]] = []
        for item in raw_cards[:5]:
            if not isinstance(item, dict):
                continue
            cat = str(item.get("category") or "episode").strip().lower()
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            try:
                saved.append(self.add_card(cat, content, pinned=False, source="neon_distill", weight=1.0))
            except ValueError:
                continue
        return saved
