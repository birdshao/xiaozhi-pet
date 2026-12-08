#!/usr/bin/env python3
"""Display, EPD windowing, and SSD1677 fast-refresh bench overlay patches.

Extracted from scripts/p1_integrate.py to reduce merge contention when parallel
branches edit board runtime vs EPD display/benchmark logic. All public symbols
are re-exported from scripts.p1_integrate for backward compatibility.
"""
from __future__ import annotations


def once(text: str, before: str, after: str, label: str) -> str:
    count = text.count(before)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one anchor; found {count}")
    return text.replace(before, after, 1)


def patch_display_h(text: str) -> str:
    text = once(text, '#include "lcd_display.h"',
        '#include "lcd_display.h"\n#include <atomic>\n#include "kid_app/epd_window.h"\n#include "kid_app/story_pack_reader.h"',
        "display header include")
    text = once(text, "    void EPD_Sleep();", """    void EPD_Sleep();

    // P1 manual-only pet display prototype; no voice/LLM dependency.
    bool ShowPetPreview(kid_app::Emotion emotion);
    bool ShowPetScene(const kid_app::SceneModel& scene);
    // Partial waveform on the whole buffer (no flash); base must be shown.
    bool ShowPetSceneFast(const kid_app::SceneModel& scene);
    enum class BenchView { None, Pace, Contrast, ContrastLoop, FadeLoop, BalanceLoop, BlackHoldLoop, Matrix };
    bool RunPetOtpBench(uint8_t drive_frames, uint8_t held_frames, BenchView view,
                        const std::atomic<bool>* stop_requested = nullptr,
                        std::atomic<int>* midscan_cue = nullptr);
    bool ShowStoryPage(kid_app::StoryPackReader& reader, uint16_t page);\n    void ExitPetPreview();
""", "display header public")
    text = once(text, "    uint8_t* buffer = NULL;", """    uint8_t* buffer = NULL;
    // LVGL lock protects the framebuffer and the controller RAM window.
    bool pet_preview_enabled_ = false;
    bool pet_home_base_valid_ = false;
    bool pet_ram_needs_restore_ = false;
    uint32_t pet_register_writes_ = 0;
    uint32_t pet_master_activations_ = 0;
    bool ShowPetHomeWindow(const uint8_t* next, bool partial, int64_t started_us,
                           int64_t composed_us, uint8_t partial_activation = 0xFF,
                           int64_t* trigger_us = nullptr);
    bool LoadPetShortWaveform(uint8_t drive_frames, uint8_t compensation_scans, bool hold_black,
                              uint8_t preclear_scans = 0, uint8_t black_boost_scans = 0);
    bool ActivatePetBenchPower(uint8_t activation);
    bool SetPetRamWindow(kid_app::Ssd1677RamWindow window);
    bool SetPetRamCursor(uint16_t x, uint16_t y);
    bool WritePetRegister(uint8_t reg, const uint8_t* data = nullptr, int len = 0);
    bool ReadPetRegister(spi_device_handle_t reader, uint8_t reg, uint8_t* data, int len);
    bool VerifyPetBenchRam(spi_device_handle_t reader, const uint8_t* expected,
                           uint8_t activation, int step,
                           const kid_app::EpdWindow* probe_window = nullptr);
    bool WaitPetReady(int64_t timeout_us = 8'000'000);
    bool WaitPetIdle(int64_t deadline_us);
    bool RestorePetRamWindow();
""".rstrip(), "display header state")
    text = once(text, "    void ExitPetPreview();\n", """    // V4-05 picture book (48,000 B frames, MonoFrame layout; the caller
    // reads the card before): 1-bit full page, official 4-grey full page
    // (RAM 0x24/0x26 planes, then the 1-bit fallback as the partial base),
    // and a 1-bit partial refresh against an explicit previous image.
    bool ShowBookMono(const uint8_t* mono);
    bool ShowBookGrey(const uint8_t* ram24, const uint8_t* ram26, const uint8_t* mono);
    bool ShowBookPartial(const uint8_t* next, const uint8_t* previous);
    void HoldPetPreviewForBoot();
    void ExitPetPreview();
""", "display header book")
    return text


def patch_display_voice_h(text: str) -> str:
    text = once(text, "#include <driver/gpio.h>",
                "#include <driver/gpio.h>\n#include <atomic>\n#include <cstring>",
                "display header voice includes")
    text = once(text, "    void EPD_DrawColorPixel(uint16_t x, uint16_t y, uint8_t color);",
        """    void EPD_DrawColorPixel(uint16_t x, uint16_t y, uint8_t color);

    // V6-01: XiaoZhi shows the recognised sentence (server "stt") as a
    // "user" chat message. The pet only counts them (never reads the text)
    // to tell "thinking" from "listening"; LVGL handling is unchanged.
    void SetChatMessage(const char* role, const char* content) override {
        if (role && content && content[0] && std::strcmp(role, "user") == 0)
            user_utterances_.fetch_add(1);
        LcdDisplay::SetChatMessage(role, content);
    }
    uint32_t UserUtterances() const { return user_utterances_.load(); }
    std::atomic<uint32_t> user_utterances_{0};
""", "display header voice utterances")
    return text


