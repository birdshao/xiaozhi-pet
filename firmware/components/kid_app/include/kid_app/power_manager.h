#pragma once

#include "kid_app/rhythm_scheduler.h"

#include <cstdint>

namespace kid_app {

// ADR-010 power states while Pet mode is on (replaces XiaoZhi's
// PowerSaveTimer, which powers off after 300 s with an "OFF" message and no
// wake-up alarm):
//
//   Active --60 s no input--> Idle --10 min no input--> Nap --30 min--> Off
//   Night (quiet hours) and the afternoon Nap phase: Nap right after Idle;
//   at Night Off follows 5 min into the nap.
//   Low battery (V3-05, BatteryPolicy): Nap right after Idle and Off 5 min
//   into the nap, as at night (the next wake alarm is still armed; only a
//   critical battery powers off without one).
//
// Off means "go to sleep": the board runs the usual sleep flow (sleeping
// picture, 3 s cancel window, RTC alarm for the next wake, PMIC power-off).
// Idle and Nap only change what the pet does on screen for now (Nap shows a
// drowsy face, no idle blinks); CPU light sleep and Wi-Fi off wait for the
// V3-07 battery measurements.
//
// Morning (V3-04): after an RTC-alarm power-on the pet says good morning and
// goes back to sleep if nobody touches it for 60 s; any input keeps it awake.
//
// Single owner (board input task); uint32 ms clock, wrap-safe.
enum class PowerState : uint8_t { Active, Idle, Nap, Off };
enum class PowerEvent : uint8_t {
    None,
    EnterIdle,  // no visible change
    EnterNap,   // show the drowsy face
    LeaveNap,   // input in Nap: restore the picture, the input only wakes
    StayAwake,  // input during the morning window: restore the home picture
    Sleep,      // start the sleep flow (see SleepReason)
};
enum class SleepReason : uint8_t { None, Idle, Night, Morning, LowBattery };

struct PowerConditions {
    // Voice session, sleep flow or anything else that must not be cut
    // short: counts as activity (as XiaoZhi's CanEnterSleepMode()).
    bool busy = false;
    // Idle/night power-off only on battery (XiaoZhi's timer only runs while
    // discharging) and never during a scripted self-test without an alarm.
    bool may_power_off = false;
    // DayPhase from RhythmScheduler; false when the RTC is not set.
    bool phase_known = false;
    DayPhase phase = DayPhase::Day;
    // V3-05: on battery and low (BatteryPolicy::LowPower()).
    bool low_battery = false;
};

class PowerManager {
public:
    static constexpr uint32_t kIdleAfterMs = 60u * 1000;
    static constexpr uint32_t kNapAfterMs = 10u * 60 * 1000;
    static constexpr uint32_t kOffAfterNapMs = 30u * 60 * 1000;
    static constexpr uint32_t kNightOffAfterNapMs = 5u * 60 * 1000;
    static constexpr uint32_t kLowBatteryOffAfterNapMs = 5u * 60 * 1000;
    static constexpr uint32_t kMorningAwakeMs = 60u * 1000;
    static constexpr uint32_t kWifiPsCooldownMs = 15u * 1000u;

    // Pet mode entered, or power-off returned: Active from now on.
    void Reset(uint32_t now_ms);
    // RTC-alarm wake: Active, and Sleep after kMorningAwakeMs without input.
    void StartMorning(uint32_t now_ms);
    // Dial, BOOT, PWR or a gesture.
    PowerEvent OnActivity(uint32_t now_ms);
    // At most one event per call; the board calls this every loop.
    PowerEvent Tick(uint32_t now_ms, const PowerConditions& conditions);

    PowerState State() const { return state_; }
    bool Morning() const { return morning_; }
    SleepReason LastSleepReason() const { return reason_; }

private:
    static bool Drowsy(const PowerConditions& c) {
        return c.low_battery ||
               (c.phase_known && (c.phase == DayPhase::Night || c.phase == DayPhase::Nap));
    }
    PowerEvent SleepNow(SleepReason reason);

    PowerState state_ = PowerState::Active;
    bool morning_ = false;
    SleepReason reason_ = SleepReason::None;
    uint32_t last_activity_ms_ = 0;
    uint32_t nap_since_ms_ = 0;
    uint32_t morning_since_ms_ = 0;
};

const char* PowerStateName(PowerState state);
const char* SleepReasonName(SleepReason reason);

// V17 Phase C: Pure-C++ Wi-Fi power-save policy with cooldown hysteresis.
// Maps to ESP-IDF wifi_ps_type_t (WIFI_PS_NONE / MIN_MODEM / MAX_MODEM).
enum class WifiPowerHint : uint8_t { Performance = 0, MinModem = 1, MaxModem = 2 };

struct WifiPowerContext {
    PowerState power_state = PowerState::Active;
    bool voice_active = false;
    bool sync_active = false;
    bool online = true;
    bool low_battery = false;
    uint32_t last_burst_end_ms = 0;
};

// Prevents Wi-Fi PS mode flapping between multi-turn voice/sync bursts.
static constexpr uint32_t kWifiPsCooldownMs = PowerManager::kWifiPsCooldownMs;

WifiPowerHint RecommendWifiPowerMode(uint32_t now_ms, const WifiPowerContext& ctx);
const char* WifiPowerHintName(WifiPowerHint hint);

}  // namespace kid_app
