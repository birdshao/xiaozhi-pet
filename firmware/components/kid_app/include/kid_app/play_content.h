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
};
constexpr uint8_t kPlayGameCount = 18;

// Menu card id of a game (activity_list.h GameChoice 13..30 = 12 + PlayGame).
constexpr GameChoice GameChoiceOf(PlayGame game) {
    return static_cast<GameChoice>(12 + static_cast<uint8_t>(game));
}
constexpr bool GameChoiceIsPlay(GameChoice c) {
    return c >= GameChoice::Memory4 && c <= GameChoice::Weather;
}
constexpr PlayGame PlayGameOf(GameChoice c) {
    return GameChoiceIsPlay(c) ? static_cast<PlayGame>(static_cast<uint8_t>(c) - 12)
                               : PlayGame::None;
}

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
