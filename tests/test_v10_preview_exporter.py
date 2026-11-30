"""Unit and E2E contract tests for the V10 C++ firmware preview exporter
(tools/export_v10_preview_assets.cc + tools/convert_preview_pbm.py).
"""
from __future__ import annotations

import array
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image

from tools import convert_preview_pbm as conv

ROOT = Path(__file__).resolve().parent.parent
EXPORTER_CC = ROOT / "tools" / "export_v10_preview_assets.cc"
WORKFLOW_YML = ROOT / ".github" / "workflows" / "v10-preview-gallery.yml"


def _make_p4_pbm(width: int = 800, height: int = 480, checker: bool = True) -> bytes:
    row_bytes = (width + 7) // 8
    raster = bytearray(row_bytes * height)
    if checker:
        for y in range(height):
            pattern = 0xAA if (y % 2 == 0) else 0x55
            for bx in range(row_bytes):
                raster[y * row_bytes + bx] = pattern
        # Force pixel (0, 0) black (bit 0x80 = 1) and pixel (1, 0) white (bit 0x40 = 0)
        raster[0] = (raster[0] | 0x80) & (~0x40 & 0xFF)
    header = f"P4\n{width} {height}\n".encode("ascii")
    return header + bytes(raster)


def _write_wav(path: Path, frames: int = 4800, rate: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    samples = array.array("h", [int(4000 * ((i % 48) / 24.0 - 1.0)) for i in range(frames)])
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(samples.tobytes())


class TestV10PreviewConverter(unittest.TestCase):
    def test_pbm_to_epaper_png_exact_pixels_and_clean_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "pbm").mkdir()
            pbm_a = base / "pbm" / "guide_06_tilt_board.pbm"
            pbm_b = base / "pbm" / "care_diary_sunday_7x4.pbm"
            pbm_c = base / "pbm" / "guide_00_none_sleep.pbm"
            pbm_a.write_bytes(_make_p4_pbm())
            pbm_b.write_bytes(_make_p4_pbm())
            pbm_c.write_bytes(_make_p4_pbm())

            _write_wav(base / "audio" / "guide" / "guide_755.wav")
            _write_wav(base / "audio" / "songs" / "song_00_xiaoxingxing.wav", frames=24000 * 18)

            raw = {
                "schema": "xiaozhi-pet-v10-firmware-preview/1",
                "scenes": [
                    {
                        "id": "guide_06_tilt_board",
                        "category": "action_guide",
                        "tab_group": "tab1_firmware",
                        "title_zh": "倾斜引导",
                        "subtitle_zh": "滚球",
                        "guide_tip_zh": "左右歪一歪",
                        "pbm": "pbm/guide_06_tilt_board.pbm",
                        "image": "images/guide_06_tilt_board.png",
                        "audio": "audio/guide/guide_755.wav",
                        "action_hint": "tilt_board",
                        "action_hint_id": 6,
                        "guide_emphasis": False,
                        "black_pixels": 192000,
                        "game_id": 4,
                        "rule_kps_id": 0,
                        "spoken_rule_zh": "",
                        "stars": 0,
                    },
                    {
                        "id": "care_diary_sunday_7x4",
                        "category": "care_and_ritual",
                        "tab_group": "tab1_firmware",
                        "title_zh": "周日回顾",
                        "subtitle_zh": "7x4",
                        "guide_tip_zh": "短按继续",
                        "pbm": "pbm/care_diary_sunday_7x4.pbm",
                        "image": "images/care_diary_sunday_7x4.png",
                        "audio": "audio/guide/guide_755.wav",
                        "action_hint": "press_to_start",
                        "action_hint_id": 5,
                        "guide_emphasis": False,
                        "black_pixels": 192000,
                        "game_id": 0,
                        "rule_kps_id": 0,
                        "spoken_rule_zh": "",
                        "stars": 0,
                    },
                    {
                        "id": "guide_00_none_sleep",
                        "category": "action_guide",
                        "tab_group": "tab1_firmware",
                        "title_zh": "安睡",
                        "subtitle_zh": "无角标",
                        "guide_tip_zh": "任意键唤醒",
                        "pbm": "pbm/guide_00_none_sleep.pbm",
                        "image": "images/guide_00_none_sleep.png",
                        "audio": "",
                        "action_hint": "none",
                        "action_hint_id": 0,
                        "guide_emphasis": False,
                        "black_pixels": 192000,
                        "game_id": 0,
                        "rule_kps_id": 0,
                        "spoken_rule_zh": "",
                        "stars": 0,
                    },
                ],
                "audios": [
                    {
                        "id": "song_00_xiaoxingxing",
                        "category": "melody_song",
                        "synth_engine": "MelodySynth",
                        "title_zh": "小星星",
                        "subtitle_zh": "公有领域",
                        "guide_tip_zh": "短按播放",
                        "image": "images/guide_06_tilt_board.png",
                        "audio": "audio/songs/song_00_xiaoxingxing.wav",
                        "sample_rate_hz": 24000,
                        "duration_ms": 18000,
                        "samples": 432000,
                    }
                ],
            }
            (base / "manifest_raw.json").write_text(json.dumps(raw), encoding="utf-8")

            manifest = conv.convert_directory(base, clean_pbm=True)
            self.assertFalse((base / "pbm").exists())
            self.assertFalse((base / "manifest_raw.json").exists())
            self.assertTrue((base / "manifest.json").is_file())
            self.assertEqual(manifest["counts"]["scenes"], 3)
            self.assertEqual(manifest["counts"]["audios"], 1)
            self.assertEqual(manifest["counts"]["melody_songs"], 1)

            by_id = {s["id"]: s for s in manifest["scenes"]}
            self.assertEqual(by_id["guide_06_tilt_board"]["badge_bbox"], [742, 54, 790, 106])
            self.assertEqual(by_id["care_diary_sunday_7x4"]["badge_bbox"], [30, 52, 78, 104])
            self.assertIsNone(by_id["guide_00_none_sleep"]["badge_bbox"])

            with Image.open(base / "images" / "guide_06_tilt_board.png") as im:
                self.assertEqual(im.size, (800, 480))
                rgb = im.convert("RGB")
                self.assertEqual(rgb.getpixel((0, 0)), conv.INK_RGB)
                self.assertEqual(rgb.getpixel((1, 0)), conv.PAPER_RGB)

    def test_rejects_bad_dimensions_and_broken_wav(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bad_pbm = base / "bad.pbm"
            bad_pbm.write_bytes(_make_p4_pbm(width=400, height=240))
            with self.assertRaises(ValueError):
                conv.pbm_to_epaper_png(bad_pbm, base / "out.png")

            tiny_wav = base / "tiny.wav"
            tiny_wav.write_bytes(b"RIFF" + b"\x00" * 20)
            with self.assertRaises(ValueError):
                conv.verify_wav(tiny_wav)

    def test_exporter_source_and_workflow_contract(self) -> None:
        self.assertTrue(EXPORTER_CC.is_file())
        self.assertTrue(WORKFLOW_YML.is_file())
        cc = EXPORTER_CC.read_text(encoding="utf-8")
        for token in (
            "SceneComposer::Render",
            "MelodySynth",
            "PercussionSynth",
            "InstrumentSynth",
            "RenderGuideFallbackPcm",
            "PlayGame::AddSub",
            "PlayGame::CountCompare",
            "PlayGame::OddOneOut",
            "PlayGame::HalfMatch",
            "PlayGame::SequenceNext",
            "PlayGame::WhereIsIt",
            "PlayGame::EmotionMatch",
            "PlayGame::DailySafety",
            "CareKind::Diary",
            "CareKind::Album",
            "CareKind::Bedsong",
            "ParentMenu",
            "bookshelf_bookmark_resume",
            "parent_page2_save_archive",
        ):
            self.assertIn(token, cc)

        yml = WORKFLOW_YML.read_text(encoding="utf-8")
        self.assertIn("v10-firmware-preview-assets", yml)
        self.assertIn("actions/upload-artifact@v4", yml)
        self.assertIn("workflow_dispatch", yml)

    def test_live_exported_bundle_when_env_set(self) -> None:
        live_dir_str = os.environ.get("V10_PREVIEW_ASSET_DIR", "").strip()
        if not live_dir_str:
            return
        live_dir = Path(live_dir_str)
        manifest_path = live_dir / "manifest.json"
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        scenes = manifest["scenes"]
        audios = manifest["audios"]
        self.assertGreaterEqual(len(scenes), 80)
        self.assertGreaterEqual(len(audios), 35)
        self.assertEqual(manifest["counts"]["melody_songs"], 10)
        self.assertEqual(manifest["counts"]["rhythm_demos"], 10)
        self.assertEqual(manifest["counts"]["instrument_synths"], 10)
        self.assertGreaterEqual(manifest["counts"]["guide_tones"], 16)

        hint_ids = {s["action_hint_id"] for s in scenes}
        self.assertEqual(hint_ids, set(range(12)))
        self.assertTrue(any(s.get("guide_emphasis") for s in scenes))

        for gid in range(60, 68):
            cnt = sum(1 for s in scenes if s.get("game_id") == gid and s["category"] == "games_v10_brain")
            self.assertGreaterEqual(cnt, 2, f"V10 game_id {gid} needs >= 2 representative scenes")

        for s in scenes:
            for key in ("id", "category", "title_zh", "subtitle_zh", "guide_tip_zh", "image", "audio"):
                self.assertIn(key, s)
            conv.verify_png(live_dir / s["image"])
            if s["audio"]:
                conv.verify_wav(live_dir / s["audio"])

        for a in audios:
            for key in ("id", "category", "title_zh", "subtitle_zh", "guide_tip_zh", "image", "audio"):
                self.assertIn(key, a)
            conv.verify_png(live_dir / a["image"])
            stats = conv.verify_wav(live_dir / a["audio"])
            if a["category"] == "melody_song":
                self.assertGreaterEqual(stats["duration_ms"], 15000)
                self.assertLessEqual(stats["duration_ms"], 26000)


if __name__ == "__main__":
    unittest.main()
