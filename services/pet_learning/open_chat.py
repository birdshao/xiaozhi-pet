"""S6 open chat (V5_V6 plan §6.4/§6.5 as revised by ADR-015/016).

Reached only from the voice turn after fixed commands and page Q&A missed, and
only while every gate is open: the code-level gate (policy.OPEN_CHAT_SELECTABLE,
set once the TTS egress audit was done), a configured provider (GLM key) and the
parent's `policies.open_chat`. Then:

    input hard rules -> GLM (persona + minimal summary + current page, tool =
    self_pet_request limited to the parent's subset) -> output hard rules -> TTS

A tool call never speaks model text: it becomes the same signed local_command
the fixed-command matcher produces, with that action's reviewed sentence, and
the guard picks the final sentence from the device's answer (#114). Voice still
writes no memory and grants no reward; the board decides.

Breaker: 3 consecutive model errors within 10 minutes, or 5 output blocks in a
local day, turn open_chat off with a reason and an audit row; only the parent
can turn it back on (which starts the count afresh).
"""
from __future__ import annotations

import inspect
import logging
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import Any, Callable, cast
from zoneinfo import ZoneInfo

from . import chat_rules, commands, persona, policy
from .chat_provider import ProviderError, TOOL_NAME
from .db import connect
from .intent import ACTION_REPLIES, ACTIONS

log = logging.getLogger("pet_learning.open_chat")

