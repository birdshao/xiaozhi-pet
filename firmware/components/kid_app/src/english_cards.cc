#include "kid_app/english_cards.h"

#include "kid_app/selftest_clock.h"

#include <cmath>

namespace kid_app {
namespace {

// Gentle offline marimba/chime synthesis fallback (24 kHz mono PCM16) when
// /sdcard/sounds/english_cards.kps is absent.
constexpr uint32_t kSynthRate = 24000;
constexpr double kTwoPi = 6.28318530717958647692;

struct ChimeSpec {
    uint16_t f1;
    uint16_t f2;
    uint16_t f3;
    uint16_t note_ms;
};

ChimeSpec ChimeForClip(uint16_t clip_id) {
    switch (clip_id) {
        case kEngClipQuizInvite:   return {523, 659, 784, 130};
        case kEngClipQuizRight:    return {523, 659, 1047, 120};
        case kEngClipQuizTryAgain: return {587, 523, 587, 130};
        case kEngClipQuizReveal:   return {659, 784, 659, 130};
        case kEngClipQuizDone:     return {523, 784, 1047, 150};
        default: break;
    }
    static constexpr uint16_t kScale[8] = {523, 587, 659, 698, 784, 880, 988, 1047};
    if (clip_id >= kEngClipZhBase && clip_id < kEngClipZhBase + kEnglishTotalWords) {
        const size_t idx = clip_id - kEngClipZhBase;
        return {kScale[(idx + 4) % 8], kScale[(idx + 2) % 8], 0, 125};
    }
    if (clip_id >= kEngClipQuizBase && clip_id < kEngClipQuizBase + kEnglishTotalWords) {
        const size_t idx = clip_id - kEngClipQuizBase;
        return {kScale[idx % 8], kScale[(idx + 2) % 8], kScale[(idx + 4) % 8], 115};
    }
    const size_t idx = (clip_id >= kEngClipEnBase) ? (clip_id - kEngClipEnBase) : clip_id;
    return {kScale[idx % 8], kScale[(idx + 3) % 8], 0, 120};
}

size_t SynthTotalSamples(uint16_t clip_id) {
    const ChimeSpec spec = ChimeForClip(clip_id);
    const size_t notes = spec.f3 ? 3 : 2;
    return notes * (static_cast<size_t>(spec.note_ms) * kSynthRate / 1000u);
}

size_t RenderSynthChime(uint16_t clip_id, size_t offset, int16_t* out, size_t max) {
    if (!out || max == 0) return 0;
    const ChimeSpec spec = ChimeForClip(clip_id);
    const uint16_t freqs[3] = {spec.f1, spec.f2, spec.f3};
    const size_t notes = spec.f3 ? 3 : 2;
    const size_t per_note = static_cast<size_t>(spec.note_ms) * kSynthRate / 1000u;
    const size_t total = notes * per_note;
    if (offset >= total) return 0;
    const size_t count = (total - offset < max) ? (total - offset) : max;
    for (size_t i = 0; i < count; ++i) {
        const size_t pos = offset + i;
        const size_t note_idx = pos / per_note;
        const size_t local = pos % per_note;
        const double t = static_cast<double>(local) / static_cast<double>(kSynthRate);
        const double norm = static_cast<double>(local) / static_cast<double>(per_note);
        const double attack = (local < 120) ? (static_cast<double>(local) / 120.0) : 1.0;
        const double env = attack * std::exp(-4.5 * norm);
        const double f = static_cast<double>(freqs[note_idx]);
        const double wave = 0.78 * std::sin(kTwoPi * f * t) + 0.22 * std::sin(kTwoPi * 2.0 * f * t);
        out[i] = static_cast<int16_t>(std::lround(env * wave * 8200.0));
    }
    return count;
}

}  // namespace

bool LoadEnglishCardClip(uint16_t clip_id, SoundPackReader* pack, EnglishCardClip* out) {
    if (!out || clip_id == 0) return false;
    *out = EnglishCardClip{};
    if (pack && pack->Ready()) {
        SoundClipInfo info{};
        if (pack->FindVerified(clip_id, &info) && info.Samples() > 0) {
            out->source = EnglishCardClip::Source::Pack;
            out->samples = info.Samples();
            out->clip_id_ = clip_id;
            out->pack_ = pack;
            out->info_ = info;
            return true;
        }
    }
    out->source = EnglishCardClip::Source::Synth;
    out->samples = SynthTotalSamples(clip_id);
    out->clip_id_ = clip_id;
    return out->samples > 0;
}

size_t EnglishCardClip::Copy(size_t offset, int16_t* out, size_t max) {
    if (!out || max == 0 || offset >= samples) return 0;
    if (source == Source::Pack && pack_) {
        const size_t left = samples - offset;
        const size_t want = left < max ? left : max;
        return pack_->ReadPcm(info_, static_cast<uint32_t>(offset * 2u), out, want * 2u) ? want : 0;
    }
    if (source == Source::Synth) {
        return RenderSynthChime(clip_id_, offset, out, max);
    }
    return 0;
}

const char* EnglishClipSourceName(EnglishCardClip::Source source) {
    switch (source) {
        case EnglishCardClip::Source::Pack: return "pack";
        case EnglishCardClip::Source::Synth: return "synth";
        case EnglishCardClip::Source::None: break;
    }
    return "none";
}

// ---- EnglishCardSession ----

uint32_t EnglishCardSession::NextRng() {
    uint32_t x = rng_ ? rng_ : 0x9E3779B9u;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    rng_ = x;
    return x;
}

bool EnglishCardSession::Start(EnglishCategory category, uint32_t seed, uint32_t now_ms,
                               EnglishCardOutput* out) {
    if (static_cast<size_t>(category) >= kEnglishCategoryCount) return false;
    mode_ = Mode::Browse;
    category_ = category;
    card_index_ = 0;
    zh_shown_ = false;
    rng_ = seed ? seed : 0x517CC1B7u;
    last_input_ms_ = now_ms;
    quiz_round_idx_ = 0;
    quiz_phase_ = QuizPhase::Asking;
    quiz_feedback_ = GameFeedback::None;
    result_ = GameResult{};
    result_.game_id = EnglishGameId(category);
    if (out) {
        *out = EnglishCardOutput{};
        out->redraw = true;
        out->stop_audio = true;
        const EnglishWordEntry* w = EnglishWordAt(category_, 0);
        out->play_clip = w ? w->en_clip_id : 0;
    }
    return true;
}

void EnglishCardSession::StartQuiz(uint32_t now_ms, EnglishCardOutput* out) {
    // Pick 3 distinct targets from the 8 words in this category, each with 2
    // distinct distractors from the same category, in shuffled option slots.
    std::array<uint8_t, kEnglishWordsPerCategory> pool{};
    for (uint8_t i = 0; i < kEnglishWordsPerCategory; ++i) pool[i] = i;
    for (size_t i = kEnglishWordsPerCategory - 1; i > 0; --i) {
        const size_t j = NextRng() % (i + 1);
        const uint8_t tmp = pool[i];
        pool[i] = pool[j];
        pool[j] = tmp;
    }
    for (uint8_t r = 0; r < kQuizRounds; ++r) {
        const uint8_t target = pool[r];
        uint8_t d1 = static_cast<uint8_t>((target + 1 + (NextRng() % (kEnglishWordsPerCategory - 1))) %
                                          kEnglishWordsPerCategory);
        uint8_t d2 = static_cast<uint8_t>((target + 1 + (NextRng() % (kEnglishWordsPerCategory - 1))) %
                                          kEnglishWordsPerCategory);
        while (d2 == target || d2 == d1) {
            d2 = static_cast<uint8_t>((d2 + 1) % kEnglishWordsPerCategory);
        }
        const uint8_t slot = static_cast<uint8_t>(NextRng() % 3);
        QuizRound qr{};
        qr.target_word = target;
        qr.correct_slot = slot;
        uint8_t di = 0;
        const uint8_t dists[2] = {d1, d2};
        for (uint8_t s = 0; s < 3; ++s) {
            qr.option_words[s] = (s == slot) ? target : dists[di++];
        }
        quiz_rounds_[r] = qr;
    }
    mode_ = Mode::Quiz;
    quiz_round_idx_ = 0;
    result_ = GameResult{};
    result_.game_id = EnglishGameId(category_);
    result_.rounds = kQuizRounds;
    BeginQuizRound(now_ms, out);
}

void EnglishCardSession::BeginQuizRound(uint32_t now_ms, EnglishCardOutput* out) {
    quiz_phase_ = QuizPhase::Asking;
    quiz_feedback_ = GameFeedback::None;
    quiz_tries_ = 0;
    quiz_repeated_ = false;
    quiz_choice_.Reset(3);
    last_input_ms_ = now_ms;
    phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRepeatPromptMs);
    if (out) {
        out->redraw = true;
        out->stop_audio = true;
        const EnglishWordEntry* w =
            EnglishWordAt(category_, quiz_rounds_[quiz_round_idx_].target_word);
        out->play_clip = w ? w->quiz_clip_id : 0;
    }
}

