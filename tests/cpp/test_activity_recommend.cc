// V9 slice 1A: "today's pick" for the play menu. A pure, deterministic
// function of (day, evening, boredom, last game, age band, switches).
#include "kid_app/activity_recommend.h"
#include "kid_app/play_content.h"

#include <cassert>
#include <iostream>
#include <set>

using namespace kid_app;

namespace {

bool IsRecommendable(GameChoice c) {
    const Activity* a = FindActivity(c);
    return a && a->group == ActivityGroup::Play && c != GameChoice::Songs &&
           c != GameChoice::Stickers;
}

ActivityCategory CategoryOf(GameChoice c) { return FindActivity(c)->category; }

void CheckWellFormed(const Recommendation& r) {
    std::set<uint8_t> seen;
    for (GameChoice c : r) {
        assert(c != GameChoice::None);
        assert(IsRecommendable(c));
        assert(seen.insert(static_cast<uint8_t>(c)).second);  // no duplicates
    }
}

void TestDeterministic() {
    RecommendInput in;
    in.day = 20400;
    const Recommendation a = RecommendToday(in), b = RecommendToday(in);
    assert(a == b);
    CheckWellFormed(a);
    // Another day can differ; over two weeks several different sets show up.
    std::set<std::array<uint8_t, 3>> sets;
    for (uint32_t d = 0; d < 14; ++d) {
        in.day = 20400 + d;
        const Recommendation r = RecommendToday(in);
        CheckWellFormed(r);
        sets.insert({static_cast<uint8_t>(r[0]), static_cast<uint8_t>(r[1]),
                     static_cast<uint8_t>(r[2])});
    }
    assert(sets.size() >= 5);
}

void TestDaytimeMixesCategories() {
    RecommendInput in;
    int english_days = 0;
    std::set<ActivityCategory> seen_over_four;
    for (uint32_t d = 0; d < 30; ++d) {
        in.day = 20400 + d;
        const Recommendation r = RecommendToday(in);
        CheckWellFormed(r);
        std::set<ActivityCategory> cats;
        for (GameChoice c : r) cats.insert(CategoryOf(c));
        assert(cats.size() == 3);  // 3 distinct categories rotating across brain / move / sound / english
        if (d < 4) {
            for (ActivityCategory cat : cats) seen_over_four.insert(cat);
            if (cats.count(ActivityCategory::English)) ++english_days;
        }
    }
    assert(seen_over_four.size() == 4);
    assert(seen_over_four.count(ActivityCategory::English) == 1);
    assert(english_days == 3);  // English appears on 3 of every 4 daytime days
}

void TestEveningIsQuiet() {
    RecommendInput in;
    in.evening = true;
    for (uint32_t d = 0; d < 30; ++d) {
        in.day = 20400 + d;
        const Recommendation r = RecommendToday(in);
        CheckWellFormed(r);
        for (GameChoice c : r) {
            assert(CategoryOf(c) == ActivityCategory::Brain);
            assert(FindActivity(c)->needs == ActivityNeeds::None);
        }
        in.bored = 3;  // quiet wins over boredom after dusk
        const Recommendation sleepy = RecommendToday(in);
        for (GameChoice c : sleepy) assert(CategoryOf(c) == ActivityCategory::Brain);
        in.bored = 0;
    }
}

void TestBoredMeansMove() {
    RecommendInput in;
    in.bored = 2;
    for (uint32_t d = 0; d < 30; ++d) {
        in.day = 20400 + d;
        const Recommendation r = RecommendToday(in);
        CheckWellFormed(r);
        for (GameChoice c : r) assert(CategoryOf(c) == ActivityCategory::Move);
    }
    in.bored = 1;  // a little bored is not enough
    in.day = 20400;
    std::set<ActivityCategory> cats;
    for (GameChoice c : RecommendToday(in)) cats.insert(CategoryOf(c));
    assert(cats.size() == 3);
    // Motion switched off: nothing that needs the board to move.
    in.bored = 3;
    in.motion_ok = false;
    for (uint32_t d = 0; d < 30; ++d) {
        in.day = 20400 + d;
        const Recommendation r = RecommendToday(in);
        CheckWellFormed(r);
        for (GameChoice c : r) assert(FindActivity(c)->needs != ActivityNeeds::Motion);
    }
}

void TestSwitchesAndLastGame() {
    RecommendInput in;
    in.mic_ok = false;
    in.motion_ok = false;
    for (uint32_t d = 0; d < 30; ++d) {
        in.day = 20400 + d;
        const Recommendation r = RecommendToday(in);
        CheckWellFormed(r);
        for (GameChoice c : r) assert(FindActivity(c)->needs == ActivityNeeds::None);
    }
    // The game just played is not offered again while others are free.
    RecommendInput last;
    for (uint32_t d = 0; d < 30; ++d) {
        last.day = 20400 + d;
        const Recommendation first = RecommendToday(last);
        for (GameChoice played : first) {
            last.last_game = played;
            const Recommendation again = RecommendToday(last);
            CheckWellFormed(again);
            for (GameChoice c : again) assert(c != played);
        }
        last.last_game = GameChoice::None;
    }
}

void TestAgeBand() {
    // "All" is the default until the age band exists; a band keeps games
    // that are suggested from a later age out of the pick.
    RecommendInput in;
    in.age = AgeBand::Three;
    for (uint32_t d = 0; d < 60; ++d) {
        in.day = 20400 + d;
        for (bool evening : {false, true}) {
            in.evening = evening;
            const Recommendation r = RecommendToday(in);
            CheckWellFormed(r);
            for (GameChoice c : r) {
                const PlayGameInfo* info = FindPlayGame(PlayGameOf(c));
                if (info) assert(info->min_age <= 3);
            }
        }
    }
    // "All" does not filter: games suggested from age 4 or 5 do show up.
    in.evening = false;
    in.age = AgeBand::All;
    bool later_age_seen = false;
    for (uint32_t d = 0; d < 60; ++d) {
        in.day = 20400 + d;
        for (GameChoice c : RecommendToday(in)) {
            const PlayGameInfo* info = FindPlayGame(PlayGameOf(c));
            if (info && info->min_age > 3) later_age_seen = true;
        }
    }
    assert(later_age_seen);
}

void TestMemoryIdMapping() {
    assert(GameChoiceOfMemoryId(1) == GameChoice::Quiz);
    assert(GameChoiceOfMemoryId(2) == GameChoice::Candle);
    assert(GameChoiceOfMemoryId(3) == GameChoice::Clap);
    assert(GameChoiceOfMemoryId(4) == GameChoice::Ball);
    assert(GameChoiceOfMemoryId(5) == GameChoice::Peekaboo);
    assert(GameChoiceOfMemoryId(70) == GameChoice::EngAnimals);
    assert(GameChoiceOfMemoryId(71) == GameChoice::EngFood);
    assert(GameChoiceOfMemoryId(72) == GameChoice::EngVehicles);
    assert(GameChoiceOfMemoryId(73) == GameChoice::EngDaily);
    assert(GameChoiceOfMemoryId(74) == GameChoice::EngNature);
    assert(GameChoiceOfMemoryId(75) == GameChoice::EngNumShape);
    size_t n = 0;
    const PlayGameInfo* games = PlayGames(&n);
    assert(n == kPlayGameCount);
    for (size_t i = 0; i < n; ++i)
        assert(GameChoiceOfMemoryId(games[i].id) == GameChoiceOf(games[i].game));
    assert(GameChoiceOfMemoryId(0) == GameChoice::None);
    assert(GameChoiceOfMemoryId(999) == GameChoice::None);
}

void TestV9AgeHelpers() {
    // ChildAgeBand -> AgeBand mapping.
    static_assert(AgeBandOf(ChildAgeBand::Unset) == AgeBand::All, "");
    static_assert(AgeBandOf(ChildAgeBand::Age3) == AgeBand::Three, "");
    static_assert(AgeBandOf(ChildAgeBand::Age4) == AgeBand::Four, "");
    static_assert(AgeBandOf(ChildAgeBand::Age5) == AgeBand::Five, "");
    static_assert(AgeBandOf(ChildAgeBand::Age6Plus) == AgeBand::All, "");

    // Starting difficulty boost: 5 and 6+ start one tier up; younger / unset stay at 0.
    static_assert(AgeDifficultyBoost(ChildAgeBand::Unset) == 0, "");
    static_assert(AgeDifficultyBoost(ChildAgeBand::Age3) == 0, "");
    static_assert(AgeDifficultyBoost(ChildAgeBand::Age4) == 0, "");
    static_assert(AgeDifficultyBoost(ChildAgeBand::Age5) == 1, "");
    static_assert(AgeDifficultyBoost(ChildAgeBand::Age6Plus) == 1, "");

    // Clock is a min_age=5 game; Shapes is min_age=3; Quiz has no PlayGameInfo (all ages).
    assert(ActivitySuitsAge(GameChoice::Shapes, ChildAgeBand::Age3));
    assert(ActivitySuitsAge(GameChoice::Quiz, ChildAgeBand::Age3));
    assert(!ActivitySuitsAge(GameChoice::Clock, ChildAgeBand::Age3));
    assert(!ActivitySuitsAge(GameChoice::Clock, ChildAgeBand::Age4));
    assert(ActivitySuitsAge(GameChoice::Clock, ChildAgeBand::Age5));
    assert(ActivitySuitsAge(GameChoice::Clock, ChildAgeBand::Age6Plus));
    assert(ActivitySuitsAge(GameChoice::Clock, ChildAgeBand::Unset));

    // Category ordering: above-age games move after suited ones in stable order,
    // and NONE are hidden (count and set of games stay identical).
    for (ActivityCategory cat : {ActivityCategory::Brain, ActivityCategory::Move,
                                 ActivityCategory::Sound}) {
        const size_t expected_n = ActivityCountIn(cat);
        std::array<GameChoice, 48> base{};
        assert(CategoryActivitiesForAge(cat, ChildAgeBand::Unset, base.data(), base.size()) ==
               expected_n);
        std::array<GameChoice, 48> age6{};
        assert(CategoryActivitiesForAge(cat, ChildAgeBand::Age6Plus, age6.data(), age6.size()) ==
               expected_n);
        assert(base == age6);

        for (ChildAgeBand band : {ChildAgeBand::Age3, ChildAgeBand::Age4, ChildAgeBand::Age5}) {
            std::array<GameChoice, 48> ordered{}, ordered2{};
            const size_t n = CategoryActivitiesForAge(cat, band, ordered.data(), ordered.size());
            const size_t n2 =
                CategoryActivitiesForAge(cat, band, ordered2.data(), ordered2.size());
            assert(n == expected_n && n == n2 && ordered == ordered2);  // deterministic, none lost
            std::set<uint8_t> orig_set, ord_set;
            for (size_t i = 0; i < n; ++i) {
                orig_set.insert(static_cast<uint8_t>(base[i]));
                ord_set.insert(static_cast<uint8_t>(ordered[i]));
            }
            assert(orig_set == ord_set);
            // Every suited game precedes every above-age game, keeping relative order in each half.
            bool seen_above = false;
            std::array<GameChoice, 48> suited_in_base{}, above_in_base{};
            size_t ns = 0, na = 0;
            for (size_t i = 0; i < n; ++i) {
                if (ActivitySuitsAge(base[i], band)) suited_in_base[ns++] = base[i];
                else above_in_base[na++] = base[i];
            }
            for (size_t i = 0; i < n; ++i) {
                const bool suits = ActivitySuitsAge(ordered[i], band);
                if (!suits) seen_above = true;
                else assert(!seen_above);
            }
            for (size_t i = 0; i < ns; ++i) assert(ordered[i] == suited_in_base[i]);
            for (size_t i = 0; i < na; ++i) assert(ordered[ns + i] == above_in_base[i]);
        }
    }
    // Brain at age 3 puts age-4/5 games (incl. Clock and AddSub) after all age-3 games while keeping all.
    std::array<GameChoice, 48> brain3{};
    const size_t bn =
        CategoryActivitiesForAge(ActivityCategory::Brain, ChildAgeBand::Age3, brain3.data(),
                                 brain3.size());
    assert(bn == ActivityCountIn(ActivityCategory::Brain));
    assert(!ActivitySuitsAge(brain3[bn - 1], ChildAgeBand::Age3));
    assert(!ActivitySuitsAge(GameChoice::AddSub, ChildAgeBand::Age3) &&
           !ActivitySuitsAge(GameChoice::Clock, ChildAgeBand::Age3));
}

}  // namespace

int main() {
    TestDeterministic();
    TestDaytimeMixesCategories();
    TestEveningIsQuiet();
    TestBoredMeansMove();
    TestSwitchesAndLastGame();
    TestAgeBand();
    TestMemoryIdMapping();
    TestV9AgeHelpers();
    std::cout << "activity recommend tests passed\n";
    return 0;
}
