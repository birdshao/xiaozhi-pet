"""Daily-cached AI weekly growth insights and Tuantuan bedtime diary (V26).

Mirrors tuantuan-tv's non-blocking daily cache: refreshing the parent panel
returns immediately without stalling or wasting Gemini quota. All generated
text is sanitized through ``chat_rules`` before display.
"""
from __future__ import annotations

from datetime import datetime
import threading
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

from . import chat_rules

MAX_INSIGHT_CHARS = 180
MAX_DIARY_CHARS = 110


def _clean_text(raw: str, max_chars: int) -> str | None:
    cleaned, why = chat_rules.check_output(raw, truncated=False)
    if cleaned is None:
        if why == "length":
            return None
        return None
    text = cleaned.strip()
    if len(text) > max_chars:
        for mark in ("。", "！", "？"):
            cut = text.rfind(mark, 0, max_chars)
            if cut > 0:
                text = text[: cut + 1]
                break
        else:
            text = text[:max_chars].rstrip("，、； ")
    return text or None


def _today_str(now_ts: float, timezone: str) -> str:
    return datetime.fromtimestamp(now_ts, ZoneInfo(timezone)).strftime("%Y-%m-%d")


def _summarize(days: list[dict] | None, state: dict | None) -> dict[str, Any]:
    rows = [d for d in (days or []) if isinstance(d, dict)]
    books = sum(int(d.get("books", 0) or 0) for d in rows)
    games = sum(int(d.get("games", 0) or 0) for d in rows)
    cares = sum(int(d.get("cares", 0) or 0) for d in rows)
    active_days = sum(1 for d in rows if (int(d.get("books", 0) or 0) + int(d.get("games", 0) or 0) + int(d.get("cares", 0) or 0)) > 0)
    today = rows[-1] if rows else {}
    st = state if isinstance(state, dict) else {}
    th = st.get("thinking") if isinstance(st.get("thinking"), dict) else {}
    en = st.get("english") if isinstance(st.get("english"), dict) else {}
    return {
        "active_days": active_days,
        "books": books,
        "games": games,
        "cares": cares,
        "today_books": int(today.get("books", 0) or 0),
        "today_games": int(today.get("games", 0) or 0),
        "today_cares": int(today.get("cares", 0) or 0),
        "levels_cleared": int(th.get("levels_cleared", 0) or 0),
        "thinking_stars": int(th.get("total_stars", 0) or 0),
        "eng_learned": int(en.get("learned", 0) or 0),
        "eng_mastered": int(en.get("mastered", 0) or 0),
    }


def _fallback_diary(stats: dict[str, Any]) -> str:
    tb, tg, tc = stats["today_books"], stats["today_games"], stats["today_cares"]
    if tb + tg + tc > 0:
        return (
            f"今天和团团一起读了{tb}本书、玩了{tg}次游戏、照顾了{tc}次，"
            "团团心里暖暖的，盖好小被子晚安啦！"
        )
    return "今天团团乖乖在屋里等你回来，明天一起翻绘本、做游戏吧，晚安好梦！"


