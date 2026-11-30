"""Unit tests for the V9-V10 interactive preview portal builder (`tools/build_v10_preview_portal.py`)."""

from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
import wave
import zlib

from tools.build_v10_preview_portal import (
    PortalBuildError,
    build_portal,
    check_js_syntax_with_node,
    collect_referenced_assets,
    extract_embedded_portal_data,
    main as portal_cli_main,
    verify_portal_directory,
)


def _write_tiny_png(path: Path, width: int = 800, height: int = 480) -> None:
    """Write a minimal valid grayscale PNG without external image dependencies."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    # Single scanline pattern repeated (filter byte 0 + grayscale bytes)
    row = b"\x00" + (b"\xf4" * width)
    compressed = zlib.compress(row * min(height, 4) if height > 4 else row * height)
    if height > 4:
        # Keep valid full-height stream while staying fast in unit tests
        compressed = zlib.compress(row * height, level=1)
    png_bytes = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")
    path.write_bytes(png_bytes)


def _write_tiny_wav(path: Path, frames: int = 400, rate: int = 16000) -> None:
    """Write a valid mono PCM16 WAV (> 44 bytes)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x10\x00\xf0\xff" * (frames // 2))


class _DOMTracker(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.script_count = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if attr_map.get("id"):
            self.ids.add(str(attr_map["id"]))
        if tag == "script":
            self.script_count += 1


def _populate_mock_preview_root(root: Path) -> None:
    fw_dir = root / "firmware_assets"
    media_dir = root / "media_assets"

    # Firmware PNGs + synth WAVs
    for s_name in ("guide_dial", "home_stage2", "care_weekly", "parent_p3", "game_stars3", "game_addsub"):
        _write_tiny_png(fw_dir / "screens" / f"{s_name}.png", 800, 480)
    for a_name in ("melody_01", "rhythm_01", "inst_piano", "guide_tone_750"):
        _write_tiny_wav(fw_dir / "audio" / f"{a_name}.wav")

    fw_manifest = {
        "screens": [
            {
                "id": "guide_dial",
                "category": "guide",
                "action_hint": "DialSelectPress",
                "title_zh": "操作引导：上下拨动选卡",
                "subtitle_zh": "首次进入单层选卡界面角标",
                "guide_tip_zh": "上下拨动选卡 → 短按确定",
                "image": "screens/guide_dial.png",
                "audio": "audio/guide_tone_750.wav",
            },
            {
                "id": "home_stage2",
                "category": "home",
                "title_zh": "首页成长阶段：好奇团团",
                "subtitle_zh": "应季心愿气泡与蝴蝶结装扮",
                "guide_tip_zh": "拨轮切换底部入口 → 短按进入",
                "image": "screens/home_stage2.png",
            },
            {
                "id": "care_weekly",
                "category": "care",
                "title_zh": "周日 7×4 一周回顾与 25 贴纸相册",
                "image": "screens/care_weekly.png",
            },
            {
                "id": "parent_p3",
                "category": "parent",
                "title_zh": "家长菜单第 3 页：本周只读概览 P3",
                "image": "screens/parent_p3.png",
            },
            {
                "id": "game_stars3",
                "category": "game_menu",
                "stars": 3,
                "title_zh": "二级游戏菜单：满 3 星双层金边卡",
                "image": "screens/game_stars3.png",
            },
            {
                "id": "game_addsub",
                "category": "game_v10_brain",
                "game_id": 60,
                "title_zh": "V10 新增：加一加少一少 (AddSub)",
                "subtitle_zh": "动态加减认知题 </script> 安全转义测试",
                "image": "screens/game_addsub.png",
            },
        ],
        "audios": [
            {"id": "melody_01", "category": "melody", "title_zh": "小星星", "audio": "audio/melody_01.wav"},
            {"id": "rhythm_01", "category": "rhythm", "title_zh": "节奏第 1 组", "audio": "audio/rhythm_01.wav"},
            {"id": "inst_piano", "category": "instrument", "title_zh": "小钢琴", "audio": "audio/inst_piano.wav"},
            {"id": "guide_750", "category": "guide_tone", "title_zh": "引导双音节", "audio": "audio/guide_tone_750.wav"},
        ],
    }
    (fw_dir / "manifest.json").write_text(json.dumps(fw_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Courses assets & manifest
    c_dir = media_dir / "courses" / "shapes_and_stars"
    _write_tiny_png(c_dir / "q1_stem.png", 800, 480)
    for i in range(3):
        _write_tiny_png(c_dir / f"opt_{i}.png", 96, 96)
        _write_tiny_wav(c_dir / f"opt_{i}.wav")
    for w_name in ("intro", "q1_prompt", "fb_ok", "fb_retry", "fb_reveal", "fb_quit", "fb_clear"):
        _write_tiny_wav(c_dir / f"{w_name}.wav")

    courses_manifest = {
        "courses": [
            {
                "course_id": "shapes_and_stars",
                "content_id": 20031,
                "title_zh": "图形星配对",
                "dir": "courses/shapes_and_stars",
                "intro_text": "欢迎来到图形星配对课堂！",
                "intro_audio": "intro.wav",
                "feedback": {
                    "correct": {"text": "太棒啦，找对啦！", "audio": "fb_ok.wav"},
                    "try_again": {"text": "没关系，再仔细看看形状哦～", "audio": "fb_retry.wav"},
                    "reveal": {"text": "看，这颗星星有五个角。", "audio": "fb_reveal.wav"},
                    "exit": {"text": "下次再一起来玩吧！", "audio": "fb_quit.wav"},
                    "complete": {"text": "图形星配对全部完成啦！", "audio": "fb_clear.wav"},
                },
                "rounds": [
                    {
                        "number": 1,
                        "prompt_text": "请找出和上面一样的五角星卡片。",
                        "prompt_image": "q1_stem.png",
                        "prompt_audio": "q1_prompt.wav",
                        "answer_index": 1,
                        "options": [
                            {"key": "circle", "label": "小圆片", "image": "opt_0.png", "audio": "opt_0.wav"},
                            {"key": "star", "label": "五角星", "image": "opt_1.png", "audio": "opt_1.wav"},
                            {"key": "square", "label": "小方框", "image": "opt_2.png", "audio": "opt_2.wav"},
                        ],
                    }
                ],
            }
        ]
    }
    (media_dir / "courses_manifest.json").write_text(json.dumps(courses_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Books assets & manifest (KPB2 v4 interactive + branching + quiz)
    b_dir = media_dir / "books" / "interactive_demo"
    for p_img in ("p1_before", "p1_after", "p2_branch", "p3_end_a", "p4_end_b", "p5_after"):
        _write_tiny_png(b_dir / f"{p_img}.png", 800, 480)
    for icon_name in ("left_icon", "right_icon", "cat_icon", "dog_icon"):
        _write_tiny_png(b_dir / f"{icon_name}.png", 96, 96)
    for wav_name in ("p1", "p1_reveal", "p2", "q_way", "opt_left", "opt_right", "p3", "q_pet", "opt_cat", "opt_dog", "p4"):
        _write_tiny_wav(b_dir / f"{wav_name}.wav")

    books_manifest = {
        "books": [
            {
                "book_id": "interactive_test",
                "content_id": 905,
                "title_zh": "KPB2 v4 互动与分支演示书",
                "dir": "books/interactive_demo",
                "pages": [
                    {
                        "number": 1,
                        "text": "树上有红苹果，轻轻摇一摇看看会发生什么？",
                        "image": "p1_before.png",
                        "audio": "p1.wav",
                        "action": "shake",
                        "after_reveal": "p1_after.png",
                        "reveal_audio": "p1_reveal.wav",
                    },
                    {
                        "number": 2,
                        "text": "来到小路口，你想走左边还是右边？",
                        "image": "p2_branch.png",
                        "audio": "p2.wav",
                        "questions": [
                            {
                                "prompt": "走哪条小路呢？",
                                "prompt_audio": "q_way.wav",
                                "options": [
                                    {"key": "left", "label": "左边花径", "icon": "left_icon.png", "audio": "opt_left.wav", "goto": 3},
                                    {"key": "right", "label": "右边小桥", "icon": "right_icon.png", "audio": "opt_right.wav", "goto": 4},
                                ],
                            }
                        ],
                    },
                    {
                        "number": 3,
                        "text": "花径边有一只小猫在晒太阳。",
                        "image": "p3_end_a.png",
                        "audio": "p3.wav",
                        "next": "end",
                        "question": {
                            "prompt": "谁在花径边晒太阳呀？",
                            "prompt_audio": "q_pet.wav",
                            "answer_index": 0,
                            "options": [
                                {"key": "cat", "label": "小猫咪", "icon": "cat_icon.png", "audio": "opt_cat.wav"},
                                {"key": "dog", "label": "小狗", "icon": "dog_icon.png", "audio": "opt_dog.wav"},
                            ],
                        },
                    },
                    {
                        "number": 4,
                        "text": "小桥那边天黑啦，扣下来再翻开看星星。",
                        "image": "p4_end_b.png",
                        "audio": "p4.wav",
                        "interaction": {
                            "action": "face_down",
                            "button_label_zh": "模拟翻转扣下",
                            "instruction_zh": "轻轻扣下再翻回正面看满天繁星",
                            "before_image": "p4_end_b.png",
                            "after_reveal_image": "p5_after.png",
                        },
                    },
                ],
            }
        ]
    }
    (media_dir / "books_manifest.json").write_text(json.dumps(books_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Voices assets & manifest
    v_dir = media_dir / "voices"
    for vid in ("750", "660", "401", "1320"):
        _write_tiny_wav(v_dir / f"{vid}.wav")

    voices_manifest = {
        "status": "draft_for_parent_audition",
        "voices": [
            {
                "id": 750,
                "category": "guide",
                "hint": "DialSelectPress",
                "slug": "first_dial_select",
                "when_zh": "首次进入单层选卡/答题界面",
                "text": "上下拨一拨选卡片，再轻轻按一下就好啦。",
                "audio": "voices/750.wav",
                "approved": False,
            },
            {
                "id": 660,
                "category": "game_rules",
                "games": [60],
                "names": ["AddSub"],
                "when_zh": "加一加少一少",
                "text": "看看添上或拿走以后有几个，选一张一样多的卡片吧。",
                "audio": "voices/660.wav",
                "approved": False,
            },
            {
                "id": 401,
                "category": "companion",
                "temperament": "curious",
                "when_zh": "早安陪伴问候",
                "text": "早上好呀！今天窗外有什么好玩的新发现吗？",
                "audio": "voices/401.wav",
                "approved": False,
            },
            {
                "id": 1320,
                "category": "care",
                "when_zh": "周日睡前日记第 2 页：一周回顾开头",
                "text": "这一周我们一起度过了好多温暖的时光呀。",
                "audio": "voices/1320.wav",
                "approved": False,
            },
        ],
    }
    (media_dir / "voices_manifest.json").write_text(json.dumps(voices_manifest, ensure_ascii=False, indent=2), encoding="utf-8")


class TestV10PreviewPortal(unittest.TestCase):
    def test_end_to_end_build_crosslink_html_and_node_syntax(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v10_portal_test_") as tmp:
            root = Path(tmp)
            _populate_mock_preview_root(root)

            report = build_portal(root, strict=True)
            self.assertEqual(report["broken_links"], 0)
            self.assertGreaterEqual(report["verified_png_count"], 15)
            self.assertGreaterEqual(report["verified_wav_count"], 20)

            html_path = root / "index.html"
            json_path = root / "portal_data.json"
            self.assertTrue(html_path.is_file())
            self.assertTrue(json_path.is_file())

            html_text = html_path.read_text(encoding="utf-8")
            # Ensure dangerous </script> inside subtitle_zh was safely escaped in HTML
            self.assertNotIn("动态加减认知题 </script>", html_text)

            tracker = _DOMTracker()
            tracker.feed(html_text)
            for expected_id in (
                "global-search-input",
                "stats-strip",
                "panel-screens",
                "panel-games",
                "panel-courses",
                "panel-books",
                "panel-voices",
                "portal-data",
                "lightbox-backdrop",
            ):
                self.assertIn(expected_id, tracker.ids)

            embedded = extract_embedded_portal_data(html_text)
            external = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(embedded, external)

            # Verify automatic cross-linking of game spoken rule & guide voice
            by_id = {s["id"]: s for s in embedded["screens"]}
            self.assertEqual(by_id["game_addsub"]["rule_audio"], "media_assets/voices/660.wav")
            self.assertIn("添上或拿走", by_id["game_addsub"]["rule_text"])
            self.assertEqual(by_id["guide_dial"]["guide_voice_audio"], "media_assets/voices/750.wav")

            # Verify KPB2 v4 interaction, branching, and quiz extraction
            book = embedded["books"][0]
            self.assertIn("kpb4", book["filter_keys"])
            self.assertIn("✨ 机关互动", book["tags"])
            self.assertIn("branch", book["filter_keys"])
            self.assertIn("quiz", book["filter_keys"])
            self.assertEqual(book["pages"][0]["interaction"]["action"], "shake")
            self.assertEqual(book["pages"][0]["interaction"]["after_image"], "media_assets/books/interactive_demo/p1_after.png")
            self.assertEqual(book["pages"][3]["interaction"]["action"], "face_down")
            self.assertEqual(book["pages"][3]["interaction"]["after_image"], "media_assets/books/interactive_demo/p5_after.png")
            self.assertEqual(book["pages"][1]["branches"][0]["target_page"], 3)
            self.assertEqual(book["pages"][2]["next_page"], "end")
            self.assertEqual(book["pages"][2]["questions"][0]["answer_index"], 0)

            # Verify Tab 3 subtitle toggle bar & Tab 4 magic badge hooks in template
            self.assertIn("course-subtitle-bar", html_text)
            self.assertIn("语音题干字幕条", html_text)
            self.assertIn("badge-magic", html_text)

            # Verify all voice entries remain unapproved drafts
            self.assertTrue(all(v["approved"] is False for v in embedded["voices"]))

            # Verify every referenced relative path uses clean POSIX slashes
            pngs, wavs = collect_referenced_assets(embedded)
            for rel in pngs | wavs:
                self.assertNotIn("\\", rel)
                self.assertFalse(rel.startswith("/"))
                self.assertTrue((root / rel).is_file())

            # Validate inline JavaScript via `node --check` if node is installed
            if shutil.which("node"):
                self.assertTrue(check_js_syntax_with_node(html_text))

            # Exercise CLI `--firmware-dir` + `--media-dir` + `--output-dir` and `--verify-only`
            rc_build = portal_cli_main([
                "--firmware-dir", str(root / "firmware_assets"),
                "--media-dir", str(root / "media_assets"),
                "--output-dir", str(root),
            ])
            self.assertEqual(rc_build, 0)
            rc = portal_cli_main(["--preview-root", str(root), "--verify-only"])
            self.assertEqual(rc, 0)

    def test_strict_verification_catches_missing_or_corrupt_assets(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v10_portal_neg_") as tmp:
            root = Path(tmp)
            _populate_mock_preview_root(root)
            build_portal(root, strict=True)

            # 1) Truncate a WAV to <= 44 bytes (header only, empty audio payload)
            bad_wav = root / "media_assets" / "voices" / "660.wav"
            bad_wav.write_bytes(b"RIFF" + b"\x24\x00\x00\x00" + b"WAVE" + b"\x00" * 32)
            with self.assertRaises(PortalBuildError):
                verify_portal_directory(root, strict_files=True)

            # Restore WAV, then delete a referenced PNG
            _write_tiny_wav(bad_wav)
            verify_portal_directory(root, strict_files=True)
            missing_png = root / "firmware_assets" / "screens" / "parent_p3.png"
            missing_png.unlink()
            with self.assertRaises(PortalBuildError):
                verify_portal_directory(root, strict_files=True)

    def test_rejects_parent_traversal_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v10_portal_path_") as tmp:
            root = Path(tmp)
            _populate_mock_preview_root(root)
            fw_manifest_path = root / "firmware_assets" / "manifest.json"
            data = json.loads(fw_manifest_path.read_text(encoding="utf-8"))
            data["screens"][0]["image"] = "../../outside.png"
            fw_manifest_path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(PortalBuildError):
                build_portal(root, strict=False)


if __name__ == "__main__":
    unittest.main()
