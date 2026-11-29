#pragma once

#include "kid_app/gesture_detector.h"
#include "kid_app/mini_game.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// V9-3B Rhythm Band ("团团敲，你来学", docs/V9_MENU_DEEPENING_PROPOSAL.md §2.3 S2).
//
// TuanTuan taps a 2..4 beat drum/shaker pattern; the child taps the same rhythm
// back using the dial button (GameInput::Press) or a gentle shake
// (Gesture::GentleShake; hard shakes and unrequested gestures are ignored).
// Because the e-paper refreshes slowly, real-time feedback during tapping is
// purely audible (deterministic C++ PCM percussion synthesis, zero card files);
// the screen refreshes only once on each phase change (Demo -> Listen -> Cheer).
constexpr uint16_t kRhythmBandGameId = 44;

enum class DrumVoice : uint8_t {
    None = 0,
    Kick = 1,       // warm pitched bass drum ("咚")
    Shaker = 2,     // crisp maraca / sand shaker ("沙")
    Woodblock = 3,  // crisp hollow wood tap ("哒")
    Cue = 4,        // gentle two-note "your turn" chime
    Cheer = 5,      // celebratory drum + bell flourish
};

struct RhythmBeat {
    uint16_t offset_ms = 0;  // relative to beat 0 (beat 0 is always 0 ms)
    DrumVoice voice = DrumVoice::Kick;
};

constexpr size_t kMaxRhythmBeats = 4;

struct RhythmPattern {
    uint8_t id = 0;
    uint8_t tier = 0;        // 0 easy .. 3 lively syncopated
    uint8_t beat_count = 0;  // 2..4
    std::array<RhythmBeat, kMaxRhythmBeats> beats{};
};

size_t RhythmPatternCount();
const RhythmPattern& RhythmPatternAt(size_t index);
const char* RhythmBandPromptText();

// Deterministic 24 kHz mono PCM16 percussion synthesiser (no heap, no card,
// chunk-size independent). Renders either a single real-time hit or a full
// demonstration pattern with an optional "your turn" cue at the end.
class PercussionSynth {
public:
    static constexpr size_t kMaxEvents = 6;

    bool StartHit(DrumVoice voice, uint8_t volume_pct = 100);
    bool StartDemo(const RhythmPattern& pattern, uint8_t volume_pct = 100, bool with_cue = true);
    size_t Render(int16_t* out, size_t max);
    bool Done() const { return !active_; }
    void Reset() {
        active_ = false;
        pos_ = total_ = 0;
        event_count_ = 0;
    }
    uint32_t TotalSamples() const { return active_ ? total_ : 0; }

    static uint32_t VoiceSamples(DrumVoice voice);

private:
    struct ScheduledHit {
        uint32_t start_sample = 0;
        uint32_t length_samples = 0;
        DrumVoice voice = DrumVoice::None;
    };

    int16_t SampleAt(uint32_t sample_index) const;
    static int32_t RenderVoiceSample(DrumVoice voice, uint32_t local_sample);

    std::array<ScheduledHit, kMaxEvents> events_{};
    uint8_t event_count_ = 0;
    int32_t scale_pct_ = 100;
    uint32_t pos_ = 0;
    uint32_t total_ = 0;
    bool active_ = false;
};

enum class RhythmPhase : uint8_t { Idle = 0, Demo = 1, Listen = 2, Cheer = 3, Done = 4 };

struct RhythmView {
    RhythmPhase phase = RhythmPhase::Idle;
    uint8_t round = 0;        // 1-based
    uint8_t rounds = 0;       // total rounds (3)
    uint8_t beat_count = 0;   // 2..4 beats in current pattern
    uint8_t voice_mask = 0;   // bit k = 1 when beat k is Shaker, 0 when Kick
    bool retried = false;     // gentle re-demo shown once on a miss
    GameFeedback feedback = GameFeedback::None;
};

struct RhythmOutput {
    bool redraw = false;                  // only true on phase transitions
    uint16_t clip = 0;                    // spoken rule on start, bye on exit
    bool play_demo = false;               // render CurrentPattern() via PercussionSynth::StartDemo
    DrumVoice play_hit = DrumVoice::None; // render single real-time hit via StartHit
    bool right = false;                   // round rhythm matched within tolerance
    bool finished = false;                // session ended
};

class RhythmSession {
public:
    static constexpr uint8_t kDefaultRounds = 3;
    static constexpr uint32_t kTapToleranceMs = 200;     // child-friendly +-200 ms window
    static constexpr uint32_t kFirstDemoLeadMs = 550;    // lets the spoken rule start first
    static constexpr uint32_t kDemoTailMs = 500;         // beat ring-out + cue before Listen
    static constexpr uint32_t kCheerMs = 2000;           // happy nod after matching a round
    static constexpr uint32_t kIncompleteGraceMs = 550;  // wait after expected beat before retry
    static constexpr uint32_t kRepeatPromptMs = 12000;   // once per Listen window when quiet
    static constexpr uint32_t kIdleExitMs = 60000;

    bool Start(uint32_t seed, uint32_t now_ms, RhythmOutput* out, uint8_t stars = 0);
    RhythmOutput Input(GameInput input, uint32_t now_ms);
    // GentleShake is an optional auxiliary tap; HardShake and other gestures are ignored.
    RhythmOutput OnGesture(Gesture gesture, uint32_t now_ms);
    RhythmOutput Tick(uint32_t now_ms);
    void Interrupt();

    bool Active() const { return phase_ != RhythmPhase::Idle && phase_ != RhythmPhase::Done; }
    RhythmPhase Phase() const { return phase_; }
    RhythmView View() const;
    const RhythmPattern& CurrentPattern() const;
    uint8_t TapIndex() const { return tap_index_; }
    const GameResult& Result() const { return result_; }

    static uint32_t DemoDurationMs(const RhythmPattern& pattern);

private:
    static bool Reached(uint32_t now_ms, uint32_t at_ms) {
        return static_cast<int32_t>(now_ms - at_ms) >= 0;
    }
    uint32_t NextRng();
    void PickPatterns(uint8_t stars);
    void BeginRound(uint32_t now_ms, bool lead_in, RhythmOutput* out);
    RhythmOutput OnTap(uint32_t now_ms);
    void HandleMiss(uint32_t now_ms, RhythmOutput* out);
    void AdvanceRound(uint32_t now_ms, RhythmOutput* out);
    void Finish(GameEnd end, RhythmOutput* out);

    std::array<uint8_t, kDefaultRounds> order_{};
    GameResult result_{};
    RhythmPhase phase_ = RhythmPhase::Idle;
    GameFeedback feedback_ = GameFeedback::None;
    uint8_t tap_index_ = 0;
    bool retried_ = false;
    bool repeated_ = false;
    bool demo_pending_ = false;
    uint32_t rng_ = 1;
    uint32_t first_tap_ms_ = 0;
    uint32_t demo_at_ms_ = 0;
    uint32_t phase_until_ms_ = 0;
    uint32_t last_input_ms_ = 0;
};

}  // namespace kid_app
