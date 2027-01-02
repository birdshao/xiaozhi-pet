"""Opt-in child ASR guard for xinnan-tech/xiaozhi-esp32-server.

Installed into upstream plugins_func/functions/child_voice_guard.py by the
local overlay script. Non-child mode is an exact no-op. Child mode MUST
consume every ASR utterance, including errors, so arbitrary transcripts
never fall through to normal LLM streaming and unreviewed TTS.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import uuid
from urllib.parse import urlsplit
import httpx

REVIEWED_FALLBACK = "我们可以看看绘本，或者请家人一起聊聊这个问题。"
NO_SERVICE = "现在还不能语音聊天，我们可以先用按键和小宠物玩。"
NOT_BOUND = "请让家长帮忙连接儿童模式。"
LOCAL_ACTION_HINT = "我听到了，我们用设备上的按键完成这个动作吧。"
GOODBYE = "我们下次再聊吧，拜拜。"
OTA_NO_FIRMWARE = "当前没有待安装的新固件哦。"
OTA_HOT_PHRASES = frozenset({
    "升级固件", "固件升级", "更新固件", "固件更新",
    "空中升级", "检查更新", "检查固件更新", "开始升级",
})
OTA_BOARD_MODEL = "esp32-s3-epaper-3.97"
OTA_BOARD_MODEL_AUDIO565 = "esp32-s3-audio-board"
_OTA_TRIM_RE = re.compile(r"[\s，。！？、,.!?~～]+")
# Ends a run of unclear turns: also tells the child how to get the pet back.
UNCLEAR_GOODBYE = "想找我就再叫我一声哦，拜拜。"
# PetLearning may wait up to 6 s for the open-chat model (S6); fixed answers come back at once.
SERVICE_TIMEOUT_S = 9.0

# local_command: the device's MCP tool self.pet.request(action) decides (ADR-008:
# the fixed-command matcher proposes, PetCore on the board executes). Upstream keys
# device tools by their sanitised name (core.utils.util.sanitize_tool_name).
PET_REQUEST_TOOL = "self_pet_request"
DEVICE_TIMEOUT_S = 3
# Upstream drops audio whose sentence_id is not the current one: wait for a
# sentence still playing before starting ours (bounded).
SPEAK_WAIT_S = 4.0
SPEAK_WAIT_STEP_S = 0.1
# Room noise keeps an auto-listening board sending ASR text, and each one used to get
# "没听清" back, so the chat never ended (2026-11-09 serial log). After this many
# no-intent replies in a row the guard says goodbye and ends the chat. no_match is also
# a real question the pet cannot answer (open chat off), so a child gets two of those
# and a third try before the goodbye (docs/SERVER_S5.md, "会话结束").
UNCLEAR_LIMIT = 3
# PetLearning reasons that mean "no valid intent" (noise, mis-heard speech). Other
# fallback kinds (quiz / story prompts, open-chat errors) are real turns and do not count.
_UNCLEAR_REASONS = ("no_match", "text_invalid")
_log = logging.getLogger(__name__)
_ACTION_RE = re.compile(r"[A-Z_]{1,15}")
# What the pet answered decides the sentence: the server's reviewed sentence only
# when the device accepted; otherwise one of these fixed sentences.
DEVICE_OK = "好的。"
DEVICE_PENDING = "好的，我们试试看。"
DEVICE_ALREADY = "我们已经在这里啦。"
DEVICE_QUIET = "现在是安静时间，我们等一会儿再玩吧。"
DEVICE_LOW_BATTERY = "团团有点没电了，请大人帮忙充上电吧。"
DEVICE_NOT_IN_READER = "我们先打开绘本，再来翻页吧。"
DEVICE_NOT_NOW = "现在还不行哦，我们等一会儿再试吧。"
_ACCEPTED = ("done", "deferred")
_DEVICE_SENTENCES = {
    "pending": DEVICE_PENDING, "already": DEVICE_ALREADY, "quiet": DEVICE_QUIET,
    "low_battery": DEVICE_LOW_BATTERY, "not_in_reader": DEVICE_NOT_IN_READER,
    "busy": DEVICE_NOT_NOW, "no_book": DEVICE_NOT_NOW, "rejected": DEVICE_NOT_NOW,
    "parent": DEVICE_NOT_NOW, "off": DEVICE_NOT_NOW, "ignored": DEVICE_NOT_NOW,
    "expired": DEVICE_NOT_NOW, "no_clock": DEVICE_NOT_NOW, "no_battery": DEVICE_NOT_NOW,
}


def child_mode_enabled() -> bool:
    return os.getenv("KID_PET_CHILD_MODE", "").strip() == "1"


# open_chat: a GLM answer PetLearning already passed through its local hard rules (S6, ADR-015).
_ALLOWED_KINDS = ("fixed", "approved_content", "fallback", "open_chat")
# Upstream's no-voice timeout feeds this text to chat as if the child said it
# (receiveAudioHandle.no_voice_close_connect). The overlay ends the chat silently in
# child mode and the config disables it; this is the third line of defence.
_UPSTREAM_END_PROMPT = "请你以```时间过得真快```未来头，用富有感情、依依不舍的话来结束这场对话吧。！"
_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
_REAL_ASYNC_CLIENT = httpx.AsyncClient
_GUARD_HTTP_CLIENTS: dict[int, httpx.AsyncClient] = {}


def _shared_http_client() -> httpx.AsyncClient | None:
    """Reuse a keep-alive AsyncClient per event loop in production; skip if tests patch httpx.AsyncClient."""
    if httpx.AsyncClient is not _REAL_ASYNC_CLIENT:
        return None
    loop_id = id(asyncio.get_running_loop())
    client = _GUARD_HTTP_CLIENTS.get(loop_id)
    if client is None or client.is_closed:
        client = _REAL_ASYNC_CLIENT(
            timeout=httpx.Timeout(SERVICE_TIMEOUT_S, connect=1.0),
            follow_redirects=False,
            trust_env=False,
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4, keepalive_expiry=60.0),
        )
        _GUARD_HTTP_CLIENTS[loop_id] = client
    return client


def _approved_local_url() -> str | None:
    """Loopback, or a literal private/link-local IP (e.g. a pinned compose address).

    No hostnames beyond loopback: a name could resolve to any LAN device, and
    configuration must not be able to send child text or the token elsewhere.
    """
    raw = os.getenv("KID_PET_API_URL", "http://127.0.0.1:8765").rstrip("/")
    try:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower()
        parsed.port  # noqa: B018 - raises ValueError on a malformed port
    except ValueError:
        return None
    if host not in _LOOPBACK_HOSTS:
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return None
        if not (address.is_private or address.is_link_local) or address.is_unspecified:
            return None
    if (parsed.scheme != "http" or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
        return None
    return raw


class _Unclear(str):
    """A sentence that answered no valid intent (fallback, service down, not bound)."""


class _Closing(str):
    """A valid reply after which the chat ends (quiet hours: every utterance gets it)."""


class _Command:
    """A signed local_command: the action name and the server's reviewed sentence."""

    def __init__(self, action: str, spoken):
        self.action = action
        self.spoken = spoken if isinstance(spoken, str) and 0 < len(spoken) <= 320 else None