DISPLAY_IMPL = r'''
namespace {
#ifdef CONFIG_KID_PET_EPD_WINDOW
constexpr bool kPetHomeWindowEnabled = true;
#else
constexpr bool kPetHomeWindowEnabled = false;
#endif
constexpr int64_t kPetBusyStartTimeoutUs = 40'000;
// Reserve the full-frame path for changes that cover most of the screen.
constexpr size_t kMaxPetWindowBytes = kid_app::MonoFrame::kSize * 3 / 4;

// SSD1677 R22: 0xB9 loads the sensed-temperature Mode 2 OTP table.
// 0xCF displays with that table and turns the analog rail and clock back off.
constexpr uint8_t kOtpLoadMode2 = 0xB9;
constexpr uint8_t kOtpReuseMode2 = 0xCF;
constexpr uint8_t kOtpReloadMode2 = 0xFF;
constexpr uint8_t kPetAnalogOn = 0xC0;
constexpr uint8_t kPetAnalogOff = 0x03;
constexpr uint8_t kPetDisplayMode2Only = 0x0C;
constexpr int64_t kPetBenchPowerTimeoutUs = 1'000'000;
constexpr int kPetBenchBurstFrames = 8;
constexpr int64_t kPetBenchBurstPeriodUs = 100'000;
constexpr int kOtpBenchFramesPerMode = 6;
constexpr uint8_t kShortFrameRate = 8;
constexpr size_t kSsd1677LutBytes = 105;

void LogPetRefresh(const char* path, bool okay, const kid_app::EpdWindow& window,
                   size_t payload_bytes, int64_t compose_us, int64_t lock_us,
                   int64_t prepare_us, int64_t spi_us, int64_t busy_us) {
    ESP_LOGI(TAG, "PET_DIAG_EPD_PHASE path=%s ok=%d x=%d y=%d w=%d h=%d bytes=%u "
             "compose_us=%lld lock_us=%lld prepare_us=%lld spi_us=%lld busy_us=%lld",
             path, okay, window.x_begin_byte * 8, window.y_begin, window.RowBytes() * 8,
             window.y_end - window.y_begin, static_cast<unsigned>(payload_bytes),
             compose_us, lock_us, prepare_us, spi_us, busy_us);
}
}  // namespace

bool CustomEpdDisplay::WritePetRegister(uint8_t reg, const uint8_t* data, int len) {
    // Static DMA-capable internal bounce buffer avoids dynamic 4 KiB MALLOC_CAP_DMA
    // bounce allocations inside spi_device_polling_transmit when data lives in PSRAM.
    DMA_ATTR static uint8_t s_pet_spi_dma_buf[2048];
    spi_transaction_t transaction = {};
    transaction.flags = SPI_TRANS_USE_TXDATA;
    transaction.length = 8;
    transaction.tx_data[0] = reg;
    set_dc_0();
    set_cs_0();
    const auto error = spi_device_polling_transmit(spi, &transaction);
    set_cs_1();
    if (error != ESP_OK) {
        ESP_LOGE(TAG, "Pet ePaper command 0x%02x failed: %s", reg, esp_err_to_name(error));
        return false;
    }
    bool okay = true;
    if (len > 0 && data) {
        set_dc_1();
        set_cs_0();
        int offset = 0;
        while (offset < len) {
            const int chunk = std::min(len - offset, static_cast<int>(sizeof(s_pet_spi_dma_buf)));
            std::memcpy(s_pet_spi_dma_buf, data + offset, static_cast<size_t>(chunk));
            spi_transaction_t tx = {};
            tx.length = static_cast<size_t>(chunk) * 8u;
            tx.tx_buffer = s_pet_spi_dma_buf;
            const auto tx_err = spi_device_polling_transmit(spi, &tx);
            if (tx_err != ESP_OK) {
                ESP_LOGE(TAG, "Pet ePaper SPI transmit failed at offset %d, chunk %d: %s",
                         offset, chunk, esp_err_to_name(tx_err));
                okay = false;
                break;
            }
            offset += chunk;
        }
        set_cs_1();
    }
    if (okay) {
        ++pet_register_writes_;
        if (reg == 0x20) ++pet_master_activations_;
    }
    return okay;
}

bool CustomEpdDisplay::ReadPetRegister(spi_device_handle_t reader, uint8_t reg, uint8_t* data, int len) {
    alignas(4) uint8_t received[12] = {};
    if (len < 1 || len > static_cast<int>(sizeof(received))) return false;
    spi_transaction_t command = {};
    command.flags = SPI_TRANS_USE_TXDATA;
    command.length = 8;
    command.tx_data[0] = reg;
    spi_transaction_t response = {};
    response.rxlength = 8 * len;
    if (len <= 4) response.flags = SPI_TRANS_USE_RXDATA;
    else response.rx_buffer = received;

    if (spi_device_acquire_bus(reader, portMAX_DELAY) != ESP_OK) return false;
    set_dc_0();
    set_cs_0();
    const auto sent = spi_device_polling_transmit(reader, &command);
    set_dc_1();
    const bool okay = sent == ESP_OK && spi_device_polling_transmit(reader, &response) == ESP_OK;
    set_cs_1();
    spi_device_release_bus(reader);
    if (okay) memcpy(data, len <= 4 ? response.rx_data : received, len);
    return okay;
}

bool CustomEpdDisplay::VerifyPetBenchRam(spi_device_handle_t reader, const uint8_t* expected,
                                          uint8_t activation, int step,
                                          const kid_app::EpdWindow* probe_window) {
    const int64_t probe_started_us = esp_timer_get_time();
    // Constant reference bytes followed by the reciprocal change on each side.
    // Reset the cursor per sample so the result does not assume read auto-increment.
    int points[16][2] = {{352, 184}, {416, 184}, {352, 240}, {416, 240},
                         {376, 255}, {440, 255}, {448, 255}, {416, 256}};
    unsigned point_count = 8;
    if (probe_window && !probe_window->Empty()) {
        const int left = probe_window->x_begin_byte * 8;
        const int right = probe_window->x_end_byte * 8 - 1;
        const int top = probe_window->y_begin;
        const int bottom = probe_window->y_end - 1;
        const int extra[][2] = {{left, top}, {right, top}, {left, bottom}, {right, bottom},
            {std::max(0, left - 8), top}, {std::min(799, right + 8), bottom},
            {left, std::max(0, top - 1)}, {right, std::min(479, bottom + 1)}};
        for (const auto& point : extra) {
            points[point_count][0] = point[0];
            points[point_count++][1] = point[1];
        }
    }
    uint8_t plane = 0;
    unsigned matched = 0;
    bool okay = true;
    pet_ram_needs_restore_ = true;
    for (; okay && plane < 2; ++plane) {
        okay = WritePetRegister(0x41, &plane, 1);
        for (unsigned index = 0; index < point_count; ++index) {
            if (!okay) break;
            const int x = points[index][0], y = points[index][1];
            const uint8_t want = expected[y * kid_app::MonoFrame::kStride + x / 8];
            uint8_t got[2] = {};
            okay = SetPetRamCursor(x, kid_app::MonoFrame::kHeight - 1 - y) &&
                   ReadPetRegister(reader, 0x27, got, sizeof(got));
            if (okay && got[1] == want) {
                ++matched;
            } else {
                ESP_LOGW(TAG, "PET_EPD_OTP_BENCH_RAM_MISMATCH activation=%02x step=%d plane=%u "
                         "x=%d y=%d transport=%d got=%02x expected=%02x",
                         activation, step, plane, x, y, okay, got[1], want);
            }
        }
    }
    const uint8_t read_bw = 0;
    const bool restored_select = WritePetRegister(0x41, &read_bw, 1);
    const bool restored_window = RestorePetRamWindow();
    const unsigned kSamples = 2 * point_count;
    const bool matches = okay && matched == kSamples && restored_select && restored_window;
    ESP_LOGI(TAG, "PET_EPD_OTP_BENCH_RAM activation=%02x step=%d ok=%d matched=%u samples=%u probe_us=%lld",
             activation, step, matches, matched, kSamples, esp_timer_get_time() - probe_started_us);
    return matches;
}

bool CustomEpdDisplay::SetPetRamWindow(kid_app::Ssd1677RamWindow window) {
    const uint8_t x_range[] = {static_cast<uint8_t>(window.x_start),
        static_cast<uint8_t>(window.x_start >> 8), static_cast<uint8_t>(window.x_end),
        static_cast<uint8_t>(window.x_end >> 8)};
    const uint8_t y_range[] = {static_cast<uint8_t>(window.y_start),
        static_cast<uint8_t>(window.y_start >> 8), static_cast<uint8_t>(window.y_end),
        static_cast<uint8_t>(window.y_end >> 8)};
    return WritePetRegister(0x44, x_range, sizeof(x_range)) &&
           WritePetRegister(0x45, y_range, sizeof(y_range));
}

bool CustomEpdDisplay::SetPetRamCursor(uint16_t x, uint16_t y) {
    const uint8_t x_cursor[] = {static_cast<uint8_t>(x), static_cast<uint8_t>(x >> 8)};
    const uint8_t y_cursor[] = {static_cast<uint8_t>(y), static_cast<uint8_t>(y >> 8)};
    return WritePetRegister(0x4E, x_cursor, sizeof(x_cursor)) &&
           WritePetRegister(0x4F, y_cursor, sizeof(y_cursor));
}

bool CustomEpdDisplay::WaitPetReady(int64_t timeout_us) {
    const auto busy_pin = static_cast<gpio_num_t>(epd_spi_data.busy);
    const int64_t activate_us = esp_timer_get_time();
    // A completed SPI command alone does not prove that the panel refreshed.
    while (gpio_get_level(busy_pin) == 0) {
        if (esp_timer_get_time() - activate_us >= kPetBusyStartTimeoutUs) {
            ESP_LOGE(TAG, "Pet ePaper BUSY did not assert");
            return false;
        }
        // An OTP-only activation can finish within one FreeRTOS tick.
        esp_rom_delay_us(50);
    }
    return WaitPetIdle(activate_us + timeout_us);
}

bool CustomEpdDisplay::WaitPetIdle(int64_t deadline_us) {
    const auto busy_pin = static_cast<gpio_num_t>(epd_spi_data.busy);
    const int64_t started_us = esp_timer_get_time();
    const bool short_budget = deadline_us - started_us <= kPetBenchPowerTimeoutUs;
    while (gpio_get_level(busy_pin) == 1) {
        const int64_t now_us = esp_timer_get_time();
        if (now_us >= deadline_us) {
            ESP_LOGE(TAG, "Pet ePaper BUSY timed out");
            return false;
        }
        const int64_t elapsed_us = now_us - started_us;
        if (short_budget && elapsed_us >= 60'000 && elapsed_us < 100'000)
            esp_rom_delay_us(200);
        else
            vTaskDelay(1);
    }
    return true;
}

bool CustomEpdDisplay::ActivatePetBenchPower(uint8_t activation) {
    const int64_t started_us = esp_timer_get_time();
    const int64_t deadline_us = started_us + kPetBenchPowerTimeoutUs;
    const auto busy_pin = static_cast<gpio_num_t>(epd_spi_data.busy);
    bool okay = WaitPetIdle(deadline_us) && WritePetRegister(0x22, &activation, 1) &&
                WritePetRegister(0x20);
    bool busy_seen = false;
    if (okay) {
        // Sample during the first 2 ms without requiring a power-only BUSY
        // pulse. Leave a tick for the controller if this edge was too short.
        const int64_t observe_until = esp_timer_get_time() + 2'000;
        while (gpio_get_level(busy_pin) == 0 && esp_timer_get_time() < observe_until)
            esp_rom_delay_us(50);
        busy_seen = gpio_get_level(busy_pin) != 0;
        if (!busy_seen) vTaskDelay(1);
        busy_seen |= gpio_get_level(busy_pin) != 0;
        okay = WaitPetIdle(deadline_us);
    }
    ESP_LOGI(TAG, "PET_EPD_POWER_BENCH_STAGE activation=%02x ok=%d busy_seen=%d us=%lld",
             activation, okay, busy_seen, esp_timer_get_time() - started_us);
    return okay;
}

bool CustomEpdDisplay::RestorePetRamWindow() {
    if (!pet_ram_needs_restore_) return true;
    if (gpio_get_level(static_cast<gpio_num_t>(epd_spi_data.busy)) != 0) return false;
    // Restore the existing driver's full window and its original cursor
    // before any book, LVGL, or other scene writes to display RAM.
    const auto full = kid_app::ToSsd1677RamWindow(kid_app::kFullEpdWindow);
    if (!SetPetRamWindow(full) || !SetPetRamCursor(full.x_start, full.y_start)) return false;
    pet_ram_needs_restore_ = false;
    return true;
}

bool CustomEpdDisplay::ShowPetHomeWindow(const uint8_t* next, bool partial, int64_t started_us,
                                         int64_t composed_us, uint8_t partial_activation,
                                         int64_t* trigger_us) {
    const int64_t locked_us = esp_timer_get_time();
    if (partial && !pet_home_base_valid_) return false;

    auto window = partial ? kid_app::ChangedEpdWindow(buffer, next) : kid_app::kFullEpdWindow;
    if (window.Empty()) {
        LogPetRefresh("unchanged", true, window, 0, composed_us - started_us,
                      locked_us - composed_us, esp_timer_get_time() - locked_us, 0, 0);
        return true;
    }
    const bool cropped = window.PayloadBytes() <= kMaxPetWindowBytes;
    if (cropped) {
        // No third framebuffer. The previous image has already been compared;
        // its buffer can hold the outgoing packed window until the RAM writes finish.
        kid_app::PackEpdWindow(next, window, buffer);
    } else {
        window = kid_app::kFullEpdWindow;
    }
    const uint8_t* payload = cropped ? buffer : next;
    const auto address = kid_app::ToSsd1677RamWindow(window);
    const int len = static_cast<int>(window.PayloadBytes());
    const uint8_t entry = 0x01;
    const uint8_t border = partial ? 0x80 : 0x01;
    const uint8_t waveform = partial ? partial_activation : 0xF7;

    pet_home_base_valid_ = false;
    pet_ram_needs_restore_ = true;
    const int64_t write_started_us = esp_timer_get_time();
    auto write_plane = [&](uint8_t command) {
        return SetPetRamCursor(address.x_start, address.y_start) &&
               WritePetRegister(command, payload, len);
    };
    bool okay = gpio_get_level(static_cast<gpio_num_t>(epd_spi_data.busy)) == 0 &&
                WritePetRegister(0x11, &entry, 1) && WritePetRegister(0x3C, &border, 1) &&
                SetPetRamWindow(address) && write_plane(0x24) &&
                (partial || write_plane(0x26)) && WritePetRegister(0x22, &waveform, 1);
    if (okay) {
        if (trigger_us) *trigger_us = esp_timer_get_time();
        okay = WritePetRegister(0x20);
    }
    const int64_t busy_started_us = esp_timer_get_time();
    if (okay)
        okay = waveform == kPetDisplayMode2Only ? WaitPetReady(kPetBenchPowerTimeoutUs) : WaitPetReady();
    const int64_t busy_ended_us = esp_timer_get_time();
    // Mode 2 can swap the RAM planes during activation. Keep both at the
    // displayed frame for the next delta, independent of the current mapping.
    if (okay && partial) okay = write_plane(0x24) && write_plane(0x26);
    if (okay) okay = RestorePetRamWindow();
    const int64_t write_ended_us = esp_timer_get_time();
    if (okay) {
        memcpy(buffer, next, kid_app::MonoFrame::kSize);
        pet_home_base_valid_ = true;
    }
    const char* path = cropped ? "window" : (partial ? "window_full_partial" : "window_base");
    LogPetRefresh(path, okay, window, (partial ? 3u : 2u) * len, composed_us - started_us,
                  locked_us - composed_us, write_started_us - locked_us,
                  busy_started_us - write_started_us + write_ended_us - busy_ended_us,
                  busy_ended_us - busy_started_us);
    return okay;
}

bool CustomEpdDisplay::LoadPetShortWaveform(uint8_t drive_frames, uint8_t compensation_scans,
                                         bool hold_black, uint8_t preclear_scans,
                                         uint8_t black_boost_scans) {
    const auto lut = kid_app::BuildPetShortWaveformLut(
        drive_frames, compensation_scans, hold_black, preclear_scans, black_boost_scans);

    // Clock-only activation need not pulse BUSY. Leave the factory gate,
    // source, VCOM and OTP options alone. 0xCF shuts power/clock off each frame.
    const uint8_t clock_on = 0x80;
    if (!WritePetRegister(0x22, &clock_on, 1) || !WritePetRegister(0x20)) return false;
    vTaskDelay(1);
    if (gpio_get_level(static_cast<gpio_num_t>(epd_spi_data.busy)) != 0 && !WaitPetReady())
        return false;
    return WritePetRegister(0x32, lut.data(), lut.size());
}

bool CustomEpdDisplay::RunPetOtpBench(uint8_t drive_frames, uint8_t held_frames, BenchView view,
                                      const std::atomic<bool>* stop_requested,
                                      std::atomic<int>* midscan_cue) {
    // Only invoked by explicit PETSELFTEST1 epdbench scripts; decoupled from
    // kPetHomeWindowEnabled so production builds stay testable on hardware.
    const bool short_waveform = drive_frames != 0;
    const bool preview = view != BenchView::None;
    const bool fade_probe = view == BenchView::FadeLoop;
    const bool matrix = view == BenchView::Matrix;
    const bool hold_black = view == BenchView::BlackHoldLoop || matrix;
    const bool compensation_probe = view == BenchView::BalanceLoop || hold_black;
    const bool loop = view == BenchView::ContrastLoop || fade_probe || compensation_probe;
    const bool fixed_scans = fade_probe || compensation_probe;
    const bool contrast = view == BenchView::Contrast || loop;
    const unsigned cycle_count = matrix ? 2 : (stop_requested ? 0 : (loop ? 3 : 1));
    const auto stopped = [stop_requested] { return stop_requested && stop_requested->load(); };
    const auto wait = [stop_requested, &stopped](int ms) {
        if (!stop_requested) {
            vTaskDelay(pdMS_TO_TICKS(ms));
            return;
        }
        for (int remaining = ms; remaining > 0 && !stopped(); remaining -= 50)
            vTaskDelay(pdMS_TO_TICKS(std::min(remaining, 50)));
    };
    const auto in_test_temperature = [](const uint8_t* temp) {
        const unsigned value = (static_cast<unsigned>(temp[0]) << 4) | (temp[1] >> 4);
        return value >= 20u * 16 && value <= 28u * 16;
    };
    auto* saved = static_cast<uint8_t*>(heap_caps_malloc(kid_app::MonoFrame::kSize,
                                                        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    void* memory = heap_caps_malloc(sizeof(kid_app::MonoFrame), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    auto* frame = memory ? new (memory) kid_app::MonoFrame() : nullptr;
    bool okay = false;
    bool restored = false;
    if (saved && frame && lvgl_port_lock(5000)) {
        if (!pet_preview_enabled_ && buffer &&
            epd_spi_data.buffer_len == static_cast<int>(kid_app::MonoFrame::kSize) &&
            RestorePetRamWindow()) {
            memcpy(saved, buffer, kid_app::MonoFrame::kSize);
            pet_preview_enabled_ = true;
            kid_app::ComposeEpdBenchChart(*frame, kid_app::EpdBenchMode::Factory, 0, 0, 0, stop_requested != nullptr);
            int64_t now = esp_timer_get_time();
            okay = ShowPetHomeWindow(frame->Data().data(), false, now, now);
            ESP_LOGI(TAG, "PET_EPD_BENCH_LABEL cycle=1 stage=0 scans=0 ok=%d", okay);
            if (okay) wait(short_waveform ? 1000 : 450);

            spi_device_handle_t reader = nullptr;
            bool reader_ready = false;
            if (okay) {
                spi_device_interface_config_t read_config = {};
                read_config.clock_speed_hz = 1'000'000;  // Panel reads allow up to 2.5 MHz.
                read_config.spics_io_num = -1;  // Keep CS low across command and read phases.
                read_config.queue_size = 1;
                read_config.flags = SPI_DEVICE_3WIRE | SPI_DEVICE_HALFDUPLEX | SPI_DEVICE_NO_DUMMY;
                if (spi_bus_add_device(static_cast<spi_host_device_t>(epd_spi_data.spi_host),
                                       &read_config, &reader) == ESP_OK) {
                    uint8_t status = 0;
                    uint8_t temp[2] = {};
                    reader_ready = ReadPetRegister(reader, 0x2F, &status, 1) && (status & 0x07) == 0x01;
                    const bool temp_ok = reader_ready && ReadPetRegister(reader, 0x1B, temp, sizeof(temp));
                    ESP_LOGI(TAG, "PET_EPD_OTP_BENCH_READ ok=%d status=%02x temp_ok=%d temp_raw=%02x%02x",
                             reader_ready, status, temp_ok, temp[0], temp[1]);
                    uint8_t options[11] = {};
                    const bool options_ok = reader_ready &&
                        ReadPetRegister(reader, 0x2D, options, sizeof(options));
                    ESP_LOGI(TAG, "PET_EPD_OTP_BENCH_OPTIONS ok=%d mode2_pingpong=%d version=%02x%02x%02x%02x vcom=%02x",
                             options_ok, options_ok && (options[6] & 0x40) != 0,
                             options[7], options[8], options[9], options[10], options[1]);
                    if (reader_ready) okay = VerifyPetBenchRam(reader, frame->Data().data(), 0xF7, 0);
                    // Compare short timings only near the factory's optical test temperature.
                    if (short_waveform && (!temp_ok || !in_test_temperature(temp))) {
                        ESP_LOGW(TAG, "PET_EPD_SHORT_BENCH_SKIPPED reason=temperature");
                        okay = false;
                    }
                } else {
                    ESP_LOGW(TAG, "PET_EPD_OTP_BENCH_READ ok=0 reason=spi_device");
                }
                okay = okay && reader_ready;
            }
            const uint8_t modes[] = {kOtpReloadMode2, kOtpReuseMode2, kPetDisplayMode2Only,
                                     kPetDisplayMode2Only, kPetDisplayMode2Only};
            bool safe_to_restore = true;
            const unsigned stage_count = matrix ? kid_app::kEpdMatrixCases.size() + 1 :
                sizeof(modes) / sizeof(modes[0]);
            for (unsigned slot = 0; okay && !stopped() && (!cycle_count || slot < cycle_count * stage_count); ++slot) {
                const int stage = slot % stage_count;
                const unsigned cycle = slot / stage_count + 1;
                const int held_round = stage - 1;
                const auto* test_case = matrix && stage > 0 ? &kid_app::kEpdMatrixCases[stage - 1] : nullptr;
                const uint8_t mode = test_case ? kPetDisplayMode2Only : modes[stage];
                const bool held = mode == kPetDisplayMode2Only;
                const bool power_only = test_case ? test_case->work == kid_app::EpdMatrixWork::PowerOnly :
                    fade_probe && held_round == 1;
                const bool scan_only = test_case ? test_case->work == kid_app::EpdMatrixWork::ScanOnly :
                    fade_probe && held_round == 2;
                const bool no_change = test_case && test_case->work == kid_app::EpdMatrixWork::NoChange;
                const bool powered = held && !no_change;
                const bool fresh_chart = !test_case || test_case->redraw;
                const uint8_t compensation_scans = test_case ? test_case->compensation_scans :
                    (compensation_probe && held ? held_round - 1 : 0);
                const uint8_t preclear_scans = test_case ? test_case->preclear_scans : 0;
                const uint8_t black_boost_scans = test_case ? test_case->black_boost_scans : 0;
                if (held && (!held_frames || (held_round > 1 && !preview))) break;
                if (loop && mode == kOtpReuseMode2) continue;
                const bool burst = held && !power_only && !no_change && held_frames == kPetBenchBurstFrames;
                const int64_t period_us = test_case ? test_case->period_ms * 1000LL :
                    (view == BenchView::Pace && held_round == 1 ? 250'000 : kPetBenchBurstPeriodUs);
                uint8_t scans = mode == kOtpReloadMode2 ? 0 : drive_frames;
                if (held && contrast) scans = fixed_scans ? 12 : static_cast<uint8_t>(held_round * 4);
                if (test_case) scans = test_case->drive_scans;
                if (loop && stage == 0)
                    ESP_LOGI(TAG, "PET_EPD_LOOP_CYCLE cycle=%u total=%u", cycle, cycle_count);

                if (test_case)
                    ESP_LOGI(TAG, "PET_EPD_MATRIX_CASE cycle=%u case=%d burst=%d fresh=%d",
                             cycle, test_case->id, test_case->burst, fresh_chart);
                if (slot != 0 && fresh_chart) {
                    // Draw a condition label only at full-refresh boundaries.
                    // Timed changes below paint the test rectangles alone.
                    auto chart_mode = kid_app::EpdBenchMode::Factory;
                    if (power_only) chart_mode = kid_app::EpdBenchMode::PowerOnly;
                    else if (scan_only) chart_mode = kid_app::EpdBenchMode::ScanOnly;
                    else if (held && compensation_probe && !matrix) {
                        using Mode = kid_app::EpdBenchMode;
                        constexpr Mode balance[] = {Mode::BiasOriginal, Mode::BiasOne, Mode::BiasTwo};
                        constexpr Mode black_hold[] = {Mode::BiasOriginal, Mode::BlackHoldOne, Mode::BlackHoldTwo};
                        chart_mode = (hold_black ? black_hold : balance)[held_round - 1];
                    } else if (held) chart_mode = fade_probe ? kid_app::EpdBenchMode::FadeBurst : kid_app::EpdBenchMode::Held;
                    else if (mode == kOtpReuseMode2)
                        chart_mode = short_waveform ? kid_app::EpdBenchMode::ShortCold : kid_app::EpdBenchMode::Cached;
                    if (test_case) {
                        kid_app::ComposeEpdMatrixChart(*frame, test_case->id, power_only || no_change ? 0 : scans,
                                                      compensation_scans, test_case->period_ms,
                                                      preclear_scans, black_boost_scans);
                        kid_app::SetEpdMatrixPattern(*frame, test_case->pattern, false);
                    } else {
                        kid_app::ComposeEpdBenchChart(*frame, chart_mode, power_only ? 0 : scans,
                            burst ? static_cast<int>(period_us / 1000) : 0, held && preview && !fixed_scans ? held_round : 0,
                            stop_requested != nullptr);
                    }
                    now = esp_timer_get_time();
                    okay = ShowPetHomeWindow(frame->Data().data(), false, now, now);
                    ESP_LOGI(TAG, "PET_EPD_BENCH_LABEL cycle=%u stage=%d scans=%u ok=%d",
                             cycle, stage, scans, okay);
                    if (!okay) break;
                    if (test_case) {
                        okay = VerifyPetBenchRam(reader, frame->Data().data(), 0xF7, 0,
                                                 &kid_app::kFullEpdWindow);
                        ESP_LOGI(TAG, "PET_EPD_MATRIX_LABEL cycle=%u case=%d burst=%d ok=%d",
                                 cycle, test_case->id, test_case->burst, okay);
                        if (!okay) break;
                    }
                }
                if (stopped()) break;
                if (stop_requested && held) {
                    uint8_t temp[2] = {};
                    if (!ReadPetRegister(reader, 0x1B, temp, sizeof(temp)) || !in_test_temperature(temp)) {
                        ESP_LOGW(TAG, "PET_EPD_SHORT_BENCH_SKIPPED reason=temperature cycle=%u raw=%02x%02x",
                                 cycle, temp[0], temp[1]);
                        okay = false;
                        break;
                    }
                }
                if (mode != kOtpReloadMode2 && !no_change) {
                    now = esp_timer_get_time();
                    okay = WritePetRegister(0x22, &kOtpLoadMode2, 1) &&
                           WritePetRegister(0x20) && WaitPetReady();
                    ESP_LOGI(TAG, "PET_EPD_OTP_BENCH_LOAD activation=b9 ok=%d us=%lld",
                             okay, esp_timer_get_time() - now);
                    if (okay && short_waveform) {
                        okay = LoadPetShortWaveform(scans, compensation_scans, hold_black,
                                                    preclear_scans, black_boost_scans);
                        ESP_LOGI(TAG, "PET_EPD_SHORT_BENCH_LUT ok=%d bytes=%u drive_frames=%u "
                                 "preclear=%u black_boost=%u neutral_frames=1 fr=%u",
                                 okay, static_cast<unsigned>(kSsd1677LutBytes), scans,
                                 preclear_scans, black_boost_scans, kShortFrameRate);
                        if (compensation_probe)
                            ESP_LOGI(TAG, "PET_EPD_BIAS_LUT cycle=%u stage=%d drive=%u compensation=%u ok=%d black_hold=%d",
                                     cycle, stage, scans, compensation_scans, okay, hold_black);
                    }
                    if (held && contrast)
                        ESP_LOGI(TAG, "PET_EPD_CONTRAST_LUT round=%d scans=%u ok=%d", held_round, scans, okay);
                }
                if (!okay) break;
                int64_t power_started_us = 0;
                const int preview_ms = matrix ? (fresh_chart ? 3000 : 0) : 6000;
                if (no_change) wait(preview_ms);
                if (powered) {
                    if (fade_probe)
                        ESP_LOGI(TAG, "PET_EPD_FADE_PHASE cycle=%u stage=%d state=before", cycle, stage);
                    if (preview) {
                        ESP_LOGI(TAG, "PET_EPD_PREVIEW_NEXT round=%d period_us=%lld wait_ms=%d scans=%u",
                                 held_round, period_us, preview_ms, scans);
                        if (midscan_cue && test_case && test_case->id == 5 &&
                            test_case->burst == 1 && midscan_cue->load() == 1) {
                            midscan_cue->store(2);
                        }
                        wait(preview_ms);
                    }
                    if (stopped()) break;
                    if (fixed_scans) {
                        const uint8_t border = 0x80;
                        okay = WritePetRegister(0x3C, &border, 1);
                        if (!okay) break;
                    }
                    power_started_us = esp_timer_get_time();
                    okay = ActivatePetBenchPower(kPetAnalogOn);
                }
                if (power_only && okay) wait(static_cast<int>(held_frames * period_us / 1000));
                const int frame_count = power_only ? 0 :
                    (held ? held_frames : (short_waveform ? 2 : kOtpBenchFramesPerMode));
                const int64_t burst_started_us = esp_timer_get_time();
                int64_t max_late_us = 0;
                int completed = 0;
                const char* profile = "cached";
                if (mode == kOtpReloadMode2) profile = "factory";
                else if (held) profile = "held";
                else if (short_waveform) profile = "short";
                for (int i = 0; okay && i < frame_count && !stopped(); ++i) {
                    const int64_t slot_us = burst_started_us + i * period_us;
                    if (burst) {
                        while (esp_timer_get_time() < slot_us && !stopped()) {
                            // FreeRTOS ticks are 10 ms here. Sleeping through the
                            // final tick steals almost 10% of a 100 ms slot from
                            // the refresh plus the deliberately intrusive RAM probe.
                            const int64_t remaining_us = slot_us - esp_timer_get_time();
                            if (remaining_us > 2 * portTICK_PERIOD_MS * 1000LL)
                                vTaskDelay(1);
                            else
                                esp_rom_delay_us(100);
                        }
                        if (stopped()) break;
                        const int64_t late_us = esp_timer_get_time() - slot_us;
                        max_late_us = std::max(max_late_us, late_us);
                        if (late_us >= period_us) {
                            okay = false;
                            break;
                        }
                    }
                    const bool alternate = (i % 2) == 0;
                    const int64_t started_us = esp_timer_get_time();
                    kid_app::EpdWindow probe_window{44, 56, 232, 256};
                    if (no_change) {
                        const auto writes = pet_register_writes_;
                        const auto activations = pet_master_activations_;
                        okay = ShowPetHomeWindow(frame->Data().data(), true, started_us, started_us, mode);
                        const uint32_t written = pet_register_writes_ - writes;
                        const uint32_t activated = pet_master_activations_ - activations;
                        okay = okay && written == 0 && activated == 0;
                        ESP_LOGI(TAG, "PET_EPD_MATRIX_UNCHANGED cycle=%u step=%d ok=%d writes=%u activations=%u",
                                 cycle, i + 1, okay, written, activated);
                    } else if (scan_only) {
                        // Both RAM planes retain the full chart. Run the same LUT and activation
                        // as the alternating case, so every pixel uses its equal-bit waveform.
                        okay = WritePetRegister(0x22, &mode, 1) && WritePetRegister(0x20) &&
                               WaitPetReady(kPetBenchPowerTimeoutUs);
                        ESP_LOGI(TAG, "PET_EPD_FADE_SCAN_ONLY cycle=%u step=%d ok=%d us=%lld",
                                 cycle, i + 1, okay, esp_timer_get_time() - started_us);
                    } else {
                        if (test_case) {
                            kid_app::SetEpdMatrixPattern(*frame, test_case->pattern, alternate);
                            probe_window = kid_app::ChangedEpdWindow(buffer, frame->Data().data());
                        } else {
                            kid_app::SetEpdBenchPattern(*frame, alternate);
                        }
                        ESP_LOGI(TAG, "PET_EPD_OTP_BENCH_FRAME activation=%02x pair=%d before=%c after=%c profile=%s",
                                 mode, i / 2 + 1, alternate ? 'a' : 'b', alternate ? 'b' : 'a', profile);
                        int64_t trigger_us = 0;
                        okay = ShowPetHomeWindow(frame->Data().data(), true, started_us,
                                                 esp_timer_get_time(), mode, &trigger_us);
                        ESP_LOGI(TAG, "PET_EPD_BENCH_TRIGGER profile=%s step=%d after=%c t_us=%lld",
                                 profile, i + 1, alternate ? 'b' : 'a', trigger_us);
                        if (test_case)
                            ESP_LOGI(TAG, "PET_EPD_MATRIX_FRAME cycle=%u case=%d burst=%d step=%d after=%c t_us=%lld",
                                     cycle, test_case->id, test_case->burst, i + 1,
                                     alternate ? 'b' : 'a', trigger_us);
                    }
                    // The display deadline ends before intrusive RAM readback.
                    // Readback can delay the next slot; that delay remains in
                    // max_late_us and the actual activation timestamp cadence.
                    if (burst && esp_timer_get_time() >= slot_us + period_us) okay = false;
                    if (okay)
                        okay = VerifyPetBenchRam(reader, frame->Data().data(), mode, i + 1,
                                                 test_case ? &probe_window : nullptr);
                    if (okay) ++completed;
                    if (okay && held && !burst && i + 1 < frame_count)
                        wait(no_change ? 100 : 260);
                    if (okay && !held) wait(short_waveform ? 1100 : 260);
                }
                if (burst && (!stopped() || !okay)) {
                    ESP_LOGI(TAG, "PET_EPD_POWER_BENCH_BURST frames=%d period_us=%lld dropped=%d max_late_us=%lld",
                             frame_count, period_us, frame_count - completed, max_late_us);
                }
                if (powered) {
                    safe_to_restore = ActivatePetBenchPower(kPetAnalogOff);
                    ESP_LOGI(TAG, "PET_EPD_POWER_BENCH_HOLD ok=%d us=%lld",
                             safe_to_restore, esp_timer_get_time() - power_started_us);
                    if (compensation_probe)
                        ESP_LOGI(TAG, "PET_EPD_BIAS_OFF cycle=%u stage=%d compensation=%u ok=%d frames=%d",
                                 cycle, stage, compensation_scans, okay && safe_to_restore, completed);
                    if (fade_probe)
                        ESP_LOGI(TAG, "PET_EPD_FADE_PHASE cycle=%u stage=%d state=off ok=%d frames=%d",
                                 cycle, stage, okay && safe_to_restore, completed);
                    if (test_case)
                        ESP_LOGI(TAG, "PET_EPD_MATRIX_OFF cycle=%u case=%d burst=%d ok=%d frames=%d",
                                 cycle, test_case->id, test_case->burst, okay && safe_to_restore, completed);
                    if (safe_to_restore && okay)
                        wait(matrix ? (test_case->burst < kid_app::EpdMatrixCaseBurstCount(test_case->id) ? 50 : 2000) :
                             (fixed_scans ? 6500 : (contrast ? 3500 : 1100)));
                    if (!safe_to_restore) {
                        // Leave reinitialization to the host's verified rollback.
                        set_rst_0();
                        ESP_LOGE(TAG, "PET_EPD_POWER_BENCH_RESET asserted=1");
                    }
                    okay = okay && safe_to_restore;
                    if (test_case && okay && power_only)
                        okay = VerifyPetBenchRam(reader, frame->Data().data(), mode, -2,
                                                 &kid_app::kFullEpdWindow);
                }
                if (no_change) {
                    ESP_LOGI(TAG, "PET_EPD_MATRIX_OFF cycle=%u case=%d burst=%d ok=%d frames=%d",
                             cycle, test_case->id, test_case->burst, okay, completed);
                    wait(2000);
                }
            }
            if (stopped()) ESP_LOGI(TAG, "PET_EPD_BENCH_STOP reason=dial");

            // Recover the image and reload the stock complete OTP sequence
            // on success or failure before returning to the regular renderer.
            now = esp_timer_get_time();
            restored = safe_to_restore && ShowPetHomeWindow(saved, false, now, now);
            if (matrix && restored)
                restored = VerifyPetBenchRam(reader, saved, 0xF7, -1, &kid_app::kFullEpdWindow);
            if (matrix) ESP_LOGI(TAG, "PET_EPD_MATRIX_RESTORED ok=%d", restored);
            if (reader) spi_bus_remove_device(reader);
            pet_home_base_valid_ = false;
            pet_preview_enabled_ = !safe_to_restore;
            if (safe_to_restore) lv_obj_invalidate(lv_screen_active());
        }
        lvgl_port_unlock();
    }
    if (frame) frame->~MonoFrame();
    heap_caps_free(memory);
    heap_caps_free(saved);
    ESP_LOGI(TAG, "PET_EPD_OTP_BENCH_DONE ok=%d restored=%d", okay && restored, restored);
    return okay && restored;
}

bool CustomEpdDisplay::ShowPetPreview(kid_app::Emotion emotion) {
    return ShowPetScene({kid_app::SceneKind::Home, emotion, 1});
}

bool CustomEpdDisplay::ShowPetScene(const kid_app::SceneModel& scene) {
    const int64_t started_us = esp_timer_get_time();
    // Do not use the FreeRTOS task stack for a 48KiB mono framebuffer.
    void* memory = heap_caps_malloc(sizeof(kid_app::MonoFrame),
                                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!memory) {
        ESP_LOGE(TAG, "Pet framebuffer PSRAM allocation failed");
        return false;
    }

    auto* frame = new (memory) kid_app::MonoFrame();
    kid_app::SceneComposer::Render(scene, *frame);
    const int64_t composed_us = esp_timer_get_time();

    bool okay = false;
    if (lvgl_port_lock(5000)) {
        // Only one producer touches the physical display at a time.
        if (buffer && epd_spi_data.buffer_len >= static_cast<int>(kid_app::MonoFrame::kSize)) {
            pet_preview_enabled_ = true;
            if (kPetHomeWindowEnabled) {
                okay = ShowPetHomeWindow(frame->Data().data(), false, started_us, composed_us);
            } else if (RestorePetRamWindow()) {
                pet_home_base_valid_ = false;
                memcpy(buffer, frame->Data().data(), kid_app::MonoFrame::kSize);
                EPD_SendCommand(0x3C);  // border waveform as in EPD_Init (full)
                EPD_SendData(0x01);
                EPD_DisplayPartBaseImage();
                okay = true;
            }
        }
        lvgl_port_unlock();
    }
    frame->~MonoFrame();
    heap_caps_free(memory);
    return okay;
}

bool CustomEpdDisplay::ShowPetSceneFast(const kid_app::SceneModel& scene) {
    const int64_t started_us = esp_timer_get_time();
    void* memory = heap_caps_malloc(sizeof(kid_app::MonoFrame),
                                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!memory) {
        ESP_LOGE(TAG, "Pet framebuffer PSRAM allocation failed");
        return false;
    }
    auto* frame = new (memory) kid_app::MonoFrame();
    kid_app::SceneComposer::Render(scene, *frame);
    const int64_t composed_us = esp_timer_get_time();
    bool okay = false;
    if (lvgl_port_lock(5000)) {
        if (buffer && epd_spi_data.buffer_len >= static_cast<int>(kid_app::MonoFrame::kSize)) {
            pet_preview_enabled_ = true;
            if (kPetHomeWindowEnabled) {
                okay = ShowPetHomeWindow(frame->Data().data(), true, started_us, composed_us);
            } else if (RestorePetRamWindow()) {
                const int64_t locked_us = esp_timer_get_time();
                pet_home_base_valid_ = false;
                memcpy(buffer, frame->Data().data(), kid_app::MonoFrame::kSize);
                const int64_t write_started_us = esp_timer_get_time();
                // Compare the new frame against the current 0x26 baseline.
                EPD_SendCommand(0x3C);
                EPD_SendData(0x80);
                EPD_SendCommand(0x24);
                writeBytes(buffer, epd_spi_data.buffer_len);
                const int64_t busy_started_us = esp_timer_get_time();
                EPD_TurnOnDisplayPart();
                const int64_t busy_ended_us = esp_timer_get_time();
                EPD_SendCommand(0x26);
                writeBytes(buffer, epd_spi_data.buffer_len);
                const int64_t ended_us = esp_timer_get_time();
                okay = true;
                LogPetRefresh("legacy_partial", okay, kid_app::kFullEpdWindow,
                              2u * epd_spi_data.buffer_len, composed_us - started_us,
                              locked_us - composed_us, write_started_us - locked_us,
                              busy_started_us - write_started_us + ended_us - busy_ended_us,
                              busy_ended_us - busy_started_us);
            }
        }
        lvgl_port_unlock();
    }
    frame->~MonoFrame();
    heap_caps_free(memory);
    return okay;
}

bool CustomEpdDisplay::ShowStoryPage(kid_app::StoryPackReader& reader, uint16_t page) {
    // Acquire a single 48 KiB PSRAM frame; do SD reads BEFORE the EPD lock.
    void* memory = heap_caps_malloc(sizeof(kid_app::MonoFrame),
                                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!memory) return false;
    auto* frame = new (memory) kid_app::MonoFrame();
    const bool loaded = reader.ReadFrame(page, *frame);
    bool okay = false;
    if (loaded && lvgl_port_lock(5000)) {
        if (buffer && epd_spi_data.buffer_len >= static_cast<int>(kid_app::MonoFrame::kSize) &&
            RestorePetRamWindow()) {
            pet_home_base_valid_ = false;
            memcpy(buffer, frame->Data().data(), kid_app::MonoFrame::kSize);
            pet_preview_enabled_ = true;
            EPD_SendCommand(0x3C);  // border waveform as in EPD_Init (full)
            EPD_SendData(0x01);
            EPD_DisplayPartBaseImage();
            okay = true;
        }
        lvgl_port_unlock();
    }
    frame->~MonoFrame();
    heap_caps_free(memory);
    return okay;
}

bool CustomEpdDisplay::ShowBookMono(const uint8_t* mono) {
    bool okay = false;
    if (mono && lvgl_port_lock(5000)) {
        if (buffer && epd_spi_data.buffer_len >= static_cast<int>(kid_app::MonoFrame::kSize) &&
            RestorePetRamWindow()) {
            pet_home_base_valid_ = false;
            memcpy(buffer, mono, kid_app::MonoFrame::kSize);
            pet_preview_enabled_ = true;
            EPD_SendCommand(0x3C);  // border waveform as in EPD_Init (full)
            EPD_SendData(0x01);
            EPD_DisplayPartBaseImage();
            okay = true;
        }
        lvgl_port_unlock();
    }
    return okay;
}

bool CustomEpdDisplay::ShowBookGrey(const uint8_t* ram24, const uint8_t* ram26,
                                    const uint8_t* mono) {
    bool okay = false;
    if (ram24 && ram26 && mono && lvgl_port_lock(5000)) {
        const int n = static_cast<int>(kid_app::MonoFrame::kSize);
        if (buffer && epd_spi_data.buffer_len >= n && RestorePetRamWindow()) {
            pet_home_base_valid_ = false;
            pet_preview_enabled_ = true;
            // Waveshare's official EPD_3IN97_Init_4GRAY / Display_4Gray: the
            // EPD_Init registers, a fixed temperature (0x1A = 0x5A) that
            // selects the panel's 4-grey waveform, both RAM planes, then
            // 0x22 = 0xD7 (refresh without reloading the sensor value).
            EPD_Init();
            EPD_SendCommand(0x1A);
            EPD_SendData(0x5A);
            EPD_SendCommand(0x24);
            writeBytes(ram24, n);
            EPD_SendCommand(0x26);
            writeBytes(ram26, n);
            EPD_SendCommand(0x22);
            EPD_SendData(0xD7);
            EPD_SendCommand(0x20);
            read_busy();
            // Back to the 1-bit baseline without a refresh: registers and
            // sensor temperature as after boot, both RAMs = the page's 1-bit
            // fallback, so the next partial (question cards) diffs against it.
            EPD_Init();
            memcpy(buffer, mono, n);
            EPD_SendCommand(0x24);
            writeBytes(buffer, n);
            EPD_SendCommand(0x26);
            writeBytes(buffer, n);
            okay = true;
        }
        lvgl_port_unlock();
    }
    return okay;
}

bool CustomEpdDisplay::ShowBookPartial(const uint8_t* next, const uint8_t* previous) {
    bool okay = false;
    if (next && previous && lvgl_port_lock(5000)) {
        const int n = static_cast<int>(kid_app::MonoFrame::kSize);
        if (buffer && epd_spi_data.buffer_len >= n && RestorePetRamWindow()) {
            pet_home_base_valid_ = false;
            memcpy(buffer, next, n);
            pet_preview_enabled_ = true;
            // As ShowPetSceneFast, but RAM 0x26 gets the caller's previous
            // image: pixels that differ from the new one are driven (the
            // question cards over a grey page), all others are left alone.
            EPD_SendCommand(0x3C);  // border waveform: hold during partial
            EPD_SendData(0x80);
            EPD_SendCommand(0x26);
            writeBytes(previous, n);
            EPD_SendCommand(0x24);
            writeBytes(buffer, n);
            EPD_TurnOnDisplayPart();
            EPD_SendCommand(0x26);
            writeBytes(buffer, n);
            okay = true;
        }
        lvgl_port_unlock();
    }
    return okay;
}

void CustomEpdDisplay::HoldPetPreviewForBoot() {
    if (!lvgl_port_lock(5000)) {
        pet_preview_enabled_ = true;
        return;
    }
    pet_preview_enabled_ = true;
    lvgl_port_unlock();
}

void CustomEpdDisplay::ExitPetPreview() {
    if (!lvgl_port_lock(5000)) return;
    pet_preview_enabled_ = false;
    pet_home_base_valid_ = false;
    // Tell the existing XiaoZhi LVGL page to redraw after the pet overlay.
    lv_obj_invalidate(lv_screen_active());
    lvgl_port_unlock();
}
'''


