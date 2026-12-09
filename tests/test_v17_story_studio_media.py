"""Tests for V17 Phase A: Story Studio EdgeTTS narration and 6 rich illustrated scenes."""
from __future__ import annotations

from array import array
import asyncio
import builtins
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from s3_support import DEVICE, S3Base  # noqa: E402
from services.pet_learning import story_studio  # noqa: E402
from services.pet_learning.db import connect  # noqa: E402
from services.pet_learning.story_studio import (  # noqa: E402
    DEFAULT_TTS_VOICE,
    EDGE_TTS_TARGET_PEAK,
    PAGE_COUNT,
    StoryStudio,
    _CJK_FONT_CANDIDATES,
    _render_page_chime_pcm,
    render_page_frames,
    synthesize_edge_tts_pcm,
)
from tools import kpb2  # noqa: E402


def _make_fake_tts_modules(
    *,
    mp3_chunks: list[dict] | None = None,
    stream_error: Exception | None = None,
    stream_delay_s: float = 0.0,
    decoded_samples: array | None = None,
    decode_error: Exception | None = None,
) -> tuple[types.ModuleType, types.ModuleType, dict]:
    """Build lightweight fake ``edge_tts`` and ``miniaudio`` modules for offline testing."""
    recorded: dict = {"communicate_calls": [], "decode_calls": []}

    fake_edge_tts = types.ModuleType("edge_tts")

    class FakeCommunicate:
        def __init__(self, text: str, voice: str) -> None:
            self.text = text
            self.voice = voice
            recorded["communicate_calls"].append((text, voice))

        async def stream(self):
            if stream_delay_s > 0:
                await asyncio.sleep(stream_delay_s)
            if stream_error is not None:
                raise stream_error
            chunks = mp3_chunks if mp3_chunks is not None else [
                {"type": "WordBoundary", "text": "hi"},
                {"type": "audio", "data": b"ID3-FAKE-MP3-PART1"},
                {"type": "audio", "data": b"-PART2"},
            ]
            for chunk in chunks:
                yield chunk

    fake_edge_tts.Communicate = FakeCommunicate  # type: ignore[attr-defined]

    fake_miniaudio = types.ModuleType("miniaudio")

    class FakeSampleFormat:
        SIGNED16 = "SIGNED16"

    class FakeDecodedSoundFile:
        def __init__(self, samples: array) -> None:
            self.samples = samples

    def fake_decode(data: bytes, *, output_format=None, nchannels=None, sample_rate=None):
        recorded["decode_calls"].append({
            "data": data,
            "output_format": output_format,
            "nchannels": nchannels,
            "sample_rate": sample_rate,
        })
        if decode_error is not None:
            raise decode_error
        samples = decoded_samples if decoded_samples is not None else array(
            "h", [0, 5000, 10000, 5000, 0, -5000, -10000, -5000] * 100
        )
        return FakeDecodedSoundFile(samples)

    fake_miniaudio.SampleFormat = FakeSampleFormat  # type: ignore[attr-defined]
    fake_miniaudio.decode = fake_decode  # type: ignore[attr-defined]
    return fake_edge_tts, fake_miniaudio, recorded


