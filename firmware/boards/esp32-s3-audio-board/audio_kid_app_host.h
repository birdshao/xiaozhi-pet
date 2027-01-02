#ifndef __AUDIO_KID_APP_HOST_H__
#define __AUDIO_KID_APP_HOST_H__

#include <atomic>
#include <cstdint>
#include <cstring>
#include <functional>
#include <string>

#include "elan_touch_math.h"

#include <esp_heap_caps.h>

#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>
#include <freertos/task.h>

#include "kid_app/book_reader.h"
#include "kid_app/book_shelf.h"
#include "kid_app/care_session.h"
#include "kid_app/english_cards.h"
#include "kid_app/freertos_atomic_pet_service.h"
#include "kid_app/freertos_server_sync_worker.h"
#include "kid_app/freertos_story_pcm_worker.h"
#include "kid_app/home_menu.h"
#include "kid_app/mini_game.h"
#include "kid_app/motion_game.h"
#include "kid_app/parent_menu.h"
#include "kid_app/pet_scene_presenter.h"
#include "kid_app/play_game.h"
#include "kid_app/scene_model.h"
#include "kid_app/story_pack_file_port.h"
#include "kid_app/story_pack_reader.h"
#include "kid_app/voice_command.h"

class Ed057tc2Display;

// Self-contained kid_app host for Waveshare ESP32-S3-AUDIO-Board (5.65" ED057TC2).
// Keeps components/kid_app and esp32-s3-epaper-3.97 untouched.
class AudioKidAppHost {
public:
    explicit AudioKidAppHost(Ed057tc2Display* display);
    ~AudioKidAppHost();

    void Start();

    // 3-button navigation (Decision 5)
    void OnKeyNext();
    void OnKeyConfirm();
    // Returns true if handled internally (sub-scene returned), false if caller should toggle chat on Home.
    bool OnKeyBack();

    // 8P capacitive touch interaction & zero-flicker Inkpad controls
    void OnTouchEvent(const elan_touch::TouchEvent& ev);
    void OpenInkpad();
    void ExitInkpad();
    void SetTouchCalibrationHandler(std::function<void()> cb) { touch_calib_cb_ = std::move(cb); }
    void SetInkpadAiPraiseHandler(std::function<void()> cb) { inkpad_praise_cb_ = std::move(cb); }
    void SetQuickPhotoHandler(std::function<void()> cb) { quick_photo_cb_ = std::move(cb); }
    void SetTreasureHuntHandler(std::function<void()> cb) { treasure_hunt_cb_ = std::move(cb); }
    void SetDailyPlanHandler(std::function<void()> cb) { daily_plan_cb_ = std::move(cb); }
    void SetOtaCheckHandler(std::function<void()> cb) { ota_check_cb_ = std::move(cb); }

    // Voice / MCP command entry (registers self.pet.request covering all 96 actions)
    void RegisterMcpTools();
    const char* ExecuteVoiceAction(const char* action_name);

    // V30.1 / V32 Unified Hub: TV companion / wireless remote & bi-directional cast
    bool IsTvRemoteActive() const { return tv_foreground_.load(); }
    void SendRemoteKey(const char* key);
    void SendCastToTv(const char* target, const char* book_id = "", const char* title = "");

    bool InSubScene() const { return active_scene_.load() != kid_app::SceneKind::Home; }
    bool SdMounted() const { return sd_mounted_.load(); }
    void RefreshClockAndBattery();

private:
    enum class SubMode : uint8_t {
        Home, Shelf, Reader, GameMenu, GamePlay, PlayMini, EnglishCards, Care, Parent, Link, Sleep
    };

