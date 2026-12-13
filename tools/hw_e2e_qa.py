#!/usr/bin/env python3
"""Automated multi-suite real-hardware E2E QA runner for Waveshare ESP32-S3 ePaper 3.97.

Uses the firmware's built-in PETSELFTEST1 engine (written ONLY to the reserved last
4 KiB sector of ota_1 at 0x7FF000, NEVER touching any other flash partition) to run
comprehensive real-hardware tests across:
  - Suite A: 500-word English flashcards (all modes: Shelf -> Unit -> Browse -> Zh -> Quiz -> Back)
  - Suite B: Play menus, Brain games, 9 unlocked V10 .kpg courses, Sound & Sticker Album
  - Suite C: Story Bookshelf/Reader, Care/Feed/Diary/Lullaby & Idle Wi-Fi Modem Sleep

Always erases 0x7FF000 cleanly on exit so the board returns to normal production boot.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import serial

DEFAULT_PYTHON = Path.home() / ".espressif/python_env/idf6.1_py3.13_env/Scripts/python.exe"
SELFTEST_OFFSET = "0x7FF000"  # Last 4 KiB sector inside ota_1 (0x410000..0x800000)

SUITES: dict[str, tuple[str, int, list[str]]] = {
    "A_english": (
        """PETSELFTEST1
waitidle 10000
pet
wait 3000
mark home
tap down 1200
tap press 2500
mark gmenu
tap down 1000
tap down 1000
tap press 3500
mark eng_shelf
tap down 1500
tap down 1500
tap up 1500
tap up 1500
mark eng_animals
tap press 2500
mark eng_unit
tap down 1500
tap up 1500
tap press 2500
mark eng_browse
tap down 1500
tap press 1500
tap press 1500
tap down 1200
tap down 1200
tap down 1200
tap down 1200
tap down 1200
tap down 1200
tap down 1200
tap down 1200
tap down 1200
mark eng_quiz_card
tap press 2500
mark eng_quiz
tap down 1200
tap press 2500
hold press 1200 1500
hold press 1200 1500
hold press 1200 1500
hold press 1200 1500
hold press 1200 1500
mark eng_exit
end
""",
        95,
        ["PET_ENGLISH_START", "kps=1", "src=kep_adpcm", "PET_SELFTEST_MARK name=eng_exit", "PET_SELFTEST_DONE"],
    ),
    "B_games_courses": (
        """PETSELFTEST1
volume 20
waitidle 12000
pet
wait 6000
mark home
tap down 1200
tap press 2500
mark gmenu
tap down 1000
tap press 2500
mark brain_page
tap down 900
tap down 900
tap down 900
tap press 2500
mark addsub_lvl
tap down 1200
tap up 1200
tap press 3000
mark addsub_run
tap press 2500
hold press 1200 2000
mark back_home
tap down 1200
tap press 2500
tap down 900
tap down 900
tap down 900
tap down 900
tap press 2500
mark sound_page
hold press 1200 2000
tap down 900
tap press 2500
mark album_open
hold press 1200 2000
mark suite_b_ok
end
""",
        115,
        [
            "PET_PILOT_COURSES mask=511",
            "PET_GAME_MENU_LEVEL level=games page=brain",
            "PET_GAME_CHOICE game=add_sub",
            "PET_GAME_ROUND n=1/5 kind=add_sub options=2",
            "PET_SELFTEST_MARK name=album_open",
            "PET_SELFTEST_MARK name=suite_b_ok",
            "PET_SELFTEST_DONE",
        ],
    ),
    "C_story_care_ps": (
        """PETSELFTEST1
phase day
volume 30
waitidle 10000
pet
wait 3000
mark home
tap press 3000
mark shelf_open
tap down 1500
tap press 8000
mark book_open
tap down 7000
hold press 1200 2500
hold press 1200 2500
mark back_home
tap down 1200
tap down 1200
tap press 2500
mark care_menu
tap press 2500
mark care_feed
tap down 1200
tap press 2500
hold press 1200 2000
tap down 1200
tap down 1200
tap down 1200
tap down 1200
tap down 1200
tap press 2500
mark care_diary
hold press 1200 2000
hold press 1200 2000
mark idle_test
timescale 10
twait 68000
mark ps_checked
end
""",
        125,
        [
            "PET_SHELF_PICK",
            "ok=1",
            "PET_BOOK_OPEN",
            "STORY_PLAY_START",
            "PET_SELFTEST_MARK name=book_open",
            "PET_SELFTEST_MARK name=care_feed",
            "PET_SELFTEST_MARK name=ps_checked",
            "PET_POWER_PS mode=min_modem",
            "PET_SELFTEST_DONE",
        ],
    ),
    "D_voice_cmds": (
        """PETSELFTEST1
