"""Exercise the Python uploader against the real C++ filesystem protocol."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

from tools.tuantuan_usb_update import UpdateError, UsbUpdater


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
            updater.request("BEGIN game aborted 4 00000000", "OK BEGIN")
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
            assert not list((root / "_tupstage").iterdir())
        finally:
            native.stdin.close()


def main() -> None:
    exe, fixtures = (Path(argument).resolve() for argument in sys.argv[1:])
    with TemporaryDirectory(dir=fixtures.parent) as scratch:
        root = Path(scratch)
        play(exe, fixtures, root)
        with subprocess.Popen([str(exe), str(root / "no-card")], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as native:
            try:
                updater = UsbUpdater(PipePort(native))
                rejected(lambda: updater.request("HELLO", "OK HELLO"), "no_sd")
            finally:
                native.stdin.close()
    print("PASS: USB uploader, actual C++ SD receiver, two pack formats, interrupted selection recovery")


if __name__ == "__main__":
    main()
