// V21 Unified Thinking Courses ("思维课") comprehensive host test:
//  - Unified Brain + KPG1 catalog, 4-6 levels x 8 questions per course,
//  - 1-10 math (Counting, CountCompare, AddSub), 20 HalfMatch motifs, 18 SequenceNext stories,
//    6-category OddOneOut, 4-type Pattern (including ABBABB?), live Clock/Weather anchor,
//    40-question cross-domain Quiz challenge, and KPG1 dynamic 8-question partitioning,
//  - GameSession::StartLesson with gentle end-of-lesson retry,
//  - PlaySession::StartMemoryLevel multi-board (including 4x2 = 8 cards),
//  - ThinkingProgressStore binary Encode/Decode + CRC32 + auto-resume + summary stars,
//  - ThinkingLevelMenu sliding window + QuizResultMenu NextLevel loop,
//  - Full SceneComposer rendering & status-corner cleanliness for all new visuals.
#include "kid_app/activity_list.h"
#include "kid_app/mini_game.h"
#include "kid_app/motion_game.h"
#include "kid_app/play_content.h"
#include "kid_app/play_game.h"
#include "kid_app/quiz_result_menu.h"
#include "kid_app/scene_model.h"
#include "kid_app/thinking_course.h"

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <set>
#include <vector>

using namespace kid_app;

