#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// Sentinel wake-word token passed through the existing wake-word invoke pipeline
// when local AFE VAD detects sustained near-field speech in hands-free mode.
// Unlike a real wake word ("你好团团"), Application opens the realtime audio
// channel, streams the pre-roll Opus ring buffer directly to ASR, and omits
// SendWakeWordDetected so the opening sentence is answered in a single turn.
inline constexpr const char* kHandsFreeWakeToken = "__hands_free__";

struct SpeakingFrameResult {
    uint16_t raw_rms = 0;
    uint16_t out_rms = 0;
    bool gate_open = false;
    bool barge_in_triggered = false;  // one-shot edge per speaking burst
};

// Pure hardware-independent DSP gate & state machine for:
//   1. Full-duplex Realtime AEC barge-in during Speaking/Notifying:
//      ES8311 analog+digital mic gain ducks -24 dB during playback so the
//      loudspeaker never clips ADC. This gate suppresses faint post-AEC
//      residual echo below kEchoFloorRms (preventing self-barge-in on server
//      SileroVAD) while applying controlled +18 dB makeup gain to real speech
//      and firing a fast local barge-in edge after ~128 ms of sustained speech.
//   2. Wake-word-free hands-free direct-talk detection during Idle:
//      Uses local ESP-SR AFE VAD + near-field RMS energy (~512 ms sustained)
//      with post-playback holdoff (900 ms) and cooldown (3 s) so coughs,
//      claps, distant TV, and local prompts never self-trigger.
//
// Zero dynamic allocation; thread-safe cross-task status via atomics.
class VoiceDuplexGate {
public:
    // Speaking-mode AEC post-processing thresholds (on -24 dB ducked AEC PCM),
    // calibrated against real COM10 ES8311 DACL+ADC hardware logs:
    //   - first 800 ms: ES8311 30->12 dB PGA step & initial AEC convergence (<=427 RMS)
    //   - steady-state residual speaker echo: <=120 avg, <=496 peak loud syllable
    //   - real near-field speech at 12 dB gain: 765..1474+ RMS
    static constexpr uint16_t kEchoFloorRms = 420;        // above <=397 measured steady TTS residual echo
    static constexpr uint8_t kMakeupGainShift = 3;        // *8 (+18 dB)
    static constexpr uint8_t kEchoAttenShift = 2;         // /4 (-12 dB)
    static constexpr uint8_t kGateHoldFrames = 6;         // ~192 ms hangover
    static constexpr uint16_t kBargeInMinRms = 580;       // above <=496 peak TTS residual
    static constexpr uint16_t kBargeInStrongRms = 760;    // strong near-field even pre-VAD
    static constexpr uint8_t kBargeInFrames = 5;          // ~160 ms sustained
    static constexpr uint32_t kSpeakingSettleMs = 800;    // blank ES8311 PGA step + AEC convergence
    static constexpr uint32_t kBargeInCooldownMs = 1500;
    static constexpr uint32_t kRecentBargeInWindowMs = 1500;

    // Idle hands-free thresholds (on AFE 30 dB mic PCM) calibrated against real
    // COM10 ES8311 hardware logs: quiet room floor ~40-70 RMS, soft/normal child
    // speech ~180-350+ RMS (already gated by ESP-SR VAD_SPEECH).
    static constexpr uint16_t kHandsFreeMinRms = 220;       // nominal room baseline
    static constexpr uint16_t kHandsFreeMinRmsFloor = 150;  // quiet bedroom soft-voice floor
    static constexpr uint16_t kHandsFreeMaxRmsCeil = 1350;  // noisy living-room TV/AC cap
    static constexpr uint16_t kNoiseFloorInitRms = 60;
    static constexpr uint16_t kNoiseFloorMinRms = 35;
    static constexpr uint16_t kNoiseFloorMaxRms = 550;
    static constexpr uint8_t kHandsFreeSpeechFrames = 6;    // ~192 ms @ 32 ms/frame (snappy 2-char child cmds)
    static constexpr uint8_t kHandsFreeMaxGapFrames = 5;    // ~160 ms Chinese syllable/consonant dips
    static constexpr uint32_t kHandsFreeCooldownMs = 3000;
    static constexpr uint32_t kPostPlaybackHoldoffMs = 900;

    // V25: IMU-assisted power-saving hands-free window, local-playback post-AEC
    // barge-in thresholds (on -24 dB ducked AEC PCM), and 25 s continuous listening timeout.
    static constexpr uint32_t kImuHandsFreeWindowMs = 90u * 1000u;
    static constexpr uint16_t kLocalBargeInMinRms = 580;
    static constexpr uint16_t kLocalBargeInStrongRms = 760;
    static constexpr uint8_t kLocalBargeInFrames = 5;        // ~160 ms sustained
    static constexpr uint32_t kLocalPlaybackSettleMs = 800;
    static constexpr uint32_t kContinuousListenTimeoutMs = 25u * 1000u;
    static constexpr uint8_t kListeningActivityFrames = 6;   // ~192 ms sustained speech to extend window

    // Computes integer RMS of an int16 PCM buffer.
    static uint16_t ComputeRms(const int16_t* samples, size_t count);

    // Call whenever entering or leaving Speaking/Notifying to clear gate streak
    // and arm kSpeakingSettleMs blanking against ES8311 gain-step transients.
    void ResetSpeaking(uint32_t now_ms = 0);

