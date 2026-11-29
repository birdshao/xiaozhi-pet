import json

import cv2
import numpy as np
import pytest

from tools.epd_matrix_optical import compare_static, detect_panel, parse_events, references, warp_panel
from tools import epd_matrix_optical


def test_static_fading_uses_the_original_reference_span_and_keeps_raw_white_drift():
    before = {"white_luma": 190.0, "black_luma": 30.0, "contrast_luma": 160.0}
    after = {"white_luma": 180.0, "black_luma": 70.0, "contrast_luma": 110.0}
    result = compare_static(before, after)
    assert result["contrast_retention"] == pytest.approx(110 / 160)
    assert result["black_luma_drift"] == 40
    assert result["white_luma_drift"] == -10
    assert result["black_drift_fraction_of_baseline"] == 0.25


def test_detector_finds_the_enclosed_active_area_and_rejects_unframed_images():
    frame = np.full((700, 1000, 3), 60, np.uint8)
    cv2.rectangle(frame, (80, 90), (920, 610), (150, 145, 65), -1)
    cv2.rectangle(frame, (100, 110), (900, 590), (170, 170, 170), -1)
    quad = detect_panel(frame)
    assert np.max(np.abs(quad - np.float32([[100, 110], [900, 110], [900, 590], [100, 590]]))) < 4
    panel = warp_panel(frame, quad)
    assert panel.shape == (480, 800, 3)
    with pytest.raises(ValueError, match="panel"):
        detect_panel(np.full_like(frame, 170))


def test_chart_gate_rejects_full_refresh_inversion_and_home_without_reference_patches():
    panel = np.full((480, 800, 3), 175, np.uint8)
    cv2.rectangle(panel, (200, 45), (580, 70), (35, 35, 35), -1)
    assert not references(panel)["chart_valid"]
    cv2.rectangle(panel, (416, 176), (447, 199), (35, 35, 35), -1)
    assert references(panel)["chart_valid"]
    assert not references(255 - panel)["chart_valid"]


def test_both_black_guard_strokes_are_not_reported_as_a_black_white_contrast_pair():
    panel = np.full((480, 800, 3), 175, np.uint8)
    guards = epd_matrix_optical.region_metrics(panel, 13, 140)["guards"]
    assert guards["status"] == "resolution_limited"
    assert guards["left_guard_luma"] == guards["right_guard_luma"] == 175
    assert "expected_white_luma" not in guards
    assert "polarity" not in guards


def test_accumulation_events_preserve_one_fresh_baseline_and_all_bursts():
    events = [
        {"run": "matrix", "host_unix": 10,
         "line": "I (100) Test: PET_EPD_MATRIX_LABEL cycle=1 case=17 burst=1 ok=1"},
        {"run": "matrix", "host_unix": 14,
         "line": "I (200) Test: PET_EPD_MATRIX_OFF cycle=1 case=17 burst=1 ok=1 frames=8"},
        {"run": "matrix", "host_unix": 17,
         "line": "I (300) Test: PET_EPD_MATRIX_OFF cycle=1 case=17 burst=2 ok=1 frames=8"},
        {"run": "matrix", "host_unix": 39,
         "line": "I (400) Test: PET_EPD_MATRIX_OFF cycle=1 case=17 burst=8 ok=1 frames=8"},
    ]
    rows = parse_events(events)
    assert [row["burst"] for row in rows] == [1, 2, 8]
    assert rows[0]["label"] == 10
    assert "label" not in rows[-1]
    assert rows[-1]["off"] == 39