namespace {

void AssertStatusCornersClear(const MonoFrame& f) {
    for (int y = 0; y < SceneComposer::kStatusBottom; ++y)
        for (int x = 0; x < MonoFrame::kWidth; ++x)
            if (SceneComposer::InStatusBox(x, y)) assert(!f.IsBlack(x, y));
}

int InkInRect(const MonoFrame& f, int x0, int y0, int x1, int y1) {
    int n = 0;
    for (int y = y0; y < y1; ++y)
        for (int x = x0; x < x1; ++x)
            if (f.IsBlack(x, y)) ++n;
    return n;
}

void TestAllCoursesAndLevelPools() {
    size_t spec_count = 0;
    const ThinkingCourseSpec* specs = ThinkingCourses(&spec_count);
    assert(specs && spec_count == 31);  // 22 built-in + 9 KPG1 courses

    ThinkingLiveEnv env{};
    env.clock_ok = true;
    env.hour24 = 19;
    env.minute = 30;
    env.temp_ok = true;
    env.temp_c10 = 285;

    size_t total_builtin_questions = 0;
    for (size_t i = 0; i < spec_count; ++i) {
        const ThinkingCourseSpec& s = specs[i];
        assert(IsThinkingCourseChoice(s.choice));
        assert(FindActivity(s.choice)->category == ActivityCategory::Brain);
        if (s.domain == ThinkingDomain::Pack || IsMemoryThinkingChoice(s.choice)) continue;
        assert(s.level_count >= 4 && s.level_count <= 6);
        assert(s.rounds_per_level == kThinkingRoundsPerLevel);
        for (uint8_t lvl = 0; lvl < s.level_count; ++lvl) {
            GameRound pool[kThinkingRoundsPerLevel]{};
            size_t count = 0;
            assert(BuildThinkingLevelPool(s.choice, lvl, env, nullptr, 0, pool,
                                          kThinkingRoundsPerLevel, &count));
            assert(count == kThinkingRoundsPerLevel);
            total_builtin_questions += count;
            for (size_t r = 0; r < count; ++r) {
                assert(GameRoundValid(pool[r]));
            }
            if (lvl == 0 && s.choice == GameChoice::Clock) {
                assert(pool[0].question_art == PlayClockArt(19, true));
            }
            if (lvl == 0 && s.choice == GameChoice::Weather) {
                assert(pool[0].question_art == static_cast<uint16_t>(PlayArt::ThermoHot));
            }
        }
        // Out-of-range level cleanly rejected.
        GameRound dummy[8]{};
        size_t cnt = 99;
        assert(!BuildThinkingLevelPool(s.choice, s.level_count, env, nullptr, 0, dummy, 8, &cnt));
        assert(cnt == 0);
    }
    // 20 built-in card courses x 4-6 levels x 8 questions >= 760 structured questions!
    assert(total_builtin_questions >= 760);

    // KPG1 dynamic partitioning: 18 rounds -> 3 levels (8, 8, 2).
    std::vector<GameRound> kpg(18);
    for (size_t i = 0; i < 18; ++i) {
        kpg[i] = BuiltinGameRound(i % BuiltinGameRoundCount());
    }
    assert(ThinkingCourseLevelCount(GameChoice::PostOffice, 18) == 3);
    assert(ThinkingCourseLevelCount(GameChoice::PostOffice, 6) == 1);
    GameRound slice[8]{};
    size_t n0 = 0, n1 = 0, n2 = 0;
    assert(BuildThinkingLevelPool(GameChoice::PostOffice, 0, env, kpg.data(), kpg.size(), slice, 8,
                                  &n0) &&
           n0 == 8);
    assert(BuildThinkingLevelPool(GameChoice::PostOffice, 1, env, kpg.data(), kpg.size(), slice, 8,
                                  &n1) &&
           n1 == 8);
    assert(BuildThinkingLevelPool(GameChoice::PostOffice, 2, env, kpg.data(), kpg.size(), slice, 8,
                                  &n2) &&
           n2 == 2);
}

void TestGentleRetryLessonSession() {
    GameRound pool[8]{};
    size_t count = 0;
    ThinkingLiveEnv env{};
    assert(BuildThinkingLevelPool(GameChoice::AddSub, 2, env, nullptr, 0, pool, 8, &count));
    assert(count == 8);

    GameSession session;
    GameOutput out{};
    assert(session.StartLesson(pool, count, 60, 12345, 8, /*gentle_retry=*/true, 1000, &out));
    assert(session.MainRounds() == 8 && session.Result().rounds == 8);
    assert(!session.InRetryPhase());

    uint32_t now = 1000;
    // Miss round 1 once, then answer correctly -> queued once for end-of-lesson review (total 9).
    const uint8_t wrong0 = static_cast<uint8_t>((session.Current().correct + 1) %
                                                session.Current().option_count);
    while (session.View().highlight != wrong0) {
        now += 100;
        session.Input(session.View().highlight < wrong0 ? GameInput::Down : GameInput::Up, now);
    }
    now += 100;
    out = session.Input(GameInput::Press, now);
    assert(!out.right && session.Result().rounds == 9);

    // Solve all remaining rounds (including the 1 gentle retry round at round 9).
    int safety = 0;
    while (session.Active() && safety++ < 40) {
        const uint8_t right = session.Current().correct;
        while (session.View().highlight != right) {
            now += 100;
            session.Input(session.View().highlight < right ? GameInput::Down : GameInput::Up, now);
        }
        now += 100;
        out = session.Input(GameInput::Press, now);
        assert(out.right);
        now += GameSession::kRightMs + 10;
        out = session.Tick(now);
    }
    assert(!session.Active());
    assert(session.Result().end == GameEnd::Completed);
    assert(session.Result().rounds == 9 && session.Result().played == 9);
    assert(session.MainRounds() == 8 && session.FirstTryCorrect() == 7);
    assert(ThinkingLessonStars(session.MainRounds(), session.FirstTryCorrect(),
                               session.Result().correct) == 3);
}

void TestMemoryMultiBoardLevels() {
    PlaySession ps;
    GameOutput out{};
    // Memory6 Level 2 -> 4x2 = 8 cards (4 pairs) x 2 consecutive boards = 8 total pairs!
    assert(ps.StartMemoryLevel(PlayGame::Memory6, 2, 777, 1000, &out));
    assert(ps.Cols() == 4 && ps.Rows() == 2);
    assert(ps.Result().rounds == 8);
    const GameView v = ps.View();
    assert(v.play == 3 && v.cols == 4 && v.rows == 2 && v.rounds == 8);
    SceneModel sm{};
    sm.kind = SceneKind::Game;
    sm.game = v;
    MonoFrame f;
    SceneComposer::Render(sm, f);
    AssertStatusCornersClear(f);
    assert(InkInRect(f, 50, 300, 750, 470) > 2000);
}

void TestProgressStoreAndMenus() {
    ThinkingProgressStore store;
    assert(store.NextRecommendedLevel(60, 6) == 0);
    assert(store.CourseSummaryStars(60, 6) == 0);
    assert(store.RecordLevelComplete(60, 0, 6, 2));
    assert(store.NextRecommendedLevel(60, 6) == 1);
    assert(store.CourseSummaryStars(60, 6) == 1);
    assert(store.RecordLevelComplete(60, 1, 6, 3));
    assert(store.RecordLevelComplete(60, 2, 6, 3));
    assert(store.CourseSummaryStars(60, 6) == 2);
    // Stars are monotone (never downgrade from 3 to 1).
    assert(store.RecordLevelComplete(60, 2, 6, 1));
    assert(store.LevelStars(60, 2) == 3);

    // Binary Encode/Decode round-trip + CRC rejection.
    std::array<uint8_t, ThinkingProgressStore::kMaxWireBytes> buf{};
    size_t len = 0;
    assert(store.Encode(buf.data(), buf.size(), &len) && len > 12);
    ThinkingProgressStore restored;
    assert(restored.Decode(buf.data(), len));
    assert(restored.ClearedMask(60) == 0x07u);
    assert(restored.LevelStars(60, 0) == 2 && restored.LevelStars(60, 2) == 3);
    assert(restored.NextRecommendedLevel(60, 6) == 3);
    buf[len - 1] ^= 0xFFu;
    assert(!restored.Decode(buf.data(), len));

    // ThinkingLevelMenu sliding window & navigation.
    ThinkingLevelMenu lm;
    uint8_t stars[kThinkingMaxLevels]{};
    store.CopyLevelStars(60, stars);
    auto lo = lm.Open(GameChoice::AddSub, PlayAddSubArt(2, false, 1, 0), 6,
                      store.NextRecommendedLevel(60, 6), store.ClearedMask(60), stars, 1000);
    assert(lo.redraw && lm.Active() && lm.SelectedLevel() == 3);
    const GameView lv = lm.View();
    assert(lv.option_count == 3 && lv.highlight == 1);
    assert(ThinkingLevelArtNumber(lv.options[0]) == 3 && ThinkingLevelArtCleared(lv.options[0]));
    assert(ThinkingLevelArtNumber(lv.options[1]) == 4 && !ThinkingLevelArtCleared(lv.options[1]));
    assert(ThinkingLevelArtNumber(lv.options[2]) == 5 && !ThinkingLevelArtCleared(lv.options[2]));
    lo = lm.Input(GameInput::Press, 1100);
    assert(lo.chosen && lo.selected_level == 3 && !lm.Active());

    // QuizResultMenu Thinking mode: NextLevel -> Replay -> BackToCourses.
    QuizResultMenu rm;
    rm.OpenThinking(2000, /*has_next_level=*/true, 3);
    const GameView rv = rm.View();
    assert(rv.option_count == 3 && rv.highlight == 0);
    assert(rv.options[0] == static_cast<uint16_t>(MenuArt::NextLevel));
    assert(rv.options[1] == static_cast<uint16_t>(MenuArt::Replay));
    assert(rv.options[2] == static_cast<uint16_t>(MenuArt::CoursesBack));
    assert(rm.Input(GameInput::Press, 2100) == QuizResultAction::NextLevel);

    rm.OpenThinking(3000, /*has_next_level=*/false, 3);
    assert(rm.View().option_count == 2);
    assert(rm.Input(GameInput::Down, 3100) == QuizResultAction::Redraw);
    assert(rm.Input(GameInput::Press, 3200) == QuizResultAction::BackToCourses);
}

void TestRenderAllNewVisuals() {
    MonoFrame f;
    auto render_view = [&](const GameView& v) {
        SceneModel sm{};
        sm.kind = SceneKind::Game;
        sm.game = v;
        SceneComposer::Render(sm, f);
        AssertStatusCornersClear(f);
    };

    // 1. 10-within AddSub (add & sub) + 8-round compact progress bar + Dots7..10.
    GameView v{};
    v.rounds = 8;
    v.round = 5;
    v.option_count = 3;
    v.highlight = 1;
    v.question_art = PlayAddSub10Art(6, false, 4);
    v.options = {static_cast<uint16_t>(PlayArt::Dots8), static_cast<uint16_t>(PlayArt::Dots10),
                 static_cast<uint16_t>(PlayArt::Dots9)};
    render_view(v);
    assert(InkInRect(f, 340, 50, 620, 260) > 1200);
    assert(InkInRect(f, 655, 34, 700, 275) > 150);  // compact 5/8 progress column

    v.question_art = PlayAddSub10Art(10, true, 3);
    v.options = {static_cast<uint16_t>(PlayArt::Dots7), static_cast<uint16_t>(PlayArt::Dots6),
                 static_cast<uint16_t>(PlayArt::Dots8)};
    render_view(v);
    assert(InkInRect(f, 340, 50, 620, 260) > 1200);

    // 2. 7..10 CountCompare baskets + Blocks6..10.
    v.question_art = static_cast<uint16_t>(PlayArt::CompareMore);
    v.options = {PlayBasketArt(8, 0), PlayBasketArt(10, 0), PlayBasketArt(7, 0)};
    render_view(v);
    assert(InkInRect(f, 20, 310, 780, 468) > 3000);

    v.question_art = static_cast<uint16_t>(PlayArt::Blocks9);
    v.options = {static_cast<uint16_t>(PlayArt::Dots8), static_cast<uint16_t>(PlayArt::Dots9),
                 static_cast<uint16_t>(PlayArt::Dots10)};
    render_view(v);
    assert(InkInRect(f, 340, 50, 620, 260) > 1200);

    // 3. All 10 new HalfMatch symmetry motifs (10..19) render cleanly.
    for (uint8_t m = 10; m < kHalfMatchMotifCount; ++m) {
        v.question_art = PlayHalfArt(m, false);
        v.options = {PlayHalfArt(m, true), PlayHalfArt(static_cast<uint8_t>((m + 1) % 20), true),
                     PlayHalfArt(static_cast<uint8_t>((m + 2) % 20), true)};
        render_view(v);
        assert(InkInRect(f, 340, 50, 620, 260) > 800);
    }

    // 4. All 8 new SequenceNext stories (10..17) + ABBABB? pattern (type 3).
    for (uint8_t st = 10; st < kSeqStoryCount; ++st) {
        v.question_art = PlaySeqStripArt(st, 2);
        v.options = {PlaySeqStepArt(st, 2), PlaySeqStepArt(0, 2), PlaySeqStepArt(1, 0)};
        render_view(v);
        assert(InkInRect(f, 340, 50, 620, 260) > 800);
    }
    v.question_art = PlayPatternArt(3, 0, 2, 0);
    v.options = {1, 3, 4};
    render_view(v);
    assert(InkInRect(f, 340, 50, 620, 260) > 800);

    // 5. ThinkingLevelMenu & QuizResultMenu NextLevel cards render cleanly.
    ThinkingLevelMenu lm;
    uint8_t stars[kThinkingMaxLevels] = {3, 2, 0, 0, 0, 0, 0, 0};
    lm.Open(GameChoice::AddSub, PlayAddSubArt(2, false, 1, 0), 6, 2, 0x03u, stars, 1000);
    render_view(lm.View());
    assert(InkInRect(f, 20, 310, 780, 468) > 3000);

    QuizResultMenu rm;
    rm.OpenThinking(2000, true, 3);
    render_view(rm.View());
    assert(InkInRect(f, 20, 310, 780, 468) > 3000);
}

void TestToddlerModeAndSyncSummary() {
    ThinkingLiveEnv env{};
    GameRound pool[kThinkingRoundsPerLevel]{};
    size_t n = 0;
    // Level 0 in 3yo toddler mode: 5 rounds, all simplified to 2 choices and valid.
    assert(BuildThinkingLevelPool(GameChoice::AddSub, 0, env, nullptr, 0, pool,
                                  kThinkingRoundsPerLevel, &n, /*toddler_mode=*/true));
    assert(n == kThinkingToddlerRoundsPerLevel);
    for (size_t i = 0; i < n; ++i) {
        assert(pool[i].option_count == 2);
        assert(pool[i].option_art[2] == 0);
        assert(pool[i].correct < 2);
        assert(GameRoundValid(pool[i]));
    }
    // Level 1 in toddler mode: 5 rounds.
    assert(BuildThinkingLevelPool(GameChoice::Pattern, 1, env, nullptr, 0, pool,
                                  kThinkingRoundsPerLevel, &n, /*toddler_mode=*/true));
    assert(n == kThinkingToddlerRoundsPerLevel);
    // Level 2 in toddler mode graduates to full 8 rounds.
    assert(BuildThinkingLevelPool(GameChoice::Pattern, 2, env, nullptr, 0, pool,
                                  kThinkingRoundsPerLevel, &n, /*toddler_mode=*/true));
    assert(n == kThinkingRoundsPerLevel);

    ThinkingProgressStore store;
    store.RecordLevelComplete(60, 0, 6, 3);  // AddSub -> Math
    store.RecordLevelComplete(60, 1, 6, 2);  // AddSub -> Math
    store.RecordLevelComplete(34, 0, 6, 3);  // Pattern -> Logic
    uint16_t lc = 0, ts = 0, cs = 0;
    uint8_t dom[6]{};
    store.Summarize(&lc, &ts, &cs, dom);
    assert(lc == 3);
    assert(ts == 8);
    assert(cs == 2);
    assert(dom[static_cast<size_t>(ThinkingDomain::Math)] == 2);
    assert(dom[static_cast<size_t>(ThinkingDomain::Logic)] == 1);
}

}  // namespace

int main() {
    TestAllCoursesAndLevelPools();
    TestGentleRetryLessonSession();
    TestMemoryMultiBoardLevels();
    TestProgressStoreAndMenus();
    TestRenderAllNewVisuals();
    TestToddlerModeAndSyncSummary();
    std::printf("test_thinking_course: ALL PASSED\n");
    return 0;
}
