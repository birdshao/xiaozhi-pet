"""Pluggable model provider for S6 open chat (ADR-015).

`GlmProvider` calls Zhipu GLM's OpenAI-compatible chat completions endpoint over
HTTPS; `FakeChatProvider` is deterministic and offline for tests and demos.
The API key comes only from settings (KID_PET_GLM_API_KEY in providers.env) and
never appears in logs, exceptions or reprs. One request per turn: system prompt
plus the child's single utterance, no history.
"""
from __future__ import annotations

import json
import queue
import re
import threading
from collections.abc import Iterator
from time import monotonic, time as _wall_time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

GLM_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
TOOL_NAME = "self_pet_request"
TIMEOUT_S = 5.0          # per connect/read phase
TOTAL_TIMEOUT_S = 6.0    # the whole request (V5_V6 plan §6.5: LLM 6 s)
MAX_RESPONSE_BYTES = 64 * 1024
MAX_TOKENS = 300
# Models with a "thinking" switch: off, a child waits for the answer.
_THINKING_PREFIXES = ("glm-4.5", "glm-4.6", "glm-4.7", "glm-5")
# Stable free fallback model when a newer flash tier returns HTTP 429 (1305 overload).
FALLBACK_MODEL = "glm-4-flash"
_STREAM_SENTENCE_ENDS = frozenset("。！？!?")
MIN_STREAM_SENTENCE_CHARS = 6
_STREAM_END = object()


def _pop_sentences(buf: str) -> tuple[list[str], str]:
    """Extract every completed sentence (>= MIN_STREAM_SENTENCE_CHARS) from buf."""
    sentences: list[str] = []
    while True:
        cut = -1
        for idx, ch in enumerate(buf):
            if ch in _STREAM_SENTENCE_ENDS and len(buf[:idx + 1].strip()) >= MIN_STREAM_SENTENCE_CHARS:
                cut = idx + 1
                break
        if cut == -1:
            break
        part = buf[:cut].strip()
        buf = buf[cut:]
        if part:
            sentences.append(part)
    return sentences, buf


