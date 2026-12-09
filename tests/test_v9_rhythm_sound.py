"""V9-3BC tests: Rhythm Band (S2), Sound Guess 4 themes (G3), draft pack tool & board wiring."""
from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from scripts.p1_integrate import patch_board
from tools import make_sound_guess_draft, sound_extras, sound_pack

ROOT = Path(__file__).resolve().parents[1]


class SoundGuessDraftToolTests(unittest.TestCase):
    def test_firmware_and_sound_extras_catalogues_are_synced(self) -> None:
        fw = make_sound_guess_draft.verify_firmware_sync()
        self.assertEqual(
            set(fw.keys()),
            {"guess_animals", "guess_vehicles", "guess_music", "guess_daily"},
        )
        total = sum(len(v) for v in fw.values())
        self.assertGreaterEqual(total, 32)
        for pack, rows in fw.items():
            extras = [(i.id, i.name) for i in sound_extras.items(pack)]
            self.assertEqual(rows, extras, pack)

    def test_build_drafts_writes_unapproved_kps1_packs_and_checklist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "drafts"
            manifests = make_sound_guess_draft.build_drafts(out_dir, revision=3)
            self.assertEqual(len(manifests), 4)
            self.assertTrue((out_dir / "REVIEW_CHECKLIST.md").is_file())
            self.assertTrue((out_dir / "README-DRAFT-ONLY.txt").is_file())

            for pack in make_sound_guess_draft.GUESS_PACKS:
                kps = out_dir / "sounds" / f"{pack}.kps"
                mpath = out_dir / "sounds" / f"{pack}.manifest.json"
                self.assertTrue(kps.is_file(), pack)
                self.assertTrue(mpath.is_file(), pack)

                rev, clips = sound_pack.decode(kps.read_bytes())
                self.assertEqual(rev, 3)
                expected_ids = [i.id for i in sound_extras.items(pack)]
                self.assertEqual(sorted(clips.keys()), expected_ids)
                for cid, pcm in clips.items():
                    self.assertGreaterEqual(len(pcm), 8000, f"{pack}:{cid}")

                saved = json.loads(mpath.read_text(encoding="utf-8"))
                self.assertFalse(saved["approved"])
                self.assertFalse(saved["reviewed"])
                self.assertTrue(saved["draft"])
                self.assertTrue(saved["placeholder"])
                self.assertEqual(saved["status"], "draft_needs_adult_audition")
                self.assertEqual(saved["missing"], [])
                for entry in saved["clips"]:
                    self.assertFalse(entry["approved"])

    def test_approve_flag_is_strictly_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stderr(io.StringIO()):
                rc = make_sound_guess_draft.main(["--output", tmp, "--approve"])
            self.assertNotEqual(rc, 0)

    def test_cli_checklist_prints_all_four_categories(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = make_sound_guess_draft.main(["--checklist"])
        self.assertEqual(rc, 0)
        text = buf.getvalue()
        for pack in make_sound_guess_draft.GUESS_PACKS:
            self.assertIn(pack, text)
        self.assertIn("approved: false", text)


class V9RhythmAndSoundWiringTests(unittest.TestCase):
    def _board(self) -> str:
        return patch_board(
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

    @staticmethod
    def _body(text: str, start: str) -> str:
        body = text[text.index(start):]
        return body[:body.index("\n    }\n")]

    def test_headers_and_menu_dispatch(self) -> None:
        patched = self._board()
        self.assertIn('#include "kid_app/rhythm_game.h"', patched)
        self.assertIn('#include "kid_app/sound_guess.h"', patched)

        choice = self._body(patched, "void HandleMenuOutput(const kid_app::GameMenuOutput& out)")
        self.assertIn("GameChoice::RhythmBand", choice)
        self.assertIn("StartRhythmBand();", choice)
        self.assertIn("kid_app::IsSoundGuessChoice(out.chosen)", choice)
        self.assertIn("StartSoundGuess(out.chosen);", choice)
        self.assertLess(choice.index("StartRhythmBand();"), choice.index("reason=no_handler"))
        self.assertLess(choice.index("StartSoundGuess(out.chosen);"), choice.index("reason=no_handler"))

    def test_sound_guess_refuses_missing_real_recordings_cleanly(self) -> None:
        patched = self._board()
        start = self._body(patched, "void StartSoundGuess(kid_app::GameChoice chosen)")
        self.assertIn("SoundGuessRefusal::NoContent", start)
        self.assertIn("PET_GAME_REFUSED reason=no_content", start)
        self.assertIn("OpenGameMenuOn(chosen);", start)
        for forbidden in ("PostLocal", "PostCare", "PostMemory", "nvs_", "fopen"):
            self.assertNotIn(forbidden, start)

        pick = self._body(patched, "void RefreshGamePick()")
        self.assertIn("in.sound_guess_mask = SoundGuessMaskNow();", pick)

    def test_rhythm_band_accepts_gentle_shake_only_and_guards_quiet_hours(self) -> None:
        patched = self._board()
        gesture = self._body(patched, "void HandleGesture(kid_app::Gesture gesture, const char* source)")
        rhythm_pos = gesture.index("rhythm_shake_.load()")
        rhythm_block = gesture[rhythm_pos:gesture.index("return;", rhythm_pos)]
        self.assertIn("motion_enabled_.load()", rhythm_block)
        self.assertIn("kid_app::Gesture::GentleShake", rhythm_block)
        self.assertNotIn("HardShake", rhythm_block)

        update = self._body(patched, "void UpdateGame(DeviceState state)")
        self.assertIn("game_mode_ == GameMode::Rhythm || game_mode_ == GameMode::SoundGuess", update)
        self.assertIn('EndGame("quiet")', update)
        self.assertIn("rhythm_band_.OnGesture(", update)
        self.assertIn("rhythm_band_.Tick(NowMs())", update)
        self.assertIn("sound_guess_.Tick(NowMs())", update)
        rhythm_case = update[update.index("case GameMode::Rhythm:"):update.index("case GameMode::SoundGuess:")]
        self.assertIn("action_guide_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs());", rhythm_case)

        for guide_fn in (
            "kid_app::SceneModel ActiveGuideSceneNow()",
            "void PublishGuideEmphasis(kid_app::ActionHint hint, bool emphasis)",
        ):
            gbody = self._body(patched, guide_fn)
            self.assertIn("game_mode_ == GameMode::Rhythm", gbody, guide_fn)
            self.assertIn("kid_app::RhythmGameView(rhythm_band_.View())", gbody, guide_fn)
            self.assertIn("game_mode_ == GameMode::SoundGuess", gbody, guide_fn)
            self.assertIn("sound_guess_.View()", gbody, guide_fn)

        end = self._body(patched, "void EndGame(const char* reason, bool publish_home = true)")
        self.assertIn("rhythm_band_.Interrupt();", end)
        self.assertIn("sound_guess_.Interrupt();", end)
        self.assertIn("CloseSoundGuessPack();", end)
        self.assertIn("rhythm_shake_.store(false)", end)

    def test_sound_guess_waits_for_prompt_seq_and_uses_psram_worker(self) -> None:
        patched = self._board()
        worker = self._body(patched, "void EnsureRhythmSoundWorker()")
        self.assertIn("xTaskCreateWithCaps", worker)
        self.assertIn("MALLOC_CAP_SPIRAM", worker)
        self.assertIn("xTaskCreate(", worker)

        post = self._body(patched, "void PostPrompt(kid_app::PromptRequest request)")
        self.assertIn("prompt_post_seq_.fetch_add(1)", post)
        self.assertIn("request.seq = seq;", post)

        wait_helper = self._body(patched, "uint32_t PendingPromptWaitSeq(bool after_clip) const")
        self.assertIn("prompt_post_seq_.load()", wait_helper)
        self.assertIn("prompt_playing_.load()", wait_helper)

        qguess = self._body(
            patched,
            "void QueueGuessSound(kid_app::SoundGuessCategory cat, uint16_t clip_id, bool after_clip)",
        )
        self.assertIn("EnsureRhythmSoundWorker();", qguess)
        self.assertIn("job.wait_prompt_seq = PendingPromptWaitSeq(after_clip);", qguess)
        self.assertIn("rsnd_pending_.store(true);", qguess)

        apply_sg = self._body(
            patched, "void ApplySoundGuessOutput(const kid_app::SoundGuessOutput& out, bool published = false)"
        )
        self.assertIn("rsnd_playing_.load() || rsnd_pending_.load()", apply_sg)

        guide_busy = self._body(patched, "bool PromptBusyForGuide(uint32_t now) const")
        self.assertIn("rsnd_pending_.load()", guide_busy)

        loop = self._body(patched, "void RhythmSoundAudioLoop()")
        self.assertIn("WaitForPromptBeforeRsnd(job.wait_prompt_seq, job.gen", loop)
        self.assertIn("PET_SOUND_GUESS_DONE", loop)
        self.assertIn("PET_RHYTHM_HIT_PLAY", loop)
        self.assertIn("PET_RHYTHM_DEMO_PLAY", loop)
        self.assertNotIn("if (job.after_clip) vTaskDelay(pdMS_TO_TICKS(80));", loop)

        # Lazy CRC32 verification on SoundGuess and English packs prevents multi-second pet_input freezes.
        self.assertGreaterEqual(patched.count("guess_pack_.SetLazyVerify(true);"), 3)
        # StoryAudioBegin waits for pet_prompt handoff and uses its own scaling buffer.
        story_begin = self._body(patched, "static bool StoryAudioBegin(uint64_t token, void* context)")
        self.assertIn("PromptSeqReached", story_begin)
        song_push = self._body(patched, "static bool SongAudioPush(uint64_t token, const int16_t* pcm, size_t count, void* context)")
        self.assertIn("song_scaled_", song_push)

    def test_id_and_art_boundaries_and_doubled_melodies(self) -> None:
        act_h = (ROOT / "firmware/components/kid_app/include/kid_app/activity_list.h").read_text(
            encoding="utf-8"
        )
        for name, num in (
            ("SoundAnimals", 51),
            ("SoundVehicles", 52),
            ("SoundMusic", 53),
            ("SoundHome", 54),
            ("RhythmBand", 55),
        ):
            self.assertRegex(act_h, rf"{name}\s*=\s*{num}\b")

        gv_h = (ROOT / "firmware/components/kid_app/include/kid_app/game_view.h").read_text(
            encoding="utf-8"
        )
        v9_chunk = gv_h[gv_h.index("Cow = 514"):gv_h.index("CompareMore = 550", gv_h.index("Cow = 514"))]
        art_nums = [int(n) for n in re.findall(r"=\s*(\d+)", v9_chunk)]
        self.assertTrue(art_nums)
        self.assertTrue(all(514 <= n <= 549 for n in art_nums), art_nums)

        sv_h = (ROOT / "firmware/components/kid_app/include/kid_app/sound_view.h").read_text(
            encoding="utf-8"
        )
        sv_nums = [int(n) for n in re.findall(r"=\s*(\d+)", sv_h[sv_h.index("enum class SoundArt"):sv_h.index("};")])]
        self.assertTrue(all(701 <= n <= 719 for n in sv_nums), sv_nums)

        mel_cc = (ROOT / "firmware/components/kid_app/src/melody_synth.cc").read_text(
            encoding="utf-8"
        )
        ids = re.findall(r'\{\"(?:song|lullaby)_[a-z0-9_]+\"', mel_cc)
        self.assertEqual(len(ids), 10, ids)
        for new_song in (
            '"song_lundunqiao"',
            '"song_huanlesong"',
            '"song_huaxiaochuan"',
            '"song_wanglaoxiansheng"',
            '"lullaby_shubote"',
        ):
            self.assertIn(new_song, mel_cc)


if __name__ == "__main__":
    unittest.main()
