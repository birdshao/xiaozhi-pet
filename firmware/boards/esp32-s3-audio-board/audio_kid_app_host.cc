#include "audio_kid_app_host.h"
#include "config.h"
#include "ed057tc2_display.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <dirent.h>
#include <string>

#include <cJSON.h>
#include <driver/sdmmc_host.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <esp_vfs_fat.h>
#include <esp_wifi.h>
#include <nvs.h>
#include <sdmmc_cmd.h>

#include "application.h"
#include "audio/audio_service.h"
#include "board.h"
#include "mcp_server.h"
#include "system_info.h"

#define TAG "AudioKidAppHost"

namespace {
constexpr const char* kSdMount = "/sdcard";
constexpr const char* kBooksDir = "/sdcard/books";
constexpr const char* kDefaultBook = "forest_friends";
constexpr size_t kBookGreyBytes = 800u * 480u;
constexpr uint32_t kThumbPoolBytes = kid_app::BookShelf::kMaxBooks * kid_app::ShelfView::kThumbBytes;
}  // namespace

AudioKidAppHost::AudioKidAppHost(Ed057tc2Display* display) : display_(display) {
    mutex_ = xSemaphoreCreateRecursiveMutex();
}

AudioKidAppHost::~AudioKidAppHost() {
    if (thumb_pool_) heap_caps_free(thumb_pool_);
    if (book_grey_buf_) heap_caps_free(book_grey_buf_);
    if (mutex_) vSemaphoreDelete(mutex_);
}

uint32_t AudioKidAppHost::NowMs() const {
    return static_cast<uint32_t>(esp_timer_get_time() / 1000LL);
}

void AudioKidAppHost::RefreshClockAndBattery() {
    time_t now = time(nullptr);
    struct tm tm_now = {};
    if (localtime_r(&now, &tm_now) && tm_now.tm_year >= (2025 - 1900)) {
        uint32_t ymd = static_cast<uint32_t>((tm_now.tm_year + 1900) * 10000 +
                                             (tm_now.tm_mon + 1) * 100 + tm_now.tm_mday);
        uint32_t mins = static_cast<uint32_t>(tm_now.tm_hour * 60 + tm_now.tm_min);
        cached_day_.store(ymd);
        cached_minute_.store(mins);
    }
}

uint32_t AudioKidAppHost::DayProvider(void* ctx) {
    return static_cast<AudioKidAppHost*>(ctx)->cached_day_.load();
}

uint32_t AudioKidAppHost::MinuteProvider(void* ctx) {
    return static_cast<AudioKidAppHost*>(ctx)->cached_minute_.load();
}

void AudioKidAppHost::OnPetCommitted(const kid_app::PetEvent&, kid_app::CommitResult,
                                     const kid_app::PetEffects&, const kid_app::PetSnapshot& snap,
                                     void* ctx) {
    auto* self = static_cast<AudioKidAppHost*>(ctx);
    if (!self || !self->mutex_) return;
    if (xSemaphoreTakeRecursive(self->mutex_, pdMS_TO_TICKS(100)) == pdTRUE) {
        self->pet_snap_ = snap;
        xSemaphoreGiveRecursive(self->mutex_);
    }
}

void AudioKidAppHost::OnPetOutbound(const kid_app::PetDeviceBridge::Record&, void*) {}

void AudioKidAppHost::OnPetCare(const kid_app::CareEvent&, kid_app::CommitResult,
                                uint32_t, void*) {}

bool AudioKidAppHost::HookOnline(void*) {
    wifi_ap_record_t ap = {};
    return esp_wifi_sta_get_ap_info(&ap) == ESP_OK;
}

uint32_t AudioKidAppHost::HookLocalDay(void* ctx) {
    return static_cast<AudioKidAppHost*>(ctx)->cached_day_.load();
}

void AudioKidAppHost::HookBattery(void*, uint8_t* pct, bool* charging) {
    if (pct) *pct = 100;
    if (charging) *charging = true;
}

bool AudioKidAppHost::StoryAudioBegin(uint64_t token, void* ctx) {
    auto* self = static_cast<AudioKidAppHost*>(ctx);
    self->active_pcm_token_.store(token);
    return true;
}

bool AudioKidAppHost::StoryAudioPush(uint64_t token, const int16_t* samples, size_t count, void* ctx) {
    auto* self = static_cast<AudioKidAppHost*>(ctx);
    if (self->active_pcm_token_.load() != token || !samples || count == 0) return false;
    auto& app = Application::GetInstance();
    auto* codec = Board::GetInstance().GetAudioCodec();
    if (!codec) return false;
    // Play mono 24 kHz PCM safely only when not actively speaking over cloud TTS
    if (app.GetDeviceState() == kDeviceStateSpeaking) return false;
    if (!codec->output_enabled()) {
        codec->EnableOutput(true);
    }
    std::vector<int16_t> pcm(samples, samples + count);
    codec->OutputData(pcm);
    return true;
}

void AudioKidAppHost::StoryAudioCancel(void* ctx) {
    auto* self = static_cast<AudioKidAppHost*>(ctx);
    self->active_pcm_token_.store(0);
}

void AudioKidAppHost::Start() {
    RegisterMcpTools();
    xTaskCreate(InitTaskEntry, "kid_init", 8192, this, 2, nullptr);
}

void AudioKidAppHost::InitTaskEntry(void* arg) {
    static_cast<AudioKidAppHost*>(arg)->InitRuntime();
    vTaskDelete(nullptr);
}

void AudioKidAppHost::TickTaskEntry(void* arg) {
    static_cast<AudioKidAppHost*>(arg)->TickLoop();
    vTaskDelete(nullptr);
}

bool AudioKidAppHost::MountSd1Bit() {
    esp_vfs_fat_sdmmc_mount_config_t cfg = {};
    cfg.format_if_mount_failed = false;
    cfg.max_files = 8;
    cfg.allocation_unit_size = 16 * 1024;

    sdmmc_host_t host = SDMMC_HOST_DEFAULT();
    host.max_freq_khz = SDMMC_FREQ_DEFAULT;
    host.flags = SDMMC_HOST_FLAG_1BIT;

    sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
    slot.width = 1;
    slot.clk = SDMMC_CLK_PIN;
    slot.cmd = SDMMC_CMD_PIN;
    slot.d0 = SDMMC_D0_PIN;
    slot.flags |= SDMMC_SLOT_FLAG_INTERNAL_PULLUP;

    sdmmc_card_t* card = nullptr;
    for (int attempt = 0; attempt < 3; ++attempt) {
        if (attempt > 0) vTaskDelay(pdMS_TO_TICKS(250));
        host.max_freq_khz = (attempt == 2) ? 10000 : SDMMC_FREQ_DEFAULT;
        esp_err_t err = esp_vfs_fat_sdmmc_mount(kSdMount, &host, &slot, &cfg, &card);
        if (err == ESP_OK) {
            sd_mounted_.store(true);
            ESP_LOGI(TAG, "1-bit SDMMC mounted (CLK=%d CMD=%d D0=%d, attempt=%d)",
                     SDMMC_CLK_PIN, SDMMC_CMD_PIN, SDMMC_D0_PIN, attempt + 1);
            return true;
        }
    }
    ESP_LOGW(TAG, "No TF card detected on 1-bit SDMMC; running without local SD books");
    return false;
}

void AudioKidAppHost::ScanBooksOnSd() {
    if (!sd_mounted_.load()) {
        book_missing_ = kid_app::BookMissing::NoCard;
        return;
    }
    if (!thumb_pool_) {
        thumb_pool_ = static_cast<uint8_t*>(
            heap_caps_calloc(1, kThumbPoolBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    }
    DIR* dir = opendir(kBooksDir);
    if (!dir) {
        book_missing_ = kid_app::BookMissing::NoBook;
        return;
    }
    std::array<uint8_t, kid_app::MonoFrame::kSize>* tmp_mono =
        reinterpret_cast<std::array<uint8_t, kid_app::MonoFrame::kSize>*>(
            heap_caps_calloc(1, kid_app::MonoFrame::kSize, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    struct dirent* ent = nullptr;
    while ((ent = readdir(dir)) != nullptr) {
        char id[kid_app::kShelfIdBytes] = {};
        if (!kid_app::ShelfBookId(ent->d_name, id)) continue;
        kid_app::StoryPackFilePort fp;
        kid_app::StoryPackReader rd;
        if (!fp.OpenBook(kBooksDir, id) || !rd.Open(fp)) continue;
        kid_app::BookOutline outline{};
        if (!kid_app::BuildBookOutline(rd.Content(), &outline)) continue;
        kid_app::ShelfBook sb{};
        std::strncpy(sb.id, id, sizeof(sb.id) - 1);
        sb.page_count = static_cast<uint8_t>(std::min<uint16_t>(outline.pages, 255));
        sb.series_count = outline.series_count;
        sb.entry.content_id = outline.content_id;
        sb.entry.series_id = outline.series_id;
        sb.entry.series_index = outline.series_index;
        size_t idx = shelf_.Count();
        if (shelf_.Add(sb) && thumb_pool_ && tmp_mono && idx < kid_app::BookShelf::kMaxBooks) {
            if (rd.ReadImage(1, tmp_mono->data(), tmp_mono->size())) {
                uint8_t* dst = thumb_pool_ + idx * kid_app::ShelfView::kThumbBytes;
                if (kid_app::DownsampleThumb(tmp_mono->data(), dst)) {
                    shelf_.SetThumb(idx, dst);
                }
            }
        }
        if (shelf_.Count() >= kid_app::BookShelf::kMaxBooks) break;
    }
    closedir(dir);
    if (tmp_mono) heap_caps_free(tmp_mono);
    shelf_.Sort();
    shelf_.Truncate(kid_app::BookShelf::kMaxBooks);
    book_missing_ = (shelf_.Count() > 0) ? kid_app::BookMissing::None : kid_app::BookMissing::NoBook;
    ESP_LOGI(TAG, "Shelf scan complete: %u book(s)", static_cast<unsigned>(shelf_.Count()));
}

bool AudioKidAppHost::OpenBookByIndex(size_t idx) {
    if (idx >= shelf_.Count()) {
        book_missing_ = sd_mounted_.load() ? kid_app::BookMissing::NoBook : kid_app::BookMissing::NoCard;
        return false;
    }
    const auto& item = shelf_.At(idx);
    book_file_.Close();
    if (!book_file_.OpenBook(kBooksDir, item.id) || !book_reader_pack_.Open(book_file_)) {
        book_missing_ = kid_app::BookMissing::BadBook;
        return false;
    }
    if (!kid_app::BuildBookOutline(book_reader_pack_.Content(), &book_outline_)) {
        book_missing_ = kid_app::BookMissing::BadBook;
        return false;
    }
    std::strncpy(active_book_id_, item.id, sizeof(active_book_id_) - 1);
    book_missing_ = kid_app::BookMissing::None;
    reader_.Open(&book_outline_, NowMs(), kid_app::BookMissing::None, false, false);
    if (!story_pcm_.Ready()) {
        story_pcm_.Start(kBooksDir, active_book_id_,
                         {&StoryAudioBegin, &StoryAudioPush, &StoryAudioCancel}, this);
    } else {
        story_pcm_.RequestBook(active_book_id_);
    }
    story_pcm_.RequestPage(1);
    mode_ = SubMode::Reader;
    active_scene_.store(kid_app::SceneKind::Reader);
    return true;
}

void AudioKidAppHost::InitRuntime() {
    RefreshClockAndBattery();

    pet_service_.SetDayProvider(&DayProvider, this);
    pet_service_.SetMinuteProvider(&MinuteProvider, this);
    pet_service_.SetCareCallback(&OnPetCare, this);
    sync_worker_.Attach();

    kid_app::PetSnapshot initial{};
    if (!pet_service_.Start(kid_app::FreertosAtomicPetService::StartMode::MigrateLegacyLocal,
                            "tuantuan-ed057", &OnPetCommitted, &OnPetOutbound, this, &initial)) {
        ESP_LOGW(TAG, "FreertosAtomicPetService start failed; continuing in lite mode");
    } else {
        const auto migration = pet_service_.Migration();
        ESP_LOGI(TAG, "PET_LEDGER_READY outcome=%s failure=%s gen=%llu",
                 kid_app::PetLedgerMigration::OutcomeName(migration.outcome),
                 kid_app::PetLedgerMigration::FailureName(migration.failure),
                 static_cast<unsigned long long>(pet_service_.GenerationNow()));
        xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);
        pet_snap_ = initial;
        xSemaphoreGiveRecursive(mutex_);

        kid_app::ServerSyncHooks hooks{};
        hooks.online = &HookOnline;
        hooks.local_day = &HookLocalDay;
        hooks.battery = &HookBattery;
        hooks.context = this;
        if (sync_worker_.Start(hooks, "v26-ed057")) {
            sync_started_.store(true);
            ESP_LOGI(TAG, "ServerSyncWorker started (origin configured)");
        }
    }

    MountSd1Bit();
    ScanBooksOnSd();
    if (shelf_.Count() == 0 && sd_mounted_.load()) {
        if (book_file_.OpenBook(kBooksDir, kDefaultBook) && book_reader_pack_.Open(book_file_)) {
            kid_app::BuildBookOutline(book_reader_pack_.Content(), &book_outline_);
            std::strncpy(active_book_id_, kDefaultBook, sizeof(active_book_id_) - 1);
            book_missing_ = kid_app::BookMissing::None;
        }
    }

    ready_.store(true);
    CacheHubCredentialsFromNvs();
    // V35 Phase 3: intercept idle wake word silently when TV is foreground (near-field co-processor)
    Application::GetInstance().SetWakeWordInterceptor([this](const std::string& kw) {
        return this->HandleCoprocWakeIntercept(kw);
    });
    xTaskCreate(TickTaskEntry, "kid_tick", 3072, this, 1, nullptr);
    StartHubTasks();
    ESP_LOGI(TAG, "AudioKidAppHost ready (sd=%d, books=%u, sync=%d)",
             sd_mounted_.load() ? 1 : 0,
             static_cast<unsigned>(shelf_.Count()),
             sync_started_.load() ? 1 : 0);
}

void AudioKidAppHost::CacheHubCredentialsFromNvs() {
    // Must only be called from internal-SRAM tasks (Start / TickLoop) because ESP32-S3
    // disables flash cache during SPI flash/NVS operations.
    nvs_handle_t h = 0;
    if (nvs_open("kid_srv", NVS_READONLY, &h) != ESP_OK) return;
    char id_buf[64] = {};
    char tok_buf[192] = {};
    size_t id_sz = sizeof(id_buf);
    size_t tok_sz = sizeof(tok_buf);
    bool ok = (nvs_get_str(h, "dev_id", id_buf, &id_sz) == ESP_OK && id_buf[0] != '\0') &&
              (nvs_get_str(h, "token", tok_buf, &tok_sz) == ESP_OK && std::strlen(tok_buf) >= 32);
    nvs_close(h);
    if (!ok) return;
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(100)) == pdTRUE) {
        cached_hub_dev_id_ = id_buf;
        cached_hub_token_ = tok_buf;
        xSemaphoreGiveRecursive(mutex_);
        hub_creds_cached_.store(true);
        ESP_LOGI(TAG, "HUB_CREDS_CACHED dev=%s", id_buf);
    }
}

bool AudioKidAppHost::LoadHubCredentials(std::string* dev_id, std::string* token) {
    if (!hub_creds_cached_.load() || !mutex_) return false;
    bool ok = false;
    if (xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) == pdTRUE) {
        if (!cached_hub_dev_id_.empty() && cached_hub_token_.size() >= 32) {
            if (dev_id) *dev_id = cached_hub_dev_id_;
            if (token) *token = cached_hub_token_;
            ok = true;
        }
        xSemaphoreGiveRecursive(mutex_);
    }
    return ok;
}

