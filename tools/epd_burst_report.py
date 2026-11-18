"""Validate one hold4burst self-test log and report electrical timing in microseconds."""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from dataclasses import dataclass
import json
from pathlib import Path
import re
from statistics import median


FRAME = "PET_EPD_OTP_BENCH_FRAME"
PHASE = "PET_DIAG_EPD_PHASE"
TRIGGER = "PET_EPD_BENCH_TRIGGER"
RAM = "PET_EPD_OTP_BENCH_RAM"
STAGE = "PET_EPD_POWER_BENCH_STAGE"
BURST = "PET_EPD_POWER_BENCH_BURST"
HOLD = "PET_EPD_POWER_BENCH_HOLD"
DONE = "PET_EPD_OTP_BENCH_DONE"
FAILURES = ("PET_SELFTEST_ABORT", "PET_EPD_POWER_BENCH_RESET",
            "PET_EPD_OTP_BENCH_RAM_MISMATCH", "PET_EPD_SHORT_BENCH_SKIPPED")
MARKERS = re.compile(r"\b(" + "|".join(FAILURES + (FRAME, PHASE, TRIGGER, RAM, STAGE, BURST, HOLD, DONE)) + r")\b")
DURATIONS = ("compose_us", "lock_us", "prepare_us", "spi_us", "busy_us")
WINDOW = {"x": "352", "y": "232", "w": "96", "h": "24", "bytes": "864"}
FRAME_COUNT = 8
PERIOD_US = 100_000


@dataclass(frozen=True)
class Record:
    line: int
    tag: str
    fields: dict[str, str]

    def require(self, **expected: str) -> None:
        for key, value in expected.items():
            if self.fields.get(key) != value:
                raise ValueError(f"line {self.line}: {self.tag} expected {key}={value}")

    def integer(self, key: str, minimum: int = 0) -> int:
        value = self.fields.get(key, "")
        if not re.fullmatch(r"[0-9]+", value) or int(value) < minimum:
            raise ValueError(f"line {self.line}: {self.tag} invalid {key}")
        return int(value)


def read_records(lines: Iterable[str]) -> list[Record]:
    records = []
    for number, line in enumerate(lines, 1):
        match = MARKERS.search(line)
        if match is None:
            continue
        tag = match.group(1)
        if tag in FAILURES:
            raise ValueError(f"line {number}: benchmark reported {tag}")
        pairs = re.findall(r"(\w+)=([^\s\x1b]+)", line[match.end():])
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError(f"line {number}: duplicate fields in {tag}")
        if fields.get("ok") == "0":
            raise ValueError(f"line {number}: {tag} reported ok=0")
        records.append(Record(number, tag, fields))
    return records


def _single(records: list[Record], tag: str, **fields: str) -> Record:
    matches = [row for row in records if row.tag == tag and
               all(row.fields.get(key) == value for key, value in fields.items())]
    if len(matches) != 1:
        label = " ".join([tag] + [f"{key}={value}" for key, value in fields.items()])
        raise ValueError(f"expected exactly one {label} record")
    return matches[0]


