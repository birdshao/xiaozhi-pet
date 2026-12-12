#include "kid_app/freertos_pet_display_worker.h"

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"

namespace kid_app {
namespace {
constexpr char kTag[] = "kid_epd";
constexpr TickType_t kPollTicks = pdMS_TO_TICKS(100);
constexpr TickType_t kFailureBackoffTicks = pdMS_TO_TICKS(1000);
constexpr uint32_t kWorkerStackBytes = 8192;
}  // namespace

bool FreertosPetDisplayWorker::Start(PetRenderCallback renderer, void* context,
                                     PetIdleCallback idle) {
    if (worker_ || !renderer) return false;
    renderer_ = renderer;
    idle_ = idle;
    context_ = context;
    // Prefer PSRAM stack (kid_epd only uses SDMMC, PSRAM frames, and static DMA bounce buffer).
    if (xTaskCreateWithCaps(&TaskEntry, "kid_epd", kWorkerStackBytes,
                            this, 2, &worker_,
                            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS &&
        xTaskCreate(&TaskEntry, "kid_epd", kWorkerStackBytes,
                    this, 2, &worker_) != pdPASS) {
        worker_ = nullptr;
        renderer_ = nullptr;
        idle_ = nullptr;
        context_ = nullptr;
        return false;
    }
    return true;
}

void FreertosPetDisplayWorker::TaskEntry(void* arg) {
    static_cast<FreertosPetDisplayWorker*>(arg)->TaskLoop();
}

void FreertosPetDisplayWorker::TaskLoop() {
    int64_t published_us = 0;
    for (;;) {
        if (!enabled_.load()) {
            vTaskDelay(kPollTicks);
            continue;
        }
        if (reset_before_next_frame_.exchange(false)) gate_.Reset();
        SceneModel next{};
        if (source_.Receive(&next, &published_us, kPollTicks)) gate_.Request(next);

        SceneModel requested{};
        const auto acquired_us = esp_timer_get_time();
        const auto now_ms = static_cast<uint64_t>(acquired_us / 1000);
        if (!gate_.Acquire(now_ms, &requested)) {
            if (idle_ && gate_.HasDisplayed() && !gate_.HasPending() && !gate_.Busy())
                idle_(gate_.LastDisplayed(), context_);
            continue;
        }

        // This is the ONLY place that may block on a slow ePaper operation.
        // The renderer must take the board's LVGL/EPD lock and must not call
        // back into PetController / audio / NVS. It must return completion.
        ESP_LOGI(kTag, "PET_DIAG_EPD_QUEUE wait_us=%lld", acquired_us - published_us);
        busy_.store(true);
        const bool success = renderer_(requested, context_);
        busy_.store(false);
        const auto completed_ms = static_cast<uint64_t>(esp_timer_get_time() / 1000);
        gate_.Complete(success, completed_ms);
        if (!success) {
            ESP_LOGW(kTag, "Physical ePaper refresh failed; backing off");
            vTaskDelay(kFailureBackoffTicks);
        }
    }
}

}  // namespace kid_app
