#pragma once

#include "kid_app/care_store.h"
#include "kid_app/gesture_detector.h"
#include "kid_app/input_hub.h"

#include <cstddef>
#include <cstdint>

namespace kid_app {

enum class ActivityCategory : uint8_t;
enum class GameChoice : uint8_t;
struct CareView;
struct HomeLook;
struct SceneModel;

// V10 child action guidance & anti-stuck coaching engine (ages 3-5, pre-reader).
// Pure C++17, zero ESP-IDF / FreeRTOS / NVS dependencies, deterministic for
// host unit tests. Never mutates growth, stars, care or preferences (ADR-012).
//
// Exclusive reserved id ranges:
//   - Visual hint icon ids: 210..249 (kActionHintArtFirst..kActionHintArtLast)
//   - Spoken guide KPS1 clip ids: 750..799 (kGuideClipFirst..kGuideClipLast)

enum class ActionHint : uint8_t {
    None = 0,
    DialSelectPress = 1,    // turn dial up/down + short press to confirm
    DialPressHoldBack = 2,  // turn dial + short press to enter + hold to go back
    BootTalk = 3,           // press side BOOT button to talk
    HoldDialRecord = 4,     // hold dial centre to record, release to play back
    PressToStart = 5,       // short press once to start hourglass / advance
    TiltBoard = 6,          // tilt board gently left/right or four-way
    ShakeGentle = 7,        // gently shake the board
    FlipFaceDown = 8,       // turn board face down to hide / sleep / rinse
    FlipFaceUp = 9,         // turn board back face up
    MicBlow = 10,           // blow gently towards the microphone
    MicClap = 11,           // clap hands to the rhythm
};
constexpr size_t kActionHintCount = 12;

const char* ActionHintName(ActionHint hint);

// Exclusive visual icon id block 210..249.
constexpr uint16_t kActionHintArtFirst = 210;
constexpr uint16_t kActionHintArtLast = 249;

constexpr uint16_t ActionHintArtId(ActionHint hint) {
    const uint8_t raw = static_cast<uint8_t>(hint);
    return (raw >= 1 && raw < kActionHintCount)
               ? static_cast<uint16_t>(kActionHintArtFirst + raw - 1)
               : uint16_t{0};
}

constexpr bool ActionHintArtValid(uint16_t art_id) {
    return art_id >= kActionHintArtFirst &&
           art_id < static_cast<uint16_t>(kActionHintArtFirst + kActionHintCount - 1) &&
           art_id <= kActionHintArtLast;
}

constexpr ActionHint ActionHintFromArtId(uint16_t art_id) {
    return ActionHintArtValid(art_id)
               ? static_cast<ActionHint>(art_id - kActionHintArtFirst + 1)
               : ActionHint::None;
}

// Exclusive KPS1 clip id block 750..799.
constexpr uint16_t kGuideClipFirst = 750;
constexpr uint16_t kGuideClipLast = 799;

// First-entry mode clips (750..760, 1:1 with ActionHint 1..11).
constexpr uint16_t kGuideClipDialSelectPress = 750;
constexpr uint16_t kGuideClipDialPressHoldBack = 751;
constexpr uint16_t kGuideClipBootTalk = 752;
constexpr uint16_t kGuideClipHoldDialRecord = 753;
constexpr uint16_t kGuideClipPressToStart = 754;
constexpr uint16_t kGuideClipTiltBoard = 755;
constexpr uint16_t kGuideClipShakeGentle = 756;
constexpr uint16_t kGuideClipFlipFaceDown = 757;
constexpr uint16_t kGuideClipFlipFaceUp = 758;
constexpr uint16_t kGuideClipMicBlow = 759;
constexpr uint16_t kGuideClipMicClap = 760;

// Gentle wrong-operation correction clips (770..775).
constexpr uint16_t kGuideClipCorrectTilt = 770;
constexpr uint16_t kGuideClipCorrectShake = 771;
constexpr uint16_t kGuideClipCorrectFlipDown = 772;
constexpr uint16_t kGuideClipCorrectFlipUp = 773;
constexpr uint16_t kGuideClipCorrectBlow = 774;
constexpr uint16_t kGuideClipCorrectClap = 775;

// Idle 10s gentle reminder clips (780..781).
constexpr uint16_t kGuideClipIdleSelect = 780;
constexpr uint16_t kGuideClipIdleShelf = 781;

constexpr uint16_t FirstEntryGuideClip(ActionHint hint) {
    const uint8_t raw = static_cast<uint8_t>(hint);
    return (raw >= 1 && raw < kActionHintCount)
               ? static_cast<uint16_t>(kGuideClipDialSelectPress + raw - 1)
               : uint16_t{0};
}

constexpr uint16_t CorrectionGuideClip(ActionHint hint) {
    switch (hint) {
        case ActionHint::TiltBoard: return kGuideClipCorrectTilt;
        case ActionHint::ShakeGentle: return kGuideClipCorrectShake;
        case ActionHint::FlipFaceDown: return kGuideClipCorrectFlipDown;
        case ActionHint::FlipFaceUp: return kGuideClipCorrectFlipUp;
        case ActionHint::MicBlow: return kGuideClipCorrectBlow;
        case ActionHint::MicClap: return kGuideClipCorrectClap;
        default: return 0;
    }
}

constexpr bool IsGuideClipId(uint16_t clip_id) {
    return (clip_id >= kGuideClipDialSelectPress && clip_id <= kGuideClipMicClap) ||
           (clip_id >= kGuideClipCorrectTilt && clip_id <= kGuideClipCorrectClap) ||
           clip_id == kGuideClipIdleSelect || clip_id == kGuideClipIdleShelf;
}

// Gentle two-syllable built-in synth motif when no KPS1 pack clip is present.
// Defined constexpr in the header so SoundBank can render fallback tones with
// zero extra translation-unit link dependencies across existing host binaries.
struct GuideTonePair {
    uint16_t hz1 = 0;
    uint16_t ms1 = 0;
    uint16_t hz2 = 0;
    uint16_t ms2 = 0;
    uint16_t gap_ms = 30;
};

constexpr GuideTonePair GuideFallbackTones(uint16_t clip_id) {
    switch (clip_id) {
        case kGuideClipDialSelectPress:
        case kGuideClipIdleSelect:
            return {523, 110, 698, 150, 30};  // C5 -> F5 warm tap cue
        case kGuideClipDialPressHoldBack:
        case kGuideClipIdleShelf:
            return {587, 110, 740, 155, 30};  // D5 -> F#5 gentle browse cue
        case kGuideClipBootTalk:
        case kGuideClipHoldDialRecord:
            return {523, 105, 784, 160, 30};  // C5 -> G5 inviting voice cue
        case kGuideClipPressToStart:
            return {659, 100, 880, 150, 30};  // E5 -> A5 ready cue
        case kGuideClipTiltBoard:
        case kGuideClipCorrectTilt:
            return {659, 130, 784, 150, 30};  // E5 -> G5 smooth sway
        case kGuideClipShakeGentle:
        case kGuideClipCorrectShake:
            return {784, 95, 880, 125, 25};   // G5 -> A5 light playful bounce
        case kGuideClipFlipFaceDown:
        case kGuideClipCorrectFlipDown:
            return {784, 130, 587, 170, 30};  // G5 -> D5 cosy lie-down step
        case kGuideClipFlipFaceUp:
        case kGuideClipCorrectFlipUp:
            return {587, 120, 784, 165, 30};  // D5 -> G5 bright peek-up step
        case kGuideClipMicBlow:
        case kGuideClipCorrectBlow:
            return {698, 140, 523, 180, 35};  // F5 -> C5 soft airy breeze
        case kGuideClipMicClap:
        case kGuideClipCorrectClap:
            return {880, 85, 880, 115, 45};   // A5 -> A5 crisp double clap
        default:
            return {};
    }
}

// Reviewed-format phrase table entry (single source for tools/guide_phrases.py).
enum class GuidePhraseKind : uint8_t { FirstEntry, WrongInput, IdleRemind };

struct GuidePhrase {
    uint16_t id;
    ActionHint hint;
    GuidePhraseKind kind;
    const char* slug;
    const char* text;
};

const GuidePhrase* GuidePhrases(size_t* count);
const GuidePhrase* FindGuidePhrase(uint16_t id);

// Host-testable PCM synthesiser for the two-syllable built-in fallback (24 kHz mono PCM16).
size_t GuideFallbackSamples(uint16_t clip_id);
size_t RenderGuideFallbackPcm(uint16_t clip_id, size_t offset, int16_t* out, size_t max);

// What kind of idle reminder a resting picker screen wants after 10 s.
enum class GuideIdleArea : uint8_t {
    None = 0,
    MenuOrCareSelect = 1,  // play menu, care menu, feed/dress/habit/bedsong cards
    Shelf = 2,             // bookshelf
};

// Age-band aliases onto CareStore::ChildAgeBand (3-4 / 4-5 / 5-6 yrs).
inline constexpr ChildAgeBand kGuideAge3To4 = ChildAgeBand::Age3;
inline constexpr ChildAgeBand kGuideAge4To5 = ChildAgeBand::Age4;
inline constexpr ChildAgeBand kGuideAge5To6 = ChildAgeBand::Age5;

struct GuideEnv {
    bool quiet_hours = false;
    bool motion_enabled = true;
    bool mic_enabled = true;
    ChildAgeBand age_band = ChildAgeBand::Age4;  // default 4-5 yrs
};

enum class GuideReason : uint8_t {
    None = 0,
    FirstEntry = 1,
    WrongInput = 2,
    IdleRemind = 3,
    ClearEmphasis = 4,
    CoachFrame = 5,
};
const char* GuideReasonName(GuideReason reason);

struct GuideDecision {
    ActionHint hint = ActionHint::None;
    uint16_t clip_id = 0;         // KPS1 id in 750..799 or 940 escape (0 when silent / throttled)
    bool redraw = false;          // true when visual emphasis or coach frame changed
    bool emphasis = false;        // draw attention pill around the hint badge
    GuideReason reason = GuideReason::None;
    uint8_t frame = 0;            // 2-frame whitespace coaching phase (0 or 1)
};

// Exclusive KPS1 clip id block 800..949 for spoken menu/card/book/wish prompts.
constexpr uint16_t kMenuPromptClipFirst = 800;
constexpr uint16_t kMenuPromptClipLast = 949;
constexpr uint16_t kMenuClipCatToday = 801;
constexpr uint16_t kMenuClipCatBrain = 802;
constexpr uint16_t kMenuClipCatMove = 803;
constexpr uint16_t kMenuClipCatSound = 804;
constexpr uint16_t kMenuClipCatCourses = 805;
constexpr uint16_t kMenuClipResultReplay = 806;
constexpr uint16_t kMenuClipResultHome = 807;
constexpr uint16_t kMenuClipCatEnglish = 808;
constexpr uint16_t kMenuClipChoiceBase = 810;
constexpr uint16_t kMenuClipCareFoodBase = 880;   // + (art - 610), 881..888
constexpr uint16_t kMenuClipCareWearBase = 888;   // + (art - 630), 889..900
constexpr uint16_t kMenuClipCareLock = 901;
constexpr uint16_t kMenuClipCareHabitBase = 901;  // + (art - 650), 902..909
constexpr uint16_t kMenuClipBedsongYes = 910;
constexpr uint16_t kMenuClipBedsongNo = 911;
constexpr uint16_t kMenuClipBookGeneric = 927;
constexpr uint16_t kMenuClipSongBase = 928;       // 928..931, 932 generic
constexpr uint16_t kMenuClipSongGeneric = 932;
constexpr uint16_t kMenuClipWishHungry = 935;
constexpr uint16_t kMenuClipWishDirty = 936;
constexpr uint16_t kMenuClipWishBored = 937;
constexpr uint16_t kMenuClipWishSleepy = 938;
constexpr uint16_t kMenuClipWishStory = 939;
constexpr uint16_t kMenuClipEscapeHoldHome = 940;
constexpr uint16_t kMenuClipPraiseWin1 = 941;
constexpr uint16_t kMenuClipPraiseWin2 = 942;

struct MenuPromptPhrase {
    uint16_t id;
    const char* slug;
    const char* text;
};

const MenuPromptPhrase* MenuPrompts(size_t* count);
const MenuPromptPhrase* FindMenuPrompt(uint16_t id);
constexpr bool IsMenuPromptClipId(uint16_t clip_id) {
    return (clip_id >= 801 && clip_id <= 808) ||
           (clip_id >= 811 && clip_id <= 853) ||
           (clip_id >= 861 && clip_id <= 879) ||
           (clip_id >= 881 && clip_id <= 911) ||
           (clip_id >= 915 && clip_id <= 932) ||
           (clip_id >= 935 && clip_id <= 948);
}

uint16_t MenuPromptClipForCategory(ActivityCategory category);
uint16_t MenuPromptClipForGameChoice(GameChoice choice);
uint16_t MenuPromptClipForCareView(const CareView& view);
uint16_t MenuPromptClipForResult(uint8_t highlight);
uint16_t MenuPromptClipForBookId(const char* book_id);
uint16_t MenuPromptClipForSongSlot(uint8_t slot);
uint16_t MenuPromptClipForSongId(const char* song_id);

// Debounced spoken card/category/book prompt scheduler (350 ms settle).
class MenuPromptScheduler {
public:
    static constexpr uint32_t kSettleMs = 350;

