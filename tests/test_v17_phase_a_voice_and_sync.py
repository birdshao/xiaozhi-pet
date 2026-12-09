"""V17 Phase A tests: Hanzi/Poetry voice intents, multi-turn streaming guard, instant mailbox sync."""
from __future__ import annotations

import importlib.util
import json
import os
import queue
import re
import sys
import tempfile
import threading
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.p1_integrate import BOARD_WORKER  # noqa: E402
from services.pet_learning import open_chat, policy  # noqa: E402
from services.pet_learning.api import create_app  # noqa: E402
from services.pet_learning.chat_provider import ChatReply, FakeChatProvider  # noqa: E402
from services.pet_learning.config import Settings  # noqa: E402
from services.pet_learning.db import connect  # noqa: E402
from services.pet_learning.intent import ACTION_REPLIES, ACTIONS, match_fixed  # noqa: E402
from services.pet_learning.store import PetStore  # noqa: E402
from services.pet_learning.voice import VoiceTurns  # noqa: E402

GUARD_SPEC = importlib.util.spec_from_file_location(
    "v17_child_voice_guard_test",
    ROOT / "integrations" / "xiaozhi_server" / "child_voice_guard.py",
)
guard = importlib.util.module_from_spec(GUARD_SPEC)
assert GUARD_SPEC.loader
GUARD_SPEC.loader.exec_module(guard)

VOICE_TOKEN = "v17-voice-service-secret-never-deploy-0123456789"
DEVICE_TOKEN = "v17-device-token-secret-never-deploy-0123456789"
DEVICE_ID = "pet-v17-01"

HANZI_PHRASES = (
    "学识字", "学汉字", "认汉字", "认字", "象形识字", "识字卡片",
    "打开识字", "团团教我认字", "团团学识字", "我想学识字", "我要学识字", "看识字卡片",
)
POETRY_PHRASES = (
    "背古诗", "读古诗", "学古诗", "听古诗", "古诗童谣", "朗诵古诗",
    "古诗卡片", "打开古诗", "团团背古诗", "团团读古诗", "我想背古诗", "我要听古诗",
)