def _parse_reply_payload(data):
    """Validate a single PetLearning voice reply dict into a spoken reply or _Command."""
    if not isinstance(data, dict):
        return None
    kind, spoken = data.get("kind"), data.get("tts_text")
    if kind == "local_command":
        action = data.get("action")
        if not isinstance(action, str) or not _ACTION_RE.fullmatch(action):
            return None
        return _Command(action, spoken)
    if kind in _ALLOWED_KINDS and isinstance(spoken, str) and 0 < len(spoken) <= 320:
        if kind == "fallback" and data.get("reason") in _UNCLEAR_REASONS:
            return _Unclear(spoken)
        if data.get("reason") in ("quiet_hours", "goodbye"):
            return _Closing(spoken)
        return spoken
    return None


def _verify_ndjson_line(line: str, token: str, turn_id: str) -> dict | None:
    """Parse and verify HMAC-SHA256 for one NDJSON line: {'payload': {...}, 'sig': hex}."""
    try:
        envelope = json.loads(line)
    except ValueError:
        return None
    if not isinstance(envelope, dict):
        return None
    payload = envelope.get("payload")
    sig = envelope.get("sig")
    if not isinstance(payload, dict) or not isinstance(sig, str):
        return None
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    expected = hmac.new(
        token.encode("utf-8"),
        turn_id.encode("ascii") + b"\n" + canonical,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    return payload


def _allowed_upstream_ids() -> frozenset[str]:
    """Comma-separated MAC/device IDs sharing one business device profile."""
    raw = os.getenv("KID_PET_UPSTREAM_DEVICE_ID", "")
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def _is_bound_upstream_device(conn) -> bool:
    allowed = _allowed_upstream_ids()
    dev = getattr(conn, "device_id", None)
    if not allowed or not isinstance(dev, str) or not dev.strip():
        return False
    return dev.strip().lower() in allowed


_VISION_PHRASES = (
    "看看这是什么", "帮我看看", "帮我看一下", "拍张照", "拍照识物",
    "看这幅画", "看看我画的", "这是什么东西", "瞧瞧这是什么",
)
_VISION_TOOLS = ("self_camera_take_photo", "self.camera.take_photo")


async def _try_handle_camera_explain(conn, text: str, turn: int) -> bool:
    """When child asks to look at an object/drawing and the board exposes a camera tool, call it."""
    if not isinstance(text, str):
        return False
    cleaned = _OTA_TRIM_RE.sub("", text.strip())
    if not any(phrase in cleaned for phrase in _VISION_PHRASES):
        return False
    if not _is_bound_upstream_device(conn):
        return False
    client = getattr(conn, "mcp_client", None)
    if client is None or not hasattr(client, "has_tool"):
        return False
    tool_name = next((name for name in _VISION_TOOLS if client.has_tool(name)), None)
    if tool_name is None:
        return False
    from core.providers.tools.device_mcp import mcp_handler
    try:
        invoker = mcp_handler.call_mcp_tool
        raw = await invoker(conn, client, tool_name, {"question": text.strip()[:80]}, timeout=18.0)
        answer = json.loads(raw) if isinstance(raw, str) else raw
        spoken = ""
        if isinstance(answer, dict):
            spoken = str(answer.get("text") or "").strip()
        if not spoken:
            spoken = "团团看到啦，真有意思！我们一起仔细看看它吧。"
        await _speak(conn, spoken[:90], turn)
        return True
    except Exception:  # noqa: BLE001 - fall back to normal voice turn if camera fails
        return False


_TV_LAUNCH_RULES = (
    (("去电视上画画", "大电视画画", "在电视上画画", "电视涂鸦"), "OpenMagicDraw", "好呀，团团已经帮你打开大电视画画啦！"),
    (("去电视上跳体感", "去电视上玩游戏", "大电视运动", "电视跳体感", "大电视玩游戏"), "OpenSportHub", "太棒啦，大电视的体感运动已经打开啦！"),
    (("去电视上看绘本", "大电视看绘本", "去电视上看书", "大电视看书"), "OpenBookShelf", "好呀，大电视绘本架已经为你打开啦！"),
    (("去电视上敲鼓", "大电视敲鼓", "去电视上玩音乐", "大电视玩音乐"), "OpenRhythmBand", "咚咚咚，大电视节奏乐队准备好啦！"),
    (("去电视上学数学", "大电视学数学", "电视思维课"), "OpenLogicMath", "好呀，大电视的数学小游戏打开啦！"),
    (("去电视上看词卡", "大电视学英语", "电视双语闪卡"), "OpenFlashcards", "好呀，大电视双语词卡已经打开啦！"),
    (("去电视上照顾团团", "大电视喂团团"), "OpenCare", "喵呜，我在大电视里等你来照顾我啦！"),
    (("去电视上寻宝", "大电视寻宝", "电视找东西"), "OpenTreasureHunt", "太好玩啦，大电视的实物寻宝游戏开始咯！"),
)

_V32_AGENT_TRIGGERS = (
    "投到电视", "投屏到电视", "放到电视上看", "投屏电视",
    "帮我画一本", "画一本绘本", "编一本绘本", "创作绘本",
    "随身寻宝", "小板子寻宝", "用板子寻宝",
    "记住我喜欢", "记住我不喜欢", "记住今天", "帮我记住",
    "电视黑屏听", "电视闭眼听", "电视先睡觉", "让电视睡觉",
)


async def _try_handle_v32_agent(conn, text: str, turn: int) -> bool:
    """Route explicit cross-terminal / memory / AI-storybook requests from the 5.65" board into V31/V32 AgentBrain."""
    if not isinstance(text, str):
        return False
    cleaned = _OTA_TRIM_RE.sub("", text.strip())
    if not any(kw in cleaned for kw in _V32_AGENT_TRIGGERS):
        return False
    if not _is_bound_upstream_device(conn):
        return False
    base = _approved_local_url()
    token = os.getenv("KID_PET_VOICE_TOKEN", "")
    if not base or len(token) < 32:
        return False
    payload = {
        "terminal_id": "board_565",
        "question": text.strip()[:200],
    }
    headers = {"Authorization": f"Bearer {token}", "X-Pet-Device-Id": "board_565"}
    try:
        client = _shared_http_client()
        if client is not None:
            resp = await client.post(f"{base}/v1/brain/agent", json=payload, headers=headers, timeout=9.0)
        else:
            import httpx
            async with httpx.AsyncClient(timeout=9.0) as tmp_client:
                resp = await tmp_client.post(f"{base}/v1/brain/agent", json=payload, headers=headers)
        if 200 <= resp.status_code < 300:
            data = resp.json()
            reply = str(data.get("reply") or "").strip()
            if data.get("ok") and reply:
                await _speak(conn, reply[:90], turn)
                return True
    except Exception:  # noqa: BLE001 - seamlessly fall back to standard voice turn
        logging.getLogger(__name__).warning("v32 agent bridge failed", exc_info=True)
    return False


async def _try_handle_tv_cross_launch(conn, text: str, turn: int) -> bool:
    """When child asks to open an activity on the living-room TV, dispatch handoff via PetLearning."""
    if not isinstance(text, str):
        return False
    cleaned = _OTA_TRIM_RE.sub("", text.strip())
    matched = next(
        ((action, spoken) for phrases, action, spoken in _TV_LAUNCH_RULES if any(p in cleaned for p in phrases)),
        None,
    )
    if matched is None:
        return False
    if not _is_bound_upstream_device(conn):
        return False
    base = _approved_local_url()
    token = os.getenv("KID_PET_VOICE_TOKEN", "")
    if not base or len(token) < 32:
        return False
    action, spoken = matched
    payload = {
        "from_terminal": "board_565",
        "to_terminal": "tv-aris780d",
        "kind": "tv_launch",
        "payload": {"action": action},
    }
    headers = {"Authorization": f"Bearer {token}", "X-Pet-Device-Id": "board_565"}
    try:
        client = _shared_http_client()
        if client is not None:
            resp = await client.post(f"{base}/v1/hub/handoff", json=payload, headers=headers, timeout=4.0)
        else:
            import httpx
            async with httpx.AsyncClient(timeout=4.0) as tmp_client:
                resp = await tmp_client.post(f"{base}/v1/hub/handoff", json=payload, headers=headers)
        if 200 <= resp.status_code < 300:
            await _speak(conn, spoken, turn)
            return True
    except Exception:  # noqa: BLE001 - fall back to normal voice turn if handoff fails
        logging.getLogger(__name__).warning("tv cross-launch handoff failed", exc_info=True)
    return False


async def _voice_reply(conn, text: str):
    """Forward the ASR text to PetLearning and return the sentence it chose.

    All decisions (commands, page Q&A, quiet hours, fallback) live server-side;
    this function holds no intent logic and never triggers a device action
    itself: a local_command comes back as a _Command for _carry_out().
    """
    business_id = os.getenv("KID_PET_BUSINESS_DEVICE_ID", "")
    token = os.getenv("KID_PET_VOICE_TOKEN", "")
    base = _approved_local_url()
    if (not business_id or len(token) < 32
            or not base or not _is_bound_upstream_device(conn)):
        return _Unclear(NOT_BOUND)
    if not isinstance(text, str):
        return _Unclear(REVIEWED_FALLBACK)
    turn_id = uuid.uuid4().hex
    try:
        shared = _shared_http_client()
        if shared is not None:
            response = await shared.post(
                base + "/v1/voice/" + business_id + "/turn",
                headers={"Authorization": "Bearer " + token},
                json={"text": text, "turn_id": turn_id},
            )
        else:
            async with httpx.AsyncClient(timeout=httpx.Timeout(SERVICE_TIMEOUT_S, connect=1.0),
                                         follow_redirects=False, trust_env=False) as client:
                response = await client.post(
                    base + "/v1/voice/" + business_id + "/turn",
                    headers={"Authorization": "Bearer " + token},
                    json={"text": text, "turn_id": turn_id},
                )
        response.raise_for_status()
        # The reply must be signed with the shared voice token over turn_id + body,
        # so only the real PetLearning service can make the pet speak.
        expected = hmac.new(token.encode("utf-8"), turn_id.encode("ascii") + b"\n" + response.content,
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, response.headers.get("x-voice-signature", "")):
            return _Unclear(NO_SERVICE)
        parsed = _parse_reply_payload(response.json())
        if parsed is not None:
            return parsed
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError):
        pass
    return _Unclear(NO_SERVICE)


