#include "elan_touch_driver.h"

#include <cstring>
#include <esp_log.h>
#include <esp_timer.h>
#include <nvs.h>

#define TAG "ElanTouchDriver"

namespace {

constexpr const char* kNvsNamespace = "kid_touch";
constexpr const char* kNvsKeyMatrix = "affine_v1";

struct NvsAffineBlob {
    uint32_t magic;
    double c[2][3];
};
constexpr uint32_t kNvsAffineMagic = 0x454C414Eu;  // 'ELAN'

}  // namespace

ElanTouchDriver::ElanTouchDriver(const ElanTouchConfig& cfg) : cfg_(cfg) {}

ElanTouchDriver::~ElanTouchDriver() {
    stop_.store(true);
    if (cfg_.int_pin != GPIO_NUM_NC) {
        gpio_isr_handler_remove(cfg_.int_pin);
    }
    if (sample_task_) {
        xTaskNotifyGive(sample_task_);
        vTaskDelay(pdMS_TO_TICKS(60));
        sample_task_ = nullptr;
    }
    if (dispatch_task_) {
        vTaskDelay(pdMS_TO_TICKS(60));
        dispatch_task_ = nullptr;
    }
    if (i2c_dev_) {
        i2c_master_bus_rm_device(i2c_dev_);
        i2c_dev_ = nullptr;
    }
    if (raw_queue_) {
        vQueueDelete(raw_queue_);
        raw_queue_ = nullptr;
    }
}

void IRAM_ATTR ElanTouchDriver::IntIsrHandler(void* arg) {
    auto* self = static_cast<ElanTouchDriver*>(arg);
    if (self->sample_task_) {
        BaseType_t woken = pdFALSE;
        vTaskNotifyGiveFromISR(self->sample_task_, &woken);
        if (woken) portYIELD_FROM_ISR();
    }
}

void ElanTouchDriver::Start(BusBusyFn bus_busy_fn, InkpadQueryFn inkpad_query_fn, EventCallback on_event) {
    bus_busy_fn_ = std::move(bus_busy_fn);
    inkpad_query_fn_ = std::move(inkpad_query_fn);
    on_event_ = std::move(on_event);
    LoadCalibFromNvs();

    raw_queue_ = xQueueCreate(32, sizeof(RawMsg));
    if (!raw_queue_) {
        ESP_LOGE(TAG, "Failed to create touch raw queue");
        return;
    }
    xTaskCreatePinnedToCore(SampleTaskEntry, "elan_touch_io", 4096, this, 3, &sample_task_, 0);
}

bool ElanTouchDriver::LoadCalibFromNvs() {
    nvs_handle_t h = 0;
    if (nvs_open(kNvsNamespace, NVS_READONLY, &h) != ESP_OK) {
        return false;
    }
    NvsAffineBlob blob = {};
    size_t sz = sizeof(blob);
    esp_err_t e = nvs_get_blob(h, kNvsKeyMatrix, &blob, &sz);
    nvs_close(h);
    if (e == ESP_OK && sz == sizeof(blob) && blob.magic == kNvsAffineMagic) {
        std::memcpy(calib_.c, blob.c, sizeof(calib_.c));
        calib_.is_calibrated = true;
        ESP_LOGI(TAG, "Loaded 5-point touch calibration from NVS");
        return true;
    }
    return false;
}

bool ElanTouchDriver::SaveCalibToNvs(const elan_touch::AffineCalib& cal) {
    nvs_handle_t h = 0;
    if (nvs_open(kNvsNamespace, NVS_READWRITE, &h) != ESP_OK) {
        return false;
    }
    NvsAffineBlob blob = {};
    blob.magic = kNvsAffineMagic;
    std::memcpy(blob.c, cal.c, sizeof(blob.c));
    esp_err_t e = nvs_set_blob(h, kNvsKeyMatrix, &blob, sizeof(blob));
    if (e == ESP_OK) e = nvs_commit(h);
    nvs_close(h);
    ESP_LOGI(TAG, "Saved 5-point touch calibration to NVS (ok=%d)", e == ESP_OK ? 1 : 0);
    return e == ESP_OK;
}

