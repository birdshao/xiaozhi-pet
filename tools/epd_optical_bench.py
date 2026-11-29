"""Measure the SSD1677 bench chart in a recorded, axis-aligned panel video.

The trigger manifest is a JSON list, for example
  [{"time_s": 1.400, "after": "b", "label": "factory", "until_s": 2.250}]
Use times on the video's own timeline. "a" puts black on the left, "b" on
the right. Optionally give "until_s" to stop before a cleanup refresh.

With --anchors, pass the board's serial log instead of the trigger manifest.
The anchor file pairs two or more independently observed timing events, e.g.
  [{"chip_us": 1000000, "video_s": 0.2}, {"chip_us": 5000000, "video_s": 4.2}]
Use one boot, real-time video and anchors on both sides of the triggers.
Each pair refers to the same physical event on both clocks. Trigger times
come from the board's t_us field. The endpoints define the alignment, with
clock rates within 5% and any intermediate anchors within 25 ms of the line.
In this mode --until-s can exclude cleanup after the last trigger.
OpenCV is needed only for reading video. Pass the complete panel's active
area as --roi X Y WIDTH HEIGHT, rotated 180 degrees in place if needed.

The first visible change must persist for two sampled frames. On the
normalized grayscale scale, each frame's reference black is 0 and
reference white is 1. Final contrast is white minus black. The polarity
field compares its sign to the expected pattern using the same threshold.
Residual white is the signed difference between reference white and final white.
"""

from __future__ import annotations

import argparse
from bisect import bisect_left
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from statistics import median


PANEL_WIDTH, PANEL_HEIGHT = 800, 480
# Sample the centers of the four rectangles drawn by ComposeEpdBenchChart().
PATCH_CENTERS = ((368, 188), (432, 188), (368, 244), (432, 244))
MIN_REFERENCE_RANGE = 12.0
CLOCK_RATE_TOLERANCE = 0.05
ANCHOR_ERROR_S = 0.025
BOARD_TRIGGER = "PET_EPD_BENCH_TRIGGER"


@dataclass(frozen=True)
class Trigger:
    time_s: float
    after: str
    until_s: float | None = None
    label: str | None = None


@dataclass(frozen=True)
class FrameSample:
    time_s: float
    white_reference: float
    black_reference: float
    left: float
    right: float

    def levels(self) -> tuple[float, float]:
        span = self.white_reference - self.black_reference
        if span < MIN_REFERENCE_RANGE:
            raise ValueError(f"black/white chart references too close at {self.time_s:.3f} s")
        return ((self.left - self.black_reference) / span,
                (self.right - self.black_reference) / span)


def read_triggers(path: Path) -> list[Trigger]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list) or not data:
        raise ValueError("trigger manifest must be a nonempty JSON list")
    triggers = []
    for row in data:
        if not isinstance(row, dict) or set(row) - {"time_s", "after", "until_s", "label"}:
            raise ValueError("expected time_s, after and optional until_s and label")
        if type(row.get("time_s")) not in (int, float) or row.get("after") not in ("a", "b"):
            raise ValueError("every trigger requires numeric time_s and after of a or b")
        until = row.get("until_s")
        label = row.get("label")
        if until is not None and type(until) not in (int, float):
            raise ValueError("until_s must be numeric")
        if label is not None and not isinstance(label, str):
            raise ValueError("label must be text")
        triggers.append(Trigger(row["time_s"], row["after"], until, label))
    return triggers


