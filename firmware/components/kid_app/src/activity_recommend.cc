#include "kid_app/activity_recommend.h"

#include "kid_app/play_content.h"

#include <algorithm>

namespace kid_app {
namespace {

constexpr size_t kMaxPool = 48;  // every Play row in a category, with room to spare

struct Pool {
    std::array<GameChoice, kMaxPool> games{};
    size_t count = 0;
    size_t next = 0;
};

bool Allowed(const Activity& a, const RecommendInput& in) {
    if (a.id == GameChoice::Songs) return false;  // a player, not a game
    if (IsSoundGuessChoice(a.id)) {
        const uint8_t bit = static_cast<uint8_t>(static_cast<uint8_t>(a.id) -
                                                 static_cast<uint8_t>(GameChoice::SoundAnimals));
        if (a.id != GameChoice::SoundMusic && ((in.sound_guess_mask >> bit) & 1u) == 0)
            return false;
    }
    if (a.needs == ActivityNeeds::Motion && !in.motion_ok) return false;
    if (a.needs == ActivityNeeds::Mic && !in.mic_ok) return false;
    return ActivitySuitsAge(a.id, in.age);
}

// xorshift32: the shuffle of one category on one day.
uint32_t Step(uint32_t* s) {
    *s ^= *s << 13;
    *s ^= *s >> 17;
    *s ^= *s << 5;
    return *s;
}

// The allowed games of `page` in a day-shuffled order; the game played last
// goes to the end (offered again only when nothing else is left).
Pool BuildPool(ActivityCategory page, const RecommendInput& in) {
    Pool pool;
    for (size_t i = 0; i < ActivityCountIn(page) && pool.count < kMaxPool; ++i) {
        const Activity* a = ActivityInCategory(page, i);
        if (a && Allowed(*a, in)) pool.games[pool.count++] = a->id;
    }
    uint32_t seed = in.day * 2654435761u ^ (static_cast<uint32_t>(page) + 1) * 0x85EBCA6Bu;
    if (seed == 0) seed = 1;
    for (size_t i = pool.count; i > 1; --i)
        std::swap(pool.games[i - 1], pool.games[Step(&seed) % i]);
    if (in.last_game != GameChoice::None) {
        std::stable_partition(pool.games.begin(), pool.games.begin() + pool.count,
                              [&](GameChoice c) { return c != in.last_game; });
    }
    return pool;
}

}  // namespace

Recommendation RecommendToday(const RecommendInput& in) {
    constexpr ActivityCategory kDefault[4] = {ActivityCategory::English, ActivityCategory::Brain,
                                              ActivityCategory::Move, ActivityCategory::Sound};
    constexpr ActivityCategory kNonEnglish[3] = {ActivityCategory::Brain, ActivityCategory::Move,
                                                 ActivityCategory::Sound};
    ActivityCategory order[3] = {};
    size_t pages = 0;
    bool sequential = true;  // one page fills the slots; false: one from each in turn
    if (in.evening) {  // dusk: quiet games only, whatever else is going on
        order[pages++] = ActivityCategory::Brain;
    } else if (in.bored >= 2) {
        order[pages++] = ActivityCategory::Move;
        order[pages++] = ActivityCategory::Brain;
        order[pages++] = ActivityCategory::Sound;
    } else if (in.english_review_due) {
        sequential = false;
        order[pages++] = ActivityCategory::English;
        order[pages++] = kNonEnglish[in.day % 3];
        order[pages++] = kNonEnglish[(in.day + 1) % 3];
    } else {
        sequential = false;
        for (size_t i = 0; i < 3; ++i) order[pages++] = kDefault[(i + in.day % 4) % 4];
    }
    Pool pools[3];
    for (size_t i = 0; i < pages; ++i) pools[i] = BuildPool(order[i], in);

    Recommendation out{};
    size_t n = 0;
    if (sequential) {
        for (size_t i = 0; i < pages && n < kRecommendCount; ++i)
            while (n < kRecommendCount && pools[i].next < pools[i].count)
                out[n++] = pools[i].games[pools[i].next++];
    } else {
        bool progress = true;
        while (n < kRecommendCount && progress) {
            progress = false;
            for (size_t i = 0; i < pages && n < kRecommendCount; ++i)
                if (pools[i].next < pools[i].count) {
                    out[n++] = pools[i].games[pools[i].next++];
                    progress = true;
                }
        }
    }
    return out;
}

GameChoice GameChoiceOfMemoryId(uint16_t id) {
    switch (id) {
        case 1: return GameChoice::Quiz;
        case 2: return GameChoice::Candle;
        case 3: return GameChoice::Clap;
        case 4: return GameChoice::Ball;
        case 5: return GameChoice::Peekaboo;
        case 40: return GameChoice::SoundAnimals;
        case 41: return GameChoice::SoundVehicles;
        case 42: return GameChoice::SoundMusic;
        case 43: return GameChoice::SoundHome;
        case 44: return GameChoice::RhythmBand;
        case 70: return GameChoice::EngAnimals;
        case 71: return GameChoice::EngFood;
        case 72: return GameChoice::EngVehicles;
        case 73: return GameChoice::EngDaily;
        case 74: return GameChoice::EngNature;
        case 75: return GameChoice::EngNumShape;
        default: break;
    }
    size_t n = 0;
    const PlayGameInfo* games = PlayGames(&n);
    for (size_t i = 0; i < n; ++i)
        if (games[i].id == id) return GameChoiceOf(games[i].game);
    return GameChoice::None;
}

bool ActivitySuitsAge(GameChoice game, AgeBand age) {
    if (age == AgeBand::All) return true;
    if (game == GameChoice::SoundHome) return static_cast<uint8_t>(age) >= 4;
    const PlayGameInfo* info = FindPlayGame(PlayGameOf(game));
    return !info || info->min_age <= static_cast<uint8_t>(age);
}

void OrderByAgeBand(GameChoice* games, size_t count, ChildAgeBand band) {
    if (!games || count <= 1) return;
    const AgeBand age = AgeBandOf(band);
    if (age == AgeBand::All) return;
    std::stable_partition(games, games + count,
                          [age](GameChoice c) { return ActivitySuitsAge(c, age); });
}

size_t CategoryActivitiesForAge(ActivityCategory category, ChildAgeBand band, GameChoice* out,
                                size_t max_out) {
    if (!out || max_out == 0) return 0;
    size_t n = 0;
    const size_t total = ActivityCountIn(category);
    for (size_t i = 0; i < total && n < max_out; ++i) {
        const Activity* a = ActivityInCategory(category, i);
        if (a) out[n++] = a->id;
    }
    OrderByAgeBand(out, n, band);
    return n;
}

}  // namespace kid_app
