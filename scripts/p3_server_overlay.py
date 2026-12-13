#!/usr/bin/env python3
"""Narrow ASR guard overlay for an EXACT pinned upstream XiaoZhi server checkout.

No hardware I/O, no ASR/Opus protocol modifications. Dry-run unless --apply.
Run only on a disposable upstream server checkout (not production).
"""
from __future__ import annotations
import argparse
from pathlib import Path
import subprocess

PINNED_SERVER_COMMIT = "8f2dda09cf18f1c1ece0f906eee4cc2fabb7fb58"
ANCHOR = "    # 检查是否有明确的退出命令"
INSERT = """    # Child profile uses reviewed PetLearning text before any general LLM path.
    # Non-child profile: the guard returns False and upstream works unchanged.
    from plugins_func.functions.child_voice_guard import handle_child_guard
    if await handle_child_guard(conn, text):
        return True

"""


# ADR-008: the device tool self.pet.request is for the child guard only. Upstream
# lists every device MCP tool in the model's function table (mcp_client.
# get_available_tools -> DeviceMCPExecutor.get_tools / intent_llm), so in any mode
# the overlay hides it there and refuses it if a model names it anyway; the guard
# calls it directly through mcp_handler.call_mcp_tool.
GUARD_ONLY_TOOL = "self_pet_request"
CLIENT_ANCHOR = "        for tool_name, tool_data in self.tools.items():\n"
CLIENT_INSERT = ('            if tool_name == "self_pet_request":  # child guard only (ADR-008)\n'
                 '                continue\n')
EXECUTOR_ANCHOR = '        """执行设备端MCP工具"""\n'
EXECUTOR_INSERT = ('        if tool_name == "self_pet_request":  # child guard only (ADR-008)\n'
                   '            return ActionResponse(action=Action.ERROR, response="not available")\n')


def _insert_after(text: str, anchor: str, insert: str, label: str) -> str:
    if insert in text:
        raise ValueError(label + ": guard-only filter already installed")
    if text.count(anchor) != 1:
        raise ValueError(label + ": upstream anchor changed; reject unsafe patch")
    patched = text.replace(anchor, anchor + insert, 1)
    compile(patched, label, "exec")
    return patched


def overlay_mcp_client(text: str) -> str:
    """Hide self_pet_request from MCPClient.get_available_tools (the model's list)."""
    if text.count("def get_available_tools(") != 1:
        raise ValueError("mcp_client.py: upstream anchor changed; reject unsafe patch")
    return _insert_after(text, CLIENT_ANCHOR, CLIENT_INSERT, "mcp_client.py")


def overlay_mcp_executor(text: str) -> str:
    """Refuse self_pet_request when a model calls it by name."""
    return _insert_after(text, EXECUTOR_ANCHOR, EXECUTOR_INSERT, "mcp_executor.py")


