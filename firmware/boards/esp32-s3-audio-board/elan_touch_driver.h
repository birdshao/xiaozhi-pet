#pragma once

#include <driver/gpio.h>
#include <driver/i2c_master.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include <atomic>
#include <cstdint>
#include <functional>
#include "esp_io_expander_tca95xx_16bit.h"
#include "elan_touch_math.h"

struct ElanTouchConfig {
    i2c_master_bus_handle_t i2c_bus = nullptr;
    esp_io_expander_handle_t io_expander = nullptr;
    uint32_t rst_exio_mask = IO_EXPANDER_PIN_NUM_0;
    gpio_num_t int_pin = GPIO_NUM_6;
    uint8_t i2c_addr = 0x15;
    uint32_t scl_speed_hz = 100000;
};

// Non-blocking ELAN eKTF2536 capacitive touch driver for shared I2C bus (GPIO11/10).
// - Background 5s finger-off reset & probe: never blocks boot/audio; silently disables if unwired.
// - Shared-I2C safe: pauses I2C reads while OV2640 is busy.
// - ISR + FreeRTOS event queue: preserves pen-up & stroke events even during 2.7s Gray16 EPD refresh!
// - NVS ("kid_touch") persistent 5-point affine calibration.
class ElanTouchDriver {
public:
    using BusBusyFn = std::function<bool()>;
    using InkpadQueryFn = std::function<bool()>;
    using EventCallback = std::function<void(const elan_touch::TouchEvent&)>;
    using CalibStepCallback = std::function<void(int step_0_to_4, bool retry_hint)>;
    using CalibDoneCallback = std::function<void(bool success)>;

    explicit ElanTouchDriver(const ElanTouchConfig& cfg);
    ~ElanTouchDriver();

    void Start(BusBusyFn bus_busy_fn, InkpadQueryFn inkpad_query_fn, EventCallback on_event);

    // 5-point crosshair calibration control
    bool BeginCalibration(CalibStepCallback on_step, CalibDoneCallback on_done);
    void CancelCalibration();
    bool IsCalibrating() const { return calibrating_.load(); }

    bool IsDetected() const { return detected_.load(); }
    bool IsCalibrated() const { return calib_.is_calibrated; }

private:
    struct RawMsg {
        elan_touch::RawContacts contacts;
        int64_t ts_ms;
    };

    ElanTouchConfig cfg_;
    i2c_master_dev_handle_t i2c_dev_ = nullptr;
    TaskHandle_t sample_task_ = nullptr;
    TaskHandle_t dispatch_task_ = nullptr;
    QueueHandle_t raw_queue_ = nullptr;

    BusBusyFn bus_busy_fn_;
    InkpadQueryFn inkpad_query_fn_;
    EventCallback on_event_;
    CalibStepCallback on_calib_step_;
    CalibDoneCallback on_calib_done_;

    elan_touch::AffineCalib calib_ = elan_touch::AffineCalib::DefaultLandscape();
    elan_touch::TouchGestureTracker tracker_{};

    std::atomic<bool> stop_{false};
    std::atomic<bool> detected_{false};
    std::atomic<bool> calibrating_{false};
    int calib_idx_ = 0;
    bool calib_wait_release_ = false;
    elan_touch::Point calib_raw_[5]{};

    static void IRAM_ATTR IntIsrHandler(void* arg);
    static void SampleTaskEntry(void* arg);
    static void DispatchTaskEntry(void* arg);

    void SampleLoop();
    void DispatchLoop();
    bool LoadCalibFromNvs();
    bool SaveCalibToNvs(const elan_touch::AffineCalib& cal);
    void HandleCalibPacket(const elan_touch::RawContacts& raw);
};
