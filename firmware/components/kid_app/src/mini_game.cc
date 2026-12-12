#include "kid_app/mini_game.h"

#include "kid_app/game_rules.h"
#include "kid_app/memory_store.h"
#include "kid_app/selftest_clock.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <new>
#ifdef ESP_PLATFORM
#include "esp_heap_caps.h"
#endif

namespace kid_app {
namespace {
constexpr uint16_t A(GameArt art) { return static_cast<uint16_t>(art); }

GameRound Builtin(GameKind kind, GameArt question, GameArt a, GameArt b, GameArt c,
                  uint8_t correct) {
    GameRound r{};
    r.kind = kind;
    r.option_count = c == GameArt::None ? 2 : 3;
    r.correct = correct;
    r.question_art = A(question);
    r.option_art = {A(a), A(b), A(c)};
    r.prompt_clip = kGameTonePrompt;
    for (uint8_t i = 0; i < r.option_count; ++i) r.option_clip[i] = GameArtTone(r.option_art[i]);
    return r;
}

// Wordless rounds: the question card shows what to look for, the answer
// cards show the same thing among others. The option order is shuffled
// per session, so the position in this table does not matter.
const GameRound kBuiltin[] = {
    Builtin(GameKind::MatchShape, GameArt::Circle, GameArt::Circle, GameArt::Square,
            GameArt::Triangle, 0),
    Builtin(GameKind::MatchShape, GameArt::Star, GameArt::Heart, GameArt::Star, GameArt::None, 1),
    Builtin(GameKind::MatchShape, GameArt::Triangle, GameArt::Square, GameArt::Circle,
            GameArt::Triangle, 2),
    Builtin(GameKind::MatchShape, GameArt::Heart, GameArt::Heart, GameArt::Star, GameArt::Circle,
            0),
    Builtin(GameKind::Count, GameArt::Blocks2, GameArt::Dots1, GameArt::Dots2, GameArt::Dots3, 1),
    Builtin(GameKind::Count, GameArt::Blocks3, GameArt::Dots3, GameArt::Dots1, GameArt::None, 0),
    Builtin(GameKind::Count, GameArt::Blocks1, GameArt::Dots2, GameArt::Dots1, GameArt::Dots4, 1),
    Builtin(GameKind::Count, GameArt::Blocks4, GameArt::Dots2, GameArt::Dots5, GameArt::Dots4, 2),
};

// Full banks (V8): the classic 8 above come first in each bank; the rest are
// every other distinct question, written out so a reviewer can read them.
constexpr GameArt kShapes[5] = {GameArt::Circle, GameArt::Square, GameArt::Triangle,
                                GameArt::Star, GameArt::Heart};

struct Banks {
    static constexpr size_t kCap = 48;
    GameRound shape[kCap];
    size_t shape_count = 0;
    GameRound count[kCap];
    size_t count_count = 0;

    static uint16_t DotArtFor(int n) {
        if (n <= 5) return static_cast<uint16_t>(static_cast<int>(GameArt::Dots1) + n - 1);
        switch (n) {
            case 6: return static_cast<uint16_t>(PlayArt::Dots6);
            case 7: return static_cast<uint16_t>(PlayArt::Dots7);
            case 8: return static_cast<uint16_t>(PlayArt::Dots8);
            case 9: return static_cast<uint16_t>(PlayArt::Dots9);
            default: return static_cast<uint16_t>(PlayArt::Dots10);
        }
    }
    static uint16_t BlockArtFor(int n) {
        if (n <= 5) return static_cast<uint16_t>(static_cast<int>(GameArt::Blocks1) + n - 1);
        switch (n) {
            case 6: return static_cast<uint16_t>(PlayArt::Blocks6);
            case 7: return static_cast<uint16_t>(PlayArt::Blocks7);
            case 8: return static_cast<uint16_t>(PlayArt::Blocks8);
            case 9: return static_cast<uint16_t>(PlayArt::Blocks9);
            default: return static_cast<uint16_t>(PlayArt::Blocks10);
        }
    }

