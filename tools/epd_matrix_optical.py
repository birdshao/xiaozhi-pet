"""Offline optical measurements for native camera videos of the SSD1677 matrix.

python -m tools.epd_matrix_optical --timing camera-matrix-timing.json
    --video matrix-pass-1=first.mp4 --video matrix-pass-2=second.mp4 --output report

Host timestamps include camera-button and serial-delivery uncertainty. This tool
measures stable pre/post windows and observed changes, never optical settling time.
Raw camera luma is retained. Camera exposure and illumination can affect it.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

import cv2
import numpy as np


WIDTH, HEIGHT = 800, 480
FIXED_WHITE = (368, 188)
FIXED_BLACK = (432, 188)
MIN_CONTRAST = 18.0
ACCUMULATION_BURSTS = {17: 8, 21: 2, 22: 4, 23: 6}
ACCUMULATION_CURVE_POINTS = ((8, 1, 8), (21, 2, 16), (22, 4, 32), (23, 6, 48), (17, 8, 64))
DYNAMIC_BLACK_CASES = (7, 18, 19, 20)


def ordered_quad(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float32).reshape(4, 2)
    return np.array([points[np.argmin(points.sum(axis=1))],
                     points[np.argmax(points[:, 0] - points[:, 1])],
                     points[np.argmax(points.sum(axis=1))],
                     points[np.argmin(points[:, 0] - points[:, 1])]], dtype=np.float32)


def detect_panel(frame: np.ndarray) -> np.ndarray:
    """Find the large quadrilateral hole enclosed by the cyan printed frame."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([75, 55, 30]), np.array([115, 255, 255]))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        raise ValueError("cyan panel frame was not found")
    candidates = []
    image_area = frame.shape[0] * frame.shape[1]
    for index, contour in enumerate(contours):
        if hierarchy[0, index, 3] < 0:
            continue
        area = cv2.contourArea(contour)
        if not 0.035 * image_area < area < 0.7 * image_area:
            continue
        polygon = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        quad = ordered_quad(polygon)
        top = np.linalg.norm(quad[1] - quad[0])
        bottom = np.linalg.norm(quad[2] - quad[3])
        left = np.linalg.norm(quad[3] - quad[0])
        right = np.linalg.norm(quad[2] - quad[1])
        if not 1.1 < (top + bottom) / (left + right) < 2.8:
            continue
        candidates.append((area, quad))
    if not candidates:
        raise ValueError("enclosed panel quadrilateral was not found")
    return max(candidates, key=lambda item: item[0])[1]


def warp_panel(frame: np.ndarray, quad: np.ndarray) -> np.ndarray:
    target = np.float32([[0, 0], [WIDTH - 1, 0], [WIDTH - 1, HEIGHT - 1], [0, HEIGHT - 1]])
    transform = cv2.getPerspectiveTransform(ordered_quad(quad), target)
    return cv2.warpPerspective(frame, transform, (WIDTH, HEIGHT))


def patch_luma(gray: np.ndarray, center: tuple[int, int], radius: int = 4) -> float:
    x, y = center
    return float(np.median(gray[max(0, y - radius):min(HEIGHT, y + radius + 1),
                                max(0, x - radius):min(WIDTH, x + radius + 1)]))


def references(panel: np.ndarray) -> dict:
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
    white, black = patch_luma(gray, FIXED_WHITE), patch_luma(gray, FIXED_BLACK)
    title_ink = float(np.mean(gray[35:92, 140:660] < white - 25))
    background = float(np.median(gray[153:170, 350:460]))
    return {"white_luma": white, "black_luma": black, "contrast_luma": white - black,
            "background_luma": background, "title_dark_fraction": title_ink,
            "chart_valid": bool(white - black >= MIN_CONTRAST and 0.004 < title_ink < 0.75
                                and background - black >= MIN_CONTRAST)}


def compare_static(before: dict, after: dict) -> dict:
    """Use the unchanged baseline span, retaining all raw changes in camera luma."""
    span = before["contrast_luma"]
    return {"before": before, "after": after,
            "contrast_retention": after["contrast_luma"] / span if span >= MIN_CONTRAST else None,
            "black_luma_drift": after["black_luma"] - before["black_luma"],
            "white_luma_drift": after["white_luma"] - before["white_luma"],
            "black_drift_fraction_of_baseline": (after["black_luma"] - before["black_luma"]) / span
            if span >= MIN_CONTRAST else None}


