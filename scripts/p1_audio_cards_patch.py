#!/usr/bin/env python3
"""V9-3BC rhythm band, sound guess, and English/Hanzi/Poetry flashcard board runtime slice.

Extracted from scripts/p1_integrate.py in V22 Phase D; assembled into BOARD_WORKER."""
from __future__ import annotations

BOARD_AUDIO_CARDS_WORKER = r'''    // ---- V9-3BC rhythm band, sound guess & English flashcards ----
    enum class RsndKind : uint8_t {
        None = 0, DrumHit = 1, DrumDemo = 2, GuessSound = 3, EnglishClip = 4,
        EnglishFollowCompare = 5
    };
    struct RhythmSoundJob {
        RsndKind kind = RsndKind::None;
        uint32_t gen = 0;
        kid_app::DrumVoice drum_voice = kid_app::DrumVoice::None;
        kid_app::RhythmPattern pattern{};
        kid_app::SoundGuessCategory guess_cat = kid_app::SoundGuessCategory::Music;
        uint16_t guess_clip = 0;
        bool after_clip = false;
        uint32_t wait_prompt_seq = 0;
    };

    kid_app::RhythmSession rhythm_band_;          // pet_input only
    kid_app::SoundGuessSession sound_guess_;      // pet_input only
    kid_app::EnglishCardSession english_cards_;   // pet_input (pack I/O under rsnd_pack_mutex_)
    kid_app::EnglishProgressStore english_progress_;
    kid_app::GameChoice english_choice_ = kid_app::GameChoice::EngAnimals;
    bool english_launched_from_home_ = false;
    std::mutex eng_follow_mutex_;
    int16_t* eng_follow_buf_ = nullptr;           // PSRAM recording buffer (never stored/uploaded)
    size_t eng_follow_samples_ = 0;
    std::atomic<bool> eng_follow_armed_{false};
    std::atomic<bool> eng_follow_recording_{false};
    std::atomic<bool> eng_follow_done_{false};
    kid_app::PercussionSynth perc_synth_;         // pet_rsnd only
    kid_app::SoundPackFilePort guess_file_;       // under rsnd_pack_mutex_
    kid_app::SoundPackReader guess_pack_;         // under rsnd_pack_mutex_
    std::mutex rsnd_pack_mutex_;
    QueueHandle_t rsnd_queue_ = nullptr;
    TaskHandle_t rsnd_task_ = nullptr;
    bool rsnd_worker_started_ = false;
    std::atomic<uint32_t> rsnd_gen_{0};
    std::atomic<bool> rsnd_playing_{false};
    std::atomic<bool> rsnd_pending_{false};
    std::atomic<uint8_t> sound_guess_mask_{0xFFu};
    uint8_t rhythm_round_logged_ = 0;
    uint8_t guess_round_logged_ = 0;

    void EnsureRhythmSoundWorker() {
        if (rsnd_worker_started_) return;
        if (!rsnd_queue_) rsnd_queue_ = xQueueCreate(1, sizeof(RhythmSoundJob));
        if (!rsnd_queue_) return;
        auto task_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->RhythmSoundAudioLoop();
        };
        // Prefer PSRAM stack so pet_rsnd still starts when internal SRAM is tight
        // (pet_rsnd only accesses SDMMC files, RAM synth, and AudioService; never NVS/flash).
        if (xTaskCreateWithCaps(task_fn, "pet_rsnd", 6144, this, 2, &rsnd_task_,
                                MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) == pdPASS ||
            xTaskCreate(task_fn, "pet_rsnd", 6144, this, 2, &rsnd_task_) == pdPASS) {
            rsnd_worker_started_ = true;
        } else {
            ESP_LOGW(TAG, "PET_RSND_TASK_FAILED");
        }
    }

    bool WaitForPromptBeforeRsnd(uint32_t wait_seq, uint32_t gen, bool allow_quiet) {
        if (wait_seq == 0) return true;
        for (int i = 0; i < 800; ++i) {
            if (rsnd_gen_.load() != gen || (!allow_quiet && quiet_hours_.load()) ||
                PromptVolumePct() == 0 || !PromptAllowed(false)) {
                return false;
            }
            if (kid_app::PromptSeqReached(prompt_done_seq_.load(), wait_seq)) {
                return true;
            }
            vTaskDelay(pdMS_TO_TICKS(15));
        }
        return rsnd_gen_.load() == gen && (allow_quiet || !quiet_hours_.load()) &&
               PromptVolumePct() > 0 && PromptAllowed(false);
    }

    void StopRhythmSoundAudio() {
        rsnd_gen_.fetch_add(1);
        rsnd_pending_.store(false);
        if (rsnd_playing_.exchange(false))
            Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
    }

    void CloseSoundGuessPack() {
        std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
        guess_pack_.Close();
        guess_file_.Close();
    }

    uint8_t SoundGuessMaskNow() {
        const uint8_t cached = sound_guess_mask_.load();
        if (cached != 0xFFu) return cached;
        uint8_t mask = static_cast<uint8_t>(
            1u << static_cast<uint8_t>(kid_app::SoundGuessCategory::Music));
        const uint8_t sd = sound_sd_.load();
        if (sd == kSoundSdMounted) {
            std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
            for (uint8_t c = 0; c < kid_app::kSoundGuessCategoryCount; ++c) {
                const auto cat = static_cast<kid_app::SoundGuessCategory>(c);
                if (cat == kid_app::SoundGuessCategory::Music) continue;
                guess_pack_.Close();
                guess_file_.Close();
                guess_pack_.SetLazyVerify(true);
                if (guess_file_.Open("/sdcard/sounds", kid_app::SoundGuessPackName(cat)) &&
                    guess_pack_.Open(guess_file_) && kid_app::SoundGuessPlayable(cat, &guess_pack_)) {
                    mask = static_cast<uint8_t>(mask | (1u << c));
                }
            }
            guess_pack_.Close();
            guess_file_.Close();
            sound_guess_mask_.store(mask);
        } else if (sd == kSoundSdAbsent) {
            sound_guess_mask_.store(mask);
        }
        return mask;
    }

    void QueueRhythmHit(kid_app::DrumVoice voice) {
        EnsureRhythmSoundWorker();
        if (!rsnd_worker_started_ || !rsnd_queue_ || quiet_hours_.load() || !PromptAllowed(false))
            return;
        RhythmSoundJob job{};
        job.kind = RsndKind::DrumHit;
        job.gen = rsnd_gen_.fetch_add(1) + 1;
        job.drum_voice = voice;
        rsnd_pending_.store(true);
        xQueueOverwrite(rsnd_queue_, &job);
    }

    uint32_t PendingPromptWaitSeq(bool after_clip) const {
        if (after_clip || prompt_playing_.load() ||
            (prompt_queue_ && uxQueueMessagesWaiting(prompt_queue_) > 0)) {
            return prompt_post_seq_.load();
        }
        return 0;
    }

    void QueueRhythmDemo(const kid_app::RhythmPattern& pattern, bool after_clip = false) {
        EnsureRhythmSoundWorker();
        if (!rsnd_worker_started_ || !rsnd_queue_ || quiet_hours_.load() || !PromptAllowed(false))
            return;
        RhythmSoundJob job{};
        job.kind = RsndKind::DrumDemo;
        job.gen = rsnd_gen_.fetch_add(1) + 1;
        job.pattern = pattern;
        job.after_clip = after_clip;
        job.wait_prompt_seq = PendingPromptWaitSeq(after_clip);
        rsnd_pending_.store(true);
        xQueueOverwrite(rsnd_queue_, &job);
    }

    void QueueGuessSound(kid_app::SoundGuessCategory cat, uint16_t clip_id, bool after_clip) {
        EnsureRhythmSoundWorker();
        if (!rsnd_worker_started_ || !rsnd_queue_ || !clip_id || quiet_hours_.load() ||
            !PromptAllowed(false))
            return;
        RhythmSoundJob job{};
        job.kind = RsndKind::GuessSound;
        job.gen = rsnd_gen_.fetch_add(1) + 1;
        job.guess_cat = cat;
        job.guess_clip = clip_id;
        job.after_clip = after_clip;
        job.wait_prompt_seq = PendingPromptWaitSeq(after_clip);
        rsnd_pending_.store(true);
        xQueueOverwrite(rsnd_queue_, &job);
    }

    void QueueEnglishClip(uint16_t clip_id, bool after_clip) {
        EnsureRhythmSoundWorker();
        if (!rsnd_worker_started_ || !rsnd_queue_ || !clip_id || PromptVolumePct() == 0 ||
            !PromptAllowed(false))
            return;
        RhythmSoundJob job{};
        job.kind = RsndKind::EnglishClip;
        job.gen = rsnd_gen_.fetch_add(1) + 1;
        job.guess_clip = clip_id;
        job.after_clip = after_clip;
        job.wait_prompt_seq = PendingPromptWaitSeq(after_clip);
        rsnd_pending_.store(true);
        xQueueOverwrite(rsnd_queue_, &job);
    }

    void QueueEnglishFollowCompare(uint16_t clip_id) {
        EnsureRhythmSoundWorker();
        if (!rsnd_worker_started_ || !rsnd_queue_ || !clip_id || quiet_hours_.load() ||
            !PromptAllowed(false)) {
            eng_follow_done_.store(true);
            return;
        }
        RhythmSoundJob job{};
        job.kind = RsndKind::EnglishFollowCompare;
        job.gen = rsnd_gen_.fetch_add(1) + 1;
        job.guess_clip = clip_id;
        job.wait_prompt_seq = PendingPromptWaitSeq(false);
        rsnd_pending_.store(true);
        xQueueOverwrite(rsnd_queue_, &job);
    }

    static void EnglishFollowMicSink(void* context, const int16_t* mono, size_t samples) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self || !mono || samples == 0 || !self->eng_follow_recording_.load()) return;
        std::lock_guard<std::mutex> lock(self->eng_follow_mutex_);
        if (!self->eng_follow_buf_ || self->eng_follow_samples_ >= kEngFollowMaxSamples) return;
        const size_t room = kEngFollowMaxSamples - self->eng_follow_samples_;
        const size_t take = samples < room ? samples : room;
        std::memcpy(self->eng_follow_buf_ + self->eng_follow_samples_, mono, take * sizeof(int16_t));
        self->eng_follow_samples_ += take;
    }

    void SyncEnglishFollowArmed() {
        bool armed = false;
        if (game_active_.load() && game_mode_ == GameMode::English) {
            std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
            armed = english_cards_.CanFollowRead();
        }
        eng_follow_armed_.store(armed);
    }

    void StopEnglishFollowCapture(bool free_buf) {
        if (eng_follow_recording_.exchange(false)) {
            Application::GetInstance().GetAudioService().SetMicFrameTap(false, nullptr, nullptr);
        }
        eng_follow_armed_.store(false);
        eng_follow_done_.store(false);
        std::lock_guard<std::mutex> lock(eng_follow_mutex_);
        if (eng_follow_buf_) {
            if (free_buf) {
                FreeEnglishFollowBuffer(eng_follow_buf_);
            } else {
                std::memset(eng_follow_buf_, 0, kEngFollowMaxSamples * sizeof(int16_t));
            }
        }
        eng_follow_samples_ = 0;
    }

    void HandleEnglishFollowBootEdge(bool down) {
        const uint32_t now = NowMs();
        if (down) {
            if (!eng_follow_armed_.load() || eng_follow_recording_.load()) return;
            StopRhythmSoundAudio();
            {
                std::lock_guard<std::mutex> lock(eng_follow_mutex_);
                if (!eng_follow_buf_) return;
                std::memset(eng_follow_buf_, 0, kEngFollowMaxSamples * sizeof(int16_t));
                eng_follow_samples_ = 0;
            }
            eng_follow_recording_.store(true);
            Application::GetInstance().GetAudioService().SetMicFrameTap(
                true, &EnglishFollowMicSink, this);
            kid_app::EnglishCardOutput out{};
            {
                std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                out = english_cards_.BeginFollowRecord(now);
            }
            ApplyEnglishCardsOutput(out);
            return;
        }
        if (!eng_follow_recording_.exchange(false)) return;
        Application::GetInstance().GetAudioService().SetMicFrameTap(false, nullptr, nullptr);
        size_t samples = 0;
        {
            std::lock_guard<std::mutex> lock(eng_follow_mutex_);
            samples = eng_follow_samples_;
        }
        const uint32_t recorded_ms = static_cast<uint32_t>((samples * 1000u) / 16000u);
        ESP_LOGI(TAG, "PET_ENGLISH_FOLLOW samples=%u ms=%u",
                 static_cast<unsigned>(samples), static_cast<unsigned>(recorded_ms));
        kid_app::EnglishCardOutput out{};
        {
            std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
            out = english_cards_.EndFollowRecord(recorded_ms, now);
        }
        if (!out.start_follow_playback) {
            std::lock_guard<std::mutex> lock(eng_follow_mutex_);
            if (eng_follow_buf_)
                std::memset(eng_follow_buf_, 0, kEngFollowMaxSamples * sizeof(int16_t));
            eng_follow_samples_ = 0;
        }
        ApplyEnglishCardsOutput(out);
    }

    void LogRhythmRound() {
        const auto view = rhythm_band_.View();
        if (view.round == 0 || view.round == rhythm_round_logged_) return;
        rhythm_round_logged_ = view.round;
        ESP_LOGI(TAG, "PET_RHYTHM_ROUND n=%u/%u beats=%u",
                 static_cast<unsigned>(view.round), static_cast<unsigned>(view.rounds),
                 static_cast<unsigned>(view.beat_count));
    }

    void LogSoundGuessRound() {
        const auto view = sound_guess_.View();
        if (view.round == 0 || view.round == guess_round_logged_) return;
        guess_round_logged_ = view.round;
        ESP_LOGI(TAG, "PET_SOUND_GUESS_ROUND n=%u/%u cat=%s clip=%u answer=%u",
                 static_cast<unsigned>(view.round), static_cast<unsigned>(view.rounds),
                 kid_app::SoundGuessCategoryName(sound_guess_.Category()),
                 static_cast<unsigned>(sound_guess_.CurrentSoundClipId()),
                 static_cast<unsigned>(sound_guess_.CorrectOption()));
    }

    void StartRhythmBand() {
        menu_prompt_scheduler_.Cancel();
        StopRhythmSoundAudio();
        EnsureRhythmSoundWorker();
        uint32_t seed = game_seed_.exchange(0);
        if (!seed) seed = esp_random();
        const uint8_t stars = GameStarsNow(kid_app::kRhythmBandGameId);
        kid_app::RhythmOutput out{};
        if (!rhythm_band_.Start(seed, NowMs(), &out, stars)) {
            ESP_LOGW(TAG, "PET_GAME_START_FAILED src=rhythm_band");
            EndGame("start_failed");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_mode_ = GameMode::Rhythm;
            motion_gesture_.store(0);
            rhythm_shake_.store(true);
            game_active_.store(true);
            pet_mailbox_.game_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        rhythm_round_logged_ = 0;
        ESP_LOGI(TAG, "PET_GAME_START src=rhythm_band rounds=%u stars=%u",
                 static_cast<unsigned>(rhythm_band_.View().rounds), static_cast<unsigned>(stars));
        LogRhythmRound();
        ApplyRhythmOutput(out, /*published=*/true);
    }

    void ApplyRhythmOutput(const kid_app::RhythmOutput& out, bool published = false) {
        if (out.finished) StopRhythmSoundAudio();
        if (out.clip) PostGameClip(out.clip);
        if (out.finished) {
            EndGame(kid_app::GameEndName(rhythm_band_.Result().end));
            return;
        }
        if (out.play_hit != kid_app::DrumVoice::None) {
            QueueRhythmHit(out.play_hit);
        } else if (out.play_demo) {
            QueueRhythmDemo(rhythm_band_.CurrentPattern(), out.clip != 0);
        }
        if (!out.redraw) return;
        LogRhythmRound();
        if (!published) {
            SceneStateLock lock(scene_state_mutex_);
            if (game_active_.load()) PublishGameSceneLocked();
        }
    }

    void StartSoundGuess(kid_app::GameChoice chosen) {
        menu_prompt_scheduler_.Cancel();
        const auto category = static_cast<kid_app::SoundGuessCategory>(
            static_cast<uint8_t>(chosen) - static_cast<uint8_t>(kid_app::GameChoice::SoundAnimals));
        StopRhythmSoundAudio();
        EnsureRhythmSoundWorker();
        bool pack_ready = false;
        {
            std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
            guess_pack_.Close();
            guess_file_.Close();
            guess_pack_.SetLazyVerify(true);
            if (sound_sd_.load() == kSoundSdMounted &&
                guess_file_.Open("/sdcard/sounds", kid_app::SoundGuessPackName(category)) &&
                guess_pack_.Open(guess_file_)) {
                pack_ready = true;
            } else {
                guess_pack_.Close();
                guess_file_.Close();
            }
        }
        uint32_t seed = game_seed_.exchange(0);
        if (!seed) seed = esp_random();
        const uint16_t game_id = kid_app::SoundGuessGameId(category);
        const uint8_t stars = GameStarsNow(game_id);
        kid_app::SoundGuessOutput out{};
        if (!sound_guess_.Start(category, pack_ready ? &guess_pack_ : nullptr, seed, NowMs(),
                                &out, stars)) {
            CloseSoundGuessPack();
            if (out.refusal == kid_app::SoundGuessRefusal::NoContent) {
                ESP_LOGI(TAG, "PET_GAME_REFUSED reason=no_content game=%s pack=%s",
                         kid_app::GameChoiceName(chosen), kid_app::SoundGuessPackName(category));
                OpenGameMenuOn(chosen);
            } else {
                ESP_LOGW(TAG, "PET_GAME_START_FAILED src=sound_guess");
                EndGame("start_failed");
            }
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_mode_ = GameMode::SoundGuess;
            game_active_.store(true);
            pet_mailbox_.game_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        guess_round_logged_ = 0;
        ESP_LOGI(TAG, "PET_GAME_START src=sound_guess category=%s pack=%d stars=%u",
                 kid_app::SoundGuessCategoryName(category), pack_ready ? 1 : 0,
                 static_cast<unsigned>(stars));
        LogSoundGuessRound();
        ApplySoundGuessOutput(out, /*published=*/true);
    }

    void ApplySoundGuessOutput(const kid_app::SoundGuessOutput& out, bool published = false) {
        if (out.stop_sound || out.finished) StopRhythmSoundAudio();
        if (out.clip &&
            (!(rsnd_playing_.load() || rsnd_pending_.load()) || out.stop_sound || out.finished ||
             out.play_sound != 0)) {
            PostGameClip(out.clip);
        }
        if (out.finished) {
            EndGame(kid_app::GameEndName(sound_guess_.Result().end));
            return;
        }
        if (out.play_sound != 0)
            QueueGuessSound(sound_guess_.Category(), out.play_sound, out.sound_after_clip);
        if (!out.redraw) return;
        LogSoundGuessRound();
        if (!published) {
            SceneStateLock lock(scene_state_mutex_);
            if (game_active_.load()) PublishGameSceneLocked();
        }
    }

    void StartEnglishCardsWithPrefix(const char* slug_prefix, bool from_home = false) {
        StartEnglishCards(kid_app::GameChoice::EngAnimals, slug_prefix, from_home);
    }

    void StartEnglishCards(kid_app::GameChoice chosen, const char* slug_prefix = nullptr,
                           bool from_home = false) {
        menu_prompt_scheduler_.Cancel();
        english_choice_ = chosen;
        english_launched_from_home_ = from_home;
        StopEnglishFollowCapture(/*free_buf=*/false);
        StopRhythmSoundAudio();
        EnsureRhythmSoundWorker();
        {
            std::lock_guard<std::mutex> flock(eng_follow_mutex_);
            if (!eng_follow_buf_) {
                eng_follow_buf_ = AllocEnglishFollowBuffer();
            }
            eng_follow_samples_ = 0;
        }
        const bool sd_ready = (sound_sd_.load() == kSoundSdMounted);
        uint32_t seed = game_seed_.exchange(0);
        if (!seed) seed = esp_random();
        bool kps_ready = false;
        bool started = false;
        kid_app::EnglishCardOutput out{};
        {
            std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
            guess_pack_.Close();
            guess_file_.Close();
            guess_pack_.SetLazyVerify(true);
            if (sd_ready &&
                guess_file_.Open("/sdcard/sounds", kid_app::kEnglishSoundPackId) &&
                guess_pack_.Open(guess_file_)) {
                kps_ready = true;
            } else {
                guess_pack_.Close();
                guess_file_.Close();
            }
            english_cards_.SetFollowReadAllowed(
                eng_follow_buf_ != nullptr && MicEnabledNow() &&
                !quiet_hours_.load() && !battery_.LowPower());
            const char* eng_dir = sd_ready ? "/sdcard/english" : nullptr;
            if (slug_prefix && slug_prefix[0]) {
                started = english_cards_.StartWithSlugPrefix(eng_dir, &english_progress_,
                                                             slug_prefix, seed, NowMs(), &out);
            } else {
                started = english_cards_.StartShelf(eng_dir, &english_progress_, seed, NowMs(),
                                                    &out);
            }
        }
        if (!started) {
            StopEnglishFollowCapture(/*free_buf=*/true);
            CloseSoundGuessPack();
            EndGame("start_failed");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_mode_ = GameMode::English;
            game_active_.store(true);
            pet_mailbox_.game_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_ENGLISH_START decks=%u slug=%s kep=%d kps=%d",
                 static_cast<unsigned>(english_cards_.DeckCount()),
                 english_cards_.ActiveSlug(), english_cards_.UsingKepPack() ? 1 : 0,
                 kps_ready ? 1 : 0);
        ApplyEnglishCardsOutput(out, /*published=*/true);
    }

    void ApplyEnglishCardsOutput(const kid_app::EnglishCardOutput& out, bool published = false) {
        if (out.stop_audio || out.finished) StopRhythmSoundAudio();
        if (out.tone_clip) PostGameClip(out.tone_clip);
        if (out.finished) {
            RefreshEnglishSyncSummary(/*reload_from_sd=*/false);
            const auto end = english_cards_.Result().end;
            const bool return_to_menu =
                !english_launched_from_home_ &&
                (end == kid_app::GameEnd::Home || end == kid_app::GameEnd::Completed);
            EndGame(kid_app::GameEndName(end), /*publish_home=*/!return_to_menu);
            if (end == kid_app::GameEnd::Completed && out.play_clip != 0 && !out.tone_clip) {
                PostGameClip(kid_app::kGameClipRight);
            }
            if (return_to_menu) OpenGameMenuOn(english_choice_);
            return;
        }
        if (out.quiz_completed) {
            RefreshEnglishSyncSummary(/*reload_from_sd=*/false);
        }
        if (out.start_follow_playback && out.play_clip != 0) {
            QueueEnglishFollowCompare(out.play_clip);
        } else if (out.play_clip != 0) {
            QueueEnglishClip(out.play_clip, out.clip_after_tone);
        }
        SyncEnglishFollowArmed();
        if (!out.redraw) return;
        if (!published) {
            SceneStateLock lock(scene_state_mutex_);
            if (game_active_.load()) PublishGameSceneLocked();
        }
    }

    void RhythmSoundAudioLoop() {
        auto& audio = Application::GetInstance().GetAudioService();
        std::unique_ptr<int16_t[]> chunk_storage(new (std::nothrow) int16_t[480]);
        if (!chunk_storage) {
            ESP_LOGW(TAG, "PET_RSND_OOM");
            for (;;) vTaskDelay(portMAX_DELAY);
        }
        int16_t* const pcm_chunk = chunk_storage.get();
        RhythmSoundJob job{};
        for (;;) {
            if (xQueueReceive(rsnd_queue_, &job, portMAX_DELAY) != pdTRUE) continue;
            struct RsndPendingGuard {
                WaveshareEsp32s3ePaper3inch97* self;
                uint32_t gen;
                ~RsndPendingGuard() {
                    if (self->rsnd_gen_.load() == gen) self->rsnd_pending_.store(false);
                }
            } pending_guard{this, job.gen};
            const bool quiet_blocked = quiet_hours_.load() && job.kind != RsndKind::EnglishClip;
            if (rsnd_gen_.load() != job.gen || quiet_blocked || PromptVolumePct() == 0 ||
                !PromptAllowed(false))
                continue;

            const uint64_t session = (uint64_t{0x52534E44u} << 32) | job.gen;  // "RSND"
            if (job.kind == RsndKind::DrumHit) {
                if (!perc_synth_.StartHit(job.drum_voice, 100)) continue;
                audio.CancelLocalStoryPcm();
                bool begun = false;
                for (int i = 0; i < 40 && !begun; ++i) {
                    if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                        !PromptAllowed(false))
                        break;
                    begun = audio.BeginLocalStoryPcm(session);
                    if (!begun) vTaskDelay(pdMS_TO_TICKS(5));
                }
                if (begun) {
                    rsnd_playing_.store(true);
                    ESP_LOGI(TAG, "PET_RHYTHM_HIT_PLAY voice=%u",
                             static_cast<unsigned>(job.drum_voice));
                    while (!perc_synth_.Done() && rsnd_gen_.load() == job.gen &&
                           !quiet_hours_.load() && PromptAllowed(false)) {
                        const size_t got = perc_synth_.Render(pcm_chunk, 240);
                        if (got == 0) break;
                        const uint8_t vol = PromptVolumePct();
                        kid_app::ScalePcm(pcm_chunk, got, vol);
                        int stalls = 0;
                        while (!audio.TryQueueLocalStoryPcm(session, pcm_chunk, got)) {
                            if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                                !PromptAllowed(false) || ++stalls > 30) {
                                perc_synth_.Reset();
                                break;
                            }
                            vTaskDelay(pdMS_TO_TICKS(10));
                        }
                    }
                    rsnd_playing_.store(false);
                } else {
                    perc_synth_.Reset();
                    ESP_LOGW(TAG, "PET_RHYTHM_HIT_SKIP voice=%u reason=busy",
                             static_cast<unsigned>(job.drum_voice));
                }
                continue;
            }

            if (job.kind == RsndKind::DrumDemo) {
                if (job.wait_prompt_seq != 0) {
                    if (!WaitForPromptBeforeRsnd(job.wait_prompt_seq, job.gen, /*allow_quiet=*/false))
                        continue;
                    vTaskDelay(pdMS_TO_TICKS(80));
                }
                if (!perc_synth_.StartDemo(job.pattern, 100, true)) continue;
                bool begun = false;
                for (int i = 0; i < 200 && !begun; ++i) {
                    if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                        !PromptAllowed(false))
                        break;
                    begun = audio.BeginLocalStoryPcm(session);
                    if (!begun) vTaskDelay(pdMS_TO_TICKS(15));
                }
                if (!begun) {
                    perc_synth_.Reset();
                    ESP_LOGW(TAG, "PET_RHYTHM_DEMO_SKIP reason=busy");
                    continue;
                }
                rsnd_playing_.store(true);
                ESP_LOGI(TAG, "PET_RHYTHM_DEMO_PLAY beats=%u",
                         static_cast<unsigned>(job.pattern.beat_count));
                while (!perc_synth_.Done() && rsnd_gen_.load() == job.gen &&
                       !quiet_hours_.load() && PromptAllowed(false)) {
                    const size_t got = perc_synth_.Render(pcm_chunk, 480);
                    if (got == 0) break;
                    const uint8_t vol = PromptVolumePct();
                    kid_app::ScalePcm(pcm_chunk, got, vol);
                    int stalls = 0;
                    while (!audio.TryQueueLocalStoryPcm(session, pcm_chunk, got)) {
                        if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                            !PromptAllowed(false) || ++stalls > 50) {
                            perc_synth_.Reset();
                            break;
                        }
                        vTaskDelay(pdMS_TO_TICKS(10));
                    }
                }
                rsnd_playing_.store(false);
                continue;
            }

            if (job.kind == RsndKind::GuessSound) {
                if (job.wait_prompt_seq != 0) {
                    if (!WaitForPromptBeforeRsnd(job.wait_prompt_seq, job.gen, /*allow_quiet=*/false)) {
                        ESP_LOGI(TAG, "PET_SOUND_GUESS_SKIP cat=%s clip=%u reason=prompt_wait",
                                 kid_app::SoundGuessCategoryName(job.guess_cat),
                                 static_cast<unsigned>(job.guess_clip));
                        continue;
                    }
                    vTaskDelay(pdMS_TO_TICKS(80));
                }
                kid_app::SoundGuessClip clip{};
                bool loaded = false;
                {
                    std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                    if (rsnd_gen_.load() == job.gen) {
                        loaded = kid_app::LoadSoundGuessClip(job.guess_cat, job.guess_clip,
                                                             &guess_pack_, &clip);
                    }
                }
                if (!loaded || clip.samples == 0) {
                    ESP_LOGW(TAG, "PET_SOUND_GUESS_SKIP cat=%s clip=%u reason=load",
                             kid_app::SoundGuessCategoryName(job.guess_cat),
                             static_cast<unsigned>(job.guess_clip));
                    continue;
                }
                bool begun = false;
                for (int i = 0; i < 400 && !begun; ++i) {
                    if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                        !PromptAllowed(false))
                        break;
                    begun = audio.BeginLocalStoryPcm(session);
                    if (!begun) vTaskDelay(pdMS_TO_TICKS(15));
                }
                if (!begun) {
                    ESP_LOGW(TAG, "PET_SOUND_GUESS_SKIP cat=%s clip=%u reason=busy",
                             kid_app::SoundGuessCategoryName(job.guess_cat),
                             static_cast<unsigned>(job.guess_clip));
                    continue;
                }
                rsnd_playing_.store(true);
                ESP_LOGI(TAG, "PET_SOUND_GUESS_PLAY cat=%s clip=%u src=%s samples=%u",
                         kid_app::SoundGuessCategoryName(job.guess_cat),
                         static_cast<unsigned>(job.guess_clip),
                         kid_app::SoundGuessClipSourceName(clip.source),
                         static_cast<unsigned>(clip.samples));
                size_t offset = 0;
                bool aborted = false;
                while (offset < clip.samples && rsnd_gen_.load() == job.gen &&
                       !quiet_hours_.load() && PromptAllowed(false)) {
                    size_t got = 0;
                    if (clip.source == kid_app::SoundGuessClip::Source::Pack) {
                        std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                        if (rsnd_gen_.load() == job.gen)
                            got = clip.Copy(offset, pcm_chunk, 480);
                    } else {
                        got = clip.Copy(offset, pcm_chunk, 480);
                    }
                    if (got == 0) {
                        aborted = true;
                        break;
                    }
                    const uint8_t vol = PromptVolumePct();
                    kid_app::ScalePcm(pcm_chunk, got, vol);
                    int stalls = 0;
                    while (!audio.TryQueueLocalStoryPcm(session, pcm_chunk, got)) {
                        if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                            !PromptAllowed(false) || ++stalls > 50) {
                            aborted = true;
                            break;
                        }
                        vTaskDelay(pdMS_TO_TICKS(10));
                    }
                    if (aborted) break;
                    offset += got;
                }
                rsnd_playing_.store(false);
                ESP_LOGI(TAG, "PET_SOUND_GUESS_DONE cat=%s clip=%u played=%u/%u aborted=%d",
                         kid_app::SoundGuessCategoryName(job.guess_cat),
                         static_cast<unsigned>(job.guess_clip),
                         static_cast<unsigned>(offset),
                         static_cast<unsigned>(clip.samples),
                         aborted ? 1 : 0);
            }

            if (job.kind == RsndKind::EnglishClip) {
                if (job.wait_prompt_seq != 0) {
                    if (!WaitForPromptBeforeRsnd(job.wait_prompt_seq, job.gen, /*allow_quiet=*/true))
                        continue;
                    vTaskDelay(pdMS_TO_TICKS(80));
                }
                kid_app::EnglishCardClip clip{};
                bool loaded = false;
                {
                    std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                    if (rsnd_gen_.load() == job.gen) {
                        loaded = kid_app::LoadEnglishCardClip(
                            job.guess_clip, &guess_pack_, english_cards_.ActivePack(), &clip);
                    }
                }
                if (!loaded || clip.samples == 0) continue;
                bool begun = false;
                for (int i = 0; i < 400 && !begun; ++i) {
                    if (rsnd_gen_.load() != job.gen || PromptVolumePct() == 0 ||
                        !PromptAllowed(false))
                        break;
                    begun = audio.BeginLocalStoryPcm(session);
                    if (!begun) vTaskDelay(pdMS_TO_TICKS(15));
                }
                if (!begun) continue;
                rsnd_playing_.store(true);
                ESP_LOGI(TAG, "PET_ENGLISH_PLAY clip=%u src=%s",
                         static_cast<unsigned>(job.guess_clip),
                         kid_app::EnglishClipSourceName(clip.source));
                size_t offset = 0;
                while (offset < clip.samples && rsnd_gen_.load() == job.gen &&
                       PromptVolumePct() > 0 && PromptAllowed(false)) {
                    size_t got = 0;
                    if (clip.source != kid_app::EnglishCardClip::Source::Synth) {
                        std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                        if (rsnd_gen_.load() == job.gen)
                            got = clip.Copy(offset, pcm_chunk, 480);
                    } else {
                        got = clip.Copy(offset, pcm_chunk, 480);
                    }
                    if (got == 0) break;
                    const uint8_t vol = PromptVolumePct();
                    kid_app::ScalePcm(pcm_chunk, got, vol);
                    int stalls = 0;
                    bool aborted = false;
                    while (!audio.TryQueueLocalStoryPcm(session, pcm_chunk, got)) {
                        if (rsnd_gen_.load() != job.gen || PromptVolumePct() == 0 ||
                            !PromptAllowed(false) || ++stalls > 50) {
                            aborted = true;
                            break;
                        }
                        vTaskDelay(pdMS_TO_TICKS(10));
                    }
                    if (aborted) break;
                    offset += got;
                }
                rsnd_playing_.store(false);
            }

            if (job.kind == RsndKind::EnglishFollowCompare) {
                if (job.wait_prompt_seq != 0 &&
                    !WaitForPromptBeforeRsnd(job.wait_prompt_seq, job.gen, /*allow_quiet=*/false)) {
                    eng_follow_done_.store(true);
                    continue;
                }
                bool begun = false;
                for (int i = 0; i < 400 && !begun; ++i) {
                    if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                        !PromptAllowed(false))
                        break;
                    begun = audio.BeginLocalStoryPcm(session);
                    if (!begun) vTaskDelay(pdMS_TO_TICKS(15));
                }
                if (!begun) {
                    eng_follow_done_.store(true);
                    continue;
                }
                rsnd_playing_.store(true);
                // 1) Play child's local 16 kHz recording upsampled 3:2 to 24 kHz, then scrub RAM.
                size_t in_total = 0;
                {
                    std::lock_guard<std::mutex> flock(eng_follow_mutex_);
                    in_total = eng_follow_samples_;
                }
                const size_t out_total = (in_total * 3u) / 2u;
                size_t out_pos = 0;
                bool aborted = false;
                while (out_pos < out_total && rsnd_gen_.load() == job.gen &&
                       !quiet_hours_.load() && PromptAllowed(false)) {
                    const size_t n = (out_total - out_pos < 480u) ? (out_total - out_pos) : 480u;
                    {
                        std::lock_guard<std::mutex> flock(eng_follow_mutex_);
                        if (!eng_follow_buf_ || in_total > eng_follow_samples_) {
                            aborted = true;
                        } else {
                            for (size_t i = 0; i < n; ++i) {
                                const size_t dst_idx = out_pos + i;
                                const size_t num = dst_idx * 2u;
                                const size_t src0 = num / 3u;
                                const size_t rem = num % 3u;
                                const int32_t s0 = src0 < in_total ? eng_follow_buf_[src0] : 0;
                                const int32_t s1 = (src0 + 1u) < in_total ? eng_follow_buf_[src0 + 1u] : s0;
                                pcm_chunk[i] = static_cast<int16_t>((s0 * static_cast<int32_t>(3u - rem) +
                                                                     s1 * static_cast<int32_t>(rem)) / 3);
                            }
                        }
                    }
                    if (aborted) break;
                    kid_app::ScalePcm(pcm_chunk, n, PromptVolumePct());
                    int stalls = 0;
                    while (!audio.TryQueueLocalStoryPcm(session, pcm_chunk, n)) {
                        if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                            !PromptAllowed(false) || ++stalls > 50) {
                            aborted = true;
                            break;
                        }
                        vTaskDelay(pdMS_TO_TICKS(10));
                    }
                    if (aborted) break;
                    out_pos += n;
                }
                {
                    std::lock_guard<std::mutex> flock(eng_follow_mutex_);
                    if (eng_follow_buf_)
                        std::memset(eng_follow_buf_, 0, kEngFollowMaxSamples * sizeof(int16_t));
                    eng_follow_samples_ = 0;
                }
                // 2) Short pause, then stream the standard English neural clip for direct comparison.
                if (!aborted && rsnd_gen_.load() == job.gen &&
                    !quiet_hours_.load() && PromptAllowed(false)) {
                    vTaskDelay(pdMS_TO_TICKS(180));
                    kid_app::EnglishCardClip clip{};
                    bool loaded = false;
                    {
                        std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                        if (rsnd_gen_.load() == job.gen) {
                            loaded = kid_app::LoadEnglishCardClip(
                                job.guess_clip, &guess_pack_, english_cards_.ActivePack(), &clip);
                        }
                    }
                    size_t offset = 0;
                    while (loaded && offset < clip.samples && rsnd_gen_.load() == job.gen &&
                           !quiet_hours_.load() && PromptAllowed(false)) {
                        size_t got = 0;
                        if (clip.source != kid_app::EnglishCardClip::Source::Synth) {
                            std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                            if (rsnd_gen_.load() == job.gen)
                                got = clip.Copy(offset, pcm_chunk, 480);
                        } else {
                            got = clip.Copy(offset, pcm_chunk, 480);
                        }
                        if (got == 0) break;
                        kid_app::ScalePcm(pcm_chunk, got, PromptVolumePct());
                        int stalls = 0;
                        while (!audio.TryQueueLocalStoryPcm(session, pcm_chunk, got)) {
                            if (rsnd_gen_.load() != job.gen || quiet_hours_.load() ||
                                !PromptAllowed(false) || ++stalls > 50) {
                                aborted = true;
                                break;
                            }
                            vTaskDelay(pdMS_TO_TICKS(10));
                        }
                        if (aborted) break;
                        offset += got;
                    }
                }
                rsnd_playing_.store(false);
                if (!aborted && rsnd_gen_.load() == job.gen) {
                    PostGameClip(kid_app::kGameClipRight);
                }
                eng_follow_done_.store(true);
            }
        }
    }

'''