async def _device_result(conn, action: str) -> str | None:
    """Ask the board's self.pet.request(action); its result token, or None."""
    client = getattr(conn, "mcp_client", None)
    if client is None or not client.has_tool(PET_REQUEST_TOOL):
        return None
    from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
    try:
        raw = await call_mcp_tool(conn, client, PET_REQUEST_TOOL, {"action": action},
                                  timeout=DEVICE_TIMEOUT_S)
        answer = json.loads(raw)
    except (TimeoutError, asyncio.TimeoutError):
        # The request went out: the board may have acted or deferred it.
        return "pending"
    except Exception:  # noqa: BLE001 - not ready, no tool, device error (isError), bad JSON
        return None
    if not isinstance(answer, dict) or answer.get("action") != action:
        return None
    result = answer.get("result")
    return result if result in _ACCEPTED or result in _DEVICE_SENTENCES else None


async def _carry_out(conn, command: _Command, turn: int) -> None:
    """Run on its own task: the device's reply arrives on the websocket loop."""
    try:
        await _carry_out_unsafe(conn, command, turn)
    except Exception:  # noqa: BLE001 - never leave an unhandled task error behind
        _log.exception("child guard: local_command %s failed", command.action)


def _closed(conn) -> bool:
    stop = getattr(conn, "stop_event", None)
    return bool(stop is not None and stop.is_set())