void AudioKidAppHost::SendRemoteKey(const char* key) {
    if (!key || !remote_key_queue_) return;
    char buf[16] = {};
    std::strncpy(buf, key, sizeof(buf) - 1);
    if (xQueueSend(remote_key_queue_, buf, 0) == pdTRUE) {
        ESP_LOGI(TAG, "HUB_REMOTE_ENQUEUE key=%s", buf);
    }
}

void AudioKidAppHost::SendCastToTv(const char* target, const char* book_id, const char* title) {
    std::string dev_id, token;
    if (!LoadHubCredentials(&dev_id, &token) || !HookOnline(nullptr)) return;
    struct CastArgs {
        std::string dev_id;
        std::string token;
        std::string target;
        std::string book_id;
        std::string title;
    };
    auto* args = new CastArgs{
        std::move(dev_id),
        std::move(token),
        target ? target : "home",
        book_id ? book_id : "",
        title ? title : "",
    };
    xTaskCreate(
        [](void* p) {
            auto* a = static_cast<CastArgs*>(p);
            auto net = Board::GetInstance().GetNetwork();
            auto http = net ? net->CreateHttp(3) : nullptr;
            if (http) {
                cJSON* root = cJSON_CreateObject();
                cJSON_AddStringToObject(root, "from_terminal", "board_565");
                cJSON_AddStringToObject(root, "to_terminal", "tv-aris780d");
                cJSON_AddStringToObject(root, "kind", "board_to_tv");
                cJSON* pl = cJSON_AddObjectToObject(root, "payload");
                cJSON_AddStringToObject(pl, "target", a->target.c_str());
                if (!a->book_id.empty()) cJSON_AddStringToObject(pl, "book_id", a->book_id.c_str());
                if (!a->title.empty()) cJSON_AddStringToObject(pl, "title", a->title.c_str());
                char* printed = cJSON_PrintUnformatted(root);
                cJSON_Delete(root);
                if (printed) {
                    http->SetHeader("Content-Type", "application/json");
                    http->SetHeader("Authorization", "Bearer " + a->token);
                    http->SetHeader("X-Pet-Device-Id", a->dev_id);
                    http->SetContent(std::string(printed));
                    cJSON_free(printed);
                    if (http->Open("POST", KID_PET_HUB_LAN_BASE "/v1/hub/handoff")) {
                        auto sc = http->GetStatusCode();
                        ESP_LOGI(TAG, "HUB_CAST_TO_TV target=%s status=%d", a->target.c_str(), sc ? *sc : -1);
                        http->Close();
                    }
                }
            }
            delete a;
            vTaskDelete(nullptr);
        },
        "cast_tv", 6144, args, 2, nullptr);
}

void AudioKidAppHost::OnCoprocMicEnvelope(void* context, uint16_t rms) {
    if (!context) return;
    static_cast<AudioKidAppHost*>(context)->HandleCoprocMicEnvelope(rms);
}

void AudioKidAppHost::HandleCoprocMicEnvelope(uint16_t rms) {
    coproc_last_rms_.store(rms);
    const int64_t now_us = esp_timer_get_time();
    uint16_t peak = coproc_peak_rms_.load();
    const int64_t peak_ts = coproc_peak_ts_us_.load();
    if (rms >= peak || (now_us - peak_ts) > 1'500'000LL) {
        coproc_peak_rms_.store(rms);
        coproc_peak_ts_us_.store(now_us);
    }
    uint16_t noise = coproc_noise_rms_.load();
    if (rms < (noise * 2 + 80)) {
        uint16_t next_noise = static_cast<uint16_t>((noise * 15u + rms) / 16u);
        coproc_noise_rms_.store(std::max<uint16_t>(20, next_noise));
    }
}

bool AudioKidAppHost::HandleCoprocWakeIntercept(const std::string& wake_word) {
    if (!tv_foreground_.load()) return false;
    const int64_t now_us = esp_timer_get_time();
    // Bedtime handoff keeps exclusive board voice active
    if (now_us < handoff_wake_hold_until_us_.load()) return false;

    const uint16_t peak = std::max<uint16_t>(coproc_peak_rms_.load(), coproc_last_rms_.load());
    const uint16_t noise = std::max<uint16_t>(20, coproc_noise_rms_.load());
    const int64_t prev_arb = coproc_last_arb_us_.load();
    if ((now_us - prev_arb) < 1'800'000LL || peak < 360 || peak < (noise * 2)) {
        ESP_LOGI(TAG, "HUB_COPROC_WAKE_IGNORED kw=%s peak=%u noise=%u",
                 wake_word.c_str(), static_cast<unsigned>(peak), static_cast<unsigned>(noise));
        return true;
    }
    coproc_last_arb_us_.store(now_us);
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(30)) == pdTRUE) {
        pending_arb_wake_word_ = wake_word;
        pending_arb_peak_ = peak;
        pending_arb_noise_ = noise;
        xSemaphoreGiveRecursive(mutex_);
        mic_arb_pending_.store(true);
    }
    ESP_LOGI(TAG, "HUB_COPROC_WAKE_FWD kw=%s peak=%u noise=%u",
             wake_word.c_str(), static_cast<unsigned>(peak), static_cast<unsigned>(noise));
    return true;
}

void AudioKidAppHost::FlushMicArbitration() {
    if (!mic_arb_pending_.exchange(false)) return;
    std::string dev_id;
    std::string token;
    if (!LoadHubCredentials(&dev_id, &token) || !HookOnline(nullptr)) return;
    std::string kw;
    uint16_t peak = 0;
    uint16_t noise = 60;
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(30)) == pdTRUE) {
        kw = pending_arb_wake_word_;
        peak = pending_arb_peak_;
        noise = pending_arb_noise_;
        xSemaphoreGiveRecursive(mutex_);
    }
    auto* network = Board::GetInstance().GetNetwork();
    if (!network) return;
    auto http = network->CreateHttp(1);
    if (!http) return;
    char body[256] = {};
    std::snprintf(body, sizeof(body),
                  "{\"terminal_id\":\"%s\",\"peak\":%u,\"noise_floor\":%u,\"wake_word\":\"%s\"}",
                  dev_id.c_str(), static_cast<unsigned>(peak), static_cast<unsigned>(noise),
                  kw.c_str());
    http->SetTimeout(3000);
    http->SetKeepAlive(false);
    http->SetHeader("Authorization", "Bearer " + token);
    http->SetHeader("X-Pet-Device-Id", dev_id);
    http->SetHeader("Content-Type", "application/json");
    http->SetContent(std::string(body));
    int status = -1;
    if (auto opened = http->Open("POST", KID_PET_HUB_LAN_BASE "/v1/hub/mic-arbitrate"); opened) {
        auto st_res = http->GetStatusCode();
        if (st_res.has_value()) status = *st_res;
        http->Close();
    }
    ESP_LOGI(TAG, "HUB_MIC_ARB_SENT status=%d peak=%u noise=%u",
             status, static_cast<unsigned>(peak), static_cast<unsigned>(noise));
}

void AudioKidAppHost::RestoreWakeIfPaused() {
    if (coproc_active_.exchange(false)) {
        Application::GetInstance().GetAudioService().SetMicEnvelopeTap(false, nullptr, nullptr);
        ESP_LOGI(TAG, "HUB_WAKE_ARBITRATION mode=board_standalone");
    }
    if (wake_paused_by_tv_.exchange(false)) {
        Application::GetInstance().GetAudioService().EnableWakeWordDetection(true);
        ESP_LOGI(TAG, "HUB_WAKE_ARBITRATION paused=0");
    }
}

void AudioKidAppHost::ApplyTvPresence(bool tv_fg, const std::string& scene, int page) {
    bool prev_fg = tv_foreground_.exchange(tv_fg);
    {
        xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);
        tv_scene_ = scene;
        tv_page_ = page;
        xSemaphoreGiveRecursive(mutex_);
    }
    if (tv_fg) {
        const bool hold_bedtime_wake =
            (scene == "BedtimeDiaryActivity") &&
            (esp_timer_get_time() < handoff_wake_hold_until_us_.load());
        if (!hold_bedtime_wake && Application::GetInstance().GetDeviceState() == kDeviceStateIdle) {
            // V35 Phase 3: keep ES7210 + hw AEC alive in silent near-field co-processor mode
            if (!coproc_active_.exchange(true)) {
                auto& audio_svc = Application::GetInstance().GetAudioService();
                audio_svc.SetMicEnvelopeTap(true, &OnCoprocMicEnvelope, this);
                audio_svc.EnableWakeWordDetection(true);
                ESP_LOGI(TAG, "HUB_WAKE_ARBITRATION mode=coproc_silent scene=%s", scene.c_str());
            }
        } else if (hold_bedtime_wake) {
            RestoreWakeIfPaused();
        }
        // 600 ms debounce prevents rapid page flips from blocking EPD or remote keys
        pending_banner_due_us_.store(esp_timer_get_time() + 600'000LL);
    } else {
        pending_banner_due_us_.store(0);
        RestoreWakeIfPaused();
        if (prev_fg && display_) {
            display_->ClearTvCompanionOverlay();
        }
    }
}

void AudioKidAppHost::HandleHubSseEvent(const std::string& event_name,
                                        const std::string& data_json,
                                        const std::string& my_dev_id) {
    if (data_json.empty()) return;
    cJSON* root = cJSON_Parse(data_json.c_str());
    if (!root) return;

    if (event_name == "hello" || event_name == "presence.update") {
        cJSON* pres = (event_name == "hello") ? cJSON_GetObjectItem(root, "presence") : root;
        if (cJSON_IsObject(pres)) {
            cJSON* tv_fg_item = cJSON_GetObjectItem(pres, "tv_foreground");
            bool tv_fg = cJSON_IsTrue(tv_fg_item);
            std::string scene = "TV";
            int page = 0;
            cJSON* terms = cJSON_GetObjectItem(pres, "terminals");
            if (cJSON_IsObject(terms)) {
                cJSON* child = terms->child;
                while (child) {
                    if (child->string && std::strncmp(child->string, "tv", 2) == 0 && cJSON_IsObject(child)) {
                        cJSON* sc = cJSON_GetObjectItem(child, "scene");
                        cJSON* pg = cJSON_GetObjectItem(child, "page");
                        if (cJSON_IsString(sc) && sc->valuestring) scene = sc->valuestring;
                        if (cJSON_IsNumber(pg)) page = pg->valueint;
                        break;
                    }
                    child = child->next;
                }
            }
            ApplyTvPresence(tv_fg, scene, page);
        }
    } else if (event_name == "book.ready") {
        cJSON* bid = cJSON_GetObjectItem(root, "book_id");
        if (cJSON_IsString(bid) && bid->valuestring && bid->valuestring[0]) {
            if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) == pdTRUE) {
                latest_wifi_book_id_ = bid->valuestring;
                xSemaphoreGiveRecursive(mutex_);
            }
            ESP_LOGI(TAG, "HUB_BOOK_READY id=%s", bid->valuestring);
        }
    } else if (event_name == "state.updated") {
        cJSON* by_item = cJSON_GetObjectItem(root, "by");
        cJSON* kind_item = cJSON_GetObjectItem(root, "kind");
        const char* by_str = cJSON_IsString(by_item) && by_item->valuestring ? by_item->valuestring : "";
        const char* kind_str = cJSON_IsString(kind_item) && kind_item->valuestring ? kind_item->valuestring : "";
        if (by_str[0] != '\0' && my_dev_id != by_str && !tv_foreground_.load() && mode_ == SubMode::Home && display_) {
            const char* toast = "电视端团团成长同步啦！";
            if (std::strcmp(kind_str, "FEED") == 0) toast = "电视端刚刚喂饱团团啦！";
            else if (std::strcmp(kind_str, "BOOK_FINISH") == 0) toast = "电视端刚读完一本绘本！";
            else if (std::strcmp(kind_str, "GAME_DONE") == 0) toast = "电视端运动通关 +星星！";
            else if (std::strcmp(kind_str, "OUTFIT_SET") == 0) toast = "电视端给团团换了新装扮！";
            display_->ShowVisionAnswerSubtitle(toast);
            ESP_LOGI(TAG, "HUB_STATE_REACT kind=%s by=%s", kind_str, by_str);
        }
    } else if (event_name == "handoff.deliver") {
        cJSON* to = cJSON_GetObjectItem(root, "to");
        const char* to_str = cJSON_IsString(to) && to->valuestring ? to->valuestring : "";
        if (std::strcmp(to_str, "board_565") == 0 || (!my_dev_id.empty() && my_dev_id == to_str)) {
            cJSON* kind = cJSON_GetObjectItem(root, "kind");
            const char* kind_str = cJSON_IsString(kind) && kind->valuestring ? kind->valuestring : "book";
            std::string handoff_book_id;
            int handoff_page = 1;
            std::string subtitle = std::string("电视接力: ") + kind_str;
            cJSON* pl = cJSON_GetObjectItem(root, "payload");
            if (cJSON_IsObject(pl)) {
                cJSON* title = cJSON_GetObjectItem(pl, "title");
                if (cJSON_IsString(title) && title->valuestring && title->valuestring[0]) {
                    subtitle = std::string("电视接力: 《") + title->valuestring + "》";
                }
                cJSON* bid = cJSON_GetObjectItem(pl, "book_id");
                if (cJSON_IsString(bid) && bid->valuestring && bid->valuestring[0]) {
                    handoff_book_id = bid->valuestring;
                }
                cJSON* pg = cJSON_GetObjectItem(pl, "page");
                if (cJSON_IsNumber(pg) && pg->valueint >= 1) {
                    handoff_page = pg->valueint;
                }
            }
            if (handoff_book_id.empty() &&
                (std::strcmp(kind_str, "book") == 0 || std::strcmp(kind_str, "bedtime") == 0)) {
                if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) == pdTRUE) {
                    handoff_book_id = latest_wifi_book_id_;
                    xSemaphoreGiveRecursive(mutex_);
                }
            }
            const int64_t now_us = esp_timer_get_time();
            if (std::strcmp(kind_str, "bedtime") == 0) {
                const int64_t prev_us = last_handoff_bedtime_us_.load();
                if (handoff_book_id.empty() && prev_us > 0 && (now_us - prev_us) < 15'000'000LL) {
                    ESP_LOGI(TAG, "HUB_HANDOFF_DEDUP kind=bedtime");
                    cJSON_Delete(root);
                    return;
                }
                last_handoff_bedtime_us_.store(now_us);
                // Keep board wake active for 20s so TV heartbeat on BedtimeDiaryActivity does not ping-pong I2S mic
                handoff_wake_hold_until_us_.store(now_us + 20'000'000LL);
            }
            pending_banner_due_us_.store(0);
            tv_foreground_.store(false);
            RestoreWakeIfPaused();
            if (display_) {
                display_->ClearTvCompanionOverlay();
                display_->ShowVisionAnswerSubtitle(subtitle);
            }
            if (!handoff_book_id.empty()) {
                RequestWifiBook(handoff_book_id, handoff_page);
            } else if (std::strcmp(kind_str, "treasure_hunt") == 0 && treasure_hunt_cb_) {
                treasure_hunt_cb_();
            }
            ESP_LOGI(TAG, "HUB_HANDOFF_RECEIVED kind=%s book=%s page=%d",
                     kind_str, handoff_book_id.c_str(), handoff_page);
        }
    }
    cJSON_Delete(root);
}