# S6 TTS egress audit (docs/SERVER_S6.md §3): every upstream source that can make the
# device speak without going through the guard is closed in child mode. Each insert
# is a no-op unless KID_PET_CHILD_MODE=1 (the same test as child_mode_enabled()).
CHILD_TEST = '__import__("os").environ.get("KID_PET_CHILD_MODE", "").strip() == "1"'
TTS_EGRESS = {
    # receiveAudioHandle.py: daily output limit prompt (#18), bind-code audio (#19),
    # and the no-voice timeout "end prompt" fed to chat as if the child said it (#16).
    "receiveAudioHandle.py": (
        ('async def max_out_size(conn: "ConnectionHandler"):\n',
         f"    if {CHILD_TEST}:  # child mode: no upstream prompt (S6 audit #18)\n"
         "        return\n", "after"),
        ('async def check_bind_device(conn: "ConnectionHandler"):\n',
         f"    if {CHILD_TEST}:  # child mode: no bind-code audio (S6 audit #19)\n"
         "        return\n", "after"),
        ("            await startToChat(conn, prompt)\n",
         f"            if {CHILD_TEST}:  # child mode: end silently, no model goodbye (S6 audit #16)\n"
         "                await conn.close()\n"
         "                return\n", "before"),
    ),
    # listenMessageHandler.py: "[device_call]" text is spoken verbatim, bypassing the guard (#15).
    # A wake word "detect" (#12): with enable_greeting false upstream sends stt + tts start +
    # tts stop at once and nothing else, so the board flips speaking -> listening in the same
    # millisecond and the first wake gets no answer. Child mode hands the board's own wake
    # text to the guard instead (PetLearning answers it with the fixed wake greeting), and
    # mutes VAD for 2 s like upstream's greeting branches. Non-child mode is unchanged.
    "listenMessageHandler.py": (
        ('                    call_text = original_text[len("[device_call]"):].strip()\n',
         f"                    if {CHILD_TEST}:  # child mode: never speak client text (S6 audit #15)\n"
         "                        return\n", "after"),
        ("                if is_wakeup_words and not enable_greeting:\n",
         f"                if is_wakeup_words and {CHILD_TEST}:  # child mode: the guard greets (S6 audit #12)\n"
         "                    conn.just_woken_up = True\n"
         "                    await startToChat(conn, original_text)\n"
         "                    return\n", "before"),
    ),
    # connection.py: the normal LLM chat (#1-#6: stream, tool replies, system_error_response)
    # and the per-connection upstream weather/prompt enhancement (#20: unused in child mode,
    # wastes CPU and triggers failing QWeather HTTP calls on every wake).
    "connection.py": (
        ("    def chat(self, query, depth=0):\n",
         f"        if {CHILD_TEST}:  # child mode: the guard owns every reply (S6 audit #1-#6)\n"
         "            return None\n", "after"),
        ("    def _init_prompt_enhancement(self):\n",
         f"        if {CHILD_TEST}:  # child mode: skip unused upstream weather/prompt build (S6 audit #20)\n"
         "            return\n", "after"),
    ),
}


def overlay_tts_egress(name: str, text: str) -> str:
    """Apply the S6 child-mode patches for one upstream file; strict anchors, compile check."""
    if "(S6 audit #" in text:
        raise ValueError(name + ": TTS egress patch already installed")
    for anchor, insert, where in TTS_EGRESS[name]:
        if text.count(anchor) != 1:
            raise ValueError(name + ": upstream anchor changed; reject unsafe patch")
        text = text.replace(anchor, anchor + insert if where == "after" else insert + anchor, 1)
    compile(text, name, "exec")
    return text


TTS_EGRESS_PATHS = {
    "receiveAudioHandle.py": ("core", "handle", "receiveAudioHandle.py"),
    "listenMessageHandler.py": ("core", "handle", "textHandler", "listenMessageHandler.py"),
    "connection.py": ("core", "connection.py"),
}

TTS_CACHE_PATH = ("core", "providers", "tts", "base.py")
TTS_CACHE_CLASS_ANCHOR = "class TTSProviderBase(ABC):\n"
TTS_CACHE_CLASS_INSERT = (
    "_KID_PET_TTS_CACHE = __import__('collections').OrderedDict()\n"
    "_KID_PET_TTS_CACHE_LOCK = threading.Lock()\n\n"
)
TTS_CACHE_CALL_ANCHOR = (
    "                    audio_bytes = asyncio.run(self.text_to_speak(text, None))\n"
    "                    if audio_bytes:\n"
    "                        # 使用原始文本用于显示/上报\n"
    "                        self.tts_audio_queue.put((SentenceType.FIRST, None, original_text, getattr(self, 'current_sentence_id', None)))\n"
)
TTS_CACHE_CALL_REPLACEMENT = (
    "                    _cache_key = None\n"
    "                    _cached_frames = None\n"
    f"                    if {CHILD_TEST} and text and len(text) <= 80:\n"
    "                        _cache_key = (type(self).__name__, str(getattr(self, 'voice', '')), str(getattr(getattr(self, 'conn', None), 'sample_rate', 0)), text)\n"
    "                        with _KID_PET_TTS_CACHE_LOCK:\n"
    "                            _cached_frames = _KID_PET_TTS_CACHE.get(_cache_key)\n"
    "                            if _cached_frames is not None:\n"
    "                                _KID_PET_TTS_CACHE.move_to_end(_cache_key)\n"
    "                    if _cached_frames is not None:\n"
    "                        logger.bind(tag=TAG).info(f'tts_cache hit frames={len(_cached_frames)}')\n"
    "                        self.tts_audio_queue.put((SentenceType.FIRST, None, original_text, getattr(self, 'current_sentence_id', None)))\n"
    "                        for _opus_frame in _cached_frames:\n"
    "                            if opus_handler:\n"
    "                                opus_handler(_opus_frame)\n"
    "                        break\n"
    "                    audio_bytes = asyncio.run(self.text_to_speak(text, None))\n"
    "                    if audio_bytes:\n"
    "                        # 使用原始文本用于显示/上报\n"
    "                        self.tts_audio_queue.put((SentenceType.FIRST, None, original_text, getattr(self, 'current_sentence_id', None)))\n"
    "                        _orig_stream = globals()['audio_bytes_to_data_stream']\n"
    "                        def audio_bytes_to_data_stream(*_a, **_kw):\n"
    "                            if _cache_key is None:\n"
    "                                return _orig_stream(*_a, **_kw)\n"
    "                            _cb = _kw.get('callback')\n"
    "                            _frames = []\n"
    "                            def _tap(_f):\n"
    "                                _frames.append(bytes(_f))\n"
    "                                if _cb:\n"
    "                                    _cb(_f)\n"
    "                            _kw['callback'] = _tap\n"
    "                            _res = _orig_stream(*_a, **_kw)\n"
    "                            if _frames and sum(len(_x) for _x in _frames) <= 262144:\n"
    "                                with _KID_PET_TTS_CACHE_LOCK:\n"
    "                                    _KID_PET_TTS_CACHE[_cache_key] = tuple(_frames)\n"
    "                                    _KID_PET_TTS_CACHE.move_to_end(_cache_key)\n"
    "                                    while len(_KID_PET_TTS_CACHE) > 96:\n"
    "                                        _KID_PET_TTS_CACHE.popitem(last=False)\n"
    "                            return _res\n"
)