def read_aligned_triggers(log: Path, anchors: Path, until_s: float | None = None) -> list[Trigger]:
    """Project board events into the video using the first and last anchors."""
    rows = json.loads(anchors.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("at least two paired clock anchors are required")

    pairs = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"chip_us", "video_s"}:
            raise ValueError("each anchor requires chip_us and video_s")
        chip_us, video_s = row["chip_us"], row["video_s"]
        if type(chip_us) is not int or not 0 <= chip_us < 2**63:
            raise ValueError("anchor chip_us must be a nonnegative signed 64-bit integer")
        if type(video_s) not in (int, float) or not 0 <= video_s < math.inf:
            raise ValueError("anchor video_s must be finite and nonnegative")
        if pairs and (chip_us <= pairs[-1][0] or video_s <= pairs[-1][1]):
            raise ValueError("clock anchors must be strictly increasing in both clocks")
        pairs.append((chip_us, video_s))

    start_us, start_s = pairs[0]
    stop_us, stop_s = pairs[-1]
    seconds_per_microsecond = (stop_s - start_s) / (stop_us - start_us)
    if abs(seconds_per_microsecond * 1_000_000 - 1) > CLOCK_RATE_TOLERANCE:
        raise ValueError("anchor clocks differ by more than 5%; use real-time video from the same run")

    def video_time(chip_us: int) -> float:
        return start_s + (chip_us - start_us) * seconds_per_microsecond

    if any(abs(video_time(chip_us) - video_s) > ANCHOR_ERROR_S for chip_us, video_s in pairs[1:-1]):
        raise ValueError("interior clock anchor disagrees with endpoint alignment by more than 25 ms")

    triggers = []
    last_us = -1
    pattern = re.compile(r"\b(profile|after|t_us)=([A-Za-z0-9_-]+)(?=\s|$|\x1b)")
    with log.open(encoding="utf-8-sig", errors="replace") as stream:
        for line_number, line in enumerate(stream, 1):
            if BOARD_TRIGGER not in line:
                continue
            fields = pattern.findall(line.split(BOARD_TRIGGER, 1)[1])
            row = dict(fields)
            if len(fields) != 3 or len(row) != 3 or row["after"] not in ("a", "b") or not row["t_us"].isdigit():
                raise ValueError(f"malformed board trigger on log line {line_number}")
            chip_us = int(row["t_us"])
            if chip_us <= last_us:
                raise ValueError(f"board trigger clock must be strictly increasing (line {line_number})")
            if not start_us <= chip_us <= stop_us:
                raise ValueError(f"board trigger outside clock anchors (line {line_number})")
            triggers.append(Trigger(video_time(chip_us), row["after"], label=row["profile"]))
            last_us = chip_us
    if not triggers:
        raise ValueError("serial log does not contain board triggers")
    if until_s is not None:
        last = triggers[-1]
        triggers[-1] = Trigger(last.time_s, last.after, until_s, last.label)
    _validate_triggers(triggers)
    return triggers


def _validate_triggers(events: list[Trigger]) -> None:
    if not events:
        raise ValueError("at least one trigger is required")
    for index, event in enumerate(events):
        if not math.isfinite(event.time_s) or event.time_s < 0 or event.after not in ("a", "b"):
            raise ValueError("invalid trigger time or destination")
        if index and event.time_s <= events[index - 1].time_s:
            raise ValueError("trigger times must be strictly increasing")
        if event.until_s is not None and (
            not math.isfinite(event.until_s) or event.until_s <= event.time_s or
            (index + 1 < len(events) and event.until_s > events[index + 1].time_s)
        ):
            raise ValueError("until_s must be after its trigger and at or before the next trigger")


def _median_levels(samples: list[tuple[float, float]]) -> tuple[float, float]:
    return median(value[0] for value in samples), median(value[1] for value in samples)


def analyze(
    frames: Iterable[FrameSample], triggers: Iterable[Trigger],
    *, threshold: float = 0.05, stable_s: float = 0.12, baseline_s: float = 0.15,
) -> list[dict]:
    """Threshold and plateau tolerance use fractions of the reference span."""
    if not all(math.isfinite(x) and x > 0 for x in (threshold, stable_s, baseline_s)) or threshold >= 1:
        raise ValueError("threshold must be between 0 and 1 and durations must be positive")
    events = list(triggers)
    _validate_triggers(events)
    frames = list(frames)
    times = [frame.time_s for frame in frames]
    if not times or any(not math.isfinite(t) or t < 0 for t in times) or any(
        b <= a for a, b in zip(times, times[1:])
    ):
        raise ValueError("video must provide strictly increasing nonnegative frame timestamps")

    results = []
    for i, trigger in enumerate(events):
        previous = events[i - 1].time_s if i else 0.0
        next_time = events[i + 1].time_s if i + 1 < len(events) else math.inf
        end = trigger.until_s if trigger.until_s is not None else next_time
        start_index = bisect_left(times, trigger.time_s)
        baseline_index = bisect_left(times, max(previous, trigger.time_s - baseline_s))
        end_index = bisect_left(times, end)
        result = {"label": trigger.label, "trigger_s": trigger.time_s, "after": trigger.after,
                  "status": "insufficient_frames", "first_visible_ms": None, "settled_ms": None,
                  "final_black_level": None, "final_white_level": None, "final_contrast_ratio": None,
                  "final_polarity": None, "residual_white": None}
        results.append(result)
        if start_index - baseline_index < 2 or end_index - start_index < 2:
            continue
        try:
            baseline = _median_levels([f.levels() for f in frames[baseline_index:start_index]])
            levels = [f.levels() for f in frames[start_index:end_index]]
        except ValueError as exc:
            result.update(status="invalid_references", detail=str(exc))
            continue
        changed = [max(abs(a - b) for a, b in zip(pair, baseline)) >= threshold for pair in levels]
        first = next((j for j, (a, b) in enumerate(zip(changed, changed[1:])) if a and b), None)

        tail = max(start_index, bisect_left(times, times[end_index - 1] - stable_s))
        final = _median_levels(levels[tail - start_index:])
        black, white = final if trigger.after == "a" else final[::-1]
        contrast = white - black
        polarity = "low_contrast"
        if contrast >= threshold:
            polarity = "expected"
        elif contrast <= -threshold:
            polarity = "reversed"
        result.update(final_black_level=black, final_white_level=white,
                      final_contrast_ratio=contrast, final_polarity=polarity, residual_white=1 - white)
        if first is None:
            result["status"] = "no_change"
            continue
        first_visible_ms = round((times[start_index + first] - trigger.time_s) * 1000, 3)
        result.update(first_visible_ms=first_visible_ms, status="unsettled")
        # A plateau lasts through the end of the observation and stays within
        # tolerance of both tail levels for at least stable_s.
        plateau = len(levels)
        for j in range(len(levels) - 1, first - 1, -1):
            if any(abs(a - b) > threshold for a, b in zip(levels[j], final)):
                break
            plateau = j
        if plateau < len(levels) and times[end_index - 1] - times[start_index + plateau] >= stable_s:
            settled_ms = round((times[start_index + plateau] - trigger.time_s) * 1000, 3)
            result.update(settled_ms=settled_ms, status="settled")
    return results