def test_accumulation_only_final_burst_has_a_stable_post_window(tmp_path, monkeypatch):
    calls = []
    panel = np.full((480, 800, 3), 175, np.uint8)
    cv2.rectangle(panel, (200, 45), (580, 70), (35, 35, 35), -1)
    cv2.rectangle(panel, (416, 176), (447, 199), (35, 35, 35), -1)

    class Capture:
        def release(self):
            pass

    class FakeVideo:
        def __init__(self, path, start, delay):
            self.path, self.start, self.delay = path, start, delay
            self.fps, self.duration, self.capture = 60, 50, Capture()

        def window(self, host, start, end):
            calls.append((host, start, end))
            measure = references(panel)
            measure.update(temporal_black_range=0, temporal_white_range=0)
            return panel, measure

    monkeypatch.setattr(epd_matrix_optical, "Video", FakeVideo)
    events = [{"run": "matrix", "host_unix": 10,
               "line": "PET_EPD_MATRIX_LABEL cycle=1 case=17 burst=1 ok=1"}]
    events += [{"run": "matrix", "host_unix": 14 + burst,
                "line": f"PET_EPD_MATRIX_OFF cycle=1 case=17 burst={burst} ok=1 frames=8"}
               for burst in range(1, 9)]
    timing = tmp_path / "timing.json"
    timing.write_text(json.dumps({"clips": [{"label": "matrix-pass-1", "host_start": 0, "host_stop": 50}],
                                 "events": events}), encoding="utf-8")
    report = epd_matrix_optical.analyze_manifest(timing, {"matrix-pass-1": tmp_path / "native.mp4"},
                                               tmp_path / "report")
    assert calls == [(10, 0.5, 1.5), (22, 0.2, 0.7)]
    assert report["timing"]["uncertainty_s"] == 0.9
    assert len(report["measurements"]) == 8
    assert all(row["status"] == "inconclusive" and row["static_reference"] is None
               and "50 ms" in row["reason"] for row in report["measurements"][:7])
    assert report["measurements"][-1]["status"] == "measured"
    assert report["measurements"][-1]["static_reference"]["contrast_retention"] == 1
    assert report["accumulation_trends"][0]["bursts"][0]["reason"]


def test_motion_window_includes_camera_start_uncertainty_and_skips_accumulation():
    panel = np.full((480, 800, 3), 175, np.uint8)
    cv2.rectangle(panel, (200, 45), (580, 70), (35, 35, 35), -1)
    cv2.rectangle(panel, (416, 176), (447, 199), (35, 35, 35), -1)
    sampled = []

    class MotionVideo:
        fps, duration = 60, 20

        def host_time(self, timestamp):
            return timestamp

        def at(self, seconds):
            sampled.append(seconds)
            return panel

    row = {"frames": [{"host_unix": 5}, {"host_unix": 5.8}]}
    result = epd_matrix_optical.observed_switches(MotionVideo(), row, 5, 140)
    assert min(sampled) == pytest.approx(4.1)
    assert max(sampled) == pytest.approx(6.7)
    assert len(sampled) <= 240
    assert "uncertainty" in result["note"]
    sampled.clear()
    assert epd_matrix_optical.observed_switches(MotionVideo(), row, 17, 140)["status"] == "not_applicable"
    assert not sampled
    for accum_case in (21, 22, 23):
        assert epd_matrix_optical.observed_switches(MotionVideo(), row, accum_case, 140)["status"] == "not_applicable"
    assert not sampled
    for cand_case in (18, 19, 20):
        assert epd_matrix_optical.observed_switches(MotionVideo(), row, cand_case, 140)["status"] == "observed"


