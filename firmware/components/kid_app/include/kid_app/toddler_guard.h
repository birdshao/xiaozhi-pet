#pragma once

#include <cstdint>

namespace kid_app {

// V22 Phase A: 3-year-old toddler input ergonomics helper.
//
// Two small, deterministic protections for tiny hands on a rotary/rocker dial:
//  1. Transition guard (650 ms default): right after a new menu page, level
//     picker, quiz question, or result screen appears, ignore accidental
//     double-taps on the confirm button so a toddler does not accidentally pick
//     the default answer before hearing the prompt. Scrolling (Up/Down) and
//     Long-press exit stay immediate.
//  2. Gentle idle nudge (6 s in toddler mode, 10 s in advanced mode): lets the
//     board whisper a warm prompt once per idle pause when a child hesitates.
//
// Pure header-only C++17, zero heap allocations, uint32 wrap-safe.
class ToddlerInputGuard {
public:
    static constexpr uint32_t kDefaultTransitionGuardMs = 650;
    static constexpr uint32_t kToddlerIdleNudgeMs = 6000;
    static constexpr uint32_t kAdvancedIdleNudgeMs = 10000;

    explicit ToddlerInputGuard(uint32_t transition_guard_ms = kDefaultTransitionGuardMs)
        : transition_guard_ms_(transition_guard_ms) {}

    void Reset() {
        have_transition_ = false;
        have_activity_ = false;
        nudge_sent_ = false;
        transition_ms_ = 0;
        last_activity_ms_ = 0;
    }

    // Call whenever a new menu page, level picker, question, or result appears.
    void NoteTransition(uint32_t now_ms) {
        have_transition_ = true;
        transition_ms_ = now_ms;
        have_activity_ = true;
        last_activity_ms_ = now_ms;
        nudge_sent_ = false;
    }

    // Call on any accepted user input (scroll, confirm, voice action).
    void NoteInput(uint32_t now_ms) {
        have_activity_ = true;
        last_activity_ms_ = now_ms;
        nudge_sent_ = false;
    }

    // True when a short confirm press arrived too soon after a screen/round change.
    bool ShouldIgnoreShortPress(uint32_t now_ms, bool enabled = true) const {
        if (!enabled || !have_transition_ || transition_guard_ms_ == 0) return false;
        const uint32_t elapsed = static_cast<uint32_t>(now_ms - transition_ms_);
        return elapsed < transition_guard_ms_;
    }

    // True once per idle stretch when the child has not acted for the nudge threshold.
    bool IdleNudgeDue(uint32_t now_ms, bool toddler_mode) const {
        if (!have_activity_ || nudge_sent_) return false;
        const uint32_t threshold = toddler_mode ? kToddlerIdleNudgeMs : kAdvancedIdleNudgeMs;
        const uint32_t elapsed = static_cast<uint32_t>(now_ms - last_activity_ms_);
        return elapsed >= threshold;
    }

    void MarkNudgeSent() { nudge_sent_ = true; }

    uint32_t TransitionGuardMs() const { return transition_guard_ms_; }

private:
    uint32_t transition_guard_ms_ = kDefaultTransitionGuardMs;
    uint32_t transition_ms_ = 0;
    uint32_t last_activity_ms_ = 0;
    bool have_transition_ = false;
    bool have_activity_ = false;
    bool nudge_sent_ = false;
};

}  // namespace kid_app