    void OnSelect(uint16_t clip_id, uint32_t now_ms);
    void Cancel() { pending_ = false; }
    bool Tick(uint32_t now_ms, uint16_t* clip_out);
    bool Pending() const { return pending_; }

private:
    bool pending_ = false;
    uint16_t clip_id_ = 0;
    uint32_t due_ms_ = 0;
};

// "Lingdong partner" Home Wish plan: aligns the home rail to TuanTuan's
// current need/curiosity and emits a warm spoken invite with a 90 s cooldown.
struct HomeWishPlan {
    bool active = false;
    uint8_t home_slot = 1;  // HomeItem index (1=Story, 2=Game, 3=Feed, 4=Sleep)
    uint16_t clip_id = 0;   // 935..939, 0 in quiet hours or cooldown
    bool speak = false;
};

constexpr uint32_t kHomeWishCooldownMs = 90000;
constexpr uint32_t kHomeWishQuietSettleMs = 30000;

HomeWishPlan PlanHomeWishInvite(const HomeLook& look, bool has_books, uint32_t now_ms,
                                uint32_t last_invite_ms, bool has_invited, bool quiet_hours,
                                bool is_pickup_or_wake, uint32_t cycle_index = 0);

// Pure scene -> hint & idle-area classifiers.
ActionHint InferSceneActionHint(const SceneModel& scene, const GuideEnv& env = {});
GuideIdleArea InferSceneIdleArea(const SceneModel& scene);

class ActionGuideTracker {
public:
    static constexpr uint8_t kWrongInputThreshold = 2;
    static constexpr uint32_t kCooldownMs = 10000;    // >= 10 s between coaching triggers
    static constexpr uint32_t kIdleRemindMs = 10000;  // default 10 s without input in menu/shelf/care

