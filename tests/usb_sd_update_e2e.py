"""Exercise the Python uploader against the real C++ filesystem protocol."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zlib

from tools import sound_pack, tuantuan_usb_update
from tools.tuantuan_usb_update import PilotPackage, UpdateError, UsbUpdater, prepare_pilot_batch


class PipePort:
    def __init__(self, process):
        self.process = process

    def write(self, data):
        size = self.process.stdin.write(data)
        self.process.stdin.flush()
        return size

    def read_until(self, size):
        line = self.process.stdout.readline(size)
        if not line:
            raise OSError("native updater exited")
        return line


def rejected(action, reason):
    try:
        action()
    except UpdateError as exc:
        assert reason in str(exc), str(exc)
    else:
        raise AssertionError(f"expected rejection for {reason}")


def batch_paths(cards: Path, release: Path) -> list[Path]:
    release.mkdir()
    paths = []
    for name in tuantuan_usb_update.PILOT_COURSES:
        source = cards / "games" / f"{'default' if name == 'post_office' else name}.kpg"
        target = release / f"{name}.kpg"
        target.write_bytes(source.read_bytes())
        manifest = json.loads(source.with_suffix(".manifest.json").read_text(encoding="utf-8"))
        manifest["sd_path"] = f"/games/{target.name}"
        target.with_suffix(".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        paths.append(target)
    return paths


def verify_batch_preflight(paths: list[Path]) -> None:
    rejected(lambda: prepare_pilot_batch(paths), "placeholder")
    rejected(lambda: prepare_pilot_batch([paths[0], paths[0], paths[1]]), "batch needs")
    # Use a local, disposable metadata fixture to exercise successful dry-run
    # parsing. Nothing from this directory is sent to hardware.
    for path in paths:
        sidecar = path.with_suffix(".manifest.json")
        manifest = json.loads(sidecar.read_text(encoding="utf-8"))
        manifest["placeholder"] = False
        sidecar.write_text(json.dumps(manifest), encoding="utf-8")
    output = StringIO()
    with patch.dict(sys.modules, {"serial": None}), redirect_stdout(output):
        assert tuantuan_usb_update.main(["batch", "--dry-run", *map(str, reversed(paths))]) == 0
    assert "post_office.kpg: content ID 20021" in output.getvalue()
    assert "animal_listen.kpg: content ID 20022" in output.getvalue()
    assert "picture_count.kpg: content ID 20023" in output.getvalue()
    for key, wrong, message in (
        ("checked_hash", "pending", "checked_hash"),
        ("sha256", "0" * 64, "manifest does not match"),
        ("bytes", 0, "manifest does not match"),
        ("reviewed", False, "requires a reviewed release"),
    ):
        sidecar = paths[-1].with_suffix(".manifest.json")
        original = sidecar.read_text(encoding="utf-8")
        manifest = json.loads(original)
        manifest[key] = wrong
        sidecar.write_text(json.dumps(manifest), encoding="utf-8")
        rejected(lambda: prepare_pilot_batch(paths), message)
        sidecar.write_text(original, encoding="utf-8")
    paths[-1].write_bytes(paths[0].read_bytes())
    rejected(lambda: prepare_pilot_batch(paths), "expected KPG1 content ID 20023")


def verify_batch_install(exe: Path, cards: Path, root: Path) -> None:
    sources = [cards / "games" / name for name in ("default.kpg", "animal_listen.kpg", "picture_count.kpg")]
    packages = []
    for name, source in zip(tuantuan_usb_update.PILOT_COURSES, sources):
        payload = source.read_bytes()
        packages.append(PilotPackage(name, payload, zlib.crc32(payload)))
    packages = tuple(packages)
    games = root / "games"
    games.mkdir(parents=True)
    (games / "active.txt").write_bytes(b"default\n")
    collision = games / "picture_count.kpg"
    corrupted = packages[-1].payload[:-1] + bytes([packages[-1].payload[-1] ^ 1])
    collision.write_bytes(corrupted)

    class OlderFirmware:
        def __init__(self):
            self.commands = []

        def write(self, data):
            self.commands.append(data)
            return len(data)

        def read_until(self, size):
            return b"TUP1 OK HELLO\n" if self.commands[-1] == b"TUP1 HELLO\n" else b"TUP1 ERR syntax\n"

    legacy = OlderFirmware()
    rejected(lambda: list(UsbUpdater(legacy).install_courses(packages)), "needs TUP1 CHECK")
    assert [command.split()[1] for command in legacy.commands] == [b"HELLO", b"CHECK"]

    class InterruptedPort(PipePort):
        def write(self, data):
            if data.startswith(b"TUP1 BEGIN game animal_listen "):
                raise OSError("simulated disconnect")
            return super().write(data)

    class LostEndReplyPort(PipePort):
        def read_until(self, size):
            line = super().read_until(size)
            if line.strip() == b"TUP1 OK END":
                raise OSError("simulated lost END acknowledgement")
            return line

    with subprocess.Popen([str(exe), str(root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as native:
        updater = UsbUpdater(PipePort(native))
        try:
            rejected(lambda: list(updater.install_courses(packages)), "picture_count.kpg differs")
            assert collision.read_bytes() == corrupted
            assert not (games / "post_office.kpg").exists()
            assert not (games / "animal_listen.kpg").exists()
            collision.unlink()

            with_lost_reply = UsbUpdater(LostEndReplyPort(native))
            try:
                list(with_lost_reply.install_courses(packages))
            except OSError as exc:
                assert "simulated lost END acknowledgement" in str(exc)
            else:
                raise AssertionError("expected lost END acknowledgement")
            assert (games / "post_office.kpg").read_bytes() == packages[0].payload

            interrupted = UsbUpdater(InterruptedPort(native)).install_courses(packages)
            assert next(interrupted) == ("post_office", "Already installed")
            try:
                next(interrupted)
            except OSError as exc:
                assert "simulated disconnect" in str(exc)
            else:
                raise AssertionError("expected interrupted transfer")
            assert not (games / "animal_listen.kpg").exists()
            assert list(updater.install_courses(packages)) == [
                ("post_office", "Already installed"),
                ("animal_listen", "Installed"),
                ("picture_count", "Installed"),
            ]
            assert list(updater.install_courses(packages)) == [
                (package.name, "Already installed") for package in packages
            ]
            for package in packages:
                assert (games / f"{package.name}.kpg").read_bytes() == package.payload
            assert (games / "active.txt").read_bytes() == b"default\n"
            assert not list((root / "_tupstage").iterdir())
        finally:
            native.stdin.close()


def play(exe: Path, cards: Path, root: Path) -> None:
    games = root / "games"
    installed_game = games / "animal_listen.kpg"
    fixture_game = cards / "games/animal_listen.kpg"
    fixture_book = cards / "books/rainy_post_office.kpb"
    with subprocess.Popen([str(exe), str(root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as native:
        port = PipePort(native)
        updater = UsbUpdater(port)
        try:
            updater.request("HELLO", "OK HELLO")
            rejected(lambda: updater.request("BEGIN game ../other 4 00000000", "OK BEGIN"), "name")
            rejected(lambda: updater.request("CHECK game ../other 4 00000000", "OK CHECK"), "name")
            updater.request("BEGIN game aborted 4 00000000", "OK BEGIN")
            rejected(lambda: updater.request("CHECK game aborted 4 00000000", "OK CHECK"), "busy")
            rejected(lambda: updater.request("DATA 1 11", "OK DATA 2"), "offset")
            rejected(lambda: updater.request("DATA 0 xx", "OK DATA 1"), "syntax")
            updater.request("DATA 0 1111", "OK DATA 2")
            updater.request("CANCEL", "OK CANCEL")
            assert not (games / "aborted.kpg").exists() and not list((root / "_tupstage").iterdir())

            updater.request("BEGIN game badcrc 3 00000000", "OK BEGIN")
            updater.request("DATA 0 123456", "OK DATA 3")
            rejected(lambda: updater.request("END", "OK END"), "checksum")
            assert not (games / "badcrc.kpg").exists()
            payload = b"KPG1" + b"\0" * 80
            updater.request(f"BEGIN game malformed {len(payload)} {zlib.crc32(payload):08x}", "OK BEGIN")
            updater.request(f"DATA 0 {payload.hex()}", f"OK DATA {len(payload)}")
            rejected(lambda: updater.request("END", "OK END"), "package")
            assert not (games / "malformed.kpg").exists()

            updater.upload(cards / "games/default.kpg")
            updater.upload(fixture_game, activate=True)
            assert installed_game.read_bytes() == fixture_game.read_bytes()
            assert (games / "active.txt").read_bytes() == b"animal_listen\n"
            rejected(lambda: updater.upload(fixture_game), "exists")
            rejected(lambda: updater.select("not_installed"), "package")
            assert installed_game.read_bytes() == fixture_game.read_bytes()
            updater.upload(fixture_book)
            assert (root / "books" / fixture_book.name).read_bytes() == fixture_book.read_bytes()

            # V10+: .kps sound pack upload, CHECK, immutable BEGIN, and atomic REPLACE.
            kps_v1 = root / "default_v1.kps"
            kps_v2 = root / "default_v2.kps"
            kps_v1.write_bytes(sound_pack.encode({1: b"\x01\x00" * 2400}, revision=1))
            kps_v2.write_bytes(sound_pack.encode({1: b"\x02\x00" * 2400, 801: b"\x03\x00" * 2400}, revision=2))
            updater.upload(kps_v1, "default")
            assert (root / "sounds/default.kps").read_bytes() == kps_v1.read_bytes()
            rejected(lambda: updater.upload(kps_v2, "default"), "exists")
            updater.upload(kps_v2, "default", replace=True, skip_if_same=True)
            assert (root / "sounds/default.kps").read_bytes() == kps_v2.read_bytes()
            updater.upload(kps_v2, "default", replace=True, skip_if_same=True)

            port.write(b"BOOT\n")
            assert port.read_until(256).strip() == b"animal_listen"
            # Simulate a power cut between parking active.txt and publishing its replacement.
            (games / "active.txt").rename(games / "active.bak")
            (games / "active.tmp").write_bytes(b"default\n")
            port.write(b"BOOT\n")
            assert port.read_until(256).strip() == b"animal_listen"
            updater.select("default")
            assert not (games / "active.bak").exists()
            port.write(b"BOOT\n")
            assert port.read_until(256).strip() == b"default"
            # V10+: USB DELETE removes unused packages and protects active/default packs.
            rejected(lambda: updater.delete("sound", "default"), "active")
            rejected(lambda: updater.delete("game", "default"), "active")
            rejected(lambda: updater.delete("book", "missing_book"), "missing")
            updater.delete("book", fixture_book.stem)
            assert not (root / "books" / fixture_book.name).exists()
            rejected(lambda: updater.delete("book", fixture_book.stem), "missing")
            updater.delete("game", "animal_listen")
            assert not installed_game.exists()
            assert not list((root / "_tupstage").iterdir())
        finally:
            native.stdin.close()


def main() -> None:
    exe, fixtures = (Path(argument).resolve() for argument in sys.argv[1:])
    with TemporaryDirectory(dir=fixtures.parent) as scratch:
        root = Path(scratch)
        play(exe, fixtures, root)
        verify_batch_preflight(batch_paths(fixtures, root / "release-fixtures"))
        verify_batch_install(exe, fixtures, root / "batch-card")
        with subprocess.Popen([str(exe), str(root / "no-card")], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as native:
            try:
                updater = UsbUpdater(PipePort(native))
                rejected(lambda: updater.request("HELLO", "OK HELLO"), "no_sd")
            finally:
                native.stdin.close()
    print("PASS: USB uploader and C++ SD receiver, interrupted selection recovery, "
          "three-course preflight, USB batch resume and file preservation")


if __name__ == "__main__":
    main()
