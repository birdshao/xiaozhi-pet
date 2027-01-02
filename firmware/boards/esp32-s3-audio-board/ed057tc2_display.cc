#include "ed057tc2_display.h"
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstring>
#include <ctime>
#include <initializer_list>
#include <new>
#include <string>
#include <utility>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_timer.h>
#include "esp_lvgl_port.h"
#include "lvgl_theme.h"

#define TAG "Ed057tc2Display"

namespace {

// 4-level partial dose constants (matching el057_waveform_core.h)
constexpr uint8_t kP0White = 0;
constexpr uint8_t kP1Light = 1;
constexpr uint8_t kP2Dark  = 2;
constexpr uint8_t kP3Black = 3;

constexpr int64_t kMinRefreshIntervalUs = 250'000;
constexpr uint32_t kAutoCleanEveryNPartials = 64;
constexpr int64_t kSubtitleHideUs = 12'000'000;
constexpr int64_t kPhotoPreviewDurationUs = 8'000'000;
constexpr int64_t kNightIdleSleepUs = 20'000'000;

constexpr int kSubtitleY = 352;
constexpr int kSubtitleH = 96;

// 5-point calibration crosshair targets matching Mr-Pian/EL057TD1_Driver touch_demo.c
constexpr int kCalibTargets[5][2] = {
    {42, 42}, {557, 42}, {557, 405}, {42, 405}, {300, 224}
};

inline uint8_t Rgb565Lum(uint16_t c) {
    uint8_t r = static_cast<uint8_t>(((c >> 11) & 0x1F) * 255 / 31);
    uint8_t g = static_cast<uint8_t>(((c >> 5) & 0x3F) * 255 / 63);
    uint8_t b = static_cast<uint8_t>((c & 0x1F) * 255 / 31);
    return static_cast<uint8_t>((r * 77 + g * 150 + b * 29) >> 8);
}

inline bool ContainsAny(const char* text, const char* const* needles, size_t count) {
    if (!text) return false;
    for (size_t i = 0; i < count; i++) {
        if (std::strstr(text, needles[i]) != nullptr) {
            return true;
        }
    }
    return false;
}

std::string TruncateUtf8(const std::string& s, size_t max_bytes) {
    if (s.size() <= max_bytes) return s;
    size_t len = max_bytes;
    while (len > 0 && (static_cast<uint8_t>(s[len]) & 0xC0) == 0x80) {
        --len;
    }
    return s.substr(0, len) + "...";
}

bool ParseClockString(const char* s, uint8_t& out_h, uint8_t& out_m) {
    if (!s || std::strlen(s) != 5 || s[2] != ':') return false;
    if (!std::isdigit(static_cast<unsigned char>(s[0])) ||
        !std::isdigit(static_cast<unsigned char>(s[1])) ||
        !std::isdigit(static_cast<unsigned char>(s[3])) ||
        !std::isdigit(static_cast<unsigned char>(s[4]))) {
        return false;
    }
    int h = (s[0] - '0') * 10 + (s[1] - '0');
    int m = (s[3] - '0') * 10 + (s[4] - '0');
    if (h < 0 || h > 23 || m < 0 || m > 59) return false;
    out_h = static_cast<uint8_t>(h);
    out_m = static_cast<uint8_t>(m);
    return true;
}

void MakePaperLightTheme(LvglTheme* theme) {
    if (!theme) return;
    theme->set_background_color(lv_color_hex(0xFFFFFF));
    theme->set_chat_background_color(lv_color_hex(0xFFFFFF));
    theme->set_text_color(lv_color_hex(0x000000));
    theme->set_border_color(lv_color_hex(0x000000));
    theme->set_user_bubble_color(lv_color_hex(0x000000));
    theme->set_assistant_bubble_color(lv_color_hex(0xFFFFFF));
    theme->set_system_bubble_color(lv_color_hex(0xFFFFFF));
    theme->set_system_text_color(lv_color_hex(0x000000));
    theme->set_low_battery_color(lv_color_hex(0x000000));
}

}  // namespace

