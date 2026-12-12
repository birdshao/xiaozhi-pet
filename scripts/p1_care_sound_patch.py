#!/usr/bin/env python3
"""V8 care, growth, parrot, songs, and brushing/washing board runtime slice.

Extracted from scripts/p1_integrate.py in V22 Phase D; assembled into BOARD_WORKER."""
from __future__ import annotations

BOARD_CARE_SOUND_WORKER = r'''    // ---- V8 care and growth (docs/V8_CARE_AND_GROWTH.md) ----
    // The home rail's Feed item opens the care menu (GameMenu on the Care
    // group of the activity list); its cards and the Play group's sticker
    // album run CareSession in the game frame (GameMode::Care, same guards,
    // same game_only gate). Sessions never write: a finished care hands one
    // CareEvent to the ledger (PostCare: source checked by CareStore).
    kid_app::CareSession care_;                   // pet_input only
    std::atomic<uint8_t> care_gesture_{0};        // latest gesture for care_, 0 = none
    std::atomic<uint8_t> care_window_{0};         // latest IMU window: 1 resting, 2 moving
    std::atomic<bool> care_motion_{false};        // care_ wants gestures and windows
    std::atomic<uint32_t> local_minute_{0};       // RTC care minute, 0 = unknown
    std::atomic<uint32_t> home_look_{0};          // PackLook for home pictures
    std::atomic<uint8_t> festival_{0};            // today's kid_app::Festival
    std::atomic<bool> sticker_news_{false};       // a care commit earned a sticker
    std::atomic<bool> feed_sticker_{false};       // announce it after the next yummy line
    std::atomic<uint8_t> habit_answer_{0};        // Pet worker: 1 tick committed, 2 refused
    std::atomic<bool> parent_care_failed_{false}; // Pet worker: page 2 save refused
    uint32_t look_failed_ms_ = 0;                 // kid_epd: last failed look refresh
    std::atomic<uint32_t> care_tokens_{0};
    kid_app::HomeLook look_shown_{};              // kid_epd only
    kid_app::ParentCare parent_care_{};           // pet_input: values the menu opened with
    bool care_requested_ = false;                 // pet_input: Feed rail press seen
    bool chat_requested_ = false;                 // pet_input: Chat rail press seen
    bool care_feed_pending_ = false;              // pet_input: a meal chosen, Feed not posted yet
    uint8_t festival_posted_ = 0;                 // pet_boot_diag: FestivalSeen sent

    static kid_app::CareKind CareKindOf(kid_app::GameChoice choice) {
        switch (choice) {
            case kid_app::GameChoice::Feed: return kid_app::CareKind::Feed;
            case kid_app::GameChoice::Bath: return kid_app::CareKind::Bath;
            case kid_app::GameChoice::Brush: return kid_app::CareKind::Brush;
            case kid_app::GameChoice::Tickle: return kid_app::CareKind::Tickle;
            case kid_app::GameChoice::Dress: return kid_app::CareKind::Dress;
            case kid_app::GameChoice::Habit: return kid_app::CareKind::Habit;
            case kid_app::GameChoice::Stickers: return kid_app::CareKind::Album;
            default: return kid_app::CareKind::None;
        }
    }

    bool MicEnabledNow() const { return pet_service_.CareNow().MicEnabled(); }

    kid_app::ParentCare ParentCareNow() const {
        const auto care = pet_service_.CareNow();
        kid_app::ParentCare out{};
        out.habit = static_cast<uint8_t>(care.GetHabit().habit);
        out.birth_month = care.BirthMonth();
        out.birth_day = care.BirthDay();
        out.age_band = static_cast<uint8_t>(care.GetAgeBand());
        out.mic_enabled = care.MicEnabled();
        out.save_slot = SaveArchiveSlotNumberNow();
        out.save_status = 0;
        out.hands_free = hands_free_enabled_.load();
        return out;
    }

    kid_app::ParentOverview ParentOverviewNow() const {
        const auto care = pet_service_.CareNow();
        const auto memory = pet_service_.MemoryNow();
        return kid_app::MakeParentOverview(care, memory, local_day_.load(),
                                           kid_app::GrowthStageNow(care, memory),
                                           SaveArchiveExtraStarsNow(care));
    }

    // pet_input: the parent changed habit, birthday, age band, mic switch or save slot (page 2).
    void SaveParentCare(const kid_app::ParentCare& next) {
        bool posted = true;
        if (next.habit != parent_care_.habit) {
            kid_app::CareEvent e{};
            e.kind = kid_app::CareEventKind::HabitSet;
            e.source = kid_app::MemorySource::Parent;
            e.option = next.habit;
            posted = pet_service_.PostCare(e) && posted;
        }
        if (next.birth_month != parent_care_.birth_month || next.birth_day != parent_care_.birth_day) {
            kid_app::CareEvent e{};
            e.kind = kid_app::CareEventKind::BirthdaySet;
            e.source = kid_app::MemorySource::Parent;
            e.slot = next.birth_month;
            e.option = next.birth_day;
            posted = pet_service_.PostCare(e) && posted;
        }
        if (next.age_band != parent_care_.age_band) {
            kid_app::CareEvent e{};
            e.kind = kid_app::CareEventKind::AgeBandSet;
            e.source = kid_app::MemorySource::Parent;
            e.option = next.age_band;
            posted = pet_service_.PostCare(e) && posted;
        }
        if (next.mic_enabled != parent_care_.mic_enabled) {
            kid_app::CareEvent e{};
            e.kind = kid_app::CareEventKind::MicEnabledSet;
            e.source = kid_app::MemorySource::Parent;
            e.option = next.mic_enabled ? 1 : 0;
            posted = pet_service_.PostCare(e) && posted;
        }
        if (next.save_slot != parent_care_.save_slot) {
            posted = SaveArchiveSelectSlot(next.save_slot) && posted;
        }
        if (next.hands_free != parent_care_.hands_free) {
            SaveHandsFreeSetting(next.hands_free);
        }
        if (!posted) {
            parent_menu_.RevertCare(parent_care_);
            ESP_LOGW(TAG, "PET_PARENT_SAVE_FAILED item=care");
            return;
        }
        parent_care_ = next;
        parent_menu_.SetOverview(ParentOverviewNow());
        ESP_LOGI(TAG, "PET_PARENT_SAVED item=care habit=%u birthday=%u-%u age=%s mic=%d slot=%u hf=%d",
                 static_cast<unsigned>(next.habit), static_cast<unsigned>(next.birth_month),
                 static_cast<unsigned>(next.birth_day),
                 kid_app::ChildAgeBandName(static_cast<kid_app::ChildAgeBand>(next.age_band)),
                 next.mic_enabled ? 1 : 0, static_cast<unsigned>(next.save_slot),
                 next.hands_free ? 1 : 0);
    }

    // pet_boot_diag (UpdateRhythm): needs from the RTC minute, today's
    // festival, the worn clothes. Clock unknown: a content pet, no festival.
    void UpdateHomeLook(const kid_app::CivilTime& rtc, bool clock_ok, int phase) {
        const auto care = pet_service_.CareNow();
        const uint32_t minute = kid_app::CareMinute(rtc, clock_ok);
        const auto day_phase = phase >= 0 ? static_cast<kid_app::DayPhase>(phase)
                                          : kid_app::DayPhase::Day;
        uint8_t level = 0;
        const auto need = kid_app::CareStore::TopNeed(care.Needs(minute, day_phase), &level);
        const auto festival = kid_app::FestivalOn(rtc, clock_ok, care.BirthMonth(), care.BirthDay());
        kid_app::HomeLook look{};
        for (uint8_t i = 0; i < kid_app::kWearSlots; ++i)
            look.worn[i] = care.Worn(static_cast<kid_app::WearSlot>(i));
        look.need = static_cast<uint8_t>(need);
        look.need_level = level;
        look.festival = static_cast<uint8_t>(festival);
        // V9 C3 / C4 (not in self-test scripts: their pictures stay V8).
        if (!selftest_seen_.load()) {
            look.stage = kid_app::GrowthStageNow(care, pet_service_.MemoryNow());
            const auto season = kid_app::SeasonOn(rtc, clock_ok);
            const auto wish = kid_app::TodayWish(kid_app::CareDay(minute),
                                                 pet_service_.TemperamentNow(), season);
            look.wish = kid_app::WishPicture(wish, season.treat);
        }
        festival_.store(static_cast<uint8_t>(festival));
        const uint32_t bits = kid_app::PackLook(look);
        if (home_look_.exchange(bits) != bits)
            ESP_LOGI(TAG, "PET_CARE_LOOK worn=%u,%u,%u,%u,%u need=%u level=%u festival=%s stage=%u",
                     static_cast<unsigned>(look.worn[0]), static_cast<unsigned>(look.worn[1]),
                     static_cast<unsigned>(look.worn[2]), static_cast<unsigned>(look.worn[3]),
                     static_cast<unsigned>(look.worn[4]),
                     static_cast<unsigned>(look.need), static_cast<unsigned>(level),
                     kid_app::FestivalName(festival), static_cast<unsigned>(look.stage));
        // The festival sticker, once: the device saw the day (source Device).
        // PostCare is refused until the ledger runs; then the next tick retries.
        const uint32_t bit = festival == kid_app::Festival::Birthday
                                 ? kid_app::StickerBit(kid_app::Sticker::Birthday)
                                 : kid_app::StickerBit(kid_app::Sticker::Festival);
        if (festival != kid_app::Festival::None && !(care.Stickers() & bit) &&
            festival_posted_ != static_cast<uint8_t>(festival)) {
            kid_app::CareEvent e{};
            e.kind = kid_app::CareEventKind::FestivalSeen;
            e.source = kid_app::MemorySource::Device;
            e.option = static_cast<uint16_t>(festival);
            if (pet_service_.PostCare(e)) festival_posted_ = static_cast<uint8_t>(festival);
        }
    }

    // kid_epd, idle on the home picture: draw a changed look (needs move
    // slowly, clothes on a commit) as one small pet-area refresh.
    void MaybeRefreshLook(const kid_app::SceneModel& displayed) {
        if (displayed.kind != kid_app::SceneKind::Home) return;
        if (kid_app::UnpackLook(home_look_.load()) == look_shown_) return;
        if (look_failed_ms_ && NowMs() - look_failed_ms_ < 60000) return;
        {
            SceneStateLock lock(anim_mutex_);
            if (anim_director_.Active()) return;  // never between two frames
        }
        if (xSemaphoreTake(pet_screen_mutex_, pdMS_TO_TICKS(1000)) != pdTRUE) return;
        bool okay = false;
        if (pet_mode_.load() && !sleep_active_.load()) okay = DrawPetFrameLocked(displayed, "look");
        xSemaphoreGive(pet_screen_mutex_);
        look_failed_ms_ = okay ? 0 : (NowMs() ? NowMs() : 1);
        ESP_LOGI(TAG, "PET_CARE_LOOK_REFRESH ok=%d", okay ? 1 : 0);
    }

    // pet_input, after the care frame closed: the durable V2 Feed for a meal
    // chosen in the food menu (PetCommitted plays the hearts and the line).
    void FinishCareFeed() {
        if (!care_feed_pending_) return;
        care_feed_pending_ = false;
        if (sticker_news_.exchange(false)) feed_sticker_.store(true);
        if (!pet_service_.PostLocal(kid_app::PetAction::Feed)) ESP_LOGW(TAG, "PET_INPUT_REJECTED");
    }

    // Rail Sleep in the evening (or at night) with nothing else going on.
    // Self-test scripts keep the V2 sleep path (no clock-dependent steps).
    bool BedtimeRitualAllowed() {
        if (selftest_seen_.load()) return false;
        const int phase = day_phase_.load();
        return (phase == static_cast<int>(kid_app::DayPhase::Evening) ||
                phase == static_cast<int>(kid_app::DayPhase::Night)) &&
               !battery_.LowPower() &&
               Application::GetInstance().GetDeviceState() == kDeviceStateIdle;
    }

    // Good morning after the V5-04 line: hello-less V8 lines (how the room
    // feels, today's festival, the habit reminder) into out[kMaxDiaryLines].
    // Temperature only: the board reads no humidity yet (comfy / hot / cold).
    size_t MorningCareLines(uint16_t* out) {
        const auto care = pet_service_.CareNow();
        const auto status = NewestStatus(kid_app::SceneKind::Home);
        const bool temp_ok = status.temp_c != kid_app::StatusBar::kNoTemp;
        const auto feel = kid_app::FeelOf(static_cast<int16_t>(status.temp_c * 10), 50, temp_ok);
        kid_app::CivilTime rtc{};
        bool stopped = true;
        const bool clock_ok = RtcRead(&rtc, &stopped) && !stopped;
        const auto festival = kid_app::FestivalOn(rtc, clock_ok, care.BirthMonth(), care.BirthDay());
        festival_.store(static_cast<uint8_t>(festival));
        uint16_t ids[kid_app::kMaxDiaryLines] = {};
        // V9 C3: grown up yesterday (or this morning): say so once.
        const uint8_t grew = selftest_seen_.load()
                                 ? 0
                                 : kid_app::GrewOn(care, pet_service_.MemoryNow(),
                                                   local_day_.load(), true);
        const size_t n = kid_app::ComposeMorning(pet_service_.TemperamentNow(), feel, festival,
                                                 care.GetHabit().habit, ids,
                                                 kid_app::kMaxDiaryLines, grew);
        // ids[0] is the V8 hello: the V5-04 good-morning line says it already.
        size_t count = 0;
        for (size_t i = 1; i < n; ++i) out[count++] = ids[i];
        ESP_LOGI(TAG, "PET_CARE_MORNING lines=%u feel=%u festival=%s", static_cast<unsigned>(count),
                 static_cast<unsigned>(feel),
                 kid_app::FestivalName(static_cast<kid_app::Festival>(festival_.load())));
        return count;
    }

    void OpenCareMenu(uint8_t start) {
        const auto out = game_menu_.Start(NowMs(), start, kid_app::ActivityGroup::Care);
        if (out.finished) {  // an empty activity group: leave the game frame, never stick in it
            ESP_LOGW(TAG, "PET_GAME_MENU_EMPTY");
            EndGame("menu_empty");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_active_.store(true);
            game_mode_ = GameMode::Menu;
            pet_mailbox_.game_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_CARE_MENU highlight=%u", static_cast<unsigned>(start));
        PostGameClip(out.clip);
        ScheduleMenuPrompt(CurrentGameMenuPromptClip());
    }

    // V9 G5: "not bored any more" for a game finished while TuanTuan was
    // bored (level >= 2), else 0. Read-only (the care snapshot). Self-test
    // scripts never get it (their prompts stay countable).
    uint16_t BoredReliefLine() {
        if (selftest_seen_.load()) return 0;
        const auto care = pet_service_.CareNow();
        const int phase = day_phase_.load();
        const auto needs = care.Needs(local_minute_.load(),
                                      phase >= 0 ? static_cast<kid_app::DayPhase>(phase)
                                                 : kid_app::DayPhase::Day);
        return kid_app::BoredReliefClip(needs.bored, pet_service_.TemperamentNow());
    }

    // pet_input. The relief line waits until the prompt queue is empty (the
    // game's end clip has been taken) and then follows what is playing
    // (care_next: no cut). Dropped when a new game starts or after 10 s.
    uint16_t pending_relief_ = 0;
    uint32_t pending_relief_ms_ = 0;
    void PostPendingRelief() {
        if (!pending_relief_) return;
        if (NowMs() - pending_relief_ms_ > 10000) {
            pending_relief_ = 0;
            return;
        }
        if (game_active_.load()) {
            if (game_mode_ != GameMode::QuizResult) pending_relief_ = 0;
            return;
        }
        if (!prompt_queue_ || uxQueueMessagesWaiting(prompt_queue_)) return;
        if (!pet_mode_.load() || napping_.load() || ParentMenuOpen() || sleep_active_.load()) {
            pending_relief_ = 0;
            return;
        }
        kid_app::PromptRequest request{};
        request.token = care_tokens_.fetch_add(1) + 1;
        request.care[request.care_count++] = pending_relief_;
        request.care_next = true;
        PostPrompt(request);
        ESP_LOGI(TAG, "PET_CARE_RELIEF clip=%u", static_cast<unsigned>(pending_relief_));
        pending_relief_ = 0;
    }

    // pet_input, V9 S4: a lullaby to offer at bedtime. The built-in melodies
    // (V9-3A) come first: no card needed, no directory scan.
    bool LullabyAvailable() {
        kid_app::SongCatalog builtins;
        AddBuiltinSongs(&builtins);
        return builtins.HasLullaby() || LullabyOnCard();
    }

    // pet_input: does the card hold at least one lullaby? Stops at the first.
    bool LullabyOnCard() {
        if (sound_sd_.load() != kSoundSdMounted) return false;
        DIR* dir = opendir("/sdcard/books");
        if (!dir) return false;
        bool found = false;
        while (const dirent* entry = readdir(dir)) {
            char stem[kid_app::kSongIdBytes + 1] = {};
            const size_t n = std::strlen(entry->d_name);
            if (n < 5 || n >= kid_app::kSongIdBytes + 4) continue;
            for (size_t i = 0; i + 4 < n; ++i) {
                const char c = entry->d_name[i];
                stem[i] = (c >= 'A' && c <= 'Z') ? static_cast<char>(c + 32) : c;
            }
            const char* ext = entry->d_name + n - 4;
            if (!(ext[0] == '.' && (ext[1] | 0x20) == 'k' && (ext[2] | 0x20) == 'p' &&
                  (ext[3] | 0x20) == 'b'))
                continue;
            std::unique_ptr<kid_app::SongCatalog> one(new (std::nothrow) kid_app::SongCatalog());
            if (one && one->Offer(stem) && one->LullabiesOnly().Count()) {
                found = true;
                break;
            }
        }
        closedir(dir);
        return found;
    }

    bool BedtimeBookAvailable() const {
        if (shelf_.Count() > 0) return true;
        return book_outline_ready_.load() && story_sd_.Ready() && book_outline_.pages > 0;
    }

    bool StartBedtimeStory() {
        if (!BedtimeBookAvailable()) return false;
        int pick = -1;
        if (shelf_.Count() > 0) {
            uint16_t recent[kid_app::MemoryStore::kRecentBookCapacity] = {};
            const auto memory = pet_service_.MemoryNow();
            const size_t recent_count = memory.RecentBookCount();
            for (size_t i = 0; i < recent_count && i < kid_app::MemoryStore::kRecentBookCapacity; ++i)
                recent[i] = memory.RecentBookAt(i);
            pick = kid_app::PickBedtimeBook(shelf_, recent, recent_count);
            if (pick < 0) return false;
        }
        care_motion_.store(false);
        EndGame("bedtime_story", false);
        bedtime_story_force_.store(true);
        bedtime_story_pick_.store(pick);
        if (!pet_service_.PostLocal(kid_app::PetAction::StartStory)) {
            bedtime_story_force_.store(false);
            bedtime_story_pick_.store(-1);
            return false;
        }
        ESP_LOGI(TAG, "PET_CARE_BEDTIME_STORY pick=%d", pick);
        return true;
    }

    // pet_input: from the care / play menu or the bedtime ritual.
    void StartCare(kid_app::CareKind kind) {
        struct CareScratch {
            kid_app::CareContext ctx{};
            kid_app::CareStore care{};
            kid_app::MemoryStore memory{};
        };
        std::unique_ptr<CareScratch> scratch(new (std::nothrow) CareScratch());
        if (!scratch) {
            ESP_LOGW(TAG, "PET_CARE_START_FAILED kind=%s reason=oom", kid_app::CareKindName(kind));
            EndGame("start_failed");
            return;
        }
        auto& ctx = scratch->ctx;
        scratch->care = pet_service_.CareNow();
        scratch->memory = pet_service_.MemoryNow();
        const auto& care = scratch->care;
        const auto& memory = scratch->memory;
        const uint32_t day = local_day_.load();
        ctx.temperament = pet_service_.TemperamentNow();
        ctx.stickers = care.Stickers();
        for (uint8_t i = 0; i < kid_app::kWearSlots; ++i)
            ctx.worn[i] = care.Worn(static_cast<kid_app::WearSlot>(i));
        ctx.habit = care.GetHabit().habit;
        ctx.habit_done_today = day && care.GetHabit().last_day == day;
        ctx.clock_known = local_minute_.load() != 0;
        ctx.diary = kid_app::MakeDiaryPage(care, memory, day);
        // V9 1C: the care of the day (C1), today's game toy and growth (G5,
        // C3), the lullaby question (S4). Self-test scripts keep the V8 flow
        // (no date: fixed counts) like the bedtime ritual.
        if (!selftest_seen_.load()) {
            const uint32_t minute = local_minute_.load();
            const int phase = day_phase_.load();
            const auto needs = care.Needs(minute, phase >= 0 ? static_cast<kid_app::DayPhase>(phase)
                                                             : kid_app::DayPhase::Day);
            ctx.day = day;
            ctx.dirty = needs.dirty;
            ctx.diary.grew = kid_app::GrewOn(care, memory, day, false);
            if (day) {  // C4: seasonal foods and wish; C5: Sunday weekly review
                const auto today = kid_app::CivilFromEpoch(static_cast<int64_t>(day) * 86400 + 12 * 3600);
                ctx.season = kid_app::SeasonOn(today, true);
                ctx.wish = kid_app::TodayWish(day, ctx.temperament, ctx.season);
                ctx.diary.treat = ctx.season.treat;
                if (kind == kid_app::CareKind::Diary)
                    ctx.week = kid_app::MakeWeeklyReview(care, today, true);
            }
        }
        ctx.toy_art = kid_app::GameToyArt(ctx.diary.last_game);
        if ((kind == kid_app::CareKind::Diary || kind == kid_app::CareKind::Bedsong) &&
            !battery_.LowPower()) {
            ctx.lullaby = LullabyAvailable();
            ctx.bedtime_book = BedtimeBookAvailable();
        }
        kid_app::CareOutput out{};
        if (!care_.Start(kind, ctx, NowMs(), &out)) {
            ESP_LOGW(TAG, "PET_CARE_START_FAILED kind=%s", kid_app::CareKindName(kind));
            EndGame("start_failed");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_active_.store(true);
            game_mode_ = GameMode::Care;
            pet_mailbox_.game_only.store(true);
            care_gesture_.store(0);
            care_window_.store(0);
            habit_answer_.store(0);
            care_motion_.store(care_.WantsMotion());
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_CARE_START kind=%s stickers=0x%x habit=%s day=%u dirty=%u lullaby=%d "
                 "wish=%s season=%d/%u",
                 kid_app::CareKindName(kind), static_cast<unsigned>(ctx.stickers),
                 kid_app::HabitName(ctx.habit), static_cast<unsigned>(ctx.day),
                 static_cast<unsigned>(ctx.dirty), ctx.lullaby ? 1 : 0,
                 kid_app::FoodName(ctx.wish), ctx.season.dumpling ? 1 : 0,
                 static_cast<unsigned>(ctx.season.treat));
        if (kind == kid_app::CareKind::Diary) {  // TuanTuan reads today's page
            uint16_t ids[kid_app::kMaxDiaryLines] = {};
            const size_t n = kid_app::ComposeDiary(ctx.diary, ctx.temperament, ids,
                                                   kid_app::kMaxDiaryLines);
            PostCareLines(ids, n);
            ESP_LOGI(TAG, "PET_CARE_DIARY lines=%u food=%u books=%u games=%u cares=%u habit=%d "
                     "game=%u grew=%u",
                     static_cast<unsigned>(n), static_cast<unsigned>(ctx.diary.last_food),
                     static_cast<unsigned>(ctx.diary.books), static_cast<unsigned>(ctx.diary.games),
                     static_cast<unsigned>(ctx.diary.cares), ctx.diary.habit_done ? 1 : 0,
                     static_cast<unsigned>(ctx.diary.last_game), static_cast<unsigned>(ctx.diary.grew));
        } else {
            PostCareClip(out.clip);
            ScheduleMenuPrompt(kid_app::MenuPromptClipForCareView(care_.View()));
        }
    }

    void PostCareClip(uint16_t clip) {
        if (!clip) return;
        if (clip >= kid_app::kGameToneBase) {  // a built-in tone
            PostGameClip(clip);
            return;
        }
        PostCareLines(&clip, 1);
    }

    void ApplyCareOutput(const kid_app::CareOutput& out) {
        PostCareClip(out.clip);
        if (out.week_lines) {
            uint16_t ids[kid_app::kMaxDiaryLines] = {};
            const size_t n = kid_app::ComposeWeeklyReview(care_.Week(), pet_service_.TemperamentNow(),
                                                          ids, kid_app::kMaxDiaryLines);
            PostCareLines(ids, n);
            ESP_LOGI(TAG, "PET_CARE_WEEK lines=%u eat=%u care=%u play=%u habit=%u",
                     static_cast<unsigned>(n), static_cast<unsigned>(care_.Week().eat_days),
                     static_cast<unsigned>(care_.Week().care_days),
                     static_cast<unsigned>(care_.Week().play_days),
                     static_cast<unsigned>(care_.Week().habit_days));
        }
        if (out.record) {
            kid_app::CareEvent e = out.event;
            e.id = 0;       // the Pet worker assigns the next local id
            e.minute = 0;   // and the RTC minute
            const bool posted = pet_service_.PostCare(e);
            // Feeding is also the V2 durable Feed (interaction count, today's
            // feeds, hearts and the yummy line): posted once the care picture
            // is gone (FinishCareFeed), so they play on the home screen.
            if (e.kind == kid_app::CareEventKind::Fed) care_feed_pending_ = true;
            ESP_LOGI(TAG, "PET_CARE_RECORD kind=%u src=%u slot=%u option=%u posted=%d",
                     static_cast<unsigned>(e.kind), static_cast<unsigned>(e.source),
                     static_cast<unsigned>(e.slot), static_cast<unsigned>(e.option), posted ? 1 : 0);
        }
        if (out.finished) {
            const auto kind = care_.Kind();
            ESP_LOGI(TAG, "PET_CARE_END kind=%s next=%s sleep=%d", kid_app::CareKindName(kind),
                     kid_app::CareKindName(out.next), out.sleep ? 1 : 0);
            if (out.next != kid_app::CareKind::None) {  // bedtime: tidy -> diary -> lullaby
                menu_prompt_scheduler_.Cancel();
                StartCare(out.next);
                return;
            }
            if (out.song) {  // V9 S4: the child chose the lullaby (10 min, then sleep)
                care_motion_.store(false);
                if (!StartSound(SoundKind::Songs, true)) StartCare(kid_app::CareKind::Lull);
                return;
            }
            if (out.story) {  // V9 B4: the child chose the bedtime story (bedtime mode, then sleep)
                if (!StartBedtimeStory()) StartCare(kid_app::CareKind::Lull);
                return;
            }
            const bool bedtime = out.sleep && BedtimeRitualAllowed();
            EndGame("care", !bedtime);  // also posts a chosen meal (FinishCareFeed)
            if (bedtime) {
                HandleSleepAction(sleep_flow_.Request(NowMs()));
                return;
            }
            if (sticker_news_.exchange(false)) {
                const uint16_t news = kid_app::CarePhraseId(kid_app::CareLine::StickerNew, 0,
                                                            pet_service_.TemperamentNow());
                PostCareLines(&news, 1);
            }
            return;
        }
        if (!out.redraw) return;
        {
            SceneStateLock lock(scene_state_mutex_);
            if (game_active_.load() && game_mode_ == GameMode::Care) PublishGameSceneLocked();
        }
        ScheduleMenuPrompt(kid_app::MenuPromptClipForCareView(care_.View()));
    }

    // ---- V8 sound activities: parrot, songs, tooth brushing, hand washing ----
    // Inside the V4-06 game frame like the mic games: the same SceneKind::Game
    // scene (GameView `sound` subtype, kid_app/sound_view.h), the same
    // GameActive() guards, no new SceneKind. The rules live in kid_app
    // (parrot_session / song_player / routine_timer, host-tested); this is
    // only the wiring. Opened from the activity list (GameChoice::Parrot /
    // Songs / ToothBrush / HandWash) or by the voice proposals; BOOT (talk)
    // and PWR (sleep) end them like any game (UpdateGame / HandleSleepAction).
    //
    // PRIVACY (parrot): the child's voice exists only in parrot_buffer_ (RAM,
    // PSRAM, allocated when the parrot opens, wiped and freed when it ends)
    // and in the 20 ms staging block of the playback task (scrubbed after
    // every hand-over). The raw frame tap (scripts/v8_mic_frame_tap_patch.py)
    // is armed only while the child holds the dial centre; nothing is written
    // to flash or TF, logged or sent (only sample COUNTS are logged).
    enum class SoundKind : uint8_t { None, Parrot, Songs, Brush, Wash };
    SoundKind sound_kind_ = SoundKind::None;          // pet_input
    kid_app::ParrotSession parrot_;                   // under parrot_mutex_
    kid_app::SongPlayer songs_;                       // pet_input only
    kid_app::RoutineTimer routine_;                   // pet_input only
    kid_app::FreertosSongWorker song_worker_;
    kid_app::GameView sound_published_{};             // pet_input
    std::mutex parrot_mutex_;
    int16_t* parrot_buffer_ = nullptr;                // pet_input (alloc / free)
    std::atomic<bool> parrot_holding_{false};         // the dial centre edges belong to the parrot
    std::atomic<uint32_t> parrot_play_gen_{0};
    bool parrot_up_pending_ = false;                  // pet_input: debounce of the release
    uint32_t parrot_up_at_ms_ = 0;
    uint32_t parrot_takes_ = 0;
    std::atomic<uint8_t> song_volume_{100};

    static bool SongAudioBegin(uint64_t token, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self) return false;
        // Wait until pet_prompt has drained any queued StopPrompt()/menu prompt,
        // so pet_prompt's CancelLocalStoryPcm() cannot kill the song session.
        if (self->prompt_playing_.load() ||
            !kid_app::PromptSeqReached(self->prompt_done_seq_.load(),
                                       self->prompt_post_seq_.load())) {
            return false;
        }
        return StoryAudioBegin(token, context);
    }
    static bool SongAudioPush(uint64_t token, const int16_t* pcm, size_t count, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self || !self->pet_mode_.load() || self->sleep_active_.load() ||
            Application::GetInstance().GetDeviceState() != kDeviceStateIdle)
            return false;
        // StoryVolumePct() already applies the parent cap and quiet-hours ceiling.
        // Undo SongPlayer's duplicate kQuietVolumePct factor so quiet-hours lullabies
        // stay audible at the parent's quiet ceiling while preserving the 30 s fade-out.
        uint32_t fade_pct = self->song_volume_.load();
        if (self->quiet_hours_.load() && kid_app::SongPlayer::kQuietVolumePct > 0) {
            fade_pct = fade_pct * 100u / kid_app::SongPlayer::kQuietVolumePct;
            if (fade_pct > 100u) fade_pct = 100u;
        }
        const uint32_t pct = static_cast<uint32_t>(self->StoryVolumePct()) * fade_pct / 100u;
        if (count > self->song_scaled_.size()) return false;
        for (size_t i = 0; i < count; ++i) self->song_scaled_[i] = pcm[i];
        kid_app::ScalePcm(self->song_scaled_.data(), count, static_cast<uint8_t>(pct));
        return Application::GetInstance().GetAudioService().TryQueueLocalStoryPcm(
            token, self->song_scaled_.data(), count);
    }
    static void SongAudioCancel(void*) {
        Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
    }
    static void ParrotFrameSink(void* context, const int16_t* mono, size_t samples) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        std::lock_guard<std::mutex> lock(self->parrot_mutex_);
        self->parrot_.Feed(mono, samples);
    }

    kid_app::ParrotContext ParrotCtx() {
        kid_app::ParrotContext c;
        c.quiet_hours = quiet_hours_.load();
        c.low_battery = battery_.LowPower();
        c.voice_active = Application::GetInstance().GetDeviceState() != kDeviceStateIdle;
        return c;
    }

    kid_app::GameView SoundViewNow() {
        const uint32_t now = NowMs();
        switch (sound_kind_) {
            case SoundKind::Parrot: {
                std::lock_guard<std::mutex> lock(parrot_mutex_);
                return kid_app::ParrotGameView(parrot_.View());
            }
            case SoundKind::Songs: return kid_app::SongGameView(songs_.View(now));
            case SoundKind::Brush:
            case SoundKind::Wash: return kid_app::RoutineGameView(routine_.View(now));
            case SoundKind::None: break;
        }
        return kid_app::GameView{};
    }

    // Caller holds scene_state_mutex_ (PublishGameSceneLocked).
    kid_app::GameView PublishableSoundView() {
        sound_published_ = SoundViewNow();
        return sound_published_;
    }

    // pet_input, every loop while a sound activity runs: publish when the
    // picture really changed (the planner then budgets the partial refresh).
    void PublishSoundIfChanged() {
        if (!game_active_.load() || game_mode_ != GameMode::Sound) return;
        const kid_app::GameView now_view = SoundViewNow();
        if (now_view == sound_published_) return;
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) PublishGameSceneLocked();
    }

    // The tones the routine cues use until the `routines` voice pack is read
    // by pet_prompt (tools/sound_extras.py; docs/V8_SOUND_AND_ROUTINES.md).
    static uint16_t RoutineCueTone(kid_app::RoutineCue cue) {
        return cue == kid_app::RoutineCue::Start    ? kid_app::kGameTonePrompt
               : cue == kid_app::RoutineCue::Middle ? kid_app::kMicClipBeat
                                                    : kid_app::GameArtTone(static_cast<uint16_t>(kid_app::GameArt::Star));
    }

    // pet_input. Songs on the card: every /sdcard/books/song_*.kpb and lullaby_*.kpb.
    void ScanSongs(kid_app::SongCatalog* catalog) {
        catalog->Clear();
        DIR* dir = opendir("/sdcard/books");
        if (!dir) return;
        while (const dirent* entry = readdir(dir)) {
            const size_t n = std::strlen(entry->d_name);
            if (n < 5 || n >= kid_app::kSongIdBytes + 4) continue;
            const char* ext = entry->d_name + n - 4;
            if (!(ext[0] == '.' && (ext[1] | 0x20) == 'k' && (ext[2] | 0x20) == 'p' && (ext[3] | 0x20) == 'b'))
                continue;
            char stem[kid_app::kSongIdBytes + 1] = {};
            for (size_t i = 0; i + 4 < n; ++i) {
                const char c = entry->d_name[i];
                stem[i] = (c >= 'A' && c <= 'Z') ? static_cast<char>(c + 32) : c;  // FAT may shout
            }
            catalog->Offer(stem);
        }
        closedir(dir);
    }

    // V9-3A: the built-in melodies are always on the list, card or no card.
    // Offered after the card scan: a card book with the same id wins.
    // (melody_synth.h comes in through freertos_song_worker.h.)
    static void AddBuiltinSongs(kid_app::SongCatalog* catalog) {
        for (size_t i = 0; i < kid_app::BuiltinMelodyCount(); ++i)
            catalog->OfferBuiltin(static_cast<uint8_t>(i), kid_app::BuiltinMelodyAt(i).id);
    }

    // bedtime (V9 S4, songs only): the ritual's lullaby, no list (OpenBedtime).
    // False when nothing opened; a bedtime caller then goes on to the lull.
    bool StartSound(SoundKind kind, bool bedtime = false) {
        menu_prompt_scheduler_.Cancel();
        if (kind == SoundKind::Parrot || kind == SoundKind::Brush || kind == SoundKind::Wash) {
            StopPrompt();
        }
        const uint32_t now = NowMs();
        kid_app::SongOutput song_out{};
        kid_app::ParrotOutput parrot_out{};
        kid_app::RoutineOutput routine_out{};
        bool ok = false;
        const char* name = "none";
        switch (kind) {
            case SoundKind::Parrot: {
                name = "parrot";
                // PSRAM only: 160 KB is too much for internal RAM.
                parrot_buffer_ = static_cast<int16_t*>(heap_caps_calloc(
                    kid_app::ParrotSession::kMaxSamples, sizeof(int16_t),
                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
                if (!parrot_buffer_) {
                    ESP_LOGW(TAG, "PET_SOUND_REFUSED kind=parrot reason=no_psram");
                    break;
                }
                {
                    std::lock_guard<std::mutex> lock(parrot_mutex_);
                    parrot_.Bind(parrot_buffer_, kid_app::ParrotSession::kMaxSamples);
                    ok = parrot_.Open(now, ParrotCtx(), &parrot_out);
                    if (!ok) parrot_.Bind(nullptr, 0);
                }
                if (!ok) {
                    heap_caps_free(parrot_buffer_);
                    parrot_buffer_ = nullptr;
                    ESP_LOGI(TAG, "PET_SOUND_REFUSED kind=parrot reason=%s",
                             kid_app::ParrotHintName(parrot_out.hint));
                } else {
                    parrot_holding_.store(true);
                    parrot_up_pending_ = false;
                }
                break;
            }
            case SoundKind::Songs: {
                name = "songs";
                kid_app::SongCatalog catalog;
                const bool mounted = sound_sd_.load() == kSoundSdMounted;
                if (mounted) ScanSongs(&catalog);
                AddBuiltinSongs(&catalog);
                kid_app::SongContext context;
                context.quiet_hours = quiet_hours_.load();
                context.low_battery = battery_.LowPower();
                context.voice_active = Application::GetInstance().GetDeviceState() != kDeviceStateIdle;
                context.card_mounted = mounted;
                ok = bedtime ? songs_.OpenBedtime(now, context, catalog, &song_out)
                             : songs_.Open(now, context, catalog, &song_out);
                if (ok && !song_worker_.Ready() &&
                    !song_worker_.Start("/sdcard/books", {&SongAudioBegin, &SongAudioPush, &SongAudioCancel}, this))
                    ESP_LOGW(TAG, "PET_SONG_AUDIO_UNAVAILABLE");
                song_volume_.store(songs_.VolumePct(now));
                if (ok)
                    ESP_LOGI(TAG, "PET_SONGS_OPEN count=%u quiet=%d card=%d",
                             static_cast<unsigned>(songs_.View(now).count), context.quiet_hours ? 1 : 0,
                             mounted ? 1 : 0);
                break;
            }
            case SoundKind::Brush:
            case SoundKind::Wash: {
                name = kind == SoundKind::Brush ? "brush" : "wash";
                if (battery_.LowPower()) {
                    ESP_LOGI(TAG, "PET_SOUND_REFUSED kind=%s reason=low_battery", name);
                    break;
                }
                const auto rkind = kind == SoundKind::Brush ? kid_app::RoutineKind::Brush
                                                            : kid_app::RoutineKind::Wash;
                const auto care = pet_service_.CareNow();
                const uint32_t day = local_day_.load();
                const bool habit_link = kid_app::RoutineLinksHabit(
                    rkind, care.GetHabit().habit, day && care.GetHabit().last_day == day,
                    local_minute_.load() != 0);
                ok = routine_.Open(rkind, now, quiet_hours_.load(), &routine_out, habit_link);
                break;
            }
            case SoundKind::None:
                break;
        }
        if (!ok) {
            if (!bedtime) EndGame("start_failed");
            return false;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            sound_kind_ = kind;
            game_mode_ = GameMode::Sound;
            game_active_.store(true);
            pet_mailbox_.game_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_SOUND_START kind=%s bedtime=%d", name, bedtime ? 1 : 0);
        if (bedtime) ApplySongOutput(song_out);  // OpenBedtime already asks for the book
        else if (kind == SoundKind::Songs) MaybeScheduleSongListPrompt();
        return true;
    }

    void StopSound() {
        switch (sound_kind_) {
            case SoundKind::Parrot: {
                parrot_holding_.store(false);
                parrot_play_gen_.fetch_add(1);  // the playback task stops at its next block
                Application::GetInstance().GetAudioService().SetMicFrameTap(false, nullptr, nullptr);
                Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
                {
                    std::lock_guard<std::mutex> lock(parrot_mutex_);
                    parrot_.Interrupt();
                    parrot_.Bind(nullptr, 0);  // wipes the buffer once more
                }
                if (parrot_buffer_) heap_caps_free(parrot_buffer_);
                parrot_buffer_ = nullptr;
                parrot_up_pending_ = false;
                break;
            }
            case SoundKind::Songs:
                songs_.Interrupt();
                if (song_worker_.Ready()) song_worker_.Close();
                Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
                break;
            case SoundKind::Brush:
            case SoundKind::Wash:
                routine_.Interrupt();
                break;
            case SoundKind::None:
                break;
        }
        sound_kind_ = SoundKind::None;
        sound_published_ = kid_app::GameView{};
    }

    static constexpr size_t kEngFollowMaxSamples = 16000u * 4u;  // 4 s @ 16 kHz in PSRAM

    int16_t* AllocEnglishFollowBuffer() {
        return static_cast<int16_t*>(heap_caps_calloc(
            kEngFollowMaxSamples, sizeof(int16_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    }

    void FreeEnglishFollowBuffer(int16_t*& buf) {
        if (!buf) return;
        std::memset(buf, 0, kEngFollowMaxSamples * sizeof(int16_t));
        heap_caps_free(buf);
        buf = nullptr;
    }

    // ---- parrot ----
    // pet_input: the raw dial-centre edge (InputTaskLoop does not give it to
    // InputHub while the parrot is open, so its 1 s "home" long press and the
    // parent combo cannot fire while the child talks).
    void HandleParrotEdge(bool down) {
        const uint32_t now = NowMs();
        if (down) {
            if (parrot_up_pending_) {  // contact chatter: the same hold continues
                parrot_up_pending_ = false;
                return;
            }
            kid_app::ParrotOutput out;
            {
                std::lock_guard<std::mutex> lock(parrot_mutex_);
                out = parrot_.Hold(true, now, ParrotCtx(), parrot_takes_++);
            }
            ApplyParrotOutput(out);
        } else {
            parrot_up_pending_ = true;
            parrot_up_at_ms_ = now + 120;  // the hub's bounce window
        }
    }

    void UpdateParrot() {
        const uint32_t now = NowMs();
        kid_app::ParrotOutput out;
        if (parrot_up_pending_ && static_cast<int32_t>(now - parrot_up_at_ms_) >= 0) {
            parrot_up_pending_ = false;
            std::lock_guard<std::mutex> lock(parrot_mutex_);
            out = parrot_.Hold(false, now, ParrotCtx(), 0);
        } else {
            std::lock_guard<std::mutex> lock(parrot_mutex_);
            out = parrot_.Tick(now);
        }
        ApplyParrotOutput(out);
    }

    void ApplyParrotOutput(const kid_app::ParrotOutput& out) {
        auto& audio = Application::GetInstance().GetAudioService();
        if (out.start_mic) {
            audio.SetMicFrameTap(true, &ParrotFrameSink, this);
            ESP_LOGI(TAG, "PET_PARROT_REC armed=1");
            unsigned voice = 0;  // V9: which voice card (a number, never audio)
            {
                std::lock_guard<std::mutex> lock(parrot_mutex_);
                voice = parrot_.View().choice;
            }
            ESP_LOGI(TAG, "PET_PARROT_VOICE voice=%u", voice);
        }
        if (out.stop_audio) {  // V9: a dial turn while it plays: stop now (already wiped)
            parrot_play_gen_.fetch_add(1);  // the playback task stops at its next block
            audio.CancelLocalStoryPcm();
            ESP_LOGI(TAG, "PET_PARROT_STOP");
        }
        if (out.stop_mic) {
            audio.SetMicFrameTap(false, nullptr, nullptr);
            size_t samples = 0;
            {
                std::lock_guard<std::mutex> lock(parrot_mutex_);
                samples = parrot_.Recorded();
            }
            ESP_LOGI(TAG, "PET_PARROT_REC armed=0 samples=%u", static_cast<unsigned>(samples));
        }
        if (out.hint != kid_app::ParrotHint::None)
            ESP_LOGI(TAG, "PET_PARROT_HINT hint=%s", kid_app::ParrotHintName(out.hint));
        if (out.play) StartParrotPlayback();
        if (out.leave) EndGame("parrot_done");
    }

    // One short task per take: Render -> software volume -> the single
    // AudioService PCM queue (like the prompts); the staging block is
    // scrubbed after every hand-over and at the end.
    void StartParrotPlayback() {
        parrot_play_gen_.fetch_add(1);
        auto psram_fn = [](void* context) {
            auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
            self->ParrotPlayLoop();
            vTaskDeleteWithCaps(nullptr);
        };
        auto dram_fn = [](void* context) {
            auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
            self->ParrotPlayLoop();
            vTaskDelete(nullptr);
        };
        if (xTaskCreateWithCaps(psram_fn, "pet_parrot", 4096, this, 2, nullptr,
                                MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS &&
            xTaskCreate(dram_fn, "pet_parrot", 4096, this, 2, nullptr) != pdPASS) {
            std::lock_guard<std::mutex> lock(parrot_mutex_);
            parrot_.PlaybackRefused();
            ESP_LOGW(TAG, "PET_PARROT_PLAY_FAILED reason=task");
        }
    }

    void ParrotPlayLoop() {
        const uint32_t gen = parrot_play_gen_.load();
        auto& audio = Application::GetInstance().GetAudioService();
        const uint64_t session = (uint64_t{0x50415252u} << 32) | gen;  // "PARR"
        int16_t chunk[480];
        size_t total = 0;
        {
            std::lock_guard<std::mutex> lock(parrot_mutex_);
            total = parrot_.PlaybackSamples();
        }
        bool started = false;
        for (int i = 0; i < 250 && !started; ++i) {  // wait for any trailing prompt to drain
            if (parrot_play_gen_.load() != gen || !PromptAllowed(false)) break;
            if (!prompt_playing_.load() &&
                kid_app::PromptSeqReached(prompt_done_seq_.load(), prompt_post_seq_.load())) {
                started = audio.BeginLocalStoryPcm(session);
            }
            if (!started) vTaskDelay(pdMS_TO_TICKS(10));
        }
        size_t offset = 0;
        bool failed = !started;
        while (started && offset < total) {
            if (parrot_play_gen_.load() != gen) {
                failed = true;
                break;
            }
            size_t n = 0;
            {
                std::lock_guard<std::mutex> lock(parrot_mutex_);
                n = parrot_.Render(offset, chunk, 480);  // wipes with the last block
            }
            if (n == 0) {
                failed = offset < total;
                break;
            }
            const uint8_t volume = PromptVolumePct();
            kid_app::ScalePcm(chunk, n, volume);
            int stalls = 0;
            while (!audio.TryQueueLocalStoryPcm(session, chunk, n)) {
                if (parrot_play_gen_.load() != gen || !PromptAllowed(false) || ++stalls > 50) {
                    failed = true;
                    break;
                }
                vTaskDelay(pdMS_TO_TICKS(10));
            }
            kid_app::ParrotSession::Scrub(chunk, n);
            if (failed) break;
            offset += n;
        }
        kid_app::ParrotSession::Scrub(chunk, 480);
        if (failed && parrot_play_gen_.load() == gen) {
            std::lock_guard<std::mutex> lock(parrot_mutex_);
            parrot_.PlaybackRefused();  // refused / stuck: wipe, ready again
        }
        ESP_LOGI(TAG, "PET_PARROT_PLAY samples=%u done=%d", static_cast<unsigned>(total), failed ? 0 : 1);
    }

    void MaybeScheduleSongListPrompt() {
        if (!songs_.Active()) return;
        const auto view = songs_.View(NowMs());
        if (view.phase == kid_app::SongPhase::List && view.count > 0) {
            ScheduleMenuPrompt(kid_app::MenuPromptClipForSongId(songs_.Chosen().id));
        }
    }

    // ---- songs ----
    void ApplySongOutput(const kid_app::SongOutput& out) {
        if (out.hint != kid_app::SongHint::None)
            ESP_LOGI(TAG, "PET_SONGS_HINT hint=%s", kid_app::SongHintName(out.hint));
        if (out.load || out.play_page || out.leave) {
            menu_prompt_scheduler_.Cancel();
        }
        if (out.load || out.leave ||
            (out.play_page && (prompt_playing_.load() ||
                               (prompt_queue_ && uxQueueMessagesWaiting(prompt_queue_) > 0)))) {
            StopPrompt();
        }
        if (out.stop_audio) {
            if (song_worker_.Ready()) song_worker_.Stop();
            Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
        }
        if (out.load) {
            const char* id = songs_.Chosen().id;
            const uint8_t builtin = songs_.Chosen().builtin;
            const bool opened = song_worker_.Ready() &&
                                (builtin ? song_worker_.OpenBuiltin(static_cast<uint8_t>(builtin - 1))
                                         : song_worker_.Open(id));
            ESP_LOGI(TAG, "PET_SONGS_LOAD id=%s ok=%d builtin=%d", id, opened ? 1 : 0, builtin ? 1 : 0);
            if (!opened) ApplySongOutput(songs_.Loaded(0, NowMs()));
        }
        if (out.play_page) {
            ESP_LOGI(TAG, "PET_SONGS_PLAY page=%u/%u bedtime=%d", static_cast<unsigned>(out.play_page),
                     static_cast<unsigned>(songs_.Pages()), songs_.Bedtime() ? 1 : 0);
            if (song_worker_.Ready()) song_worker_.Play(out.play_page);
        }
        if (out.sleep_now) {
            ESP_LOGI(TAG, "PET_SONGS_TIMER_DONE");
            HandleSleepAction(sleep_flow_.Request(NowMs()));  // the one sleep flow (3 s to cancel)
        }
        if (out.leave && game_active_.load()) EndGame("songs_done");
    }

    void UpdateSongs() {
        const uint32_t now = NowMs();
        if (quiet_hours_.load() != songs_.Quiet()) ApplySongOutput(songs_.SetQuiet(quiet_hours_.load(), now));
        if (!game_active_.load() || sound_kind_ != SoundKind::Songs) return;
        uint16_t value = 0;
        switch (song_worker_.TakeEvent(&value)) {
            case kid_app::FreertosSongWorker::Event::Opened:
                ApplySongOutput(songs_.Loaded(value > 255 ? 255 : static_cast<uint8_t>(value), now));
                break;
            case kid_app::FreertosSongWorker::Event::OpenFailed:
                ApplySongOutput(songs_.Loaded(0, now));
                break;
            case kid_app::FreertosSongWorker::Event::PageDone:
                ApplySongOutput(songs_.PageFinished(now));
                break;
            case kid_app::FreertosSongWorker::Event::None:
                break;
        }
        if (!game_active_.load() || sound_kind_ != SoundKind::Songs) return;
        song_volume_.store(songs_.VolumePct(now));
        ApplySongOutput(songs_.Tick(now));
    }

    // ---- brushing / washing ----
    void ApplyRoutineOutput(const kid_app::RoutineOutput& out) {
        if (out.cue != kid_app::RoutineCue::None) PostGameClip(RoutineCueTone(out.cue));
        if (out.completed) {
            // One Device-source care interaction (the dial press started it).
            // Voice / Network never produce one.
            kid_app::RoutineCareRecord record;
            if (routine_.TakeRecord(&record)) {
                kid_app::CareEvent care_event{};
                bool posted = false;
                if (kid_app::RoutineCareEvent(record, kid_app::kLocalEventBit, 0, &care_event)) {
                    care_event.id = 0;
                    care_event.minute = 0;
                    posted = pet_service_.PostCare(care_event);
                }
                ESP_LOGI(TAG, "PET_CARE_ROUTINE kind=%s seconds=%u source=device posted=%d",
                         kid_app::RoutineKindName(record.kind),
                         static_cast<unsigned>(record.seconds), posted ? 1 : 0);
            }
        }
        if (out.leave && game_active_.load()) {
            if (out.tick_habit || out.prompt_habit) {
                StopSound();
                StartCare(kid_app::CareKind::Habit);
                if (out.tick_habit && care_.Active()) {
                    menu_prompt_scheduler_.Cancel();
                    ApplyCareOutput(care_.Input(kid_app::GameInput::Press, NowMs()));
                }
                return;
            }
            EndGame("routine_done");
            if (sticker_news_.exchange(false)) {
                const uint16_t news = kid_app::CarePhraseId(kid_app::CareLine::StickerNew, 0,
                                                            pet_service_.TemperamentNow());
                PostCareLines(&news, 1);
            }
        }
    }

    // pet_input: the dial while a sound activity runs.
    void HandleSoundInput(kid_app::GameInput input) {
        const uint32_t now = NowMs();
        switch (sound_kind_) {
            case SoundKind::Parrot: {
                kid_app::ParrotOutput out;
                {
                    std::lock_guard<std::mutex> lock(parrot_mutex_);
                    out = parrot_.Input(input, now);
                }
                ApplyParrotOutput(out);
                break;
            }
            case SoundKind::Songs:
                ApplySongOutput(songs_.Input(input, now));
                if (game_active_.load() && sound_kind_ == SoundKind::Songs)
                    MaybeScheduleSongListPrompt();
                break;
            case SoundKind::Brush:
            case SoundKind::Wash:
                ApplyRoutineOutput(routine_.Input(input, now));
                break;
            case SoundKind::None:
                break;
        }
        PublishSoundIfChanged();
    }

    // pet_input, every loop (UpdateGame has already ended the activity for a
    // voice session or Pet mode off).
    void UpdateSound() {
        switch (sound_kind_) {
            case SoundKind::Parrot: UpdateParrot(); break;
            case SoundKind::Songs: UpdateSongs(); break;
            case SoundKind::Brush:
            case SoundKind::Wash:
                ApplyRoutineOutput(routine_.Tick(NowMs()));
                break;
            case SoundKind::None:
                break;
        }
        PublishSoundIfChanged();
    }

'''