class ProviderError(Exception):
    """kind: timeout | http | format. Carries no response body, URL or key."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        super().__init__(kind)


@dataclass(frozen=True)
class ChatReply:
    text: str | None = None
    tool_action: str | None = None
    # "input": the platform refused the request; "output": it cut the reply.
    filtered: str | None = None
    # The provider stopped at its token limit: the last sentence may be cut off.
    truncated: bool = False


class ChatProvider(Protocol):
    @property
    def configured(self) -> bool: ...

    def complete(self, system: str, user: str, tools: list[dict[str, Any]],
                 history: tuple[tuple[str, str], ...] = ()) -> ChatReply: ...


class FakeChatProvider:
    """Scripted replies (ChatReply or ProviderError); records (system, user, tools)."""

    def __init__(self, *, configured: bool = True) -> None:
        self.configured = configured
        self.calls: list[tuple[str, str, list[dict[str, Any]]]] = []
        self.histories: list[tuple[tuple[str, str], ...]] = []
        self._script: list[Any] = []

    def script(self, *items: Any) -> None:
        self._script.extend(items)

    def complete(self, system: str, user: str, tools: list[dict[str, Any]],
                 history: tuple[tuple[str, str], ...] = ()) -> ChatReply:
        self.calls.append((system, user, tools))
        self.histories.append(tuple(history))
        item = self._script.pop(0) if self._script else ChatReply(text="好呀。")
        if isinstance(item, Exception):
            raise item
        return item

    def complete_stream(self, system: str, user: str, tools: list[dict[str, Any]],
                        history: tuple[tuple[str, str], ...] = ()) -> Iterator[ChatReply]:
        self.calls.append((system, user, tools))
        self.histories.append(tuple(history))
        item = self._script.pop(0) if self._script else ChatReply(text="好呀。")
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, (list, tuple)):
            for sub in item:
                if isinstance(sub, BaseException):
                    raise sub
                yield sub
            return
        if item.tool_action is not None or item.filtered is not None or item.text is None:
            yield item
            return
        parts, tail = _pop_sentences(item.text)
        tail_clean = tail.strip()
        if not parts and not tail_clean:
            yield ChatReply(text=item.text, truncated=item.truncated)
            return
        for idx, part in enumerate(parts):
            is_last = (idx == len(parts) - 1) and not tail_clean
            yield ChatReply(text=part, truncated=item.truncated if is_last else False)
        if tail_clean:
            yield ChatReply(text=tail_clean, truncated=item.truncated)


class GlmProvider:
    def __init__(self, settings, *, transport: httpx.BaseTransport | None = None) -> None:
        self._key = settings.glm_api_key
        self.model = settings.glm_model
        self._transport = transport
        self._client_lock = threading.Lock()
        self._client: httpx.Client | None = None

    def _http_client(self) -> httpx.Client:
        with self._client_lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    follow_redirects=False,
                    trust_env=False,
                    transport=self._transport,
                    limits=httpx.Limits(max_connections=8, max_keepalive_connections=4,
                                        keepalive_expiry=60.0),
                )
            return self._client

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def __repr__(self) -> str:
        return f"GlmProvider(model={self.model!r}, configured={self.configured})"

    def _build_body(self, system: str, user: str, tools: list[dict[str, Any]],
                    history: tuple[tuple[str, str], ...], *, stream: bool) -> dict[str, Any]:
        messages: list[dict[str, str]] = [{"role": "system", "content": system}]
        for prior_user, prior_assistant in history:
            messages.append({"role": "user", "content": prior_user})
            messages.append({"role": "assistant", "content": prior_assistant})
        messages.append({"role": "user", "content": user})
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.6, "max_tokens": MAX_TOKENS, "stream": stream,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if self.model.startswith(_THINKING_PREFIXES):
            body["thinking"] = {"type": "disabled"}
        return body

    def complete(self, system: str, user: str, tools: list[dict[str, Any]],
                 history: tuple[tuple[str, str], ...] = ()) -> ChatReply:
        if not self._key:
            raise ProviderError("http")
        body = self._build_body(system, user, tools, history, stream=False)
        # httpx timeouts are per phase / per read, so a server that stalls (or drips bytes) could
        # hold a read for TIMEOUT_S again and again. The request runs in a worker thread and the
        # caller waits at most TOTAL_TIMEOUT_S on the wall clock: the guard (SERVICE_TIMEOUT_S = 9 s)
        # always gets an answer first. A late worker is abandoned; its own per-read timeouts and the
        # deadline check between chunks end it shortly after, and its result is discarded.
        total = TOTAL_TIMEOUT_S
        outcome: list[Any] = []
        done = threading.Event()

        def run() -> None:
            try:
                deadline = monotonic() + total
                status, raw = self._post(body, deadline)
                if status == 429 and self.model != FALLBACK_MODEL and deadline - monotonic() >= 1.5:
                    fb_body = dict(body, model=FALLBACK_MODEL)
                    fb_body.pop("thinking", None)
                    status, raw = self._post(fb_body, deadline)
                outcome.append((status, raw))
            except BaseException as error:  # noqa: BLE001 - handed to the waiting caller
                outcome.append(error)
            finally:
                done.set()
        threading.Thread(target=run, name="glm-request", daemon=True).start()
        if not done.wait(total):
            raise ProviderError("timeout")
        result = outcome[0]
        if isinstance(result, BaseException):
            raise result
        status, raw = result
        try:
            data = json.loads(bytes(raw))
        except ValueError:
            data = None
        if status == 400 and _error_code(data) == "1301":
            return ChatReply(filtered="input")  # the platform's own filter refused the request
        if status != 200:
            raise ProviderError("http")
        if not isinstance(data, dict):
            raise ProviderError("format")
        try:
            return _parse(data)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("format") from None

    def _post(self, body: dict[str, Any], deadline: float) -> tuple[int, bytes]:
        def left() -> float:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ProviderError("timeout")
            return remaining
        try:
            # Every phase is also capped by what is left of the total.
            budget = left()
            timeout = httpx.Timeout(min(TIMEOUT_S, budget), connect=min(2.0, budget))
            client = self._http_client()
            with client.stream("POST", GLM_URL, json=body,
                               headers={"Authorization": "Bearer " + self._key},
                               timeout=timeout) as response:
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw += chunk
                    left()
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise ProviderError("format")
                left()
                return response.status_code, bytes(raw)
        except httpx.TimeoutException:
            raise ProviderError("timeout") from None
        except httpx.HTTPError:
            raise ProviderError("http") from None

    def complete_stream(self, system: str, user: str, tools: list[dict[str, Any]],
                        history: tuple[tuple[str, str], ...] = ()) -> Iterator[ChatReply]:
        if not self._key:
            raise ProviderError("http")
        body = self._build_body(system, user, tools, history, stream=True)
        total = TOTAL_TIMEOUT_S
        deadline = monotonic() + total
        events: queue.Queue[Any] = queue.Queue()
        cancel = threading.Event()

        def run() -> None:
            try:
                status = self._stream_once(body, deadline, cancel, events.put)
                if status == "retry_429":
                    if self.model != FALLBACK_MODEL and deadline - monotonic() >= 1.5:
                        fb_body = dict(body, model=FALLBACK_MODEL)
                        fb_body.pop("thinking", None)
                        status = self._stream_once(fb_body, deadline, cancel, events.put)
                    if status == "retry_429":
                        raise ProviderError("http")
            except BaseException as error:  # noqa: BLE001 - handed to the waiting caller
                events.put(error)
            finally:
                events.put(_STREAM_END)

        threading.Thread(target=run, name="glm-stream", daemon=True).start()
        try:
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    cancel.set()
                    raise ProviderError("timeout")
                try:
                    item = events.get(timeout=remaining)
                except queue.Empty:
                    cancel.set()
                    raise ProviderError("timeout") from None
                if item is _STREAM_END:
                    break
                if isinstance(item, BaseException):
                    raise item
                yield item
        finally:
            cancel.set()

    def _stream_once(self, body: dict[str, Any], deadline: float,
                     cancel: threading.Event, emit) -> str:
        def left() -> float:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ProviderError("timeout")
            return remaining
        try:
            budget = left()
            timeout = httpx.Timeout(min(TIMEOUT_S, budget), connect=min(2.0, budget))
            client = self._http_client()
            with client.stream("POST", GLM_URL, json=body,
                               headers={"Authorization": "Bearer " + self._key},
                               timeout=timeout) as response:
                if response.status_code == 429:
                    return "retry_429"
                if response.status_code == 400:
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw += chunk
                        left()
                        if len(raw) > MAX_RESPONSE_BYTES:
                            break
                    try:
                        err_data = json.loads(bytes(raw))
                    except ValueError:
                        err_data = None
                    if _error_code(err_data) == "1301":
                        emit(ChatReply(filtered="input"))
                        return "done"
                    raise ProviderError("http")
                if response.status_code != 200:
                    raise ProviderError("http")

                text_buf = ""
                emitted_any = False
                has_tool_call = False
                tool_name: str | None = None
                tool_args_parts: list[str] = []
                tool_args_dict: dict[str, Any] | None = None
                finish_reason: str | None = None
                total_chars = 0

                for raw_line in response.iter_lines():
                    if cancel.is_set():
                        return "cancelled"
                    left()
                    total_chars += len(raw_line) + 1
                    if total_chars > MAX_RESPONSE_BYTES:
                        raise ProviderError("format")
                    line = raw_line.strip()
                    if not line or line.startswith(":") or not line.startswith("data:"):
                        continue
                    payload_str = line[5:].strip()
                    if payload_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload_str)
                    except ValueError:
                        raise ProviderError("format") from None
                    if not isinstance(chunk, dict):
                        raise ProviderError("format")
                    choices = chunk.get("choices")
                    if not isinstance(choices, list) or not choices:
                        continue
                    choice = choices[0]
                    if not isinstance(choice, dict):
                        raise ProviderError("format")
                    fr = choice.get("finish_reason")
                    if fr:
                        finish_reason = fr
                    if fr == "sensitive":
                        emit(ChatReply(filtered="output"))
                        return "done"
                    if fr == "network_error":
                        raise ProviderError("http")
                    delta = choice.get("delta")
                    if not isinstance(delta, dict):
                        continue
                    delta_calls = delta.get("tool_calls")
                    if delta_calls:
                        has_tool_call = True
                        text_buf = ""
                        try:
                            fn = delta_calls[0].get("function") or {}
                        except (IndexError, AttributeError, TypeError):
                            raise ProviderError("format") from None
                        name_part = fn.get("name")
                        if isinstance(name_part, str) and name_part:
                            tool_name = (tool_name or "") + name_part
                        args_part = fn.get("arguments")
                        if isinstance(args_part, str):
                            tool_args_parts.append(args_part)
                        elif isinstance(args_part, dict):
                            tool_args_dict = args_part
                        continue
                    if has_tool_call:
                        continue
                    piece = delta.get("content")
                    if isinstance(piece, str) and piece:
                        text_buf += piece
                        sentences, text_buf = _pop_sentences(text_buf)
                        for sentence in sentences:
                            emitted_any = True
                            emit(ChatReply(text=sentence))

                if cancel.is_set():
                    return "cancelled"
                if has_tool_call:
                    if tool_name != TOOL_NAME:
                        raise ProviderError("format")
                    try:
                        arguments = (tool_args_dict if tool_args_dict is not None
                                     else json.loads("".join(tool_args_parts)))
                        action = arguments["action"]
                    except (ValueError, KeyError, TypeError):
                        raise ProviderError("format") from None
                    if not isinstance(action, str):
                        raise ProviderError("format")
                    emit(ChatReply(tool_action=action))
                    return "done"
                tail = text_buf.strip()
                if tail:
                    emit(ChatReply(text=tail, truncated=finish_reason == "length"))
                elif not emitted_any:
                    emit(ChatReply(text="", truncated=finish_reason == "length"))
                return "done"
        except httpx.TimeoutException:
            raise ProviderError("timeout") from None
        except httpx.HTTPError:
            raise ProviderError("http") from None


def _error_code(data: Any) -> str | None:
    try:
        return str(data["error"]["code"])
    except (KeyError, TypeError):
        return None


def _parse(data: dict[str, Any]) -> ChatReply:
    choice = data["choices"][0]
    if choice.get("finish_reason") == "sensitive":
        return ChatReply(filtered="output")
    if choice.get("finish_reason") == "network_error":
        raise ProviderError("http")
    message = choice["message"]
    calls = message.get("tool_calls") or []
    if calls:
        function = calls[0]["function"]
        if function["name"] != TOOL_NAME:
            raise ValueError("unknown tool")
        arguments = function["arguments"]
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        action = arguments["action"]
        if not isinstance(action, str):
            raise ValueError("action")
        return ChatReply(tool_action=action)
    content = message.get("content")
    if not isinstance(content, str):
        raise ValueError("content")
    return ChatReply(text=content, truncated=choice.get("finish_reason") == "length")


def from_settings(settings) -> ChatProvider:
    glm = GlmProvider(settings)
    if getattr(settings, "gemini_api_key", ""):
        gemini = GeminiInteractionsProvider(settings)
        return FallbackChatProvider(gemini, glm)
    return glm


# -- V26 Gemini Interactions API provider ------------------------------------

GEMINI_DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com"
GEMINI_DEFAULT_MODEL = "gemini-4-hydrogen"
GEMINI_SESSION_TTL_S = 180.0
GEMINI_SESSION_MAX_KEYS = 256
GEMINI_VISION_TIMEOUT_S = 14.0
GEMINI_BREAKER_THRESHOLD = 3
GEMINI_BREAKER_COOLDOWN_S = 180.0
_GEMINI_MARKUP_RE = re.compile(r"[*#`_~>]+")
_GEMINI_JSON_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def resolve_gemini_interactions_url(base_url: str | None) -> str:
    raw = (base_url or "").strip().rstrip("/")
    if not raw:
        return f"{GEMINI_DEFAULT_BASE_URL}/v1beta/interactions"
    if raw.endswith("/v1beta/interactions") or raw.endswith("/interactions"):
        return raw
    if raw.endswith("/v1beta"):
        return f"{raw}/interactions"
    return f"{raw}/v1beta/interactions"


def _strip_gemini_markup(raw: str) -> str:
    text = re.sub(r"```[\s\S]*?```", " ", raw)
    text = _GEMINI_MARKUP_RE.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_gemini_text_and_tool(root: dict[str, Any]) -> tuple[str, str | None, str | None]:
    """Return (text, tool_action, filtered_reason) from Interactions / generateContent JSON."""
    if not isinstance(root, dict):
        return "", None, None
    if root.get("error") is not None:
        raise ProviderError("http")

    status = str(root.get("status") or "").lower()
    if status in {"blocked", "safety", "content_filter"}:
        return "", None, "output"

    tool_action: str | None = None
    parts: list[str] = []

    def _visit(el: Any) -> None:
        nonlocal tool_action
        if not isinstance(el, dict):
            return
        et = str(el.get("type") or "")
        if et == "thought":
            return
        if et in {"function_call", "tool_call"}:
            name = el.get("name") or (el.get("function") or {}).get("name")
            args = el.get("arguments") or el.get("args") or (el.get("function") or {}).get("arguments")
            if name == TOOL_NAME:
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                if isinstance(args, dict) and isinstance(args.get("action"), str):
                    tool_action = args["action"]
            return
        txt = el.get("text")
        if isinstance(txt, str) and txt.strip() and et in {"", "text", "output_text", "model_output"}:
            parts.append(txt.strip())
            return
        content = el.get("content")
        if isinstance(content, list):
            for child in content:
                _visit(child)

    steps = root.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if isinstance(step, dict) and step.get("type") != "thought":
                _visit(step)

    if not parts and tool_action is None:
        outputs = root.get("outputs")
        if isinstance(outputs, list):
            for item in outputs:
                _visit(item)

    if not parts and tool_action is None and "output" in root:
        out = root["output"]
        if isinstance(out, str) and out.strip():
            parts.append(out.strip())
        elif isinstance(out, dict):
            _visit(out)

    if not parts and tool_action is None:
        candidates = root.get("candidates")
        if isinstance(candidates, list) and candidates:
            c0 = candidates[0] if isinstance(candidates[0], dict) else {}
            fr = str(c0.get("finishReason") or c0.get("finish_reason") or "").upper()
            if fr in {"SAFETY", "PROHIBITED_CONTENT", "SPII", "BLOCKLIST"}:
                return "", None, "output"
            content_parts = (c0.get("content") or {}).get("parts") or []
            for p in content_parts:
                if isinstance(p, dict) and isinstance(p.get("text"), str) and p["text"].strip():
                    parts.append(p["text"].strip())

    return " ".join(parts).strip(), tool_action, None


def parse_gemini_interaction(data: dict[str, Any], allowed_actions: set[str] | None = None) -> tuple[ChatReply, str]:
    """Parse Gemini Interactions API JSON -> (ChatReply, interaction_id)."""
    interaction_id = str(data.get("id") or "") if isinstance(data, dict) else ""
    text, tool_action, filtered = _extract_gemini_text_and_tool(data)
    if filtered:
        return ChatReply(filtered=filtered), interaction_id
    if tool_action is not None:
        return ChatReply(tool_action=tool_action), interaction_id
    if not text:
        raise ProviderError("format")
    # Support structured JSON tool request fallback when custom proxies don't emit native tool_call steps
    if allowed_actions:
        fenced = _GEMINI_JSON_FENCE_RE.match(text)
        raw_json = fenced.group(1).strip() if fenced else text.strip()
        if raw_json.startswith("{") and raw_json.endswith("}"):
            try:
                obj = json.loads(raw_json)
                if isinstance(obj, dict) and obj.get("tool") == TOOL_NAME and isinstance(obj.get("action"), str):
                    return ChatReply(tool_action=obj["action"]), interaction_id
            except ValueError:
                pass
    return ChatReply(text=_strip_gemini_markup(text)), interaction_id


def _allowed_actions_from_tools(tools: list[dict[str, Any]]) -> list[str]:
    for tool in tools or []:
        if not isinstance(tool, dict):
            continue
        fn = tool.get("function") or {}
        if fn.get("name") == TOOL_NAME:
            enum = ((fn.get("parameters") or {}).get("properties") or {}).get("action", {}).get("enum")
            if isinstance(enum, list):
                return [str(a) for a in enum if isinstance(a, str)]
    return []


class GeminiInteractionsProvider:
    """Google Gemini Interactions API provider (POST /v1beta/interactions + x-goog-api-key)."""

    def __init__(self, settings, *, transport: httpx.BaseTransport | None = None,
                 clock=None) -> None:
        self._key = getattr(settings, "gemini_api_key", "") or ""
        self.base_url = getattr(settings, "gemini_base_url", "") or ""
        self.model = getattr(settings, "gemini_model", "") or GEMINI_DEFAULT_MODEL
        self.vision_enabled = bool(getattr(settings, "gemini_vision_enabled", True))
        self._endpoint = resolve_gemini_interactions_url(self.base_url)
        self._transport = transport
        self._clock = clock or _wall_time
        self._client_lock = threading.Lock()
        self._client: httpx.Client | None = None
        self._sessions_lock = threading.Lock()
        self._sessions: dict[str, tuple[float, str]] = {}

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def __repr__(self) -> str:
        return f"GeminiInteractionsProvider(model={self.model!r}, configured={self.configured})"

    def _http_client(self) -> httpx.Client:
        with self._client_lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    follow_redirects=False,
                    trust_env=False,
                    transport=self._transport,
                    limits=httpx.Limits(max_connections=8, max_keepalive_connections=4,
                                        keepalive_expiry=60.0),
                )
            return self._client

    def clear_session(self, session_key: str) -> None:
        with self._sessions_lock:
            self._sessions.pop(session_key, None)

    def _get_session_id(self, session_key: str | None) -> str | None:
        if not session_key:
            return None
        now = self._clock()
        with self._sessions_lock:
            entry = self._sessions.get(session_key)
            if entry is None:
                return None
            if entry[0] <= now:
                self._sessions.pop(session_key, None)
                return None
            return entry[1]

    def _save_session_id(self, session_key: str | None, interaction_id: str) -> None:
        if not session_key or not interaction_id:
            return
        now = self._clock()
        with self._sessions_lock:
            self._sessions = {k: v for k, v in self._sessions.items() if v[0] > now}
            if len(self._sessions) >= GEMINI_SESSION_MAX_KEYS and session_key not in self._sessions:
                oldest = min(self._sessions, key=lambda k: self._sessions[k][0])
                self._sessions.pop(oldest, None)
            self._sessions[session_key] = (now + GEMINI_SESSION_TTL_S, interaction_id)

    def _build_payload(self, system: str, user: str, *, previous_id: str | None = None,
                       tools: list[dict[str, Any]] | None = None,
                       image_b64: str | None = None, mime_type: str = "image/jpeg") -> dict[str, Any]:
        sys_text = system or ""
        allowed = _allowed_actions_from_tools(tools or [])
        if allowed and not previous_id:
            sys_text = (
                sys_text.rstrip()
                + "\n如需请求设备执行动作（仅限: "
                + ",".join(allowed[:30])
                + ("等" if len(allowed) > 30 else "")
                + '），请只返回 JSON：{"tool":"self_pet_request","action":"<动作名>"}，不要附带其他文字。'
            )
        payload: dict[str, Any] = {
            "model": self.model,
            "generation_config": {"thinking_level": "low"},
        }
        if image_b64:
            payload["input"] = [
                {"type": "text", "text": user},
                {"type": "image", "data": image_b64, "mime_type": mime_type},
            ]
        else:
            payload["input"] = user
        if sys_text.strip() and not previous_id:
            payload["system_instruction"] = sys_text.strip()
        if previous_id:
            payload["previous_interaction_id"] = previous_id
        return payload

    def _post_with_deadline(self, payload: dict[str, Any], total_timeout: float) -> dict[str, Any]:
        if not self._key:
            raise ProviderError("http")
        outcome: list[Any] = []
        done = threading.Event()

        def run() -> None:
            try:
                per_phase = max(1.0, min(TIMEOUT_S if total_timeout <= 8.0 else 10.0, total_timeout))
                timeout = httpx.Timeout(per_phase, connect=min(4.0, per_phase), read=total_timeout)
                resp = self._http_client().post(
                    self._endpoint,
                    headers={"x-goog-api-key": self._key, "Content-Type": "application/json"},
                    json=payload,
                    timeout=timeout,
                )
                if resp.status_code != 200:
                    raise ProviderError("http")
                if len(resp.content) > MAX_RESPONSE_BYTES:
                    raise ProviderError("format")
                data = resp.json()
                if not isinstance(data, dict):
                    raise ProviderError("format")
                outcome.append(data)
            except ProviderError as err:
                outcome.append(err)
            except httpx.TimeoutException:
                outcome.append(ProviderError("timeout"))
            except httpx.HTTPError:
                outcome.append(ProviderError("http"))
            except ValueError:
                outcome.append(ProviderError("format"))
            finally:
                done.set()

        threading.Thread(target=run, name="gemini-interactions", daemon=True).start()
        if not done.wait(total_timeout):
            raise ProviderError("timeout")
        result = outcome[0]
        if isinstance(result, BaseException):
            raise result
        return result

    def complete(self, system: str, user: str, tools: list[dict[str, Any]],
                 history: tuple[tuple[str, str], ...] = (),
                 *, session_key: str | None = None) -> ChatReply:
        if not self._key:
            raise ProviderError("http")
        allowed = set(_allowed_actions_from_tools(tools))
        prev_id = self._get_session_id(session_key)
        prompt = user
        if not prev_id and history:
            ctx = "\n".join(f"孩子：{u}\n团团：{a}" for u, a in history[-4:])
            prompt = f"刚才对话：\n{ctx}\n孩子：{user}"
        payload = self._build_payload(system, prompt, previous_id=prev_id, tools=tools)
        try:
            data = self._post_with_deadline(payload, TOTAL_TIMEOUT_S)
        except ProviderError:
            if not prev_id:
                raise
            # Stale previous_interaction_id: drop session and retry stateless once.
            self.clear_session(session_key or "")
            retry_payload = self._build_payload(system, prompt, previous_id=None, tools=tools)
            data = self._post_with_deadline(retry_payload, TOTAL_TIMEOUT_S)
        reply, interaction_id = parse_gemini_interaction(data, allowed_actions=allowed)
        self._save_session_id(session_key, interaction_id)
        return reply

    def complete_stream(self, system: str, user: str, tools: list[dict[str, Any]],
                        history: tuple[tuple[str, str], ...] = (),
                        *, session_key: str | None = None) -> Iterator[ChatReply]:
        reply = self.complete(system, user, tools, history=history, session_key=session_key)
        if reply.tool_action is not None or reply.filtered is not None or reply.text is None:
            yield reply
            return
        parts, tail = _pop_sentences(reply.text)
        tail_clean = tail.strip()
        if not parts and not tail_clean:
            yield reply
            return
        for idx, part in enumerate(parts):
            is_last = (idx == len(parts) - 1) and not tail_clean
            yield ChatReply(text=part, truncated=reply.truncated if is_last else False)
        if tail_clean:
            yield ChatReply(text=tail_clean, truncated=reply.truncated)

    def complete_vision(self, system: str, prompt: str, image_b64: str,
                        mime_type: str = "image/jpeg") -> ChatReply:
        if not self._key or not self.vision_enabled:
            raise ProviderError("http")
        payload = self._build_payload(system, prompt, image_b64=image_b64, mime_type=mime_type)
        data = self._post_with_deadline(payload, GEMINI_VISION_TIMEOUT_S)
        reply, _ = parse_gemini_interaction(data)
        return reply

    def test_connection(self) -> dict[str, Any]:
        if not self._key:
            return {"ok": False, "engine": "gemini", "model": self.model, "elapsed_ms": 0, "error": "missing_key"}
        t0 = monotonic()
        try:
            payload = self._build_payload("你是可爱的小橘猫团团。", "用一句话（20字以内）打个招呼。")
            data = self._post_with_deadline(payload, GEMINI_VISION_TIMEOUT_S)
            reply, _ = parse_gemini_interaction(data)
            elapsed_ms = int((monotonic() - t0) * 1000)
            return {
                "ok": bool(reply.text),
                "engine": "gemini",
                "model": self.model,
                "elapsed_ms": elapsed_ms,
                "reply": (reply.text or "")[:60],
            }
        except ProviderError as err:
            return {
                "ok": False,
                "engine": "gemini",
                "model": self.model,
                "elapsed_ms": int((monotonic() - t0) * 1000),
                "error": err.kind,
            }


class FallbackChatProvider:
    """Gemini-first provider with 3-error circuit breaker and transparent GLM fallback."""

    def __init__(self, primary: GeminiInteractionsProvider, fallback: GlmProvider,
                 *, clock=None, cooldown_s: float = GEMINI_BREAKER_COOLDOWN_S,
                 threshold: int = GEMINI_BREAKER_THRESHOLD) -> None:
        self.primary = primary
        self.fallback = fallback
        self._clock = clock or _wall_time
        self._cooldown_s = cooldown_s
        self._threshold = threshold
        self._lock = threading.Lock()
        self._failures = 0
        self._open_until = 0.0
        self._last_error = ""

    @property
    def configured(self) -> bool:
        return bool(self.primary.configured or self.fallback.configured)

    def _breaker_open(self) -> bool:
        with self._lock:
            return self._clock() < self._open_until

    def _record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0
            self._last_error = ""

    def _record_failure(self, kind: str) -> None:
        with self._lock:
            self._failures += 1
            self._last_error = kind
            if self._failures >= self._threshold:
                self._open_until = self._clock() + self._cooldown_s

    def reset_breaker(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0
            self._last_error = ""

    def clear_session(self, session_key: str) -> None:
        if hasattr(self.primary, "clear_session"):
            self.primary.clear_session(session_key)

    def engine_status(self) -> dict[str, Any]:
        with self._lock:
            open_rem = max(0, int(self._open_until - self._clock()))
            failures = self._failures
            last_error = self._last_error
        return {
            "primary": "gemini" if self.primary.configured else "none",
            "primary_model": self.primary.model if self.primary.configured else "",
            "vision_enabled": bool(self.primary.configured and self.primary.vision_enabled),
            "fallback": "glm" if self.fallback.configured else "none",
            "fallback_model": self.fallback.model if self.fallback.configured else "",
            "breaker_open": open_rem > 0,
            "breaker_remaining_s": open_rem,
            "consecutive_failures": failures,
            "last_error": last_error,
        }

    def complete(self, system: str, user: str, tools: list[dict[str, Any]],
                 history: tuple[tuple[str, str], ...] = (),
                 *, session_key: str | None = None) -> ChatReply:
        if self.primary.configured and not self._breaker_open():
            try:
                reply = self.primary.complete(system, user, tools, history=history, session_key=session_key)
                self._record_success()
                return reply
            except ProviderError as err:
                self._record_failure(err.kind)
                if not self.fallback.configured:
                    raise
        if self.fallback.configured:
            return self.fallback.complete(system, user, tools, history=history)
        raise ProviderError("http")

    def complete_stream(self, system: str, user: str, tools: list[dict[str, Any]],
                        history: tuple[tuple[str, str], ...] = (),
                        *, session_key: str | None = None) -> Iterator[ChatReply]:
        if self.primary.configured and not self._breaker_open():
            emitted = False
            try:
                for chunk in self.primary.complete_stream(system, user, tools, history=history,
                                                          session_key=session_key):
                    emitted = True
                    yield chunk
                self._record_success()
                return
            except ProviderError as err:
                self._record_failure(err.kind)
                if emitted or not self.fallback.configured:
                    raise
        if self.fallback.configured:
            yield from self.fallback.complete_stream(system, user, tools, history=history)
            return
        raise ProviderError("http")

    def complete_vision(self, system: str, prompt: str, image_b64: str,
                        mime_type: str = "image/jpeg") -> ChatReply:
        if not self.primary.configured or not self.primary.vision_enabled or self._breaker_open():
            raise ProviderError("http")
        try:
            reply = self.primary.complete_vision(system, prompt, image_b64, mime_type=mime_type)
            self._record_success()
            return reply
        except ProviderError as err:
            self._record_failure(err.kind)
            raise

    def test_connection(self) -> dict[str, Any]:
        if self.primary.configured:
            res = self.primary.test_connection()
            if res.get("ok"):
                self._record_success()
            return res
        return {"ok": False, "engine": "none", "model": "", "elapsed_ms": 0, "error": "not_configured"}
