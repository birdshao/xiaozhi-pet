import json

import pytest

from tools.epd_matrix_report import SEQUENCE, main, summarize


def matrix_log(cycles=2, limit=None, open_next=False):
    lines = ["PET_EPD_OTP_BENCH_RAM activation=f7 step=0 ok=1 matched=16 samples=16"]
    index = 0
    for cycle in range(1, cycles + 1):
        for case, burst in SEQUENCE:
            if limit is not None and index >= limit:
                if open_next:
                    lines.append(f"PET_EPD_MATRIX_CASE cycle={cycle} case={case} burst={burst} fresh={int(burst == 1)}")
                return "\n".join(lines) + "\n"
            lines.append(f"PET_EPD_MATRIX_CASE cycle={cycle} case={case} burst={burst} fresh={int(burst == 1)}")
            if burst == 1:
                lines.extend([
                    "PET_DIAG_EPD_PHASE path=window_base ok=1 x=0 y=0 w=800 h=480 bytes=96000",
                    "PET_EPD_OTP_BENCH_RAM activation=f7 step=0 ok=1 matched=32 samples=32",
                    f"PET_EPD_MATRIX_LABEL cycle={cycle} case={case} burst={burst} ok=1",
                ])
            period = 250000 if case == 16 else 100000
            for step in range(1, 1 if case == 1 else 9):
                if case == 2:
                    lines.append(f"PET_EPD_MATRIX_UNCHANGED cycle={cycle} step={step} ok=1 writes=0 activations=0")
                elif case in (3, 4):
                    lines.append(f"PET_EPD_FADE_SCAN_ONLY cycle={cycle} step={step} ok=1 us=70000")
                else:
                    x, y, width, height, payload = 352, 232, 96, 24, 864
                    if 9 <= case <= 12:
                        x = 704 if case in (10, 12) else 0
                        y = 456 if case in (11, 12) else 0
                    if case == 13:
                        width, payload = 88, 792
                    if case == 16:
                        x, y, width, height, payload = 0, 0, 800, 480, 144000
                    path = "window_full_partial" if case == 16 else "window"
                    lines.extend([
                        f"PET_DIAG_EPD_PHASE path={path} ok=1 x={x} y={y} w={width} h={height} bytes={payload} "
                        "compose_us=300 lock_us=1 prepare_us=1200 spi_us=1500 busy_us=70000",
                        f"PET_EPD_MATRIX_FRAME cycle={cycle} case={case} burst={burst} step={step} "
                        f"after={'b' if step % 2 else 'a'} t_us={(index+1)*10000000+step*period}",
                    ])
                lines.append(f"PET_EPD_OTP_BENCH_RAM activation=0c step={step} ok=1 matched=32 samples=32")
            if case >= 3:
                lines.append(f"PET_EPD_POWER_BENCH_BURST frames=8 period_us={period} dropped=0 max_late_us=9000")
            lines.append(f"PET_EPD_MATRIX_OFF cycle={cycle} case={case} burst={burst} ok=1 frames={0 if case == 1 else 8}")
            index += 1
    return "\n".join(lines) + "\n" + completion()


def completion():
    return ("PET_EPD_OTP_BENCH_RAM activation=f7 step=-1 ok=1 matched=32 samples=32\n"
            "PET_EPD_MATRIX_RESTORED ok=1\n"
            "PET_EPD_OTP_BENCH_DONE ok=1 restored=1\n"
            "PET_SELFTEST_DONE steps=2\n")


def exit_events():
    return ("PET_EPD_MATRIX_EXIT_KEY down=1\n"
            "PET_INPUT kind=DialLong repeat=0 pet=0\n"
            "PET_EPD_MATRIX_EXIT_KEY down=0\n"
            "PET_EPD_BENCH_STOP reason=dial\n")


def test_complete_matrix_counts_and_timings():
    report = summarize(matrix_log())
    assert report["pass"], report["errors"]
    assert report["coverage"]["started_groups"] == 48
    assert report["coverage"]["completed_groups"] == 48
    assert report["coverage"]["burst_groups"] == 44
    assert report["coverage"]["update_frames"] == 320
    assert report["coverage"]["unchanged_frames"] == 16
    assert report["coverage"]["unique_cases"] == list(range(1, 18))
    assert report["ram"] == {"checks": 404, "samples": 12912}
    assert report["timing"]["intervals"] == {"min_us": 100000, "median_us": 100000, "max_us": 250000}
    assert report["timing"]["total"]["max_us"] == 73001
    assert report["restored"] and report["selftest_done"]


