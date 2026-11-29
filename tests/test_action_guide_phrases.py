"""V10 action guide phrases, KPS1 750..799 mapping, two-syllable fallback & board wiring."""
from __future__ import annotations

import array
import contextlib
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path

from scripts.p1_integrate import patch_board
from tools import guide_phrases, sound_pack

ROOT = Path(__file__).resolve().parent.parent


def fake_tts(text: str, output: Path, voice: str) -> None:
    assert text and voice.startswith("zh-CN-")
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\0\0" * 4800)


class GuidePhraseTableTests(unittest.TestCase):
    def test_count_and_exclusive_id_ranges(self):
        rows = guide_phrases.table()
        self.assertGreaterEqual(len(rows), 16)
        self.assertLessEqual(len(rows), 20)
        ids = [r.id for r in rows]
        self.assertEqual(ids, sorted(set(ids)))
        for r in rows:
            self.assertTrue(750 <= r.id <= 799, r)
            self.assertTrue(210 <= r.icon_id <= 249, r)
            self.assertFalse(r.approved, r)
            self.assertLessEqual(len(r.text), 24, r)
            for bad in guide_phrases.FORBIDDEN_WORDS:
                self.assertNotIn(bad, r.text, r)

        # Exclusive KPS1 750..799 range never collides with existing sound_pack catalog.
        existing_ids = {c.id for c in sound_pack.catalog()}
        self.assertTrue(existing_ids.isdisjoint(ids))

    def test_covers_all_eleven_action_hints_and_three_kinds(self):
        rows = guide_phrases.table()
        expected_hints = set(guide_phrases.HINT_ORDER) - {"None"}
        self.assertEqual({r.hint for r in rows if r.kind == "FirstEntry"}, expected_hints)
        self.assertEqual({r.kind for r in rows}, {"FirstEntry", "WrongInput", "IdleRemind"})

    def test_checklist_and_manifest_default_unapproved(self):
        md = guide_phrases.checklist()
        self.assertIn("approved=false", md)
        for r in guide_phrases.table():
            self.assertIn(f"| {r.id} | {r.id}.wav |", md)
            self.assertIn(r.text, md)

        manifest = guide_phrases.manifest_dict()
        self.assertFalse(manifest["approved"])
        self.assertEqual(manifest["status"], "draft_needs_audition")
        self.assertEqual(manifest["kps_id_range"], [750, 799])
        self.assertEqual(manifest["icon_id_range"], [210, 249])
        self.assertTrue(all(line["approved"] is False for line in manifest["lines"]))

    def test_cli_checklist_and_manifest(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(guide_phrases.main(["checklist"]), 0)
        self.assertIn("750.wav", out.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            manifest_path = Path(tmp) / "guide.manifest.json"
            self.assertEqual(guide_phrases.main(["manifest", "--output", str(manifest_path)]), 0)
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertFalse(loaded["approved"])
            self.assertEqual(loaded["count"], len(guide_phrases.table()))

    def test_synth_tone_drafts_have_two_syllables_and_kps1_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            m = guide_phrases.synth(out_dir, tts="tone")
            self.assertFalse(m["approved"])
            self.assertEqual(m["status"], "draft_needs_audition")
            self.assertEqual(len(m["lines"]), len(guide_phrases.table()))

            clips_pcm: dict[int, bytes] = {}
            rows_by_id = {r.id: r for r in guide_phrases.table()}
            for item in m["lines"]:
                self.assertFalse(item["approved"])
                wav_path = out_dir / f"{item['id']}.wav"
                self.assertTrue(wav_path.is_file())
                with wave.open(str(wav_path), "rb") as w:
                    self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()),
                                     (1, 2, 24000))
                    pcm = w.readframes(w.getnframes())
                samples = array.array("h")
                samples.frombytes(pcm)
                row = rows_by_id[item["id"]]
                n1 = 24000 * row.ms1 // 1000
                gap = 24000 * row.gap_ms // 1000
                self.assertTrue(any(s != 0 for s in samples[:n1]))
                self.assertTrue(all(s == 0 for s in samples[n1:n1 + gap]))
                self.assertTrue(any(s != 0 for s in samples[n1 + gap:]))
                clips_pcm[item["id"]] = pcm

            # Every generated clip fits and round-trips through KPS1 encode/decode.
            blob = sound_pack.encode(clips_pcm, revision=1)
            rev, decoded = sound_pack.decode(blob)
            self.assertEqual(rev, 1)
            self.assertEqual(set(decoded), set(clips_pcm))

    def test_synth_edge_with_offline_stub_stays_unapproved(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            m = guide_phrases.synth(out_dir, only={750, 770, 780}, tts="edge", synthesize=fake_tts)
            self.assertFalse(m["approved"])
            self.assertEqual([x["id"] for x in m["lines"]], [750, 770, 780])
            self.assertTrue(all(x["approved"] is False for x in m["lines"]))
            disk_manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertFalse(disk_manifest["approved"])


class BoardActionGuideWiringTests(unittest.TestCase):
    def test_board_wires_action_guide_and_prompt_fallback(self):
        patched = patch_board(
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
        self.assertIn('#include "kid_app/action_guide.h"', patched)
        self.assertIn("kid_app::ActionGuideTracker action_guide_;", patched)
        self.assertIn("ObserveGuideInput(event.kind)", patched)
        self.assertIn("UpdateActionGuide(state);", patched)
        self.assertIn("sound_bank_.LoadGuideClip(request.guide, &clip)", patched)
        self.assertIn('"PET_GUIDE_PLAY id=%u src=%s token=%u samples=%u"', patched)
        self.assertIn('"PET_ACTION_GUIDE reason=%s hint=%s clip=%u redraw=%d"', patched)


if __name__ == "__main__":
    unittest.main()