bool ElanTouchDriver::BeginCalibration(CalibStepCallback on_step, CalibDoneCallback on_done) {
    if (!detected_.load()) {
        ESP_LOGW(TAG, "Touch controller not detected; cannot start calibration");
        return false;
    }
    on_calib_step_ = std::move(on_step);
    on_calib_done_ = std::move(on_done);
    calib_idx_ = 0;
    calib_wait_release_ = false;
    tracker_.Reset();
    calibrating_.store(true);
    if (on_calib_step_) on_calib_step_(0, false);
    ESP_LOGI(TAG, "Entered 5-point ELAN touch calibration");
    return true;
}

void ElanTouchDriver::CancelCalibration() {
    if (!calibrating_.exchange(false)) return;
    tracker_.Reset();
    if (on_calib_done_) on_calib_done_(false);
}

void ElanTouchDriver::HandleCalibPacket(const elan_touch::RawContacts& raw) {
    if (calib_wait_release_) {
        if (raw.count == 0) {
            calib_wait_release_ = false;
        }
        return;
    }
    if (raw.count != 1) return;

    calib_raw_[calib_idx_] = raw.pt[0];
    calib_wait_release_ = true;
    ++calib_idx_;
    ESP_LOGI(TAG, "Calib point %d/5 raw=(%d,%d)", calib_idx_, raw.pt[0].x, raw.pt[0].y);

    if (calib_idx_ < 5) {
        if (on_calib_step_) on_calib_step_(calib_idx_, false);
        return;
    }

    elan_touch::AffineCalib fitted;
    if (elan_touch::FitFivePointAffine(calib_raw_, &fitted)) {
        calib_ = fitted;
        SaveCalibToNvs(calib_);
        calibrating_.store(false);
        tracker_.Reset();
        if (on_calib_done_) on_calib_done_(true);
    } else {
        ESP_LOGW(TAG, "5-point affine fit failed (degenerate/high residual); restarting from point 1/5");
        calib_idx_ = 0;
        if (on_calib_step_) on_calib_step_(0, true);
    }
}

void ElanTouchDriver::SampleTaskEntry(void* arg) {
    static_cast<ElanTouchDriver*>(arg)->SampleLoop();
    vTaskDelete(nullptr);
}

void ElanTouchDriver::DispatchTaskEntry(void* arg) {
    static_cast<ElanTouchDriver*>(arg)->DispatchLoop();
    vTaskDelete(nullptr);
}