# Offered on the panel, in this order. Labels are what the parent sees and what the
# persona lists for the model.
LLM_ACTIONS: dict[str, str] = {
    "OPEN_READER": "讲故事", "PAGE_PREV": "上一页", "PAGE_NEXT": "下一页", "OPEN_GAME": "玩游戏",
    "GO_HOME": "回首页", "PET_FEED": "喂团团（只打开选菜画面）", "PET_GROOM": "梳毛", "PLAY_SONG": "唱歌",
    "START_BRUSH": "刷牙", "START_WASH": "洗手", "SLEEP_REQUEST": "睡觉", "ASK_NEEDS": "看看团团饿不饿",
    "TELL_JOKE": "讲笑话", "OPEN_ENGLISH": "学英语", "OPEN_HANZI": "学识字", "OPEN_POETRY": "读古诗",
    "OPEN_THINKING": "上思维课", "HANDS_FREE_ON": "开启免唤醒直接对话",
    "HANDS_FREE_OFF": "关闭免唤醒直接对话",
    "UI_NEXT": "下一个/下一张/下一首", "UI_PREV": "上一个/上一张/上一首",
    "UI_CONFIRM": "确认/打开/读中文/继续", "UI_BACK": "返回上一级",
    "UI_REPEAT": "再读一遍/重播", "PICK_ONE": "选第一个/左边那个",
    "PICK_TWO": "选第二个/中间那个", "PICK_THREE": "选第三个/右边那个",
    "PICK_FOUR": "选第四个/第四关/第四单元", "PICK_FIVE": "选第五个/第五关/第五单元",
    "PICK_SIX": "选第六个/第六关/第六单元",
    "START_QUIZ": "开始测验", "OPEN_CARE": "照顾团团",
    "PET_BATH": "给团团洗澡", "PET_TICKLE": "挠痒痒",
    "PET_DRESS": "给团团换衣服", "OPEN_ALBUM": "看贴纸册",
    "OPEN_DIARY": "看成长日记", "VOL_UP": "声音调大",
    "VOL_DOWN": "声音调小", "CANCEL_SLEEP": "取消睡觉",
    "STOP_TALK": "先停一下保持安静",
    "OPEN_TODAY": "今日推荐", "OPEN_MOVE": "动一动游戏", "OPEN_SOUND": "听声音游戏",
    "PLAY_GUESS": "听一听谁在叫", "PLAY_GUESS_CAR": "听交通声音",
    "PLAY_GUESS_MUS": "听乐器声音", "PLAY_GUESS_HOM": "听家里声音",
    "OPEN_RHYTHM": "节奏乐队", "OPEN_PARROT": "学说话鹦鹉",
    "PLAY_CANDLE": "吹蜡烛", "PLAY_CLAP": "拍拍手",
    "PLAY_BALL": "滚小球", "PLAY_PEEK": "躲猫猫", "PLAY_MAZE": "走迷宫",
    "PLAY_STATUE": "木头人", "PLAY_TREE": "摇大树", "PLAY_DICE": "摇骰子",
    "PLAY_DAYNIGHT": "白天黑夜",
    "COURSE_COUNT": "思维课数一数", "COURSE_COMPARE": "思维课比多少",
    "COURSE_ADDSUB": "思维课加减法", "COURSE_PATTERN": "思维课找规律",
    "COURSE_SEQ": "思维课排顺序", "COURSE_ODD": "思维课找不同类",
    "COURSE_CLASS": "思维课分一分", "COURSE_SIZE": "思维课排大小",
    "COURSE_SHAPE": "思维课找形状", "COURSE_HALF": "思维课拼一半",
    "COURSE_SHADOW": "思维课找影子", "COURSE_WHERE": "思维课在哪里",
    "COURSE_LR": "思维课辨左右", "COURSE_DIFF": "思维课找不同",
    "COURSE_MEM": "思维课翻翻乐", "COURSE_MEM_SIX": "思维课六牌记忆",
    "COURSE_BABY": "思维课找宝宝", "COURSE_CLOCK": "思维课认时钟",
    "COURSE_WEATH": "思维课看天气", "COURSE_EMOT": "思维课猜心情",
    "COURSE_SAFE": "思维课讲安全", "COURSE_QUIZ": "思维课综合挑战",
    "ENG_ANIMALS": "动物英语", "ENG_FRUITS": "水果英语", "ENG_FOOD": "食物英语",
    "ENG_VEHICLES": "交通英语", "ENG_BODY": "身体英语", "ENG_CLOTHES": "衣服英语",
    "ENG_DAILY": "日常英语", "ENG_NATURE": "自然英语", "ENG_COLORS": "颜色英语",
    "ENG_NUMBERS": "数字英语", "ENG_ACTIONS": "动作英语", "ENG_FEELINGS": "情绪英语",
    "ENG_SCHOOL": "学校英语", "ENG_SPORTS": "运动音乐英语", "ENG_FAMILY": "家庭人物英语",
}
DEFAULT_LLM_ACTIONS = policy.DEFAULT_LLM_ACTIONS
parse_actions = policy.parse_actions
assert tuple(LLM_ACTIONS) == policy.LLM_ACTIONS and set(LLM_ACTIONS) <= ACTIONS
assert "SLEEP_REQUEST" not in DEFAULT_LLM_ACTIONS

ERROR_STREAK = 3
ERROR_WINDOW_S = 600
BLOCKS_PER_DAY = 5
OUTCOME_RETENTION_S = 2 * 86400
REASON_ERRORS = "model_errors"
REASON_BLOCKS = "output_blocked"
HISTORY_MAX_TURNS = 4
HISTORY_TTL_S = 180.0
HISTORY_MAX_DEVICES = 256

CHAT_ERROR = "团团现在答不上来，我们可以问问爸爸妈妈。"
BLOCKED = "这个问题我们去问问爸爸妈妈吧。"
PRIVATE_INPUT = "家里的电话和地址，只告诉爸爸妈妈就好。"


def reply(kind: str, tts_text: str, reason: str, action: str | None = None) -> dict[str, Any]:
    return {"kind": kind, "tts_text": tts_text, "action": action, "reason": reason}


def tool_schema(actions: list[str]) -> list[dict[str, Any]]:
    if not actions:
        return []
    meaning = "；".join(f"{a}={LLM_ACTIONS[a]}" for a in actions)
    return [{"type": "function", "function": {
        "name": TOOL_NAME,
        "description": "请团团的屏幕做一个动作。板子会按规则决定做不做，你不要说已经做了。可选动作：" + meaning,
        "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": list(actions)}},
                       "required": ["action"]},
    }}]


