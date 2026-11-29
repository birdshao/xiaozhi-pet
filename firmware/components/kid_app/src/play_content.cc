#include "kid_app/play_content.h"

#include <algorithm>

namespace kid_app {
namespace {
constexpr uint16_t U(PlayArt art) { return static_cast<uint16_t>(art); }

// Menu order: age, then level.
const PlayGameInfo kGames[kPlayGameCount] = {
    {PlayGame::Shapes, 28, "shapes", 3, 1, false, GameKind::MatchShape},
    {PlayGame::Counting, 29, "counting", 3, 1, false, GameKind::Count},
    {PlayGame::DayNight, 27, "day_night", 3, 1, true, GameKind::MatchShape},
    {PlayGame::EmotionMatch, 66, "emotion_match", 3, 1, false, GameKind::EmotionMatch},
    {PlayGame::Memory4, 21, "memory4", 3, 2, false, GameKind::MatchShape},
    {PlayGame::MamaBaby, 32, "mama_baby", 3, 2, false, GameKind::MamaBaby},
    {PlayGame::Classify, 35, "classify", 3, 2, false, GameKind::Classify},
    {PlayGame::OddOneOut, 62, "odd_one_out", 3, 2, false, GameKind::OddOneOut},
    {PlayGame::WhereIsIt, 65, "where_is_it", 3, 2, false, GameKind::WhereIsIt},
    {PlayGame::Tree, 25, "shake_tree", 3, 3, true, GameKind::MatchShape},
    {PlayGame::DailySafety, 67, "daily_safety", 3, 3, false, GameKind::DailySafety},
    {PlayGame::Shadow, 36, "shadow", 4, 1, false, GameKind::Shadow},
    {PlayGame::Statue, 26, "statue", 4, 1, true, GameKind::MatchShape},
    {PlayGame::CountCompare, 61, "count_compare", 4, 1, false, GameKind::CountCompare},
    {PlayGame::Weather, 39, "weather", 4, 2, false, GameKind::Weather},
    {PlayGame::LeftRight, 37, "left_right", 4, 2, false, GameKind::LeftRight},
    {PlayGame::SpotDiff, 31, "spot_diff", 4, 2, false, GameKind::SpotDiff},
    {PlayGame::HalfMatch, 63, "half_match", 4, 2, false, GameKind::HalfMatch},
    {PlayGame::Dice, 24, "shake_dice", 4, 3, true, GameKind::MatchShape},
    {PlayGame::Memory6, 22, "memory6", 4, 3, false, GameKind::MatchShape},
    {PlayGame::SequenceNext, 64, "sequence_next", 4, 3, false, GameKind::SequenceNext},
    {PlayGame::SizeOrder, 33, "size_order", 5, 1, false, GameKind::SizeOrder},
    {PlayGame::Pattern, 34, "pattern", 5, 2, false, GameKind::Pattern},
    {PlayGame::Maze, 23, "maze", 5, 2, true, GameKind::MatchShape},
    {PlayGame::AddSub, 60, "add_sub", 5, 2, false, GameKind::AddSub},
    {PlayGame::Clock, 38, "clock", 5, 3, false, GameKind::Clock},
};

// One round: `correct_art` is put on card `slot`, the others fill the
// remaining cards in order. Every card has its generic tone (the firmware
// says nothing in words until a reviewed recording exists).
GameRound Round(GameKind kind, uint16_t question, uint16_t correct_art, uint16_t d1, uint16_t d2,
                uint8_t slot) {
    GameRound r{};
    r.kind = kind;
    r.option_count = d2 ? 3 : 2;
    r.correct = std::min<uint8_t>(slot, static_cast<uint8_t>(r.option_count - 1));
    r.question_art = question;
    const uint16_t others[2] = {d1, d2};
    uint8_t next = 0;
    for (uint8_t i = 0; i < r.option_count; ++i)
        r.option_art[i] = i == r.correct ? correct_art : others[next++];
    r.prompt_clip = kGameTonePrompt;
    for (uint8_t i = 0; i < r.option_count; ++i) r.option_clip[i] = GameArtTone(r.option_art[i]);
    return r;
}

uint16_t CountDotArt(int n) {
    if (n >= 6) return U(PlayArt::Dots6);
    return static_cast<uint16_t>(static_cast<int>(GameArt::Dots1) + std::max(1, n) - 1);
}

constexpr size_t kBankMax = 56;
static_assert(kBankMax <= GameSession::kMaxPool, "bank fits GameSession::kMaxPool");

struct Bank {
    GameRound rounds[kBankMax];
    size_t count = 0;
    void Add(const GameRound& r) {
        if (count < kBankMax) rounds[count++] = r;
    }
};

GameRound ClockRound(uint8_t hour24, bool half, uint8_t salt) {
    const PlayArt right = ClockActivity(hour24, half);
    const PlayArt all[4] = {PlayArt::Eat, PlayArt::Sleep, PlayArt::Play, PlayArt::Bath};
    uint16_t others[3];
    uint8_t n = 0;
    for (PlayArt a : all)
        if (a != right) others[n++] = U(a);
    const uint8_t i = salt % 3;
    return Round(GameKind::Clock, PlayClockArt(hour24, half), U(right), others[i],
                 others[(i + 1) % 3], static_cast<uint8_t>(salt % 3));
}

struct Banks {
    Bank spot, mama, order, pattern, classify, shadow, side, clock, weather;
    Bank add_sub, compare, odd_out, half_match, seq_next, where_is, emotion, safety;

    Banks() {
        BuildSpot();
        BuildMama();
        BuildOrder();
        BuildPattern();
        BuildClassify();
        BuildShadow();
        BuildSide();
        BuildClock();
        BuildWeather();
        BuildAddSub();
        BuildCountCompare();
        BuildOddOneOut();
        BuildHalfMatch();
        BuildSequenceNext();
        BuildWhereIsIt();
        BuildEmotionMatch();
        BuildDailySafety();
    }

