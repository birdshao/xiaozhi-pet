import json

import pytest

from tools.epd_burst_report import analyze_burst, main


def sample_log():
    lines = [
        "I (9) unrelated: hello",
        "I (10) display: PET_EPD_OTP_BENCH_RAM activation=f7 step=0 ok=1 matched=16 samples=16",
        "I (11) display: PET_EPD_POWER_BENCH_STAGE activation=c0 ok=1 busy_seen=1 us=90000",
    ]
    offsets = [0, 100_000, 201_000, 300_000, 400_000, 501_000, 599_000, 700_000]
    for step, offset in enumerate(offsets, 1):
        before, after = ("a", "b") if step % 2 else ("b", "a")
        lines.extend([
            f"I (12) display: PET_EPD_OTP_BENCH_FRAME activation=0c pair={(step + 1) // 2} "
            f"before={before} after={after} profile=held",
            "I (42) display: PET_DIAG_EPD_PHASE path=window ok=1 x=352 y=232 w=96 h=24 bytes=864 "
            f"compose_us=1500 lock_us=4 prepare_us=1500 spi_us=1200 busy_us={25_000 + step}",
            f"I (42) display: PET_EPD_BENCH_TRIGGER profile=held step={step} after={after} t_us={1_000_000 + offset}",
            f"I (42) display: PET_EPD_OTP_BENCH_RAM activation=0c step={step} ok=1 matched=16 samples=16",
        ])
    lines.extend([
        "I (800) display: PET_EPD_POWER_BENCH_BURST frames=8 period_us=100000 dropped=0 max_late_us=1234",
        "I (801) display: PET_EPD_POWER_BENCH_STAGE activation=03 ok=1 busy_seen=1 us=140000",
        "I (802) display: PET_EPD_POWER_BENCH_HOLD ok=1 us=965000",
        "I (803) display: PET_EPD_OTP_BENCH_DONE ok=1 restored=1",
        "I (803) board: PET_SELFTEST_DONE steps=2",
    ])
    return "\n".join(lines) + "\n"


def test_burst_reports_actual_cadence_and_completed_frames():
    report = analyze_burst(sample_log().splitlines(), max_jitter_us=2_000)
    assert report["cadence"] == {
        "first_to_last_us": 700_000,
        "intervals_us": [100_000, 101_000, 99_000, 100_000, 101_000, 98_000, 101_000],
        "observed_hz": 10.0,
        "max_abs_jitter_us": 2_000,
        "max_jitter_limit_us": 2_000,
        "firmware_max_start_lateness_us": 1234,
    }
    assert report["timing"] == {
        "busy": {"median_us": 25_004.5, "min_us": 25_001, "max_us": 25_008},
        "total": {"median_us": 29_208.5, "min_us": 29_205, "max_us": 29_212},
    }
    assert report["ram_samples_checked"] == 128
    assert report["total_ram_samples_checked"] == 144
    assert report["power"]["on_us"] == 90_000
    assert report["power"]["off_us"] == 140_000
    assert report["power"]["hold_us"] == 965_000
    assert report["restored"]
    assert [frame["after"] for frame in report["frames"]] == ["b", "a"] * 4


@pytest.mark.parametrize("old,new,error", [
    ("period_us=100000", "period_us=120000", "expected period_us=100000"),
    ("dropped=0", "dropped=1", "expected dropped=0"),
    ("max_late_us=1234", "max_late_us=100000", "over-budget"),
    ("w=96 h=24", "w=94 h=24", "expected w=96"),
    ("bytes=864", "bytes=576", "expected bytes=864"),
    ("profile=held step=1", "profile=short step=1", "expected profile=held"),
    ("activation=0c pair=1 before=a after=b", "activation=0c pair=1 before=b after=a", "expected before=a"),
    ("busy_us=25001", "busy_us=99000", "exceeded its frame budget"),
    ("busy_us=25001", "busy_us=-1", "invalid busy_us"),
    ("t_us=1100000", "t_us=1000000", "trigger times must increase"),
    ("t_us=1700000", "t_us=1800000", "cadence fell"),
    ("activation=0c step=1 ok=1 matched=16", "activation=0c step=1 ok=1 matched=15", "expected matched=16"),
    ("activation=03 ok=1", "activation=03 ok=0", "reported ok=0"),
    ("HOLD ok=1 us=965000", "HOLD ok=1 us=910000", "hold duration"),
    ("DONE ok=1 restored=1", "DONE ok=1 restored=0", "expected restored=1"),
    ("PET_SELFTEST_DONE steps=2", "PET_SELFTEST_ABORT why=failure", "PET_SELFTEST_ABORT"),
])
def test_burst_rejects_invalid_records(old, new, error):
    with pytest.raises(ValueError, match=error):
        analyze_burst(sample_log().replace(old, new, 1).splitlines())


def test_burst_rejects_missing_ram_or_failed_cadence_limit():
    lines = sample_log().splitlines()
    with pytest.raises(ValueError, match="eight held frame"):
        analyze_burst(line for line in lines if "BENCH_RAM activation=0c step=4 " not in line)
    with pytest.raises(ValueError, match="jitter 2000 us exceeds limit 1999"):
        analyze_burst(lines, max_jitter_us=1999)


def test_cli_writes_report(tmp_path, monkeypatch):
    path = tmp_path / "serial.log"
    out = tmp_path / "report.json"
    path.write_text(sample_log(), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["epd_burst_report", str(path), "--output", str(out)])
    assert main() == 0
    assert json.loads(out.read_text(encoding="utf-8"))["dropped_frames"] == 0