void ElanTouchDriver::SampleLoop() {
    if (!cfg_.i2c_bus || cfg_.int_pin == GPIO_NUM_NC) {
        return;
    }

    // Configure INT pin with internal pull-up so an unwired FPC stays cleanly HIGH
    gpio_config_t irq_cfg = {};
    irq_cfg.pin_bit_mask = (1ULL << cfg_.int_pin);
    irq_cfg.mode = GPIO_MODE_INPUT;
    irq_cfg.pull_up_en = GPIO_PULLUP_ENABLE;
    irq_cfg.pull_down_en = GPIO_PULLDOWN_DISABLE;
    irq_cfg.intr_type = GPIO_INTR_NEGEDGE;
    if (gpio_config(&irq_cfg) != ESP_OK) {
        ESP_LOGE(TAG, "Failed to configure TOUCH INT GPIO%d", static_cast<int>(cfg_.int_pin));
        return;
    }

    // Hardware reset via TCA9555 EXIO1 (wait while OV2640 is busy)
    auto wait_bus_free = [&]() {
        while (!stop_.load() && bus_busy_fn_ && bus_busy_fn_()) {
            vTaskDelay(pdMS_TO_TICKS(50));
        }
    };

    if (cfg_.io_expander && cfg_.rst_exio_mask != 0) {
        wait_bus_free();
        esp_io_expander_set_level(cfg_.io_expander, cfg_.rst_exio_mask, 0);
        vTaskDelay(pdMS_TO_TICKS(25));
        wait_bus_free();
        esp_io_expander_set_level(cfg_.io_expander, cfg_.rst_exio_mask, 1);
    }

    // Non-blocking 5-second finger-off self-calibration window required by eKTF2536
    ESP_LOGI(TAG, "ELAN eKTF2536 background 5s self-calibration started (non-blocking)");
    for (int i = 0; i < 50 && !stop_.load(); ++i) {
        vTaskDelay(pdMS_TO_TICKS(100));
    }
    if (stop_.load()) return;

    // Probe 0x15 on shared I2C bus; cleanly disable if touch ribbon is not wired yet
    wait_bus_free();
    esp_err_t probe = i2c_master_probe(cfg_.i2c_bus, cfg_.i2c_addr, 200);
    if (probe != ESP_OK) {
        ESP_LOGI(TAG, "ELAN eKTF2536 not detected at 0x%02X (%s); touch disabled cleanly",
                 static_cast<unsigned>(cfg_.i2c_addr), esp_err_to_name(probe));
        return;
    }

    i2c_device_config_t dev_cfg = {};
    dev_cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
    dev_cfg.device_address = cfg_.i2c_addr;
    dev_cfg.scl_speed_hz = cfg_.scl_speed_hz;
    dev_cfg.scl_wait_us = 1500000;  // eKTF2536 clock-stretching allowance from Mr-Pian reference
    if (i2c_master_bus_add_device(cfg_.i2c_bus, &dev_cfg, &i2c_dev_) != ESP_OK) {
        ESP_LOGE(TAG, "Failed to attach ELAN touch I2C device 0x%02X", static_cast<unsigned>(cfg_.i2c_addr));
        return;
    }

    detected_.store(true);
    ESP_LOGI(TAG, "ELAN eKTF2536 detected at 0x%02X (100kHz, INT=GPIO%d level=%d, calibrated=%d)",
             static_cast<unsigned>(cfg_.i2c_addr), static_cast<int>(cfg_.int_pin),
             gpio_get_level(cfg_.int_pin), calib_.is_calibrated ? 1 : 0);

    // Boot-time diagnostic direct read (even if INT==1) to inspect any pending hello/touch packet
    {
        uint8_t probe_pkt[21] = {};
        wait_bus_free();
        esp_err_t pe = i2c_master_receive(i2c_dev_, probe_pkt, sizeof(probe_pkt), 400);
        ESP_LOGI(TAG, "ELAN boot direct-read err=%s INT=%d bytes=%02X %02X %02X %02X %02X %02X %02X %02X",
                 esp_err_to_name(pe), gpio_get_level(cfg_.int_pin),
                 probe_pkt[0], probe_pkt[1], probe_pkt[2], probe_pkt[3],
                 probe_pkt[4], probe_pkt[5], probe_pkt[6], probe_pkt[7]);
    }

    // Spawn high-level gesture dispatcher task with 10 KB stack (safe for SceneModel + NVS + LVGL)
    xTaskCreatePinnedToCore(DispatchTaskEntry, "elan_touch_ui", 10240, this, 2, &dispatch_task_, 1);

    esp_err_t isr_err = gpio_install_isr_service(0);
    if (isr_err == ESP_OK || isr_err == ESP_ERR_INVALID_STATE) {
        gpio_isr_handler_add(cfg_.int_pin, IntIsrHandler, this);
    }

    uint8_t pkt[21];
    int64_t last_diag_us = 0;
    int64_t last_poll_us = 0;
    bool int_ever_low = (gpio_get_level(cfg_.int_pin) == 0);
    uint32_t bad_hdr_cnt = 0;
    while (!stop_.load()) {
        int int_lvl = gpio_get_level(cfg_.int_pin);
        if (int_lvl == 0) int_ever_low = true;
        bool do_fallback_poll = false;
        if (int_lvl != 0) {
            int64_t now_us = esp_timer_get_time();
            if (calibrating_.load() && (now_us - last_diag_us) >= 3'000'000LL) {
                last_diag_us = now_us;
                ESP_LOGI(TAG, "CALIB diag: INT(GPIO%d)=1 (int_ever_low=%d)",
                         static_cast<int>(cfg_.int_pin), int_ever_low ? 1 : 0);
            }
            // If INT has never gone low (e.g. loose IO6 wire), poll I2C every 25ms (40Hz smooth!) as fallback
            if (!int_ever_low && (now_us - last_poll_us) >= 25'000LL) {
                last_poll_us = now_us;
                do_fallback_poll = true;
            } else {
                ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(15));
                continue;
            }
        }
        if (bus_busy_fn_ && bus_busy_fn_()) {
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        esp_err_t rx_err = i2c_master_receive(i2c_dev_, pkt, sizeof(pkt), do_fallback_poll ? 150 : 1800);
        if (rx_err != ESP_OK) {
            if (!do_fallback_poll) {
                ESP_LOGW(TAG, "TOUCH i2c_master_receive failed: %s (INT=%d)",
                         esp_err_to_name(rx_err), gpio_get_level(cfg_.int_pin));
            }
            vTaskDelay(pdMS_TO_TICKS(50));
            continue;
        }
        elan_touch::RawContacts raw{};
        if (!elan_touch::ParseElanPacket(pkt, &raw)) {
            if (!do_fallback_poll && (++bad_hdr_cnt <= 8 || (bad_hdr_cnt % 20) == 0)) {
                ESP_LOGI(TAG, "TOUCH non-0x5A pkt #%u: %02X %02X %02X %02X %02X %02X %02X %02X",
                         static_cast<unsigned>(bad_hdr_cnt),
                         pkt[0], pkt[1], pkt[2], pkt[3], pkt[4], pkt[5], pkt[6], pkt[7]);
            }
            vTaskDelay(pdMS_TO_TICKS(5));
            continue;
        }
        static uint8_t s_prev_cnt = 0;
        if (raw.count != s_prev_cnt) {
            ESP_LOGI(TAG, "TOUCH n=%u raw0=(%d,%d) via=%s", static_cast<unsigned>(raw.count),
                     raw.count ? raw.pt[0].x : 0, raw.count ? raw.pt[0].y : 0,
                     do_fallback_poll ? "poll(check IO6!)" : "INT");
            s_prev_cnt = raw.count;
        }
        RawMsg msg = {raw, esp_timer_get_time() / 1000};
        if (xQueueSend(raw_queue_, &msg, pdMS_TO_TICKS(10)) != pdPASS) {
            // Queue full during heavy load: drop oldest to preserve latest pen-up!
            RawMsg dropped;
            xQueueReceive(raw_queue_, &dropped, 0);
            xQueueSend(raw_queue_, &msg, 0);
        }
        vTaskDelay(pdMS_TO_TICKS(5));
    }
}