    // 36 rows of three shapes: uniform/symmetric top rows first, mixed triples in the back half.
    void BuildSpot() {
        // Front 18: uniform (3-of-a-kind) and symmetric (A-B-A) top rows so the odd cell stands out.
        for (uint8_t i = 0; i < 12; ++i) {
            const uint8_t s = i % 4, idx = i % 3, delta = static_cast<uint8_t>((i / 3) % 3);
            spot.Add(Round(GameKind::SpotDiff, PlaySpotArt(s, s, s, idx, delta),
                           U(PlayArt::Pos1) + idx, U(PlayArt::Pos1) + (idx + 1) % 3,
                           U(PlayArt::Pos1) + (idx + 2) % 3, idx));
        }
        for (uint8_t i = 0; i < 6; ++i) {
            const uint8_t s0 = i % 4, s1 = static_cast<uint8_t>((s0 + 1) % 4), idx = i % 3,
                          delta = static_cast<uint8_t>((i / 2) % 3);
            spot.Add(Round(GameKind::SpotDiff, PlaySpotArt(s0, s1, s0, idx, delta),
                           U(PlayArt::Pos1) + idx, U(PlayArt::Pos1) + (idx + 1) % 3,
                           U(PlayArt::Pos1) + (idx + 2) % 3, idx));
        }
        // Back 18: three different shapes on top, requiring column-by-column inspection.
        for (uint8_t i = 0; i < 18; ++i) {
            const uint8_t s0 = i % 4;
            const uint8_t s1 = static_cast<uint8_t>((s0 + 1 + (i / 6) % 2) % 4);
            uint8_t s2 = static_cast<uint8_t>((s1 + 1) % 4);
            if (s2 == s0) s2 = static_cast<uint8_t>((s2 + 1) % 4);
            const uint8_t idx = static_cast<uint8_t>((i + i / 3) % 3);
            const uint8_t delta = static_cast<uint8_t>((i / 2) % 3);
            spot.Add(Round(GameKind::SpotDiff, PlaySpotArt(s0, s1, s2, idx, delta),
                           U(PlayArt::Pos1) + idx, U(PlayArt::Pos1) + (idx + 1) % 3,
                           U(PlayArt::Pos1) + (idx + 2) % 3, idx));
        }
    }

    // Six animals, 36 rounds: gentle 2-card & clear 3-card in front half, closer pairs in back half.
    void BuildMama() {
        const uint16_t mama_art[6] = {41, 42, 43, 44, U(PlayArt::Rabbit), U(PlayArt::Duck)};
        const uint16_t baby_art[6] = {U(PlayArt::BabyCat),    U(PlayArt::BabyDog),
                                      U(PlayArt::BabyBird),   U(PlayArt::BabyFish),
                                      U(PlayArt::BabyRabbit), U(PlayArt::BabyDuck)};
        static const uint8_t kOffsets[5][2] = {{1, 3}, {2, 4}, {1, 2}, {3, 5}, {2, 5}};
        // 6 two-card warm-up rounds.
        for (uint8_t m = 0; m < 6; ++m) {
            const uint8_t a = static_cast<uint8_t>((m + 3) % 6);
            mama.Add(Round(GameKind::MamaBaby, mama_art[m], baby_art[m], baby_art[a], 0,
                           static_cast<uint8_t>(m % 2)));
        }
        // 30 three-card rounds (5 distinct distractor pairs per mama).
        for (uint8_t k = 0; k < 5; ++k) {
            for (uint8_t m = 0; m < 6; ++m) {
                const uint8_t a = static_cast<uint8_t>((m + kOffsets[k][0]) % 6);
                const uint8_t b = static_cast<uint8_t>((m + kOffsets[k][1]) % 6);
                mama.Add(Round(GameKind::MamaBaby, mama_art[m], baby_art[m], baby_art[a],
                               baby_art[b], static_cast<uint8_t>((m + k) % 3)));
            }
        }
    }

    // 40 rounds: 5 two-card ascending + 15 three-card ascending in front half;
    // 15 three-card descending + 5 dual-attribute (shape + size) descending in back half.
    void BuildOrder() {
        for (uint8_t shape = 0; shape < 5; ++shape) {
            const uint8_t hidden = static_cast<uint8_t>(shape % 2 == 0 ? 0 : 2);
            const uint8_t wrong = static_cast<uint8_t>(2 - hidden);
            order.Add(Round(GameKind::SizeOrder, PlayRankArt(shape, false, hidden),
                            PlaySizedArt(shape, hidden), PlaySizedArt(shape, wrong), 0,
                            static_cast<uint8_t>(shape % 2)));
        }
        for (uint8_t dir = 0; dir < 2; ++dir) {
            for (uint8_t shape = 0; shape < 5; ++shape) {
                for (uint8_t hidden = 0; hidden < 3; ++hidden) {
                    const uint8_t want = dir ? static_cast<uint8_t>(2 - hidden) : hidden;
                    const uint8_t o1 = static_cast<uint8_t>((want + 1) % 3),
                                  o2 = static_cast<uint8_t>((want + 2) % 3);
                    order.Add(Round(GameKind::SizeOrder, PlayRankArt(shape, dir != 0, hidden),
                                    PlaySizedArt(shape, want), PlaySizedArt(shape, o1),
                                    PlaySizedArt(shape, o2),
                                    static_cast<uint8_t>((shape + dir + hidden) % 3)));
                }
            }
        }
        for (uint8_t shape = 0; shape < 5; ++shape) {
            const uint8_t hidden = static_cast<uint8_t>(shape % 3);
            const uint8_t want = static_cast<uint8_t>(2 - hidden);
            const uint8_t wrong_size = static_cast<uint8_t>((want + 1) % 3);
            const uint8_t other_shape = static_cast<uint8_t>((shape + 1) % 5);
            order.Add(Round(GameKind::SizeOrder, PlayRankArt(shape, true, hidden),
                            PlaySizedArt(shape, want), PlaySizedArt(other_shape, want),
                            PlaySizedArt(shape, wrong_size), static_cast<uint8_t>((shape + 1) % 3)));
        }
    }

    // 52 rounds: 20 ABAB? -> A; 16 AABAAB? -> B; 16 ABCABC? -> C.
    void BuildPattern() {
        auto add = [&](uint8_t type, uint8_t a, uint8_t b, uint8_t c, uint8_t answer) {
            uint8_t others[4], n = 0;
            for (uint8_t s = 0; s < 5; ++s)
                if (s != answer) others[n++] = s;
            const uint8_t r = static_cast<uint8_t>((a + 2 * b + c + type) % 4);
            pattern.Add(Round(GameKind::Pattern, PlayPatternArt(type, a, b, c),
                              kPlayShapeArt[answer], kPlayShapeArt[others[r]],
                              kPlayShapeArt[others[(r + 1) % 4]],
                              static_cast<uint8_t>((a + b + c + type) % 3)));
        };
        for (uint8_t a = 0; a < 5; ++a)
            for (uint8_t b = 0; b < 5; ++b)
                if (a != b) add(0, a, b, 0, a);
        for (uint8_t a = 0; a < 5; ++a)
            for (uint8_t b = a + 1; b < 5; ++b) add(1, a, b, 0, b);
        uint8_t extra1 = 0;
        for (uint8_t a = 1; a < 5 && extra1 < 6; ++a) {
            for (uint8_t b = 0; b < a && extra1 < 6; ++b) {
                add(1, a, b, 0, b);
                ++extra1;
            }
        }
        for (uint8_t a = 0; a < 5; ++a) {
            for (uint8_t b = a + 1; b < 5; ++b) {
                uint8_t c = static_cast<uint8_t>((b + 1) % 5);
                while (c == a || c == b) c = static_cast<uint8_t>((c + 1) % 5);
                add(2, a, b, c, c);
            }
        }
        uint8_t extra2 = 0;
        for (uint8_t a = 0; a < 5 && extra2 < 6; ++a) {
            for (uint8_t b = a + 1; b < 5 && extra2 < 6; ++b) {
                uint8_t c = static_cast<uint8_t>((b + 2) % 5);
                while (c == a || c == b) c = static_cast<uint8_t>((c + 1) % 5);
                uint8_t c_first = static_cast<uint8_t>((b + 1) % 5);
                while (c_first == a || c_first == b) c_first = static_cast<uint8_t>((c_first + 1) % 5);
                if (c != c_first) {
                    add(2, a, b, c, c);
                    ++extra2;
                }
            }
        }
    }

