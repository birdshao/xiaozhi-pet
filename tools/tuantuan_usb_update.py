"""Install .kpb, .kpg and .kps files on the board's TF card over USB serial."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import time
from typing import BinaryIO, Iterator
import zlib

if __package__:
    from . import game_pack
else:
    import game_pack


CHUNK_BYTES = 512
PREFIX = b"TUP1 "
PILOT_COURSES = {
    "post_office": (20021, "post_office_cards"),
    "animal_listen": (20022, "animal_listen"),
    "picture_count": (20023, "picture_count"),
}


class UpdateError(RuntimeError):
    pass


class BoardRejected(UpdateError):
    def __init__(self, command: str, code: str):
        self.code = code
        detail = code
        if code == "exists":
            detail += " (use --id with a new versioned name; the existing file was preserved)"
        super().__init__(f"board rejected {command}: {detail}")


@dataclass(frozen=True)
class PilotPackage:
    name: str
    payload: bytes
    crc: int


def prepare_pilot_batch(paths: list[Path]) -> tuple[PilotPackage, ...]:
    """Check the release artifacts and retain the exact bytes to be sent."""
    by_name = {path.stem: path for path in paths if path.suffix == ".kpg"}
    if len(paths) != len(PILOT_COURSES) or by_name.keys() != PILOT_COURSES.keys():
        raise UpdateError("batch needs post_office.kpg, animal_listen.kpg and picture_count.kpg")
    packages = []
    for name, (content_id, game_id) in PILOT_COURSES.items():
        path = by_name[name]
        try:
            with path.open("rb") as source:
                payload = source.read(game_pack.MAX_BYTES + 1)
            parsed = game_pack.parse(payload)
            manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise UpdateError(f"{path}: {exc}") from exc
        if parsed["content_id"] != content_id:
            raise UpdateError(f"{path}: expected KPG1 content ID {content_id}")
        expected = {
            "format": "KPG1", "version": game_pack.VERSION, "package_type": "game",
            "game_id": game_id, "content_id": content_id, "revision": parsed["revision"],
            "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
            "sd_path": f"/games/{path.name}",
        }
        if not isinstance(manifest, dict) or any(manifest.get(k) != v for k, v in expected.items()):
            raise UpdateError(f"{path}: release manifest does not match the KPG1")
        if manifest.get("placeholder") is not False or manifest.get("reviewed") is not True:
            raise UpdateError(f"{path}: batch requires a reviewed release; placeholder packs are refused")
        reviewer = manifest.get("reviewer")
        checked_hash = manifest.get("checked_hash")
        if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 40 or \
                not isinstance(checked_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", checked_hash):
            raise UpdateError(f"{path}: release manifest needs a reviewer and candidate checked_hash")
        packages.append(PilotPackage(name, payload, zlib.crc32(payload)))
    return tuple(packages)


def checked_id(value: str, max_length: int) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2," + str(max_length - 1) + r"}", value):
        raise UpdateError(f"invalid package ID: {value!r} (3–{max_length} lowercase ASCII characters)")
    return value


class UsbUpdater:
    def __init__(self, port):
        self.port = port

    def request(self, command: str, expected: str, *, timeout: float = 5) -> None:
        # The board prints ordinary logs to this same USB port.
        wire = PREFIX + command.encode("ascii") + b"\n"
        if self.port.write(wire) != len(wire):
            raise UpdateError("USB write was incomplete")
        deadline = time.monotonic() + timeout
        pending = bytearray()
        discard = False
        while time.monotonic() < deadline:
            part = self.port.read_until(size=2048)
            if not discard:
                pending.extend(part)
                discard = len(pending) > 2048
            if not part.endswith(b"\n"):
                continue
            line = pending.strip() if not discard else b""
            pending.clear()
            discard = False
            if not line.startswith(PREFIX):
                continue
            response = line[len(PREFIX):].decode("ascii", errors="replace")
            if response == expected:
                return
            if response.startswith("ERR "):
                raise BoardRejected(command.split()[0], response[4:])
            raise UpdateError(f"unexpected board reply: {response!r}")
        raise UpdateError(f"no reply to {command.split()[0]}; check the port and USB-update firmware")

    def _transfer(self, kind: str, name: str, source: BinaryIO, size: int, crc: int,
                  *, replace: bool = False) -> None:
        verb = "REPLACE" if replace else "BEGIN"
        self.request(f"{verb} {kind} {name} {size} {crc:08x}", "OK BEGIN")
        try:
            offset = 0
            for block in iter(lambda: source.read(CHUNK_BYTES), b""):
                end = offset + len(block)
                self.request(f"DATA {offset} {block.hex()}", f"OK DATA {end}")
                offset = end
            self.request("END", "OK END", timeout=120)
        except (UpdateError, OSError, KeyboardInterrupt):
            # The board also drops abandoned transfers after 15 seconds.
            try:
                self.request("CANCEL", "OK CANCEL", timeout=1)
            except (UpdateError, OSError):
                pass
            raise

    def _package_matches(self, kind: str, name: str, size: int, crc: int) -> bool:
        try:
            self.request(f"CHECK {kind} {name} {size} {crc:08x}", "OK CHECK", timeout=120)
            return True
        except BoardRejected as exc:
            if exc.code in ("missing", "mismatch", "name", "syntax"):
                return False
            raise

    def upload(self, path: Path, package_id: str | None = None, *, activate: bool = False,
               replace: bool = False, skip_if_same: bool = False) -> str:
        extension = path.suffix.lower()
        formats = {".kpg": ("game", (b"KPG1",), 15, 8),
                   ".kpb": ("book", (b"KPB1", b"KPB2"), 63, 64),
                   ".kps": ("sound", (b"KPS1",), 63, 48),
                   ".kep": ("english", (b"KEP1",), 63, 16)}
        if extension not in formats:
            raise UpdateError("select a .kpg game, .kpb book, .kps sound pack, or .kep english pack")
        kind, markers, name_length, max_mib = formats[extension]
        name = checked_id(path.stem if package_id is None else package_id, name_length)
        if activate and kind != "game":
            raise UpdateError("--activate is only for game packages")
        with path.open("rb") as source:
            if source.read(4) not in markers:
                raise UpdateError("package header does not match its file extension")
            source.seek(0, 2)
            size = source.tell()
            if size > max_mib * 1024 * 1024:
                raise UpdateError(f"package exceeds {max_mib} MiB")
            source.seek(0)
            crc = 0
            for block in iter(lambda: source.read(64 * 1024), b""):
                crc = zlib.crc32(block, crc)
            source.seek(0)
            self.request("HELLO", "OK HELLO")
            if not (skip_if_same and self._package_matches(kind, name, size, crc)):
                self._transfer(kind, name, source, size, crc, replace=replace)
        if activate:
            self.select(name)
        return name

    def select(self, package_id: str) -> None:
        self.request(f"SELECT {checked_id(package_id, 15)}", "OK SELECT", timeout=60)

    def delete(self, kind: str, package_id: str) -> None:
        if kind not in ("book", "game", "sound"):
            raise UpdateError(f"unsupported package kind: {kind!r}")
        name = checked_id(package_id, 15 if kind == "game" else 63)
        self.request("HELLO", "OK HELLO")
        self.request(f"DELETE {kind} {name}", "OK DELETE", timeout=30)

    def _course_installed(self, course: PilotPackage) -> bool:
        try:
            self.request(f"CHECK game {course.name} {len(course.payload)} {course.crc:08x}",
                         "OK CHECK", timeout=60)
        except BoardRejected as exc:
            if exc.code == "missing":
                return False
            if exc.code == "mismatch":
                raise UpdateError(f"existing {course.name}.kpg differs; it was preserved") from exc
            if exc.code == "syntax":
                raise UpdateError("firmware needs TUP1 CHECK support for batch installation") from exc
            raise
        return True

    def install_courses(self, packages: tuple[PilotPackage, ...]) -> Iterator[tuple[str, str]]:
        self.request("HELLO", "OK HELLO")
        # Complete the read-only checks for every target before any writes.
        installed = [self._course_installed(course) for course in packages]
        for course, already_present in zip(packages, installed):
            if already_present:
                yield course.name, "Already installed"
                continue
            self._transfer("game", course.name, BytesIO(course.payload),
                           len(course.payload), course.crc)
            if not self._course_installed(course):
                raise UpdateError(f"uploaded {course.name}.kpg is missing after transfer")
            yield course.name, "Installed"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="e.g. COM10 or /dev/ttyACM0")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe", help="check that the firmware and TF card are ready")
    upload = sub.add_parser("upload", help="install or replace a package on the TF card")
    upload.add_argument("package", type=Path)
    upload.add_argument("--id", help="new basename on the card, without extension")
    upload.add_argument("--activate", action="store_true", help="select this game for the next boot")
    upload.add_argument("--replace", action="store_true",
                        help="atomically replace an existing package with the same id")
    upload.add_argument("--skip-if-same", action="store_true",
                        help="check CRC first and skip upload when the identical file is already installed")
    select = sub.add_parser("select", help="select an installed game for the next boot")
    select.add_argument("id")
    delete = sub.add_parser("delete", help="remove an unused book, game or sound package from the TF card")
    delete.add_argument("kind", choices=("book", "game", "sound"))
    delete.add_argument("id")
    batch = sub.add_parser("batch", help="check or install all three reviewed pilot courses")
    batch.add_argument("packages", type=Path, nargs=3, metavar="KPG")
    batch.add_argument("--dry-run", action="store_true", help="check files without opening a port")
    args = parser.parse_args(argv)
    if not args.port and not (args.command == "batch" and args.dry_run):
        parser.error("--port is required for USB operations")
    packages = ()
    if args.command == "batch":
        try:
            packages = prepare_pilot_batch(args.packages)
        except UpdateError as exc:
            print(f"Batch preflight failed: {exc}", file=sys.stderr)
            return 1
        if args.dry_run:
            for course in packages:
                content_id, _ = PILOT_COURSES[course.name]
                print(f"{course.name}.kpg: content ID {content_id}, {len(course.payload)} bytes, "
                      f"CRC32 {course.crc:08x}")
            print("Local checks passed. Re-run with --port to check and install on the board.")
            return 0
    try:
        import serial
    except ImportError:
        print("Install pyserial with: python -m pip install pyserial", file=sys.stderr)
        return 1

    try:
        port = serial.Serial(port=None, baudrate=115200, timeout=0.25, write_timeout=3,
                             rtscts=False, dsrdtr=False)
        port.port = args.port
        port.dtr = port.rts = False
        with port:
            updater = UsbUpdater(port)
            if args.command == "upload":
                package_id = updater.upload(args.package, args.id, activate=args.activate,
                                            replace=args.replace, skip_if_same=args.skip_if_same)
                activation = "; selected for next boot" if args.activate else ""
                print(f"Installed {package_id}{args.package.suffix.lower()}{activation}.")
            elif args.command == "batch":
                for name, status in updater.install_courses(packages):
                    print(f"{status}: {name}.kpg", flush=True)
                print("Restart the board normally to refresh the course menu.")
            elif args.command == "delete":
                updater.delete(args.kind, args.id)
                print(f"Deleted {args.kind} {args.id}.")
            else:
                updater.request("HELLO", "OK HELLO")
                if args.command == "select":
                    updater.select(args.id)
                    print(f"Selected {args.id} for next boot.")
                else:
                    print("USB updater ready; TF card mounted.")
    except (UpdateError, OSError) as exc:
        print(f"USB update failed: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