def _code_only(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', text)


class V17HanziPoetryVoiceIntentTests(unittest.TestCase):
    def test_actions_and_llm_action_registries_include_hanzi_and_poetry(self):
        self.assertIn("OPEN_HANZI", ACTIONS)
        self.assertIn("OPEN_POETRY", ACTIONS)
        self.assertIn("OPEN_HANZI", policy.LLM_ACTIONS)
        self.assertIn("OPEN_POETRY", policy.LLM_ACTIONS)
        self.assertIn("OPEN_HANZI", open_chat.LLM_ACTIONS)
        self.assertIn("OPEN_POETRY", open_chat.LLM_ACTIONS)
        self.assertEqual(open_chat.LLM_ACTIONS["OPEN_HANZI"], "学识字")
        self.assertEqual(open_chat.LLM_ACTIONS["OPEN_POETRY"], "读古诗")
        self.assertEqual(tuple(open_chat.LLM_ACTIONS), policy.LLM_ACTIONS)
        self.assertEqual(ACTION_REPLIES["OPEN_HANZI"], "好呀，我们一起学象形识字。")
        self.assertEqual(ACTION_REPLIES["OPEN_POETRY"], "好呀，我们一起来读古诗。")
        self.assertNotIn("SLEEP_REQUEST", policy.DEFAULT_LLM_ACTIONS)

    def test_fixed_hanzi_and_poetry_intents_via_voice_turns(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.db"
            store = PetStore(str(db_path))
            store.enroll_device(DEVICE_ID, DEVICE_TOKEN)
            settings = Settings(database=str(db_path), voice_token=VOICE_TOKEN, timezone="Asia/Shanghai")
            ts = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
            turns = VoiceTurns(store, str(db_path), settings, clock=lambda: ts)

            for idx, phrase in enumerate(HANZI_PHRASES):
                resp = turns.turn(
                    DEVICE_ID,
                    json.dumps({"text": phrase, "turn_id": f"hanzi{idx:04d}"}).encode("utf-8"),
                )
                self.assertEqual(
                    (resp["kind"], resp["reason"], resp["action"], resp["tts_text"]),
                    ("local_command", "fixed_command", "OPEN_HANZI", "好呀，我们一起学象形识字。"),
                    phrase,
                )

            for idx, phrase in enumerate(POETRY_PHRASES):
                resp = turns.turn(
                    DEVICE_ID,
                    json.dumps({"text": phrase, "turn_id": f"poetry{idx:04d}"}).encode("utf-8"),
                )
                self.assertEqual(
                    (resp["kind"], resp["reason"], resp["action"], resp["tts_text"]),
                    ("local_command", "fixed_command", "OPEN_POETRY", "好呀，我们一起来读古诗。"),
                    phrase,
                )

            # Questions remain non-commands.
            self.assertIsNone(match_fixed("学识字？"))
            self.assertIsNone(match_fixed("背古诗？"))

    def test_open_chat_tool_calls_support_hanzi_and_poetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "pet.db"
            store = PetStore(str(db_path))
            store.enroll_device(DEVICE_ID, DEVICE_TOKEN)
            settings = Settings(database=str(db_path), voice_token=VOICE_TOKEN, timezone="Asia/Shanghai")
            ts = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
            fake = FakeChatProvider()
            fake.script(ChatReply(tool_action="OPEN_HANZI"), ChatReply(tool_action="OPEN_POETRY"))
            oc = open_chat.OpenChat(str(db_path), settings, lambda: fake, clock=lambda: ts)
            with connect(str(db_path)) as db:
                policy.update(
                    db, DEVICE_ID, base_rev=0, changes={}, open_chat=True,
                    llm_actions=list(policy.DEFAULT_LLM_ACTIONS) + ["OPEN_HANZI", "OPEN_POETRY"],
                    now=int(ts), ip="127.0.0.1",
                )
                db.commit()

            r1 = oc.answer(DEVICE_ID, "我们看看山和水这两个字怎么写", lambda: None, lambda: "笑话")
            self.assertEqual(
                (r1["kind"], r1["action"], r1["tts_text"]),
                ("local_command", "OPEN_HANZI", "好呀，我们一起学象形识字。"),
            )
            r2 = oc.answer(DEVICE_ID, "我想听鹅鹅鹅那首诗", lambda: None, lambda: "笑话")
            self.assertEqual(
                (r2["kind"], r2["action"], r2["tts_text"]),
                ("local_command", "OPEN_POETRY", "好呀，我们一起来读古诗。"),
            )


class V17StreamingGuardMultiTurnTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "pet.sqlite3"
        self.settings = Settings(database=str(self.db_path), voice_token=VOICE_TOKEN, timezone="Asia/Shanghai")
        self.app = create_app(self.db_path, settings=self.settings)
        self.app.state.pet_store.enroll_device(DEVICE_ID, DEVICE_TOKEN)
        self.provider = FakeChatProvider()
        self.app.state.chat_provider = self.provider
        now = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()
        self.app.state.voice_turns.clock = lambda: now
        self.app.state.voice_turns.open_chat.clock = lambda: now
        with connect(str(self.db_path)) as db:
            policy.update(
                db, DEVICE_ID, base_rev=0, changes={}, open_chat=True,
                llm_actions=list(policy.DEFAULT_LLM_ACTIONS), now=int(now), ip="127.0.0.1",
            )
            db.commit()

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def _build_stream_env(self):
        dto_mod = types.ModuleType("core.providers.tts.dto.dto")

        class SentenceType:
            FIRST = "FIRST"
            MIDDLE = "MIDDLE"
            LAST = "LAST"

        class ContentType:
            TEXT = "TEXT"
            ACTION = "ACTION"

        class TTSMessageDTO:
            def __init__(self, sentence_id, sentence_type, content_type, content_detail=None):
                self.sentence_id = sentence_id
                self.sentence_type = sentence_type
                self.content_type = content_type
                self.content_detail = content_detail

        dto_mod.SentenceType = SentenceType
        dto_mod.ContentType = ContentType
        dto_mod.TTSMessageDTO = TTSMessageDTO

        send_mod = types.ModuleType("core.handle.sendAudioHandle")

        async def send_tts_message(conn, state, text=None):
            if state == "stop":
                conn.clearSpeakStatus()
            await conn.websocket.send(json.dumps({"type": "tts", "state": state, "session_id": conn.session_id}))

        send_mod.send_tts_message = send_tts_message

        class FakeWebSocket:
            def __init__(self):
                self.sent = []

            async def send(self, data):
                self.sent.append(json.loads(data) if isinstance(data, str) else data)

        class FakeTTS:
            def __init__(self):
                self.tts_text_queue = queue.Queue()
                # Start False to verify _begin_stream_tts resets it to True on Turn 1 and Turn 2.
                self.tts_audio_first_sentence = False
                self.first_flag_at_first_sentence = []

            def tts_one_sentence(self, conn, content_type, content_detail=None):
                self.first_flag_at_first_sentence.append((conn.sentence_id, self.tts_audio_first_sentence))
                # Mirror upstream audio worker clearing tts_audio_first_sentence after first chunk.
                self.tts_audio_first_sentence = False
                self.tts_text_queue.put(
                    TTSMessageDTO(
                        sentence_id=conn.sentence_id,
                        sentence_type=SentenceType.MIDDLE,
                        content_type=content_type,
                        content_detail=content_detail,
                    )
                )

        class FakeConn:
            device_id = "physical-board-01"
            session_id = "session-v17"
            sentence_id = None
            close_after_chat = False
            client_is_speaking = False
            client_abort = False

            def __init__(self):
                self.stop_event = threading.Event()
                self.websocket = FakeWebSocket()
                self.tts = FakeTTS()

            def clearSpeakStatus(self):
                self.client_is_speaking = False

        modules = {
            "core": types.ModuleType("core"),
            "core.handle": types.ModuleType("core.handle"),
            "core.handle.sendAudioHandle": send_mod,
            "core.providers": types.ModuleType("core.providers"),
            "core.providers.tts": types.ModuleType("core.providers.tts"),
            "core.providers.tts.dto": types.ModuleType("core.providers.tts.dto"),
            "core.providers.tts.dto.dto": dto_mod,
        }
        env = {
            "KID_PET_CHILD_MODE": "1",
            "KID_PET_UPSTREAM_DEVICE_ID": "physical-board-01",
            "KID_PET_BUSINESS_DEVICE_ID": DEVICE_ID,
            "KID_PET_VOICE_TOKEN": VOICE_TOKEN,
            "KID_PET_API_URL": "http://127.0.0.1:8765",
        }
        return FakeConn(), modules, env, (ContentType, SentenceType, TTSMessageDTO)

    async def test_two_consecutive_streaming_open_chat_turns_same_session(self):
        self.provider.script(
            ChatReply(text="小兔子有长长的耳朵。它最爱吃脆脆的胡萝卜！"),
            ChatReply(text="彩虹有七种漂亮的颜色。雨后太阳出来就会看见它！"),
        )
        conn, modules, env, _ = self._build_stream_env()

        with patch.dict(sys.modules, modules), patch.dict(os.environ, env):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app, client=("127.0.0.1", 5000)),
                base_url="http://127.0.0.1:8765",
            ) as client:
                with patch.object(guard, "_shared_http_client", return_value=client):
                    # Turn 1
                    handled_1 = await guard.handle_child_guard(conn, "小兔子爱吃什么")
                    self.assertTrue(handled_1)
                    self.assertTrue(conn.client_is_speaking)
                    self.assertFalse(conn.close_after_chat)
                    sid_1 = conn.sentence_id
                    self.assertIsNotNone(sid_1)

                    turn1_msgs = []
                    while not conn.tts.tts_text_queue.empty():
                        turn1_msgs.append(conn.tts.tts_text_queue.get_nowait())
                    self.assertEqual(
                        [m.sentence_type for m in turn1_msgs],
                        ["FIRST", "MIDDLE", "MIDDLE", "LAST"],
                    )
                    self.assertEqual([m.sentence_id for m in turn1_msgs], [sid_1] * 4)
                    self.assertEqual(
                        [m.content_detail for m in turn1_msgs if m.sentence_type == "MIDDLE"],
                        ["小兔子有长长的耳朵。", "它最爱吃脆脆的胡萝卜！"],
                    )
                    # Turn 1 started with tts_audio_first_sentence reset to True, then cleared after first sentence.
                    self.assertEqual(conn.tts.first_flag_at_first_sentence[0], (sid_1, True))
                    self.assertEqual(conn.tts.first_flag_at_first_sentence[1], (sid_1, False))
                    self.assertFalse(conn.tts.tts_audio_first_sentence)

                    # Upstream finishes LAST audio packet and clears speaking status before Turn 2.
                    conn.clearSpeakStatus()
                    self.assertFalse(conn.client_is_speaking)

                    # Turn 2 on the exact same WebSocket connection
                    handled_2 = await guard.handle_child_guard(conn, "彩虹为什么会出现")
                    self.assertTrue(handled_2)
                    self.assertTrue(conn.client_is_speaking)
                    self.assertFalse(conn.close_after_chat)
                    sid_2 = conn.sentence_id
                    self.assertIsNotNone(sid_2)
                    self.assertNotEqual(sid_1, sid_2)

                    turn2_msgs = []
                    while not conn.tts.tts_text_queue.empty():
                        turn2_msgs.append(conn.tts.tts_text_queue.get_nowait())
                    self.assertEqual(
                        [m.sentence_type for m in turn2_msgs],
                        ["FIRST", "MIDDLE", "MIDDLE", "LAST"],
                    )
                    self.assertEqual([m.sentence_id for m in turn2_msgs], [sid_2] * 4)
                    self.assertEqual(
                        [m.content_detail for m in turn2_msgs if m.sentence_type == "MIDDLE"],
                        ["彩虹有七种漂亮的颜色。", "雨后太阳出来就会看见它！"],
                    )
                    # Turn 2 also cleanly reset tts_audio_first_sentence to True at turn start.
                    self.assertEqual(conn.tts.first_flag_at_first_sentence[2], (sid_2, True))
                    self.assertEqual(conn.tts.first_flag_at_first_sentence[3], (sid_2, False))

        starts = [m for m in conn.websocket.sent if m.get("type") == "tts" and m.get("state") == "start"]
        self.assertEqual(len(starts), 2)

    async def test_end_stream_tts_uses_captured_sentence_id_when_superseded(self):
        conn, _, _, tts_dto = self._build_stream_env()
        conn.child_guard_turn = 2
        conn.sentence_id = "sid-turn-2"
        guard._end_stream_tts(conn, turn=1, tts_dto=tts_dto, close=True, sentence_id="sid-turn-1")
        msg = conn.tts.tts_text_queue.get_nowait()
        self.assertEqual(msg.sentence_type, "LAST")
        self.assertEqual(msg.sentence_id, "sid-turn-1")
        # Stale turn must not arm close_after_chat for turn 2.
        self.assertFalse(conn.close_after_chat)