def overlay_tts_cache(text: str) -> str:
    """Install bounded child-mode LRU cache in TTSProviderBase.to_tts_stream."""
    if "_KID_PET_TTS_CACHE" in text:
        raise ValueError("base.py: TTS cache patch already installed")
    if text.count(TTS_CACHE_CLASS_ANCHOR) != 1 or text.count(TTS_CACHE_CALL_ANCHOR) != 1:
        raise ValueError("base.py: upstream anchor changed; reject unsafe patch")
    patched = text.replace(TTS_CACHE_CLASS_ANCHOR, TTS_CACHE_CLASS_INSERT + TTS_CACHE_CLASS_ANCHOR, 1)
    patched = patched.replace(TTS_CACHE_CALL_ANCHOR, TTS_CACHE_CALL_REPLACEMENT, 1)
    compile(patched, "base.py", "exec")
    return patched


DOUBAO_ASR_PATH = ("core", "providers", "asr", "doubao_stream.py")
DOUBAO_ASR_PATCHES = (
    (
        '        self.access_token = config.get("access_token")\n',
        '        self.access_token = config.get("access_token")\n'
        '        self.api_key = config.get("api_key", "")\n',
    ),
    (
        '                headers = self.token_auth() if self.auth_method == "token" else None\n'
        '                logger.bind(tag=TAG).info(f"正在连接ASR服务，headers: {headers}")\n',
        '                headers = self.token_auth() if self.auth_method in ("token", "api_key") else None\n'
        '                logger.bind(tag=TAG).info(f"正在连接ASR服务，resource_id: {self.resource_id}, auth_method: {self.auth_method}")\n',
    ),
    (
        '                if conn.asr_audio and len(conn.asr_audio) > 0:\n'
        '                    for cached_pcm in conn.asr_audio[-10:]:\n',
        '                if conn.asr_audio and len(conn.asr_audio) > 0:\n'
        '                    for cached_pcm in conn.asr_audio[-60:]:\n',
    ),
    (
        '                                        # 自动模式下直接覆盖\n'
        '                                        self.text = current_text\n'
        '                                        if len(audio_data) > 15:  # 确保有足够音频数据\n',
        '                                        # 自动模式下直接覆盖\n'
        '                                        self.text = current_text\n'
        '                                        if len(audio_data) >= 5:  # 3岁儿童短口令(>=300ms)即可触发\n',
    ),
    (
        '    def token_auth(self):\n'
        '        return {\n'
        '            "X-Api-App-Key": self.appid,\n'
        '            "X-Api-Access-Key": self.access_token,\n'
        '            "X-Api-Resource-Id": self.resource_id,\n'
        '            "X-Api-Connect-Id": str(uuid.uuid4()),\n'
        '        }\n',
        '    def token_auth(self):\n'
        '        if self.auth_method == "api_key" or (self.api_key and not self.access_token):\n'
        '            return {\n'
        '                "x-api-key": self.api_key,\n'
        '                "X-Api-Resource-Id": self.resource_id,\n'
        '                "X-Api-Connect-Id": str(uuid.uuid4()),\n'
        '            }\n'
        '        return {\n'
        '            "X-Api-App-Key": self.appid,\n'
        '            "X-Api-Access-Key": self.access_token,\n'
        '            "X-Api-Resource-Id": self.resource_id,\n'
        '            "X-Api-Connect-Id": str(uuid.uuid4()),\n'
        '        }\n',
    ),
)