    // Processes one post-AEC frame during Speaking/Notifying (in and out may alias).
    SpeakingFrameResult ProcessSpeakingFrame(const int16_t* in, int16_t* out, size_t count,
                                             bool vad_speech, uint32_t now_ms);

    // True once if a local barge-in occurred within kRecentBargeInWindowMs.
    bool ConsumeRecentBargeIn(uint32_t now_ms);

    // Non-consuming peek (for telemetry/tests).
    bool HasRecentBargeIn(uint32_t now_ms) const;

    // Call whenever any local speaker audio (TTS, prompts, story PCM) is active
    // or just finished, enforcing kPostPlaybackHoldoffMs before hands-free arms.
    void NotePlaybackActivity(uint32_t now_ms);

    // Clears idle hands-free streak and starts cooldown (e.g. MultiNet wake word won).
    void ResetIdleHandsFree(uint32_t now_ms, bool apply_cooldown = false);

    // Evaluates one idle AFE frame (at full 30 dB mic gain). Returns true on the
    // single frame where sustained near-field speech confirms a hands-free trigger.
    bool FeedIdleHandsFree(bool vad_speech, uint16_t raw_rms, bool armed, uint32_t now_ms);

    // V24: current adaptive room noise floor and resulting hands-free RMS threshold.
    uint16_t NoiseFloorRms() const { return noise_floor_rms_; }
    uint16_t DynamicHandsFreeThreshold() const;

    // Cross-task arming switch (written by board task, read by AFE task).
    void SetHandsFreeArmed(bool armed) { hands_free_armed_.store(armed); }
    bool IsHandsFreeArmed() const { return hands_free_armed_.load(); }

    // V25: Local offline playback (story/song/cards/prompt) state & post-AEC barge-in.
    void SetLocalPlaybackActive(bool active, uint32_t now_ms = 0);
    bool IsLocalPlaybackActive() const { return local_playback_active_.load(); }
    bool FeedLocalPlaybackBargeIn(bool vad_speech, uint16_t post_aec_rms, uint32_t now_ms);

    // V25: IMU motion-assisted power-saving window for battery hands-free arming.
    void NoteImuMotion(uint32_t now_ms);
    bool IsImuWindowActive(uint32_t now_ms) const;

    // V25: 25 s continuous-conversation silence auto-close tracker.
    void BeginListeningWindow(uint32_t now_ms);
    void NoteListeningActivity(uint32_t now_ms);
    void FeedListeningFrame(bool vad_speech, uint16_t raw_rms, uint32_t now_ms);
    bool ShouldCloseSilentListening(uint32_t now_ms) const;

    // Optional callback invoked when local post-AEC barge-in confirms during Speaking.
    using BargeInCallback = void (*)(void* context);
    void SetBargeInCallback(BargeInCallback cb, void* context) {
        barge_in_ctx_.store(context);
        barge_in_cb_.store(cb);
    }
    void NotifyBargeInIfSet() const {
        if (auto* cb = barge_in_cb_.load()) cb(barge_in_ctx_.load());
    }

private:
    static bool ElapsedAtLeast(uint32_t now_ms, uint32_t since_ms, uint32_t window_ms) {
        return static_cast<uint32_t>(now_ms - since_ms) >= window_ms;
    }

    // Speaking state (AFE task only, except recent_barge_in_* and settle atomics).
    uint8_t gate_hold_ = 0;
    uint8_t barge_in_streak_ = 0;
    bool barge_in_has_fired_ = false;
    uint32_t last_barge_in_fire_ms_ = 0;
    std::atomic<bool> speaking_settling_{false};
    std::atomic<uint32_t> speaking_start_ms_{0};
    std::atomic<bool> recent_barge_in_{false};
    std::atomic<uint32_t> recent_barge_in_ms_{0};

    // Idle hands-free state (AFE task; holdoff/armed updated atomically).
    std::atomic<bool> hands_free_armed_{false};
    std::atomic<bool> playback_seen_{false};
    std::atomic<uint32_t> last_playback_ms_{0};
    uint8_t hf_speech_frames_ = 0;
    uint8_t hf_gap_frames_ = 0;
    bool hf_cooldown_active_ = false;
    uint32_t hf_last_trigger_ms_ = 0;
    uint16_t noise_floor_rms_ = kNoiseFloorInitRms;
    std::atomic<bool> local_playback_active_{false};
    std::atomic<bool> local_play_settling_{false};
    std::atomic<uint32_t> local_play_start_ms_{0};
    uint8_t local_barge_streak_ = 0;
    std::atomic<bool> imu_motion_seen_{false};
    std::atomic<uint32_t> last_imu_motion_ms_{0};
    std::atomic<bool> listen_window_active_{false};
    std::atomic<uint32_t> last_listen_activity_ms_{0};
    uint8_t listen_speech_streak_ = 0;
    std::atomic<BargeInCallback> barge_in_cb_{nullptr};
    std::atomic<void*> barge_in_ctx_{nullptr};
};

// Process-wide duplex gate shared between AfeAudioEngine, Application, AudioService,
// and the board task without expanding upstream header patch surface.
VoiceDuplexGate& SharedVoiceDuplexGate();

// Persists the parent-controlled hands-free direct-talk switch in NVS (default true).
bool LoadHandsFreePref();
bool SaveHandsFreePref(bool enabled);

}  // namespace kid_app