    static void InitTaskEntry(void* arg);
    static void TickTaskEntry(void* arg);
    static void HubSseTaskEntry(void* arg);
    static void RemoteSenderTaskEntry(void* arg);
    static void OnPetCommitted(const kid_app::PetEvent&, kid_app::CommitResult,
                               const kid_app::PetEffects&, const kid_app::PetSnapshot& snap,
                               void* ctx);
    static void OnPetOutbound(const kid_app::PetDeviceBridge::Record&, void* ctx);
    static void OnPetCare(const kid_app::CareEvent&, kid_app::CommitResult,
                          uint32_t new_stickers, void* ctx);
    static uint32_t DayProvider(void* ctx);
    static uint32_t MinuteProvider(void* ctx);
    static bool HookOnline(void* ctx);
    static uint32_t HookLocalDay(void* ctx);
    static void HookBattery(void* ctx, uint8_t* pct, bool* charging);
    static bool StoryAudioBegin(uint64_t token, void* ctx);
    static bool StoryAudioPush(uint64_t token, const int16_t* samples, size_t count, void* ctx);
    static void StoryAudioCancel(void* ctx);

    void InitRuntime();
    void TickLoop();
    void HubSseLoop();
    void RemoteSenderLoop();
    void StartHubTasks();
    void CacheHubCredentialsFromNvs();
    bool LoadHubCredentials(std::string* dev_id, std::string* token);
    void ApplyTvPresence(bool tv_fg, const std::string& scene, int page);
    void HandleHubSseEvent(const std::string& event_name, const std::string& data_json,
                           const std::string& my_dev_id);
    static void OnCoprocMicEnvelope(void* context, uint16_t rms);
    void HandleCoprocMicEnvelope(uint16_t rms);
    bool HandleCoprocWakeIntercept(const std::string& wake_word);
    void FlushMicArbitration();
    void RestoreWakeIfPaused();
    void RequestWifiBook(const std::string& book_id, int page_1based);
    bool DownloadAndOpenWifiBook(const std::string& book_id, int page_1based);
    void RequestWifiBookAudio(uint16_t page_1based);
    void StopWifiBookAudio();
    void StreamWifiBookPageAudio(uint16_t page_1based, uint32_t gen);
    void ReportBoardPresence();
    void EnqueueBoardEvent(const char* kind, const std::string& payload_json);
    void FlushBoardEvent();
    bool MountSd1Bit();
    void ScanBooksOnSd();
    bool OpenBookByIndex(size_t idx);
    void RenderCurrentLocked();
    void GoHomeLocked();
    void OpenShelfLocked();
    void OpenGameMenuLocked(kid_app::ActivityCategory cat = kid_app::ActivityCategory::None);
    void LaunchGameChoiceLocked(kid_app::GameChoice choice);
    void OpenCareLocked(kid_app::CareKind kind);
    void OpenParentLocked();
    void FillStatusLocked(kid_app::SceneModel* scene) const;
    kid_app::VoiceScene CurrentVoiceScene() const;
    uint32_t NowMs() const;

    Ed057tc2Display* display_ = nullptr;
    mutable SemaphoreHandle_t mutex_ = nullptr;

    // Core kid_app services
    kid_app::FreertosAtomicPetService pet_service_{};
    kid_app::FreertosServerSyncWorker sync_worker_{pet_service_};
    kid_app::FreertosStoryPcmWorker story_pcm_{};
    kid_app::StoryPackFilePort book_file_{};
    kid_app::StoryPackReader book_reader_pack_{};

    // V30.1 Wi-Fi pulled KPB2 pack held in PSRAM (works even without TF card)
    class PsramBookFile final : public kid_app::StoryPackFile {
    public:
        ~PsramBookFile() override { Reset(); }
        void Reset() {
            if (data_) {
                heap_caps_free(data_);
                data_ = nullptr;
            }
            size_ = 0;
        }
        void Adopt(uint8_t* ptr, size_t len) {
            Reset();
            data_ = ptr;
            size_ = len;
        }
        uint64_t Size() const override { return static_cast<uint64_t>(size_); }
        bool ReadAt(uint32_t offset, void* out, size_t size) override {
            if (!data_ || !out) return false;
            if (offset > size_ || size > size_ - offset) return false;
            std::memcpy(out, data_ + offset, size);
            return true;
        }
    private:
        uint8_t* data_ = nullptr;
        size_t size_ = 0;
    };
    PsramBookFile wifi_book_file_{};

