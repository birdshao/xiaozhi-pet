"""V10+ spoken menu/card/book/wish prompts (KPS1 800..949) & USB .kps REPLACE tests."""
from __future__ import annotations

import array
from pathlib import Path
import re
import tempfile
import unittest
import wave
import zlib

from tools import guide_phrases, menu_prompts, sound_pack
from tools.tuantuan_usb_update import BoardRejected, UsbUpdater

ROOT = Path(__file__).resolve().parent.parent
ACTIVITY_H = ROOT / "firmware/components/kid_app/include/kid_app/activity_list.h"


def _write_wav(path: Path, samples: int = 3600) -> None:
    pcm = array.array("h", [1400 if (i % 4) < 2 else -1400 for i in range(samples)])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sound_pack.RATE)
        w.writeframes(pcm.tobytes())


class _FakeUsbPort:
    """In-memory TUP1 receiver exercising .kps BEGIN / CHECK / REPLACE / DATA / END."""

    def __init__(self) -> None:
        self.files: dict[tuple[str, str], bytes] = {}
        self.commands: list[str] = []
        self._buf = bytearray()
        self._in_tx: tuple[str, str, int, int, bool, bytearray] | None = None

    def write(self, data: bytes) -> int:
        line = data.decode("ascii").strip()
        self.commands.append(line)
        parts = line.split()
        if parts[:2] == ["TUP1", "HELLO"]:
            reply = "TUP1 OK HELLO\n"
        elif parts[:2] == ["TUP1", "CANCEL"]:
            self._in_tx = None
            reply = "TUP1 OK CANCEL\n"
        elif len(parts) == 6 and parts[0] == "TUP1" and parts[1] == "CHECK":
            _, _, kind, name, size_s, crc_s = parts
            existing = self.files.get((kind, name))
            if existing is None:
                reply = "TUP1 ERR missing\n"
            elif len(existing) == int(size_s) and f"{zlib.crc32(existing):08x}" == crc_s:
                reply = "TUP1 OK CHECK\n"
            else:
                reply = "TUP1 ERR mismatch\n"
        elif len(parts) == 6 and parts[0] == "TUP1" and parts[1] in ("BEGIN", "REPLACE"):
            _, verb, kind, name, size_s, crc_s = parts
            replace = verb == "REPLACE"
            if not replace and (kind, name) in self.files:
                reply = "TUP1 ERR exists\n"
            else:
                self._in_tx = (kind, name, int(size_s), int(crc_s, 16), replace, bytearray())
                reply = "TUP1 OK BEGIN\n"
        elif len(parts) == 4 and parts[:2] == ["TUP1", "DATA"] and self._in_tx is not None:
            offset = int(parts[2])
            chunk = bytes.fromhex(parts[3])
            assert offset == len(self._in_tx[5])
            self._in_tx[5].extend(chunk)
            reply = f"TUP1 OK DATA {len(self._in_tx[5])}\n"
        elif parts[:2] == ["TUP1", "END"] and self._in_tx is not None:
            kind, name, size, crc, _, data_buf = self._in_tx
            self._in_tx = None
            if len(data_buf) == size and zlib.crc32(data_buf) == crc:
                self.files[(kind, name)] = bytes(data_buf)
                reply = "TUP1 OK END\n"
            else:
                reply = "TUP1 ERR checksum\n"
        else:
            reply = "TUP1 ERR syntax\n"
        self._buf.extend(reply.encode("ascii"))
        return len(data)

    def read_until(self, size: int = 2048) -> bytes:
        nl = self._buf.find(b"\n")
        if nl < 0:
            out = bytes(self._buf[:size])
            del self._buf[:size]
            return out
        out = bytes(self._buf[: nl + 1])
        del self._buf[: nl + 1]
        return out