Ed057tc2Display::Ed057tc2Display(int width, int height, const Ed057tc2Config& cfg)
    : LcdDisplay(nullptr, nullptr, width, height),
      cfg_(cfg),
      width_(width),
      height_(height) {
    auto* light = LvglThemeManager::GetInstance().GetTheme("light");
    MakePaperLightTheme(light);
    if (light) current_theme_ = light;

    buf_mutex_ = xSemaphoreCreateMutex();
    assert(buf_mutex_);

    stage_partial4_ = static_cast<uint8_t*>(heap_caps_calloc(el057::kPartialBytes, 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    tx_partial4_    = static_cast<uint8_t*>(heap_caps_calloc(el057::kPartialBytes, 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    prev_partial4_  = static_cast<uint8_t*>(heap_caps_calloc(el057::kPartialBytes, 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    stage_gray16_   = static_cast<uint8_t*>(heap_caps_malloc(el057::kGray16Bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    tx_gray16_      = static_cast<uint8_t*>(heap_caps_malloc(el057::kGray16Bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    inkpad_canvas_  = static_cast<uint8_t*>(heap_caps_calloc(el057::kPartialBytes, 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    void* frame_mem = heap_caps_malloc(sizeof(kid_app::MonoFrame), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    assert(stage_partial4_ && tx_partial4_ && prev_partial4_ && stage_gray16_ && tx_gray16_ && inkpad_canvas_ && frame_mem);
    pet_frame_ = new (frame_mem) kid_app::MonoFrame();
    std::memset(stage_gray16_, 0xFF, el057::kGray16Bytes);
    std::memset(tx_gray16_, 0xFF, el057::kGray16Bytes);

    El057HardwareConfig hw = {
        .cs_pin = cfg_.cs_pin,
        .sck_pin = cfg_.sck_pin,
        .mosi_pin = cfg_.mosi_pin,
        .dc_pin = cfg_.dc_pin,
        .rst_pin = cfg_.rst_pin,
        .busy_pin = cfg_.busy_pin,
        .spi_host = cfg_.spi_host,
        .pixel_spi_hz = cfg_.spi_hz,
        .reg_spi_hz = 1000000,
    };
    panel_ = std::make_unique<El057PanelDriver>(hw);
    bool panel_ok = panel_->Init();

    ESP_LOGI(TAG, "Initializing LVGL + Tuantuan (EL057TD1 v2 engine, %dx%d, panel_ok=%d, SPI %d Hz)",
             width_, height_, panel_ok ? 1 : 0, cfg_.spi_hz);
    lv_init();

    lvgl_port_cfg_t port_cfg = ESP_LVGL_PORT_INIT_CONFIG();
    port_cfg.task_priority = 2;
    port_cfg.timer_period_ms = 50;
    lvgl_port_init(&port_cfg);

    lvgl_port_lock(0);
    display_ = lv_display_create(width_, height_);
    lv_display_set_color_format(display_, LV_COLOR_FORMAT_RGB565);
    lv_display_set_flush_cb(display_, LvglFlushCb);
    lv_display_set_user_data(display_, this);

    const size_t lv_buf_bytes = static_cast<size_t>(width_) * height_ * sizeof(uint16_t);
    lv_fb_ = static_cast<uint16_t*>(heap_caps_malloc(lv_buf_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    assert(lv_fb_);
    std::memset(lv_fb_, 0xFF, lv_buf_bytes);
    lv_display_set_buffers(display_, lv_fb_, nullptr, lv_buf_bytes, LV_DISPLAY_RENDER_MODE_FULL);
    lvgl_port_unlock();

    // Render initial Tuantuan greeting right away via async worker
    scene_.kind = kid_app::SceneKind::Home;
    scene_.emotion = kid_app::Emotion::Happy;
    scene_.pose = kid_app::ScenePose::Wave;
    scene_.home_selection = 0;
    scene_.status.network = kid_app::NetworkState::Offline;
    SyncClockFromSystem();
    view_mode_.store(ViewMode::PetHome);

    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    BlitSceneToStage(scene_, false);
    xSemaphoreGive(buf_mutex_);

    xTaskCreatePinnedToCore(RefreshTaskEntry, "epd_refresh", 5120, this, 2, &refresh_task_, 1);
    SchedulePartialRefresh(true, false);

    last_interaction_us_.store(esp_timer_get_time());
    xTaskCreatePinnedToCore(AnimTaskEntry, "epd_anim", 4096, this, 1, &anim_task_, 1);

    esp_timer_create_args_t sub_args = {
        .callback = SubtitleHideTimerCb,
        .arg = this,
        .dispatch_method = ESP_TIMER_TASK,
        .name = "epd_sub_hide",
        .skip_unhandled_events = false,
    };
    esp_timer_create(&sub_args, &subtitle_hide_timer_);

    esp_timer_create_args_t refine_args = {
        .callback = BookRefineTimerCb,
        .arg = this,
        .dispatch_method = ESP_TIMER_TASK,
        .name = "epd_book_refine",
        .skip_unhandled_events = true,
    };
    esp_timer_create(&refine_args, &book_refine_timer_);

    SetupUI();
    ESP_LOGI(TAG, "EL057TD1 v2 display ready (HV auto-off, true 16-gray, 4-gray partial, Inkpad)");
}

Ed057tc2Display::~Ed057tc2Display() {
    if (book_refine_timer_) {
        esp_timer_stop(book_refine_timer_);
        esp_timer_delete(book_refine_timer_);
        book_refine_timer_ = nullptr;
    }
    if (subtitle_hide_timer_) {
        esp_timer_stop(subtitle_hide_timer_);
        esp_timer_delete(subtitle_hide_timer_);
        subtitle_hide_timer_ = nullptr;
    }
    if (anim_task_) {
        task_stop_.store(true);
        vTaskDelay(pdMS_TO_TICKS(150));
        anim_task_ = nullptr;
    }
    if (refresh_task_) {
        task_stop_.store(true);
        xTaskNotifyGive(refresh_task_);
        vTaskDelay(pdMS_TO_TICKS(120));
        refresh_task_ = nullptr;
    }
    panel_.reset();
    if (pet_frame_) {
        pet_frame_->~MonoFrame();
        heap_caps_free(pet_frame_);
    }
    if (stage_partial4_) heap_caps_free(stage_partial4_);
    if (tx_partial4_) heap_caps_free(tx_partial4_);
    if (prev_partial4_) heap_caps_free(prev_partial4_);
    if (stage_gray16_) heap_caps_free(stage_gray16_);
    if (tx_gray16_) heap_caps_free(tx_gray16_);
    if (inkpad_canvas_) heap_caps_free(inkpad_canvas_);
    if (buf_mutex_) vSemaphoreDelete(buf_mutex_);
}

// ============================================================================
// Refresh Scheduling & Worker Loop
// ============================================================================

void Ed057tc2Display::SchedulePartialRefresh(bool force, bool fast, el057::Rect dirty) {
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    if (pending_kind_ != PendingRefreshKind::CleanBipolar) {
        pending_kind_ = PendingRefreshKind::Partial4;
    }
    pending_dirty_rect_.Merge(dirty.Clamped());
    if (force) force_refresh_.store(true);
    if (fast) next_fast_req_.store(true);
    frame_dirty_.store(true);
    xSemaphoreGive(buf_mutex_);
    if (refresh_task_) xTaskNotifyGive(refresh_task_);
}

void Ed057tc2Display::ScheduleGray16Refresh() {
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    pending_kind_ = PendingRefreshKind::Gray16;
    force_refresh_.store(true);
    frame_dirty_.store(true);
    xSemaphoreGive(buf_mutex_);
    if (refresh_task_) xTaskNotifyGive(refresh_task_);
}

void Ed057tc2Display::ScheduleCleanRefresh() {
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    pending_kind_ = PendingRefreshKind::CleanBipolar;
    clean_refresh_req_.store(true);
    force_refresh_.store(true);
    frame_dirty_.store(true);
    xSemaphoreGive(buf_mutex_);
    if (refresh_task_) xTaskNotifyGive(refresh_task_);
}

void Ed057tc2Display::WaitRefreshSettled(int max_ms) {
    int64_t t0 = esp_timer_get_time();
    while ((frame_dirty_.load() || IsPanelBusy()) &&
           ((esp_timer_get_time() - t0) < static_cast<int64_t>(max_ms) * 1000LL)) {
        vTaskDelay(pdMS_TO_TICKS(15));
    }
}

el057::Rect Ed057tc2Display::ComputeDirtyRect(const uint8_t* a, const uint8_t* b) const {
    if (!has_prev_partial_) {
        return {0, 0, width_, height_};
    }
    int min_x = width_, min_y = height_, max_x = -1, max_y = -1;
    for (int y = 0; y < height_; ++y) {
        const uint8_t* ra = a + static_cast<size_t>(y) * el057::kRowPartialBytes;
        const uint8_t* rb = b + static_cast<size_t>(y) * el057::kRowPartialBytes;
        if (std::memcmp(ra, rb, el057::kRowPartialBytes) == 0) continue;
        if (y < min_y) min_y = y;
        if (y > max_y) max_y = y;
        for (size_t bx = 0; bx < el057::kRowPartialBytes; ++bx) {
            if (ra[bx] != rb[bx]) {
                int x0 = static_cast<int>(bx) * 4;
                if (x0 < min_x) min_x = x0;
                if (x0 + 3 > max_x) max_x = x0 + 3;
            }
        }
    }
    if (max_x < min_x || max_y < min_y) return {};
    return {min_x, min_y, max_x - min_x + 1, max_y - min_y + 1};
}

void Ed057tc2Display::RefreshTaskEntry(void* arg) {
    static_cast<Ed057tc2Display*>(arg)->RefreshTaskLoop();
    vTaskDelete(nullptr);
}

void Ed057tc2Display::RefreshTaskLoop() {
    while (!task_stop_.load()) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(500));
        if (task_stop_.load()) break;
        if (!frame_dirty_.load() && !clean_refresh_req_.load()) continue;

        bool use_fast = next_fast_req_.load() || fast_pacing_.load() ||
                        (view_mode_.load() == ViewMode::Inkpad);
        int64_t now = esp_timer_get_time();
        if (!use_fast && last_refresh_us_ != 0 && (now - last_refresh_us_) < kMinRefreshIntervalUs) {
            int64_t wait_ms = (kMinRefreshIntervalUs - (now - last_refresh_us_) + 999) / 1000;
            if (wait_ms > 0) vTaskDelay(pdMS_TO_TICKS(wait_ms));
        }
        if (task_stop_.load()) break;

        xSemaphoreTake(buf_mutex_, portMAX_DELAY);
        PendingRefreshKind kind = pending_kind_;
        el057::Rect req_dirty = pending_dirty_rect_;
        pending_dirty_rect_ = {};
        pending_kind_ = PendingRefreshKind::None;
        bool force = force_refresh_.exchange(false);
        bool clean = clean_refresh_req_.exchange(false);
        next_fast_req_.store(false);
        frame_dirty_.store(false);

        if (kind == PendingRefreshKind::Gray16) {
            std::memcpy(tx_gray16_, stage_gray16_, el057::kGray16Bytes);
        } else {
            const uint8_t* src = (view_mode_.load() == ViewMode::Inkpad) ? inkpad_canvas_ : stage_partial4_;
            std::memcpy(tx_partial4_, src, el057::kPartialBytes);
        }
        xSemaphoreGive(buf_mutex_);

        if (!panel_) continue;
        int64_t t0 = esp_timer_get_time();

        if (kind == PendingRefreshKind::Gray16) {
            bool ok = panel_->DrawGray16(tx_gray16_, el057::kGray16Bytes);
            has_prev_partial_ = false;  // Next Partial4 will cleanly re-establish baseline
            partial_streak_ = 0;
            last_refresh_us_ = esp_timer_get_time();
            ++refresh_count_;
            ESP_LOGI(TAG, "Refreshed GRAY16 in %lld ms (ok=%d, count=%u)",
                     (last_refresh_us_ - t0) / 1000, ok ? 1 : 0, static_cast<unsigned>(refresh_count_));
            continue;
        }

        bool recent_interaction = (t0 - last_interaction_us_.load()) < 60'000'000LL;
        bool do_clean = clean || (kind == PendingRefreshKind::CleanBipolar) ||
                        (view_mode_.load() != ViewMode::Inkpad &&
                         partial_streak_ >= kAutoCleanEveryNPartials && recent_interaction);
        if (do_clean) {
            panel_->ClearSolid(false);
            has_prev_partial_ = false;
            partial_streak_ = 0;
        }

        el057::Rect dirty = has_prev_partial_ ? ComputeDirtyRect(tx_partial4_, prev_partial4_)
                                              : el057::Rect{0, 0, width_, height_};
        if (dirty.Empty() && !force && !do_clean) {
            continue;
        }
        if (!req_dirty.Empty() && has_prev_partial_) {
            // Intersect or union? Use computed exact pixel diff so zero stale pixels remain!
            dirty = dirty.Clamped();
        }
        if (dirty.Empty()) {
            dirty = {0, 0, width_, height_};
        }

        bool ok = panel_->DrawPartial4(dirty, tx_partial4_, el057::kPartialBytes);
        if (ok) {
            std::memcpy(prev_partial4_, tx_partial4_, el057::kPartialBytes);
            has_prev_partial_ = true;
            ++partial_streak_;
        }
        last_refresh_us_ = esp_timer_get_time();
        ++refresh_count_;
        ESP_LOGI(TAG, "Refreshed PARTIAL4 in %lld ms (mode=%d, rect=[%d,%d %dx%d], clean=%d, streak=%u)",
                 (last_refresh_us_ - t0) / 1000,
                 static_cast<int>(view_mode_.load()),
                 dirty.x, dirty.y, dirty.w, dirty.h,
                 do_clean ? 1 : 0,
                 static_cast<unsigned>(partial_streak_));
    }
}

// ============================================================================
// 4-Gray Drawing Primitives
// ============================================================================

inline void Ed057tc2Display::SetPixelP4(uint8_t* buf, int x, int y, uint8_t p4) {
    if (!buf || x < 0 || x >= width_ || y < 0 || y >= height_) return;
    el057::SetPacked2(buf + static_cast<size_t>(y) * el057::kRowPartialBytes, x, p4 & 3u);
}

void Ed057tc2Display::ClearBufP4(uint8_t* buf, uint8_t p4) {
    if (!buf) return;
    uint8_t b = static_cast<uint8_t>(((p4 & 3u) << 6) | ((p4 & 3u) << 4) | ((p4 & 3u) << 2) | (p4 & 3u));
    std::memset(buf, b, el057::kPartialBytes);
}

inline void Ed057tc2Display::SetStagePixel(int x, int y, uint8_t p4) {
    SetPixelP4(stage_partial4_, x, y, p4);
}

void Ed057tc2Display::ClearStageBuf(uint8_t p4) {
    ClearBufP4(stage_partial4_, p4);
}

void Ed057tc2Display::FillRectP4(uint8_t* buf, int x, int y, int w, int h, uint8_t p4) {
    int x0 = std::max(0, x);
    int y0 = std::max(0, y);
    int x1 = std::min(width_, x + w);
    int y1 = std::min(height_, y + h);
    for (int py = y0; py < y1; ++py) {
        uint8_t* row = buf + static_cast<size_t>(py) * el057::kRowPartialBytes;
        for (int px = x0; px < x1; ++px) {
            el057::SetPacked2(row, px, p4);
        }
    }
}

void Ed057tc2Display::DrawRectBorderP4(uint8_t* buf, int x, int y, int w, int h, int thickness, uint8_t p4) {
    FillRectP4(buf, x, y, w, thickness, p4);
    FillRectP4(buf, x, y + h - thickness, w, thickness, p4);
    FillRectP4(buf, x, y, thickness, h, p4);
    FillRectP4(buf, x + w - thickness, y, thickness, h, p4);
}

void Ed057tc2Display::DrawCircleFilledP4(uint8_t* buf, int cx, int cy, int r, uint8_t p4) {
    int r2 = r * r;
    for (int dy = -r; dy <= r; ++dy) {
        for (int dx = -r; dx <= r; ++dx) {
            if (dx * dx + dy * dy <= r2) SetPixelP4(buf, cx + dx, cy + dy, p4);
        }
    }
}

void Ed057tc2Display::DrawCircleRingP4(uint8_t* buf, int cx, int cy, int r, int thickness, uint8_t p4) {
    int ro2 = r * r;
    int ri = std::max(0, r - thickness);
    int ri2 = ri * ri;
    for (int dy = -r; dy <= r; ++dy) {
        for (int dx = -r; dx <= r; ++dx) {
            int d2 = dx * dx + dy * dy;
            if (d2 <= ro2 && d2 >= ri2) SetPixelP4(buf, cx + dx, cy + dy, p4);
        }
    }
}

void Ed057tc2Display::DrawLineP4(uint8_t* buf, int x0, int y0, int x1, int y1, uint8_t p4, int thickness) {
    int steps = std::max(std::abs(x1 - x0), std::abs(y1 - y0));
    int hr = std::max(0, thickness / 2);
    if (steps == 0) {
        DrawCircleFilledP4(buf, x0, y0, hr, p4);
        return;
    }
    for (int i = 0; i <= steps; ++i) {
        int x = x0 + ((x1 - x0) * i) / steps;
        int y = y0 + ((y1 - y0) * i) / steps;
        DrawCircleFilledP4(buf, x, y, hr, p4);
    }
}

void Ed057tc2Display::DrawArcStage(int cx, int cy, int r, int deg0, int deg1, int thickness, uint8_t p4) {
    int hr = std::max(0, thickness / 2);
    constexpr float kDegToRad = 3.14159265f / 180.0f;
    for (int d = deg0; d <= deg1; d += 3) {
        float rad = d * kDegToRad;
        int px = cx + static_cast<int>(std::lround(std::cos(rad) * r));
        int py = cy + static_cast<int>(std::lround(std::sin(rad) * r));
        DrawCircleFilledP4(stage_partial4_, px, py, hr, p4);
    }
}

void Ed057tc2Display::DrawSparkleStage(int cx, int cy, int r, uint8_t p4) {
    DrawLineP4(stage_partial4_, cx - r, cy, cx + r, cy, p4, 2);
    DrawLineP4(stage_partial4_, cx, cy - r, cx, cy + r, p4, 2);
    int d = r / 2;
    DrawLineP4(stage_partial4_, cx - d, cy - d, cx + d, cy + d, p4, 1);
    DrawLineP4(stage_partial4_, cx + d, cy - d, cx - d, cy + d, p4, 1);
}

// Crisp floating Inkpad brush button pill in top-right safe area of Home [532..584, 58..110]
void Ed057tc2Display::DrawFloatingBrushBadgeStage() {
    constexpr int cx = 558, cy = 84, r = 26;
    DrawCircleFilledP4(stage_partial4_, cx, cy, r, kP0White);
    DrawCircleRingP4(stage_partial4_, cx, cy, r, 3, kP3Black);
    DrawLineP4(stage_partial4_, cx - 10, cy + 10, cx + 8, cy - 8, kP3Black, 5);
    DrawLineP4(stage_partial4_, cx + 6, cy - 6, cx + 11, cy - 11, kP2Dark, 3);
    DrawCircleFilledP4(stage_partial4_, cx - 11, cy + 11, 5, kP3Black);
    DrawLineP4(stage_partial4_, cx - 15, cy + 15, cx - 11, cy + 11, kP3Black, 3);
}

// Crisp floating OV2640 Camera button pill in top-left safe area of Home [16..68, 58..110]
// Replaces physical K3 short-press for zero-physical-key operation!
void Ed057tc2Display::DrawFloatingCameraBadgeStage() {
    constexpr int cx = 42, cy = 84, r = 26;
    DrawCircleFilledP4(stage_partial4_, cx, cy, r, kP0White);
    DrawCircleRingP4(stage_partial4_, cx, cy, r, 3, kP3Black);
    // Camera body + top viewfinder hump + lens ring
    FillRectP4(stage_partial4_, cx - 14, cy - 7, 28, 19, kP3Black);
    FillRectP4(stage_partial4_, cx - 7, cy - 12, 14, 6, kP3Black);
    DrawCircleFilledP4(stage_partial4_, cx, cy + 2, 7, kP0White);
    DrawCircleFilledP4(stage_partial4_, cx, cy + 2, 4, kP3Black);
    DrawCircleFilledP4(stage_partial4_, cx + 9, cy - 3, 2, kP0White);
}

// Floating OV2640 Treasure Hunt magnifying-glass pill on Home left [16..68, 144..196]
void Ed057tc2Display::DrawFloatingTreasureBadgeStage() {
    constexpr int cx = 42, cy = 170, r = 26;
    DrawCircleFilledP4(stage_partial4_, cx, cy, r, kP0White);
    DrawCircleRingP4(stage_partial4_, cx, cy, r, 3, kP3Black);
    // Magnifying glass lens + diagonal handle + sparkle dot
    DrawCircleRingP4(stage_partial4_, cx - 3, cy - 3, 10, 3, kP3Black);
    DrawLineP4(stage_partial4_, cx + 4, cy + 4, cx + 13, cy + 13, kP3Black, 5);
    DrawCircleFilledP4(stage_partial4_, cx - 6, cy - 6, 2, kP2Dark);
}

// Floating Daily Plan (standalone) / Cast-to-TV (companion) pill on Home right [532..584, 144..196]
void Ed057tc2Display::DrawFloatingPlanOrCastBadgeStage() {
    constexpr int cx = 558, cy = 170, r = 26;
    DrawCircleFilledP4(stage_partial4_, cx, cy, r, kP0White);
    DrawCircleRingP4(stage_partial4_, cx, cy, r, 3, kP3Black);
    if (tv_remote_bar_active_.load()) {
        // TV screen outline + upward cast arrow
        DrawRectBorderP4(stage_partial4_, cx - 13, cy - 10, 26, 17, 3, kP3Black);
        DrawLineP4(stage_partial4_, cx - 7, cy + 11, cx + 7, cy + 11, kP3Black, 3);
        DrawLineP4(stage_partial4_, cx, cy + 4, cx, cy - 6, kP3Black, 3);
        DrawLineP4(stage_partial4_, cx, cy - 6, cx - 5, cy - 1, kP3Black, 3);
        DrawLineP4(stage_partial4_, cx, cy - 6, cx + 5, cy - 1, kP3Black, 3);
    } else {
        // Daily Growth Plan star + checklist lines
        DrawSparkleStage(cx - 5, cy - 5, 8, kP3Black);
        DrawLineP4(stage_partial4_, cx + 4, cy - 6, cx + 13, cy - 6, kP3Black, 3);
        DrawLineP4(stage_partial4_, cx - 10, cy + 6, cx + 13, cy + 6, kP3Black, 3);
        DrawLineP4(stage_partial4_, cx - 10, cy + 12, cx + 7, cy + 12, kP2Dark, 3);
    }
}

// Top-right Cast-to-TV pill in Reader [514..594, 6..46]
void Ed057tc2Display::DrawReaderCastBadgeStage() {
    FillRectP4(stage_partial4_, 514, 6, 80, 40, kP0White);
    DrawRectBorderP4(stage_partial4_, 514, 6, 80, 40, 3, kP3Black);
    // TV monitor + cast arrow inside pill
    DrawRectBorderP4(stage_partial4_, 534, 13, 38, 22, 3, kP3Black);
    DrawLineP4(stage_partial4_, 544, 39, 562, 39, kP3Black, 3);
    DrawLineP4(stage_partial4_, 553, 31, 553, 19, kP3Black, 3);
    DrawLineP4(stage_partial4_, 553, 19, 547, 24, kP3Black, 3);
    DrawLineP4(stage_partial4_, 553, 19, 559, 24, kP3Black, 3);
}

// Unified visible "< 返回" rounded touch pill at top-left [6..86, 6..46] for ALL sub-pages
void Ed057tc2Display::DrawSubpageBackBadgeStage() {
    FillRectP4(stage_partial4_, 6, 6, 80, 40, kP0White);
    DrawRectBorderP4(stage_partial4_, 6, 6, 80, 40, 3, kP3Black);
    // Bold left arrow + home bar
    DrawLineP4(stage_partial4_, 22, 26, 66, 26, kP3Black, 4);
    DrawLineP4(stage_partial4_, 22, 26, 36, 15, kP3Black, 4);
    DrawLineP4(stage_partial4_, 22, 26, 36, 37, kP3Black, 4);
}

// Visible left "<" and right ">" page-turn chevrons for multi-page menus & shelf
void Ed057tc2Display::DrawPageTurnArrowsStage() {
    // Left chevron pill [4..42, 305..385]
    FillRectP4(stage_partial4_, 4, 305, 38, 80, kP0White);
    DrawRectBorderP4(stage_partial4_, 4, 305, 38, 80, 3, kP3Black);
    DrawLineP4(stage_partial4_, 14, 345, 30, 327, kP3Black, 4);
    DrawLineP4(stage_partial4_, 14, 345, 30, 363, kP3Black, 4);

    // Right chevron pill [558..596, 305..385]
    FillRectP4(stage_partial4_, 558, 305, 38, 80, kP0White);
    DrawRectBorderP4(stage_partial4_, 558, 305, 38, 80, 3, kP3Black);
    DrawLineP4(stage_partial4_, 586, 345, 570, 327, kP3Black, 4);
    DrawLineP4(stage_partial4_, 586, 345, 570, 363, kP3Black, 4);
}

// Parent Menu bottom 54px touch bar [y=394..447]: 5 equal 120px icon buttons:
// [0..119] Prev | [120..239] Next | [240..359] TouchCalib | [360..479] Clean | [480..599] OTA Check
void Ed057tc2Display::DrawParentBottomBarStage() {
    constexpr int y0 = 394;
    constexpr int h = 54;
    FillRectP4(stage_partial4_, 0, y0, width_, h, kP0White);
    FillRectP4(stage_partial4_, 0, y0, width_, 2, kP3Black);
    for (int i = 0; i < 5; ++i) {
        int bx = i * 120;
        DrawRectBorderP4(stage_partial4_, bx + 4, y0 + 5, 112, h - 9, 2, kP3Black);
        int cx = bx + 60;
        int cy = y0 + h / 2 + 1;
        if (i == 0) {
            // Prev page (<)
            DrawLineP4(stage_partial4_, cx - 14, cy, cx + 12, cy, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx - 14, cy, cx - 2, cy - 11, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx - 14, cy, cx - 2, cy + 11, kP3Black, 4);
        } else if (i == 1) {
            // Next page (>)
            DrawLineP4(stage_partial4_, cx + 14, cy, cx - 12, cy, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx + 14, cy, cx + 2, cy - 11, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx + 14, cy, cx + 2, cy + 11, kP3Black, 4);
        } else if (i == 2) {
            // 5-point Touch Calibration crosshair icon
            DrawCircleRingP4(stage_partial4_, cx, cy, 12, 3, kP3Black);
            DrawLineP4(stage_partial4_, cx - 16, cy, cx + 16, cy, kP3Black, 2);
            DrawLineP4(stage_partial4_, cx, cy - 16, cx, cy + 16, kP3Black, 2);
            DrawCircleFilledP4(stage_partial4_, cx, cy, 3, kP3Black);
        } else if (i == 3) {
            // Clean bipolar refresh icon
            DrawCircleRingP4(stage_partial4_, cx, cy, 12, 3, kP3Black);
            FillRectP4(stage_partial4_, cx + 3, cy - 13, 12, 12, kP0White);
            DrawLineP4(stage_partial4_, cx + 4, cy - 11, cx + 13, cy - 4, kP3Black, 3);
            DrawLineP4(stage_partial4_, cx + 13, cy - 11, cx + 13, cy - 4, kP3Black, 3);
        } else {
            // Wi-Fi OTA Check downward arrow into tray
            DrawLineP4(stage_partial4_, cx, cy - 14, cx, cy + 6, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx, cy + 6, cx - 9, cy - 2, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx, cy + 6, cx + 9, cy - 2, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx - 14, cy + 12, cx + 14, cy + 12, kP3Black, 4);
            DrawLineP4(stage_partial4_, cx - 14, cy + 7, cx - 14, cy + 12, kP3Black, 3);
            DrawLineP4(stage_partial4_, cx + 14, cy + 7, cx + 14, cy + 12, kP3Black, 3);
        }
    }
}

// TV Companion bottom 5-button touch remote bar [y=356..447]:
// [0..119] BACK | [120..239] PREV | [240..359] CONFIRM | [360..479] PAUSE | [480..599] NEXT
void Ed057tc2Display::DrawTvRemoteBarStage() {
    constexpr int y0 = 356;
    constexpr int h = 92;
    FillRectP4(stage_partial4_, 0, y0, width_, h, kP0White);
    FillRectP4(stage_partial4_, 0, y0, width_, 3, kP3Black);
    for (int i = 0; i < 5; ++i) {
        int bx = i * 120;
        bool accent = (i == 2);  // Highlight CONFIRM in center
        if (accent) {
            FillRectP4(stage_partial4_, bx + 6, y0 + 9, 108, h - 16, kP3Black);
            DrawRectBorderP4(stage_partial4_, bx + 10, y0 + 13, 100, h - 24, 2, kP0White);
        } else {
            DrawRectBorderP4(stage_partial4_, bx + 6, y0 + 9, 108, h - 16, 3, kP3Black);
        }
        int cx = bx + 60;
        int cy = y0 + h / 2 + 1;
        uint8_t fg = accent ? kP0White : kP3Black;
        if (i == 0) {
            // BACK (<--)
            DrawLineP4(stage_partial4_, cx - 18, cy, cx + 18, cy, fg, 5);
            DrawLineP4(stage_partial4_, cx - 18, cy, cx - 4, cy - 13, fg, 5);
            DrawLineP4(stage_partial4_, cx - 18, cy, cx - 4, cy + 13, fg, 5);
        } else if (i == 1) {
            // PREV (|<)
            FillRectP4(stage_partial4_, cx - 18, cy - 15, 5, 30, fg);
            DrawLineP4(stage_partial4_, cx - 10, cy, cx + 14, cy - 15, fg, 5);
            DrawLineP4(stage_partial4_, cx - 10, cy, cx + 14, cy + 15, fg, 5);
            DrawLineP4(stage_partial4_, cx + 14, cy - 15, cx + 14, cy + 15, fg, 5);
        } else if (i == 2) {
            // CONFIRM (bold checkmark)
            DrawLineP4(stage_partial4_, cx - 18, cy + 1, cx - 5, cy + 14, fg, 6);
            DrawLineP4(stage_partial4_, cx - 5, cy + 14, cx + 19, cy - 13, fg, 6);
        } else if (i == 3) {
            // PAUSE (||)
            FillRectP4(stage_partial4_, cx - 14, cy - 16, 9, 32, fg);
            FillRectP4(stage_partial4_, cx + 5, cy - 16, 9, 32, fg);
        } else {
            // NEXT (>|)
            FillRectP4(stage_partial4_, cx + 13, cy - 15, 5, 30, fg);
            DrawLineP4(stage_partial4_, cx + 10, cy, cx - 14, cy - 15, fg, 5);
            DrawLineP4(stage_partial4_, cx + 10, cy, cx - 14, cy + 15, fg, 5);
            DrawLineP4(stage_partial4_, cx - 14, cy - 15, cx - 14, cy + 15, fg, 5);
        }
    }
}

// Caller must hold buf_mutex_
void Ed057tc2Display::DrawVoiceFxOverlay(VoiceFx fx, uint8_t phase) {
    if (fx == VoiceFx::Listening) {
        const int base_r = 148 + (phase % 3) * 16;
        DrawArcStage(300, 190, base_r, 145, 215, 3, kP3Black);
        DrawArcStage(300, 190, base_r, -35, 35, 3, kP3Black);
        if (phase >= 1) {
            DrawArcStage(300, 190, base_r + 22, 152, 208, 2, kP2Dark);
            DrawArcStage(300, 190, base_r + 22, -28, 28, 2, kP2Dark);
        }
    } else if (fx == VoiceFx::Thinking) {
        const int bx = 468, by = 92;
        DrawCircleFilledP4(stage_partial4_, bx - 30, by + 26, 4, kP3Black);
        DrawCircleFilledP4(stage_partial4_, bx - 20, by + 16, 6, kP3Black);
        DrawCircleFilledP4(stage_partial4_, bx, by, 26, kP0White);
        DrawCircleRingP4(stage_partial4_, bx, by, 26, 3, kP3Black);
        for (int i = 0; i < 3; i++) {
            int dx = (i - 1) * 14;
            int dy = (i == (phase % 3)) ? -5 : 2;
            int r = (i == (phase % 3)) ? 5 : 3;
            DrawCircleFilledP4(stage_partial4_, bx + dx, by + dy, r, kP3Black);
        }
    } else if (fx == VoiceFx::Speaking) {
        static constexpr int kHeights[3][3] = {
            {14, 30, 18},
            {28, 16, 34},
            {18, 36, 14},
        };
        const int* h = kHeights[phase % 3];
        for (int i = 0; i < 3; i++) {
            int lx = 96 - i * 16;
            int rx = 504 + i * 16;
            int hh = h[i];
            DrawLineP4(stage_partial4_, lx, 196 - hh, lx, 196 + hh, kP3Black, 5);
            DrawLineP4(stage_partial4_, rx, 196 - hh, rx, 196 + hh, kP3Black, 5);
        }
    }
    if (spark_on_.load()) {
        DrawSparkleStage(92, 92, 10, kP3Black);
        DrawSparkleStage(512, 118, 8, kP3Black);
    }
}

// Caller must hold buf_mutex_
void Ed057tc2Display::DrawShutterFrame(int inset) {
    ClearStageBuf(kP0White);
    const int x0 = 16 + inset;
    const int y0 = 20 + inset;
    const int x1 = width_ - 17 - inset;
    const int y1 = height_ - 21 - inset;
    const int corner = 44;
    DrawLineP4(stage_partial4_, x0, y0, x0 + corner, y0, kP3Black, 4);
    DrawLineP4(stage_partial4_, x0, y0, x0, y0 + corner, kP3Black, 4);
    DrawLineP4(stage_partial4_, x1 - corner, y0, x1, y0, kP3Black, 4);
    DrawLineP4(stage_partial4_, x1, y0, x1, y0 + corner, kP3Black, 4);
    DrawLineP4(stage_partial4_, x0, y1, x0 + corner, y1, kP3Black, 4);
    DrawLineP4(stage_partial4_, x0, y1 - corner, x0, y1, kP3Black, 4);
    DrawLineP4(stage_partial4_, x1 - corner, y1, x1, y1, kP3Black, 4);
    DrawLineP4(stage_partial4_, x1, y1 - corner, x1, y1, kP3Black, 4);
    int cx = width_ / 2, cy = height_ / 2;
    DrawCircleRingP4(stage_partial4_, cx, cy, 18 - (inset / 6), 3, kP3Black);
    DrawLineP4(stage_partial4_, cx - 28, cy, cx - 10, cy, kP3Black, 2);
    DrawLineP4(stage_partial4_, cx + 10, cy, cx + 28, cy, kP3Black, 2);
    DrawLineP4(stage_partial4_, cx, cy - 28, cx, cy - 10, kP3Black, 2);
    DrawLineP4(stage_partial4_, cx, cy + 10, cx, cy + 28, kP3Black, 2);
}

// Caller must hold buf_mutex_
void Ed057tc2Display::DrawSubtitleExpandHalfFrame() {
    FillRectP4(stage_partial4_, 0, kSubtitleY, width_, kSubtitleH, kP0White);
    const int x0 = 60, x1 = width_ - 61;
    const int y0 = kSubtitleY + 24, y1 = y0 + 48;
    DrawRectBorderP4(stage_partial4_, x0, y0, x1 - x0 + 1, y1 - y0 + 1, 2, kP3Black);
    for (int i = -1; i <= 1; i++) {
        DrawCircleFilledP4(stage_partial4_, width_ / 2 + i * 24, (y0 + y1) / 2, 4, kP3Black);
    }
}

uint32_t Ed057tc2Display::NextRand() {
    uint32_t x = anim_rng_;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    anim_rng_ = x;
    return x;
}

// ============================================================================
// Zero-Flicker 4-Gray Inkpad Implementation
// ============================================================================

// Caller must hold buf_mutex_
void Ed057tc2Display::DrawInkpadToolbarLocked() {
    // 6 equal 100px-wide kid-friendly icon buttons across [0..599, 0..47]
    FillRectP4(inkpad_canvas_, 0, 0, width_, kInkpadToolbarH, kP0White);
    FillRectP4(inkpad_canvas_, 0, kInkpadToolbarH - 2, width_, 2, kP3Black);

    InkBrush active_brush = ink_brush_.load();
    for (int i = 0; i < 6; ++i) {
        int bx = i * 100;
        bool selected = (i == 1 && active_brush == InkBrush::FineBlack) ||
                        (i == 2 && active_brush == InkBrush::ThickBlack) ||
                        (i == 3 && active_brush == InkBrush::SoftGray);
        if (selected) {
            FillRectP4(inkpad_canvas_, bx + 3, 3, 94, kInkpadToolbarH - 8, kP1Light);
            DrawRectBorderP4(inkpad_canvas_, bx + 3, 3, 94, kInkpadToolbarH - 8, 3, kP3Black);
        } else {
            DrawRectBorderP4(inkpad_canvas_, bx + 4, 4, 92, kInkpadToolbarH - 10, 2, kP2Dark);
        }
        int cx = bx + 50;
        int cy = (kInkpadToolbarH - 2) / 2;
        if (i == 0) {
            // Back left arrow (<--)
            DrawLineP4(inkpad_canvas_, cx - 14, cy, cx + 14, cy, kP3Black, 4);
            DrawLineP4(inkpad_canvas_, cx - 14, cy, cx - 2, cy - 10, kP3Black, 4);
            DrawLineP4(inkpad_canvas_, cx - 14, cy, cx - 2, cy + 10, kP3Black, 4);
        } else if (i == 1) {
            // Fine black brush dot
            DrawCircleFilledP4(inkpad_canvas_, cx, cy, 4, kP3Black);
            DrawCircleRingP4(inkpad_canvas_, cx, cy, 12, 2, kP2Dark);
        } else if (i == 2) {
            // Thick black brush dot
            DrawCircleFilledP4(inkpad_canvas_, cx, cy, 11, kP3Black);
        } else if (i == 3) {
            // Soft gray 4-gray brush dot
            DrawCircleFilledP4(inkpad_canvas_, cx, cy, 10, kP2Dark);
            DrawCircleRingP4(inkpad_canvas_, cx, cy, 13, 2, kP3Black);
        } else if (i == 4) {
            // Clear canvas (X inside square)
            DrawRectBorderP4(inkpad_canvas_, cx - 12, cy - 11, 24, 22, 2, kP3Black);
            DrawLineP4(inkpad_canvas_, cx - 7, cy - 6, cx + 7, cy + 6, kP3Black, 3);
            DrawLineP4(inkpad_canvas_, cx + 7, cy - 6, cx - 7, cy + 6, kP3Black, 3);
        } else if (i == 5) {
            // AI Praise ("给团团看": cute sparkle + heart/star)
            DrawCircleFilledP4(inkpad_canvas_, cx - 6, cy - 4, 6, kP3Black);
            DrawCircleFilledP4(inkpad_canvas_, cx + 6, cy - 4, 6, kP3Black);
            DrawLineP4(inkpad_canvas_, cx - 11, cy - 1, cx, cy + 11, kP3Black, 5);
            DrawLineP4(inkpad_canvas_, cx + 11, cy - 1, cx, cy + 11, kP3Black, 5);
            DrawLineP4(inkpad_canvas_, cx - 6, cy, cx + 6, cy, kP3Black, 6);
        }
    }
}

void Ed057tc2Display::EnterInkpad() {
    last_interaction_us_.store(esp_timer_get_time());
    night_sleep_active_.store(false);
    voice_fx_.store(VoiceFx::None);
    if (book_refine_timer_) esp_timer_stop(book_refine_timer_);
    {
        DisplayLockGuard lock(this);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    view_mode_.store(ViewMode::Inkpad);
    ClearBufP4(inkpad_canvas_, kP0White);
    inkpad_stroke_count_.store(0);
    DrawInkpadToolbarLocked();
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, true, {0, 0, width_, height_});
    ESP_LOGI(TAG, "Entered zero-flicker 4-gray Inkpad mode");
}

void Ed057tc2Display::ExitInkpad() {
    if (view_mode_.load() != ViewMode::Inkpad) return;
    if (panel_) {
        // Repay residual partial dose cleanly when leaving Inkpad
        panel_->RepayPartial();
    }
    view_mode_.store(ViewMode::PetHome);
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    has_prev_partial_ = false;
    BlitSceneToStage(scene_, subtitle_active_.load());
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, false);
    ESP_LOGI(TAG, "Exited Inkpad mode (dose repaid)");
}

void Ed057tc2Display::SetInkBrush(InkBrush brush) {
    ink_brush_.store(brush);
    if (view_mode_.load() != ViewMode::Inkpad) return;
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    DrawInkpadToolbarLocked();
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, true, {0, 0, width_, kInkpadToolbarH});
}

void Ed057tc2Display::InkpadDrawStroke(int x0, int y0, int x1, int y1) {
    if (view_mode_.load() != ViewMode::Inkpad) return;
    last_interaction_us_.store(esp_timer_get_time());

    InkBrush br = ink_brush_.load();
    int radius = (br == InkBrush::FineBlack) ? 2 : (br == InkBrush::ThickBlack ? 5 : 4);
    uint8_t p4 = (br == InkBrush::SoftGray) ? kP2Dark : kP3Black;

    int min_y = kInkpadToolbarH + radius;
    y0 = std::clamp(y0, min_y, height_ - 1);
    y1 = std::clamp(y1, min_y, height_ - 1);
    x0 = std::clamp(x0, 0, width_ - 1);
    x1 = std::clamp(x1, 0, width_ - 1);

    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    DrawLineP4(inkpad_canvas_, x0, y0, x1, y1, p4, radius * 2);
    inkpad_stroke_count_.fetch_add(1);
    xSemaphoreGive(buf_mutex_);

    int rx0 = std::max(0, std::min(x0, x1) - radius - 2);
    int ry0 = std::max(kInkpadToolbarH, std::min(y0, y1) - radius - 2);
    int rx1 = std::min(width_, std::max(x0, x1) + radius + 3);
    int ry1 = std::min(height_, std::max(y0, y1) + radius + 3);
    SchedulePartialRefresh(false, true, {rx0, ry0, rx1 - rx0, ry1 - ry0});
}

void Ed057tc2Display::InkpadEraseCircle(int cx, int cy, int radius) {
    if (view_mode_.load() != ViewMode::Inkpad) return;
    last_interaction_us_.store(esp_timer_get_time());
    if (cy < kInkpadToolbarH) return;

    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    int r2 = radius * radius;
    for (int dy = -radius; dy <= radius; ++dy) {
        int py = cy + dy;
        if (py < kInkpadToolbarH || py >= height_) continue;
        for (int dx = -radius; dx <= radius; ++dx) {
            int px = cx + dx;
            if (px < 0 || px >= width_) continue;
            if (dx * dx + dy * dy <= r2) {
                SetPixelP4(inkpad_canvas_, px, py, kP0White);
            }
        }
    }
    xSemaphoreGive(buf_mutex_);

    int rx0 = std::max(0, cx - radius - 1);
    int ry0 = std::max(kInkpadToolbarH, cy - radius - 1);
    int rx1 = std::min(width_, cx + radius + 2);
    int ry1 = std::min(height_, cy + radius + 2);
    SchedulePartialRefresh(false, true, {rx0, ry0, rx1 - rx0, ry1 - ry0});
}

void Ed057tc2Display::InkpadClearCanvas() {
    if (view_mode_.load() != ViewMode::Inkpad) return;
    last_interaction_us_.store(esp_timer_get_time());
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    FillRectP4(inkpad_canvas_, 0, kInkpadToolbarH, width_, kInkpadCanvasH, kP0White);
    inkpad_stroke_count_.store(0);
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, true, {0, kInkpadToolbarH, width_, kInkpadCanvasH});
}

bool Ed057tc2Display::ExportInkpadGray8(uint8_t* out_600x400, size_t out_len) const {
    constexpr size_t kNeed = static_cast<size_t>(kInkpadCanvasW) * kInkpadCanvasH;
    if (!out_600x400 || out_len < kNeed || !inkpad_canvas_) return false;
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    for (int y = 0; y < kInkpadCanvasH; ++y) {
        const uint8_t* src_row =
            inkpad_canvas_ + static_cast<size_t>(y + kInkpadToolbarH) * el057::kRowPartialBytes;
        uint8_t* dst_row = out_600x400 + static_cast<size_t>(y) * kInkpadCanvasW;
        for (int x = 0; x < kInkpadCanvasW; ++x) {
            dst_row[x] = el057::Partial4ToLum8(el057::GetPacked2(src_row, x));
        }
    }
    xSemaphoreGive(buf_mutex_);
    return true;
}

void Ed057tc2Display::ShowInkpadStatusBanner(const std::string& text) {
    if (text.empty()) return;
    ShowVisionAnswerSubtitle(text);
}

// ============================================================================
// 5-Point Touch Calibration UI
// ============================================================================

void Ed057tc2Display::ShowTouchCalibrateStep(int step_0_to_4, bool retry_hint) {
    int idx = std::clamp(step_0_to_4, 0, 4);
    view_mode_.store(ViewMode::TouchCalibrate);
    voice_fx_.store(VoiceFx::None);
    {
        DisplayLockGuard lock(this);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    ClearStageBuf(kP0White);
    // Draw clean progress dots in center so user knows which of 5 points is active
    for (int i = 0; i < 5; ++i) {
        int px = width_ / 2 + (i - 2) * 32;
        int py = height_ / 2 + 64;
        if (i < idx) {
            DrawCircleFilledP4(stage_partial4_, px, py, 8, kP3Black);
        } else if (i == idx) {
            DrawCircleRingP4(stage_partial4_, px, py, 10, 3, kP3Black);
            DrawCircleFilledP4(stage_partial4_, px, py, 4, kP3Black);
        } else {
            DrawCircleRingP4(stage_partial4_, px, py, 8, 2, kP2Dark);
        }
    }
    if (retry_hint) {
        // Bold center warning ring indicating previous calibration was invalid
        DrawRectBorderP4(stage_partial4_, width_ / 2 - 90, height_ / 2 + 92, 180, 14, 3, kP3Black);
    }
    // Draw active crosshair target
    int tx = kCalibTargets[idx][0];
    int ty = kCalibTargets[idx][1];
    DrawCircleRingP4(stage_partial4_, tx, ty, 20, 3, kP3Black);
    DrawLineP4(stage_partial4_, tx - 28, ty, tx + 28, ty, kP3Black, 3);
    DrawLineP4(stage_partial4_, tx, ty - 28, tx, ty + 28, kP3Black, 3);
    DrawCircleFilledP4(stage_partial4_, tx, ty, 4, kP3Black);
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, true);
}

void Ed057tc2Display::FinishTouchCalibrate(bool success) {
    view_mode_.store(ViewMode::PetHome);
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    BlitSceneToStage(scene_, false);
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, false);
    if (success) {
        ShowVisionAnswerSubtitle("触摸校准完成啦，现在可以开心点屏幕啦！");
    } else {
        ShowVisionAnswerSubtitle("触摸校准已取消");
    }
}

// ============================================================================
// Scene & LVGL Blitting (4-Gray)
// ============================================================================

void Ed057tc2Display::BlitMonoRegion(const kid_app::MonoFrame& src,
                                     int sx0, int sy0, int sw, int sh,
                                     int dst_x, int dst_y, int dst_w, int dst_h,
                                     int black_num, int black_den) {
    for (int dy = 0; dy < dst_h; dy++) {
        int py = dst_y + dy;
        if (py < 0 || py >= height_) continue;
        int y0 = sy0 + (dy * sh) / dst_h;
        int y1 = sy0 + ((dy + 1) * sh) / dst_h;
        if (y1 <= y0) y1 = y0 + 1;
        if (y1 > kid_app::MonoFrame::kHeight) y1 = kid_app::MonoFrame::kHeight;

        uint8_t* row = stage_partial4_ + static_cast<size_t>(py) * el057::kRowPartialBytes;
        for (int dx = 0; dx < dst_w; dx++) {
            int px = dst_x + dx;
            if (px < 0 || px >= width_) continue;
            int x0 = sx0 + (dx * sw) / dst_w;
            int x1 = sx0 + ((dx + 1) * sw) / dst_w;
            if (x1 <= x0) x1 = x0 + 1;
            if (x1 > kid_app::MonoFrame::kWidth) x1 = kid_app::MonoFrame::kWidth;

            int blacks = 0;
            int total = 0;
            for (int sy = y0; sy < y1; sy++) {
                for (int sx = x0; sx < x1; sx++) {
                    if (src.IsBlack(sx, sy)) blacks++;
                    total++;
                }
            }
            // Crisp 1-bit UI maps cleanly to P3/P0 so micro-animations stay single-pass (~170ms)!
            uint8_t p4 = (blacks * black_den >= total * black_num) ? kP3Black : kP0White;
            el057::SetPacked2(row, px, p4);
        }
    }
}

void Ed057tc2Display::BlitSubtitleRowsFromLvFb() {
    if (!lv_fb_) return;
    for (int y = kSubtitleY; y < height_; y++) {
        const uint16_t* src_row = lv_fb_ + static_cast<size_t>(y) * width_;
        uint8_t* dst_row = stage_partial4_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
        for (int x = 0; x < width_; ++x) {
            uint8_t lum = Rgb565Lum(src_row[x]);
            uint8_t p4 = (lum < 140) ? kP3Black : kP0White;
            el057::SetPacked2(dst_row, x, p4);
        }
    }
}

// Caller must hold buf_mutex_
void Ed057tc2Display::BlitSceneToStage(const kid_app::SceneModel& scene, bool include_subtitle) {
    kid_app::SceneComposer::Render(scene, *pet_frame_);

    // Erase the rotary-dial hint capsule on Home / Shelf / Game / Care
    if (scene.kind == kid_app::SceneKind::Home ||
        scene.kind == kid_app::SceneKind::Shelf ||
        scene.kind == kid_app::SceneKind::Game ||
        scene.kind == kid_app::SceneKind::Care) {
        int max_sy = (scene.kind == kid_app::SceneKind::Shelf) ? 140 : 220;
        for (int sy = 44; sy <= max_sy; sy++) {
            for (int sx = 700; sx < kid_app::MonoFrame::kWidth; sx++) {
                pet_frame_->SetPixel(sx, sy, false);
            }
        }
    }

    if (scene.kind == kid_app::SceneKind::Home) {
        ClearStageBuf(kP0White);
        BlitMonoRegion(*pet_frame_, 0, 0, 248, 40, 4, 2, 224, 36, 1, 3);
        BlitMonoRegion(*pet_frame_, 632, 0, 168, 40, 444, 2, 152, 36, 1, 3);
        BlitMonoRegion(*pet_frame_, 60, 40, 680, 340, 6, 46, 588, 294, 2, 5);
        // Zero-physical-key floating action badges flanking TuanTuan
        DrawFloatingCameraBadgeStage();
        DrawFloatingBrushBadgeStage();
        DrawFloatingTreasureBadgeStage();
        DrawFloatingPlanOrCastBadgeStage();
        DrawVoiceFxOverlay(voice_fx_.load(), fx_phase_.load());
        if (tv_remote_bar_active_.load()) {
            DrawTvRemoteBarStage();
        } else if (include_subtitle && lv_fb_) {
            BlitSubtitleRowsFromLvFb();
        } else {
            BlitMonoRegion(*pet_frame_, 0, 380, 800, 100, 0, 360, 600, 88, 2, 5);
        }
    } else if (scene.kind == kid_app::SceneKind::Sleep) {
        FillRectP4(stage_partial4_, 0, 0, width_, 44, kP3Black);
        FillRectP4(stage_partial4_, 0, 404, width_, height_ - 404, kP0White);
        BlitMonoRegion(*pet_frame_, 0, 0, 800, 480, 0, 44, 600, 360, 1, 2);
    } else if (scene.kind == kid_app::SceneKind::Parent) {
        // Parent menu fits cleanly above dedicated 54px bottom touch toolbar (Prev/Next/Calib/Clean)
        ClearStageBuf(kP0White);
        BlitMonoRegion(*pet_frame_, 0, 0, 800, 480, 0, 10, 600, 380, 2, 5);
        DrawSubpageBackBadgeStage();
        DrawParentBottomBarStage();
    } else {
        // Reader / Shelf / Game / Care: near-full-screen balanced mapping + visible touch chrome
        ClearStageBuf(kP0White);
        BlitMonoRegion(*pet_frame_, 0, 0, 800, 480, 0, 14, 600, 420, 2, 5);
        DrawSubpageBackBadgeStage();
        if (scene.kind == kid_app::SceneKind::Reader) {
            DrawReaderCastBadgeStage();
        }
        if (show_page_arrows_.load()) {
            DrawPageTurnArrowsStage();
        }
    }
}

// Caller must hold buf_mutex_ — true 4-level hardware grayscale LVGL!
void Ed057tc2Display::CompositeLvglToStage4Gray() {
    if (!lv_fb_) return;
    for (int y = 0; y < height_; y++) {
        const uint16_t* src_row = lv_fb_ + static_cast<size_t>(y) * width_;
        uint8_t* dst_row = stage_partial4_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
        for (int x = 0; x < width_; ++x) {
            uint8_t lum = Rgb565Lum(src_row[x]);
            el057::SetPacked2(dst_row, x, el057::Lum8ToPartial4(lum));
        }
    }
}

// ============================================================================
// Book Grey Frame (True 16-Gray + Rapid-Flip Debounce!)
// ============================================================================

void Ed057tc2Display::BookRefineTimerCb(void* arg) {
    static_cast<Ed057tc2Display*>(arg)->OnBookRefineTimer();
}

void Ed057tc2Display::OnBookRefineTimer() {
    if (view_mode_.load() != ViewMode::PetHome || scene_.kind != kid_app::SceneKind::Reader) {
        return;
    }
    if (!book_gray16_ready_.load()) return;
    int64_t now_ms = esp_timer_get_time() / 1000;
    if (book_flip_gov_.ShouldRefineNow(now_ms)) {
        book_flip_gov_.MarkRefined();
        ESP_LOGI(TAG, "Rapid book flip settled -> refining current page to true 16-gray");
        ScheduleGray16Refresh();
    }
}

void Ed057tc2Display::ShowBookGreyFrame(const uint8_t* grey, int src_w, int src_h,
                                        const kid_app::SceneModel* overlay_scene) {
    if (!grey || src_w <= 0 || src_h <= 0) return;
    if (overlay_scene) {
        scene_ = *overlay_scene;
    }
    view_mode_.store(ViewMode::PetHome);
    last_interaction_us_.store(esp_timer_get_time());

    const int dst_w = width_;
    const int dst_h = height_;

    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    // Always populate BOTH stage_gray16_ (true 16-level) and stage_partial4_ (true 4-level)
    // using crisp area-averaged downsampling (800x480 -> 600x448) so either mode looks awesome!
    for (int dy = 0; dy < dst_h; ++dy) {
        int sy0 = (dy * src_h) / dst_h;
        int sy1 = std::max(sy0 + 1, ((dy + 1) * src_h) / dst_h);
        if (sy1 > src_h) sy1 = src_h;
        uint8_t* g16_row = stage_gray16_ + static_cast<size_t>(dy) * el057::kRowPackedBytes;
        uint8_t* p4_row  = stage_partial4_ + static_cast<size_t>(dy) * el057::kRowPartialBytes;

        for (int dx = 0; dx < dst_w; ++dx) {
            int sx0 = (dx * src_w) / dst_w;
            int sx1 = std::max(sx0 + 1, ((dx + 1) * src_w) / dst_w);
            if (sx1 > src_w) sx1 = src_w;
            uint32_t sum = 0;
            uint32_t cnt = 0;
            for (int sy = sy0; sy < sy1; ++sy) {
                const uint8_t* srow = grey + static_cast<size_t>(sy) * src_w;
                for (int sx = sx0; sx < sx1; ++sx) {
                    sum += srow[sx];
                    ++cnt;
                }
            }
            uint8_t lum = static_cast<uint8_t>(cnt ? (sum / cnt) : 255u);
            el057::SetPacked4(g16_row, dx, el057::Lum8ToGray16(lum));
            el057::SetPacked2(p4_row, dx, el057::Lum8ToPartial4(lum));
        }
    }
    book_gray16_ready_.store(true);
    xSemaphoreGive(buf_mutex_);

    int64_t now_ms = esp_timer_get_time() / 1000;
    auto mode = book_flip_gov_.OnBookFrameRequested(now_ms, IsPanelBusy() || frame_dirty_.load());
    if (book_refine_timer_) esp_timer_stop(book_refine_timer_);

    if (mode == el057::BookFlipGovernor::Mode::FastGray4) {
        ESP_LOGI(TAG, "Rapid book flip detected -> fast 4-gray preview (~0.4s), 16-gray refine in 2s");
        SchedulePartialRefresh(true, true);
        if (book_refine_timer_) {
            esp_timer_start_once(book_refine_timer_, el057::BookFlipGovernor::kSettleMs * 1000LL);
        }
    } else {
        ESP_LOGI(TAG, "Normal book page -> direct true 16-gray hardware render");
        ScheduleGray16Refresh();
    }
}

// ============================================================================
// OV2640 Photo Preview (True 16-Level Hardware Grayscale!)
// ============================================================================

void Ed057tc2Display::SetPreviewImage(std::unique_ptr<LvglImage> image) {
    if (preview_timer_) esp_timer_stop(preview_timer_);

    if (!image) {
        if (view_mode_.load() == ViewMode::PhotoPreview) {
            ESP_LOGI(TAG, "PhotoPreview timeout -> restoring mode %d", static_cast<int>(prev_view_mode_));
            EnterViewMode(prev_view_mode_, true);
        }
        return;
    }

    const lv_img_dsc_t* dsc = image->image_dsc();
    if (!dsc || !dsc->data || dsc->header.w == 0 || dsc->header.h == 0) {
        return;
    }

    if (view_mode_.load() != ViewMode::PhotoPreview) {
        prev_view_mode_ = view_mode_.load();
    }
    view_mode_.store(ViewMode::PhotoPreview);

    const int sw = dsc->header.w;
    const int sh = dsc->header.h;
    const size_t src_stride_px =
        (dsc->header.stride > 0 ? dsc->header.stride : static_cast<uint32_t>(sw) * 2) / 2;
    const uint16_t* src_px = reinterpret_cast<const uint16_t*>(dsc->data);

    // 1. Auto-contrast 64-bin luminance histogram (2nd..98th percentile)
    uint32_t hist[64] = {};
    uint32_t samples = 0;
    for (int y = 0; y < sh; y += 4) {
        const uint16_t* row = src_px + static_cast<size_t>(y) * src_stride_px;
        for (int x = 0; x < sw; x += 4) {
            hist[Rgb565Lum(row[x]) >> 2]++;
            samples++;
        }
    }
    uint32_t acc = 0;
    int lo = 0, hi = 255;
    uint32_t lo_target = samples / 50;
    uint32_t hi_target = samples - samples / 50;
    for (int i = 0; i < 64; i++) {
        acc += hist[i];
        if (acc >= lo_target) { lo = i * 4; break; }
    }
    acc = 0;
    for (int i = 0; i < 64; i++) {
        acc += hist[i];
        if (acc >= hi_target) { hi = i * 4 + 3; break; }
    }
    if (hi - lo < 32) { lo = 0; hi = 255; }
    const int range = hi - lo;

    // Quick viewfinder shutter cue via single-pass zero-flicker partial
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    DrawShutterFrame(28);
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, true);
    WaitRefreshSettled(450);

    // 2. Centered 4:3 framed photo rendered in TRUE 16-LEVEL HARDWARE GRAYSCALE
    constexpr int frame_x = 16, frame_y = 20, frame_w = 568, frame_h = 408;
    constexpr int img_x = frame_x + 2, img_y = frame_y + 2, img_w = frame_w - 4, img_h = frame_h - 4;

    int16_t* err_cur = static_cast<int16_t*>(heap_caps_calloc(img_w + 2, sizeof(int16_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    int16_t* err_nxt = static_cast<int16_t*>(heap_caps_calloc(img_w + 2, sizeof(int16_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));

    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    std::memset(stage_gray16_, 0xFF, el057::kGray16Bytes);  // Pure white F15 margin

    // Crisp 2px pure-black (F0) photo border
    for (int x = frame_x; x < frame_x + frame_w; ++x) {
        el057::SetPacked4(stage_gray16_ + static_cast<size_t>(frame_y) * el057::kRowPackedBytes, x, 0);
        el057::SetPacked4(stage_gray16_ + static_cast<size_t>(frame_y + 1) * el057::kRowPackedBytes, x, 0);
        el057::SetPacked4(stage_gray16_ + static_cast<size_t>(frame_y + frame_h - 2) * el057::kRowPackedBytes, x, 0);
        el057::SetPacked4(stage_gray16_ + static_cast<size_t>(frame_y + frame_h - 1) * el057::kRowPackedBytes, x, 0);
    }
    for (int y = frame_y; y < frame_y + frame_h; ++y) {
        uint8_t* row = stage_gray16_ + static_cast<size_t>(y) * el057::kRowPackedBytes;
        el057::SetPacked4(row, frame_x, 0);
        el057::SetPacked4(row, frame_x + 1, 0);
        el057::SetPacked4(row, frame_x + frame_w - 2, 0);
        el057::SetPacked4(row, frame_x + frame_w - 1, 0);
    }

    // 16-level hardware quantization with gentle Floyd-Steinberg residual diffusion
    for (int dy = 0; dy < img_h; ++dy) {
        if (err_nxt) std::memset(err_nxt, 0, (img_w + 2) * sizeof(int16_t));
        int sy = (dy * sh) / img_h;
        const uint16_t* src_row = src_px + static_cast<size_t>(sy) * src_stride_px;
        uint8_t* dst_row = stage_gray16_ + static_cast<size_t>(img_y + dy) * el057::kRowPackedBytes;

        for (int dx = 0; dx < img_w; ++dx) {
            int sx = (dx * sw) / img_w;
            int lum = Rgb565Lum(src_row[sx]);
            int stretched = std::clamp(((lum - lo) * 255) / range, 0, 255);
            int val = stretched + (err_cur ? err_cur[dx + 1] : 0);
            int clamped = std::clamp(val, 0, 255);
            uint8_t f16 = el057::Lum8ToGray16(static_cast<uint8_t>(clamped));
            el057::SetPacked4(dst_row, img_x + dx, f16);

            if (err_cur && err_nxt) {
                int quant = static_cast<int>(f16) * 17;  // 15 * 17 = 255
                int err = (clamped - quant) / 2;         // Mild diffusion keeps edges crisp
                err_cur[dx + 2] += static_cast<int16_t>((err * 7) / 16);
                err_nxt[dx]     += static_cast<int16_t>((err * 3) / 16);
                err_nxt[dx + 1] += static_cast<int16_t>((err * 5) / 16);
                err_nxt[dx + 2] += static_cast<int16_t>(err / 16);
            }
        }
        if (err_cur && err_nxt) std::swap(err_cur, err_nxt);
    }
    xSemaphoreGive(buf_mutex_);

    if (err_cur) heap_caps_free(err_cur);
    if (err_nxt) heap_caps_free(err_nxt);

    ESP_LOGI(TAG, "PhotoPreview true 16-gray rendered (%dx%d -> %dx%d, contrast [%d..%d])",
             sw, sh, img_w, img_h, lo, hi);
    ScheduleGray16Refresh();
    if (preview_timer_) {
        esp_timer_start_once(preview_timer_, kPhotoPreviewDurationUs);
    }
}

// ============================================================================
// LVGL Paper Theme & View Mode Helpers
// ============================================================================

void Ed057tc2Display::StylePaperBubble(lv_obj_t* bubble, const char* role) {
    if (!bubble || !role) return;
    lv_obj_t* label = (lv_obj_get_child_cnt(bubble) > 0) ? lv_obj_get_child(bubble, 0) : nullptr;
    lv_obj_set_style_bg_opa(bubble, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(bubble, 12, 0);
    if (std::strcmp(role, "user") == 0) {
        lv_obj_set_style_bg_color(bubble, lv_color_hex(0x000000), 0);
        lv_obj_set_style_border_width(bubble, 0, 0);
        lv_obj_set_style_pad_hor(bubble, 14, 0);
        lv_obj_set_style_pad_ver(bubble, 10, 0);
        if (label) lv_obj_set_style_text_color(label, lv_color_hex(0xFFFFFF), 0);
    } else if (std::strcmp(role, "assistant") == 0) {
        lv_obj_set_style_bg_color(bubble, lv_color_hex(0xFFFFFF), 0);
        lv_obj_set_style_border_width(bubble, 2, 0);
        lv_obj_set_style_border_color(bubble, lv_color_hex(0x000000), 0);
        lv_obj_set_style_pad_hor(bubble, 14, 0);
        lv_obj_set_style_pad_ver(bubble, 10, 0);
        if (label) lv_obj_set_style_text_color(label, lv_color_hex(0x000000), 0);
    } else {
        lv_obj_set_style_bg_color(bubble, lv_color_hex(0xFFFFFF), 0);
        lv_obj_set_style_border_width(bubble, 3, 0);
        lv_obj_set_style_border_color(bubble, lv_color_hex(0x000000), 0);
        lv_obj_set_style_pad_hor(bubble, 18, 0);
        lv_obj_set_style_pad_ver(bubble, 12, 0);
        if (label) lv_obj_set_style_text_color(label, lv_color_hex(0x000000), 0);
    }
}

void Ed057tc2Display::ApplyPaperThemeStyles() {
    auto* light = LvglThemeManager::GetInstance().GetTheme("light");
    MakePaperLightTheme(light);
    if (light) {
        current_theme_ = light;
        LcdDisplay::SetTheme(light);
    }

    if (pet_subtitle_label_ && light && light->text_font() && light->text_font()->font()) {
        lv_obj_set_style_text_font(pet_subtitle_label_, light->text_font()->font(), 0);
    }

    auto* screen = lv_screen_active();
    if (screen) {
        lv_obj_set_style_bg_color(screen, lv_color_hex(0xFFFFFF), 0);
        lv_obj_set_style_bg_opa(screen, LV_OPA_COVER, 0);
        lv_obj_set_style_text_color(screen, lv_color_hex(0x000000), 0);
    }
    if (container_) {
        lv_obj_set_style_bg_color(container_, lv_color_hex(0xFFFFFF), 0);
        lv_obj_set_style_bg_opa(container_, LV_OPA_COVER, 0);
    }
    if (top_bar_) {
        lv_obj_set_style_bg_color(top_bar_, lv_color_hex(0xFFFFFF), 0);
        lv_obj_set_style_bg_opa(top_bar_, LV_OPA_COVER, 0);
        lv_obj_set_style_pad_top(top_bar_, 10, 0);
        lv_obj_set_style_pad_bottom(top_bar_, 10, 0);
        lv_obj_set_style_pad_left(top_bar_, 16, 0);
        lv_obj_set_style_pad_right(top_bar_, 16, 0);
        lv_obj_set_style_border_width(top_bar_, 2, 0);
        lv_obj_set_style_border_color(top_bar_, lv_color_hex(0x000000), 0);
        lv_obj_set_style_border_side(top_bar_, LV_BORDER_SIDE_BOTTOM, 0);
    }
    if (emoji_box_) lv_obj_add_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN);
    if (emoji_label_) lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
    if (emoji_image_) lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
    if (status_bar_) {
        lv_obj_set_style_pad_top(status_bar_, 8, 0);
        lv_obj_set_style_pad_bottom(status_bar_, 8, 0);
    }
    if (status_label_) {
        lv_label_set_long_mode(status_label_, LV_LABEL_LONG_DOT);
        lv_obj_set_style_text_color(status_label_, lv_color_hex(0x000000), 0);
    }
    if (notification_label_) {
        lv_label_set_long_mode(notification_label_, LV_LABEL_LONG_DOT);
        lv_obj_set_style_text_color(notification_label_, lv_color_hex(0x000000), 0);
    }
    if (content_) {
        lv_obj_set_style_bg_color(content_, lv_color_hex(0xFFFFFF), 0);
        lv_obj_set_style_bg_opa(content_, LV_OPA_COVER, 0);
        lv_obj_set_style_pad_all(content_, 14, 0);
        lv_obj_set_style_pad_row(content_, 12, 0);
#if CONFIG_USE_WECHAT_MESSAGE_STYLE
        uint32_t child_count = lv_obj_get_child_cnt(content_);
        for (uint32_t i = 0; i < child_count; i++) {
            lv_obj_t* obj = lv_obj_get_child(content_, i);
            if (!obj) continue;
            lv_obj_t* bubble = obj;
            if (lv_obj_get_child_cnt(obj) > 0 &&
                lv_obj_get_style_bg_opa(obj, LV_PART_MAIN) == LV_OPA_TRANSP) {
                bubble = lv_obj_get_child(obj, 0);
            }
            if (bubble) {
                void* bubble_type_ptr = lv_obj_get_user_data(bubble);
                if (bubble_type_ptr) {
                    StylePaperBubble(bubble, static_cast<const char*>(bubble_type_ptr));
                }
            }
        }
#endif
    }
}

void Ed057tc2Display::SetupUI() {
    if (setup_ui_called_) {
        ESP_LOGW(TAG, "SetupUI() called multiple times, skipping duplicate call");
        return;
    }
    LcdDisplay::SetupUI();

    DisplayLockGuard lock(this);
    ApplyPaperThemeStyles();

    auto* lvgl_theme = static_cast<LvglTheme*>(current_theme_);
    const lv_font_t* text_font = lvgl_theme ? lvgl_theme->text_font()->font() : LV_FONT_DEFAULT;

    pet_subtitle_bar_ = lv_obj_create(lv_layer_top());
    lv_obj_set_pos(pet_subtitle_bar_, 0, kSubtitleY);
    lv_obj_set_size(pet_subtitle_bar_, width_, kSubtitleH);
    lv_obj_set_style_radius(pet_subtitle_bar_, 0, 0);
    lv_obj_set_style_bg_color(pet_subtitle_bar_, lv_color_hex(0xFFFFFF), 0);
    lv_obj_set_style_bg_opa(pet_subtitle_bar_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(pet_subtitle_bar_, 0, 0);
    lv_obj_set_style_pad_top(pet_subtitle_bar_, 4, 0);
    lv_obj_set_style_pad_bottom(pet_subtitle_bar_, 6, 0);
    lv_obj_set_style_pad_left(pet_subtitle_bar_, 12, 0);
    lv_obj_set_style_pad_right(pet_subtitle_bar_, 12, 0);
    lv_obj_set_scrollbar_mode(pet_subtitle_bar_, LV_SCROLLBAR_MODE_OFF);

    pet_subtitle_card_ = lv_obj_create(pet_subtitle_bar_);
    lv_obj_set_size(pet_subtitle_card_, width_ - 24, kSubtitleH - 8);
    lv_obj_align(pet_subtitle_card_, LV_ALIGN_CENTER, 0, 0);
    lv_obj_set_style_radius(pet_subtitle_card_, 12, 0);
    lv_obj_set_style_bg_color(pet_subtitle_card_, lv_color_hex(0xFFFFFF), 0);
    lv_obj_set_style_bg_opa(pet_subtitle_card_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(pet_subtitle_card_, 2, 0);
    lv_obj_set_style_border_color(pet_subtitle_card_, lv_color_hex(0x000000), 0);
    lv_obj_set_style_pad_hor(pet_subtitle_card_, 14, 0);
    lv_obj_set_style_pad_ver(pet_subtitle_card_, 6, 0);
    lv_obj_set_scrollbar_mode(pet_subtitle_card_, LV_SCROLLBAR_MODE_OFF);

    pet_subtitle_label_ = lv_label_create(pet_subtitle_card_);
    lv_obj_set_width(pet_subtitle_label_, width_ - 56);
    lv_label_set_long_mode(pet_subtitle_label_, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_font(pet_subtitle_label_, text_font, 0);
    lv_obj_set_style_text_color(pet_subtitle_label_, lv_color_hex(0x000000), 0);
    lv_obj_set_style_text_align(pet_subtitle_label_, LV_TEXT_ALIGN_LEFT, 0);
    lv_obj_align(pet_subtitle_label_, LV_ALIGN_LEFT_MID, 0, 0);
    lv_label_set_text(pet_subtitle_label_, "");

    lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
}

void Ed057tc2Display::SetTheme(Theme* theme) {
    (void)theme;
    DisplayLockGuard lock(this);
    ApplyPaperThemeStyles();
    if (view_mode_.load() == ViewMode::FullLvgl && lv_screen_active()) {
        lv_obj_invalidate(lv_screen_active());
    }
}

void Ed057tc2Display::EnterViewMode(ViewMode mode, bool force) {
    view_mode_.store(mode);
    if (mode == ViewMode::FullLvgl) {
        {
            DisplayLockGuard lock(this);
            if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
            if (lv_screen_active()) lv_obj_invalidate(lv_screen_active());
        }
        vTaskDelay(pdMS_TO_TICKS(50));
        xSemaphoreTake(buf_mutex_, portMAX_DELAY);
        CompositeLvglToStage4Gray();
        xSemaphoreGive(buf_mutex_);
        SchedulePartialRefresh(true, false);
    } else if (mode == ViewMode::PetHome) {
        {
            DisplayLockGuard lock(this);
            if (pet_subtitle_bar_) {
                if (subtitle_active_.load()) lv_obj_remove_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
                else lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
            }
        }
        xSemaphoreTake(buf_mutex_, portMAX_DELAY);
        BlitSceneToStage(scene_, subtitle_active_.load());
        xSemaphoreGive(buf_mutex_);
        SchedulePartialRefresh(force, false);
    }
}

void Ed057tc2Display::ShowPetScene(const kid_app::SceneModel& scene, bool show_page_arrows) {
    scene_ = scene;
    show_page_arrows_.store(show_page_arrows);
    if (scene.kind != kid_app::SceneKind::Reader) {
        book_flip_gov_.Reset();
        book_gray16_ready_.store(false);
        if (book_refine_timer_) esp_timer_stop(book_refine_timer_);
    }
    if (view_mode_.load() == ViewMode::Inkpad || view_mode_.load() == ViewMode::TouchCalibrate) {
        return;
    }
    view_mode_.store(ViewMode::PetHome);
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    BlitSceneToStage(scene_, subtitle_active_.load());
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(false, false);
}

void Ed057tc2Display::DismissSubtitleNow() {
    if (subtitle_hide_timer_) esp_timer_stop(subtitle_hide_timer_);
    HideSubtitle();
}

void Ed057tc2Display::ShowVisionAnswerSubtitle(const std::string& text) {
    if (text.empty()) return;
    std::string sub = TruncateUtf8("团团: " + text, 96);
    {
        DisplayLockGuard lock(this);
        if (pet_subtitle_label_) {
            auto* lvgl_theme = static_cast<LvglTheme*>(current_theme_);
            if (lvgl_theme && lvgl_theme->text_font() && lvgl_theme->text_font()->font()) {
                lv_obj_set_style_text_font(pet_subtitle_label_, lvgl_theme->text_font()->font(), 0);
            }
            lv_label_set_text(pet_subtitle_label_, sub.c_str());
        }
        subtitle_active_.store(true);
        if (subtitle_hide_timer_) {
            esp_timer_stop(subtitle_hide_timer_);
            esp_timer_start_once(subtitle_hide_timer_, kSubtitleHideUs);
        }
        if (pet_subtitle_bar_) {
            lv_obj_remove_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
            lv_obj_invalidate(pet_subtitle_bar_);
        }
    }
    // Wait briefly for LVGL to render the updated subtitle card into lv_fb_
    vTaskDelay(pdMS_TO_TICKS(60));
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    if (lv_fb_) {
        if (view_mode_.load() == ViewMode::Inkpad) {
            // Overlay subtitle cleanly onto bottom of Inkpad canvas!
            for (int y = kSubtitleY; y < height_; ++y) {
                const uint16_t* src_row = lv_fb_ + static_cast<size_t>(y) * width_;
                uint8_t* dst_row = inkpad_canvas_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
                for (int x = 0; x < width_; ++x) {
                    el057::SetPacked2(dst_row, x, Rgb565Lum(src_row[x]) < 140 ? kP3Black : kP0White);
                }
            }
        } else {
            BlitSubtitleRowsFromLvFb();
        }
    }
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, true, {0, kSubtitleY, width_, kSubtitleH});
}

void Ed057tc2Display::ShowTvCompanionOverlay(const std::string& banner_text) {
    if (banner_text.empty()) return;
    std::string sub = TruncateUtf8(banner_text, 96);
    {
        DisplayLockGuard lock(this);
        if (pet_subtitle_label_) {
            auto* lvgl_theme = static_cast<LvglTheme*>(current_theme_);
            if (lvgl_theme && lvgl_theme->text_font() && lvgl_theme->text_font()->font()) {
                lv_obj_set_style_text_font(pet_subtitle_label_, lvgl_theme->text_font()->font(), 0);
            }
            lv_label_set_text(pet_subtitle_label_, sub.c_str());
        }
        subtitle_active_.store(true);
        if (subtitle_hide_timer_) esp_timer_stop(subtitle_hide_timer_);
        if (pet_subtitle_bar_) {
            lv_obj_remove_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
            lv_obj_invalidate(pet_subtitle_bar_);
        }
    }
    vTaskDelay(pdMS_TO_TICKS(60));
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    if (lv_fb_) BlitSubtitleRowsFromLvFb();
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(true, true, {0, kSubtitleY, width_, kSubtitleH});
}

void Ed057tc2Display::ClearTvCompanionOverlay() {
    tv_remote_bar_active_.store(false);
    {
        DisplayLockGuard lock(this);
        if (subtitle_hide_timer_) esp_timer_stop(subtitle_hide_timer_);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    subtitle_active_.store(false);
    if (view_mode_.load() == ViewMode::PetHome) {
        RenderSceneFrame(scene_, false, false, true);
    }
}

void Ed057tc2Display::SetTvRemoteBar(bool active) {
    bool prev = tv_remote_bar_active_.exchange(active);
    if (active) {
        subtitle_active_.store(false);
        DisplayLockGuard lock(this);
        if (subtitle_hide_timer_) esp_timer_stop(subtitle_hide_timer_);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    if (prev != active && view_mode_.load() == ViewMode::PetHome) {
        RenderSceneFrame(scene_, false, true, true, true);
    }
}

void Ed057tc2Display::RenderSceneFrame(const kid_app::SceneModel& sc, bool include_subtitle,
                                       bool fast_req, bool apply_fx, bool force) {
    if (view_mode_.load() != ViewMode::PetHome) return;
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    if (!apply_fx) {
        VoiceFx saved = voice_fx_.exchange(VoiceFx::None);
        BlitSceneToStage(sc, include_subtitle);
        voice_fx_.store(saved);
    } else {
        BlitSceneToStage(sc, include_subtitle);
    }
    xSemaphoreGive(buf_mutex_);
    SchedulePartialRefresh(force, fast_req);
}

void Ed057tc2Display::QueueClip(AnimClip clip) {
    pending_clip_.store(clip);
}

void Ed057tc2Display::RunClip(AnimClip clip) {
    if (view_mode_.load() != ViewMode::PetHome || scene_.kind != kid_app::SceneKind::Home) return;
    kid_app::SceneModel base = scene_;
    base.kind = kid_app::SceneKind::Home;
    bool sub = subtitle_active_.load();

    auto play_seq = [&](std::initializer_list<std::pair<kid_app::Emotion, kid_app::ScenePose>> seq, bool restore_still = true) {
        for (const auto& step : seq) {
            if (task_stop_.load() || view_mode_.load() != ViewMode::PetHome) return;
            kid_app::SceneModel f = base;
            f.emotion = step.first;
            f.pose = step.second;
            RenderSceneFrame(f, sub, true, true);
            WaitRefreshSettled(500);
        }
        if (restore_still && view_mode_.load() == ViewMode::PetHome) {
            scene_.pose = kid_app::ScenePose::Still;
            RenderSceneFrame(scene_, subtitle_active_.load(), false, true);
            WaitRefreshSettled(700);
        }
    };

    switch (clip) {
        case AnimClip::Greet:
            play_seq({{kid_app::Emotion::Happy, kid_app::ScenePose::Wave},
                      {kid_app::Emotion::Happy, kid_app::ScenePose::Hearts1}});
            break;
        case AnimClip::Blink:
            play_seq({{base.emotion, kid_app::ScenePose::Blink}});
            break;
        case AnimClip::Hearts:
            play_seq({{kid_app::Emotion::Happy, kid_app::ScenePose::Hearts1},
                      {kid_app::Emotion::Happy, kid_app::ScenePose::Hearts2}});
            break;
        case AnimClip::Giggle:
            play_seq({{kid_app::Emotion::Happy, kid_app::ScenePose::Giggle},
                      {kid_app::Emotion::Happy, kid_app::ScenePose::Hearts1}});
            break;
        case AnimClip::Dizzy:
            play_seq({{kid_app::Emotion::Surprised, kid_app::ScenePose::Dizzy1},
                      {kid_app::Emotion::Surprised, kid_app::ScenePose::Dizzy2}});
            break;
        case AnimClip::Yawn:
            play_seq({{kid_app::Emotion::Sleepy, kid_app::ScenePose::Yawn},
                      {kid_app::Emotion::Sleepy, kid_app::ScenePose::Blink}});
            break;
        case AnimClip::Morning:
            play_seq({{kid_app::Emotion::Happy, kid_app::ScenePose::Sunrise},
                      {kid_app::Emotion::Happy, kid_app::ScenePose::Morning}});
            break;
        case AnimClip::SleepBreath: {
            kid_app::SceneModel slp = scene_;
            slp.kind = kid_app::SceneKind::Sleep;
            slp.emotion = kid_app::Emotion::Sleepy;
            slp.pose = kid_app::ScenePose::Zzz1;
            RenderSceneFrame(slp, false, true, false);
            WaitRefreshSettled(500);
            slp.pose = kid_app::ScenePose::Zzz2;
            RenderSceneFrame(slp, false, false, false);
            WaitRefreshSettled(700);
            break;
        }
        case AnimClip::SlotWave:    play_seq({{kid_app::Emotion::Happy, kid_app::ScenePose::Wave}}); break;
        case AnimClip::SlotCurious: play_seq({{kid_app::Emotion::Curious, kid_app::ScenePose::Still}}); break;
        case AnimClip::SlotGiggle:  play_seq({{kid_app::Emotion::Happy, kid_app::ScenePose::Giggle}}); break;
        case AnimClip::SlotHearts:  play_seq({{kid_app::Emotion::Happy, kid_app::ScenePose::Hearts1}}); break;
        case AnimClip::SlotSleepy:  play_seq({{kid_app::Emotion::Sleepy, kid_app::ScenePose::Zzz1}}); break;
        default: break;
    }
}

void Ed057tc2Display::AnimTaskEntry(void* arg) {
    static_cast<Ed057tc2Display*>(arg)->AnimTaskLoop();
    vTaskDelete(nullptr);
}

void Ed057tc2Display::AnimTaskLoop() {
    vTaskDelay(pdMS_TO_TICKS(2500));
    int64_t next_blink_us = esp_timer_get_time() + 60'000'000LL;
    int64_t last_fx_step_us = 0;
    bool boot_greeted = false;

    while (!task_stop_.load()) {
        vTaskDelay(pdMS_TO_TICKS(100));
        if (task_stop_.load()) break;

        if (!boot_greeted && view_mode_.load() == ViewMode::PetHome) {
            boot_greeted = true;
            RunClip(AnimClip::Greet);
            next_blink_us = esp_timer_get_time() + (60 + (NextRand() % 31)) * 1'000'000LL;
            continue;
        }

        AnimClip clip = pending_clip_.exchange(AnimClip::None);
        if (clip != AnimClip::None) {
            RunClip(clip);
            next_blink_us = esp_timer_get_time() + (60 + (NextRand() % 31)) * 1'000'000LL;
            continue;
        }

        if (view_mode_.load() != ViewMode::PetHome || scene_.kind != kid_app::SceneKind::Home) continue;

        int64_t now = esp_timer_get_time();
        VoiceFx fx = voice_fx_.load();

        if (fx != VoiceFx::None) {
            if (now - last_fx_step_us >= 450'000) {
                last_fx_step_us = now;
                fx_phase_.store(static_cast<uint8_t>((fx_phase_.load() + 1) % 3));
                RenderSceneFrame(scene_, subtitle_active_.load(), true, true);
            }
            continue;
        }

        time_t tnow = time(nullptr);
        struct tm tm_now = {};
        bool clock_ok = localtime_r(&tnow, &tm_now) && tm_now.tm_year >= (2025 - 1900);
        if (clock_ok) {
            bool is_night = (tm_now.tm_hour > 22) ||
                            (tm_now.tm_hour == 22 && tm_now.tm_min >= 30) ||
                            (tm_now.tm_hour < 7);
            if (is_night) {
                if (!night_sleep_active_.load() &&
                    (now - last_interaction_us_.load()) > kNightIdleSleepUs) {
                    night_sleep_active_.store(true);
                    scene_.kind = kid_app::SceneKind::Sleep;
                    scene_.emotion = kid_app::Emotion::Sleepy;
                    scene_.pose = kid_app::ScenePose::Zzz1;
                    RenderSceneFrame(scene_, false, false, false);
                }
                continue;
            } else {
                if (night_sleep_active_.exchange(false) ||
                    (tm_now.tm_hour == 7 && tm_now.tm_min == 0 && tm_now.tm_yday != last_morning_yday_)) {
                    last_morning_yday_ = tm_now.tm_yday;
                    scene_.kind = kid_app::SceneKind::Home;
                    RunClip(AnimClip::Morning);
                    next_blink_us = esp_timer_get_time() + 60'000'000LL;
                    continue;
                }
            }
        }

        if (now >= next_blink_us) {
            next_blink_us = now + (60 + (NextRand() % 31)) * 1'000'000LL;
            RunClip(AnimClip::Blink);
        }
    }
}

void Ed057tc2Display::SetPetMode(bool enabled) {
    manual_chat_pin_.store(!enabled);
    EnterViewMode(enabled ? ViewMode::PetHome : ViewMode::FullLvgl, false);
}

void Ed057tc2Display::CycleHomeSelection() {
    last_interaction_us_.store(esp_timer_get_time());
    night_sleep_active_.store(false);
    scene_.kind = kid_app::SceneKind::Home;
    scene_.home_selection = static_cast<uint8_t>((scene_.home_selection + 1) % 5);
    manual_chat_pin_.store(false);
    subtitle_active_.store(false);
    if (subtitle_hide_timer_) esp_timer_stop(subtitle_hide_timer_);
    {
        DisplayLockGuard lock(this);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    static constexpr AnimClip kSlotClips[5] = {
        AnimClip::SlotWave, AnimClip::SlotCurious, AnimClip::SlotGiggle, AnimClip::SlotHearts, AnimClip::SlotSleepy
    };
    QueueClip(kSlotClips[scene_.home_selection]);
}

void Ed057tc2Display::PlayEasterEgg() {
    last_interaction_us_.store(esp_timer_get_time());
    night_sleep_active_.store(false);
    manual_chat_pin_.store(false);
    subtitle_active_.store(false);
    if (subtitle_hide_timer_) esp_timer_stop(subtitle_hide_timer_);
    {
        DisplayLockGuard lock(this);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    static constexpr AnimClip kEggs[] = {
        AnimClip::Hearts, AnimClip::Dizzy, AnimClip::Morning, AnimClip::Giggle
    };
    uint8_t idx = easter_egg_idx_.fetch_add(1) % 4;
    view_mode_.store(ViewMode::PetHome);
    scene_.kind = kid_app::SceneKind::Home;
    QueueClip(kEggs[idx]);
}

void Ed057tc2Display::PlayPetHeadPat() {
    last_interaction_us_.store(esp_timer_get_time());
    night_sleep_active_.store(false);
    if (view_mode_.load() != ViewMode::PetHome) return;
    scene_.kind = kid_app::SceneKind::Home;
    spark_on_.store(true);
    QueueClip(AnimClip::Hearts);
    ShowVisionAnswerSubtitle("喵呜~ 摸摸头好舒服呀！");
}

void Ed057tc2Display::PlayPetBellyTickle() {
    last_interaction_us_.store(esp_timer_get_time());
    night_sleep_active_.store(false);
    if (view_mode_.load() != ViewMode::PetHome) return;
    scene_.kind = kid_app::SceneKind::Home;
    QueueClip(AnimClip::Giggle);
    ShowVisionAnswerSubtitle("哈哈哈好痒呀，咯咯咯！");
}

void Ed057tc2Display::ToggleChatView() {
    ViewMode cur = view_mode_.load();
    if (cur == ViewMode::Inkpad) {
        ExitInkpad();
        return;
    }
    if (cur == ViewMode::PetHome) {
        manual_chat_pin_.store(true);
        EnterViewMode(ViewMode::FullLvgl, true);
    } else {
        manual_chat_pin_.store(false);
        EnterViewMode(ViewMode::PetHome, true);
    }
}

void Ed057tc2Display::TriggerCleanRefresh() {
    ESP_LOGI(TAG, "Triggering bipolar zero-DC anti-ghosting clean refresh");
    ScheduleCleanRefresh();
}

void Ed057tc2Display::SetVcom(uint8_t vdcs) {
    if (panel_) {
        panel_->SetVcom(vdcs);
        SchedulePartialRefresh(true, false);
    }
}

void Ed057tc2Display::SetTempSegment(int seg) {
    if (panel_) {
        panel_->SetTempSegment(seg);
        ESP_LOGI(TAG, "SetTempSegment -> T%d", panel_->GetTempSegment());
    }
}

void Ed057tc2Display::ClearScreen(bool white) {
    xSemaphoreTake(buf_mutex_, portMAX_DELAY);
    ClearStageBuf(white ? kP0White : kP3Black);
    xSemaphoreGive(buf_mutex_);
    if (panel_) {
        panel_->ClearSolid(!white);
    }
    has_prev_partial_ = false;
}

void Ed057tc2Display::DeepSleep() {
    if (panel_) {
        panel_->DeepSleep();
    }
}

void Ed057tc2Display::SubtitleHideTimerCb(void* arg) {
    static_cast<Ed057tc2Display*>(arg)->HideSubtitle();
}

void Ed057tc2Display::HideSubtitle() {
    subtitle_active_.store(false);
    spark_on_.store(false);
    {
        DisplayLockGuard lock(this);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    if (view_mode_.load() == ViewMode::PetHome) {
        xSemaphoreTake(buf_mutex_, portMAX_DELAY);
        BlitSceneToStage(scene_, false);
        xSemaphoreGive(buf_mutex_);
        SchedulePartialRefresh(false, false);
    }
}

bool Ed057tc2Display::SyncClockFromSystem() {
    time_t now = time(nullptr);
    struct tm tm_now = {};
    if (!localtime_r(&now, &tm_now) || tm_now.tm_year < (2025 - 1900)) {
        return false;
    }
    uint8_t h = static_cast<uint8_t>(tm_now.tm_hour);
    uint8_t m = static_cast<uint8_t>(tm_now.tm_min);
    if (scene_.status.hour == h && scene_.status.minute == m) {
        return false;
    }
    scene_.status.hour = h;
    scene_.status.minute = m;
    return true;
}

void Ed057tc2Display::UpdateStatusBar(bool update_all) {
    LcdDisplay::UpdateStatusBar(update_all);
    if (view_mode_.load() == ViewMode::PetHome && !night_sleep_active_.load() && SyncClockFromSystem()) {
        xSemaphoreTake(buf_mutex_, portMAX_DELAY);
        BlitSceneToStage(scene_, subtitle_active_.load());
        xSemaphoreGive(buf_mutex_);
        SchedulePartialRefresh(false, false);
    }
}

kid_app::Emotion Ed057tc2Display::ParseEmotion(const char* emotion) const {
    if (!emotion) return kid_app::Emotion::Neutral;
    if (std::strstr(emotion, "happy") || std::strstr(emotion, "laugh") || std::strstr(emotion, "love")) {
        return kid_app::Emotion::Happy;
    }
    if (std::strstr(emotion, "surpris") || std::strstr(emotion, "shock")) {
        return kid_app::Emotion::Surprised;
    }
    if (std::strstr(emotion, "sleep") || std::strstr(emotion, "tired")) {
        return kid_app::Emotion::Sleepy;
    }
    if (std::strstr(emotion, "think") || std::strstr(emotion, "confus")) {
        return kid_app::Emotion::Thinking;
    }
    if (std::strstr(emotion, "curious") || std::strstr(emotion, "wink")) {
        return kid_app::Emotion::Curious;
    }
    return kid_app::Emotion::Neutral;
}

void Ed057tc2Display::SetEmotion(const char* emotion) {
    LcdDisplay::SetEmotion(emotion);
    {
        DisplayLockGuard lock(this);
        if (emoji_box_) lv_obj_add_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN);
        if (emoji_label_) lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        if (emoji_image_) lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
    }
    if (view_mode_.load() != ViewMode::PetHome || scene_.kind != kid_app::SceneKind::Home) return;
    last_interaction_us_.store(esp_timer_get_time());
    night_sleep_active_.store(false);
    kid_app::Emotion emo = ParseEmotion(emotion);
    scene_.emotion = emo;
    if (emo == kid_app::Emotion::Happy) {
        QueueClip(AnimClip::Hearts);
    } else if (emo == kid_app::Emotion::Surprised) {
        QueueClip(AnimClip::Giggle);
    } else if (emo == kid_app::Emotion::Sleepy) {
        QueueClip(AnimClip::Yawn);
    } else {
        scene_.pose = kid_app::ScenePose::Still;
        ShowPetScene(scene_);
    }
}

void Ed057tc2Display::SetStatus(const char* status) {
    LcdDisplay::SetStatus(status);
    if (!status) return;

    static constexpr const char* kFullLvglTriggers[] = { "配网", "激活", "升级", "WIFI", "Wi-Fi", "192.168" };
    if (ContainsAny(status, kFullLvglTriggers, sizeof(kFullLvglTriggers) / sizeof(kFullLvglTriggers[0]))) {
        EnterViewMode(ViewMode::FullLvgl, false);
        return;
    }

    uint8_t h = 0, m = 0;
    if (ParseClockString(status, h, m)) {
        if (scene_.status.hour != h || scene_.status.minute != m) {
            scene_.status.hour = h;
            scene_.status.minute = m;
            if (view_mode_.load() == ViewMode::PetHome) {
                ShowPetScene(scene_);
            }
        }
        return;
    }

    ViewMode cur = view_mode_.load();
    if (cur == ViewMode::PhotoPreview || cur == ViewMode::Inkpad || cur == ViewMode::TouchCalibrate) {
        return;
    }

    if (std::strstr(status, "聆听")) {
        last_interaction_us_.store(esp_timer_get_time());
        night_sleep_active_.store(false);
        scene_.kind = kid_app::SceneKind::Home;
        scene_.status.network = kid_app::NetworkState::Online;
        scene_.emotion = kid_app::Emotion::Listening;
        scene_.pose = kid_app::ScenePose::Still;
        voice_fx_.store(VoiceFx::Listening);
        fx_phase_.store(0);
        if (!manual_chat_pin_.load()) RenderSceneFrame(scene_, subtitle_active_.load(), true, true);
    } else if (std::strstr(status, "说话")) {
        last_interaction_us_.store(esp_timer_get_time());
        night_sleep_active_.store(false);
        scene_.kind = kid_app::SceneKind::Home;
        scene_.status.network = kid_app::NetworkState::Online;
        scene_.emotion = kid_app::Emotion::Speaking;
        scene_.pose = kid_app::ScenePose::Still;
        voice_fx_.store(VoiceFx::Speaking);
        fx_phase_.store(0);
        if (!manual_chat_pin_.load()) RenderSceneFrame(scene_, subtitle_active_.load(), true, true);
    } else if (std::strstr(status, "连接")) {
        last_interaction_us_.store(esp_timer_get_time());
        night_sleep_active_.store(false);
        scene_.kind = kid_app::SceneKind::Home;
        scene_.emotion = kid_app::Emotion::Curious;
        scene_.pose = kid_app::ScenePose::Still;
        voice_fx_.store(VoiceFx::Thinking);
        fx_phase_.store(0);
        if (!manual_chat_pin_.load()) RenderSceneFrame(scene_, subtitle_active_.load(), true, true);
    } else if (std::strstr(status, "待命")) {
        scene_.status.network = kid_app::NetworkState::Online;
        scene_.emotion = kid_app::Emotion::Neutral;
        scene_.pose = kid_app::ScenePose::Still;
        voice_fx_.store(VoiceFx::None);
        SyncClockFromSystem();
        if (!manual_chat_pin_.load() && !night_sleep_active_.load()) {
            RenderSceneFrame(scene_, subtitle_active_.load(), false, true, false);
        }
    }
}

void Ed057tc2Display::SetChatMessage(const char* role, const char* content) {
    LcdDisplay::SetChatMessage(role, content);
    if (!role || !content || content[0] == '\0') return;

    static constexpr const char* kSystemFullTriggers[] = { "激活", "配网", "192.168", "升级", "验证码" };
    bool force_full_lvgl = (std::strcmp(role, "system") == 0 &&
                            ContainsAny(content, kSystemFullTriggers,
                                        sizeof(kSystemFullTriggers) / sizeof(kSystemFullTriggers[0])));

    {
        DisplayLockGuard lock(this);
        if (emoji_box_) lv_obj_add_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN);
        if (emoji_label_) lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        if (emoji_image_) lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
        if (content_) {
            uint32_t cnt = lv_obj_get_child_cnt(content_);
            if (cnt > 0) {
                lv_obj_t* last = lv_obj_get_child(content_, cnt - 1);
                lv_obj_t* bubble = last;
                if (last && lv_obj_get_child_cnt(last) > 0 && lv_obj_get_user_data(last) == nullptr) {
                    bubble = lv_obj_get_child(last, 0);
                }
                if (bubble) StylePaperBubble(bubble, role);
            }
            lv_obj_scroll_to_y(content_, LV_COORD_MAX, LV_ANIM_OFF);
        }

        if (force_full_lvgl) {
            view_mode_.store(ViewMode::FullLvgl);
            if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
            if (lv_screen_active()) lv_obj_invalidate(lv_screen_active());
            return;
        }

        if ((std::strcmp(role, "user") == 0 || std::strcmp(role, "assistant") == 0) && pet_subtitle_label_) {
            std::string sub = (std::strcmp(role, "user") == 0) ? "我: " : "团团: ";
            sub += content;
            sub = TruncateUtf8(sub, 90);
            auto* lvgl_theme = static_cast<LvglTheme*>(current_theme_);
            if (lvgl_theme && lvgl_theme->text_font() && lvgl_theme->text_font()->font()) {
                lv_obj_set_style_text_font(pet_subtitle_label_, lvgl_theme->text_font()->font(), 0);
            }
            lv_label_set_text(pet_subtitle_label_, sub.c_str());
            bool was_active = subtitle_active_.exchange(true);
            if (!was_active) subtitle_expand_pending_.store(true);
            if (subtitle_hide_timer_) {
                esp_timer_stop(subtitle_hide_timer_);
                esp_timer_start_once(subtitle_hide_timer_, kSubtitleHideUs);
            }
            if (view_mode_.load() == ViewMode::PetHome && pet_subtitle_bar_) {
                lv_obj_remove_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
                lv_obj_invalidate(pet_subtitle_bar_);
            }
        }
    }
}

void Ed057tc2Display::ClearChatMessages() {
    LcdDisplay::ClearChatMessages();
    subtitle_active_.store(false);
    if (subtitle_hide_timer_) esp_timer_stop(subtitle_hide_timer_);
    {
        DisplayLockGuard lock(this);
        if (emoji_box_) lv_obj_add_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN);
        if (emoji_label_) lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        if (emoji_image_) lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
        if (pet_subtitle_bar_) lv_obj_add_flag(pet_subtitle_bar_, LV_OBJ_FLAG_HIDDEN);
    }
    if (view_mode_.load() == ViewMode::PetHome) {
        xSemaphoreTake(buf_mutex_, portMAX_DELAY);
        BlitSceneToStage(scene_, false);
        xSemaphoreGive(buf_mutex_);
        SchedulePartialRefresh(false, false);
    }
}

void Ed057tc2Display::ShowNotification(const char* notification, int duration_ms) {
    LcdDisplay::ShowNotification(notification, duration_ms);
    static constexpr const char* kNotifyTriggers[] = { "配网", "192.168", "激活", "升级" };
    if (ContainsAny(notification, kNotifyTriggers, sizeof(kNotifyTriggers) / sizeof(kNotifyTriggers[0]))) {
        EnterViewMode(ViewMode::FullLvgl, false);
    }
}

void Ed057tc2Display::LvglFlushCb(lv_display_t* disp, const lv_area_t* area, uint8_t* color_p) {
    (void)area;
    auto* self = static_cast<Ed057tc2Display*>(lv_display_get_user_data(disp));
    if (!self || !color_p) {
        lv_disp_flush_ready(disp);
        return;
    }

    ViewMode mode = self->view_mode_.load();
    if (mode == ViewMode::PhotoPreview || mode == ViewMode::Inkpad || mode == ViewMode::TouchCalibrate) {
        lv_disp_flush_ready(disp);
        return;
    }

    if (mode == ViewMode::PetHome) {
        if (self->subtitle_active_.load()) {
            if (self->subtitle_expand_pending_.exchange(false)) {
                xSemaphoreTake(self->buf_mutex_, portMAX_DELAY);
                self->DrawSubtitleExpandHalfFrame();
                xSemaphoreGive(self->buf_mutex_);
                self->SchedulePartialRefresh(true, true, {0, kSubtitleY, self->width_, kSubtitleH});
            }
            xSemaphoreTake(self->buf_mutex_, portMAX_DELAY);
            self->BlitSceneToStage(self->scene_, true);
            xSemaphoreGive(self->buf_mutex_);
            self->SchedulePartialRefresh(false, false, {0, kSubtitleY, self->width_, kSubtitleH});
        }
        lv_disp_flush_ready(disp);
        return;
    }

    // ViewMode::FullLvgl: true 4-gray hardware paper UI!
    xSemaphoreTake(self->buf_mutex_, portMAX_DELAY);
    self->CompositeLvglToStage4Gray();
    xSemaphoreGive(self->buf_mutex_);
    self->SchedulePartialRefresh(false, false);
    lv_disp_flush_ready(disp);
}