class SessionHistory:
    """Short-lived per-device multi-turn context in RAM only: 180 s TTL, never persisted."""

    def __init__(self, clock: Callable[[], float] = time.time,
                 ttl: float = HISTORY_TTL_S, max_turns: int = HISTORY_MAX_TURNS) -> None:
        self._clock, self._ttl, self._max_turns = clock, ttl, max_turns
        self._items: dict[str, tuple[float, list[tuple[str, str]]]] = {}
        self._lock = threading.Lock()

    def get(self, device_id: str) -> tuple[tuple[str, str], ...]:
        with self._lock:
            entry = self._items.get(device_id)
            if entry is None:
                return ()
            if entry[0] <= self._clock():
                del self._items[device_id]
                return ()
            return tuple(entry[1])

    def append(self, device_id: str, user_text: str, assistant_text: str) -> None:
        with self._lock:
            now = self._clock()
            self._items = {k: v for k, v in self._items.items() if v[0] > now}
            if len(self._items) >= HISTORY_MAX_DEVICES and device_id not in self._items:
                self._items.pop(min(self._items, key=lambda k: self._items[k][0]))
            turns = list(self._items[device_id][1]) if device_id in self._items else []
            turns.append((user_text, assistant_text))
            self._items[device_id] = (now + self._ttl, turns[-self._max_turns:])

    def clear(self, device_id: str) -> None:
        with self._lock:
            self._items.pop(device_id, None)


def _supports_explicit_kw(fn: Callable[..., Any], kw: str) -> bool:
    try:
        param = inspect.signature(fn).parameters.get(kw)
    except (ValueError, TypeError):
        return False
    return param is not None and param.kind in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    )


def _supports_history(complete_fn: Callable[..., Any]) -> bool:
    try:
        params = inspect.signature(complete_fn).parameters
    except (ValueError, TypeError):
        return False
    return (
        "history" in params
        or any(p.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
               for p in params.values())
    )


