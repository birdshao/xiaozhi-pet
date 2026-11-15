"""Install .kpb and .kpg files on the board's TF card over USB serial."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys
import time
import zlib


CHUNK_BYTES = 512
PREFIX = b"TUP1 "


class UpdateError(RuntimeError):
    pass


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
                detail = response[4:]
                if detail == "exists":
                    detail += " (use --id with a new versioned name; the existing file was preserved)"
                raise UpdateError(f"board rejected {command.split()[0]}: {detail}")
            raise UpdateError(f"unexpected board reply: {response!r}")
        raise UpdateError(f"no reply to {command.split()[0]}; check the port and USB-update firmware")

    def upload(self, path: Path, package_id: str | None = None, *, activate: bool = False) -> str:
        extension = path.suffix.lower()
        formats = {".kpg": ("game", (b"KPG1",), 15, 8),
                   ".kpb": ("book", (b"KPB1", b"KPB2"), 63, 64)}
        if extension not in formats:
            raise UpdateError("select a .kpg game or .kpb book")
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
            self.request(f"BEGIN {kind} {name} {size} {crc:08x}", "OK BEGIN")
            try:
                offset = 0
                for block in iter(lambda: source.read(CHUNK_BYTES), b""):
                    end = offset + len(block)
                    self.request(f"DATA {offset} {block.hex()}", f"OK DATA {end}")
                    offset = end
                self.request("END", "OK END", timeout=60)
            except (UpdateError, OSError, KeyboardInterrupt):
                # The board also drops abandoned transfers after 15 seconds.
                try:
                    self.request("CANCEL", "OK CANCEL", timeout=1)
                except (UpdateError, OSError):
                    pass
                raise
        if activate:
            self.select(name)
        return name

    def select(self, package_id: str) -> None:
        self.request(f"SELECT {checked_id(package_id, 15)}", "OK SELECT", timeout=60)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="e.g. COM10 or /dev/ttyACM0")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe", help="check that the firmware and TF card are ready")
    upload = sub.add_parser("upload", help="install a package under a new filename")
    upload.add_argument("package", type=Path)
    upload.add_argument("--id", help="new basename on the card, without extension")
    upload.add_argument("--activate", action="store_true", help="select this game for the next boot")
    select = sub.add_parser("select", help="select an installed game for the next boot")
    select.add_argument("id")
    args = parser.parse_args(argv)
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
                package_id = updater.upload(args.package, args.id, activate=args.activate)
                activation = "; selected for next boot" if args.activate else ""
                print(f"Installed {package_id}{args.package.suffix.lower()}{activation}.")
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