    // 36 rounds: 18 "can eat" in front half, 18 "cannot eat" in back half (6 edible x 6 inedible).
    void BuildClassify() {
        const uint16_t edible[6] = {U(PlayArt::Apple),  U(PlayArt::Carrot), U(PlayArt::Cake),
                                    U(PlayArt::Bread),  U(PlayArt::Banana), U(PlayArt::Grapes)};
        const uint16_t inedible[6] = {U(PlayArt::Shoe), U(PlayArt::Hat),      U(PlayArt::Cup),
                                      31,               U(PlayArt::Car),      U(PlayArt::Umbrella)};
        static const uint8_t kPairs[6][2] = {{0, 1}, {2, 3}, {4, 5}, {0, 4}, {1, 5}, {2, 4}};
        for (uint8_t i = 0; i < 6; ++i) {
            for (uint8_t k = 0; k < 3; ++k) {
                const uint8_t* pair = kPairs[(i + k * 2) % 6];
                classify.Add(Round(GameKind::Classify, U(PlayArt::EatYes), edible[i],
                                   inedible[pair[0]], inedible[pair[1]],
                                   static_cast<uint8_t>((i + k) % 3)));
            }
        }
        for (uint8_t i = 0; i < 6; ++i) {
            for (uint8_t k = 0; k < 3; ++k) {
                const uint8_t* pair = kPairs[(i + k * 2 + 1) % 6];
                classify.Add(Round(GameKind::Classify, U(PlayArt::EatNo), inedible[i],
                                   edible[pair[0]], edible[pair[1]],
                                   static_cast<uint8_t>((i + k + 1) % 3)));
            }
        }
    }

    // 39 rounds: 13 solid pictures x 3 shadow triples; geometric shapes first, animals/objects later.
    void BuildShadow() {
        const uint16_t base[13] = {4, 5, 3, U(PlayArt::Apple), U(PlayArt::Carrot),
                                   U(PlayArt::Bread), U(PlayArt::Shoe), U(PlayArt::Hat),
                                   U(PlayArt::Cup), 41, U(PlayArt::Rabbit),
                                   U(PlayArt::Umbrella), U(PlayArt::Car)};
        for (uint8_t q = 0; q < 13; ++q) {
            for (uint8_t k = 0; k < 3; ++k) {
                const uint8_t a = static_cast<uint8_t>((q + 1 + k * 3) % 13),
                              b = static_cast<uint8_t>((q + 5 + k * 3) % 13);
                shadow.Add(Round(GameKind::Shadow, base[q], PlayShadowArt(base[q]),
                                 PlayShadowArt(base[a]), PlayShadowArt(base[b]),
                                 static_cast<uint8_t>((q + k) % 3)));
            }
        }
    }

    // 36 rounds: 16 two-card Left/Right in front half, 20 three-card (with Middle & dual-feature) in back half.
    void BuildSide() {
        for (uint8_t shape = 0; shape < 8; ++shape) {
            for (uint8_t dir = 0; dir < 2; ++dir)
                side.Add(Round(GameKind::LeftRight, PlayArrowArt(dir, shape),
                               PlaySideArt(dir, shape),
                               PlaySideArt(static_cast<uint8_t>(1 - dir), shape), 0,
                               static_cast<uint8_t>((shape + dir) % 2)));
        }
        for (uint8_t shape = 0; shape < 6; ++shape) {
            for (uint8_t dir = 0; dir < 3; ++dir) {
                const uint8_t o1 = static_cast<uint8_t>((dir + 1) % 3),
                              o2 = static_cast<uint8_t>((dir + 2) % 3);
                side.Add(Round(GameKind::LeftRight, PlayArrowArt(dir, shape),
                               PlaySideArt(dir, shape), PlaySideArt(o1, shape),
                               PlaySideArt(o2, shape), static_cast<uint8_t>((shape + dir) % 3)));
            }
        }
        for (uint8_t k = 0; k < 2; ++k) {
            const uint8_t shape = static_cast<uint8_t>(6 + k);
            const uint8_t dir = static_cast<uint8_t>(k % 3);
            side.Add(Round(GameKind::LeftRight, PlayArrowArt(dir, shape),
                           PlaySideArt(dir, shape), PlaySideArt(static_cast<uint8_t>((dir + 1) % 3), shape),
                           PlaySideArt(dir, static_cast<uint8_t>((shape + 1) % 8)),
                           static_cast<uint8_t>((k + 1) % 3)));
        }
    }

    // 24 times of the day and what we do then.
    void BuildClock() {
        static const uint8_t kTimes[24][2] = {
            {7, 0},  {7, 1},  {8, 0},  {8, 1},  {9, 0},  {10, 0}, {11, 0}, {12, 0},
            {12, 1}, {13, 0}, {13, 1}, {14, 0}, {15, 0}, {16, 0}, {17, 0}, {18, 0},
            {18, 1}, {19, 0}, {19, 1}, {20, 0}, {20, 1}, {21, 0}, {21, 1}, {22, 0}};
        for (uint8_t i = 0; i < 24; ++i)
            clock.Add(ClockRound(kTimes[i][0], kTimes[i][1] != 0, i));
    }

