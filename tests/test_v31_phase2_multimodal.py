"""Tests for V31 Phase 2: ProgressiveBookStudio, TreasureHuntEngine, and /parent/hub."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.pet_learning.book_pipeline import BookPipeline
from services.pet_learning.canonical import CanonicalPetHub
from services.pet_learning.db import migrate
from services.pet_learning.memory_store import DualMemoryStore
from services.pet_learning.progressive_studio import ProgressiveBookStudio, _make_fallback_cover_jpg
from services.pet_learning.treasure_hunt import TreasureHuntEngine


def _tiny_wav_bytes(sample_rate: int = 24000, n_samples: int = 2400) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"".join(struct.pack("<h", 1000 if (i % 60) < 30 else -1000) for i in range(n_samples)))
    return buf.getvalue()


class _FakeRouter:
    def __init__(self, *, allow_image: bool = True, allow_tts: bool = True) -> None:
        self.configured = True
        self.fast_model = "gemini-4-hydrogen"
        self.allow_image = allow_image
        self.allow_tts = allow_tts
        self._img = _make_fallback_cover_jpg("mock", "img", 1)
        self._wav = _tiny_wav_bytes(24000, 4800)

    def try_consume(self, bucket: str) -> bool:
        return True

    def generate_json(self, system: str, user: str, **kwargs):
        return {
            "title": "小橘猫追彩虹",
            "style_bible": "Cute pastel watercolor kitten",
            "pages": [
                {"text": "清晨团团在窗台看到一道彩虹。", "image_prompt": "kitten sees rainbow", "voice_name": "Aoede"},
                {"text": "团团开心地笑着和彩虹说了晚安。", "image_prompt": "kitten waves goodbye", "voice_name": "Puck"},
            ],
        }

    def generate_image(self, prompt: str, **kwargs):
        return (self._img, "image/jpeg") if self.allow_image else None

    def synthesize_tts(self, text: str, **kwargs):
        return (self._wav, "audio/wav") if self.allow_tts else None

    def embed_text(self, text: str, **kwargs):
        return [0.5, 0.5, 0.0, 0.0]

    def _post_model(self, model: str, action: str, payload: dict, timeout_s: float):
        ans = {
            "matched": True,
            "detected_item": "红苹果",
            "praise_spoken": "哇，找到红苹果啦，小宝贝真棒！",
            "english_tip": "Apple, 苹果！",
            "bonus_fact": "苹果含有甜甜的果汁和维生素哦！",
        }
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(ans, ensure_ascii=False)}]}}]}


class V31Phase2MultimodalTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.db = self.base / "pet.db"
        migrate(self.db)
        self.hub = CanonicalPetHub(self.db, self.base / "gallery", timezone="Asia/Shanghai")
        self.books = BookPipeline(self.db, self.base / "books", broker=self.hub.broker)
        self.router = _FakeRouter()
        self.mem = DualMemoryStore(self.db, lambda: self.router, timezone="Asia/Shanghai")
        self.studio = ProgressiveBookStudio(
            self.db, self.base / "books", self.books, self.hub, self.mem, lambda: self.router,
        )
        self.treasure = TreasureHuntEngine(self.hub, self.mem, lambda: self.router)

    def tearDown(self) -> None:
        import threading
        for t in threading.enumerate():
            if t.name == "memory-episode" and t.is_alive():
                t.join(timeout=2.0)
        self._tmp.cleanup()

    def test_progressive_book_generates_pages_and_valid_kpb2(self) -> None:
        ref = _make_fallback_cover_jpg("原画", "测试封面", 1)
        man = self.studio.start_book(
            "彩虹小冒险",
            protagonist="团团",
            ref_image_bytes=ref,
            page_count=2,
            auto_push_board=True,
        )
        self.assertEqual(man["status"], "generating")
        self.assertEqual(man["ready_pages"], 1)
        self.assertTrue(man["pages"][0]["image_ready"])

        bid = man["book_id"]
        final = man
        for _ in range(40):
            cur = self.studio.get_manifest(bid)
            if cur and cur["status"] in ("ready", "error"):
                final = cur
                break
            time.sleep(0.1)
        self.assertEqual(final["status"], "ready")
        self.assertTrue(final["kpb2_ready"])
        self.assertEqual(final["pages"][0]["image_source"], "ref_cover")
        self.assertEqual(final["pages"][1]["image_source"], "gemini_image")
        self.assertEqual(final["pages"][0]["audio_source"], "gemini_tts")
        kpb_file = self.books.get_kpb2_file(bid)
        self.assertIsNotNone(kpb_file)
        self.assertGreater(kpb_file.stat().st_size, 5000)

        img_pair = self.studio.get_page_file(bid, 2, "image")
        aud_pair = self.studio.get_page_file(bid, 1, "audio")
        self.assertIsNotNone(img_pair)
        self.assertIsNotNone(aud_pair)

    def test_progressive_book_fallback_when_image_tts_unavailable(self) -> None:
        self.router.allow_image = False
        self.router.allow_tts = False
        man = self.studio.start_book("小熊睡觉", page_count=2, auto_push_board=False)
        bid = man["book_id"]
        final = man
        for _ in range(60):
            cur = self.studio.get_manifest(bid)
            if cur and cur["status"] in ("ready", "error"):
                final = cur
                break
            time.sleep(0.1)
        self.assertEqual(final["status"], "ready")
        self.assertTrue(final["kpb2_ready"])

    def test_treasure_hunt_start_and_verify_awards_stars_mastery_gallery(self) -> None:
        ch = self.treasure.start_challenge("tv-aris780d", child_name="圆圆")
        self.assertTrue(ch["ok"])
        jpg = _make_fallback_cover_jpg("apple", "red", 1)
        res = self.treasure.verify_photo(ch["challenge_id"], jpg, "image/jpeg", "tv-aris780d")
        self.assertTrue(res["ok"])
        self.assertTrue(res["matched"])
        self.assertEqual(res["stars_awarded"], 3)
        self.assertTrue(res["gallery_id"])
        self.assertGreaterEqual(self.hub.get_state()["total_stars"], 3)
        mastery = {r["card_id"]: r for r in self.hub.list_mastery(domain="english")}
        self.assertIn(ch["target_en"], mastery)

    def test_panel_phase2_hygiene(self) -> None:
        from services.pet_learning.panel import render

        html = str(render.hub_page(
            self.hub.get_state(),
            self.hub.get_tv_policy(),
            [{"item_id": "g_12345678", "source_terminal": "tv-draw", "title": "彩虹猫", "ai_comment": "真美", "created_at": 1798000000}],
            "Asia/Shanghai",
            "csrf-tok",
            progressive_books=[{"book_id": "ai_1_abc", "title": "小橘猫追彩虹", "ready_pages": 2, "page_count": 2, "kpb2_ready": True}],
        ))
        self.assertIn("AI 插画有声绘本工坊", html)
        self.assertIn("变成绘本", html)
        self.assertNotIn("\u00b7", html)
        self.assertNotIn("style=", html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("onclick=", html.lower())
        views_src = (ROOT / "services/pet_learning/panel/views.py").read_text(encoding="utf-8")
        self.assertNotIn("\u00b7", views_src)


if __name__ == "__main__":
    unittest.main()