class StorySceneIllustrationTests(unittest.TestCase):
    def test_six_pillow_scenes_are_valid_and_distinct(self):
        same_title = "团团的成长小绘本"
        same_text = "清晨阳光照进窗台，团团开心地开启今天的温暖小旅程。"
        mono_frames: list[bytes] = []
        grey_frames: list[bytes] = []

        for page_idx in range(PAGE_COUNT):
            mono, grey = render_page_frames(page_idx, same_title, same_text, use_pil=True)
            self.assertEqual(len(mono), kpb2.MONO_BYTES)
            self.assertEqual(len(grey), kpb2.GREY_BYTES)
            # Confirm all 4 grayscale levels (0, 1, 2, 3) are present in each rich scene
            levels = kpb2.unpack_grey(grey)
            unique_levels = set(levels)
            self.assertEqual(unique_levels, {0, 1, 2, 3}, f"page {page_idx} missing grey levels")
            mono_frames.append(mono)
            grey_frames.append(grey)

        # Every one of the 6 scenes must produce genuinely distinct image bytes
        self.assertEqual(len(set(mono_frames)), PAGE_COUNT)
        self.assertEqual(len(set(grey_frames)), PAGE_COUNT)

        # Page 6 (starry night sky) should have substantially more dark-gray pixels than Page 1 (sunny morning)
        p1_dark = kpb2.unpack_grey(grey_frames[0]).count(1)
        p6_dark = kpb2.unpack_grey(grey_frames[5]).count(1)
        self.assertGreater(p6_dark, p1_dark * 2)

    def test_cjk_font_candidates_include_linux_wqy_and_noto_bold(self):
        self.assertIn("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", _CJK_FONT_CANDIDATES)
        self.assertIn("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", _CJK_FONT_CANDIDATES)

    def test_pure_python_fallback_still_works_when_pillow_unavailable(self):
        real_import = builtins.__import__

        def block_pil(name, *args, **kwargs):
            if name == "PIL" or name.startswith("PIL."):
                raise ImportError("Pillow absent")
            return real_import(name, *args, **kwargs)

        frames = []
        with patch.object(builtins, "__import__", side_effect=block_pil):
            for page_idx in range(PAGE_COUNT):
                mono, grey = render_page_frames(page_idx, "标题", "测试内容", use_pil=True)
                self.assertEqual(len(mono), kpb2.MONO_BYTES)
                self.assertEqual(len(grey), kpb2.GREY_BYTES)
                frames.append(grey)
        self.assertEqual(len(set(frames)), PAGE_COUNT)


class EdgeTtsSynthesisTests(unittest.TestCase):
    def test_synthesize_edge_tts_pcm_decodes_24khz_mono_and_normalizes_peak(self):
        quiet_wave = array("h", [0, 4000, 10000, 4000, 0, -4000, -10000, -4000] * 150)
        fake_edge, fake_mini, rec = _make_fake_tts_modules(decoded_samples=quiet_wave)

        env = os.environ.copy()
        env.pop("KID_PET_STUDIO_OFFLINE_TTS", None)
        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"edge_tts": fake_edge, "miniaudio": fake_mini}
        ):
            pcm = synthesize_edge_tts_pcm("团团你好呀，今天要讲一个温暖的故事。", "zh-CN-YunxiNeural")

        self.assertIsNotNone(pcm)
        assert pcm is not None
        self.assertEqual(len(pcm), len(quiet_wave) * 2)
        self.assertEqual(len(pcm) % 2, 0)
        self.assertLessEqual(len(pcm), kpb2.MAX_PAGE_PCM)

        # Verify edge_tts and miniaudio invocation parameters
        self.assertEqual(
            rec["communicate_calls"],
            [("团团你好呀，今天要讲一个温暖的故事。", "zh-CN-YunxiNeural")],
        )
        self.assertEqual(len(rec["decode_calls"]), 1)
        dec = rec["decode_calls"][0]
        self.assertEqual(dec["data"], b"ID3-FAKE-MP3-PART1-PART2")
        self.assertEqual(dec["output_format"], "SIGNED16")
        self.assertEqual(dec["nchannels"], 1)
        self.assertEqual(dec["sample_rate"], 24000)

        # Verify gentle peak normalization (~0.88 of 32767 -> ~28835)
        out_samples = array("h")
        out_samples.frombytes(pcm)
        if sys.byteorder != "little":
            out_samples.byteswap()
        peak = max(abs(min(out_samples)), abs(max(out_samples)))
        expected_peak = int(round(32767 * EDGE_TTS_TARGET_PEAK))
        self.assertAlmostEqual(peak, expected_peak, delta=4)

    def test_synthesize_edge_tts_pcm_safe_inside_running_event_loop(self):
        fake_edge, fake_mini, _rec = _make_fake_tts_modules()
        env = os.environ.copy()
        env.pop("KID_PET_STUDIO_OFFLINE_TTS", None)

        async def _call_inside_loop() -> bytes | None:
            return synthesize_edge_tts_pcm("在事件循环中安全调用。", DEFAULT_TTS_VOICE)

        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"edge_tts": fake_edge, "miniaudio": fake_mini}
        ):
            pcm = asyncio.run(_call_inside_loop())

        self.assertIsNotNone(pcm)
        assert pcm is not None
        self.assertGreater(len(pcm), 0)
        self.assertEqual(len(pcm) % 2, 0)

    def test_synthesize_edge_tts_pcm_truncates_to_max_page_pcm(self):
        oversized = array("h", [12000]) * (kpb2.MAX_PAGE_PCM // 2 + 500)
        fake_edge, fake_mini, _rec = _make_fake_tts_modules(decoded_samples=oversized)
        env = os.environ.copy()
        env.pop("KID_PET_STUDIO_OFFLINE_TTS", None)
        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"edge_tts": fake_edge, "miniaudio": fake_mini}
        ):
            pcm = synthesize_edge_tts_pcm("超长音频自动截断测试。")
        self.assertIsNotNone(pcm)
        assert pcm is not None
        self.assertEqual(len(pcm), kpb2.MAX_PAGE_PCM)

    def test_synthesize_edge_tts_pcm_offline_env_and_error_fallbacks(self):
        fake_edge, fake_mini, rec = _make_fake_tts_modules()

        # 1) KID_PET_STUDIO_OFFLINE_TTS=1 returns None without invoking edge_tts
        with patch.dict(os.environ, {"KID_PET_STUDIO_OFFLINE_TTS": "1"}), patch.dict(
            sys.modules, {"edge_tts": fake_edge, "miniaudio": fake_mini}
        ):
            self.assertIsNone(synthesize_edge_tts_pcm("离线模式测试"))
        self.assertEqual(rec["communicate_calls"], [])

        env = os.environ.copy()
        env.pop("KID_PET_STUDIO_OFFLINE_TTS", None)

        # 2) Network failure returns None cleanly
        err_edge, err_mini, _ = _make_fake_tts_modules(stream_error=OSError("network unreachable"))
        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"edge_tts": err_edge, "miniaudio": err_mini}
        ):
            self.assertIsNone(synthesize_edge_tts_pcm("网络异常测试"))

        # 3) Timeout returns None cleanly
        slow_edge, slow_mini, _ = _make_fake_tts_modules(stream_delay_s=0.4)
        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"edge_tts": slow_edge, "miniaudio": slow_mini}
        ):
            self.assertIsNone(synthesize_edge_tts_pcm("超时测试", timeout_s=0.05))

        # 4) Decode error returns None cleanly
        dec_edge, dec_mini, _ = _make_fake_tts_modules(decode_error=RuntimeError("bad mp3"))
        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"edge_tts": dec_edge, "miniaudio": dec_mini}
        ):
            self.assertIsNone(synthesize_edge_tts_pcm("解码失败测试"))

        # 5) Missing optional dependency returns None cleanly
        real_import = builtins.__import__

        def block_edge_tts(name, *args, **kwargs):
            if name in ("edge_tts", "miniaudio"):
                raise ImportError(f"{name} missing")
            return real_import(name, *args, **kwargs)

        with patch.dict(os.environ, env, clear=True), patch.object(
            builtins, "__import__", side_effect=block_edge_tts
        ):
            self.assertIsNone(synthesize_edge_tts_pcm("缺少依赖测试"))