void EnglishCardSession::Finish(GameEnd end, EnglishCardOutput* out) {
    mode_ = Mode::Done;
    result_.end = end;
    if (out) {
        out->stop_audio = true;
        out->finished = true;
        if (end == GameEnd::Completed) {
            out->quiz_completed = true;
            out->play_clip = kEngClipQuizDone;
        }
    }
}

EnglishCardOutput EnglishCardSession::Input(GameInput input, uint32_t now_ms) {
    EnglishCardOutput out{};
    if (!Active()) return out;
    last_input_ms_ = now_ms;

    if (mode_ == Mode::Browse) {
        constexpr uint8_t kSlots = static_cast<uint8_t>(kEnglishWordsPerCategory + 1);  // 8 words + Quiz card
        switch (input) {
            case GameInput::Up:
            case GameInput::Down: {
                card_index_ = input == GameInput::Up
                                  ? static_cast<uint8_t>((card_index_ + kSlots - 1) % kSlots)
                                  : static_cast<uint8_t>((card_index_ + 1) % kSlots);
                zh_shown_ = false;
                out.redraw = true;
                out.stop_audio = true;
                if (card_index_ < kEnglishWordsPerCategory) {
                    const EnglishWordEntry* w = EnglishWordAt(category_, card_index_);
                    out.play_clip = w ? w->en_clip_id : 0;
                } else {
                    out.play_clip = kEngClipQuizInvite;
                }
                break;
            }
            case GameInput::Press: {
                if (card_index_ == kEnglishQuizCardIndex) {
                    StartQuiz(now_ms, &out);
                } else {
                    const EnglishWordEntry* w = EnglishWordAt(category_, card_index_);
                    zh_shown_ = !zh_shown_;
                    out.redraw = true;
                    out.stop_audio = true;
                    if (w) {
                        out.play_clip = zh_shown_ ? w->zh_clip_id : w->en_clip_id;
                    }
                }
                break;
            }
            case GameInput::Long:
                Finish(GameEnd::Home, &out);
                break;
        }
        return out;
    }

    // Quiz mode
    if (input == GameInput::Long) {
        // Long press in Quiz returns smoothly back to Browse mode on card 0.
        mode_ = Mode::Browse;
        card_index_ = 0;
        zh_shown_ = false;
        out.redraw = true;
        out.stop_audio = true;
        const EnglishWordEntry* w = EnglishWordAt(category_, 0);
        out.play_clip = w ? w->en_clip_id : 0;
        return out;
    }

    if (quiz_phase_ != QuizPhase::Asking) return out;

    const QuizRound& qr = quiz_rounds_[quiz_round_idx_];
    if (input == GameInput::Up || input == GameInput::Down) {
        if (quiz_choice_.Move(input == GameInput::Up ? -1 : 1)) {
            out.redraw = true;
            const EnglishWordEntry* opt =
                EnglishWordAt(category_, qr.option_words[quiz_choice_.Index()]);
            out.tone_clip = opt ? GameArtTone(opt->art) : kGameTonePrompt;
        }
        return out;
    }

    // Short Press: submit answer
    const EnglishWordEntry* target = EnglishWordAt(category_, qr.target_word);
    if (quiz_choice_.Index() == qr.correct_slot) {
        ++result_.correct;
        ++result_.played;
        quiz_phase_ = QuizPhase::Right;
        quiz_feedback_ = GameFeedback::Right;
        phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRightMs);
        out.redraw = true;
        out.right = true;
        out.stop_audio = true;
        out.tone_clip = kGameClipRight;
        out.play_clip = target ? target->en_clip_id : kEngClipQuizRight;
        out.clip_after_tone = true;
        return out;
    }

    ++quiz_tries_;
    if (quiz_tries_ < kMaxTries) {
        quiz_feedback_ = GameFeedback::TryAgain;
        quiz_repeated_ = false;
        phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRepeatPromptMs);
        out.redraw = true;
        out.stop_audio = true;
        out.tone_clip = kGameClipTryAgain;
        out.play_clip = target ? target->quiz_clip_id : kEngClipQuizTryAgain;
        out.clip_after_tone = true;
        return out;
    }

    // Second miss: reveal the right card and play its English word so the child learns.
    ++result_.played;
    quiz_phase_ = QuizPhase::Reveal;
    quiz_feedback_ = GameFeedback::Reveal;
    quiz_choice_.Reset(3, qr.correct_slot);
    phase_until_ms_ = now_ms + SelfTestClock::Scaled(kRevealMs);
    out.redraw = true;
    out.stop_audio = true;
    out.tone_clip = kGameClipReveal;
    out.play_clip = target ? target->en_clip_id : kEngClipQuizReveal;
    out.clip_after_tone = true;
    return out;
}

