#pragma once

#include <driver/gpio.h>
#include <driver/spi_master.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include "el057_waveform_core.h"

struct El057HardwareConfig {
    int cs_pin;
    int sck_pin;
    int mosi_pin;
    int dc_pin;
    int rst_pin;
    int busy_pin;
    spi_host_device_t spi_host;
    int pixel_spi_hz;  // 16 MHz for 0x10 bulk pixel DMA (~67ms/frame)
    int reg_spi_hz;    // 1 MHz conservative rate for register & LUT writes
};

// Hardware driver for EL057TD1 / ED057TC2 (600x448) combining Mr-Pian/EL057TD1_Driver's
// panel protection, true 16-gray, 4-gray zero-flicker partial + dose repayment, and
// 16 MHz 4KB-DMA pixel streaming.
class El057PanelDriver {
public:
    explicit El057PanelDriver(const El057HardwareConfig& cfg);
    ~El057PanelDriver();

    bool Init();

    // Panel configuration (takes effect on next refresh)
    void SetVcom(uint8_t vdcs);
    uint8_t GetVcom() const { return vcom_.load(); }
    void SetTempSegment(int seg);
    int GetTempSegment() const { return temp_seg_.load(); }

    // Panel protection: every public draw call powers ON HV (0x04), drives, and
    // IMMEDIATELY powers OFF HV (0x02) before returning!
    bool ClearSolid(bool black = false);
    bool DrawBipolarFullMono(const uint8_t* partial4_buf, size_t len);
    bool DrawFastAnimBwDiff(const uint8_t* partial4_buf, size_t len);
    bool DrawPartial4(el057::Rect rect, const uint8_t* full_partial4_buf, size_t len);
    bool DrawGray16(const uint8_t* gray16_buf, size_t len);
    bool RepayPartial();
    bool DeepSleep();

    el057::PanelImageState ImageState() const { return image_state_; }
    bool BusyPinWorking() const { return busy_pin_working_; }
    bool IsBusy() const { return busy_now_.load(); }
    uint32_t RefreshCount() const { return refresh_count_.load(); }

private:
    El057HardwareConfig cfg_;
    spi_device_handle_t spi_reg_ = nullptr;
    spi_device_handle_t spi_pix_ = nullptr;
    SemaphoreHandle_t hw_mutex_ = nullptr;

    uint8_t* shown_partial4_ = nullptr;  // 67,200 B exact 2-bit per-pixel dose ledger in PSRAM
    uint8_t* dma_buf_ = nullptr;         // 4,096 B internal DMA-capable staging buffer

    bool initialized_ = false;
    bool powered_ = false;
    bool busy_pin_working_ = true;
    el057::LutBank active_bank_ = el057::LutBank::None;
    unsigned active_bank_seg_ = 0;
    el057::PanelImageState image_state_ = el057::PanelImageState::Unknown;

    std::atomic<uint8_t> vcom_{el057::kDefaultVcom};
    std::atomic<bool> vcom_dirty_{false};
    std::atomic<int> temp_seg_{el057::kDefaultTempSegment};
    std::atomic<bool> busy_now_{false};
    std::atomic<uint32_t> refresh_count_{0};

    void InitGpio();
    bool InitSpi();
    void HardwareReset();
    void SendCmd(uint8_t cmd);
    void SendReg(uint8_t cmd, const uint8_t* data, size_t len);
    void SendRegByte(uint8_t cmd, uint8_t val);
    void BeginPixelStream();
    void StreamPixelChunk(const uint8_t* data, size_t len);
    void EndPixelStream();

    bool WaitBusyLevel(int target_level, int timeout_ms, int fallback_ms, const char* tag);
    bool PowerLocked(bool on);
    bool EnsureStartedLocked();
    bool LoadBankLocked(el057::LutBank bank, unsigned seg);
    bool TriggerSingleR11Locked(int fallback_ms, const char* tag);
    bool SolidLocked(unsigned seg, bool black);
    bool PatchPartialLocked(el057::Rect rect, const uint8_t* full_partial4_buf);
    bool RepayLocked();
    bool FinishLocked(bool ok);
};
