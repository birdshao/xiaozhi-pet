"""V31 Phase 3: Adaptive 10-Minute Daily Learning Plan (Dual-Screen Sync).

Synthesizes one daily cached 3-step learning plan per local calendar day using
``gemini-4-neon`` informed by:
- Canonical pet growth state & parent TV policy (focus mode & pace)
- Weak English spaced-repetition mastery words (score < 75)
- Ready shared books in ``BookPipeline`` (including AI picture books)
- Dual-layer L1 long-term memory cards (interests, habits, parent notes)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone as dt_timezone
import json
import logging
from pathlib import Path
import threading
import time
from typing import Any, Callable

from . import chat_rules

log = logging.getLogger("pet_learning.adaptive_plan")

ALLOWED_STEP_ACTIONS = frozenset({
    "OpenBookShelf", "OpenTreasureHunt", "OpenFlashcards",
    "OpenLogicMath", "OpenSportHub", "OpenMagicDraw", "OpenRhythmBand",
})


def _local_day_ymd(epoch_s: float, tz_name: str) -> str:
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(tz_name)
    except Exception:
        tz = dt_timezone(timedelta(hours=8))
    return datetime.fromtimestamp(epoch_s, tz).strftime("%Y-%m-%d")


def _clean_text(raw: Any, fallback: str, max_chars: int) -> str:
    txt = str(raw or "").strip()[:max_chars]
    if not txt:
        return fallback
    cleaned, _ = chat_rules.check_output(txt, truncated=False)
    return cleaned or fallback


def _fallback_plan(
    day_ymd: str,
    weak_words: list[str],
    books: list[dict[str, Any]],
    focus: str,
) -> dict[str, Any]:
    book_title = str((books[0].get("title") if books else "") or "最喜欢的绘本")[:20]
    weak_en = weak_words[0] if weak_words else "apple"
    step3_action = {
        "math": ("OpenLogicMath", "逻辑数感小闯关", "玩 3 道趣味比大小或加减小游戏", "数感闯关"),
        "sport": ("OpenSportHub", "活力体感小运动", "跟着团团做 3 分钟伸展跳跃", "去运动"),
        "habit": ("OpenMagicDraw", "好习惯绘画时间", "画一把小牙刷或彩虹奖励自己", "去画画"),
    }.get(focus, ("OpenRhythmBand", "音乐节拍小游戏", "拍拍手完成 1 首轻快童谣", "音乐屋"))
    return {
        "date": day_ymd,
        "source": "fallback",
        "headline": "今日 10 分钟快乐共读与探索",
        "voice_summary": f"今天先翻《{book_title}》，再玩实物寻宝找 {weak_en}，最后开心做个小游戏吧！",
        "parent_tip": "每完成一步记得具体夸夸观察力，晚上可以直接把绘本交给床头墨水屏温习。",
        "board_handoff_hint": f"睡前可在床头墨水屏重听《{book_title}》",
        "total_minutes": 10,
        "steps": [
            {
                "slot": "第1步",
                "title": f"共读《{book_title}》",
                "detail": "翻看 2 到 3 页并聊聊图画里的小秘密",
                "minutes": 4,
                "tv_action": "OpenBookShelf",
                "target_en": "",
                "voice_cmd": "打开绘本馆",
            },
            {
                "slot": "第2步",
                "title": f"实物寻宝（{weak_en}）",
                "detail": "在客厅找找相关小物品拍给团团认一认",
                "minutes": 3,
                "tv_action": "OpenTreasureHunt",
                "target_en": weak_en,
                "voice_cmd": "去寻宝",
            },
            {
                "slot": "第3步",
                "title": step3_action[1],
                "detail": step3_action[2],
                "minutes": 3,
                "tv_action": step3_action[0],
                "target_en": "",
                "voice_cmd": step3_action[3],
            },
        ],
    }


class AdaptiveDailyPlanner:
    """Thread-safe daily-cached adaptive learning plan generator."""

    def __init__(
        self,
        plan_dir: str | Path,
        hub: Any,
        book_pipeline: Any,
        memory_store: Any,
        router_getter: Callable[[], Any],
        *,
        timezone: str = "Asia/Shanghai",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.plan_dir = Path(plan_dir).resolve()
        self.plan_dir.mkdir(parents=True, exist_ok=True)
        self.hub = hub
        self.book_pipeline = book_pipeline
        self.memory_store = memory_store
        self._router_getter = router_getter
        self.timezone = timezone
        self._clock = clock
        self._lock = threading.Lock()
        self._inflight_days: set[str] = set()

    def _router(self) -> Any:
        try:
            return self._router_getter()
        except Exception:  # noqa: BLE001
            return None

    def _cache_file(self, day_ymd: str) -> Path:
        return self.plan_dir / f"plan_{day_ymd}.json"

    def _read_cache(self, day_ymd: str) -> dict[str, Any] | None:
        fp = self._cache_file(day_ymd)
        if not fp.is_file():
            return None
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) and data.get("date") == day_ymd else None
        except (OSError, ValueError):
            return None

    def _write_cache(self, day_ymd: str, data: dict[str, Any]) -> None:
        fp = self._cache_file(day_ymd)
        tmp = fp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(fp)

    def get_or_build_plan(self, *, force_refresh: bool = False) -> dict[str, Any]:
        day_ymd = _local_day_ymd(float(self._clock()), self.timezone)
        with self._lock:
            if not force_refresh:
                cached = self._read_cache(day_ymd)
                if cached is not None:
                    return cached

        state = self.hub.get_state() if self.hub is not None else {}
        policy = self.hub.get_tv_policy() if self.hub is not None else {}
        focus = str(policy.get("ai_focus_mode") or "balanced")
        pace = str(policy.get("daily_plan_pace") or "standard")
        books: list[dict[str, Any]] = []
        if self.book_pipeline is not None:
            try:
                books = self.book_pipeline.list_index(limit=12, ready_only=True)
            except Exception:  # noqa: BLE001
                books = []
        weak_words: list[str] = []
        if self.hub is not None:
            try:
                mastery = self.hub.list_mastery(domain="english")
                weak_words = [
                    str(m.get("card_id"))
                    for m in sorted(mastery, key=lambda x: int(x.get("mastery_score") or 0))
                    if int(m.get("mastery_score") or 0) < 75
                ][:6]
            except Exception:  # noqa: BLE001
                weak_words = []
        mem_cards: list[dict[str, Any]] = []
        if self.memory_store is not None:
            try:
                mem_cards = self.memory_store.list_cards(limit=10)
            except Exception:  # noqa: BLE001
                mem_cards = []

        fb = _fallback_plan(day_ymd, weak_words, books, focus)
        router = self._router()
        if router is None or not getattr(router, "configured", False):
            with self._lock:
                self._write_cache(day_ymd, fb)
            return fb

        mem_txt = "；".join(f"[{c.get('category_label')}]{c.get('content')}" for c in mem_cards[:8]) or "暂无"
        book_txt = "、".join(str(b.get("title") or b.get("book_id"))[:20] for b in books[:6]) or "暂无"
        weak_txt = "、".join(weak_words) or "暂无"
        sys_prompt = (
            "你是家庭儿童早教顾问团团。请为3到6岁宝宝设计今天的「10分钟双屏自适应领学计划」。"
            "只输出严格JSON（不要解释或代码块）："
            '{"headline":"不超过24字","voice_summary":"不超过55字",'
            '"parent_tip":"不超过65字","board_handoff_hint":"不超过45字","total_minutes":10,'
            '"steps":[{"slot":"第1步","title":"标题","detail":"具体引导语","minutes":4,'
            '"tv_action":"OpenBookShelf|OpenTreasureHunt|OpenFlashcards|OpenLogicMath|OpenSportHub|OpenMagicDraw|OpenRhythmBand",'
            '"target_en":"可选英文词","voice_cmd":"短语音指令"}]}。'
            "steps 必须恰好3步，总时长8到12分钟。绝不使用Markdown、表情符号、网址或电话。"
        )
        usr = (
            f"日期：{day_ymd}；家长侧重：{focus}；节奏：{pace}；"
            f"累计星星：{state.get('total_stars', 0)}；读完绘本：{state.get('books_finished', 0)}本；"
            f"薄弱英语词：{weak_txt}；共享书架：{book_txt}；长期记忆：{mem_txt}。"
        )
        parsed = router.generate_json(sys_prompt, usr, timeout=18.0, bucket="neon")
        if not isinstance(parsed, dict) or not isinstance(parsed.get("steps"), list) or not parsed["steps"]:
            with self._lock:
                self._write_cache(day_ymd, fb)
            return fb

        clean_steps: list[dict[str, Any]] = []
        for idx in range(3):
            raw_s = parsed["steps"][idx] if idx < len(parsed["steps"]) and isinstance(parsed["steps"][idx], dict) else {}
            fb_s = fb["steps"][idx]
            act = str(raw_s.get("tv_action") or fb_s["tv_action"]).strip()
            if act not in ALLOWED_STEP_ACTIONS:
                act = fb_s["tv_action"]
            try:
                mins = max(2, min(6, int(raw_s.get("minutes") or fb_s["minutes"])))
            except (TypeError, ValueError):
                mins = fb_s["minutes"]
            clean_steps.append({
                "slot": f"第{idx + 1}步",
                "title": _clean_text(raw_s.get("title"), fb_s["title"], 26),
                "detail": _clean_text(raw_s.get("detail"), fb_s["detail"], 56),
                "minutes": mins,
                "tv_action": act,
                "target_en": str(raw_s.get("target_en") or "")[:24],
                "voice_cmd": _clean_text(raw_s.get("voice_cmd"), fb_s["voice_cmd"], 18),
            })

        total_min = sum(s["minutes"] for s in clean_steps)
        result = {
            "date": day_ymd,
            "source": "neon",
            "headline": _clean_text(parsed.get("headline"), fb["headline"], 28),
            "voice_summary": _clean_text(parsed.get("voice_summary"), fb["voice_summary"], 68),
            "parent_tip": _clean_text(parsed.get("parent_tip"), fb["parent_tip"], 75),
            "board_handoff_hint": _clean_text(parsed.get("board_handoff_hint"), fb["board_handoff_hint"], 52),
            "total_minutes": total_min,
            "steps": clean_steps,
        }
        with self._lock:
            self._write_cache(day_ymd, result)
        return result

    def get_cached_or_schedule_plan(self) -> dict[str, Any]:
        """Non-blocking read for parent panel: returns today's cache or instant fallback + async refresh."""
        day_ymd = _local_day_ymd(float(self._clock()), self.timezone)
        with self._lock:
            cached = self._read_cache(day_ymd)
            if cached is not None:
                return cached
            should_spawn = day_ymd not in self._inflight_days
            if should_spawn:
                self._inflight_days.add(day_ymd)

        if should_spawn:
            def _worker() -> None:
                try:
                    self.get_or_build_plan(force_refresh=True)
                except Exception as err:  # noqa: BLE001 - never crash background refresh
                    log.warning("adaptive_plan_async error=%s", type(err).__name__)
                finally:
                    with self._lock:
                        self._inflight_days.discard(day_ymd)

            threading.Thread(target=_worker, name=f"plan-{day_ymd}", daemon=True).start()

        policy = self.hub.get_tv_policy() if self.hub is not None else {}
        focus = str(policy.get("ai_focus_mode") or "balanced")
        books: list[dict[str, Any]] = []
        if self.book_pipeline is not None:
            try:
                books = self.book_pipeline.list_index(limit=6, ready_only=True)
            except Exception:  # noqa: BLE001
                books = []
        fb = _fallback_plan(day_ymd, [], books, focus)
        fb["pending_refresh"] = True
        return fb