EnglishCardOutput EnglishCardSession::Tick(uint32_t now_ms) {
    EnglishCardOutput out{};
    if (!Active()) return out;

    if (mode_ == Mode::Quiz && (quiz_phase_ == QuizPhase::Right || quiz_phase_ == QuizPhase::Reveal)) {
        if (Reached(now_ms, phase_until_ms_)) {
            ++quiz_round_idx_;
            if (quiz_round_idx_ >= kQuizRounds) {
                Finish(GameEnd::Completed, &out);
            } else {
                BeginQuizRound(now_ms, &out);
            }
        }
        return out;
    }

    if (Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kIdleExitMs))) {
        Finish(GameEnd::Idle, &out);
        return out;
    }

    if (mode_ == Mode::Quiz && quiz_phase_ == QuizPhase::Asking && !quiz_repeated_ &&
        Reached(now_ms, phase_until_ms_)) {
        quiz_repeated_ = true;
        const EnglishWordEntry* target =
            EnglishWordAt(category_, quiz_rounds_[quiz_round_idx_].target_word);
        out.play_clip = target ? target->quiz_clip_id : 0;
    }
    return out;
}

void EnglishCardSession::Interrupt() {
    if (!Active()) return;
    mode_ = Mode::Done;
    result_.end = GameEnd::Interrupted;
}

GameView EnglishCardSession::View() const {
    GameView v{};
    if (!Active()) return v;
    if (mode_ == Mode::Browse) {
        v.sound = kSoundEnglish;
        v.sa = static_cast<uint8_t>(category_);
        v.sb = card_index_;
        v.sc = zh_shown_ ? 1 : 0;
        v.sd = 0;
        return v;
    }
    // Quiz mode reuses the standard 3-option oversized picture quiz scene!
    const QuizRound& qr = quiz_rounds_[quiz_round_idx_];
    v.round = static_cast<uint8_t>(quiz_round_idx_ + 1);
    v.rounds = kQuizRounds;
    v.option_count = 3;
    v.highlight = quiz_choice_.Index();
    v.feedback = quiz_feedback_;
    v.question_art = static_cast<uint16_t>(GameArt::Listen);
    for (uint8_t s = 0; s < 3; ++s) {
        const EnglishWordEntry* w = EnglishWordAt(category_, qr.option_words[s]);
        v.options[s] = w ? w->art : 0;
    }
    return v;
}

}  // namespace kid_app