    static constexpr uint8_t WrongInputThreshold(ChildAgeBand band) {
        switch (band) {
            case ChildAgeBand::Age3:
                return 1;  // 3-4 yrs: gentle coaching on 1st wrong dial
            case ChildAgeBand::Age5:
            case ChildAgeBand::Age6Plus:
                return 3;  // 5-6+ yrs: less interruption
            case ChildAgeBand::Unset:
            case ChildAgeBand::Age4:
                break;
        }
        return kWrongInputThreshold;  // 4-5 yrs default: 2
    }

    static constexpr uint32_t IdleRemindMs(ChildAgeBand band) {
        switch (band) {
            case ChildAgeBand::Age3:
                return 8000;   // 3-4 yrs: 8 s
            case ChildAgeBand::Age5:
            case ChildAgeBand::Age6Plus:
                return 14000;  // 5-6+ yrs: 14 s
            case ChildAgeBand::Unset:
            case ChildAgeBand::Age4:
                break;
        }
        return kIdleRemindMs;  // 4-5 yrs default: 10 s
    }

    void Reset();

    // Update the tracker when the active scene or mode changes.
    // Fires FirstEntry once per ActionHint per boot.
    GuideDecision OnScene(const SceneModel& scene, uint32_t now_ms, const GuideEnv& env = {});
    GuideDecision EnterMode(ActionHint hint, GuideIdleArea idle_area, uint32_t now_ms,
                            const GuideEnv& env = {});