    // Weather picture -> clothes that fit it, two other things as distractors.
    void BuildWeather() {
        struct Q {
            uint16_t art;
            uint16_t good[2];
        };
        const Q qs[5] = {{U(PlayArt::Sun), {U(PlayArt::Tshirt), U(PlayArt::Sunglasses)}},
                         {U(PlayArt::Snow), {U(PlayArt::Scarf), U(PlayArt::Gloves)}},
                         {U(PlayArt::Rain), {U(PlayArt::Umbrella), 0}},
                         {U(PlayArt::ThermoHot), {U(PlayArt::Tshirt), U(PlayArt::Sunglasses)}},
                         {U(PlayArt::ThermoCold), {U(PlayArt::Scarf), U(PlayArt::Gloves)}}};
        const uint16_t all[5] = {U(PlayArt::Tshirt), U(PlayArt::Sunglasses), U(PlayArt::Scarf),
                                 U(PlayArt::Gloves), U(PlayArt::Umbrella)};
        for (uint8_t q = 0; q < 5; ++q) {
            uint16_t wrong[5];
            uint8_t n = 0;
            for (uint16_t item : all)
                if (item != qs[q].good[0] && item != qs[q].good[1]) wrong[n++] = item;
            for (uint8_t g = 0; g < 2; ++g) {
                if (!qs[q].good[g]) continue;
                for (uint8_t k = 0; k < 3; ++k) {
                    const uint8_t a = static_cast<uint8_t>((k + q) % n),
                                  b = static_cast<uint8_t>((a + 1 + k % 2) % n);
                    if (a == b) continue;
                    weather.Add(Round(GameKind::Weather, qs[q].art, qs[q].good[g], wrong[a],
                                      wrong[b], static_cast<uint8_t>((q + g + k) % 3)));
                }
            }
        }
    }

    // V10 Game 1: AddSub (id 60) - 30 concrete plate +1/+2 and -1/-2 rounds (easy -> hard).
    void BuildAddSub() {
        auto add_case = [&](uint8_t base, bool sub, uint8_t delta, uint8_t item, bool two_card,
                            uint8_t salt) {
            const int ans = sub ? static_cast<int>(base) - delta : static_cast<int>(base) + delta;
            const int w1 = ans > 1 ? ans - 1 : ans + 1;
            int w2 = ans < 6 ? ans + 1 : ans - 2;
            if (w2 == w1 || w2 == ans) w2 = ans <= 3 ? ans + 2 : ans - 2;
            add_sub.Add(Round(GameKind::AddSub, PlayAddSubArt(base, sub, delta, item),
                              CountDotArt(ans), CountDotArt(w1), two_card ? 0 : CountDotArt(w2),
                              static_cast<uint8_t>(salt % (two_card ? 2 : 3))));
        };
        // Front 15 (easy): +1 within 2..5 and gentle -1 from 2..3.
        uint8_t s = 0;
        for (uint8_t item = 0; item < 3; ++item)
            for (uint8_t base = 1; base <= 4; ++base, ++s)
                add_case(base, false, 1, item, s < 4, s);
        for (uint8_t item = 0; item < 3; ++item, ++s)
            add_case(static_cast<uint8_t>(2 + (item % 2)), true, 1, item, false, s);
        // Back 15 (harder): +2 up to 6, 5+1=6, and -1/-2 from 3..5.
        static const uint8_t kHard[15][4] = {
            {1, 0, 2, 0}, {2, 0, 2, 1}, {3, 0, 2, 2}, {4, 0, 2, 0}, {5, 0, 1, 1},
            {2, 0, 2, 2}, {3, 0, 2, 0}, {4, 0, 2, 1}, {5, 0, 1, 2}, {4, 1, 1, 0},
            {5, 1, 1, 1}, {3, 1, 2, 2}, {4, 1, 2, 0}, {5, 1, 2, 1}, {5, 1, 2, 2},
        };
        for (uint8_t i = 0; i < 15; ++i, ++s)
            add_case(kHard[i][0], kHard[i][1] != 0, kHard[i][2], kHard[i][3], false, s);
    }

    // V10 Game 2: CountCompare (id 61) - 30 rounds comparing basket quantities (more / less).
    void BuildCountCompare() {
        // Front 15 (easy): CompareMore with large gaps (5 two-card + 10 three-card).
        static const uint8_t kEasy2[5][3] = {{5, 1, 0}, {4, 1, 1}, {6, 2, 2}, {5, 2, 3}, {4, 2, 0}};
        for (uint8_t i = 0; i < 5; ++i) {
            compare.Add(Round(GameKind::CountCompare, U(PlayArt::CompareMore),
                              PlayBasketArt(kEasy2[i][0], kEasy2[i][2]),
                              PlayBasketArt(kEasy2[i][1], kEasy2[i][2]), 0,
                              static_cast<uint8_t>(i % 2)));
        }
        static const uint8_t kEasy3[10][4] = {
            {5, 3, 1, 0}, {6, 3, 1, 1}, {4, 2, 1, 2}, {6, 4, 1, 3}, {5, 2, 1, 0},
            {6, 4, 2, 1}, {5, 3, 2, 2}, {6, 3, 2, 3}, {4, 3, 1, 0}, {6, 5, 1, 1},
        };
        for (uint8_t i = 0; i < 10; ++i) {
            compare.Add(Round(GameKind::CountCompare, U(PlayArt::CompareMore),
                              PlayBasketArt(kEasy3[i][0], kEasy3[i][3]),
                              PlayBasketArt(kEasy3[i][1], kEasy3[i][3]),
                              PlayBasketArt(kEasy3[i][2], kEasy3[i][3]),
                              static_cast<uint8_t>(i % 3)));
        }
        // Back 15 (harder): 5 close-gap CompareMore + 10 CompareLess (inhibitory control).
        static const uint8_t kCloseMore[5][4] = {
            {3, 2, 1, 2}, {4, 3, 2, 3}, {5, 4, 3, 0}, {6, 5, 4, 1}, {5, 4, 2, 2},
        };
        for (uint8_t i = 0; i < 5; ++i) {
            compare.Add(Round(GameKind::CountCompare, U(PlayArt::CompareMore),
                              PlayBasketArt(kCloseMore[i][0], kCloseMore[i][3]),
                              PlayBasketArt(kCloseMore[i][1], kCloseMore[i][3]),
                              PlayBasketArt(kCloseMore[i][2], kCloseMore[i][3]),
                              static_cast<uint8_t>((i + 1) % 3)));
        }
        static const uint8_t kLess[10][4] = {
            {1, 4, 6, 0}, {1, 3, 5, 1}, {2, 4, 6, 2}, {1, 2, 4, 3}, {2, 3, 5, 0},
            {1, 2, 3, 1}, {2, 3, 4, 2}, {3, 4, 5, 3}, {4, 5, 6, 0}, {3, 5, 6, 1},
        };
        for (uint8_t i = 0; i < 10; ++i) {
            compare.Add(Round(GameKind::CountCompare, U(PlayArt::CompareLess),
                              PlayBasketArt(kLess[i][0], kLess[i][3]),
                              PlayBasketArt(kLess[i][1], kLess[i][3]),
                              PlayBasketArt(kLess[i][2], kLess[i][3]),
                              static_cast<uint8_t>((i + 2) % 3)));
        }
    }