def patch_display_cc(text: str) -> str:
    text = once(text, "#include <vector>", "#include <vector>\n#include <new>\n#include <cstring>\n#include <esp_heap_caps.h>\n#include <esp_rom_sys.h>\n#include <esp_timer.h>\n#include \"kid_app/epd_bench_chart.h\"\n#include \"kid_app/epd_bench_matrix.h\"", "display impl headers")
    text = once(text,
        "    driver->EPD_Clear();",
        """    if (driver->pet_preview_enabled_ || !driver->RestorePetRamWindow()) {
        // LVGL continues updating its logical objects, but does not overwrite
        // the manual pet frame on the physical display until ExitPetPreview().
        lv_disp_flush_ready(disp);
        return;
    }
    driver->pet_home_base_valid_ = false;
    driver->EPD_Clear();""",
        "display LVGL flush",
    )
    return text.rstrip() + "\n\n" + DISPLAY_IMPL.strip() + "\n"


def patch_display_transport_h(text: str) -> str:
    return once(text, "void writeBytes(const uint8_t* buffer, int len);",
                "bool writeBytes(const uint8_t* buffer, int len);", "checked SPI declaration")


def patch_display_transport_cc(text: str) -> str:
    start = text.index("void CustomEpdDisplay::writeBytes(const uint8_t* buffer, int len)")
    end = text.index("\n}\n", start) + len("\n}\n")
    transfer = text[start:end]
    transfer = once(transfer, "void CustomEpdDisplay::writeBytes(",
                    "bool CustomEpdDisplay::writeBytes(", "checked SPI definition")
    transfer = once(transfer, "    set_cs_1();\n}", "    set_cs_1();\n    return remaining == 0;\n}",
                    "checked SPI completion")
    return text[:start] + transfer + text[end:]
