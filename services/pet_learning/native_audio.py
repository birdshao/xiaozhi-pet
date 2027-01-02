"""V31 Phase 3: Full Native Audio Understanding & Cached Expressive Gemini TTS.

Uses the fastest benchmarked models verified on CT 108:
- Native audio understanding: ``gemini-4-hydrogen`` (3.19s, strict JSON mode).
- Expressive live TTS: ``gemini-3.8-flash-lite-tts`` (3.11s) with SHA-256 disk
  caching (sub-5ms on repeat, 0 quota), falling back to ``gemini-3.8-flash-tts``
  and then ``edge-tts`` wrapped as standard 24 kHz mono PCM16 WAV.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable

from . import book_pipeline, chat_rules
from .progressive_studio import _pcm16_to_wav_bytes, _wav_bytes_to_pcm24k_mono

log = logging.getLogger("pet_learning.native_audio")

TTS_LITE_MODEL = "gemini-3.8-flash-lite-tts"
MAX_AUDIO_BYTES = int(1.5 * 1024 * 1024)
MIN_AUDIO_BYTES = 100
MAX_TTS_CACHE_FILES = 200
ALLOWED_EMOTIONS = frozenset({"happy", "curious", "sleepy", "sad", "calm"})
ALLOWED_VOICES = frozenset({"Aoede", "Puck", "Kore", "Charon", "Leda"})
STYLE_PROMPTS: dict[str, str] = {
    "warm": "用温柔可爱、适合陪3岁小朋友说话的语气朗读：",
    "excited": "用开心雀跃、充满活力的童趣语气朗读：",
    "bedtime": "用轻柔缓慢、哄睡晚安的温暖语气朗读：",
}
EMOTION_TO_STYLE: dict[str, str] = {
    "happy": "excited",
    "curious": "excited",
    "sleepy": "bedtime",
    "sad": "warm",
    "calm": "warm",
}
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def _extract_audio_bytes_from_resp(data: dict[str, Any]) -> tuple[bytes, str] | None:
    for c in (data.get("candidates") or [])[:1]:
        for pt in (c.get("content") or {}).get("parts") or []:
            inl = pt.get("inlineData") or pt.get("inline_data")
            if isinstance(inl, dict) and inl.get("data"):
                try:
                    raw = base64.b64decode(str(inl["data"]))
                    mime = str(inl.get("mimeType") or inl.get("mime_type") or "audio/wav")
                    if raw:
                        return raw, mime
                except ValueError:
                    return None
    return None


def _extract_text_from_resp(data: dict[str, Any]) -> str:
    parts: list[str] = []
    for c in (data.get("candidates") or [])[:1]:
        for pt in (c.get("content") or {}).get("parts") or []:
            if isinstance(pt.get("text"), str):
                parts.append(pt["text"])
    return "".join(parts).strip()


class NativeAudioPipeline:
    """Thread-safe native audio understanding and SHA-256 cached expressive TTS."""

    def __init__(
        self,
        cache_dir: str | Path,
        hub: Any,
        memory_store: Any,
        router_getter: Callable[[], Any],
        *,
        agent_getter: Callable[[], Any] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.cache_dir = Path(cache_dir).resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.hub = hub
        self.memory_store = memory_store
        self._router_getter = router_getter
        self._agent_getter = agent_getter
        self._clock = clock
        self._cache_lock = threading.Lock()

    def _router(self) -> Any:
        try:
            return self._router_getter()
        except Exception:  # noqa: BLE001
            return None

    def _evict_cache_if_needed(self) -> None:
        files = [p for p in self.cache_dir.glob("*.wav") if p.is_file()]
        if len(files) <= MAX_TTS_CACHE_FILES:
            return
        files.sort(key=lambda p: p.stat().st_mtime)
        for p in files[: len(files) - MAX_TTS_CACHE_FILES]:
            try:
                p.unlink()
            except OSError:
                pass

    def understand_audio_turn(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/wav",
        *,
        terminal_id: str = "tv-aris780d",
        scene: str = "Home",
        speaker_name: str = "",
        expected_english: str = "",
        run_agent: bool = False,
    ) -> dict[str, Any]:
        if not audio_bytes or len(audio_bytes) < MIN_AUDIO_BYTES or len(audio_bytes) > MAX_AUDIO_BYTES:
            raise ValueError("INVALID_AUDIO_SIZE")
        router = self._router()
        if router is None or not getattr(router, "configured", False):
            return {"ok": False, "source": "unconfigured"}
        if not router.try_consume("audio"):
            return {"ok": False, "source": "quota_exhausted"}

        state = self.hub.get_state() if self.hub is not None else {}
        child = (speaker_name or state.get("child_name") or "宝宝")[:16]
        mem_ctx = self.memory_store.format_prompt_context(scene) if self.memory_store is not None else ""
        en_hint = (
            f"孩子正在尝试朗读英文目标「{expected_english[:24]}」，请给出温柔发音鼓励分(0..100)和一句小提示。"
            if expected_english.strip()
            else "如果不是英文跟读练习，pronunciation_score填0，pronunciation_tip填空字符串。"
        )
        sys_prompt = (
            f"你是同时住在客厅电视和5.65寸墨水屏里的小橘猫「团团」，正在直接聆听3到6岁{child}的原声。"
            "请仔细听懂童声、中英混说和情绪。若是纯环境噪音或无人说话，transcript 必须返回空字符串。"
            f"{en_hint}"
            "只输出严格JSON（不要解释或代码块）："
            '{"transcript":"孩子实际说的话","emotion":"happy|curious|sleepy|sad|calm",'
            '"pronunciation_score":0,"pronunciation_tip":"","reply":"温柔简短口语回应不超过55字","action_hint":""}。'
            "reply 绝不使用Markdown、表情符号、网址或电话。"
            + (f"\n{mem_ctx}" if mem_ctx else "")
        )
        b64 = base64.b64encode(audio_bytes).decode("ascii")
        payload = {
            "contents": [{"parts": [
                {"inlineData": {"mimeType": mime_type, "data": b64}},
                {"text": f"当前场景：{scene[:32]}。请识别孩子刚才说的话并回应。"},
            ]}],
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        data = router._post_model(router.fast_model, "generateContent", payload, 8.0)
        if not isinstance(data, dict):
            return {"ok": False, "source": "fallback"}
        raw = _extract_text_from_resp(data)
        m = _CODE_FENCE_RE.fullmatch(raw)
        if m:
            raw = m.group(1).strip()
        try:
            parsed = json.loads(raw)
        except ValueError:
            log.warning("native_audio invalid_json")
            return {"ok": False, "source": "fallback"}
        if not isinstance(parsed, dict):
            return {"ok": False, "source": "fallback"}

        transcript = str(parsed.get("transcript") or "").strip()[:160]
        if transcript and chat_rules.check_input(transcript):
            return {
                "ok": True,
                "transcript": "",
                "emotion": "calm",
                "pronunciation_score": 0,
                "pronunciation_tip": "",
                "reply": "我们换个更安全好玩的话题吧！",
                "action_hint": "",
                "source": "guard",
            }
        emotion = str(parsed.get("emotion") or "calm").strip().lower()
        if emotion not in ALLOWED_EMOTIONS:
            emotion = "calm"
        try:
            score = max(0, min(100, int(parsed.get("pronunciation_score") or 0)))
        except (TypeError, ValueError):
            score = 0
        raw_tip = str(parsed.get("pronunciation_tip") or "").strip()[:60]
        tip = ""
        if raw_tip:
            ctip, _ = chat_rules.check_output(raw_tip, truncated=False)
            tip = ctip or ""
        raw_reply = str(parsed.get("reply") or "").strip()[:120]
        reply = ""
        if raw_reply:
            crep, _ = chat_rules.check_output(raw_reply, truncated=False)
            reply = crep or ""
        action_hint = str(parsed.get("action_hint") or "").strip()[:32]

        if transcript and self.memory_store is not None:
            self.memory_store.record_episode_async(
                terminal_id[:40],
                "voice",
                f"（{emotion}）说「{transcript[:36]}」",
            )
        tts_style = EMOTION_TO_STYLE.get(emotion, "warm")
        executed_tools: list[dict[str, Any]] = []
        if transcript and (run_agent or bool(action_hint)) and callable(self._agent_getter):
            agent = self._agent_getter()
            if agent is not None:
                try:
                    ag_res = agent.run_child_turn(
                        terminal_id[:40],
                        transcript,
                        speaker_name=speaker_name,
                        emotion=emotion,
                    )
                    if isinstance(ag_res, dict) and ag_res.get("ok"):
                        executed_tools = list(ag_res.get("executed_tools") or [])
                        ag_reply = str(ag_res.get("reply") or "").strip()
                        if ag_reply and (executed_tools or not reply):
                            reply = ag_reply
                except Exception:  # noqa: BLE001 - preserve native audio reply on agent failure
                    log.warning("native_audio agent_bridge_failed", exc_info=True)
        return {
            "ok": True,
            "transcript": transcript,
            "emotion": emotion,
            "tts_style": tts_style,
            "pronunciation_score": score,
            "pronunciation_tip": tip,
            "reply": reply,
            "action_hint": action_hint,
            "executed_tools": executed_tools,
            "model": router.fast_model,
            "source": "gemini_native_audio",
        }

    def synthesize_expressive_wav(
        self,
        text: str,
        *,
        voice_name: str = "Aoede",
        style: str = "warm",
    ) -> tuple[bytes, str] | None:
        raw = str(text or "").strip()[:180]
        if not raw:
            return None
        cleaned, _ = chat_rules.check_output(raw, truncated=False)
        spoken = cleaned or raw
        voice = voice_name if voice_name in ALLOWED_VOICES else "Aoede"
        st_key = style if style in STYLE_PROMPTS else "warm"

        cache_key = hashlib.sha256(f"{voice}|{st_key}|{spoken}".encode("utf-8")).hexdigest()[:24]
        cache_path = self.cache_dir / f"{cache_key}.wav"
        with self._cache_lock:
            if cache_path.is_file() and cache_path.stat().st_size > 44:
                return cache_path.read_bytes(), "cache"

        router = self._router()
        if router is not None and getattr(router, "configured", False) and router.try_consume("tts"):
            # Note: gemini-3.8-flash(-lite)-tts reads Chinese instruction prefixes aloud,
            # so pass only the clean spoken sentence here.
            payload = {
                "contents": [{"parts": [{"text": spoken}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
                },
            }
            for model_name, src_tag in ((TTS_LITE_MODEL, "gemini_tts_lite"), (router.tts_model, "gemini_tts")):
                data = router._post_model(model_name, "generateContent", payload, 12.0)
                if not isinstance(data, dict):
                    continue
                aud = _extract_audio_bytes_from_resp(data)
                if not aud:
                    continue
                raw_aud = aud[0]
                # Normalize to standard 24 kHz mono PCM16 WAV for universal Android MediaPlayer compatibility.
                pcm24 = _wav_bytes_to_pcm24k_mono(raw_aud, max_bytes=24000 * 2 * 18)
                wav_out = _pcm16_to_wav_bytes(pcm24, 24000) if pcm24 else (raw_aud if raw_aud[:4] == b"RIFF" else None)
                if wav_out:
                    with self._cache_lock:
                        tmp = cache_path.with_suffix(".wav.tmp")
                        tmp.write_bytes(wav_out)
                        tmp.replace(cache_path)
                        self._evict_cache_if_needed()
                    return wav_out, src_tag

        # Free edge-tts fallback (never interrupts child playback even when quota is exhausted).
        edge_pcm = book_pipeline._synthesize_page_tts(spoken, timeout_s=6.0)
        if edge_pcm:
            return _pcm16_to_wav_bytes(edge_pcm, 24000), "edge_tts_fallback"
        return None
