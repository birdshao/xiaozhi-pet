#!/usr/bin/env python3
"""Host-scripted PETSELFTEST1 runner and diagnostic loop board runtime slice.

Extracted from scripts/p1_integrate.py in V22 Phase D; assembled into BOARD_WORKER."""
from __future__ import annotations

BOARD_SELFTEST_WORKER = r'''    // ---- Host-scripted self-test (unattended hardware trials) ----
    // The host writes a PETSELFTEST1 script into the last 4 KiB of ota_1
    // (beyond the app image) before a trial and erases it afterwards. The
    // firmware only reads it; without a valid script nothing happens.
    static constexpr size_t kSelfTestSectorBytes = 4096;

    bool BootHasSelfTestScript() const {
        const esp_partition_t* running = esp_ota_get_running_partition();
        if (!running || running->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_1 ||
            running->size < 2 * kSelfTestSectorBytes)
            return false;
        uint8_t magic[16] = {};
        if (esp_partition_read(running, running->size - kSelfTestSectorBytes, magic,
                               sizeof(magic)) != ESP_OK)
            return false;
        return std::memcmp(magic, "PETSELFTEST1", 12) == 0 &&
               (magic[12] == '\n' || magic[12] == '\r');
    }

    void MaybeRunSelfTest() {
        const esp_partition_t* running = esp_ota_get_running_partition();
        if (!running || running->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_1 ||
            running->size < 2 * kSelfTestSectorBytes) {
            ESP_LOGI(TAG, "PET_SELFTEST_NONE reason=not_ota1");
            EnterPetAtBoot();
            return;
        }
        // A trial that powered off with an alarm must not loop on wake-up.
        if (woke_by_alarm_.load() == 1) {
            ESP_LOGI(TAG, "PET_SELFTEST_NONE reason=alarm_wake");
            // V3-04: good morning, then back to sleep with tomorrow's alarm.
            // After a self-test alarm the host restores the board instead.
            if (RtcWakeMark() == kSelfTestWakeMark)
                ESP_LOGI(TAG, "PET_MORNING_SKIPPED reason=selftest_wake");
            else if (!RunMorningWake("alarm"))
                MorningFallbackPowerOff();
            return;
        }
        auto* sector = static_cast<uint8_t*>(heap_caps_malloc(kSelfTestSectorBytes,
                                                              MALLOC_CAP_8BIT));
        auto* script = new (std::nothrow) kid_app::SelfTestScript();
        const bool ok = sector && script &&
            esp_partition_read(running, running->size - kSelfTestSectorBytes, sector,
                               kSelfTestSectorBytes) == ESP_OK &&
            script->ParseSector(sector, kSelfTestSectorBytes);
        heap_caps_free(sector);
        if (!ok) {
            ESP_LOGI(TAG, "PET_SELFTEST_NONE reason=no_script");
            delete script;
            // Trials keep starting outside Pet mode: their "pet" step enters it.
            EnterPetAtBoot();
            return;
        }
        // PowerManager never powers off by itself during a trial.
        selftest_seen_.store(true);
        // TEST ONLY time scale ("timescale" steps): real time again however
        // the script ends (done or abort); a reboot is real time anyway.
        struct RealTimeAtEnd {
            ~RealTimeAtEnd() {
                if (!kid_app::SelfTestClock::Scaling()) return;
                kid_app::SelfTestClock::SetForSelfTest(kid_app::SelfTestClock::kRealPct);
                ESP_LOGI(TAG, "PET_SELFTEST_TIMESCALE pct=100 reason=end");
            }
        } real_time_at_end;
        ESP_LOGI(TAG, "PET_SELFTEST_START steps=%u total_ms=%u",
                 static_cast<unsigned>(script->Count()),
                 static_cast<unsigned>(script->TotalMs()));
        for (size_t i = 0; i < script->Count(); ++i) {
            const auto& step = script->Steps()[i];
            ESP_LOGI(TAG, "PET_SELFTEST_STEP i=%u op=%u key=%u ms=%u", static_cast<unsigned>(i),
                     static_cast<unsigned>(step.op), static_cast<unsigned>(step.key),
                     static_cast<unsigned>(step.ms));
            switch (step.op) {
                case kid_app::SelfTestOp::Wait:
                    vTaskDelay(pdMS_TO_TICKS(step.ms));
                    break;
                case kid_app::SelfTestOp::TogglePet: {
                    // A toggle is silently dropped while XiaoZhi is not idle
                    // or a previous toggle runs: retry, and abort the whole
                    // script rather than testing the wrong mode.
                    const bool before = pet_mode_.load();
                    bool changed = false;
                    for (int attempt = 0; attempt < 15 && !changed; ++attempt) {
                        RequestPetModeToggle();
                        for (int poll = 0; poll < 20 && !changed; ++poll) {
                            vTaskDelay(pdMS_TO_TICKS(100));
                            changed = pet_mode_.load() != before;
                        }
                    }
                    if (!changed) {
                        ESP_LOGW(TAG, "PET_SELFTEST_ABORT reason=pet_toggle step=%u",
                                 static_cast<unsigned>(i));
                        delete script;
                        return;
                    }
                    ESP_LOGI(TAG, "PET_SELFTEST_PET on=%d", pet_mode_.load() ? 1 : 0);
                    break;
                }
                case kid_app::SelfTestOp::Alarm:
                    sleep_alarm_s_.store(static_cast<uint16_t>(step.ms));
                    ESP_LOGI(TAG, "PET_SELFTEST_ALARM s=%u", static_cast<unsigned>(step.ms));
                    break;
                case kid_app::SelfTestOp::Gesture:
                    HandleGesture(static_cast<kid_app::Gesture>(step.ms), "selftest");
                    break;
                case kid_app::SelfTestOp::Morning:
                    // The parser wants an earlier alarm step; it must still
                    // be armed, or the morning power-off would not come back.
                    if (!sleep_alarm_s_.load() || !RunMorningWake("selftest")) {
                        ESP_LOGW(TAG, "PET_SELFTEST_ABORT reason=morning step=%u",
                                 static_cast<unsigned>(i));
                        delete script;
                        return;
                    }
                    break;
                case kid_app::SelfTestOp::Voice:
                    // A script cannot talk to XiaoZhi: force the phase the
                    // faces follow ("think" = one more recognised sentence).
                    if (step.ms == static_cast<uint32_t>(kid_app::VoiceFace::Thinking))
                        selftest_heard_.fetch_add(1);
                    selftest_voice_.store(static_cast<uint8_t>(step.ms));
                    ESP_LOGI(TAG, "PET_SELFTEST_VOICE phase=%s",
                             kid_app::VoiceFaceName(static_cast<kid_app::VoiceFace>(step.ms)));
                    break;
                case kid_app::SelfTestOp::VoiceCmd:
                    // V6-02: as if the server's fixed-command matcher had sent it.
                    ESP_LOGI(TAG, "PET_SELFTEST_VCMD name=%s", step.name);
                    RequestVoiceCommand(step.name);
                    break;
                case kid_app::SelfTestOp::EpdBench: {
                    // An isolated display trial never creates the Pet runtime.
                    uint8_t drive_frames = 0;
                    uint8_t held_frames = 0;
                    auto view = CustomEpdDisplay::BenchView::None;
                    if (std::strcmp(step.name, "hold4preview") == 0) view = CustomEpdDisplay::BenchView::Pace;
                    if (std::strcmp(step.name, "holdcontrast") == 0) view = CustomEpdDisplay::BenchView::Contrast;
                    const bool fade_probe = std::strcmp(step.name, "holdgray") == 0;
                    const bool balance_probe = std::strcmp(step.name, "holdbias") == 0;
                    const bool black_hold = std::strcmp(step.name, "holdblack") == 0;
                    const bool matrix_exit = std::strcmp(step.name, "matrixexit") == 0;
                    const bool matrix_mid_exit = std::strcmp(step.name, "matrixmidexit") == 0;
                    const bool matrix = matrix_exit || matrix_mid_exit ||
                        std::strcmp(step.name, "matrix") == 0;
                    const bool continuous = fade_probe || balance_probe || black_hold ||
                        std::strcmp(step.name, "holdforever") == 0;
                    if (matrix) view = CustomEpdDisplay::BenchView::Matrix;
                    else if (black_hold) view = CustomEpdDisplay::BenchView::BlackHoldLoop;
                    else if (balance_probe) view = CustomEpdDisplay::BenchView::BalanceLoop;
                    else if (fade_probe) view = CustomEpdDisplay::BenchView::FadeLoop;
                    else if (continuous || std::strcmp(step.name, "holdloop") == 0)
                        view = CustomEpdDisplay::BenchView::ContrastLoop;
                    if (std::strcmp(step.name, "hold4") == 0) held_frames = 2;
                    if (view != CustomEpdDisplay::BenchView::None ||
                        std::strcmp(step.name, "hold4burst") == 0) held_frames = 8;
                    if (std::strcmp(step.name, "short") == 0) drive_frames = 8;
                    if (held_frames || std::strcmp(step.name, "short4") == 0) drive_frames = 4;
                    const auto screen_mutex = pet_screen_mutex_;
                    const bool owns_screen = !screen_mutex ||
                        xSemaphoreTake(screen_mutex, pdMS_TO_TICKS(1000)) == pdTRUE;
                    epd_bench_stop_.store(false);
                    epd_bench_midscan_cue_.store(matrix_mid_exit ? 1 : 0);
                    epd_exit_key_busy_.store(false);
                    epd_bench_active_.store(continuous || matrix);
                    if (matrix_exit || matrix_mid_exit) {
                        epd_exit_key_busy_.store(true);
                        if (xTaskCreate([](void* context) {
                            auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
                            if (self->epd_bench_midscan_cue_.load() == 1) {
                                // Case 5 enters a 3000 ms preview right before analog ON (~90 ms)
                                // and its 8-frame Update burst (800 ms). Pressing DialPress at
                                // +2450 ms makes InputHub's 1000 ms DialLong fire ~360 ms into
                                // the active scan burst (around frame 4 of 8).
                                while (self->epd_bench_active_.load() &&
                                       self->epd_bench_midscan_cue_.load() == 1) {
                                    vTaskDelay(pdMS_TO_TICKS(20));
                                }
                                if (self->epd_bench_active_.load() &&
                                    self->epd_bench_midscan_cue_.load() == 2) {
                                    vTaskDelay(pdMS_TO_TICKS(2450));
                                }
                            } else {
                                vTaskDelay(pdMS_TO_TICKS(18000));
                            }
                            if (self->epd_bench_active_.load()) {
                                ESP_LOGI(TAG, "PET_EPD_MATRIX_EXIT_KEY down=1");
                                self->PostKeyEdge(kid_app::InputKey::DialPress, true);
                                vTaskDelay(pdMS_TO_TICKS(1200));
                                self->PostKeyEdge(kid_app::InputKey::DialPress, false);
                                ESP_LOGI(TAG, "PET_EPD_MATRIX_EXIT_KEY down=0");
                            }
                            self->epd_bench_midscan_cue_.store(0);
                            self->epd_exit_key_busy_.store(false);
                            vTaskDelete(nullptr);
                        }, "epd_exit_key", 4096, this, 2, nullptr) != pdPASS) {
                            epd_exit_key_busy_.store(false);
                            epd_bench_midscan_cue_.store(0);
                            epd_bench_active_.store(false);
                            if (owns_screen && screen_mutex) xSemaphoreGive(screen_mutex);
                            ESP_LOGW(TAG, "PET_SELFTEST_ABORT reason=epd_exit_key_task");
                            delete script;
                            return;
                        }
                    }
                    const bool bench_ok = owns_screen && !pet_mode_.load() &&
                        Application::GetInstance().GetDeviceState() == kDeviceStateIdle &&
                        display_ && display_->RunPetOtpBench(
                            drive_frames, held_frames, view,
                            continuous || matrix ? &epd_bench_stop_ : nullptr,
                            matrix_mid_exit ? &epd_bench_midscan_cue_ : nullptr);
                    if ((continuous || matrix) && power_save_timer_) power_save_timer_->WakeUp();
                    epd_bench_active_.store(false);
                    for (int w = 0; w < 100 && epd_exit_key_busy_.load(); ++w) {
                        vTaskDelay(pdMS_TO_TICKS(25));
                    }
                    if (owns_screen && screen_mutex) xSemaphoreGive(screen_mutex);
                    if (!bench_ok) {
                        ESP_LOGW(TAG, "PET_SELFTEST_ABORT reason=epd_bench step=%u",
                                 static_cast<unsigned>(i));
                        delete script;
                        return;
                    }
                    if (continuous) {
                        selftest_seen_.store(false);
                        EnterPetAtBoot();
                    }
                    break;
                }
                case kid_app::SelfTestOp::Battery: {
                    // V3-05: readings as if from the PMIC (status band and
                    // battery policy); "off" hands back to the real PMIC.
                    const bool off = step.ms == kid_app::SelfTestScript::kBatteryOff;
                    kid_app::BatteryReading reading{};
                    reading.pct = static_cast<int>(step.ms & 0xFF);
                    reading.charging = (step.ms & kid_app::SelfTestScript::kBatteryCharging) != 0;
                    reading.on_battery = !reading.charging;
                    // A critical level powers off: the alarm must still be
                    // armed, or the board would not come back (as "morning").
                    if (!off && reading.on_battery &&
                        reading.pct < kid_app::BatteryPolicy::kCriticalPct &&
                        !sleep_alarm_s_.load()) {
                        ESP_LOGW(TAG, "PET_SELFTEST_ABORT reason=battery step=%u",
                                 static_cast<unsigned>(i));
                        delete script;
                        return;
                    }
                    battery_scripted_.store(true);
                    battery_inject_.store(off ? 0 : kid_app::PackBatteryReading(reading));
                    ESP_LOGI(TAG, "PET_SELFTEST_BATTERY pct=%d chg=%d off=%d", reading.pct,
                             reading.charging ? 1 : 0, off ? 1 : 0);
                    break;
                }
                case kid_app::SelfTestOp::Temp: {
                    // V4-03: SHTC3 readings as if from the sensor (status
                    // band and life-tip policy); "off" hands back the real one.
                    const bool off = step.ms == kid_app::SelfTestScript::kTempOff;
                    env_scripted_.store(true);
                    env_inject_c10_.store(off ? kEnvNoInject : static_cast<int>(step.ms) * 10);
                    ESP_LOGI(TAG, "PET_SELFTEST_TEMP c=%u off=%d", static_cast<unsigned>(step.ms),
                             off ? 1 : 0);
                    break;
                }
                case kid_app::SelfTestOp::Phase: {
                    // Day phase / quiet hours as the script says (the reader's
                    // bedtime story and the sleep ritual follow the phase).
                    const bool off = step.ms == kid_app::SelfTestScript::kPhaseOff;
                    phase_inject_.store(off ? kPhaseNone : static_cast<int>(step.ms));
                    rhythm_refresh_.store(true);
                    ESP_LOGI(TAG, "PET_SELFTEST_PHASE phase=%s off=%d",
                             off ? "rtc" : PhaseName(static_cast<int>(step.ms)), off ? 1 : 0);
                    break;
                }
                case kid_app::SelfTestOp::Volume:
                    prompt_volume_pct_.store(static_cast<uint8_t>(step.ms));
                    ESP_LOGI(TAG, "PET_SELFTEST_VOLUME pct=%u", static_cast<unsigned>(step.ms));
                    break;
                case kid_app::SelfTestOp::Mark:
                    if (std::strcmp(step.name, "guide_on") == 0) selftest_guide_enabled_.store(true);
                    else if (std::strcmp(step.name, "guide_off") == 0) selftest_guide_enabled_.store(false);
                    ESP_LOGI(TAG, "PET_SELFTEST_MARK name=%s", step.name);
                    break;
                case kid_app::SelfTestOp::TimeScale:
                    // The parser keeps it within 10..100 %; see selftest_clock.h
                    // for which timers follow it (refresh and audio never do).
                    kid_app::SelfTestClock::SetForSelfTest(step.ms);
                    ESP_LOGI(TAG, "PET_SELFTEST_TIMESCALE pct=%u",
                             static_cast<unsigned>(kid_app::SelfTestClock::Pct()));
                    break;
                case kid_app::SelfTestOp::TimerWait:
                    // Waits for a scaled feature timer: as long as it is now.
                    vTaskDelay(pdMS_TO_TICKS(kid_app::SelfTestClock::Scaled(step.ms)));
                    break;
                case kid_app::SelfTestOp::WaitIdle: {
                    // Instead of a fixed boot wait: XiaoZhi idle (Wi-Fi up,
                    // activated) for 1 s in a row, at most step.ms. Not ready
                    // in time: go on, the pet toggle retries or aborts.
                    const uint32_t start = NowMs();
                    uint32_t idle_since = 0;
                    bool ready = false;
                    while (!ready && NowMs() - start < step.ms) {
                        const uint32_t now = NowMs();
                        if (Application::GetInstance().GetDeviceState() != kDeviceStateIdle)
                            idle_since = 0;
                        else if (!idle_since)
                            idle_since = now ? now : 1;
                        else if (now - idle_since >= kid_app::SelfTestScript::kIdleSettleMs)
                            ready = true;
                        if (!ready) vTaskDelay(pdMS_TO_TICKS(100));
                    }
                    ESP_LOGI(TAG, "PET_SELFTEST_IDLE ready=%d ms=%u", ready ? 1 : 0,
                             static_cast<unsigned>(NowMs() - start));
                    break;
                }
                case kid_app::SelfTestOp::Book:
                    // V4-05: read a test book from the card instead of the
                    // demo book. The card is opened once, when Pet mode
                    // first starts; later the step only logs.
                    if (pet_runtime_ready_.load()) {
                        ESP_LOGW(TAG, "PET_SELFTEST_BOOK_IGNORED id=%s", step.name);
                    } else {
                        std::memcpy(story_book_, step.name, sizeof(story_book_));
                        selftest_book_fixed_ = true;  // V9: keeps the direct open
                        ESP_LOGI(TAG, "PET_SELFTEST_BOOK id=%s", story_book_);
                    }
                    break;
                case kid_app::SelfTestOp::Combo:
                    // V3-06 parent entry: BOOT and dial press held together.
                    PostKeyEdge(kid_app::InputKey::Boot, true);
                    PostKeyEdge(kid_app::InputKey::DialPress, true);
                    vTaskDelay(pdMS_TO_TICKS(step.ms));
                    PostKeyEdge(kid_app::InputKey::DialPress, false);
                    PostKeyEdge(kid_app::InputKey::Boot, false);
                    vTaskDelay(pdMS_TO_TICKS(step.gap_ms));
                    break;
                case kid_app::SelfTestOp::Game:
                    // V4-06: the next mini game plays these rounds.
                    game_seed_.store(step.ms);
                    ESP_LOGI(TAG, "PET_SELFTEST_GAME seed=%u", static_cast<unsigned>(step.ms));
                    break;
                case kid_app::SelfTestOp::MicGame:
                    // V4-08: the next game is this microphone game, and the
                    // microphone is the script's from now on (synthetic
                    // loudness, never the real tap).
                    mic_inject_.store(true);
                    mic_force_.store(std::strcmp(step.name, "clap") == 0 ? 2 : 1);
                    ESP_LOGI(TAG, "PET_SELFTEST_MICGAME kind=%s", step.name);
                    break;
                case kid_app::SelfTestOp::Envelope: {
                    kid_app::MicSynth synth{};
                    if (!kid_app::MicSynthFromName(step.name, &synth)) break;
                    const uint32_t now = NowMs();
                    mic_inject_.store(true);
                    mic_synth_kind_.store(static_cast<uint8_t>(synth));
                    mic_synth_start_ms_.store(now);
                    mic_synth_until_ms_.store(now + step.ms);
                    ESP_LOGI(TAG, "PET_SELFTEST_ENVELOPE kind=%s ms=%u", step.name,
                             static_cast<unsigned>(step.ms));
                    vTaskDelay(pdMS_TO_TICKS(step.ms));
                    break;
                }
                case kid_app::SelfTestOp::Hold:
                    // Same raw-edge queue as the physical buttons.
                    PostKeyEdge(step.key, true);
                    vTaskDelay(pdMS_TO_TICKS(step.ms));
                    PostKeyEdge(step.key, false);
                    vTaskDelay(pdMS_TO_TICKS(step.gap_ms));
                    break;
            }
        }
        mic_inject_.store(false);  // V4-08: the real tap again (only a mic game arms it)
        ESP_LOGI(TAG, "PET_SELFTEST_DONE steps=%u", static_cast<unsigned>(script->Count()));
        delete script;
    }

    void StartSelfTestTask() {
        if (xTaskCreate([](void* context) {
                static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->MaybeRunSelfTest();
                vTaskDelete(nullptr);
            }, "pet_selftest", 12288, this, 1, nullptr) != pdPASS)
            ESP_LOGW(TAG, "PET_SELFTEST_TASK_FAILED");
    }

    void RunDiagLoop() {
        const bool imu_ok = ConfigureImu();
        ESP_LOGI(TAG, "PET_DIAG_ACC configured=%d", imu_ok ? 1 : 0);
        vTaskDelay(pdMS_TO_TICKS(50));  // first accel sample
        kid_app::MotionStats motion;
        uint32_t last_summary_ms = NowMs(), last_heartbeat_ms = 0;
        bool gestures_on = false;
        gesture_detector_.SetEnabled(false);
        for (;;) {
            int16_t x = 0, y = 0, z = 0;
            if (imu_ok && ReadAccel(&x, &y, &z)) motion.Add(x, y, z);
            const uint32_t now = NowMs();
            if (imu_ok && now - last_summary_ms >= 500) {
                last_summary_ms = now;
                const auto s = motion.TakeSummary();
                ESP_LOGI(TAG, "PET_DIAG_ACC n=%u mean_mg=%d,%d,%d mag_mg=%u..%u dev_mg=%u",
                         s.samples, s.mean_x_mg, s.mean_y_mg, s.mean_z_mg, s.min_mag_mg,
                         s.max_mag_mg, s.max_dev_mg);
                const bool want = pet_mode_.load() && motion_enabled_.load();  // V3-06 parent switch
                if (gesture_reset_req_.exchange(false)) gesture_detector_.Reset();
                if (want != gestures_on) {
                    gesture_detector_.SetEnabled(want);  // re-enable starts fresh
                    gestures_on = want;
                }
                HandleGesture(gesture_detector_.OnWindow(s, now), "imu");
                // V25: Light IMU motion (pickup/tap/tilt) wakes the battery hands-free window.
                if (pet_mode_.load() && !sleep_active_.load() &&
                    !kid_app::GestureDetector::IsRangeStill(s)) {
                    const bool was_inactive =
                        !kid_app::SharedVoiceDuplexGate().IsImuWindowActive(now);
                    kid_app::SharedVoiceDuplexGate().NoteImuMotion(now);
                    if (was_inactive) {
                        power_poke_.store(true);
                        ESP_LOGI(TAG, "PET_IMU_HANDS_FREE_WAKE dev_mg=%u",
                                 static_cast<unsigned>(s.max_dev_mg));
                    }
                }
                // V8 lullaby: resting windows (same noise floor as the detector).
                if (care_motion_.load())
                    care_window_.store(kid_app::GestureDetector::IsRangeStill(s) ? 1 : 2);
                // V4-07: the ball game rolls with the board's tilt.
                if (motion_tilt_.load() && motion_enabled_.load()) {
                    const auto tilt = tilt_tracker_.OnWindow(s);
                    if (tilt != kid_app::Gesture::None) HandleGesture(tilt, "imu");
                } else {
                    tilt_tracker_.Reset();
                }
                // V8: the maze tilts four ways, the wooden man reads window means.
                if (play_tilt_.load() && motion_enabled_.load()) {
                    const auto tilt = maze_tracker_.OnWindow(s);
                    if (tilt != kid_app::Gesture::None) HandleGesture(tilt, "imu");
                } else {
                    maze_tracker_.Reset();
                }
                if (play_window_.load() && motion_enabled_.load()) PushPlayWindow(s);
            }
            SampleBattery(now);
            if (now - last_heartbeat_ms >= 10000) {
                last_heartbeat_ms = now;
                SyncRtcFromSystemTime();
                UpdateRhythm();
                int hb_batt = -1;
                bool hb_chg = false;
                {
                    std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
                    on_battery_.store(pmic_ && pmic_->IsDischarging());
                    if (pmic_) {
                        hb_batt = pmic_->GetBatteryLevel();
                        hb_chg = pmic_->IsCharging();
                    }
                }
                UpdateStatusBar();
                ESP_LOGI(TAG, "PET_DIAG_HEARTBEAT up_s=%u pet=%d pwr_edges=%u sleep_req=%u "
                         "batt=%d chg=%d woke_by_alarm=%d rtc_synced=%d epd_n=%u",
                         static_cast<unsigned>(now / 1000), pet_mode_.load() ? 1 : 0,
                         static_cast<unsigned>(pwr_edges_.load()),
                         static_cast<unsigned>(sleep_requests_.load()),
                         hb_batt, hb_chg ? 1 : 0, woke_by_alarm_.load(),
                         rtc_synced_ ? 1 : 0, static_cast<unsigned>(epd_refreshes_.load()));
                ESP_LOGI(TAG, "PET_STACK_HWM input=%u prompt=%u rsnd=%u",
                         pet_input_task_ ? static_cast<unsigned>(uxTaskGetStackHighWaterMark(pet_input_task_)) : 0u,
                         pet_prompt_task_ ? static_cast<unsigned>(uxTaskGetStackHighWaterMark(pet_prompt_task_)) : 0u,
                         rsnd_task_ ? static_cast<unsigned>(uxTaskGetStackHighWaterMark(rsnd_task_)) : 0u);
            }
            // New parent day plan: phase and quiet hours now, not at the next heartbeat.
            if (rhythm_refresh_.exchange(false)) UpdateRhythm();
            vTaskDelay(pdMS_TO_TICKS(20));
        }
    }
'''
