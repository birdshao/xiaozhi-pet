# Child Autonomous Guidance, Playful Attraction & USB TF Content Deployment Design

**Date**: 2026-12-02  
**Status**: Approved by user  
**Target**: `xiaozhi-pet` (`waveshare/esp32-s3-epaper-3.97`, ESP32-S3 + SSD1677 800x480 ePaper + ES8311 + TF card)

## 1. Goal & Persona Style ("灵动伙伴风")
Make `xiaozhi-pet` immediately understandable, autonomous, and engaging for 3–6 year old pre-literate children without requiring an adult nearby, while staying respectful of household quietness and `ADR-008` / `ADR-011` / `ADR-012`:
- **Zero-literacy full-menu spoken navigation**: Every Home tab, Game category, Game card, Care action, Food/Wardrobe/Habit sub-card, Result card, Song slot, and Bookshelf cover speaks its warm Mandarin title after a `350 ms` dial settle debounce (immediately interrupted when the child keeps turning or presses).
- **Two-frame whitespace visual coaching**: Keep main pet and card illustrations full-size; during `FirstEntry` (motion/mic/record scenes), `WrongInput` (after 2 wrong dial inputs), or `IdleRemind`, render a 2-frame (`0 <-> 1`, `550 ms` x 2 cycles) dynamic gesture cue in existing whitespace + gentle voice hint, plus a gentle "长按中间圆钮就能回团团家哦" escape cue if repeated 4 times.
- **Playful proactive Home Wish ("心愿气泡 + 一键直达")**: On wake, pickup (`Gesture::Pickup`), or returning to Home (respecting a `90 s` anti-nag cooldown and `30 s` idle quiet settle, and 100% silent in quiet hours), TuanTuan aligns the bottom rail highlight to its current wish/need (`Hungry/Dirty -> Feed`, `Sleepy -> Sleep`, `Bored/Curious -> Game/Story`), displays a bright star highlight on that rail slot, and speaks a playful one-line invitation so a single dial press starts the activity immediately.
- **Positive micro-celebrations**: Cheerful spoken praise + `Hearts`/`Giggle` animation when finishing a game or care activity, with zero punishment or guilt on early exit (`ADR-012`).
- **End-to-end USB TF deployment (`TUP1`)**: Extend `SdUpdate` (`TUP1`) and `tools/tuantuan_usb_update.py` to support `.kps` sound packs (`type == "sound"`), `CHECK` across all package types (`book`/`game`/`sound`), safe atomic `REPLACE` with open-handle release hooks, and live pack/shelf/course reload.

## 2. KPS1 Clip ID Architecture (`default.kps`)
`SoundPackReader` capacity raised to `kMaxClips = 512`, `kMaxBytes = 16 MiB` (streamed from TF card with zero clip-body RAM overhead; `4 KiB` heap buffer in CRC verification for fast SDMMC boot).

| Range | Owner | Contents |
| :--- | :--- | :--- |
| `1..5` | `sound_pack.py` / `sound_bank.h` | Home rail option names (`chat`, `story`, `game`, `feed`, `sleep`) |
| `100..599` | `personality.cc` | Temperament companion phrases |
| `600..699` | `game_prompts.py` / `game_rules.h` | Spoken mini-game rules |
| `750..799` | `action_guide.h` / `guide_phrases.py` | 19 core operation guide phrases (`750..781`, untouched for test invariants) |
| `800..949` | `action_guide.h` / `menu_prompts.py` | Menu categories (`801..807`), `GameChoice` cards (`810 + GameChoice`), Care sub-cards (`881..911`), Bookshelf/Song labels (`915..932`), Home Wish invites (`935..939`), Escape (`940`), Praise (`941..942`) |
| `1000..1999` | `care_phrases.cc` / `care_phrases.py` | Care reactions, diary & seasonal lines |

## 3. TUP1 USB Protocol Extension
- Existing `BEGIN book|game` keeps refusing `ERR exists` (preserving existing immutability contracts).
- New `sound` type: writes validated `KPS1` pack to `/sdcard/sounds/<id>.kps`.
- Extended `CHECK book|game|sound <id> <size> <crc>`: verifies exact installed file size & CRC32.
- New `REPLACE book|game|sound <id> <size> <crc>`: stages into `_tupstage`, verifies readback CRC & format parser, invokes `before_commit` hook (closing open `SoundPackFilePort` handles), atomically swaps via `.bak` backup with rollback on error, and invokes `after_commit` hook for live reload.

## 4. Verification Plan
1. C++ host unit tests (`test_action_guide.cc`, `test_sd_update_port.cc`, `test_sound_pack.cc`) + Python unit/contract tests (`test_menu_prompts.py`, `test_sound_pack.py`, `test_action_guide_phrases.py`, `test_v10_guide_polish_wiring.py`, `usb_sd_update_e2e.py`, `test_p1_integration_contract.py`, `test_v10_preview_exporter.py`).
2. Full GitHub Actions CI green on PR + `main` firmware build (`p1-device-package.yml`).
3. Flash `ota_1` (`0x410000`) + `verify_flash`, compile and push full Mandarin `.kps`/`.kpb`/`.kpg` suite to `/sdcard` over `COM10` USB via `tuantuan_usb_update.py --replace`, verify `v10_child_guidance.pettest` + regression `.pettest` suites, erase `0x7FF000`, and verify live normal child boot.