    // V10 Game 3: OddOneOut (id 62) - 30 category reasoning rounds.
    void BuildOddOneOut() {
        auto add_odd = [&](uint8_t cat, uint8_t pair_idx, uint8_t odd_choice, uint8_t odd_pos,
                           uint8_t slot) {
            const uint16_t q = PlayOddRowArt(cat, pair_idx, odd_choice, odd_pos);
            uint16_t items[3] = {};
            uint8_t decoded_pos = 0;
            PlayOddRowDecode(q, items, &decoded_pos);
            const uint16_t right = items[decoded_pos];
            uint16_t same[2] = {};
            uint8_t si = 0;
            for (uint8_t k = 0; k < 3; ++k)
                if (k != decoded_pos) same[si++] = items[k];
            odd_out.Add(Round(GameKind::OddOneOut, q, right, same[0], same[1], slot));
        };
        // Front 15: high-contrast cross-domain pairs (Fruits vs Vehicles, Animals vs Wearables).
        for (uint8_t i = 0; i < 15; ++i) {
            const uint8_t cat = i % 4;
            const uint8_t pair_idx = static_cast<uint8_t>((i + i / 4) % 6);
            const uint8_t odd_choice = 1;  // +2 categories away
            const uint8_t odd_pos = static_cast<uint8_t>(i % 3);
            add_odd(cat, pair_idx, odd_choice, odd_pos, static_cast<uint8_t>(i % 3));
        }
        // Back 15: closer everyday domains and varied positions.
        for (uint8_t i = 0; i < 15; ++i) {
            const uint8_t cat = static_cast<uint8_t>((i + 1) % 4);
            const uint8_t pair_idx = static_cast<uint8_t>((i + i / 4 + 2) % 6);
            const uint8_t odd_choice = static_cast<uint8_t>((i % 2 == 0) ? 0 : 2);
            const uint8_t odd_pos = static_cast<uint8_t>((i + 1) % 3);
            add_odd(cat, pair_idx, odd_choice, odd_pos, static_cast<uint8_t>((i + 2) % 3));
        }
    }

    // V10 Game 4: HalfMatch (id 63) - 30 symmetry completion rounds across 10 motifs.
    void BuildHalfMatch() {
        // Front 15: 5 two-card warm-ups + 10 high-contrast three-card rounds.
        for (uint8_t m = 0; m < 5; ++m) {
            const uint8_t d = static_cast<uint8_t>((m + 2) % 10);
            half_match.Add(Round(GameKind::HalfMatch, PlayHalfArt(m, false), PlayHalfArt(m, true),
                                 PlayHalfArt(d, true), 0, static_cast<uint8_t>(m % 2)));
        }
        for (uint8_t m = 0; m < 10; ++m) {
            const uint8_t d1 = static_cast<uint8_t>((m + 2) % 10);
            const uint8_t d2 = static_cast<uint8_t>((m + 5) % 10);
            half_match.Add(Round(GameKind::HalfMatch, PlayHalfArt(m, false), PlayHalfArt(m, true),
                                 PlayHalfArt(d1, true), PlayHalfArt(d2, true),
                                 static_cast<uint8_t>(m % 3)));
        }
        // Back 15: curved-vs-curved and angular-vs-angular close contour discrimination.
        static const uint8_t kSimilar[15][3] = {
            {0, 4, 5}, {4, 0, 7}, {5, 3, 4}, {3, 5, 9}, {7, 4, 9},
            {1, 2, 8}, {2, 6, 8}, {6, 2, 7}, {8, 1, 2}, {9, 3, 7},
            {0, 3, 7}, {1, 5, 8}, {2, 1, 6}, {3, 0, 5}, {4, 5, 9},
        };
        for (uint8_t i = 0; i < 15; ++i) {
            const uint8_t m = kSimilar[i][0];
            half_match.Add(Round(GameKind::HalfMatch, PlayHalfArt(m, false), PlayHalfArt(m, true),
                                 PlayHalfArt(kSimilar[i][1], true),
                                 PlayHalfArt(kSimilar[i][2], true),
                                 static_cast<uint8_t>((i + 1) % 3)));
        }
    }

    // V10 Game 5: SequenceNext (id 64) - 30 temporal & causal 3-step stories.
    void BuildSequenceNext() {
        // Front 15: hidden = 2 ("what comes next?"), 5 two-card + 10 three-card.
        for (uint8_t st = 0; st < 5; ++st) {
            const uint16_t right = PlaySeqStepArt(st, 2);
            const uint16_t wrong = PlaySeqStepArt(static_cast<uint8_t>((st + 3) % 10), 0);
            seq_next.Add(Round(GameKind::SequenceNext, PlaySeqStripArt(st, 2), right, wrong, 0,
                               static_cast<uint8_t>(st % 2)));
        }
        for (uint8_t st = 0; st < 10; ++st) {
            const uint16_t right = PlaySeqStepArt(st, 2);
            const uint16_t d1 = PlaySeqStepArt(static_cast<uint8_t>((st + 1) % 10), 2);
            const uint16_t d2 = PlaySeqStepArt(static_cast<uint8_t>((st + 4) % 10), 0);
            seq_next.Add(Round(GameKind::SequenceNext, PlaySeqStripArt(st, 2), right, d1, d2,
                               static_cast<uint8_t>(st % 3)));
        }
        // Back 15: 10 middle-step ("what happened in between?", hidden = 1) + 5 first-step (hidden = 0).
        for (uint8_t st = 0; st < 10; ++st) {
            const uint16_t right = PlaySeqStepArt(st, 1);
            const uint16_t d1 = PlaySeqStepArt(static_cast<uint8_t>((st + 2) % 10), 1);
            const uint16_t d2 = PlaySeqStepArt(static_cast<uint8_t>((st + 5) % 10), 2);
            seq_next.Add(Round(GameKind::SequenceNext, PlaySeqStripArt(st, 1), right, d1, d2,
                               static_cast<uint8_t>((st + 1) % 3)));
        }
        for (uint8_t st = 0; st < 5; ++st) {
            const uint8_t s = static_cast<uint8_t>(st * 2);
            const uint16_t right = PlaySeqStepArt(s, 0);
            const uint16_t d1 = PlaySeqStepArt(s, 2);  // end state vs beginning state!
            const uint16_t d2 = PlaySeqStepArt(static_cast<uint8_t>((s + 1) % 10), 1);
            seq_next.Add(Round(GameKind::SequenceNext, PlaySeqStripArt(s, 0), right, d1, d2,
                               static_cast<uint8_t>((st + 2) % 3)));
        }
    }