async def _carry_out_unsafe(conn, command: _Command, turn: int) -> None:
    result = await _device_result(conn, command.action)
    # deferred: a game / care screen opens once XiaoZhi is idle; pending: the board may
    # still defer it (a busy pet_input). V25: STOP_TALK and SLEEP_REQUEST also close cleanly
    # after speaking, while done UI/navigation actions keep the realtime conversation open.
    close = result in ("deferred", "pending") or (
        result == "done" and command.action in ("STOP_TALK", "SLEEP_REQUEST")
    )
    if result in _ACCEPTED:
        answer = command.spoken or DEVICE_OK
    else:
        answer = _DEVICE_SENTENCES.get(result, LOCAL_ACTION_HINT)
    waited = 0.0
    while getattr(conn, "client_is_speaking", False) and waited < SPEAK_WAIT_S and not _closed(conn):
        await asyncio.sleep(SPEAK_WAIT_STEP_S)
        waited += SPEAK_WAIT_STEP_S
    if _closed(conn):
        return
    await _speak(conn, answer, turn, close=close)


def _live(conn, turn: int) -> bool:
    """This turn is still the newest one and the child has not interrupted it."""
    return getattr(conn, "child_guard_turn", 0) == turn and not getattr(conn, "client_abort", False)


async def _speak(conn, answer: str, turn: int, *, close: bool = False) -> None:
    """Speak one reviewed sentence as its own turn: tts start, audio, tts stop.

    Upstream sends {"type":"tts","state":"start"} only from send_stt_message, i.e. on
    the normal chat path that the guard short-circuits; speak_txt alone sends just
    sentence_start + audio + stop. The board (xiaozhi-esp32 v2.5.2) enters speaking
    only on "start" and decodes downlink audio only while speaking, so without it every
    reply was shown as text, played silently, and the board stayed listening.

    The sentence is dropped when the child interrupted (abort) or spoke again (a newer
    turn) while the guard waited for PetLearning or the board. close (end the chat
    after this sentence) is set only once the sentence really plays: upstream's abort
    clears close_after_chat, and a flag left by a dropped sentence would end the next
    normal reply and disable the no-voice timeout.
    """
    # Imported lazily to avoid circular import when upstream loads the hook.
    from core.handle.intentHandler import speak_txt
    from core.handle.sendAudioHandle import send_tts_message
    if not _live(conn, turn):
        return
    conn.sentence_id = uuid.uuid4().hex
    await send_tts_message(conn, "start")
    if not _live(conn, turn):
        # An abort or a newer turn raced the start. Upstream's abort "stop" may have gone
        # out first and its TTS threads drop our sentence (no stop of their own): leave
        # the board out of speaking ourselves.
        await conn.websocket.send(json.dumps(
            {"type": "tts", "state": "stop", "session_id": getattr(conn, "session_id", None)}))
        conn.clearSpeakStatus()
        return
    conn.client_is_speaking = True  # as send_stt_message does; cleared by the "stop"
    if close:
        # Upstream closes the connection after this sentence's stop (sendAudioMessage, LAST).
        conn.close_after_chat = True
    speak_txt(conn, str(answer))


