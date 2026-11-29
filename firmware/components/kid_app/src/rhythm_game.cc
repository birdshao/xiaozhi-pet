#include "kid_app/rhythm_game.h"

#include "kid_app/game_rules.h"
#include "kid_app/melody_synth.h"
#include "kid_app/selftest_clock.h"

#include <algorithm>
#include <cmath>

namespace kid_app {

namespace {

constexpr double kPi = 3.14159265358979323846;

constexpr RhythmPattern Make2(uint8_t id, uint8_t tier, uint16_t t0, DrumVoice v0,
                              uint16_t t1, DrumVoice v1) {
    return RhythmPattern{id, tier, 2, {{{t0, v0}, {t1, v1}, {}, {}}}};
}

constexpr RhythmPattern Make3(uint8_t id, uint8_t tier, uint16_t t0, DrumVoice v0,
                              uint16_t t1, DrumVoice v1, uint16_t t2, DrumVoice v2) {
    return RhythmPattern{id, tier, 3, {{{t0, v0}, {t1, v1}, {t2, v2}, {}}}};
}

constexpr RhythmPattern Make4(uint8_t id, uint8_t tier, uint16_t t0, DrumVoice v0,
                              uint16_t t1, DrumVoice v1, uint16_t t2, DrumVoice v2,
                              uint16_t t3, DrumVoice v3) {
    return RhythmPattern{id, tier, 4, {{{t0, v0}, {t1, v1}, {t2, v2}, {t3, v3}}}};
}

// 10 built-in rhythm patterns ordered easy -> lively (2..4 beats).
constexpr RhythmPattern kPatterns[] = {
    Make2(0, 0, 0, DrumVoice::Kick, 600, DrumVoice::Kick),
    Make2(1, 0, 0, DrumVoice::Kick, 600, DrumVoice::Shaker),
    Make3(2, 0, 0, DrumVoice::Kick, 550, DrumVoice::Kick, 1100, DrumVoice::Kick),
    Make3(3, 1, 0, DrumVoice::Kick, 550, DrumVoice::Shaker, 1100, DrumVoice::Kick),
    Make3(4, 1, 0, DrumVoice::Kick, 380, DrumVoice::Kick, 900, DrumVoice::Shaker),
    Make3(5, 1, 0, DrumVoice::Shaker, 520, DrumVoice::Kick, 900, DrumVoice::Kick),
    Make4(6, 2, 0, DrumVoice::Kick, 500, DrumVoice::Shaker, 1000, DrumVoice::Kick, 1500,
          DrumVoice::Shaker),
    Make4(7, 2, 0, DrumVoice::Kick, 500, DrumVoice::Kick, 1000, DrumVoice::Shaker, 1360,
          DrumVoice::Shaker),
    Make4(8, 3, 0, DrumVoice::Kick, 360, DrumVoice::Shaker, 860, DrumVoice::Kick, 1220,
          DrumVoice::Shaker),
    Make4(9, 3, 0, DrumVoice::Kick, 480, DrumVoice::Shaker, 820, DrumVoice::Shaker, 1300,
          DrumVoice::Kick),
};
constexpr size_t kPatternCount = sizeof(kPatterns) / sizeof(kPatterns[0]);
static_assert(kPatternCount >= 8, "at least 8 progressive rhythm patterns");

// Stateless integer hash for crisp, chunk-independent shaker grain.
constexpr int32_t NoiseAt(uint32_t index) {
    uint32_t x = (index + 1u) * 0x9E3779B1u;
    x ^= x >> 16;
    x *= 0x85EBCA6Bu;
    x ^= x >> 13;
    return static_cast<int32_t>(static_cast<int16_t>(x & 0xFFFFu));
}

int32_t ClampSample(int32_t v) {
    return v < -15500 ? -15500 : (v > 15500 ? 15500 : v);
}

uint32_t MsToSamples(uint32_t ms) {
    return ms * (kSynthSampleRate / 1000u);
}

int32_t BellTone(uint32_t local, uint32_t length, double hz, double peak) {
    if (local == 0 || local >= length) return 0;
    const double t = static_cast<double>(local) / kSynthSampleRate;
    const double attack = std::min(1.0, static_cast<double>(local) / MsToSamples(5));
    const double remain = static_cast<double>(length - local) / length;
    const double env = attack * remain * remain;
    const double wave = 0.76 * std::sin(2.0 * kPi * hz * t) +
                        0.24 * std::sin(2.0 * kPi * (hz * 2.76) * t);
    return static_cast<int32_t>(std::lround(peak * env * wave));
}

}  // namespace

size_t RhythmPatternCount() { return kPatternCount; }

const RhythmPattern& RhythmPatternAt(size_t index) {
    return kPatterns[index < kPatternCount ? index : 0];
}

const char* RhythmBandPromptText() {
    return "先听团团敲几下，再跟着节奏敲一敲。";
}

uint32_t PercussionSynth::VoiceSamples(DrumVoice voice) {
    switch (voice) {
        case DrumVoice::Kick: return MsToSamples(150);
        case DrumVoice::Shaker: return MsToSamples(125);
        case DrumVoice::Woodblock: return MsToSamples(100);
        case DrumVoice::Cue: return MsToSamples(220);
        case DrumVoice::Cheer: return MsToSamples(380);
        case DrumVoice::None: break;
    }
    return 0;
}

int32_t PercussionSynth::RenderVoiceSample(DrumVoice voice, uint32_t i) {
    const uint32_t len = VoiceSamples(voice);
    if (i == 0 || i >= len) return 0;
    const double t = static_cast<double>(i) / kSynthSampleRate;
    const double frac = static_cast<double>(len - i) / len;
    switch (voice) {
        case DrumVoice::Kick: {
            // Sweeps 164 Hz -> 56 Hz with a 3 ms soft attack and quadratic decay.
            const double attack = std::min(1.0, static_cast<double>(i) / MsToSamples(3));
            const double env = attack * frac * frac;
            constexpr double kTau = 0.032;
            const double turns = 56.0 * t + 108.0 * kTau * (1.0 - std::exp(-t / kTau));
            const double body = std::sin(2.0 * kPi * turns);
            const double punch = std::exp(-t / 0.012) * std::sin(4.0 * kPi * turns) * 0.25;
            return static_cast<int32_t>(std::lround(12600.0 * env * (body + punch) / 1.25));
        }
        case DrumVoice::Shaker: {
            // Crisp first-order high-pass sand grain + subtle woody body.
            const double attack = std::min(1.0, static_cast<double>(i) / MsToSamples(8));
            const double env = attack * frac * frac * std::sqrt(frac);
            const int32_t hp = (NoiseAt(i) - NoiseAt(i - 1)) >> 1;
            const double noise = static_cast<double>(hp) / 32768.0;
            const double wood = 0.22 * std::sin(2.0 * kPi * 1820.0 * t);
            return static_cast<int32_t>(std::lround(10400.0 * env * (0.78 * noise + wood)));
        }
        case DrumVoice::Woodblock: {
            const double attack = std::min(1.0, static_cast<double>(i) / MsToSamples(3));
            const double env = attack * std::exp(-t / 0.024) * frac;
            const double w = 0.72 * std::sin(2.0 * kPi * 780.0 * t) +
                             0.28 * std::sin(2.0 * kPi * 1195.0 * t);
            return static_cast<int32_t>(std::lround(11200.0 * env * w));
        }
        case DrumVoice::Cue: {
            const uint32_t first = MsToSamples(95);
            const uint32_t second_at = MsToSamples(105);
            if (i < first) return BellTone(i, first, 784.0, 8200.0);
            if (i >= second_at) return BellTone(i - second_at, len - second_at, 1046.5, 8600.0);
            return 0;
        }
        case DrumVoice::Cheer: {
            int32_t sum = 0;
            if (i < VoiceSamples(DrumVoice::Kick))
                sum += RenderVoiceSample(DrumVoice::Kick, i) * 3 / 4;
            const uint32_t s_at = MsToSamples(85);
            if (i >= s_at && i - s_at < VoiceSamples(DrumVoice::Shaker))
                sum += RenderVoiceSample(DrumVoice::Shaker, i - s_at) * 3 / 4;
            const double freqs[3] = {523.25, 659.25, 783.99};
            const uint32_t starts[3] = {MsToSamples(90), MsToSamples(175), MsToSamples(255)};
            const uint32_t lens[3] = {MsToSamples(85), MsToSamples(85), MsToSamples(125)};
            for (int k = 0; k < 3; ++k) {
                if (i >= starts[k] && i < starts[k] + lens[k])
                    sum += BellTone(i - starts[k], lens[k], freqs[k], 8800.0);
            }
            return ClampSample(sum);
        }
        case DrumVoice::None:
            break;
    }
    return 0;
}

bool PercussionSynth::StartHit(DrumVoice voice, uint8_t volume_pct) {
    Reset();
    const uint32_t len = VoiceSamples(voice);
    if (len == 0) return false;
    scale_pct_ = volume_pct > 100 ? 100 : volume_pct;
    events_[0] = ScheduledHit{0, len, voice};
    event_count_ = 1;
    total_ = len;
    active_ = true;
    return true;
}

bool PercussionSynth::StartDemo(const RhythmPattern& pattern, uint8_t volume_pct, bool with_cue) {
    Reset();
    if (pattern.beat_count < 2 || pattern.beat_count > kMaxRhythmBeats) return false;
    scale_pct_ = volume_pct > 100 ? 100 : volume_pct;
    uint32_t end = 0;
    for (uint8_t i = 0; i < pattern.beat_count; ++i) {
        const DrumVoice v = pattern.beats[i].voice;
        const uint32_t len = VoiceSamples(v);
        if (len == 0 || event_count_ >= kMaxEvents) {
            Reset();
            return false;
        }
        const uint32_t start = MsToSamples(pattern.beats[i].offset_ms);
        events_[event_count_++] = ScheduledHit{start, len, v};
        end = std::max(end, start + len);
    }
    if (with_cue && event_count_ < kMaxEvents) {
        const uint32_t last_ms = pattern.beats[pattern.beat_count - 1].offset_ms;
        const uint32_t cue_start = MsToSamples(last_ms + 260u);
        const uint32_t cue_len = VoiceSamples(DrumVoice::Cue);
        events_[event_count_++] = ScheduledHit{cue_start, cue_len, DrumVoice::Cue};
        end = std::max(end, cue_start + cue_len);
    }
    total_ = end;
    active_ = total_ > 0;
    return active_;
}

int16_t PercussionSynth::SampleAt(uint32_t sample_index) const {
    if (scale_pct_ == 0) return 0;
    int32_t mix = 0;
    for (uint8_t i = 0; i < event_count_; ++i) {
        const ScheduledHit& e = events_[i];
        if (sample_index >= e.start_sample && sample_index < e.start_sample + e.length_samples) {
            mix += RenderVoiceSample(e.voice, sample_index - e.start_sample);
        }
    }
    mix = ClampSample(mix) * scale_pct_ / 100;
    return static_cast<int16_t>(mix);
}

size_t PercussionSynth::Render(int16_t* out, size_t max) {
    if (!active_ || !out || max == 0) return 0;
    const size_t avail = total_ - pos_;
    const size_t n = std::min(max, avail);
    for (size_t i = 0; i < n; ++i) out[i] = SampleAt(pos_ + static_cast<uint32_t>(i));
    pos_ += static_cast<uint32_t>(n);
    if (pos_ >= total_) active_ = false;
    return n;
}

// ---- RhythmSession ----------------------------------------------------------

uint32_t RhythmSession::NextRng() {
    rng_ ^= rng_ << 13;
    rng_ ^= rng_ >> 17;
    rng_ ^= rng_ << 5;
    return rng_;
}

void RhythmSession::PickPatterns(uint8_t stars) {
    // Progressive pools per round, lifted gently as earned stars grow (0..3).
    struct Range {
        uint8_t lo;
        uint8_t hi;  // inclusive
    };
    Range pools[kDefaultRounds];
    if (stars == 0) {
        pools[0] = {0, 1};  // 2 steady beats
        pools[1] = {2, 5};  // 3 beats
        pools[2] = {6, 7};  // 4 marching beats
    } else if (stars == 1) {
        pools[0] = {2, 3};
        pools[1] = {4, 5};
        pools[2] = {6, 8};
    } else if (stars == 2) {
        pools[0] = {3, 5};
        pools[1] = {6, 7};
        pools[2] = {8, 9};
    } else {
        pools[0] = {4, 5};
        pools[1] = {6, 7};
        pools[2] = {8, 9};
    }
    for (uint8_t r = 0; r < kDefaultRounds; ++r) {
        const uint8_t span = static_cast<uint8_t>(pools[r].hi - pools[r].lo + 1u);
        order_[r] = static_cast<uint8_t>(pools[r].lo + (NextRng() % span));
    }
}

uint32_t RhythmSession::DemoDurationMs(const RhythmPattern& pattern) {
    if (pattern.beat_count == 0) return kDemoTailMs;
    return pattern.beats[pattern.beat_count - 1].offset_ms + kDemoTailMs;
}

bool RhythmSession::Start(uint32_t seed, uint32_t now_ms, RhythmOutput* out, uint8_t stars) {
    if (!out) return false;
    *out = {};
    rng_ = seed ? seed : 0x9E3779B9u;
    PickPatterns(stars);
    result_ = {};
    result_.game_id = kRhythmBandGameId;
    result_.rounds = kDefaultRounds;
    retried_ = false;
    out->clip = GameRuleClip(kRhythmBandGameId);
    BeginRound(now_ms, /*lead_in=*/true, out);
    return true;
}

void RhythmSession::BeginRound(uint32_t now_ms, bool lead_in, RhythmOutput* out) {
    phase_ = RhythmPhase::Demo;
    tap_index_ = 0;
    repeated_ = false;
    first_tap_ms_ = 0;
    last_input_ms_ = now_ms;
    const uint32_t dur = DemoDurationMs(CurrentPattern());
    if (lead_in) {
        demo_pending_ = true;
        demo_at_ms_ = now_ms + kFirstDemoLeadMs;
        phase_until_ms_ = demo_at_ms_ + dur;
    } else {
        demo_pending_ = false;
        demo_at_ms_ = now_ms;
        phase_until_ms_ = now_ms + dur;
        out->play_demo = true;
    }
    out->redraw = true;
}

const RhythmPattern& RhythmSession::CurrentPattern() const {
    const uint8_t idx = result_.played < kDefaultRounds ? result_.played : kDefaultRounds - 1;
    return RhythmPatternAt(order_[idx]);
}

void RhythmSession::Finish(GameEnd end, RhythmOutput* out) {
    phase_ = RhythmPhase::Done;
    demo_pending_ = false;
    result_.end = end;
    out->finished = true;
    out->clip = kGameClipBye;
}

void RhythmSession::Interrupt() {
    if (!Active()) return;
    phase_ = RhythmPhase::Done;
    demo_pending_ = false;
    result_.end = GameEnd::Interrupted;
}

void RhythmSession::AdvanceRound(uint32_t now_ms, RhythmOutput* out) {
    ++result_.played;
    retried_ = false;
    feedback_ = GameFeedback::None;
    if (result_.played >= result_.rounds) {
        Finish(GameEnd::Completed, out);
    } else {
        BeginRound(now_ms, /*lead_in=*/false, out);
    }
}

void RhythmSession::HandleMiss(uint32_t now_ms, RhythmOutput* out) {
    tap_index_ = 0;
    first_tap_ms_ = 0;
    if (!retried_) {
        // Gentle re-demonstration once, never scolded or penalised.
        retried_ = true;
        feedback_ = GameFeedback::TryAgain;
        BeginRound(now_ms, /*lead_in=*/true, out);
    } else {
        ++result_.played;
        retried_ = false;
        feedback_ = GameFeedback::None;
        if (result_.played >= result_.rounds) {
            Finish(GameEnd::Completed, out);
        } else {
            BeginRound(now_ms, /*lead_in=*/true, out);
        }
    }
}

RhythmOutput RhythmSession::OnTap(uint32_t now_ms) {
    RhythmOutput out{};
    if (phase_ != RhythmPhase::Listen) return out;
    const RhythmPattern& pat = CurrentPattern();
    if (tap_index_ == 0) {
        first_tap_ms_ = now_ms;
        tap_index_ = 1;
        out.play_hit = pat.beats[0].voice;
        return out;  // audible feedback only, no e-paper refresh mid-rhythm
    }
    const uint32_t expected_ms = first_tap_ms_ + pat.beats[tap_index_].offset_ms;
    const int32_t err_ms = static_cast<int32_t>(now_ms - expected_ms);
    const int32_t tol = static_cast<int32_t>(kTapToleranceMs);
    if (err_ms >= -tol && err_ms <= tol) {
        const DrumVoice hit_voice = pat.beats[tap_index_].voice;
        ++tap_index_;
        if (tap_index_ >= pat.beat_count) {
            ++result_.correct;
            phase_ = RhythmPhase::Cheer;
            feedback_ = GameFeedback::Right;
            phase_until_ms_ = now_ms + kCheerMs;
            out.redraw = true;  // one partial refresh for the happy nod
            out.right = true;
            out.play_hit = DrumVoice::Cheer;
        } else {
            out.play_hit = hit_voice;
        }
        return out;
    }
    out.play_hit = DrumVoice::Woodblock;
    HandleMiss(now_ms, &out);
    return out;
}

RhythmOutput RhythmSession::Input(GameInput input, uint32_t now_ms) {
    RhythmOutput out{};
    if (!Active()) return out;
    last_input_ms_ = now_ms;
    if (input == GameInput::Long) {
        Finish(GameEnd::Home, &out);
        return out;
    }
    if (input == GameInput::Press) return OnTap(now_ms);
    return out;
}

RhythmOutput RhythmSession::OnGesture(Gesture gesture, uint32_t now_ms) {
    RhythmOutput out{};
    if (!Active()) return out;
    // ADR-011 / ADR-012: only the asked-for gentle shake counts as an auxiliary
    // tap; hard shakes and unrelated motions are strictly ignored.
    if (gesture != Gesture::GentleShake) return out;
    last_input_ms_ = now_ms;
    return OnTap(now_ms);
}

RhythmOutput RhythmSession::Tick(uint32_t now_ms) {
    RhythmOutput out{};
    switch (phase_) {
        case RhythmPhase::Idle:
        case RhythmPhase::Done:
            break;
        case RhythmPhase::Demo:
            if (demo_pending_ && Reached(now_ms, demo_at_ms_)) {
                demo_pending_ = false;
                out.play_demo = true;
            }
            if (Reached(now_ms, phase_until_ms_)) {
                demo_pending_ = false;
                phase_ = RhythmPhase::Listen;
                feedback_ = GameFeedback::None;
                tap_index_ = 0;
                repeated_ = false;
                last_input_ms_ = now_ms;
                out.redraw = true;
            }
            break;
        case RhythmPhase::Listen:
            if (tap_index_ > 0) {
                const RhythmPattern& pat = CurrentPattern();
                const uint32_t deadline = first_tap_ms_ + pat.beats[tap_index_].offset_ms +
                                          kTapToleranceMs + kIncompleteGraceMs;
                if (Reached(now_ms, deadline)) HandleMiss(now_ms, &out);
            } else if (Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kIdleExitMs))) {
                Finish(GameEnd::Idle, &out);
            } else if (!repeated_ &&
                       Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kRepeatPromptMs))) {
                repeated_ = true;
                out.play_demo = true;
            }
            break;
        case RhythmPhase::Cheer:
            if (Reached(now_ms, phase_until_ms_)) AdvanceRound(now_ms, &out);
            break;
    }
    return out;
}

RhythmView RhythmSession::View() const {
    RhythmView v{};
    if (!Active()) return v;
    v.phase = phase_;
    v.rounds = result_.rounds;
    v.round = static_cast<uint8_t>(std::min<int>(result_.played + 1, result_.rounds));
    v.retried = retried_;
    v.feedback = feedback_;
    const RhythmPattern& pat = CurrentPattern();
    v.beat_count = pat.beat_count;
    uint8_t mask = 0;
    for (uint8_t i = 0; i < pat.beat_count; ++i) {
        if (pat.beats[i].voice == DrumVoice::Shaker) mask = static_cast<uint8_t>(mask | (1u << i));
    }
    v.voice_mask = mask;
    return v;
}

}  // namespace kid_app