    // Observe a physical button/dial event in the current scene.
    // Counts consecutive wrong dial actions when the scene expects motion or mic
    // (DialLong is always a valid back/home escape and never counts as wrong).
    GuideDecision OnInput(InputKind input, uint32_t now_ms, const GuideEnv& env = {});

    // Observe a detected IMU gesture (resets idle timer and wrong-input streak,
    // and returns a ClearEmphasis redraw decision when emphasis clears).
    GuideDecision OnGesture(Gesture gesture, uint32_t now_ms);

    // Periodic check for the age-tuned idle reminder on menu / shelf / care pickers.
    GuideDecision Tick(uint32_t now_ms, const GuideEnv& env = {});

    ActionHint CurrentHint() const { return active_hint_; }
    bool Emphasis() const { return emphasis_; }
    uint8_t CoachFrame() const { return coach_frame_; }
    bool HasSeen(ActionHint hint) const;
    uint8_t WrongStreak() const { return wrong_streak_; }
    uint32_t ModeEnteredMs() const { return entered_ms_; }

    static constexpr uint32_t kCoachToggleMs = 550;
    static constexpr uint8_t kCoachMaxToggles = 4;
    static constexpr uint32_t kCoachWindowMs = 2400;

private:
    static bool NeedsNonDialAction(ActionHint hint, const GuideEnv& env);
    static bool IsWrongDialForHint(ActionHint hint, InputKind input);
    bool CooledDown(uint32_t now_ms) const;
    void StartCoachAnimation(uint32_t now_ms);
    void StopCoachAnimation();

    uint16_t seen_mask_ = 0;
    ActionHint active_hint_ = ActionHint::None;
    GuideIdleArea idle_area_ = GuideIdleArea::None;
    uint8_t wrong_streak_ = 0;
    uint8_t wrong_triggers_in_scene_ = 0;
    bool emphasis_ = false;
    bool idle_reminded_ = false;
    bool has_prompted_ = false;
    uint8_t coach_frame_ = 0;
    uint8_t coach_toggles_left_ = 0;
    uint32_t coach_started_ms_ = 0;
    uint32_t coach_last_toggle_ms_ = 0;
    uint32_t entered_ms_ = 0;
    uint32_t last_activity_ms_ = 0;
    uint32_t last_prompt_ms_ = 0;
};

}  // namespace kid_app
