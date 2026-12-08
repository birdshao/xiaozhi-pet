#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/care_store.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// V9 1A (docs/V9_MENU_DEEPENING_PROPOSAL.md G1): "today's pick", the first
// card of the play menu. A pure, deterministic function of the inputs below:
// the same day and state always give the same three games, no clock, no
// random source, nothing stored, no reward. Never decides anything for the
// child: it only orders three cards.
//
// Rules, in order:
//  - Candidates are the thinking, moving, sound, and English activities that
//    the parents' switches allow (motion off: no game that needs the board to
//    move; mic off: none that needs the microphone), that suit the age band,
//    minus the song player (not a game) and the sticker album.
//  - After dusk (`evening`): quiet games only, the thinking cards (cards,
//    memory flips). Quiet wins over boredom.
//  - Bored (level >= 2) in the daytime: moving games.
//  - Otherwise one activity from each of 3 distinct categories rotating across
//    thinking / moving / sound / English with the day.
//  - Inside a category the day shuffles the games; the game played last is
//    only offered again when nothing else is left.
//  - A category that cannot fill its slots is topped up from the next one.

// Age band of the child. All = not known yet (the default until the parent
// age setting exists, V9 2D): no age filter. Otherwise the child's age in
// years (3..5): a game suggested from a later age (play_content.h min_age)
// is left out. Older children keep all games.
enum class AgeBand : uint8_t { All = 0, Three = 3, Four = 4, Five = 5 };

// V9 2D (P1): maps the stored parent age band (CareStore::GetAgeBand) to the
// recommendation filter. Unset and 6+ keep all games in the pool.
constexpr AgeBand AgeBandOf(ChildAgeBand band) {
    switch (band) {
        case ChildAgeBand::Age3: return AgeBand::Three;
        case ChildAgeBand::Age4: return AgeBand::Four;
        case ChildAgeBand::Age5: return AgeBand::Five;
        case ChildAgeBand::Unset:
        case ChildAgeBand::Age6Plus: break;
    }
    return AgeBand::All;
}

// V9 2D (P1): starting difficulty offset for G2. Ages 5 and 6+ start one tier
// above the baseline (medium pool) without hiding or locking earlier rounds.
constexpr uint8_t AgeDifficultyBoost(ChildAgeBand band) {
    return (band == ChildAgeBand::Age5 || band == ChildAgeBand::Age6Plus) ? 1 : 0;
}

// True when `game` has min_age <= `age` (or `age` is All).
bool ActivitySuitsAge(GameChoice game, AgeBand age);
inline bool ActivitySuitsAge(GameChoice game, ChildAgeBand band) {
    return ActivitySuitsAge(game, AgeBandOf(band));
}

// V9 2D (P1): inside a category, games above the child's age band move after
// the age-suited ones in stable order; nothing is hidden or removed.
void OrderByAgeBand(GameChoice* games, size_t count, ChildAgeBand band);
size_t CategoryActivitiesForAge(ActivityCategory category, ChildAgeBand band, GameChoice* out,
                                size_t max_out);

struct RecommendInput {
    uint32_t day = 0;       // local day number (any stable counter, one value per day)
    bool evening = false;   // dusk or later; false when the clock is unknown
    uint8_t bored = 0;      // care need level 0..3 (care_store.h NeedLevels::bored)
    GameChoice last_game = GameChoice::None;  // the game played last (memory today.last_game)
    AgeBand age = AgeBand::All;
    bool motion_ok = true;  // parent motion switch
    bool mic_ok = true;
    // V9-3C: bitmask of playable SoundGuess themes (bit 0..3 = Animals..Home;
    // bit 2 Music is always playable offline via InstrumentSynth).
    uint8_t sound_guess_mask = 0x0Fu;
    // V12: when English review words are due in the daytime, pin English cards
    // to slot 0 of Today's pick so Home -> Game surfaces them immediately.
    bool english_review_due = false;
};

constexpr uint8_t kRecommendCount = 3;
using Recommendation = std::array<GameChoice, kRecommendCount>;

// Slots that stay None only when fewer than three games qualify at all.
Recommendation RecommendToday(const RecommendInput& in);

// The menu card of a growth memory game id (GAME_COMPLETED option, as stored
// in memory today.last_game): 1 quiz, 2 candles, 3 clap, 4 ball, 5 peekaboo,
// 40..44 sound guess/rhythm, 70..75 English categories, plus the V8/V10 play
// games by their own ids. None for 0 and unknown ids.
GameChoice GameChoiceOfMemoryId(uint16_t id);

}  // namespace kid_app