def sample_regions(case: int) -> list[tuple[str, tuple[int, int], tuple[int, int]]]:
    if case in (3, 4, 8, *ACCUMULATION_BURSTS):
        return [("outer_cells", (364, 244), (436, 244)),
                ("unchanged_cells", (388, 244), (412, 244))]
    corners = {"top_left": (0, 0), "top_right": (704, 0),
               "bottom_left": (0, 456), "bottom_right": (704, 456)}
    if case in (9, 10, 11, 12, 16):
        names = list(corners) if case == 16 else [list(corners)[case - 9]]
        return [(name, (corners[name][0] + 16, corners[name][1] + 12),
                 (corners[name][0] + 80, corners[name][1] + 12)) for name in names]
    if case == 13:
        return [("unaligned", (370, 244), (428, 244)),
                ("guards", (355, 244), (444, 244))]
    if case in (14, 15):
        return []
    return [("pair", (368, 244), (432, 244))]


def region_metrics(panel: np.ndarray, case: int, baseline_span: float) -> dict:
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
    values = {}
    for name, black, white in sample_regions(case):
        radius = 1 if name == "guards" else 4
        dark, bright = patch_luma(gray, black, radius), patch_luma(gray, white, radius)
        if name == "guards":
            values[name] = {"left_guard_luma": dark, "right_guard_luma": bright,
                            "status": "resolution_limited",
                            "note": "both guards are black; 7/8-pixel strokes require tighter registration and focus"}
            continue
        contrast = bright - dark
        values[name] = {"expected_black_luma": dark, "expected_white_luma": bright,
                        "signed_contrast_luma": contrast,
                        "contrast_fraction_of_pre_reference": contrast / baseline_span,
                        "polarity": "expected" if contrast > 0.15 * baseline_span else
                        "reversed" if contrast < -0.15 * baseline_span else "unresolved"}
    if case in (14, 15):
        roi = gray[234:254, 354:446].astype(float)
        yy, xx = np.indices(roi.shape)
        mask = ((xx + 2) // 4 + (yy + 2) // 4) % 2 == 0 if case == 14 else (xx + 2) % 2 == 0
        black, white = float(np.mean(roi[mask])), float(np.mean(roi[~mask]))
        values["pixel_pattern"] = {"expected_black_luma": black, "expected_white_luma": white,
                                   "signed_modulation_luma": white - black,
                                   "status": "resolution_limited",
                                   "note": "perspective resampling and camera blur prevent a pixel accuracy claim"}
    return values


class Video:
    def __init__(self, path: Path, start: float, delay: float):
        self.path = path
        self.capture = cv2.VideoCapture(str(path))
        if not self.capture.isOpened():
            raise ValueError(f"cannot open video {path}")
        self.fps = self.capture.get(cv2.CAP_PROP_FPS)
        self.frames = int(self.capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.fps <= 0 or self.frames < 3:
            raise ValueError("video has too few frames or an invalid frame rate")
        self.duration = self.frames / self.fps
        self.start, self.delay = start, delay
        self.quad = None

    def at(self, seconds: float, redetect: bool = False) -> np.ndarray:
        if not 0 <= seconds < self.duration:
            raise ValueError("measurement window falls outside the native video")
        self.capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
        okay, frame = self.capture.read()
        if not okay:
            raise ValueError(f"cannot decode video frame at {seconds:.3f} s")
        if redetect or self.quad is None:
            self.quad = detect_panel(frame)
        return warp_panel(frame, self.quad)

    def host_time(self, host_unix: float) -> float:
        return host_unix - self.start - self.delay

    def window(self, host_unix: float, start: float, end: float) -> tuple[np.ndarray, dict]:
        times = np.linspace(self.host_time(host_unix) + start, self.host_time(host_unix) + end, 7)
        frames, measures, accepted_times = [], [], []
        # Register the cyan frame again at every stable window to accommodate camera drift.
        for index, seconds in enumerate(times):
            panel = self.at(float(seconds), redetect=index == 0)
            measure = references(panel)
            if measure["chart_valid"]:
                frames.append(panel)
                measures.append(measure)
                accepted_times.append(float(seconds))
        if len(frames) < 3:
            raise ValueError("fewer than three stable chart frames; home, inversion or full-refresh phase possible")
        panel = np.median(np.stack(frames), axis=0).astype(np.uint8)
        measure = references(panel)
        measure.update({"accepted_frames": len(frames), "requested_frames": len(times),
                        "video_times_s": accepted_times,
                        "temporal_black_range": float(np.ptp([row["black_luma"] for row in measures])),
                        "temporal_white_range": float(np.ptp([row["white_luma"] for row in measures]))})
        return panel, measure


def parse_events(events: list[dict]) -> list[dict]:
    groups = {}
    for event in events:
        line = event.get("line", "")
        marker = re.search(r"PET_EPD_MATRIX_(LABEL|OFF|FRAME)\b", line)
        if not marker:
            continue
        fields = dict(re.findall(r"(\w+)=([^\s]+)", line[marker.end():]))
        try:
            key = (event["run"], *(int(fields[name]) for name in ("cycle", "case", "burst")))
            host = float(event["host_unix"])
        except (KeyError, ValueError, TypeError):
            continue
        row = groups.setdefault(key, {"run": key[0], "cycle": key[1], "case": key[2],
                                      "burst": key[3], "frames": []})
        if marker[1] == "FRAME":
            row["frames"].append({"host_unix": host, "after": fields.get("after"),
                                  "step": fields.get("step")})
        else:
            row[marker[1].lower()] = host
            if marker[1] == "OFF" and "frames" in fields:
                try:
                    row["off_frames"] = int(fields["frames"])
                except ValueError:
                    pass
    return list(groups.values())


def annotate(panel: np.ndarray, case: int, title: str, measurements: dict) -> np.ndarray:
    output = panel.copy()
    for point, text, color in ((FIXED_WHITE, "fixed white", (0, 100, 0)),
                               (FIXED_BLACK, "fixed black", (0, 0, 220))):
        x, y = point
        cv2.rectangle(output, (x - 6, y - 6), (x + 6, y + 6), color, 1)
        cv2.putText(output, text, (x - 38, y - 11), cv2.FONT_HERSHEY_SIMPLEX, 0.35, color, 1)
    for name, dark, bright in sample_regions(case):
        for x, y in (dark, bright):
            cv2.rectangle(output, (x - 5, y - 5), (x + 5, y + 5), (200, 40, 150), 1)
    header = np.full((48, WIDTH, 3), 248, np.uint8)
    cv2.putText(header, title, (12, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (20, 20, 20), 1)
    text = f"RAW white={measurements['white_luma']:.1f} black={measurements['black_luma']:.1f}"
    cv2.putText(header, text, (12, 39), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (20, 20, 20), 1)
    return np.vstack([header, output])


def observed_switches(video: Video, row: dict, case: int, span: float) -> dict:
    pairs = [region for region in sample_regions(case) if region[0] not in ("guards", "unchanged_cells")]
    if not row["frames"] or not pairs or case in (3, 4, *ACCUMULATION_BURSTS):
        return {"status": "not_applicable"}
    first = video.host_time(row["frames"][0]["host_unix"]) - 0.9
    last = video.host_time(row["frames"][-1]["host_unix"]) + 0.9
    observations = {name: [] for name, _, _ in pairs}
    # Include quiet margins to tolerate camera/host alignment uncertainty.
    count = min(240, max(3, int((last - first) * video.fps)))
    for seconds in np.linspace(max(0.0, first), min(video.duration - 1 / video.fps, last), count):
        panel = video.at(float(seconds))
        if not references(panel)["chart_valid"]:
            continue
        gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
        for name, dark, bright in pairs:
            observations[name].append(patch_luma(gray, bright) - patch_luma(gray, dark))
    result = {}
    for name, contrasts in observations.items():
        signs = [1 if value > span * 0.15 else -1 if value < -span * 0.15 else 0 for value in contrasts]
        nonzero = [sign for sign in signs if sign]
        changes = sum(left != right for left, right in zip(nonzero, nonzero[1:]))
        result[name] = {"native_samples": len(contrasts),
                        "signed_contrast_min": min(contrasts) if contrasts else None,
                        "signed_contrast_max": max(contrasts) if contrasts else None,
                        "both_polarities_observed": 1 in signs and -1 in signs,
                        "observed_sign_changes": changes}
    return {"status": "observed", "regions": result, "expanded_video_window_s": [first, last],
            "note": "expanded window tolerates start alignment uncertainty; sampled sign changes do not prove exact frame count or sub-100-ms optical settling"}


def analyze_manifest(timing_path: Path, videos: dict[str, Path], output: Path,
                     start_delay_s: float = 0.15, timing_uncertainty_s: float = 0.9) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    timing = json.loads(timing_path.read_text(encoding="utf-8-sig"))
    clips = {clip["label"]: clip for clip in timing["clips"]}
    groups = parse_events(timing["events"])
    results = []
    opened = {}
    try:
        for label, path in videos.items():
            if label not in clips:
                raise ValueError(f"no timing metadata for clip {label}")
            opened[label] = Video(Path(path), clips[label]["host_start"], start_delay_s)
        for row in groups:
            if "off" not in row:
                results.append({**{name: row[name] for name in ("run", "cycle", "case", "burst")},
                                "status": "inconclusive", "reason": "matrix OFF marker is missing; case incomplete"})
                continue
            if row["case"] != 1 and row.get("off_frames", 8) < 8:
                results.append({**{name: row[name] for name in ("run", "cycle", "case", "burst")},
                                "status": "inconclusive",
                                "reason": f"case aborted mid-scan after {row['off_frames']} of 8 frames",
                                "static_reference": None})
                continue
            final_burst = ACCUMULATION_BURSTS.get(row["case"])
            if final_burst is not None and row["burst"] < final_burst:
                results.append({**{name: row[name] for name in ("run", "cycle", "case", "burst")},
                                "status": "inconclusive",
                                "reason": "only 50 ms between accumulation bursts; stable post-OFF window overlaps the next burst",
                                "static_reference": None})
                continue
            baseline = next((item for item in groups if item["run"] == row["run"]
                             and item["cycle"] == row["cycle"] and item["case"] == row["case"]
                             and item["burst"] == 1 and "label" in item), None)
            record = {name: row[name] for name in ("run", "cycle", "case", "burst")}
            record["status"] = "inconclusive"
            try:
                if baseline is None:
                    raise ValueError("fresh full-refresh baseline LABEL is missing")
                label = next((label for label, clip in clips.items() if label in opened
                              and clip["host_start"] <= baseline["label"]
                              and row["off"] + 0.7 <= clip.get("host_stop", float("inf"))), None)
                if label is None:
                    raise ValueError("one mapped clip does not cover both stable windows")
                video = opened[label]
                before_panel, before = video.window(baseline["label"], 0.5, 1.5)
                after_panel, after = video.window(row["off"], 0.2, 0.7)
                static = compare_static(before, after)
                record.update({"clip": label, "static_reference": static,
                               "timing_alignment": "host_timestamp_estimate",
                               "before_regions": region_metrics(before_panel, row["case"], before["contrast_luma"]),
                               "after_regions": region_metrics(after_panel, row["case"], before["contrast_luma"]),
                               "switching": observed_switches(video, row, row["case"], before["contrast_luma"])})
                if max(before["temporal_black_range"], after["temporal_black_range"],
                       before["temporal_white_range"], after["temporal_white_range"]) > 12:
                    record["reason"] = "camera luma is unstable inside a requested stable window"
                else:
                    record["status"] = "measured"
                if row["case"] in (14, 15):
                    record["pattern_status"] = "resolution_limited"
                filename = f"{label}-case-{row['case']:02d}-burst-{row['burst']:02d}.jpg"
                contact = np.hstack([annotate(before_panel, row["case"], "BEFORE fixed F7 baseline", before),
                                     annotate(after_panel, row["case"], "AFTER burst and analog OFF", after)])
                cv2.imwrite(str(output / filename), contact)
                record["contact_image"] = str((output / filename).resolve())
            except (ValueError, cv2.error) as error:
                record["reason"] = str(error)
            results.append(record)
        coverage = {}
        max_case = 23 if any(row["case"] > 17 for row in groups) else 17
        for case in range(1, max_case + 1):
            measured = [row for row in results if row["case"] == case and row["status"] == "measured"]
            coverage[str(case)] = {"measured_passes": sorted(set(row["cycle"] for row in measured)),
                                   "two_passes_measured": len(set(row["cycle"] for row in measured)) >= 2}
        report = {"schema_version": 1, "timing": {"camera_start_delay_assumed_s": start_delay_s,
                  "uncertainty_s": timing_uncertainty_s, "pre_window_after_label_s": [0.5, 1.5],
                  "post_window_after_off_s": [0.2, 0.7],
                  "optical_settling_under_100ms": "not_established"},
                  "notes": ["Raw luma uses the camera grayscale scale 0..255.",
                            "Accumulation cases (21/22/23/17 = 16/32/48/64 frames) are measured at their final burst against each case's fresh baseline.",
                            "Intermediate accumulation OFF intervals are 50 ms; stable per-burst contrast retention is inconclusive.",
                            "Exposure, white balance, focus and illumination changes can confound physical fading.",
                            "Measured status establishes usable video samples, not a display quality acceptance."],
                  "videos": {label: {"path": str(video.path.resolve()), "fps": video.fps,
                             "duration_s": video.duration,
                             "host_button_span_s": clips[label].get("host_stop", video.start + video.duration) - video.start,
                             "host_span_minus_native_duration_s":
                             clips[label].get("host_stop", video.start + video.duration) - video.start - video.duration,
                             "timing_note": "duration difference includes both start and stop button latency"}
                             for label, video in opened.items()},
                  "coverage": coverage, "measurements": results}
        accum_cases = [case for case in (21, 22, 23, 17)
                       if any(row["case"] == case for row in results)]
        report["accumulation_trends"] = [{"cycle": cycle, "case": case,
            "total_frames": ACCUMULATION_BURSTS[case] * 8, "bursts": [
            {"burst": row["burst"], "status": row["status"],
             "reason": row.get("reason"), "static_reference": row.get("static_reference"),
             "after_regions": row.get("after_regions")}
            for row in results if row["case"] == case and row["cycle"] == cycle]}
            for cycle in sorted(set(row["cycle"] for row in results if row["case"] in ACCUMULATION_BURSTS))
            for case in accum_cases
            if any(row["case"] == case and row["cycle"] == cycle for row in results)]
        report["accumulation_curve"] = [{"cycle": cycle, "endpoints": [
            {"frames": frames, "case": case, "burst": burst, "status": match["status"],
             "contrast_retention": (match.get("static_reference") or {}).get("contrast_retention"),
             "after_regions": match.get("after_regions")}
            for case, burst, frames in ACCUMULATION_CURVE_POINTS
            for match in [next((row for row in results
                                if row["cycle"] == cycle and row["case"] == case and row["burst"] == burst), None)]
            if match is not None]}
            for cycle in sorted(set(row["cycle"] for row in results))]
        report["dynamic_black_candidates"] = [{"cycle": cycle, "candidates": [
            {"case": case, "status": match["status"],
             "static_contrast_retention": (match.get("static_reference") or {}).get("contrast_retention"),
             "pair_contrast_fraction_of_pre_reference":
             ((match.get("after_regions") or {}).get("pair") or {}).get("contrast_fraction_of_pre_reference")}
            for case in DYNAMIC_BLACK_CASES
            for match in [next((row for row in results
                                if row["cycle"] == cycle and row["case"] == case and row["burst"] == 1), None)]
            if match is not None]}
            for cycle in sorted(set(row["cycle"] for row in results
                                    if row["case"] in DYNAMIC_BLACK_CASES))]
        (output / "optical-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report
    finally:
        for video in opened.values():
            video.capture.release()


def calibrate(path: Path, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    video = Video(path, 0, 0)
    try:
        for seconds in np.linspace(0, min(video.duration - 1 / video.fps, 2.0), 9):
            panel = video.at(float(seconds), redetect=True)
            refs = references(panel)
            if refs["chart_valid"]:
                cv2.imwrite(str(output / "calibration-panel.jpg"), annotate(panel, 5, "CALIBRATION stable chart", refs))
                report = {"quad": video.quad.tolist(), "video_time_s": float(seconds),
                          "reference": refs, "camera_fps": video.fps,
                          "panel_pixels_per_native_pixel": WIDTH / float(np.linalg.norm(video.quad[1] - video.quad[0]))}
                (output / "calibration.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                return report
        raise ValueError("no stable chart references found in calibration frames")
    finally:
        video.capture.release()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timing", type=Path)
    parser.add_argument("--video", action="append", default=[], help="clip_label=local_native_video.mp4")
    parser.add_argument("--calibrate", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--start-delay-s", default=0.15, type=float)
    parser.add_argument("--timing-uncertainty-s", default=0.9, type=float)
    args = parser.parse_args()
    if args.calibrate:
        report = calibrate(args.calibrate, args.output)
    else:
        if not args.timing or not args.video:
            parser.error("--timing and at least one --video are required")
        videos = dict(item.split("=", 1) for item in args.video)
        report = analyze_manifest(args.timing, {label: Path(path) for label, path in videos.items()},
                                  args.output, args.start_delay_s, args.timing_uncertainty_s)
        report = {"measurements": len(report["measurements"]), "coverage": report["coverage"]}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