class AiInsightsService:
    """Thread-safe daily RAM cache for parent weekly insight and bedtime diary."""

    def __init__(self, provider_getter: Callable[[], Any], *,
                 timezone: str = "Asia/Shanghai",
                 clock: Callable[[], float] = time.time) -> None:
        self._provider_getter = provider_getter
        self._timezone = timezone
        self._clock = clock
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str], tuple[str, str, str]] = {}
        self._inflight: set[tuple[str, str, str]] = set()

    def _provider(self):
        try:
            p = self._provider_getter()
            return p if p is not None and getattr(p, "configured", False) else None
        except Exception:  # noqa: BLE001
            return None

    def _get_or_schedule(self, kind: str, device_id: str, fingerprint: str,
                         system: str, prompt: str, fallback: str, max_chars: int,
                         *, async_refresh: bool = True) -> dict[str, Any]:
        slot = (kind, device_id)
        with self._lock:
            cached = self._cache.get(slot)
            if cached and cached[0] == fingerprint:
                return {"text": cached[1], "source": cached[2], "pending": False}
            prior_text = cached[1] if cached else ""
        provider = self._provider()
        if provider is None:
            return {"text": fallback, "source": "fallback", "pending": False}

        def _generate() -> str | None:
            try:
                reply = provider.complete(system, prompt, [])
                if reply and reply.text:
                    cleaned = _clean_text(reply.text, max_chars)
                    if cleaned:
                        with self._lock:
                            self._cache[slot] = (fingerprint, cleaned, "gemini")
                        return cleaned
            except Exception:  # noqa: BLE001 - insight failure must never break the panel
                return None
            return None

        if not async_refresh:
            generated = _generate()
            if generated:
                return {"text": generated, "source": "gemini", "pending": False}
            return {"text": prior_text or fallback, "source": "fallback", "pending": False}

        job_key = (kind, device_id, fingerprint)
        with self._lock:
            if job_key in self._inflight:
                return {"text": prior_text or fallback, "source": "gemini" if prior_text else "fallback", "pending": True}
            self._inflight.add(job_key)

        def _worker() -> None:
            try:
                _generate()
            finally:
                with self._lock:
                    self._inflight.discard(job_key)

        threading.Thread(target=_worker, name=f"ai-{kind}", daemon=True).start()
        return {"text": prior_text or fallback, "source": "gemini" if prior_text else "fallback", "pending": True}

    def get_weekly_insight(self, device_id: str, days: list[dict] | None, state: dict | None,
                           fallback_tip: str, *, async_refresh: bool = True) -> dict[str, Any]:
        today = _today_str(self._clock(), self._timezone)
        stats = _summarize(days, state)
        fp = (
            f"{today}|{stats['active_days']}|{stats['books']}|{stats['games']}|"
            f"{stats['cares']}|{stats['levels_cleared']}|{stats['eng_learned']}|{stats['eng_mastered']}"
        )
        system = "你是温柔务实的幼儿早教顾问，只输出一段纯中文自然话语，不要使用列表、星号或任何Markdown符号。"
        prompt = (
            f"请给家长写一段本周成长点评与下周客厅陪读建议（95字以内）。"
            f"近7天活跃{stats['active_days']}天，共读绘本{stats['books']}本，玩游戏{stats['games']}次，"
            f"照顾互动{stats['cares']}次；累计思维课通关{stats['levels_cleared']}关"
            f"（{stats['thinking_stars']}颗星），英语已学{stats['eng_learned']}词（掌握{stats['eng_mastered']}词）。"
        )
        return self._get_or_schedule("weekly", device_id, fp, system, prompt, fallback_tip,
                                     MAX_INSIGHT_CHARS, async_refresh=async_refresh)

    def get_bedtime_diary(self, device_id: str, days: list[dict] | None, state: dict | None,
                          *, async_refresh: bool = True) -> dict[str, Any]:
        today = _today_str(self._clock(), self._timezone)
        stats = _summarize(days, state)
        fp = (
            f"{today}|{stats['today_books']}|{stats['today_games']}|"
            f"{stats['today_cares']}|{stats['levels_cleared']}|{stats['eng_learned']}"
        )
        system = "你是住在墨水屏里温柔可爱的小橘猫「团团」，用哄3岁小朋友的语气写睡前小日记，不要Markdown或特殊符号。"
        prompt = (
            f"请写一段今晚睡前的团团小日记（60字以内）。"
            f"今天读了{stats['today_books']}本书、玩了{stats['today_games']}次游戏、照顾互动{stats['today_cares']}次，"
            f"累计思维课{stats['levels_cleared']}关、英语{stats['eng_learned']}词。"
        )
        return self._get_or_schedule("diary", device_id, fp, system, prompt, _fallback_diary(stats),
                                     MAX_DIARY_CHARS, async_refresh=async_refresh)
