"""V31 Phase 1: High-Autonomy Cross-Terminal Agent Brain & Parent NL Control.

Uses native Gemini ``functionDeclarations`` on ``gemini-4-hydrogen`` to chain
real cross-terminal tools (TV navigation, book handoff to the 5.65" e-paper
board, pet care actions, eye-care audio-only transition, bedtime handoff & TV
sleep, long-term memory writing, and clamped TV policy updates).

Also provides:
- Autonomous guardian ticks (auto audio-only when TV eye-care limit is hit,
  auto bedtime handoff & TV sleep inside quiet hours).
- Parent natural-language direct control powered by ``gemini-4-neon`` (with a
  deterministic Chinese rule fallback when offline), complete with SQLite audit
  snapshots and one-click rollback.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone as dt_timezone
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable
import uuid

from . import chat_rules
from .db import connect, migrate

log = logging.getLogger("pet_learning.agent_brain")

ALLOWED_TV_ACTIONS = frozenset({
    "OpenMagicDraw", "OpenSportHub", "OpenBookShelf", "OpenRhythmBand",
    "OpenLogicMath", "OpenFlashcards", "OpenBedtimeDiary", "OpenAudioListen",
    "OpenTreasureHunt", "GoTreehouse",
})
ALLOWED_CARE_KINDS = frozenset({"FEED", "BATH", "TICKLE", "LULL"})
ALLOWED_FOCUS_MODES = frozenset({"balanced", "english", "sport", "habit", "math"})
ALLOWED_PACE_MODES = frozenset({"gentle", "standard", "challenge"})
_TIME_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

AGENT_FALLBACK_REPLY = "喵～团团听到啦，有什么想一起玩的随时告诉我哦！"
GUARDIAN_COOLDOWN_S = 1800.0

TV_ACTION_CN: dict[str, str] = {
    "OpenMagicDraw": "魔法画板",
    "OpenSportHub": "体感运动",
    "OpenBookShelf": "绘本馆",
    "OpenRhythmBand": "节奏乐队",
    "OpenLogicMath": "数感逻辑",
    "OpenFlashcards": "双语闪卡",
    "OpenBedtimeDiary": "晚安日记",
    "OpenAudioListen": "护眼听故事",
    "OpenTreasureHunt": "实物寻宝",
    "GoTreehouse": "温暖树屋",
}
CARE_ACTION_CN: dict[str, str] = {
    "FEED": "喂团团",
    "BATH": "给团团洗澡",
    "TICKLE": "挠痒痒陪团团玩",
    "LULL": "哄团团睡觉",
}
_REPLY_TO_CHILD_DESC = "对宝宝说的一到两句温柔口头回应（不超过60字），若同时执行多个动作请一并自然提及"

TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "switch_tv_scene",
        "description": "切换客厅大电视的当前模块页面",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "必须是以下之一: OpenMagicDraw, OpenSportHub, OpenBookShelf, OpenRhythmBand, OpenLogicMath, OpenFlashcards, OpenBedtimeDiary, OpenAudioListen, GoTreehouse",
                },
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
            "required": ["action"],
        },
    },
    {
        "name": "handoff_book_to_board",
        "description": "把指定绘本或最近一本绘本推送到5.65寸墨水屏伴读",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "book_query": {"type": "STRING", "description": "书名关键词或book_id，可为空表示最近一本"},
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
        },
    },
    {
        "name": "trigger_pet_care",
        "description": "执行照顾团团的互动动作",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "care_kind": {"type": "STRING", "description": "必须是 FEED, BATH, TICKLE, LULL 之一"},
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
            "required": ["care_kind"],
        },
    },
    {
        "name": "enter_tv_audio_only",
        "description": "让大电视进入护眼黑屏听音频熏听模式",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "reason": {"type": "STRING", "description": "简短原因"},
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
        },
    },
    {
        "name": "sleep_tv_and_handoff_bedtime",
        "description": "睡前把绘本推给床头墨水屏并让大电视进入晚安休眠",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "book_query": {"type": "STRING", "description": "想推的睡前绘本关键词，可为空"},
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
        },
    },
    {
        "name": "remember_fact",
        "description": "仅在孩子明确分享个人真实喜好、刚发生的个人经历或情绪事件（如摔倒膝盖痛、喜欢奥特曼、周末去动物园）时调用；纯粹的科普或好奇提问（如恐龙会不会画画、小熊几点睡觉）严禁调用此工具，直接口头回答即可",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {"type": "STRING", "description": "interest, episode, habit, weakness, curiosity 之一"},
                "content": {"type": "STRING", "description": "不超过40字的中文事实"},
                "pinned": {"type": "BOOLEAN", "description": "是否置顶"},
                "reply_to_child": {
                    "type": "STRING",
                    "description": "必须填写对宝宝说的一到两句温暖口头回应（不超过60字）：如果宝宝难过或受伤要先温柔安抚，如果宝宝提问要正面有趣回答，严禁只说记住了",
                },
            },
            "required": ["category", "content", "reply_to_child"],
        },
    },
    {
        "name": "start_treasure_hunt",
        "description": "在大电视开启摄像头实物寻宝与双语实物闪卡游戏",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
        },
    },
    {
        "name": "update_tv_policy",
        "description": "更新大电视护眼时长、静音作息时间或学习重点策略",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "session_limit_min": {"type": "INTEGER", "description": "单次时长上限(5..120分钟)"},
                "quiet_start": {"type": "STRING", "description": "睡前静音开始 HH:MM"},
                "quiet_end": {"type": "STRING", "description": "次日结束 HH:MM"},
                "ai_focus_mode": {"type": "STRING", "description": "balanced, english, sport, habit, math 之一"},
                "daily_plan_pace": {"type": "STRING", "description": "gentle, standard, challenge 之一"},
                "add_extra_min": {"type": "INTEGER", "description": "临时增加分钟数(0..30)"},
            },
        },
    },
    {
        "name": "cast_to_tv",
        "description": "把5.65寸随身墨水屏当前正在看的绘本、刚画好的画作或今日计划投屏到大电视上继续看",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "target": {"type": "STRING", "description": "book, gallery, daily_plan, home 之一"},
                "book_query": {"type": "STRING", "description": "想投屏的绘本关键词，可为空"},
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
        },
    },
    {
        "name": "start_board_treasure_hunt",
        "description": "在5.65寸随身墨水屏上发起摄像头实物寻宝任务，让宝宝拿着小板子在家里找东西拍照",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "mode": {"type": "STRING", "description": "mixed, color, animal, daily 之一"},
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
        },
    },
    {
        "name": "create_ai_storybook",
        "description": "按宝宝提出的主题当场创作一本带插图和语音的渐进式AI专属绘本，并可推送给双端",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "topic": {"type": "STRING", "description": "绘本主题，如：小恐龙坐火箭去月球（2到36字）"},
                "protagonist": {"type": "STRING", "description": "主角名字，默认团团"},
                "auto_push_board": {"type": "BOOLEAN", "description": "生成完是否同步推送到5.65寸墨水屏"},
                "reply_to_child": {"type": "STRING", "description": _REPLY_TO_CHILD_DESC},
            },
            "required": ["topic"],
        },
    },
]


def _local_hhmm(epoch_s: float, tz_name: str) -> tuple[str, str]:
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(tz_name)
    except Exception:
        tz = dt_timezone(timedelta(hours=8))
    dt = datetime.fromtimestamp(epoch_s, tz)
    return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")


def _in_quiet_window(now_hhmm: str, start_hhmm: str, end_hhmm: str) -> bool:
    if not (_TIME_HHMM_RE.fullmatch(start_hhmm) and _TIME_HHMM_RE.fullmatch(end_hhmm)):
        return False
    if start_hhmm == end_hhmm:
        return False
    if start_hhmm < end_hhmm:
        return start_hhmm <= now_hhmm < end_hhmm
    # Overnight window such as 20:30 -> 07:00
    return now_hhmm >= start_hhmm or now_hhmm < end_hhmm


def _clamp_policy_patch(raw: dict[str, Any]) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    lim = raw.get("session_limit_min", raw.get("daily_limit_min"))
    if lim is not None:
        try:
            patch["session_limit_min"] = max(5, min(120, int(lim)))
        except (TypeError, ValueError):
            pass
    extra = raw.get("add_extra_min")
    if extra is not None:
        try:
            ev = int(extra)
            if ev > 0:
                patch["add_extra_min"] = min(30, ev)
        except (TypeError, ValueError):
            pass
    qs = str(raw.get("quiet_start") or "").strip()
    if qs and _TIME_HHMM_RE.fullmatch(qs):
        patch["quiet_start"] = qs
    qe = str(raw.get("quiet_end") or "").strip()
    if qe and _TIME_HHMM_RE.fullmatch(qe):
        patch["quiet_end"] = qe
    focus = str(raw.get("ai_focus_mode") or "").strip().lower()
    if focus in ALLOWED_FOCUS_MODES:
        patch["ai_focus_mode"] = focus
    pace = str(raw.get("daily_plan_pace") or "").strip().lower()
    if pace in ALLOWED_PACE_MODES:
        patch["daily_plan_pace"] = pace
    if isinstance(raw.get("eye_care_enabled"), bool):
        patch["eye_care_enabled"] = raw["eye_care_enabled"]
    return patch


def _normalize_chinese_time_words(text: str) -> str:
    """Normalize common spoken Chinese time/duration expressions for offline fallback."""
    replacements = (
        ("半个小时", "30分钟"),
        ("半小时", "30分钟"),
        ("一个小时", "60分钟"),
        ("一小时", "60分钟"),
        ("两个小时", "120分钟"),
        ("两小时", "120分钟"),
        ("二小时", "120分钟"),
        ("八点半", "20:30"),
        ("九点半", "21:30"),
        ("七点半", "19:30"),
        ("十点半", "22:30"),
        ("八点", "20:00"),
        ("九点", "21:00"),
        ("七点", "19:00"),
        ("十点", "22:00"),
    )
    out = text
    for src, dst in replacements:
        out = out.replace(src, dst)
    return out


def _fallback_parse_parent_nl(instruction: str) -> dict[str, Any]:
    text = _normalize_chinese_time_words(instruction.strip())
    patch: dict[str, Any] = {}
    memories: list[dict[str, Any]] = []
    tv_action: dict[str, Any] | None = None

    m_time = re.search(r"(?:每晚|晚上|晚间)?\s*(\d{1,2})\s*[点:：]\s*(半|\d{1,2})?", text)
    if m_time and any(k in text for k in ("睡", "静音", "晚安", "墨水屏", "休息")):
        hh = max(0, min(23, int(m_time.group(1))))
        mm_raw = m_time.group(2)
        mm = 30 if mm_raw == "半" else (max(0, min(59, int(mm_raw))) if mm_raw else 0)
        patch["quiet_start"] = f"{hh:02d}:{mm:02d}"

    m_lim = re.search(r"(\d{1,3})\s*分钟", text)
    if m_lim and any(k in text for k in ("限", "护眼", "最多", "每次", "看")):
        patch["session_limit_min"] = max(5, min(120, int(m_lim.group(1))))

    if any(k in text for k in ("英语", "单词", "英文")):
        patch["ai_focus_mode"] = "english"
    elif any(k in text for k in ("加法", "减法", "数学", "数感", "算数")):
        patch["ai_focus_mode"] = "math"
    elif any(k in text for k in ("运动", "跳", "跑", "体能")):
        patch["ai_focus_mode"] = "sport"
    elif any(k in text for k in ("刷牙", "习惯", "早睡", "洗手", "收拾")):
        patch["ai_focus_mode"] = "habit"

    if any(k in text for k in ("轻松", "温柔", "慢一点")):
        patch["daily_plan_pace"] = "gentle"
    elif any(k in text for k in ("挑战", "加强", "难一点")):
        patch["daily_plan_pace"] = "challenge"

    for seg in re.split(r"[，,。；;]", text):
        s = seg.strip()
        if any(k in s for k in ("周", "周末", "明天", "后天", "去", "喜欢", "怕", "爱吃", "重点")):
            if len(s) >= 3:
                cat = "habit" if any(k in s for k in ("刷牙", "洗手", "早睡", "收拾")) else "parent_note"
                memories.append({"category": cat, "content": s[:40], "pinned": True})

    if "立刻睡" in text or "马上睡" in text or "现在睡" in text:
        tv_action = {"kind": "bedtime_sleep", "book_query": ""}
    elif "闭眼听" in text or "黑屏听" in text or "只听音频" in text:
        tv_action = {"kind": "enter_audio_only", "reason": "家长指令切换护眼熏听"}

    return {
        "policy_patch": patch,
        "pinned_memories": memories[:3],
        "tv_action": tv_action,
        "summary": "已按规则解析并生效家长指令",
        "source": "rule_fallback",
    }


class CrossTerminalAgent:
    """High-autonomy cross-terminal Agent orchestrator and guardian."""

    def __init__(
        self,
        db_path: str | Path,
        hub: Any,
        book_pipeline: Any,
        memory_store: Any,
        router_getter: Callable[[], Any],
        *,
        progressive_studio_getter: Callable[[], Any] | None = None,
        timezone: str = "Asia/Shanghai",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.db_path = str(db_path)
        self.hub = hub
        self.book_pipeline = book_pipeline
        self.memory_store = memory_store
        self._router_getter = router_getter
        self._progressive_studio_getter = progressive_studio_getter
        self.timezone = timezone
        self._clock = clock
        self._cooldown_lock = threading.Lock()
        self._last_auto_ts: dict[str, float] = {}
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        migrate(self.db_path)

    def _router(self) -> Any:
        try:
            return self._router_getter()
        except Exception:  # noqa: BLE001
            return None

    # -- book lookup ---------------------------------------------------------

    def _resolve_book(self, query: str) -> dict[str, Any] | None:
        if self.book_pipeline is None:
            return None
        try:
            books = self.book_pipeline.list_index(limit=30)
        except Exception:  # noqa: BLE001
            return None
        ready = [b for b in books if b.get("kpb2_status") == "ready"]
        if not ready:
            return None
        q = (query or "").strip().lower()
        if q:
            for b in ready:
                if str(b.get("book_id") or "").lower() == q:
                    return b
            for b in ready:
                title = str(b.get("title") or "").lower()
                if q in title or title in q:
                    return b
            # Character overlap fallback for colloquial names like "月亮绘本" -> "有声月亮晚安"
            q_chars = set(re.sub(r"(绘本|故事|书|那本|这本|吧|的|了|哦)", "", q))
            if q_chars:
                best = max(ready, key=lambda b: len(q_chars & set(str(b.get("title") or "").lower())))
                if len(q_chars & set(str(best.get("title") or "").lower())) >= 1:
                    return best
        return ready[0]

    # -- tool execution ------------------------------------------------------

    def _execute_tool(self, name: str, args: dict[str, Any], *, actor: str = "agent") -> dict[str, Any]:
        now_i = int(self._clock())
        if name == "switch_tv_scene":
            action = str(args.get("action") or "").strip()
            if action not in ALLOWED_TV_ACTIONS:
                return {"tool": name, "ok": False, "reason": "disallowed_action"}
            res = self.hub.dispatch_handoff(actor, "tv-aris780d", "tv_launch", {"action": action})
            return {"tool": name, "ok": True, "action": action, "event_id": res.get("event_id")}

        if name == "handoff_book_to_board":
            query = str(args.get("book_query") or args.get("title") or "").strip()[:48]
            book = self._resolve_book(query)
            if book is None:
                return {"tool": name, "ok": False, "reason": "no_ready_book"}
            bid = str(book["book_id"])
            title = str(book.get("title") or bid)[:40]
            res = self.hub.dispatch_handoff(
                actor,
                "board_565",
                "book",
                {"book_id": bid, "title": title, "page": 1},
            )
            return {"tool": name, "ok": True, "book_id": bid, "title": title, "event_id": res.get("event_id")}

        if name == "trigger_pet_care":
            care = str(args.get("care_kind") or "").strip().upper()
            if care not in ALLOWED_CARE_KINDS:
                return {"tool": name, "ok": False, "reason": "disallowed_care"}
            self.hub.apply_event(actor, f"ag-{uuid.uuid4().hex[:10]}", care, {})
            return {"tool": name, "ok": True, "care_kind": care}

        if name == "enter_tv_audio_only":
            reason = str(args.get("reason") or "护眼休息时间到啦").strip()[:48]
            spoken = "眼睛有点累啦，我们闭上小眼睛，听团团放好听的故事吧！"
            eid = self.hub.broker.publish("agent.action", {
                "action": "enter_audio_only",
                "to": "tv-aris780d",
                "spoken": spoken,
                "reason": reason,
                "at": now_i,
            })
            return {"tool": name, "ok": True, "action": "enter_audio_only", "event_id": eid, "spoken": spoken}

        if name == "sleep_tv_and_handoff_bedtime":
            query = str(args.get("book_query") or "").strip()[:48]
            book = self._resolve_book(query)
            bid = ""
            btitle = "晚安故事时间"
            if book is not None:
                bid = str(book["book_id"])
                btitle = str(book.get("title") or bid)[:40]
                self.hub.dispatch_handoff(
                    actor,
                    "board_565",
                    "book",
                    {"book_id": bid, "title": btitle, "page": 1},
                )
            else:
                self.hub.dispatch_handoff(actor, "board_565", "bedtime", {"title": btitle})
            spoken = f"夜深啦，团团把「{btitle}」送到床头墨水屏了，大电视先呼呼睡觉哦！"
            eid = self.hub.broker.publish("agent.action", {
                "action": "bedtime_sleep",
                "to": "tv-aris780d",
                "spoken": spoken,
                "book_id": bid,
                "title": btitle,
                "at": now_i,
            })
            return {"tool": name, "ok": True, "action": "bedtime_sleep", "book_id": bid, "title": btitle, "event_id": eid}

        if name == "remember_fact":
            cat = str(args.get("category") or "episode").strip().lower()
            content = str(args.get("content") or "").strip()
            pinned = bool(args.get("pinned", False))
            if self.memory_store is None:
                return {"tool": name, "ok": False, "reason": "no_memory_store"}
            try:
                card = self.memory_store.add_card(cat, content, pinned=pinned, source=actor, weight=1.5 if pinned else 1.0)
                return {"tool": name, "ok": True, "card_id": card["id"], "content": card["content"]}
            except ValueError as err:
                return {"tool": name, "ok": False, "reason": str(err)}

        if name == "start_treasure_hunt":
            res = self.hub.dispatch_handoff(actor, "tv-aris780d", "tv_launch", {"action": "OpenTreasureHunt"})
            return {"tool": name, "ok": True, "action": "OpenTreasureHunt", "event_id": res.get("event_id")}

        if name == "update_tv_policy":
            patch = _clamp_policy_patch(args)
            if not patch:
                return {"tool": name, "ok": False, "reason": "empty_patch"}
            updated = self.hub.update_tv_policy(patch)
            return {"tool": name, "ok": True, "patch": patch, "session_limit_min": updated.get("session_limit_min")}

        if name == "cast_to_tv":
            target = str(args.get("target") or "book").strip().lower()
            if target not in ("book", "gallery", "daily_plan", "home"):
                target = "book"
            payload: dict[str, Any] = {"target": target}
            if target == "book":
                book = self._resolve_book(str(args.get("book_query") or ""))
                if book is not None:
                    payload["book_id"] = str(book["book_id"])
                    payload["title"] = str(book.get("title") or book["book_id"])[:40]
            res = self.hub.dispatch_handoff(actor, "tv-aris780d", "board_to_tv", payload)
            return {"tool": name, "ok": True, "target": target, "title": payload.get("title", ""), "event_id": res.get("event_id")}

        if name == "start_board_treasure_hunt":
            mode = str(args.get("mode") or "mixed").strip().lower()
            if mode not in ("mixed", "color", "animal", "daily"):
                mode = "mixed"
            res = self.hub.dispatch_handoff(actor, "board_565", "treasure_hunt", {"mode": mode})
            return {"tool": name, "ok": True, "mode": mode, "event_id": res.get("event_id")}

        if name == "create_ai_storybook":
            topic = str(args.get("topic") or "").strip()[:48]
            if len(topic) < 2:
                return {"tool": name, "ok": False, "reason": "topic_too_short"}
            ps = self._progressive_studio_getter() if callable(self._progressive_studio_getter) else None
            if ps is None:
                return {"tool": name, "ok": False, "reason": "studio_unavailable"}
            protagonist = str(args.get("protagonist") or "团团").strip()[:16] or "团团"
            auto_push = bool(args.get("auto_push_board", True))
            try:
                man = ps.start_book(
                    topic,
                    protagonist=protagonist,
                    page_count=4,
                    source_terminal=actor,
                    auto_push_board=auto_push,
                )
                return {
                    "tool": name,
                    "ok": True,
                    "book_id": man.get("book_id", ""),
                    "title": man.get("title") or topic,
                }
            except Exception as err:  # noqa: BLE001
                return {"tool": name, "ok": False, "reason": str(err)[:40]}

        return {"tool": name, "ok": False, "reason": "unknown_tool"}

    def _synthesize_tool_reply(self, executed: list[dict[str, Any]]) -> str:
        ok_tools = [t for t in executed if t.get("ok")]
        if not ok_tools:
            return AGENT_FALLBACK_REPLY
        has_substantive = any(t.get("tool") != "remember_fact" for t in ok_tools)
        parts: list[str] = []
        seen_names: set[str] = set()
        for t in ok_tools:
            name = str(t.get("tool") or "")
            if name in seen_names:
                continue
            if name == "remember_fact" and has_substantive:
                continue
            seen_names.add(name)
            if name == "trigger_pet_care":
                care_cn = CARE_ACTION_CN.get(str(t.get("care_kind") or "").upper(), "照顾团团")
                parts.append(f"喵呜～谢谢小宝贝{care_cn}")
            elif name == "handoff_book_to_board":
                parts.append(f"已经把《{t.get('title')}》送到床头墨水屏啦")
            elif name == "switch_tv_scene":
                scene_cn = TV_ACTION_CN.get(str(t.get("action") or ""), "新页面")
                parts.append(f"马上帮你打开大电视的{scene_cn}一起玩吧")
            elif name == "start_treasure_hunt":
                parts.append("我们打开大电视一起玩实物寻宝吧")
            elif name == "enter_tv_audio_only":
                parts.append(str(t.get("spoken") or "我们闭上眼睛，听团团讲好听的故事吧").rstrip("！!。"))
            elif name == "sleep_tv_and_handoff_bedtime":
                parts.append(f"晚安啦，团团把《{t.get('title')}》送到床头墨水屏，大电视先休息咯")
            elif name == "remember_fact":
                parts.append("团团已经温柔地记住啦，随时陪着你哦")
            elif name == "cast_to_tv":
                t_title = str(t.get("title") or "")
                parts.append(f"已经把《{t_title}》投到大电视啦" if t_title else "已经帮你投到客厅大电视啦")
            elif name == "start_board_treasure_hunt":
                parts.append("小板子寻宝任务开始啦，快拿起来拍一拍吧")
            elif name == "create_ai_storybook":
                parts.append(f"团团正在给你画专属绘本《{t.get('title') or '新故事'}》，马上就能看啦")
            else:
                parts.append("团团已经帮你想好并安排妥当啦")
        if not parts:
            return AGENT_FALLBACK_REPLY
        joined = "，".join(parts)
        return joined if joined.endswith(("！", "!", "。", "？", "?", "～")) else f"{joined}！"

    # -- child multi-tool turn -----------------------------------------------

    def run_child_turn(
        self,
        terminal_id: str,
        text: str,
        *,
        speaker_name: str = "",
        emotion: str = "",
    ) -> dict[str, Any]:
        utterance = str(text or "").strip()[:240]
        if not utterance:
            raise ValueError("EMPTY_QUESTION")
        if chat_rules.check_input(utterance):
            return {
                "ok": True,
                "reply": "我们换个更安全好玩的话题吧！",
                "executed_tools": [],
                "source": "guard",
            }
        state = self.hub.get_state()
        child = (speaker_name or state.get("child_name") or "宝宝")[:16]
        mem_ctx = self.memory_store.format_prompt_context(utterance) if self.memory_store is not None else ""
        books_hint = ""
        if self.book_pipeline is not None:
            try:
                ready = [b.get("title") or b.get("book_id") for b in self.book_pipeline.list_index(limit=10) if b.get("kpb2_status") == "ready"]
                if ready:
                    books_hint = "当前共享绘本：" + "、".join(str(x)[:20] for x in ready[:8])
            except Exception:  # noqa: BLE001
                pass
        emo_hint = f"孩子语气偏「{emotion[:16]}」。" if emotion else ""
        sys_parts = [
            f"你是同时住在客厅大电视和随身5.65寸墨水屏里的小橘猫「团团」，正在陪伴{child}。{emo_hint}",
            f"当前进度：星星{state.get('total_stars', 0)}，读完{state.get('books_finished', 0)}本绘本，游戏{state.get('games_completed', 0)}次。",
            "如果孩子想切页面、把绘本推给墨水屏、照顾团团、听音频、睡前休眠或明确分享个人喜好/经历，请调用合适工具并同时给出温柔简短的口头回应。",
            "防误触发规则：如果孩子只是好奇提问或闲聊（如恐龙会不会画画、小熊几点睡觉），请直接温柔有趣地回答，不要调用切换页面、睡前休眠或记住事实工具。",
            "共情规则：只要孩子表达伤心、疼痛或委屈，必须先温柔抱抱安抚情绪，绝不能机械回复记住了。调用任何工具时务必在正文或 reply_to_child 字段写出完整温柔口头回应。",
            "口头回应要求：最多两句话、不超过65个汉字，绝不使用Markdown、列表、表情符号、网址或电话，不询问真实住址或学校。",
        ]
        if books_hint:
            sys_parts.append(books_hint)
        if mem_ctx:
            sys_parts.append(mem_ctx)
        system = "\n".join(sys_parts)

        router = self._router()
        if router is None or not getattr(router, "configured", False):
            return {"ok": False, "reply": AGENT_FALLBACK_REPLY, "executed_tools": [], "source": "unconfigured"}

        res = router.generate_with_tools(system, utterance, TOOL_DECLARATIONS, timeout=10.0, bucket="agent")
        if not res.get("ok"):
            return {
                "ok": False,
                "reply": AGENT_FALLBACK_REPLY,
                "executed_tools": [],
                "source": str(res.get("reason") or "fallback"),
            }

        executed: list[dict[str, Any]] = []
        tool_replies: list[str] = []
        seen_calls: set[tuple[str, str]] = set()
        handoff_book_done = False
        for fc in res.get("function_calls") or []:
            if len(executed) >= 3:
                break
            fc_name = str(fc.get("name") or "")
            fc_args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
            r_child = str(fc_args.get("reply_to_child") or "").strip()
            if r_child:
                tool_replies.append(r_child)
            dedup_args = {k: v for k, v in fc_args.items() if k != "reply_to_child"}
            dedup_key = (fc_name, json.dumps(dedup_args, sort_keys=True, ensure_ascii=False))
            if dedup_key in seen_calls:
                continue
            if fc_name == "handoff_book_to_board":
                if handoff_book_done:
                    continue
                handoff_book_done = True
            seen_calls.add(dedup_key)
            executed.append(self._execute_tool(fc_name, dedup_args, actor="agent"))

        raw_reply = str(res.get("text") or "").strip()
        cleaned: str | None = None
        if raw_reply:
            cleaned, _ = chat_rules.check_output(raw_reply, truncated=False)
        if not cleaned:
            for tr in tool_replies:
                cand, _ = chat_rules.check_output(tr, truncated=False)
                if cand:
                    cleaned = cand
                    break
        final_reply = cleaned or (self._synthesize_tool_reply(executed) if executed else AGENT_FALLBACK_REPLY)

        if self.memory_store is not None:
            tool_note = f"（动作：{','.join(t['tool'] for t in executed if t.get('ok'))}）" if any(t.get("ok") for t in executed) else ""
            self.memory_store.record_episode_async(
                terminal_id,
                "agent",
                f"说「{utterance[:32]}」→ 团团「{final_reply[:40]}」{tool_note}",
            )

        return {
            "ok": True,
            "reply": final_reply,
            "executed_tools": executed,
            "model": res.get("model"),
            "source": "ct108_agent",
        }

    # -- high-autonomy guardian ----------------------------------------------

    def _cooldown_ok(self, key: str, now_s: float) -> bool:
        with self._cooldown_lock:
            last = self._last_auto_ts.get(key, 0.0)
            if now_s - last < GUARDIAN_COOLDOWN_S:
                return False
            self._last_auto_ts[key] = now_s
            return True

    def evaluate_autonomy_tick(self, now_ts: float | None = None) -> list[dict[str, Any]]:
        now_s = float(self._clock()) if now_ts is None else float(now_ts)
        pres = self.hub.get_presence()
        if not pres.get("tv_foreground"):
            return []
        policy = self.hub.get_tv_policy()
        day_ymd, hhmm = _local_hhmm(now_s, self.timezone)
        actions_taken: list[dict[str, Any]] = []

        # 1. Bedtime auto wind-down inside quiet window
        q_start = str(policy.get("quiet_start") or "")
        q_end = str(policy.get("quiet_end") or "")
        if _in_quiet_window(hhmm, q_start, q_end):
            if self._cooldown_ok(f"bedtime:{day_ymd}", now_s):
                res = self._execute_tool("sleep_tv_and_handoff_bedtime", {"book_query": ""}, actor="guardian")
                actions_taken.append({"rule": "bedtime_quiet", **res})
            return actions_taken

        # 2. Eye-care auto transition to audio-only when foreground session reaches limit
        if policy.get("eye_care_enabled", True):
            limit_total = int(policy.get("session_limit_min") or 20) + int(policy.get("extra_granted_min") or 0)
            tv_info = next(
                (v for k, v in (pres.get("terminals") or {}).items() if k.startswith("tv")),
                {},
            )
            sess_min = int(tv_info.get("session_minutes") or 0)
            scene = str(tv_info.get("scene") or "")
            if sess_min >= limit_total and "AudioListen" not in scene and "Bedtime" not in scene:
                if self._cooldown_ok(f"eyecare:{day_ymd}", now_s):
                    res = self._execute_tool(
                        "enter_tv_audio_only",
                        {"reason": f"连续观看{sess_min}分钟已达护眼上限"},
                        actor="guardian",
                    )
                    actions_taken.append({"rule": "eye_care_limit", "session_minutes": sess_min, **res})
        return actions_taken

    def start_background_guardian(self, interval_s: float = 60.0) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.wait(interval_s):
                try:
                    taken = self.evaluate_autonomy_tick()
                    if taken:
                        log.info("guardian_actions count=%d", len(taken))
                except Exception as err:  # noqa: BLE001
                    log.warning("guardian_tick error=%s", type(err).__name__)

        self._thread = threading.Thread(target=_loop, name="agent-guardian", daemon=True)
        self._thread.start()

    def stop_background_guardian(self) -> None:
        self._stop_event.set()

    # -- parent natural-language direct control & rollback -------------------

    def apply_parent_nl(self, instruction: str) -> dict[str, Any]:
        clean = str(instruction or "").strip()[:300]
        if not clean:
            raise ValueError("EMPTY_INSTRUCTION")

        parsed: dict[str, Any] | None = None
        router = self._router()
        if router is not None and getattr(router, "configured", False):
            sys_prompt = (
                "你是家庭儿童早教系统团团的家长指令解析器。请把家长的一句话指令解析为严格JSON（不要解释或代码块）："
                '{"policy_patch":{"session_limit_min":null,"quiet_start":"","quiet_end":"","ai_focus_mode":"","daily_plan_pace":"","eye_care_enabled":null},'
                '"pinned_memories":[{"category":"habit|interest|parent_note|weakness","content":"不超过40字的中文备忘","pinned":true}],'
                '"tv_action":null,"summary":"一句话中文总结已生效的内容"}。'
                "其中 ai_focus_mode 只能是 balanced/english/sport/habit/math/空；daily_plan_pace 只能是 gentle/standard/challenge/空；"
                "tv_action 若需要立刻执行则填 {\"kind\":\"bedtime_sleep|enter_audio_only|tv_launch\",\"action\":\"\",\"book_query\":\"\"}，否则 null。"
                "去重约束：已在 policy_patch 中设置好的时长、作息、学习重点或节奏，不要重复写入 pinned_memories；pinned_memories 只记录具体行程、兴趣或生活习惯备忘（如周六去科技馆看火箭、提醒饭前洗手）。"
                "严禁突破儿童安全或把单次时长设为超过120分钟。"
            )
            ai_res = router.generate_json(sys_prompt, clean, timeout=12.0, bucket="neon")
            if isinstance(ai_res, dict):
                parsed = ai_res
                parsed["source"] = "neon"
            else:
                fast_res = router.generate_json(sys_prompt, clean, model=router.fast_model, timeout=8.0, bucket="agent")
                if isinstance(fast_res, dict):
                    parsed = fast_res
                    parsed["source"] = "hydrogen_fallback"

        if parsed is None:
            parsed = _fallback_parse_parent_nl(clean)

        before_policy = self.hub.get_tv_policy()
        raw_patch = parsed.get("policy_patch") if isinstance(parsed.get("policy_patch"), dict) else {}
        policy_patch = _clamp_policy_patch(raw_patch)
        applied_parts: list[str] = []
        rollback_data: dict[str, Any] = {
            "before_policy": {
                "session_limit_min": before_policy.get("session_limit_min", 20),
                "quiet_start": before_policy.get("quiet_start", "20:30"),
                "quiet_end": before_policy.get("quiet_end", "07:00"),
                "eye_care_enabled": bool(before_policy.get("eye_care_enabled", True)),
                "ai_focus_mode": before_policy.get("ai_focus_mode", "balanced"),
                "daily_plan_pace": before_policy.get("daily_plan_pace", "standard"),
            },
            "card_ids": [],
        }

        if policy_patch:
            self.hub.update_tv_policy(policy_patch)
            if "session_limit_min" in policy_patch:
                applied_parts.append(f"单次时长 {policy_patch['session_limit_min']} 分钟")
            if "quiet_start" in policy_patch:
                applied_parts.append(f"睡前静音 {policy_patch['quiet_start']}")
            if "ai_focus_mode" in policy_patch:
                applied_parts.append(f"重点模式 {policy_patch['ai_focus_mode']}")
            if "daily_plan_pace" in policy_patch:
                applied_parts.append(f"节奏 {policy_patch['daily_plan_pace']}")

        created_cards: list[dict[str, Any]] = []
        raw_mems = parsed.get("pinned_memories") if isinstance(parsed.get("pinned_memories"), list) else []
        if self.memory_store is not None:
            for item in raw_mems[:4]:
                if not isinstance(item, dict):
                    continue
                content = str(item.get("content") or "").strip()
                if not content:
                    continue
                cat = str(item.get("category") or "parent_note").strip().lower()
                try:
                    card = self.memory_store.add_card(
                        cat,
                        content,
                        pinned=bool(item.get("pinned", True)),
                        source="parent_nl",
                        weight=2.0,
                    )
                    created_cards.append(card)
                    rollback_data["card_ids"].append(card["id"])
                except ValueError:
                    continue
        if created_cards:
            applied_parts.append(f"新增置顶记忆 {len(created_cards)} 条")

        tv_action_res: dict[str, Any] | None = None
        tv_action = parsed.get("tv_action")
        if isinstance(tv_action, dict):
            kind = str(tv_action.get("kind") or "").strip()
            if kind == "bedtime_sleep":
                tv_action_res = self._execute_tool("sleep_tv_and_handoff_bedtime", {"book_query": tv_action.get("book_query") or ""}, actor="parent_nl")
                applied_parts.append("已触发睡前接力")
            elif kind == "enter_audio_only":
                tv_action_res = self._execute_tool("enter_tv_audio_only", {"reason": "家长指令"}, actor="parent_nl")
                applied_parts.append("已切换护眼听音频")
            elif kind == "tv_launch":
                tv_action_res = self._execute_tool("switch_tv_scene", {"action": tv_action.get("action") or ""}, actor="parent_nl")
                if tv_action_res.get("ok"):
                    applied_parts.append(f"电视跳转 {tv_action_res.get('action')}")

        summary = str(parsed.get("summary") or "").strip()[:120]
        if applied_parts:
            summary = "；".join(applied_parts)
        elif not summary:
            summary = "已记录家长指令"

        audit_id = f"nl_{uuid.uuid4().hex[:10]}"
        now_i = int(self._clock())
        with connect(self.db_path) as db:
            db.execute(
                "INSERT INTO parent_nl_audit(id, instruction, parsed_json, applied_summary, rollback_json, rolled_back, created_at) "
                "VALUES(?, ?, ?, ?, ?, 0, ?)",
                (
                    audit_id,
                    clean,
                    json.dumps(parsed, ensure_ascii=False),
                    summary,
                    json.dumps(rollback_data, ensure_ascii=False),
                    now_i,
                ),
            )
        return {
            "ok": True,
            "audit_id": audit_id,
            "instruction": clean,
            "summary": summary,
            "policy_patch": policy_patch,
            "cards": created_cards,
            "tv_action": tv_action_res,
            "source": str(parsed.get("source") or "neon"),
        }

    def rollback_parent_nl(self, audit_id: str) -> dict[str, Any] | None:
        aid = str(audit_id or "").strip()
        if not aid:
            return None
        with connect(self.db_path) as db:
            row = db.execute("SELECT * FROM parent_nl_audit WHERE id=?", (aid,)).fetchone()
            if row is None:
                return None
            if int(row["rolled_back"]):
                return {"ok": True, "audit_id": aid, "rolled_back": True, "already": True}
            rb = json.loads(row["rollback_json"] or "{}")
            db.execute("UPDATE parent_nl_audit SET rolled_back=1 WHERE id=?", (aid,))
        if isinstance(rb.get("before_policy"), dict):
            self.hub.update_tv_policy(rb["before_policy"])
        if self.memory_store is not None:
            for cid in rb.get("card_ids") or []:
                self.memory_store.delete_card(str(cid))
        return {"ok": True, "audit_id": aid, "rolled_back": True}

    def list_parent_nl_audit(self, limit: int = 10) -> list[dict[str, Any]]:
        lim = max(1, min(50, int(limit)))
        with connect(self.db_path) as db:
            rows = db.execute(
                "SELECT id, instruction, applied_summary, rolled_back, created_at "
                "FROM parent_nl_audit ORDER BY created_at DESC LIMIT ?",
                (lim,),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "instruction": str(r["instruction"]),
                "summary": str(r["applied_summary"]),
                "rolled_back": bool(r["rolled_back"]),
                "created_at": int(r["created_at"]),
            }
            for r in rows
        ]