void AudioKidAppHost::HubSseTaskEntry(void* arg) {
    static_cast<AudioKidAppHost*>(arg)->HubSseLoop();
    vTaskDelete(nullptr);
}

void AudioKidAppHost::RemoteSenderTaskEntry(void* arg) {
    static_cast<AudioKidAppHost*>(arg)->RemoteSenderLoop();
    vTaskDelete(nullptr);
}

void AudioKidAppHost::StartHubTasks() {
    if (!remote_key_queue_) {
        remote_key_queue_ = xQueueCreate(8, 16);
    }
    constexpr size_t kHubStack = 6144;
    constexpr size_t kRemStack = 6144;
    hub_task_stack_ = static_cast<StackType_t*>(
        heap_caps_malloc(kHubStack, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    hub_task_tcb_ = static_cast<StaticTask_t*>(
        heap_caps_malloc(sizeof(StaticTask_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    rem_task_stack_ = static_cast<StackType_t*>(
        heap_caps_malloc(kRemStack, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    rem_task_tcb_ = static_cast<StaticTask_t*>(
        heap_caps_malloc(sizeof(StaticTask_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    if (hub_task_stack_ && hub_task_tcb_) {
        xTaskCreateStatic(&HubSseTaskEntry, "kid_hub", kHubStack, this, 2,
                          hub_task_stack_, hub_task_tcb_);
    }
    if (rem_task_stack_ && rem_task_tcb_) {
        xTaskCreateStatic(&RemoteSenderTaskEntry, "kid_rem", kRemStack, this, 3,
                          rem_task_stack_, rem_task_tcb_);
    }
}

void AudioKidAppHost::HubSseLoop() {
    constexpr size_t kBufCap = 2048;
    char* chunk = static_cast<char*>(heap_caps_malloc(kBufCap, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (!chunk) {
        ESP_LOGW(TAG, "HubSseLoop: PSRAM buffer alloc failed");
        return;
    }
    // Wait for Wi-Fi + AFE/MultiNet7 boot settle before starting SSE / optional pairing
    vTaskDelay(pdMS_TO_TICKS(22000));
    std::string dev_id;
    std::string token;
    int backoff_ms = 2000;

    while (true) {
        if (!HookOnline(nullptr)) {
            if (esp_timer_get_time() - hub_last_ok_us_.load() > 10'000'000LL) {
                tv_foreground_.store(false);
                RestoreWakeIfPaused();
            }
            vTaskDelay(pdMS_TO_TICKS(3000));
            continue;
        }
        if (!LoadHubCredentials(&dev_id, &token)) {
            if (sync_started_.load()) {
                auto lv = sync_worker_.Link();
                if (lv.state == kid_app::LinkState::ShowCode) {
                    if (last_pair_code_shown_ != lv.code) {
                        last_pair_code_shown_ = lv.code;
                        char msg[96] = {};
                        std::snprintf(msg, sizeof(msg), "配对码: %06u（请在家长面板确认）",
                                      static_cast<unsigned>(lv.code));
                        ESP_LOGI(TAG, "HUB_PAIR_CODE code=%06u", static_cast<unsigned>(lv.code));
                        if (display_) display_->ShowTvCompanionOverlay(msg);
                    }
                } else if (!auto_pair_tried_.exchange(true)) {
                    ESP_LOGI(TAG, "HUB_AUTO_PAIR: requesting pairing code from server");
                    sync_worker_.BeginPairing();
                }
            }
            vTaskDelay(pdMS_TO_TICKS(3000));
            continue;
        }

        auto* network = Board::GetInstance().GetNetwork();
        if (!network) {
            vTaskDelay(pdMS_TO_TICKS(backoff_ms));
            continue;
        }
        auto http = network->CreateHttp(0);
        if (!http) {
            vTaskDelay(pdMS_TO_TICKS(backoff_ms));
            backoff_ms = std::min(15000, backoff_ms * 2);
            continue;
        }
        http->SetTimeout(28000);
        http->SetKeepAlive(true);
        http->SetHeader("Authorization", "Bearer " + token);
        http->SetHeader("X-Pet-Device-Id", dev_id);
        http->SetHeader("Accept", "text/event-stream");
        if (!sse_last_id_.empty()) {
            http->SetHeader("Last-Event-ID", sse_last_id_);
        }

        if (auto opened = http->Open("GET", KID_PET_HUB_LAN_BASE "/v1/hub/stream"); opened) {
            auto st_res = http->GetStatusCode();
            int status = st_res.has_value() ? *st_res : -1;
            if (status == 200) {
                backoff_ms = 2000;
                hub_last_ok_us_.store(esp_timer_get_time());
                ESP_LOGI(TAG, "HUB_SSE_CONNECTED dev=%s", dev_id.c_str());
                std::string line;
                std::string cur_id;
                std::string cur_ev = "message";
                std::string cur_data;
                while (true) {
                    auto rd = http->Read(chunk, 512);
                    if (!rd.has_value() || *rd < 0) break;
                    int n = *rd;
                    if (n == 0) break;
                    hub_last_ok_us_.store(esp_timer_get_time());
                    for (int i = 0; i < n; ++i) {
                        char c = chunk[i];
                        if (c == '\r') continue;
                        if (c == '\n') {
                            if (line.empty()) {
                                if (!cur_data.empty()) {
                                    if (!cur_id.empty()) sse_last_id_ = cur_id;
                                    HandleHubSseEvent(cur_ev, cur_data, dev_id);
                                    cur_ev = "message";
                                    cur_data.clear();
                                }
                            } else if (line[0] == ':') {
                                // heartbeat ping
                            } else if (line.rfind("id:", 0) == 0) {
                                cur_id = line.substr(3);
                                while (!cur_id.empty() && cur_id[0] == ' ') cur_id.erase(0, 1);
                            } else if (line.rfind("event:", 0) == 0) {
                                cur_ev = line.substr(6);
                                while (!cur_ev.empty() && cur_ev[0] == ' ') cur_ev.erase(0, 1);
                            } else if (line.rfind("data:", 0) == 0) {
                                std::string part = line.substr(5);
                                if (!part.empty() && part[0] == ' ') part.erase(0, 1);
                                if (!cur_data.empty()) cur_data.push_back('\n');
                                cur_data += part;
                            }
                            line.clear();
                        } else if (line.size() < 1800) {
                            line.push_back(c);
                        }
                    }
                }
            } else {
                ESP_LOGW(TAG, "HUB_SSE_HTTP status=%d", status);
            }
            http->Close();
        } else {
            ESP_LOGW(TAG, "HUB_SSE_OPEN failed");
        }

        if (esp_timer_get_time() - hub_last_ok_us_.load() > 10'000'000LL) {
            tv_foreground_.store(false);
            RestoreWakeIfPaused();
        }
        vTaskDelay(pdMS_TO_TICKS(backoff_ms));
        backoff_ms = std::min(15000, backoff_ms * 2);
    }
}

void AudioKidAppHost::RequestWifiBook(const std::string& book_id, int page_1based) {
    if (book_id.size() < 3 || book_id.size() > 63 || !mutex_) return;
    for (char c : book_id) {
        bool ok = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-';
        if (!ok) return;
    }
    if (xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) == pdTRUE) {
        pending_wifi_book_id_ = book_id;
        pending_wifi_book_page_ = (page_1based >= 1) ? page_1based : 1;
        xSemaphoreGiveRecursive(mutex_);
        wifi_book_fetch_requested_.store(true);
    }
}

bool AudioKidAppHost::DownloadAndOpenWifiBook(const std::string& book_id, int page_1based) {
    std::string dev_id;
    std::string token;
    if (!LoadHubCredentials(&dev_id, &token) || !HookOnline(nullptr)) {
        ESP_LOGW(TAG, "HUB_WIFI_BOOK_SKIP offline_or_unpaired id=%s", book_id.c_str());
        return false;
    }
    auto* network = Board::GetInstance().GetNetwork();
    if (!network) return false;
    auto http = network->CreateHttp(2);
    if (!http) return false;

    std::string url = std::string(KID_PET_HUB_LAN_BASE) + "/v1/books/" + book_id + "/kpb2";
    http->SetTimeout(15000);
    http->SetKeepAlive(false);
    http->SetHeader("Authorization", "Bearer " + token);
    http->SetHeader("X-Pet-Device-Id", dev_id);
    if (!http->Open("GET", url)) {
        ESP_LOGW(TAG, "HUB_WIFI_BOOK_OPEN_FAIL id=%s", book_id.c_str());
        return false;
    }
    auto st_res = http->GetStatusCode();
    int status = st_res.has_value() ? *st_res : -1;
    if (status != 200) {
        ESP_LOGW(TAG, "HUB_WIFI_BOOK_HTTP id=%s status=%d", book_id.c_str(), status);
        http->Close();
        return false;
    }

    constexpr size_t kMaxBookBytes = 4600 * 1024;
    size_t body_len = http->GetBodyLength();
    size_t cap = (body_len >= 96 && body_len <= kMaxBookBytes) ? body_len : 128 * 1024;
    // Release any previous Wi-Fi KPB2 PSRAM buffer before allocating the next book
    // so back-to-back switching between large AI books never hits HUB_WIFI_BOOK_OOM.
    StopWifiBookAudio();
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(500)) == pdTRUE) {
        story_pcm_.Stop();
        book_file_.Close();
        reader_.Close();
        book_reader_pack_.Content().Close();
        wifi_book_file_.Reset();
        xSemaphoreGiveRecursive(mutex_);
    }
    uint8_t* buf = static_cast<uint8_t*>(heap_caps_malloc(cap, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (!buf) {
        http->Close();
        ESP_LOGW(TAG, "HUB_WIFI_BOOK_OOM id=%s cap=%u", book_id.c_str(), static_cast<unsigned>(cap));
        return false;
    }

    size_t total = 0;
    while (true) {
        if (body_len >= 96 && total >= body_len) {
            break;
        }
        if (total == cap) {
            if (cap >= kMaxBookBytes) {
                heap_caps_free(buf);
                http->Close();
                ESP_LOGW(TAG, "HUB_WIFI_BOOK_TOO_LARGE id=%s", book_id.c_str());
                return false;
            }
            size_t next_cap = std::min(kMaxBookBytes, cap + 128 * 1024);
            uint8_t* bigger = static_cast<uint8_t*>(
                heap_caps_realloc(buf, next_cap, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            if (!bigger) {
                ESP_LOGW(TAG, "HUB_WIFI_BOOK_OOM_GROW id=%s cur=%u want=%u psram_free=%u largest=%u",
                         book_id.c_str(), static_cast<unsigned>(cap), static_cast<unsigned>(next_cap),
                         static_cast<unsigned>(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)),
                         static_cast<unsigned>(heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM)));
                heap_caps_free(buf);
                http->Close();
                return false;
            }
            buf = bigger;
            cap = next_cap;
        }
        size_t want = std::min(static_cast<size_t>(4096), cap - total);
        auto rd = http->Read(reinterpret_cast<char*>(buf + total), want);
        if (!rd.has_value() || *rd < 0) {
            heap_caps_free(buf);
            http->Close();
            ESP_LOGW(TAG, "HUB_WIFI_BOOK_READ_ERR id=%s", book_id.c_str());
            return false;
        }
        if (*rd == 0) break;
        total += static_cast<size_t>(*rd);
    }
    http->Close();

    if (total < 96 || std::memcmp(buf, "KPB2", 4) != 0) {
        heap_caps_free(buf);
        ESP_LOGW(TAG, "HUB_WIFI_BOOK_BAD_MAGIC id=%s bytes=%u", book_id.c_str(), static_cast<unsigned>(total));
        return false;
    }

    bool opened_ok = false;
    unsigned page_count = 0;
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(500)) == pdTRUE) {
        story_pcm_.Stop();
        book_file_.Close();
        wifi_book_file_.Adopt(buf, total);
        buf = nullptr;  // ownership transferred
        if (book_reader_pack_.Open(wifi_book_file_) &&
            kid_app::BuildBookOutline(book_reader_pack_.Content(), &book_outline_)) {
            std::memset(active_book_id_, 0, sizeof(active_book_id_));
            std::strncpy(active_book_id_, book_id.c_str(), sizeof(active_book_id_) - 1);
            book_missing_ = kid_app::BookMissing::None;
            reader_.Open(&book_outline_, NowMs(), kid_app::BookMissing::None, false, false);
            page_count = static_cast<unsigned>(book_reader_pack_.Content().PageCount());
            int target_pg = std::min(static_cast<int>(page_count), std::max(1, page_1based));
            for (int p = 1; p < target_pg; ++p) {
                reader_.OnInput(kid_app::InputKind::DialDown, NowMs());
            }
            mode_ = SubMode::Reader;
            active_scene_.store(kid_app::SceneKind::Reader);
            wifi_book_finish_sent_ = false;
            presence_dirty_.store(true);
            opened_ok = true;
            RenderCurrentLocked();
        } else {
            wifi_book_file_.Reset();
            book_missing_ = kid_app::BookMissing::BadBook;
        }
        xSemaphoreGiveRecursive(mutex_);
    } else {
        heap_caps_free(buf);
    }

    if (opened_ok) {
        ESP_LOGI(TAG, "HUB_WIFI_BOOK_OPENED id=%s pages=%u bytes=%u page=%d",
                 book_id.c_str(), page_count, static_cast<unsigned>(total), page_1based);
        RequestWifiBookAudio(static_cast<uint16_t>(std::min(static_cast<int>(page_count), std::max(1, page_1based))));
    } else {
        ESP_LOGW(TAG, "HUB_WIFI_BOOK_PARSE_FAIL id=%s bytes=%u",
                 book_id.c_str(), static_cast<unsigned>(total));
    }
    return opened_ok;
}

void AudioKidAppHost::RequestWifiBookAudio(uint16_t page_1based) {
    if (page_1based == 0) return;
    wifi_audio_gen_.fetch_add(1);
    wifi_audio_pending_page_.store(page_1based);
}

void AudioKidAppHost::StopWifiBookAudio() {
    wifi_audio_gen_.fetch_add(1);
    wifi_audio_pending_page_.store(0);
}

void AudioKidAppHost::StreamWifiBookPageAudio(uint16_t page_1based, uint32_t gen) {
    kid_app::ContentPage cp{};
    bool has_page = false;
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(100)) == pdTRUE) {
        if (wifi_book_file_.Size() >= 96 && book_reader_pack_.Ready()) {
            has_page = book_reader_pack_.Content().Page(page_1based, &cp);
        }
        xSemaphoreGiveRecursive(mutex_);
    }
    if (!has_page || cp.pcm.bytes < 2) return;
    auto* codec = Board::GetInstance().GetAudioCodec();
    if (!codec) return;

    // AudioService turns off TX power when idle; re-enable output explicitly so
    // pushed Wi-Fi book audio is never silently dropped in ~10 ms.
    const bool prev_out = codec->output_enabled();
    if (!prev_out) {
        codec->EnableOutput(true);
    }
    const int64_t t0_ms = NowMs();

    ESP_LOGI(TAG, "HUB_WIFI_AUDIO_START page=%u bytes=%u prev_out=%d",
             static_cast<unsigned>(page_1based), static_cast<unsigned>(cp.pcm.bytes),
             prev_out ? 1 : 0);

    constexpr size_t kChunkSamples = 480;  // 20 ms @ 24 kHz mono PCM16
    constexpr size_t kChunkBytes = kChunkSamples * sizeof(int16_t);
    int16_t raw[kChunkSamples];
    uint32_t offset = 0;
    while (offset + 2 <= cp.pcm.bytes) {
        if (wifi_audio_gen_.load() != gen) break;
        if (remote_key_queue_ && uxQueueMessagesWaiting(remote_key_queue_) > 0) break;
        if (wifi_book_fetch_requested_.load()) break;
        if (Application::GetInstance().GetDeviceState() == kDeviceStateSpeaking) break;

        size_t want = std::min(kChunkBytes, static_cast<size_t>(cp.pcm.bytes - offset));
        want &= ~static_cast<size_t>(1);
        bool ok = false;
        if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) == pdTRUE) {
            if (wifi_book_file_.Size() >= 96 && book_reader_pack_.Ready()) {
                ok = book_reader_pack_.Content().ReadPagePcm(page_1based, offset, raw, want);
            }
            xSemaphoreGiveRecursive(mutex_);
        }
        if (!ok || want < 2) break;
        if (!codec->output_enabled()) {
            codec->EnableOutput(true);
        }
        std::vector<int16_t> pcm(raw, raw + (want / 2));
        codec->OutputData(pcm);
        offset += static_cast<uint32_t>(want);
    }
    if (!prev_out && codec->output_enabled() &&
        Application::GetInstance().GetDeviceState() == kDeviceStateIdle) {
        codec->EnableOutput(false);
    }
    ESP_LOGI(TAG, "HUB_WIFI_AUDIO_DONE page=%u bytes=%u ms=%lld",
             static_cast<unsigned>(page_1based), static_cast<unsigned>(offset),
             static_cast<long long>(NowMs() - t0_ms));
}

void AudioKidAppHost::EnqueueBoardEvent(const char* kind, const std::string& payload_json) {
    if (!kind || !kind[0] || !mutex_) return;
    if (xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(30)) == pdTRUE) {
        pending_event_kind_ = kind;
        pending_event_payload_ = payload_json.empty() ? "{}" : payload_json;
        xSemaphoreGiveRecursive(mutex_);
        board_event_ready_.store(true);
    }
}

void AudioKidAppHost::FlushBoardEvent() {
    if (!board_event_ready_.exchange(false)) return;
    std::string dev_id;
    std::string token;
    if (!LoadHubCredentials(&dev_id, &token) || !HookOnline(nullptr)) return;
    std::string kind;
    std::string payload;
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) == pdTRUE) {
        kind = pending_event_kind_;
        payload = pending_event_payload_;
        xSemaphoreGiveRecursive(mutex_);
    }
    if (kind.empty()) return;
    auto* network = Board::GetInstance().GetNetwork();
    if (!network) return;
    auto http = network->CreateHttp(1);
    if (!http) return;
    std::string ev_id = dev_id + "-" + std::to_string(esp_timer_get_time());
    std::string body = std::string("{\"event_id\":\"") + ev_id + "\",\"terminal_id\":\"" + dev_id +
                       "\",\"kind\":\"" + kind + "\",\"payload\":" + payload + "}";
    http->SetTimeout(5000);
    http->SetKeepAlive(false);
    http->SetHeader("Authorization", "Bearer " + token);
    http->SetHeader("X-Pet-Device-Id", dev_id);
    http->SetHeader("Content-Type", "application/json");
    http->SetContent(std::move(body));
    int status = -1;
    if (auto opened = http->Open("POST", KID_PET_HUB_LAN_BASE "/v1/pet/events"); opened) {
        auto st_res = http->GetStatusCode();
        if (st_res.has_value()) status = *st_res;
        http->Close();
    }
    ESP_LOGI(TAG, "HUB_BOARD_EVENT_SENT kind=%s status=%d", kind.c_str(), status);
}

void AudioKidAppHost::ReportBoardPresence() {
    std::string dev_id;
    std::string token;
    if (!LoadHubCredentials(&dev_id, &token) || !HookOnline(nullptr)) return;
    auto* network = Board::GetInstance().GetNetwork();
    if (!network) return;
    auto http = network->CreateHttp(1);
    if (!http) return;
    const char* scene_str = "Home";
    std::string bid;
    int pg = 0;
    if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(30)) == pdTRUE) {
        switch (mode_) {
            case SubMode::Reader: scene_str = "Reader"; pg = reader_.Active() ? static_cast<int>(reader_.View().page) : 0; bid = active_book_id_; break;
            case SubMode::Shelf: scene_str = "Shelf"; break;
            case SubMode::GameMenu:
            case SubMode::GamePlay:
            case SubMode::PlayMini:
            case SubMode::EnglishCards: scene_str = "Game"; break;
            case SubMode::Care: scene_str = "Care"; break;
            case SubMode::Sleep: scene_str = "Sleep"; break;
            case SubMode::Parent:
            case SubMode::Link: scene_str = "Parent"; break;
            default: scene_str = "Home"; break;
        }
        xSemaphoreGiveRecursive(mutex_);
    }
    bool speaking = (Application::GetInstance().GetDeviceState() == kDeviceStateSpeaking);
    char body[256] = {};
    std::snprintf(body, sizeof(body),
                  "{\"terminal_id\":\"%s\",\"scene\":\"%s\",\"foreground\":true,\"speaking\":%s,\"book_id\":\"%s\",\"page\":%d,\"remote_ready\":false}",
                  dev_id.c_str(), scene_str, speaking ? "true" : "false", bid.c_str(), pg);
    http->SetTimeout(5000);
    http->SetKeepAlive(false);
    http->SetHeader("Authorization", "Bearer " + token);
    http->SetHeader("X-Pet-Device-Id", dev_id);
    http->SetHeader("Content-Type", "application/json");
    http->SetContent(std::string(body));
    int status = -1;
    if (auto opened = http->Open("POST", KID_PET_HUB_LAN_BASE "/v1/hub/presence"); opened) {
        auto st_res = http->GetStatusCode();
        if (st_res.has_value()) status = *st_res;
        http->Close();
    }
    if (status == 200 && !presence_ok_logged_.exchange(true)) {
        ESP_LOGI(TAG, "HUB_BOARD_PRESENCE_OK dev=%s scene=%s", dev_id.c_str(), scene_str);
    }
}