    static GameRound RawRound(GameKind kind, uint16_t q, uint16_t a0, uint16_t a1, uint16_t a2,
                              uint8_t correct) {
        GameRound r{};
        r.kind = kind;
        r.option_count = a2 == 0 ? 2 : 3;
        r.correct = correct;
        r.question_art = q;
        r.option_art = {a0, a1, a2};
        r.prompt_clip = kGameTonePrompt;
        for (uint8_t i = 0; i < r.option_count; ++i) r.option_clip[i] = GameArtTone(r.option_art[i]);
        return r;
    }

    static bool HasDup(const GameRound* arr, size_t n, const GameRound& r) {
        for (size_t k = 0; k < n; ++k) {
            if (arr[k].question_art == r.question_art &&
                arr[k].option_art[0] == r.option_art[0] &&
                arr[k].option_art[1] == r.option_art[1] &&
                arr[k].option_art[2] == r.option_art[2])
                return true;
        }
        return false;
    }

    Banks() {
        for (size_t i = 0; i < 4; ++i) shape[shape_count++] = kBuiltin[i];
        // Front 24: the classic 5 geometric shapes against pairs of the others.
        for (int q = 0; q < 5 && shape_count < 24; ++q) {
            for (int a = 0; a < 5 && shape_count < 24; ++a) {
                for (int b = a + 1; b < 5 && shape_count < 24; ++b) {
                    if (a == q || b == q) continue;
                    const GameArt order[3][3] = {{kShapes[q], kShapes[a], kShapes[b]},
                                                 {kShapes[a], kShapes[q], kShapes[b]},
                                                 {kShapes[a], kShapes[b], kShapes[q]}};
                    const int slot = static_cast<int>(shape_count % 3);
                    GameRound r = Builtin(GameKind::MatchShape, kShapes[q], order[slot][0],
                                          order[slot][1], order[slot][2],
                                          static_cast<uint8_t>(slot));
                    if (!HasDup(shape, shape_count, r)) shape[shape_count++] = r;
                }
            }
        }
        // V10 expansion (+12 harder rounds -> 36): animal silhouettes + dual shape-and-size match.
        constexpr GameArt kAnimals[4] = {GameArt::Cat, GameArt::Dog, GameArt::Bird, GameArt::Fish};
        for (int q = 0; q < 4 && shape_count < 30; ++q) {
            for (int k = 0; k < 2 && shape_count < 30; ++k) {
                const GameArt d1 = kAnimals[(q + 1 + k) % 4];
                const GameArt d2 = kAnimals[(q + 2 + k) % 4];
                if (d1 == kAnimals[q] || d2 == kAnimals[q] || d1 == d2) continue;
                const GameArt order[3][3] = {{kAnimals[q], d1, d2},
                                             {d1, kAnimals[q], d2},
                                             {d1, d2, kAnimals[q]}};
                const int slot = static_cast<int>(shape_count % 3);
                GameRound r = Builtin(GameKind::MatchShape, kAnimals[q], order[slot][0],
                                      order[slot][1], order[slot][2], static_cast<uint8_t>(slot));
                if (!HasDup(shape, shape_count, r)) shape[shape_count++] = r;
            }
        }
        for (uint8_t sh = 0; sh < 5 && shape_count < 40; ++sh) {
            for (uint8_t sz = 0; sz < 3 && shape_count < 40; ++sz) {
                const uint16_t want = PlaySizedArt(sh, sz);
                const uint16_t same_shape_diff_size = PlaySizedArt(sh, static_cast<uint8_t>((sz + 1) % 3));
                const uint16_t diff_shape_same_size = PlaySizedArt(static_cast<uint8_t>((sh + 1) % 5), sz);
                const uint16_t order[3][3] = {{want, same_shape_diff_size, diff_shape_same_size},
                                              {same_shape_diff_size, want, diff_shape_same_size},
                                              {same_shape_diff_size, diff_shape_same_size, want}};
                const uint8_t slot = static_cast<uint8_t>(shape_count % 3);
                GameRound r = RawRound(GameKind::MatchShape, want, order[slot][0], order[slot][1],
                                       order[slot][2], slot);
                if (!HasDup(shape, shape_count, r)) shape[shape_count++] = r;
            }
        }

        for (size_t i = 4; i < 8; ++i) count[count_count++] = kBuiltin[i];
        // Front 16 (L1-L2): N blocks asked against two other dot counts (1..5).
        const GameArt dots[6] = {GameArt::None, GameArt::Dots1, GameArt::Dots2,
                                 GameArt::Dots3, GameArt::Dots4, GameArt::Dots5};
        const GameArt blocks[6] = {GameArt::None,    GameArt::Blocks1, GameArt::Blocks2,
                                   GameArt::Blocks3, GameArt::Blocks4, GameArt::Blocks5};
        for (int n = 1; n <= 5 && count_count < 16; ++n) {
            for (int a = 1; a <= 5 && count_count < 16; ++a) {
                for (int b = a + 1; b <= 5 && count_count < 16; ++b) {
                    if (a == n || b == n) continue;
                    const int slot = static_cast<int>(count_count % 3);
                    const GameArt order[3][3] = {{dots[n], dots[a], dots[b]},
                                                 {dots[a], dots[n], dots[b]},
                                                 {dots[a], dots[b], dots[n]}};
                    GameRound r = Builtin(GameKind::Count, blocks[n], order[slot][0],
                                          order[slot][1], order[slot][2],
                                          static_cast<uint8_t>(slot));
                    if (!HasDup(count, count_count, r)) count[count_count++] = r;
                }
            }
        }
        // L3 (16..23): reverse representation 1..5 (Dots -> Blocks).
        for (int n = 1; n <= 5 && count_count < 24; ++n) {
            for (int a = 1; a <= 5 && count_count < 24; ++a) {
                for (int b = a + 1; b <= 5 && count_count < 24; ++b) {
                    if (a == n || b == n) continue;
                    const int slot = static_cast<int>(count_count % 3);
                    const GameArt order[3][3] = {{blocks[n], blocks[a], blocks[b]},
                                                 {blocks[a], blocks[n], blocks[b]},
                                                 {blocks[a], blocks[b], blocks[n]}};
                    GameRound r = Builtin(GameKind::Count, dots[n], order[slot][0], order[slot][1],
                                          order[slot][2], static_cast<uint8_t>(slot));
                    if (!HasDup(count, count_count, r)) count[count_count++] = r;
                }
            }
        }
        // V21 L4 (24..31): 6..10 blocks -> dots (expanded 10-frame number sense!).
        static const uint8_t kExt610[8][3] = {
            {6, 4, 8}, {7, 5, 9}, {8, 6, 10}, {9, 7, 6},
            {10, 8, 7}, {6, 7, 9}, {8, 7, 9}, {10, 9, 6},
        };
        for (size_t i = 0; i < 8 && count_count < 32; ++i) {
            const uint16_t right = DotArtFor(kExt610[i][0]);
            const uint16_t d1 = DotArtFor(kExt610[i][1]);
            const uint16_t d2 = DotArtFor(kExt610[i][2]);
            const uint8_t slot = static_cast<uint8_t>(i % 3);
            const uint16_t o[3][3] = {{right, d1, d2}, {d1, right, d2}, {d1, d2, right}};
            count[count_count++] = RawRound(GameKind::Count, BlockArtFor(kExt610[i][0]),
                                            o[slot][0], o[slot][1], o[slot][2], slot);
        }
        // V21 L5 (32..39): 6..10 reverse (dots -> blocks).
        static const uint8_t kExtRev[8][3] = {
            {6, 5, 8}, {7, 6, 9}, {8, 7, 10}, {9, 8, 6},
            {10, 8, 9}, {7, 5, 8}, {9, 7, 10}, {6, 7, 8},
        };
        for (size_t i = 0; i < 8 && count_count < 40; ++i) {
            const uint16_t right = BlockArtFor(kExtRev[i][0]);
            const uint16_t d1 = BlockArtFor(kExtRev[i][1]);
            const uint16_t d2 = BlockArtFor(kExtRev[i][2]);
            const uint8_t slot = static_cast<uint8_t>((i + 1) % 3);
            const uint16_t o[3][3] = {{right, d1, d2}, {d1, right, d2}, {d1, d2, right}};
            count[count_count++] = RawRound(GameKind::Count, DotArtFor(kExtRev[i][0]),
                                            o[slot][0], o[slot][1], o[slot][2], slot);
        }
        // V21 L6 (40..47): 1..10 close-neighbor precision counting challenge (mixed direction).
        static const uint8_t kClose[8][4] = {
            {5, 4, 6, 0}, {6, 5, 7, 1}, {7, 6, 8, 0}, {8, 7, 9, 1},
            {9, 8, 10, 0}, {10, 8, 9, 1}, {7, 8, 9, 0}, {9, 7, 8, 1},
        };
        for (size_t i = 0; i < 8 && count_count < kCap; ++i) {
            const bool rev = kClose[i][3] != 0;
            const uint16_t q = rev ? DotArtFor(kClose[i][0]) : BlockArtFor(kClose[i][0]);
            const uint16_t right = rev ? BlockArtFor(kClose[i][0]) : DotArtFor(kClose[i][0]);
            const uint16_t d1 = rev ? BlockArtFor(kClose[i][1]) : DotArtFor(kClose[i][1]);
            const uint16_t d2 = rev ? BlockArtFor(kClose[i][2]) : DotArtFor(kClose[i][2]);
            const uint8_t slot = static_cast<uint8_t>((i + 2) % 3);
            const uint16_t o[3][3] = {{right, d1, d2}, {d1, right, d2}, {d1, d2, right}};
            count[count_count++] = RawRound(GameKind::Count, q, o[slot][0], o[slot][1], o[slot][2],
                                            slot);
        }
    }
};

const Banks& TheBanks() {
#ifdef ESP_PLATFORM
    // Keep the ~1.9 KiB built-in shape/count banks in 8 MB PSRAM instead of internal DIRAM .bss.
    static const Banks* const banks = []() -> const Banks* {
        void* mem = heap_caps_malloc(sizeof(Banks), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!mem) mem = std::malloc(sizeof(Banks));
        return mem ? new (mem) Banks() : nullptr;
    }();
    return *banks;
#else
    static const Banks banks;
    return banks;
#endif
}

// ---- Built-in tones ----
struct Note {
    uint16_t hz;
    uint16_t ms;
};
struct Motif {
    const Note* notes;
    size_t count;
};
template <size_t N>
constexpr Motif M(const Note (&notes)[N]) {
    return {notes, N};
}

constexpr Note kRight[] = {{523, 90}, {659, 90}, {784, 90}, {1047, 220}};
constexpr Note kTryAgain[] = {{587, 160}, {523, 160}, {587, 220}};
constexpr Note kReveal[] = {{659, 140}, {784, 140}, {659, 240}};
constexpr Note kBye[] = {{784, 120}, {659, 120}, {523, 260}};
constexpr Note kPrompt[] = {{659, 120}, {880, 220}};
// Counting cards say their number as that many beeps.
constexpr Note kBeeps[] = {{880, 110}, {880, 110}, {880, 110}, {880, 110}, {880, 110}, {880, 110}};
constexpr Note kCircle[] = {{523, 300}};
constexpr Note kSquare[] = {{392, 140}, {392, 140}};
constexpr Note kTriangle[] = {{659, 100}, {784, 100}, {988, 140}};
constexpr Note kStar[] = {{1175, 80}, {1319, 80}, {1568, 160}};
constexpr Note kHeart[] = {{659, 160}, {587, 220}};
constexpr Note kBallBig[] = {{262, 400}};
constexpr Note kBallSmall[] = {{1047, 120}};
constexpr Note kCat[] = {{784, 120}, {659, 200}};
constexpr Note kDog[] = {{392, 90}, {392, 140}};
constexpr Note kBird[] = {{1568, 70}, {1760, 70}, {1568, 70}};
constexpr Note kFish[] = {{440, 90}, {523, 90}, {440, 160}};
constexpr Note kListen[] = {{523, 120}, {659, 120}};

// V8 pictures have no hand-made melody: two notes derived from the picture id
// (deterministic, distinct enough to tell cards apart by ear, no speech).
bool GenericMotif(uint16_t art, Motif* out, Note* scratch) {
    if (!PlayArtValid(art) && !CourseClueArtValid(art) && !CourseOptionArtValid(art) &&
        !(art >= 701 && art <= 719) && !(art >= 260 && art <= 265))
        return false;
    scratch[0] = {static_cast<uint16_t>(330 + (art * 37u) % 660), 110};
    scratch[1] = {static_cast<uint16_t>(330 + (art * 91u + 211u) % 660), 160};
    *out = {scratch, 2};
    return true;
}

bool MotifFor(uint16_t clip, Motif* out, Note* scratch) {
    switch (clip) {
        case kGameClipRight: *out = M(kRight); return true;
        case kGameClipTryAgain: *out = M(kTryAgain); return true;
        case kGameClipReveal: *out = M(kReveal); return true;
        case kGameClipBye: *out = M(kBye); return true;
        case kGameClipCompleted: *out = M(kBye); return true;
        case kGameTonePrompt: *out = M(kPrompt); return true;
        default: break;
    }
    if (clip <= kGameToneBase) return false;
    const uint16_t art = static_cast<uint16_t>(clip - kGameToneBase);
    if (art >= A(GameArt::Dots1) && art <= A(GameArt::Dots5)) {
        *out = {kBeeps, static_cast<size_t>(art - A(GameArt::Dots1) + 1)};
        return true;
    }
    if (art >= A(GameArt::Blocks1) && art <= A(GameArt::Blocks5)) {
        *out = {kBeeps, static_cast<size_t>(art - A(GameArt::Blocks1) + 1)};
        return true;
    }
    switch (static_cast<GameArt>(art)) {
        case GameArt::Circle: *out = M(kCircle); return true;
        case GameArt::Square: *out = M(kSquare); return true;
        case GameArt::Triangle: *out = M(kTriangle); return true;
        case GameArt::Star: *out = M(kStar); return true;
        case GameArt::Heart: *out = M(kHeart); return true;
        case GameArt::BallBig: *out = M(kBallBig); return true;
        case GameArt::BallSmall: *out = M(kBallSmall); return true;
        case GameArt::Cat: *out = M(kCat); return true;
        case GameArt::Dog: *out = M(kDog); return true;
        case GameArt::Bird: *out = M(kBird); return true;
        case GameArt::Fish: *out = M(kFish); return true;
        case GameArt::Listen: *out = M(kListen); return true;
        default: break;
    }
    if (art == static_cast<uint16_t>(PlayArt::Dots6) ||
        art == static_cast<uint16_t>(PlayArt::Dots7) ||
        art == static_cast<uint16_t>(PlayArt::Dots8) ||
        art == static_cast<uint16_t>(PlayArt::Dots9) ||
        art == static_cast<uint16_t>(PlayArt::Dots10)) {
        *out = {kBeeps, 6};
        return true;
    }
    return GenericMotif(art, out, scratch);
}

constexpr size_t kRate = 24000;
constexpr size_t kGapSamples = kRate * 40 / 1000;  // between notes
constexpr float kPi = 3.14159265f;

size_t NoteSamples(const Note& note) { return kRate * note.ms / 1000; }

int16_t ToneSample(const Note& note, size_t i) {
    const size_t n = NoteSamples(note);
    const float t = static_cast<float>(i) / kRate;
    // 8 ms attack, 40 ms release: no clicks at note edges.
    const float env = std::min({1.0f, static_cast<float>(i) / (0.008f * kRate),
                                static_cast<float>(n - i) / (0.040f * kRate)});
    const float w = 2.0f * kPi * note.hz * t;
    const float s = std::sin(w) + 0.25f * std::sin(2.0f * w);
    return static_cast<int16_t>(0.2f * 32767.0f * env * s / 1.25f);
}
}  // namespace

const char* GameKindName(GameKind kind) {
    switch (kind) {
        case GameKind::MatchShape: return "match_shape";
        case GameKind::Count: return "count";
        case GameKind::AnimalSound: return "animal_sound";
        case GameKind::BigSmall: return "big_small";
        case GameKind::EnglishWord: return "english_word";
        case GameKind::SpotDiff: return "spot_diff";
        case GameKind::MamaBaby: return "mama_baby";
        case GameKind::SizeOrder: return "size_order";
        case GameKind::Pattern: return "pattern";
        case GameKind::Classify: return "classify";
        case GameKind::Shadow: return "shadow";
        case GameKind::LeftRight: return "left_right";
        case GameKind::Clock: return "clock";
        case GameKind::Weather: return "weather";
        case GameKind::AddSub: return "add_sub";
        case GameKind::CountCompare: return "count_compare";
        case GameKind::OddOneOut: return "odd_one_out";
        case GameKind::HalfMatch: return "half_match";
        case GameKind::SequenceNext: return "sequence_next";
        case GameKind::WhereIsIt: return "where_is_it";
        case GameKind::EmotionMatch: return "emotion_match";
        case GameKind::DailySafety: return "daily_safety";
    }
    return "unknown";
}

const char* GameEndName(GameEnd end) {
    switch (end) {
        case GameEnd::None: return "none";
        case GameEnd::Completed: return "completed";
        case GameEnd::Home: return "home";
        case GameEnd::Idle: return "idle";
        case GameEnd::Interrupted: return "interrupted";
    }
    return "unknown";
}

bool CountExtArtValid(uint16_t id) {
    return id == static_cast<uint16_t>(PlayArt::Dots6) ||
           id == static_cast<uint16_t>(PlayArt::Dots7) ||
           id == static_cast<uint16_t>(PlayArt::Dots8) ||
           id == static_cast<uint16_t>(PlayArt::Dots9) ||
           id == static_cast<uint16_t>(PlayArt::Dots10) ||
           id == static_cast<uint16_t>(PlayArt::Blocks6) ||
           id == static_cast<uint16_t>(PlayArt::Blocks7) ||
           id == static_cast<uint16_t>(PlayArt::Blocks8) ||
           id == static_cast<uint16_t>(PlayArt::Blocks9) ||
           id == static_cast<uint16_t>(PlayArt::Blocks10);
}

bool GameRoundValid(const GameRound& r) {
    const uint8_t kind = static_cast<uint8_t>(r.kind);
    const bool v8 = kind > 5;  // built-in learning rounds may use PlayArt too
    const bool count_ext = r.kind == GameKind::Count;
    if (!GameKindBuiltinValid(kind) || r.option_count < 2 || r.option_count > 3 ||
        r.correct >= r.option_count || r.prompt_clip == 0 ||
        (r.question_art != 0 && !GameArtIsQuestion(r.question_art) &&
         !(v8 && PlayArtValid(r.question_art)) && !(count_ext && CountExtArtValid(r.question_art))))
        return false;
    for (uint8_t i = 0; i < 3; ++i) {
        if (i >= r.option_count) {
            if (r.option_art[i] != 0 || r.option_clip[i] != 0) return false;
            continue;
        }
        if ((!GameArtIsOption(r.option_art[i]) && !(v8 && PlayArtValid(r.option_art[i])) &&
             !(count_ext && CountExtArtValid(r.option_art[i]))) ||
            r.option_clip[i] == 0)
            return false;
        for (uint8_t j = 0; j < i; ++j)
            if (r.option_art[j] == r.option_art[i]) return false;
    }
    return true;
}

size_t BuiltinGameRoundCount() { return sizeof(kBuiltin) / sizeof(kBuiltin[0]); }

const GameRound* BuiltinGameRounds() { return kBuiltin; }

const GameRound* BuiltinGameBank(GameKind kind, size_t* count) {
    const Banks& b = TheBanks();
    if (kind == GameKind::MatchShape) {
        if (count) *count = b.shape_count;
        return b.shape;
    }
    if (kind == GameKind::Count) {
        if (count) *count = b.count_count;
        return b.count;
    }
    if (count) *count = 0;
    return nullptr;
}

const GameRound& BuiltinGameRound(size_t index) {
    return kBuiltin[index < BuiltinGameRoundCount() ? index : 0];
}

size_t GameToneSamples(uint16_t clip) {
    Motif m{};
    Note scratch[2];
    if (!MotifFor(clip, &m, scratch)) return 0;
    size_t total = 0;
    for (size_t i = 0; i < m.count; ++i) total += NoteSamples(m.notes[i]) + kGapSamples;
    return total;
}

size_t RenderGameTone(uint16_t clip, size_t offset, int16_t* out, size_t max) {
    Motif m{};
    Note scratch[2];
    const size_t total = GameToneSamples(clip);
    if (!MotifFor(clip, &m, scratch) || !out || offset >= total) return 0;
    const size_t n = std::min(max, total - offset);
    for (size_t k = 0; k < n; ++k) {
        size_t pos = offset + k;
        int16_t value = 0;
        for (size_t j = 0; j < m.count; ++j) {
            const size_t len = NoteSamples(m.notes[j]);
            if (pos < len) {
                value = ToneSample(m.notes[j], pos);
                break;
            }
            pos -= len;
            if (pos < kGapSamples) break;  // silence between notes
            pos -= kGapSamples;
        }
        out[k] = value;
    }
    return n;
}

// ---- GameSession ----

uint32_t GameSession::Next() {
    // xorshift32: tiny, deterministic, never 0 from a non-zero state.
    rng_ ^= rng_ << 13;
    rng_ ^= rng_ >> 17;
    rng_ ^= rng_ << 5;
    return rng_;
}

bool GameSession::Start(const GameRound* pool, size_t pool_size, uint16_t game_id,
                        uint32_t seed, uint8_t rounds, uint32_t now_ms, GameOutput* out) {
    return StartLesson(pool, pool_size, game_id, seed, rounds, false, now_ms, out);
}

bool GameSession::StartLesson(const GameRound* pool, size_t pool_size, uint16_t game_id,
                              uint32_t seed, uint8_t rounds, bool gentle_retry, uint32_t now_ms,
                              GameOutput* out) {
    if (!pool || pool_size == 0 || pool_size > kMaxPool || game_id == 0 || !out) return false;
    for (size_t i = 0; i < pool_size; ++i)
        if (!GameRoundValid(pool[i])) return false;
    *out = {};
    pool_ = pool;
    rng_ = seed ? seed : 0x9E3779B9u;
    const uint8_t count = static_cast<uint8_t>(
        std::min<size_t>(std::max<uint8_t>(1, std::min(rounds, kMaxRounds)), pool_size));
    // Partial Fisher-Yates: `count` distinct rounds in a seed-given order.
    std::array<uint8_t, kMaxPool> index{};
    for (size_t i = 0; i < pool_size; ++i) index[i] = static_cast<uint8_t>(i);
    for (uint8_t i = 0; i < count; ++i) {
        const size_t j = i + Next() % (pool_size - i);
        std::swap(index[i], index[j]);
        order_[i] = index[i];
    }
    result_ = {};
    result_.game_id = game_id;
    result_.rounds = count;
    gentle_retry_ = gentle_retry;
    main_rounds_ = count;
    first_try_correct_ = 0;
    retry_added_ = 0;
    rule_clip_ = GameRuleClip(game_id);
    BeginRound(now_ms, out);
    // V9 1E: the game opens with its spoken rule instead of the two-note
    // prompt (the later rounds keep the tone).
    if (rule_clip_) out->clip = rule_clip_;
    return true;
}

void GameSession::BeginRound(uint32_t now_ms, GameOutput* out) {
    const GameRound& source = pool_[order_[result_.played]];
    current_ = source;
    // Shuffle the answer cards so the right one is not always in one place.
    std::array<uint8_t, 3> perm = {0, 1, 2};
    for (uint8_t i = source.option_count; i > 1; --i)
        std::swap(perm[i - 1], perm[Next() % i]);
    for (uint8_t i = 0; i < source.option_count; ++i) {
        current_.option_art[i] = source.option_art[perm[i]];
        current_.option_clip[i] = source.option_clip[perm[i]];
        if (perm[i] == source.correct) current_.correct = i;
    }
    phase_ = Phase::Asking;
    feedback_ = GameFeedback::None;
    choice_.Reset(current_.option_count);
    tries_ = 0;
    repeated_ = false;
    last_input_ms_ = now_ms;
    out->redraw = true;
    out->clip = current_.prompt_clip;
}

void GameSession::Finish(GameEnd end, GameOutput* out) {
    phase_ = Phase::Done;
    result_.end = end;
    out->finished = true;
    out->clip = kGameClipBye;
}

void GameSession::Interrupt() {
    if (!Active()) return;
    phase_ = Phase::Done;
    result_.end = GameEnd::Interrupted;
}

GameOutput GameSession::Input(GameInput input, uint32_t now_ms) {
    GameOutput out{};
    if (!Active()) return out;
    last_input_ms_ = now_ms;
    if (input == GameInput::Long) {
        Finish(GameEnd::Home, &out);
        return out;
    }
    // TuanTuan is reacting: nothing to answer (and nothing to win).
    if (phase_ != Phase::Asking) return out;
    if (input == GameInput::Up || input == GameInput::Down) {
        if (!choice_.Move(input == GameInput::Up ? -1 : 1)) return out;
        feedback_ = GameFeedback::None;
        out.redraw = true;
        out.clip = current_.option_clip[choice_.Index()];
        return out;
    }
    out.redraw = true;
    if (choice_.Index() == current_.correct) {
        ++result_.correct;
        if (result_.played < main_rounds_ && tries_ == 0) ++first_try_correct_;
        phase_ = Phase::Right;
        feedback_ = GameFeedback::Right;
        phase_until_ms_ = now_ms + kRightMs;
        out.right = true;
        out.clip = kGameClipRight;
    } else if (++tries_ >= kMaxTries) {
        if (gentle_retry_ && result_.played < main_rounds_ &&
            retry_added_ < kMaxGentleRetries && result_.rounds < kMaxRounds) {
            order_[result_.rounds++] = order_[result_.played];
            ++retry_added_;
        }
        phase_ = Phase::Reveal;
        feedback_ = GameFeedback::Reveal;
        choice_.Reset(current_.option_count, current_.correct);
        phase_until_ms_ = now_ms + kRevealMs;
        out.clip = kGameClipReveal;
    } else {
        if (gentle_retry_ && result_.played < main_rounds_ && tries_ == 1 &&
            retry_added_ < kMaxGentleRetries && result_.rounds < kMaxRounds) {
            // Queue once for gentle end-of-lesson reinforcement if it took a retry.
            bool already_queued = false;
            for (uint8_t k = main_rounds_; k < result_.rounds; ++k) {
                if (order_[k] == order_[result_.played]) {
                    already_queued = true;
                    break;
                }
            }
            if (!already_queued) {
                order_[result_.rounds++] = order_[result_.played];
                ++retry_added_;
            }
        }
        feedback_ = GameFeedback::TryAgain;
        out.clip = kGameClipTryAgain;
    }
    return out;
}

GameOutput GameSession::Tick(uint32_t now_ms) {
    GameOutput out{};
    if (phase_ == Phase::Asking) {
        if (Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kIdleExitMs))) {
            Finish(GameEnd::Idle, &out);
        } else if (!repeated_ &&
                   Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kRepeatPromptMs))) {
            repeated_ = true;  // say the question once more, then wait
            out.clip = rule_clip_ ? rule_clip_ : current_.prompt_clip;
        }
        return out;
    }
    if ((phase_ == Phase::Right || phase_ == Phase::Reveal) && Reached(now_ms, phase_until_ms_)) {
        ++result_.played;
        if (result_.played >= result_.rounds) Finish(GameEnd::Completed, &out);
        else BeginRound(now_ms, &out);
    }
    return out;
}

GameView GameSession::View() const {
    GameView v{};
    if (phase_ == Phase::Idle) return v;
    v.rounds = result_.rounds;
    v.round = static_cast<uint8_t>(std::min<int>(result_.played + 1, result_.rounds));
    v.option_count = current_.option_count;
    v.highlight = choice_.Index();
    v.feedback = feedback_;
    v.question_art = current_.question_art;
    v.options = current_.option_art;
    return v;
}

bool GameCompletedMemoryEvent(const GameResult& result, uint64_t event_id, uint32_t day,
                              MemoryEvent* out) {
    if (!out || !event_id || result.game_id == 0 || result.end != GameEnd::Completed ||
        result.correct == 0)
        return false;
    MemoryEvent e{};
    e.id = event_id;
    e.kind = MemoryEventKind::GameCompleted;
    e.source = MemorySource::Device;
    e.day = day;
    e.option = result.game_id;
    *out = e;
    return true;
}

}  // namespace kid_app