class MenuPromptsTests(unittest.TestCase):
    def test_table_ranges_uniqueness_and_disjoint_from_all_other_ranges(self) -> None:
        rows = menu_prompts.table()
        self.assertGreaterEqual(len(rows), 100)
        ids = [r.id for r in rows]
        self.assertEqual(ids, sorted(set(ids)))
        self.assertTrue(all(800 <= i <= 949 for i in ids))

        core_ids = {c.id for c in sound_pack.catalog()}
        guide_ids = {r.id for r in guide_phrases.table()}
        self.assertTrue(core_ids.isdisjoint(ids))
        self.assertTrue(guide_ids.isdisjoint(ids))

        full = sound_pack.full_catalog(include_guide=True, include_menu=True)
        full_ids = [c.id for c in full]
        self.assertEqual(len(full_ids), len(set(full_ids)))
        self.assertLessEqual(len(full), sound_pack.MAX_CLIPS)
        self.assertEqual(sound_pack.MAX_CLIPS, 512)
        self.assertEqual(sound_pack.MAX_BYTES, 48 * 1024 * 1024)

    def test_every_game_choice_in_activity_list_has_spoken_clip(self) -> None:
        src = ACTIVITY_H.read_text(encoding="utf-8")
        enum_body = src[src.index("enum class GameChoice") : src.index("};", src.index("enum class GameChoice"))]
        choices = {name: int(val) for name, val in re.findall(r"(\w+)\s*=\s*(\d+)", enum_body) if name != "None"}
        self.assertGreaterEqual(len(choices), 45)
        by_id = {r.id for r in menu_prompts.table()}
        for name, val in choices.items():
            self.assertIn(810 + val, by_id, f"missing spoken menu prompt for GameChoice::{name} ({val})")

    def test_sound_pack_make_pack_include_all_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clips_dir = Path(tmp) / "clips"
            clips_dir.mkdir()
            for stem in ("chat", "750", "801", "814", "935", "940"):
                _write_wav(clips_dir / f"{stem}.wav")
            out_kps = Path(tmp) / "default.kps"
            # Without include flags, 750 / 801 stay rejected by default catalog().
            with self.assertRaises(ValueError):
                sound_pack.make_pack(clips_dir, out_kps, reviewed=True)
            manifest = sound_pack.make_pack(
                clips_dir, out_kps, reviewed=True, revision=10, include_guide=True, include_menu=True
            )
            self.assertEqual([c["id"] for c in manifest["clips"]], [1, 750, 801, 814, 935, 940])
            rev, decoded = sound_pack.decode(out_kps.read_bytes())
            self.assertEqual(rev, 10)
            self.assertEqual(sorted(decoded), [1, 750, 801, 814, 935, 940])

    def test_usb_updater_kps_replace_and_skip_if_same(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "default.kps"
            p2 = Path(tmp) / "default_v2.kps"
            blob1 = sound_pack.encode({1: b"\x01\x00" * 2400}, revision=1)
            blob2 = sound_pack.encode({1: b"\x02\x00" * 2400, 801: b"\x03\x00" * 2400}, revision=2)
            p1.write_bytes(blob1)
            p2.write_bytes(blob2)

            port = _FakeUsbPort()
            updater = UsbUpdater(port)
            self.assertEqual(updater.upload(p1), "default")
            self.assertEqual(port.files[("sound", "default")], blob1)

            # Plain BEGIN refuses overwriting an existing pack.
            with self.assertRaises(BoardRejected) as ctx:
                updater.upload(p2, "default")
            self.assertEqual(ctx.exception.code, "exists")

            # skip_if_same skips transfer when CRC matches.
            before_cmds = len(port.commands)
            updater.upload(p1, "default", replace=True, skip_if_same=True)
            self.assertTrue(any("CHECK sound default" in c for c in port.commands[before_cmds:]))
            self.assertFalse(any("REPLACE sound default" in c for c in port.commands[before_cmds:]))

            # replace=True atomically upgrades to v2.
            updater.upload(p2, "default", replace=True, skip_if_same=True)
            self.assertEqual(port.files[("sound", "default")], blob2)

    def test_every_builtin_melody_has_spoken_song_title(self) -> None:
        melody_src = (ROOT / "firmware/components/kid_app/src/melody_synth.cc").read_text(encoding="utf-8")
        guide_src = (ROOT / "firmware/components/kid_app/src/action_guide.cc").read_text(encoding="utf-8")
        melody_ids = re.findall(r'\{\s*"((?:song|lullaby)_[a-z0-9_]+)"', melody_src)
        self.assertGreaterEqual(len(melody_ids), 10)
        song_map_body = guide_src[guide_src.index("kSongClipMap[]") : guide_src.index("};", guide_src.index("kSongClipMap[]"))]
        mapped = {sid: int(cid) for sid, cid in re.findall(r'\{\s*"([^"]+)"\s*,\s*(\d+)\s*\}', song_map_body)}
        table_ids = {r.id for r in menu_prompts.table()}
        for sid in melody_ids:
            self.assertIn(sid, mapped, f"missing MenuPromptClipForSongId mapping for {sid}")
            self.assertIn(mapped[sid], table_ids, f"clip {mapped[sid]} for {sid} not in kMenuPromptTable")


if __name__ == "__main__":
    unittest.main()
