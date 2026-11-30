"""V10 action-guide real-device timing, audio politeness, age-band & parent-menu polish tests."""
from __future__ import annotations

import unittest
from pathlib import Path

from scripts.p1_integrate import patch_board
from tools import guide_phrases

ROOT = Path(__file__).resolve().parent.parent


class V10GuidePolishWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.patched = patch_board(
            "#include <stdio.h>\n"
            "class Board {\n"
            "    void InitializeButtons() {\n"
            "        boot_button_.OnClick([this]() {\n"
            "            app.ToggleChatState();\n"
            "        });\n"
            "        pwr_button_.OnClick([this]() {\n"
            "        });\n"
            "    }\n"
            "};\n"
        )
        cls.guide_h = (
            ROOT / "firmware/components/kid_app/include/kid_app/action_guide.h"
        ).read_text(encoding="utf-8")
        cls.guide_cc = (
            ROOT / "firmware/components/kid_app/src/action_guide.cc"
        ).read_text(encoding="utf-8")
        cls.parent_inc = (
            ROOT / "firmware/components/kid_app/src/parent_draw_v9.inc"
        ).read_text(encoding="utf-8")

    @staticmethod
    def _body(text: str, start: str) -> str:
        sub = text[text.index(start):]
        return sub[: sub.index("\n    }\n")]

    def test_1_observe_guide_input_applies_first_entry_before_on_input(self) -> None:
        """Fast dial input on scene entry must never swallow the FirstEntry guide clip."""
        obs = self._body(self.patched, "void ObserveGuideInput(kid_app::InputKind kind)")
        self.assertIn(
            "ApplyGuideDecision(action_guide_.OnScene(ActiveGuideSceneNow(), now, env), true);",
            obs,
        )
        self.assertIn("ApplyGuideDecision(action_guide_.OnInput(kind, now, env), true);", obs)
        self.assertLess(
            obs.index("action_guide_.OnScene("),
            obs.index("action_guide_.OnInput("),
        )
        # Never calls bare `action_guide_.OnScene(...)` discarding its GuideDecision.
        for line in obs.splitlines():
            if "action_guide_.OnScene(" in line:
                self.assertIn("ApplyGuideDecision(", line)

    def test_2_prompt_playing_and_550ms_breathing_gap_prevent_audio_collision(self) -> None:
        """Spoken game rules finish + 550 ms natural pause before deferred guide clips play."""
        self.assertIn("std::atomic<bool> prompt_playing_{false};", self.patched)
        self.assertIn("std::atomic<uint32_t> last_prompt_done_ms_{0};", self.patched)
        self.assertIn("static constexpr uint32_t kGuidePromptGapMs = 550;", self.patched)

        player = self._body(self.patched, "void PromptTaskLoop()")
        self.assertIn("prompt_playing_.store(false);", player)
        self.assertIn("if (request.index != kPromptStop) prompt_playing_.store(true);", player)
        self.assertIn("last_prompt_done_ms_.store(", player)
        self.assertLess(
            player.index("prompt_playing_.store(true);"),
            player.index("BeginLocalStoryPcm(session)"),
        )
        self.assertGreater(
            player.index("last_prompt_done_ms_.store("),
            player.index("TryQueueLocalStoryPcm(session, chunk, n)"),
        )

        busy = self._body(self.patched, "bool PromptBusyForGuide(uint32_t now) const")
        self.assertIn("uxQueueMessagesWaiting(prompt_queue_)", busy)
        self.assertIn("prompt_playing_.load()", busy)
        self.assertIn("rsnd_playing_.load()", busy)
        self.assertIn("last_prompt_done_ms_.load()", busy)
        self.assertIn("kGuidePromptGapMs", busy)

        post = self._body(self.patched, "void PostGuideClip(uint16_t clip_id, bool defer_if_busy)")
        self.assertIn("PromptBusyForGuide(now)", post)
        self.assertIn("pending_guide_clip_ = clip_id;", post)

        flush = self._body(self.patched, "void FlushPendingGuideClip()")
        self.assertIn("PromptBusyForGuide(now)", flush)
        self.assertIn("pending_guide_clip_ = 0;", flush)

        end_game = self._body(
            self.patched, "void EndGame(const char* reason, bool publish_home = true)"
        )
        self.assertIn("pending_guide_clip_ = 0;", end_game)

    def test_3_on_gesture_returns_clear_emphasis_and_all_game_modes_redraw(self) -> None:
        """Correct shake/tilt/flip immediately erases the double-border emphasis pill."""
        self.assertIn("ClearEmphasis = 4", self.guide_h)
        self.assertIn("GuideDecision OnGesture(Gesture gesture, uint32_t now_ms);", self.guide_h)
        self.assertIn("GuideReason::ClearEmphasis", self.guide_cc)
        self.assertIn('case GuideReason::ClearEmphasis: return "clear_emphasis";', self.guide_cc)

        update = self._body(self.patched, "void UpdateGame(DeviceState state)")
        for mode_header in (
            "case GameMode::Motion:",
            "case GameMode::Play:",
            "case GameMode::Care:",
            "case GameMode::Rhythm:",
        ):
            pos = update.index(mode_header)
            block = update[pos : update.index("break;", pos)]
            self.assertIn(
                "const auto gd = action_guide_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs());",
                block,
                mode_header,
            )
            self.assertIn("ApplyGuideDecision(gd, true);", block, mode_header)

        apply_dec = self._body(
            self.patched, "void ApplyGuideDecision(const kid_app::GuideDecision& d, bool defer_clip)"
        )
        self.assertIn("if (d.clip_id) PostGuideClip(d.clip_id, defer_clip);", apply_dec)
        self.assertIn("if (d.redraw) PublishGuideEmphasis(d.hint, d.emphasis);", apply_dec)

    def test_4_age_band_env_badge_sync_and_rhythm_band_compatibility(self) -> None:
        """ActionHint enum stays 0..11, ChildAgeBand tunes coaching, and scene badges sync to env."""
        self.assertIn('#include "kid_app/care_store.h"', self.guide_h)
        self.assertIn("constexpr size_t kActionHintCount = 12;", self.guide_h)
        self.assertIn("ChildAgeBand age_band = ChildAgeBand::Age4;", self.guide_h)
        for snippet in ("return 1;", "return 3;", "return 8000;", "return 14000;"):
            self.assertIn(snippet, self.guide_h)

        env_fn = self._body(self.patched, "kid_app::GuideEnv GuideEnvNow() const")
        self.assertIn("care.GetAgeBand()", env_fn)
        self.assertIn("parent_care_.age_band", env_fn)
        self.assertIn("care.MicEnabled()", env_fn)
        self.assertIn("motion_enabled_.load()", env_fn)
        self.assertIn("quiet_hours_.load()", env_fn)

        # Scene outlets stamp InferSceneActionHint(scene, GuideEnvNow()) for Home/Shelf/Game/Care.
        pub_game = self._body(self.patched, "void PublishGameSceneLocked()")
        self.assertGreaterEqual(
            pub_game.count("scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());"),
            2,  # both Care and Game branches
        )
        pub_shelf = self._body(self.patched, "void PublishShelf(const char* why)")
        self.assertIn("scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());", pub_shelf)
        rail = self._body(
            self.patched, "kid_app::PetInputDecision HandleHomeRailLocked("
        )
        self.assertIn("scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());", rail)
        voice_face = self._body(
            self.patched, "kid_app::SceneModel WithVoiceFace(const kid_app::SceneModel& scene) const"
        )
        self.assertIn("out.hint = kid_app::InferSceneActionHint(out, GuideEnvNow());", voice_face)

        # RhythmBand Listen uses PressToStart (dial taps are never flagged wrong) & 19 phrases stay unapproved.
        self.assertIn("g.sound == kSoundRhythm", self.guide_cc)
        self.assertIn("RhythmPhase::Listen", self.guide_cc)
        rows = guide_phrases.table()
        self.assertEqual(len(rows), 19)
        self.assertTrue(all(r.approved is False for r in rows))

    def test_5_parent_menu_page_2_draws_age_ranges_and_birthday_md_badges(self) -> None:
        """Parent page 2 draws '3-4'/'4-5'/'5-6' with a hyphen and 'M'/'D' birthday indicators."""
        self.assertIn("item == ParentItem::BirthMonth", self.parent_inc)
        self.assertIn("item == ParentItem::BirthDay", self.parent_inc)
        self.assertIn("Digit(f, kParentValueX, y, 2 + band, ink);", self.parent_inc)
        self.assertIn("FillRect(f, kParentValueX + kDigitW + 7, cy - 2, 14, 5, ink);", self.parent_inc)
        self.assertIn("Digit(f, kParentValueX + kDigitW + 28, y, 3 + band, ink);", self.parent_inc)


if __name__ == "__main__":
    unittest.main()
