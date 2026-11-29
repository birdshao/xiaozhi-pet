#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/mini_game.h"

#include <cstddef>
#include <cstdint>

namespace kid_app {

// V8 mini games (docs/V8_MINI_GAMES.md): the list of games under the home
// rail's Game item, the built-in question banks of the picture-card games,
// and the live rounds (clock from the RTC, clothes from the SHTC3).
//
// Every card game is a GameSession over a bank of GameRounds, so the rules
// are the V4-06 ones: the dial picks, only a correct press makes TuanTuan
// happy, a session that finishes with at least one correct answer writes
// GAME_COMPLETED (source Device). Banks are deterministic tables; the order
// and the card positions of a session come from the caller's seed.
enum class PlayGame : uint8_t {
    None = 0,
    Memory4 = 1, Memory6, Maze, Dice, Tree, Statue, DayNight,  // PlaySession
    Shapes, Counting,                                           // V4-06 banks, 20+ rounds
    SpotDiff, MamaBaby, SizeOrder, Pattern, Classify, Shadow, LeftRight, Clock, Weather,
    // V10 cognitive, math, logic, emotion & daily safety card games (19..26 -> GameChoice 56..63).
    AddSub = 19, CountCompare = 20, OddOneOut = 21, HalfMatch = 22,
    SequenceNext = 23, WhereIsIt = 24, EmotionMatch = 25, DailySafety = 26,
};
constexpr uint8_t kPlayGameCount = 26;

// Menu card id of a game:
//  - PlayGame 1..18  -> GameChoice 13..30 (12 + PlayGame)
//  - PlayGame 19..26 -> GameChoice 56..63 (37 + PlayGame)
constexpr GameChoice GameChoiceOf(PlayGame game) {
    const uint8_t g = static_cast<uint8_t>(game);
    if (g >= 1 && g <= 18) return static_cast<GameChoice>(12 + g);
    if (g >= 19 && g <= 26) return static_cast<GameChoice>(37 + g);
    return GameChoice::None;
}
constexpr bool GameChoiceIsPlay(GameChoice c) {
    return (c >= GameChoice::Memory4 && c <= GameChoice::Weather) ||
           (c >= GameChoice::AddSub && c <= GameChoice::DailySafety);
}
constexpr PlayGame PlayGameOf(GameChoice c) {
    const uint8_t v = static_cast<uint8_t>(c);
    if (v >= 13 && v <= 30) return static_cast<PlayGame>(v - 12);
    if (v >= 56 && v <= 63) return static_cast<PlayGame>(v - 37);
    return PlayGame::None;
}

constexpr bool PlayGameChoiceMappingValid() {
    if (GameChoiceOf(PlayGame::None) != GameChoice::None) return false;
    if (PlayGameOf(GameChoice::None) != PlayGame::None) return false;
    for (uint8_t g = 1; g <= kPlayGameCount; ++g) {
        const PlayGame pg = static_cast<PlayGame>(g);
        const GameChoice gc = GameChoiceOf(pg);
        if (!GameChoiceIsPlay(gc) || PlayGameOf(gc) != pg) return false;
    }
    return true;
}
static_assert(PlayGameChoiceMappingValid(), "PlayGame <-> GameChoice must be a bijection");
static_assert(GameChoiceOf(PlayGame::Memory4) == GameChoice::Memory4 &&
                  PlayGameOf(GameChoice::Memory4) == PlayGame::Memory4,
              "V8 first game mapping");
static_assert(GameChoiceOf(PlayGame::Weather) == GameChoice::Weather &&
                  PlayGameOf(GameChoice::Weather) == PlayGame::Weather,
              "V8 last game mapping");
static_assert(GameChoiceOf(PlayGame::AddSub) == GameChoice::AddSub &&
                  static_cast<uint8_t>(GameChoice::AddSub) == 56 &&
                  PlayGameOf(GameChoice::AddSub) == PlayGame::AddSub,
              "V10 AddSub 19 <-> 56");
static_assert(GameChoiceOf(PlayGame::CountCompare) == GameChoice::CountCompare &&
                  static_cast<uint8_t>(GameChoice::CountCompare) == 57 &&
                  PlayGameOf(GameChoice::CountCompare) == PlayGame::CountCompare,
              "V10 CountCompare 20 <-> 57");
static_assert(GameChoiceOf(PlayGame::OddOneOut) == GameChoice::OddOneOut &&
                  static_cast<uint8_t>(GameChoice::OddOneOut) == 58 &&
                  PlayGameOf(GameChoice::OddOneOut) == PlayGame::OddOneOut,
              "V10 OddOneOut 21 <-> 58");
static_assert(GameChoiceOf(PlayGame::HalfMatch) == GameChoice::HalfMatch &&
                  static_cast<uint8_t>(GameChoice::HalfMatch) == 59 &&
                  PlayGameOf(GameChoice::HalfMatch) == PlayGame::HalfMatch,
              "V10 HalfMatch 22 <-> 59");
static_assert(GameChoiceOf(PlayGame::SequenceNext) == GameChoice::SequenceNext &&
                  static_cast<uint8_t>(GameChoice::SequenceNext) == 60 &&
                  PlayGameOf(GameChoice::SequenceNext) == PlayGame::SequenceNext,
              "V10 SequenceNext 23 <-> 60");
static_assert(GameChoiceOf(PlayGame::WhereIsIt) == GameChoice::WhereIsIt &&
                  static_cast<uint8_t>(GameChoice::WhereIsIt) == 61 &&
                  PlayGameOf(GameChoice::WhereIsIt) == PlayGame::WhereIsIt,
              "V10 WhereIsIt 24 <-> 61");
static_assert(GameChoiceOf(PlayGame::EmotionMatch) == GameChoice::EmotionMatch &&
                  static_cast<uint8_t>(GameChoice::EmotionMatch) == 62 &&
                  PlayGameOf(GameChoice::EmotionMatch) == PlayGame::EmotionMatch,
              "V10 EmotionMatch 25 <-> 62");
static_assert(GameChoiceOf(PlayGame::DailySafety) == GameChoice::DailySafety &&
                  static_cast<uint8_t>(GameChoice::DailySafety) == 63 &&
                  PlayGameOf(GameChoice::DailySafety) == PlayGame::DailySafety,
              "V10 DailySafety 26 <-> 63");

struct PlayGameInfo {
    PlayGame game;
    uint16_t id;          // growth memory id (GAME_COMPLETED option); 1..5 are older games
    const char* name;     // log name
    uint8_t min_age;      // suggested from this age (3..5)
    uint8_t level;        // 1 easy .. 3 hard inside the age
    bool needs_motion;    // IMU game: the parent's motion switch applies
    GameKind kind;        // card games: the round kind of the bank (else MatchShape)
};

// All games in menu order: age, then level (ties keep the table order).
const PlayGameInfo* PlayGames(size_t* count);
const PlayGameInfo* FindPlayGame(PlayGame game);
bool IsCardGame(PlayGame game);  // Shapes .. Weather: GameSession over a bank

// Bank of a card game (always >= 20 rounds, <= GameSession::kMaxPool).
// nullptr for the PlaySession games.
const GameRound* PlayBank(PlayGame game, size_t* count);

// V9 G2: deterministic card-game progression from earned stars (0..3,
// monotone, never decreases, no penalty):
//  - 0 stars: full bank, 3 rounds.
//  - 1..2 stars: harder back half of the bank (when large enough), 3 rounds.
//  - 3 stars: harder back half of the bank, 4 rounds.
// Works on V8 PlayBank tables as well as V4 mini_game BuiltinGameRounds() /
// BuiltinGameBank() / KPG1 packs.
struct StarCardPool {
    const GameRound* pool = nullptr;
    size_t count = 0;
    uint8_t rounds = GameSession::kDefaultRounds;
};
constexpr uint8_t CardGameRoundsForStars(uint8_t stars) {
    return stars >= 3 ? 4 : GameSession::kDefaultRounds;
}
StarCardPool SelectPoolForStars(const GameRound* bank, size_t bank_count, uint8_t stars);
StarCardPool PlayPoolForStars(PlayGame game, uint8_t stars);

// Clock: the face shows hour24:minute rounded down to the hour or half hour;
// when the clock is not set (`clock_ok` false) the first round is a fixed
// 8 o'clock one. Fills 3 rounds (the first is "now"), returns 3.
size_t BuildClockPool(bool clock_ok, uint8_t hour24, uint8_t minute, GameRound out[3]);
size_t BuildClockPool(bool clock_ok, uint8_t hour24, uint8_t minute, uint8_t stars,
                      GameRound out[4]);
// What the clock round answers: PlayArt::Eat / Sleep / Play / Bath.
PlayArt ClockActivity(uint8_t hour24, bool half);

// Weather: temp_c10 is the room temperature (0.1 C, already minus the board
// heating, as EnvTipPolicy uses). Hot >= 26.0 C, cold <= 18.0 C; in between,
// or with `sensor_ok` false, the first round is a fixed one (rain).
constexpr int kWeatherHotC10 = 260;
constexpr int kWeatherColdC10 = 180;
size_t BuildWeatherPool(bool sensor_ok, int temp_c10, GameRound out[3]);
size_t BuildWeatherPool(bool sensor_ok, int temp_c10, uint8_t stars, GameRound out[4]);

// Prompt wording for the reviewers (and the TTS tool): the text a grown-up
// would say for a game's question, i.e. the spoken rule of V9 1E (G4,
// game_rules.h; tools/game_prompts.py turns it into KPS1 clips 600 + id).
// The firmware plays the old prompt tone until a reviewed recording exists;
// nothing here is shown.
const char* PlayGamePromptText(PlayGame game);

}  // namespace kid_app