phase day
waitidle 10000
pet
wait 3000
mark vcmd_start
vcmd ASK_NEEDS
wait 2500
vcmd TELL_JOKE
wait 2500
vcmd OPEN_ENGLISH
wait 8500
mark vcmd_eng
vcmd GO_HOME
wait 3000
vcmd OPEN_GAME
wait 3000
mark vcmd_game
vcmd GO_HOME
wait 3000
vcmd OPEN_THINKING
wait 3000
mark vcmd_thinking
vcmd GO_HOME
wait 3000
vcmd OPEN_READER
wait 4000
mark vcmd_reader
vcmd GO_HOME
wait 3000
vcmd HANDS_FREE_OFF
wait 1500
vcmd HANDS_FREE_ON
wait 1500
mark vcmd_done
end
""",
        115,
        [
            "PET_POWER_PS mode=none",
            "PET_VOICE_CMD name=ASK_NEEDS result=done",
            "PET_VOICE_CMD name=TELL_JOKE result=done",
            "PET_VOICE_CMD name=OPEN_ENGLISH result=done",
            "PET_ENGLISH_START",
            "kps=1",
            "PET_VOICE_CMD name=OPEN_GAME result=done",
            "PET_VOICE_CMD name=OPEN_THINKING result=done",
            "PET_VOICE_CMD name=OPEN_READER result=done",
            "PET_VOICE_CMD name=HANDS_FREE_OFF result=done",
            "PET_VOICE_CMD name=HANDS_FREE_ON result=done",
            "PET_SELFTEST_MARK name=vcmd_done",
            "PET_SELFTEST_DONE",
        ],
    ),
    "E_sound_lullaby": (
        """PETSELFTEST1
phase day
volume 30
waitidle 15000
pet
wait 4000
vcmd PLAY_SONG
wait 2500
tap press 2500
tap press 5000
vcmd GO_HOME
wait 2000
vcmd OPEN_GAME
wait 1500
tap down 500
tap down 500
tap down 500
tap down 500
tap press 2000
tap down 500
tap down 500
tap down 500
tap down 500
tap press 6500
vcmd GO_HOME
wait 2000
vcmd OPEN_GAME
wait 1500
tap down 500
tap down 500
tap down 500
tap down 500
tap press 2000
tap down 500
tap down 500
tap down 500
tap down 500
tap down 500
tap down 500
tap down 500
tap down 500
tap press 6500
tap press 1500
vcmd GO_HOME
wait 2000
mark e_done
end
""",
        110,
        [
            "SONG_PLAY_START",
            "PET_SOUND_GUESS_PLAY",
            "aborted=0",
            "PET_RHYTHM_DEMO_PLAY",
            "PET_RHYTHM_HIT_PLAY",
            "PET_SELFTEST_MARK name=e_done",
            "PET_SELFTEST_DONE",
        ],
    ),
    "F_voice_only_full": (
        """PETSELFTEST1