@pytest.mark.parametrize("old,new,expected", [
    ("matched=32 samples=32", "matched=31 samples=32", "RAM probe"),
    ("matched=32 samples=32", "matched=16 samples=16", "expected samples=32"),
    ("dropped=0", "dropped=1", "expected dropped=0"),
    ("w=96 h=24", "w=88 h=24", "expected w=96"),
    ("bytes=792", "bytes=864", "expected bytes=792"),
    ("bytes=144000", "bytes=864", "expected bytes=144000"),
    ("writes=0 activations=0", "writes=1 activations=0", "expected writes=0"),
    ("busy_us=70000", "busy_us=100000", "frame budget"),
    ("max_late_us=9000", "max_late_us=100000", "frame budget"),
    ("case=9 burst=1 step=1 after=b", "case=9 burst=1 step=1 after=a", "expected after=b"),
    ("PET_EPD_MATRIX_RESTORED ok=1", "PET_EPD_MATRIX_RESTORED ok=0", "ok=0"),
    ("PET_SELFTEST_DONE steps=2", "PET_SELFTEST_ABORT reason=epd_bench", "firmware failure"),
])
def test_corrupt_matrix_evidence_is_rejected(old, new, expected):
    report = summarize(matrix_log().replace(old, new, 1))
    assert not report["pass"]
    assert any(expected in error for error in report["errors"])


def test_missing_case_and_missing_frame_are_rejected():
    lines = matrix_log().splitlines()
    missing = "\n".join(line for line in lines if not line.startswith("PET_EPD_MATRIX_CASE cycle=1 case=9 "))
    report = summarize(missing)
    assert not report["pass"]
    assert any("coverage" in error for error in report["errors"])
    missing = "\n".join(line for line in lines if not line.startswith("PET_EPD_MATRIX_FRAME cycle=1 case=9 burst=1 step=8 "))
    assert not summarize(missing)["pass"]


def test_interrupted_prefix_accepts_stop_during_next_full_refresh():
    log = matrix_log(limit=1, open_next=True) + exit_events() + completion()
    report = summarize(log, interrupted=True)
    assert report["pass"], report["errors"]
    assert report["coverage"]["started_groups"] == 2
    assert report["coverage"]["completed_groups"] == 1
    assert not summarize(log)["pass"]


@pytest.mark.parametrize("release_after_restore", [False, True])
def test_key_release_can_follow_stop_or_restoration(release_after_restore):
    log = matrix_log(limit=1, open_next=True)
    log += ("PET_EPD_MATRIX_EXIT_KEY down=1\n"
            "PET_INPUT kind=DialLong repeat=0 pet=0\n"
            "PET_EPD_BENCH_STOP reason=dial\n")
    release = "PET_EPD_MATRIX_EXIT_KEY down=0\n"
    if release_after_restore:
        log += completion().replace("PET_SELFTEST_DONE", release + "PET_SELFTEST_DONE")
    else:
        log += release + completion()
    report = summarize(log, interrupted=True)
    assert report["pass"], report["errors"]


def test_trigger_cadence_rejects_slow_motion_log():
    import re
    log = re.sub(r"t_us=(\d+)", lambda match: f"t_us={int(match[1])*3}", matrix_log())
    report = summarize(log)
    assert not report["pass"]
    assert any("cadence" in error for error in report["errors"])


def test_full_refresh_cannot_hide_in_accumulation():
    log = matrix_log().replace(
        "PET_EPD_MATRIX_CASE cycle=1 case=17 burst=2 fresh=0\n",
        "PET_EPD_MATRIX_CASE cycle=1 case=17 burst=2 fresh=0\n"
        "PET_DIAG_EPD_PHASE path=window_base ok=1 x=0 y=0 w=800 h=480 bytes=96000\n", 1)
    report = summarize(log)
    assert not report["pass"]
    assert any("no-redraw" in error for error in report["errors"])


@pytest.mark.parametrize("missing", [
    "PET_DIAG_EPD_PHASE path=window_base ok=1 x=0 y=0 w=800 h=480 bytes=96000\n",
    "PET_EPD_OTP_BENCH_RAM activation=f7 step=0 ok=1 matched=32 samples=32\n",
])
def test_fresh_label_requires_full_base_and_probe(missing):
    report = summarize(matrix_log().replace(missing, "", 1))
    assert not report["pass"]
    assert any("base" in error for error in report["errors"])


@pytest.mark.parametrize("missing", [
    "PET_EPD_MATRIX_EXIT_KEY down=1\n",
    "PET_INPUT kind=DialLong repeat=0 pet=0\n",
    "PET_EPD_MATRIX_EXIT_KEY down=0\n",
    "PET_EPD_BENCH_STOP reason=dial\n",
    "PET_EPD_MATRIX_RESTORED ok=1\n",
    "PET_EPD_OTP_BENCH_RAM activation=f7 step=-1 ok=1 matched=32 samples=32\n",
    "PET_SELFTEST_DONE steps=2\n",
])
def test_incomplete_interrupted_exit_rejected(missing):
    log = matrix_log(limit=1, open_next=True) + exit_events() + completion()
    assert not summarize(log.replace(missing, "", 1), interrupted=True)["pass"]


def test_prefix_ansi_and_cli(tmp_path, monkeypatch):
    log = "\n".join("\x1b[0;32mI (42) Display: " + line + "\x1b[0m"
                    for line in matrix_log(cycles=1).splitlines())
    assert summarize(log, expected_cycles=1)["pass"]
    source = tmp_path / "serial.log"
    output = tmp_path / "matrix.json"
    source.write_text(log, encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["epd_matrix_report", str(source), "--expected-cycles", "1", "--output", str(output)])
    assert main() == 0
    assert json.loads(output.read_text())["pass"]