def overlay_doubao_stream_asr(text: str) -> str:
    """Enable Volcengine Seed-ASR 2.0 x-api-key auth, mask keys in logs, and accept short toddler commands."""
    if '"x-api-key": self.api_key' in text:
        raise ValueError("doubao_stream.py: Doubao api_key patch already installed")
    patched = text
    for before, after in DOUBAO_ASR_PATCHES:
        if patched.count(before) != 1:
            raise ValueError("doubao_stream.py: upstream anchor changed; reject unsafe patch")
        patched = patched.replace(before, after, 1)
    compile(patched, "doubao_stream.py", "exec")
    return patched


OTA_HANDLER_PATH = ("core", "api", "ota_handler.py")
OTA_HANDLER_PATCHES = (
    (
        '    def _refresh_bin_cache_if_needed(self):\n'
        '        now = int(time.time())\n'
        '        ttl = int(self._bin_cache.get("ttl", 30))\n'
        '        if now - int(\n'
        '            self._bin_cache.get("updated_at", 0)\n'
        '        ) < ttl and self._bin_cache.get("files_by_model"):\n'
        '            return\n',
        '    def _refresh_bin_cache_if_needed(self):\n'
        '        now = int(time.time())\n'
        '        ttl = int(self._bin_cache.get("ttl", 30))\n'
        '        dir_mtime = os.stat(self.bin_dir).st_mtime_ns if os.path.isdir(self.bin_dir) else 0\n'
        '        if (\n'
        '            dir_mtime == self._bin_cache.get("dir_mtime")\n'
        '            and now - int(self._bin_cache.get("updated_at", 0)) < ttl\n'
        '            and self._bin_cache.get("files_by_model")\n'
        '        ):\n'
        '            return\n',
    ),
    (
        '            self._bin_cache["files_by_model"] = files_by_model\n'
        '            self._bin_cache["updated_at"] = now\n',
        '            self._bin_cache["files_by_model"] = files_by_model\n'
        '            self._bin_cache["updated_at"] = now\n'
        '            self._bin_cache["dir_mtime"] = dir_mtime\n',
    ),
    (
        '                        # Use get_vision_url to get the base URL and replace the path\n'
        '                        vision_url = get_vision_url(self.config)\n'
        '                        # Replace the path from "/mcp/vision/explain" to "/xiaozhi/ota/download/{fname}"\n'
        '                        chosen_url = vision_url.replace(\n'
        '                            "/mcp/vision/explain", f"/xiaozhi/ota/download/{fname}"\n'
        '                        )\n',
        '                        # Prefer the incoming gateway/ingress Host + X-Forwarded-Proto so\n'
        '                        # ESP32 receives a reachable LAN or WAN download URL.\n'
        '                        req_host = (request.headers.get("Host") or "").strip()\n'
        '                        if req_host:\n'
        '                            req_proto = (\n'
        '                                request.headers.get("X-Forwarded-Proto")\n'
        '                                or request.scheme\n'
        '                                or "http"\n'
        '                            ).split(",")[0].strip()\n'
        '                            chosen_url = f"{req_proto}://{req_host}/xiaozhi/ota/download/{fname}"\n'
        '                        else:\n'
        '                            vision_url = get_vision_url(self.config)\n'
        '                            chosen_url = vision_url.replace(\n'
        '                                "/mcp/vision/explain", f"/xiaozhi/ota/download/{fname}"\n'
        '                            )\n',
    ),
)