def _end_unclear_run(conn, answer):
    """Count no-intent replies in a row; the UNCLEAR_LIMIT-th says goodbye and ends the chat.

    Returns (answer, close).
    """
    if not isinstance(answer, _Unclear):
        conn.child_guard_unclear = 0
        # Quiet hours answer every utterance alike: say it once, then end the chat
        # (room noise at night would otherwise repeat it every few seconds).
        return answer, isinstance(answer, _Closing)
    count = getattr(conn, "child_guard_unclear", 0) + 1
    if count < UNCLEAR_LIMIT:
        conn.child_guard_unclear = count
        return answer, False
    conn.child_guard_unclear = 0
    _log.info("child guard: %d unclear turns in a row, ending the chat", count)
    return UNCLEAR_GOODBYE, True


def _is_end_prompt(conn, text) -> bool:
    if not isinstance(text, str):
        return False
    config = getattr(conn, "config", None)
    end = (config.get("end_prompt") if isinstance(config, dict) else None) or {}
    prompts = {_UPSTREAM_END_PROMPT, str(end.get("prompt") or "").strip()} - {""}
    return text.strip() in prompts


def _load_stream_tts(conn):
    """Load upstream TTS DTO classes when conn.tts supports multi-sentence streaming."""
    tts = getattr(conn, "tts", None)
    if tts is None or not hasattr(tts, "tts_one_sentence") or not hasattr(tts, "tts_text_queue"):
        return None
    try:
        from core.providers.tts.dto.dto import ContentType, SentenceType, TTSMessageDTO
    except ImportError:
        return None
    return ContentType, SentenceType, TTSMessageDTO