def _sample_rects(roi: tuple[int, int, int, int], rotation: int) -> list[tuple[int, int, int, int]]:
    x, y, width, height = roi
    rects = []
    for cx, cy in PATCH_CENTERS:
        if rotation == 180:
            cx, cy = PANEL_WIDTH - cx, PANEL_HEIGHT - cy
        x0 = x + round((cx - 8) * width / PANEL_WIDTH)
        x1 = x + round((cx + 8) * width / PANEL_WIDTH)
        y0 = y + round((cy - 6) * height / PANEL_HEIGHT)
        y1 = y + round((cy + 6) * height / PANEL_HEIGHT)
        if x1 <= x0 or y1 <= y0:
            raise ValueError("panel ROI is too small for the chart patches")
        rects.append((x0, y0, x1, y1))
    return rects


def read_video(video: Path, roi: tuple[int, int, int, int], rotation: int) -> Iterator[FrameSample]:
    try:
        import cv2
    except ImportError as exc:
        raise ValueError("reading video requires OpenCV (pip install opencv-python)") from exc
    x, y, width, height = roi
    if min(x, y) < 0 or min(width, height) <= 0:
        raise ValueError("ROI must have nonnegative origin and positive dimensions")
    rects = _sample_rects(roi, rotation)
    capture = cv2.VideoCapture(str(video))
    try:
        if not capture.isOpened():
            raise ValueError(f"could not open video {video}")
        while True:
            okay, frame = capture.read()
            if not okay:
                break
            time_s = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if x + width > frame.shape[1] or y + height > frame.shape[0]:
                raise ValueError("panel ROI extends outside the video frame")
            values = []
            for x0, y0, x1, y1 in rects:
                patch = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
                values.append(float(patch.mean()))
            yield FrameSample(time_s, *values)
    finally:
        capture.release()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("triggers", type=Path, help="JSON manifest, or a serial log with --anchors")
    parser.add_argument("--anchors", type=Path, help="JSON list of paired chip_us and video_s times")
    parser.add_argument("--until-s", type=float, help="Stop the last aligned trigger before cleanup")
    parser.add_argument("--roi", required=True, nargs=4, type=int, metavar=("X", "Y", "W", "H"))
    parser.add_argument("--rotate", choices=(0, 180), type=int, default=0)
    parser.add_argument("--threshold", type=float, default=0.05, help="Minimum normalized visible change")
    parser.add_argument("--stable-s", type=float, default=0.12, help="Minimum duration of a final plateau")
    parser.add_argument("--output", type=Path, help="JSON destination (stdout by default)")
    args = parser.parse_args()
    if args.until_s is not None and args.anchors is None:
        parser.error("--until-s requires --anchors (use until_s in a JSON trigger manifest)")
    try:
        triggers = (read_aligned_triggers(args.triggers, args.anchors, args.until_s)
                    if args.anchors is not None else read_triggers(args.triggers))
        results = analyze(read_video(args.video, tuple(args.roi), args.rotate), triggers,
                          threshold=args.threshold, stable_s=args.stable_s)
        report = json.dumps({"timebase": "video_frames", "roi": args.roi, "rotation": args.rotate,
                             "threshold": args.threshold, "stable_s": args.stable_s,
                             "events": results}, indent=2, ensure_ascii=False) + "\n"
        if args.output is None:
            print(report, end="")
        else:
            args.output.write_text(report, encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