    // V10 Game 6: WhereIsIt (id 65) - 30 spatial relation rounds (above, below, inside, left, right).
    void BuildWhereIsIt() {
        // Front 15: OnTop (0), Under (1), Inside (2) across 5 actors (5 two-card + 10 three-card).
        for (uint8_t a = 0; a < 5; ++a) {
            const uint8_t pos = static_cast<uint8_t>(a % 2);  // OnTop vs Under
            where_is.Add(Round(GameKind::WhereIsIt, PlayWhereCueArt(pos),
                               PlayWhereSceneArt(pos, a), PlayWhereSceneArt(1 - pos, a), 0,
                               static_cast<uint8_t>(a % 2)));
        }
        for (uint8_t pos = 0; pos < 3; ++pos) {
            for (uint8_t k = 0; k < (pos == 2 ? 4 : 3); ++k) {
                const uint8_t actor = static_cast<uint8_t>((pos * 2 + k) % 5);
                const uint8_t d1 = static_cast<uint8_t>((pos + 1) % 3);
                const uint8_t d2 = static_cast<uint8_t>((pos + 2) % 3);
                where_is.Add(Round(GameKind::WhereIsIt, PlayWhereCueArt(pos),
                                   PlayWhereSceneArt(pos, actor), PlayWhereSceneArt(d1, actor),
                                   PlayWhereSceneArt(d2, actor),
                                   static_cast<uint8_t>((pos + k) % 3)));
            }
        }
        // Back 15: full 5-way spatial discrimination including Left (3) vs Right (4).
        static const uint8_t kTriples[15][4] = {
            {3, 4, 0, 0}, {4, 3, 0, 1}, {3, 4, 2, 2}, {4, 3, 2, 3}, {3, 4, 1, 4},
            {4, 3, 1, 0}, {0, 1, 3, 1}, {1, 0, 4, 2}, {2, 0, 3, 3}, {2, 1, 4, 4},
            {3, 2, 4, 1}, {4, 2, 3, 2}, {0, 3, 4, 3}, {1, 3, 4, 4}, {2, 3, 4, 0},
        };
        for (uint8_t i = 0; i < 15; ++i) {
            const uint8_t pos = kTriples[i][0], d1 = kTriples[i][1], d2 = kTriples[i][2],
                          actor = kTriples[i][3];
            where_is.Add(Round(GameKind::WhereIsIt, PlayWhereCueArt(pos),
                               PlayWhereSceneArt(pos, actor), PlayWhereSceneArt(d1, actor),
                               PlayWhereSceneArt(d2, actor), static_cast<uint8_t>((i + 1) % 3)));
        }
    }

    // V10 Game 7: EmotionMatch (id 66) - 30 SEL emotion & situation rounds.
    void BuildEmotionMatch() {
        const uint16_t faces[4] = {U(PlayArt::FaceHappy), U(PlayArt::FaceSad),
                                   U(PlayArt::FaceScared), U(PlayArt::FaceSleepy)};
        struct Sit {
            uint16_t art;
            uint8_t emo;  // 0 happy, 1 sad, 2 scared, 3 sleepy
        };
        const Sit sits[10] = {
            {U(PlayArt::SitGift), 0},      {U(PlayArt::SitIceCream), 0}, {U(PlayArt::Cake), 0},
            {U(PlayArt::SitTowerFall), 1}, {U(PlayArt::SitSpilledCup), 1},
            {U(PlayArt::SitThunder), 2},   {U(PlayArt::SitLoudBoom), 2},
            {U(PlayArt::SitBedMoon), 3},   {U(PlayArt::Moon), 3},        {U(PlayArt::Sleep), 3},
        };
        // Front 15: situation -> emotion face (5 two-card + 10 three-card).
        for (uint8_t i = 0; i < 5; ++i) {
            const Sit& s = sits[i * 2];
            const uint8_t wrong = static_cast<uint8_t>((s.emo + 1) % 4);
            emotion.Add(Round(GameKind::EmotionMatch, s.art, faces[s.emo], faces[wrong], 0,
                              static_cast<uint8_t>(i % 2)));
        }
        for (uint8_t i = 0; i < 10; ++i) {
            const Sit& s = sits[i];
            const uint8_t d1 = static_cast<uint8_t>((s.emo + 1) % 4);
            const uint8_t d2 = static_cast<uint8_t>((s.emo + 2) % 4);
            emotion.Add(Round(GameKind::EmotionMatch, s.art, faces[s.emo], faces[d1], faces[d2],
                              static_cast<uint8_t>(i % 3)));
        }
        // Back 15: 7 subtle 3-face rounds + 8 reverse empathy rounds (face -> matching situation).
        for (uint8_t i = 0; i < 7; ++i) {
            const Sit& s = sits[(i + 3) % 10];
            const uint8_t d1 = static_cast<uint8_t>((s.emo + 1) % 4);
            const uint8_t d2 = static_cast<uint8_t>((s.emo + 3) % 4);
            emotion.Add(Round(GameKind::EmotionMatch, s.art, faces[s.emo], faces[d1], faces[d2],
                              static_cast<uint8_t>((i + 1) % 3)));
        }
        static const uint8_t kRev[8][3] = {
            {0, 3, 5},  // Happy: SitGift vs SitTowerFall vs SitThunder
            {1, 4, 7},  // Happy: SitIceCream vs SitSpilledCup vs SitBedMoon
            {3, 0, 7},  // Sad: SitTowerFall vs SitGift vs SitBedMoon
            {4, 2, 5},  // Sad: SitSpilledCup vs Cake vs SitThunder
            {5, 0, 8},  // Scared: SitThunder vs SitGift vs Moon
            {6, 1, 3},  // Scared: SitLoudBoom vs SitIceCream vs SitTowerFall
            {7, 0, 3},  // Sleepy: SitBedMoon vs SitGift vs SitTowerFall
            {9, 2, 6},  // Sleepy: Sleep vs Cake vs SitLoudBoom
        };
        for (uint8_t i = 0; i < 8; ++i) {
            const Sit& right = sits[kRev[i][0]];
            emotion.Add(Round(GameKind::EmotionMatch, faces[right.emo], right.art,
                              sits[kRev[i][1]].art, sits[kRev[i][2]].art,
                              static_cast<uint8_t>((i + 2) % 3)));
        }
    }

