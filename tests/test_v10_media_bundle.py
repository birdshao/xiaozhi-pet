"""Unit and contract tests for `tools/build_v10_media_bundle.py`."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request
import wave

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import build_v10_media_bundle  # noqa: E402


def _forbid_network(*args, **kwargs):
    raise AssertionError("network access is forbidden during offline bundle export")


class V10MediaBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="test_v10_bundle_")
        cls.out = Path(cls._tmp.name) / "media_assets"
        with patch.object(urllib.request, "urlopen", side_effect=_forbid_network):
            cls.summary = build_v10_media_bundle.build_bundle(
                cls.out, tts="tone", quick=True
            )
        cls.courses = json.loads(
            (cls.out / "courses_manifest.json").read_text(encoding="utf-8")
        )
        cls.books = json.loads(
            (cls.out / "books_manifest.json").read_text(encoding="utf-8")
        )
        cls.voices = json.loads(
            (cls.out / "voices_manifest.json").read_text(encoding="utf-8")
        )

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _assert_valid_wav(self, rel_path: str) -> None:
        self.assertNotIn("\\", rel_path)
        full = self.out / rel_path
        self.assertTrue(full.is_file(), f"missing WAV: {rel_path}")
        self.assertGreater(full.stat().st_size, 44, f"empty WAV header: {rel_path}")
        with wave.open(str(full), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 24000)
            self.assertGreaterEqual(wf.getnframes(), 2400)

    def _assert_valid_png(self, rel_path: str, expected_size: tuple[int, int] | None = None) -> None:
        self.assertNotIn("\\", rel_path)
        full = self.out / rel_path
        self.assertTrue(full.is_file(), f"missing PNG: {rel_path}")
        self.assertGreater(full.stat().st_size, 64, f"empty PNG: {rel_path}")
        with Image.open(full) as im:
            if expected_size is not None:
                self.assertEqual(im.size, expected_size, f"unexpected size for {rel_path}")
            else:
                self.assertGreater(im.size[0], 0)
                self.assertGreater(im.size[1], 0)

    def test_all_nine_kpg1_courses_exported_with_guidance_and_feedback(self):
        self.assertEqual(self.courses["status"], "draft_for_parent_audition")
        self.assertIs(self.courses["approved"], False)
        self.assertEqual(self.courses["course_count"], 9)
        self.assertEqual(len(self.courses["courses"]), 9)

        expected_slugs = {
            "post_office_cards",
            "animal_sounds",
            "picture_count",
            "shapes_and_stars",
            "big_small_compare",
            "counting_1_to_5_plus",
            "animal_friends_habits",
            "block_tower_math",
            "daily_good_habits",
        }
        self.assertEqual({c["id"] for c in self.courses["courses"]}, expected_slugs)
        v10_new = {c["id"] for c in self.courses["courses"] if c["is_v10_new"]}
        self.assertEqual(len(v10_new), 6)

        for course in self.courses["courses"]:
            self.assertIs(course["approved"], False)
            self.assertEqual(course["status"], "draft_for_parent_audition")
            self.assertTrue(course["opening"]["text"].strip())
            self._assert_valid_wav(course["opening"]["audio"])

            self.assertEqual(
                set(course["feedback"]),
                {"right", "try_again", "reveal", "bye", "completed"},
            )
            for fb in course["feedback"].values():
                self.assertTrue(fb["text"].strip())
                self._assert_valid_wav(fb["audio"])

            self.assertGreaterEqual(len(course["rounds"]), 8)
            for rnd in course["rounds"]:
                self._assert_valid_png(rnd["question_image"], (320, 180))
                self._assert_valid_png(rnd["screen_image"], (800, 480))
                self._assert_valid_wav(rnd["prompt_audio"])
                opts = rnd["options"]
                self.assertIn(len(opts), (2, 3))
                self.assertTrue(0 <= rnd["correct_index"] < len(opts))
                self.assertTrue(opts[rnd["correct_index"]]["is_correct"])
                self.assertEqual(sum(1 for o in opts if o["is_correct"]), 1)
                for opt in opts:
                    self._assert_valid_png(opt["image"], (220, 160))
                    self._assert_valid_wav(opt["audio"])

    def test_twelve_books_including_kpb2_v4_interactive_actions(self):
        self.assertEqual(self.books["status"], "draft_for_parent_audition")
        self.assertIs(self.books["approved"], False)
        self.assertEqual(self.books["book_count"], 12)
        self.assertEqual(len(self.books["books"]), 12)

        by_id = {b["id"]: b for b in self.books["books"]}
        for required_id in (
            "tuantuan_road",
            "tuantuan_star",
            "tuantuan_sleep",
            "rainy_post_office",
            "turn_taking_wagon",
            "tuantuan_garden",
            "tuantuan_rain",
            "tuantuan_market",
            "tuantuan_doctor",
            "tuantuan_share",
            "tuantuan_moon",
            "interactive_test",
        ):
            self.assertIn(required_id, by_id)

        categories = {b["category"] for b in self.books["books"]}
        self.assertEqual(
            categories,
            {"branching", "comprehension", "bedtime", "interactive_v4"},
        )

        for book in self.books["books"]:
            self.assertIs(book["approved"], False)
            self._assert_valid_png(book["cover_image"], (800, 480))
            for page in book["pages"]:
                self._assert_valid_png(page["image"], (800, 480))
                self._assert_valid_png(page["mono_image"], (800, 480))
                self._assert_valid_wav(page["audio"])
                if page["question"]:
                    self._assert_valid_wav(page["question"]["prompt_audio"])
                    for opt in page["question"]["options"]:
                        self._assert_valid_png(opt["icon"], (96, 96))
                        self._assert_valid_wav(opt["audio"])

        v4_book = by_id["interactive_test"]
        self.assertEqual(v4_book["kpb_version"], 4)
        self.assertTrue(v4_book["interactive"])
        actions = [
            p["interaction"]["action"]
            for p in v4_book["pages"]
            if p["interaction"] is not None
        ]
        self.assertEqual(actions, ["shake", "face_down", "dial_turn"])
        for page in v4_book["pages"][:3]:
            inter = page["interaction"]
            self._assert_valid_png(inter["before_image"], (800, 480))
            self._assert_valid_png(inter["after_reveal_image"], (800, 480))
            self.assertNotEqual(
                (self.out / inter["before_image"]).read_bytes(),
                (self.out / inter["after_reveal_image"]).read_bytes(),
            )
            self._assert_valid_wav(inter["reveal_audio"])

    def test_voices_manifest_covers_all_four_audition_groups(self):
        self.assertEqual(self.voices["status"], "draft_for_parent_audition")
        self.assertIs(self.voices["approved"], False)
        groups = {g["id"]: g for g in self.voices["groups"]}
        self.assertEqual(
            set(groups),
            {"action_guide", "game_rules", "daily_companion", "care_and_weekly"},
        )
        self.assertEqual(groups["action_guide"]["count"], 19)
        self.assertGreaterEqual(groups["game_rules"]["count"], 31)
        self.assertEqual(len(self.voices["game_rule_by_key"]), 31)
        self.assertEqual(groups["daily_companion"]["count"], 84)
        self.assertEqual(groups["care_and_weekly"]["count"], 165)

        for group in self.voices["groups"]:
            self.assertEqual(len(group["items"]), group["count"])
            for item in group["items"]:
                self.assertEqual(item["status"], "draft_for_parent_audition")
                self.assertIs(item["approved"], False)
                self.assertTrue(item["tts_engine"])
                self.assertTrue(item["voice_name"])
                self.assertTrue(item["text"].strip())
                self._assert_valid_wav(item["audio"])

        # Role assignment sanity check
        guide_roles = {it["voice_role"] for it in groups["action_guide"]["items"]}
        rule_roles = {it["voice_role"] for it in groups["game_rules"]["items"]}
        self.assertEqual(guide_roles, {"child_partner"})
        self.assertEqual(rule_roles, {"child_partner"})
        comp_roles = {it["voice_role"] for it in groups["daily_companion"]["items"]}
        self.assertEqual(comp_roles, {"child_partner", "story_sister", "bedtime_warm"})

    def test_pure_visual_course_screen_and_all_38_clue_habit_icons(self):
        all_38_icons = (
            "rabbit", "frog", "bee",
            "clue_cat_paw", "clue_rabbit_carrot", "clue_bird_nest", "clue_bee_flower",
            "clue_frog_lily", "clue_dog_bone", "clue_fish_bubbles",
            "clue_dirty_hands", "clue_sweet_bedtime", "clue_messy_toys", "clue_sneeze_nose",
            "clue_hot_sun", "clue_morning_sun", "clue_sweaty_cup", "clue_sleepy_moon",
            "clue_shape_wheel", "clue_shape_window", "clue_shape_tent", "clue_shape_night_star", "clue_shape_gift_heart",
            "clue_size_big", "clue_size_small",
            "habit_wash_soap", "habit_toothbrush", "habit_toy_box", "habit_tissue",
            "habit_sun_hat", "habit_warm_water", "habit_sleep_bed", "habit_share_hands",
            "habit_mud_apple", "habit_candy_jar", "habit_kick_ball", "habit_ice_cone", "habit_loud_drum",
        )
        with tempfile.TemporaryDirectory(prefix="clue_icons_") as tmp:
            p_dir = Path(tmp)
            for icon_name in all_38_icons:
                q_path = p_dir / f"q_{icon_name}.png"
                q_path.write_bytes(build_v10_media_bundle._render_course_card(icon_name, 320, 180, is_question=True))
                with Image.open(q_path) as im:
                    self.assertEqual(im.size, (320, 180))
                    # Must contain both dark ink and paper white pixels
                    extrema = im.convert("L").getextrema()
                    self.assertLess(extrema[0], 40, f"{icon_name} missing dark ink")
                    self.assertGreater(extrema[1], 240)

            screen_path = p_dir / "screen_clue.png"
            screen_path.write_bytes(
                build_v10_media_bundle._render_course_screen(
                    1, 10, "clue_cat_paw", [{"art": "cat"}, {"art": "rabbit"}, {"art": "frog"}]
                )
            )
            with Image.open(screen_path) as sim:
                self.assertEqual(sim.size, (800, 480))
                # Left region (x=40..270, y=40..255) contains half-body TuanTuan ink & blush
                mascot_crop = sim.convert("L").crop((40, 40, 270, 255))
                self.assertLess(mascot_crop.getextrema()[0], 30)

    def test_generic_kpb2_v4_extraction_on_tuantuan_stories(self):
        sample_story = {
            "book_id": "tuantuan_magic_fixture",
            "content_id": 1099,
            "revision": 1,
            "title": "团团小花园机关书",
            "pages": [
                {
                    "text": "摇一摇小水壶，给花苞浇浇水吧。",
                    "art": {"bg": "garden", "props": [["watering_can", 520, 260, 44]], "cat": [240, 220, 56, "happy", 1], "foreground": []},
                    "action": "shake",
                    "reveal_art": {"bg": "garden", "props": [["flower", 520, 250, 48], ["butterfly", 580, 160, 28]], "cat": [240, 220, 56, "surprised", 1], "foreground": []},
                    "interaction": {
                        "action": "shake",
                        "button_label_zh": "模拟摇一摇洒水壶",
                        "instruction_zh": "轻轻摇一摇洒水壶，花苞绽放出大花朵与蝴蝶！",
                    },
                },
                {"text": "小蝴蝶飞来和团团打招呼。", "art": {"bg": "garden", "props": [["butterfly", 460, 180, 32]], "cat": [260, 220, 56, "happy", 1], "foreground": []}},
                {"text": "团团蹲下来闻了闻香香的花。", "art": {"bg": "garden", "props": [["flower", 480, 260, 46]], "cat": [280, 225, 56, "happy", 1], "foreground": []}},
                {"text": "微风吹过，花园里真热闹呀。", "art": {"bg": "garden", "props": [["sun", 640, 100, 42]], "cat": [300, 220, 56, "happy", 0], "foreground": []}},
                {"text": "傍晚到了，团团挥挥手回家啦。", "art": {"bg": "day", "props": [["cloud", 220, 100, 44]], "cat": [400, 220, 58, "happy", 0], "foreground": []}},
            ],
        }
        with tempfile.TemporaryDirectory(prefix="v4_story_ext_") as tmp:
            out_dir = Path(tmp) / "media"
            eng = build_v10_media_bundle.BatchSpeechEngine("tone", Path(tmp) / "cache", quick=True)
            manifest = build_v10_media_bundle.export_books(out_dir, eng, extra_stories=[sample_story])
            by_id = {b["id"]: b for b in manifest["books"]}
            self.assertIn("tuantuan_magic_fixture", by_id)
            bk = by_id["tuantuan_magic_fixture"]
            self.assertTrue(bk["interactive"])
            self.assertEqual(bk["kpb_version"], 4)
            self.assertIn("✨ 机关互动", bk["badges"])
            self.assertIs(bk["approved"], False)
            p1 = bk["pages"][0]
            self.assertIsNotNone(p1["interaction"])
            self.assertEqual(p1["interaction"]["action"], "shake")
            self.assertEqual(p1["interaction"]["button_label_zh"], "模拟摇一摇洒水壶")
            before_p = out_dir / p1["interaction"]["before_image"]
            after_p = out_dir / p1["interaction"]["after_reveal_image"]
            reveal_w = out_dir / p1["interaction"]["reveal_audio"]
            self.assertTrue(before_p.is_file() and after_p.is_file() and reveal_w.is_file())
            self.assertNotEqual(before_p.read_bytes(), after_p.read_bytes())

    def test_neural_multi_role_batch_engine_miniaudio_cache_and_fallback(self):
        import array
        from types import SimpleNamespace
        from content_pipeline import speech as cp_speech

        calls: list[tuple[str, str, str, str]] = []
        fail_texts = {"断网测试单句回退"}

        class FakeCommunicate:
            def __init__(self, text: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz"):
                self.text = text
                self.voice = voice
                self.rate = rate
                self.pitch = pitch

            async def stream(self):
                calls.append((self.text, self.voice, self.rate, self.pitch))
                if self.text in fail_texts:
                    raise RuntimeError("simulated transient network outage")
                yield {"type": "audio", "data": f"FAKE_MP3:{self.voice}:{self.rate}:{self.text}".encode("utf-8")}

        async def fake_list_voices():
            return [
                {"ShortName": "zh-CN-XiaoshuangNeural"},
                {"ShortName": "zh-CN-XiaoyiNeural"},
                {"ShortName": "zh-CN-XiaoxiaoNeural"},
            ]

        def fake_decode(mp3_bytes: bytes, output_format=None, nchannels=1, sample_rate=24000):
            assert nchannels == 1 and sample_rate == 24000
            samples = array.array("h", [1200 if (i % 24 < 12) else -1200 for i in range(4800)])
            return SimpleNamespace(samples=samples, num_frames=4800, sample_rate=24000, nchannels=1)

        fake_edge_mod = SimpleNamespace(Communicate=FakeCommunicate, list_voices=fake_list_voices)
        fake_mini_mod = SimpleNamespace(
            SampleFormat=SimpleNamespace(SIGNED16="SIGNED16"),
            decode=fake_decode,
        )

        with tempfile.TemporaryDirectory(prefix="neural_tts_test_") as tmp:
            ws = Path(tmp)
            cache_dir = ws / "persistent_cache"
            out_dir = ws / "out"

            with patch.dict(sys.modules, {"edge_tts": fake_edge_mod, "miniaudio": fake_mini_mod}):
                # 1) Direct speech._edge_backend pure-Python miniaudio path without ffmpeg
                with patch("content_pipeline.speech.shutil.which", return_value=None), patch.dict(
                    sys.modules, {"imageio_ffmpeg": None}
                ):
                    direct_wav = out_dir / "direct_edge.wav"
                    cp_speech._edge_backend("小团团你好呀", direct_wav, "zh-CN-XiaoyiNeural", rate="-6%")
                    self.assertTrue(build_v10_media_bundle._valid_wav_file(direct_wav))

                # 2) Multi-role concurrent BatchSpeechEngine + per-clip SAPI fallback
                eng = build_v10_media_bundle.BatchSpeechEngine("edge", cache_dir)
                w_child = out_dir / "child.wav"
                w_sister = out_dir / "sister.wav"
                w_bed = out_dir / "bedtime.wav"
                w_fb = out_dir / "fallback.wav"
                eng.enqueue("上下拨一拨选卡片。", w_child, role="child_partner")
                eng.enqueue("欢迎来到图形配对课堂！", w_sister, role="story_sister")
                eng.enqueue("月亮升起来啦，晚安好梦。", w_bed, role="bedtime_warm")
                eng.enqueue("断网测试单句回退", w_fb, role="story_sister")

                def fake_sapi_fallback(failed_items):
                    for it in failed_items:
                        pcm = build_v10_media_bundle._synth_tone_pcm(it["text"], quick=True)
                        build_v10_media_bundle._write_pcm16_wav(it["out_path"], pcm)
                        meta = {
                            "tts_engine": "windows-sapi-fallback",
                            "voice_name": "Microsoft Huihui Desktop",
                            "requested_voice": it["requested_voice"],
                            "voice_role": it["role"],
                            "rate": "0",
                        }
                        eng._resolved_meta[it["key"]] = meta
                        eng._sidecar_path(it["key"]).write_text(json.dumps(meta), encoding="utf-8")

                with patch.object(eng, "_run_sapi_fallback_for_failed_edge_items", side_effect=fake_sapi_fallback):
                    synthesized_n = eng.flush()
                self.assertEqual(synthesized_n, 4)

                self.assertEqual(eng.meta_for(w_child)["voice_name"], "zh-CN-XiaoshuangNeural")
                self.assertEqual(eng.meta_for(w_child)["rate"], "-5%")
                self.assertEqual(eng.meta_for(w_sister)["voice_name"], "zh-CN-XiaoyiNeural")
                self.assertEqual(eng.meta_for(w_sister)["rate"], "-6%")
                self.assertEqual(eng.meta_for(w_bed)["voice_name"], "zh-CN-XiaoxiaoNeural")
                self.assertEqual(eng.meta_for(w_bed)["rate"], "-12%")
                self.assertEqual(eng.meta_for(w_fb)["tts_engine"], "windows-sapi-fallback")

                # 3) Second engine sharing persistent disk cache hits 100% SHA256 cache (0 network calls)
                calls.clear()
                eng2 = build_v10_media_bundle.BatchSpeechEngine("edge", cache_dir)
                w_child_2 = out_dir / "child_copy.wav"
                eng2.enqueue("上下拨一拨选卡片。", w_child_2, role="child_partner")
                self.assertEqual(eng2.flush(), 0)
                self.assertEqual(len(calls), 0)
                self.assertEqual(eng2.meta_for(w_child_2)["voice_name"], "zh-CN-XiaoshuangNeural")

    def test_parent_captions_and_colearning_cues_with_graceful_font_fallback(self):
        from tools import tuantuan_series

        # 1) Concise course prompt & option short tag helpers stay compact and clean
        self.assertEqual(
            build_v10_media_bundle._short_course_option_tag_zh("habit_wash_soap", "用香皂流动水洗净手"),
            "洗手",
        )
        self.assertEqual(
            build_v10_media_bundle._short_course_option_tag_zh("habit_mud_apple", "脏着小手直接抓东西"),
            "抓苹果",
        )
        self.assertEqual(
            build_v10_media_bundle._short_course_option_tag_zh("star_small", "这张星星卡"),
            "小星",
        )
        concise = build_v10_media_bundle._concise_course_prompt_zh(
            "好习惯课堂开课啦！刚在泥地里玩好，小手沾满泥巴脏兮兮，开饭前应该先做什么？",
            "clue_dirty_hands",
        )
        self.assertNotIn("好习惯课堂开课啦", concise)
        self.assertIn("开饭前应该先做什么", concise)

        cjk_bold = build_v10_media_bundle._load_cjk_bold_font(22)
        if cjk_bold is not None:
            # Verify upgraded bold-typography spacious course layout (zero icon shrinking!):
            # (a) Top header y in [4..38]: left 20px Bold progress badge + right 21-22px Bold question bar
            # (b) Unshrunk stem box (304, 42, 680, 266, r=96) + pure paper breathing band y in [269..276]
            # (c) Right-rail 19px Bold `拨轮选卡 / 短按确认` in blank space y in [198..252]
            # (d) Unshrunk option cards y in [284..470] (r=74/72) + 23-24px Bold black label at y=446
            for rel_course_png, is_two_opt in (
                ("courses/daily_good_habits/round_01_screen.png", True),
                ("courses/animal_friends_habits/round_01_screen.png", True),
                ("courses/animal_friends_habits/round_06_screen.png", False),
            ):
                with Image.open(self.out / rel_course_png) as cim:
                    lum = cim.convert("L")
                    badge_ext = lum.crop((16, 4, 196, 38)).getextrema()
                    self.assertLessEqual(badge_ext[0], 20)
                    self.assertGreaterEqual(badge_ext[1], 245)

                    top_q_ext = lum.crop((220, 4, 780, 38)).getextrema()
                    self.assertLessEqual(top_q_ext[0], 20)
                    self.assertGreaterEqual(top_q_ext[1], 245)

                    # Pure paper breathing gap between stem bottom (266) and option highlight top (277)
                    gap_ext = lum.crop((312, 269, 672, 276)).getextrema()
                    self.assertGreaterEqual(gap_ext[0], 235, f"{rel_course_png} middle breathing band should stay clean")

                    # Unshrunk stem clue icon fills substantial central height inside (304, 42, 680, 266)
                    stem_ink = sum(1 for px in lum.crop((340, 62, 644, 246)).getdata() if px < 120)
                    self.assertGreater(stem_ink, 1800, f"{rel_course_png} stem clue art too small")

                    # Right-rail blank space below dial icon carries bold `拨轮选卡 / 短按确认`
                    rail_txt_ext = lum.crop((700, 198, 792, 252)).getextrema()
                    self.assertLessEqual(rail_txt_ext[0], 20, f"{rel_course_png} missing right-rail bold gesture label")
                    rail_txt_ink = sum(1 for px in lum.crop((700, 198, 792, 252)).getdata() if px < 80)
                    self.assertGreater(rail_txt_ink, 180, f"{rel_course_png} right-rail gesture text too thin/small")

                    # Unshrunk first option card symbol & pure-black 23-24px Bold bottom label
                    first_x0 = 106 if is_two_opt else 25
                    first_w = 280 if is_two_opt else 242
                    opt_art_ink = sum(
                        1
                        for px in lum.crop((first_x0 + 24, 294, first_x0 + first_w - 24, 426)).getdata()
                        if px < 130
                    )
                    self.assertGreater(opt_art_ink, 1400, f"{rel_course_png} option icon too small")
                    opt_lbl_crop = lum.crop((first_x0 + 20, 432, first_x0 + first_w - 20, 462))
                    self.assertLessEqual(opt_lbl_crop.getextrema()[0], 20)
                    opt_lbl_ink = sum(1 for px in opt_lbl_crop.getdata() if px < 80)
                    self.assertGreater(opt_lbl_ink, 140, f"{rel_course_png} option bold Chinese label too small")

            # Verify book bottom bold parent caption bar y in [430..478], clean safety strip y in [425..427],
            # and top-sky 18px Bold book-title + page-number corner badge!
            for rel_book_png in (
                "books/tuantuan_garden/page_08_before.png",
                "books/tuantuan_garden/page_08_after_reveal.png",
                "books/tuantuan_garden/page_01_mono.png",
                "books/tuantuan_moon/page_02_after_reveal.png",
                "books/tuantuan_star/page_01_grey.png",
                "books/interactive_test/page_01_after_reveal.png",
                "books/interactive_test/page_04_mono.png",
            ):
                with Image.open(self.out / rel_book_png) as bim:
                    lum_b = bim.convert("L")
                    bar_crop = lum_b.crop((16, 432, 784, 476))
                    ext = bar_crop.getextrema()
                    self.assertEqual(ext[0], 0, f"{rel_book_png} caption bar missing crisp black ink")
                    self.assertEqual(ext[1], 255, f"{rel_book_png} caption bar missing pure white backing")
                    # Safety strip y in [425..427] right above y=428 outer halo has zero character/prop intrusion
                    margin_vals = set(lum_b.crop((44, 425, 756, 427)).getdata())
                    self.assertEqual(
                        len(margin_vals),
                        1,
                        f"{rel_book_png} foreground art intrudes into safety margin above caption bar: {margin_vals}",
                    )
                    # Top sky band contains the 18px Bold rounded book-title + page-number badge
                    sky_ext = lum_b.crop((10, 4, 790, 70)).getextrema()
                    self.assertEqual(sky_ext[0], 0, f"{rel_book_png} missing sky corner badge ink")
                    self.assertEqual(sky_ext[1], 255, f"{rel_book_png} missing sky corner badge backing")

            # Before vs after_reveal right pill differs (solid black action pill -> framed white reveal pill)
            with Image.open(self.out / "books/tuantuan_garden/page_08_before.png") as b_im, Image.open(
                self.out / "books/tuantuan_garden/page_08_after_reveal.png"
            ) as a_im:
                self.assertNotEqual(
                    b_im.convert("L").crop((520, 432, 784, 476)).tobytes(),
                    a_im.convert("L").crop((520, 432, 784, 476)).tobytes(),
                )

        # 2) Minimal Linux container fallback (`LCP_CJK_FONT=__none__`) never crashes
        with tempfile.TemporaryDirectory(prefix="no_cjk_fallback_") as tmp, patch.dict(
            "os.environ", {"LCP_CJK_FONT": "__none__"}
        ):
            self.assertIsNone(tuantuan_series._load_cjk_font(17))
            self.assertIsNone(tuantuan_series._load_cjk_bold_font(22))
            fallback_page = Path(tmp) / "p_nofont.png"
            tuantuan_series.render_page(
                {"bg": "night", "props": [], "cat": [240, 240, 72, "happy", 1], "foreground": []},
                fallback_page,
                caption_text="无字体容器优雅回退测试",
                book_id="tuantuan_moon",
                page_number=2,
                action="face_down",
            )
            with Image.open(fallback_page) as fim:
                self.assertEqual(fim.size, (800, 480))
            raw_screen = build_v10_media_bundle._render_course_screen(
                1,
                10,
                "clue_cat_paw",
                [{"art": "cat", "label": "小猫"}, {"art": "fish", "label": "小鱼"}],
                course_title="小动物朋友与生活习性",
                prompt_text="走路静悄悄的是谁？",
            )
            self.assertGreater(len(raw_screen), 500)

    def test_cli_entrypoint_runs_cleanly(self):
        with tempfile.TemporaryDirectory(prefix="cli_v10_bundle_") as tmp:
            target = Path(tmp) / "out"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "tools.build_v10_media_bundle",
                    "--output",
                    str(target),
                    "--tts",
                    "tone",
                    "--quick",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            report = json.loads(proc.stdout.strip())
            self.assertEqual(report["courses"], 9)
            self.assertEqual(report["books"], 12)
            self.assertIs(report["approved"], False)
            self.assertGreater(report["synthesized_clips"], 0)

    def test_persistent_cache_and_reuse_existing_wavs_skip_synthesis(self):
        with tempfile.TemporaryDirectory(prefix="cache_v10_bundle_") as tmp:
            tmp_p = Path(tmp)
            cache = tmp_p / "shared_cache"
            out1 = tmp_p / "out1"
            out2 = tmp_p / "out2"
            # 1) Cold cache synthesizes clips into cache_dir.
            eng1 = build_v10_media_bundle.BatchSpeechEngine("tone", cache, quick=True, concurrency=12)
            build_v10_media_bundle.export_voices(out1, eng1)
            s1 = eng1.voice_summary_dict()
            self.assertGreater(s1["synthesized_clips"], 0)
            self.assertEqual(s1["cache_hits"], 0)

            # 2) Warm persistent cache hits 100% with zero new synthesis.
            eng2 = build_v10_media_bundle.BatchSpeechEngine("tone", cache, quick=True, concurrency=12)
            build_v10_media_bundle.export_voices(out2, eng2)
            s2 = eng2.voice_summary_dict()
            self.assertEqual(s2["synthesized_clips"], 0)
            self.assertGreater(s2["cache_hits"], 0)

            # 3) --images-only / reuse_existing_wavs reuses valid target WAVs even on empty cache.
            empty_cache = tmp_p / "empty_cache"
            eng3 = build_v10_media_bundle.BatchSpeechEngine(
                "tone", empty_cache, quick=True, reuse_existing_wavs=True
            )
            build_v10_media_bundle.export_voices(out1, eng3)
            s3 = eng3.voice_summary_dict()
            self.assertEqual(s3["synthesized_clips"], 0)
            self.assertGreater(s3["reused_target_wavs"], 0)


if __name__ == "__main__":
    unittest.main()