    // UI & playable game state machines
    kid_app::HomeMenu home_menu_{};
    kid_app::BookShelf shelf_{};
    kid_app::BookOutline book_outline_{};
    kid_app::BookReader reader_{};
    kid_app::GameMenu game_menu_{};
    kid_app::GameSession game_session_{};
    kid_app::PlaySession play_session_{};
    kid_app::EnglishCardSession english_session_{};
    kid_app::CareSession care_{};
    kid_app::ParentMenu parent_menu_{};
    kid_app::PetSnapshot pet_snap_{};
    uint32_t game_seed_ = 0x56501234u;

    uint8_t* thumb_pool_ = nullptr;
    uint8_t* book_grey_buf_ = nullptr;
    uint16_t recent_books_[8]{};
    char active_book_id_[kid_app::kShelfIdBytes]{};
    SubMode mode_ = SubMode::Home;
    std::atomic<kid_app::SceneKind> active_scene_{kid_app::SceneKind::Home};
    std::atomic<bool> ready_{false};
    std::atomic<bool> sd_mounted_{false};
    std::atomic<bool> sync_started_{false};
    std::atomic<uint64_t> active_pcm_token_{0};
    std::atomic<uint32_t> cached_day_{0};
    std::atomic<uint32_t> cached_minute_{0};
    kid_app::BookMissing book_missing_ = kid_app::BookMissing::NoCard;

    // V30.1 Hub SSE & key-first remote (task stacks + line buffer live in PSRAM)
    QueueHandle_t remote_key_queue_ = nullptr;
    StackType_t* hub_task_stack_ = nullptr;
    StaticTask_t* hub_task_tcb_ = nullptr;
    StackType_t* rem_task_stack_ = nullptr;
    StaticTask_t* rem_task_tcb_ = nullptr;
    std::atomic<bool> tv_foreground_{false};
    std::atomic<bool> wake_paused_by_tv_{false};
    std::atomic<bool> coproc_active_{false};
    std::atomic<uint16_t> coproc_last_rms_{0};
    std::atomic<uint16_t> coproc_peak_rms_{0};
    std::atomic<uint16_t> coproc_noise_rms_{60};
    std::atomic<int64_t> coproc_peak_ts_us_{0};
    std::atomic<int64_t> coproc_last_arb_us_{0};
    std::atomic<bool> mic_arb_pending_{false};
    std::string pending_arb_wake_word_;
    uint16_t pending_arb_peak_ = 0;
    uint16_t pending_arb_noise_ = 60;
    std::atomic<int64_t> pending_banner_due_us_{0};
    std::atomic<int64_t> last_handoff_bedtime_us_{0};
    std::function<void()> touch_calib_cb_;
    std::function<void()> inkpad_praise_cb_;
    std::function<void()> quick_photo_cb_;
    std::function<void()> treasure_hunt_cb_;
    std::function<void()> daily_plan_cb_;
    std::function<void()> ota_check_cb_;
    std::atomic<int64_t> handoff_wake_hold_until_us_{0};
    std::atomic<int64_t> hub_last_ok_us_{0};
    std::atomic<bool> auto_pair_tried_{false};
    std::atomic<bool> hub_creds_cached_{false};
    std::string cached_hub_dev_id_;
    std::string cached_hub_token_;
    uint32_t last_pair_code_shown_ = 0;
    std::string tv_scene_;
    int tv_page_ = 0;
    std::string sse_last_id_;
    std::string latest_wifi_book_id_;
    std::string pending_wifi_book_id_;
    int pending_wifi_book_page_ = 1;
    std::atomic<bool> wifi_book_fetch_requested_{false};
    std::atomic<uint32_t> wifi_audio_gen_{0};
    std::atomic<uint16_t> wifi_audio_pending_page_{0};
    std::atomic<bool> presence_dirty_{true};
    std::atomic<bool> presence_ok_logged_{false};
    std::atomic<int64_t> last_presence_us_{0};
    std::atomic<bool> board_event_ready_{false};
    std::string pending_event_kind_;
    std::string pending_event_payload_;
    bool wifi_book_finish_sent_ = false;
};

#endif  // __AUDIO_KID_APP_HOST_H__