def _frame(records: list[Record], step: int, period_us: int) -> dict:
    if tuple(row.tag for row in records) != (FRAME, PHASE, TRIGGER, RAM):
        raise ValueError(f"held step {step}: expected frame, phase, trigger and RAM records in order")
    header, phase, trigger, ram = records
    after = "b" if step % 2 else "a"
    before = "a" if after == "b" else "b"
    header.require(activation="0c", profile="held", pair=str((step + 1) // 2), before=before, after=after)
    phase.require(path="window", ok="1", **WINDOW)
    trigger.require(profile="held", step=str(step), after=after)
    ram.require(activation="0c", step=str(step), ok="1", matched="16", samples="16")
    duration = {key: phase.integer(key) for key in DURATIONS}
    if not 0 < duration["busy_us"]:
        raise ValueError(f"held step {step}: expected a positive controller BUSY time")
    total = sum(duration.values())
    if total >= period_us:
        raise ValueError(f"held step {step}: electrical update exceeded its frame budget")
    return {"step": step, "before": before, "after": after, "trigger_us": trigger.integer("t_us", 1),
            **duration, "total_us": total, "ram_samples": 16}


def _timing(values: list[int]) -> dict:
    return {"median_us": median(values), "min_us": min(values), "max_us": max(values)}


def analyze_burst(lines: Iterable[str], *, max_jitter_us: int | None = None) -> dict:
    """Accept the fixed eight-frame benchmark and summarize controller timing."""
    if max_jitter_us is not None and max_jitter_us < 0:
        raise ValueError("max jitter must be nonnegative")
    records = read_records(lines)
    power_on = _single(records, STAGE, activation="c0")
    burst = _single(records, BURST)
    power_off = _single(records, STAGE, activation="03")
    hold = _single(records, HOLD)
    done = _single(records, DONE)
    if not power_on.line < burst.line < power_off.line < hold.line < done.line:
        raise ValueError("expected power on, burst, power off, hold and completion in order")
    for stage in (power_on, power_off, hold):
        stage.require(ok="1")
    done.require(ok="1", restored="1")
    burst.require(frames=str(FRAME_COUNT), period_us=str(PERIOD_US), dropped="0")
    firmware_max_late_us = burst.integer("max_late_us")
    if firmware_max_late_us >= PERIOD_US:
        raise ValueError("firmware reported an over-budget frame start")

    in_burst = [row for row in records if power_on.line < row.line < burst.line]
    if len(in_burst) != FRAME_COUNT * 4:
        raise ValueError("expected exactly eight held frame records with phase, trigger and RAM")
    for row in records:
        if (row.tag in (FRAME, TRIGGER) and row.fields.get("profile") == "held"
                and not power_on.line < row.line < burst.line):
            raise ValueError(f"line {row.line}: held frame appeared outside the measured burst")
    frames = [_frame(in_burst[offset:offset + 4], offset // 4 + 1, PERIOD_US)
              for offset in range(0, len(in_burst), 4)]
    times = [frame["trigger_us"] for frame in frames]
    intervals = [later - earlier for earlier, later in zip(times, times[1:])]
    if any(interval <= 0 for interval in intervals):
        raise ValueError("held trigger times must increase")
    jitter = max(abs(interval - PERIOD_US) for interval in intervals)
    if jitter >= PERIOD_US:
        raise ValueError("held trigger cadence fell at least one frame period behind")
    if max_jitter_us is not None and jitter > max_jitter_us:
        raise ValueError(f"measured trigger jitter {jitter} us exceeds limit {max_jitter_us} us")

    start_us = power_on.integer("us", 1)
    stop_us = power_off.integer("us", 1)
    hold_us = hold.integer("us", 1)
    span_us = times[-1] - times[0]
    if hold_us < start_us + span_us + stop_us:
        raise ValueError("hold duration does not cover both power stages and the burst")
    ram_records = [row for row in records if row.tag == RAM]
    for row in ram_records:
        row.require(ok="1", matched="16", samples="16")

    return {
        "frame_count": FRAME_COUNT,
        "period_us": PERIOD_US,
        "dropped_frames": 0,
        "cadence": {"first_to_last_us": span_us, "intervals_us": intervals,
                    "observed_hz": (FRAME_COUNT - 1) * 1_000_000 / span_us,
                    "max_abs_jitter_us": jitter, "max_jitter_limit_us": max_jitter_us,
                    "firmware_max_start_lateness_us": firmware_max_late_us},
        "timing": {"busy": _timing([frame["busy_us"] for frame in frames]),
                   "total": _timing([frame["total_us"] for frame in frames])},
        "power": {"on_us": start_us, "off_us": stop_us, "hold_us": hold_us,
                  "on_busy_seen": power_on.fields.get("busy_seen") == "1",
                  "off_busy_seen": power_off.fields.get("busy_seen") == "1"},
        "ram_samples_checked": FRAME_COUNT * 16,
        "total_ram_samples_checked": len(ram_records) * 16,
        "restored": True,
        "frames": frames,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial_log", type=Path)
    parser.add_argument("--max-jitter-us", type=int, help="Optional maximum deviation between trigger intervals and 100 ms")
    parser.add_argument("--output", type=Path, help="Write JSON to this file instead of stdout")
    args = parser.parse_args()
    try:
        with args.serial_log.open(encoding="utf-8-sig", errors="replace") as stream:
            report = analyze_burst(stream, max_jitter_us=args.max_jitter_us)
        text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if args.output is None:
            print(text, end="")
        else:
            args.output.write_text(text, encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
