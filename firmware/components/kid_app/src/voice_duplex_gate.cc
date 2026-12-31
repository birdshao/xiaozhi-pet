#include "kid_app/voice_duplex_gate.h"

#include <cmath>
#ifdef ESP_PLATFORM
#include <nvs.h>
#endif

namespace kid_app {

uint16_t VoiceDuplexGate::ComputeRms(const int16_t* samples, size_t count) {
    if (!samples || count == 0) return 0;
    uint64_t sum_sq = 0;
    for (size_t i = 0; i < count; ++i) {
        const int32_t v = static_cast<int32_t>(samples[i]);
        sum_sq += static_cast<uint64_t>(v * v);
    }
    const double mean = static_cast<double>(sum_sq) / static_cast<double>(count);
    const unsigned rms = static_cast<unsigned>(std::sqrt(mean));
    return rms > 32767u ? 32767u : static_cast<uint16_t>(rms);
}

void VoiceDuplexGate::ResetSpeaking(uint32_t now_ms) {
    gate_hold_ = 0;
    barge_in_streak_ = 0;
    speaking_start_ms_.store(now_ms);
    speaking_settling_.store(now_ms != 0);
}

SpeakingFrameResult VoiceDuplexGate::ProcessSpeakingFrame(const int16_t* in, int16_t* out,
                                                          size_t count, bool vad_speech,
                                                          uint32_t now_ms) {
    SpeakingFrameResult res{};
    if (!in || !out || count == 0) return res;

    const uint16_t raw_rms = ComputeRms(in, count);
    res.raw_rms = raw_rms;

    if (speaking_settling_.load()) {
        if (!ElapsedAtLeast(now_ms, speaking_start_ms_.load(), kSpeakingSettleMs)) {
            gate_hold_ = 0;
            barge_in_streak_ = 0;
            uint64_t out_sq = 0;
            for (size_t i = 0; i < count; ++i) {
                const int32_t v = static_cast<int32_t>(in[i]) >> kEchoAttenShift;
                out[i] = static_cast<int16_t>(v);
                out_sq += static_cast<uint64_t>(v * v);
            }
            const unsigned out_rms = static_cast<unsigned>(
                std::sqrt(static_cast<double>(out_sq) / static_cast<double>(count)));
            res.out_rms = out_rms > 32767u ? 32767u : static_cast<uint16_t>(out_rms);
            return res;
        }
        speaking_settling_.store(false);
    }

    if (raw_rms >= kEchoFloorRms) {
        gate_hold_ = kGateHoldFrames;
    } else if (gate_hold_ > 0) {
        --gate_hold_;
    }

    const bool open = (raw_rms >= kEchoFloorRms) || (gate_hold_ > 0);
    res.gate_open = open;

    uint64_t out_sq = 0;
    if (open) {
        for (size_t i = 0; i < count; ++i) {
            // Avoid left-shifting negative signed PCM (UB in C++17).
            int32_t v = static_cast<int32_t>(in[i]) * (1 << kMakeupGainShift);
            if (v > 32767) v = 32767;
            if (v < -32768) v = -32768;
            out[i] = static_cast<int16_t>(v);
            out_sq += static_cast<uint64_t>(v * v);
        }
    } else {
        for (size_t i = 0; i < count; ++i) {
            const int32_t v = static_cast<int32_t>(in[i]) >> kEchoAttenShift;
            out[i] = static_cast<int16_t>(v);
            out_sq += static_cast<uint64_t>(v * v);
        }
    }
    const unsigned out_rms =
        static_cast<unsigned>(std::sqrt(static_cast<double>(out_sq) / static_cast<double>(count)));
    res.out_rms = out_rms > 32767u ? 32767u : static_cast<uint16_t>(out_rms);

    const bool speech_like =
        (vad_speech && raw_rms >= kBargeInMinRms) || (raw_rms >= kBargeInStrongRms);
    if (speech_like) {
        if (barge_in_streak_ < 255) ++barge_in_streak_;
        const bool cooled =
            !barge_in_has_fired_ || ElapsedAtLeast(now_ms, last_barge_in_fire_ms_, kBargeInCooldownMs);
        if (barge_in_streak_ >= kBargeInFrames && cooled) {
            barge_in_has_fired_ = true;
            last_barge_in_fire_ms_ = now_ms;
            recent_barge_in_ms_.store(now_ms);
            recent_barge_in_.store(true);
            res.barge_in_triggered = true;
        }
    } else {
        barge_in_streak_ = 0;
    }
    return res;
}

bool VoiceDuplexGate::HasRecentBargeIn(uint32_t now_ms) const {
    if (!recent_barge_in_.load()) return false;
    return !ElapsedAtLeast(now_ms, recent_barge_in_ms_.load(), kRecentBargeInWindowMs);
}

bool VoiceDuplexGate::ConsumeRecentBargeIn(uint32_t now_ms) {
    if (!recent_barge_in_.exchange(false)) return false;
    return !ElapsedAtLeast(now_ms, recent_barge_in_ms_.load(), kRecentBargeInWindowMs);
}

void VoiceDuplexGate::NotePlaybackActivity(uint32_t now_ms) {
    last_playback_ms_.store(now_ms);
    playback_seen_.store(true);
}

void VoiceDuplexGate::ResetIdleHandsFree(uint32_t now_ms, bool apply_cooldown) {
    hf_speech_frames_ = 0;
    hf_gap_frames_ = 0;
    local_barge_streak_ = 0;
    if (apply_cooldown) {
        hf_cooldown_active_ = true;
        hf_last_trigger_ms_ = now_ms;
    }
}

void VoiceDuplexGate::SetLocalPlaybackActive(bool active, uint32_t now_ms) {
    const bool prev = local_playback_active_.exchange(active);
    if (active && !prev && now_ms != 0) {
        local_play_start_ms_.store(now_ms);
        local_play_settling_.store(true);
    } else if (!active) {
        local_play_settling_.store(false);
    }
}

bool VoiceDuplexGate::FeedLocalPlaybackBargeIn(bool vad_speech, uint16_t post_aec_rms,
                                               uint32_t now_ms) {
    if (!hands_free_armed_.load() || !local_playback_active_.load()) {
        local_barge_streak_ = 0;
        return false;
    }
    if (local_play_settling_.load()) {
        if (!ElapsedAtLeast(now_ms, local_play_start_ms_.load(), kLocalPlaybackSettleMs)) {
            local_barge_streak_ = 0;
            return false;
        }
        local_play_settling_.store(false);
    }
    if (hf_cooldown_active_ && !ElapsedAtLeast(now_ms, hf_last_trigger_ms_, kHandsFreeCooldownMs)) {
        local_barge_streak_ = 0;
        return false;
    }
    hf_cooldown_active_ = false;
    const bool speech_like =
        (vad_speech && post_aec_rms >= kLocalBargeInMinRms) ||
        (post_aec_rms >= kLocalBargeInStrongRms);
    if (speech_like) {
        if (local_barge_streak_ < 255) ++local_barge_streak_;
        if (local_barge_streak_ >= kLocalBargeInFrames) {
            ResetIdleHandsFree(now_ms, /*apply_cooldown=*/true);
            return true;
        }
        return false;
    }
    local_barge_streak_ = 0;
    return false;
}

void VoiceDuplexGate::NoteImuMotion(uint32_t now_ms) {
    last_imu_motion_ms_.store(now_ms);
    imu_motion_seen_.store(true);
}

bool VoiceDuplexGate::IsImuWindowActive(uint32_t now_ms) const {
    if (!imu_motion_seen_.load()) return true;  // active immediately after boot until first idle
    return !ElapsedAtLeast(now_ms, last_imu_motion_ms_.load(), kImuHandsFreeWindowMs);
}

void VoiceDuplexGate::BeginListeningWindow(uint32_t now_ms) {
    last_listen_activity_ms_.store(now_ms);
    listen_speech_streak_ = 0;
    listen_window_active_.store(true);
}

void VoiceDuplexGate::NoteListeningActivity(uint32_t now_ms) {
    last_listen_activity_ms_.store(now_ms);
}

void VoiceDuplexGate::FeedListeningFrame(bool vad_speech, uint16_t raw_rms, uint32_t now_ms) {
    if (vad_speech && raw_rms >= DynamicHandsFreeThreshold()) {
        if (listen_speech_streak_ < 255) ++listen_speech_streak_;
        if (listen_speech_streak_ >= kListeningActivityFrames) {
            NoteListeningActivity(now_ms);
        }
    } else {
        listen_speech_streak_ = 0;
    }
}

bool VoiceDuplexGate::ShouldCloseSilentListening(uint32_t now_ms) const {
    if (!listen_window_active_.load()) return false;
    return ElapsedAtLeast(now_ms, last_listen_activity_ms_.load(), kContinuousListenTimeoutMs);
}

uint16_t VoiceDuplexGate::DynamicHandsFreeThreshold() const {
    uint32_t thr = (static_cast<uint32_t>(noise_floor_rms_) * 12u) / 5u + 30u;  // 2.4x + 30
    if (thr < kHandsFreeMinRmsFloor) thr = kHandsFreeMinRmsFloor;
    if (thr > kHandsFreeMaxRmsCeil) thr = kHandsFreeMaxRmsCeil;
    return static_cast<uint16_t>(thr);
}

bool VoiceDuplexGate::FeedIdleHandsFree(bool vad_speech, uint16_t raw_rms, bool armed,
                                        uint32_t now_ms) {
    if (!armed) {
        hf_speech_frames_ = 0;
        hf_gap_frames_ = 0;
        return false;
    }
    if (playback_seen_.load() &&
        !ElapsedAtLeast(now_ms, last_playback_ms_.load(), kPostPlaybackHoldoffMs)) {
        hf_speech_frames_ = 0;
        hf_gap_frames_ = 0;
        return false;
    }
    // V24/V25: Update slow ambient noise floor EMA only on clean non-speech idle frames
    // when no local playback is active.
    if (!vad_speech && hf_speech_frames_ == 0 && !local_playback_active_.load()) {
        const uint16_t clamped = raw_rms < kNoiseFloorMinRms   ? kNoiseFloorMinRms
                                 : raw_rms > kNoiseFloorMaxRms ? kNoiseFloorMaxRms
                                                               : raw_rms;
        const uint32_t acc = static_cast<uint32_t>(noise_floor_rms_) * 31u + clamped;
        noise_floor_rms_ = static_cast<uint16_t>(
            clamped > noise_floor_rms_ ? (acc + 31u) / 32u : acc / 32u);
    }
    if (hf_cooldown_active_ && !ElapsedAtLeast(now_ms, hf_last_trigger_ms_, kHandsFreeCooldownMs)) {
        hf_speech_frames_ = 0;
        hf_gap_frames_ = 0;
        return false;
    }
    hf_cooldown_active_ = false;

    const uint16_t threshold = DynamicHandsFreeThreshold();
    if (vad_speech && raw_rms >= threshold) {
        hf_gap_frames_ = 0;
        if (hf_speech_frames_ < 255) ++hf_speech_frames_;
        if (hf_speech_frames_ >= kHandsFreeSpeechFrames) {
            ResetIdleHandsFree(now_ms, /*apply_cooldown=*/true);
            return true;
        }
        return false;
    }

    if (hf_speech_frames_ > 0 && hf_gap_frames_ < kHandsFreeMaxGapFrames) {
        ++hf_gap_frames_;
        return false;
    }
    hf_speech_frames_ = 0;
    hf_gap_frames_ = 0;
    return false;
}

VoiceDuplexGate& SharedVoiceDuplexGate() {
    static VoiceDuplexGate instance;
    return instance;
}

bool LoadHandsFreePref() {
#ifdef ESP_PLATFORM
    nvs_handle_t h = 0;
    uint8_t val = 0;
    if (nvs_open("kid_pet", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, "hands_free_v2", &val) != ESP_OK) val = 0;
        nvs_close(h);
    }
    return val != 0;
#else
    return false;
#endif
}

bool SaveHandsFreePref(bool enabled) {
#ifdef ESP_PLATFORM
    nvs_handle_t h = 0;
    if (nvs_open("kid_pet", NVS_READWRITE, &h) != ESP_OK) return false;
    const esp_err_t set_err = nvs_set_u8(h, "hands_free_v2", enabled ? 1 : 0);
    const esp_err_t commit_err = (set_err == ESP_OK) ? nvs_commit(h) : set_err;
    nvs_close(h);
    return commit_err == ESP_OK;
#else
    (void)enabled;
    return true;
#endif
}

}  // namespace kid_app