async def _begin_stream_tts(conn, turn: int, tts_dto) -> bool:
    """Start one multi-sentence TTS turn: send tts start and enqueue SentenceType.FIRST."""
    from core.handle.sendAudioHandle import send_tts_message
    ContentType, SentenceType, TTSMessageDTO = tts_dto
    if not _live(conn, turn):
        return False
    conn.sentence_id = uuid.uuid4().hex
    await send_tts_message(conn, "start")
    if not _live(conn, turn):
        await conn.websocket.send(json.dumps(
            {"type": "tts", "state": "stop", "session_id": getattr(conn, "session_id", None)}))
        conn.clearSpeakStatus()
        return False
    conn.client_is_speaking = True
    if hasattr(conn.tts, "tts_audio_first_sentence"):
        conn.tts.tts_audio_first_sentence = True
    conn.tts.tts_text_queue.put(
        TTSMessageDTO(
            sentence_id=conn.sentence_id,
            sentence_type=SentenceType.FIRST,
            content_type=ContentType.ACTION,
        )
    )
    return True


def _push_stream_sentence(conn, text: str, tts_dto) -> None:
    ContentType, _, _ = tts_dto
    conn.tts.tts_one_sentence(conn, ContentType.TEXT, content_detail=text)


def _end_stream_tts(conn, turn: int, tts_dto, *, close: bool = False,
                    sentence_id: str | None = None) -> None:
    ContentType, SentenceType, TTSMessageDTO = tts_dto
    if close and _live(conn, turn):
        conn.close_after_chat = True
    sid = sentence_id if sentence_id is not None else conn.sentence_id
    conn.tts.tts_text_queue.put(
        TTSMessageDTO(
            sentence_id=sid,
            sentence_type=SentenceType.LAST,
            content_type=ContentType.ACTION,
        )
    )


async def _dispatch_single_reply(conn, reply, turn: int) -> None:
    if not _live(conn, turn):
        return
    answer, close = _end_unclear_run(conn, reply)
    if isinstance(answer, _Command):
        conn.child_guard_task = asyncio.get_running_loop().create_task(_carry_out(conn, answer, turn))
        return
    await _speak(conn, answer, turn, close=close)


