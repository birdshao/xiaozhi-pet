# V22 Comprehensive Upgrade Design (3-Year-Old Friendly Full-Stack Upgrade)

Date: 2026-12-12
Target Hardware: Waveshare ESP32-S3 ePaper 3.97" ("团团")
Hardware Flash Redline: ONLY `ota_1` (`0x410000`, max `0x3F0000`) and selftest sector `0x7FF000..0x7FFFFF` (always erased after selftest). NEVER touch `0x0`, `0x8000`, `0x9000`, `0xd000`, `0x20000`.

## Objectives

Deliver a four-phase full-stack upgrade across firmware, voice, cloud/parent panel, content, and automated hardware QA, with **3-year-old toddler ergonomics** as a first-class design constraint:

1. **Phase A - Chassis Hardening, Flash Reclaim & Toddler Input Ergonomics**
   - Move mbedTLS heap allocations to PSRAM (`CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC=y` in board `sdkconfig_append`) and gate HTTPS sync handshakes away from EPD `window_base` full-refresh windows (`epd_busy` backoff) so real-hardware `minimal sram` stays `>= 20 KiB` (eliminating the `1.58 KiB` dip).
   - Add `tools/audit_flash_budget.py` to analyze `xiaozhi.map` / archive sizes and reclaim `ota_1` flash headroom (trim unused upstream/board dependencies and rodata bloat).
   - Add toddler-friendly input guard (`kNewPromptGuardMs = 650` post-transition short-press debounce against accidental double-taps, steadier long-press exit threshold in active games, and clean NVS self-healing logs for `pet_think`).
2. **Phase B - 3-Year-Old Simplified UX & Full-Stack Thinking Courses Closure**
   - **Toddler Mode (3yo Beginner, default ON; switchable in Parent Panel to 4-5yo Advanced)**:
     - Level 1-2 Thinking Courses start with 2-option rounds and 5 questions/level (~1 minute/level); Advanced mode keeps full 8 questions/level and 1-10 challenge.
     - Gentle retry with visual directional hint so a 3-year-old succeeds on the second try.
     - 6-second idle gentle voice/visual nudge in menus and lessons.
   - **Zero-Reading Spoken Navigation**:
     - Spoken Mandarin card prompts for Thinking Courses category, level picker ("第一关".."第十二关"), and Next-Level result buttons ("下一关 / 再玩一次 / 换一门课").
   - **One-Sentence Voice Jump (`OPEN_THINKING`)**:
     - Firmware `voice_command.h` + server `intent.py` / `open_chat.py` / `policy.py` support `OPEN_THINKING` (direct entry to Thinking Courses or named course like AddSub/Counting/Pattern/HalfMatch/SpotDiff, including FunASR homophones and quiet-hour friendly access).
   - **Cloud Sync & Parent Panel 2.0**:
     - Migration `013_thinking_progress.sql` + backward-compatible `sync.py` `thinking_progress` payload (total cleared levels, total stars, per-domain mastery, age_mode `toddler_3y` / `advanced_4_5y`, parent-selected daily focus course).
     - Parent Panel 2.0 inline-SVG Thinking Courses mastery card, age-mode toggle, and daily focus selector; `persona.py` celebrates recently cleared levels.
3. **Phase C - Cross-Subject Daily Growth Plan & Content/Interactive Upgrades**
   - **Adaptive "今日成长计划" (Daily Growth Plan)**:
     - Synthesizes a light 3-item daily quest (1 Thinking Course level + 1 English/Hanzi card set + 1 Story/Poem) tailored to age mode, surfaced on Home recommendations, Parent Panel, and voice greeting.
   - **Visual & Content Upgrades**:
     - Upgrade Hanzi (30 chars) and Poetry (20 poems) card artwork to crisp ink-wash / encyclopedia halftone style and refresh local preview portal (`http://127.0.0.1:8787/`).
     - Upgrade AI Story Studio (`story_studio.py`) 4-gray halftone/dithered scenes and append 2 interactive post-story comprehension Q&A pages to generated `KPB2` books.
     - Deepen pet growth feedback: Thinking Course & Daily Plan stars unlock new warm pet phrases and badge milestones.
4. **Phase D - Architecture Modularization & Real-Hardware QA 2.0**
   - Progressively extract cohesive subsystems out of the 9,093-line `scripts/p1_integrate.py` into clean native C++ modules under `firmware/components/kid_app/` while preserving all integration & privacy contracts.
   - Upgrade `tools/hw_e2e_qa.py` to cover V21/V22 unified Thinking Courses, toddler mode, spoken prompts, and strict SRAM (`>= 20 KiB`) / stack HWM / zero-EPD-failure gates.
   - Write `docs/V22_UPGRADE_GUIDE.md` and pass full A/B/C/D real-hardware verification on `COM10` with clean `0x7FF000` erasure.
