#pragma once

#include "kid_app/home_menu.h"
#include "kid_app/memory_store.h"
#include "kid_app/pet_controller.h"
#include "kid_app/rhythm_scheduler.h"
#include "kid_app/scene_model.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// Where a line is spoken. Every context has at least one slot-free template
// per temperament, so selection never fails.
enum class PhraseContext : uint8_t {
    Greeting, MorningRecap, FavoriteMention, Feed, StoryInvite, Bedtime,
    Giggle,  // V5-04: gentle shake
    HotTip, ColdTip  // V4-03: room too hot / too cold (life tips)
};
constexpr size_t kPhraseContextCount = 9;

// Memory slot a template needs; filled later from MemoryStore, never from
// free text. {book} = a recent book title, {like} = a chosen option name.
enum class PhraseSlot : uint8_t { None, Book, Like };

struct PhraseTemplate {
    uint16_t id;  // stable: audio clips and parent review refer to it
    Temperament temperament;
    PhraseContext context;
    PhraseSlot slot;
    uint8_t weight;
    const char* text;  // reviewed copy (UTF-8); slot markers {book}/{like}
};

struct PersonalityParams {
    Temperament temperament;
    uint16_t catchphrase_id;  // a PhraseTemplate id
    PetMood resting_mood;     // expression tendency when idle
    // Base proposal preference per HomeItem (Chat, Story, Game, Feed, Sleep):
    // curious likes books, gentle likes chatting, lively likes games.
    std::array<uint8_t, HomeMenu::kItemCount> proposal_weights;
};

// V9 3D: richer daily companion moments across day phases, growth stages,
// milestones, motion gestures and returning home from a book or game.
enum class CompanionMoment : uint8_t {
    Pickup,       // picked up on the home screen
    GentleShake,  // gentle shake (rough shakes are never rewarded)
    AfterFeed,    // right after a meal
    AfterBook,    // returning home after reading a picture book
    AfterGame,    // returning home after playing a mini game
    PhaseIdle,    // morning / daytime / evening ambient companionship
    Milestone,    // growth stage & companionship milestones
};
constexpr size_t kCompanionMomentCount = 7;

enum class CompanionMilestone : uint8_t {
    None = 0,
    FirstSteps = 1,   // >= 1 active day with a book, game or care
    StoryFriend = 2,  // >= 5 books finished
    PlayPartner = 3,  // >= 5 games completed
    CaringHeart = 4,  // >= 10 cares or >= 3-day habit streak
    BestCaptain = 5,  // growth stage 3 ("captain TuanTuan") or >= 30 active days
};

struct CompanionState {
    Temperament temperament = Temperament::Gentle;
    DayPhase phase = DayPhase::Day;
    uint8_t growth_stage = 0;  // 0..3 (growth_stage.h)
    CompanionMilestone milestone = CompanionMilestone::None;
};

// Companion ids 401..499 are TTS drafts until an adult listens to each clip
// (kept out of default.kps so KPS1 stays well within its 256-clip cap;
// SoundBank::LoadPhrase plays the pack clip when present, else `chime`).
constexpr uint16_t kFirstCompanionId = 401;
constexpr uint16_t kLastCompanionId = 499;
constexpr bool CompanionPhraseDraft(uint16_t id) {
    return id >= kFirstCompanionId && id <= kLastCompanionId;
}

struct CompanionLine {
    uint16_t id;
    Temperament temperament;
    CompanionMoment moment;
    int8_t phase;                  // -1 = any awake phase, else DayPhase value
    uint8_t min_stage;             // 0..3 growth stage threshold
    CompanionMilestone milestone;  // None = general, else milestone-specific
    Emotion emotion;               // subtle facial feedback
    ScenePose pose;                // subtle body pose feedback
    PhraseContext chime;           // built-in SoundBank motif fallback
    uint8_t weight;
    const char* text;              // reviewed UTF-8 copy
};

struct CompanionReaction {
    uint16_t id = 0;
    Emotion emotion = Emotion::Neutral;
    ScenePose pose = ScenePose::Still;
    PhraseContext chime = PhraseContext::Greeting;
    const char* text = nullptr;
};

CompanionMilestone DeriveCompanionMilestone(uint16_t active_days, uint16_t books,
                                            uint16_t games, uint16_t cares,
                                            uint8_t habit_streak, uint8_t growth_stage);

// V5-01: fixed, reviewed, deterministic. Same inputs -> same outputs; no
// randomness source, no model. The caller supplies `seed` (e.g. ledger
// generation) to rotate between equally valid choices.
class Personality {
public:
    static bool Valid(Temperament t);
    static const PersonalityParams& Params(Temperament t);

    // Which home item the pet suggests in this phase of the day.
    static uint8_t ProposalWeight(Temperament t, DayPhase phase, HomeItem item);
    static HomeItem Propose(Temperament t, DayPhase phase, uint32_t seed);

    // Template id for this context, choosing only templates whose memory
    // slot is available. Returns 0 only for invalid input.
    static uint16_t SelectPhrase(Temperament t, PhraseContext context,
                                 bool has_book, bool has_like, uint32_t seed);
    // Convenience: slot availability from the pet's memory. MorningRecap's
    // {book} means "yesterday", so it needs a book read on current_day - 1;
    // other contexts use any recent book.
    static uint16_t SelectPhrase(const MemoryStore& memory, PhraseContext context,
                                 uint32_t current_day, uint32_t seed);

    static const PhraseTemplate* FindPhrase(uint16_t id);
    static size_t PhraseCount();
    static const PhraseTemplate& PhraseAt(size_t index);

    // V9 3D: deterministic daily companion reaction (phrase + subtle face/pose)
    // across temperament, day phase, growth stage and milestones.
    static CompanionReaction ReactCompanion(CompanionMoment moment,
                                            const CompanionState& state,
                                            uint32_t seed);
    static const CompanionLine* FindCompanionLine(uint16_t id);
    static size_t CompanionLineCount();
    static const CompanionLine& CompanionLineAt(size_t index);
};

}  // namespace kid_app
