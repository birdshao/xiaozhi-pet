import json

import pytest

from tools.epd_optical_bench import (
    FrameSample, Trigger, _sample_rects, analyze, read_aligned_triggers, read_triggers,
)


def frames(targets):
    for index, (left, right) in enumerate(targets):
        # Model exposure and ambient variation shared by each patch.
        black_ref = 20 + 15 * (index % 3)
        span = 140 - 10 * (index % 4)
        yield FrameSample(index / 20, black_ref + span, black_ref,
                          black_ref + left * span, black_ref + right * span)


def test_reciprocal_measurement_handles_light_changes_and_video_times():
    targets = [(0.0, 1.0)] * 12
    targets += [(0.25, 0.75), (0.55, 0.40)] + [(0.85, 0.12)] * 7
    targets += [(0.78, 0.22), (0.42, 0.57)] + [(0.13, 0.91)] * 7
    report = analyze(frames(targets), [Trigger(0.5, "b"), Trigger(1.0, "a")])
    assert [r["status"] for r in report] == ["settled", "settled"]
    assert [r["final_polarity"] for r in report] == ["expected", "expected"]
    assert [r["first_visible_ms"] for r in report] == [100, 50]
    assert [r["settled_ms"] for r in report] == [200, 150]
    assert report[0]["final_contrast_ratio"] == pytest.approx(0.73)
    assert report[0]["residual_white"] == pytest.approx(0.15)
    assert report[1]["final_black_level"] == pytest.approx(0.13)
    assert report[1]["final_white_level"] == pytest.approx(0.91)


def test_isolated_flash_is_no_change_and_missing_settle_stays_explicit():
    targets = [(0.0, 1.0)] * 15
    targets[11] = (0.5, 0.5)
    report, = analyze(frames(targets), [Trigger(0.5, "b")])
    assert report["status"] == "no_change"
    assert report["first_visible_ms"] is None and report["settled_ms"] is None
    assert report["final_contrast_ratio"] == -1
    assert report["final_polarity"] == "reversed"

    targets = [(0.0, 1.0)] * 11 + [(0.2, 0.8), (0.4, 0.6), (0.6, 0.4), (0.8, 0.2)]
    report, = analyze(frames(targets), [Trigger(0.5, "b")])
    assert report["status"] == "unsettled"
    assert report["first_visible_ms"] == 50 and report["settled_ms"] is None


def test_observation_end_excludes_cleanup_and_checks_missing_references():
    targets = [(0, 1)] * 10 + [(1, 0)] * 8 + [(0, 1)] * 9
    report, = analyze(frames(targets), [Trigger(0.5, "b", until_s=0.9)])
    assert report["status"] == "settled"
    assert report["settled_ms"] == 0
    assert report["final_contrast_ratio"] == 1
    assert report["residual_white"] == 0

    data = list(frames(targets))
    data[11] = FrameSample(data[11].time_s, 43, 40, 42, 40)
    report, = analyze(data, [Trigger(0.5, "b", until_s=0.9)])
    assert report["status"] == "invalid_references"
    assert report["first_visible_ms"] is None


def test_video_timestamps_manifest_and_roi(tmp_path):
    path = tmp_path / "bench.json"
    path.write_text(json.dumps([{"time_s": 0.5, "after": "b", "label": "trial"}]), encoding="utf-8")
    assert read_triggers(path) == [Trigger(0.5, "b", label="trial")]

    samples = list(frames([(0, 1)] * 15))
    with pytest.raises(ValueError, match="strictly increasing nonnegative frame timestamps"):
        analyze(samples + samples[:1], [Trigger(0.5, "b")])
    with pytest.raises(ValueError, match="until_s"):
        analyze(samples, [Trigger(0.3, "b", until_s=0.55), Trigger(0.5, "a")])
    with pytest.raises(ValueError, match="strictly increasing"):
        analyze(samples, [Trigger(0.5, "a"), Trigger(0.3, "b")])
    report, = analyze(samples, [Trigger(0.01, "b")])
    assert report["status"] == "insufficient_frames"

    assert _sample_rects((10, 20, 400, 240), 0) == [
        (190, 111, 198, 117), (222, 111, 230, 117),
        (190, 139, 198, 145), (222, 139, 230, 145),
    ]
    assert _sample_rects((10, 20, 400, 240), 180) == [
        (222, 163, 230, 169), (190, 163, 198, 169),
        (222, 135, 230, 141), (190, 135, 198, 141),
    ]


def test_align_board_triggers_to_video(tmp_path):
    anchors = tmp_path / "anchors.json"
    anchors.write_text(json.dumps([
        {"chip_us": 18_000_000, "video_s": 0.25},
        {"chip_us": 20_000_000, "video_s": 2.26},
        {"chip_us": 22_000_000, "video_s": 4.25},
    ]), encoding="utf-8")
    log = tmp_path / "serial.txt"
    log.write_text(
        "I (91000) Board: PET_EPD_BENCH_TRIGGER profile=factory step=1 after=b t_us=18500000\n"
        "other serial text\n"
        "I (712000) Board: PET_EPD_BENCH_TRIGGER t_us=19250000 after=a profile=short\n",
        encoding="utf-8",
    )
    assert read_aligned_triggers(log, anchors, until_s=1.8) == [
        Trigger(0.75, "b", label="factory"),
        Trigger(1.5, "a", until_s=1.8, label="short"),
    ]


@pytest.mark.parametrize(("rows", "error"), [
    ([(1_000_000, 0)], "at least two"),
    ([(1_000_000, 0), (1_000_000, 2)], "strictly increasing"),
    ([(1_000_000, 0), (3_000_000, 0)], "strictly increasing"),
    ([(1_000_000, 0), (2_000_000, 0.4), (3_000_000, 2)], "interior clock anchor"),
    ([(1_000_000, 0), (3_000_000, 1)], "real-time video"),
    ([(True, 0), (3_000_000, 2)], "signed 64-bit"),
    ([(1_000_000, 0), (3_000_000, float("inf"))], "finite and nonnegative"),
])
def test_reject_invalid_clock_anchors(tmp_path, rows, error):
    anchors = tmp_path / "anchors.json"
    anchors.write_text(json.dumps([{"chip_us": chip, "video_s": video} for chip, video in rows]),
                       encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        read_aligned_triggers(tmp_path / "serial.txt", anchors)


@pytest.mark.parametrize(("lines", "error"), [
    (["profile=factory after=b t_us=999999"], "outside clock anchors"),
    (["profile=factory after=b t_us=4000001"], "outside clock anchors"),
    (["profile=factory after=b t_us=2500000.5"], "malformed"),
    (["profile=factory after=c t_us=2500000"], "malformed"),
    (["profile=factory after=b t_us=2500000 t_us=2600000"], "malformed"),
    (["profile=factory after=b t_us=2500000", "profile=short after=a t_us=2000000"], "strictly increasing"),
    ([], "does not contain board triggers"),
])
def test_reject_invalid_board_triggers(tmp_path, lines, error):
    log = tmp_path / "serial.txt"
    log.write_text("".join(f"PET_EPD_BENCH_TRIGGER {line}\n" for line in lines), encoding="utf-8")
    anchors = tmp_path / "anchors.json"
    anchors.write_text('[{"chip_us":1000000,"video_s":0},{"chip_us":4000000,"video_s":3}]',
                       encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        read_aligned_triggers(log, anchors)
