#!/usr/bin/env python3
"""Overlay the first pet ePaper demonstration onto a pinned XiaoZhi firmware tree.

Run this only in a disposable checkout that passed P0 SHA verification.
No flashing, erasing or network I/O. Narrow edits only to the Waveshare board,
its CustomEpdDisplay class and main's component dependency.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "version-lock.json").read_text(encoding="utf-8"))
BOARD_REL = "main/boards/waveshare/esp32-s3-epaper-3.97"


def once(text: str, before: str, after: str, label: str) -> str:
    count = text.count(before)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one anchor; found {count}")
    return text.replace(before, after, 1)


def patch_main_cmake(text: str) -> str:
    return once(
        text, "                    PRIV_REQUIRES\n                        esp_pm",
        "                    PRIV_REQUIRES\n                        kid_app\n                        esp_pm",
        "main/CMakeLists.txt",
    )


# Display & SSD1677 EPD bench overlay extracted to reduce hotspot conflicts.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.p1_epd_bench_patch import (  # noqa: E402
    DISPLAY_IMPL,
    patch_display_cc,
    patch_display_h,
    patch_display_transport_cc,
    patch_display_transport_h,
    patch_display_voice_h,
)


BOARD_WORKER = r'''
    // Opt-in child pet runtime for experimental firmware only. Stock OTA0
    // remains pristine; this code is overlaid only in a disposable checkout.
    // V3-06: while the parent menu is open only its own frames reach the
    // panel. Pet commits, voice faces and power pictures still update
    // last_pet_scene_ and come back when the menu closes. Opening and
    // closing flip the gate under scene_state_mutex_, like every publish.
    // V4-06: the same for a mini game (game_only, only Game frames).
    struct GatedSceneMailbox : kid_app::FreertosPetSceneMailbox {
        std::atomic<bool> parent_only{false};
        std::atomic<bool> game_only{false};
        bool Publish(const kid_app::SceneModel& scene) {
            if (parent_only.load() && scene.kind != kid_app::SceneKind::Parent) return false;
            // V8: care activities, the diary and the album run in the game frame.
            if (game_only.load() && scene.kind != kid_app::SceneKind::Game &&
                scene.kind != kid_app::SceneKind::Care)
                return false;
            return kid_app::FreertosPetSceneMailbox::Publish(scene);
        }
    };
    GatedSceneMailbox pet_mailbox_;
    // The one owner of pet state, V5 memory and V3-06 parent settings: the
    // atomic ledger (kid_pet_sync), see StartPetLedger().
    kid_app::FreertosAtomicPetService pet_service_;
    // V5_V6 §11.2: the PetLearning link (pairing, state snapshots, server
    // commands) on its own task. It reads ledger copies only and hands
    // commands to the Pet task (PostCommand); see StartServerSync().
    kid_app::FreertosServerSyncWorker server_sync_{pet_service_};
    std::atomic<uint8_t> sync_battery_pct_{0};    // last PMIC reading for snapshots
    std::atomic<bool> sync_charging_{false};
    // V14 live outdoor weather pushed by server state-sync reply (Home scene only).
    std::atomic<uint8_t> home_weather_icon_{0};
    std::atomic<int8_t> home_weather_temp_c_{127};
    // V15 parent voice-mailbox unread count pushed by server state-sync reply (Home scene only).
    std::atomic<uint8_t> home_unread_mail_{0};
    // 500 ms pacing: full refreshes are only triggered by scene changes or
    // the planner's ghosting limit; highlights use partial refreshes.
    kid_app::FreertosPetDisplayWorker pet_display_worker_{pet_mailbox_, 500};
    SemaphoreHandle_t pet_screen_mutex_ = nullptr;
    std::atomic<bool> pet_mode_{false};
    std::atomic<bool> pet_boot_opening_{false};
    std::atomic<bool> pet_toggle_busy_{false};
    std::atomic<bool> pet_runtime_ready_{false};
    std::atomic<kid_app::PetMode> pet_event_mode_{kid_app::PetMode::Idle};
    std::atomic<uint32_t> last_pet_scene_{0};
    kid_app::HomeMenu home_menu_;              // pet_input task only
    std::atomic<uint8_t> home_selection_{kid_app::HomeMenu::kDefaultIndex};
    kid_app::RefreshPlanner refresh_planner_;  // kid_epd task only
    std::atomic<bool> planner_reset_{false};
    // Short animations, idle blink and deferred ghosting cleanup. Idle()/
    // SceneShown()/FrameShown() run on kid_epd; Request()/Reset() come from
    // other tasks, so every call takes anim_mutex_ (never held while drawing).
    kid_app::PetAnimationDirector anim_director_;
    SemaphoreHandle_t anim_mutex_ = nullptr;

    void RequestAnimation(kid_app::Animation animation, const kid_app::SceneModel& target) {
        if (ParentMenuOpen()) return;  // V3-06: nothing plays over the parent menu
        if (GameActive()) return;      // V4-06: nor over a mini game
        SceneStateLock lock(anim_mutex_);
        anim_director_.Request(animation, target, NowMs());
    }

    // Host-tested layout lives in kid_app::PackScene / UnpackScene.
    static uint32_t PackPetScene(const kid_app::SceneModel& scene) {
        return kid_app::PackScene(scene);
    }
    kid_app::SceneModel UnpackPetScene(uint32_t bits) const {
        auto scene = kid_app::UnpackScene(bits);
        // V9: the shelf's covers are not in the packed word.
        if (scene.kind == kid_app::SceneKind::Shelf) scene.shelf = shelf_view_;
        return scene;
    }

    // Guards pet_event_mode_ + last_pet_scene_ + home_selection_ + the
    // mailbox publish as one step, shared by the pet and input tasks, so a
    // stale expression or a highlight different from the selected item
    // can never be the last frame published.
    SemaphoreHandle_t scene_state_mutex_ = nullptr;
    struct SceneStateLock {
        explicit SceneStateLock(SemaphoreHandle_t m) : mutex(m) {
            if (mutex) xSemaphoreTake(mutex, portMAX_DELAY);
        }
        ~SceneStateLock() {
            if (mutex) xSemaphoreGive(mutex);
        }
        SemaphoreHandle_t mutex;
    };

    static bool StoryAudioBegin(uint64_t token, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self || !self->pet_mode_.load() || self->sleep_active_.load() ||
            Application::GetInstance().GetDeviceState() != kDeviceStateIdle)
            return false;
        if (self->prompt_playing_.load() ||
            !kid_app::PromptSeqReached(self->prompt_done_seq_.load(),
                                       self->prompt_post_seq_.load())) {
            return false;
        }
        return Application::GetInstance().GetAudioService().BeginLocalStoryPcm(token);
    }
    static bool StoryAudioPush(uint64_t token, const int16_t* pcm,
                               size_t count, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self || !self->pet_mode_.load() || self->sleep_active_.load() ||
            Application::GetInstance().GetDeviceState() != kDeviceStateIdle)
            return false;
        // V3-06: the parent volume cap (and the quiet-hours ceiling) limits
        // narration in software; XiaoZhi's codec volume is never changed.
        const uint8_t pct = self->StoryVolumePct();
        if (pct < 100) {
            if (count > self->story_scaled_.size()) return false;
            for (size_t i = 0; i < count; ++i) self->story_scaled_[i] = pcm[i];
            kid_app::ScalePcm(self->story_scaled_.data(), count, pct);
            pcm = self->story_scaled_.data();
        }
        return Application::GetInstance().GetAudioService().TryQueueLocalStoryPcm(
            token, pcm, count);
    }
    static void StoryAudioCancel(void*) {
        Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
    }

    // Draws one frame. Caller holds pet_screen_mutex_ and checked pet_mode_.
    // source: gate (published scene), anim (director frame), cleanup,
    // status (new status readings on the displayed scene).
    bool DrawPetFrameLocked(const kid_app::SceneModel& base, const char* source,
                            const kid_app::StatusBar* status = nullptr) {
        // V2-05: the home status band keeps what the panel shows unless this
        // is a status refresh; a full refresh picks up the newest readings
        // for free. Published scenes never carry a status (UnpackScene).
        kid_app::SceneModel scene = base;
        scene.status = scene.kind != kid_app::SceneKind::Home ? kid_app::StatusBar{}
                       : status                              ? *status
                                                             : status_shown_;
        // V8: clothes, room, need bubble and festival prop (home only, never
        // packed): always the newest look.
        scene.look = scene.kind == kid_app::SceneKind::Home
                         ? kid_app::UnpackLook(home_look_.load())
                         : kid_app::HomeLook{};
        if (scene.kind == kid_app::SceneKind::Home) {
            scene.home_wish_ready = home_wish_ready_.load();
            scene.weather_icon = home_weather_icon_.load();
            scene.weather_temp_c = home_weather_temp_c_.load();
            scene.unread_mail = home_unread_mail_.load();
        }
        if (GuideActiveAllowed() && scene.hint == kid_app::ActionHint::None &&
            (scene.kind == kid_app::SceneKind::Home ||
             scene.kind == kid_app::SceneKind::Shelf ||
             scene.kind == kid_app::SceneKind::Game ||
             scene.kind == kid_app::SceneKind::Care)) {
            scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
        }
        bool okay = false;
        const uint32_t epd_started_ms = NowMs();
        kid_app::RefreshMode mode = kid_app::RefreshMode::Full;
        // V4-05: anything else on the panel (or Pet mode left) means the
        // next book frame starts with a full page again.
        if (scene.kind != kid_app::SceneKind::Reader || planner_reset_.load())
            book_panel_valid_ = false;
        // No book (no card / no such book): the "no book" picture is a
        // plain scene (ShowPetScene), never a card read.
        if (scene.kind == kid_app::SceneKind::Reader && story_sd_.Ready() &&
            kid_app::BookMissingOf(scene) == kid_app::BookMissing::None) {
            // V4-05: grey / 1-bit page and the question cards from the card.
            // Only speak after EPD shows a validated book page: book_shown_
            // tells the reader on pet_input (BookReader::OnShown), which
            // starts the narration; the end picture, a page outside the
            // book or a failure falls back to the placeholder, quietly.
            okay = DrawBookLocked(scene, &mode);
            if (okay) book_shown_.store(PackPetScene(scene));
            else if (story_pcm_.Ready()) story_pcm_.Stop();
        }
        // Missing SD or a page outside a reviewed book falls back to
        // the pre-existing monochrome reader placeholder.
        if (planner_reset_.exchange(false)) refresh_planner_.ForceFull();
        if (!okay) {
            mode = refresh_planner_.Plan(scene);
            if (mode == kid_app::RefreshMode::Full) scene.status = NewestStatus(scene.kind);
            okay = mode == kid_app::RefreshMode::Partial
                       ? display_->ShowPetSceneFast(scene)
                       : display_->ShowPetScene(scene);
        }
        refresh_planner_.Completed(scene, mode, okay);
        if (okay && scene.kind == kid_app::SceneKind::Game && scene.game.result_frame)
            quiz_result_shown_.store(scene.game.result_frame);
        if (okay && scene.kind == kid_app::SceneKind::Home) {
            status_shown_ = scene.status;
            look_shown_ = scene.look;  // V8
        }
        // The sleep cancel window starts once the final picture (all three
        // Z letters, ScenePose::Still) is on the panel.
        if (okay && scene.kind == kid_app::SceneKind::Sleep &&
            scene.pose == kid_app::ScenePose::Still) {
            const uint32_t shown_ms = NowMs();
            sleep_shown_ms_.store(shown_ms ? shown_ms : 1);
            ESP_LOGI(TAG, "PET_SLEEP_SHOWN");
        }
        // V1-08 / V2-06: refresh duration per mode; ghosting by eye.
        ESP_LOGI(TAG, "PET_DIAG_EPD kind=%d page=%u sel=%u mode=%s ok=%d ms=%u n=%u "
                 "pose=%u src=%s rail=%u pet=%u status=%u",
                 static_cast<int>(scene.kind), scene.book_page, scene.home_selection,
                 mode == kid_app::RefreshMode::Partial ? "partial" : "full", okay ? 1 : 0,
                 static_cast<unsigned>(NowMs() - epd_started_ms),
                 static_cast<unsigned>(++epd_refreshes_), static_cast<unsigned>(scene.pose),
                 source, refresh_planner_.RailPartials(), refresh_planner_.PetPartials(),
                 refresh_planner_.StatusPartials());
        return okay;
    }

    static bool PetRender(const kid_app::SceneModel& scene, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self || !self->pet_screen_mutex_ ||
            xSemaphoreTake(self->pet_screen_mutex_, pdMS_TO_TICKS(30000)) != pdTRUE) {
            return false;
        }
        // This mutex also serializes ExitPetPreview, so no late pet frame
        // can overwrite the original XiaoZhi LVGL screen after exit.
        bool okay = false;
        if (self->pet_mode_.load()) okay = self->DrawPetFrameLocked(scene, "gate");
        xSemaphoreGive(self->pet_screen_mutex_);
        if (okay) {
            SceneStateLock lock(self->anim_mutex_);
            self->anim_director_.SceneShown(scene, NowMs());
        }
        return okay;
    }

    // kid_epd, ~every 100 ms while no published scene is waiting.
    static void PetIdle(const kid_app::SceneModel& displayed, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self || !self->pet_mode_.load()) return;
        // Blink and cleanup only on a quiet, awake Pet home screen (never
        // on a voice face, also while it lingers for its minimum dwell).
        const bool ambient = !self->sleep_active_.load() && !self->napping_.load() &&
                             !self->morning_shown_.load() &&
                             displayed.kind == kid_app::SceneKind::Home &&
                             Application::GetInstance().GetDeviceState() == kDeviceStateIdle &&
                             self->voice_face_.load() == 0;
        kid_app::DirectorStep step{};
        {
            SceneStateLock lock(self->anim_mutex_);
            step = self->anim_director_.Idle(displayed, NowMs(), ambient,
                                             self->refresh_planner_.NeedsCleanup());
        }
        if (step.kind == kid_app::DirectorStep::Kind::None) {
            if (ambient) self->MaybeRefreshStatus(displayed);
            if (ambient) self->MaybeRefreshLook(displayed);  // V8
            return;
        }
        if (xSemaphoreTake(self->pet_screen_mutex_, pdMS_TO_TICKS(1000)) != pdTRUE) return;
        const bool cleanup = step.kind == kid_app::DirectorStep::Kind::Cleanup;
        bool okay = false;
        if (self->pet_mode_.load()) {
            if (cleanup) {
                ESP_LOGI(TAG, "PET_EPD_CLEANUP rail=%u pet=%u", self->refresh_planner_.RailPartials(),
                         self->refresh_planner_.PetPartials());
                self->refresh_planner_.ForceFull();
            }
            okay = self->DrawPetFrameLocked(step.scene, cleanup ? "cleanup" : "anim");
        }
        xSemaphoreGive(self->pet_screen_mutex_);
        SceneStateLock lock(self->anim_mutex_);
        if (cleanup) {
            self->anim_director_.SceneShown(step.scene, NowMs());
            return;
        }
        self->anim_director_.FrameShown(NowMs(), okay);
        ESP_LOGI(TAG, "PET_ANIM_FRAME anim=%s pose=%u ok=%d last=%d",
                 kid_app::AnimationName(step.animation), static_cast<unsigned>(step.scene.pose),
                 okay ? 1 : 0, step.last ? 1 : 0);
        if (step.last) ESP_LOGI(TAG, "PET_ANIM_DONE name=%s", kid_app::AnimationName(step.animation));
    }

    static void PetCommitted(const kid_app::PetEvent& event,
                              kid_app::CommitResult outcome,
                              const kid_app::PetEffects& effects,
                              const kid_app::PetSnapshot& snapshot, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        // "Home" from the reader could not be saved (dropped after retries):
        // still show home, or the dial would stay in a dead reader.
        if (self && kid_app::StoryEscapeNeeded(event.action, outcome))
            self->EscapeStoryHome("persist");
        if (!self || outcome != kid_app::CommitResult::Committed) return;
        // Suspend the old page immediately when a new page/scene is
        // committed. The new page starts only after the slow EPD refresh.
        if (self->story_pcm_.Ready() &&
            (snapshot.mode != kid_app::PetMode::Story || effects.repaint)) {
            // Invalidate queued audio now, not after the slower SD feeder
            // wakes up. A previously spoken page must not overlap EPD.
            StoryAudioCancel(self);
            self->story_pcm_.Stop();
        }
        {
            SceneStateLock lock(self->scene_state_mutex_);
            auto scene = kid_app::PetScenePresenter::Present(snapshot);
            scene.home_selection = self->home_selection_.load();
            // V4-05: the open book owns the reader picture (page, question).
            if (scene.kind == kid_app::SceneKind::Reader) scene = self->BookSceneLocked();
            self->last_pet_scene_.store(PackPetScene(scene));
            if (!self->selftest_seen_.load() && scene.kind == kid_app::SceneKind::Home)
                scene.hint = kid_app::InferSceneActionHint(scene, self->GuideEnvNow());
            if (effects.repaint && !self->sleep_active_.load())
                self->pet_mailbox_.Publish(self->WithVoiceFace(scene));
            // Mode after scene: the input task never sees a home mode
            // paired with a stale reader scene.
            self->pet_event_mode_.store(snapshot.mode);
            // Plays once this scene is on the panel (hearts after the happy
            // face), also when the expression did not change.
            if (!self->sleep_active_.load()) {
                if (event.action == kid_app::PetAction::Feed)
                    self->RequestAnimation(kid_app::Animation::Feed, scene);
                else if (event.action == kid_app::PetAction::Pickup)
                    self->RequestAnimation(kid_app::Animation::Greet, scene);
            }
        }
        // V5-04: only committed events speak. Feeding and saying hi get a
        // short reviewed line, played by the pet_prompt task (never here).
        if (event.action == kid_app::PetAction::Feed && self->feed_sticker_.exchange(false)) {
            // V8: a sticker earned by this meal is announced after the line.
            const uint16_t news = kid_app::CarePhraseId(kid_app::CareLine::StickerNew, 0,
                                                        self->pet_service_.TemperamentNow());
            self->PostPhrase(kid_app::PhraseContext::Feed, &news, 1);
        } else if (event.action == kid_app::PetAction::Feed)
            self->PostPhrase(kid_app::PhraseContext::Feed);
        else if (event.action == kid_app::PetAction::Pickup)
            self->PostPhrase(kid_app::PhraseContext::Greeting);
        ESP_LOGI(TAG, "PET_EVENT_COMMITTED id_class=%s fed=%u",
                 (event.id & kid_app::kLocalEventBit) ? "local" : "external",
                 static_cast<unsigned>(snapshot.interaction_count));
    }

    // ---- Atomic Pet ledger on the board ----
    // Started once, by pet_boot_diag (the parent settings are needed before
    // Pet mode: rhythm, alarm) or by the first Pet-mode toggle, whichever
    // comes first. MigrateLegacyLocal: the one-time verified migration from
    // the old kid_pet checkpoint and kid_parent/settings (released once the
    // ledger is verified: 16 KiB NVS has no room for both), then no outbox
    // (no server on this board yet).
    // A refused start erases nothing; the next toggle tries again.
    std::mutex pet_ledger_mutex_;
    bool pet_ledger_ready_ = false;                // under pet_ledger_mutex_
    kid_app::PetSnapshot pet_ledger_restored_{};   // under pet_ledger_mutex_
    std::atomic<uint32_t> local_day_{0};           // RTC civil day, 0 = unknown

    // V10 power-fail-safe extended archive ("kid_save" A/B NVS + SD ".ksav").
    // Leaf lock: never acquires pet_ledger_mutex_ or scene_state_mutex_ inside.
    mutable std::mutex save_archive_mutex_;
    kid_app::NvsSaveArchiveStore save_archive_store_;
    std::unique_ptr<kid_app::PetSaveArchive> save_archive_;
    std::atomic<uint8_t> save_sd_done_status_{0};  // ParentSaveStatus 1..4 from pet_save_sd
    std::atomic<bool> save_sd_busy_{false};
    std::atomic<bool> save_sd_restore_mode_{false};

    bool StartSaveArchive() {
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_) {
            save_archive_ = std::make_unique<kid_app::PetSaveArchive>(save_archive_store_);
        }
        const bool ok = save_archive_->LoadOrInitialize();
        ESP_LOGI(TAG, "PET_SAVE_ARCHIVE_READY ok=%d slot=%u gen=%llu err=%s",
                 ok ? 1 : 0,
                 static_cast<unsigned>(save_archive_->ActiveSlotNumber()),
                 static_cast<unsigned long long>(save_archive_->Generation()),
                 kid_app::NvsErrorName(save_archive_store_.LastError()));
        return ok;
    }

    uint8_t SaveArchiveSlotNumberNow() const {
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        return (save_archive_ && save_archive_->Initialized())
                   ? save_archive_->ActiveSlotNumber()
                   : 1u;
    }

    uint8_t SaveArchiveGameStarsNow(uint16_t game_id) const {
        if (game_id == 0) return 0;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return 0;
        const uint8_t g = save_archive_->GameStars(game_id);
        const uint8_t c = save_archive_->CourseStars(game_id);
        return c > g ? c : g;
    }

    uint16_t SaveArchiveExtraStarsNow(const kid_app::CareStore& care) const {
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return 0;
        return kid_app::ArchiveExtraStars(care, *save_archive_);
    }

    uint8_t SaveArchiveBookResumeNow(uint16_t book_id) const {
        if (book_id == 0) return 0;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return 0;
        return save_archive_->BookResumePage(book_id);
    }

    void ApplyShelfBookmarksNow(kid_app::ShelfView* view) const {
        if (!view) return;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        kid_app::ApplyShelfBookmarks(shelf_, *save_archive_, view);
    }

    bool SaveArchiveSelectSlot(uint8_t slot_number_1based) {
        if (slot_number_1based < 1 || slot_number_1based > kid_app::PetSaveArchive::kSlotCount)
            return false;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return false;
        const auto res = save_archive_->SelectSlot(
            static_cast<uint8_t>(slot_number_1based - 1u), kid_app::MemorySource::Parent);
        return res == kid_app::SaveResult::Committed;
    }

    void SaveArchiveWipeCurrentSlot() {
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        (void)save_archive_->WipeCurrentSlot(kid_app::MemorySource::Parent);
    }

    void SaveArchiveRecordBookPage(uint16_t book_id, uint8_t page, uint8_t total_pages) {
        if (book_id == 0 || page == 0) return;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        if (total_pages == 0 || page < total_pages) {
            if (save_archive_->BookResumePage(book_id) == page) return;
        }
        (void)save_archive_->SaveBookProgress(book_id, page, total_pages,
                                              kid_app::MemorySource::Device);
    }

    void SaveArchiveMarkBookFinished(uint16_t book_id) {
        if (book_id == 0) return;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        (void)save_archive_->MarkBookFinished(book_id, kid_app::MemorySource::Device);
    }

    void SaveArchiveRecordBookReveal(uint16_t book_id, uint8_t page) {
        if (book_id == 0 || page == 0) return;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        if (save_archive_->IsBookPageRevealed(book_id, page)) return;
        (void)save_archive_->RecordBookReveal(book_id, page, kid_app::MemorySource::Device);
    }

    void SaveArchiveNoteGameCompleted(uint16_t game_id) {
        if (game_id == 0) return;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        (void)save_archive_->NoteGameCompleted(game_id, kid_app::MemorySource::Device);
    }

    void SaveArchiveRecordCourseProgress(uint16_t content_id, uint8_t resume_round,
                                         uint8_t answered_round, bool needed_retry) {
        if (content_id == 0) return;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        (void)save_archive_->SaveCourseProgress(content_id, resume_round, answered_round,
                                                needed_retry, kid_app::MemorySource::Device);
    }

    void SaveArchiveCompleteCourse(uint16_t content_id, uint8_t rounds, uint8_t correct,
                                   uint8_t retried_rounds, uint32_t session_retry_mask) {
        if (content_id == 0) return;
        std::lock_guard<std::mutex> lock(save_archive_mutex_);
        if (!save_archive_ || !save_archive_->Initialized()) return;
        const uint8_t prev = save_archive_->CourseStars(content_id);
        const uint8_t earned =
            kid_app::StarsForCourseResult(rounds, correct, retried_rounds, prev);
        (void)save_archive_->CompleteCourse(content_id, earned, session_retry_mask,
                                            kid_app::MemorySource::Device);
    }

    void RunSdSaveTask() {
        const bool restore = save_sd_restore_mode_.load();
        const uint8_t slot_num = SaveArchiveSlotNumberNow();
        char path[96] = {};
        if (!story_sd_.Mounted() ||
            !kid_app::FormatPortableSavePath("/sdcard/tuantuan/saves", slot_num,
                                             path, sizeof(path))) {
            save_sd_done_status_.store(static_cast<uint8_t>(
                restore ? kid_app::ParentSaveStatus::RestoreFailed
                        : kid_app::ParentSaveStatus::BackupFailed));
            ESP_LOGW(TAG, "PET_SAVE_SD_%s_FAILED reason=no_card slot=%u",
                     restore ? "RESTORE" : "BACKUP", static_cast<unsigned>(slot_num));
            save_sd_busy_.store(false);
            return;
        }
        size_t bytes = 0;
        if (!restore) {
            bool wrote = false;
            {
                std::lock_guard<std::mutex> lock(save_archive_mutex_);
                if (save_archive_ && save_archive_->Initialized()) {
                    wrote = kid_app::WritePortableSaveFile(
                        "/sdcard/tuantuan/saves", slot_num, *save_archive_, nullptr, &bytes);
                }
            }
            save_sd_done_status_.store(static_cast<uint8_t>(
                wrote ? kid_app::ParentSaveStatus::BackupOk
                      : kid_app::ParentSaveStatus::BackupFailed));
            ESP_LOGI(TAG, "PET_SAVE_SD_BACKUP slot=%u ok=%d bytes=%u path=%s",
                     static_cast<unsigned>(slot_num), wrote ? 1 : 0,
                     static_cast<unsigned>(bytes), path);
        } else {
            kid_app::PortableSaveStatus st = kid_app::PortableSaveStatus::Corrupt;
            {
                std::lock_guard<std::mutex> lock(save_archive_mutex_);
                if (save_archive_ && save_archive_->Initialized()) {
                    st = kid_app::ReadPortableSaveFile(
                        "/sdcard/tuantuan/saves", slot_num, save_archive_.get(),
                        nullptr, nullptr, kid_app::MemorySource::Parent, &bytes);
                }
            }
            const bool ok = st == kid_app::PortableSaveStatus::Ok;
            save_sd_done_status_.store(static_cast<uint8_t>(
                ok ? kid_app::ParentSaveStatus::RestoreOk
                   : kid_app::ParentSaveStatus::RestoreFailed));
            ESP_LOGI(TAG, "PET_SAVE_SD_RESTORE slot=%u ok=%d status=%u bytes=%u path=%s",
                     static_cast<unsigned>(slot_num), ok ? 1 : 0,
                     static_cast<unsigned>(st), static_cast<unsigned>(bytes), path);
        }
        save_sd_busy_.store(false);
    }

    void TriggerSdSaveTask(bool restore) {
        if (save_sd_busy_.exchange(true)) return;
        save_sd_restore_mode_.store(restore);
        auto psram_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->RunSdSaveTask();
            vTaskDeleteWithCaps(nullptr);
        };
        auto dram_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->RunSdSaveTask();
            vTaskDelete(nullptr);
        };
        // Backup never writes NVS, so prefer PSRAM stack; Restore commits NVS and needs internal DRAM.
        const BaseType_t started =
            (!restore && xTaskCreateWithCaps(psram_fn, "pet_save_sd", 8192, this, 2, nullptr,
                                             MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) == pdPASS)
                ? pdPASS
                : xTaskCreate(dram_fn, "pet_save_sd", 8192, this, 2, nullptr);
        if (started != pdPASS) {
            save_sd_busy_.store(false);
            save_sd_done_status_.store(static_cast<uint8_t>(
                restore ? kid_app::ParentSaveStatus::RestoreFailed
                        : kid_app::ParentSaveStatus::BackupFailed));
            ESP_LOGW(TAG, "PET_SAVE_SD_TASK_FAILED restore=%d", restore ? 1 : 0);
        }
    }

    // Pet worker: the day for today's memory counters (V5-02).
    static uint32_t LocalDay(void* context) {
        return static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->local_day_.load();
    }
    // Pet worker: the local minute for V8 care needs (0 = clock unknown).
    static uint32_t LocalMinute(void* context) {
        return static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->local_minute_.load();
    }
    // Pet worker, after a V8 care commit: copy and return. The home look is
    // recomputed by pet_boot_diag; a new sticker is announced by pet_input
    // once the care picture is gone.
    static void CareCommitted(const kid_app::CareEvent& event, kid_app::CommitResult result,
                              uint32_t new_stickers, void* context) {
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
        if (!self) return;
        if (result == kid_app::CommitResult::Committed) self->rhythm_refresh_.store(true);
        if (event.kind == kid_app::CareEventKind::HabitDone)  // the session waits for it
            self->habit_answer_.store(result == kid_app::CommitResult::Committed ? 1 : 2);
        if (new_stickers && event.kind != kid_app::CareEventKind::FestivalSeen)
            self->sticker_news_.store(true);
        if ((event.kind == kid_app::CareEventKind::HabitSet ||
             event.kind == kid_app::CareEventKind::BirthdaySet ||
             event.kind == kid_app::CareEventKind::AgeBandSet ||
             event.kind == kid_app::CareEventKind::MicEnabledSet) &&
            result != kid_app::CommitResult::Committed && result != kid_app::CommitResult::Duplicate)
            self->parent_care_failed_.store(true);
        ESP_LOGI(TAG, "PET_CARE_RESULT kind=%u result=%d new_stickers=0x%x",
                 static_cast<unsigned>(event.kind), static_cast<int>(result),
                 static_cast<unsigned>(new_stickers));
    }

    bool StartPetLedger(kid_app::PetSnapshot* restored = nullptr) {
        std::lock_guard<std::mutex> lock(pet_ledger_mutex_);
        if (!pet_ledger_ready_) {
            pet_service_.SetDayProvider(&LocalDay, this);
            pet_service_.SetMinuteProvider(&LocalMinute, this);  // V8 care needs
            pet_service_.SetCareCallback(&CareCommitted, this);
            server_sync_.Attach();  // command outcomes -> network task
            pet_ledger_ready_ = pet_service_.Start(
                kid_app::FreertosAtomicPetService::StartMode::MigrateLegacyLocal,
                "tuantuan-board", &PetCommitted, nullptr, this, &pet_ledger_restored_);
            const auto migration = pet_service_.Migration();
            const auto& s = pet_ledger_restored_;
            const auto today = pet_service_.TodayNow();  // small copy: 4 KiB boot stack
            ESP_LOGI(TAG, "PET_LEDGER_READY ok=%d migration=%s failure=%s flags=0x%02x "
                     "gen=%llu fed=%u mode=%d mood=%d today=%u feeds=%u temperament=%u",
                     pet_ledger_ready_ ? 1 : 0,
                     kid_app::PetLedgerMigration::OutcomeName(migration.outcome),
                     kid_app::PetLedgerMigration::FailureName(migration.failure),
                     static_cast<unsigned>(migration.flags),
                     static_cast<unsigned long long>(pet_service_.GenerationNow()),
                     static_cast<unsigned>(s.interaction_count), static_cast<int>(s.mode),
                     static_cast<int>(s.mood), static_cast<unsigned>(today.day),
                     static_cast<unsigned>(today.feeds),
                     static_cast<unsigned>(pet_service_.TemperamentNow()));
            if (pet_ledger_ready_) {
                StartSaveArchive();
                // V3-06 settings now live in the ledger (schema v3).
                ApplyParentSettings(pet_service_.ParentNow(), "ledger");
                parent_care_ = ParentCareNow();
                parent_ready_.store(true);
                StartServerSync();
            }
        }
        if (pet_ledger_ready_ && restored) *restored = pet_ledger_restored_;
        return pet_ledger_ready_;
    }

    std::mutex english_sync_mutex_;
    kid_app::EnglishSyncSummary english_sync_cache_{};
    std::atomic<bool> english_review_due_{false};
    bool english_progress_loaded_ = false;  // under rsnd_pack_mutex_
    std::mutex thinking_sync_mutex_;
    kid_app::ThinkingSyncSummary thinking_sync_cache_{};

    bool IsToddlerModeNow() const {
        const auto ab = kid_app::AgeBandOf(pet_service_.CareNow().GetAgeBand());
        return ab == kid_app::AgeBand::All || ab == kid_app::AgeBand::Three;
    }

    void RefreshThinkingSyncSummary() {
        kid_app::ThinkingSyncSummary s{};
        thinking_progress_.Summarize(&s.levels_cleared, &s.total_stars, &s.courses_started,
                                     s.domain_cleared);
        const auto ab = kid_app::AgeBandOf(pet_service_.CareNow().GetAgeBand());
        s.age_band = (ab == kid_app::AgeBand::All || ab == kid_app::AgeBand::Three)
                         ? 0
                         : (ab == kid_app::AgeBand::Four ? 1 : 2);
        s.present = true;
        if (thinking_course_ != kid_app::GameChoice::None) {
            const char* cname = kid_app::GameChoiceName(thinking_course_);
            if (cname) std::snprintf(s.last_course, sizeof(s.last_course), "%s", cname);
        }
        std::lock_guard<std::mutex> lock(thinking_sync_mutex_);
        thinking_sync_cache_ = s;
    }

    void RefreshEnglishSyncSummary(bool reload_from_sd = false) {
        const bool sd_ready = (sound_sd_.load() == kSoundSdMounted);
        kid_app::EnglishSyncSummary summary{};
        {
            std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
            if (sd_ready && (reload_from_sd || !english_progress_loaded_)) {
                english_progress_.Load("/sdcard/english");
                english_progress_loaded_ = true;
            }
            kid_app::BuildEnglishSyncSummary(sd_ready ? "/sdcard/english" : nullptr,
                                             english_progress_, &summary);
        }
        {
            std::lock_guard<std::mutex> lock(english_sync_mutex_);
            english_sync_cache_ = summary;
        }
        english_review_due_.store(summary.review_due > 0);
    }

    // Once, with the ledger. Hooks only read atomics (Wi-Fi flag, RTC day,
    // last PMIC reading): the network task never touches I2C or the ledger.
    void StartServerSync() {
        kid_app::SetEnglishSyncProvider(
            [](void* context, kid_app::EnglishSyncSummary* out) -> bool {
                auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
                if (!self || !out) return false;
                std::lock_guard<std::mutex> lock(self->english_sync_mutex_);
                *out = self->english_sync_cache_;
                return out->present;
            },
            this);
        kid_app::SetThinkingSyncProvider(
            [](void* context, kid_app::ThinkingSyncSummary* out) -> bool {
                auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
                if (!self || !out) return false;
                std::lock_guard<std::mutex> lock(self->thinking_sync_mutex_);
                *out = self->thinking_sync_cache_;
                return out->present;
            },
            this);
        kid_app::SetWeatherSyncCallback(
            [](void* context, uint8_t icon, int8_t temp_c) {
                auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
                if (!self) return;
                const uint8_t prev_icon = self->home_weather_icon_.exchange(icon);
                const int8_t prev_temp = self->home_weather_temp_c_.exchange(temp_c);
                ESP_LOGI(TAG, "PET_WEATHER icon=%u temp_c=%d",
                         static_cast<unsigned>(icon), static_cast<int>(temp_c));
                if ((prev_icon != icon || prev_temp != temp_c) &&
                    self->pet_mode_.load() && !self->sleep_active_.load()) {
                    SceneStateLock lock(self->scene_state_mutex_);
                    auto scene = self->UnpackPetScene(self->last_pet_scene_.load());
                    if (scene.kind == kid_app::SceneKind::Home) {
                        self->pet_mailbox_.Publish(self->WithVoiceFace(scene));
                    }
                }
            },
            this);
        kid_app::SetMailboxSyncCallback(
            [](uint8_t unread_mail, void* context) {
                auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
                if (!self) return;
                const uint8_t prev = self->home_unread_mail_.exchange(unread_mail);
                ESP_LOGI(TAG, "PET_MAILBOX unread=%u", static_cast<unsigned>(unread_mail));
                if (prev != unread_mail &&
                    self->pet_mode_.load() && !self->sleep_active_.load()) {
                    SceneStateLock lock(self->scene_state_mutex_);
                    auto scene = self->UnpackPetScene(self->last_pet_scene_.load());
                    if (scene.kind == kid_app::SceneKind::Home) {
                        self->pet_mailbox_.Publish(self->WithVoiceFace(scene));
                    }
                }
            },
            this);
        kid_app::ServerSyncHooks hooks{};
        hooks.online = [](void*) { return WifiManager::GetInstance().IsConnected(); };
        hooks.local_day = &LocalDay;
        hooks.battery = [](void* context, uint8_t* pct, bool* charging) {
            auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
            *pct = self->sync_battery_pct_.load();
            *charging = self->sync_charging_.load();
        };
        hooks.epd_busy = [](void* context) {
            auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
            return self && self->pet_display_worker_.IsBusy();
        };
        hooks.context = this;
        const esp_app_desc_t* app = esp_app_get_description();
        const bool started = server_sync_.Start(hooks, app ? app->version : "unknown");
        ESP_LOGI(TAG, "PET_SYNC_START ok=%d", started ? 1 : 0);
    }

    // UI-only way out of the reader when "home" cannot be saved (pet worker,
    // dropped StopStory) or posted (pet_toggle, full inbox). The durable
    // state still says Story; the next committed action (e.g. a feed)
    // brings it in line, and a reboot without a book goes home again.
    void EscapeStoryHome(const char* reason) {
        if (story_pcm_.Ready()) {
            StoryAudioCancel(this);
            story_pcm_.Stop();
        }
        SceneStateLock lock(scene_state_mutex_);
        auto scene = kid_app::PetScenePresenter::Present(kid_app::PetSnapshot{});
        scene.home_selection = home_selection_.load();
        last_pet_scene_.store(PackPetScene(scene));
        if (!sleep_active_.load()) pet_mailbox_.Publish(WithVoiceFace(scene));
        // pet_input closes the book (UpdateBook) once the mode is not Story.
        pet_event_mode_.store(kid_app::PetMode::Idle);
        ESP_LOGW(TAG, "PET_STORY_ESCAPE reason=%s", reason);
    }

    // V5: structured memory from trusted on-device rules only (a like from a
    // dial choice question, a finished book or game); committed with the pet
    // state in the ledger, day from the RTC. Never from voice. Any task.
    bool RecordMemory(const kid_app::MemoryEvent& event) {
        const bool posted = pet_service_.PostMemory(event);
        if (!posted)
            ESP_LOGW(TAG, "PET_MEMORY_REJECTED kind=%u", static_cast<unsigned>(event.kind));
        return posted;
    }

    bool InitializePetRuntime() {
        if (pet_runtime_ready_.load()) return true;
        if (!pet_screen_mutex_) pet_screen_mutex_ = xSemaphoreCreateMutex();
        if (!pet_screen_mutex_) return false;
        if (!scene_state_mutex_) scene_state_mutex_ = xSemaphoreCreateMutex();
        if (!scene_state_mutex_) return false;
        if (!anim_mutex_) anim_mutex_ = xSemaphoreCreateMutex();
        if (!anim_mutex_) return false;
        if (!pet_mailbox_ready_) {
            if (!pet_mailbox_.Initialize()) return false;
            pet_mailbox_ready_ = true;
        }
        if (!pet_display_task_ready_) {
            if (!pet_display_worker_.Start(&PetRender, this, &PetIdle)) return false;
            pet_display_task_ready_ = true;
        }
        kid_app::PetSnapshot restored = pet_ledger_restored_;
        if (!pet_event_task_ready_) {
            if (!StartPetLedger(&restored)) return false;
            auto scene = kid_app::PetScenePresenter::Present(restored);
            scene.home_selection = home_selection_.load();
            last_pet_scene_.store(PackPetScene(scene));
            pet_event_mode_.store(restored.mode);
            pet_event_task_ready_ = true;
        }
        if (!story_sd_attempted_) {
            story_sd_attempted_ = true;
            // Default approved demo book only. Never format an SD card.
            // Missing/malformed media cannot prevent pet mode startup.
            if (!story_sd_.Initialize(story_book_))
                ESP_LOGW(TAG, "PET_STORY_SD_FALLBACK");
            // V2-08: pet_prompt may now look for the sound pack.
            sound_sd_.store(story_sd_.Mounted() ? kSoundSdMounted : kSoundSdAbsent);
            // V4-05: what the dial needs, read once here (pet_input never
            // reads the card); no book = an empty outline (placeholder).
            book_missing_ = story_sd_.Missing();
            if (story_sd_.Ready() &&
                !kid_app::BuildBookOutline(story_sd_.Reader()->Content(), &book_outline_)) {
                ESP_LOGW(TAG, "PET_BOOK_OUTLINE_FAILED");
                book_missing_ = kid_app::BookMissing::BadBook;
            }
            // V8 series: the "next book" arrow only shows when it is on the card.
            book_outline_.next_book_present =
                book_outline_.series_next != 0 &&
                story_sd_.ContentBookPresent(book_outline_.series_next);
            // V9 bookshelf: the books on the card (not when a self-test names
            // its book: that keeps the old direct open).
            if (!selftest_book_fixed_ && story_sd_.Mounted()) ScanShelf();
            book_outline_ready_.store(true);
            // Restored in Story without a readable book (no card, empty or
            // broken pack): go home instead of opening an empty reader. If
            // even that cannot be saved, PetCommitted escapes to home.
            if (kid_app::RestoredStoryNeedsHome(pet_event_mode_.load(),
                                                (story_sd_.Ready() && book_outline_.pages > 0) ||
                                                    shelf_.UseShelf())) {
                ESP_LOGI(TAG, "PET_STORY_RESTORE_HOME reason=no_book");
                if (!pet_service_.PostLocal(kid_app::PetAction::StopStory))
                    EscapeStoryHome("no_book");
            }
            if (!selftest_seen_.load() &&
                pet_event_mode_.load() == kid_app::PetMode::Story) {
                ESP_LOGI(TAG, "PET_STORY_RESTORE_HOME reason=boot_default_home");
                {
                    SceneStateLock lock(scene_state_mutex_);
                    auto home_snap = restored;
                    home_snap.mode = kid_app::PetMode::Idle;
                    auto home_scene = kid_app::PetScenePresenter::Present(home_snap);
                    home_scene.home_selection = home_selection_.load();
                    last_pet_scene_.store(PackPetScene(home_scene));
                    pet_event_mode_.store(kid_app::PetMode::Idle);
                }
                (void)pet_service_.PostLocal(kid_app::PetAction::StopStory);
            }
        }
        // V9: a card whose only book is not the default one (see ScanShelf).
        if (story_sd_.Ready() && shelf_book_[0] && !story_pcm_.Ready() &&
            !story_pcm_.Start("/sdcard/books", shelf_book_,
                              {&StoryAudioBegin, &StoryAudioPush,
                               &StoryAudioCancel}, this))
            ESP_LOGW(TAG, "PET_STORY_AUDIO_UNAVAILABLE");
        if (story_sd_.Ready() && !story_pcm_.Ready() &&
            !story_pcm_.Start("/sdcard/books", story_book_,
                              {&StoryAudioBegin, &StoryAudioPush,
                               &StoryAudioCancel}, this))
            ESP_LOGW(TAG, "PET_STORY_AUDIO_UNAVAILABLE");
        // V9: the default book is not on the card but the shelf has books:
        // the narration worker starts without one and the pick gives it one.
        if (!story_sd_.Ready() && shelf_.UseShelf() && !story_pcm_.Ready() &&
            !story_pcm_.Start("/sdcard/books", nullptr,
                              {&StoryAudioBegin, &StoryAudioPush,
                               &StoryAudioCancel}, this))
            ESP_LOGW(TAG, "PET_STORY_AUDIO_UNAVAILABLE");
        pet_runtime_ready_.store(true);
        return true;
    }

    // Story SD is optional; accessed by the toggle and EPD tasks only after
    // initialization. No media IO on BOOT interrupt or Pet/NVS task.
    kid_app::WaveshareStorySd story_sd_;
    kid_app::FreertosStoryPcmWorker story_pcm_;
    bool story_sd_attempted_ = false;

    // Only the toggle worker accesses these booleans, preventing double-start.
    bool pet_mailbox_ready_ = false;
    bool pet_display_task_ready_ = false;
    bool pet_event_task_ready_ = false;

    void TogglePetRuntime() {
        if (pet_mode_.load()) {
            if (story_pcm_.Ready()) story_pcm_.Stop();
            Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
            pet_display_worker_.SetEnabled(false);
            if (pet_screen_mutex_ &&
                xSemaphoreTake(pet_screen_mutex_, pdMS_TO_TICKS(30000)) == pdTRUE) {
                pet_mode_.store(false);
                display_->ExitPetPreview();
                planner_reset_.store(true);
                {
                    SceneStateLock lock(anim_mutex_);
                    anim_director_.Reset(NowMs());
                }
                xSemaphoreGive(pet_screen_mutex_);
                ESP_LOGI(TAG, "PET_RUNTIME_OFF");
            } else {
                // Never claim an exit completed without serializing screen I/O.
                pet_display_worker_.SetEnabled(true);
                ESP_LOGW(TAG, "PET_RUNTIME_EXIT_RETRY");
            }
            return;
        }
        // Voice always keeps its original single-click behavior unless idle;
        // boot and offline entry still open Pet mode so the child always sees
        // the pet home page without waiting for Wi-Fi activation.
        const auto dev_state = Application::GetInstance().GetDeviceState();
        const bool can_enter =
            (dev_state == kDeviceStateIdle) ||
            (dev_state == kDeviceStateStarting || dev_state == kDeviceStateWifiConfiguring) ||
            (pet_boot_opening_.load() &&
             dev_state != kDeviceStateUpgrading &&
             dev_state != kDeviceStateListening &&
             dev_state != kDeviceStateSpeaking &&
             dev_state != kDeviceStateAudioTesting &&
             dev_state != kDeviceStateFatalError);
        if (!can_enter) return;
        if (!InitializePetRuntime()) {
            ESP_LOGE(TAG, "PET_RUNTIME_INIT_FAILED (NVS kept intact)");
            return;
        }
        pet_mode_.store(true);
        pet_display_worker_.SetEnabled(true);
        {
            SceneStateLock lock(scene_state_mutex_);
            // V3-04: opened by an alarm wake, it shows the good-morning
            // picture straight away (pet_input then starts the 60 s window;
            // it may already have, it sees pet_mode_ before this lock).
            const bool morning = morning_request_.load() || morning_shown_.load();
            auto scene = morning ? MorningScene() : UnpackPetScene(last_pet_scene_.load());
            if (!selftest_seen_.load() &&
                (scene.kind == kid_app::SceneKind::Home ||
                 scene.kind == kid_app::SceneKind::Shelf)) {
                scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
            }
            pet_mailbox_.Publish(scene);
            // TuanTuan waves hello when Pet mode opens on the home screen.
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            RequestAnimation(morning ? kid_app::Animation::Morning : kid_app::Animation::Greet,
                             scene);
        }
        ESP_LOGI(TAG, "PET_RUNTIME_ON");
        if (!morning_request_.load() && !morning_shown_.load()) {
            home_wish_pending_trigger_.store(true);
        }
    }

    void RequestPetModeToggle() {
        if (epd_bench_active_.load()) return;
        if (pet_toggle_busy_.exchange(true)) return;
        auto psram_fn = [](void* context) {
            auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
            self->TogglePetRuntime();
            self->pet_toggle_busy_.store(false);
            vTaskDeleteWithCaps(nullptr);
        };
        auto dram_fn = [](void* context) {
            auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
            self->TogglePetRuntime();
            self->pet_toggle_busy_.store(false);
            vTaskDelete(nullptr);
        };
        // Once the ledger is initialized at boot, TogglePetRuntime never touches NVS directly.
        const BaseType_t started =
            (pet_ledger_ready_ &&
             xTaskCreateWithCaps(psram_fn, "pet_toggle", 8192, this, 2, nullptr,
                                 MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) == pdPASS)
                ? pdPASS
                : xTaskCreate(dram_fn, "pet_toggle", 8192, this, 2, nullptr);
        if (started != pdPASS) {
            pet_toggle_busy_.store(false);
            ESP_LOGE(TAG, "PET_RUNTIME_TOGGLE_TASK_FAILED");
        }
    }

    // Three-way dial (active low, pulled up). The schematic labels GPIO4
    // Button_Up and GPIO6 Button_Down. The 2026-11-02 V1 trial mapped them
    // the other way round; on 2026-11-07 the user asked to swap up/down
    // back, so up = GPIO4 and down = GPIO6 again (as the schematic says).
    // Centre press = GPIO5 (Button_Function).
    // Button callbacks only enqueue raw edges; one task owns InputHub.
    Button dial_up_{GPIO_NUM_4};
    Button dial_press_{GPIO_NUM_5};
    Button dial_down_{GPIO_NUM_6};
    std::atomic<bool> epd_bench_active_{false};
    std::atomic<bool> epd_bench_stop_{false};
    std::atomic<int> epd_bench_midscan_cue_{0};
    std::atomic<bool> epd_exit_key_busy_{false};
    QueueHandle_t pet_input_queue_ = nullptr;
    kid_app::InputHub input_hub_;

    struct RawKeyEdge {
        uint8_t key;
        uint8_t down;
        uint32_t at_ms;
    };

    // Single-ES8311 hardware-synchronous DACL+ADC loopback for ESP-SR AFE AEC
    // ("MR": channel 0 = mic, channel 1 = ES8311 internal DACL reference via
    // REG44=0x48 on stereo I2S RX). During Speaking/Notifying, analog PGA
    // REG14 ducks 30 dB -> 12 dB (0x1A -> 0x14) and digital ADC scale REG16
    // ducks 30 dB -> 24 dB (0x05 -> 0x04) for -24 dB linear headroom.
    class SoftRefEs8311AudioCodec : public Es8311AudioCodec {
    public:
        using Es8311AudioCodec::Es8311AudioCodec;

        void InitSoftRef(void* i2c_bus = nullptr) {
            if (i2c_bus && !gain_ctrl_) {
                audio_codec_i2c_cfg_t i2c_cfg = {
                    .port = I2C_NUM_0,
                    .addr = AUDIO_CODEC_ES8311_ADDR,
                    .bus_handle = i2c_bus,
                };
                gain_ctrl_ = audio_codec_new_i2c_ctrl(&i2c_cfg);
            }
            input_reference_ = (gain_ctrl_ != nullptr);
            input_channels_ = input_reference_ ? 2 : 1;
            input_gain_ = 30.0f;
            ESP_LOGI(TAG, "PET_SOFT_AEC_REF mode=hw_dacl_adc ctrl=%d",
                     gain_ctrl_ != nullptr ? 1 : 0);
        }

        void SetInputGain(float gain) override {
            AudioCodec::SetInputGain(gain);
            const bool duck = (gain < 24.0f);
            const bool changed = (aec_active_.exchange(duck) != duck);
            if (changed) {
                aec_stat_reset_.store(true);
            }
            std::lock_guard<std::mutex> lock(hw_mutex_);
            ApplyMicGainLocked(duck, changed);
        }

        void EnableInput(bool enable) override {
            std::lock_guard<std::mutex> lock(hw_mutex_);
            const bool was_open = input_enabled_ || output_enabled_;
            Es8311AudioCodec::EnableInput(enable);
            const bool now_open = input_enabled_ || output_enabled_;
            if (!was_open && now_open && input_reference_) {
                ConfigureHardwareLoopbackLocked();
                ApplyMicGainLocked(aec_active_.load(), false);
            } else if (enable) {
                ApplyMicGainLocked(aec_active_.load(), false);
            }
        }

        void EnableOutput(bool enable) override {
            std::lock_guard<std::mutex> lock(hw_mutex_);
            const bool was_open = input_enabled_ || output_enabled_;
            Es8311AudioCodec::EnableOutput(enable);
            const bool now_open = input_enabled_ || output_enabled_;
            if (!was_open && now_open && input_reference_) {
                ConfigureHardwareLoopbackLocked();
                ApplyMicGainLocked(aec_active_.load(), false);
            }
        }

        bool InputData(std::vector<int16_t>& data) override {
            if (!input_reference_ || input_channels_ != 2) {
                return Es8311AudioCodec::InputData(data);
            }
            if (!Es8311AudioCodec::InputData(data)) return false;
            const size_t frames = data.size() / 2;
            const bool use_ref = aec_active_.load();
            if (aec_stat_reset_.exchange(false)) {
                stat_frames_ = 0;
                stat_mic_pk_ = 0;
                stat_ref_pk_ = 0;
                stat_mic_sq_ = 0;
                stat_ref_sq_ = 0;
            }
            for (size_t i = 0; i < frames; ++i) {
                const int16_t dac_ref = static_cast<int16_t>(data[2 * i] >> 3);
                const int16_t mic_val = data[2 * i + 1];
                data[2 * i] = mic_val;
                data[2 * i + 1] = use_ref ? dac_ref : 0;
                if (use_ref) {
                    const int32_t m = mic_val < 0 ? -static_cast<int32_t>(mic_val) : static_cast<int32_t>(mic_val);
                    const int32_t r = dac_ref < 0 ? -static_cast<int32_t>(dac_ref) : static_cast<int32_t>(dac_ref);
                    if (m > stat_mic_pk_) stat_mic_pk_ = m;
                    if (r > stat_ref_pk_) stat_ref_pk_ = r;
                    stat_mic_sq_ += static_cast<uint64_t>(m) * static_cast<uint64_t>(m);
                    stat_ref_sq_ += static_cast<uint64_t>(r) * static_cast<uint64_t>(r);
                    ++stat_frames_;
                }
            }
            if (use_ref && stat_frames_ >= 24000) {
                const unsigned mic_rms = static_cast<unsigned>(
                    __builtin_sqrtf(static_cast<float>(stat_mic_sq_) / static_cast<float>(stat_frames_)));
                const unsigned ref_rms = static_cast<unsigned>(
                    __builtin_sqrtf(static_cast<float>(stat_ref_sq_) / static_cast<float>(stat_frames_)));
                ESP_LOGI(TAG, "PET_AEC_IN mic_pk=%d mic_rms=%u ref_pk=%d ref_rms=%u",
                         static_cast<int>(stat_mic_pk_), mic_rms,
                         static_cast<int>(stat_ref_pk_), ref_rms);
                stat_frames_ = 0;
                stat_mic_pk_ = 0;
                stat_ref_pk_ = 0;
                stat_mic_sq_ = 0;
                stat_ref_sq_ = 0;
            }
            return true;
        }

    private:
        void ConfigureHardwareLoopbackLocked() {
            if (gain_ctrl_) {
                uint8_t reg44 = 0x48;  // ES8311 ADCDATSEL=4: Left=DACL, Right=ADC
                gain_ctrl_->write_reg(gain_ctrl_, 0x44, 1, &reg44, 1);
            }
            if (rx_handle_) {
                i2s_channel_disable(rx_handle_);
                i2s_std_slot_config_t rx_slot = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
                    I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO);
                rx_slot.slot_mask = I2S_STD_SLOT_BOTH;
                const esp_err_t err = i2s_channel_reconfig_std_slot(rx_handle_, &rx_slot);
                i2s_channel_enable(rx_handle_);
                ESP_LOGI(TAG, "PET_HW_AEC_LOOPBACK reg44=0x48 err=%d", static_cast<int>(err));
            }
        }

        void ApplyMicGainLocked(bool duck, bool log_change) {
            uint8_t reg14 = duck ? 0x14 : 0x1A;  // LINSEL=MIC1P/N + analog PGA 12 dB : 30 dB
            uint8_t reg16 = duck ? 0x04 : 0x05;  // ADC digital scale 24 dB : 30 dB
            if (log_change) {
                ESP_LOGI(TAG, "PET_SOFT_AEC_GAIN db=%d reg14=0x%02x reg16=0x%02x",
                         duck ? 12 : 30, reg14, reg16);
            }
            if (!gain_ctrl_ || (!input_enabled_ && !output_enabled_)) return;
            gain_ctrl_->write_reg(gain_ctrl_, 0x14, 1, &reg14, 1);
            gain_ctrl_->write_reg(gain_ctrl_, 0x16, 1, &reg16, 1);
        }

        std::mutex hw_mutex_;
        const audio_codec_ctrl_if_t* gain_ctrl_ = nullptr;
        std::atomic<bool> aec_active_{false};
        std::atomic<bool> aec_stat_reset_{false};
        size_t stat_frames_ = 0;
        int32_t stat_mic_pk_ = 0;
        int32_t stat_ref_pk_ = 0;
        uint64_t stat_mic_sq_ = 0;
        uint64_t stat_ref_sq_ = 0;
    };

    static uint32_t NowMs() {
        return static_cast<uint32_t>(esp_timer_get_time() / 1000);
    }

    // BOOT + dial press is the parent combo. Legacy iot_button BOOT
    // handlers check this so the combo never toggles chat or Pet mode.
    static bool DialPressHeld() { return gpio_get_level(GPIO_NUM_5) == 0; }

    void PostKeyEdge(kid_app::InputKey key, bool down) {
        if (key == kid_app::InputKey::Power && down) pwr_edges_.fetch_add(1);
        if (!pet_input_queue_) return;
        const RawKeyEdge edge{static_cast<uint8_t>(key),
                              static_cast<uint8_t>(down ? 1 : 0), NowMs()};
        xQueueSend(pet_input_queue_, &edge, 0);
    }

    static const char* InputKindName(kid_app::InputKind kind) {
        switch (kind) {
            case kid_app::InputKind::DialUp: return "DialUp";
            case kid_app::InputKind::DialDown: return "DialDown";
            case kid_app::InputKind::DialPress: return "DialPress";
            case kid_app::InputKind::DialLong: return "DialLong";
            case kid_app::InputKind::Talk: return "Talk";
            case kid_app::InputKind::BootLong: return "BootLong";
            case kid_app::InputKind::SleepRequest: return "SleepRequest";
            case kid_app::InputKind::ParentCombo: return "ParentCombo";
        }
        return "Unknown";
    }

    void HandleInputEvent(const kid_app::InputEvent& event) {
        ESP_LOGI(TAG, "PET_INPUT kind=%s repeat=%d pet=%d", InputKindName(event.kind),
                 event.repeat ? 1 : 0, pet_mode_.load() ? 1 : 0);
        // A child using the dial is activity; do not auto-power-off.
        if (power_save_timer_) power_save_timer_->WakeUp();
        if (epd_bench_active_.load()) {
            if (event.kind == kid_app::InputKind::DialLong) epd_bench_stop_.store(true);
            return;
        }
        if (event.kind == kid_app::InputKind::SleepRequest) sleep_requests_.fetch_add(1);
        // V3-06: the open parent menu takes every input: no pet action, no
        // sleep flow (PowerManager counts the menu as busy).
        if (parent_menu_.IsOpen()) {
            HandleParentInput(event.kind);
            return;
        }
        // V3-03/V3-04: input is activity; the first dial touch in a nap or
        // in the morning window only wakes TuanTuan (restores the picture).
        if (pet_mode_.load() && HandlePowerEvent(power_.OnActivity(NowMs())) &&
            IsDialInput(event.kind))
            return;
        // Going to sleep: inputs can only cancel it (V2-09).
        if (pet_mode_.load() && sleep_flow_.Active()) {
            HandleSleepAction(sleep_flow_.OnInput(event.kind, NowMs()));
            return;
        }
        // V3-06: the parent combo in Pet mode opens the parent menu. (The
        // V1-05 RTC power-on test it used to run is covered by self-test
        // "alarm" steps before a sleep power-off.)
        if (event.kind == kid_app::InputKind::ParentCombo && pet_mode_.load()) {
            OpenParentMenu();
            return;
        }
        if (event.kind == kid_app::InputKind::SleepRequest && pet_mode_.load()) {
            HandleSleepAction(sleep_flow_.Request(NowMs()));
            return;
        }
        if (pet_mode_.load() && !selftest_seen_.load() &&
            event.kind == kid_app::InputKind::DialPress) {
            const auto voice_state = Application::GetInstance().GetDeviceState();
            if (voice_state == kDeviceStateSpeaking) {
                ESP_LOGI(TAG, "PET_DIAL_BARGE_IN");
                Application::GetInstance().ToggleChatState();
                return;
            }
            if (voice_state == kDeviceStateListening && !GameActive() &&
                kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load()) &&
                home_menu_.Selected() == kid_app::HomeItem::Chat) {
                ESP_LOGI(TAG, "PET_HOME_CHAT_STOP");
                Application::GetInstance().ToggleChatState();
                return;
            }
            if (voice_state == kDeviceStateListening || voice_state == kDeviceStateSpeaking) {
                return;
            }
        }
        if (pet_mode_.load()) ObserveGuideInput(event.kind);
        // V4-06: a running mini game takes the dial (long press = home).
        if (GameActive()) {
            HandleGameInput(event.kind);
            return;
        }
        // BOOT/PWR keep their existing board handlers; only dial semantics
        // become durable Pet actions, and only while Pet mode is on.
        if (!pet_mode_.load()) return;
        // V4-05: in the reader the dial drives the open book (UI-only, like
        // the home rail); only "home" becomes a durable action (StopStory).
        if (pet_event_mode_.load() == kid_app::PetMode::Story && book_.Active()) {
            book_.SetMotionEnabled(motion_enabled_.load());
            ApplyBookStep(book_.OnInput(event.kind, NowMs()), "input");
            book_motion_.store(book_.WantsMotion());
            return;
        }
        // V9: the bookshelf takes the dial until a book is picked.
        if (pet_event_mode_.load() == kid_app::PetMode::Story && !book_.Active()) {
            const auto story_phase = static_cast<StoryPhase>(story_phase_.load());
            if (story_phase == StoryPhase::Shelf) {
                HandleShelfInput(event.kind);
                return;
            }
            if (story_phase == StoryPhase::Opening || story_phase == StoryPhase::Leaving) {
                // The book is opening: only a long press does anything (home).
                if (story_phase == StoryPhase::Opening &&
                    event.kind == kid_app::InputKind::DialLong)
                    ShelfGoHome();
                return;
            }
        }
        kid_app::PetInputDecision decision{};
        bool begin_sleep = false;
        {
            SceneStateLock lock(scene_state_mutex_);
            const auto pet_mode = pet_event_mode_.load();
            decision = kid_app::PetInputRouter::IsHomeRail(pet_mode)
                           ? HandleHomeRailLocked(event, pet_mode, &begin_sleep)
                           : kid_app::PetInputRouter::DecideDial(pet_mode, event.kind);
        }
        if (begin_sleep) {
            // V8 bedtime ritual from the rail in the evening: tidy up, diary,
            // then the same sleep flow. PWR keeps its direct sleep (unchanged).
            if (BedtimeRitualAllowed()) StartCare(kid_app::CareKind::Tidy);
            else HandleSleepAction(sleep_flow_.Request(NowMs()));
            return;
        }
        if (game_requested_) {
            game_requested_ = false;
            StartGame();
            return;
        }
        if (care_requested_) {
            care_requested_ = false;
            OpenCareMenu(0);
            return;
        }
        if (chat_requested_) {
            chat_requested_ = false;
            ESP_LOGI(TAG, "PET_HOME_CHAT_START");
            Application::GetInstance().ToggleChatState();
            return;
        }
        // The durable action is queued outside the lock; the pet task
        // takes the same lock when it commits.
        if (decision.valid && !pet_service_.PostLocal(decision.action))
            ESP_LOGW(TAG, "PET_INPUT_REJECTED");
    }

    // Home action rail (V2-03): moving the highlight is UI-only (no NVS);
    // a dial press turns the selected item into a durable Pet action.
    // Caller holds scene_state_mutex_.
    kid_app::PetInputDecision HandleHomeRailLocked(const kid_app::InputEvent& event,
                                                   kid_app::PetMode pet_mode,
                                                   bool* begin_sleep) {
        if (event.kind == kid_app::InputKind::DialUp ||
            event.kind == kid_app::InputKind::DialDown) {
            if (!home_menu_.Move(event.kind == kid_app::InputKind::DialUp ? -1 : +1)) return {};
            home_wish_ready_.store(false);
            const uint8_t index = home_menu_.Index();
            home_selection_.store(index);
            auto scene = UnpackPetScene(last_pet_scene_.load());
            scene.home_selection = index;
            scene.home_wish_ready = false;
            last_pet_scene_.store(PackPetScene(scene));
            if (GuideActiveAllowed())
                scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
            pet_mailbox_.Publish(scene);
            ESP_LOGI(TAG, "PET_HOME_SELECT index=%u", index);
            prompt_scheduler_.OnSelect(index, NowMs());
            return {};
        }
        if (event.kind != kid_app::InputKind::DialPress) return {};
        home_wish_ready_.store(false);
        prompt_scheduler_.Cancel();
        StopPrompt();
        if (home_menu_.Selected() == kid_app::HomeItem::Sleep) {
            *begin_sleep = true;  // started after the lock is released
            return {};
        }
        if (home_menu_.Selected() == kid_app::HomeItem::Chat && ChatStartAllowed()) {
            chat_requested_ = true;  // started after the lock is released
            return {};
        }
        // V8: Feed opens the care menu (food, bath, brush, tickle, clothes,
        // habit); refused like a game, where it stays the old direct feed.
        if (home_menu_.Selected() == kid_app::HomeItem::Feed && GameStartAllowed()) {
            care_requested_ = true;  // started after the lock is released
            return {};
        }
        // V4-06: a mini game (UI only); refused in quiet hours or on a low
        // battery, where the pet says hi instead (PetInputRouter).
        if (home_menu_.Selected() == kid_app::HomeItem::Game && GameStartAllowed()) {
            game_requested_ = true;  // started after the lock is released
            return {};
        }
        return kid_app::PetInputRouter::DecideHome(pet_mode, home_menu_.Selected());
    }

    // ---- V2-09 "put the pet to sleep" ----
    // pet_input task owns the flow; the EPD worker only reports the moment
    // the sleep scene is on the panel (that starts the 3 s cancel window).
    kid_app::SleepFlow sleep_flow_;
    std::atomic<uint32_t> sleep_shown_ms_{0};
    std::atomic<bool> sleep_active_{false};
    std::atomic<uint16_t> sleep_alarm_s_{0};  // self-test only: wake after N s
    std::atomic<bool> gesture_reset_req_{false};  // reset IMU rest window on sleep
    std::atomic<uint8_t> sleep_wake_gesture_{0};  // IMU pickup/faceup while asleep
    uint16_t sleep_seq_ = 0;  // makes each sleep frame distinct for the gate

    void HandleSleepAction(kid_app::SleepAction action) {
        switch (action) {
            case kid_app::SleepAction::None:
                return;
            case kid_app::SleepAction::ShowSleepScene: {
                // V3-06: going to sleep (PWR, rail, idle, flat battery) wins
                // over the parent menu; an unsaved draft is dropped.
                if (parent_menu_.IsOpen()) CloseParentMenu("sleep");
                EndGame("sleep", false);  // V4-06: a game too
                sleep_active_.store(true);
                sleep_wake_gesture_.store(0);
                gesture_reset_req_.store(true);
                prompt_scheduler_.Cancel();
                StopPrompt();
                sleep_shown_ms_.store(0);
                if (story_pcm_.Ready()) story_pcm_.Stop();
                Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
                // V5-04 good night, after the cancel above so it is not cut.
                PostPhrase(kid_app::PhraseContext::Bedtime);
                kid_app::SceneModel scene{};
                scene.kind = kid_app::SceneKind::Sleep;
                scene.emotion = kid_app::Emotion::Sleepy;
                // SceneComposer ignores the page for Sleep; a fresh value stops
                // the gate from skipping a request right after a cancel.
                scene.book_page = ++sleep_seq_;
                // Falls asleep on screen: one Z, two, then all three.
                scene.pose = kid_app::ScenePose::Zzz1;
                SceneStateLock lock(scene_state_mutex_);
                pet_mailbox_.Publish(scene);
                RequestAnimation(kid_app::Animation::SleepIn, scene);
                ESP_LOGI(TAG, "PET_SLEEP_REQUESTED");
                SecondsUntilWake();  // logs PET_RHYTHM_NEXT_WAKE
                return;
            }
            case kid_app::SleepAction::RestoreScene: {
                sleep_active_.store(false);
                sleep_battery_ = false;  // V3-05: a retry sets it again
                sleep_wake_gesture_.store(0);
                StopPrompt();  // a cancelled sleep cuts the good night
                SceneStateLock lock(scene_state_mutex_);
                auto restored = UnpackPetScene(last_pet_scene_.load());
                if (!selftest_seen_.load() &&
                    (restored.kind == kid_app::SceneKind::Home ||
                     restored.kind == kid_app::SceneKind::Shelf)) {
                    restored.hint = kid_app::InferSceneActionHint(restored, GuideEnvNow());
                }
                pet_mailbox_.Publish(restored);
                ESP_LOGI(TAG, "PET_SLEEP_CANCELLED");
                return;
            }
            case kid_app::SleepAction::PowerOff:
                if (sleep_alarm_s_.load() > 0 || sleep_battery_) {
                    PowerOffForSleep();
                } else {
                    EnterSleepRest();
                }
                return;
            case kid_app::SleepAction::WakeUp:
                WakeFromSleep("input", false);
                return;
        }
    }

    void EnterSleepRest() {
        StopPrompt();
        if (story_pcm_.Ready()) story_pcm_.Stop();
        Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
        for (int i = 0; i < 20 && !pet_service_.Settled(); ++i) vTaskDelay(pdMS_TO_TICKS(100));
        sleep_flow_.EnterAsleep();
        Application::GetInstance().Schedule([this]() {
            if (!sleep_active_.load()) return;
            auto& main_app = Application::GetInstance();
            if (main_app.GetDeviceState() == kDeviceStateIdle &&
                main_app.GetAudioService().IsWakeWordRunning()) {
                main_app.GetAudioService().EnableWakeWordDetection(false);
                ESP_LOGI(TAG, "PET_SLEEP_AUDIO wakeword=0");
            }
        });
        ESP_LOGI(TAG, "PET_SLEEP_ASLEEP settled=%d pickup_wake=1",
                 pet_service_.Settled() ? 1 : 0);
    }

    void WakeFromSleep(const char* reason, bool from_pickup) {
        sleep_active_.store(false);
        sleep_battery_ = false;
        sleep_wake_gesture_.store(0);
        StopPrompt();
        power_.Reset(NowMs());
        napping_.store(false);
        morning_shown_.store(false);
        Application::GetInstance().Schedule([this]() {
            if (sleep_active_.load()) return;
            auto& main_app = Application::GetInstance();
            if (main_app.GetDeviceState() == kDeviceStateIdle &&
                !main_app.GetAudioService().IsWakeWordRunning()) {
                main_app.GetAudioService().EnableWakeWordDetection(true);
                ESP_LOGI(TAG, "PET_SLEEP_AUDIO wakeword=1");
            }
        });
        if (pet_event_mode_.load() == kid_app::PetMode::Story) {
            EscapeStoryHome("sleep_wake");
            (void)pet_service_.PostLocal(kid_app::PetAction::StopStory);
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            auto scene = UnpackPetScene(last_pet_scene_.load());
            scene.kind = kid_app::SceneKind::Home;
            scene.home_selection = home_selection_.load();
            if (!selftest_seen_.load()) {
                scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
            }
            last_pet_scene_.store(PackPetScene(scene));
            pet_mailbox_.Publish(WithVoiceFace(scene));
            RequestAnimation(kid_app::Animation::Greet, scene);
        }
        if (from_pickup) {
            pickup_gesture_.store(true);
            if (!pet_service_.PostLocal(kid_app::PetAction::Pickup)) {
                pickup_gesture_.store(false);
                PostPhrase(kid_app::PhraseContext::Greeting);
            }
            home_wish_pending_trigger_.store(true);
        }
        ESP_LOGI(TAG, "PET_SLEEP_WOKE reason=%s pickup=%d", reason, from_pickup ? 1 : 0);
    }

    void PowerOffForSleep() {
        StopPrompt();
        if (story_pcm_.Ready()) story_pcm_.Stop();
        Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
        // Let any queued Pet event commit to NVS first (bounded wait).
        for (int i = 0; i < 20 && !pet_service_.Settled(); ++i) vTaskDelay(pdMS_TO_TICKS(100));
        // One last state snapshot for the parent panel (bounded; at once when
        // there is no link): the commit above is what it will carry.
        server_sync_.FlushBeforePowerOff(6000);
        // ADR-010: the RTC alarm powers TuanTuan on at the plan's wake time;
        // a self-test "alarm" step wins so unattended trials come back soon.
        uint32_t wake_s = sleep_alarm_s_.exchange(0);
        // V3-05: a critical battery arms no rhythm alarm (waking into a dead
        // battery only drains it further); PWR powers TuanTuan on again.
        const bool battery = sleep_battery_;
        sleep_battery_ = false;
        const char* wake_by = wake_s ? "selftest" : "rhythm";
        // V3-04: the next alarm boot skips the morning power-off after a
        // self-test alarm, so the host can restore the board.
        WriteRtcWakeMark(wake_s ? kSelfTestWakeMark : 0);
        if (!wake_s && !battery) wake_s = SecondsUntilWake();
        // Nothing armed (RTC not set, or a flat battery): PWR wakes the pet.
        if (!wake_s) wake_by = battery ? "none_battery" : "none";
        const bool alarm = wake_s && ArmRtcAlarmIn(wake_s);
        // ledger_gen: the last durable commit; the next boot's PET_LEDGER_READY
        // must restore exactly this generation (self-test ledger_restored).
        ESP_LOGI(TAG, "PET_SLEEP_POWEROFF settled=%d alarm_s=%u armed=%d wake=%s battery=%d "
                 "ledger_gen=%llu",
                 pet_service_.Settled() ? 1 : 0, static_cast<unsigned>(wake_s), alarm ? 1 : 0,
                 wake_by, battery ? 1 : 0,
                 static_cast<unsigned long long>(pet_service_.GenerationNow()));
        vTaskDelay(pdMS_TO_TICKS(300));
        if (pmic_) pmic_->PowerOff();
        vTaskDelay(pdMS_TO_TICKS(3000));
        // Still running: the PMIC did not cut power (e.g. USB VBUS present).
        ESP_LOGW(TAG, "PET_SLEEP_POWEROFF_RETURNED");
        if (alarm) ClearRtcAlarm(false);
        // Presses queued while blocked must not replay (e.g. a new sleep).
        xQueueReset(pet_input_queue_);
        input_hub_ = kid_app::InputHub{};
        sleep_flow_.PowerOffReturned();
        HandleSleepAction(kid_app::SleepAction::RestoreScene);
    }

    // ---- V6-02 fixed voice commands ----
    // The server's fixed-command matcher (S5) asks for one of a handful of
    // wire names (kid_app/voice_command.h) through the MCP tool
    // self.pet.request (InitializePetTools); any task may post one, pet_input
    // decides with the same rules as the buttons (DecideVoiceCommand) and
    // runs the same code paths as the rail / PWR / dial. Voice writes no
    // memory and gives no extra reward. One slot: a newer command replaces a
    // waiting one. Bit 0-7 the command, bits 8-23 a sequence (never 0 when
    // posted).
    std::atomic<uint32_t> voice_cmd_{0};
    std::atomic<uint16_t> voice_cmd_seq_{0};
    // pet_input's answer for a waiting self.pet.request call: bits 8-23 the
    // sequence, bits 0-7 kid_app::VoiceResultCode.
    std::atomic<uint32_t> voice_reply_{0};
    // pet_input only: a screen activity (game menu, songs, routines, food
    // picker, brushing) asked for while XiaoZhi talks. UpdateGame ends any
    // game while XiaoZhi is not idle, so it is decided again once it is (the
    // guard ends the chat after its sentence); dropped after
    // VoiceDeferral::kHoldMs (kid_app/voice_command.h, host-tested).
    kid_app::VoiceDeferral voice_deferred_;
    // The MCP tool runs on XiaoZhi's main task: wait for pet_input briefly
    // (its loop turns every ~20 ms), then answer "pending".
    static constexpr uint32_t kVoiceReplyWaitMs = 400;

    // Any task. Unknown names are logged and dropped right here. Returns the
    // sequence pet_input answers under (0: dropped).
    uint16_t RequestVoiceCommand(const char* name) {
        const auto command = kid_app::ParseVoiceCommand(name);
        if (command == kid_app::VoiceCommand::Unknown) {
            ESP_LOGI(TAG, "PET_VOICE_CMD name=%.15s result=unknown", name ? name : "");
            return 0;
        }
        uint16_t seq = static_cast<uint16_t>(voice_cmd_seq_.fetch_add(1) + 1);
        if (!seq) seq = 1;
        voice_cmd_.store(static_cast<uint32_t>(seq) << 8 | static_cast<uint32_t>(command));
        return seq;
    }

    // MCP tool (XiaoZhi's main task): pet_input's result for `seq`.
    const char* WaitVoiceResult(uint16_t seq) {
        for (uint32_t waited = 0; waited <= kVoiceReplyWaitMs; waited += 10) {
            const uint32_t reply = voice_reply_.load();
            if ((reply >> 8) == seq) return kid_app::VoiceResultName(reply & 0xFF);
            vTaskDelay(pdMS_TO_TICKS(10));
        }
        return "pending";
    }

    // S5 -> device: the child guard on the XiaoZhi server calls this on a
    // local_command (docs/V6_VOICE_COMMANDS.md). Only the server's fixed
    // names pass; pet_input decides like for the buttons, so MCP carries a
    // proposal only (ADR-008). The reply is {"action":..,"result":..}.
    void InitializePetTools() {
        McpServer::GetInstance().AddTool("self.pet.request",
            "Fixed child voice command chosen by the server's command matcher; "
            "the pet decides whether to act. Not for open chat.",
            PropertyList({Property("action", kPropertyTypeString).SetMaxLength(15)}),
            [this](const PropertyList& properties) -> ToolResult {
                const std::string action = properties["action"].value<std::string>();
                if (!kid_app::IsVoiceRequestAction(action.c_str())) {
                    ESP_LOGW(TAG, "PET_VOICE_MCP result=refused len=%u",
                             static_cast<unsigned>(action.size()));
                    return std::unexpected(std::string("unknown action"));
                }
                const uint16_t seq = RequestVoiceCommand(action.c_str());
                const char* result = seq ? WaitVoiceResult(seq) : "unknown";
                ESP_LOGI(TAG, "PET_VOICE_MCP name=%s result=%s", action.c_str(), result);
                char reply[64];
                snprintf(reply, sizeof(reply), "{\"action\":\"%s\",\"result\":\"%s\"}",
                         action.c_str(), result);
                return ReturnValue{std::string(reply)};
            });
    }

    kid_app::VoiceScene CurrentVoiceScene() const {
        if (!pet_mode_.load()) return kid_app::VoiceScene::Off;
        if (ParentMenuOpen()) return kid_app::VoiceScene::Parent;
        if (sleep_flow_.Active() || sleep_active_.load()) return kid_app::VoiceScene::Sleeping;
        if (GameActive()) return kid_app::VoiceScene::Game;
        if (pet_event_mode_.load() == kid_app::PetMode::Story)
            return kid_app::VoiceScene::Reader;
        return kid_app::VoiceScene::Home;
    }

    // pet_input, every loop.
    void UpdateVoiceCommand(DeviceState state) {
        // XiaoZhi listening / speaking (or a self-test "voice" phase standing in
        // for it, so scripts can cover the deferred path).
        const bool chat = state != kDeviceStateIdle || selftest_voice_.load() != 0;
        uint32_t word = voice_cmd_.exchange(0);
        bool later = false;  // a deferred command, now that XiaoZhi is idle
        if (!word) {
            kid_app::VoiceCommand expired = kid_app::VoiceCommand::Unknown;
            const auto again = voice_deferred_.Poll(chat, NowMs(), &expired);
            if (expired != kid_app::VoiceCommand::Unknown) {
                ESP_LOGI(TAG, "PET_VOICE_CMD name=%s result=expired",
                         kid_app::VoiceCommandName(expired));
                return;
            }
            if (again == kid_app::VoiceCommand::Unknown) return;
            word = static_cast<uint32_t>(again);  // sequence 0: nobody waits
            later = true;
        }
        const auto command = static_cast<kid_app::VoiceCommand>(word & 0xFF);
        const uint16_t seq = static_cast<uint16_t>(word >> 8);
        // A voice command is activity: it ends a nap or the morning window
        // like a dial touch (the command itself still runs).
        if (power_save_timer_) power_save_timer_->WakeUp();
        if (pet_mode_.load()) HandlePowerEvent(power_.OnActivity(NowMs()));

        static const char* const kScene[] = {"off", "home", "reader", "game", "parent", "sleeping"};
        const auto status = kid_app::UnpackStatus(status_bits_.load());
        kid_app::VoiceContext context;
        context.scene = CurrentVoiceScene();
        context.quiet_hours = quiet_hours_.load();
        context.low_battery = battery_.LowPower();
        context.clock_known = status.hour != kid_app::StatusBar::kNoTime &&
                              status.minute != kid_app::StatusBar::kNoTime;
        context.battery_known = battery_.Percent() >= 0;
        context.needs_known = true;
        context.chat_active = chat;
        auto decision = kid_app::DecideVoiceCommand(command, context);
        const char* result = decision.result;
        voice_deferred_.OnDecision(command, decision, NowMs());
        // Deferred: runs once XiaoZhi is idle, decided again then.
        if (decision.after_chat) decision.proposal = kid_app::VoiceProposal::None;

        switch (decision.action) {
            case kid_app::VoiceAction::None:
                break;
            case kid_app::VoiceAction::BeginSleep:
                // The same flow as PWR / the rail: sleeping picture, 3 s to cancel.
                HandleSleepAction(sleep_flow_.Request(NowMs()));
                break;
            case kid_app::VoiceAction::OpenReader:
                // The rail's Story item: a book, or the no-book picture (#75).
                if (!pet_service_.PostLocal(kid_app::PetAction::StartStory)) result = "rejected";
                break;
            case kid_app::VoiceAction::PageNext:
                if (!book_.Active() &&
                    static_cast<StoryPhase>(story_phase_.load()) == StoryPhase::Shelf) {
                    HandleShelfInput(kid_app::InputKind::DialDown);  // V9: next book
                } else if (!book_.Active() || book_.Asking()) {
                    result = "busy";  // still opening / answer the question first
                } else if (book_.Missing() != kid_app::BookMissing::None) {
                    result = "no_book";
                } else {
                    ApplyBookStep(book_.OnInput(kid_app::InputKind::DialDown, NowMs()), "voice");
                }
                break;
            case kid_app::VoiceAction::PagePrev:  // the dial's "up" in the reader
                if (!book_.Active() &&
                    static_cast<StoryPhase>(story_phase_.load()) == StoryPhase::Shelf) {
                    HandleShelfInput(kid_app::InputKind::DialUp);  // V9: previous book
                } else if (!book_.Active() || book_.Asking()) {
                    result = "busy";
                } else if (book_.Missing() != kid_app::BookMissing::None) {
                    result = "no_book";
                } else {
                    ApplyBookStep(book_.OnInput(kid_app::InputKind::DialUp, NowMs()), "voice");
                }
                break;
            case kid_app::VoiceAction::GoHome:  // straight home from menu, English cards, or any game
                if (context.scene == kid_app::VoiceScene::Game) {
                    for (int depth = 0; depth < 5 && game_active_.load(); ++depth) {
                        if (game_mode_ == GameMode::Menu) {  // V9: home, not one level up
                            HandleMenuOutput(game_menu_.Home());
                            break;
                        }
                        HandleGameInput(kid_app::InputKind::DialLong);
                    }
                } else if (book_.Active()) {
                    ApplyBookStep(book_.OnInput(kid_app::InputKind::DialLong, NowMs()), "voice");
                } else if (static_cast<StoryPhase>(story_phase_.load()) == StoryPhase::Shelf ||
                           static_cast<StoryPhase>(story_phase_.load()) == StoryPhase::Opening) {
                    ShelfGoHome();
                } else if (!pet_service_.PostLocal(kid_app::PetAction::StopStory)) {
                    result = "rejected";
                }
                break;
            case kid_app::VoiceAction::ShowTime:
                ESP_LOGI(TAG, "PET_VOICE_TIME hour=%u minute=%u", static_cast<unsigned>(status.hour),
                         static_cast<unsigned>(status.minute));
                break;
            case kid_app::VoiceAction::ShowBattery:
                ESP_LOGI(TAG, "PET_VOICE_BATTERY pct=%d charging=%d state=%s", battery_.Percent(),
                         battery_.External() ? 1 : 0, kid_app::BatteryStateName(battery_.State()));
                break;
        }
        // V8: proposals only; the activity decides for itself and the dial
        // confirms whatever needs confirming (routines wait for a press, the
        // food picker for the child's pick). A deferred one runs later.
        switch (decision.proposal) {
            case kid_app::VoiceProposal::None:
                break;
            case kid_app::VoiceProposal::CareFeed:  // the care menu's Feed card
                StartCare(kid_app::CareKind::Feed);
                break;
            case kid_app::VoiceProposal::Groom:  // the care menu's Brush card
                StartCare(kid_app::CareKind::Brush);
                break;
            case kid_app::VoiceProposal::OpenGame:
                OpenGameMenu(0);
                break;
            case kid_app::VoiceProposal::OpenEnglish:
                StartEnglishCards(kid_app::GameChoice::EngAnimals, nullptr, /*from_home=*/true);
                break;
            case kid_app::VoiceProposal::OpenHanzi:
                StartEnglishCardsWithPrefix("hanzi", /*from_home=*/true);
                break;
            case kid_app::VoiceProposal::OpenPoetry:
                StartEnglishCardsWithPrefix("poetry", /*from_home=*/true);
                break;
            case kid_app::VoiceProposal::OpenThinking:
                OpenGameMenuOn(thinking_course_ != kid_app::GameChoice::None
                                   ? thinking_course_
                                   : kid_app::GameChoice::Counting);
                break;
            case kid_app::VoiceProposal::PlaySong:
                StartSound(SoundKind::Songs);  // quiet hours: lullabies only, quietly
                break;
            case kid_app::VoiceProposal::StartBrush:
                StartSound(SoundKind::Brush);
                break;
            case kid_app::VoiceProposal::StartWash:
                StartSound(SoundKind::Wash);
                break;
            case kid_app::VoiceProposal::AskNeeds: {
                ESP_LOGI(TAG, "PET_VOICE_PROPOSAL name=%s generic=%d",
                         kid_app::VoiceProposalName(decision.proposal), decision.generic ? 1 : 0);
                const uint32_t minute = local_minute_.load();
                const int phase = day_phase_.load();
                const kid_app::NeedLevels needs =
                    minute == 0
                        ? kid_app::NeedLevels{}
                        : pet_service_.CareNow().Needs(
                              minute, phase >= 0 ? static_cast<kid_app::DayPhase>(phase)
                                                 : kid_app::DayPhase::Day);
                ESP_LOGI(TAG, "PET_VOICE_NEEDS hungry=%u sleepy=%u dirty=%u bored=%u",
                         static_cast<unsigned>(needs.hungry), static_cast<unsigned>(needs.sleepy),
                         static_cast<unsigned>(needs.dirty), static_cast<unsigned>(needs.bored));
                if (context.scene == kid_app::VoiceScene::Home) {
                    const auto anim = needs.hungry >= 2   ? kid_app::Animation::Feed
                                      : needs.sleepy >= 2 ? kid_app::Animation::Yawn
                                                          : kid_app::Animation::Greet;
                    RequestAnimation(anim, UnpackPetScene(last_pet_scene_.load()));
                    if (!chat && !decision.silent) PostPhrase(kid_app::PhraseContext::Greeting);
                }
                break;
            }
            case kid_app::VoiceProposal::TellJoke: {
                ESP_LOGI(TAG, "PET_VOICE_PROPOSAL name=%s generic=%d",
                         kid_app::VoiceProposalName(decision.proposal), decision.generic ? 1 : 0);
                if (context.scene == kid_app::VoiceScene::Home) {
                    RequestAnimation(kid_app::Animation::Giggle,
                                     UnpackPetScene(last_pet_scene_.load()));
                    if (!chat && !decision.silent) PostPhrase(kid_app::PhraseContext::Giggle);
                }
                break;
            }
        }
        ESP_LOGI(TAG, "PET_VOICE_CMD name=%s result=%s action=%s hint=%s scene=%s proposal=%s "
                 "later=%d",
                 kid_app::VoiceCommandName(command), result,
                 kid_app::VoiceActionName(decision.action),
                 kid_app::VoiceHintName(decision.hint), kScene[static_cast<int>(context.scene)],
                 kid_app::VoiceProposalName(decision.proposal), later ? 1 : 0);
        if (seq)
            voice_reply_.store(static_cast<uint32_t>(seq) << 8 |
                               kid_app::VoiceResultCode(result));

        // Time / battery answers and refusals: a wave and the pet's hello
        // (the server's TTS says the digits; the status band already shows
        // them). Quiet hours: picture only, no sound.
        const bool answered = decision.action == kid_app::VoiceAction::ShowTime ||
                              decision.action == kid_app::VoiceAction::ShowBattery;
        const bool refused = decision.hint != kid_app::VoiceHint::None;
        if ((answered || refused) && context.scene == kid_app::VoiceScene::Home) {
            if (!chat && !decision.silent && decision.hint != kid_app::VoiceHint::QuietHours)
                PostPhrase(kid_app::PhraseContext::Greeting);
            RequestAnimation(kid_app::Animation::Greet, UnpackPetScene(last_pet_scene_.load()));
        } else if (refused && !chat && !decision.silent &&
                   decision.hint != kid_app::VoiceHint::QuietHours) {
            PostPhrase(kid_app::PhraseContext::Greeting);
        }
    }

    // ---- V6-01 listening / thinking / speaking faces ----
    // pet_input owns the tracker. The face is a UI-only overlay on the home
    // scene (like the rail highlight): XiaoZhi's state never reaches NVS and
    // last_pet_scene_ keeps the durable picture, so the normal home face
    // comes back by itself. The tracker settles fast XiaoZhi flips and keeps
    // faces >= 1.5 s apart (one partial each, never a refresh storm).
    kid_app::VoiceFaceTracker voice_tracker_;   // pet_input task only
    kid_app::VoiceLink last_voice_link_ = kid_app::VoiceLink::Off;
    std::atomic<uint8_t> voice_face_{0};        // kid_app::VoiceFace shown
    // Self-test "voice" step: forced phase (0 = XiaoZhi's real state) and
    // extra recognised sentences for "think".
    std::atomic<uint8_t> selftest_voice_{0};
    std::atomic<uint32_t> selftest_heard_{0};

    kid_app::SceneModel WithVoiceFace(const kid_app::SceneModel& scene) const {
        auto out = kid_app::ApplyVoiceFace(scene,
                                           static_cast<kid_app::VoiceFace>(voice_face_.load()));
        if (!selftest_seen_.load() &&
            (out.kind == kid_app::SceneKind::Home || out.kind == kid_app::SceneKind::Shelf)) {
            out.hint = kid_app::InferSceneActionHint(out, GuideEnvNow());
        }
        if (out.kind == kid_app::SceneKind::Home) {
            out.weather_icon = home_weather_icon_.load();
            out.weather_temp_c = home_weather_temp_c_.load();
            out.unread_mail = home_unread_mail_.load();
        }
        return out;
    }

    void UpdateVoiceFace(DeviceState state) {
        auto link = kid_app::VoiceLink::Off;
        if (state == kDeviceStateConnecting || state == kDeviceStateListening)
            link = kid_app::VoiceLink::Listening;
        else if (state == kDeviceStateSpeaking)
            link = kid_app::VoiceLink::Speaking;
        const auto forced = static_cast<kid_app::VoiceFace>(selftest_voice_.load());
        if (forced != kid_app::VoiceFace::None)
            link = forced == kid_app::VoiceFace::Speaking ? kid_app::VoiceLink::Speaking
                                                          : kid_app::VoiceLink::Listening;
        const bool pet = pet_mode_.load();
        if (!pet || sleep_active_.load()) link = kid_app::VoiceLink::Off;
        const bool was_voice_active = (last_voice_link_ == kid_app::VoiceLink::Listening ||
                                       last_voice_link_ == kid_app::VoiceLink::Speaking);
        last_voice_link_ = link;
        if (was_voice_active && link == kid_app::VoiceLink::Off && pet && !sleep_active_.load() &&
            forced == kid_app::VoiceFace::None) {
            const uint8_t unread = home_unread_mail_.load();
            if (unread > 0) {
                server_sync_.TriggerSyncNow();
                ESP_LOGI(TAG, "PET_MAILBOX_SYNC_TRIGGER unread=%u",
                         static_cast<unsigned>(unread));
            }
        }
        // pet_input starts in InitializeButtons(), before the EPD display
        // exists; Pet mode (and so display_) only comes later.
        const uint32_t heard = (pet ? display_->UserUtterances() : 0) + selftest_heard_.load();
        kid_app::VoiceFace face{};
        if (!voice_tracker_.Update(link, heard, NowMs(), &face)) return;
        SceneStateLock lock(scene_state_mutex_);
        voice_face_.store(static_cast<uint8_t>(face));
        ESP_LOGI(TAG, "PET_VOICE_FACE face=%s state=%d src=%s", kid_app::VoiceFaceName(face),
                 static_cast<int>(state),
                 forced != kid_app::VoiceFace::None ? "selftest" : "xiaozhi");
        if (pet_mode_.load() && !sleep_active_.load())
            pet_mailbox_.Publish(WithVoiceFace(UnpackPetScene(last_pet_scene_.load())));
    }

    void InputTaskLoop() {
        RawKeyEdge edge{};
        for (;;) {
            const auto state = Application::GetInstance().GetDeviceState();
            if (state != kDeviceStateIdle)
                ApplyPetWifiPowerSave(WIFI_PS_NONE, "voice");
            input_hub_.SetVoiceActive(state == kDeviceStateListening ||
                                      state == kDeviceStateSpeaking);
            UpdateVoiceFace(state);
            while (xQueueReceive(pet_input_queue_, &edge, pdMS_TO_TICKS(20)) == pdTRUE) {
                const auto key = static_cast<kid_app::InputKey>(edge.key);
                // V8 parrot: holding the dial centre records; InputHub never sees
                // that key meanwhile (no 1 s long press, no parent combo).
                if (key == kid_app::InputKey::DialPress && parrot_holding_.load()) {
                    HandleParrotEdge(edge.down);
                    continue;
                }
                if (key == kid_app::InputKey::Boot &&
                    (eng_follow_armed_.load() || eng_follow_recording_.load())) {
                    HandleEnglishFollowBootEdge(edge.down);
                    continue;
                }
                if (edge.down) input_hub_.Press(key, edge.at_ms);
                else input_hub_.Release(key, edge.at_ms);
            }
            input_hub_.Tick(NowMs());
            kid_app::InputEvent event{};
            while (input_hub_.Next(&event)) HandleInputEvent(event);
            if (epd_bench_active_.load()) continue;
            UpdateParentMenu();
            UpdateBook();
            UpdateGame(state);
            UpdatePower(state);
            UpdateBattery(state);
            UpdateEnvTips(state);  // V4-03
            UpdateVoiceCommand(state);  // V6-02
            UpdateWakeGuard(state);  // V9: after the command, see UpdateWakeGuard
            UpdateActionGuide(state);  // V10: first-entry, wrong-input & 10s idle coaching
            if (!pet_mode_.load() && sleep_flow_.Cancel()) {
                sleep_active_.store(false);
                ESP_LOGI(TAG, "PET_SLEEP_CANCELLED reason=pet_off");
            }
            if (sleep_flow_.Active()) {
                if (sleep_flow_.Phase() == kid_app::SleepPhase::Showing) {
                    const uint32_t shown_ms = sleep_shown_ms_.exchange(0);
                    if (shown_ms) sleep_flow_.OnSceneShown(shown_ms);
                }
                if (sleep_battery_ && sleep_flow_.Phase() == kid_app::SleepPhase::Asleep) {
                    PowerOffForSleep();
                } else {
                    const uint8_t wake_g = sleep_wake_gesture_.exchange(0);
                    if (wake_g != 0 &&
                        sleep_flow_.OnWakeGesture() == kid_app::SleepAction::WakeUp) {
                        WakeFromSleep(GestureName(static_cast<kid_app::Gesture>(wake_g)), true);
                    } else {
                        HandleSleepAction(sleep_flow_.Tick(NowMs()));
                    }
                }
            } else {
                sleep_wake_gesture_.store(0);
            }
            // Name prompts only on the idle home rail (not in quiet, voice,
            // reader or while going to sleep).
            prompt_scheduler_.SetEnabled(
                pet_mode_.load() && !sleep_flow_.Active() && state == kDeviceStateIdle &&
                !GameActive() &&  // V4-06
                !ParentMenuOpen() && kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load()));
            kid_app::PromptRequest prompt{};
            if (prompt_scheduler_.Tick(NowMs(), &prompt)) PostPrompt(prompt);
            // V10+ full-menu spoken card titles (350 ms settle debounce; obeys quiet_volume_pct).
            if (!GuideActiveAllowed() || !pet_mode_.load() || sleep_flow_.Active() ||
                state != kDeviceStateIdle || ParentMenuOpen() || PromptVolumePct() == 0) {
                menu_prompt_scheduler_.Cancel();
            } else {
                uint16_t menu_clip = 0;
                if (menu_prompt_scheduler_.Tick(NowMs(), &menu_clip) && menu_clip) {
                    PostMenuPromptClip(menu_clip);
                }
            }
            if (sd_reload_books_.load() && pet_mode_.load() && !GameActive() &&
                kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load()) &&
                static_cast<uint32_t>(NowMs() - last_usb_book_ms_.load()) >= 8000u &&
                !shelf_pick_busy_.exchange(true)) {
                if (xTaskCreateWithCaps([](void* context) {
                        static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->RescanShelfWork();
                        vTaskDeleteWithCaps(nullptr);
                    }, "pet_shelf_scan", 12288, this, 1, nullptr,
                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) == pdPASS) {
                    sd_reload_books_.store(false);
                } else {
                    shelf_pick_busy_.store(false);
                    ESP_LOGW(TAG, "PET_SHELF_RESCAN_TASK_FAILED");
                }
            }
            if (home_wish_pending_trigger_.exchange(false)) {
                MaybeTriggerHomeWish(true);
            }
        }
    }

    // ---- V4-05 picture-book reader ----
    // pet_input owns the BookReader (dial, timers, audio, memory requests);
    // kid_epd owns the frames and the panel. They meet in two words: the
    // book scene (page + question overlay, published like the home rail)
    // and book_shown_ (the view the panel now shows from the card).
    // Grey pages use the official 4-grey waveform; flip this to show every
    // page's 1-bit fallback instead (format and reader stay the same).
    static constexpr bool kBookGreyEnabled = true;
    char story_book_[16] = "forest_friends";  // self-test "book" may change it
    // V9 bookshelf (docs/V9_MENU_DEEPENING_PROPOSAL.md B1). Story opens the
    // shelf first when the card holds two or more books; one book (or none)
    // opens at once like before, and so does a self-test "book" step.
    // story_phase_ is pet_input's: Pick (not decided yet this visit), Shelf
    // (covers on the panel), Opening (the pick task is switching the card),
    // Leaving (home was asked for, the durable StopStory is on its way),
    // Book (a book is chosen or opening).
    enum class StoryPhase : uint8_t { Pick, Shelf, Opening, Leaving, Book };
    kid_app::BookShelf shelf_;                 // filled once before ready
    kid_app::ShelfView shelf_view_{};          // scene_state_mutex_
    uint8_t* shelf_thumbs_ = nullptr;          // PSRAM, kMaxBooks thumbnails
    bool selftest_book_fixed_ = false;         // the "book" step named a book
    std::atomic<uint8_t> story_phase_{0};      // StoryPhase
    char shelf_last_[64] = {};                 // book read last (RAM only)
    char shelf_pick_[64] = {};                 // the book the pick task opens
    char shelf_book_[64] = {};                 // the book picked from the shelf
    std::atomic<bool> shelf_pick_busy_{false};  // one pet_shelf task at a time
    // Log name of the open book: the shelf's pick, else the default / self-test one.
    const char* BookLogId() const { return shelf_book_[0] ? shelf_book_ : story_book_; }

    void ScanShelf() {
        shelf_thumbs_ = static_cast<uint8_t*>(heap_caps_malloc(
            kid_app::BookShelf::kMaxBooks * kid_app::ShelfView::kThumbBytes,
            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
        if (!shelf_thumbs_) {
            ESP_LOGW(TAG, "PET_SHELF_NO_MEMORY");
            return;
        }
        const uint32_t started = NowMs();
        bool scan_timed_out = false;
        const size_t count = story_sd_.ScanShelf(&shelf_, shelf_thumbs_, 6000, &scan_timed_out);
        ESP_LOGI(TAG, "PET_SHELF_SCAN books=%u ms=%u", static_cast<unsigned>(count),
                 static_cast<unsigned>(NowMs() - started));
        if (scan_timed_out) {
            last_usb_book_ms_.store(NowMs());
            sd_reload_books_.store(true);
        }
        // A card whose only book is not the default one opens that book.
        if (count == 1 && !story_sd_.Ready() && story_sd_.SelectBook(shelf_.At(0).id)) {
            std::snprintf(shelf_book_, sizeof(shelf_book_), "%s", shelf_.At(0).id);
            if (kid_app::BuildBookOutline(story_sd_.Reader()->Content(), &book_outline_)) {
                book_missing_ = kid_app::BookMissing::None;
                book_outline_.next_book_present =
                    book_outline_.series_next != 0 &&
                    story_sd_.ContentBookPresent(book_outline_.series_next);
            }
        }
    }

    void RescanShelfWork() {
        if (sound_sd_.load() == kSoundSdMounted) {
            if (!shelf_thumbs_) {
                shelf_thumbs_ = static_cast<uint8_t*>(heap_caps_malloc(
                    kid_app::BookShelf::kMaxBooks * kid_app::ShelfView::kThumbBytes,
                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            }
            constexpr size_t kThumbPoolBytes =
                kid_app::BookShelf::kMaxBooks * kid_app::ShelfView::kThumbBytes;
            auto next = std::unique_ptr<kid_app::BookShelf>(new (std::nothrow) kid_app::BookShelf);
            uint8_t* next_thumbs = static_cast<uint8_t*>(
                heap_caps_malloc(kThumbPoolBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            if (shelf_thumbs_ && next && next_thumbs) {
                const uint32_t started = NowMs();
                const size_t count = story_sd_.ScanShelf(next.get(), next_thumbs, 45000);
                {
                    SceneStateLock lock(scene_state_mutex_);
                    std::memcpy(shelf_thumbs_, next_thumbs, kThumbPoolBytes);
                    shelf_ = *next;
                    for (size_t i = 0; i < shelf_.Count(); ++i) {
                        if (next->At(i).thumb) {
                            shelf_.SetThumb(
                                i, shelf_thumbs_ + i * kid_app::ShelfView::kThumbBytes);
                        }
                    }
                }
                ESP_LOGI(TAG, "PET_SHELF_RESCAN books=%u ms=%u", static_cast<unsigned>(count),
                         static_cast<unsigned>(NowMs() - started));
                if (shelf_.UseShelf() && !story_pcm_.Ready() &&
                    !story_pcm_.Start("/sdcard/books", nullptr,
                                      {&StoryAudioBegin, &StoryAudioPush, &StoryAudioCancel},
                                      this)) {
                    ESP_LOGW(TAG, "PET_STORY_AUDIO_UNAVAILABLE");
                }
                if (pet_mode_.load() && !game_active_.load() &&
                    pet_event_mode_.load() == kid_app::PetMode::Story &&
                    static_cast<StoryPhase>(story_phase_.load()) == StoryPhase::Shelf) {
                    PublishShelf("rescan");
                }
            }
            if (next_thumbs) heap_caps_free(next_thumbs);
        }
        shelf_pick_busy_.store(false);
    }

    // pet_input. Rebuild the shelf picture (ring, read ticks, moon) and show it.
    void PublishShelf(const char* why) {
        const int phase = day_phase_.load();
        const bool bedtime =
            phase >= 0 && kid_app::BedtimeAvailable(static_cast<kid_app::DayPhase>(phase));
        uint16_t recent[kid_app::MemoryStore::kRecentBookCapacity] = {};
        size_t recent_count = 0;
        {
            const auto memory = pet_service_.MemoryNow();
            recent_count = memory.RecentBookCount();
            for (size_t i = 0; i < recent_count && i < kid_app::MemoryStore::kRecentBookCapacity; ++i)
                recent[i] = memory.RecentBookAt(i);
        }
        SceneStateLock lock(scene_state_mutex_);
        shelf_view_ = shelf_.View(recent, recent_count, bedtime);
        ApplyShelfBookmarksNow(&shelf_view_);
        auto scene = kid_app::ShelfScene(shelf_view_);
        if (GuideActiveAllowed()) {
            scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
            scene.guide_emphasis = action_guide_.Emphasis() &&
                                   scene.hint == action_guide_.CurrentHint();
            scene.guide_frame = scene.guide_emphasis ? action_guide_.CoachFrame() : 0;
        }
        const uint32_t packed = PackPetScene(scene);
        book_scene_.store(packed);
        last_pet_scene_.store(packed);
        if (!sleep_active_.load()) pet_mailbox_.Publish(scene);
        ESP_LOGI(TAG, "PET_SHELF_VIEW sel=%u first=%u count=%u bedtime=%d why=%s",
                 static_cast<unsigned>(shelf_view_.selected),
                 static_cast<unsigned>(shelf_view_.first),
                 static_cast<unsigned>(shelf_view_.count), bedtime ? 1 : 0, why);
        if (shelf_.Selected() < shelf_.Count()) {
            ScheduleMenuPrompt(kid_app::MenuPromptClipForBookId(shelf_.At(shelf_.Selected()).id));
        }
    }

    // pet_input, Story mode with no book open: decide between the shelf and
    // the old direct open. True while the shelf is on (or being left).
    bool UpdateShelfPhase() {
        const auto phase = static_cast<StoryPhase>(story_phase_.load());
        if (phase == StoryPhase::Pick) {
            const int bed_pick = bedtime_story_pick_.exchange(-1);
            if (bed_pick >= 0 && static_cast<size_t>(bed_pick) < shelf_.Count()) {
                if (story_sd_.Ready() && book_outline_.pages > 0 &&
                    std::strcmp(BookLogId(), shelf_.At(static_cast<size_t>(bed_pick)).id) == 0) {
                    story_phase_.store(static_cast<uint8_t>(StoryPhase::Book));
                    return false;
                }
                OpenShelfBook(static_cast<uint8_t>(bed_pick));
                return true;
            }
            if (bedtime_story_force_.load()) {
                story_phase_.store(static_cast<uint8_t>(StoryPhase::Book));
                return false;
            }
            if (!shelf_.UseShelf()) {
                story_phase_.store(static_cast<uint8_t>(StoryPhase::Book));
                return false;
            }
            shelf_.Enter(shelf_last_);
            story_phase_.store(static_cast<uint8_t>(StoryPhase::Shelf));
            ESP_LOGI(TAG, "PET_SHELF_OPEN count=%u sel=%u",
                     static_cast<unsigned>(shelf_.Count()),
                     static_cast<unsigned>(shelf_.Selected()));
            PublishShelf("open");
            return true;
        }
        return phase == StoryPhase::Shelf || phase == StoryPhase::Opening ||
               phase == StoryPhase::Leaving;
    }

    // Phase changes that can race the pick task (Leaving, the reset to Pick,
    // the task's result) are made under scene_state_mutex_, like every other
    // piece of Story state; MoveStoryPhase only moves if the phase still is
    // `from` (a long press or a new visit in between wins).
    void SetStoryPhase(StoryPhase to) {
        SceneStateLock lock(scene_state_mutex_);
        story_phase_.store(static_cast<uint8_t>(to));
    }
    bool MoveStoryPhase(StoryPhase from, StoryPhase to) {
        SceneStateLock lock(scene_state_mutex_);
        if (story_phase_.load() != static_cast<uint8_t>(from)) return false;
        story_phase_.store(static_cast<uint8_t>(to));
        return true;
    }

    // pet_input: home from the shelf (also while a book is opening). The phase
    // stays Leaving until Story is left (UpdateBook resets it): going back to
    // Pick here would reopen the shelf before StopStory commits.
    void ShelfGoHome() {
        menu_prompt_scheduler_.Cancel();
        ESP_LOGI(TAG, "PET_SHELF_HOME");
        SetStoryPhase(StoryPhase::Leaving);
        if (!pet_service_.PostLocal(kid_app::PetAction::StopStory)) {
            ESP_LOGW(TAG, "PET_INPUT_REJECTED");
            EscapeStoryHome("rejected");  // a long press always gets home
        }
    }

    // pet_input: a dial event while the shelf is on.
    void HandleShelfInput(kid_app::InputKind kind) {
        const kid_app::ShelfStep step = shelf_.OnInput(kind);
        if (step.publish) PublishShelf("dial");
        if (step.home) ShelfGoHome();
        if (step.pick) {
            menu_prompt_scheduler_.Cancel();
            StopPrompt();
            ESP_LOGI(TAG, "PET_SHELF_PICKED index=%u", static_cast<unsigned>(step.index));
            OpenShelfBook(step.index);
        }
    }

    // pet_input: the picked book. Never reads the card here (the input task
    // stays off the SD): a short task switches it, meanwhile the shelf stays
    // on the panel and the dial does nothing.
    void OpenShelfBook(uint8_t index) {
        if (index >= shelf_.Count()) return;
        if (shelf_pick_busy_.exchange(true)) return;  // an earlier pick is still running
        std::snprintf(shelf_pick_, sizeof(shelf_pick_), "%s", shelf_.At(index).id);
        story_phase_.store(static_cast<uint8_t>(StoryPhase::Opening));
        // 12 KiB: the outline (a few KiB) is built on this task's stack.
        // Prefer PSRAM stack so opening a book succeeds even when internal SRAM is tight
        // (ShelfPickWork only uses SDMMC files, RAM outline, mutexes, and AudioService; never NVS).
        auto psram_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->ShelfPickWork();
            vTaskDeleteWithCaps(nullptr);
        };
        auto dram_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->ShelfPickWork();
            vTaskDelete(nullptr);
        };
        if (xTaskCreateWithCaps(psram_fn, "pet_shelf", 12288, this, 2, nullptr,
                                MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS &&
            xTaskCreate(dram_fn, "pet_shelf", 12288, this, 2, nullptr) != pdPASS) {
            ESP_LOGW(TAG, "PET_SHELF_PICK_TASK_FAILED");
            story_phase_.store(static_cast<uint8_t>(StoryPhase::Shelf));
            shelf_pick_busy_.store(false);
        }
    }

    // pet_shelf task. The card is switched while holding the ePaper task's
    // screen lock (it reads pages from the same reader); the narration worker
    // reopens it on its own task. On a failure the shelf stays, nothing is
    // read aloud or remembered.
    void ShelfPickWork() {
        char id[sizeof(shelf_pick_)];
        std::snprintf(id, sizeof(id), "%s", shelf_pick_);
        if (story_pcm_.Ready()) {
            StoryAudioCancel(this);
            story_pcm_.RequestBook(id);
        }
        bool opened = false;
        if (pet_screen_mutex_ &&
            xSemaphoreTake(pet_screen_mutex_, pdMS_TO_TICKS(15000)) == pdTRUE) {
            opened = story_sd_.SelectBook(id);
            book_outline_ = kid_app::BookOutline{};
            book_missing_ = story_sd_.Missing();
            if (opened &&
                !kid_app::BuildBookOutline(story_sd_.Reader()->Content(), &book_outline_)) {
                ESP_LOGW(TAG, "PET_BOOK_OUTLINE_FAILED");
                book_missing_ = kid_app::BookMissing::BadBook;
                opened = false;
            }
            if (opened) {
                book_outline_.next_book_present =
                    book_outline_.series_next != 0 &&
                    (story_sd_.ContentBookPresent(book_outline_.series_next) ||
                     ShelfHasContentId(book_outline_.series_next));
                book_missing_ = kid_app::BookMissing::None;
            }
            book_panel_valid_ = false;
            xSemaphoreGive(pet_screen_mutex_);
        }
        ESP_LOGI(TAG, "PET_SHELF_PICK book=%s ok=%d", id, opened ? 1 : 0);
        if (opened) {
            std::snprintf(shelf_book_, sizeof(shelf_book_), "%s", id);
            std::snprintf(shelf_last_, sizeof(shelf_last_), "%s", id);
            book_shown_.store(0);
            SceneStateLock lock(scene_state_mutex_);
            book_scene_.store(0);
        }
        // pet_input opens the reader (or shows the shelf again) from here. Only
        // if the child is still waiting: after a long press (Leaving) or a
        // fresh visit (Pick) the phase is not ours to change.
        MoveStoryPhase(StoryPhase::Opening, opened ? StoryPhase::Book : StoryPhase::Shelf);
        shelf_pick_busy_.store(false);
    }
    kid_app::BookOutline book_outline_;        // written once before ready
    kid_app::BookMissing book_missing_ = kid_app::BookMissing::NoCard;  // with it
    std::atomic<bool> book_outline_ready_{false};
    std::atomic<int> bedtime_story_pick_{-1};      // V9 B4: book index picked by bedtime ritual
    std::atomic<bool> bedtime_story_force_{false}; // V9 B4: open next book in bedtime mode
    kid_app::BookReader book_;                 // pet_input task only
    std::atomic<bool> book_motion_{false};     // V9 B3: interactive page expects gesture
    std::atomic<uint8_t> book_gesture_{0};     // pet_boot_diag -> pet_input
    std::atomic<uint32_t> book_scene_{0};      // packed; scene_state_mutex_
    std::atomic<uint32_t> book_shown_{0};      // kid_epd -> pet_input
    // kid_epd only (pet_screen_mutex_): page picture, panel picture, next.
    kid_app::MonoFrame* book_base_ = nullptr;
    kid_app::MonoFrame* book_panel_frame_ = nullptr;
    kid_app::MonoFrame* book_next_ = nullptr;
    kid_app::BookView book_panel_{};
    bool book_panel_valid_ = false;

    // Caller holds scene_state_mutex_.
    kid_app::SceneModel BookSceneLocked() const {
        const uint32_t packed = book_scene_.load();
        if (packed) return UnpackPetScene(packed);
        // Already known to be empty: the first reader frame is the "no
        // book" picture, not the placeholder followed by a second refresh.
        if (book_outline_ready_.load() && book_outline_.pages == 0)
            return kid_app::BookMissingScene(book_missing_);
        return kid_app::BookScene({}, false);
    }

    void UpdateBook() {
        const uint32_t now = NowMs();
        if (pet_event_mode_.load() != kid_app::PetMode::Story) {
            book_motion_.store(false);
            book_gesture_.store(0);
            if (story_phase_.load() != static_cast<uint8_t>(StoryPhase::Pick))
                SetStoryPhase(StoryPhase::Pick);  // V9: the next visit starts on the shelf
            if (book_.Active()) {
                book_.Close();
                SceneStateLock lock(scene_state_mutex_);
                book_scene_.store(0);
                ESP_LOGI(TAG, "PET_BOOK_CLOSE");
            }
            return;
        }
        // Timers wait while asleep, napping, in the parent menu or out of
        // Pet mode; the picture comes back from last_pet_scene_.
        if (!pet_mode_.load() || sleep_active_.load() || napping_.load() || ParentMenuOpen()) {
            book_motion_.store(false);
            return;
        }
        if (!book_.Active()) {
            if (!book_outline_ready_.load()) return;
            if (UpdateShelfPhase()) return;  // V9: the shelf is on, the dial picks
            // V8 bedtime story: entering the story in the evening day phase
            // (RTC, offline) starts the quiet mode: low-contrast pages that
            // turn by themselves, no questions, then the normal sleep flow.
            // Any dial turn drops back to normal reading (BookStep.bedtime_off).
            const int phase = day_phase_.load();
            const bool force_bedtime = bedtime_story_force_.exchange(false);
            const bool bedtime =
                force_bedtime ||
                (phase >= 0 && kid_app::BedtimeAvailable(static_cast<kid_app::DayPhase>(phase)));
            book_.Open(&book_outline_, now, book_missing_, bedtime);
            book_.SetMotionEnabled(motion_enabled_.load());
            if (!selftest_seen_.load() && !book_.Bedtime() &&
                book_.Missing() == kid_app::BookMissing::None &&
                book_outline_.kpb2 && book_outline_.content_id != 0 &&
                !book_outline_.branching) {
                const uint8_t resume_page = SaveArchiveBookResumeNow(book_outline_.content_id);
                if (resume_page >= 2 && resume_page <= book_outline_.pages) {
                    while (book_.View().page < resume_page && !book_.AtEnd()) {
                        (void)book_.OnInput(kid_app::InputKind::DialDown, now);
                    }
                    ESP_LOGI(TAG, "PET_BOOK_RESUME book=%u page=%u/%u",
                             static_cast<unsigned>(book_outline_.content_id),
                             static_cast<unsigned>(book_.View().page),
                             static_cast<unsigned>(book_outline_.pages));
                }
            }
            book_gesture_.store(0);
            book_shown_.store(0);
            ESP_LOGI(TAG,
                     "PET_BOOK_OPEN book=%s pages=%u grey=%u questions=%u kpb2=%d branching=%d "
                     "interactive=%d series=%u:%u/%u bedtime=%d",
                     BookLogId(), static_cast<unsigned>(book_outline_.pages),
                     static_cast<unsigned>(book_outline_.GreyPages()),
                     static_cast<unsigned>(book_outline_.QuestionTotal()),
                     book_outline_.kpb2 ? 1 : 0, book_outline_.branching ? 1 : 0,
                     book_outline_.interactive ? 1 : 0,
                     static_cast<unsigned>(book_outline_.series_id),
                     static_cast<unsigned>(book_outline_.series_index),
                     static_cast<unsigned>(book_outline_.series_count),
                     book_.Bedtime() ? 1 : 0);
            // No book: the picture says why (card / book), a press or long
            // press goes home; nothing is read aloud or remembered.
            if (book_.Missing() != kid_app::BookMissing::None)
                ESP_LOGW(TAG, "PET_BOOK_MISSING reason=%s book=%s",
                         kid_app::BookMissingName(book_.Missing()), BookLogId());
            kid_app::BookStep open{};
            open.publish = true;
            ApplyBookStep(open, "open");
        }
        book_.SetMotionEnabled(motion_enabled_.load());
        book_motion_.store(book_.WantsMotion());
        const uint8_t pending_gesture = book_gesture_.exchange(0);
        if (pending_gesture)
            ApplyBookStep(
                book_.OnGesture(static_cast<kid_app::Gesture>(pending_gesture), now), "gesture");
        const uint32_t shown = book_shown_.exchange(0);
        if (shown) ApplyBookStep(book_.OnShown(kid_app::BookViewOf(UnpackPetScene(shown)), now),
                                 "shown");
        ApplyBookStep(book_.Tick(now), "tick");
        book_motion_.store(book_.WantsMotion());
    }

    void ApplyBookStep(const kid_app::BookStep& step, const char* why) {
        PlayBookClip(step.clip);
        if (step.publish) {
            SceneStateLock lock(scene_state_mutex_);
            const auto scene = book_.Scene();
            const uint32_t packed = PackPetScene(scene);
            book_scene_.store(packed);
            last_pet_scene_.store(packed);
            if (!sleep_active_.load()) pet_mailbox_.Publish(scene);
            const auto& view = book_.View();
            ESP_LOGI(TAG, "PET_BOOK_VIEW page=%u q=%u sel=%u marked=%d end=%d why=%s",
                     static_cast<unsigned>(view.page), static_cast<unsigned>(view.question),
                     static_cast<unsigned>(view.highlight), view.marked ? 1 : 0,
                     book_.AtEnd() ? 1 : 0, why);
        }
        if (step.answer != kid_app::BookAnswer::None) {
            static const char* const kResult[] = {"none", "choice", "right", "wrong"};
            ESP_LOGI(TAG, "PET_BOOK_ANSWER result=%s chosen=%u page=%u q=%u",
                     kResult[static_cast<int>(step.answer)], static_cast<unsigned>(step.chosen),
                     static_cast<unsigned>(book_.View().page),
                     static_cast<unsigned>(book_.View().question));
        }
        if (step.memory.kind != kid_app::BookMemoryKind::None) RecordBookMemory(step.memory);
        if (step.branch_ending != kid_app::kNoBranchEnding ||
            step.memory.kind == kid_app::BookMemoryKind::Finished)
            RecordBookAchievements(step);
        if (!book_.Bedtime() && book_.Missing() == kid_app::BookMissing::None &&
            book_outline_.kpb2 && book_outline_.content_id != 0) {
            if (step.revealed) {
                SaveArchiveRecordBookReveal(book_outline_.content_id,
                                            static_cast<uint8_t>(book_.View().page));
            }
            if (step.memory.kind == kid_app::BookMemoryKind::Finished) {
                SaveArchiveMarkBookFinished(book_outline_.content_id);
            } else if (step.publish && !book_.AtEnd() && book_.View().page >= 1 &&
                       book_.View().question == 0) {
                SaveArchiveRecordBookPage(book_outline_.content_id,
                                          static_cast<uint8_t>(book_.View().page),
                                          static_cast<uint8_t>(book_outline_.pages));
            }
        }
        if (step.revealed)
            ESP_LOGI(TAG, "PET_BOOK_REVEAL page=%u", static_cast<unsigned>(book_.View().page));
        if (step.bedtime_off) ESP_LOGI(TAG, "PET_BOOK_BEDTIME off=dial");
        if (book_.NextBookId() != 0 && step.publish)
            ESP_LOGI(TAG, "PET_BOOK_NEXT content=%u", static_cast<unsigned>(book_.NextBookId()));
        if (step.sleep) {
            // The bedtime story is over and TuanTuan yawned: the same flow as
            // PWR / the rail (sleeping picture, 3 s to cancel).
            ESP_LOGI(TAG, "PET_BOOK_BEDTIME sleep=1");
            HandleSleepAction(sleep_flow_.Request(NowMs()));
        }
        if (step.home) {
            ESP_LOGI(TAG, "PET_BOOK_HOME");
            if (!pet_service_.PostLocal(kid_app::PetAction::StopStory)) {
                ESP_LOGW(TAG, "PET_INPUT_REJECTED");
                EscapeStoryHome("rejected");  // a long press always gets home
            }
        }
    }

    // pet_input. The story worker plays it through StoryAudioBegin/Push
    // (Pet mode, awake, XiaoZhi idle, parent volume cap); last wins.
    void PlayBookClip(const kid_app::BookClip& clip) {
        if (clip.kind == kid_app::BookClipKind::None || !story_pcm_.Ready()) return;
        if (clip.kind == kid_app::BookClipKind::Stop) {
            story_pcm_.Stop();
            StoryAudioCancel(this);
            return;
        }
        if (sleep_active_.load()) return;
        menu_prompt_scheduler_.Cancel();
        if (prompt_playing_.load() ||
            (prompt_queue_ && uxQueueMessagesWaiting(prompt_queue_) > 0)) {
            StopPrompt();
        }
        const auto kind = clip.kind == kid_app::BookClipKind::Page     ? kid_app::StoryClip::Page
                          : clip.kind == kid_app::BookClipKind::Prompt ? kid_app::StoryClip::Prompt
                          : clip.kind == kid_app::BookClipKind::Reveal ? kid_app::StoryClip::Reveal
                                                                       : kid_app::StoryClip::Option;
        static const char* const kKind[] = {"page", "prompt", "option", "reveal"};
        story_pcm_.RequestClip(kind, clip.page, clip.question, clip.option);
        ESP_LOGI(TAG, "PET_BOOK_AUDIO kind=%s page=%u q=%u option=%u",
                 kKind[static_cast<int>(kind)], static_cast<unsigned>(clip.page),
                 static_cast<unsigned>(clip.question), static_cast<unsigned>(clip.option));
    }

    // ADR-012: a book like (dial press on a like option of a like question)
    // or "book finished" becomes a MemoryEvent only through BookMemoryEvent
    // (the kid_app choice guard), then goes to the ledger like every other
    // memory (RecordMemory). Id and day go back to 0: the atomic Pet worker
    // assigns the next local id (shared replay window) and the RTC day.
    void RecordBookMemory(const kid_app::BookMemoryRequest& request) {
        kid_app::MemoryEvent event{};
        if (!kid_app::BookMemoryEvent(book_outline_, request, kid_app::kLocalEventBit, 0,
                                      &event)) {
            ESP_LOGW(TAG, "PET_BOOK_MEMORY_REJECTED kind=%u", static_cast<unsigned>(request.kind));
            return;
        }
        event.id = 0;
        const bool posted = RecordMemory(event);
        if (event.kind == kid_app::MemoryEventKind::PreferenceChosen)
            ESP_LOGI(TAG, "PET_BOOK_MEMORY kind=like like=%u:%u posted=%d",
                     static_cast<unsigned>(event.slot), static_cast<unsigned>(event.option),
                     posted ? 1 : 0);
        else
            ESP_LOGI(TAG, "PET_BOOK_MEMORY kind=finished book=%u posted=%d",
                     static_cast<unsigned>(event.option), posted ? 1 : 0);
    }

    // V9 B2: Device-sourced reading achievements (branch ending mask and full
    // series completion) go through their kid_app guards and PostCare.
    void RecordBookAchievements(const kid_app::BookStep& step) {
        if (step.branch_ending != kid_app::kNoBranchEnding) {
            kid_app::CareEvent care_event{};
            if (kid_app::BookBranchEndingEvent(book_outline_, step.branch_ending,
                                               kid_app::kLocalEventBit, 0, &care_event)) {
                care_event.id = 0;
                care_event.minute = 0;
                const bool posted = pet_service_.PostCare(care_event);
                ESP_LOGI(TAG, "PET_BOOK_BRANCH_ENDING book=%u ending=%u posted=%d",
                         static_cast<unsigned>(care_event.slot),
                         static_cast<unsigned>(care_event.option), posted ? 1 : 0);
            }
        }
        if (step.memory.kind == kid_app::BookMemoryKind::Finished &&
            book_outline_.series_id != 0) {
            uint16_t recent[kid_app::MemoryStore::kRecentBookCapacity] = {};
            size_t recent_count = 0;
            {
                const auto memory = pet_service_.MemoryNow();
                recent_count = memory.RecentBookCount();
                for (size_t i = 0; i < recent_count && i < kid_app::MemoryStore::kRecentBookCapacity;
                     ++i)
                    recent[i] = memory.RecentBookAt(i);
            }
            if (book_outline_.series_next != 0) {
                char next_id[sizeof(shelf_last_)]{};
                if (ShelfHasContentId(book_outline_.series_next, next_id, sizeof(next_id))) {
                    std::snprintf(shelf_last_, sizeof(shelf_last_), "%s", next_id);
                }
            }
            if (kid_app::IsSeriesFinished(shelf_, book_outline_.series_id,
                                          static_cast<uint8_t>(book_outline_.series_count), recent,
                                          recent_count, book_outline_.content_id)) {
                kid_app::CareEvent series_event{};
                if (kid_app::BookSeriesFinishedEvent(book_outline_.series_id,
                                                     kid_app::kLocalEventBit, 0, &series_event)) {
                    series_event.id = 0;
                    series_event.minute = 0;
                    const bool posted = pet_service_.PostCare(series_event);
                    ESP_LOGI(TAG, "PET_BOOK_SERIES_DONE series=%u posted=%d",
                             static_cast<unsigned>(book_outline_.series_id), posted ? 1 : 0);
                    if (posted && !selftest_seen_.load()) {
                        const uint16_t done_clip = kid_app::CarePhraseId(
                            kid_app::CareLine::SeriesDone, 0, pet_service_.TemperamentNow());
                        PostCareLines(&done_clip, 1);
                    }
                }
            }
        }
    }

    bool ShelfHasContentId(uint16_t content_id, char* out_id = nullptr, size_t out_cap = 0) {
        if (content_id == 0) return false;
        SceneStateLock lock(scene_state_mutex_);
        for (size_t i = 0; i < shelf_.Count(); ++i) {
            const auto& b = shelf_.At(i);
            if (b.entry.content_id == content_id) {
                if (out_id && out_cap > 0) std::snprintf(out_id, out_cap, "%s", b.id);
                return true;
            }
        }
        return false;
    }

    bool AllocBookFrames() {
        if (book_base_) return true;
        void* memory[3] = {};
        for (auto& m : memory) {
            m = heap_caps_malloc(sizeof(kid_app::MonoFrame), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
            if (!m) {
                for (auto* f : memory) heap_caps_free(f);
                ESP_LOGE(TAG, "PET_BOOK_FRAMES_FAILED");
                return false;
            }
        }
        book_base_ = new (memory[0]) kid_app::MonoFrame();
        book_panel_frame_ = new (memory[1]) kid_app::MonoFrame();
        book_next_ = new (memory[2]) kid_app::MonoFrame();
        return true;
    }

    // kid_epd: 4-grey page. Card reads and plane split happen before the
    // display lock; one 192 KiB PSRAM block only while drawing.
    bool ShowBookGreyLocked(kid_app::ContentPackReader& content, uint16_t page, bool bedtime) {
        const size_t grey_bytes = kid_app::ContentPackReader::kGreyBytes;
        const size_t plane = kid_app::ContentPackReader::kMonoBytes;
        auto* grey = static_cast<uint8_t*>(
            heap_caps_malloc(grey_bytes + 2 * plane, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
        if (!grey) return false;
        uint8_t* ram24 = grey + grey_bytes;
        uint8_t* ram26 = ram24 + plane;
        const bool read = content.ReadGrey(page, grey, grey_bytes);
        if (read && bedtime) kid_app::BedtimeTone(grey, grey_bytes);  // V8 low contrast
        const bool okay = read &&
                          kid_app::EpdGreyPlanes(grey, grey_bytes, ram24, ram26) &&
                          display_->ShowBookGrey(ram24, ram26, book_base_->Data().data());
        heap_caps_free(grey);
        return okay;
    }

    // kid_epd (pet_screen_mutex_). A new page (or a question ending) is a
    // full refresh: 4-grey when the page has a grey picture, else 1-bit.
    // Question cards and the dial highlight are 1-bit partial refreshes on
    // top. False = not a page of this book or a card/panel failure.
    bool DrawBookLocked(const kid_app::SceneModel& scene, kid_app::RefreshMode* mode) {
        auto& content = story_sd_.Reader()->Content();
        const auto view = kid_app::BookViewOf(scene);
        kid_app::ContentPage page{};
        if (!content.Page(view.page, &page) || !AllocBookFrames()) {
            book_panel_valid_ = false;
            return false;
        }
        const uint32_t started_ms = NowMs();
        const bool same_page = book_panel_valid_ && book_panel_.page == view.page;
        const char* how = "partial";
        if (!same_page || (!view.question && book_panel_.question)) {
            book_panel_valid_ = false;
            if (view.revealed) {
                if (!story_sd_.Reader()->ReadRevealFrame(view.page, *book_base_)) return false;
                if (!display_->ShowBookMono(book_base_->Data().data())) return false;
                how = "reveal_mono";
                *mode = kid_app::RefreshMode::Full;
                *book_panel_frame_ = *book_base_;
                book_panel_ = kid_app::BookView{};
                book_panel_.page = view.page;
                book_panel_.revealed = true;
                book_panel_valid_ = true;
            } else {
                if (!story_sd_.Reader()->ReadFrame(view.page, *book_base_)) return false;
                bool okay = false;
                how = "mono";
                const bool with_hint = view.action_hint != kid_app::PageAction::None;
                if (page.has_grey && kBookGreyEnabled) {
                    okay = ShowBookGreyLocked(content, view.page, view.bedtime);
                    how = okay ? "grey" : "mono_after_grey";
                    if (okay) {
                        *book_panel_frame_ = *book_base_;
                        if (with_hint) {
                            *book_next_ = *book_base_;
                            kid_app::ComposeBookActionHint(view.action_hint, *book_next_);
                            kid_app::ForceBookActionHint(*book_next_, *book_panel_frame_);
                            if (!display_->ShowBookPartial(book_next_->Data().data(),
                                                           book_panel_frame_->Data().data()))
                                return false;
                            *book_panel_frame_ = *book_next_;
                        }
                    }
                }
                if (!okay) {
                    *book_next_ = *book_base_;
                    if (with_hint) kid_app::ComposeBookActionHint(view.action_hint, *book_next_);
                    okay = display_->ShowBookMono(book_next_->Data().data());
                    if (!okay) return false;
                    *book_panel_frame_ = *book_next_;
                }
                *mode = kid_app::RefreshMode::Full;
                book_panel_ = kid_app::BookView{};
                book_panel_.page = view.page;
                book_panel_.action_hint = view.action_hint;
                book_panel_valid_ = true;
            }
        } else if (view.revealed && !book_panel_.revealed) {
            if (!story_sd_.Reader()->ReadRevealFrame(view.page, *book_base_)) {
                book_panel_valid_ = false;
                return false;
            }
            *book_next_ = *book_base_;
            kid_app::ForceBookActionHint(*book_next_, *book_panel_frame_);
            if (!display_->ShowBookPartial(book_next_->Data().data(),
                                           book_panel_frame_->Data().data())) {
                book_panel_valid_ = false;
                return false;
            }
            *book_panel_frame_ = *book_next_;
            book_panel_.revealed = true;
            book_panel_.action_hint = kid_app::PageAction::None;
            how = "reveal";
            *mode = kid_app::RefreshMode::Partial;
        } else {
            *mode = kid_app::RefreshMode::Partial;
        }
        if (view.question && view != book_panel_) {
            *book_next_ = *book_base_;
            bool okay = kid_app::ComposeBookOverlay(content, view, *book_next_);
            // A question's first frame drives every card pixel (the page
            // under the cards may be grey) and clears the previous question's
            // cards; later frames only change the rings.
            if (okay && book_panel_.question != view.question)
                okay = kid_app::ForceBookOverlay(content, view, *book_next_, *book_panel_frame_);
            okay = okay && display_->ShowBookPartial(book_next_->Data().data(),
                                                     book_panel_frame_->Data().data());
            if (!okay) {
                book_panel_valid_ = false;
                ESP_LOGW(TAG, "PET_BOOK_DRAW_FAILED page=%u q=%u",
                         static_cast<unsigned>(view.page), static_cast<unsigned>(view.question));
                return false;
            }
            *book_panel_frame_ = *book_next_;
        }
        book_panel_ = view;
        ESP_LOGI(TAG, "PET_BOOK_DRAW page=%u q=%u sel=%u marked=%d how=%s ms=%u",
                 static_cast<unsigned>(view.page), static_cast<unsigned>(view.question),
                 static_cast<unsigned>(view.highlight), view.marked ? 1 : 0, how,
                 static_cast<unsigned>(NowMs() - started_ms));
        return true;
    }

    // ---- V2-07 option name prompts ----
    // pet_input owns the scheduler; one pet_prompt task streams the embedded
    // clip through the existing XiaoZhi AudioService (single I2S owner).
    kid_app::PromptScheduler prompt_scheduler_;
    QueueHandle_t prompt_queue_ = nullptr;
    // Software prompt volume (%); only the self-test "volume" step lowers
    // it, for this boot only; PromptVolumePct() applies the parent cap. The
    // XiaoZhi codec volume/NVS stay untouched.
    std::atomic<uint8_t> prompt_volume_pct_{100};
    std::atomic<bool> prompt_playing_{false};
    std::atomic<uint32_t> prompt_post_seq_{0};
    std::atomic<uint32_t> prompt_done_seq_{0};
    std::atomic<uint32_t> last_prompt_done_ms_{0};
    static constexpr uint8_t kPromptStop = 0xFF;

    // ---- V2-08 sound pack and V5-04 pet lines ----
    // The same pet_prompt task owns the TF pack (/sdcard/sounds/default.kps,
    // opened and CRC-checked once SD was tried), the bank that falls back to
    // the embedded option clips / a chime, and the planner that picks the
    // pet's reviewed line through Personality. One audio path for all.
    static constexpr uint8_t kSoundSdPending = 0, kSoundSdAbsent = 1, kSoundSdMounted = 2;
    std::atomic<uint8_t> sound_sd_{kSoundSdPending};
    std::atomic<uint32_t> phrase_tokens_{0};
    kid_app::SoundPackFilePort sound_file_;
    kid_app::SoundPackReader sound_pack_;
    kid_app::SoundBank sound_bank_{&kid_app::LoadPromptClip};
    kid_app::PhrasePlanner phrase_planner_;  // gentle until the parent sets one (V5-06)
    kid_app::MemoryPhraseSelector memory_phrases_;  // V5-04: yesterday's book, a chosen like
    // Set by the pickup gesture just before its Pickup action; the Greeting
    // line that follows may then mention a like (not the rail's Chat item).
    std::atomic<bool> pickup_gesture_{false};
    bool sound_pack_tried_ = false;
    bool usb_sd_update_started_ = false;
    std::atomic<bool> sd_update_pause_sound_{false};
    std::atomic<bool> sd_sound_paused_{false};
    std::atomic<bool> sd_reload_sound_{false};
    std::atomic<bool> sd_reload_games_{false};
    std::atomic<bool> sd_reload_books_{false};
    std::atomic<uint32_t> last_usb_book_ms_{0};

    static void OnUsbBeforeCommit(void* ctx, const char* type, const char* id) {
        if (!ctx || !type) return;
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(ctx);
        if (std::strcmp(type, "sound") == 0 && id && std::strcmp(id, "default") == 0) {
            self->ReleaseSoundPackForUsbUpdate(id);
        } else if (std::strcmp(type, "english") == 0) {
            self->StopRhythmSoundAudio();
            std::lock_guard<std::mutex> lock(self->rsnd_pack_mutex_);
            self->english_cards_.ClosePack();
        } else if (std::strcmp(type, "book") == 0 && id && self->story_sd_.Ready() &&
                   std::strcmp(self->BookLogId(), id) == 0) {
            if (self->pet_screen_mutex_ &&
                xSemaphoreTake(self->pet_screen_mutex_, pdMS_TO_TICKS(500)) == pdTRUE) {
                self->story_sd_.CloseBook();
                xSemaphoreGive(self->pet_screen_mutex_);
            }
        }
    }

    static void OnUsbAfterCommit(void* ctx, const char* type, const char* id) {
        if (!ctx || !type) return;
        auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(ctx);
        ESP_LOGI(TAG, "PET_USB_COMMIT type=%s id=%s", type, id ? id : "");
        if (std::strcmp(type, "sound") == 0 && id && std::strcmp(id, "default") == 0) {
            self->sd_reload_sound_.store(true);
            self->sd_update_pause_sound_.store(false);
            self->StopPrompt();
        } else if (std::strcmp(type, "game") == 0) {
            self->sd_reload_games_.store(true);
            self->StopPrompt();
        } else if (std::strcmp(type, "book") == 0) {
            self->last_usb_book_ms_.store(self->NowMs());
            self->sd_reload_books_.store(true);
        }
    }

    void ReleaseSoundPackForUsbUpdate(const char* id) {
        sd_sound_paused_.store(false);
        sd_update_pause_sound_.store(true);
        StopPrompt();
        for (int i = 0; i < 200 && !sd_sound_paused_.load(); ++i) {
            vTaskDelay(pdMS_TO_TICKS(10));
        }
        ESP_LOGI(TAG, "PET_USB_SOUND_PAUSE id=%s paused=%d", id, sd_sound_paused_.load() ? 1 : 0);
    }

    void LoadSoundPack() {
        sound_pack_tried_ = true;
        sound_pack_.Close();
        sound_file_.Close();
        const uint32_t started_ms = NowMs();
        const char* state = "no_sd";
        if (sound_sd_.load() == kSoundSdMounted) {
            state = "absent";
            sound_pack_.SetLazyVerify(true);
            if (sound_file_.Open("/sdcard/sounds", "default")) {
                state = sound_pack_.Open(sound_file_) ? "ready" : "invalid";
                if (!sound_pack_.Ready()) sound_file_.Close();
            }
        }
        sound_bank_.UsePack(&sound_pack_);
        ESP_LOGI(TAG, "PET_SOUND_PACK state=%s clips=%u rev=%u ms=%u", state,
                 static_cast<unsigned>(sound_pack_.ClipCount()),
                 static_cast<unsigned>(sound_pack_.Revision()),
                 static_cast<unsigned>(NowMs() - started_ms));
        if (!usb_sd_update_started_) {
            usb_sd_update_started_ = true;
            kid_app::SdUpdateHooks hooks{};
            hooks.context = this;
            hooks.before_commit = &WaveshareEsp32s3ePaper3inch97::OnUsbBeforeCommit;
            hooks.after_commit = &WaveshareEsp32s3ePaper3inch97::OnUsbAfterCommit;
            kid_app::SetUsbSdUpdateHooks(hooks);
        }
        LoadGamePack();  // V4-06: same card, same task
        kid_app::StartUsbSdUpdate(sound_sd_.load() == kSoundSdMounted);
    }

    // Any task. Never asleep (good night only while falling asleep) or
    // napping; the player re-checks voice / Pet mode before and while it
    // plays. Overwrites a waiting option prompt, like a newer prompt would.
    // V8: `care` (count ids, care_phrases.h) are read after the line.
    void PostPhrase(kid_app::PhraseContext context, const uint16_t* care = nullptr,
                    size_t count = 0) {
        if (!pet_mode_.load() || napping_.load() || ParentMenuOpen() || GameActive() ||
            (sleep_active_.load() && context != kid_app::PhraseContext::Bedtime))
            return;
        kid_app::PromptRequest request{};
        request.phrase = static_cast<uint8_t>(1 + static_cast<uint8_t>(context));
        request.token = phrase_tokens_.fetch_add(1) + 1;
        for (size_t i = 0; care && i < count && i < kid_app::PromptRequest::kCareLines; ++i)
            request.care[request.care_count++] = care[i];
        PostPrompt(request);
    }

    // V8 reviewed care lines, in order (a session reaction, the diary). Like
    // PostPhrase, but also inside the care frame of the game.
    void PostCareLines(const uint16_t* ids, size_t count) {
        if (!ids || !count || !pet_mode_.load() || napping_.load() || ParentMenuOpen() ||
            sleep_active_.load())
            return;
        kid_app::PromptRequest request{};
        request.token = care_tokens_.fetch_add(1) + 1;
        for (size_t i = 0; i < count && i < kid_app::PromptRequest::kCareLines; ++i)
            if (ids[i]) request.care[request.care_count++] = ids[i];
        if (request.care_count) PostPrompt(request);
    }

    void MarkPromptSeqDone(uint32_t seq) {
        if (seq == 0) return;
        const uint32_t cur = prompt_done_seq_.load();
        if (static_cast<int32_t>(seq - cur) > 0) prompt_done_seq_.store(seq);
    }

    void PostPrompt(kid_app::PromptRequest request) {
        if (!prompt_queue_) return;
        uint32_t seq = prompt_post_seq_.fetch_add(1) + 1;
        if (seq == 0) seq = prompt_post_seq_.fetch_add(1) + 1;
        request.seq = seq;
        xQueueOverwrite(prompt_queue_, &request);
    }
    void StopPrompt() {
        kid_app::PromptRequest stop{};
        stop.index = kPromptStop;
        PostPrompt(stop);
    }

    // Same guard as story narration (StoryAudioBegin/Push); the good-night
    // line may also play on the sleep scene.
    bool PromptAllowed(bool bedtime = false) {
        return pet_mode_.load() && (bedtime || !sleep_active_.load()) &&
               Application::GetInstance().GetDeviceState() == kDeviceStateIdle;
    }

    void PromptTaskLoop() {
        kid_app::PromptRequest request{};
        int16_t chunk[480];
        for (;;) {
            prompt_playing_.store(false);
            if (sd_update_pause_sound_.load()) {
                sound_bank_.UsePack(nullptr);
                sound_pack_.Close();
                sound_file_.Close();
                sd_sound_paused_.store(true);
                while (sd_update_pause_sound_.load()) vTaskDelay(pdMS_TO_TICKS(20));
                sd_sound_paused_.store(false);
                if (sd_reload_sound_.exchange(false)) sound_pack_tried_ = false;
                continue;
            }
            if (sd_reload_sound_.exchange(false)) sound_pack_tried_ = false;
            if (!sound_pack_tried_ && sound_sd_.load() != kSoundSdPending) LoadSoundPack();
            if (sd_reload_games_.exchange(false) && sound_sd_.load() == kSoundSdMounted) LoadGamePack();
            if (xQueueReceive(prompt_queue_, &request,
                              sound_pack_tried_ ? portMAX_DELAY : pdMS_TO_TICKS(500)) != pdTRUE)
                continue;
            struct PromptSeqGuard {
                WaveshareEsp32s3ePaper3inch97* self;
                uint32_t seq;
                ~PromptSeqGuard() {
                    self->prompt_playing_.store(false);
                    self->MarkPromptSeqDone(seq);
                }
            } seq_guard{this, request.seq};
            if (sd_update_pause_sound_.load() || sd_reload_sound_.load() || sd_reload_games_.load()) continue;
            if (request.index != kPromptStop) prompt_playing_.store(true);
            // V5-04: pick the pet's line first; one too soon after the last
            // is dropped without cutting what is playing.
            const bool phrase = request.phrase != 0;
            // V9 1E: a game's spoken rule comes from the TF sound pack when
            // it holds the clip and then plays like a pet line (same volume,
            // same arbitration). Without a recording the game plays its old
            // prompt tone, so no pack (or an older one) changes nothing.
            kid_app::SoundClip rule_clip;
            const bool rule_found =
                kid_app::IsGameRuleClip(request.game) &&
                sound_bank_.LoadGameRule(kid_app::GameRuleGameId(request.game), &rule_clip);
            const kid_app::RulePlan rule_plan = kid_app::PlanGameRule(request.game, rule_found);
            const bool rule_recorded = rule_plan.source == kid_app::RuleSource::Pack;
            if (rule_plan.source == kid_app::RuleSource::Pack)
                ESP_LOGI(TAG, "PET_GAME_RULE_PACK game=%u token=%u",
                         static_cast<unsigned>(kid_app::GameRuleGameId(request.game)),
                         static_cast<unsigned>(request.token));
            else if (rule_plan.source == kid_app::RuleSource::Tone)
                ESP_LOGI(TAG, "PET_GAME_RULE_TONE game=%u token=%u",
                         static_cast<unsigned>(kid_app::GameRuleGameId(request.game)),
                         static_cast<unsigned>(request.token));
            request.game = rule_plan.game_clip;
            const bool game = request.game != 0 && !rule_recorded;  // V4-06 mini-game clip
            // V8: a request with only care lines plays care[0] now.
            const bool care = !phrase && !game && !rule_recorded && request.care_count != 0;
            const bool guide = !phrase && !game && !rule_recorded && !care && request.guide != 0;
            const bool menu_prompt = !phrase && !game && !rule_recorded && !care && !guide &&
                                     request.menu_prompt != 0;
            const auto context =
                static_cast<kid_app::PhraseContext>(phrase ? request.phrase - 1 : 0);
            const bool bedtime = phrase && context == kid_app::PhraseContext::Bedtime;
            // V5-01: the parent-set temperament from the ledger's memory
            // (gentle until a parent sets one).
            if (phrase) phrase_planner_.SetTemperament(pet_service_.TemperamentNow());
            // Consumed even if the line is dropped below: one gesture, one chance.
            const bool pickup_line =
                phrase && context == kid_app::PhraseContext::Greeting &&
                pickup_gesture_.exchange(false);
            uint16_t phrase_id = phrase ? phrase_planner_.Next(context, NowMs()) : 0;
            if (phrase && !phrase_id) {
                ESP_LOGI(TAG, "PET_PHRASE_SKIPPED ctx=%s reason=gap",
                         kid_app::PhraseContextName(context));
                if (request.care_count && !uxQueueMessagesWaiting(prompt_queue_)) {
                    kid_app::PromptRequest rest{};  // V8: the care lines still play
                    rest.token = request.token;
                    rest.care_next = true;
                    rest.care_count = request.care_count;
                    rest.care = request.care;
                    uint32_t next_seq = prompt_post_seq_.fetch_add(1) + 1;
                    if (next_seq == 0) next_seq = prompt_post_seq_.fetch_add(1) + 1;
                    rest.seq = next_seq;
                    if (xQueueSend(prompt_queue_, &rest, 0) != pdPASS) MarkPromptSeqDone(next_seq);
                }
                continue;
            }
            // V5-04: a memory line (yesterday's book at good morning, a chosen
            // like on a pickup gesture) when the ledger really has one; the
            // plain line above is the fallback. The pack holds no clips for
            // slot lines yet, so they only log (src=text); a recorded clip
            // would replace the plain line.
            if (phrase && (context == kid_app::PhraseContext::MorningRecap || pickup_line)) {
                const auto kind = context == kid_app::PhraseContext::MorningRecap
                                      ? kid_app::MemoryPhraseKind::MorningRecap
                                      : kid_app::MemoryPhraseKind::PickupLike;
                const auto memory = pet_service_.MemoryNow();
                const auto choice = memory_phrases_.Select(kind, memory, local_day_.load(),
                                                           quiet_hours_.load(), NowMs());
                if (choice.use) {
                    kid_app::SoundClip memory_clip;
                    const bool recorded = sound_bank_.LoadPhrase(choice.phrase_id, &memory_clip) &&
                                          memory_clip.source == kid_app::SoundClip::Source::Pack;
                    if (recorded) phrase_id = choice.phrase_id;
                    ESP_LOGI(TAG, "PET_MEMORY_PHRASE ctx=%s id=%u src=%s slot=%u value=%u",
                             kid_app::MemoryPhraseKindName(kind),
                             static_cast<unsigned>(choice.phrase_id), recorded ? "pack" : "text",
                             static_cast<unsigned>(choice.slot), static_cast<unsigned>(choice.value));
                } else {
                    ESP_LOGI(TAG, "PET_MEMORY_DECISION ctx=%s used=0 reason=%s",
                             kid_app::MemoryPhraseKindName(kind),
                             kid_app::MemoryPhraseReasonName(choice.reason));
                }
            }
            auto& audio = Application::GetInstance().GetAudioService();
            // Newest request wins: invalidate audio queued for an older prompt
            // (not the tail of the line a V8 continuation follows).
            if (!request.care_next) audio.CancelLocalStoryPcm();
            if (request.index == kPromptStop) continue;
            // Logs: PET_PROMPT_* index=<rail item>, PET_PHRASE_* id=<phrase id>.
            const char* kind = phrase ? "PHRASE" : "PROMPT";
            const char* key = phrase ? "id" : "index";
            unsigned what = phrase ? phrase_id : request.index;
            if (game || rule_recorded) {  // V4-06: PET_GAME_* clip=<mini-game clip id>
                kind = "GAME";
                key = "clip";
                what = request.game;
            }
            if (care) {  // V8: PET_CARE_* id=<care line id>
                kind = "CARE";
                key = "id";
                what = request.care[0];
            }
            if (guide) {  // V10: PET_GUIDE_* id=<guide clip id 750..799>
                kind = "GUIDE";
                key = "id";
                what = request.guide;
            }
            if (menu_prompt) {  // V10+: PET_MENU_PROMPT_* id=<800..949>
                kind = "MENU_PROMPT";
                key = "id";
                what = request.menu_prompt;
            }
            kid_app::SoundClip clip;
            kid_app::GameClip game_clip;
            if (menu_prompt) {
                if (!sound_bank_.LoadMenuPrompt(request.menu_prompt, &clip)) continue;
            } else if (game     ? !kid_app::LoadGameClip(GamePackNow(request.game_course), request.game,
                                                &game_clip)
                : rule_recorded ? false  // already loaded into rule_clip
                : care   ? !sound_bank_.LoadCareLine(request.care[0], &clip)
                : guide  ? !sound_bank_.LoadGuideClip(request.guide, &clip)
                : phrase ? !sound_bank_.LoadPhrase(phrase_id, &clip)
                         : !sound_bank_.LoadOption(request.index, &clip)) {
                ESP_LOGW(TAG, "PET_%s_FAILED %s=%u reason=clip", kind, key, what);
                continue;
            }
            if (game) clip.samples = game_clip.samples;  // streamed by game_clip below
            else if (rule_recorded) clip = rule_clip;
            const uint64_t session =
                (uint64_t{(game || rule_recorded) ? 0x47414D45u
                          : care ? 0x43415245u : guide ? 0x47554944u
                          : menu_prompt ? 0x4D454E55u
                          : phrase ? 0x50485253u
                                   : 0x50524F4Du} << 32) |
                request.token;
            if (game)
                ESP_LOGI(TAG, "PET_GAME_PLAY clip=%u src=%s token=%u samples=%u", what,
                         kid_app::GameClipSourceName(game_clip.source),
                         static_cast<unsigned>(request.token),
                         static_cast<unsigned>(clip.samples));
            else if (rule_recorded)
                ESP_LOGI(TAG, "PET_GAME_PLAY clip=%u src=%s token=%u samples=%u", what,
                         kid_app::SoundSourceName(clip.source),
                         static_cast<unsigned>(request.token),
                         static_cast<unsigned>(clip.samples));
            else if (guide)
                ESP_LOGI(TAG, "PET_GUIDE_PLAY id=%u src=%s token=%u samples=%u", what,
                         kid_app::SoundSourceName(clip.source),
                         static_cast<unsigned>(request.token),
                         static_cast<unsigned>(clip.samples));
            else if (menu_prompt)
                ESP_LOGI(TAG, "PET_MENU_PROMPT_PLAY id=%u src=%s token=%u samples=%u", what,
                         kid_app::SoundSourceName(clip.source),
                         static_cast<unsigned>(request.token),
                         static_cast<unsigned>(clip.samples));
            else if (phrase)
                ESP_LOGI(TAG, "PET_PHRASE_PLAY id=%u ctx=%s src=%s token=%u samples=%u", what,
                         kid_app::PhraseContextName(context), kid_app::SoundSourceName(clip.source),
                         static_cast<unsigned>(request.token), static_cast<unsigned>(clip.samples));
            else
                ESP_LOGI(TAG, "PET_PROMPT_PLAY index=%u token=%u samples=%u src=%s", what,
                         static_cast<unsigned>(request.token), static_cast<unsigned>(clip.samples),
                         kid_app::SoundSourceName(clip.source));
            if (PromptVolumePct() == 0) {
                prompt_playing_.store(false);
                continue;
            }
            bool started = false, allowed = true;
            for (int i = 0; i < 150 && !started; ++i) {  // older audio drains first
                if (uxQueueMessagesWaiting(prompt_queue_)) break;
                allowed = PromptAllowed(bedtime);
                if (!allowed) break;
                started = audio.BeginLocalStoryPcm(session);
                if (!started) vTaskDelay(pdMS_TO_TICKS(10));
            }
            if (!started) {
                if (!allowed)
                    ESP_LOGI(TAG, "PET_%s_INTERRUPTED %s=%u reason=state", kind, key, what);
                else if (uxQueueMessagesWaiting(prompt_queue_))
                    ESP_LOGI(TAG, "PET_%s_INTERRUPTED %s=%u", kind, key, what);
                else
                    ESP_LOGW(TAG, "PET_%s_FAILED %s=%u reason=busy", kind, key, what);
                continue;
            }
            const uint32_t started_ms = NowMs();
            size_t offset = 0;
            int stalls = 0;
            bool interrupted = false, state_lost = false;
            while (offset < clip.samples) {
                if (uxQueueMessagesWaiting(prompt_queue_)) {
                    interrupted = true;
                    break;
                }
                const size_t n = game ? game_clip.Copy(offset, chunk, 480)
                                      : clip.Copy(offset, chunk, 480);
                if (n == 0) break;  // TF card read failed
                kid_app::ScalePcm(chunk, n, PromptVolumePct());
                if (audio.TryQueueLocalStoryPcm(session, chunk, n)) {
                    offset += n;
                    stalls = 0;
                    continue;
                }
                // Refused: either the 2-frame queue is full (wait) or the
                // session was cancelled (voice, pet mode off, sleep).
                if (!PromptAllowed(bedtime)) {
                    state_lost = true;
                    break;
                }
                if (++stalls > 50) break;  // 0.5 s: output stuck
                vTaskDelay(pdMS_TO_TICKS(10));
            }
            if (state_lost)
                ESP_LOGI(TAG, "PET_%s_INTERRUPTED %s=%u reason=state", kind, key, what);
            else if (interrupted)
                ESP_LOGI(TAG, "PET_%s_INTERRUPTED %s=%u", kind, key, what);
            else if (offset < clip.samples)
                ESP_LOGW(TAG, "PET_%s_FAILED %s=%u reason=queue", kind, key, what);
            else
                ESP_LOGI(TAG, "PET_%s_QUEUED %s=%u ms=%u", kind, key, what,
                         static_cast<unsigned>(NowMs() - started_ms));
            // V8: the next care line follows, unless something newer is waiting.
            const bool done = !state_lost && !interrupted && offset >= clip.samples;
            const uint8_t used = care ? 1 : 0;
            if (done && request.care_count > used && !uxQueueMessagesWaiting(prompt_queue_)) {
                kid_app::PromptRequest next{};
                next.token = request.token;
                next.care_next = true;
                for (uint8_t i = used; i < request.care_count; ++i)
                    next.care[next.care_count++] = request.care[i];
                uint32_t next_seq = prompt_post_seq_.fetch_add(1) + 1;
                if (next_seq == 0) next_seq = prompt_post_seq_.fetch_add(1) + 1;
                next.seq = next_seq;
                if (xQueueSend(prompt_queue_, &next, 0) != pdPASS) MarkPromptSeqDone(next_seq);
            }
            if (!state_lost && !interrupted) {
                const uint32_t finished_ms = NowMs();
                last_prompt_done_ms_.store(finished_ms ? finished_ms : 1u);
            }
            prompt_playing_.store(false);
        }
    }

    TaskHandle_t pet_prompt_task_ = nullptr;
    TaskHandle_t pet_input_task_ = nullptr;

    void StartPetInput() {
        prompt_queue_ = xQueueCreate(1, sizeof(kid_app::PromptRequest));
        auto prompt_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->PromptTaskLoop();
        };
        // Prefer 8 KiB PSRAM stack (pet_prompt only uses SDMMC, AudioService, RAM state; never NVS).
        if (!prompt_queue_ ||
            (xTaskCreateWithCaps(prompt_fn, "pet_prompt", 8192, this, 2, &pet_prompt_task_,
                                 MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS &&
             xTaskCreate(prompt_fn, "pet_prompt", 6144, this, 2, &pet_prompt_task_) != pdPASS))
            ESP_LOGW(TAG, "PET_PROMPT_TASK_FAILED");
        pet_input_queue_ = xQueueCreate(16, sizeof(RawKeyEdge));
        if (!pet_input_queue_ ||
            xTaskCreate([](void* context) {
                static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->InputTaskLoop();
            }, "pet_input", 8192, this, 2, &pet_input_task_) != pdPASS) {
            ESP_LOGW(TAG, "PET_INPUT_TASK_FAILED");
            return;
        }
        dial_up_.OnPressDown([this]() { PostKeyEdge(kid_app::InputKey::DialUp, true); });
        dial_up_.OnPressUp([this]() { PostKeyEdge(kid_app::InputKey::DialUp, false); });
        dial_press_.OnPressDown([this]() { PostKeyEdge(kid_app::InputKey::DialPress, true); });
        dial_press_.OnPressUp([this]() { PostKeyEdge(kid_app::InputKey::DialPress, false); });
        dial_down_.OnPressDown([this]() { PostKeyEdge(kid_app::InputKey::DialDown, true); });
        dial_down_.OnPressUp([this]() { PostKeyEdge(kid_app::InputKey::DialDown, false); });
        boot_button_.OnPressDown([this]() { PostKeyEdge(kid_app::InputKey::Boot, true); });
        boot_button_.OnPressUp([this]() { PostKeyEdge(kid_app::InputKey::Boot, false); });
        pwr_button_.OnPressDown([this]() { PostKeyEdge(kid_app::InputKey::Power, true); });
        pwr_button_.OnPressUp([this]() { PostKeyEdge(kid_app::InputKey::Power, false); });
        InitializePetTools();  // S5 voice commands reach pet_input from here on
    }

    // ---- V3-03 PowerManager and V3-04 good morning ----
    // pet_input owns power_; other tasks only post through the atomics.
    // While Pet mode is on, XiaoZhi's PowerSaveTimer no longer powers off
    // (see patch_power_save_timer); PowerManager goes through the sleep flow.
    kid_app::PowerManager power_;
    bool power_pet_mode_ = false;               // pet_input: Pet mode last loop
    std::atomic<bool> power_poke_{false};       // gesture activity
    std::atomic<bool> morning_request_{false};  // alarm wake / self-test step
    std::atomic<bool> morning_shown_{false};    // morning window (no ambient)
    std::atomic<bool> napping_{false};          // drowsy face (no ambient)
    std::atomic<bool> on_battery_{false};       // PMIC discharging (heartbeat)
    std::atomic<bool> selftest_seen_{false};    // a script ran this boot
    int last_wifi_ps_ = -1;                     // pet_input: cached wifi_ps_type_t (-1 = unset)
    // PCF85063 RAM byte, written at every sleep power-off.
    static constexpr uint8_t kSelfTestWakeMark = 0xA5;
    static constexpr int kMorningEnterTries = 45;  // x 2 s for Pet mode

    static bool IsDialInput(kid_app::InputKind kind) {
        return kind == kid_app::InputKind::DialUp || kind == kid_app::InputKind::DialDown ||
               kind == kid_app::InputKind::DialPress || kind == kid_app::InputKind::DialLong;
    }

    // Home with the selection kept: Sunrise first, Animation::Morning then
    // holds the stretch and ends on the sun-up wave.
    kid_app::SceneModel MorningScene() {
        auto scene = UnpackPetScene(last_pet_scene_.load());
        scene.kind = kid_app::SceneKind::Home;
        scene.emotion = kid_app::Emotion::Happy;
        scene.pose = kid_app::ScenePose::Sunrise;
        return scene;
    }

    // UI only: the durable pet state is not touched.
    void PublishPowerScene(bool drowsy) {
        SceneStateLock lock(scene_state_mutex_);
        if (sleep_active_.load()) return;
        auto scene = UnpackPetScene(last_pet_scene_.load());
        if (drowsy) {
            if (!kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load())) return;
            scene.emotion = kid_app::Emotion::Sleepy;
        }
        if (!selftest_seen_.load() &&
            (scene.kind == kid_app::SceneKind::Home || scene.kind == kid_app::SceneKind::Shelf)) {
            scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
        }
        pet_mailbox_.Publish(drowsy ? scene : WithVoiceFace(scene));
    }

    static const char* WifiPsModeName(wifi_ps_type_t mode) {
        switch (mode) {
            case WIFI_PS_NONE:      return "none";
            case WIFI_PS_MIN_MODEM: return "min_modem";
            case WIFI_PS_MAX_MODEM: return "max_modem";
            default:                return "unknown";
        }
    }

    // pet_input only. Safe no-op when Wi-Fi is not initialized; queries live
    // driver PS state via esp_wifi_get_ps so upstream WifiStation LOW_POWER
    // (MAX_MODEM) transitions cannot leave the board silently stuck in MAX_MODEM.
    void ApplyPetWifiPowerSave(wifi_ps_type_t mode, const char* reason) {
        wifi_mode_t wifi_mode = WIFI_MODE_NULL;
        if (esp_wifi_get_mode(&wifi_mode) != ESP_OK || wifi_mode == WIFI_MODE_NULL) return;
        wifi_ps_type_t cur_ps = WIFI_PS_NONE;
        if (esp_wifi_get_ps(&cur_ps) == ESP_OK && cur_ps == mode) {
            last_wifi_ps_ = static_cast<int>(mode);
            return;
        }
        const esp_err_t err = esp_wifi_set_ps(mode);
        if (err == ESP_OK) {
            last_wifi_ps_ = static_cast<int>(mode);
            ESP_LOGI(TAG, "PET_POWER_PS mode=%s reason=%s", WifiPsModeName(mode), reason);
        } else {
            ESP_LOGW(TAG, "PET_POWER_PS_FAILED mode=%s reason=%s err=%d",
                     WifiPsModeName(mode), reason, static_cast<int>(err));
        }
    }

    // pet_input only. True when this input ended a nap or the morning
    // window (the picture is restored, the input is not acted on).
    bool HandlePowerEvent(kid_app::PowerEvent event) {
        switch (event) {
            case kid_app::PowerEvent::None:
                return false;
            case kid_app::PowerEvent::EnterIdle:
                ApplyPetWifiPowerSave(WIFI_PS_MIN_MODEM, "idle");
                ESP_LOGI(TAG, "PET_POWER state=idle");
                LogWakeGuard("enter_idle", Application::GetInstance().GetDeviceState());
                return false;
            case kid_app::PowerEvent::EnterNap: {
                napping_.store(true);
                PublishPowerScene(true);
                const bool on_batt_nap = on_battery_.load() && !battery_.External();
                ApplyPetWifiPowerSave(on_batt_nap ? WIFI_PS_MAX_MODEM : WIFI_PS_MIN_MODEM,
                                      on_batt_nap ? "nap" : "nap_usb");
                ESP_LOGI(TAG, "PET_POWER state=nap phase=%s", PhaseName(day_phase_.load()));
                LogWakeGuard("enter_nap", Application::GetInstance().GetDeviceState());
                return false;
            }
            case kid_app::PowerEvent::LeaveNap:
                napping_.store(false);
                PublishPowerScene(false);
                ApplyPetWifiPowerSave(WIFI_PS_NONE, "wake");
                ESP_LOGI(TAG, "PET_POWER state=active reason=wake");
                return true;
            case kid_app::PowerEvent::StayAwake:
                morning_shown_.store(false);
                PublishPowerScene(false);
                ApplyPetWifiPowerSave(WIFI_PS_NONE, "stay_awake");
                ESP_LOGI(TAG, "PET_MORNING_STAYED");
                return true;
            case kid_app::PowerEvent::Sleep:
                napping_.store(false);
                morning_shown_.store(false);
                ApplyPetWifiPowerSave(WIFI_PS_NONE, "sleep");
                ESP_LOGI(TAG, "PET_POWER_SLEEP reason=%s",
                         kid_app::SleepReasonName(power_.LastSleepReason()));
                HandleSleepAction(sleep_flow_.Request(NowMs()));
                return false;
        }
        return false;
    }

    void BeginMorning(uint32_t now) {
        EndGame("morning", false);  // V4-06
        power_.StartMorning(now);
        napping_.store(false);
        morning_shown_.store(true);
        {
            // Same picture TogglePetRuntime published if it opened Pet mode
            // for this wake (the gate skips the repeat).
            SceneStateLock lock(scene_state_mutex_);
            auto scene = MorningScene();
            if (!selftest_seen_.load())
                scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
            pet_mailbox_.Publish(scene);
            RequestAnimation(kid_app::Animation::Morning, scene);
        }
        // V5-04 good morning, then the V8 lines (room, festival, habit).
        uint16_t morning[kid_app::kMaxDiaryLines] = {};
        const size_t lines = MorningCareLines(morning);
        PostPhrase(kid_app::PhraseContext::MorningRecap, morning, lines);
        ESP_LOGI(TAG, "PET_MORNING_BEGIN awake_s=%u phase=%s",
                 static_cast<unsigned>(
                     kid_app::SelfTestClock::Scaled(kid_app::PowerManager::kMorningAwakeMs) / 1000),
                 PhaseName(day_phase_.load()));
    }

    // pet_input, every loop after the inputs.
    void UpdatePower(DeviceState state) {
        const uint32_t now = NowMs();
        const bool pet = pet_mode_.load();
        if (pet != power_pet_mode_) {
            power_pet_mode_ = pet;
            power_.Reset(now);
            napping_.store(false);
            morning_shown_.store(false);
            ApplyPetWifiPowerSave(WIFI_PS_NONE, pet ? "pet_on" : "pet_off");
            ESP_LOGI(TAG, "PET_POWER state=active reason=%s", pet ? "pet_on" : "pet_off");
        }
        if (!pet) return;
        // Sleep cancelled, or the PMIC did not cut power: awake again.
        if (power_.State() == kid_app::PowerState::Off && !sleep_flow_.Active()) {
            power_.Reset(now);
            ESP_LOGI(TAG, "PET_POWER state=active reason=sleep_ended");
        }
        if (morning_request_.exchange(false)) BeginMorning(now);
        if (power_poke_.exchange(false)) HandlePowerEvent(power_.OnActivity(now));
        kid_app::PowerConditions conditions;
        // A voice face still on the panel (its dwell, or a self-test
        // "voice" step) counts as a voice session too; so does a parent at
        // the menu (it closes itself after 30 s).
        conditions.busy = state != kDeviceStateIdle || sleep_flow_.Active() ||
                          voice_face_.load() != 0 || ParentMenuOpen();
        if (GameActive()) conditions.busy = true;  // V4-06: so does a game in progress
        conditions.may_power_off = on_battery_.load() && !selftest_seen_.load() &&
                                   !battery_.External();  // V3-05: never while charging
        conditions.low_battery = battery_.LowPower();
        const int phase = day_phase_.load();
        conditions.phase_known = phase >= 0;
        if (conditions.phase_known) conditions.phase = static_cast<kid_app::DayPhase>(phase);
        HandlePowerEvent(power_.Tick(now, conditions));
        switch (power_.State()) {
            case kid_app::PowerState::Active:
                ApplyPetWifiPowerSave(WIFI_PS_NONE,
                                      state != kDeviceStateIdle ? "voice" : "active");
                break;
            case kid_app::PowerState::Idle:
                ApplyPetWifiPowerSave(WIFI_PS_MIN_MODEM, "idle");
                break;
            case kid_app::PowerState::Nap: {
                const bool on_batt_nap = on_battery_.load() && !battery_.External();
                ApplyPetWifiPowerSave(on_batt_nap ? WIFI_PS_MAX_MODEM : WIFI_PS_MIN_MODEM,
                                      on_batt_nap ? "nap" : "nap_usb");
                break;
            }
            case kid_app::PowerState::Off:
                break;
        }
    }

    // ---- V9 wake guard (voice baseline C3 / C6 / U1) ----
    // Pet Idle and Nap only change the picture: neither touches the audio
    // input or the AFE, and the board PowerSaveTimer is built with no sleep
    // step (see patch_power_save_timer), so the wake word stays armed while
    // the pet rests. This guard proves it on the serial line and re-arms the
    // detector if anything switched it off while the board is idle. It never
    // lowers the CPU clock or enables light sleep (either stops the AFE).
    // The decisions (settled idle, rate limit, cue conditions) live in
    // kid_app/wake_guard.h and are unit-tested on the host.
    // pet_input task only.
    static constexpr uint32_t kWakeGuardLogMs = 30000;
    DeviceState wake_guard_prev_ = kDeviceStateIdle;
    uint32_t wake_guard_log_ms_ = 0;
    kid_app::WakeRepairGate wake_gate_;
    kid_app::ChatEndCue chat_cue_;
    std::atomic<uint8_t> chat_cue_volume_{0};
    static constexpr uint64_t kChatEndCueSession = uint64_t{0x43554500u} << 32;
    std::atomic<uint8_t> wake_cue_volume_{0};
    std::atomic<bool> wake_cue_running_{false};
    static constexpr uint64_t kWakeCueSession = uint64_t{0x57414B00u} << 32;

    // sleep=1: Pet power state is Idle or Nap (the rest states).
    void LogWakeGuard(const char* why, DeviceState state) {
        auto& audio = Application::GetInstance().GetAudioService();
        auto* codec = GetAudioCodec();
        ESP_LOGI(TAG, "PET_WAKE_GUARD sleep=%d wakeword=%d input=%d power=%s state=%d why=%s",
                 (power_.State() == kid_app::PowerState::Idle ||
                  power_.State() == kid_app::PowerState::Nap) ? 1 : 0,
                 audio.IsWakeWordRunning() ? 1 : 0,
                 (codec && codec->input_enabled()) ? 1 : 0,
                 kid_app::PowerStateName(power_.State()), static_cast<int>(state), why);
    }

    // C6: the server closes a chat after its no-voice timeout without saying
    // anything, so the child sees TuanTuan simply go quiet. A short two-note
    // bell (synthesised, no TTS, no asset) marks the end. It goes through the
    // same local PCM queue as prompts and songs at PromptVolumePct(), so the
    // parent volume and quiet ceilings apply (volume 0 never plays).
    kid_app::CueConditions ChatEndCueConditions(DeviceState state) {
        kid_app::CueConditions c;
        const int phase = day_phase_.load();
        c.idle = Application::GetInstance().GetDeviceState() == kDeviceStateIdle &&
                 state == kDeviceStateIdle && pet_mode_.load();
        c.phase_known = phase >= 0;
        c.night = phase == static_cast<int>(kid_app::DayPhase::Night);
        c.sleeping = sleep_flow_.Active() || sleep_active_.load();
        c.quiet_hours = quiet_hours_.load();
        c.power_off = power_.State() == kid_app::PowerState::Off;
        c.command_pending = voice_cmd_.load() != 0 ||
                            voice_deferred_.Pending() != kid_app::VoiceCommand::Unknown;
        c.volume_zero = PromptVolumePct() == 0;
        // An error alert plays its own sound first; a song or prompt may run.
        c.audio_busy = !Application::GetInstance().GetAudioService().IsIdle();
        return c;
    }

    static bool ChatEndCuePush(const int16_t* pcm, size_t count, void*) {
        return Application::GetInstance().GetAudioService().TryQueueLocalStoryPcm(
            kChatEndCueSession, pcm, count);
    }

    void ChatEndCueTask() {
        static constexpr kid_app::Note kNotes[] = {{79, 2}, {72, 4}};  // G5, C5
        kid_app::MelodyStreamer streamer;
        if (!streamer.Start({kNotes, 2, 120}, kid_app::Timbre::Bell, chat_cue_volume_.load())) {
            ESP_LOGW(TAG, "PET_CHAT_END_CUE_FAILED reason=start");
            return;
        }
        auto& audio = Application::GetInstance().GetAudioService();
        bool begun = false;
        for (int i = 0; i < 20 && !begun; ++i) {
            if (!PromptAllowed()) return;  // sleep or not idle: stay silent
            begun = audio.BeginLocalStoryPcm(kChatEndCueSession);
            if (!begun) vTaskDelay(pdMS_TO_TICKS(10));
        }
        if (!begun) {
            ESP_LOGW(TAG, "PET_CHAT_END_CUE_FAILED reason=busy");
            return;
        }
        for (;;) {
            if (!PromptAllowed()) return;  // a newer state wins
            const auto result = streamer.Step(&ChatEndCuePush, nullptr);
            if (result == kid_app::MelodyStreamer::Result::Done) break;
            if (result == kid_app::MelodyStreamer::Result::Stuck) {
                ESP_LOGW(TAG, "PET_CHAT_END_CUE_FAILED reason=queue");
                return;
            }
            if (streamer.Waiting()) vTaskDelay(pdMS_TO_TICKS(10));
        }
        ESP_LOGI(TAG, "PET_CHAT_END_CUE_PLAYED volume=%u",
                 static_cast<unsigned>(chat_cue_volume_.load()));
    }

    void StartChatEndCue() {
        chat_cue_volume_.store(PromptVolumePct());
        auto psram_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->ChatEndCueTask();
            vTaskDeleteWithCaps(nullptr);
        };
        auto dram_fn = [](void* context) {
            static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->ChatEndCueTask();
            vTaskDelete(nullptr);
        };
        if (xTaskCreateWithCaps(psram_fn, "pet_cue", 3072, this, 2, nullptr,
                                MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS &&
            xTaskCreate(dram_fn, "pet_cue", 3072, this, 2, nullptr) != pdPASS)
            ESP_LOGW(TAG, "PET_CHAT_END_CUE_FAILED reason=task");
    }

    static bool WakeChimePush(const int16_t* pcm, size_t count, void*) {
        return Application::GetInstance().GetAudioService().TryQueueLocalStoryPcm(
            kWakeCueSession, pcm, count);
    }

    void WakeChimeTask() {
        // Gentle 2-note ascending bell chime (C6 -> G6, ~125 ms total) played
        // at 0 ms local wake recognition before network TLS/WS finishes.
        static constexpr kid_app::Note kNotes[] = {{84, 1}, {91, 1}};
        kid_app::MelodyStreamer streamer;
        if (!streamer.Start({kNotes, 2, 240}, kid_app::Timbre::Bell, wake_cue_volume_.load())) {
            wake_cue_running_.store(false);
            return;
        }
        auto& app = Application::GetInstance();
        auto& audio = app.GetAudioService();
        auto allowed = [&]() {
            const auto st = app.GetDeviceState();
            return pet_mode_.load() && !quiet_hours_.load() && !sleep_active_.load() &&
                   (st == kDeviceStateConnecting || st == kDeviceStateListening);
        };
        bool begun = false;
        for (int i = 0; i < 15 && !begun; ++i) {
            if (!allowed()) {
                wake_cue_running_.store(false);
                return;
            }
            begun = audio.BeginLocalStoryPcm(kWakeCueSession);
            if (!begun) vTaskDelay(pdMS_TO_TICKS(5));
        }
        if (!begun) {
            wake_cue_running_.store(false);
            return;
        }
        for (;;) {
            if (!allowed()) break;  // Speaking / Idle / sleep wins immediately
            const auto result = streamer.Step(&WakeChimePush, nullptr);
            if (result == kid_app::MelodyStreamer::Result::Done ||
                result == kid_app::MelodyStreamer::Result::Stuck) {
                break;
            }
            if (streamer.Waiting()) vTaskDelay(pdMS_TO_TICKS(5));
        }
        ESP_LOGI(TAG, "PET_WAKE_CHIME_PLAYED volume=%u",
                 static_cast<unsigned>(wake_cue_volume_.load()));
        wake_cue_running_.store(false);
    }

    void StartWakeChime() {
        if (wake_cue_running_.exchange(true)) return;
        wake_cue_volume_.store(PromptVolumePct());
        if (xTaskCreateWithCaps([](void* context) {
                static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->WakeChimeTask();
                vTaskDeleteWithCaps(nullptr);
            }, "pet_wake_cue", 3072, this, 2, nullptr,
            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
            wake_cue_running_.store(false);
            ESP_LOGW(TAG, "PET_WAKE_CHIME_FAILED reason=task");
        }
    }

    // pet_input, every loop AFTER UpdateVoiceCommand (so a command decided
    // this loop is already visible to the cue checks).
    void UpdateWakeGuard(DeviceState state) {
        const DeviceState prev = wake_guard_prev_;
        wake_guard_prev_ = state;
        if (!pet_mode_.load()) {
            chat_cue_.OnState(false, false, 0);  // cancel
            wake_gate_.Observe(false, false, true, 0);
            return;
        }
        if (prev == kDeviceStateIdle && state == kDeviceStateConnecting &&
            !quiet_hours_.load() && !sleep_active_.load() && PromptVolumePct() > 0) {
            StartWakeChime();
        }
        const uint32_t now = NowMs();
        auto& app = Application::GetInstance();
        auto& audio = app.GetAudioService();
        const bool was_chatting = prev == kDeviceStateListening || prev == kDeviceStateSpeaking;
        chat_cue_.OnState(was_chatting, state == kDeviceStateIdle, now);
        if (was_chatting && state == kDeviceStateIdle) LogWakeGuard("chat_end", state);
        if (chat_cue_.Poll(ChatEndCueConditions(state), now)) {
            ESP_LOGI(TAG, "PET_CHAT_END_CUE sound=bell");
            StartChatEndCue();
        }
        // Re-arm the wake word only for a settled "idle but not running",
        // read live (the state of this loop pass can be a few passes old and
        // a wake word clears RUNNING just before the main task leaves idle),
        // then re-check on the main task right before acting.
        if (wake_gate_.Observe(app.GetDeviceState() == kDeviceStateIdle,
                               audio.IsWakeWordRunning(),
                               sleep_flow_.Active() || sleep_active_.load(), now)) {
            const int attempt = wake_gate_.Tries();
            app.Schedule([attempt]() {
                auto& main_app = Application::GetInstance();
                auto& main_audio = main_app.GetAudioService();
                if (main_app.GetDeviceState() != kDeviceStateIdle ||
                    main_audio.IsWakeWordRunning())
                    return;  // woke up (or came back) in the meantime
                main_audio.EnableWakeWordDetection(true);
                ESP_LOGW(TAG, "PET_WAKE_GUARD repair=1 try=%d wakeword=%d", attempt,
                         main_audio.IsWakeWordRunning() ? 1 : 0);
            });
        }
        if (state == kDeviceStateIdle && now - wake_guard_log_ms_ >= kWakeGuardLogMs) {
            wake_guard_log_ms_ = now;
            LogWakeGuard("periodic", state);
        }
    }

    // Plain power-on (no trial script, no alarm): open Pet mode as soon as
    // XiaoZhi is idle, so the child sees the pet, not the XiaoZhi screen.
    // BOOT long press still switches back and forth. Runs on pet_selftest.
    void EnterPetAtBoot() {
        pet_boot_opening_.store(true);
        for (int attempt = 0; attempt < kMorningEnterTries && !pet_mode_.load(); ++attempt) {
            RequestPetModeToggle();
            for (int poll = 0; poll < 20 && !pet_mode_.load(); ++poll)
                vTaskDelay(pdMS_TO_TICKS(100));
        }
        pet_boot_opening_.store(false);
        if (pet_mode_.load()) {
            ESP_LOGI(TAG, "PET_BOOT_ENTER result=pet");
        } else {
            ESP_LOGW(TAG, "PET_BOOT_ENTER result=timeout state=%d",
                     static_cast<int>(Application::GetInstance().GetDeviceState()));
        }
    }

    // As after an RTC-alarm power-on: open Pet mode (XiaoZhi must be idle)
    // and let pet_input show the morning. Runs on pet_selftest.
    bool RunMorningWake(const char* source) {
        ESP_LOGI(TAG, "PET_MORNING_WAKE src=%s pet=%d", source, pet_mode_.load() ? 1 : 0);
        morning_request_.store(true);
        pet_boot_opening_.store(true);
        for (int attempt = 0; attempt < kMorningEnterTries && !pet_mode_.load(); ++attempt) {
            RequestPetModeToggle();
            for (int poll = 0; poll < 20 && !pet_mode_.load(); ++poll)
                vTaskDelay(pdMS_TO_TICKS(100));
        }
        pet_boot_opening_.store(false);
        if (pet_mode_.load()) return true;
        morning_request_.store(false);
        ESP_LOGW(TAG, "PET_MORNING_FALLBACK reason=pet_mode state=%d",
                 static_cast<int>(Application::GetInstance().GetDeviceState()));
        return false;
    }

    // Real alarm wake, but Pet mode never opened (e.g. no Wi-Fi): keep the
    // rhythm anyway. Sleeping picture, tomorrow's alarm, PMIC off.
    void MorningFallbackPowerOff() {
        if (Application::GetInstance().GetDeviceState() == kDeviceStateUpgrading) return;
        if (pet_screen_mutex_ &&
            xSemaphoreTake(pet_screen_mutex_, pdMS_TO_TICKS(30000)) != pdTRUE)
            return;
        kid_app::SceneModel scene{};
        scene.kind = kid_app::SceneKind::Sleep;
        const bool shown = display_->ShowPetScene(scene);
        if (pet_screen_mutex_) xSemaphoreGive(pet_screen_mutex_);
        WriteRtcWakeMark(0);
        const uint32_t wake_s = SecondsUntilWake();
        const bool alarm = wake_s && ArmRtcAlarmIn(wake_s);
        ESP_LOGI(TAG, "PET_MORNING_POWEROFF shown=%d alarm_s=%u armed=%d", shown ? 1 : 0,
                 static_cast<unsigned>(wake_s), alarm ? 1 : 0);
        vTaskDelay(pdMS_TO_TICKS(300));
        if (pmic_) pmic_->PowerOff();
        vTaskDelay(pdMS_TO_TICKS(3000));
        ESP_LOGW(TAG, "PET_MORNING_POWEROFF_RETURNED");
        if (alarm) ClearRtcAlarm(false);
    }

    // -1 when the RTC cannot be read.
    int RtcWakeMark() {
        uint8_t reg = kid_app::Pcf85063::kRamByte, value = 0;
        return DiagI2c(0x51, &reg, 1, &value, 1) ? value : -1;
    }
    void WriteRtcWakeMark(uint8_t value) {
        const uint8_t write[] = {kid_app::Pcf85063::kRamByte, value};
        if (!DiagI2c(0x51, write, sizeof(write), nullptr, 0))
            ESP_LOGW(TAG, "PET_RTC_WAKE_MARK refused=i2c_error");
    }

    // ---- V3-05 low battery and charging ----
    // pet_boot_diag samples the PMIC (or what a self-test "battery" step
    // set) every 2 s into one word; pet_input owns the policy and acts on
    // it. Reactions are UI only, like the voice faces: no NVS, no Pet action.
    kid_app::BatteryPolicy battery_;           // pet_input only
    uint16_t battery_seen_ = 0;                // pet_input: last sample handled
    bool battery_pet_ = false;                 // pet_input: Pet mode last loop
    uint32_t battery_pet_since_ms_ = 0;        // pet_input: Pet mode opened
    bool sleep_battery_ = false;               // pet_input: critical, no alarm
    uint16_t battery_seq_ = 0;                 // pet_boot_diag only
    uint32_t battery_sample_ms_ = 0;           // pet_boot_diag only
    std::atomic<uint32_t> battery_sample_{0};  // PackBatteryReading | seq << 16
    std::atomic<uint32_t> battery_inject_{0};  // self-test reading, 0 = PMIC
    std::atomic<bool> battery_scripted_{false};  // a script set the battery
    static constexpr uint32_t kBatterySampleMs = 2000;
    static constexpr uint32_t kBatteryReactAfterPetMs = 10000;  // greet first

    // pet_boot_diag. False: no reading (board without PMIC).
    bool ReadBattery(kid_app::BatteryReading* out) {
        const uint32_t injected = battery_inject_.load();
        if (injected) {
            *out = kid_app::UnpackBatteryReading(injected);
            return true;
        }
        if (!pmic_) return false;
        std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
        out->pct = pmic_->GetBatteryLevel();
        out->charging = pmic_->IsCharging();
        out->on_battery = pmic_->IsDischarging();
        return true;
    }

    void SampleBattery(uint32_t now) {
        // A self-test time scale shortens the debounce (counted in samples).
        if (battery_sample_ms_ &&
            now - battery_sample_ms_ < kid_app::SelfTestClock::Scaled(kBatterySampleMs))
            return;
        battery_sample_ms_ = now ? now : 1;
        kid_app::BatteryReading reading{};
        if (!ReadBattery(&reading)) return;
        if (++battery_seq_ == 0) battery_seq_ = 1;  // 0: nothing sampled yet
        battery_sample_.store(kid_app::PackBatteryReading(reading) |
                              (static_cast<uint32_t>(battery_seq_) << 16));
    }

    // pet_input, every loop after UpdatePower.
    void UpdateBattery(DeviceState state) {
        const uint32_t now = NowMs();
        const bool pet = pet_mode_.load();
        if (pet && !battery_pet_) battery_pet_since_ms_ = now;
        battery_pet_ = pet;
        const uint32_t sample = battery_sample_.load();
        const auto seq = static_cast<uint16_t>(sample >> 16);
        if (seq != battery_seen_) {
            battery_seen_ = seq;
            const auto reading = kid_app::UnpackBatteryReading(sample);
            const auto event = battery_.Update(reading, now);
            if (event != kid_app::BatteryEvent::None) {
                ESP_LOGI(TAG, "PET_BATTERY event=%s state=%s pct=%d chg=%d bat=%d src=%s",
                         kid_app::BatteryEventName(event),
                         kid_app::BatteryStateName(battery_.State()), reading.pct,
                         reading.charging ? 1 : 0, reading.on_battery ? 1 : 0,
                         battery_inject_.load() ? "selftest" : "pmic");
                HandleBatteryEvent(event, now);
            }
        }
        // Eat / yawn only on the awake Pet home screen: not going to sleep,
        // napping, in the morning window, talking or on the reader; and
        // not in a scripted trial that does not script the battery.
        const bool allowed =
            pet &&
            now - battery_pet_since_ms_ >= kid_app::SelfTestClock::Scaled(kBatteryReactAfterPetMs) &&
            !sleep_flow_.Active() && !sleep_active_.load() && !napping_.load() &&
            !morning_shown_.load() && voice_face_.load() == 0 && state == kDeviceStateIdle &&
            kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load()) &&
            (!selftest_seen_.load() || battery_scripted_.load()) &&
            !ParentMenuOpen() && !GameActive();  // V3-06 / V4-06: not over the menu or a game
        const auto reaction = battery_.Reaction(now, allowed);
        if (reaction == kid_app::BatteryReaction::None) return;
        const bool acted = RequestHomeAnimation(reaction == kid_app::BatteryReaction::Eat
                                                    ? kid_app::Animation::Charge
                                                    : kid_app::Animation::Yawn);
        ESP_LOGI(TAG, "PET_BATTERY_REACTION anim=%s acted=%d pct=%d",
                 kid_app::BatteryReactionName(reaction), acted ? 1 : 0, battery_.Percent());
    }

    // pet_input. Critical: the usual sleep flow (queued pet events commit,
    // sleeping picture, cancel window, PMIC off) but no wake alarm; it is
    // never a direct PMIC power-off.
    void HandleBatteryEvent(kid_app::BatteryEvent event, uint32_t now) {
        switch (event) {
            case kid_app::BatteryEvent::Plugged:
                if (!pet_mode_.load()) return;
                // Plugged in while going to sleep for a flat battery: stay up.
                if (sleep_battery_ && sleep_flow_.Cancel()) {
                    ESP_LOGI(TAG, "PET_BATTERY_SHUTDOWN_CANCELLED reason=plugged");
                    HandleSleepAction(kid_app::SleepAction::RestoreScene);
                }
                // Someone plugged the cable in: activity (ends a nap).
                HandlePowerEvent(power_.OnActivity(now));
                return;
            case kid_app::BatteryEvent::Critical:
                if (!pet_mode_.load()) {
                    ESP_LOGW(TAG, "PET_BATTERY_SHUTDOWN skipped=pet_off pct=%d",
                             battery_.Percent());
                    return;
                }
                sleep_battery_ = true;  // also when a sleep is already under way
                ESP_LOGI(TAG, "PET_BATTERY_SHUTDOWN pct=%d", battery_.Percent());
                if (!sleep_flow_.Active()) HandleSleepAction(sleep_flow_.Request(now));
                return;
            case kid_app::BatteryEvent::None:
            case kid_app::BatteryEvent::Unplugged:
            case kid_app::BatteryEvent::Full:
            case kid_app::BatteryEvent::EnteredLow:
                return;  // logged; the yawn follows from Reaction()
        }
    }

    // ---- V4-03 environment life tips ----
    // pet_boot_diag publishes the SHTC3 reading next to the status band each
    // heartbeat; pet_input owns the policy (a self-test "temp" step bypasses
    // the heartbeat). A tip is the drink / coat thought bubble plus the reviewed
    // Personality line (sound pack clip, else the chime): UI only, nothing
    // durable. Not in quiet hours (the parent plan). The status band shows
    // the raw sensor value; the policy subtracts a conservative board-heat
    // offset (EnvTipPolicy::kUsbHeatC10 / kBatteryHeatC10).
    kid_app::EnvTipPolicy env_tips_;           // pet_input only
    bool env_pet_ = false;                     // pet_input: Pet mode last loop
    uint32_t env_pet_since_ms_ = 0;            // pet_input: Pet mode opened
    bool env_held_logged_ = false;             // pet_input
    uint16_t env_seq_ = 0;                     // pet_boot_diag only
    std::atomic<uint32_t> env_sample_{0};      // seq << 17 | ok << 16 | int16 temp_c10
    static constexpr int kEnvNoInject = 0x7FFFFFFF;
    std::atomic<int> env_inject_c10_{kEnvNoInject};  // self-test reading
    std::atomic<bool> env_scripted_{false};          // a script set the temperature
    static constexpr uint32_t kEnvReactAfterPetMs = 10000;  // greet first

    // pet_input, every loop after UpdateBattery.
    void UpdateEnvTips(DeviceState state) {
        const uint32_t now = NowMs();
        const bool pet = pet_mode_.load();
        if (pet && !env_pet_) env_pet_since_ms_ = now;
        env_pet_ = pet;
        // The policy is time based: every loop it gets the newest reading
        // (the sensor's last one, republished each heartbeat; or the
        // self-test's, effective at once), so a hold is timed from when
        // the room really crossed, not from a 10 s publish tick.
        const uint32_t sample = env_sample_.load();
        const int injected = env_inject_c10_.load();
        const bool injecting = injected != kEnvNoInject;
        if (injecting || (sample >> 17) != 0) {  // 0: nothing published yet
            const bool ok = injecting || ((sample >> 16) & 1u) != 0;
            const int temp_c10 = injecting ? injected : static_cast<int16_t>(sample & 0xFFFFu);
            const auto before = env_tips_.Zone();
            // The board heats the sensor (more on USB power); a self-test
            // "temp" step states the room temperature itself.
            env_tips_.SetOffsetC10(injecting ? 0
                                   : battery_.External() ? kid_app::EnvTipPolicy::kUsbHeatC10
                                                         : kid_app::EnvTipPolicy::kBatteryHeatC10);
            const auto pending = env_tips_.Observe(ok, temp_c10, now);
            if (env_tips_.Zone() != before)
                ESP_LOGI(TAG, "PET_ENV zone=%s room_c10=%d src=%s",
                         kid_app::EnvZoneName(env_tips_.Zone()), env_tips_.RoomC10(),
                         injecting ? "selftest" : "shtc3");
            if (pending != kid_app::EnvTip::None)
                ESP_LOGI(TAG, "PET_ENV_TIP_PENDING kind=%s", kid_app::EnvTipName(pending));
        }
        // Only on the awake Pet home screen, like the battery reactions.
        const bool allowed =
            pet &&
            now - env_pet_since_ms_ >= kid_app::SelfTestClock::Scaled(kEnvReactAfterPetMs) &&
            !sleep_flow_.Active() && !sleep_active_.load() && !napping_.load() &&
            !morning_shown_.load() && voice_face_.load() == 0 && state == kDeviceStateIdle &&
            kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load()) &&
            (!selftest_seen_.load() || env_scripted_.load()) &&
            !ParentMenuOpen() && !GameActive();
        const bool quiet = quiet_hours_.load();
        const auto tip = env_tips_.Take(quiet, allowed, local_day_.load(), now);
        if (tip == kid_app::EnvTip::None) {
            // Say once why a due tip waits for the night to pass.
            const bool held = quiet && env_tips_.Pending() != kid_app::EnvTip::None;
            if (held && !env_held_logged_)
                ESP_LOGI(TAG, "PET_ENV_TIP_HELD reason=quiet kind=%s",
                         kid_app::EnvTipName(env_tips_.Pending()));
            env_held_logged_ = held;
            return;
        }
        env_held_logged_ = false;
        const bool hot = tip == kid_app::EnvTip::Hot;
        const bool acted = RequestHomeAnimation(hot ? kid_app::Animation::TipHot
                                                    : kid_app::Animation::TipCold);
        PostPhrase(hot ? kid_app::PhraseContext::HotTip : kid_app::PhraseContext::ColdTip);
        ESP_LOGI(TAG, "PET_ENV_TIP kind=%s acted=%d room_c10=%d today=%u", kid_app::EnvTipName(tip),
                 acted ? 1 : 0, env_tips_.RoomC10(), static_cast<unsigned>(env_tips_.TodayCount()));
    }

    std::mutex i2c_board_mutex_;  // serializes DiagI2c and pmic_ across main_task and pet_boot_diag

    // V1 read-only hardware acceptance. Probes and reads only: never sets
    // RTC time/alarm, never writes PMIC registers, never stores readings.
    bool DiagI2c(uint8_t address, const uint8_t* tx, size_t tx_len,
                 uint8_t* rx, size_t rx_len, uint32_t wait_ms = 0) {
        i2c_device_config_t config = {};
        config.dev_addr_length = I2C_ADDR_BIT_LEN_7;
        config.device_address = address;
        config.scl_speed_hz = 100000;
        if (rx_len && !wait_ms) {
            std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
            i2c_master_dev_handle_t device = nullptr;
            if (i2c_master_bus_add_device(i2c_bus_, &config, &device) != ESP_OK) return false;
            const esp_err_t err = i2c_master_transmit_receive(device, tx, tx_len, rx, rx_len, 100);
            i2c_master_bus_rm_device(device);
            return err == ESP_OK;
        }
        esp_err_t err = ESP_OK;
        {
            std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
            i2c_master_dev_handle_t device = nullptr;
            if (i2c_master_bus_add_device(i2c_bus_, &config, &device) != ESP_OK) return false;
            err = i2c_master_transmit(device, tx, tx_len, 100);
            i2c_master_bus_rm_device(device);
        }
        if (err == ESP_OK && rx_len) {
            if (wait_ms) vTaskDelay(pdMS_TO_TICKS(wait_ms));
            std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
            i2c_master_dev_handle_t device = nullptr;
            if (i2c_master_bus_add_device(i2c_bus_, &config, &device) != ESP_OK) return false;
            err = i2c_master_receive(device, rx, rx_len, 100);
            i2c_master_bus_rm_device(device);
        }
        return err == ESP_OK;
    }

    void RunHardwareDiag() {
        ESP_LOGI(TAG, "PET_DIAG_DIAL idle_levels gpio4=%d gpio5=%d gpio6=%d",
                 gpio_get_level(GPIO_NUM_4), gpio_get_level(GPIO_NUM_5),
                 gpio_get_level(GPIO_NUM_6));
        // ES8311, TG28/AXP2101, PCF85063, QMI8658 (SA0 low/high), SHTC3.
        static const uint8_t kAddresses[] = {0x18, 0x34, 0x51, 0x6A, 0x6B, 0x70};
        uint8_t imu_address = 0;
        for (uint8_t address : kAddresses) {
            bool ok = false;
            {
                std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
                ok = i2c_master_probe(i2c_bus_, address, 50) == ESP_OK;
            }
            ESP_LOGI(TAG, "PET_DIAG_I2C addr=0x%02x ok=%d", address, ok ? 1 : 0);
            if (ok && (address == 0x6A || address == 0x6B)) imu_address = address;
        }
        uint8_t reg = 0x00, who = 0;  // QMI8658 WHO_AM_I, expected 0x05
        const bool imu_ok = imu_address && DiagI2c(imu_address, &reg, 1, &who, 1);
        ESP_LOGI(TAG, "PET_DIAG_IMU addr=0x%02x ok=%d who_am_i=0x%02x",
                 imu_address, imu_ok ? 1 : 0, who);
        if (imu_ok && who == 0x05) imu_address_ = imu_address;
        const uint8_t wake[] = {0x35, 0x17}, measure[] = {0x78, 0x66}, sleep[] = {0xB0, 0x98};
        uint8_t env[6] = {};
        // Waits assume a 100 Hz tick: >= 10 ms after wake (240 us needed),
        // >= 30 ms for a normal-mode measurement (12.1 ms max).
        bool env_ok = DiagI2c(0x70, wake, sizeof(wake), nullptr, 0);
        vTaskDelay(pdMS_TO_TICKS(20));
        env_ok = env_ok && DiagI2c(0x70, measure, sizeof(measure), env, sizeof(env), 40);
        DiagI2c(0x70, sleep, sizeof(sleep), nullptr, 0);
        const int raw_t = (env[0] << 8) | env[1], raw_h = (env[3] << 8) | env[4];
        ESP_LOGI(TAG, "PET_DIAG_ENV ok=%d temp_c10=%d hum_pct=%d", env_ok ? 1 : 0,
                 env_ok ? -450 + (1750 * raw_t) / 65536 : 0,
                 env_ok ? (100 * raw_h) / 65536 : 0);
        uint8_t time_reg = 0x04, clock[7] = {};  // seconds..years, BCD
        const bool rtc_ok = DiagI2c(0x51, &time_reg, 1, clock, sizeof(clock));
        ESP_LOGI(TAG, "PET_DIAG_RTC ok=%d osc_stopped=%d time=20%02x-%02x-%02x %02x:%02x:%02x",
                 rtc_ok ? 1 : 0, (clock[0] >> 7) & 1, clock[6], clock[5] & 0x1F,
                 clock[3] & 0x3F, clock[2] & 0x3F, clock[1] & 0x7F, clock[0] & 0x7F);
        if (pmic_) {
            int batt = -1;
            bool chg = false, dis = false;
            {
                std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
                batt = pmic_->GetBatteryLevel();
                chg = pmic_->IsCharging();
                dis = pmic_->IsDischarging();
            }
            ESP_LOGI(TAG, "PET_DIAG_PMIC battery=%d charging=%d discharging=%d",
                     batt, chg ? 1 : 0, dis ? 1 : 0);
        }
    }

    // ---- V1 round 3: measurement loop (diagnostic firmware only) ----
    // Writes are limited to: QMI8658 sensor configuration (volatile), the
    // PCF85063 time from a plausible server clock, and the wake-up alarm armed
    // at a sleep power-off. Nothing is stored or uploaded.
    uint8_t imu_address_ = 0;

    // ---- V4-02 gestures and V3 rhythm ----
    // The IMU windows are judged on pet_boot_diag; the self-test "gesture"
    // step injects into the same HandleGesture() path.
    kid_app::GestureDetector gesture_detector_;  // pet_boot_diag task only
    std::atomic<bool> face_down_{false};
    // The day plan comes from the parent settings (V3-06, see Rhythm()).
    std::atomic<int> day_phase_{-1};  // kid_app::DayPhase, -1 = RTC not set
    std::atomic<bool> quiet_hours_{false};
    // Self-test "phase" step: the day phase (and quiet hours) a script forces
    // instead of the RTC's; kPhaseNone = the RTC decides.
    static constexpr int kPhaseNone = -2;
    std::atomic<int> phase_inject_{kPhaseNone};

    static const char* GestureName(kid_app::Gesture gesture) {
        switch (gesture) {
            case kid_app::Gesture::Pickup: return "pickup";
            case kid_app::Gesture::GentleShake: return "gentle";
            case kid_app::Gesture::HardShake: return "hard";
            case kid_app::Gesture::FaceDown: return "facedown";
            case kid_app::Gesture::FaceUp: return "faceup";
            case kid_app::Gesture::TiltLeft: return "tiltleft";
            case kid_app::Gesture::TiltRight: return "tiltright";
            case kid_app::Gesture::Level: return "level";
            case kid_app::Gesture::TiltUp: return "tiltup";
            case kid_app::Gesture::TiltDown: return "tiltdown";
            case kid_app::Gesture::None: break;
        }
        return "none";
    }

    static const char* PhaseName(int phase) {
        switch (phase) {
            case static_cast<int>(kid_app::DayPhase::Night): return "night";
            case static_cast<int>(kid_app::DayPhase::Morning): return "morning";
            case static_cast<int>(kid_app::DayPhase::Day): return "day";
            case static_cast<int>(kid_app::DayPhase::Nap): return "nap";
            case static_cast<int>(kid_app::DayPhase::Evening): return "evening";
        }
        return "unset";
    }

    // Plays `animation` on the current home scene; false off the home rail.
    bool RequestHomeAnimation(kid_app::Animation animation) {
        SceneStateLock lock(scene_state_mutex_);
        if (!kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load())) return false;
        RequestAnimation(animation, UnpackPetScene(last_pet_scene_.load()));
        return true;
    }

    // ADR-011: only light motion is rewarded. Pickup is the same durable
    // "the pet says hi" action as the Chat/Game rail items (a wave follows
    // from PetCommitted); shakes and peekaboo are reactions only.
    void HandleGesture(kid_app::Gesture gesture, const char* source) {
        if (gesture == kid_app::Gesture::None) return;
        // V8: a bath, tickle or lullaby takes every gesture (the session
        // ignores hard shakes as rewards and never counts a resting board).
        if (care_motion_.load()) {
            care_gesture_.store(static_cast<uint8_t>(gesture));
            if (power_save_timer_) power_save_timer_->WakeUp();
            power_poke_.store(true);
            ESP_LOGI(TAG, "PET_GESTURE kind=%s src=%s acted=1 care=1", GestureName(gesture), source);
            return;
        }
        // V4-07: a running motion game takes tilt and face down/up (the
        // latest one; pet_input applies it). Everything else, shaking
        // included, is no part of the game: never a reward.
        if (motion_active_.load() &&
            (gesture == kid_app::Gesture::FaceDown || gesture == kid_app::Gesture::FaceUp ||
             gesture == kid_app::Gesture::TiltLeft || gesture == kid_app::Gesture::TiltRight ||
             gesture == kid_app::Gesture::Level ||
             gesture == kid_app::Gesture::TiltUp || gesture == kid_app::Gesture::TiltDown)) {  // V8 maze
            motion_gesture_.store(static_cast<uint8_t>(gesture));
            if (power_save_timer_) power_save_timer_->WakeUp();
            power_poke_.store(true);
            ESP_LOGI(TAG, "PET_GESTURE kind=%s src=%s acted=1 game=1", GestureName(gesture), source);
            return;
        }
        if (gesture == kid_app::Gesture::FaceDown) face_down_.store(true);
        // V9 B3: an interactive KPB2 v4 book page takes gentle shake and face-down/up.
        if (book_motion_.load() && motion_enabled_.load() &&
            (gesture == kid_app::Gesture::GentleShake ||
             gesture == kid_app::Gesture::FaceDown || gesture == kid_app::Gesture::FaceUp)) {
            book_gesture_.store(static_cast<uint8_t>(gesture));
            if (power_save_timer_) power_save_timer_->WakeUp();
            power_poke_.store(true);
            ESP_LOGI(TAG, "PET_GESTURE kind=%s src=%s acted=1 book=1", GestureName(gesture), source);
            return;
        }
        // V8 shake dice / tree: a shake only rolls; the dial answer is the reward.
        if (play_shake_.load() && motion_enabled_.load() &&
            (gesture == kid_app::Gesture::GentleShake || gesture == kid_app::Gesture::HardShake)) {
            motion_gesture_.store(static_cast<uint8_t>(gesture));
            if (power_save_timer_) power_save_timer_->WakeUp();
            power_poke_.store(true);
            ESP_LOGI(TAG, "PET_GESTURE kind=%s src=%s acted=1 game=1", GestureName(gesture), source);
            return;
        }
        // V9-3B rhythm band: optional gentle shake tap (hard shakes ignored).
        if (rhythm_shake_.load() && motion_enabled_.load() &&
            gesture == kid_app::Gesture::GentleShake) {
            motion_gesture_.store(static_cast<uint8_t>(gesture));
            if (power_save_timer_) power_save_timer_->WakeUp();
            power_poke_.store(true);
            ESP_LOGI(TAG, "PET_GESTURE kind=%s src=%s acted=1 game=1", GestureName(gesture), source);
            return;
        }
        bool acted = false;
        // V3-06: parents can switch motion off; the parent menu ignores it.
        const bool motion_off = !motion_enabled_.load();
        if (pet_mode_.load() && sleep_active_.load() && !motion_off &&
            (gesture == kid_app::Gesture::Pickup || gesture == kid_app::Gesture::FaceUp)) {
            sleep_wake_gesture_.store(static_cast<uint8_t>(gesture));
            if (power_save_timer_) power_save_timer_->WakeUp();
            power_poke_.store(true);
            ESP_LOGI(TAG, "PET_GESTURE kind=%s src=%s acted=1 sleep_wake=1",
                     GestureName(gesture), source);
            return;
        }
        if (pet_mode_.load() && !sleep_active_.load() && !motion_off && !ParentMenuOpen() &&
            !GameActive() &&  // V4-06: holding TuanTuan while playing is no gesture
            Application::GetInstance().GetDeviceState() == kDeviceStateIdle) {
            if (power_save_timer_) power_save_timer_->WakeUp();
            power_poke_.store(true);
            switch (gesture) {
                case kid_app::Gesture::Pickup:
                    pickup_gesture_.store(true);  // V5-04: the Greeting may mention a like
                    acted = kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load()) &&
                            pet_service_.PostLocal(kid_app::PetAction::Pickup);
                    if (acted) home_wish_pending_trigger_.store(true);
                    if (!acted) pickup_gesture_.store(false);
                    break;
                case kid_app::Gesture::GentleShake:
                    acted = RequestHomeAnimation(kid_app::Animation::Giggle);
                    if (acted) PostPhrase(kid_app::PhraseContext::Giggle);
                    break;
                case kid_app::Gesture::HardShake:  // a gentle reminder, never a reward
                    acted = RequestHomeAnimation(kid_app::Animation::Dizzy);
                    break;
                case kid_app::Gesture::FaceUp:  // peekaboo: "found you"
                    acted = face_down_.exchange(false) &&
                            RequestHomeAnimation(kid_app::Animation::Greet);
                    break;
                case kid_app::Gesture::FaceDown:
                case kid_app::Gesture::TiltLeft:  // V4-07: only the ball game listens
                case kid_app::Gesture::TiltRight:
                case kid_app::Gesture::Level:
                case kid_app::Gesture::TiltUp:  // V8: only the maze listens
                case kid_app::Gesture::TiltDown:
                case kid_app::Gesture::None:
                    break;
            }
        }
        ESP_LOGI(TAG, "PET_GESTURE kind=%s src=%s acted=%d%s", GestureName(gesture), source,
                 acted ? 1 : 0, motion_off ? " motion_off=1" : "");
    }

    // Day phase and quiet hours from the PCF85063 wall clock (offline).
    void UpdateRhythm() {
        kid_app::CivilTime rtc{};
        bool stopped = true;
        const bool ok = RtcRead(&rtc, &stopped) && !stopped && kid_app::PlausibleWallClock(rtc);
        const auto rhythm = Rhythm();
        int phase = ok ? static_cast<int>(rhythm.PhaseAt(rtc)) : -1;
        bool quiet = ok && rhythm.QuietAt(rtc);
        if (const int forced = phase_inject_.load(); forced != kPhaseNone) {
            phase = forced;  // self-test: the script says what time of day it is
            quiet = forced == static_cast<int>(kid_app::DayPhase::Night);
        }
        // V5-02: today's memory counters roll over on the local civil day.
        local_day_.store(ok ? static_cast<uint32_t>(kid_app::EpochFromCivil(rtc) / 86400) : 0);
        local_minute_.store(kid_app::CareMinute(rtc, ok));  // V8, 0 = unknown
        UpdateHomeLook(rtc, ok, phase);
        const bool phase_changed = day_phase_.exchange(phase) != phase;
        const bool quiet_changed = quiet_hours_.exchange(quiet) != quiet;
        if (phase_changed || quiet_changed)
            ESP_LOGI(TAG, "PET_RHYTHM phase=%s quiet=%d time=%02u:%02u", PhaseName(phase),
                     quiet ? 1 : 0, ok ? rtc.hour : 0, ok ? rtc.minute : 0);
    }

    // Seconds until the plan's next wake-up, 0 when the RTC is not set.
    uint32_t SecondsUntilWake() {
        kid_app::CivilTime rtc{};
        bool stopped = true;
        if (!RtcRead(&rtc, &stopped) || stopped || !kid_app::PlausibleWallClock(rtc)) return 0;
        const auto rhythm = Rhythm();
        const uint32_t seconds = rhythm.SecondsUntilWake(rtc);
        const auto at = rhythm.NextWake(rtc);
        ESP_LOGI(TAG, "PET_RHYTHM_NEXT_WAKE in_s=%u at=%02u:%02u", static_cast<unsigned>(seconds),
                 at.hour, at.minute);
        return seconds;
    }

    // Prompt and pet-line volume: the self-test "volume" step, capped by the
    // parent volume and, in quiet hours, by the parent's quiet ceiling (V3-06).
    uint8_t PromptVolumePct() const {
        return kid_app::LimitVolumePct(ParentSettingsNow(), prompt_volume_pct_.load(),
                                       quiet_hours_.load());
    }
    uint8_t StoryVolumePct() const {
        return kid_app::LimitVolumePct(ParentSettingsNow(), 100, quiet_hours_.load());
    }
    std::atomic<uint32_t> pwr_edges_{0};
    std::atomic<uint32_t> sleep_requests_{0};
    std::atomic<uint32_t> epd_refreshes_{0};
    bool rtc_synced_ = false;
    std::atomic<int> woke_by_alarm_{-1};  // set once at board init

    bool RtcRead(kid_app::CivilTime* out, bool* stopped) {
        uint8_t reg = kid_app::Pcf85063::kTimeRegister, regs[7] = {};
        return DiagI2c(0x51, &reg, 1, regs, sizeof(regs)) &&
               kid_app::Pcf85063::DecodeTime(regs, out, stopped);
    }

    static constexpr uint32_t kAlarmWakeMagic = 0xA1A2B0C5;
    static constexpr uint32_t kAlarmWakeNoteSeconds = 60;

    // True if this boot is an RTC-alarm wake, or a chip reset shortly after
    // one (the alarm flag was already cleared by that first boot).
    bool NoteAlarmWake(bool alarm_now) {
        kid_app::CivilTime rtc{};
        bool stopped = true;
        const bool rtc_ok = RtcRead(&rtc, &stopped) && !stopped;
        const uint32_t now = rtc_ok ? static_cast<uint32_t>(kid_app::EpochFromCivil(rtc)) : 0;
        if (alarm_now) {
            g_pet_alarm_wake_magic = kAlarmWakeMagic;
            g_pet_alarm_wake_epoch = now;
            return true;
        }
        if (esp_reset_reason() == ESP_RST_POWERON) {  // no-init RAM is garbage
            g_pet_alarm_wake_magic = 0;
            return false;
        }
        return g_pet_alarm_wake_magic == kAlarmWakeMagic && rtc_ok &&
               now >= g_pet_alarm_wake_epoch &&
               now - g_pet_alarm_wake_epoch <= kAlarmWakeNoteSeconds;
    }

    // record_wake: only the board-init call reports why this boot happened.
    void ClearRtcAlarm(bool record_wake = true) {
        uint8_t reg = kid_app::Pcf85063::kControl2, control2 = 0;
        if (!DiagI2c(0x51, &reg, 1, &control2, 1)) return;
        const int alarm_flag = (control2 & kid_app::Pcf85063::kAlarmFlag) ? 1 : 0;
        int carried = 0;
        if (record_wake) {
            const bool woke = NoteAlarmWake(alarm_flag != 0);
            carried = woke && !alarm_flag;
            woke_by_alarm_.store(woke ? 1 : 0);
        }
        ESP_LOGI(TAG, "PET_DIAG_WAKE alarm_flag=%d alarm_irq_enabled=%d carried=%d", alarm_flag,
                 (control2 & kid_app::Pcf85063::kAlarmInterruptEnable) ? 1 : 0, carried);
        if (!(control2 & (kid_app::Pcf85063::kAlarmFlag |
                          kid_app::Pcf85063::kAlarmInterruptEnable)))
            return;
        // One-shot test: disable every alarm field and the interrupt again.
        const uint8_t disable[] = {kid_app::Pcf85063::kAlarmRegister,
                                   0x80, 0x80, 0x80, 0x80, 0x80};
        DiagI2c(0x51, disable, sizeof(disable), nullptr, 0);
        const uint8_t clear[] = {kid_app::Pcf85063::kControl2,
                                 static_cast<uint8_t>(control2 & 0x3F)};
        DiagI2c(0x51, clear, sizeof(clear), nullptr, 0);
    }

    void SyncRtcFromSystemTime() {
        // XiaoZhi sets system time from the server, already shifted to
        // local time, so the epoch value maps directly to the wall clock.
        const time_t now = time(nullptr);
        const auto system = kid_app::CivilFromEpoch(static_cast<int64_t>(now));
        if (!kid_app::PlausibleWallClock(system)) return;
        kid_app::CivilTime rtc{};
        bool stopped = true;
        const bool readable = RtcRead(&rtc, &stopped);
        const int64_t drift = readable ? kid_app::EpochFromCivil(rtc) - now : 0;
        if (readable && !stopped && drift >= -2 && drift <= 2) {
            rtc_synced_ = true;
            return;
        }
        uint8_t write[8] = {kid_app::Pcf85063::kTimeRegister};
        kid_app::Pcf85063::EncodeTime(system, write + 1);
        rtc_synced_ = DiagI2c(0x51, write, sizeof(write), nullptr, 0);
        const int drift_s = drift > 2000000000 ? 2000000000
                          : drift < -2000000000 ? -2000000000
                                                : static_cast<int>(drift);
        ESP_LOGI(TAG, "PET_DIAG_RTC_SYNC ok=%d was_stopped=%d drift_s=%d "
                 "now=%04u-%02u-%02u %02u:%02u:%02u", rtc_synced_ ? 1 : 0,
                 stopped ? 1 : 0, drift_s, system.year,
                 system.month, system.day, system.hour, system.minute, system.second);
    }

    // PCF85063 alarm N seconds from now (RTC must already hold real time).
    bool ArmRtcAlarmIn(uint32_t seconds) {
        kid_app::CivilTime rtc{};
        bool stopped = true;
        if (!RtcRead(&rtc, &stopped) || stopped || !kid_app::PlausibleWallClock(rtc)) {
            ESP_LOGW(TAG, "PET_RTC_ALARM refused=rtc_not_set");
            return false;
        }
        const auto at = kid_app::CivilFromEpoch(kid_app::EpochFromCivil(rtc) + seconds);
        uint8_t alarm[6] = {kid_app::Pcf85063::kAlarmRegister};
        kid_app::Pcf85063::EncodeAlarm(at, alarm + 1);
        uint8_t reg = kid_app::Pcf85063::kControl2, control2 = 0;
        const bool armed = DiagI2c(0x51, alarm, sizeof(alarm), nullptr, 0) &&
                           DiagI2c(0x51, &reg, 1, &control2, 1);
        const uint8_t enable[] = {kid_app::Pcf85063::kControl2,
            static_cast<uint8_t>((control2 | kid_app::Pcf85063::kAlarmInterruptEnable) &
                                 ~kid_app::Pcf85063::kAlarmFlag)};
        if (!armed || !DiagI2c(0x51, enable, sizeof(enable), nullptr, 0)) {
            ESP_LOGW(TAG, "PET_RTC_ALARM refused=i2c_error");
            return false;
        }
        ESP_LOGI(TAG, "PET_RTC_ALARM armed_for=%02u:%02u:%02u", at.hour, at.minute, at.second);
        return true;
    }

    bool ConfigureImu() {
        if (!imu_address_) return false;
        // CTRL1 little-endian + auto-increment; CTRL2 +/-4 g, 62.5 Hz;
        // CTRL7 accelerometer only (gyro stays off).
        const uint8_t ctrl1[] = {0x02, 0x40}, ctrl2[] = {0x03, 0x17}, ctrl7[] = {0x08, 0x01};
        return DiagI2c(imu_address_, ctrl1, 2, nullptr, 0) &&
               DiagI2c(imu_address_, ctrl2, 2, nullptr, 0) &&
               DiagI2c(imu_address_, ctrl7, 2, nullptr, 0);
    }

    bool ReadAccel(int16_t* x, int16_t* y, int16_t* z) {
        uint8_t reg = 0x35, data[6] = {};  // AX_L .. AZ_H
        if (!DiagI2c(imu_address_, &reg, 1, data, sizeof(data))) return false;
        *x = static_cast<int16_t>(data[0] | (data[1] << 8));
        *y = static_cast<int16_t>(data[2] | (data[3] << 8));
        *z = static_cast<int16_t>(data[4] | (data[5] << 8));
        return true;
    }

    // ---- V2-05 status bar (PRD 5.1) ----
    // pet_boot_diag reads the RTC, PMIC and Wi-Fi every heartbeat (SHTC3 once
    // a minute) and publishes one packed word; kid_epd draws it from PetIdle.
    std::atomic<uint32_t> status_bits_{kid_app::PackStatus(kid_app::StatusBar{})};
    kid_app::StatusBar status_latest_;  // pet_boot_diag only (hysteresis)
    bool env_read_once_ = false;        // pet_boot_diag only
    bool env_ok_ = false;
    int env_temp_c10_ = 0;
    uint32_t env_read_ms_ = 0;
    static constexpr uint32_t kEnvReadMs = 60000;
    kid_app::StatusBar status_shown_;          // kid_epd only: on the panel
    kid_app::StatusSchedule status_schedule_;  // kid_epd only

    // Newest readings for a full refresh (the band is drawn on Home only).
    kid_app::StatusBar NewestStatus(kid_app::SceneKind kind) const {
        return kind == kid_app::SceneKind::Home ? kid_app::UnpackStatus(status_bits_.load())
                                                : kid_app::StatusBar{};
    }

    // SHTC3 (0x70): wake, one normal-mode measurement (T first), sleep.
    bool ReadShtc3TempC10(int* temp_c10) {
        const uint8_t wake[] = {0x35, 0x17}, measure[] = {0x78, 0x66}, sleep[] = {0xB0, 0x98};
        uint8_t env[6] = {};
        bool ok = DiagI2c(0x70, wake, sizeof(wake), nullptr, 0);
        vTaskDelay(pdMS_TO_TICKS(20));
        ok = ok && DiagI2c(0x70, measure, sizeof(measure), env, sizeof(env), 40);
        DiagI2c(0x70, sleep, sizeof(sleep), nullptr, 0);
        return ok && kid_app::Shtc3TempC10(env, temp_c10);
    }

    void UpdateStatusBar() {
        const uint32_t now = NowMs();
        kid_app::StatusReadings in{};
        kid_app::CivilTime rtc{};
        bool stopped = true;
        if (RtcRead(&rtc, &stopped) && !stopped && kid_app::PlausibleWallClock(rtc)) {
            in.time_ok = true;
            in.hour = rtc.hour;
            in.minute = rtc.minute;
            live_hour_.store(rtc.hour);  // V8 clock game
            live_minute_.store(rtc.minute);
        } else {
            live_hour_.store(-1);
        }
        if (!env_read_once_ || now - env_read_ms_ >= kEnvReadMs) {
            env_read_once_ = true;
            env_read_ms_ = now;
            env_ok_ = ReadShtc3TempC10(&env_temp_c10_);
        }
        // V4-03: a self-test "temp" step stands in for the SHTC3.
        if (const int injected = env_inject_c10_.load(); injected != kEnvNoInject) {
            env_ok_ = true;
            env_temp_c10_ = injected;
        }
        if (++env_seq_ > 0x7FFF) env_seq_ = 1;  // 0: nothing published yet
        env_sample_.store((static_cast<uint32_t>(env_seq_) << 17) | (env_ok_ ? 1u << 16 : 0u) |
                          static_cast<uint16_t>(static_cast<int16_t>(env_temp_c10_)));
        in.temp_ok = env_ok_;
        in.temp_c10 = env_temp_c10_;
        live_temp_ok_.store(env_ok_);  // V8 weather game
        live_temp_c10_.store(env_temp_c10_);
        if (pmic_) {
            std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);
            in.battery_pct = pmic_->GetBatteryLevel();
            in.charging = pmic_->IsCharging();
        }
        // V3-05: a self-test "battery" step stands in for the PMIC.
        if (const uint32_t injected = battery_inject_.load()) {
            const auto reading = kid_app::UnpackBatteryReading(injected);
            in.battery_pct = reading.pct;
            in.charging = reading.charging;
        }
        in.quiet = quiet_hours_.load();
        in.network = WifiManager::GetInstance().IsConnected() ? kid_app::NetworkState::Online
                                                               : kid_app::NetworkState::Offline;
        // D5: "a parent has a request" envelope on the home band.
        in.parent_request = server_sync_.WaitingRequests() > 0;
        // The server link needs pairing again (revoked / lost rotation / new address).
        in.link_repair = server_sync_.Link().state == kid_app::LinkState::NeedsRepair;
        if (in.battery_pct >= 0) {  // no PMIC reading: keep the last one
            sync_battery_pct_.store(static_cast<uint8_t>(in.battery_pct > 100 ? 100 : in.battery_pct));
            sync_charging_.store(in.charging);
        }
        const auto bar = kid_app::MakeStatusBar(in, status_latest_);
        if (bar != status_latest_)
            ESP_LOGI(TAG, "PET_STATUS time=%02u:%02u temp_c=%d batt_bars=%u chg=%d quiet=%d net=%u",
                     bar.hour, bar.minute, bar.temp_c, bar.battery_bars, bar.charging ? 1 : 0,
                     bar.quiet ? 1 : 0, static_cast<unsigned>(bar.network));
        status_latest_ = bar;
        status_bits_.store(kid_app::PackStatus(bar));
    }

    // kid_epd (PetIdle) with nothing else to draw on a quiet, awake home
    // screen: new readings reach the panel only when they look different,
    // at most once a minute, as one small partial refresh of the band.
    void MaybeRefreshStatus(const kid_app::SceneModel& displayed) {
        if (displayed.kind != kid_app::SceneKind::Home) return;
        const auto latest = kid_app::UnpackStatus(status_bits_.load());
        if (!status_schedule_.Due(status_shown_, latest, NowMs())) return;
        {
            SceneStateLock lock(anim_mutex_);
            if (anim_director_.Active()) return;  // never between two frames
        }
        if (xSemaphoreTake(pet_screen_mutex_, pdMS_TO_TICKS(1000)) != pdTRUE) return;
        bool okay = false;
        if (pet_mode_.load() && !sleep_active_.load())
            okay = DrawPetFrameLocked(displayed, "status", &latest);
        xSemaphoreGive(pet_screen_mutex_);
        // Only status refreshes count (a failed one retries a minute later);
        // full refreshes pick up new readings without delaying the next one.
        status_schedule_.Drawn(NowMs());
        ESP_LOGI(TAG, "PET_STATUS_REFRESH ok=%d", okay ? 1 : 0);
    }

    // ---- V3-06 parent menu (PRD 4, 6, 10) ----
    // BOOT + dial press held 5 s in Pet mode. pet_input owns parent_menu_.
    // The settings are read by pet_boot_diag (day plan, motion), pet_prompt
    // and the story worker (volume) and pet_input / pet_selftest (next wake
    // alarm), so readers copy them under parent_mutex_. Saved in the atomic
    // ledger (schema v3, one commit, never a pet interaction); the old
    // kid_parent/settings key is only read once by the migration. XiaoZhi's
    // own NVS settings are never touched. Opening, moving and leaving the
    // menu post no pet action.
    kid_app::ParentMenu parent_menu_;              // pet_input task only
    // D5 / §5.1 pages of the parent entry (pet_input task only): a request
    // from the parent panel waiting for confirmation, the server link page.
    kid_app::ParentPage parent_page_ = kid_app::ParentPage::Menu;
    kid_app::ConfirmDialog confirm_dialog_;
    uint32_t link_input_ms_ = 0;
    // Pairing again over a working link needs a second press (it replaces
    // the credentials): armed by the first press, shown as the "pair again" icon.
    bool repair_armed_ = false;
    uint32_t repair_armed_ms_ = 0;
    static constexpr uint32_t kRepairArmMs = 10000;
    uint32_t parent_link_shown_ = 0;  // packed LinkView last published
    kid_app::ParentSettings parent_settings_;      // guarded by parent_mutex_
    mutable std::mutex parent_mutex_;
    std::atomic<bool> parent_ready_{false};        // the ledger is running
    std::atomic<bool> motion_enabled_{true};
    std::atomic<bool> rhythm_refresh_{false};      // pet_boot_diag re-runs UpdateRhythm
    std::array<int16_t, 480> story_scaled_{};      // story worker only (StoryAudioPush)
    std::array<int16_t, 480> song_scaled_{};       // song worker only (SongAudioPush)

    bool ParentMenuOpen() const { return pet_mailbox_.parent_only.load(); }

    kid_app::ParentSettings ParentSettingsNow() const {
        std::lock_guard<std::mutex> lock(parent_mutex_);
        return parent_settings_;
    }
    // Invalid plans fall back to the default day (RhythmScheduler).
    kid_app::RhythmScheduler Rhythm() const {
        return kid_app::RhythmScheduler(ParentSettingsNow().schedule);
    }

    void ApplyParentSettings(const kid_app::ParentSettings& settings, const char* source) {
        {
            std::lock_guard<std::mutex> lock(parent_mutex_);
            parent_settings_ = settings;
        }
        motion_enabled_.store(settings.motion_enabled);
        rhythm_refresh_.store(true);
        const auto& d = settings.schedule;
        ESP_LOGI(TAG, "PET_PARENT_SETTINGS src=%s wake=%02u:%02u evening=%02u:%02u "
                 "quiet=%02u:%02u-%02u:%02u nap=%d cap=%u quiet_cap=%u motion=%d", source,
                 d.wake_min / 60, d.wake_min % 60, d.evening_min / 60, d.evening_min % 60,
                 d.quiet_start_min / 60, d.quiet_start_min % 60, d.quiet_end_min / 60,
                 d.quiet_end_min % 60, d.nap_enabled ? 1 : 0, settings.volume_cap_pct,
                 settings.quiet_volume_pct, settings.motion_enabled ? 1 : 0);
    }

    // pet_boot_diag, once, before the self-test task (and so the morning
    // flow) starts: starts the ledger (migrating once), which applies the
    // settings. Ledger refused: the defaults, the menu stays closed until a
    // later Pet-mode toggle starts it; NVS is left as it is.
    void LoadParentSettings() {
        const bool ready = StartPetLedger();
        ESP_LOGI(TAG, "PET_PARENT_LOAD result=%s", ready ? "loaded" : "error");
        if (!ready) ApplyParentSettings(kid_app::ParentSettings{}, "defaults");
    }

    // Caller holds scene_state_mutex_.
    void PublishParentSceneLocked() {
        kid_app::SceneModel scene{};
        scene.kind = kid_app::SceneKind::Parent;
        scene.parent = parent_menu_.View();
        scene.parent.page = parent_page_;
        scene.parent.link = server_sync_.Link();
        if (repair_armed_ && parent_page_ == kid_app::ParentPage::Link)
            scene.parent.link = kid_app::LinkView{kid_app::LinkState::NeedsRepair, 0};
        if (parent_page_ == kid_app::ParentPage::Request)
            scene.parent.request = confirm_dialog_.View();
        parent_link_shown_ = kid_app::PackLinkView(scene.parent.link);
        pet_mailbox_.Publish(scene);
    }

    void RepublishParent() {
        SceneStateLock lock(scene_state_mutex_);
        PublishParentSceneLocked();
    }

    void ShowParentPage(kid_app::ParentPage page) {
        parent_page_ = page;
        repair_armed_ = false;
        if (page != kid_app::ParentPage::Request) confirm_dialog_.Close();
        parent_menu_.Touch(NowMs());
        link_input_ms_ = NowMs();
        RepublishParent();
    }

    bool LinkBusy() const {
        const auto state = server_sync_.Link().state;
        return state == kid_app::LinkState::Connecting || state == kid_app::LinkState::ShowCode ||
               state == kid_app::LinkState::Saving;
    }

    // D5: the next request waiting for the parent, else the settings menu.
    void ShowNextRequestOrMenu() {
        kid_app::DeviceCommand request{};
        uint8_t more = 0;
        if (server_sync_.NextRequest(&request, &more)) {
            confirm_dialog_.Open(request, more, NowMs());
            ShowParentPage(kid_app::ParentPage::Request);
        } else {
            ShowParentPage(kid_app::ParentPage::Menu);
        }
    }

    // pet_input: the open parent entry takes every input, page by page.
    void HandleParentInput(kid_app::InputKind kind) {
        if (parent_page_ == kid_app::ParentPage::Request) {
            HandleRequestAction(confirm_dialog_.OnInput(kind, NowMs()));
            return;
        }
        if (parent_page_ == kid_app::ParentPage::Link) {
            link_input_ms_ = NowMs();
            if (kind == kid_app::InputKind::DialLong) {
                ShowParentPage(kid_app::ParentPage::Menu);
            } else if (kind == kid_app::InputKind::DialPress && !LinkBusy()) {
                // Linked already: the first press only asks "pair again?" (the
                // icon changes), the second one within kRepairArmMs does it.
                // Credentials change only once the new token is confirmed.
                const bool linked = server_sync_.Link().state == kid_app::LinkState::Paired;
                if (linked && !repair_armed_) {
                    repair_armed_ = true;
                    repair_armed_ms_ = NowMs();
                    ESP_LOGI(TAG, "PET_PARENT_PAIR_ARMED");
                    RepublishParent();
                    return;
                }
                repair_armed_ = false;
                server_sync_.BeginPairing();
                ESP_LOGI(TAG, "PET_PARENT_PAIR");
                RepublishParent();
            }
            return;
        }
        HandleParentAction(parent_menu_.OnInput(kind, NowMs()), "long");
    }

    // "连接服务器": the page starts pairing unless it is linked or busy.
    void OpenLinkPage() {
        const auto state = server_sync_.Link().state;
        if (state != kid_app::LinkState::Paired && !LinkBusy()) server_sync_.BeginPairing();
        ESP_LOGI(TAG, "PET_PARENT_LINK state=%u", static_cast<unsigned>(state));
        ShowParentPage(kid_app::ParentPage::Link);
    }

    // D5: confirm commits on the Pet task with the Parent source; reject is
    // stored by the network task. Either way the server hears it in the
    // next snapshot. A long press decides later (the request keeps waiting).
    void HandleRequestAction(kid_app::ConfirmAction action) {
        const auto& command = confirm_dialog_.Command();
        switch (action) {
            case kid_app::ConfirmAction::None:
                return;
            case kid_app::ConfirmAction::Redraw:
                RepublishParent();
                return;
            case kid_app::ConfirmAction::Confirm:
            case kid_app::ConfirmAction::Reject: {
                const bool confirm = action == kid_app::ConfirmAction::Confirm;
                const bool ok = confirm ? server_sync_.ConfirmRequest(command.id)
                                        : server_sync_.RejectRequest(command.id);
                if (confirm && ok && command.kind == kid_app::CommandKind::MemoryClear) {
                    SaveArchiveWipeCurrentSlot();
                }
                ESP_LOGI(TAG, "PET_PARENT_REQUEST decision=%s kind=%u ok=%d",
                         confirm ? "confirm" : "reject", static_cast<unsigned>(command.kind),
                         ok ? 1 : 0);
                ShowNextRequestOrMenu();
                return;
            }
            case kid_app::ConfirmAction::Exit:
                ESP_LOGI(TAG, "PET_PARENT_REQUEST decision=later");
                ShowParentPage(kid_app::ParentPage::Menu);
                return;
        }
    }

    void OpenParentMenu() {
        const auto state = Application::GetInstance().GetDeviceState();
        if (!parent_ready_.load() || sleep_active_.load() || state != kDeviceStateIdle) {
            ESP_LOGW(TAG, "PET_PARENT_REFUSED ready=%d state=%d", parent_ready_.load() ? 1 : 0,
                     static_cast<int>(state));
            return;
        }
        prompt_scheduler_.Cancel();
        StopPrompt();
        if (story_pcm_.Ready()) story_pcm_.Stop();
        Application::GetInstance().GetAudioService().CancelLocalStoryPcm();
        EndGame("parent", false);  // V4-06
        parent_care_ = ParentCareNow();  // V8/V9 page 2: habit, birthday, age, mic
        parent_menu_.Open(ParentSettingsNow(), NowMs(), parent_care_, ParentOverviewNow());
        // D5: a request from the parent panel is shown first.
        parent_page_ = kid_app::ParentPage::Menu;
        link_input_ms_ = NowMs();
        kid_app::DeviceCommand request{};
        uint8_t more = 0;
        if (server_sync_.NextRequest(&request, &more)) {
            confirm_dialog_.Open(request, more, NowMs());
            parent_page_ = kid_app::ParentPage::Request;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            pet_mailbox_.parent_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishParentSceneLocked();
        }
        ESP_LOGI(TAG, "PET_PARENT_OPEN");
    }

    // Back to the pet's own (durable) picture, as it is now.
    void CloseParentMenu(const char* reason) {
        parent_menu_.Close();
        confirm_dialog_.Close();
        parent_page_ = kid_app::ParentPage::Menu;
        input_hub_.SetAutoRepeat(false);
        {
            SceneStateLock lock(scene_state_mutex_);
            pet_mailbox_.parent_only.store(false);
            if (pet_mode_.load() && !sleep_active_.load())
                pet_mailbox_.Publish(WithVoiceFace(UnpackPetScene(last_pet_scene_.load())));
        }
        ESP_LOGI(TAG, "PET_PARENT_EXIT parent_exit=%s", reason);
    }

    void HandleParentAction(kid_app::ParentMenuAction action, const char* exit_reason) {
        const char* item = kid_app::ParentItemName(parent_menu_.Selected());
        switch (action) {
            case kid_app::ParentMenuAction::None:
                return;
            case kid_app::ParentMenuAction::Exit:
                CloseParentMenu(exit_reason);
                return;
            case kid_app::ParentMenuAction::Redraw:
                break;
            case kid_app::ParentMenuAction::OpenLink:
                OpenLinkPage();
                return;
            case kid_app::ParentMenuAction::BackupSave:
                TriggerSdSaveTask(/*restore=*/false);
                break;
            case kid_app::ParentMenuAction::RestoreSave:
                TriggerSdSaveTask(/*restore=*/true);
                break;
            case kid_app::ParentMenuAction::SavedCare:
                SaveParentCare(parent_menu_.Care());
                break;
            case kid_app::ParentMenuAction::Saved: {
                const auto next = parent_menu_.Settings();
                const auto saved = pet_service_.SaveParentSettings(next, pdMS_TO_TICKS(3000));
                if (saved != kid_app::CommitResult::Committed) {
                    // Keep running with what the ledger holds; show it again.
                    const auto kept = pet_service_.ParentNow();
                    if (kept != ParentSettingsNow()) ApplyParentSettings(kept, "ledger");
                    parent_menu_.Revert(ParentSettingsNow());
                    ESP_LOGW(TAG, "PET_PARENT_SAVE_FAILED item=%s result=%d", item,
                             static_cast<int>(saved));
                    break;
                }
                ApplyParentSettings(next, "menu");
                ESP_LOGI(TAG, "PET_PARENT_SAVED item=%s", item);
                break;
            }
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            PublishParentSceneLocked();
        }
        ESP_LOGI(TAG, "PET_PARENT_ITEM item=%s editing=%d", item, parent_menu_.Editing() ? 1 : 0);
    }

    // pet_input, every loop: 30 s idle exit, Pet mode left, and dial
    // auto-repeat while a value is being edited.
    void UpdateParentMenu() {
        if (!parent_menu_.IsOpen()) return;
        const uint8_t sd_status = save_sd_done_status_.exchange(0);
        if (sd_status != 0) {
            parent_care_.save_status = sd_status;
            parent_menu_.SetSaveStatus(sd_status);
            parent_menu_.SetOverview(ParentOverviewNow());
            if (parent_page_ == kid_app::ParentPage::Menu) {
                SceneStateLock lock(scene_state_mutex_);
                PublishParentSceneLocked();
            }
        }
        // V8 page 2: a habit / birthday the ledger refused shows what it holds.
        if (parent_care_failed_.exchange(false)) {
            parent_care_ = ParentCareNow();
            parent_menu_.RevertCare(parent_care_);
            ESP_LOGW(TAG, "PET_PARENT_SAVE_FAILED item=care");
            if (parent_page_ == kid_app::ParentPage::Menu) {
                SceneStateLock lock(scene_state_mutex_);
                PublishParentSceneLocked();
            }
        }
        if (!pet_mode_.load()) {
            CloseParentMenu("pet_off");
            return;
        }
        if (parent_page_ == kid_app::ParentPage::Request) {
            HandleRequestAction(confirm_dialog_.Tick(NowMs()));
        } else if (parent_page_ == kid_app::ParentPage::Link) {
            // The code stays on screen while the pairing runs.
            // Only a code on screen keeps the page open (an offline or stuck
            // pairing still times out like any other idle parent page).
            if (server_sync_.Link().state == kid_app::LinkState::ShowCode) link_input_ms_ = NowMs();
            if (NowMs() - link_input_ms_ >=
                kid_app::SelfTestClock::Scaled(kid_app::ParentMenu::kIdleExitMs)) {
                CloseParentMenu("idle");
                return;
            }
        } else {
            HandleParentAction(parent_menu_.Tick(NowMs()), "idle");
        }
        if (repair_armed_ && NowMs() - repair_armed_ms_ >= kRepairArmMs) {
            repair_armed_ = false;  // not confirmed in time
            RepublishParent();
        }
        // The server link changed (code shown, paired, failed): redraw.
        if (parent_menu_.IsOpen() && parent_page_ != kid_app::ParentPage::Request &&
            kid_app::PackLinkView(server_sync_.Link()) != parent_link_shown_)
            RepublishParent();
        input_hub_.SetAutoRepeat(parent_menu_.Editing());
    }

    // ---- V4-06 mini games (PRD 7) ----
    // The Game rail item starts a short game of reviewed rounds: from the
    // TF pack /sdcard/games/default.kpg when it is valid, else the built-in
    // set. pet_input owns game_. The game is UI only, like the parent menu:
    // no Pet action, last_pet_scene_ keeps the home picture and only Game
    // frames reach the panel while it runs (pet_mailbox_.game_only). It
    // ends by itself (rounds done, long press, 60 s without input) or for
    // sleep, a voice session, the parent menu, the morning picture or Pet
    // mode off. pet_prompt opens the pack right after the sound pack and
    // plays every game clip (PromptRequest::game) under the same volume
    // rules (parent cap, quiet ceiling) as the other pet sounds.
    kid_app::GameSession game_;                // pet_input only
    // V4-07: the Game rail item first opens game_menu_ (quiz / tilt ball /
    // peekaboo); the quiz is game_, the other two are motion_. game_mode_
    // says which one owns the dial and the screen.
    enum class GameMode : uint8_t {
        None, Menu, ThinkingLevels, Quiz, QuizResult, Motion, Play, Care, Sound, Rhythm, SoundGuess, English
    };
    kid_app::GameMenu game_menu_;              // pet_input only
    kid_app::ThinkingLevelMenu thinking_levels_;   // V21: per-course level picker
    kid_app::ToddlerInputGuard toddler_guard_;     // V22 Phase A: 3yo anti-double-tap guard
    kid_app::ThinkingProgressStore thinking_progress_;
    bool thinking_progress_loaded_ = false;
    bool thinking_session_active_ = false;
    kid_app::GameChoice thinking_course_ = kid_app::GameChoice::None;
    uint8_t thinking_level_ = 0;
    uint8_t thinking_level_count_ = 0;
    std::array<kid_app::GameRound, kid_app::kThinkingRoundsPerLevel> thinking_pool_{};
    kid_app::QuizResultMenu quiz_result_;      // pet_input only
    uint32_t quiz_result_frame_ = 0;           // pet_input only
    bool quiz_result_voice_pending_ = false;  // pet_input only
    std::atomic<uint32_t> quiz_result_shown_{0};  // kid_epd acknowledges the drawn frame
    kid_app::MotionGameSession motion_;        // pet_input only
    GameMode game_mode_ = GameMode::None;      // pet_input only
    uint8_t motion_round_logged_ = 0;          // pet_input
    std::atomic<bool> motion_active_{false};   // pet_boot_diag / gesture sources read
    std::atomic<bool> motion_tilt_{false};     // the ball game: pet_boot_diag feeds tilt
    std::atomic<uint8_t> motion_gesture_{0};   // latest gesture for motion_, 0 = none
    kid_app::TiltTracker tilt_tracker_;        // pet_boot_diag only
    // V8 games (docs/V8_MINI_GAMES.md): the non-card ones (memory flip, maze,
    // shake dice / tree, wooden man, day and night) are play_; the card games
    // (shapes, counting, spot the difference, ...) are game_ with another pool.
    // Reward rules are the same: only the dial answer (or the asked-for motion).
    static kid_app::TiltConfig MazeTiltConfig() {
        kid_app::TiltConfig config{};
        config.four_way = true;  // axes and signs: calibrate on hardware
        return config;
    }
    kid_app::PlaySession play_;                 // pet_input only
    kid_app::TiltTracker maze_tracker_{MazeTiltConfig()};  // pet_boot_diag only
    std::atomic<bool> play_tilt_{false};        // the maze: pet_boot_diag feeds four-way tilt
    std::atomic<bool> play_shake_{false};       // dice / tree: shakes reach the game
    std::atomic<bool> rhythm_shake_{false};     // V9-3B rhythm band: gentle shake only
    std::atomic<bool> play_window_{false};      // wooden man: pet_boot_diag queues IMU windows
    std::mutex play_window_mutex_;
    kid_app::MotionStats::Summary play_windows_[4];
    uint8_t play_window_count_ = 0;
    std::array<kid_app::GameRound, 4> live_pool_{};  // clock / weather rounds of this game
    std::atomic<int> live_hour_{-1};            // RTC hour, -1 = clock not set (pet_boot_diag)
    std::atomic<int> live_minute_{0};
    std::atomic<bool> live_temp_ok_{false};     // SHTC3 reading (pet_boot_diag)
    std::atomic<int> live_temp_c10_{0};
    uint8_t play_round_logged_ = 0;             // pet_input
    std::atomic<bool> game_active_{false};     // read by the other tasks
    bool game_requested_ = false;              // pet_input: rail press seen
    uint8_t game_round_logged_ = 0;            // pet_input
    std::atomic<uint32_t> game_seed_{0};       // self-test "game" step, 0 = random
    std::atomic<uint32_t> game_tokens_{0};
    kid_app::GameCourseLoader game_courses_;
    kid_app::PilotCourseBank pilot_courses_;
    std::atomic<uint16_t> pilot_courses_available_{0};
    kid_app::PilotCourse quiz_course_ = kid_app::PilotCourse::Builtin;  // pet_input
    uint16_t active_quiz_id_ = 0;               // pet_input: active game/course content id
    uint32_t quiz_retry_mask_ = 0;              // pet_input: gentle review mask this session
    uint8_t quiz_retried_count_ = 0;            // pet_input: rounds needing retry this session
    bool quiz_round_retried_ = false;           // pet_input: current round saw TryAgain
    static constexpr uint8_t kGamePackPending = 0, kGamePackNone = 1, kGamePackReady = 2;
    std::atomic<uint8_t> game_pack_state_{kGamePackPending};

    bool GameActive() const { return game_active_.load(); }
    kid_app::GamePackReader* GamePackNow(kid_app::PilotCourse course) {
        if (course == kid_app::PilotCourse::Builtin) return nullptr;
        if (course != kid_app::PilotCourse::Boot) {
            return (pilot_courses_available_.load() & kid_app::PilotCourseBit(course))
                ? pilot_courses_.Pack(course) : nullptr;
        }
        return game_pack_state_.load() == kGamePackReady ? game_courses_.Pack() : nullptr;
    }

    // pet_prompt, once at boot after the sound pack. Parent-owned TF file
    // /games/active.txt selects which preinstalled KPG1 to open; malformed,
    // missing or invalid content falls back to default.kpg, then builtin.
    // The optional course menu uses separate, immutable readers.
    void LoadGamePack() {
        const uint32_t started_ms = NowMs();
        const char* state = "no_sd";
        if (sound_sd_.load() == kSoundSdMounted) {
            const bool ok = game_courses_.LoadAtBoot("/sdcard/games");
            state = ok ? "ready" : "builtin";
        }
        game_pack_state_.store(game_courses_.Ready() ? kGamePackReady : kGamePackNone);
        ESP_LOGI(TAG, "PET_GAME_PACK state=%s active=%s selected=%s choice=%s rounds=%u clips=%u id=%u rev=%u ms=%u",
                 state,
                 game_courses_.LoadedName(),
                 kid_app::GameCourseResultName(game_courses_.State()),
                 kid_app::GameCourseChoiceName(game_courses_.Selection()),
                 static_cast<unsigned>(game_courses_.Rounds()),
                 static_cast<unsigned>(game_courses_.Clips()),
                 static_cast<unsigned>(game_courses_.ContentId()),
                 static_cast<unsigned>(game_courses_.Pack() ? game_courses_.Pack()->Revision() : 0),
                 static_cast<unsigned>(NowMs() - started_ms));
        if (sound_sd_.load() == kSoundSdMounted) {
            const uint32_t pilot_started_ms = NowMs();
            const uint16_t available = pilot_courses_.LoadAtBoot("/sdcard/games", game_courses_);
            pilot_courses_available_.store(available);
            ESP_LOGI(TAG, "PET_PILOT_COURSES mask=%u ms=%u", static_cast<unsigned>(available),
                     static_cast<unsigned>(NowMs() - pilot_started_ms));
        }
        RefreshEnglishSyncSummary(/*reload_from_sd=*/true);
    }

    // pet_input. Low battery is for charging and active voice owns the speaker;
    // during quiet hours calm game/English/care menus still open at quiet_volume_pct
    // while noisy rhythm / sound-guess / mic-recording items are filtered per choice.
    bool GameStartAllowed() {
        const char* refused =
            battery_.LowPower() ? "battery"
            : Application::GetInstance().GetDeviceState() != kDeviceStateIdle ? "voice"
                                                                               : nullptr;
        if (!refused) return true;
        ESP_LOGI(TAG, "PET_GAME_REFUSED reason=%s", refused);
        return false;
    }

    bool ChatStartAllowed() {
        return !selftest_seen_.load() && !quiet_hours_.load() &&
               WifiManager::GetInstance().IsConnected() &&
               Application::GetInstance().GetDeviceState() == kDeviceStateIdle;
    }

    void PostGameClip(uint16_t clip, kid_app::PilotCourse course = kid_app::PilotCourse::Builtin) {
        if (!clip || !pet_mode_.load() || sleep_active_.load() || ParentMenuOpen()) return;
        kid_app::PromptRequest request{};
        request.game = clip;
        request.game_course = course;
        request.token = game_tokens_.fetch_add(1) + 1;
        PostPrompt(request);
    }

    // Caller holds scene_state_mutex_.
    void PublishGameSceneLocked() {
        kid_app::SceneModel scene{};
        if (game_mode_ == GameMode::Care) {  // V8 care activity / diary / album
            scene.kind = kid_app::SceneKind::Care;
            scene.care = care_.View();
            if (GuideActiveAllowed()) {
                scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
                scene.guide_emphasis = action_guide_.Emphasis() &&
                                       scene.hint == action_guide_.CurrentHint();
                scene.guide_frame = scene.guide_emphasis ? action_guide_.CoachFrame() : 0;
            }
            pet_mailbox_.Publish(scene);
            return;
        }
        scene.kind = kid_app::SceneKind::Game;
        scene.game = game_mode_ == GameMode::Menu     ? game_menu_.View()
                     : game_mode_ == GameMode::ThinkingLevels ? thinking_levels_.View()
                     : game_mode_ == GameMode::QuizResult ? quiz_result_.View()
                     : game_mode_ == GameMode::Motion ? motion_.View()
                     : game_mode_ == GameMode::Play   ? play_.View()  // V8
                     : game_mode_ == GameMode::Sound  ? PublishableSoundView()  // V8 sound
                     : game_mode_ == GameMode::Rhythm ? kid_app::RhythmGameView(rhythm_band_.View())  // V9-3B
                     : game_mode_ == GameMode::SoundGuess ? sound_guess_.View()  // V9-3C
                     : game_mode_ == GameMode::English ? english_cards_.View()
                     : mic_session_                   ? mic_game_.View()  // V4-08
                                                      : game_.View();
        if (game_mode_ == GameMode::QuizResult) scene.game.result_frame = quiz_result_frame_;
        if (GuideActiveAllowed()) {
            scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
            scene.guide_emphasis = action_guide_.Emphasis() &&
                                   scene.hint == action_guide_.CurrentHint();
            scene.guide_frame = scene.guide_emphasis ? action_guide_.CoachFrame() : 0;
        }
        pet_mailbox_.Publish(scene);
    }

    void LogGameRound() {
        const auto& round = game_.Current();
        const auto view = game_.View();
        game_round_logged_ = view.round;
        toddler_guard_.NoteTransition(NowMs());
        ESP_LOGI(TAG, "PET_GAME_ROUND n=%u/%u kind=%s options=%u answer=%u",
                 static_cast<unsigned>(view.round), static_cast<unsigned>(view.rounds),
                 kid_app::GameKindName(round.kind), static_cast<unsigned>(round.option_count),
                 static_cast<unsigned>(round.correct));
    }

    // pet_input, after the rail press (scene_state_mutex_ released): the
    // game menu comes first.
    void StartGame() {
        kid_app::MicGameKind mic_kind{};
        if (PickMicGame(&mic_kind)) {  // self-test `micgame` only: straight into the game
            if (!MicEnabledNow()) {
                ESP_LOGI(TAG, "PET_GAME_REFUSED reason=mic_off");
                return;
            }
            StartMicGame(mic_kind);
            return;
        }
        OpenGameMenu(0);
    }

    // pet_input: today's pick, the play menu's first card (V9 1A/2D,
    // activity_recommend.h). A pure function of the day, the day phase, the
    // boredom on the home face, the game played last and the parent's age band
    // and motion/microphone switches.
    void RefreshGamePick() {
        kid_app::RecommendInput in{};
        in.day = local_day_.load();
        const int phase = day_phase_.load();
        in.evening = phase == static_cast<int>(kid_app::DayPhase::Evening) ||
                     phase == static_cast<int>(kid_app::DayPhase::Night) ||
                     quiet_hours_.load();
        // Raw need level (not the home face's top need: hungry or sleepy can
        // outrank bored there and would hide it). Clock unknown: no need.
        const uint32_t minute = local_minute_.load();
        in.bored = minute == 0 ? 0
                               : pet_service_.CareNow().Needs(minute, phase >= 0
                                     ? static_cast<kid_app::DayPhase>(phase)
                                     : kid_app::DayPhase::Day).bored;
        in.last_game = kid_app::GameChoiceOfMemoryId(pet_service_.MemoryNow().Today().last_game);
        const auto care = pet_service_.CareNow();
        in.age = kid_app::AgeBandOf(care.GetAgeBand());
        in.motion_ok = motion_enabled_.load();
        in.mic_ok = care.MicEnabled();
        in.sound_guess_mask = SoundGuessMaskNow();
        in.english_review_due = english_review_due_.load();
        game_menu_.SetRecommendation(kid_app::RecommendToday(in));
    }

    // Shows a freshly started play menu (a start result of game_menu_): the
    // game frame, the menu scene. False when nothing opened (not a play row):
    // the board has left the game frame again, never stuck in it.
    bool ShowGameMenu(const kid_app::GameMenuOutput& out) {
        if (out.finished) {
            ESP_LOGW(TAG, "PET_GAME_MENU_EMPTY");
            EndGame("menu_empty");
            return false;
        }
        SceneStateLock lock(scene_state_mutex_);
        game_active_.store(true);
        game_mode_ = GameMode::Menu;
        pet_mailbox_.game_only.store(true);
        {
            SceneStateLock anim_lock(anim_mutex_);
            anim_director_.Reset(NowMs());
        }
        PublishGameSceneLocked();
        toddler_guard_.NoteTransition(NowMs());
        return true;
    }

    uint8_t GameStarsNow(uint16_t game_id) const {
        const uint8_t base = pet_service_.CareNow().GameStars(game_id);
        const uint8_t ext = SaveArchiveGameStarsNow(game_id);
        return ext > base ? ext : base;
    }

    void EnsureThinkingProgressLoaded() {
        if (thinking_progress_loaded_) return;
        thinking_progress_loaded_ = true;
        (void)thinking_progress_.LoadFromNvs();
        RefreshThinkingSyncSummary();
    }

    void SaveThinkingProgress() {
        (void)thinking_progress_.SaveToNvs();
        RefreshThinkingSyncSummary();
    }

    uint8_t ThinkingLevelCountFor(kid_app::GameChoice choice) {
        const kid_app::PilotCourse pc = kid_app::PilotCourseOf(choice);
        size_t kpg_rounds = 0;
        if (pc != kid_app::PilotCourse::Boot) {
            if (kid_app::GamePackReader* pack = GamePackNow(pc)) kpg_rounds = pack->RoundCount();
        }
        return kid_app::ThinkingCourseLevelCount(choice, kpg_rounds);
    }

    uint16_t ThinkingGameIdFor(kid_app::GameChoice choice) {
        const kid_app::PilotCourse pc = kid_app::PilotCourseOf(choice);
        uint16_t kpg_id = 0;
        if (pc != kid_app::PilotCourse::Boot) {
            if (kid_app::GamePackReader* pack = GamePackNow(pc)) kpg_id = pack->ContentId();
        }
        return kid_app::ThinkingCourseGameId(choice, kpg_id);
    }

    void RefreshGameStars() {
        EnsureThinkingProgressLoaded();
        const auto care = pet_service_.CareNow();
        game_menu_.SetGameStars([this, &care](uint16_t id) {
            uint8_t stars = care.GameStars(id);
            const uint8_t ext = SaveArchiveGameStarsNow(id);
            if (ext > stars) stars = ext;
            size_t spec_n = 0;
            const auto* specs = kid_app::ThinkingCourses(&spec_n);
            for (size_t i = 0; i < spec_n; ++i) {
                if (specs[i].game_id == id) {
                    const uint8_t lc = ThinkingLevelCountFor(specs[i].choice);
                    const uint8_t ts = thinking_progress_.CourseSummaryStars(id, lc);
                    if (ts > stars) stars = ts;
                    break;
                }
            }
            return stars;
        });
    }

    void OpenThinkingLevelMenu(kid_app::GameChoice course) {
        EnsureThinkingProgressLoaded();
        const kid_app::Activity* row = kid_app::FindActivity(course);
        const uint8_t level_count = ThinkingLevelCountFor(course);
        if (!row || level_count == 0) {
            OpenGameMenuOn(course);
            return;
        }
        const uint16_t game_id = ThinkingGameIdFor(course);
        const uint8_t start_level = thinking_progress_.NextRecommendedLevel(game_id, level_count);
        uint8_t stars[kid_app::kThinkingMaxLevels]{};
        thinking_progress_.CopyLevelStars(game_id, stars);
        const auto out = thinking_levels_.Open(course, row->art, level_count, start_level,
                                               thinking_progress_.ClearedMask(game_id), stars,
                                               NowMs());
        if (out.finished) {
            OpenGameMenuOn(course);
            return;
        }
        thinking_course_ = course;
        thinking_level_count_ = level_count;
        thinking_level_ = start_level;
        thinking_session_active_ = false;
        {
            SceneStateLock lock(scene_state_mutex_);
            game_active_.store(true);
            game_mode_ = GameMode::ThinkingLevels;
            pet_mailbox_.game_only.store(true);
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_THINK_LEVELS course=%s levels=%u start=%u cleared=0x%02x",
                 kid_app::GameChoiceName(course), static_cast<unsigned>(level_count),
                 static_cast<unsigned>(start_level + 1),
                 static_cast<unsigned>(thinking_progress_.ClearedMask(game_id)));
        toddler_guard_.NoteTransition(NowMs());
        PostGameClip(out.clip);
    }

    void HandleThinkingLevelOutput(const kid_app::ThinkingLevelOutput& out) {
        PostGameClip(out.clip);
        if (out.back) {
            OpenGameMenuOn(thinking_course_);
            return;
        }
        if (out.finished) {
            EndGame("idle");
            return;
        }
        if (out.chosen) {
            StartThinkingLevel(thinking_course_, out.selected_level);
            return;
        }
        if (!out.redraw) return;
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) PublishGameSceneLocked();
    }

    void StartThinkingLevel(kid_app::GameChoice course, uint8_t level_index) {
        EnsureThinkingProgressLoaded();
        const uint8_t level_count = ThinkingLevelCountFor(course);
        if (level_count == 0 || level_index >= level_count) {
            OpenGameMenuOn(course);
            return;
        }
        uint32_t seed = game_seed_.exchange(0);
        if (!seed) seed = esp_random();
        thinking_course_ = course;
        thinking_level_ = level_index;
        thinking_level_count_ = level_count;

        if (kid_app::IsMemoryThinkingChoice(course)) {
            kid_app::GameOutput out{};
            const kid_app::PlayGame pg = kid_app::PlayGameOf(course);
            if (!play_.StartMemoryLevel(pg, level_index, seed, NowMs(), &out)) {
                EndGame("start_failed");
                return;
            }
            thinking_session_active_ = true;
            {
                SceneStateLock lock(scene_state_mutex_);
                game_active_.store(true);
                game_mode_ = GameMode::Play;
                motion_gesture_.store(0);
                play_round_logged_ = 0;
                play_tilt_.store(false);
                play_shake_.store(false);
                play_window_.store(false);
                motion_active_.store(false);
                PublishGameSceneLocked();
            }
            ESP_LOGI(TAG, "PET_THINK_START course=%s level=%u/%u rounds=%u mode=memory",
                     kid_app::GameChoiceName(course), static_cast<unsigned>(level_index + 1),
                     static_cast<unsigned>(level_count), static_cast<unsigned>(play_.Result().rounds));
            PostGameClip(out.clip);
            return;
        }

        const kid_app::PilotCourse pc = kid_app::PilotCourseOf(course);
        kid_app::GamePackReader* pack =
            pc != kid_app::PilotCourse::Boot ? GamePackNow(pc) : nullptr;
        if (pc != kid_app::PilotCourse::Boot && !pack) {
            EndGame("course_unavailable");
            return;
        }
        kid_app::ThinkingLiveEnv env{};
        const int hour = live_hour_.load();
        env.clock_ok = hour >= 0;
        env.hour24 = static_cast<uint8_t>(hour < 0 ? 8 : hour);
        env.minute = static_cast<uint8_t>(live_minute_.load());
        const int heat = on_battery_.load() ? kid_app::EnvTipPolicy::kBatteryHeatC10
                                            : kid_app::EnvTipPolicy::kUsbHeatC10;
        env.temp_ok = live_temp_ok_.load();
        env.temp_c10 = live_temp_c10_.load() - heat;

        const bool toddler_mode = IsToddlerModeNow();
        size_t pool_n = 0;
        if (!kid_app::BuildThinkingLevelPool(course, level_index, env,
                                             pack ? pack->Rounds() : nullptr,
                                             pack ? pack->RoundCount() : 0,
                                             thinking_pool_.data(), thinking_pool_.size(),
                                             &pool_n, toddler_mode) ||
            pool_n == 0) {
            EndGame("start_failed");
            return;
        }
        const uint16_t game_id = ThinkingGameIdFor(course);
        kid_app::GameOutput out{};
        if (!game_.StartLesson(thinking_pool_.data(), pool_n, game_id, seed,
                               static_cast<uint8_t>(pool_n), /*gentle_retry=*/true, NowMs(),
                               &out)) {
            EndGame("start_failed");
            return;
        }
        thinking_session_active_ = true;
        {
            SceneStateLock lock(scene_state_mutex_);
            game_active_.store(true);
            quiz_course_ = pc != kid_app::PilotCourse::Boot ? pc : kid_app::PilotCourse::Builtin;
            active_quiz_id_ = game_id;
            quiz_retry_mask_ = 0;
            quiz_retried_count_ = 0;
            quiz_round_retried_ = false;
            game_mode_ = GameMode::Quiz;
            pet_mailbox_.game_only.store(true);
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_THINK_START course=%s id=%u level=%u/%u rounds=%u toddler=%d",
                 kid_app::GameChoiceName(course), static_cast<unsigned>(game_id),
                 static_cast<unsigned>(level_index + 1), static_cast<unsigned>(level_count),
                 static_cast<unsigned>(game_.Result().rounds), toddler_mode ? 1 : 0);
        LogGameRound();
        PostGameClip(out.clip, quiz_course_);
    }

    uint16_t CurrentGameMenuPromptClip() const {
        if (!game_menu_.Active()) return 0;
        if (game_menu_.Group() == kid_app::ActivityGroup::Play &&
            game_menu_.Level() == kid_app::MenuLevel::Top) {
            return kid_app::MenuPromptClipForCategory(game_menu_.HighlightedCategory());
        }
        return kid_app::MenuPromptClipForGameChoice(game_menu_.HighlightedChoice());
    }

    // Opens the play menu's first level (the pages); `start` is the top card.
    void OpenGameMenu(uint8_t start) {
        RefreshGamePick();
        RefreshGameStars();
        game_menu_.SetCourseAvailability(pilot_courses_available_.load());
        const auto out = game_menu_.Start(NowMs(), start);
        if (!ShowGameMenu(out)) return;
        ESP_LOGI(TAG, "PET_GAME_MENU highlight=%u", static_cast<unsigned>(start));
        PostGameClip(out.clip);
        ScheduleMenuPrompt(CurrentGameMenuPromptClip());
    }

    // After a refusal (motion off, no handler): the play menu again, on the
    // game's own page with the highlight on its card.
    void OpenGameMenuOn(kid_app::GameChoice game) {
        RefreshGamePick();
        RefreshGameStars();
        game_menu_.SetCourseAvailability(pilot_courses_available_.load());
        const auto out = game_menu_.StartOn(NowMs(), game);
        if (!ShowGameMenu(out)) return;
        ESP_LOGI(TAG, "PET_GAME_MENU reopen=%s", kid_app::GameChoiceName(game));
        PostGameClip(out.clip);
        ScheduleMenuPrompt(CurrentGameMenuPromptClip());
    }

    void HandleMenuOutput(const kid_app::GameMenuOutput& out) {
        PostGameClip(out.clip);
        if (out.finished) {
            menu_prompt_scheduler_.Cancel();
            EndGame(kid_app::GameEndName(game_menu_.End()));
            return;
        }
        if (out.chosen != kid_app::GameChoice::None) {
            menu_prompt_scheduler_.Cancel();
            ESP_LOGI(TAG, "PET_GAME_CHOICE game=%s", kid_app::GameChoiceName(out.chosen));
            const kid_app::Activity* chosen_row = kid_app::FindActivity(out.chosen);
            const bool noisy_in_quiet =
                quiet_hours_.load() &&
                ((chosen_row && chosen_row->needs == kid_app::ActivityNeeds::Mic) ||
                 out.chosen == kid_app::GameChoice::RhythmBand ||
                 kid_app::IsSoundGuessChoice(out.chosen));
            if (noisy_in_quiet) {
                ESP_LOGI(TAG, "PET_GAME_REFUSED reason=quiet game=%s",
                         kid_app::GameChoiceName(out.chosen));
                if (chosen_row && chosen_row->group == kid_app::ActivityGroup::Care)
                    OpenCareMenu(kid_app::ActivityIndexOf(out.chosen));
                else
                    OpenGameMenuOn(out.chosen);
                PostGameClip(kid_app::kGameClipTryAgain);
                return;
            }
            if (chosen_row && chosen_row->needs == kid_app::ActivityNeeds::Mic && !MicEnabledNow()) {
                ESP_LOGI(TAG, "PET_GAME_REFUSED reason=mic_off");
                if (chosen_row->group == kid_app::ActivityGroup::Care)
                    OpenCareMenu(kid_app::ActivityIndexOf(out.chosen));
                else
                    OpenGameMenuOn(out.chosen);
                return;
            }
            const kid_app::PilotCourse course = kid_app::PilotCourseOf(out.chosen);
            if (kid_app::IsThinkingCourseChoice(out.chosen) && game_seed_.load() == 0) {
                OpenThinkingLevelMenu(out.chosen);
                return;
            }
            if (out.chosen == kid_app::GameChoice::Quiz || course != kid_app::PilotCourse::Boot) {
                StartQuiz(course);
            } else if (out.chosen == kid_app::GameChoice::Candle ||
                       out.chosen == kid_app::GameChoice::Clap) {  // V4-08
                StartMicGame(out.chosen == kid_app::GameChoice::Candle
                                 ? kid_app::MicGameKind::Candle
                                 : kid_app::MicGameKind::ClapRhythm);
            } else if (out.chosen == kid_app::GameChoice::Ball ||
                       out.chosen == kid_app::GameChoice::Peekaboo) {
                if (!motion_enabled_.load()) {  // parents switched motion off
                    ESP_LOGI(TAG, "PET_GAME_REFUSED reason=motion_off");
                    OpenGameMenuOn(out.chosen);
                } else {
                    StartMotion(out.chosen == kid_app::GameChoice::Ball
                                    ? kid_app::MotionKind::Ball
                                    : kid_app::MotionKind::Peekaboo);
                }
            } else if (kid_app::GameChoiceIsPlay(out.chosen)) {  // V8 games (play_content.h)
                const kid_app::PlayGame game = kid_app::PlayGameOf(out.chosen);
                const kid_app::Activity* row = kid_app::FindActivity(out.chosen);
                if (row && row->needs == kid_app::ActivityNeeds::Motion && !motion_enabled_.load()) {
                    ESP_LOGI(TAG, "PET_GAME_REFUSED reason=motion_off");
                    OpenGameMenuOn(out.chosen);
                } else {
                    StartPlayGame(game);
                }
            } else if (out.chosen == kid_app::GameChoice::Parrot) {  // V8 sound
                StartSound(SoundKind::Parrot);
            } else if (out.chosen == kid_app::GameChoice::Songs) {
                StartSound(SoundKind::Songs);
            } else if (out.chosen == kid_app::GameChoice::RhythmBand) {  // V9-3B
                StartRhythmBand();
            } else if (kid_app::IsSoundGuessChoice(out.chosen)) {  // V9-3C
                StartSoundGuess(out.chosen);
            } else if (kid_app::IsEnglishChoice(out.chosen)) {  // Categorized English flashcards
                StartEnglishCards(out.chosen);
            } else if (out.chosen == kid_app::GameChoice::ToothBrush) {
                StartSound(SoundKind::Brush);
            } else if (out.chosen == kid_app::GameChoice::HandWash) {
                StartSound(SoundKind::Wash);
            // V8 activity list (activity_list.h): sessions that append a row
            // add their dispatch branch here, before this fallback.
            } else if (CareKindOf(out.chosen) != kid_app::CareKind::None) {  // V8 session 1
                const auto* row = kid_app::FindActivity(out.chosen);
                if (row && row->needs == kid_app::ActivityNeeds::Motion && !motion_enabled_.load()) {
                    ESP_LOGI(TAG, "PET_GAME_REFUSED reason=motion_off");
                    if (row->group == kid_app::ActivityGroup::Care)
                        OpenCareMenu(kid_app::ActivityIndexOf(out.chosen));
                    else
                        OpenGameMenuOn(out.chosen);
                } else {
                    StartCare(CareKindOf(out.chosen));
                }
            } else {
                // A row without a handler in this build: stay in the menu.
                ESP_LOGW(TAG, "PET_GAME_REFUSED reason=no_handler game=%s",
                         kid_app::GameChoiceName(out.chosen));
                OpenGameMenuOn(out.chosen);
            }
            return;
        }
        if (!out.redraw) return;
        if (out.level_changed)  // V9 1A: into a page, or back to the pages
            ESP_LOGI(TAG, "PET_GAME_MENU_LEVEL level=%s page=%s",
                     game_menu_.Level() == kid_app::MenuLevel::Top ? "top" : "games",
                     kid_app::ActivityCategoryName(game_menu_.Category()));
        ESP_LOGI(TAG, "PET_GAME_MENU_SELECT index=%u",
                 static_cast<unsigned>(game_menu_.View().highlight));
        {
            SceneStateLock lock(scene_state_mutex_);
            if (game_active_.load()) PublishGameSceneLocked();
        }
        ScheduleMenuPrompt(CurrentGameMenuPromptClip());
    }

    void LogMotionRound() {
        const auto view = motion_.View();
        motion_round_logged_ = view.round;
        ESP_LOGI(TAG, "PET_MOTION_ROUND n=%u/%u kind=%s ball=%u hole=%u",
                 static_cast<unsigned>(view.round), static_cast<unsigned>(view.rounds),
                 kid_app::MotionKindName(motion_.Kind()), static_cast<unsigned>(view.ball),
                 static_cast<unsigned>(view.hole));
    }

    // pet_input, after the menu choice. Nothing is recorded: the IMU only
    // feeds window means to the pure game logic.
    void StartMotion(kid_app::MotionKind kind) {
        uint32_t seed = game_seed_.exchange(0);
        if (!seed) seed = esp_random();
        kid_app::GameOutput out{};
        if (!motion_.Start(kind, seed, kid_app::MotionGameSession::kDefaultRounds, NowMs(),
                           &out)) {
            ESP_LOGW(TAG, "PET_GAME_START_FAILED src=motion");
            EndGame("start_failed");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_mode_ = GameMode::Motion;
            motion_gesture_.store(0);
            motion_tilt_.store(kind == kid_app::MotionKind::Ball);
            motion_active_.store(true);
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_GAME_START src=motion kind=%s id=%u seed=%u rounds=%u",
                 kid_app::MotionKindName(kind), static_cast<unsigned>(motion_.Result().game_id),
                 static_cast<unsigned>(seed), static_cast<unsigned>(motion_.Result().rounds));
        LogMotionRound();
        PostGameClip(out.clip);
    }

    void LogMotionEvent(const kid_app::GameView& before, const kid_app::GameOutput& out) {
        const auto view = motion_.View();
        if (out.right) {
            if (motion_.Kind() == kid_app::MotionKind::Ball)
                ESP_LOGI(TAG, "PET_MOTION_HOLE n=%u hole=%u correct=%u",
                         static_cast<unsigned>(view.round), static_cast<unsigned>(view.hole),
                         static_cast<unsigned>(motion_.Result().correct));
            else
                ESP_LOGI(TAG, "PET_MOTION_FOUND n=%u correct=%u",
                         static_cast<unsigned>(view.round),
                         static_cast<unsigned>(motion_.Result().correct));
        } else if (view.feedback == kid_app::GameFeedback::TryAgain &&
                   before.feedback != view.feedback) {
            ESP_LOGI(TAG, "PET_MOTION_TOO_SOON n=%u", static_cast<unsigned>(view.round));
        } else if (out.redraw && view.motion == 1) {
            ESP_LOGI(TAG, "PET_MOTION_STEP ball=%u hole=%u", static_cast<unsigned>(view.ball),
                     static_cast<unsigned>(view.hole));
        } else if (out.redraw && view.hidden) {
            ESP_LOGI(TAG, "PET_MOTION_HIDE n=%u", static_cast<unsigned>(view.round));
        }
    }

    void ApplyMotionOutput(const kid_app::GameOutput& out) {
        PostGameClip(out.clip);
        if (out.finished) {
            EndGame(kid_app::GameEndName(motion_.Result().end));
            return;
        }
        if (!out.redraw) return;
        if (motion_.View().round != motion_round_logged_) LogMotionRound();
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) PublishGameSceneLocked();
    }

    // ---- V8 games ----
    void PushPlayWindow(const kid_app::MotionStats::Summary& window) {  // pet_boot_diag
        std::lock_guard<std::mutex> lock(play_window_mutex_);
        if (play_window_count_ < 4) play_windows_[play_window_count_++] = window;
    }

    void DrainPlayWindows() {  // pet_input
        kid_app::MotionStats::Summary windows[4];
        uint8_t count = 0;
        {
            std::lock_guard<std::mutex> lock(play_window_mutex_);
            count = play_window_count_;
            for (uint8_t i = 0; i < count; ++i) windows[i] = play_windows_[i];
            play_window_count_ = 0;
        }
        for (uint8_t i = 0; i < count && game_active_.load(); ++i)
            ApplyPlayOutput(play_.OnWindow(windows[i], NowMs()));
    }

    void ApplyPlayOutput(const kid_app::GameOutput& out) {
        PostGameClip(out.clip);
        if (out.right)
            ESP_LOGI(TAG, "PET_PLAY_RIGHT game=%s correct=%u",
                     kid_app::FindPlayGame(play_.Game())->name,
                     static_cast<unsigned>(play_.Result().correct));
        if (out.finished) {
            if (play_.Result().end == kid_app::GameEnd::Completed && thinking_session_active_) {
                const uint8_t earned = 3;
                thinking_progress_.RecordLevelComplete(play_.Result().game_id, thinking_level_,
                                                       thinking_level_count_, earned);
                SaveThinkingProgress();
                const bool has_next = (thinking_level_ + 1u) < thinking_level_count_;
                quiz_result_.OpenThinking(NowMs(), has_next, earned);
                if (++quiz_result_frame_ == 0) ++quiz_result_frame_;
                quiz_result_voice_pending_ = true;
                {
                    SceneStateLock lock(scene_state_mutex_);
                    game_mode_ = GameMode::QuizResult;
                    PublishGameSceneLocked();
                }
                RecordGameEnd(play_.Result(), "play", "completed");
                return;
            }
            EndGame(kid_app::GameEndName(play_.Result().end));
            return;
        }
        if (!out.redraw) return;
        const kid_app::GameResult& result = play_.Result();
        const uint8_t round = static_cast<uint8_t>(result.played + 1);
        if (round != play_round_logged_) {
            play_round_logged_ = round;
            ESP_LOGI(TAG, "PET_PLAY_ROUND game=%s n=%u/%u",
                     kid_app::FindPlayGame(play_.Game())->name, static_cast<unsigned>(round),
                     static_cast<unsigned>(result.rounds));
        }
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) PublishGameSceneLocked();
    }

    // pet_input, after the menu choice. Card games are a GameSession over a
    // bank (the clock and weather rounds come from the RTC and the SHTC3);
    // the others are PlaySession. Nothing is recorded.
    void StartPlayGame(kid_app::PlayGame game) {
        const kid_app::PlayGameInfo* info = kid_app::FindPlayGame(game);
        if (!info) {
            EndGame("start_failed");
            return;
        }
        const uint8_t stars = GameStarsNow(info->id);
        uint32_t seed = game_seed_.exchange(0);
        if (!seed) seed = esp_random();
        kid_app::GameOutput out{};
        if (kid_app::IsCardGame(game)) {
            const kid_app::StarCardPool selected = kid_app::PlayPoolForStars(game, stars);
            const kid_app::GameRound* pool = selected.pool;
            size_t count = selected.count;
            if (game == kid_app::PlayGame::Clock) {
                const int hour = live_hour_.load();
                count = kid_app::BuildClockPool(hour >= 0, static_cast<uint8_t>(hour < 0 ? 0 : hour),
                                                static_cast<uint8_t>(live_minute_.load()), stars,
                                                live_pool_.data());
                pool = live_pool_.data();
            } else if (game == kid_app::PlayGame::Weather) {
                const int heat = on_battery_.load() ? kid_app::EnvTipPolicy::kBatteryHeatC10
                                                    : kid_app::EnvTipPolicy::kUsbHeatC10;
                count = kid_app::BuildWeatherPool(live_temp_ok_.load(),
                                                  live_temp_c10_.load() - heat, stars,
                                                  live_pool_.data());
                pool = live_pool_.data();
            }
            if (!pool || !game_.Start(pool, count, info->id, seed, selected.rounds, NowMs(), &out)) {
                ESP_LOGW(TAG, "PET_GAME_START_FAILED src=play game=%s", info->name);
                EndGame("start_failed");
                return;
            }
            {
                SceneStateLock lock(scene_state_mutex_);
                quiz_course_ = kid_app::PilotCourse::Builtin;
                active_quiz_id_ = info->id;
                quiz_retry_mask_ = 0;
                quiz_retried_count_ = 0;
                quiz_round_retried_ = false;
                game_mode_ = GameMode::Quiz;
                PublishGameSceneLocked();
            }
            ESP_LOGI(TAG, "PET_GAME_START src=play game=%s id=%u seed=%u rounds=%u", info->name,
                     static_cast<unsigned>(info->id), static_cast<unsigned>(seed),
                     static_cast<unsigned>(game_.Result().rounds));
            LogGameRound();
            PostGameClip(out.clip);
            return;
        }
        if (!play_.Start(game, seed, NowMs(), &out, stars)) {
            ESP_LOGW(TAG, "PET_GAME_START_FAILED src=play game=%s", info->name);
            EndGame("start_failed");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_mode_ = GameMode::Play;
            motion_gesture_.store(0);
            play_round_logged_ = 0;
            {
                std::lock_guard<std::mutex> window_lock(play_window_mutex_);
                play_window_count_ = 0;
            }
            play_tilt_.store(play_.WantsTilt());
            play_shake_.store(play_.WantsShake());
            play_window_.store(play_.WantsWindows());
            motion_active_.store(play_.WantsTilt() || play_.WantsShake() || play_.WantsFace());
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_GAME_START src=play game=%s id=%u seed=%u rounds=%u", info->name,
                 static_cast<unsigned>(info->id), static_cast<unsigned>(seed),
                 static_cast<unsigned>(play_.Result().rounds));
        PostGameClip(out.clip);
    }

    // pet_input, after the menu choice (scene_state_mutex_ released).
    void StartQuiz(kid_app::PilotCourse course) {
        kid_app::GamePackReader* pack = GamePackNow(course);
        if (!pack && course != kid_app::PilotCourse::Boot) {
            EndGame("course_unavailable");
            return;
        }
        const kid_app::GameRound* base_pool = pack ? pack->Rounds() : kid_app::BuiltinGameRounds();
        const size_t base_count = pack ? pack->RoundCount() : kid_app::BuiltinGameRoundCount();
        const uint16_t id = pack ? pack->ContentId() : kid_app::kBuiltinGameId;
        const kid_app::StarCardPool selected =
            kid_app::SelectPoolForStars(base_pool, base_count, GameStarsNow(id));
        uint32_t seed = game_seed_.exchange(0);
        if (!seed) seed = esp_random();
        kid_app::GameOutput out{};
        if (!game_.Start(selected.pool, selected.count, id, seed, selected.rounds, NowMs(),
                         &out)) {
            ESP_LOGW(TAG, "PET_GAME_START_FAILED src=%s", pack ? "pack" : "builtin");
            EndGame("start_failed");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            game_active_.store(true);
            quiz_course_ = course;
            active_quiz_id_ = id;
            quiz_retry_mask_ = 0;
            quiz_retried_count_ = 0;
            quiz_round_retried_ = false;
            game_mode_ = GameMode::Quiz;
            pet_mailbox_.game_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        ESP_LOGI(TAG, "PET_GAME_START src=%s id=%u seed=%u rounds=%u", pack ? "pack" : "builtin",
                 static_cast<unsigned>(id), static_cast<unsigned>(seed),
                 static_cast<unsigned>(game_.Result().rounds));
        LogGameRound();
        PostGameClip(out.clip, course);
    }

    void ApplyGameOutput(const kid_app::GameOutput& out) {
        if (out.finished && game_.Result().end == kid_app::GameEnd::Completed &&
            (kid_app::PilotCourseBit(quiz_course_) || thinking_session_active_)) {
            if (thinking_session_active_) {
                const uint8_t earned = kid_app::ThinkingLessonStars(
                    game_.MainRounds(), game_.FirstTryCorrect(), game_.Result().correct);
                thinking_progress_.RecordLevelComplete(game_.Result().game_id, thinking_level_,
                                                       thinking_level_count_, earned);
                SaveThinkingProgress();
                const bool has_next = (thinking_level_ + 1u) < thinking_level_count_;
                quiz_result_.OpenThinking(NowMs(), has_next, earned);
            } else {
                quiz_result_.Open(NowMs());
            }
            if (++quiz_result_frame_ == 0) ++quiz_result_frame_;
            quiz_result_voice_pending_ = true;
            {
                SceneStateLock lock(scene_state_mutex_);
                game_mode_ = GameMode::QuizResult;
                PublishGameSceneLocked();
            }
            RecordGameEnd(game_.Result(), "quiz", "completed");
            return;
        }
        PostGameClip(out.clip, quiz_course_);
        if (out.finished) {
            EndGame(kid_app::GameEndName(game_.Result().end));
            return;
        }
        if (!out.redraw) return;
        if (game_.View().round != game_round_logged_) LogGameRound();
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) PublishGameSceneLocked();
    }

    void ApplyQuizResult(kid_app::QuizResultAction action) {
        switch (action) {
            case kid_app::QuizResultAction::None:
                break;
            case kid_app::QuizResultAction::Redraw: {
                {
                    SceneStateLock lock(scene_state_mutex_);
                    PublishGameSceneLocked();
                }
                ScheduleMenuPrompt(kid_app::MenuPromptClipForResult(quiz_result_.View().highlight));
                break;
            }
            case kid_app::QuizResultAction::NextLevel:
                menu_prompt_scheduler_.Cancel();
                if (GameStartAllowed() && thinking_session_active_ &&
                    (thinking_level_ + 1u) < thinking_level_count_) {
                    ESP_LOGI(TAG, "PET_QUIZ_RESULT choice=next_level level=%u",
                             static_cast<unsigned>(thinking_level_ + 2u));
                    StartThinkingLevel(thinking_course_, static_cast<uint8_t>(thinking_level_ + 1u));
                } else {
                    OpenGameMenuOn(thinking_course_);
                }
                break;
            case kid_app::QuizResultAction::Replay:
                menu_prompt_scheduler_.Cancel();
                if (GameStartAllowed()) {
                    ESP_LOGI(TAG, "PET_QUIZ_RESULT choice=replay");
                    if (thinking_session_active_) StartThinkingLevel(thinking_course_, thinking_level_);
                    else StartQuiz(quiz_course_);
                } else {
                    EndGame("replay_refused");
                }
                break;
            case kid_app::QuizResultAction::BackToCourses:
                menu_prompt_scheduler_.Cancel();
                thinking_session_active_ = false;
                OpenGameMenuOn(thinking_course_);
                break;
            case kid_app::QuizResultAction::Home:
                EndGame("result_home");
                break;
            case kid_app::QuizResultAction::Timeout:
                EndGame("result_idle");
                break;
        }
    }

    void UpdateQuizResult() {
        const auto action = quiz_result_.Tick(NowMs());
        if (action != kid_app::QuizResultAction::None) {
            ApplyQuizResult(action);
            return;
        }
        if (quiz_result_voice_pending_ && quiz_result_shown_.load() == quiz_result_frame_) {
            quiz_result_voice_pending_ = false;
            PostGameClip(kid_app::kGameClipCompleted, quiz_course_);
        }
    }

    // pet_input: the dial while a game runs. BOOT and PWR keep their own
    // handlers (talking or sleeping ends the game).
    void HandleGameInput(kid_app::InputKind kind) {
        const uint32_t now_ms = NowMs();
        const bool guard_mode = game_mode_ == GameMode::Menu ||
                                game_mode_ == GameMode::ThinkingLevels ||
                                game_mode_ == GameMode::Quiz ||
                                game_mode_ == GameMode::QuizResult;
        if (kind == kid_app::InputKind::DialPress && guard_mode && !mic_session_ &&
            toddler_guard_.ShouldIgnoreShortPress(now_ms)) {
            ESP_LOGI(TAG, "PET_TODDLER_GUARD_DROP mode=%u", static_cast<unsigned>(game_mode_));
            return;
        }
        toddler_guard_.NoteInput(now_ms);
        if (game_mode_ == GameMode::Quiz) {
            HandleQuizInput(kind);
            return;
        }
        kid_app::GameInput input = kid_app::GameInput::Press;
        switch (kind) {
            case kid_app::InputKind::DialUp: input = kid_app::GameInput::Up; break;
            case kid_app::InputKind::DialDown: input = kid_app::GameInput::Down; break;
            case kid_app::InputKind::DialPress: input = kid_app::GameInput::Press; break;
            case kid_app::InputKind::DialLong: input = kid_app::GameInput::Long; break;
            default: return;
        }
        if (game_mode_ == GameMode::Menu) HandleMenuOutput(game_menu_.Input(input, NowMs()));
        else if (game_mode_ == GameMode::ThinkingLevels)
            HandleThinkingLevelOutput(thinking_levels_.Input(input, NowMs()));
        else if (game_mode_ == GameMode::QuizResult) {
            if (input == kid_app::GameInput::Long || quiz_result_shown_.load() == quiz_result_frame_)
                ApplyQuizResult(quiz_result_.Input(input, NowMs()));
        }
        else if (game_mode_ == GameMode::Motion) ApplyMotionOutput(motion_.Input(input, NowMs()));
        else if (game_mode_ == GameMode::Play) ApplyPlayOutput(play_.Input(input, NowMs()));
        else if (game_mode_ == GameMode::Care) ApplyCareOutput(care_.Input(input, NowMs()));
        else if (game_mode_ == GameMode::Sound) HandleSoundInput(input);  // V8 sound
        else if (game_mode_ == GameMode::Rhythm)
            ApplyRhythmOutput(rhythm_band_.Input(input, NowMs()));
        else if (game_mode_ == GameMode::SoundGuess)
            ApplySoundGuessOutput(sound_guess_.Input(input, NowMs()));
        else if (game_mode_ == GameMode::English) {
            StopEnglishFollowCapture(/*free_buf=*/false);
            kid_app::EnglishCardOutput out{};
            {
                std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                out = english_cards_.Input(input, NowMs());
            }
            ApplyEnglishCardsOutput(out);
        }
    }

    void HandleQuizInput(kid_app::InputKind kind) {
        kid_app::GameInput input = kid_app::GameInput::Press;
        switch (kind) {
            case kid_app::InputKind::DialUp: input = kid_app::GameInput::Up; break;
            case kid_app::InputKind::DialDown: input = kid_app::GameInput::Down; break;
            case kid_app::InputKind::DialPress: input = kid_app::GameInput::Press; break;
            case kid_app::InputKind::DialLong: input = kid_app::GameInput::Long; break;
            default: return;
        }
        if (mic_session_) {  // V4-08: the dial only ends these games (long press)
            ApplyMicOutput(mic_game_.Input(input, NowMs()));
            return;
        }
        const auto before = game_.View();
        const auto out = game_.Input(input, NowMs());
        if (input == kid_app::GameInput::Press && out.redraw) {
            static const char* const kFeedback[] = {"none", "right", "try_again", "reveal"};
            ESP_LOGI(TAG, "PET_GAME_ANSWER n=%u pick=%u right=%d feedback=%s correct=%u",
                     static_cast<unsigned>(before.round), static_cast<unsigned>(before.highlight),
                     out.right ? 1 : 0, kFeedback[static_cast<uint8_t>(game_.View().feedback) & 3],
                     static_cast<unsigned>(game_.Result().correct));
            if (active_quiz_id_ >= kid_app::GamePackReader::kMinContentId) {
                if (!out.right && game_.View().feedback == kid_app::GameFeedback::TryAgain) {
                    quiz_round_retried_ = true;
                    quiz_retry_mask_ |=
                        kid_app::PetSaveArchive::CourseBookmark::RoundBit(before.round);
                    SaveArchiveRecordCourseProgress(active_quiz_id_, before.round,
                                                    before.round, /*needed_retry=*/true);
                } else if (out.right) {
                    if (quiz_round_retried_ && quiz_retried_count_ < UINT8_MAX) {
                        ++quiz_retried_count_;
                    }
                    quiz_round_retried_ = false;
                    if (!out.finished) {
                        SaveArchiveRecordCourseProgress(
                            active_quiz_id_, static_cast<uint8_t>(before.round + 1u),
                            before.round, /*needed_retry=*/false);
                    }
                }
            }
        } else if (out.redraw) {
            ESP_LOGI(TAG, "PET_GAME_SELECT index=%u", static_cast<unsigned>(game_.View().highlight));
        }
        ApplyGameOutput(out);
    }

    // pet_input, every loop.
    void UpdateGame(DeviceState state) {
        PostPendingRelief();  // V9 G5
        if (!game_active_.load()) return;
        if (!pet_mode_.load()) {
            EndGame("pet_off");
            return;
        }
        if (state != kDeviceStateIdle) {  // BOOT: TuanTuan listens instead
            EndGame("voice");
            return;
        }
        if (quiet_hours_.load() &&
            (game_mode_ == GameMode::Rhythm || game_mode_ == GameMode::SoundGuess ||
             (game_mode_ == GameMode::Quiz && mic_session_))) {
            EndGame("quiet");
            return;
        }
        switch (game_mode_) {
            case GameMode::Menu:
                HandleMenuOutput(game_menu_.Tick(NowMs()));
                break;
            case GameMode::ThinkingLevels:
                HandleThinkingLevelOutput(thinking_levels_.Tick(NowMs()));
                break;
            case GameMode::Quiz:
                if (mic_session_) UpdateMicGame(state);  // V4-08
                else ApplyGameOutput(game_.Tick(NowMs()));
                break;
            case GameMode::QuizResult:
                UpdateQuizResult();
                break;
            case GameMode::Motion: {
                const uint8_t pending = motion_gesture_.exchange(0);
                if (pending) {
                    const auto gd = action_guide_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs());
                    const auto before = motion_.View();
                    const auto out =
                        motion_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs());
                    LogMotionEvent(before, out);
                    ApplyMotionOutput(out);
                    if (game_active_.load()) ApplyGuideDecision(gd, true);
                }
                if (game_active_.load()) ApplyMotionOutput(motion_.Tick(NowMs()));
                break;
            }
            case GameMode::Play: {  // V8
                const uint8_t pending = motion_gesture_.exchange(0);
                if (pending) {
                    const auto gd = action_guide_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs());
                    ApplyPlayOutput(play_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs()));
                    if (game_active_.load()) ApplyGuideDecision(gd, true);
                }
                DrainPlayWindows();
                if (game_active_.load()) ApplyPlayOutput(play_.Tick(NowMs()));
                break;
            }
            case GameMode::Care: {  // V8: gestures and resting windows, then the clock
                const uint8_t pending = care_gesture_.exchange(0);
                if (pending) {
                    const auto gd = action_guide_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs());
                    ApplyCareOutput(care_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs()));
                    if (game_active_.load()) ApplyGuideDecision(gd, true);
                }
                const uint8_t answer = habit_answer_.exchange(0);  // the habit tick's result
                if (answer) ApplyCareOutput(care_.Confirm(answer == 1, NowMs()));
                const uint8_t window = care_window_.exchange(0);
                if (window && game_active_.load() && game_mode_ == GameMode::Care)
                    ApplyCareOutput(care_.OnWindow(window == 1, NowMs()));
                if (game_active_.load() && game_mode_ == GameMode::Care)
                    ApplyCareOutput(care_.Tick(NowMs()));
                break;
            }
            case GameMode::Sound:
                UpdateSound();  // V8
                break;
            case GameMode::Rhythm: {  // V9-3B
                const uint8_t pending = motion_gesture_.exchange(0);
                if (pending) {
                    const auto gd = action_guide_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs());
                    ApplyRhythmOutput(
                        rhythm_band_.OnGesture(static_cast<kid_app::Gesture>(pending), NowMs()));
                    if (game_active_.load()) ApplyGuideDecision(gd, true);
                }
                if (game_active_.load() && game_mode_ == GameMode::Rhythm)
                    ApplyRhythmOutput(rhythm_band_.Tick(NowMs()));
                break;
            }
            case GameMode::SoundGuess:  // V9-3C
                ApplySoundGuessOutput(sound_guess_.Tick(NowMs()));
                break;
            case GameMode::English: {
                if (eng_follow_recording_.load()) {
                    bool full = false;
                    {
                        std::lock_guard<std::mutex> flock(eng_follow_mutex_);
                        full = eng_follow_samples_ >= kEngFollowMaxSamples;
                    }
                    if (full) HandleEnglishFollowBootEdge(false);
                }
                if (eng_follow_done_.exchange(false)) {
                    kid_app::EnglishCardOutput done_out{};
                    {
                        std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                        done_out = english_cards_.FinishFollowPlayback(NowMs());
                    }
                    ApplyEnglishCardsOutput(done_out);
                }
                kid_app::EnglishCardOutput out{};
                {
                    std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                    english_cards_.SetFollowReadAllowed(
                        eng_follow_buf_ != nullptr && MicEnabledNow() &&
                        !quiet_hours_.load() && !battery_.LowPower());
                    out = english_cards_.Tick(NowMs());
                }
                ApplyEnglishCardsOutput(out);
                break;
            }
            case GameMode::None:
                break;
        }
        // V22 Phase B: 6-second gentle idle nudge for 3-year-olds (10 s for older)
        // inside Menu / ThinkingLevels / Quiz so non-reading toddlers get a warm audio cue.
        if (game_active_.load() && !selftest_seen_.load() && !mic_session_ &&
            (game_mode_ == GameMode::Menu || game_mode_ == GameMode::ThinkingLevels ||
             game_mode_ == GameMode::Quiz)) {
            const bool toddler_mode = IsToddlerModeNow();
            if (toddler_guard_.IdleNudgeDue(NowMs(), toddler_mode)) {
                toddler_guard_.MarkNudgeSent();
                ESP_LOGI(TAG, "PET_TODDLER_IDLE_NUDGE mode=%u toddler=%d",
                         static_cast<unsigned>(game_mode_), toddler_mode ? 1 : 0);
                if (game_mode_ == GameMode::Menu) {
                    const uint16_t clip = CurrentGameMenuPromptClip();
                    if (clip) ScheduleMenuPrompt(clip);
                    else PostGameClip(kid_app::kGameTonePrompt);
                } else {
                    PostGameClip(kid_app::kGameTonePrompt, quiz_course_);
                }
            }
        }
    }

    // pet_input. Back to the pet's own (durable) home picture, as it is now;
    // publish_home=false when the caller shows its own picture right away
    // (sleep, parent menu, morning), so the panel skips a needless refresh.
    void EndGame(const char* reason, bool publish_home = true) {
        if (!game_active_.load()) return;
        DisarmMic();  // V4-08: the microphone is off as soon as a game ends, whatever the reason
        const bool closing_result = game_mode_ == GameMode::QuizResult;
        // Interrupt is a no-op for a game that already finished by itself.
        kid_app::GameResult result{};
        const char* mode = "quiz";
        switch (game_mode_) {
            case GameMode::Menu:
                game_menu_.Interrupt();
                result.end = game_menu_.End();
                mode = "menu";
                break;
            case GameMode::Motion:
                motion_.Interrupt();
                result = motion_.Result();
                mode = kid_app::MotionKindName(motion_.Kind());
                break;
            case GameMode::Play:  // V8
                play_.Interrupt();
                result = play_.Result();
                mode = "play";
                break;
            case GameMode::Care:  // V8: care records its own events (PostCare)
                care_.Interrupt();
                mode = kid_app::CareKindName(care_.Kind());
                break;
            case GameMode::Sound:
                StopSound();  // V8: wipes the parrot recording, stops songs
                mode = "sound";
                break;
            case GameMode::Rhythm:
                StopRhythmSoundAudio();
                rhythm_band_.Interrupt();
                result = rhythm_band_.Result();
                mode = "rhythm_band";
                break;
            case GameMode::SoundGuess:
                StopRhythmSoundAudio();
                CloseSoundGuessPack();
                sound_guess_.Interrupt();
                result = sound_guess_.Result();
                mode = kid_app::SoundGuessCategoryName(sound_guess_.Category());
                break;
            case GameMode::English:
                StopEnglishFollowCapture(/*free_buf=*/true);
                StopRhythmSoundAudio();
                CloseSoundGuessPack();
                {
                    std::lock_guard<std::mutex> lock(rsnd_pack_mutex_);
                    english_cards_.ClosePack();
                    english_cards_.Interrupt();
                }
                result = english_cards_.Result();
                mode = english_cards_.ActiveSlug();
                break;
            case GameMode::ThinkingLevels:
                thinking_levels_.Close();
                mode = "thinking_levels";
                break;
            case GameMode::QuizResult:
                quiz_result_.Close();
                quiz_result_voice_pending_ = false;
                StopPrompt();
                break;
            case GameMode::Quiz:
            case GameMode::None:
                if (mic_session_) {
                    mic_game_.Interrupt();
                    result = mic_game_.Result();
                    mode = "mic";
                } else {
                    game_.Interrupt();
                    result = game_.Result();
                }
                break;
        }
        mic_session_ = false;
        thinking_session_active_ = false;
        pending_guide_clip_ = 0;
        menu_prompt_scheduler_.Cancel();
        {
            SceneStateLock lock(scene_state_mutex_);
            game_active_.store(false);
            game_mode_ = GameMode::None;
            motion_active_.store(false);
            motion_tilt_.store(false);
            play_tilt_.store(false);
            play_shake_.store(false);
            rhythm_shake_.store(false);  // V9-3B
            play_window_.store(false);
            care_motion_.store(false);  // V8
            pet_mailbox_.game_only.store(false);
            if (publish_home && pet_mode_.load() && !sleep_active_.load())
                pet_mailbox_.Publish(WithVoiceFace(UnpackPetScene(last_pet_scene_.load())));
        }
        FinishCareFeed();  // V8: the meal the child chose, also if interrupted
        if (closing_result) {
            ESP_LOGI(TAG, "PET_QUIZ_RESULT exit=%s", reason);
            return;  // the round outcome was recorded when the cards appeared
        }
        RecordGameEnd(result, mode, reason);
    }

    void RecordGameEnd(const kid_app::GameResult& result, const char* mode, const char* reason) {
        // ADR-012: only a finished game with a correct dial answer counts for
        // growth (GAME_COMPLETED, source Device, option = game id), through
        // the ledger like every other memory (RecordMemory). Id and day go
        // back to 0: the atomic Pet worker assigns the next local id and the
        // RTC day.
        kid_app::MemoryEvent memory{};
        const bool growth =
            kid_app::GameCompletedMemoryEvent(result, kid_app::kLocalEventBit, 0, &memory);
        bool posted = false;
        uint16_t relief = 0;
        if (growth) {
            relief = BoredReliefLine();  // V9 G5: read before the game resets boredom
            memory.id = 0;
            posted = RecordMemory(memory);
            if (result.game_id >= kid_app::GamePackReader::kMinContentId) {
                SaveArchiveCompleteCourse(result.game_id, result.rounds, result.correct,
                                          quiz_retried_count_, quiz_retry_mask_);
            } else {
                SaveArchiveNoteGameCompleted(result.game_id);
            }
        }
        if (posted && relief) {  // after the game's own end line, never over it
            pending_relief_ = relief;
            pending_relief_ms_ = NowMs();
        }
        if (growth && GuideActiveAllowed() && !quiet_hours_.load()) {
            RequestHomeAnimation(kid_app::Animation::Feed);
            PostGuideClip((result.game_id & 1u) ? kid_app::kMenuClipPraiseWin1
                                                : kid_app::kMenuClipPraiseWin2,
                          true);
        }
        ESP_LOGI(TAG, "PET_GAME_END mode=%s end=%s reason=%s played=%u/%u correct=%u id=%u "
                 "growth=%d posted=%d",
                 mode, kid_app::GameEndName(result.end), reason, static_cast<unsigned>(result.played),
                 static_cast<unsigned>(result.rounds), static_cast<unsigned>(result.correct),
                 static_cast<unsigned>(result.game_id), growth ? 1 : 0, posted ? 1 : 0);
    }

    // ---- V10 child action guidance & anti-stuck coaching (pet_input only) ----
    static constexpr uint32_t kGuidePromptGapMs = 550;
    kid_app::ActionGuideTracker action_guide_;
    kid_app::MenuPromptScheduler menu_prompt_scheduler_;
    std::atomic<uint32_t> guide_tokens_{0};
    std::atomic<uint32_t> menu_prompt_tokens_{0};
    std::atomic<bool> selftest_guide_enabled_{false};
    std::atomic<bool> home_wish_ready_{false};
    std::atomic<bool> home_wish_pending_trigger_{false};
    uint32_t home_wish_shown_ms_ = 0;
    uint32_t home_wish_last_invite_ms_ = 0;
    bool home_wish_invited_ = false;
    uint32_t home_wish_cycle_ = 0;
    uint16_t pending_guide_clip_ = 0;
    uint32_t pending_guide_ms_ = 0;

    bool GuideActiveAllowed() const {
        return !selftest_seen_.load() || selftest_guide_enabled_.load();
    }

    void ScheduleMenuPrompt(uint16_t clip_id) {
        if (!GuideActiveAllowed() || !clip_id || PromptVolumePct() == 0 ||
            sleep_active_.load() || ParentMenuOpen()) {
            return;
        }
        menu_prompt_scheduler_.OnSelect(clip_id, NowMs());
    }

    void PostMenuPromptClip(uint16_t clip_id) {
        if (!GuideActiveAllowed() || !clip_id || !pet_mode_.load() || napping_.load() ||
            ParentMenuOpen() || sleep_active_.load() || PromptVolumePct() == 0) {
            return;
        }
        kid_app::PromptRequest request{};
        request.menu_prompt = clip_id;
        request.token = menu_prompt_tokens_.fetch_add(1) + 1;
        PostPrompt(request);
    }

    void MaybeTriggerHomeWish(bool is_pickup_or_wake) {
        if (!GuideActiveAllowed() || !pet_mode_.load() || sleep_active_.load() ||
            sleep_flow_.Active() || napping_.load() || ParentMenuOpen() || GameActive() ||
            !kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load())) {
            return;
        }
        const uint32_t now = NowMs();
        const auto look = kid_app::UnpackLook(home_look_.load());
        const auto plan = kid_app::PlanHomeWishInvite(
            look, shelf_.Count() > 0, now, home_wish_last_invite_ms_, home_wish_invited_,
            quiet_hours_.load(), is_pickup_or_wake, home_wish_cycle_);
        if (!plan.active) return;
        {
            SceneStateLock lock(scene_state_mutex_);
            home_menu_.Select(plan.home_slot);
            home_selection_.store(plan.home_slot);
            home_wish_ready_.store(true);
            home_wish_shown_ms_ = now;
            auto scene = WithVoiceFace(UnpackPetScene(last_pet_scene_.load()));
            scene.home_selection = plan.home_slot;
            scene.home_wish_ready = true;
            last_pet_scene_.store(PackPetScene(scene));
            scene.hint = kid_app::InferSceneActionHint(scene, GuideEnvNow());
            pet_mailbox_.Publish(scene);
        }
        ESP_LOGI(TAG, "PET_HOME_WISH slot=%u clip=%u speak=%d",
                 static_cast<unsigned>(plan.home_slot),
                 static_cast<unsigned>(plan.clip_id), plan.speak ? 1 : 0);
        if (plan.speak && plan.clip_id) {
            home_wish_invited_ = true;
            home_wish_last_invite_ms_ = now;
            ++home_wish_cycle_;
            PostGuideClip(plan.clip_id, true);
        }
    }

    kid_app::GuideEnv GuideEnvNow() const {
        const auto care = pet_service_.CareNow();
        kid_app::GuideEnv env{};
        env.quiet_hours = quiet_hours_.load();
        env.motion_enabled = motion_enabled_.load();
        env.mic_enabled = care.MicEnabled();
        const uint8_t raw_age = care.GetAgeBand() != kid_app::ChildAgeBand::Unset
                                    ? static_cast<uint8_t>(care.GetAgeBand())
                                    : parent_care_.age_band;
        if (raw_age >= 1 && raw_age <= kid_app::kChildAgeBandCount) {
            env.age_band = static_cast<kid_app::ChildAgeBand>(raw_age);
        }
        return env;
    }

    bool PromptBusyForGuide(uint32_t now) const {
        if (prompt_queue_ && uxQueueMessagesWaiting(prompt_queue_)) return true;
        if (prompt_playing_.load() || rsnd_playing_.load() || rsnd_pending_.load()) return true;
        const uint32_t done_ms = last_prompt_done_ms_.load();
        return done_ms != 0 && static_cast<uint32_t>(now - done_ms) < kGuidePromptGapMs;
    }

    kid_app::SceneModel ActiveGuideSceneNow() {
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) {
            kid_app::SceneModel scene{};
            if (game_mode_ == GameMode::Care) {
                scene.kind = kid_app::SceneKind::Care;
                scene.care = care_.View();
                return scene;
            }
            scene.kind = kid_app::SceneKind::Game;
            scene.game = game_mode_ == GameMode::Menu       ? game_menu_.View()
                         : game_mode_ == GameMode::ThinkingLevels ? thinking_levels_.View()
                         : game_mode_ == GameMode::QuizResult ? quiz_result_.View()
                         : game_mode_ == GameMode::Motion   ? motion_.View()
                         : game_mode_ == GameMode::Play     ? play_.View()
                         : game_mode_ == GameMode::Sound    ? SoundViewNow()
                         : game_mode_ == GameMode::Rhythm   ? kid_app::RhythmGameView(rhythm_band_.View())
                         : game_mode_ == GameMode::SoundGuess ? sound_guess_.View()
                         : game_mode_ == GameMode::English    ? english_cards_.View()
                         : mic_session_                     ? mic_game_.View()
                                                            : game_.View();
            return scene;
        }
        if (pet_event_mode_.load() == kid_app::PetMode::Story) {
            const auto sp = static_cast<StoryPhase>(story_phase_.load());
            if (sp == StoryPhase::Shelf) return kid_app::ShelfScene(shelf_view_);
            if (book_.Active()) return book_.Scene();
        }
        return UnpackPetScene(last_pet_scene_.load());
    }

    void PostGuideClip(uint16_t clip_id, bool defer_if_busy) {
        if (!clip_id || !GuideActiveAllowed() || !pet_mode_.load() || napping_.load() ||
            ParentMenuOpen() || sleep_active_.load() || quiet_hours_.load()) {
            return;
        }
        const uint32_t now = NowMs();
        if (defer_if_busy && PromptBusyForGuide(now)) {
            pending_guide_clip_ = clip_id;
            pending_guide_ms_ = now;
            return;
        }
        kid_app::PromptRequest request{};
        if (kid_app::IsMenuPromptClipId(clip_id)) request.menu_prompt = clip_id;
        else request.guide = clip_id;
        request.token = guide_tokens_.fetch_add(1) + 1;
        PostPrompt(request);
    }

    void FlushPendingGuideClip() {
        if (!pending_guide_clip_) return;
        const uint32_t now = NowMs();
        if (!GuideActiveAllowed() || !pet_mode_.load() ||
            napping_.load() || ParentMenuOpen() || sleep_active_.load() || quiet_hours_.load()) {
            pending_guide_clip_ = 0;
            return;
        }
        // Keep the pending wish/guide clip alive while boot SD packs are still
        // loading or the preceding prompt is still queued/playing.
        if (!sound_pack_tried_ || prompt_playing_.load() ||
            (prompt_queue_ && uxQueueMessagesWaiting(prompt_queue_) > 0)) {
            pending_guide_ms_ = now;
            return;
        }
        if (now - pending_guide_ms_ > 12000) {
            pending_guide_clip_ = 0;
            return;
        }
        if (!prompt_queue_ || PromptBusyForGuide(now)) return;
        kid_app::PromptRequest request{};
        if (kid_app::IsMenuPromptClipId(pending_guide_clip_))
            request.menu_prompt = pending_guide_clip_;
        else
            request.guide = pending_guide_clip_;
        request.care_next = true;
        request.token = guide_tokens_.fetch_add(1) + 1;
        PostPrompt(request);
        pending_guide_clip_ = 0;
    }

    void PublishGuideEmphasis(kid_app::ActionHint hint, bool emphasis) {
        if (!GuideActiveAllowed() || sleep_active_.load() || ParentMenuOpen()) return;
        const auto env = GuideEnvNow();
        const uint8_t coach_frame = emphasis ? action_guide_.CoachFrame() : 0;
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) {
            kid_app::SceneModel scene{};
            if (game_mode_ == GameMode::Care) {
                scene.kind = kid_app::SceneKind::Care;
                scene.care = care_.View();
            } else {
                scene.kind = kid_app::SceneKind::Game;
                scene.game = game_mode_ == GameMode::Menu       ? game_menu_.View()
                             : game_mode_ == GameMode::ThinkingLevels ? thinking_levels_.View()
                             : game_mode_ == GameMode::QuizResult ? quiz_result_.View()
                             : game_mode_ == GameMode::Motion   ? motion_.View()
                             : game_mode_ == GameMode::Play     ? play_.View()
                             : game_mode_ == GameMode::Sound    ? PublishableSoundView()
                             : game_mode_ == GameMode::Rhythm   ? kid_app::RhythmGameView(rhythm_band_.View())
                             : game_mode_ == GameMode::SoundGuess ? sound_guess_.View()
                             : game_mode_ == GameMode::English    ? english_cards_.View()
                             : mic_session_                     ? mic_game_.View()
                                                                : game_.View();
                if (game_mode_ == GameMode::QuizResult) scene.game.result_frame = quiz_result_frame_;
            }
            scene.hint = (emphasis && hint != kid_app::ActionHint::None)
                             ? hint
                             : kid_app::InferSceneActionHint(scene, env);
            scene.guide_emphasis = emphasis;
            scene.guide_frame = coach_frame;
            pet_mailbox_.Publish(scene);
            return;
        }
        if (pet_event_mode_.load() == kid_app::PetMode::Story &&
            static_cast<StoryPhase>(story_phase_.load()) == StoryPhase::Shelf) {
            auto scene = kid_app::ShelfScene(shelf_view_);
            scene.hint = (emphasis && hint != kid_app::ActionHint::None)
                             ? hint
                             : kid_app::InferSceneActionHint(scene, env);
            scene.guide_emphasis = emphasis;
            scene.guide_frame = coach_frame;
            pet_mailbox_.Publish(scene);
            return;
        }
        if (kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load())) {
            auto scene = WithVoiceFace(UnpackPetScene(last_pet_scene_.load()));
            scene.hint = (emphasis && hint != kid_app::ActionHint::None)
                             ? hint
                             : kid_app::InferSceneActionHint(scene, env);
            scene.guide_emphasis = emphasis;
            scene.guide_frame = coach_frame;
            pet_mailbox_.Publish(scene);
        }
    }

    void ApplyGuideDecision(const kid_app::GuideDecision& d, bool defer_clip) {
        if (!GuideActiveAllowed() || d.reason == kid_app::GuideReason::None) return;
        ESP_LOGI(TAG, "PET_ACTION_GUIDE reason=%s hint=%s clip=%u redraw=%d",
                 kid_app::GuideReasonName(d.reason), kid_app::ActionHintName(d.hint),
                 static_cast<unsigned>(d.clip_id), d.redraw ? 1 : 0);
        if (d.reason == kid_app::GuideReason::CoachFrame)
            ESP_LOGI(TAG, "PET_GUIDE_COACH frame=%u", static_cast<unsigned>(d.frame));
        if (d.clip_id) PostGuideClip(d.clip_id, defer_clip);
        if (d.redraw) PublishGuideEmphasis(d.hint, d.emphasis);
    }

    void ObserveGuideInput(kid_app::InputKind kind) {
        if (!GuideActiveAllowed()) return;
        const uint32_t now = NowMs();
        const auto env = GuideEnvNow();
        ApplyGuideDecision(action_guide_.OnScene(ActiveGuideSceneNow(), now, env), true);
        ApplyGuideDecision(action_guide_.OnInput(kind, now, env), true);
    }

    void UpdateActionGuide(DeviceState state) {
        FlushPendingGuideClip();
        if (!GuideActiveAllowed() || !pet_mode_.load() || sleep_active_.load() ||
            sleep_flow_.Active() || napping_.load() || ParentMenuOpen() ||
            state != kDeviceStateIdle) {
            return;
        }
        const uint32_t now = NowMs();
        const auto env = GuideEnvNow();
        ApplyGuideDecision(action_guide_.OnScene(ActiveGuideSceneNow(), now, env), true);
        ApplyGuideDecision(action_guide_.Tick(now, env), true);
        if (home_wish_ready_.load() && !GameActive() &&
            kid_app::PetInputRouter::IsHomeRail(pet_event_mode_.load()) &&
            static_cast<uint32_t>(now - home_wish_shown_ms_) >=
                kid_app::SelfTestClock::Scaled(kid_app::kHomeWishQuietSettleMs)) {
            home_wish_ready_.store(false);
            SceneStateLock lock(scene_state_mutex_);
            auto scene = WithVoiceFace(UnpackPetScene(last_pet_scene_.load()));
            scene.home_wish_ready = false;
            pet_mailbox_.Publish(scene);
        }
    }

    // ---- V8 care and growth (docs/V8_CARE_AND_GROWTH.md) ----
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
        if (!posted) {
            parent_menu_.RevertCare(parent_care_);
            ESP_LOGW(TAG, "PET_PARENT_SAVE_FAILED item=care");
            return;
        }
        parent_care_ = next;
        parent_menu_.SetOverview(ParentOverviewNow());
        ESP_LOGI(TAG, "PET_PARENT_SAVED item=care habit=%u birthday=%u-%u age=%s mic=%d slot=%u",
                 static_cast<unsigned>(next.habit), static_cast<unsigned>(next.birth_month),
                 static_cast<unsigned>(next.birth_day),
                 kid_app::ChildAgeBandName(static_cast<kid_app::ChildAgeBand>(next.age_band)),
                 next.mic_enabled ? 1 : 0, static_cast<unsigned>(next.save_slot));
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

    // ---- V4-08 microphone games (blow the candles, clap the rhythm back) ----
    // Inside the V4-06 game frame (same scene, same GameActive() guards, same
    // growth memory rule). PRIVACY: the only thing taken from the microphone
    // is one RMS number per 10 ms frame, handed to MicClassifier by the
    // AudioInputTask (SetMicEnvelopeTap, scripts/v4_mic_tap_patch.py); no
    // audio is copied, recorded, stored or sent anywhere. The tap is armed
    // only while a mic game asks for it (MicWanted()), never in a voice
    // session (UpdateGame ends the game; the AudioService also clears the
    // tap when voice processing starts), and it is off as soon as the game
    // ends. A host self-test can inject synthetic loudness instead
    // (`envelope` step): the real tap then stays off.
    kid_app::MicGameSession mic_game_;      // pet_input only
    bool mic_session_ = false;              // pet_input: the running game is a mic game
    bool mic_armed_ = false;                // pet_input: tap/injection on
    std::atomic<uint8_t> mic_force_{0};     // self-test "micgame": 1 candle, 2 clap
    kid_app::MicClassifier mic_classifier_;  // under mic_mutex_
    std::mutex mic_mutex_;
    std::atomic<bool> mic_blow_{false};     // latest decision (audio task writes)
    std::atomic<uint32_t> mic_claps_{0};    // claps since pet_input last looked
    std::atomic<bool> mic_inject_{false};   // self-test drives the "microphone"
    std::atomic<uint8_t> mic_synth_kind_{0};
    std::atomic<uint32_t> mic_synth_start_ms_{0}, mic_synth_until_ms_{0};
    uint32_t mic_synth_clock_ms_ = 0;       // pet_input: next synthetic frame time
    bool mic_heard_blow_ = false;           // pet_input: log edges only
    uint8_t mic_lit_logged_ = 0xFF;
    uint8_t mic_claps_logged_ = 0xFF;

    static void MicSink(void* context, uint16_t rms) {
        static_cast<WaveshareEsp32s3ePaper3inch97*>(context)->OnMicFrame(rms);
    }

    // Audio input task (or pet_input when injecting). One number in, a
    // decision out; the number is not kept.
    void OnMicFrame(uint16_t rms) {
        std::lock_guard<std::mutex> lock(mic_mutex_);
        const kid_app::MicDecision decision = mic_classifier_.Feed(rms);
        mic_blow_.store(decision.blowing);
        if (decision.clap) mic_claps_.fetch_add(1);
    }

    // pet_input, when the Game item starts a game. Real children get the
    // quiz most of the time and a mic game every other round; a script that
    // names a seed (`game <seed>`) keeps the quiz, `micgame` forces a mic game.
    bool PickMicGame(kid_app::MicGameKind* kind) {
        const uint8_t forced = mic_force_.exchange(0);
        if (forced) {
            *kind = forced == 1 ? kid_app::MicGameKind::Candle : kid_app::MicGameKind::ClapRhythm;
            return true;
        }
        return false;  // children pick in the game menu (V4-07); no rotation any more
    }

    void StartMicGame(kid_app::MicGameKind kind) {
        kid_app::GameOutput out{};
        if (!mic_game_.Start(kind, NowMs(), &out)) {
            ESP_LOGW(TAG, "PET_MIC_GAME_START_FAILED kind=%s", kid_app::MicGameKindName(kind));
            EndGame("start_failed");
            return;
        }
        {
            SceneStateLock lock(scene_state_mutex_);
            mic_session_ = true;
            game_mode_ = GameMode::Quiz;  // the quiz dispatch routes mic games too
            game_active_.store(true);
            pet_mailbox_.game_only.store(true);
            {
                SceneStateLock anim_lock(anim_mutex_);
                anim_director_.Reset(NowMs());
            }
            PublishGameSceneLocked();
        }
        mic_lit_logged_ = 0xFF;
        mic_claps_logged_ = 0xFF;
        ESP_LOGI(TAG, "PET_GAME_START src=mic id=%u kind=%s rounds=%u",
                 static_cast<unsigned>(mic_game_.Result().game_id), kid_app::MicGameKindName(kind),
                 static_cast<unsigned>(mic_game_.Result().rounds));
        PostGameClip(out.clip);
    }

    void ArmMic() {
        if (mic_armed_) return;
        mic_armed_ = true;
        {
            std::lock_guard<std::mutex> lock(mic_mutex_);
            mic_classifier_.Reset();  // learns the room again before it decides
        }
        mic_blow_.store(false);
        mic_claps_.store(0);
        mic_heard_blow_ = false;
        mic_synth_clock_ms_ = 0;
        const bool inject = mic_inject_.load();
        if (!inject)
            Application::GetInstance().GetAudioService().SetMicEnvelopeTap(true, &MicSink, this);
        ESP_LOGI(TAG, "PET_MIC_TAP armed=1 src=%s", inject ? "script" : "audio");
    }

    void DisarmMic() {
        if (!mic_armed_) return;
        mic_armed_ = false;
        Application::GetInstance().GetAudioService().SetMicEnvelopeTap(false, nullptr, nullptr);
        mic_blow_.store(false);
        mic_claps_.store(0);
        ESP_LOGI(TAG, "PET_MIC_TAP armed=0");
    }

    // pet_input, every loop while a mic game runs (never in a voice session:
    // UpdateGame has already ended the game then).
    void UpdateMicGame(DeviceState state) {
        const bool want = state == kDeviceStateIdle && mic_game_.MicWanted();
        if (want) ArmMic();
        else DisarmMic();
        const uint32_t now = NowMs();
        if (mic_armed_ && mic_inject_.load()) {
            // Synthetic loudness, one frame per 10 ms of real time.
            if (!mic_synth_clock_ms_ || now - mic_synth_clock_ms_ > 200) mic_synth_clock_ms_ = now;
            const auto kind = static_cast<kid_app::MicSynth>(mic_synth_kind_.load());
            const uint32_t start = mic_synth_start_ms_.load(), until = mic_synth_until_ms_.load();
            while (mic_synth_clock_ms_ + kid_app::MicClassifier::kFrameMs <= now) {
                const bool live = mic_synth_clock_ms_ >= start && mic_synth_clock_ms_ < until;
                OnMicFrame(kid_app::SynthEnvelopeRms(live ? kind : kid_app::MicSynth::Silence,
                                                     live ? mic_synth_clock_ms_ - start : 0));
                mic_synth_clock_ms_ += kid_app::MicClassifier::kFrameMs;
            }
        }
        kid_app::MicDecision decision{};
        const uint32_t claps = mic_claps_.exchange(0);
        if (want) {
            decision.blowing = mic_blow_.load();
            decision.clap = claps > 0;
            if (decision.blowing != mic_heard_blow_) {
                mic_heard_blow_ = decision.blowing;
                if (mic_heard_blow_) ESP_LOGI(TAG, "PET_MIC_HEARD kind=blow");
            }
            if (decision.clap) ESP_LOGI(TAG, "PET_MIC_HEARD kind=clap");
            if (decision.blowing || decision.clap) {
                const auto gd = action_guide_.OnGesture(kid_app::Gesture::Pickup, now);
                if (game_active_.load()) ApplyGuideDecision(gd, true);
            }
        }
        ApplyMicOutput(mic_game_.Tick(now, decision));
    }

    void ApplyMicOutput(const kid_app::GameOutput& out) {
        PostGameClip(out.clip);
        if (out.finished) {
            EndGame(kid_app::GameEndName(mic_game_.Result().end));
            return;
        }
        if (!out.redraw) return;
        const auto view = mic_game_.View();
        if (mic_game_.Kind() == kid_app::MicGameKind::Candle) {
            if (mic_game_.LitCandles() != mic_lit_logged_) {
                mic_lit_logged_ = mic_game_.LitCandles();
                ESP_LOGI(TAG, "PET_MIC_CANDLE lit=%u", static_cast<unsigned>(mic_lit_logged_));
            }
        } else if (mic_game_.ClapsHeard() != mic_claps_logged_ ||
                   view.feedback != kid_app::GameFeedback::None) {
            mic_claps_logged_ = mic_game_.ClapsHeard();
            static const char* const kFeedback[] = {"none", "right", "try_again", "reveal"};
            ESP_LOGI(TAG, "PET_MIC_CLAPS round=%u claps=%u feedback=%s right=%d",
                     static_cast<unsigned>(mic_game_.Round() + 1),
                     static_cast<unsigned>(mic_claps_logged_),
                     kFeedback[static_cast<uint8_t>(view.feedback) & 3], out.right ? 1 : 0);
        }
        SceneStateLock lock(scene_state_mutex_);
        if (game_active_.load()) PublishGameSceneLocked();
    }

    // ---- V9-3BC rhythm band, sound guess & English flashcards ----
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

    // ---- Host-scripted self-test (unattended hardware trials) ----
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


def patch_board(text: str) -> str:
    text = once(text, "#include <stdio.h>",
        '#include <stdio.h>\n#include <atomic>\n'
        '#include "kid_app/freertos_atomic_pet_service.h"\n'
        '#include "kid_app/ledger_persist_policy.h"\n'
        '#include "kid_app/freertos_pet_scene_mailbox.h"\n'
        '#include "kid_app/freertos_pet_display_worker.h"\n'
        '#include "kid_app/pet_scene_presenter.h"\n'
        '#include "kid_app/pet_local_event_id.h"\n'
        '#include "kid_app/pet_input_router.h"\n'
        '#include "kid_app/input_hub.h"\n'
        '#include "kid_app/home_menu.h"\n'
        '#include "kid_app/refresh_planner.h"\n'
        '#include "kid_app/pet_animation.h"\n'
        '#include "kid_app/voice_face.h"\n'
        '#include "kid_app/voice_command.h"\n'
        '#include "kid_app/selftest_script.h"\n'
        '#include "kid_app/selftest_clock.h"\n'
        '#include "kid_app/sleep_flow.h"\n'
        '#include "kid_app/prompt_scheduler.h"\n'
        '#include "kid_app/prompt_clips.h"\n'
        '#include "kid_app/sound_bank.h"\n'
        '#include "kid_app/game_rules.h"\n'
        '#include "kid_app/pet_phrases.h"\n'
        '#include "kid_app/memory_phrases.h"\n'
        '#include "kid_app/status_bar.h"\n'
        '#include <wifi_manager.h>\n'
        '#include <esp_wifi.h>\n'
        '#include "assets/lang_config.h"\n'
        '#include "esp_attr.h"\n'
        '#include "esp_system.h"\n'
        '// Alarm-wake note: kept across chip resets (e.g. the USB-JTAG reset\n'
        '// when a host reopens the port right after an alarm power-on), lost\n'
        '// on power loss. See NoteAlarmWake().\n'
        'RTC_NOINIT_ATTR static uint32_t g_pet_alarm_wake_magic;\n'
        'RTC_NOINIT_ATTR static uint32_t g_pet_alarm_wake_epoch;\n'
        '#include "esp_ota_ops.h"\n'
        '#include "esp_partition.h"\n'
        '#include <esp_heap_caps.h>\n'
        '#include <new>\n'
        '#include "kid_app/rtc_clock.h"\n'
        '#include "kid_app/motion_stats.h"\n'
        '#include "kid_app/gesture_detector.h"\n'
        '#include "kid_app/rhythm_scheduler.h"\n'
        '#include "kid_app/power_manager.h"\n'
        '#include "kid_app/wake_guard.h"\n'
        '#include "kid_app/battery_policy.h"\n'
        '#include "kid_app/env_tips.h"\n'
        '#include "kid_app/parent_menu.h"\n'
        '#include "kid_app/parent_requests.h"\n'
        '#include "kid_app/freertos_server_sync_worker.h"\n'
        '#include "esp_app_desc.h"\n'
        '#include "kid_app/mini_game.h"\n'
        '#include "kid_app/mic_game.h"\n'
        '#include "kid_app/mic_envelope.h"\n'
        '#include "kid_app/game_pack_reader.h"\n'
        '#include "kid_app/game_course_loader.h"\n'
        '#include "kid_app/motion_game.h"\n'
        '#include "kid_app/quiz_result_menu.h"\n'
        '#include "kid_app/play_game.h"\n'
        '#include "kid_app/thinking_course.h"\n'
        '#include "kid_app/toddler_guard.h"\n'
        '#include "kid_app/play_content.h"\n'
        '#include "kid_app/activity_list.h"\n'
        '#include "kid_app/activity_recommend.h"\n'
        '#include "kid_app/action_guide.h"\n'
        '#include "kid_app/care_session.h"\n'
        '#include "kid_app/growth_stage.h"\n'
        '#include "kid_app/care_calendar.h"\n'
        '#include "kid_app/care_phrases.h"\n'
        '#include "kid_app/memory_store.h"\n'
        '#include "esp_random.h"\n'
        '#include <mutex>\n'
        '#include <ctime>\n'
        '#include <esp_timer.h>\n'
        '#include <freertos/queue.h>\n'
        '#include <freertos/idf_additions.h>\n'
        '#include "kid_app/waveshare_story_sd.h"\n'
        '#include "kid_app/sd_update.h"\n'
        '#include "kid_app/freertos_story_pcm_worker.h"\n'
        '#include "kid_app/book_reader.h"\n'
        '#include "kid_app/book_shelf.h"\n'
        '#include "kid_app/memory_store.h"\n'
        '#include "kid_app/sound_view.h"\n'
        '#include "kid_app/parrot_session.h"\n'
        '#include "kid_app/song_player.h"\n'
        '#include "kid_app/routine_timer.h"\n'
        '#include "kid_app/freertos_song_worker.h"\n'
        '#include "kid_app/rhythm_game.h"\n'
        '#include "kid_app/sound_guess.h"\n'
        '#include "kid_app/english_cards.h"\n'
        '#include "kid_app/save_archive.h"\n'
        '#include "kid_app/nvs_save_archive_store.h"\n'
        '#include "esp_heap_caps.h"\n'
        '#include <dirent.h>\n'
        '#include <cstring>',
        "board headers")
    text = once(text, "    void InitializeButtons() {",
                BOARD_WORKER.rstrip() + "\n\n    void InitializeButtons() {",
                "board pet worker")
    text = once(text, "            app.ToggleChatState();",
        """            if (epd_bench_active_.load()) return;
            if (DialPressHeld()) return;  // BOOT + dial = parent combo
            if (ParentMenuOpen()) return;  // V3-06: BOOT does nothing in the parent menu
            if (eng_follow_armed_.load() || eng_follow_recording_.load()) return;
            if (pet_mode_.load()) {
                // V6-01: on the pet home screen BOOT talks to XiaoZhi (press
                // to start, press again to stop); TuanTuan listens, thinks
                // and speaks along (UpdateVoiceFace). Not while going to
                // sleep or in quiet time; the reader keeps BOOT = next page.
                const auto pet_mode = pet_event_mode_.load();
                if (kid_app::PetInputRouter::IsHomeRail(pet_mode)) {
                    if (!sleep_active_.load()) app.ToggleChatState();
                    return;
                }
                const auto decision = kid_app::PetInputRouter::Decide(
                    pet_mode, kid_app::PetClick::Single);
                if (decision.valid && !pet_service_.PostLocal(decision.action))
                    ESP_LOGW(TAG, "PET_INPUT_REJECTED");
                return;
            }
            app.ToggleChatState();""", "board click hook")
    text = once(text, "        pwr_button_.OnClick([this]() {",
        """        boot_button_.OnLongPress([this]() {
            if (eng_follow_armed_.load() || eng_follow_recording_.load()) return;
            if (!DialPressHeld()) RequestPetModeToggle();
        });

        // Offline story controls: single advances a page, double starts or
        // exits the reader; triple feeds only on the Pet home screen.
        // Long BOOT still toggles Pet mode. All effects pass through NVS.
        boot_button_.OnDoubleClick([this]() {
            if (!pet_mode_.load() || DialPressHeld() || ParentMenuOpen()) return;
            if (GameActive()) return;  // V4-06: no story or feeding mid-game
            const auto decision = kid_app::PetInputRouter::Decide(
                pet_event_mode_.load(), kid_app::PetClick::Double);
            if (decision.valid && !pet_service_.PostLocal(decision.action))
                ESP_LOGW(TAG, "PET_INPUT_REJECTED");
        });
        boot_button_.OnMultipleClick([this]() {
            if (!pet_mode_.load() || DialPressHeld() || ParentMenuOpen()) return;
            if (GameActive()) return;  // V4-06
            const auto decision = kid_app::PetInputRouter::Decide(
                pet_event_mode_.load(), kid_app::PetClick::Triple);
            if (decision.valid && !pet_service_.PostLocal(decision.action))
                ESP_LOGW(TAG, "PET_INPUT_REJECTED");
        }, 3);

        StartPetInput();

        pwr_button_.OnClick([this]() {
            if (epd_bench_active_.load()) return;
            if (pet_mode_.load()) {
                // ADR-009: in Pet mode PWR never powers off directly; the
                // same press reaches InputHub as SleepRequest (sleep flow).
                ESP_LOGI(TAG, "PET_PWR_CLICK_PET_MODE");
                return;
            }""", "board extra click hooks")
    text = once(text, "    void InitializeButtons() {",
        """    void InitializeButtons() {
        // Distinct Pet app identity at board setup; the upstream official
        // OTA0 firmware never emits this marker. Logging does not enable Pet.
        ESP_LOGI(TAG, "PET_FIRMWARE_BOOT_MARKER phase=board_init");
        // If the timed power-on test woke us, the PCF85063 keeps INT low
        // until AF/AIE are cleared; on the PMIC power-on pin that would read
        // as a long PWR press, so clear it before anything else.
        ClearRtcAlarm();
        // Wake word acceptance: PSRAM headroom was only ever estimated. Log the
        // free / lowest-ever-free / largest block after the audio engine is up
        // (AfeAudioEngine "After AFE create" appears at ~21 s) and again later.
        // Read-only heap queries; the task ends itself (PSRAM stack saves internal SRAM at boot).
        xTaskCreateWithCaps(
            [](void*) {
                for (const uint32_t wait_ms : {30000u, 90000u}) {
                    vTaskDelay(pdMS_TO_TICKS(wait_ms));
                    ESP_LOGI(TAG, "PET_PSRAM_STATS free=%u min_free=%u largest=%u total=%u",
                             static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)),
                             static_cast<unsigned>(heap_caps_get_minimum_free_size(MALLOC_CAP_SPIRAM)),
                             static_cast<unsigned>(heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM)),
                             static_cast<unsigned>(heap_caps_get_total_size(MALLOC_CAP_SPIRAM)));
                }
                vTaskDeleteWithCaps(nullptr);
            }, "pet_psram_stats", 3072, nullptr, 1, nullptr,
            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        // A single short-lived low-priority task repeats the marker after
        // serial monitoring can attach following esptool hard_reset.
        // No NVS, networking, GPIO, audio or EPD changes.
        // No NVS, networking, audio or EPD changes; I2C reads only.
        xTaskCreateWithCaps(
            [](void*) {
                vTaskDelay(pdMS_TO_TICKS(5000));
                ESP_LOGI(TAG, "PET_FIRMWARE_BOOT_MARKER phase=delay5s");
                vTaskDelay(pdMS_TO_TICKS(7000));
                ESP_LOGI(TAG, "PET_FIRMWARE_BOOT_MARKER phase=delay12s");
                vTaskDeleteWithCaps(nullptr);
            }, "pet_boot_mark", 2048, nullptr, 1, nullptr,
            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        const BaseType_t pet_diag_started = xTaskCreate(
            [](void* context) {
                auto* self = static_cast<WaveshareEsp32s3ePaper3inch97*>(context);
                const bool fast_boot = !self->BootHasSelfTestScript() &&
                                       self->woke_by_alarm_.load() != 1;
                vTaskDelay(pdMS_TO_TICKS(fast_boot ? 300 : 12050));
                self->RunHardwareDiag();
                self->LoadParentSettings();  // V3-06, before any rhythm use
                self->StartSelfTestTask();
                self->RunDiagLoop();  // never returns
                vTaskDelete(nullptr);
            }, "pet_boot_diag", 6144, this, 1, nullptr);
        if (pet_diag_started != pdPASS)
            ESP_LOGW(TAG, "PET_BOOT_DIAG_TASK_FAILED");""",
        "board Pet boot diagnostic")
    if "    void InitializeEpdDisplay() {" in text:
        text = once(
            text,
            "                                        DISPLAY_MIRROR_Y, DISPLAY_SWAP_XY, epd_spi_data);\n    }",
            "                                        DISPLAY_MIRROR_Y, DISPLAY_SWAP_XY, epd_spi_data);\n"
            "        if (!BootHasSelfTestScript()) display_->HoldPetPreviewForBoot();\n"
            "    }",
            "board boot pet display hold",
        )
    if "        static Es8311AudioCodec audio_codec(\n" in text:
        text = once(
            text,
            "        static Es8311AudioCodec audio_codec(\n"
            "            i2c_bus_, I2C_NUM_0, AUDIO_INPUT_SAMPLE_RATE, AUDIO_OUTPUT_SAMPLE_RATE,\n"
            "            AUDIO_I2S_GPIO_MCLK, AUDIO_I2S_GPIO_BCLK, AUDIO_I2S_GPIO_WS, AUDIO_I2S_GPIO_DOUT,\n"
            "            AUDIO_I2S_GPIO_DIN, AUDIO_CODEC_PA_PIN, AUDIO_CODEC_ES8311_ADDR);\n"
            "        return &audio_codec;",
            "        static SoftRefEs8311AudioCodec audio_codec(\n"
            "            i2c_bus_, I2C_NUM_0, AUDIO_INPUT_SAMPLE_RATE, AUDIO_OUTPUT_SAMPLE_RATE,\n"
            "            AUDIO_I2S_GPIO_MCLK, AUDIO_I2S_GPIO_BCLK, AUDIO_I2S_GPIO_WS, AUDIO_I2S_GPIO_DOUT,\n"
            "            AUDIO_I2S_GPIO_DIN, AUDIO_CODEC_PA_PIN, AUDIO_CODEC_ES8311_ADDR);\n"
            "        static bool soft_ref_ready = false;\n"
            "        if (!soft_ref_ready) {\n"
            "            audio_codec.InitSoftRef(i2c_bus_);\n"
            "            soft_ref_ready = true;\n"
            "        }\n"
            "        return &audio_codec;",
            "board software AEC reference codec",
        )
    if "    virtual bool GetBatteryLevel(int& level, bool& charging, bool& discharging) override {" in text:
        text = once(
            text,
            "    virtual bool GetBatteryLevel(int& level, bool& charging, bool& discharging) override {\n"
            "        static bool last_discharging = false;\n"
            "        charging = pmic_->IsCharging();\n"
            "        discharging = pmic_->IsDischarging();",
            "    virtual bool GetBatteryLevel(int& level, bool& charging, bool& discharging) override {\n"
            "        static bool last_discharging = false;\n"
            "        const uint32_t cached = battery_sample_.load();\n"
            "        if (cached) {\n"
            "            const auto r = kid_app::UnpackBatteryReading(cached);\n"
            "            if (r.pct >= 0) {\n"
            "                level = r.pct;\n"
            "                charging = r.charging;\n"
            "                discharging = r.on_battery;\n"
            "                if (discharging != last_discharging) {\n"
            "                    power_save_timer_->SetEnabled(discharging);\n"
            "                    last_discharging = discharging;\n"
            "                }\n"
            "                return true;\n"
            "            }\n"
            "        }\n"
            "        std::lock_guard<std::mutex> i2c_lock(i2c_board_mutex_);\n"
            "        charging = pmic_->IsCharging();\n"
            "        discharging = pmic_->IsDischarging();",
            "board i2c-safe GetBatteryLevel",
        )
    return text


def patch_power_save_timer(text: str) -> str:
    """V3-03: in Pet mode PowerManager owns power-off (sleeping picture and
    the RTC alarm for the next wake); XiaoZhi's 300 s timer only restarts.

    V9 (voice baseline U1): the sleep step is switched off too
    (seconds_to_sleep -1). Upstream's sleep step stops wake word detection and
    the audio input and enables light sleep whenever cpu_max_freq is not -1;
    this board passes -1 today so the step is inert, and this keeps it that
    way. The 300 s shutdown (taken over above) is unchanged."""
    text = once(text, "new PowerSaveTimer(-1, 100, 300);",
                "new PowerSaveTimer(-1, -1, 300);  // no sleep step: AFE stays on",
                "board PowerSaveTimer no sleep step")
    return once(text, "        power_save_timer_->OnShutdownRequest([this]() {\n",
        "        power_save_timer_->OnShutdownRequest([this]() {\n"
        "            if (epd_bench_active_.load() || pet_mode_.load()) {\n"
        "                power_save_timer_->WakeUp();\n"
        "                return;\n"
        "            }\n",
        "board PowerSaveTimer takeover")


# Story / sound / game packs are named like "forest_friends.kpb". ESP-IDF's
# default FatFs has no long file names (8.3 only), so fopen() of any such
# pack failed on the board ("Approved story .kpb absent") while the reader
# placeholder hid it. Same setting as Waveshare's own SD example.
SD_LONG_FILENAMES = ("CONFIG_FATFS_LFN_HEAP=y", "CONFIG_FATFS_MAX_LFN=255")
USB_UPDATE_CONSOLE = "CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y"
# V22 Phase A: use common public root CA bundle (~25 KiB vs 67 KiB full bundle)
# to reclaim ~40 KiB of ota_1 Flash while keeping Let's Encrypt, DigiCert, Google, etc.
MBEDTLS_CERT_BUNDLE_CMN = (
    "CONFIG_MBEDTLS_CERTIFICATE_BUNDLE_DEFAULT_FULL=n",
    "CONFIG_MBEDTLS_CERTIFICATE_BUNDLE_DEFAULT_CMN=y",
)

# Build-time default OTA URL: our self-hosted pet server (CT 108). A runtime
# value saved in NVS (Wi-Fi config portal, advanced options) still overrides it.
PET_OTA_URL = 'CONFIG_OTA_URL="http://192.168.1.110:8780/xiaozhi/ota/"'

# Build-time default PetLearning server origin (https only; the firmware refuses
# plain http). NVS kid_srv/origin still overrides it when set.
PET_SERVER_ORIGIN = 'CONFIG_KID_PET_SERVER_ORIGIN="https://pet.birdshao.cn:8443"'


# Build-time wake word. "tuantuan" = MultiNet custom wake word "你好团团" (default);
# "xiaozhi" = upstream default (WakeNet9 "你好小智", nothing overridden). Switch back
# with PET_WAKE_WORD=xiaozhi, `p1_integrate.py --wake-word xiaozhi`, or by changing
# WAKE_WORD_DEFAULT. The two detectors are mutually exclusive upstream
# (afe_audio_engine.cc picks MultiNet when srmodels holds one, else WakeNet).
WAKE_WORD_ENV = "PET_WAKE_WORD"
WAKE_WORD_DEFAULT = "tuantuan"
WAKE_WORD_PINYIN = "ni hao tuan tuan"
WAKE_WORD_DISPLAY = "你好团团"
WAKE_WORD_THRESHOLD = 20  # 1-99, smaller = more sensitive (and more false wakes)
WAKE_WORD_PROFILES = {
    "tuantuan": (
        "CONFIG_USE_AFE_WAKE_WORD=n",
        "CONFIG_USE_CUSTOM_WAKE_WORD=y",
        # Upstream sdkconfig.defaults.esp32s3 enables this WakeNet model; keep it
        # out of srmodels.bin so only MultiNet is packed.
        "CONFIG_SR_WN_WN9_NIHAOXIAOZHI_TTS=n",
        "CONFIG_SR_MN_CN_MULTINET7_QUANT=y",
        f'CONFIG_CUSTOM_WAKE_WORD="{WAKE_WORD_PINYIN}"',
        f'CONFIG_CUSTOM_WAKE_WORD_DISPLAY="{WAKE_WORD_DISPLAY}"',
        f"CONFIG_CUSTOM_WAKE_WORD_THRESHOLD={WAKE_WORD_THRESHOLD}",
    ),
    "xiaozhi": (),
}


def resolve_wake_word(choice: "str | None" = None) -> str:
    """Explicit argument, else $PET_WAKE_WORD, else WAKE_WORD_DEFAULT."""
    name = (choice or os.environ.get(WAKE_WORD_ENV) or WAKE_WORD_DEFAULT).strip().lower()
    if name not in WAKE_WORD_PROFILES:
        raise RuntimeError(f"Unknown wake word {name!r}; choose one of {sorted(WAKE_WORD_PROFILES)}")
    return name


EPD_WINDOW_ENV = "PET_EPD_WINDOW"


def resolve_epd_window(choice: "bool | None" = None) -> bool:
    if choice is not None:
        return bool(choice)
    raw = (os.environ.get(EPD_WINDOW_ENV) or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def patch_board_config(text: str, wake_word: "str | None" = None,
                       epd_window: "bool | None" = None) -> str:
    """Append the Pet SD, OTA URL, wake word and optional EPD window settings (config.json)."""
    config = json.loads(text)
    builds = config.get("builds") or []
    if len(builds) != 1:
        raise RuntimeError(f"Expected one board build in config.json, found {len(builds)}")
    append = builds[0].setdefault("sdkconfig_append", [])
    extra = ("CONFIG_KID_PET_EPD_WINDOW=y",) if resolve_epd_window(epd_window) else ()
    for line in (*SD_LONG_FILENAMES, USB_UPDATE_CONSOLE, *MBEDTLS_CERT_BUNDLE_CMN,
                 PET_OTA_URL, PET_SERVER_ORIGIN,
                 *WAKE_WORD_PROFILES[resolve_wake_word(wake_word)], *extra):
        key = line.split("=", 1)[0]
        if any(item.split("=", 1)[0] == key for item in append):
            raise RuntimeError(f"Upstream board config already sets {key}")
        append.append(line)
    return json.dumps(config, indent=4, ensure_ascii=False) + "\n"


def compress_staged_prompt_wavs(prompts_dir: Path) -> tuple[int, int]:
    """Transcode staged embedded prompt_*.wav files to 4-bit IMA-ADPCM WAV (~75% smaller)."""
    from tools.make_prompt_audio import ITEMS, compress_wav_file

    before_total = 0
    after_total = 0
    for item in ITEMS:
        wav_path = prompts_dir / f"prompt_{item}.wav"
        if wav_path.exists():
            before, after = compress_wav_file(wav_path)
            before_total += before
            after_total += after
    return before_total, after_total


def run(source: Path, wake_word: "str | None" = None) -> None:
    git_head = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if git_head != MANIFEST["firmware"]["commit"]:
        raise RuntimeError(f"Wrong firmware commit: {git_head}")
    dest = source / "components" / "kid_app"
    if dest.exists():
        raise RuntimeError(f"Target component already exists: {dest}")

    # Import the pinned audio queue patch from this repository, not upstream.
    sys.path.insert(0, str(ROOT))
    from scripts.p4_audio_queue_patch import (
        patch_audio_h, patch_audio_cc, patch_application_cc, patch_afe_engine_cc,
    )
    from scripts import v4_mic_tap_patch  # V4-08: loudness-only microphone tap
    from scripts import v8_mic_frame_tap_patch  # V8 parrot: raw frames, RAM-only buffer

    cmake = source / "main/CMakeLists.txt"
    header = source / BOARD_REL / "custom_lcd_display.h"
    impl = source / BOARD_REL / "custom_lcd_display.cc"
    board = source / BOARD_REL / "waveshare-s3-epaper-3.97.cc"
    board_config = source / BOARD_REL / "config.json"
    audio_h = source / "main/audio/audio_service.h"
    audio_cc = source / "main/audio/audio_service.cc"
    afe_engine_cc = source / "main/audio/engines/afe_audio_engine.cc"
    application_cc = source / "main/application.cc"
    # Calculate all changes before writing anything so an anchor mismatch
    # cannot leave half a patched source tree.
    patches = {
        cmake: patch_main_cmake(cmake.read_text(encoding="utf-8")),
        header: patch_display_voice_h(patch_display_h(patch_display_transport_h(
            header.read_text(encoding="utf-8")))),
        impl: patch_display_cc(patch_display_transport_cc(impl.read_text(encoding="utf-8"))),
        board: patch_power_save_timer(patch_board(board.read_text(encoding="utf-8"))),
        board_config: patch_board_config(board_config.read_text(encoding="utf-8"), wake_word),
        audio_h: v8_mic_frame_tap_patch.patch_audio_h(v4_mic_tap_patch.patch_audio_h(
            patch_audio_h(audio_h.read_text(encoding="utf-8")))),
        audio_cc: v8_mic_frame_tap_patch.patch_audio_cc(v4_mic_tap_patch.patch_audio_cc(
            patch_audio_cc(audio_cc.read_text(encoding="utf-8")))),
        afe_engine_cc: patch_afe_engine_cc(afe_engine_cc.read_text(encoding="utf-8")),
        application_cc: patch_application_cc(application_cc.read_text(encoding="utf-8")),
    }
    src = ROOT / "firmware/components/kid_app"
    if not (src / "CMakeLists.txt").exists():
        raise RuntimeError("Missing kid_app CMakeLists.txt")
    shutil.copytree(src, dest)
    compress_staged_prompt_wavs(dest / "assets/prompts")
    for path, content in patches.items():
        path.write_text(content, encoding="utf-8")
    print("P1 integration completed in disposable upstream checkout")
    for path in patches:
        print("Patched: " + str(path.relative_to(source)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--wake-word", choices=sorted(WAKE_WORD_PROFILES),
                   help=f"default: ${WAKE_WORD_ENV} or {WAKE_WORD_DEFAULT}")
    args = p.parse_args()
    try:
        run(args.source.resolve(), args.wake_word)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as e:
        print(f"P1 integration rejected: {e}", file=sys.stderr)
        sys.exit(1)