void ElanTouchDriver::DispatchLoop() {
    while (!stop_.load()) {
        RawMsg msg{};
        if (xQueueReceive(raw_queue_, &msg, pdMS_TO_TICKS(80)) == pdPASS) {
            if (calibrating_.load()) {
                HandleCalibPacket(msg.contacts);
                continue;
            }
            bool inkpad = inkpad_query_fn_ && inkpad_query_fn_();
            elan_touch::Point p0{}, p1{}, raw0{};
            if (msg.contacts.count >= 1) {
                raw0 = msg.contacts.pt[0];
                p0 = elan_touch::MapRawPoint(calib_, raw0);
            }
            if (msg.contacts.count >= 2) {
                p1 = elan_touch::MapRawPoint(calib_, msg.contacts.pt[1]);
            }
            auto ev = tracker_.Update(msg.contacts.count, p0, p1, raw0, msg.ts_ms, inkpad);
            if (ev.kind != elan_touch::GestureKind::None && on_event_) {
                on_event_(ev);
            }
        } else if (!calibrating_.load()) {
            bool inkpad = inkpad_query_fn_ && inkpad_query_fn_();
            auto ev = tracker_.CheckLongPressTick(esp_timer_get_time() / 1000, inkpad);
            if (ev.kind != elan_touch::GestureKind::None && on_event_) {
                on_event_(ev);
            }
        }
    }
}