def test_round2_accumulation_curve_candidates_and_midscan_abort_optical(tmp_path, monkeypatch):
    panel = np.full((480, 800, 3), 175, np.uint8)
    cv2.rectangle(panel, (200, 45), (580, 70), (35, 35, 35), -1)
    cv2.rectangle(panel, (416, 176), (447, 199), (35, 35, 35), -1)
    # Paint dark new-written patch at (368, 244) for Pair candidates.
    cv2.rectangle(panel, (352, 232), (383, 255), (55, 55, 55), -1)

    class Capture:
        def release(self):
            pass

    class FakeVideo:
        def __init__(self, path, start, delay):
            self.path, self.start, self.delay = path, start, delay
            self.fps, self.duration, self.capture = 60, 180, Capture()

        def host_time(self, timestamp):
            return timestamp

        def at(self, seconds):
            return panel

        def window(self, host, start, end):
            measure = references(panel)
            measure.update(temporal_black_range=0, temporal_white_range=0)
            return panel, measure

    monkeypatch.setattr(epd_matrix_optical, "Video", FakeVideo)
    events = []
    t = 5.0
    # Dynamic blackness candidates 7, 18, 19, 20 and baseline 8-frame FourState (case 8).
    for case_id in (7, 8, 18, 19, 20):
        events.append({"run": "matrix", "host_unix": t,
                       "line": f"PET_EPD_MATRIX_LABEL cycle=1 case={case_id} burst=1 ok=1"})
        events.append({"run": "matrix", "host_unix": t + 3.1,
                       "line": f"PET_EPD_MATRIX_FRAME cycle=1 case={case_id} burst=1 step=1 after=b t_us=100000"})
        events.append({"run": "matrix", "host_unix": t + 4.0,
                       "line": f"PET_EPD_MATRIX_OFF cycle=1 case={case_id} burst=1 ok=1 frames=8"})
        t += 7.0
    # Accumulation cases: 21 (2 bursts=16f), 22 (4 bursts=32f), 23 (6 bursts=48f), 17 (8 bursts=64f).
    for case_id, bursts in ((21, 2), (22, 4), (23, 6), (17, 8)):
        events.append({"run": "matrix", "host_unix": t,
                       "line": f"PET_EPD_MATRIX_LABEL cycle=1 case={case_id} burst=1 ok=1"})
        for burst in range(1, bursts + 1):
            events.append({"run": "matrix", "host_unix": t + 3.0 + burst,
                           "line": f"PET_EPD_MATRIX_OFF cycle=1 case={case_id} burst={burst} ok=1 frames=8"})
        t += 15.0
    # Separate mid-scan aborted run (stopped after 4 of 8 frames): must remain inconclusive.
    events.extend([
        {"run": "midscan-exit", "host_unix": t,
         "line": "PET_EPD_MATRIX_LABEL cycle=1 case=5 burst=1 ok=1"},
        {"run": "midscan-exit", "host_unix": t + 3.5,
         "line": "PET_EPD_MATRIX_OFF cycle=1 case=5 burst=1 ok=1 frames=4"},
    ])
    timing = tmp_path / "timing.json"
    timing.write_text(json.dumps({
        "clips": [{"label": "matrix-pass-1", "host_start": 0, "host_stop": 180}],
        "events": events,
    }), encoding="utf-8")
    report = epd_matrix_optical.analyze_manifest(
        timing, {"matrix-pass-1": tmp_path / "native.mp4"}, tmp_path / "report"
    )
    assert set(report["coverage"]) == {str(c) for c in range(1, 24)}
    curve = report["accumulation_curve"][0]["endpoints"]
    assert [pt["frames"] for pt in curve] == [8, 16, 32, 48, 64]
    assert all(pt["status"] == "measured" and pt["contrast_retention"] == 1.0 for pt in curve)
    trends = {(item["case"], item["total_frames"]): item["bursts"]
              for item in report["accumulation_trends"]}
    assert sorted(trends) == [(17, 64), (21, 16), (22, 32), (23, 48)]
    for (_, total_frames), bursts in trends.items():
        assert len(bursts) == total_frames // 8
        assert all(b["status"] == "inconclusive" for b in bursts[:-1])
        assert bursts[-1]["status"] == "measured"
    cands = report["dynamic_black_candidates"][0]["candidates"]
    assert [c["case"] for c in cands] == [7, 18, 19, 20]
    assert all(c["pair_contrast_fraction_of_pre_reference"] == pytest.approx(120 / 140) for c in cands)
    aborted = [m for m in report["measurements"] if m["run"] == "midscan-exit"]
    assert len(aborted) == 1
    assert aborted[0]["status"] == "inconclusive"
    assert "aborted mid-scan after 4 of 8 frames" in aborted[0]["reason"]