class OpenChat:
    def __init__(self, filename, settings, provider: Callable[[], Any], *,
                 summary: Callable[[str], dict[str, Any]] | None = None,
                 weather_cached: Callable[[], str | None] | None = None,
                 canonical_hub: Any = None,
                 memory_store: Any = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.filename, self.settings, self.clock = filename, settings, clock
        self._provider = provider
        self.summary = summary
        self.weather_cached = weather_cached
        self.canonical_hub = canonical_hub
        self.memory_store = memory_store
        self._history = SessionHistory(clock=lambda: self.clock())

    def clear_session(self, device_id: str) -> None:
        self._history.clear(device_id)
        provider = self.provider
        if provider is not None and callable(getattr(provider, "clear_session", None)):
            provider.clear_session(self._session_key(device_id))

    def _session_key(self, device_id: str) -> str:
        return "tuantuan-main" if self.canonical_hub is not None else device_id

    def _inject_episodes(self, system: str, query: str = "") -> str:
        extras: list[str] = []
        if self.memory_store is not None:
            try:
                mem_ctx = self.memory_store.format_prompt_context(query)
                if mem_ctx:
                    extras.append(mem_ctx)
            except Exception:  # noqa: BLE001 - persona works without memory store
                pass
        if self.canonical_hub is not None:
            try:
                ep = self.canonical_hub.recent_episodes_prompt(limit=6)
                if ep:
                    extras.append(ep)
            except Exception:  # noqa: BLE001 - persona works without episode context
                pass
        return (system + "\n" + "\n".join(extras)) if extras else system

    def _record_episode(self, device_id: str, question: str, answer: str) -> None:
        summary = f"问「{question[:24]}」→ 团团答「{answer[:36]}」"
        if self.canonical_hub is not None:
            try:
                self.canonical_hub.record_episode("board", "chat", summary)
            except Exception:  # noqa: BLE001 - never fail voice turn on episode write
                pass
        if self.memory_store is not None:
            try:
                self.memory_store.record_episode_async("board_565", "chat", summary)
            except Exception:  # noqa: BLE001 - never fail voice turn on memory write
                pass

    @property
    def provider(self):
        return self._provider()

    # -- gate -------------------------------------------------------------

    def _state(self, device_id: str) -> tuple[bool, list[str]]:
        with connect(self.filename) as db:
            row = db.execute("SELECT p.open_chat, p.llm_actions_json, d.status FROM policies p "
                             "JOIN devices d USING(device_id) WHERE p.device_id=?", (device_id,)).fetchone()
        if row is None or row["status"] != "active":
            return False, []
        return bool(row["open_chat"]), parse_actions(row["llm_actions_json"])

    # -- turn -------------------------------------------------------------

    def answer(self, device_id: str, text: str, page_text: Callable[[], str | None],
               joke: Callable[[], str]) -> dict[str, Any] | None:
        """None when open chat is off for this device (the caller speaks its fallback).

        page_text is called only once every gate is open: an off switch never reads pages.
        """
        if not policy.OPEN_CHAT_SELECTABLE:
            return None
        provider = self.provider
        if provider is None or not provider.configured:
            return None
        enabled, actions = self._state(device_id)
        if not enabled:
            self.clear_session(device_id)
            return None
        blocked = chat_rules.check_input(text)
        if blocked:
            return reply("fixed", PRIVATE_INPUT if blocked in ("phone", "address") else BLOCKED,
                         "open_chat_input_blocked")
        system = self._inject_episodes(
            persona.system_prompt(self._summary(device_id), self._page(page_text),
                                  [LLM_ACTIONS[a] for a in actions],
                                  now_line=self._now_line(),
                                  weather_line=self._weather_line()),
            text,
        )
        prior = self._history.get(device_id)
        try:
            tools = tool_schema(actions)
            kwargs: dict[str, Any] = {}
            if prior and _supports_history(provider.complete):
                kwargs["history"] = prior
            if _supports_explicit_kw(provider.complete, "session_key"):
                kwargs["session_key"] = self._session_key(device_id)
            result = provider.complete(system, text, tools, **kwargs)
        except Exception as error:  # noqa: BLE001 - any provider failure counts towards the breaker
            log.warning("open_chat provider_error kind=%s",
                        error.kind if isinstance(error, ProviderError) else "unexpected")
            self._note(device_id, "error")
            return reply("fallback", CHAT_ERROR, "open_chat_error")
        # The parent may have closed chat (or narrowed the subset) while the model was thinking:
        # their switch wins, so nothing the model produced is spoken or done.
        enabled, actions = self._state(device_id)
        if not enabled:
            self.clear_session(device_id)
            log.info("open_chat closed_mid_turn")
            return None
        if result.filtered == "input":
            return reply("fixed", BLOCKED, "open_chat_input_blocked")
        if result.filtered:
            self._note(device_id, "block")
            return reply("fallback", BLOCKED, "open_chat_output_blocked")
        if result.tool_action is not None:
            action = result.tool_action
            if action not in actions:
                # Out of contract: the schema only offered `actions`.
                log.warning("open_chat tool_outside_subset")
                self._note(device_id, "error")
                return reply("fallback", CHAT_ERROR, "open_chat_error")
            self._note(device_id, "ok")
            spoken = joke() if action == "TELL_JOKE" else ACTION_REPLIES[action]
            self._history.append(device_id, text, spoken)
            return reply("local_command", spoken, "open_chat_tool", action)
        spoken, why = chat_rules.check_output(result.text or "", truncated=result.truncated)
        if spoken is None:
            if why in chat_rules.FORMAT_REASONS:  # unusable output is a model error, not content
                log.warning("open_chat bad_output rule=%s", why)
                self._note(device_id, "error")
                return reply("fallback", CHAT_ERROR, "open_chat_error")
            log.info("open_chat output_blocked rule=%s", why)
            self._note(device_id, "block")
            return reply("fallback", BLOCKED, "open_chat_output_blocked")
        self._note(device_id, "ok")
        self._history.append(device_id, text, spoken)
        self._record_episode(device_id, text, spoken)
        return reply("open_chat", spoken, "open_chat")

    def answer_stream(self, device_id: str, text: str, page_text: Callable[[], str | None],
                      joke: Callable[[], str]) -> Iterator[dict[str, Any]]:
        """Stream validated sentence replies; yields nothing when open chat is off."""
        if not policy.OPEN_CHAT_SELECTABLE:
            return
        provider = self.provider
        if provider is None or not provider.configured:
            return
        enabled, actions = self._state(device_id)
        if not enabled:
            self.clear_session(device_id)
            return
        blocked = chat_rules.check_input(text)
        if blocked:
            yield reply("fixed", PRIVATE_INPUT if blocked in ("phone", "address") else BLOCKED,
                        "open_chat_input_blocked")
            return
        system = self._inject_episodes(
            persona.system_prompt(self._summary(device_id), self._page(page_text),
                                  [LLM_ACTIONS[a] for a in actions],
                                  now_line=self._now_line(),
                                  weather_line=self._weather_line()),
            text,
        )
        prior = self._history.get(device_id)
        tools = tool_schema(actions)

        def _chunks():
            raw_stream = getattr(provider, "complete_stream", None)
            if callable(raw_stream):
                stream_fn = cast(Callable[..., Iterable[Any]], raw_stream)
                kw: dict[str, Any] = {}
                if prior and _supports_history(stream_fn):
                    kw["history"] = prior
                if _supports_explicit_kw(stream_fn, "session_key"):
                    kw["session_key"] = self._session_key(device_id)
                yield from stream_fn(system, text, tools, **kw)
                return
            kw = {}
            if prior and _supports_history(provider.complete):
                kw["history"] = prior
            if _supports_explicit_kw(provider.complete, "session_key"):
                kw["session_key"] = self._session_key(device_id)
            yield provider.complete(system, text, tools, **kw)

        spoken_parts: list[str] = []
        yielded_any = False
        total_chars = 0
        try:
            for chunk in _chunks():
                enabled, current_actions = self._state(device_id)
                if not enabled:
                    self.clear_session(device_id)
                    log.info("open_chat closed_mid_turn")
                    return
                if chunk.filtered == "input":
                    if not yielded_any:
                        yield reply("fixed", BLOCKED, "open_chat_input_blocked")
                    return
                if chunk.filtered:
                    self._note(device_id, "block")
                    if not yielded_any:
                        yield reply("fallback", BLOCKED, "open_chat_output_blocked")
                    return
                if chunk.tool_action is not None:
                    action = chunk.tool_action
                    if action not in current_actions:
                        log.warning("open_chat tool_outside_subset")
                        self._note(device_id, "error")
                        if not yielded_any:
                            yield reply("fallback", CHAT_ERROR, "open_chat_error")
                        return
                    self._note(device_id, "ok")
                    spoken = joke() if action == "TELL_JOKE" else ACTION_REPLIES[action]
                    self._history.append(device_id, text, spoken)
                    yield reply("local_command", spoken, "open_chat_tool", action)
                    return
                spoken, why = chat_rules.check_output(chunk.text or "", truncated=chunk.truncated)
                if spoken is None:
                    if why in chat_rules.FORMAT_REASONS:
                        if yielded_any and why == "empty":
                            continue
                        log.warning("open_chat bad_output rule=%s", why)
                        self._note(device_id, "error")
                        if not yielded_any:
                            yield reply("fallback", CHAT_ERROR, "open_chat_error")
                        return
                    log.info("open_chat output_blocked rule=%s", why)
                    self._note(device_id, "block")
                    if not yielded_any:
                        yield reply("fallback", BLOCKED, "open_chat_output_blocked")
                    return
                if yielded_any and total_chars + len(spoken) > chat_rules.MAX_REPLY:
                    break
                if spoken_parts:
                    combined = "".join(spoken_parts) + spoken
                    _, combo_why = chat_rules.check_output(combined)
                    if combo_why is not None and combo_why not in chat_rules.FORMAT_REASONS:
                        log.info("open_chat output_blocked rule=%s", combo_why)
                        self._note(device_id, "block")
                        return
                spoken_parts.append(spoken)
                total_chars += len(spoken)
                yielded_any = True
                yield reply("open_chat", spoken, "open_chat")
        except Exception as error:  # noqa: BLE001 - any provider failure counts towards the breaker
            log.warning("open_chat provider_error kind=%s",
                        error.kind if isinstance(error, ProviderError) else "unexpected")
            self._note(device_id, "error")
            if not yielded_any:
                yield reply("fallback", CHAT_ERROR, "open_chat_error")
            return
        if spoken_parts:
            self._note(device_id, "ok")
            joined = "".join(spoken_parts)
            self._history.append(device_id, text, joined)
            self._record_episode(device_id, text, joined)
        else:
            self._note(device_id, "error")
            yield reply("fallback", CHAT_ERROR, "open_chat_error")

    @staticmethod
    def _page(page_text: Callable[[], str | None]) -> str | None:
        try:
            return page_text()
        except Exception:  # noqa: BLE001 - the persona works without the page
            return None

    def _summary(self, device_id: str) -> dict[str, Any]:
        if self.summary is None:
            return {}
        try:
            return self.summary(device_id)
        except Exception:  # noqa: BLE001 - the persona works without memory
            return {}

    def _now_line(self) -> str:
        local = datetime.fromtimestamp(self.clock(), ZoneInfo(self.settings.timezone))
        wk = ("一", "二", "三", "四", "五", "六", "日")[local.weekday()]
        period = ("凌晨" if local.hour < 6 else "早上" if local.hour < 9 else "上午" if local.hour < 12
                  else "中午" if local.hour < 14 else "下午" if local.hour < 18 else "晚上")
        return f"现在是{local.year}年{local.month}月{local.day}日星期{wk}{period}。"

    def _weather_line(self) -> str | None:
        if self.weather_cached is None:
            return None
        try:
            return self.weather_cached()
        except Exception:  # noqa: BLE001 - never block open chat on weather cache
            return None

    # -- breaker ----------------------------------------------------------

    def _day_start(self, now: int) -> int:
        local = datetime.fromtimestamp(now, ZoneInfo(self.settings.timezone))
        return int(local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())

    def _note(self, device_id: str, outcome: str) -> None:
        now = int(self.clock())
        try:
            with connect(self.filename) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM open_chat_outcomes WHERE at<?", (now - OUTCOME_RETENTION_S,))
                db.execute("INSERT INTO open_chat_outcomes(device_id,at,outcome) VALUES(?,?,?)",
                           (device_id, now, outcome))
                reason = None
                if outcome == "error":
                    last = db.execute("SELECT outcome, at FROM open_chat_outcomes WHERE device_id=? AND "
                                      "outcome IN ('ok','error') ORDER BY rowid DESC LIMIT ?",
                                      (device_id, ERROR_STREAK)).fetchall()
                    if (len(last) == ERROR_STREAK and all(r["outcome"] == "error" for r in last)
                            and now - last[-1]["at"] <= ERROR_WINDOW_S):
                        reason = REASON_ERRORS
                elif outcome == "block":
                    count = db.execute("SELECT COUNT(*) FROM open_chat_outcomes WHERE device_id=? AND "
                                       "outcome='block' AND at>=?", (device_id, self._day_start(now))).fetchone()[0]
                    if count >= BLOCKS_PER_DAY:
                        reason = REASON_BLOCKS
                if reason and db.execute(
                        "UPDATE policies SET open_chat=0, open_chat_disabled_reason=?, open_chat_disabled_at=? "
                        "WHERE device_id=? AND open_chat=1", (reason, now, device_id)).rowcount:
                    self.clear_session(device_id)
                    commands.audit(db, now, "server", "open_chat.breaker", device_id, reason)
                    log.warning("open_chat breaker_tripped reason=%s", reason)
                db.commit()
        except sqlite3.Error:
            log.warning("open_chat outcome_not_recorded")