def overlay_ota_handler(text: str) -> str:
    """Fix OTA download URL host resolution (LAN/WAN proxy aware) and instant bin_dir mtime refresh."""
    if 'request.headers.get("X-Forwarded-Proto")' in text:
        raise ValueError("ota_handler.py: OTA handler patch already installed")
    patched = text
    for before, after in OTA_HANDLER_PATCHES:
        if patched.count(before) != 1:
            raise ValueError("ota_handler.py: upstream anchor changed; reject unsafe patch")
        patched = patched.replace(before, after, 1)
    compile(patched, "ota_handler.py", "exec")
    return patched


def overlay(text: str) -> str:
    if "from plugins_func.functions.child_voice_guard" in text:
        raise ValueError("Child guard already installed; refuse double injection")
    if text.count(ANCHOR) != 1:
        raise ValueError("Upstream ASR intent anchor changed; reject unsafe patch")
    if text.count("async def handle_user_intent(") != 1:
        raise ValueError("Upstream intent entrypoint no longer unique")
    patched = text.replace(ANCHOR, INSERT + ANCHOR, 1)
    compile(patched, "intentHandler.py", "exec")
    return patched


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True,
                        help="Pinned disposable upstream main/xiaozhi-server directory")
    parser.add_argument("--apply", action="store_true",
                        help="Explicitly modify only disposable source; default dry-run")
    args = parser.parse_args()
    source = args.source.resolve()
    repo = source.parent.parent
    sha = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True,
    ).strip()
    if sha != PINNED_SERVER_COMMIT:
        raise RuntimeError("Self-hosted XiaoZhi commit mismatch; no patch")
    handler = source / "core" / "handle" / "intentHandler.py"
    plugin = source / "plugins_func" / "functions" / "child_voice_guard.py"
    device_mcp = source / "core" / "providers" / "tools" / "device_mcp"
    client, executor = device_mcp / "mcp_client.py", device_mcp / "mcp_executor.py"
    if not handler.is_file() or plugin.exists():
        raise RuntimeError("Missing upstream intent handler or child guard already exists")
    patched = overlay(handler.read_text(encoding="utf-8"))
    patched_client = overlay_mcp_client(client.read_text(encoding="utf-8"))
    patched_executor = overlay_mcp_executor(executor.read_text(encoding="utf-8"))
    egress = {source.joinpath(*parts): overlay_tts_egress(name, source.joinpath(*parts).read_text(encoding="utf-8"))
              for name, parts in TTS_EGRESS_PATHS.items()}
    tts_base = source.joinpath(*TTS_CACHE_PATH)
    patched_tts_base = overlay_tts_cache(tts_base.read_text(encoding="utf-8"))
    doubao_asr = source.joinpath(*DOUBAO_ASR_PATH)
    patched_doubao_asr = overlay_doubao_stream_asr(doubao_asr.read_text(encoding="utf-8"))
    ota_handler = source.joinpath(*OTA_HANDLER_PATH)
    patched_ota_handler = overlay_ota_handler(ota_handler.read_text(encoding="utf-8"))
    module = (Path(__file__).resolve().parents[1] / "integrations" /
              "xiaozhi_server" / "child_voice_guard.py").read_text(encoding="utf-8")
    compile(module, str(plugin), "exec")
    if not args.apply:
        print("P3_CHILD_GUARD_DRY_RUN_OK; upstream unmodified")
        return
    # Validate all inputs before either file write. Caller owns disposable checkout.
    handler.write_text(patched, encoding="utf-8")
    client.write_text(patched_client, encoding="utf-8")
    executor.write_text(patched_executor, encoding="utf-8")
    for path, patched_text in egress.items():
        path.write_text(patched_text, encoding="utf-8")
    tts_base.write_text(patched_tts_base, encoding="utf-8")
    doubao_asr.write_text(patched_doubao_asr, encoding="utf-8")
    ota_handler.write_text(patched_ota_handler, encoding="utf-8")
    plugin.write_text(module, encoding="utf-8")
    print("P3_CHILD_GUARD_INSTALLED_IN_DISPOSABLE_SERVER_CHECKOUT")


if __name__ == "__main__":
    main()