void AudioKidAppHost::RemoteSenderLoop() {
    char key[16] = {};
    while (true) {
        if (wifi_book_fetch_requested_.exchange(false)) {
            std::string bid;
            int pg = 1;
            if (mutex_ && xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) == pdTRUE) {
                bid = pending_wifi_book_id_;
                pg = pending_wifi_book_page_;
                pending_wifi_book_id_.clear();
                xSemaphoreGiveRecursive(mutex_);
            }
            if (!bid.empty()) {
                DownloadAndOpenWifiBook(bid, pg);
            }
        }
        if (mic_arb_pending_.load()) {
            FlushMicArbitration();
        }
        if (board_event_ready_.load()) {
            FlushBoardEvent();
        }
        int64_t now_us = esp_timer_get_time();
        if (presence_dirty_.exchange(false) || (now_us - last_presence_us_.load() > 10'000'000LL)) {
            last_presence_us_.store(now_us);
            ReportBoardPresence();
        }
        uint16_t audio_pg = wifi_audio_pending_page_.exchange(0);
        if (audio_pg > 0) {
            StreamWifiBookPageAudio(audio_pg, wifi_audio_gen_.load());
            continue;
        }
        if (!remote_key_queue_ || xQueueReceive(remote_key_queue_, key, pdMS_TO_TICKS(250)) != pdTRUE) {
            continue;
        }
        std::string dev_id;
        std::string token;
        if (!LoadHubCredentials(&dev_id, &token) || !HookOnline(nullptr)) {
            continue;
        }
        auto* network = Board::GetInstance().GetNetwork();
        if (!network) continue;
        auto http = network->CreateHttp(1);
        if (!http) continue;
        char body[128] = {};
        std::snprintf(body, sizeof(body), "{\"terminal_id\":\"%s\",\"key\":\"%s\"}",
                      dev_id.c_str(), key);
        http->SetTimeout(5000);
        http->SetKeepAlive(true);
        http->SetHeader("Authorization", "Bearer " + token);
        http->SetHeader("X-Pet-Device-Id", dev_id);
        http->SetHeader("Content-Type", "application/json");
        http->SetContent(std::string(body));
        int status = -1;
        if (auto opened = http->Open("POST", KID_PET_HUB_LAN_BASE "/v1/hub/remote"); opened) {
            auto st_res = http->GetStatusCode();
            if (st_res.has_value()) status = *st_res;
            http->Close();
        }
        ESP_LOGI(TAG, "HUB_REMOTE_SENT key=%s status=%d", key, status);
    }
}

void AudioKidAppHost::TickLoop() {
    uint32_t cred_poll_tick = 0;
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(250));
        if (!hub_creds_cached_.load() && (++cred_poll_tick % 8) == 0) {
            CacheHubCredentialsFromNvs();
        }
        RefreshClockAndBattery();
        // Activate zero-physical-key 5-button TV touch remote bar after 600 ms settle
        int64_t due = pending_banner_due_us_.load();
        if (due > 0 && esp_timer_get_time() >= due && tv_foreground_.load() && display_) {
            pending_banner_due_us_.store(0);
            display_->SetTvRemoteBar(true);
            ESP_LOGI(TAG, "TV companion active -> enabled 5-button touch remote bar");
        }
        if (!mutex_ || !display_) continue;
        if (xSemaphoreTakeRecursive(mutex_, pdMS_TO_TICKS(50)) != pdTRUE) continue;
        uint32_t now = NowMs();
        bool redraw = false;
        if (mode_ == SubMode::GameMenu && game_menu_.Active()) {
            auto out = game_menu_.Tick(now);
            if (out.finished) {
                GoHomeLocked();
                redraw = false;
            } else if (out.redraw) {
                redraw = true;
            }
        } else if (mode_ == SubMode::GamePlay && game_session_.Active()) {
            auto out = game_session_.Tick(now);
            if (out.finished) {
                OpenGameMenuLocked();
                redraw = false;
            } else if (out.redraw) {
                redraw = true;
            }
        } else if (mode_ == SubMode::PlayMini && play_session_.Active()) {
            auto out = play_session_.Tick(now);
            if (out.finished) {
                OpenGameMenuLocked();
                redraw = false;
            } else if (out.redraw) {
                redraw = true;
            }
        } else if (mode_ == SubMode::EnglishCards && english_session_.Active()) {
            auto out = english_session_.Tick(now);
            if (out.finished) {
                OpenGameMenuLocked(kid_app::ActivityCategory::English);
                redraw = false;
            } else if (out.redraw) {
                redraw = true;
            }
        } else if (mode_ == SubMode::Care && care_.Active()) {
            auto out = care_.Tick(now);
            if (out.finished) {
                GoHomeLocked();
                redraw = false;
            } else if (out.redraw) {
                redraw = true;
            }
        } else if (mode_ == SubMode::Parent && parent_menu_.IsOpen()) {
            auto act = parent_menu_.Tick(now);
            if (act == kid_app::ParentMenuAction::Exit) {
                GoHomeLocked();
                redraw = false;
            }
        }
        if (redraw) RenderCurrentLocked();
        xSemaphoreGiveRecursive(mutex_);
    }
}

