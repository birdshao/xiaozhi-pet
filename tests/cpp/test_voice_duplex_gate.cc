#include "kid_app/voice_duplex_gate.h"

#include <array>
#include <cassert>
#include <cstdint>
#include <iostream>

using kid_app::SpeakingFrameResult;
using kid_app::VoiceDuplexGate;

namespace {

std::array<int16_t, 512> MakeConstFrame(int16_t amplitude) {
    std::array<int16_t, 512> frame{};
    for (size_t i = 0; i < frame.size(); ++i) {
        frame[i] = (i & 1u) ? static_cast<int16_t>(-amplitude) : amplitude;
    }
    return frame;
}

void TestSpeakingEchoSuppressionAndBargeIn() {
    VoiceDuplexGate gate;

    // 1. Faint residual echo below kEchoFloorRms is attenuated and never triggers barge-in.
    auto echo = MakeConstFrame(32);
    std::array<int16_t, 512> out{};
    for (uint32_t i = 0; i < 20; ++i) {
        const auto res = gate.ProcessSpeakingFrame(echo.data(), out.data(), out.size(), true, 1000 + i * 32);
        assert(!res.gate_open);
        assert(!res.barge_in_triggered);
        assert(res.raw_rms == 32);
        assert(res.out_rms == 8);  // attenuated by >> 2 (-12 dB)
    }
    assert(!gate.HasRecentBargeIn(2000));
    assert(!gate.ConsumeRecentBargeIn(2000));

    // 2. Near-field child speech above kBargeInMinRms with VAD opens gate (+18 dB boost)
    //    and triggers barge-in on the kBargeInFrames-th consecutive frame (~128 ms).
    auto speech = MakeConstFrame(100);
    bool fired = false;
    uint32_t t = 3000;
    for (uint8_t i = 0; i < VoiceDuplexGate::kBargeInFrames; ++i) {
        const auto res = gate.ProcessSpeakingFrame(speech.data(), out.data(), out.size(), true, t);
        assert(res.gate_open);
        assert(res.out_rms == 800);  // 100 * 8 (+18 dB)
        if (i + 1 < VoiceDuplexGate::kBargeInFrames) {
            assert(!res.barge_in_triggered);
        } else {
            assert(res.barge_in_triggered);
            fired = true;
        }
        t += 32;
    }
    assert(fired);
    assert(gate.HasRecentBargeIn(t));
    // One-shot consume returns true once within window, then false.
    assert(gate.ConsumeRecentBargeIn(t + 200));
    assert(!gate.ConsumeRecentBargeIn(t + 200));

    // 3. Cooldown prevents double barge-in firing within kBargeInCooldownMs.
    const auto dup = gate.ProcessSpeakingFrame(speech.data(), out.data(), out.size(), true, t + 64);
    assert(!dup.barge_in_triggered);

    // 4. Hangover keeps gate open for kGateHoldFrames after speech drops so tails aren't clipped.
    auto tail = MakeConstFrame(20);
    for (uint8_t i = 0; i < VoiceDuplexGate::kGateHoldFrames - 1; ++i) {
        const auto res = gate.ProcessSpeakingFrame(tail.data(), out.data(), out.size(), false, t + 100 + i * 32);
        assert(res.gate_open);
        assert(res.out_rms == 160);
    }
    // Next frame closes gate back down to echo attenuation.
    const auto closed = gate.ProcessSpeakingFrame(tail.data(), out.data(), out.size(), false, t + 400);
    assert(!closed.gate_open);
    assert(closed.out_rms == 5);

    // 5. Saturation safety on loud speech.
    auto loud = MakeConstFrame(10000);
    const auto sat = gate.ProcessSpeakingFrame(loud.data(), out.data(), out.size(), false, t + 2500);
    assert(sat.gate_open);
    assert(sat.out_rms == 32767);
}

void TestIdleHandsFreeDetector() {
    VoiceDuplexGate gate;

    // 1. Disarmed never triggers.
    for (uint32_t i = 0; i < 40; ++i) {
        assert(!gate.FeedIdleHandsFree(true, 1500, false, 1000 + i * 32));
    }

    // 2. Ambient noise / distant TV below kHandsFreeMinRms never triggers even with VAD=true.
    for (uint32_t i = 0; i < 40; ++i) {
        assert(!gate.FeedIdleHandsFree(true, 300, true, 3000 + i * 32));
    }

    // 3. Brief clap/cough (< kHandsFreeSpeechFrames) never triggers.
    for (uint32_t i = 0; i < VoiceDuplexGate::kHandsFreeSpeechFrames - 2; ++i) {
        assert(!gate.FeedIdleHandsFree(true, 2000, true, 5000 + i * 32));
    }
    for (uint32_t i = 0; i < 4; ++i) {
        assert(!gate.FeedIdleHandsFree(false, 80, true, 5500 + i * 32));
    }

    // 4. Local playback holdoff blocks self-triggering for kPostPlaybackHoldoffMs.
    gate.NotePlaybackActivity(10000);
    for (uint32_t i = 0; i < 25; ++i) {
        assert(!gate.FeedIdleHandsFree(true, 1800, true, 10000 + i * 32));
    }

    // 5. Sustained near-field speech after holdoff with a 2-frame consonant dip triggers cleanly.
    uint32_t t = 11000;
    for (uint8_t i = 0; i < 8; ++i) {
        assert(!gate.FeedIdleHandsFree(true, 900, true, t));
        t += 32;
    }
    // Two brief consonant dips tolerated.
    assert(!gate.FeedIdleHandsFree(false, 200, true, t));
    t += 32;
    assert(!gate.FeedIdleHandsFree(false, 200, true, t));
    t += 32;
    bool triggered = false;
    for (uint8_t i = 8; i < VoiceDuplexGate::kHandsFreeSpeechFrames; ++i) {
        const bool hit = gate.FeedIdleHandsFree(true, 950, true, t);
        if (i + 1 < VoiceDuplexGate::kHandsFreeSpeechFrames) {
            assert(!hit);
        } else {
            assert(hit);
            triggered = true;
        }
        t += 32;
    }
    assert(triggered);

    // 6. Cooldown suppresses immediate re-trigger for kHandsFreeCooldownMs.
    for (uint8_t i = 0; i < VoiceDuplexGate::kHandsFreeSpeechFrames + 4; ++i) {
        assert(!gate.FeedIdleHandsFree(true, 1200, true, t + i * 32));
    }

    // 7. After cooldown passes, hands-free can trigger again.
    uint32_t t2 = t + VoiceDuplexGate::kHandsFreeCooldownMs + 100;
    bool retriggered = false;
    for (uint8_t i = 0; i < VoiceDuplexGate::kHandsFreeSpeechFrames; ++i) {
        retriggered = gate.FeedIdleHandsFree(true, 1000, true, t2 + i * 32);
    }
    assert(retriggered);
}

void TestWrapSafeTiming() {
    VoiceDuplexGate gate;
    const uint32_t near_wrap = 0xFFFFFF80u;
    gate.NotePlaybackActivity(near_wrap);
    assert(!gate.FeedIdleHandsFree(true, 1200, true, near_wrap + 500u));
    // Wraps past 0 cleanly.
    uint32_t t = near_wrap + VoiceDuplexGate::kPostPlaybackHoldoffMs + 10u;
    bool hit = false;
    for (uint8_t i = 0; i < VoiceDuplexGate::kHandsFreeSpeechFrames; ++i) {
        hit = gate.FeedIdleHandsFree(true, 1200, true, t + i * 32u);
    }
    assert(hit);
}

void TestAdaptiveNoiseFloor() {
    // 1. Quiet bedroom adapts floor downward so a soft 3yo voice (~420 RMS) triggers cleanly.
    VoiceDuplexGate quiet_gate;
    uint32_t t = 1000;
    for (int i = 0; i < 160; ++i) {
        assert(!quiet_gate.FeedIdleHandsFree(false, 50, true, t));
        t += 32;
    }
    assert(quiet_gate.NoiseFloorRms() <= 60);
    assert(quiet_gate.DynamicHandsFreeThreshold() == VoiceDuplexGate::kHandsFreeMinRmsFloor);
    bool soft_hit = false;
    for (uint8_t i = 0; i < VoiceDuplexGate::kHandsFreeSpeechFrames; ++i) {
        soft_hit = quiet_gate.FeedIdleHandsFree(true, 420, true, t);
        t += 32;
    }
    assert(soft_hit);

    // 2. Noisy living room (TV/AC ~400 RMS) adapts floor upward, blocking 800 RMS TV noise
    //    while still allowing a close 1300 RMS child utterance.
    VoiceDuplexGate noisy_gate;
    uint32_t tn = 5000;
    for (int i = 0; i < 160; ++i) {
        assert(!noisy_gate.FeedIdleHandsFree(false, 400, true, tn));
        tn += 32;
    }
    assert(noisy_gate.NoiseFloorRms() >= 380);
    assert(noisy_gate.DynamicHandsFreeThreshold() >= 1050);
    for (int i = 0; i < 30; ++i) {
        assert(!noisy_gate.FeedIdleHandsFree(true, 800, true, tn));
        tn += 32;
    }
    bool close_hit = false;
    for (uint8_t i = 0; i < VoiceDuplexGate::kHandsFreeSpeechFrames; ++i) {
        close_hit = noisy_gate.FeedIdleHandsFree(true, 1300, true, tn);
        tn += 32;
    }
    assert(close_hit);
}

void TestLocalPlaybackBargeInImuAndSilence() {
    VoiceDuplexGate gate;
    gate.SetHandsFreeArmed(true);
    gate.SetLocalPlaybackActive(true);
    uint32_t t = 10000;
    const uint16_t floor_before = gate.NoiseFloorRms();
    // Residual post-AEC echo during local story/song playback never triggers and never drifts floor.
    for (int i = 0; i < 40; ++i) {
        assert(!gate.FeedLocalPlaybackBargeIn(false, 45, t));
        assert(!gate.FeedLocalPlaybackBargeIn(true, 60, t + 16));
        t += 32;
    }
    assert(gate.NoiseFloorRms() == floor_before);

    // Sustained near-field speech during local playback triggers cleanly after kLocalBargeInFrames.
    bool barged = false;
    for (uint8_t i = 0; i < VoiceDuplexGate::kLocalBargeInFrames; ++i) {
        barged = gate.FeedLocalPlaybackBargeIn(true, 120, t);
        t += 32;
    }
    assert(barged);
    // Cooldown suppresses immediate re-trigger.
    for (uint8_t i = 0; i < VoiceDuplexGate::kLocalBargeInFrames; ++i) {
        assert(!gate.FeedLocalPlaybackBargeIn(true, 220, t));
        t += 32;
    }

    // IMU battery power-saving window: active for 90 s, sleeps after 90 s, wakes on next motion.
    gate.NoteImuMotion(50000);
    assert(gate.IsImuWindowActive(50000));
    assert(gate.IsImuWindowActive(50000 + VoiceDuplexGate::kImuHandsFreeWindowMs - 1));
    assert(!gate.IsImuWindowActive(50000 + VoiceDuplexGate::kImuHandsFreeWindowMs));
    gate.NoteImuMotion(200000);
    assert(gate.IsImuWindowActive(210000));

    // 25 s continuous listening silence auto-close.
    gate.BeginListeningWindow(300000);
    assert(!gate.ShouldCloseSilentListening(315000));
    gate.NoteListeningActivity(320000);
    assert(!gate.ShouldCloseSilentListening(340000));
    assert(gate.ShouldCloseSilentListening(320000 + VoiceDuplexGate::kContinuousListenTimeoutMs));
}

}  // namespace

int main() {
    TestSpeakingEchoSuppressionAndBargeIn();
    TestIdleHandsFreeDetector();
    TestWrapSafeTiming();
    TestAdaptiveNoiseFloor();
    TestLocalPlaybackBargeInImuAndSilence();
    std::cout << "voice duplex gate tests passed\n";
    return 0;
}
