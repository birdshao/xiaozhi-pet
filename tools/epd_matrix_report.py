"""Check ordered SSD1677 matrix coverage, RAM probes and refresh timing."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from statistics import median


LEGACY_SEQUENCE = [(case, 1) for case in range(1, 18)] + [(17, burst) for burst in range(2, 9)]
ROUND2_EXTENSION = (
    [(case, 1) for case in (18, 19, 20)]
    + [(21, burst) for burst in range(1, 3)]
    + [(22, burst) for burst in range(1, 5)]
    + [(23, burst) for burst in range(1, 7)]
)
SEQUENCE = LEGACY_SEQUENCE + ROUND2_EXTENSION
ACCUMULATION_BURSTS = {17: 8, 21: 2, 22: 4, 23: 6}
MAX_CASE_ID = 23
FAILURES = (
    "PET_SELFTEST_ABORT", "PET_EPD_POWER_BENCH_RESET",
    "PET_EPD_OTP_BENCH_RAM_MISMATCH", "PET_EPD_SHORT_BENCH_SKIPPED",
)
MARKER = re.compile(r"\b(PET_(?:EPD_[A-Z_]+|DIAG_EPD_PHASE|SELFTEST_DONE|SELFTEST_ABORT|INPUT))\b")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
CADENCE_TOLERANCE_US = 20000  # Two 10 ms FreeRTOS ticks.


def _int(fields: dict, name: str) -> int:
    value = fields.get(name, "")
    if not re.fullmatch(r"-?\d+", value):
        raise ValueError(f"invalid integer {name}")
    return int(value)


def _expect(fields: dict, **wanted) -> None:
    for name, value in wanted.items():
        if fields.get(name) != str(value):
            raise ValueError(f"expected {name}={value}")


@dataclass
class Group:
    key: tuple[int, int, int]
    case_line: int = 0
    first_step_line: int = 0
    off_line: int | None = None
    bases: int = 0
    base_probes: int = 0
    labels: int = 0
    steps: list[int] = field(default_factory=list)
    ram_steps: list[int] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    triggers: list[int] = field(default_factory=list)
    totals: list[int] = field(default_factory=list)
    busy: list[int] = field(default_factory=list)
    bursts: int = 0
    off_frames: int | None = None


def _window(case: int) -> dict:
    x, y, width, height, payload = 352, 232, 96, 24, 864
    if 9 <= case <= 12:
        x = 704 if case in (10, 12) else 0
        y = 456 if case in (11, 12) else 0
    if case == 13:
        width, payload = 88, 792
    if case == 16:
        x, y, width, height, payload = 0, 0, 800, 480, 144000
    return dict(path="window_full_partial" if case == 16 else "window",
                ok=1, x=x, y=y, w=width, h=height, bytes=payload)


def summarize(log: str, expected_cycles: int = 2, interrupted: bool = False,
              require_mid_scan_abort: bool = False,
              matrix_version: int | None = None) -> dict:
    """Return machine-readable acceptance without throwing for an invalid log."""
    errors = []
    groups: list[Group] = []
    current = None
    ram_checks = ram_samples = 0
    restored = done = selftest_done = False
    restore_line = done_line = selftest_line = 0
    final_probe_line = 0
    exit_events = []
    stopped = False
    max_late = []
    if type(expected_cycles) is not int or expected_cycles < 1:
        return {"pass": False, "errors": ["expected_cycles must be a positive integer"]}
    if matrix_version not in (None, 1, 2):
        return {"pass": False, "errors": ["matrix_version must be 1 or 2"]}
    if require_mid_scan_abort and not interrupted:
        errors.append("require_mid_scan_abort requires interrupted mode")
    for line_number, raw in enumerate(log.splitlines(), 1):
        line = ANSI.sub("", raw)
        match = MARKER.search(line)
        if not match:
            continue
        tag = match[1]
        pairs = re.findall(r"(\w+)=([^\s]+)", line[match.end():])
        fields = dict(pairs)
        try:
            if len(fields) != len(pairs):
                raise ValueError("duplicate marker fields")
            if tag in FAILURES:
                raise ValueError(f"firmware failure {tag}")
            if fields.get("ok") == "0":
                raise ValueError(f"{tag} reported ok=0")
            if tag == "PET_EPD_MATRIX_CASE":
                if current is not None:
                    raise ValueError("new case started before previous OFF")
                key = tuple(_int(fields, name) for name in ("cycle", "case", "burst"))
                if not 1 <= key[1] <= MAX_CASE_ID:
                    raise ValueError(f"unknown matrix case {key[1]}")
                _expect(fields, fresh=int(key[2] == 1))
                current = Group(key, case_line=line_number)
                groups.append(current)
            elif tag == "PET_EPD_MATRIX_LABEL":
                if current is None:
                    raise ValueError("LABEL without an active case")
                _expect(fields, cycle=current.key[0], case=current.key[1], burst=current.key[2], ok=1)
                if current.bases != 1 or current.base_probes != 1:
                    raise ValueError("fresh LABEL requires one preceding full base and base RAM probe")
                current.labels += 1
            elif tag == "PET_EPD_MATRIX_OFF":
                if current is None:
                    raise ValueError("OFF without an active case")
                _expect(fields, cycle=current.key[0], case=current.key[1], burst=current.key[2], ok=1)
                current.off_frames = _int(fields, "frames")
                current.off_line = line_number
                current = None
            elif tag == "PET_EPD_OTP_BENCH_RAM":
                _expect(fields, ok=1)
                samples, matched = _int(fields, "samples"), _int(fields, "matched")
                if samples not in (16, 32) or matched != samples:
                    raise ValueError("RAM probe count or matched samples invalid")
                ram_checks += 1
                ram_samples += samples
                step = _int(fields, "step")
                if step == -1 and fields.get("activation", "").lower() == "f7":
                    _expect(fields, samples=32, matched=32)
                    final_probe_line = line_number
                if current is not None and step == 0 and fields.get("activation", "").lower() == "f7":
                    _expect(fields, samples=32, matched=32)
                    if current.key[2] != 1 or current.bases != 1 or current.labels:
                        raise ValueError("base RAM probe outside fresh base-before-LABEL sequence")
                    current.base_probes += 1
                if current is not None and step > 0:
                    _expect(fields, activation="0c", samples=32, matched=32)
                    if not current.first_step_line:
                        current.first_step_line = line_number
                    current.ram_steps.append(step)
                    current.order.append("ram")
            elif tag == "PET_DIAG_EPD_PHASE" and current is not None:
                case = current.key[1]
                if fields.get("path") == "window_base":
                    if current.key[2] != 1:
                        raise ValueError("full base refresh inside no-redraw accumulation burst")
                    if current.labels or current.order:
                        raise ValueError("full base refresh after LABEL or frame evidence")
                    _expect(fields, ok=1, x=0, y=0, w=800, h=480, bytes=96000)
                    current.bases += 1
                elif fields.get("path") in ("window", "window_full_partial"):
                    if case < 5:
                        raise ValueError("non-update case emitted a pixel transfer")
                    _expect(fields, **_window(case))
                    total = sum(_int(fields, name) for name in
                                ("compose_us", "lock_us", "prepare_us", "spi_us", "busy_us"))
                    busy = _int(fields, "busy_us")
                    if busy <= 0 or total < busy or total >= (250000 if case == 16 else 100000):
                        raise ValueError("electrical refresh exceeded frame budget or had invalid BUSY")
                    if not current.first_step_line:
                        current.first_step_line = line_number
                    current.totals.append(total)
                    current.busy.append(busy)
                    current.order.append("phase")
            elif tag == "PET_EPD_MATRIX_FRAME":
                if current is None or current.key[1] < 5:
                    raise ValueError("FRAME outside an update case")
                _expect(fields, cycle=current.key[0], case=current.key[1], burst=current.key[2])
                step = _int(fields, "step")
                _expect(fields, after="b" if step % 2 else "a")
                if not current.first_step_line:
                    current.first_step_line = line_number
                current.steps.append(step)
                current.triggers.append(_int(fields, "t_us"))
                current.order.append("frame")
            elif tag == "PET_EPD_MATRIX_UNCHANGED":
                if current is None or current.key[1] != 2:
                    raise ValueError("UNCHANGED outside no-change case")
                _expect(fields, cycle=current.key[0], ok=1, writes=0, activations=0)
                if not current.first_step_line:
                    current.first_step_line = line_number
                current.steps.append(_int(fields, "step"))
                current.order.append("unchanged")
            elif tag == "PET_EPD_FADE_SCAN_ONLY" and current is not None:
                if current.key[1] not in (3, 4):
                    raise ValueError("scan-only event in another case")
                _expect(fields, cycle=current.key[0], ok=1)
                if not current.first_step_line:
                    current.first_step_line = line_number
                current.steps.append(_int(fields, "step"))
                current.order.append("scan")
            elif tag == "PET_EPD_POWER_BENCH_BURST" and current is not None:
                if current.key[1] < 3:
                    raise ValueError("burst in power-only or no-change case")
                period = 250000 if current.key[1] == 16 else 100000
                _expect(fields, frames=8, period_us=period, dropped=0)
                lateness = _int(fields, "max_late_us")
                if not 0 <= lateness < period:
                    raise ValueError("burst start lateness exceeded frame budget")
                max_late.append(lateness)
                current.bursts += 1
            elif tag == "PET_INPUT" and fields.get("kind") == "DialLong":
                exit_events.append(("long", line_number))
            elif tag == "PET_EPD_MATRIX_EXIT_KEY":
                exit_events.append((fields.get("down"), line_number))
            elif tag == "PET_EPD_BENCH_STOP":
                _expect(fields, reason="dial")
                stopped = True
                exit_events.append(("stop", line_number))
            elif tag == "PET_EPD_MATRIX_RESTORED":
                _expect(fields, ok=1)
                restored, restore_line = True, line_number
            elif tag == "PET_EPD_OTP_BENCH_DONE":
                _expect(fields, ok=1, restored=1)
                done, done_line = True, line_number
            elif tag == "PET_SELFTEST_DONE":
                selftest_done, selftest_line = True, line_number
        except ValueError as error:
            errors.append(f"line {line_number}: {error}")

    keys = [group.key for group in groups]
    resolved_version = matrix_version or (2 if any(key[1] > 17 for key in keys) else 1)
    active_sequence = SEQUENCE if resolved_version == 2 else LEGACY_SEQUENCE
    expected = [(cycle, case, burst) for cycle in range(1, expected_cycles + 1)
                for case, burst in active_sequence]
    if interrupted:
        if not keys or keys != expected[:len(keys)]:
            errors.append("interrupted case coverage is not an ordered prefix")
        kinds = [kind for kind, _ in exit_events]
        if not all(kind in kinds for kind in ("1", "long", "0", "stop")):
            errors.append("interrupted exit requires key down, DialLong, key up and dial stop")
        else:
            positions = {kind: next(line for value, line in exit_events if value == kind)
                         for kind in ("1", "long", "0", "stop")}
            if not (positions["1"] < positions["long"] < positions["stop"] < selftest_line and
                    positions["long"] < positions["0"] < selftest_line):
                errors.append("interrupted exit events are out of order")
    else:
        if keys != expected:
            errors.append("case coverage does not match the complete ordered matrix")
        if stopped:
            errors.append("full matrix run stopped early")
    for group in groups:
        case, burst = group.key[1:]
        partial = interrupted and stopped and group is groups[-1]
        wanted_frames = 0 if case == 1 else 8
        if not partial and group.off_frames != wanted_frames:
            errors.append(f"{group.key}: OFF expected {wanted_frames} completed frames")
        if partial and (group.steps or group.ram_steps) and group.off_frames is None:
            errors.append(f"{group.key}: partial scan burst missing OFF marker")
        if group.off_frames is not None and group.off_frames != len(group.ram_steps):
            errors.append(f"{group.key}: OFF frame count differs from verified RAM frames")
        unstarted_partial = partial and not group.ram_steps and group.off_frames is None
        fresh = int(burst == 1)
        if not unstarted_partial and (group.bases != fresh or group.base_probes != fresh):
            errors.append(f"{group.key}: expected exactly {fresh} full base and base RAM probe")
        if group.labels != int(burst == 1) and not (unstarted_partial and group.labels == 0):
            errors.append(f"{group.key}: missing or duplicate fresh LABEL")
        frame_count = len(group.ram_steps)
        wanted_steps = list(range(1, frame_count + 1))
        if group.ram_steps != wanted_steps or (not partial and frame_count != wanted_frames):
            errors.append(f"{group.key}: missing or unordered RAM frame probes")
        if case != 1:
            event = "unchanged" if case == 2 else ("scan" if case in (3, 4) else "frame")
            order = [event, "ram"] if case < 5 else ["phase", "frame", "ram"]
            if group.steps != wanted_steps or group.order != order * frame_count:
                errors.append(f"{group.key}: missing or unordered frame evidence")
        if group.bursts != int(case >= 3) and not (partial and group.bursts == 0):
            errors.append(f"{group.key}: missing or duplicate burst summary")
        if any(after <= before for before, after in zip(group.triggers, group.triggers[1:])):
            errors.append(f"{group.key}: trigger times must increase")
        period = 250000 if case == 16 else 100000
        if any(abs(after-before-period) > CADENCE_TOLERANCE_US
               for before, after in zip(group.triggers, group.triggers[1:])):
            errors.append(f"{group.key}: trigger cadence exceeds {CADENCE_TOLERANCE_US} us tolerance")
    if not (restored and done and selftest_done and 0 < final_probe_line < restore_line < done_line < selftest_line):
        errors.append("missing or unordered successful restoration and self-test completion")
    stop_lines = [line for kind, line in exit_events if kind == "stop"]
    if interrupted and stop_lines and restore_line <= stop_lines[0]:
        errors.append("restoration must follow the interrupted exit")
    dial_long_lines = [line for kind, line in exit_events if kind == "long"]
    dial_long_line = dial_long_lines[0] if dial_long_lines else 0
    last_group = groups[-1] if groups else None
    last_wanted = (0 if last_group.key[1] == 1 else 8) if last_group is not None else 0
    mid_scan_abort = bool(
        interrupted and stopped and last_group is not None and dial_long_line > 0
        and last_group.key[1] >= 2
        and 0 < len(last_group.ram_steps) < last_wanted
        and last_group.off_frames == len(last_group.ram_steps)
        and last_group.off_line is not None
        and dial_long_line < last_group.off_line
    )
    abort_phase = None
    if interrupted:
        if mid_scan_abort:
            abort_phase = "mid_scan"
        elif stopped and last_group is not None and (
            last_group.off_frames == last_wanted
            or (not last_group.ram_steps and last_group.off_frames is None)
        ):
            abort_phase = "observation_wait"
        else:
            abort_phase = "incomplete"
        if require_mid_scan_abort and not mid_scan_abort:
            errors.append("interrupted exit occurred outside an active scan burst")
    totals = [value for group in groups for value in group.totals]
    busy = [value for group in groups for value in group.busy]
    intervals = [after-before for group in groups for before, after in zip(group.triggers, group.triggers[1:])]
    def stats(values):
        return {"min_us": min(values), "median_us": median(values), "max_us": max(values)} if values else None
    completed_groups = sum(
        group.off_frames == (0 if group.key[1] == 1 else 8) for group in groups
    )
    return {
        "pass": not errors, "errors": errors, "interrupted": interrupted,
        "mid_scan_abort": mid_scan_abort, "abort_phase": abort_phase,
        "matrix_version": resolved_version,
        "coverage": {"expected_cycles": expected_cycles, "started_groups": len(groups),
                     "completed_groups": completed_groups,
                     "unique_cases": sorted({key[1] for key in keys}), "ordered_keys": keys,
                     "update_frames": sum(len(group.triggers) for group in groups),
                     "unchanged_frames": sum(len(group.steps) for group in groups if group.key[1] == 2),
                     "burst_groups": sum(group.bursts for group in groups)},
        "ram": {"checks": ram_checks, "samples": ram_samples},
        "timing": {"total": stats(totals), "busy": stats(busy), "intervals": stats(intervals),
                   "cadence_tolerance_us": CADENCE_TOLERANCE_US,
                   "max_start_lateness_us": max(max_late) if max_late else None},
        "restored": restored and done, "selftest_done": selftest_done,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--expected-cycles", type=int, default=2)
    parser.add_argument("--interrupted", action="store_true")
    parser.add_argument("--require-mid-scan-abort", action="store_true")
    parser.add_argument("--matrix-version", type=int, choices=(1, 2))
    args = parser.parse_args()
    report = summarize(args.log.read_text(encoding="utf-8", errors="replace"),
                       args.expected_cycles, args.interrupted,
                       args.require_mid_scan_abort, args.matrix_version)
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