void AudioKidAppHost::FillStatusLocked(kid_app::SceneModel* scene) const {
    if (!scene) return;
    time_t now = time(nullptr);
    struct tm tm_now = {};
    if (localtime_r(&now, &tm_now) && tm_now.tm_year >= (2025 - 1900)) {
        scene->status.hour = static_cast<uint8_t>(tm_now.tm_hour);
        scene->status.minute = static_cast<uint8_t>(tm_now.tm_min);
    }
    scene->status.network = HookOnline(nullptr) ? kid_app::NetworkState::Online
                                                : kid_app::NetworkState::Offline;
}

void AudioKidAppHost::RenderCurrentLocked() {
    if (!display_) return;
    kid_app::SceneModel scene{};
    switch (mode_) {
        case SubMode::Home:
            scene = kid_app::PetScenePresenter::Present(pet_snap_);
            scene.kind = kid_app::SceneKind::Home;
            scene.home_selection = home_menu_.Index();
            FillStatusLocked(&scene);
            active_scene_.store(kid_app::SceneKind::Home);
            display_->ShowPetScene(scene);
            return;
        case SubMode::Sleep:
            scene.kind = kid_app::SceneKind::Sleep;
            scene.emotion = kid_app::Emotion::Sleepy;
            scene.pose = kid_app::ScenePose::Zzz1;
            active_scene_.store(kid_app::SceneKind::Sleep);
            display_->ShowPetScene(scene);
            return;
        case SubMode::Shelf: {
            auto view = shelf_.View(recent_books_, 8, false);
            scene = kid_app::ShelfScene(view);
            active_scene_.store(kid_app::SceneKind::Shelf);
            display_->ShowPetScene(scene, shelf_.Count() > 3);
            return;
        }
        case SubMode::Reader: {
            if (reader_.Active()) {
                scene = reader_.Scene();
                active_scene_.store(kid_app::SceneKind::Reader);
                if (!reader_.AtEnd() && !reader_.Asking() && book_reader_pack_.Ready()) {
                    if (!book_grey_buf_) {
                        book_grey_buf_ = static_cast<uint8_t*>(
                            heap_caps_malloc(kBookGreyBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
                    }
                    constexpr size_t kPackedRowBytes = 16u * kid_app::ContentPackReader::kGreyRowBytes;
                    uint8_t* packed_row = static_cast<uint8_t*>(
                        heap_caps_malloc(kPackedRowBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
                    if (book_grey_buf_ && packed_row) {
                        bool ok = true;
                        for (uint16_t row = 0; row < 480; row += 16) {
                            if (!book_reader_pack_.Content().ReadGreyRows(
                                    reader_.View().page, row, 16, packed_row, kPackedRowBytes)) {
                                ok = false;
                                break;
                            }
                            static constexpr uint8_t kLvl[4] = {0, 85, 170, 255};
                            for (uint16_t dy = 0; dy < 16; ++dy) {
                                const uint8_t* pr = packed_row + static_cast<size_t>(dy) * kid_app::ContentPackReader::kGreyRowBytes;
                                uint8_t* dst = book_grey_buf_ + static_cast<size_t>(row + dy) * 800;
                                for (int bx = 0; bx < 200; ++bx) {
                                    uint8_t v = pr[bx];
                                    dst[bx * 4 + 0] = kLvl[(v >> 6) & 3];
                                    dst[bx * 4 + 1] = kLvl[(v >> 4) & 3];
                                    dst[bx * 4 + 2] = kLvl[(v >> 2) & 3];
                                    dst[bx * 4 + 3] = kLvl[v & 3];
                                }
                            }
                        }
                        heap_caps_free(packed_row);
                        if (ok) {
                            display_->ShowBookGreyFrame(book_grey_buf_, 800, 480, &scene);
                            return;
                        }
                    } else if (packed_row) {
                        heap_caps_free(packed_row);
                    }
                }
                display_->ShowPetScene(scene);
                return;
            }
            scene = kid_app::BookMissingScene(book_missing_);
            active_scene_.store(kid_app::SceneKind::Reader);
            display_->ShowPetScene(scene);
            return;
        }
        case SubMode::GameMenu:
            scene.kind = kid_app::SceneKind::Game;
            scene.game = game_menu_.View();
            active_scene_.store(kid_app::SceneKind::Game);
            display_->ShowPetScene(scene, true);
            return;
        case SubMode::GamePlay:
            scene.kind = kid_app::SceneKind::Game;
            scene.game = game_session_.View();
            active_scene_.store(kid_app::SceneKind::Game);
            display_->ShowPetScene(scene, false);
            return;
        case SubMode::PlayMini:
            scene.kind = kid_app::SceneKind::Game;
            scene.game = play_session_.View();
            active_scene_.store(kid_app::SceneKind::Game);
            display_->ShowPetScene(scene, false);
            return;
        case SubMode::EnglishCards:
            scene.kind = kid_app::SceneKind::Game;
            scene.game = english_session_.View();
            active_scene_.store(kid_app::SceneKind::Game);
            display_->ShowPetScene(scene, english_session_.CurrentMode() != kid_app::EnglishCardSession::Mode::Quiz);
            return;
        case SubMode::Care:
            scene.kind = kid_app::SceneKind::Care;
            scene.care = care_.View();
            active_scene_.store(kid_app::SceneKind::Care);
            display_->ShowPetScene(scene, scene.care.option_count >= 3);
            return;
        case SubMode::Parent:
        case SubMode::Link:
            scene.kind = kid_app::SceneKind::Parent;
            scene.parent = parent_menu_.View();
            if (mode_ == SubMode::Link) {
                scene.parent.page = kid_app::ParentPage::Link;
                scene.parent.link = sync_worker_.Link();
            }
            active_scene_.store(kid_app::SceneKind::Parent);
            display_->ShowPetScene(scene);
            return;
    }
}

void AudioKidAppHost::GoHomeLocked() {
    StopWifiBookAudio();
    story_pcm_.Stop();
    reader_.Close();
    game_menu_.Interrupt();
    game_session_.Interrupt();
    play_session_.Interrupt();
    english_session_.Interrupt();
    care_.Interrupt();
    parent_menu_.Close();
    mode_ = SubMode::Home;
    RenderCurrentLocked();
}

void AudioKidAppHost::OpenShelfLocked() {
    StopWifiBookAudio();
    if (shelf_.Count() >= 2) {
        shelf_.Enter(active_book_id_[0] ? active_book_id_ : nullptr);
        mode_ = SubMode::Shelf;
        RenderCurrentLocked();
    } else if (shelf_.Count() == 1) {
        OpenBookByIndex(0);
        RenderCurrentLocked();
    } else if (wifi_book_file_.Size() >= 96 && book_reader_pack_.Ready()) {
        if (kid_app::BuildBookOutline(book_reader_pack_.Content(), &book_outline_)) {
            book_missing_ = kid_app::BookMissing::None;
            reader_.Open(&book_outline_, NowMs(), kid_app::BookMissing::None, false, false);
            mode_ = SubMode::Reader;
            active_scene_.store(kid_app::SceneKind::Reader);
            RequestWifiBookAudio(1);
            RenderCurrentLocked();
            return;
        }
        mode_ = SubMode::Reader;
        reader_.Open(nullptr, NowMs(), kid_app::BookMissing::BadBook, false, false);
        RenderCurrentLocked();
    } else {
        mode_ = SubMode::Reader;
        reader_.Open(nullptr, NowMs(),
                     sd_mounted_.load() ? kid_app::BookMissing::NoBook : kid_app::BookMissing::NoCard,
                     false, false);
        RenderCurrentLocked();
    }
}

void AudioKidAppHost::OpenGameMenuLocked(kid_app::ActivityCategory cat) {
    game_session_.Interrupt();
    play_session_.Interrupt();
    english_session_.Interrupt();
    kid_app::GameMenuOutput out{};
    if (cat == kid_app::ActivityCategory::None) {
        out = game_menu_.Start(NowMs(), 0, kid_app::ActivityGroup::Play);
    } else {
        out = game_menu_.StartCategory(NowMs(), cat);
    }
    if (out.redraw) {
        mode_ = SubMode::GameMenu;
        RenderCurrentLocked();
    }
}

void AudioKidAppHost::LaunchGameChoiceLocked(kid_app::GameChoice choice) {
    using GC = kid_app::GameChoice;
    if (choice == GC::None) return;
    uint32_t now = NowMs();
    uint32_t seed = ++game_seed_ ^ now;

    // 1. Care & Sticker shortcuts
    if (choice == GC::Stickers) { OpenCareLocked(kid_app::CareKind::Album); return; }
    if (choice == GC::Feed)     { OpenCareLocked(kid_app::CareKind::Feed);  return; }
    if (choice == GC::Bath || choice == GC::HandWash) { OpenCareLocked(kid_app::CareKind::Bath); return; }
    if (choice == GC::Brush || choice == GC::ToothBrush) { OpenCareLocked(kid_app::CareKind::Brush); return; }
    if (choice == GC::Tickle)   { OpenCareLocked(kid_app::CareKind::Tickle); return; }
    if (choice == GC::Dress)    { OpenCareLocked(kid_app::CareKind::Dress); return; }
    if (choice == GC::Habit)    { OpenCareLocked(kid_app::CareKind::Habit); return; }
    if (choice == GC::Songs)    { OpenCareLocked(kid_app::CareKind::Bedsong); return; }

    // 2. English Picture-Audio Flashcards (built-in 48 words offline + auto KEP1 TF upgrade)
    if (kid_app::IsEnglishChoice(choice)) {
        auto cat = static_cast<kid_app::EnglishCategory>(
            static_cast<uint8_t>(choice) - static_cast<uint8_t>(GC::EngAnimals));
        kid_app::EnglishCardOutput eout{};
        if (english_session_.Start(cat, seed, now, &eout)) {
            mode_ = SubMode::EnglishCards;
            RenderCurrentLocked();
            return;
        }
    }

    // 3. PlaySession non-card mini games (Memory4/6, Maze, Dice, Tree, Statue, DayNight)
    auto to_play_game = [](GC c) -> kid_app::PlayGame {
        switch (c) {
            case GC::Memory4:  return kid_app::PlayGame::Memory4;
            case GC::Memory6:  return kid_app::PlayGame::Memory6;
            case GC::Maze:     return kid_app::PlayGame::Maze;
            case GC::Dice:     return kid_app::PlayGame::Dice;
            case GC::Tree:     return kid_app::PlayGame::Tree;
            case GC::Statue:   return kid_app::PlayGame::Statue;
            case GC::DayNight: return kid_app::PlayGame::DayNight;
            default:           return kid_app::PlayGame::None;
        }
    };
    kid_app::PlayGame pg = to_play_game(choice);
    if (pg != kid_app::PlayGame::None) {
        kid_app::GameOutput gout{};
        if (play_session_.Start(pg, seed, now, &gout)) {
            mode_ = SubMode::PlayMini;
            RenderCurrentLocked();
            return;
        }
    }

    // 4. Built-in 22 offline cognitive / math / logic / sound / safety card games (zero TF needed!)
    kid_app::GameKind gk = kid_app::GameKind::MatchShape;
    bool use_bank = true;
    switch (choice) {
        case GC::Shapes:
        case GC::ShapesStars:  gk = kid_app::GameKind::MatchShape;   break;
        case GC::Counting:
        case GC::PictureCount:
        case GC::CountPlus:    gk = kid_app::GameKind::Count;        break;
        case GC::SoundAnimals:
        case GC::AnimalSounds:
        case GC::SoundVehicles:
        case GC::SoundMusic:
        case GC::SoundHome:    gk = kid_app::GameKind::AnimalSound;  break;
        case GC::SizeCompare:  gk = kid_app::GameKind::BigSmall;     break;
        case GC::SpotDiff:     gk = kid_app::GameKind::SpotDiff;     break;
        case GC::MamaBaby:
        case GC::AnimalHabits: gk = kid_app::GameKind::MamaBaby;     break;
        case GC::SizeOrder:
        case GC::BlockTower:   gk = kid_app::GameKind::SizeOrder;    break;
        case GC::Pattern:      gk = kid_app::GameKind::Pattern;      break;
        case GC::Classify:     gk = kid_app::GameKind::Classify;     break;
        case GC::Shadow:       gk = kid_app::GameKind::Shadow;       break;
        case GC::LeftRight:    gk = kid_app::GameKind::LeftRight;    break;
        case GC::Clock:        gk = kid_app::GameKind::Clock;        break;
        case GC::Weather:      gk = kid_app::GameKind::Weather;      break;
        case GC::AddSub:       gk = kid_app::GameKind::AddSub;       break;
        case GC::CountCompare: gk = kid_app::GameKind::CountCompare; break;
        case GC::OddOneOut:    gk = kid_app::GameKind::OddOneOut;    break;
        case GC::HalfMatch:    gk = kid_app::GameKind::HalfMatch;    break;
        case GC::SequenceNext: gk = kid_app::GameKind::SequenceNext; break;
        case GC::WhereIsIt:    gk = kid_app::GameKind::WhereIsIt;    break;
        case GC::EmotionMatch: gk = kid_app::GameKind::EmotionMatch; break;
        case GC::DailySafety:
        case GC::GoodHabits:   gk = kid_app::GameKind::DailySafety;  break;
        default:               use_bank = false;                     break;
    }

    size_t pool_cnt = 0;
    const kid_app::GameRound* pool = use_bank ? kid_app::BuiltinGameBank(gk, &pool_cnt) : nullptr;
    if (!pool || pool_cnt == 0) {
        pool = kid_app::BuiltinGameRounds();
        pool_cnt = kid_app::BuiltinGameRoundCount();
    }
    kid_app::GameOutput gout{};
    if (game_session_.StartLesson(pool, pool_cnt, static_cast<uint16_t>(choice), seed, 5, true, now, &gout)) {
        mode_ = SubMode::GamePlay;
        RenderCurrentLocked();
    }
}

void AudioKidAppHost::OpenCareLocked(kid_app::CareKind kind) {
    kid_app::CareContext ctx{};
    ctx.day = cached_day_.load();
    ctx.bedtime_book = shelf_.Count() > 0;
    kid_app::CareOutput out{};
    if (care_.Start(kind, ctx, NowMs(), &out)) {
        mode_ = SubMode::Care;
        RenderCurrentLocked();
    }
}

void AudioKidAppHost::OpenParentLocked() {
    kid_app::ParentOverview ov{};
    parent_menu_.Open(pet_service_.ParentNow(), NowMs(), {}, ov);
    mode_ = SubMode::Parent;
    RenderCurrentLocked();
}

void AudioKidAppHost::OnKeyNext() {
    if (!mutex_) return;
    xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);
    switch (mode_) {
        case SubMode::Home:
            home_menu_.Select(static_cast<uint8_t>((home_menu_.Index() + 1) % kid_app::HomeMenu::kItemCount));
            RenderCurrentLocked();
            break;
        case SubMode::Shelf: {
            auto st = shelf_.OnInput(kid_app::InputKind::DialDown);
            if (st.publish) RenderCurrentLocked();
            break;
        }
        case SubMode::Reader: {
            auto st = reader_.OnInput(kid_app::InputKind::DialDown, NowMs());
            if (st.publish) {
                if (st.clip.kind == kid_app::BookClipKind::Page) {
                    if (story_pcm_.Ready()) story_pcm_.RequestPage(st.clip.page);
                    else if (wifi_book_file_.Size() >= 96) {
                        RequestWifiBookAudio(st.clip.page);
                        char pl[128] = {};
                        std::snprintf(pl, sizeof(pl), "{\"book_id\":\"%s\",\"page\":%u}",
                                      active_book_id_, static_cast<unsigned>(st.clip.page));
                        EnqueueBoardEvent("BOOK_PAGE", pl);
                    }
                }
                if (reader_.AtEnd() && wifi_book_file_.Size() >= 96 && !wifi_book_finish_sent_) {
                    wifi_book_finish_sent_ = true;
                    char pl[160] = {};
                    std::snprintf(pl, sizeof(pl), "{\"book_id\":\"%s\",\"title\":\"%s\"}",
                                  active_book_id_, active_book_id_);
                    EnqueueBoardEvent("BOOK_FINISH", pl);
                }
                presence_dirty_.store(true);
                RenderCurrentLocked();
            }
            break;
        }
        case SubMode::GameMenu: {
            auto out = game_menu_.Input(kid_app::GameInput::Down, NowMs());
            if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::GamePlay: {
            auto out = game_session_.Input(kid_app::GameInput::Down, NowMs());
            if (out.finished) OpenGameMenuLocked();
            else if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::PlayMini: {
            auto out = play_session_.Input(kid_app::GameInput::Down, NowMs());
            if (out.finished) OpenGameMenuLocked();
            else if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::EnglishCards: {
            auto out = english_session_.Input(kid_app::GameInput::Down, NowMs());
            if (out.finished) OpenGameMenuLocked(kid_app::ActivityCategory::English);
            else if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::Care: {
            auto out = care_.Input(kid_app::GameInput::Down, NowMs());
            if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::Parent:
            parent_menu_.OnInput(kid_app::InputKind::DialDown, NowMs());
            RenderCurrentLocked();
            break;
        case SubMode::Link:
        case SubMode::Sleep:
            GoHomeLocked();
            break;
    }
    xSemaphoreGiveRecursive(mutex_);
}

void AudioKidAppHost::OnKeyConfirm() {
    if (!mutex_) return;
    xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);
    switch (mode_) {
        case SubMode::Home: {
            auto item = home_menu_.Selected();
            if (item == kid_app::HomeItem::Chat) {
                Application::GetInstance().ToggleChatState();
            } else if (item == kid_app::HomeItem::Story) {
                OpenShelfLocked();
            } else if (item == kid_app::HomeItem::Game) {
                OpenGameMenuLocked();
            } else if (item == kid_app::HomeItem::Feed) {
                OpenCareLocked(kid_app::CareKind::Feed);
            } else if (item == kid_app::HomeItem::Sleep) {
                mode_ = SubMode::Sleep;
                RenderCurrentLocked();
            }
            break;
        }
        case SubMode::Shelf: {
            auto st = shelf_.OnInput(kid_app::InputKind::DialPress);
            if (st.pick) {
                OpenBookByIndex(st.index);
                RenderCurrentLocked();
            } else if (st.home) {
                GoHomeLocked();
            }
            break;
        }
        case SubMode::Reader: {
            auto st = reader_.OnInput(kid_app::InputKind::DialPress, NowMs());
            if (st.home) GoHomeLocked();
            else if (st.publish) {
                if (st.clip.kind == kid_app::BookClipKind::Page) {
                    if (story_pcm_.Ready()) story_pcm_.RequestPage(st.clip.page);
                    else if (wifi_book_file_.Size() >= 96) RequestWifiBookAudio(st.clip.page);
                }
                RenderCurrentLocked();
            }
            break;
        }
        case SubMode::GameMenu: {
            auto out = game_menu_.Input(kid_app::GameInput::Press, NowMs());
            if (out.finished) {
                GoHomeLocked();
            } else if (out.chosen != kid_app::GameChoice::None) {
                LaunchGameChoiceLocked(out.chosen);
            } else if (out.redraw) {
                RenderCurrentLocked();
            }
            break;
        }
        case SubMode::GamePlay: {
            auto out = game_session_.Input(kid_app::GameInput::Press, NowMs());
            if (out.finished) OpenGameMenuLocked();
            else if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::PlayMini: {
            auto out = play_session_.Input(kid_app::GameInput::Press, NowMs());
            if (out.finished) OpenGameMenuLocked();
            else if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::EnglishCards: {
            auto out = english_session_.Input(kid_app::GameInput::Press, NowMs());
            if (out.finished) OpenGameMenuLocked(kid_app::ActivityCategory::English);
            else if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::Care: {
            auto out = care_.Input(kid_app::GameInput::Press, NowMs());
            if (out.finished) GoHomeLocked();
            else if (out.redraw) RenderCurrentLocked();
            break;
        }
        case SubMode::Parent: {
            auto act = parent_menu_.OnInput(kid_app::InputKind::DialPress, NowMs());
            if (act == kid_app::ParentMenuAction::OpenLink) {
                mode_ = SubMode::Link;
                sync_worker_.BeginPairing();
                RenderCurrentLocked();
            } else if (act == kid_app::ParentMenuAction::Exit) {
                GoHomeLocked();
            } else {
                RenderCurrentLocked();
            }
            break;
        }
        case SubMode::Link:
        case SubMode::Sleep:
            GoHomeLocked();
            break;
    }
    xSemaphoreGiveRecursive(mutex_);
}

bool AudioKidAppHost::OnKeyBack() {
    if (!mutex_) return false;
    if (display_ && display_->CurrentViewMode() == Ed057tc2Display::ViewMode::Inkpad) {
        ExitInkpad();
        return true;
    }
    xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);
    bool handled = false;
    if (mode_ != SubMode::Home) {
        if (mode_ == SubMode::Link) {
            mode_ = SubMode::Parent;
            RenderCurrentLocked();
        } else if (mode_ == SubMode::Reader && shelf_.Count() >= 2) {
            story_pcm_.Stop();
            reader_.Close();
            OpenShelfLocked();
        } else if (mode_ == SubMode::GamePlay) {
            game_session_.Interrupt();
            OpenGameMenuLocked();
        } else if (mode_ == SubMode::PlayMini) {
            play_session_.Interrupt();
            OpenGameMenuLocked();
        } else if (mode_ == SubMode::EnglishCards) {
            auto out = english_session_.Input(kid_app::GameInput::Long, NowMs());
            if (out.finished || !english_session_.Active()) OpenGameMenuLocked(kid_app::ActivityCategory::English);
            else RenderCurrentLocked();
        } else if (mode_ == SubMode::GameMenu && game_menu_.Level() == kid_app::MenuLevel::Games) {
            auto out = game_menu_.Input(kid_app::GameInput::Long, NowMs());
            if (out.finished) GoHomeLocked();
            else RenderCurrentLocked();
        } else {
            GoHomeLocked();
        }
        handled = true;
    }
    xSemaphoreGiveRecursive(mutex_);
    return handled;
}

kid_app::VoiceScene AudioKidAppHost::CurrentVoiceScene() const {
    switch (mode_) {
        case SubMode::Reader: return kid_app::VoiceScene::Reader;
        case SubMode::GameMenu:
        case SubMode::GamePlay:
        case SubMode::PlayMini:
        case SubMode::EnglishCards:
        case SubMode::Care: return kid_app::VoiceScene::Game;
        case SubMode::Parent:
        case SubMode::Link: return kid_app::VoiceScene::Parent;
        case SubMode::Sleep: return kid_app::VoiceScene::Sleeping;
        default: return kid_app::VoiceScene::Home;
    }
}

const char* AudioKidAppHost::ExecuteVoiceAction(const char* action_name) {
    if (!action_name) {
        return "rejected";
    }
    if (std::strcmp(action_name, "open_inkpad") == 0) {
        OpenInkpad();
        return "done";
    }
    if (!kid_app::IsVoiceRequestAction(action_name)) {
        return "rejected";
    }
    kid_app::VoiceCommand cmd = kid_app::ParseVoiceCommand(action_name);
    if (!mutex_) return "busy";
    xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);

    const char* result = "done";
    using VC = kid_app::VoiceCommand;
    switch (cmd) {
        case VC::GoHome:
            GoHomeLocked();
            break;
        case VC::OpenReader:
            OpenShelfLocked();
            result = sd_mounted_.load() ? "done" : "no_book";
            break;
        case VC::PageNext:
            if (mode_ != SubMode::Reader) {
                result = "not_in_reader";
            } else {
                auto st = reader_.OnInput(kid_app::InputKind::DialDown, NowMs());
                if (st.publish) {
                    if (st.clip.kind == kid_app::BookClipKind::Page) {
                        if (story_pcm_.Ready()) story_pcm_.RequestPage(st.clip.page);
                        else if (wifi_book_file_.Size() >= 96) RequestWifiBookAudio(st.clip.page);
                    }
                    RenderCurrentLocked();
                }
            }
            break;
        case VC::PagePrev:
            if (mode_ != SubMode::Reader) {
                result = "not_in_reader";
            } else {
                auto st = reader_.OnInput(kid_app::InputKind::DialUp, NowMs());
                if (st.publish) {
                    if (st.clip.kind == kid_app::BookClipKind::Page) {
                        if (story_pcm_.Ready()) story_pcm_.RequestPage(st.clip.page);
                        else if (wifi_book_file_.Size() >= 96) RequestWifiBookAudio(st.clip.page);
                    }
                    RenderCurrentLocked();
                }
            }
            break;
        case VC::OpenGame:
            OpenGameMenuLocked(kid_app::ActivityCategory::None);
            break;
        case VC::OpenToday:
            OpenGameMenuLocked(kid_app::ActivityCategory::Today);
            break;
        case VC::OpenMove:
            OpenGameMenuLocked(kid_app::ActivityCategory::Move);
            break;
        case VC::OpenSound:
            OpenGameMenuLocked(kid_app::ActivityCategory::Sound);
            break;
        case VC::OpenEnglish:
        case VC::EngAnimals: case VC::EngFruits: case VC::EngFood: case VC::EngVehicles:
        case VC::EngBody: case VC::EngClothes: case VC::EngDaily: case VC::EngNature:
        case VC::EngColors: case VC::EngNumbers: case VC::EngActions: case VC::EngFeelings:
        case VC::EngSchool: case VC::EngSports: case VC::EngFamily:
            OpenGameMenuLocked(kid_app::ActivityCategory::English);
            break;
        case VC::OpenHanzi:
        case VC::OpenPoetry:
            OpenGameMenuLocked(kid_app::ActivityCategory::Today);
            break;
        case VC::OpenThinking:
        case VC::CourseCount: case VC::CourseCompare: case VC::CourseAddsub: case VC::CoursePattern:
        case VC::CourseSeq: case VC::CourseOdd: case VC::CourseClass: case VC::CourseSize:
        case VC::CourseShape: case VC::CourseHalf: case VC::CourseShadow: case VC::CourseWhere:
        case VC::CourseLr: case VC::CourseDiff: case VC::CourseMem: case VC::CourseMem6:
        case VC::CourseBaby: case VC::CourseClock: case VC::CourseWeath: case VC::CourseEmot:
        case VC::CourseSafe: case VC::CourseQuiz:
            OpenGameMenuLocked(kid_app::ActivityCategory::Courses);
            break;
        case VC::OpenCare:
        case VC::PetFeed:
            OpenCareLocked(kid_app::CareKind::Feed);
            break;
        case VC::PetGroom:
            OpenCareLocked(kid_app::CareKind::Brush);
            break;
        case VC::PetBath:
            OpenCareLocked(kid_app::CareKind::Bath);
            break;
        case VC::PetTickle:
            OpenCareLocked(kid_app::CareKind::Tickle);
            break;
        case VC::PetDress:
            OpenCareLocked(kid_app::CareKind::Dress);
            break;
        case VC::OpenAlbum:
            OpenCareLocked(kid_app::CareKind::Album);
            break;
        case VC::OpenDiary:
            OpenCareLocked(kid_app::CareKind::Diary);
            break;
        case VC::StartBrush:
            OpenCareLocked(kid_app::CareKind::Brush);
            break;
        case VC::StartWash:
            OpenCareLocked(kid_app::CareKind::Bath);
            break;
        case VC::SleepRequest:
            mode_ = SubMode::Sleep;
            RenderCurrentLocked();
            break;
        case VC::CancelSleep:
            if (mode_ == SubMode::Sleep) GoHomeLocked();
            break;
        case VC::TellJoke:
            if (display_) display_->PlayEasterEgg();
            break;
        case VC::PlaySong:
            OpenCareLocked(kid_app::CareKind::Bedsong);
            break;
        case VC::UiNext:
            OnKeyNext();
            break;
        case VC::UiPrev:
            if (mode_ == SubMode::Home) {
                home_menu_.Move(-1);
                RenderCurrentLocked();
            } else {
                OnKeyNext();
            }
            break;
        case VC::UiConfirm:
            OnKeyConfirm();
            break;
        case VC::UiBack:
            OnKeyBack();
            break;
        case VC::VolUp: {
            auto* codec = Board::GetInstance().GetAudioCodec();
            if (codec) codec->SetOutputVolume(std::min(100, codec->output_volume() + 10));
            break;
        }
        case VC::VolDown: {
            auto* codec = Board::GetInstance().GetAudioCodec();
            if (codec) codec->SetOutputVolume(std::max(10, codec->output_volume() - 10));
            break;
        }
        case VC::StopTalk:
            story_pcm_.Stop();
            break;
        default:
            result = "deferred";
            break;
    }

    xSemaphoreGiveRecursive(mutex_);
    return result;
}

void AudioKidAppHost::RegisterMcpTools() {
    McpServer::GetInstance().AddTool(
        "self.pet.request",
        "Fixed child voice command chosen by the server's command matcher; the pet decides whether to act.",
        PropertyList({Property("action", kPropertyTypeString).SetMaxLength(15)}),
        [this](const PropertyList& properties) -> ToolResult {
            const std::string action = properties["action"].value<std::string>();
            if (!kid_app::IsVoiceRequestAction(action.c_str())) {
                return std::unexpected(std::string("unknown action"));
            }
            const char* result = ExecuteVoiceAction(action.c_str());
            ESP_LOGI(TAG, "PET_VOICE_MCP name=%s result=%s", action.c_str(), result);
            char reply[64];
            std::snprintf(reply, sizeof(reply), "{\"action\":\"%s\",\"result\":\"%s\"}",
                          action.c_str(), result);
            return ReturnValue{std::string(reply)};
        });

    McpServer::GetInstance().AddTool(
        "self.pet.open_inkpad",
        "Open the 5.65-inch zero-flicker drawing pad (画画板) when the child says 我要画画 / 打开画画板.",
        PropertyList(),
        [this](const PropertyList&) -> ToolResult {
            OpenInkpad();
            return ReturnValue{std::string("{\"action\":\"open_inkpad\",\"result\":\"done\"}")};
        });
}

void AudioKidAppHost::OpenInkpad() {
    if (!mutex_ || !display_) return;
    xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);
    StopWifiBookAudio();
    story_pcm_.Stop();
    reader_.Close();
    game_menu_.Interrupt();
    care_.Interrupt();
    parent_menu_.Close();
    mode_ = SubMode::Home;
    xSemaphoreGiveRecursive(mutex_);
    display_->EnterInkpad();
    ESP_LOGI(TAG, "Opened zero-flicker Inkpad");
}

void AudioKidAppHost::ExitInkpad() {
    if (!display_) return;
    display_->ExitInkpad();
    if (!mutex_) return;
    xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);
    mode_ = SubMode::Home;
    RenderCurrentLocked();
    xSemaphoreGiveRecursive(mutex_);
}

void AudioKidAppHost::OnTouchEvent(const elan_touch::TouchEvent& ev) {
    if (!display_ || !mutex_) return;
    using GK = elan_touch::GestureKind;

    // 1. Zero-flicker Inkpad mode (strokes + 2-finger erase + top toolbar)
    if (display_->CurrentViewMode() == Ed057tc2Display::ViewMode::Inkpad) {
        if (ev.kind == GK::StrokeStart || ev.kind == GK::StrokeMove) {
            display_->InkpadDrawStroke(ev.prev_pt.x, ev.prev_pt.y, ev.pt.x, ev.pt.y);
            return;
        }
        if (ev.kind == GK::TwoFingerErase) {
            display_->InkpadEraseCircle(ev.pt.x, ev.pt.y, 16);
            return;
        }
        if (ev.kind == GK::Tap) {
            auto hit = elan_touch::HitTestInkpad(ev.pt);
            switch (hit) {
                case elan_touch::InkpadToolHit::Back:
                    ExitInkpad();
                    break;
                case elan_touch::InkpadToolHit::BrushFine:
                    display_->SetInkBrush(Ed057tc2Display::InkBrush::FineBlack);
                    break;
                case elan_touch::InkpadToolHit::BrushThick:
                    display_->SetInkBrush(Ed057tc2Display::InkBrush::ThickBlack);
                    break;
                case elan_touch::InkpadToolHit::BrushGray:
                    display_->SetInkBrush(Ed057tc2Display::InkBrush::SoftGray);
                    break;
                case elan_touch::InkpadToolHit::Clear:
                    display_->InkpadClearCanvas();
                    break;
                case elan_touch::InkpadToolHit::AiPraise:
                    if (inkpad_praise_cb_) inkpad_praise_cb_();
                    break;
                case elan_touch::InkpadToolHit::Canvas:
                    display_->InkpadDrawStroke(ev.pt.x, ev.pt.y, ev.pt.x, ev.pt.y);
                    break;
            }
        }
        return;
    }

    // Full LVGL chat/status view: tap anywhere to return to PetHome
    if (display_->CurrentViewMode() == Ed057tc2Display::ViewMode::FullLvgl) {
        if (ev.kind == GK::Tap) {
            display_->SetPetMode(true);
        }
        return;
    }

    // Photo preview: tap anywhere to dismiss early
    if (display_->CurrentViewMode() == Ed057tc2Display::ViewMode::PhotoPreview) {
        if (ev.kind == GK::Tap) {
            display_->SetPreviewImage(nullptr);
        }
        return;
    }

    xSemaphoreTakeRecursive(mutex_, portMAX_DELAY);

    switch (mode_) {
        case SubMode::Home: {
            // TV Companion Touch Remote mode: bottom 5 buttons + horizontal swipe control TV directly!
            if (IsTvRemoteActive()) {
                if (ev.kind == GK::SwipeLeft) {
                    SendRemoteKey("NEXT");
                    break;
                }
                if (ev.kind == GK::SwipeRight) {
                    SendRemoteKey("PREV");
                    break;
                }
                if (ev.kind == GK::Tap) {
                    auto rh = elan_touch::HitTestTvRemoteBar(ev.pt);
                    if (rh != elan_touch::TvRemoteHit::None) {
                        const char* rkey = "CONFIRM";
                        switch (rh) {
                            case elan_touch::TvRemoteHit::Back:    rkey = "BACK";    break;
                            case elan_touch::TvRemoteHit::Prev:    rkey = "PREV";    break;
                            case elan_touch::TvRemoteHit::Confirm: rkey = "CONFIRM"; break;
                            case elan_touch::TvRemoteHit::Pause:   rkey = "PAUSE";   break;
                            case elan_touch::TvRemoteHit::Next:    rkey = "NEXT";    break;
                            default: break;
                        }
                        ESP_LOGI(TAG, "TOUCH TV Remote tap -> %s", rkey);
                        SendRemoteKey(rkey);
                        break;
                    }
                }
            }
            if (ev.kind == GK::LongPress) {
                if (elan_touch::HitTestHome(ev.pt, display_->IsSubtitleActive()) == elan_touch::HomeHit::ParentZone) {
                    ESP_LOGI(TAG, "Touch 2s long-press top-right -> opening Parent Menu");
                    OpenParentLocked();
                }
                break;
            }
            if (ev.kind != GK::Tap) break;

            auto hit = elan_touch::HitTestHome(ev.pt, display_->IsSubtitleActive());
            ESP_LOGI(TAG, "TOUCH Home tap=(%d,%d) sub=%d hit=%d",
                     ev.pt.x, ev.pt.y, display_->IsSubtitleActive() ? 1 : 0, static_cast<int>(hit));
            if (hit == elan_touch::HomeHit::SubtitleBar) {
                xSemaphoreGiveRecursive(mutex_);
                display_->DismissSubtitleNow();
                return;
            }
            if (hit == elan_touch::HomeHit::ClockChat) {
                xSemaphoreGiveRecursive(mutex_);
                display_->ToggleChatView();
                return;
            }
            if (hit == elan_touch::HomeHit::CameraPill) {
                xSemaphoreGiveRecursive(mutex_);
                if (quick_photo_cb_) quick_photo_cb_();
                return;
            }
            if (hit == elan_touch::HomeHit::InkpadPill) {
                xSemaphoreGiveRecursive(mutex_);
                OpenInkpad();
                return;
            }
            if (hit == elan_touch::HomeHit::TreasurePill) {
                xSemaphoreGiveRecursive(mutex_);
                if (treasure_hunt_cb_) treasure_hunt_cb_();
                return;
            }
            if (hit == elan_touch::HomeHit::DailyPlanCastPill) {
                const bool tv_on = IsTvRemoteActive();
                xSemaphoreGiveRecursive(mutex_);
                if (tv_on) {
                    SendCastToTv("home", "", "");
                    display_->ShowVisionAnswerSubtitle("已投屏到客厅大电视！");
                } else if (daily_plan_cb_) {
                    daily_plan_cb_();
                }
                return;
            }
            if (hit == elan_touch::HomeHit::PetHead) {
                display_->PlayPetHeadPat();
                break;
            }
            if (hit == elan_touch::HomeHit::PetBelly) {
                display_->PlayPetBellyTickle();
                break;
            }
            if (hit >= elan_touch::HomeHit::DockSlot0 && hit <= elan_touch::HomeHit::DockSlot4) {
                uint8_t slot = static_cast<uint8_t>(hit) - static_cast<uint8_t>(elan_touch::HomeHit::DockSlot0);
                home_menu_.Select(slot);
                auto item = home_menu_.Selected();
                if (item == kid_app::HomeItem::Chat) {
                    RenderCurrentLocked();
                    xSemaphoreGiveRecursive(mutex_);
                    Application::GetInstance().ToggleChatState();
                    return;
                } else if (item == kid_app::HomeItem::Story) {
                    OpenShelfLocked();
                } else if (item == kid_app::HomeItem::Game) {
                    OpenGameMenuLocked();
                } else if (item == kid_app::HomeItem::Feed) {
                    OpenCareLocked(kid_app::CareKind::Feed);
                } else if (item == kid_app::HomeItem::Sleep) {
                    mode_ = SubMode::Sleep;
                    RenderCurrentLocked();
                }
            }
            break;
        }

        case SubMode::Shelf: {
            const bool multi = shelf_.Count() > 3;
            auto step_shelf_page = [&](int dir) {
                kid_app::InputKind k = dir > 0 ? kid_app::InputKind::DialDown : kid_app::InputKind::DialUp;
                bool pub = false;
                for (int i = 0; i < 3; ++i) {
                    pub |= shelf_.OnInput(k).publish;
                }
                if (pub) RenderCurrentLocked();
            };
            if (ev.kind == GK::SwipeLeft) {
                step_shelf_page(+1);
            } else if (ev.kind == GK::SwipeRight) {
                step_shelf_page(-1);
            } else if (ev.kind == GK::Tap) {
                if (elan_touch::HitTestTopLeftBack(ev.pt)) {
                    GoHomeLocked();
                    break;
                }
                if (multi) {
                    int pa = elan_touch::HitTestPageArrow(ev.pt);
                    if (pa != 0) {
                        step_shelf_page(pa);
                        break;
                    }
                }
                auto view = shelf_.View(recent_books_, 8, false);
                int vis = static_cast<int>(view.count);
                int col = elan_touch::HitTestOptionCards(ev.pt, vis > 0 ? vis : 3, 110, 430, multi);
                if (col >= 0) {
                    size_t book_idx = static_cast<size_t>(view.first) + static_cast<size_t>(col);
                    if (book_idx < shelf_.Count()) {
                        OpenBookByIndex(book_idx);
                        RenderCurrentLocked();
                    }
                }
            }
            break;
        }

        case SubMode::Reader: {
            // If no TF/Wi-Fi book is loaded (BookMissing screen), tap ANYWHERE returns cleanly Home!
            if (!reader_.Active()) {
                if (ev.kind == GK::Tap || ev.kind == GK::SwipeRight) {
                    GoHomeLocked();
                }
                break;
            }
            auto flip_page = [&](kid_app::InputKind dir) {
                auto st = reader_.OnInput(dir, NowMs());
                if (st.publish) {
                    if (st.clip.kind == kid_app::BookClipKind::Page) {
                        if (story_pcm_.Ready()) story_pcm_.RequestPage(st.clip.page);
                        else if (wifi_book_file_.Size() >= 96) {
                            RequestWifiBookAudio(st.clip.page);
                            char pl[128] = {};
                            std::snprintf(pl, sizeof(pl), "{\"book_id\":\"%s\",\"page\":%u}",
                                          active_book_id_, static_cast<unsigned>(st.clip.page));
                            EnqueueBoardEvent("BOOK_PAGE", pl);
                        }
                    }
                    if (reader_.AtEnd() && wifi_book_file_.Size() >= 96 && !wifi_book_finish_sent_) {
                        wifi_book_finish_sent_ = true;
                        char pl[160] = {};
                        std::snprintf(pl, sizeof(pl), "{\"book_id\":\"%s\",\"title\":\"%s\"}",
                                      active_book_id_, active_book_id_);
                        EnqueueBoardEvent("BOOK_FINISH", pl);
                    }
                    presence_dirty_.store(true);
                    RenderCurrentLocked();
                }
            };
            if (ev.kind == GK::SwipeLeft) {
                flip_page(kid_app::InputKind::DialDown);
            } else if (ev.kind == GK::SwipeRight) {
                flip_page(kid_app::InputKind::DialUp);
            } else if (ev.kind == GK::Tap) {
                auto hit = elan_touch::HitTestReader(ev.pt);
                if (hit == elan_touch::ReaderHit::BackTopLeft) {
                    OnKeyBack();
                } else if (hit == elan_touch::ReaderHit::CastTvTopRight) {
                    std::string bid = active_book_id_[0] ? std::string(active_book_id_) : latest_wifi_book_id_;
                    xSemaphoreGiveRecursive(mutex_);
                    SendCastToTv("book", bid.c_str(), bid.c_str());
                    display_->ShowVisionAnswerSubtitle("已把这本绘本投到客厅大电视！");
                    return;
                } else if (hit == elan_touch::ReaderHit::PrevPage) {
                    flip_page(kid_app::InputKind::DialUp);
                } else if (hit == elan_touch::ReaderHit::NextPage) {
                    flip_page(kid_app::InputKind::DialDown);
                } else {
                    OnKeyConfirm();
                }
            }
            break;
        }

        case SubMode::GameMenu: {
            if (ev.kind == GK::SwipeLeft) {
                auto out = game_menu_.PageStep(+1, NowMs());
                if (out.redraw) RenderCurrentLocked();
            } else if (ev.kind == GK::SwipeRight) {
                auto out = game_menu_.PageStep(-1, NowMs());
                if (out.redraw) RenderCurrentLocked();
            } else if (ev.kind == GK::Tap) {
                if (elan_touch::HitTestTopLeftBack(ev.pt)) {
                    OnKeyBack();
                    break;
                }
                int pa = elan_touch::HitTestPageArrow(ev.pt);
                if (pa != 0) {
                    auto out = game_menu_.PageStep(pa, NowMs());
                    if (out.redraw) RenderCurrentLocked();
                    break;
                }
                auto gv = game_menu_.View();
                int opts = gv.option_count > 0 ? static_cast<int>(gv.option_count) : 3;
                int slot = elan_touch::HitTestOptionCards(ev.pt, opts, 240, 440, true);
                if (slot >= 0) {
                    auto out = game_menu_.PickSlot(static_cast<uint8_t>(slot), NowMs());
                    ESP_LOGI(TAG, "TOUCH GameMenu PickSlot(%d) chosen=%d level_chg=%d redraw=%d",
                             slot, static_cast<int>(out.chosen), out.level_changed ? 1 : 0, out.redraw ? 1 : 0);
                    if (out.finished) {
                        GoHomeLocked();
                    } else if (out.chosen != kid_app::GameChoice::None) {
                        LaunchGameChoiceLocked(out.chosen);
                    } else if (out.redraw) {
                        RenderCurrentLocked();
                    }
                }
            }
            break;
        }

        case SubMode::GamePlay: {
            if (ev.kind == GK::Tap) {
                if (elan_touch::HitTestTopLeftBack(ev.pt)) {
                    game_session_.Interrupt();
                    OpenGameMenuLocked();
                    break;
                }
                auto gv = game_session_.View();
                int opts = static_cast<int>(gv.option_count);
                int slot = elan_touch::HitTestOptionCards(ev.pt, opts, 240, 440, false);
                if (slot >= 0) {
                    int cur = static_cast<int>(gv.highlight);
                    while (cur < slot) {
                        game_session_.Input(kid_app::GameInput::Down, NowMs());
                        ++cur;
                    }
                    while (cur > slot) {
                        game_session_.Input(kid_app::GameInput::Up, NowMs());
                        --cur;
                    }
                    auto out = game_session_.Input(kid_app::GameInput::Press, NowMs());
                    if (out.finished) OpenGameMenuLocked();
                    else if (out.redraw) RenderCurrentLocked();
                }
            }
            break;
        }

        case SubMode::PlayMini: {
            if (ev.kind == GK::Tap && elan_touch::HitTestTopLeftBack(ev.pt)) {
                play_session_.Interrupt();
                OpenGameMenuLocked();
                break;
            }
            auto gv = play_session_.View();
            auto pg = play_session_.Game();
            kid_app::GameOutput out{};
            if (pg == kid_app::PlayGame::Memory4 || pg == kid_app::PlayGame::Memory6) {
                if (ev.kind == GK::Tap) {
                    int tile = elan_touch::HitTestMemoryGrid(ev.pt, play_session_.Cols(), play_session_.Rows());
                    if (tile >= 0) {
                        out = play_session_.PickSlot(static_cast<uint8_t>(tile), NowMs());
                    }
                }
            } else if (pg == kid_app::PlayGame::Maze) {
                kid_app::Gesture g = kid_app::Gesture::None;
                if (ev.kind == GK::SwipeLeft) g = kid_app::Gesture::TiltLeft;
                else if (ev.kind == GK::SwipeRight) g = kid_app::Gesture::TiltRight;
                else if (ev.kind == GK::SwipeUp) g = kid_app::Gesture::TiltUp;
                else if (ev.kind == GK::SwipeDown) g = kid_app::Gesture::TiltDown;
                else if (ev.kind == GK::Tap) {
                    int d = elan_touch::HitTestMazeDirection(ev.pt);
                    if (d == 1) g = kid_app::Gesture::TiltUp;
                    else if (d == 2) g = kid_app::Gesture::TiltRight;
                    else if (d == 3) g = kid_app::Gesture::TiltDown;
                    else if (d == 4) g = kid_app::Gesture::TiltLeft;
                }
                if (g != kid_app::Gesture::None) {
                    out = play_session_.OnGesture(g, NowMs());
                    play_session_.OnGesture(kid_app::Gesture::Level, NowMs());
                }
            } else if (pg == kid_app::PlayGame::Dice || pg == kid_app::PlayGame::Tree) {
                if (ev.kind == GK::Tap) {
                    if (gv.option_count > 0) {
                        int slot = elan_touch::HitTestOptionCards(ev.pt, gv.option_count, 240, 440, false);
                        if (slot >= 0) out = play_session_.PickSlot(static_cast<uint8_t>(slot), NowMs());
                    } else {
                        out = play_session_.OnGesture(kid_app::Gesture::GentleShake, NowMs());
                    }
                }
            } else if (pg == kid_app::PlayGame::DayNight) {
                if (ev.kind == GK::Tap) {
                    static bool s_face_down = false;
                    s_face_down = !s_face_down;
                    out = play_session_.OnGesture(
                        s_face_down ? kid_app::Gesture::FaceDown : kid_app::Gesture::FaceUp, NowMs());
                }
            } else if (ev.kind == GK::Tap) {
                out = play_session_.Input(kid_app::GameInput::Press, NowMs());
            }
            if (out.finished) OpenGameMenuLocked();
            else if (out.redraw) RenderCurrentLocked();
            break;
        }

        case SubMode::EnglishCards: {
            const bool is_quiz = (english_session_.CurrentMode() == kid_app::EnglishCardSession::Mode::Quiz);
            if (ev.kind == GK::SwipeLeft) {
                auto out = english_session_.PageStep(+1, NowMs());
                if (out.redraw) RenderCurrentLocked();
            } else if (ev.kind == GK::SwipeRight) {
                auto out = english_session_.PageStep(-1, NowMs());
                if (out.redraw) RenderCurrentLocked();
            } else if (ev.kind == GK::Tap) {
                if (elan_touch::HitTestTopLeftBack(ev.pt)) {
                    auto out = english_session_.Input(kid_app::GameInput::Long, NowMs());
                    if (out.finished || !english_session_.Active()) {
                        OpenGameMenuLocked(kid_app::ActivityCategory::English);
                    } else {
                        RenderCurrentLocked();
                    }
                    break;
                }
                if (!is_quiz) {
                    int pa = elan_touch::HitTestPageArrow(ev.pt);
                    if (pa != 0) {
                        auto out = english_session_.PageStep(pa, NowMs());
                        if (out.redraw) RenderCurrentLocked();
                        break;
                    }
                }
                auto gv = english_session_.View();
                int opts = gv.option_count > 0 ? static_cast<int>(gv.option_count) : 3;
                int slot = elan_touch::HitTestOptionCards(ev.pt, opts, 240, 440, !is_quiz);
                if (slot >= 0) {
                    auto out = english_session_.PickVisibleOption(static_cast<uint8_t>(slot), NowMs());
                    if (out.finished) OpenGameMenuLocked(kid_app::ActivityCategory::English);
                    else if (out.redraw) RenderCurrentLocked();
                } else {
                    // Tapping top illustration area flips Chinese / replays current word
                    auto out = english_session_.Input(kid_app::GameInput::Press, NowMs());
                    if (out.finished) OpenGameMenuLocked(kid_app::ActivityCategory::English);
                    else if (out.redraw) RenderCurrentLocked();
                }
            }
            break;
        }

        case SubMode::Care: {
            auto cv = care_.View();
            const bool multi = cv.option_count >= 3;
            if (ev.kind == GK::SwipeLeft) {
                auto out = multi ? care_.PageStep(+1, NowMs()) : care_.Input(kid_app::GameInput::Down, NowMs());
                if (out.finished) GoHomeLocked();
                else if (out.redraw) RenderCurrentLocked();
            } else if (ev.kind == GK::SwipeRight) {
                auto out = multi ? care_.PageStep(-1, NowMs()) : care_.Input(kid_app::GameInput::Up, NowMs());
                if (out.finished) GoHomeLocked();
                else if (out.redraw) RenderCurrentLocked();
            } else if (ev.kind == GK::Tap) {
                if (elan_touch::HitTestTopLeftBack(ev.pt)) {
                    GoHomeLocked();
                    break;
                }
                if (care_.WantsMotion()) {
                    // Touch replacement for Bath / Tickle / Lull (zero IMU needed!)
                    kid_app::CareOutput out{};
                    if (care_.Kind() == kid_app::CareKind::Lull) {
                        out = care_.OnWindow(true, NowMs());
                    } else {
                        out = care_.OnGesture(kid_app::Gesture::GentleShake, NowMs());
                    }
                    if (out.finished) GoHomeLocked();
                    else if (out.redraw) RenderCurrentLocked();
                    break;
                }
                if (multi) {
                    int pa = elan_touch::HitTestPageArrow(ev.pt);
                    if (pa != 0) {
                        auto out = care_.PageStep(pa, NowMs());
                        if (out.finished) GoHomeLocked();
                        else if (out.redraw) RenderCurrentLocked();
                        break;
                    }
                }
                if (cv.option_count > 0) {
                    int slot = elan_touch::HitTestOptionCards(ev.pt, cv.option_count, 240, 440, multi);
                    if (slot >= 0) {
                        auto out = care_.PickSlot(static_cast<uint8_t>(slot), NowMs());
                        if (out.finished) GoHomeLocked();
                        else if (out.redraw) RenderCurrentLocked();
                        break;
                    }
                }
                auto out = care_.Input(kid_app::GameInput::Press, NowMs());
                if (out.finished) GoHomeLocked();
                else if (out.redraw) RenderCurrentLocked();
            }
            break;
        }

        case SubMode::Parent: {
            if (ev.kind != GK::Tap) break;
            auto ph = elan_touch::HitTestParent(ev.pt);
            switch (ph.kind) {
                case elan_touch::ParentHitKind::Back:
                    GoHomeLocked();
                    break;
                case elan_touch::ParentHitKind::TouchCalib:
                    xSemaphoreGiveRecursive(mutex_);
                    if (touch_calib_cb_) touch_calib_cb_();
                    return;
                case elan_touch::ParentHitKind::CleanRefresh:
                    xSemaphoreGiveRecursive(mutex_);
                    display_->TriggerCleanRefresh();
                    return;
                case elan_touch::ParentHitKind::OtaCheck:
                    xSemaphoreGiveRecursive(mutex_);
                    if (ota_check_cb_) ota_check_cb_();
                    return;
                case elan_touch::ParentHitKind::PrevPage:
                case elan_touch::ParentHitKind::NextPage: {
                    // Step 9 items forward or backward to switch between Parent pages 1 / 2 / 3
                    kid_app::InputKind dir = (ph.kind == elan_touch::ParentHitKind::NextPage)
                                                 ? kid_app::InputKind::DialDown
                                                 : kid_app::InputKind::DialUp;
                    for (int i = 0; i < kid_app::kParentRowsPerPage; ++i) {
                        parent_menu_.OnInput(dir, NowMs());
                    }
                    RenderCurrentLocked();
                    break;
                }
                case elan_touch::ParentHitKind::Row: {
                    uint8_t page = parent_menu_.Page();
                    uint8_t target = static_cast<uint8_t>(page * kid_app::kParentRowsPerPage + ph.row_slot);
                    if (target >= kid_app::kParentItemCount) break;
                    if (parent_menu_.Editing()) {
                        // Already editing a row: tapping same row saves, tapping above/below steps value
                        uint8_t cur = static_cast<uint8_t>(parent_menu_.Selected());
                        if (target == cur) {
                            auto act = parent_menu_.OnInput(kid_app::InputKind::DialPress, NowMs());
                            if (act == kid_app::ParentMenuAction::Exit) GoHomeLocked();
                            else RenderCurrentLocked();
                        } else {
                            parent_menu_.OnInput(target > cur ? kid_app::InputKind::DialDown
                                                              : kid_app::InputKind::DialUp,
                                                 NowMs());
                            RenderCurrentLocked();
                        }
                    } else {
                        uint8_t cur = static_cast<uint8_t>(parent_menu_.Selected());
                        int guard = 0;
                        while (cur < target && guard++ < 20) {
                            parent_menu_.OnInput(kid_app::InputKind::DialDown, NowMs());
                            cur = static_cast<uint8_t>(parent_menu_.Selected());
                        }
                        while (cur > target && guard++ < 20) {
                            parent_menu_.OnInput(kid_app::InputKind::DialUp, NowMs());
                            cur = static_cast<uint8_t>(parent_menu_.Selected());
                        }
                        auto act = parent_menu_.OnInput(kid_app::InputKind::DialPress, NowMs());
                        if (act == kid_app::ParentMenuAction::OpenLink) {
                            mode_ = SubMode::Link;
                            sync_worker_.BeginPairing();
                            RenderCurrentLocked();
                        } else if (act == kid_app::ParentMenuAction::Exit) {
                            GoHomeLocked();
                        } else {
                            RenderCurrentLocked();
                        }
                    }
                    break;
                }
                case elan_touch::ParentHitKind::None:
                    break;
            }
            break;
        }

        case SubMode::Link:
        case SubMode::Sleep: {
            if (ev.kind == GK::Tap) {
                GoHomeLocked();
            }
            break;
        }
    }

    xSemaphoreGiveRecursive(mutex_);
}