phase day
waitidle 10000
pet
wait 3000
mark vf_start
vcmd OPEN_READER
wait 3000
vcmd PICK_TWO
wait 5500
vcmd UI_NEXT
wait 4500
vcmd UI_REPEAT
wait 2000
vcmd OPEN_ENGLISH
wait 3500
vcmd UI_CONFIRM
wait 2500
vcmd UI_NEXT
wait 2000
vcmd START_QUIZ
wait 2500
vcmd PICK_ONE
wait 2000
vcmd OPEN_THINKING
wait 2500
vcmd PAGE_NEXT
wait 2000
vcmd COURSE_HALF
wait 2500
vcmd PICK_FOUR
wait 2500
vcmd UI_BACK
wait 2000
vcmd ENG_FRUITS
wait 3000
vcmd PICK_ONE
wait 2500
vcmd PAGE_NEXT
wait 2000
vcmd OPEN_SOUND
wait 2500
vcmd PLAY_GUESS
wait 2500
vcmd PICK_ONE
wait 2000
vcmd PET_FEED
wait 2500
vcmd PICK_ONE
wait 2000
vcmd VOL_DOWN
wait 800
vcmd VOL_UP
wait 800
vcmd SLEEP_REQUEST
wait 1000
vcmd CANCEL_SLEEP
wait 2500
vcmd GO_HOME
wait 2500
mark vf_done
end
""",
        175,
        [
            "PET_VOICE_CMD name=OPEN_READER result=done",
            "PET_VOICE_CMD name=PICK_TWO result=done",
            "PET_BOOK_OPEN",
            "PET_VOICE_CMD name=UI_NEXT result=done",
            "PET_VOICE_CMD name=UI_REPEAT result=done",
            "PET_VOICE_CMD name=OPEN_ENGLISH result=done",
            "PET_ENGLISH_START",
            "PET_VOICE_CMD name=START_QUIZ result=done",
            "PET_VOICE_CMD name=PICK_ONE result=done",
            "PET_VOICE_CMD name=OPEN_THINKING result=done",
            "PET_VOICE_CMD name=PAGE_NEXT result=done",
            "PET_VOICE_CMD name=COURSE_HALF result=done",
            "PET_VOICE_CMD name=PICK_FOUR result=done",
            "PET_THINK_START course=half_match",
            "PET_VOICE_CMD name=ENG_FRUITS result=done",
            "PET_VOICE_CMD name=OPEN_SOUND result=done",
            "PET_VOICE_CMD name=PLAY_GUESS result=done",
            "PET_VOICE_CMD name=PET_FEED result=done",
            "PET_VOICE_VOLUME",
            "PET_VOICE_CMD name=SLEEP_REQUEST result=done",
            "PET_VOICE_CMD name=CANCEL_SLEEP result=done",
            "PET_SLEEP_CANCELLED",
            "PET_SELFTEST_MARK name=vf_done",
            "PET_SELFTEST_DONE",
        ],
    ),
}

FORBIDDEN_TOKENS = (
    "PET_GAME_FAILED",
    "STORY_BEGIN_FAILED",
    "SONG_BEGIN_FAILED",
    "PET_SHELF_PICK_TASK_FAILED",
    "PET_SONG_AUDIO_UNAVAILABLE",
    "PET_STORY_AUDIO_UNAVAILABLE",
    "PET_RSND_TASK_FAILED",
    "PET_RHYTHM_HIT_SKIP",
    "PET_RHYTHM_DEMO_SKIP",
    "PET_PARROT_PLAY_FAILED",
    "PET_RUNTIME_TOGGLE_TASK_FAILED",
    "PET_SYNC_HTTP_FAILED what=state status=422",
)

MAX_FULL_REFRESHES: dict[str, int] = {
    "A_english": 4,
    "B_games_courses": 4,
    "D_voice_cmds": 3,
}

CRASH_TOKENS = (
    "Guru Meditation",
    "stack overflow",
    "Stack canary",
    "abort()",
    "Backtrace:",
    "assert failed",
    "CORRUPT HEAP",
    "LoadProhibited",
    "StoreProhibited",
    "InstrFetchProhibited",
)


def esptool_cmd(py: Path, port: str, extra: list[str]) -> None:
    subprocess.run(
        [str(py), "-m", "esptool", "--chip", "esp32s3", "-p", port, "-b", "460800",
         "--before", "default-reset", "--after", "hard-reset", *extra],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def format_sram(val: int | None) -> str:
    if val is None:
        return "n/a"
    return f"{val}B ({val / 1024:.1f}KiB)"


def run_suite(py: Path, port: str, name: str, log_dir: Path) -> tuple[bool, int | None, dict[str, int]]:
    script, timeout_s, must_have = SUITES[name]
    for line in script.splitlines():
        if line.startswith("mark "):
            assert len(line.split()[1]) <= 15, f"mark too long: {line}"
    raw = script.encode("ascii")
    assert len(raw) <= 4096
    sec = raw + b"\xff" * (4096 - len(raw))

    with tempfile.NamedTemporaryFile(delete=False, suffix=".bin") as tf:
        tf.write(sec)
        sec_path = Path(tf.name)
    try:
        print(f"\n=== [{name}] Flashing PETSELFTEST1 to {SELFTEST_OFFSET} ===", flush=True)
        esptool_cmd(py, port, ["write-flash", SELFTEST_OFFSET, str(sec_path)])
    finally:
        sec_path.unlink(missing_ok=True)

    s = serial.Serial()
    s.port = port
    s.baudrate = 115200
    s.timeout = 0.2
    s.dtr = False
    s.rts = False
    s.open()
    t0 = time.time()
    lines: list[str] = []
    crashed = False
    crash_line = ""
    epd_fails = 0
    hwm_min = {"input": 999999, "prompt": 999999, "rsnd": 999999}
    sram_min: int | None = None
    try:
        while time.time() - t0 < timeout_s:
            line = s.readline()
            if not line:
                continue
            txt = line.decode("utf-8", errors="replace").rstrip()
            if "PET_DIAG_ACC" in txt:
                continue
            lines.append(txt)
            if any(tok in txt for tok in CRASH_TOKENS):
                crashed = True
                crash_line = txt
                t_end = time.time() + 2.5
                while time.time() < t_end:
                    l2 = s.readline()
                    if l2:
                        t2 = l2.decode("utf-8", errors="replace").rstrip()
                        if "PET_DIAG_ACC" not in t2:
                            lines.append(t2)
                break
            if "PET_DIAG_EPD_PHASE" in txt and "ok=0" in txt:
                epd_fails += 1
            m_hwm = re.search(r"PET_STACK_HWM input=(\d+) prompt=(\d+) rsnd=(\d+)", txt)
            if m_hwm:
                for idx, k in enumerate(("input", "prompt", "rsnd"), 1):
                    v = int(m_hwm.group(idx))
                    if v > 0:
                        hwm_min[k] = min(hwm_min[k], v)
            m_sram = re.search(r"minimal sram:\s*(\d+)", txt)
            if m_sram:
                val = int(m_sram.group(1))
                sram_min = val if sram_min is None else min(sram_min, val)
            if "PET_SELFTEST_DONE" in txt:
                # collect 1.5s trailing telemetry
                t_end = time.time() + 1.5
                while time.time() < t_end:
                    l2 = s.readline()
                    if l2:
                        t2 = l2.decode("utf-8", errors="replace").rstrip()
                        if "PET_DIAG_ACC" not in t2:
                            lines.append(t2)
                break
    finally:
        s.close()

    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"hw_qa_{name}.log"
    log_file.write_text("\n".join(lines), encoding="utf-8")

    joined = "\n".join(lines)
    epd_full = len(re.findall(r"PET_DIAG_EPD .*mode=full", joined))
    epd_total = len(re.findall(r"PET_DIAG_EPD .*mode=(?:full|partial)", joined))
    missing = [m for m in must_have if m not in joined]
    for base_marker in (
        "PET_HW_AEC_LOOPBACK reg44=0x48 err=0",
        "PET_HANDS_FREE_CFG",
        "PET_SD_MOUNT_OK",
        "Offline story ready",
    ):
        if base_marker not in joined:
            missing.append(base_marker)
    forbidden = [tok for tok in FORBIDDEN_TOKENS if tok in joined]
    full_cap = MAX_FULL_REFRESHES.get(name)
    full_exceeded = (full_cap is not None) and (epd_full > full_cap)
    ok = (not crashed) and (epd_fails == 0) and (len(missing) == 0) and (len(forbidden) == 0) and (not full_exceeded)
    if hwm_min["input"] < 2000 or hwm_min["prompt"] < 2000:
        ok = False
    if sram_min is not None and sram_min < 20000:
        ok = False
    print(f"[{name}] {'PASS' if ok else 'FAIL'} | lines={len(lines)} crashed={crashed} epd_fails={epd_fails} "
          f"epd_full={epd_full}/{epd_total} min_hwm={hwm_min} min_sram={format_sram(sram_min)} log={log_file}", flush=True)
    if crashed:
        print(f"  CRASH: {crash_line}", flush=True)
    if missing:
        print(f"  MISSING MARKERS: {missing}", flush=True)
    if forbidden:
        print(f"  FORBIDDEN ERRORS: {forbidden}", flush=True)
    if full_exceeded:
        print(f"  FULL REFRESH BUDGET EXCEEDED: {epd_full} > {full_cap}", flush=True)
    return ok, sram_min, hwm_min


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="COM10")
    parser.add_argument("--python", type=Path, default=DEFAULT_PYTHON)
    parser.add_argument("--suites", nargs="+", default=list(SUITES.keys()))
    parser.add_argument("--log-dir", type=Path, default=Path("build/hw_qa_logs"))
    args = parser.parse_args()

    all_ok = True
    results: list[tuple[str, bool, int | None, dict[str, int]]] = []
    try:
        for name in args.suites:
            ok, sram_min, hwm_min = run_suite(args.python, args.port, name, args.log_dir)
            results.append((name, ok, sram_min, hwm_min))
            if not ok:
                all_ok = False
    finally:
        print(f"\n=== Erasing {SELFTEST_OFFSET} to restore clean production boot ===", flush=True)
        esptool_cmd(args.python, args.port, ["erase-region", SELFTEST_OFFSET, "0x1000"])

    print("\n=== HW E2E QA Summary ===", flush=True)
    overall_sram: int | None = None
    for name, ok, sram_min, hwm_min in results:
        if sram_min is not None:
            overall_sram = sram_min if overall_sram is None else min(overall_sram, sram_min)
        print(f"  {name:18s} {'PASS' if ok else 'FAIL':4s} | min_sram={format_sram(sram_min)} | "
              f"min_hwm={hwm_min}", flush=True)
    print(f"  OVERALL            {'PASS' if all_ok else 'FAIL':4s} | min_sram={format_sram(overall_sram)}",
          flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
