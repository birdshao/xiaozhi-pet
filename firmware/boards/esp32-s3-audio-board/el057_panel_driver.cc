#include "el057_panel_driver.h"
#include "el057_panel_a24_data.h"

#include <algorithm>
#include <cstring>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <freertos/task.h>

#define TAG "El057PanelDriver"

namespace {

constexpr size_t kDmaBufBytes = 4096;

struct ScopedBusyFlag {
    std::atomic<bool>& flag;
    explicit ScopedBusyFlag(std::atomic<bool>& f) : flag(f) { flag.store(true); }
    ~ScopedBusyFlag() { flag.store(false); }
};

}  // namespace

El057PanelDriver::El057PanelDriver(const El057HardwareConfig& cfg) : cfg_(cfg) {
    hw_mutex_ = xSemaphoreCreateMutex();
    shown_partial4_ = static_cast<uint8_t*>(
        heap_caps_calloc(el057::kPartialBytes, 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    dma_buf_ = static_cast<uint8_t*>(
        heap_caps_malloc(kDmaBufBytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL));
}

El057PanelDriver::~El057PanelDriver() {
    DeepSleep();
    if (spi_pix_) {
        spi_bus_remove_device(spi_pix_);
        spi_pix_ = nullptr;
    }
    if (spi_reg_) {
        spi_bus_remove_device(spi_reg_);
        spi_reg_ = nullptr;
    }
    if (shown_partial4_) {
        heap_caps_free(shown_partial4_);
        shown_partial4_ = nullptr;
    }
    if (dma_buf_) {
        heap_caps_free(dma_buf_);
        dma_buf_ = nullptr;
    }
    if (hw_mutex_) {
        vSemaphoreDelete(hw_mutex_);
        hw_mutex_ = nullptr;
    }
}

void El057PanelDriver::InitGpio() {
    gpio_config_t out_cfg = {};
    out_cfg.intr_type = GPIO_INTR_DISABLE;
    out_cfg.mode = GPIO_MODE_OUTPUT;
    out_cfg.pin_bit_mask = (1ULL << cfg_.cs_pin) | (1ULL << cfg_.dc_pin) | (1ULL << cfg_.rst_pin);
    out_cfg.pull_up_en = GPIO_PULLUP_ENABLE;
    out_cfg.pull_down_en = GPIO_PULLDOWN_DISABLE;
    ESP_ERROR_CHECK(gpio_config(&out_cfg));

    gpio_set_level(static_cast<gpio_num_t>(cfg_.cs_pin), 1);
    gpio_set_level(static_cast<gpio_num_t>(cfg_.dc_pin), 1);
    gpio_set_level(static_cast<gpio_num_t>(cfg_.rst_pin), 1);

    gpio_config_t in_cfg = {};
    in_cfg.intr_type = GPIO_INTR_DISABLE;
    in_cfg.mode = GPIO_MODE_INPUT;
    in_cfg.pin_bit_mask = (1ULL << cfg_.busy_pin);
    in_cfg.pull_up_en = GPIO_PULLUP_DISABLE;
    in_cfg.pull_down_en = GPIO_PULLDOWN_ENABLE;
    ESP_ERROR_CHECK(gpio_config(&in_cfg));
}

bool El057PanelDriver::InitSpi() {
    spi_bus_config_t buscfg = {};
    buscfg.mosi_io_num = cfg_.mosi_pin;
    buscfg.miso_io_num = GPIO_NUM_NC;
    buscfg.sclk_io_num = cfg_.sck_pin;
    buscfg.quadwp_io_num = GPIO_NUM_NC;
    buscfg.quadhd_io_num = GPIO_NUM_NC;
    buscfg.max_transfer_sz = static_cast<int>(kDmaBufBytes);
    esp_err_t e = spi_bus_initialize(cfg_.spi_host, &buscfg, SPI_DMA_CH_AUTO);
    if (e != ESP_OK && e != ESP_ERR_INVALID_STATE) {
        ESP_LOGE(TAG, "spi_bus_initialize failed: %s", esp_err_to_name(e));
        return false;
    }

    // Conservative 1 MHz device for commands & 260-byte LUT register writes
    spi_device_interface_config_t reg_dev = {};
    reg_dev.clock_speed_hz = cfg_.reg_spi_hz > 0 ? cfg_.reg_spi_hz : 1000000;
    reg_dev.mode = 0;
    reg_dev.spics_io_num = -1;
    reg_dev.queue_size = 1;
    if (spi_bus_add_device(cfg_.spi_host, &reg_dev, &spi_reg_) != ESP_OK) {
        return false;
    }

    // Fast 16 MHz device for 0x10 bulk pixel DMA streaming (~67ms per 134KB frame)
    spi_device_interface_config_t pix_dev = {};
    pix_dev.clock_speed_hz = cfg_.pixel_spi_hz > 0 ? cfg_.pixel_spi_hz : (16 * 1000 * 1000);
    pix_dev.mode = 0;
    pix_dev.spics_io_num = -1;
    pix_dev.queue_size = 1;
    if (spi_bus_add_device(cfg_.spi_host, &pix_dev, &spi_pix_) != ESP_OK) {
        return false;
    }
    return true;
}

bool El057PanelDriver::Init() {
    if (!hw_mutex_ || !shown_partial4_ || !dma_buf_) {
        ESP_LOGE(TAG, "Failed to allocate PSRAM/DMA buffers");
        return false;
    }
    if (!el057::ValidatePanelA24(kEl057PanelA24Bin, kEl057PanelA24Size)) {
        ESP_LOGE(TAG, "panel_a24.bin CRC32 mismatch!");
        return false;
    }
    InitGpio();
    if (!InitSpi()) {
        return false;
    }
    ESP_LOGI(TAG, "El057PanelDriver initialized (panel_a24 OK, reg=%d Hz, pix=%d Hz, VCOM=0x%02X, T%d)",
             cfg_.reg_spi_hz, cfg_.pixel_spi_hz, static_cast<unsigned>(vcom_.load()), temp_seg_.load());
    return true;
}

void El057PanelDriver::SetVcom(uint8_t vdcs) {
    if (vdcs > 0x3Fu) vdcs = 0x3Fu;
    vcom_.store(vdcs);
    vcom_dirty_.store(true);
}

void El057PanelDriver::SetTempSegment(int seg) {
    if (seg < 0) seg = 0;
    if (seg > 9) seg = 9;
    temp_seg_.store(seg);
}

void El057PanelDriver::HardwareReset() {
    gpio_set_level(static_cast<gpio_num_t>(cfg_.rst_pin), 0);
    vTaskDelay(pdMS_TO_TICKS(50));
    gpio_set_level(static_cast<gpio_num_t>(cfg_.rst_pin), 1);
    vTaskDelay(pdMS_TO_TICKS(150));
}

void El057PanelDriver::SendCmd(uint8_t cmd) {
    gpio_set_level(static_cast<gpio_num_t>(cfg_.dc_pin), 0);
    gpio_set_level(static_cast<gpio_num_t>(cfg_.cs_pin), 0);
    spi_transaction_t t = {};
    t.length = 8;
    t.flags = SPI_TRANS_USE_TXDATA;
    t.tx_data[0] = cmd;
    spi_device_polling_transmit(spi_reg_, &t);
    gpio_set_level(static_cast<gpio_num_t>(cfg_.cs_pin), 1);
}

void El057PanelDriver::SendReg(uint8_t cmd, const uint8_t* data, size_t len) {
    SendCmd(cmd);
    if (!data || len == 0) return;
    gpio_set_level(static_cast<gpio_num_t>(cfg_.dc_pin), 1);
    gpio_set_level(static_cast<gpio_num_t>(cfg_.cs_pin), 0);
    size_t off = 0;
    while (off < len) {
        size_t n = std::min(len - off, kDmaBufBytes);
        std::memcpy(dma_buf_, data + off, n);
        spi_transaction_t t = {};
        t.length = n * 8;
        t.tx_buffer = dma_buf_;
        spi_device_polling_transmit(spi_reg_, &t);
        off += n;
    }
    gpio_set_level(static_cast<gpio_num_t>(cfg_.cs_pin), 1);
}

void El057PanelDriver::SendRegByte(uint8_t cmd, uint8_t val) {
    SendReg(cmd, &val, 1);
}

void El057PanelDriver::BeginPixelStream() {
    SendCmd(0x10);
    gpio_set_level(static_cast<gpio_num_t>(cfg_.dc_pin), 1);
    gpio_set_level(static_cast<gpio_num_t>(cfg_.cs_pin), 0);
}

void El057PanelDriver::StreamPixelChunk(const uint8_t* data, size_t len) {
    if (!data || len == 0) return;
    size_t off = 0;
    while (off < len) {
        size_t n = std::min(len - off, kDmaBufBytes);
        std::memcpy(dma_buf_, data + off, n);
        spi_transaction_t t = {};
        t.length = n * 8;
        t.tx_buffer = dma_buf_;
        spi_device_polling_transmit(spi_pix_, &t);
        off += n;
    }
}

void El057PanelDriver::EndPixelStream() {
    gpio_set_level(static_cast<gpio_num_t>(cfg_.cs_pin), 1);
}

bool El057PanelDriver::WaitBusyLevel(int target_level, int timeout_ms, int fallback_ms, const char* tag) {
    if (!busy_pin_working_) {
        if (target_level == 1 && gpio_get_level(static_cast<gpio_num_t>(cfg_.busy_pin)) == 1) {
            busy_pin_working_ = true;
            ESP_LOGI(TAG, "BUSY_N (GPIO%d) recovered HIGH at %s", cfg_.busy_pin, tag);
        } else {
            if (fallback_ms > 0) vTaskDelay(pdMS_TO_TICKS(fallback_ms));
            return true;
        }
    }
    int64_t t0 = esp_timer_get_time();
    while (gpio_get_level(static_cast<gpio_num_t>(cfg_.busy_pin)) != target_level) {
        if ((esp_timer_get_time() - t0) >= static_cast<int64_t>(timeout_ms) * 1000LL) {
            ESP_LOGW(TAG, "BUSY_N wait(%d) timeout at %s (%d ms)", target_level, tag, timeout_ms);
            return false;
        }
        vTaskDelay(pdMS_TO_TICKS(2));
    }
    return true;
}

bool El057PanelDriver::PowerLocked(bool on) {
    if (on == powered_) return true;
    if (on) powered_ = true;  // Mark tentatively so failure path still forces 0x02 off
    SendCmd(on ? 0x04 : 0x02);
    vTaskDelay(pdMS_TO_TICKS(20));
    SendCmd(0x71);
    bool ok = WaitBusyLevel(1, 5000, on ? 120 : 80, on ? "R04H PowerON" : "R02H PowerOFF");
    if (ok) {
        powered_ = on;
    } else if (!on) {
        powered_ = false;
    }
    return ok;
}

bool El057PanelDriver::EnsureStartedLocked() {
    if (!initialized_) {
        int busy_before = gpio_get_level(static_cast<gpio_num_t>(cfg_.busy_pin));
        HardwareReset();
        SendCmd(0x71);
        if (!WaitBusyLevel(1, 2000, 150, "Init BUSY")) {
            busy_pin_working_ = false;
            ESP_LOGW(TAG, "BUSY_N GPIO%d stuck LOW (before=%d); using timed fallback",
                     cfg_.busy_pin, busy_before);
        }
        vTaskDelay(pdMS_TO_TICKS(50));

        // Verified Mr-Pian EL057TD1 initialization sequence:
        // R00 = 0xEF, 0x88 enables register-loaded custom LUTs!
        // R30 = 0x3A sets 100 Hz frame rate matching waveforms.h timing tables!
        // R50 = 0x77 sets DDX=1 matching UC8159C KPixel slot register mapping!
        const uint8_t pwr[]  = {0x37, 0x00};
        const uint8_t psr[]  = {0xEF, 0x88};
        const uint8_t btst[] = {0xC7, 0xCC, 0x15};
        const uint8_t tres[] = {0x02, 0x58, 0x01, 0xC0};  // 600 x 448

        SendReg(0x01, pwr, sizeof(pwr));
        SendReg(0x00, psr, sizeof(psr));
        SendRegByte(0x30, 0x3A);
        SendRegByte(0x82, vcom_.load());
        SendReg(0x06, btst, sizeof(btst));
        SendRegByte(0x50, 0x77);
        SendRegByte(0x60, 0x22);
        SendRegByte(0x65, 0x00);
        SendReg(0x61, tres, sizeof(tres));
        vcom_dirty_.store(false);
        active_bank_ = el057::LutBank::None;
        initialized_ = true;

        bool ok = PowerLocked(true);
        vTaskDelay(pdMS_TO_TICKS(100));  // Extra HV settle margin on cold start
        return ok;
    }

    if (vcom_dirty_.exchange(false)) {
        uint8_t v = vcom_.load();
        SendRegByte(0x82, v);
        ESP_LOGI(TAG, "Updated VCOM R82H=0x%02X (-%.2fV)", v, v * 0.05f);
    }
    return PowerLocked(true);
}

bool El057PanelDriver::LoadBankLocked(el057::LutBank bank, unsigned seg) {
    if (seg > 9) seg = 9;
    if (active_bank_ == bank &&
        (bank == el057::LutBank::Steps4Gray || bank == el057::LutBank::FastAnimBw || active_bank_seg_ == seg)) {
        return true;
    }

    uint8_t table[260];
    const unsigned n = el057::FullFactoryScans(kEl057PanelA24Bin, seg);
    for (unsigned op = 0x20; op <= 0x29; ++op) {
        unsigned width = (op == 0x20) ? 11u : ((op == 0x29) ? 10u : 13u);
        const uint8_t* src = table;
        if (op == 0x29) {
            src = kEl057PanelA24Bin + 23000 + 200 * seg;
        } else if (bank == el057::LutBank::Factory) {
            src = (op == 0x20) ? (kEl057PanelA24Bin + 20800 + 220 * seg)
                               : (kEl057PanelA24Bin + 2080 * seg + 260 * (op - 0x21));
        } else if (bank == el057::LutBank::BipolarFull) {
            const uint8_t* base = (op == 0x20) ? el057::kBwVcomLut
                                : (op == 0x25) ? el057::kBwBlackLut
                                : (op == 0x26) ? el057::kBwWhiteLut
                                               : nullptr;
            if (base) {
                el057::BuildScaledBipolarLut(table, base, width, n);
            } else {
                std::memset(table, 0, width * 20u);
            }
        } else if (bank == el057::LutBank::FastAnimBw) {
            const uint8_t* base = (op == 0x20) ? el057::kFastAnimVcomLut
                                : (op == 0x25) ? el057::kFastAnimBlackLut
                                : (op == 0x26) ? el057::kFastAnimWhiteLut
                                               : nullptr;
            if (base) {
                std::memcpy(table, base, width * 20u);
            } else {
                std::memset(table, 0, width * 20u);
            }
        } else if (bank == el057::LutBank::Steps4Gray) {
            unsigned code = 0;
            if (op != 0x20) {
                while (code < 8 && el057::SourceRegForAction(static_cast<uint8_t>(code)) != op) {
                    ++code;
                }
            }
            el057::BuildStepLut(width, code, table);
        }
        SendReg(static_cast<uint8_t>(op), src, width * 20u);
    }

    active_bank_ = bank;
    active_bank_seg_ = seg;
    return true;
}

bool El057PanelDriver::TriggerSingleR11Locked(int fallback_ms, const char* tag) {
    // Single 0x11 trigger (eliminates redundant 0x11 + 0x12 double-wait overhead!).
    SendCmd(0x11);
    if (busy_pin_working_) {
        WaitBusyLevel(0, 600, 0, tag);
    }
    bool ok = WaitBusyLevel(1, 20000, fallback_ms, tag);
    refresh_count_.fetch_add(1);
    return ok;
}

bool El057PanelDriver::SolidLocked(unsigned seg, bool black) {
    LoadBankLocked(el057::LutBank::BipolarFull, seg);
    uint8_t fill = black ? 0x44u : 0x55u;
    std::memset(dma_buf_, fill, kDmaBufBytes);
    BeginPixelStream();
    size_t rem = el057::kGray16Bytes;
    while (rem > 0) {
        size_t n = std::min(rem, kDmaBufBytes);
        spi_transaction_t t = {};
        t.length = n * 8;
        t.tx_buffer = dma_buf_;
        spi_device_polling_transmit(spi_pix_, &t);
        rem -= n;
    }
    EndPixelStream();
    bool ok = TriggerSingleR11Locked(760, black ? "BipolarSolidBlack" : "BipolarSolidWhite");
    if (ok) {
        std::memset(shown_partial4_, black ? 0xFF : 0x00, el057::kPartialBytes);
        image_state_ = el057::PanelImageState::Mono;
    }
    return ok;
}

bool El057PanelDriver::PatchPartialLocked(el057::Rect rect, const uint8_t* full_partial4_buf) {
    rect = rect.Clamped();
    if (rect.Empty()) return true;

    // 4 KB DMA staging buffer holds up to 13 rows (13 * 300 = 3900 B <= 4096 B)
    constexpr int kRowsPerChunk = static_cast<int>(kDmaBufBytes / el057::kRowPackedBytes);
    uint8_t row_buf[el057::kRowPackedBytes];

    for (unsigned pass = 0; pass < el057::kStepPasses; ++pass) {
        // Quick scan to check if this pass actually has any active transitions in rect
        bool pass_active = false;
        for (int y = rect.y; y < rect.y + rect.h && !pass_active; ++y) {
            const uint8_t* old_row = shown_partial4_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
            const uint8_t* tgt_row =
                full_partial4_buf ? (full_partial4_buf + static_cast<size_t>(y) * el057::kRowPartialBytes) : nullptr;
            for (int x = rect.x; x < rect.x + rect.w; ++x) {
                uint8_t old_p = el057::GetPacked2(old_row, x);
                uint8_t tgt_p = tgt_row ? el057::GetPacked2(tgt_row, x) : 0u;
                if (el057::StepRouteCode(old_p, tgt_p, pass) != 0u) {
                    pass_active = true;
                    break;
                }
            }
        }
        if (!pass_active) continue;

        if (!EnsureStartedLocked()) return false;
        LoadBankLocked(el057::LutBank::Steps4Gray, static_cast<unsigned>(temp_seg_.load()));
        BeginPixelStream();

        int y = 0;
        while (y < el057::kHeight) {
            int batch = std::min(kRowsPerChunk, el057::kHeight - y);
            uint8_t* dst = dma_buf_;
            for (int r = 0; r < batch; ++r, ++y) {
                if (y < rect.y || y >= rect.y + rect.h) {
                    std::memset(dst, 0x00, el057::kRowPackedBytes);
                } else {
                    std::memset(row_buf, 0x00, sizeof(row_buf));
                    const uint8_t* old_row = shown_partial4_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
                    const uint8_t* tgt_row =
                        full_partial4_buf ? (full_partial4_buf + static_cast<size_t>(y) * el057::kRowPartialBytes) : nullptr;
                    for (int x = rect.x; x < rect.x + rect.w; ++x) {
                        uint8_t old_p = el057::GetPacked2(old_row, x);
                        uint8_t tgt_p = tgt_row ? el057::GetPacked2(tgt_row, x) : 0u;
                        uint8_t code = el057::StepRouteCode(old_p, tgt_p, pass);
                        if (code != 0u) {
                            row_buf[x >> 1] |= static_cast<uint8_t>(code << ((x & 1) ? 0 : 4));
                        }
                    }
                    std::memcpy(dst, row_buf, el057::kRowPackedBytes);
                }
                dst += el057::kRowPackedBytes;
            }
            spi_transaction_t t = {};
            t.length = static_cast<size_t>(batch) * el057::kRowPackedBytes * 8u;
            t.tx_buffer = dma_buf_;
            spi_device_polling_transmit(spi_pix_, &t);
        }
        EndPixelStream();

        if (!TriggerSingleR11Locked(180, pass == 0 ? "Steps4GrayPass0" : "Steps4GrayPass1")) {
            return false;
        }
    }

    // Commit exact new dose ledger only after all active passes succeeded
    for (int y = rect.y; y < rect.y + rect.h; ++y) {
        uint8_t* old_row = shown_partial4_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
        const uint8_t* tgt_row =
            full_partial4_buf ? (full_partial4_buf + static_cast<size_t>(y) * el057::kRowPartialBytes) : nullptr;
        for (int x = rect.x; x < rect.x + rect.w; ++x) {
            el057::SetPacked2(old_row, x, tgt_row ? el057::GetPacked2(tgt_row, x) : 0u);
        }
    }
    return true;
}

bool El057PanelDriver::RepayLocked() {
    if (image_state_ == el057::PanelImageState::Partial4) {
        el057::Rect full = {0, 0, el057::kWidth, el057::kHeight};
        if (!PatchPartialLocked(full, nullptr)) {
            return false;
        }
        image_state_ = el057::PanelImageState::Mono;
    }
    return true;
}

bool El057PanelDriver::FinishLocked(bool ok) {
    // HARD PANEL PROTECTION RULE: Always cut ~40V HV immediately after every refresh!
    bool off_ok = PowerLocked(false);
    if (!ok || !off_ok) {
        image_state_ = el057::PanelImageState::Unknown;
    }
    return ok && off_ok;
}

bool El057PanelDriver::ClearSolid(bool black) {
    xSemaphoreTake(hw_mutex_, portMAX_DELAY);
    ScopedBusyFlag busy(busy_now_);
    bool ok = RepayLocked() && EnsureStartedLocked() &&
              SolidLocked(static_cast<unsigned>(temp_seg_.load()), black);
    ok = FinishLocked(ok);
    xSemaphoreGive(hw_mutex_);
    return ok;
}

bool El057PanelDriver::RepayPartial() {
    xSemaphoreTake(hw_mutex_, portMAX_DELAY);
    ScopedBusyFlag busy(busy_now_);
    bool ok = RepayLocked();
    ok = FinishLocked(ok);
    xSemaphoreGive(hw_mutex_);
    return ok;
}

bool El057PanelDriver::DrawBipolarFullMono(const uint8_t* partial4_buf, size_t len) {
    if (!partial4_buf || len < el057::kPartialBytes) return false;
    xSemaphoreTake(hw_mutex_, portMAX_DELAY);
    ScopedBusyFlag busy(busy_now_);

    bool ok = RepayLocked() && EnsureStartedLocked();
    if (ok) {
        LoadBankLocked(el057::LutBank::BipolarFull, static_cast<unsigned>(temp_seg_.load()));
        BeginPixelStream();

        constexpr int kRowsPerChunk = static_cast<int>(kDmaBufBytes / el057::kRowPackedBytes);
        int y = 0;
        while (y < el057::kHeight) {
            int batch = std::min(kRowsPerChunk, el057::kHeight - y);
            uint8_t* dst = dma_buf_;
            for (int r = 0; r < batch; ++r, ++y) {
                const uint8_t* src_row = partial4_buf + static_cast<size_t>(y) * el057::kRowPartialBytes;
                uint8_t* led_row = shown_partial4_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
                for (int x = 0; x < el057::kWidth; x += 2) {
                    bool b0 = el057::GetPacked2(src_row, x) >= 2u;
                    bool b1 = el057::GetPacked2(src_row, x + 1) >= 2u;
                    dst[x >> 1] = static_cast<uint8_t>(((b0 ? 4u : 5u) << 4) | (b1 ? 4u : 5u));
                    el057::SetPacked2(led_row, x, b0 ? 3u : 0u);
                    el057::SetPacked2(led_row, x + 1, b1 ? 3u : 0u);
                }
                dst += el057::kRowPackedBytes;
            }
            spi_transaction_t t = {};
            t.length = static_cast<size_t>(batch) * el057::kRowPackedBytes * 8u;
            t.tx_buffer = dma_buf_;
            spi_device_polling_transmit(spi_pix_, &t);
        }
        EndPixelStream();
        ok = TriggerSingleR11Locked(760, "BipolarFullMono");
        if (ok) {
            image_state_ = el057::PanelImageState::Mono;
        }
    }

    ok = FinishLocked(ok);
    xSemaphoreGive(hw_mutex_);
    return ok;
}

bool El057PanelDriver::DrawFastAnimBwDiff(const uint8_t* partial4_buf, size_t len) {
    if (!partial4_buf || len < el057::kPartialBytes) return false;
    xSemaphoreTake(hw_mutex_, portMAX_DELAY);
    ScopedBusyFlag busy(busy_now_);

    // Check if frame is identical to Mono ledger to skip unnecessary boost
    if (image_state_ == el057::PanelImageState::Mono) {
        bool any_diff = false;
        for (size_t i = 0; i < el057::kPartialBytes && !any_diff; ++i) {
            uint8_t s = partial4_buf[i];
            uint8_t o = shown_partial4_[i];
            for (int k = 0; k < 4; ++k) {
                uint8_t sp = ((s >> (6 - 2 * k)) & 3u) >= 2u ? 3u : 0u;
                uint8_t op = ((o >> (6 - 2 * k)) & 3u);
                if (sp != op) {
                    any_diff = true;
                    break;
                }
            }
        }
        if (!any_diff) {
            xSemaphoreGive(hw_mutex_);
            return true;
        }
    }

    bool ok = RepayLocked() && EnsureStartedLocked();
    if (ok) {
        // Use custom 7+7 zero-DC ultra-fast animation LUT (~151ms BUSY @ 100Hz)!
        LoadBankLocked(el057::LutBank::FastAnimBw, static_cast<unsigned>(temp_seg_.load()));
        BeginPixelStream();

        const bool diff_valid = (image_state_ == el057::PanelImageState::Mono);
        constexpr int kRowsPerChunk = static_cast<int>(kDmaBufBytes / el057::kRowPackedBytes);
        int y = 0;
        while (y < el057::kHeight) {
            int batch = std::min(kRowsPerChunk, el057::kHeight - y);
            uint8_t* dst = dma_buf_;
            for (int r = 0; r < batch; ++r, ++y) {
                const uint8_t* src_row = partial4_buf + static_cast<size_t>(y) * el057::kRowPartialBytes;
                uint8_t* led_row = shown_partial4_ + static_cast<size_t>(y) * el057::kRowPartialBytes;
                for (int x = 0; x < el057::kWidth; x += 2) {
                    uint8_t n0 = (el057::GetPacked2(src_row, x) >= 2u) ? 3u : 0u;
                    uint8_t n1 = (el057::GetPacked2(src_row, x + 1) >= 2u) ? 3u : 0u;
                    uint8_t c0 = (!diff_valid || el057::GetPacked2(led_row, x) != n0) ? (n0 ? 4u : 5u) : 0u;
                    uint8_t c1 = (!diff_valid || el057::GetPacked2(led_row, x + 1) != n1) ? (n1 ? 4u : 5u) : 0u;
                    dst[x >> 1] = static_cast<uint8_t>((c0 << 4) | c1);
                    el057::SetPacked2(led_row, x, n0);
                    el057::SetPacked2(led_row, x + 1, n1);
                }
                dst += el057::kRowPackedBytes;
            }
            spi_transaction_t t = {};
            t.length = static_cast<size_t>(batch) * el057::kRowPackedBytes * 8u;
            t.tx_buffer = dma_buf_;
            spi_device_polling_transmit(spi_pix_, &t);
        }
        EndPixelStream();
        ok = TriggerSingleR11Locked(200, "FastAnimBw");
        if (ok) {
            image_state_ = el057::PanelImageState::Mono;
        }
    }

    ok = FinishLocked(ok);
    xSemaphoreGive(hw_mutex_);
    return ok;
}

bool El057PanelDriver::DrawPartial4(el057::Rect rect, const uint8_t* full_partial4_buf, size_t len) {
    if (!full_partial4_buf || len < el057::kPartialBytes) return false;
    rect = rect.Clamped();
    if (rect.Empty()) return true;

    xSemaphoreTake(hw_mutex_, portMAX_DELAY);
    ScopedBusyFlag busy(busy_now_);

    bool ok = true;
    // If not currently in Partial4 mode (e.g. cold boot or returning from Gray16 / Mono),
    // cleanly establish a spotless white zero-DC baseline first!
    if (image_state_ != el057::PanelImageState::Partial4) {
        ok = RepayLocked() && EnsureStartedLocked() &&
             SolidLocked(static_cast<unsigned>(temp_seg_.load()), false);
        if (ok) {
            image_state_ = el057::PanelImageState::Partial4;
            rect = {0, 0, el057::kWidth, el057::kHeight};
        }
    }
    if (ok) {
        ok = PatchPartialLocked(rect, full_partial4_buf);
    }

    ok = FinishLocked(ok);
    xSemaphoreGive(hw_mutex_);
    return ok;
}

bool El057PanelDriver::DrawGray16(const uint8_t* gray16_buf, size_t len) {
    if (!gray16_buf || len < el057::kGray16Bytes) return false;
    xSemaphoreTake(hw_mutex_, portMAX_DELAY);
    ScopedBusyFlag busy(busy_now_);

    const unsigned seg = static_cast<unsigned>(temp_seg_.load());
    const unsigned n = el057::FullFactoryScans(kEl057PanelA24Bin, seg);

    bool ok = RepayLocked() && EnsureStartedLocked() && SolidLocked(seg, false);
    if (ok) {
        uint8_t table[260];
        uint8_t pairs[256];
        active_bank_ = el057::LutBank::None;

        el057::BuildGray16Lut(n, el057::kFullVcom, table);
        SendReg(0x20, table, 220);
        el057::BuildGray16Lut(n, el057::kFullHold, table);
        SendReg(el057::kGray16HoldReg, table, 260);
        // Load original temperature-matched R29 table
        SendReg(0x29, kEl057PanelA24Bin + 23000 + 200 * seg, 200);

        constexpr int kRowsPerChunk = static_cast<int>(kDmaBufBytes / el057::kRowPackedBytes);

        // 3 hardware passes: F0..F6, F7..F13, F14..F15 (~2.7s total @ T6)
        for (unsigned pass = 0; pass < 3u && ok; ++pass) {
            unsigned first = pass * el057::kGray16TargetSlots;
            for (unsigned f = first; f < 16u && f < first + el057::kGray16TargetSlots; ++f) {
                el057::BuildGray16Lut(n, f, table);
                uint8_t reg_op = el057::SourceRegForAction(el057::Gray16Action(f, pass));
                SendReg(reg_op, table, 260);
            }
            for (unsigned b = 0; b < 256u; ++b) {
                pairs[b] = el057::Gray16PackActions(static_cast<uint8_t>(b), pass);
            }

            BeginPixelStream();
            int y = 0;
            while (y < el057::kHeight) {
                int batch = std::min(kRowsPerChunk, el057::kHeight - y);
                uint8_t* dst = dma_buf_;
                for (int r = 0; r < batch; ++r, ++y) {
                    const uint8_t* src = gray16_buf + static_cast<size_t>(y) * el057::kRowPackedBytes;
                    for (size_t b = 0; b < el057::kRowPackedBytes; ++b) {
                        dst[b] = pairs[src[b]];
                    }
                    dst += el057::kRowPackedBytes;
                }
                spi_transaction_t t = {};
                t.length = static_cast<size_t>(batch) * el057::kRowPackedBytes * 8u;
                t.tx_buffer = dma_buf_;
                spi_device_polling_transmit(spi_pix_, &t);
            }
            EndPixelStream();

            ok = TriggerSingleR11Locked(900, pass == 0 ? "Gray16Pass0" : (pass == 1 ? "Gray16Pass1" : "Gray16Pass2"));
        }
        if (ok) {
            image_state_ = el057::PanelImageState::Gray16;
        }
    }

    ok = FinishLocked(ok);
    xSemaphoreGive(hw_mutex_);
    return ok;
}

bool El057PanelDriver::DeepSleep() {
    if (!hw_mutex_) return false;
    xSemaphoreTake(hw_mutex_, portMAX_DELAY);
    ScopedBusyFlag busy(busy_now_);
    bool ok = RepayLocked();
    bool off = PowerLocked(false);
    if (ok && off && initialized_) {
        vTaskDelay(pdMS_TO_TICKS(100));
        SendRegByte(0x07, 0xA5);
        initialized_ = false;
        active_bank_ = el057::LutBank::None;
    }
    xSemaphoreGive(hw_mutex_);
    return ok && off;
}
