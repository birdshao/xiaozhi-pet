#include "kid_app/action_guide.h"

#include "kid_app/scene_model.h"
#include "kid_app/selftest_clock.h"
#include "kid_app/sound_view.h"
#include "kid_app/wav_clip.h"

#include <algorithm>
#include <cmath>

namespace kid_app {
namespace {

using H = ActionHint;
using K = GuidePhraseKind;

// Single source of truth for the 19 child-friendly Mandarin operation guide
// phrases (KPS1 clip ids 750..799). Read by tools/guide_phrases.py to build
// the adult audition checklist and draft manifest (approved = false by default).
constexpr GuidePhrase kGuidePhraseTable[] = {
    {kGuideClipDialSelectPress, H::DialSelectPress, K::FirstEntry, "first_dial_select",
     "上下拨一拨，选好轻轻按一下。"},
    {kGuideClipDialPressHoldBack, H::DialPressHoldBack, K::FirstEntry, "first_dial_hold_back",
     "上下挑一挑，按一下进去，长按回家。"},
    {kGuideClipBootTalk, H::BootTalk, K::FirstEntry, "first_boot_talk",
     "想和团团说话，按一下旁边的小圆键。"},
    {kGuideClipHoldDialRecord, H::HoldDialRecord, K::FirstEntry, "first_hold_record",
     "按住中间说话，松手听团团学你。"},
    {kGuideClipPressToStart, H::PressToStart, K::FirstEntry, "first_press_start",
     "准备好了吗？按一下中间试试吧。"},
    {kGuideClipTiltBoard, H::TiltBoard, K::FirstEntry, "first_tilt_board",
     "慢慢左右歪一歪，帮团团走过去吧。"},
    {kGuideClipShakeGentle, H::ShakeGentle, K::FirstEntry, "first_shake_gentle",
     "轻轻摇一摇团团，看看掉下什么。"},
    {kGuideClipFlipFaceDown, H::FlipFaceDown, K::FirstEntry, "first_flip_down",
     "把团团翻过来趴好，躲猫猫喽。"},
    {kGuideClipFlipFaceUp, H::FlipFaceUp, K::FirstEntry, "first_flip_up",
     "好啦，把团团翻回来面对你吧。"},
    {kGuideClipMicBlow, H::MicBlow, K::FirstEntry, "first_mic_blow",
     "对着小孔呼，轻轻吹一口气吧。"},
    {kGuideClipMicClap, H::MicClap, K::FirstEntry, "first_mic_clap",
     "仔细听节奏，跟着拍拍小手吧。"},
    {kGuideClipCorrectTilt, H::TiltBoard, K::WrongInput, "correct_tilt",
     "不用按啦，把团团轻轻歪一歪就好。"},
    {kGuideClipCorrectShake, H::ShakeGentle, K::WrongInput, "correct_shake",
     "不用转啦，轻轻摇一摇团团试试看。"},
    {kGuideClipCorrectFlipDown, H::FlipFaceDown, K::WrongInput, "correct_flip_down",
     "不用按啦，把团团翻过来趴下吧。"},
    {kGuideClipCorrectFlipUp, H::FlipFaceUp, K::WrongInput, "correct_flip_up",
     "把团团翻回来，就能看见团团啦。"},
    {kGuideClipCorrectBlow, H::MicBlow, K::WrongInput, "correct_mic_blow",
     "不用按啦，用小嘴呼，吹一口气。"},
    {kGuideClipCorrectClap, H::MicClap, K::WrongInput, "correct_mic_clap",
     "不用按啦，拍拍小手跟团团一起玩。"},
    {kGuideClipIdleSelect, H::DialPressHoldBack, K::IdleRemind, "idle_select_card",
     "上下挑一张喜欢的图，按一下开始吧。"},
    {kGuideClipIdleShelf, H::DialPressHoldBack, K::IdleRemind, "idle_pick_book",
     "挑一本想看的书，按一下翻开吧。"},
};

constexpr size_t kGuidePhraseCount = sizeof(kGuidePhraseTable) / sizeof(kGuidePhraseTable[0]);
static_assert(kGuidePhraseCount >= 16 && kGuidePhraseCount <= 20, "16..20 guide phrases");

constexpr size_t kRate = WavClip::kSampleRate;
constexpr float kTwoPi = 6.283185307f;

size_t MsToSamples(uint16_t ms) { return kRate * static_cast<size_t>(ms) / 1000u; }

int16_t SoftSyllableSample(uint16_t hz, size_t len, size_t i) {
    if (hz == 0 || i >= len || len == 0) return 0;
    const float attack = 0.010f * static_cast<float>(kRate);
    const float release = 0.042f * static_cast<float>(kRate);
    const float env = std::min({1.0f, static_cast<float>(i) / attack,
                                static_cast<float>(len - i) / release});
    const float phase = kTwoPi * static_cast<float>(hz) * static_cast<float>(i) /
                        static_cast<float>(kRate);
    const float wave = std::sin(phase) + 0.22f * std::sin(2.0f * phase);
    return static_cast<int16_t>(0.18f * 32767.0f * env * wave / 1.22f);
}

bool ElapsedAtLeast(uint32_t now_ms, uint32_t since_ms, uint32_t wait_ms) {
    return static_cast<uint32_t>(now_ms - since_ms) >= wait_ms;
}

}  // namespace

const char* ActionHintName(ActionHint hint) {
    switch (hint) {
        case ActionHint::None: return "none";
        case ActionHint::DialSelectPress: return "dial_select_press";
        case ActionHint::DialPressHoldBack: return "dial_press_hold_back";
        case ActionHint::BootTalk: return "boot_talk";
        case ActionHint::HoldDialRecord: return "hold_dial_record";
        case ActionHint::PressToStart: return "press_to_start";
        case ActionHint::TiltBoard: return "tilt_board";
        case ActionHint::ShakeGentle: return "shake_gentle";
        case ActionHint::FlipFaceDown: return "flip_face_down";
        case ActionHint::FlipFaceUp: return "flip_face_up";
        case ActionHint::MicBlow: return "mic_blow";
        case ActionHint::MicClap: return "mic_clap";
    }
    return "none";
}

const char* GuideReasonName(GuideReason reason) {
    switch (reason) {
        case GuideReason::None: return "none";
        case GuideReason::FirstEntry: return "first_entry";
        case GuideReason::WrongInput: return "wrong_input";
        case GuideReason::IdleRemind: return "idle_remind";
        case GuideReason::ClearEmphasis: return "clear_emphasis";
    }
    return "none";
}

const GuidePhrase* GuidePhrases(size_t* count) {
    if (count) *count = kGuidePhraseCount;
    return kGuidePhraseTable;
}

const GuidePhrase* FindGuidePhrase(uint16_t id) {
    for (const GuidePhrase& p : kGuidePhraseTable)
        if (p.id == id) return &p;
    return nullptr;
}

size_t GuideFallbackSamples(uint16_t clip_id) {
    if (!IsGuideClipId(clip_id)) return 0;
    const GuideTonePair tones = GuideFallbackTones(clip_id);
    if (!tones.hz1 || !tones.hz2) return 0;
    return MsToSamples(tones.ms1) + MsToSamples(tones.gap_ms) + MsToSamples(tones.ms2);
}

size_t RenderGuideFallbackPcm(uint16_t clip_id, size_t offset, int16_t* out, size_t max) {
    const size_t total = GuideFallbackSamples(clip_id);
    if (!out || total == 0 || offset >= total) return 0;
    const GuideTonePair tones = GuideFallbackTones(clip_id);
    const size_t n1 = MsToSamples(tones.ms1);
    const size_t gap = MsToSamples(tones.gap_ms);
    const size_t n2 = MsToSamples(tones.ms2);
    const size_t count = std::min(max, total - offset);
    for (size_t k = 0; k < count; ++k) {
        const size_t pos = offset + k;
        if (pos < n1) {
            out[k] = SoftSyllableSample(tones.hz1, n1, pos);
        } else if (pos < n1 + gap) {
            out[k] = 0;
        } else {
            out[k] = SoftSyllableSample(tones.hz2, n2, pos - n1 - gap);
        }
    }
    return count;
}

ActionHint InferSceneActionHint(const SceneModel& scene, const GuideEnv& env) {
    if (scene.hint != ActionHint::None) return scene.hint;
    if (BookMissingOf(scene) != BookMissing::None) return ActionHint::PressToStart;
    switch (scene.kind) {
        case SceneKind::Home:
            if (scene.home_selection == 0 && env.mic_enabled && !env.quiet_hours)
                return ActionHint::BootTalk;
            return ActionHint::DialSelectPress;
        case SceneKind::Shelf:
            return scene.shelf.count > 0 ? ActionHint::DialPressHoldBack : ActionHint::None;
        case SceneKind::Reader:
            return ActionHint::DialPressHoldBack;
        case SceneKind::Sleep:
        case SceneKind::Parent:
            return ActionHint::None;
        case SceneKind::Care: {
            const CareView& c = scene.care;
            switch (c.kind) {
                case CareKind::Feed:
                case CareKind::Dress:
                case CareKind::Bedsong:
                    return ActionHint::DialSelectPress;
                case CareKind::Habit:
                    return c.phase ? ActionHint::None : ActionHint::PressToStart;
                case CareKind::Bath:
                    if (c.hearts) return ActionHint::None;
                    if (!env.motion_enabled) return ActionHint::DialSelectPress;
                    return c.phase == 1 ? ActionHint::FlipFaceDown : ActionHint::ShakeGentle;
                case CareKind::Brush:
                    return c.hearts ? ActionHint::None : ActionHint::DialSelectPress;
                case CareKind::Tickle:
                    if (c.hearts) return ActionHint::None;
                    return (c.variant || !env.motion_enabled) ? ActionHint::DialSelectPress
                                                              : ActionHint::ShakeGentle;
                case CareKind::Tidy:
                case CareKind::Diary:
                    return ActionHint::PressToStart;
                case CareKind::Album:
                    return ActionHint::DialPressHoldBack;
                case CareKind::Lull:
                case CareKind::None:
                    return ActionHint::None;
            }
            return ActionHint::None;
        }
        case SceneKind::Game: {
            const GameView& g = scene.game;
            if (g.sound == kSoundParrot) {
                return static_cast<ParrotPhase>(g.sa) == ParrotPhase::Playing
                           ? ActionHint::None
                           : (env.mic_enabled ? ActionHint::HoldDialRecord
                                              : ActionHint::DialPressHoldBack);
            }
            if (g.sound == kSoundSongs) {
                return static_cast<SongPhase>(g.sa) == SongPhase::NoSongs
                           ? ActionHint::None
                           : ActionHint::DialPressHoldBack;
            }
            if (g.sound == kSoundBrush || g.sound == kSoundWash) {
                return static_cast<RoutinePhase>(g.sa) == RoutinePhase::Ready
                           ? ActionHint::PressToStart
                           : ActionHint::None;
            }
            if (g.sound == kSoundRhythm) {
                // RhythmBand Listen accepts both short dial presses and gentle shakes;
                // PressToStart keeps dial taps valid (never judged as wrong dial input).
                return static_cast<RhythmPhase>(g.sa) == RhythmPhase::Listen
                           ? ActionHint::PressToStart
                           : ActionHint::None;
            }
            if (g.motion == 1) {
                return env.motion_enabled ? ActionHint::TiltBoard : ActionHint::DialPressHoldBack;
            }
            if (g.motion == 2) {
                if (!env.motion_enabled) return ActionHint::DialPressHoldBack;
                return g.hidden ? ActionHint::FlipFaceUp : ActionHint::FlipFaceDown;
            }
            if (g.play == 3) return ActionHint::DialSelectPress;  // Memory4 / Memory6
            if (g.play == 4) {
                return env.motion_enabled ? ActionHint::TiltBoard : ActionHint::DialPressHoldBack;
            }
            if (g.play == 5) {
                const bool waiting_shake =
                    g.question_art == static_cast<uint16_t>(PlayArt::ShakeMe) ||
                    g.question_art == static_cast<uint16_t>(PlayArt::Tree);
                if (waiting_shake) {
                    return env.motion_enabled ? ActionHint::ShakeGentle : ActionHint::PressToStart;
                }
                return ActionHint::DialSelectPress;
            }
            if (g.play == 6) {
                if (!env.motion_enabled) return ActionHint::DialPressHoldBack;
                return g.question_art == static_cast<uint16_t>(PlayArt::Dance)
                           ? ActionHint::ShakeGentle
                           : ActionHint::None;
            }
            if (g.play == 7) {
                if (!env.motion_enabled) return ActionHint::DialPressHoldBack;
                return g.night ? ActionHint::FlipFaceUp : ActionHint::FlipFaceDown;
            }
            if (g.question_art == static_cast<uint16_t>(MicArt::Blow)) {
                return env.mic_enabled ? ActionHint::MicBlow : ActionHint::DialPressHoldBack;
            }
            if (g.question_art == static_cast<uint16_t>(MicArt::Hand)) {
                return env.mic_enabled ? ActionHint::MicClap : ActionHint::DialPressHoldBack;
            }
            if (g.rounds == 0) {
                return g.option_count > 0 ? ActionHint::DialPressHoldBack : ActionHint::None;
            }
            return ActionHint::DialSelectPress;
        }
    }
    return ActionHint::None;
}

GuideIdleArea InferSceneIdleArea(const SceneModel& scene) {
    if (scene.kind == SceneKind::Shelf && scene.shelf.count > 0) return GuideIdleArea::Shelf;
    if (scene.kind == SceneKind::Care) {
        switch (scene.care.kind) {
            case CareKind::Feed:
            case CareKind::Dress:
            case CareKind::Habit:
            case CareKind::Bedsong:
                return scene.care.option_count > 0 && scene.care.phase == 0
                           ? GuideIdleArea::MenuOrCareSelect
                           : GuideIdleArea::None;
            default:
                return GuideIdleArea::None;
        }
    }
    if (scene.kind == SceneKind::Game) {
        const GameView& g = scene.game;
        if (g.sound == kSoundSongs &&
            static_cast<SongPhase>(g.sa) == SongPhase::List && g.option_count > 0) {
            return GuideIdleArea::MenuOrCareSelect;
        }
        if (g.sound == 0 && g.motion == 0 && g.play == 0 && g.rounds == 0 && g.option_count > 0) {
            return GuideIdleArea::MenuOrCareSelect;
        }
    }
    return GuideIdleArea::None;
}

void ActionGuideTracker::Reset() {
    seen_mask_ = 0;
    active_hint_ = ActionHint::None;
    idle_area_ = GuideIdleArea::None;
    wrong_streak_ = 0;
    emphasis_ = false;
    idle_reminded_ = false;
    has_prompted_ = false;
    entered_ms_ = 0;
    last_activity_ms_ = 0;
    last_prompt_ms_ = 0;
}

bool ActionGuideTracker::HasSeen(ActionHint hint) const {
    const uint8_t raw = static_cast<uint8_t>(hint);
    if (raw == 0 || raw >= kActionHintCount) return false;
    return (seen_mask_ & static_cast<uint16_t>(1u << raw)) != 0;
}

bool ActionGuideTracker::NeedsNonDialAction(ActionHint hint, const GuideEnv& env) {
    switch (hint) {
        case ActionHint::TiltBoard:
        case ActionHint::ShakeGentle:
        case ActionHint::FlipFaceDown:
        case ActionHint::FlipFaceUp:
            return env.motion_enabled;
        case ActionHint::MicBlow:
        case ActionHint::MicClap:
            return env.mic_enabled;
        default:
            return false;
    }
}

bool ActionGuideTracker::IsWrongDialForHint(ActionHint hint, InputKind input) {
    // DialLong is always the child's universal "go back / home" escape hatch.
    if (input != InputKind::DialUp && input != InputKind::DialDown &&
        input != InputKind::DialPress) {
        return false;
    }
    switch (hint) {
        case ActionHint::TiltBoard:
        case ActionHint::ShakeGentle:
        case ActionHint::FlipFaceDown:
        case ActionHint::FlipFaceUp:
        case ActionHint::MicBlow:
        case ActionHint::MicClap:
            return true;
        default:
            return false;
    }
}

bool ActionGuideTracker::CooledDown(uint32_t now_ms) const {
    if (!has_prompted_) return true;
    return ElapsedAtLeast(now_ms, last_prompt_ms_, SelfTestClock::Scaled(kCooldownMs));
}

GuideDecision ActionGuideTracker::EnterMode(ActionHint hint, GuideIdleArea idle_area,
                                            uint32_t now_ms, const GuideEnv& env) {
    GuideDecision out{};
    const bool mode_changed = (hint != active_hint_) || (idle_area != idle_area_);
    active_hint_ = hint;
    idle_area_ = idle_area;
    out.hint = active_hint_;
    if (mode_changed) {
        wrong_streak_ = 0;
        emphasis_ = false;
        idle_reminded_ = false;
        entered_ms_ = now_ms;
        last_activity_ms_ = now_ms;
    }
    out.emphasis = emphasis_;
    const uint8_t raw = static_cast<uint8_t>(hint);
    if (raw >= 1 && raw < kActionHintCount && !HasSeen(hint)) {
        seen_mask_ = static_cast<uint16_t>(seen_mask_ | static_cast<uint16_t>(1u << raw));
        out.reason = GuideReason::FirstEntry;
        if (!env.quiet_hours) {
            out.clip_id = FirstEntryGuideClip(hint);
        }
    }
    return out;
}

GuideDecision ActionGuideTracker::OnScene(const SceneModel& scene, uint32_t now_ms,
                                          const GuideEnv& env) {
    return EnterMode(InferSceneActionHint(scene, env), InferSceneIdleArea(scene), now_ms, env);
}

GuideDecision ActionGuideTracker::OnInput(InputKind input, uint32_t now_ms, const GuideEnv& env) {
    GuideDecision out{};
    out.hint = active_hint_;
    last_activity_ms_ = now_ms;
    idle_reminded_ = false;

    if (input == InputKind::DialLong || input == InputKind::SleepRequest ||
        input == InputKind::ParentCombo) {
        wrong_streak_ = 0;
        emphasis_ = false;
        out.emphasis = false;
        return out;
    }

    if (NeedsNonDialAction(active_hint_, env) && IsWrongDialForHint(active_hint_, input)) {
        if (wrong_streak_ < UINT8_MAX) ++wrong_streak_;
        if (wrong_streak_ >= WrongInputThreshold(env.age_band)) {
            wrong_streak_ = 0;
            if (CooledDown(now_ms)) {
                has_prompted_ = true;
                last_prompt_ms_ = now_ms;
                const bool was_emph = emphasis_;
                emphasis_ = true;
                out.emphasis = true;
                out.redraw = !was_emph;
                out.reason = GuideReason::WrongInput;
                if (!env.quiet_hours) {
                    out.clip_id = CorrectionGuideClip(active_hint_);
                }
            } else {
                out.emphasis = emphasis_;
            }
            return out;
        }
        out.emphasis = emphasis_;
        return out;
    }

    wrong_streak_ = 0;
    if (emphasis_) {
        emphasis_ = false;
        out.emphasis = false;
        out.redraw = true;
        out.reason = GuideReason::ClearEmphasis;
    } else {
        out.emphasis = false;
    }
    return out;
}

GuideDecision ActionGuideTracker::OnGesture(Gesture gesture, uint32_t now_ms) {
    GuideDecision out{};
    out.hint = active_hint_;
    out.emphasis = emphasis_;
    if (gesture == Gesture::None || gesture == Gesture::Level || gesture == Gesture::HardShake) {
        return out;
    }
    last_activity_ms_ = now_ms;
    idle_reminded_ = false;
    wrong_streak_ = 0;
    if (emphasis_) {
        emphasis_ = false;
        out.emphasis = false;
        out.redraw = true;
        out.reason = GuideReason::ClearEmphasis;
    }
    return out;
}

GuideDecision ActionGuideTracker::Tick(uint32_t now_ms, const GuideEnv& env) {
    GuideDecision out{};
    out.hint = active_hint_;
    out.emphasis = emphasis_;
    if (idle_area_ == GuideIdleArea::None || active_hint_ == ActionHint::None || idle_reminded_) {
        return out;
    }
    const uint32_t wait_ms = SelfTestClock::Scaled(IdleRemindMs(env.age_band));
    if (!ElapsedAtLeast(now_ms, last_activity_ms_, wait_ms)) {
        return out;
    }
    if (!CooledDown(now_ms)) {
        return out;
    }
    idle_reminded_ = true;
    has_prompted_ = true;
    last_prompt_ms_ = now_ms;
    const bool was_emph = emphasis_;
    emphasis_ = true;
    out.emphasis = true;
    out.redraw = !was_emph;
    out.reason = GuideReason::IdleRemind;
    if (!env.quiet_hours) {
        out.clip_id = (idle_area_ == GuideIdleArea::Shelf) ? kGuideClipIdleShelf
                                                           : kGuideClipIdleSelect;
    }
    return out;
}

}  // namespace kid_app