async def _handle_stream_turn(conn, text: str, turn: int, client: httpx.AsyncClient) -> bool:
    """Stream NDJSON sentences from /v1/voice/{id}/turn/stream into one TTS turn.

    Returns True if handled; False when caller should fall back cleanly to /turn
    (e.g. 404 on an older PetLearning server or conn.tts lacks streaming hooks).
    """
    tts_dto = _load_stream_tts(conn)
    if tts_dto is None:
        return False
    business_id = os.getenv("KID_PET_BUSINESS_DEVICE_ID", "")
    token = os.getenv("KID_PET_VOICE_TOKEN", "")
    base = _approved_local_url()
    if (not business_id or len(token) < 32
            or not base or not _is_bound_upstream_device(conn)):
        await _dispatch_single_reply(conn, _Unclear(NOT_BOUND), turn)
        return True
    if not isinstance(text, str):
        await _dispatch_single_reply(conn, _Unclear(REVIEWED_FALLBACK), turn)
        return True

    turn_id = uuid.uuid4().hex
    stream_started = False
    stream_sentence_id: str | None = None
    close_after = False
    try:
        async with client.stream(
            "POST",
            base + "/v1/voice/" + business_id + "/turn/stream",
            headers={"Authorization": "Bearer " + token},
            json={"text": text, "turn_id": turn_id},
        ) as response:
            if response.status_code == 404:
                return False
            response.raise_for_status()
            async for raw_line in response.aiter_lines():
                line = raw_line.strip()
                if not line:
                    continue
                if not _live(conn, turn):
                    break
                payload = _verify_ndjson_line(line, token, turn_id)
                if payload is None:
                    if not stream_started:
                        await _dispatch_single_reply(conn, _Unclear(NO_SERVICE), turn)
                        return True
                    break
                parsed = _parse_reply_payload(payload)
                if parsed is None:
                    if not stream_started:
                        await _dispatch_single_reply(conn, _Unclear(NO_SERVICE), turn)
                        return True
                    break
                if not stream_started:
                    answer, close = _end_unclear_run(conn, parsed)
                    if isinstance(answer, _Command):
                        conn.child_guard_task = asyncio.get_running_loop().create_task(
                            _carry_out(conn, answer, turn)
                        )
                        return True
                    if not await _begin_stream_tts(conn, turn, tts_dto):
                        return True
                    stream_started = True
                    stream_sentence_id = conn.sentence_id
                    close_after = close
                    _push_stream_sentence(conn, str(answer), tts_dto)
                else:
                    if isinstance(parsed, (_Command, _Unclear)):
                        break
                    if isinstance(parsed, _Closing):
                        close_after = True
                    _push_stream_sentence(conn, str(parsed), tts_dto)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError):
        if not stream_started:
            await _dispatch_single_reply(conn, _Unclear(NO_SERVICE), turn)
            return True
    finally:
        if stream_started:
            _end_stream_tts(conn, turn, tts_dto, close=close_after, sentence_id=stream_sentence_id)
    if not stream_started:
        await _dispatch_single_reply(conn, _Unclear(NO_SERVICE), turn)
    return True


def _latest_ota_firmware(bin_dir: str | Path | None = None,
                         board_model: str = OTA_BOARD_MODEL) -> tuple[str, str] | None:
    """Return (version, filename) of the newest hosted OTA binary for board_model, or None."""
    directory = Path(bin_dir or os.getenv("PET_OTA_BIN_DIR") or (Path.cwd() / "data" / "bin"))
    if not directory.is_dir():
        return None
    prefix = f"{board_model}_"
    best: tuple[tuple[int, ...], str, str] | None = None
    for path in directory.glob(f"{prefix}*.bin"):
        if path.name.endswith(".tmp") or not path.is_file():
            continue
        ver = path.name[len(prefix):-4]
        parts = re.findall(r"\d+", ver)
        if not parts:
            continue
        key = tuple(int(p) for p in parts)
        if best is None or key > best[0]:
            best = (key, ver, path.name)
    return (best[1], best[2]) if best is not None else None


def _ota_download_base(conn) -> str | None:
    """Derive http(s)://host:port for /xiaozhi/ota/download/ from config websocket URL or env."""
    env_base = os.getenv("PET_OTA_DOWNLOAD_BASE", "").strip().rstrip("/")
    if env_base.startswith(("http://", "https://")):
        return env_base
    cfg = getattr(conn, "config", None) or {}
    ws_url = str((cfg.get("server") or {}).get("websocket") or "").strip()
    if ws_url:
        parsed = urlsplit(ws_url)
        if parsed.scheme in ("ws", "wss") and parsed.netloc:
            scheme = "https" if parsed.scheme == "wss" else "http"
            return f"{scheme}://{parsed.netloc}"
    origin = os.getenv("KID_PET_PUBLIC_ORIGIN", "").strip().rstrip("/")
    if origin.startswith(("http://", "https://")):
        return origin
    return None