class V17FirmwareWiringContractTests(unittest.TestCase):
    def test_freertos_server_sync_worker_trigger_sync_now_contract(self):
        hdr = (ROOT / "firmware/components/kid_app/include/kid_app/freertos_server_sync_worker.h").read_text(
            encoding="utf-8"
        )
        src = (ROOT / "firmware/components/kid_app/src/freertos_server_sync_worker.cc").read_text(
            encoding="utf-8"
        )
        self.assertIn("void TriggerSyncNow();", hdr)
        self.assertIn("std::atomic<bool> sync_now_{false};", hdr)
        self.assertIn("uint32_t last_trigger_upload_ms_ = 0;", hdr)

        self.assertIn("void FreertosServerSyncWorker::TriggerSyncNow()", src)
        self.assertIn("sync_now_.store(true);", src)
        self.assertIn("constexpr uint32_t kTriggerSyncMinMs = 5000;", src)
        run_body = src[src.index("void FreertosServerSyncWorker::Run()"):src.index("void FreertosServerSyncWorker::HandleEvent(")]
        self.assertIn("sync_now_.exchange(false) && CanSync() && !needs_repair_", run_body)
        self.assertIn("last_trigger_upload_ms_", run_body)
        self.assertIn("Upload(now);", run_body)
        self.assertIn("next_poll_ms_ = NowMs() + kPollMs;", run_body)

    def test_p1_integrate_mailbox_sync_trigger_and_hanzi_poetry_wiring(self):
        update_voice_face = BOARD_WORKER[BOARD_WORKER.index("void UpdateVoiceFace("):]
        update_voice_face = update_voice_face[:update_voice_face.index("\n    }\n")]
        self.assertIn("last_voice_link_", update_voice_face)
        self.assertIn("home_unread_mail_.load()", update_voice_face)
        self.assertIn("server_sync_.TriggerSyncNow();", update_voice_face)
        self.assertIn("PET_MAILBOX_SYNC_TRIGGER unread=%u", update_voice_face)

        proposal_switch = BOARD_WORKER[BOARD_WORKER.index("switch (decision.proposal)"):]
        proposal_switch = proposal_switch[:proposal_switch.index("ESP_LOGI(TAG, \"PET_VOICE_CMD")]
        self.assertIn("case kid_app::VoiceProposal::OpenEnglish:", proposal_switch)
        self.assertIn("case kid_app::VoiceProposal::OpenHanzi:", proposal_switch)
        self.assertIn('StartEnglishCardsWithPrefix("hanzi");', proposal_switch)
        self.assertIn("case kid_app::VoiceProposal::OpenPoetry:", proposal_switch)
        self.assertIn('StartEnglishCardsWithPrefix("poetry");', proposal_switch)

        start_eng = BOARD_WORKER[BOARD_WORKER.index("void StartEnglishCardsWithPrefix("):]
        start_eng = start_eng[:start_eng.index("void ApplyEnglishCardsOutput(")]
        self.assertIn("english_cards_.StartWithSlugPrefix(", start_eng)
        self.assertIn("english_cards_.StartShelf(", start_eng)

        # V4-08 mic games privacy slice stays strictly clean.
        mic_start = BOARD_WORKER.index("// ---- V4-08 microphone games")
        mic_end = BOARD_WORKER.index("// ---- Host-scripted self-test")
        mic_code = _code_only(BOARD_WORKER[mic_start:mic_end])
        for pattern in (
            r"\bheap_caps", r"\bstd::vector\b", r"\bpcm\b", r"\bPCM\b",
            r"\bfopen\b", r"\bnvs_", r"\bPostMemory\b",
        ):
            self.assertIsNone(re.search(pattern, mic_code), f"Forbidden in V4-08 slice: {pattern}")


if __name__ == "__main__":
    unittest.main()
