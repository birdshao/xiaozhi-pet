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
import threading
from collections.abc import Iterator
from time import monotonic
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
    return GlmProvider(settings)