def _resolve_ota_board_model(conn) -> str:
    """Resolve exact OTA board model per connected device to prevent cross-board flashing."""
    for attr in ("board_type", "board_model"):
        val = getattr(conn, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    headers = getattr(conn, "headers", None)
    if isinstance(headers, dict):
        for hk in ("board-type", "Board-Type", "x-board-model", "X-Board-Model"):
            hv = headers.get(hk)
            if isinstance(hv, str) and hv.strip():
                return hv.strip()
    dev = str(getattr(conn, "device_id", "") or "").strip().lower()
    raw_map = os.getenv("PET_OTA_BOARD_MAP", "").strip()
    if dev and raw_map:
        for entry in raw_map.split(","):
            k, sep, v = entry.partition("=")
            if sep and k.strip().lower() == dev and v.strip():
                return v.strip()
    # Hardware capability discriminator: the 5.65" audio board exposes OV2640 camera MCP tool;
    # the 3.97" e-paper board has no camera.
    client = getattr(conn, "mcp_client", None)
    if client is not None and hasattr(client, "has_tool"):
        if any(client.has_tool(name) for name in _VISION_TOOLS):
            return OTA_BOARD_MODEL_AUDIO565
    return OTA_BOARD_MODEL


async def _try_handle_hot_ota(conn, text: str, turn: int) -> bool:
    """Trigger in-place Wi-Fi OTA via device MCP self.upgrade_firmware on explicit phrase."""
    if not isinstance(text, str):
        return False
    normalized = _OTA_TRIM_RE.sub("", text.strip())
    if normalized not in OTA_HOT_PHRASES:
        return False
    if not _is_bound_upstream_device(conn):
        await _dispatch_single_reply(conn, _Unclear(NOT_BOUND), turn)
        return True
    board_model = _resolve_ota_board_model(conn)
    latest = _latest_ota_firmware(board_model=board_model)
    base = _ota_download_base(conn)
    client = getattr(conn, "mcp_client", None)
    if latest is None or not base or client is None:
        await _speak(conn, OTA_NO_FIRMWARE, turn)
        return True
    version, fname = latest
    url = f"{base}/xiaozhi/ota/download/{fname}"
    await _speak(conn, f"收到，马上无线升级到{version}，稍等十几秒就会自动重启哦。", turn)

    async def _push_upgrade() -> None:
        try:
            await asyncio.sleep(1.2)
            if not _live(conn, turn):
                return
            from core.providers.tools.device_mcp.mcp_handler import send_mcp_message
            req_id = await client.get_next_id()
            payload = {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {
                    "name": "self.upgrade_firmware",
                    "arguments": {"url": url},
                },
            }
            await send_mcp_message(conn, payload)
        except Exception:  # noqa: BLE001 - best-effort OTA trigger; never crash chat loop
            logging.getLogger(__name__).warning("hot OTA MCP dispatch failed", exc_info=True)

    conn.child_guard_task = asyncio.get_running_loop().create_task(_push_upgrade())
    return True


async def handle_child_guard(conn, text: str) -> bool:
    """Called before normal XiaoZhi LLM intent/chat path.

    True => ASR consumed; upstream must NOT forward raw text to ordinary LLM.
    False => only when child mode is explicitly disabled.
    """
    if not child_mode_enabled():
        return False
    # A newer utterance wins: the previous command's sentence must neither play
    # over this one nor end the chat after it.
    previous = getattr(conn, "child_guard_task", None)
    if previous is not None and not previous.done():
        previous.cancel()
    conn.child_guard_task = None
    # Every turn gets a number; only the newest may speak. A reply to an older turn
    # (still waiting for PetLearning when the child interrupted and spoke again) is stale.
    turn = getattr(conn, "child_guard_turn", 0) + 1
    conn.child_guard_turn = turn
    # Clear an earlier abort at the same point upstream's chat path does (startToChat
    # aborts a playing reply, then clears client_abort before answering). An abort that
    # arrives while this turn waits stays set and drops its sentence.
    conn.client_abort = False
    if _is_end_prompt(conn, text):
        # Not the child speaking: never forward upstream's model prompt to PetLearning.
        await _speak(conn, GOODBYE, turn)
        return True
    if await _try_handle_hot_ota(conn, text, turn):
        return True
    if await _try_handle_camera_explain(conn, text, turn):
        return True
    if await _try_handle_tv_cross_launch(conn, text, turn):
        return True
    if await _try_handle_v32_agent(conn, text, turn):
        return True
    shared = _shared_http_client()
    if shared is not None and await _handle_stream_turn(conn, text, turn, shared):
        return True
    reply = await _voice_reply(conn, text)
    await _dispatch_single_reply(conn, reply, turn)
    return True