class StoryStudioMediaIntegrationTests(S3Base):
    def test_create_and_push_uses_device_voice_pref_and_reports_tts_pages(self):
        # Set custom TTS voice in device_voice_prefs
        with connect(self.path) as db:
            db.execute(
                "INSERT INTO device_voice_prefs(device_id, weather_city, weather_lat, weather_lon, "
                "tts_voice, updated_at) VALUES(?, '上海', 31.23, 121.47, 'zh-CN-YunxiNeural', ?)",
                (DEVICE, int(self.now)),
            )

        calls: list[tuple[str, str]] = []

        def fake_tts(text: str, voice: str = DEFAULT_TTS_VOICE, **_kw) -> bytes | None:
            calls.append((text, voice))
            # Succeed on first 4 pages, return None on pages 5-6 to verify per-page chime fallback
            if len(calls) <= 4:
                return (b"\x10\x20" * 1200)
            return None

        studio = StoryStudio(
            self.path,
            self.app.state.content_catalog,
            self.app.state.content_distribution,
            lambda: None,
            clock=lambda: self.now,
            enable_tts=True,
        )

        with patch.object(story_studio, "synthesize_edge_tts_pcm", side_effect=fake_tts):
            res = studio.create_and_push(DEVICE, "按时刷牙真棒", protagonist="团团")

        self.assertEqual(res["tts_pages"], 4)
        self.assertEqual(len(calls), PAGE_COUNT)
        self.assertTrue(all(v == "zh-CN-YunxiNeural" for _, v in calls))

        blob = self.app.state.content_catalog.package_path(res["sha256"]).read_bytes()
        parsed = kpb2.parse(blob)
        self.assertEqual(len(parsed["pages"]), PAGE_COUNT)
        for page in parsed["pages"]:
            self.assertEqual(len(page["mono"]), kpb2.MONO_BYTES)
            self.assertEqual(len(page["grey"]), kpb2.GREY_BYTES)
        # First 4 pages embedded synthesized TTS PCM; pages 5-6 fell back cleanly to chime PCM
        self.assertEqual(blob.count(b"\x10\x20" * 1200), 4)
        self.assertIn(_render_page_chime_pcm(5), blob)
        self.assertIn(_render_page_chime_pcm(6), blob)

    def test_explicit_audio_synthesizer_takes_precedence_over_edge_tts(self):
        tts_calls: list[tuple[str, str]] = []
        synth_calls: list[tuple[int, str]] = []

        def custom_synth(page_num: int, text: str) -> bytes:
            synth_calls.append((page_num, text))
            return b"\x05\x06" * 600

        studio = StoryStudio(
            self.path,
            self.app.state.content_catalog,
            self.app.state.content_distribution,
            lambda: None,
            clock=lambda: self.now,
            audio_synthesizer=custom_synth,
            enable_tts=True,
        )
        with patch.object(
            story_studio,
            "synthesize_edge_tts_pcm",
            side_effect=lambda t, v=DEFAULT_TTS_VOICE: (tts_calls.append((t, v)), b"\x99\x88" * 600)[1],
        ):
            res = studio.create_and_push(DEVICE, "整理小书桌")

        self.assertEqual(res["tts_pages"], 0)
        self.assertEqual(tts_calls, [])
        self.assertEqual(len(synth_calls), PAGE_COUNT)
        blob = self.app.state.content_catalog.package_path(res["sha256"]).read_bytes()
        self.assertEqual(len(kpb2.parse(blob)["pages"]), PAGE_COUNT)
        self.assertEqual(blob.count(b"\x05\x06" * 600), PAGE_COUNT)

    def test_default_voice_and_offline_guard_in_story_studio(self):
        calls: list[tuple[str, str]] = []

        def fake_tts(text: str, voice: str = DEFAULT_TTS_VOICE, **_kw) -> bytes | None:
            calls.append((text, voice))
            return b"\x01\x02" * 600

        # When device_voice_prefs has no row, falls back to DEFAULT_TTS_VOICE
        studio_on = StoryStudio(
            self.path,
            self.app.state.content_catalog,
            self.app.state.content_distribution,
            lambda: None,
            clock=lambda: self.now,
            enable_tts=True,
        )
        with patch.object(story_studio, "synthesize_edge_tts_pcm", side_effect=fake_tts):
            res_on = studio_on.create_and_push(DEVICE, "早睡早起好宝宝")
        self.assertEqual(res_on["tts_pages"], PAGE_COUNT)
        self.assertEqual(len(calls), PAGE_COUNT)
        self.assertTrue(all(v == DEFAULT_TTS_VOICE for _, v in calls))

        # Default enable_tts=None under PYTEST_CURRENT_TEST or KID_PET_STUDIO_OFFLINE_TTS=1 skips EdgeTTS
        calls.clear()
        studio_auto = StoryStudio(
            self.path,
            self.app.state.content_catalog,
            self.app.state.content_distribution,
            lambda: None,
            clock=lambda: self.now,
        )
        with patch.dict(os.environ, {"PYTEST_CURRENT_TEST": "tests/test_v17_story_studio_media.py::x"}), patch.object(
            story_studio, "synthesize_edge_tts_pcm", side_effect=fake_tts
        ):
            res_auto = studio_auto.create_and_push(DEVICE, "勇敢分享玩具")
        self.assertEqual(res_auto["tts_pages"], 0)
        self.assertEqual(calls, [])

    def test_dockerfile_and_hygiene_invariants(self):
        dockerfile = (ROOT / "deploy" / "Dockerfile.pet-learning").read_text(encoding="utf-8")
        self.assertIn("fonts-wqy-zenhei", dockerfile)
        self.assertIn("Pillow>=10,<12", dockerfile)
        self.assertIn("edge-tts>=6.1,<8", dockerfile)
        self.assertIn("miniaudio>=1.59,<2", dockerfile)

        for rel in (
            "services/pet_learning/story_studio.py",
            "deploy/Dockerfile.pet-learning",
            "tests/test_v17_story_studio_media.py",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("\u00b7", src, rel)


if __name__ == "__main__":
    unittest.main()