    // V10 Game 8: DailySafety (id 67) - 30 safety & good daily habit choices.
    void BuildDailySafety() {
        struct Rule {
            uint16_t cue;
            uint16_t good;
            uint16_t bad[4];
        };
        const Rule rules[10] = {
            {U(PlayArt::TrafficStop), U(PlayArt::StopStand),
             {U(PlayArt::WalkCross), U(PlayArt::Dance), U(PlayArt::Car), U(PlayArt::Play)}},
            {U(PlayArt::TrafficGo), U(PlayArt::WalkCross),
             {U(PlayArt::StopStand), U(PlayArt::Sleep), U(PlayArt::SitBedMoon), U(PlayArt::NoTouchHand)}},
            {U(PlayArt::HotKettle), U(PlayArt::NoTouchHand),
             {U(PlayArt::DirtyHands), U(PlayArt::Eat), U(PlayArt::Play), U(PlayArt::ToyBoxTidy)}},
            {U(PlayArt::DirtyHands), U(PlayArt::SoapHands),
             {U(PlayArt::Eat), U(PlayArt::Cake), U(PlayArt::SitBedMoon), U(PlayArt::WalkCross)}},
            {U(PlayArt::SitTowerFall), U(PlayArt::ToyBoxTidy),
             {U(PlayArt::SitSpilledCup), U(PlayArt::WalkCross), U(PlayArt::Umbrella), U(PlayArt::NoTouchHand)}},
            {U(PlayArt::Rain), U(PlayArt::Umbrella),
             {U(PlayArt::Sunglasses), U(PlayArt::Tshirt), U(PlayArt::StopStand), U(PlayArt::NoTouchHand)}},
            {U(PlayArt::ThermoHot), U(PlayArt::CupFull),
             {U(PlayArt::Scarf), U(PlayArt::Gloves), U(PlayArt::HotKettle), U(PlayArt::Snow)}},
            {U(PlayArt::Sun), U(PlayArt::Hat),
             {U(PlayArt::Gloves), U(PlayArt::Scarf), U(PlayArt::Snowman), U(PlayArt::SitBedMoon)}},
            {U(PlayArt::SitBedMoon), U(PlayArt::Sleep),
             {U(PlayArt::Dance), U(PlayArt::Play), U(PlayArt::WalkCross), U(PlayArt::SitLoudBoom)}},
            {U(PlayArt::Snow), U(PlayArt::Gloves),
             {U(PlayArt::Tshirt), U(PlayArt::Sunglasses), U(PlayArt::SitIceCream), U(PlayArt::CupEmpty)}},
        };
        // Front 15: 5 two-card + 10 three-card rounds.
        for (uint8_t i = 0; i < 5; ++i) {
            safety.Add(Round(GameKind::DailySafety, rules[i].cue, rules[i].good, rules[i].bad[0], 0,
                             static_cast<uint8_t>(i % 2)));
        }
        for (uint8_t i = 0; i < 10; ++i) {
            safety.Add(Round(GameKind::DailySafety, rules[i].cue, rules[i].good, rules[i].bad[0],
                             rules[i].bad[1], static_cast<uint8_t>(i % 3)));
        }
        // Back 15: harder distractor combinations across all 10 scenarios.
        for (uint8_t i = 0; i < 10; ++i) {
            safety.Add(Round(GameKind::DailySafety, rules[i].cue, rules[i].good, rules[i].bad[2],
                             rules[i].bad[3], static_cast<uint8_t>((i + 1) % 3)));
        }
        for (uint8_t i = 0; i < 5; ++i) {
            safety.Add(Round(GameKind::DailySafety, rules[i].cue, rules[i].good, rules[i].bad[1],
                             rules[i].bad[3], static_cast<uint8_t>((i + 2) % 3)));
        }
    }
};

const Banks& TheBanks() {
    static const Banks banks;
    return banks;
}
}  // namespace

const PlayGameInfo* PlayGames(size_t* count) {
    if (count) *count = kPlayGameCount;
    return kGames;
}

const PlayGameInfo* FindPlayGame(PlayGame game) {
    for (const PlayGameInfo& g : kGames)
        if (g.game == game) return &g;
    return nullptr;
}

bool IsCardGame(PlayGame game) { return game >= PlayGame::Shapes && game <= PlayGame::DailySafety; }

const GameRound* PlayBank(PlayGame game, size_t* count) {
    const Banks& b = TheBanks();
    const Bank* bank = nullptr;
    switch (game) {
        case PlayGame::Shapes: return BuiltinGameBank(GameKind::MatchShape, count);
        case PlayGame::Counting: return BuiltinGameBank(GameKind::Count, count);
        case PlayGame::SpotDiff: bank = &b.spot; break;
        case PlayGame::MamaBaby: bank = &b.mama; break;
        case PlayGame::SizeOrder: bank = &b.order; break;
        case PlayGame::Pattern: bank = &b.pattern; break;
        case PlayGame::Classify: bank = &b.classify; break;
        case PlayGame::Shadow: bank = &b.shadow; break;
        case PlayGame::LeftRight: bank = &b.side; break;
        case PlayGame::Clock: bank = &b.clock; break;
        case PlayGame::Weather: bank = &b.weather; break;
        case PlayGame::AddSub: bank = &b.add_sub; break;
        case PlayGame::CountCompare: bank = &b.compare; break;
        case PlayGame::OddOneOut: bank = &b.odd_out; break;
        case PlayGame::HalfMatch: bank = &b.half_match; break;
        case PlayGame::SequenceNext: bank = &b.seq_next; break;
        case PlayGame::WhereIsIt: bank = &b.where_is; break;
        case PlayGame::EmotionMatch: bank = &b.emotion; break;
        case PlayGame::DailySafety: bank = &b.safety; break;
        default: break;
    }
    if (!bank) {
        if (count) *count = 0;
        return nullptr;
    }
    if (count) *count = bank->count;
    return bank->rounds;
}

StarCardPool SelectPoolForStars(const GameRound* bank, size_t bank_count, uint8_t stars) {
    const uint8_t rounds = CardGameRoundsForStars(stars);
    if (!bank || bank_count == 0) return {nullptr, 0, rounds};
    if (stars == 0 || bank_count <= rounds) return {bank, bank_count, rounds};
    const size_t offset = std::min(bank_count / 2, bank_count - static_cast<size_t>(rounds));
    return {bank + offset, bank_count - offset, rounds};
}

StarCardPool PlayPoolForStars(PlayGame game, uint8_t stars) {
    size_t count = 0;
    const GameRound* bank = PlayBank(game, &count);
    return SelectPoolForStars(bank, count, stars);
}

PlayArt ClockActivity(uint8_t hour24, bool half) {
    (void)half;
    if (hour24 >= 6 && hour24 <= 8) return PlayArt::Eat;      // breakfast
    if (hour24 >= 9 && hour24 <= 11) return PlayArt::Play;
    if (hour24 == 12) return PlayArt::Eat;                    // lunch
    if (hour24 >= 13 && hour24 <= 14) return PlayArt::Sleep;  // nap
    if (hour24 >= 15 && hour24 <= 17) return PlayArt::Play;
    if (hour24 == 18) return PlayArt::Eat;                    // dinner
    if (hour24 == 19) return PlayArt::Bath;
    return PlayArt::Sleep;                                    // evening and night
}

size_t BuildClockPool(bool clock_ok, uint8_t hour24, uint8_t minute, GameRound out[3]) {
    const uint8_t now_hour = clock_ok && hour24 < 24 ? hour24 : 8;
    const bool now_half = clock_ok && minute >= 30;
    out[0] = ClockRound(now_hour, now_half, now_hour);
    // The others are a morning and an evening hour that differ from now.
    const uint8_t a = now_hour == 8 ? 12 : 8, b = now_hour == 20 ? 13 : 20;
    out[1] = ClockRound(a, false, a);
    out[2] = ClockRound(b, false, b);
    return 3;
}

size_t BuildClockPool(bool clock_ok, uint8_t hour24, uint8_t minute, uint8_t stars,
                      GameRound out[4]) {
    if (stars == 0) return BuildClockPool(clock_ok, hour24, minute, out);
    const uint8_t now_hour = clock_ok && hour24 < 24 ? hour24 : 8;
    const bool now_half = clock_ok && minute >= 30;
    out[0] = ClockRound(now_hour, now_half, now_hour);
    const uint8_t a = now_hour == 8 ? 12 : 8, b = now_hour == 20 ? 13 : 20;
    out[1] = ClockRound(a, true, a);
    out[2] = ClockRound(b, true, b);
    if (stars < 3) return 3;
    const uint8_t c = now_hour == 19 ? 15 : 19;
    out[3] = ClockRound(c, true, c);
    return 4;
}

size_t BuildWeatherPool(bool sensor_ok, int temp_c10, GameRound out[3]) {
    const bool hot = sensor_ok && temp_c10 >= kWeatherHotC10;
    const bool cold = sensor_ok && temp_c10 <= kWeatherColdC10;
    if (hot)
        out[0] = Round(GameKind::Weather, U(PlayArt::ThermoHot), U(PlayArt::Tshirt),
                       U(PlayArt::Scarf), U(PlayArt::Gloves), 0);
    else if (cold)
        out[0] = Round(GameKind::Weather, U(PlayArt::ThermoCold), U(PlayArt::Scarf),
                       U(PlayArt::Tshirt), U(PlayArt::Sunglasses), 1);
    else
        out[0] = Round(GameKind::Weather, U(PlayArt::Rain), U(PlayArt::Umbrella),
                       U(PlayArt::Gloves), U(PlayArt::Sunglasses), 2);
    out[1] = Round(GameKind::Weather, U(PlayArt::Sun), U(PlayArt::Tshirt), U(PlayArt::Scarf),
                   U(PlayArt::Umbrella), 1);
    out[2] = Round(GameKind::Weather, U(PlayArt::Snow), U(PlayArt::Scarf),
                   U(PlayArt::Sunglasses), U(PlayArt::Tshirt), 0);
    return 3;
}

size_t BuildWeatherPool(bool sensor_ok, int temp_c10, uint8_t stars, GameRound out[4]) {
    BuildWeatherPool(sensor_ok, temp_c10, out);
    if (stars == 0) return 3;
    const bool hot = sensor_ok && temp_c10 >= kWeatherHotC10;
    const bool cold = sensor_ok && temp_c10 <= kWeatherColdC10;
    out[1] = Round(GameKind::Weather, hot ? U(PlayArt::Sun) : U(PlayArt::ThermoHot),
                   U(PlayArt::Sunglasses), U(PlayArt::Scarf), U(PlayArt::Umbrella), 2);
    out[2] = Round(GameKind::Weather, cold ? U(PlayArt::Snow) : U(PlayArt::ThermoCold),
                   U(PlayArt::Gloves), U(PlayArt::Tshirt), U(PlayArt::Sunglasses), 1);
    if (stars < 3) return 3;
    out[3] = (hot || cold)
                 ? Round(GameKind::Weather, U(PlayArt::Rain), U(PlayArt::Umbrella),
                         U(PlayArt::Gloves), U(PlayArt::Sunglasses), 0)
                 : Round(GameKind::Weather, U(PlayArt::Sun), U(PlayArt::Tshirt),
                         U(PlayArt::Scarf), U(PlayArt::Gloves), 0);
    return 4;
}

const char* PlayGamePromptText(PlayGame game) {
    switch (game) {
        case PlayGame::Memory4:
        case PlayGame::Memory6: return "找一找，哪两张是一样的？";
        case PlayGame::Maze: return "把团团歪一歪，帮团团找到胡萝卜吧。";
        case PlayGame::Dice: return "摇一摇骰子，数一数有几个点。";
        case PlayGame::Tree: return "摇一摇小树，数一数掉下几个果子。";
        case PlayGame::Statue: return "先动一动，听到“木头人”，就一动也不动。";
        case PlayGame::DayNight: return "天黑啦，把团团扣下来睡觉；天亮啦，再翻回来。";
        case PlayGame::Shapes: return "找一找，哪个和它一样？";
        case PlayGame::Counting: return "数一数，有几个？";
        case PlayGame::SpotDiff: return "两排图里，有一个不一样，是第几个？";
        case PlayGame::MamaBaby: return "哪一个是它的宝宝？";
        case PlayGame::SizeOrder: return "大、中、小排好队，缺的是哪一个？";
        case PlayGame::Pattern: return "接下来是哪一个？";
        case PlayGame::Classify: return "看上面的小图，找出符合它的那一个。";
        case PlayGame::Shadow: return "哪一个是它的影子？";
        case PlayGame::LeftRight: return "箭头指向哪一边，就选哪一边。";
        case PlayGame::Clock: return "现在是这个时间，我们该做什么？";
        case PlayGame::Weather: return "今天天气这样，团团该穿什么？";
        case PlayGame::AddSub: return "看盘子里的变化，数一数现在有几个？";
        case PlayGame::CountCompare: return "比一比篮子里的东西，找出符合提示的一篮。";
        case PlayGame::OddOneOut: return "看一看这三样东西，哪一个和大家不一样？";
        case PlayGame::HalfMatch: return "看左边的半张图，找出能拼成完整的另一半。";
        case PlayGame::SequenceNext: return "按事情先后的顺序，找出问号处是哪一张。";
        case PlayGame::WhereIsIt: return "看小圆点在哪里，找出在同样位置的东西。";
        case PlayGame::EmotionMatch: return "想一想发生了什么事，找出对应的心情吧。";
        case PlayGame::DailySafety: return "遇到这样的情况，怎么做才安全又有好习惯？";
        case PlayGame::None: break;
    }
    return "";
}

}  // namespace kid_app
