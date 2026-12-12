// V9 slice 2B (docs/V9_MENU_DEEPENING_PROPOSAL.md §2.2 G2, §3.3 2B):
//  1. Card-game & PlaySession automatic difficulty progression from earned
//     stars (0..3, monotone, never punishes), incl. V4 mini_game bank and
//     6x5 promoted maze (30 cells).
//  2. Play menu card stars (0..3) and 3-star double-border rendering inside
//     the card rail (clear of status corners and above-rail question area).
//  3. GrowthStage linkage with CareStore::TotalStars() and PetAtomicLedger
//     single-commit star + sticker progression (Device-only, Voice/Network
//     rejected).
#include "kid_app/care_store.h"
#include "kid_app/growth_stage.h"
#include "kid_app/mini_game.h"
#include "kid_app/motion_game.h"
#include "kid_app/pet_atomic_ledger.h"
#include "kid_app/pet_refresh_gate.h"
#include "kid_app/play_content.h"
#include "kid_app/play_game.h"
#include "kid_app/refresh_planner.h"
#include "kid_app/scene_model.h"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <set>
#include <vector>

using namespace kid_app;

namespace {

class FakeNvs : public PetAtomicLedger::Store {
public:
    BlobReadStatus Read(unsigned slot, Blob* out, size_t* length) override {
        if (slot > 1 || !out || !length) return BlobReadStatus::Error;
        if (!present[slot]) return BlobReadStatus::NotFound;
        *out = slots[slot];
        *length = lengths[slot];
        return BlobReadStatus::Ok;
    }
    bool Write(unsigned slot, const Blob& data) override {
        if (slot > 1) return false;
        slots[slot] = data;
        lengths[slot] = data.size();
        present[slot] = true;
        ++writes;
        return true;
    }
    bool present[2]{};
    int writes = 0;
    size_t lengths[2]{};
    Blob slots[2]{};
};

// Shortest walk from cell 0 to goal through open walls (-1 if unreachable).
int MazeSteps(const PlaySession& s) {
    const int cols = s.Cols(), rows = s.Rows();
    std::vector<int> dist(static_cast<size_t>(cols * rows), -1);
    std::vector<int> queue{0};
    dist[0] = 0;
    for (size_t head = 0; head < queue.size(); ++head) {
        const int cell = queue[head], r = cell / cols, c = cell % cols;
        const uint8_t w = s.Walls(static_cast<uint8_t>(cell));
        const int next[4] = {(w & 1) && r > 0 ? cell - cols : -1,
                             (w & 2) && c + 1 < cols ? cell + 1 : -1,
                             (w & 4) && r + 1 < rows ? cell + cols : -1,
                             (w & 8) && c > 0 ? cell - 1 : -1};
        for (int n : next) {
            if (n >= 0 && dist[static_cast<size_t>(n)] < 0) {
                dist[static_cast<size_t>(n)] = dist[static_cast<size_t>(cell)] + 1;
                queue.push_back(n);
            }
        }
    }
    return dist[s.Goal()];
}

Gesture NextMazeTilt(const PlaySession& s) {
    const int cols = s.Cols(), rows = s.Rows();
    std::vector<int> dist(static_cast<size_t>(cols * rows), -1);
    std::vector<int> queue{s.Goal()};
    dist[s.Goal()] = 0;
    for (size_t head = 0; head < queue.size(); ++head) {
        const int cell = queue[head], r = cell / cols, c = cell % cols;
        const uint8_t w = s.Walls(static_cast<uint8_t>(cell));
        const int next[4] = {(w & 1) && r > 0 ? cell - cols : -1,
                             (w & 2) && c + 1 < cols ? cell + 1 : -1,
                             (w & 4) && r + 1 < rows ? cell + cols : -1,
                             (w & 8) && c > 0 ? cell - 1 : -1};
        for (int n : next) {
            if (n >= 0 && dist[static_cast<size_t>(n)] < 0) {
                dist[static_cast<size_t>(n)] = dist[static_cast<size_t>(cell)] + 1;
                queue.push_back(n);
            }
        }
    }
    const int cell = s.Pos();
    const int r = cell / cols, c = cell % cols;
    const uint8_t w = s.Walls(static_cast<uint8_t>(cell));
    if ((w & 1) && r > 0 && dist[static_cast<size_t>(cell - cols)] == dist[static_cast<size_t>(cell)] - 1)
        return Gesture::TiltUp;
    if ((w & 2) && c + 1 < cols && dist[static_cast<size_t>(cell + 1)] == dist[static_cast<size_t>(cell)] - 1)
        return Gesture::TiltRight;
    if ((w & 4) && r + 1 < rows && dist[static_cast<size_t>(cell + cols)] == dist[static_cast<size_t>(cell)] - 1)
        return Gesture::TiltDown;
    return Gesture::TiltLeft;
}

SceneModel MakeGameScene(const GameView& v) {
    SceneModel m{};
    m.kind = SceneKind::Game;
    m.game = v;
    return m;
}

void AssertStatusCornersClear(const MonoFrame& f) {
    for (int y = 0; y < SceneComposer::kStatusBottom; ++y)
        for (int x = 0; x < MonoFrame::kWidth; ++x)
            if (SceneComposer::InStatusBox(x, y)) assert(!f.IsBlack(x, y));
}

int DiffBounds(const MonoFrame& a, const MonoFrame& b, int* x0, int* y0, int* x1, int* y1) {
    int count = 0;
    *x0 = MonoFrame::kWidth;
    *y0 = MonoFrame::kHeight;
    *x1 = -1;
    *y1 = -1;
    for (int y = 0; y < MonoFrame::kHeight; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            if (a.IsBlack(x, y) == b.IsBlack(x, y)) continue;
            ++count;
            if (x < *x0) *x0 = x;
            if (x > *x1) *x1 = x;
            if (y < *y0) *y0 = y;
            if (y > *y1) *y1 = y;
        }
    }
    return count;
}

// ---- 1. Card-game automatic progression ----

void TestCardGameProgression() {
    assert(CardGameRoundsForStars(0) == 3);
    assert(CardGameRoundsForStars(1) == 3);
    assert(CardGameRoundsForStars(2) == 3);
    assert(CardGameRoundsForStars(3) == 4);
    assert(CardGameRoundsForStars(9) == 4);

    // Every V8 card game: 0 stars uses the full bank (3 rounds), 1..2 stars
    // draw from the harder back half (3 rounds), 3 stars draw 4 rounds from
    // the back half, deterministically for a seed.
    size_t game_count = 0;
    const PlayGameInfo* games = PlayGames(&game_count);
    for (size_t i = 0; i < game_count; ++i) {
        const PlayGame g = games[i].game;
        if (!IsCardGame(g)) continue;
        size_t full_n = 0;
        const GameRound* full = PlayBank(g, &full_n);
        assert(full && full_n >= 20);

        const StarCardPool s0 = PlayPoolForStars(g, 0);
        const StarCardPool s1 = PlayPoolForStars(g, 1);
        const StarCardPool s2 = PlayPoolForStars(g, 2);
        const StarCardPool s3 = PlayPoolForStars(g, 3);
        assert(s0.pool == full && s0.count == full_n && s0.rounds == 3);
        assert(s1.pool == full + full_n / 2 && s1.count == full_n - full_n / 2 && s1.rounds == 3);
        assert(s2.pool == s1.pool && s2.count == s1.count && s2.rounds == 3);
        assert(s3.pool == full + full_n / 2 && s3.count == full_n - full_n / 2 && s3.rounds == 4);

        // Same seed + same stars -> identical rounds, option order, and views.
        for (uint8_t stars : {uint8_t{0}, uint8_t{1}, uint8_t{2}, uint8_t{3}}) {
            const StarCardPool sel = PlayPoolForStars(g, stars);
            GameSession a, b;
            GameOutput oa{}, ob{};
            assert(a.Start(sel.pool, sel.count, games[i].id, 20261129u, sel.rounds, 1000, &oa));
            assert(b.Start(sel.pool, sel.count, games[i].id, 20261129u, sel.rounds, 1000, &ob));
            assert(a.Result().rounds == (stars >= 3 ? 4 : 3));
            assert(a.View() == b.View() && a.Current().correct == b.Current().correct);
            // Every drawn question comes from the back half when stars >= 1.
            if (stars >= 1) {
                uint32_t now = 1000;
                for (uint8_t r = 0; r < sel.rounds; ++r) {
                    bool in_back_half = false;
                    for (size_t k = full_n / 2; k < full_n; ++k)
                        if (full[k].question_art == a.View().question_art) in_back_half = true;
                    assert(in_back_half);
                    while (a.View().highlight < a.Current().correct) a.Input(GameInput::Down, now += 20);
                    while (a.View().highlight > a.Current().correct) a.Input(GameInput::Up, now += 20);
                    assert(a.Input(GameInput::Press, now += 20).right);
                    now += GameSession::kRightMs;
                    a.Tick(now);
                }
                assert(a.Result().end == GameEnd::Completed && a.Result().correct == sel.rounds);
            }
        }
    }

    // V4 mini_game built-in 8-round set: 0 stars keeps exact seed-4242 order;
    // 1..2 stars draw 3 from the Count half; 3 stars draw all 4 of the Count half.
    const StarCardPool b0 = SelectPoolForStars(BuiltinGameRounds(), BuiltinGameRoundCount(), 0);
    assert(b0.pool == BuiltinGameRounds() && b0.count == 8 && b0.rounds == 3);
    const StarCardPool b1 = SelectPoolForStars(BuiltinGameRounds(), BuiltinGameRoundCount(), 1);
    assert(b1.pool == BuiltinGameRounds() + 4 && b1.count == 4 && b1.rounds == 3);
    const StarCardPool b3 = SelectPoolForStars(BuiltinGameRounds(), BuiltinGameRoundCount(), 3);
    assert(b3.pool == BuiltinGameRounds() + 4 && b3.count == 4 && b3.rounds == 4);
    GameSession s3;
    GameOutput out{};
    assert(s3.Start(b3.pool, b3.count, kBuiltinGameId, 4242, b3.rounds, 0, &out));
    assert(s3.Result().rounds == 4 && s3.Current().kind == GameKind::Count);

    // Small custom pack fallback: never starves rounds when bank_count < 2 * rounds.
    const StarCardPool tiny = SelectPoolForStars(BuiltinGameRounds(), 5, 3);
    assert(tiny.count == 4 && tiny.pool == BuiltinGameRounds() + 1 && tiny.rounds == 4);
    const StarCardPool empty = SelectPoolForStars(nullptr, 0, 3);
    assert(empty.pool == nullptr && empty.count == 0 && empty.rounds == 4);

    // Live Clock and Weather pools honour stars (4 distinct valid rounds at 3 stars).
    for (uint8_t stars : {uint8_t{0}, uint8_t{1}, uint8_t{2}, uint8_t{3}}) {
        for (uint8_t hour = 0; hour < 24; ++hour) {
            GameRound clock_rounds[4]{};
            const size_t cn = BuildClockPool(true, hour, 35, stars, clock_rounds);
            assert(cn == (stars >= 3 ? 4u : 3u));
            std::set<uint16_t> seen_q;
            for (size_t k = 0; k < cn; ++k) {
                assert(GameRoundValid(clock_rounds[k]));
                assert(seen_q.insert(clock_rounds[k].question_art).second);
            }
        }
        for (int temp : {120, 220, 300}) {
            GameRound weather_rounds[4]{};
            const size_t wn = BuildWeatherPool(true, temp, stars, weather_rounds);
            assert(wn == (stars >= 3 ? 4u : 3u));
            std::set<uint16_t> seen_q;
            for (size_t k = 0; k < wn; ++k) {
                assert(GameRoundValid(weather_rounds[k]));
                assert(seen_q.insert(weather_rounds[k].question_art).second);
            }
        }
    }
}

// ---- 2. PlaySession automatic progression (Memory4 -> 6 cards, Maze -> 6x5) ----

void TestPlaySessionProgression() {
    static_assert(PlaySession::kMaxCells >= 30, "6x5 maze cells");

    // Memory4: 0..1 stars -> 2 pairs (2x2 = 4 cards); 2..3 stars -> 3 pairs
    // (3x2 = 6 cards), while keeping Memory4's own game_id (21) so completing
    // a 2-star Memory4 earns its 3rd star.
    for (uint8_t stars : {uint8_t{0}, uint8_t{1}, uint8_t{2}, uint8_t{3}}) {
        PlaySession a, b;
        GameOutput oa{}, ob{};
        assert(a.Start(PlayGame::Memory4, 777, 1000, &oa, stars));
        assert(b.Start(PlayGame::Memory4, 777, 1000, &ob, stars));
        assert(a.View() == b.View());
        const uint8_t expected_pairs = stars >= 2 ? 3 : 2;
        assert(a.Result().game_id == 21);
        assert(a.Result().rounds == expected_pairs);
        assert(a.Cols() == (expected_pairs == 2 ? 2 : 3) && a.Rows() == 2);

        // Play all pairs to completion on the promoted 6-card board.
        if (stars == 2) {
            uint32_t now = 1000;
            for (uint8_t p = 0; p < expected_pairs; ++p) {
                uint8_t first = 0;
                while (a.View().cells[first] & 0xC0) ++first;
                while (a.View().cursor < first) a.Input(GameInput::Down, now += 20);
                while (a.View().cursor > first) a.Input(GameInput::Up, now += 20);
                assert(!a.Input(GameInput::Press, now += 20).right);
                uint8_t partner = 0;
                for (uint8_t c = 0; c < 6; ++c)
                    if (c != first && (a.View().cells[c] & 0x1F) == (a.View().cells[first] & 0x1F))
                        partner = c;
                while (a.View().cursor < partner) a.Input(GameInput::Down, now += 20);
                while (a.View().cursor > partner) a.Input(GameInput::Up, now += 20);
                assert(a.Input(GameInput::Press, now += 20).right);
                now += PlaySession::kRightMs;
                a.Tick(now);
            }
            assert(a.Result().end == GameEnd::Completed && a.Result().correct == 3);
            MemoryEvent ev{};
            assert(GameCompletedMemoryEvent(a.Result(), 10, 500, &ev) && ev.option == 21);
        }
    }

    // Default overload (no stars arg) matches stars = 0.
    PlaySession def, zero;
    GameOutput od{}, oz{};
    assert(def.Start(PlayGame::Maze, 99, 1000, &od));
    assert(zero.Start(PlayGame::Maze, 99, 1000, &oz, 0));
    assert(def.View() == zero.View() && def.Cols() == 4 && def.Rows() == 3);

    // Maze: 0..1 stars -> (4x3, 5x4); 2..3 stars -> (5x4, 6x5 = 30 cells).
    for (uint8_t stars : {uint8_t{1}, uint8_t{2}, uint8_t{3}}) {
        for (uint32_t seed = 1; seed <= (stars == 2 ? 200u : 20u); ++seed) {
            PlaySession m;
            GameOutput out{};
            assert(m.Start(PlayGame::Maze, seed, 1000, &out, stars));
            const bool promoted = stars >= 2;
            assert(m.Cols() == (promoted ? 5 : 4) && m.Rows() == (promoted ? 4 : 3));
            assert(m.Goal() < m.Cols() * m.Rows() && MazeSteps(m) >= 4);
            assert(m.Walls(30) == 0 && m.Walls(255) == 0);  // out-of-range safe

            // Walk round 1 to reach round 2 (6x5 when promoted) and verify spanning tree.
            uint32_t now = 1000;
            while (m.Pos() != m.Goal()) {
                assert(m.OnGesture(NextMazeTilt(m), now += 300).redraw);
                if (m.Pos() != m.Goal()) m.OnGesture(Gesture::Level, now += 300);
            }
            now += PlaySession::kRightMs;
            m.Tick(now);
            assert(m.Cols() == (promoted ? 6 : 5) && m.Rows() == (promoted ? 5 : 4));
            const int total = m.Cols() * m.Rows();
            if (promoted) assert(total == 30);
            assert(m.Goal() != 0 && m.Goal() < total && MazeSteps(m) >= 5);

            int passages = 0;
            for (int cell = 0; cell < total; ++cell) {
                const uint8_t w = m.Walls(static_cast<uint8_t>(cell));
                assert(w != 0);
                const int r = cell / m.Cols(), c = cell % m.Cols();
                if (w & 2) {
                    assert(c + 1 < m.Cols() && (m.Walls(static_cast<uint8_t>(cell + 1)) & 8));
                    ++passages;
                }
                if (w & 4) {
                    assert(r + 1 < m.Rows() && (m.Walls(static_cast<uint8_t>(cell + m.Cols())) & 1));
                    ++passages;
                }
            }
            assert(passages == total - 1);

            if (seed == 1) {
                // Finish round 2 too and render the 6x5 board.
                const MonoFrame f6x5 = [&]() {
                    MonoFrame frame;
                    SceneComposer::Render(MakeGameScene(m.View()), frame);
                    AssertStatusCornersClear(frame);
                    return frame;
                }();
                int ink = 0;
                for (int y = SceneComposer::kGameRailTop; y < MonoFrame::kHeight; ++y)
                    for (int x = 200; x < 600; ++x) ink += f6x5.IsBlack(x, y);
                assert(ink > 800);

                while (m.Pos() != m.Goal()) {
                    assert(m.OnGesture(NextMazeTilt(m), now += 300).redraw);
                    if (m.Pos() != m.Goal()) m.OnGesture(Gesture::Level, now += 300);
                }
                now += PlaySession::kRightMs;
                assert(m.Tick(now).finished && m.Result().end == GameEnd::Completed);
                MemoryEvent ev{};
                assert(GameCompletedMemoryEvent(m.Result(), 11, 500, &ev) && ev.option == 23);
            }
        }
    }
}

// ---- 3. GameMenu stars & 4. stars_draw_v9.inc scene regions ----

void TestMenuStarsAndDrawing() {
    // Every starred GameChoice maps to a valid StarSlotOfGameId; non-starred
    // cards (categories, album, courses, parrot, songs, care) map to 0.
    for (const Activity& a : kActivities) {
        const uint16_t gid = GameMemoryIdOfChoice(a.id);
        if (a.group == ActivityGroup::Care || a.category == ActivityCategory::Album ||
            PilotCourseOf(a.id) != PilotCourse::Boot || a.id == GameChoice::Parrot ||
            a.id == GameChoice::Songs) {
            assert(gid == 0);
        } else {
            assert(gid != 0);
            if (gid < 40) assert(StarSlotOfGameId(gid) >= 0);
            else assert(StarSlotOfGameId(gid) == -1);  // ledger v5 1924 B frozen
        }
    }

    CareStore care{};
    care.NoteGameCompleted(1, 1000, 10);   // Quiz: 1 star
    care.NoteGameCompleted(28, 1001, 10);  // Shapes: 2 stars
    care.NoteGameCompleted(28, 1002, 10);
    care.NoteGameCompleted(29, 1003, 10);  // Counting: 3 stars (clamped even after extra win)
    care.NoteGameCompleted(29, 1004, 10);
    care.NoteGameCompleted(29, 1005, 10);
    care.NoteGameCompleted(29, 1006, 10);
    care.NoteGameCompleted(2, 1007, 10);   // Candle: 1 star
    assert(care.GameStars(1) == 1 && care.GameStars(28) == 2 && care.GameStars(29) == 3);

    GameMenu menu;
    menu.SetRecommendation({GameChoice::Counting, GameChoice::Parrot, GameChoice::Quiz});
    menu.SetCourseAvailability(PilotCourseBit(PilotCourse::PostOffice));
    menu.SetGameStars([&care](uint16_t id) { return care.GameStars(id); });

    // Top level (Today, Brain, English, Courses, ... and Album leaf): always 0 stars.
    menu.Start(0);
    for (int step = 0; step < 7; ++step) {
        assert((menu.View().option_stars == std::array<uint8_t, 3>{0, 0, 0}));
        menu.Input(GameInput::Down, static_cast<uint32_t>(10 + step));
    }

    // Today's pick page: Counting (3), Parrot (0), Quiz (1).
    menu.Start(0, 0);
    menu.Input(GameInput::Press, 100);
    assert(menu.Level() == MenuLevel::Games && menu.Category() == ActivityCategory::Today);
    assert((menu.View().option_stars == std::array<uint8_t, 3>{3, 0, 1}));

    // Brain page ("思维课"): first three are Quiz (1), Counting (3), CountCompare (0);
    // Shapes (2) carries its stars too, and merged KPG1 courses show 0 legacy stars.
    menu.Start(200, 1);
    menu.Input(GameInput::Press, 210);
    assert(menu.Category() == ActivityCategory::Brain);
    const GameView brain_view = menu.View();
    assert((brain_view.option_stars == std::array<uint8_t, 3>{1, 3, 0}));
    assert(menu.StarsOf(GameChoice::Counting) == 3 && menu.StarsOf(GameChoice::Shapes) == 2 &&
           menu.StarsOf(GameChoice::Quiz) == 1 && menu.StarsOf(GameChoice::PostOffice) == 0);

    // Merged KPG1 course opened inside Brain shows 0 legacy stars.
    menu.StartOn(300, GameChoice::PostOffice);
    assert(menu.Category() == ActivityCategory::Brain);
    assert(menu.StarsOf(GameChoice::PostOffice) == 0);

    // Sound page: Candle (1), Clap (0), Parrot (0), Songs (0).
    menu.StartOn(400, GameChoice::Parrot);
    assert(menu.Category() == ActivityCategory::Sound);
    assert(menu.StarsOf(GameChoice::Candle) == 1 && menu.StarsOf(GameChoice::Parrot) == 0 &&
           menu.StarsOf(GameChoice::Songs) == 0);

    // Care menu: flat, always 0 stars.
    menu.Start(500, 0, ActivityGroup::Care);
    assert((menu.View().option_stars == std::array<uint8_t, 3>{0, 0, 0}));

    // Drawing: 0, 1, 2, 3 stars on each card are pairwise distinct, stay strictly
    // inside that card [x, x + 238) x [308, 468), never touch status corners or
    // above kGameRailTop, and work both with and without the highlight frame.
    for (uint8_t card = 0; card < 3; ++card) {
        const int card_x = 400 + (static_cast<int>(card) - 1) * 258 - 119;
        for (uint8_t hi : {uint8_t{0}, uint8_t{1}}) {
            std::array<MonoFrame, 4> frames{};
            for (uint8_t s = 0; s <= 3; ++s) {
                GameView v{};
                v.option_count = 3;
                v.highlight = hi ? card : static_cast<uint8_t>((card + 1) % 3);
                v.question_art = static_cast<uint16_t>(GameArt::Heart);
                v.options = {static_cast<uint16_t>(GameArt::Star),
                             static_cast<uint16_t>(GameArt::Triangle),
                             static_cast<uint16_t>(GameArt::Dots3)};
                v.option_stars[card] = s;
                SceneComposer::Render(MakeGameScene(v), frames[s]);
                AssertStatusCornersClear(frames[s]);
            }
            for (uint8_t s = 1; s <= 3; ++s) {
                int x0 = 0, y0 = 0, x1 = 0, y1 = 0;
                const int diff = DiffBounds(frames[s - 1], frames[s], &x0, &y0, &x1, &y1);
                assert(diff > 40);
                if (s < 3) {
                    // 1 and 2 stars only touch the card's top-right corner.
                    assert(x0 >= card_x + 130 && x1 < card_x + 238);
                    assert(y0 >= 308 && y1 < 362);
                } else {
                    // 3rd star + double gold border stay strictly inside the card rect,
                    // adding substantial border ink (> 1000 px).
                    assert(diff > 1000);
                    assert(x0 >= card_x && x1 < card_x + 238);
                    assert(y0 >= 308 && y1 < 468);
                    assert(y0 >= SceneComposer::kGameRailTop);
                }
            }
        }
    }

    // RefreshPlanner and PetRefreshGate treat option_stars updates as rail-only partials.
    GameView plain = brain_view;
    plain.option_stars = {0, 0, 0};
    assert(plain != brain_view && plain.RailDiffers(brain_view) && !plain.QuestionDiffers(brain_view));
    RefreshPlanner planner;
    const SceneModel m0 = MakeGameScene(plain), m1 = MakeGameScene(brain_view);
    assert(planner.Plan(m0) == RefreshMode::Full);
    planner.Completed(m0, RefreshMode::Full, true);
    assert(planner.Plan(m1) == RefreshMode::Partial);
    planner.Completed(m1, RefreshMode::Partial, true);
    assert(planner.RailPartials() == 1 && planner.PetPartials() == 0);
    PetRefreshGate gate(0);
    SceneModel out_scene{};
    assert(gate.Request(m0) && gate.Acquire(0, &out_scene));
    gate.Complete(true, 0);
    assert(gate.Request(m1));
}

// ---- 5. GrowthStage + PetAtomicLedger end-to-end ----

void TestGrowthStageAndLedgerStars() {
    // 4-arg GrowthScore stays backward-compatible; 5th arg adds stars monotonically.
    assert(GrowthScore(7, 3, 5, 25) == GrowthScore(7, 3, 5, 25, 0));
    assert(GrowthScore(7, 3, 5, 25, 6) == GrowthScore(7, 3, 5, 25, 0) + 6);

    FakeNvs nvs;
    PetAtomicLedger ledger(nvs);
    assert(ledger.Load() == PetAtomicLedger::LoadResult::Empty);
    assert(ledger.InitializeFresh());
    ledger.SetProjection(false);

    uint64_t next_id = 1;
    auto play_device = [&](uint16_t game_id, uint32_t day) {
        MemoryEvent e{};
        e.id = next_id++;
        e.kind = MemoryEventKind::GameCompleted;
        e.source = MemorySource::Device;
        e.day = day;
        e.option = game_id;
        return ledger.RecordMemory(e, day * 1440u + 600);
    };

    // Voice and Network never write GAME_COMPLETED or advance stars / NVS.
    const int writes_before = nvs.writes;
    for (MemorySource bad : {MemorySource::Voice, MemorySource::Network}) {
        MemoryEvent e{};
        e.id = next_id++;
        e.kind = MemoryEventKind::GameCompleted;
        e.source = bad;
        e.day = 100;
        e.option = 21;
        assert(ledger.RecordMemory(e, 100 * 1440u + 600) == CommitResult::Rejected);
    }
    assert(nvs.writes == writes_before);
    assert(ledger.Care().TotalStars() == 0 && ledger.Care().GameStars(21) == 0);

    // Completing Memory4 (21) four times on day 100 advances stars 0 -> 1 -> 2 -> 3 -> 3:
    // win 1 adds active_day (+1) + game (+1) + star (+1) = +3;
    // wins 2..3 add game (+1) + star (+1) = +2; win 4 adds game (+1) + star (+0) = +1.
    uint32_t prev_score = GrowthScoreNow(ledger.Care(), ledger.Memory());
    for (int win = 1; win <= 4; ++win) {
        assert(play_device(21, 100) == CommitResult::Committed);
        const uint8_t want_stars = static_cast<uint8_t>(std::min(win, 3));
        assert(ledger.Care().GameStars(21) == want_stars);
        const uint32_t score = GrowthScoreNow(ledger.Care(), ledger.Memory());
        const uint32_t delta = win == 1 ? 3u : (win <= 3 ? 2u : 1u);
        assert(score == prev_score + delta);
        prev_score = score;
    }

    // Earning stars across distinct games reaches TenStars sticker AND Stage 1 faster
    // than games alone, and GrewOn announces only on the day/next-morning window.
    const uint16_t ids[] = {1, 2, 3, 4, 22, 23, 24, 25, 26, 27};
    uint32_t grew_day = 0;
    for (size_t i = 0; i < sizeof(ids) / sizeof(ids[0]); ++i) {
        const uint32_t day = static_cast<uint32_t>(101 + i);
        const uint8_t stage_before = GrowthStageNow(ledger.Care(), ledger.Memory());
        assert(play_device(ids[i], day) == CommitResult::Committed);
        const uint8_t stage_after = GrowthStageNow(ledger.Care(), ledger.Memory());
        assert(stage_after >= stage_before);
        if (stage_before == 0 && stage_after == 1) {
            grew_day = day;
            assert(GrewOn(ledger.Care(), ledger.Memory(), day, false) == 1);
            assert(GrewOn(ledger.Care(), ledger.Memory(), day + 1, true) == 1);
            assert(GrewOn(ledger.Care(), ledger.Memory(), day + 2, true) == 0);
        }
    }
    assert(grew_day != 0);
    assert(ledger.Care().TotalStars() >= 10);
    assert((ledger.Care().Stickers() & StickerBit(Sticker::TenStars)) != 0);

    // Reload from simulated NVS: stars and derived stage survive reboot identically.
    PetAtomicLedger reloaded(nvs);
    assert(reloaded.Load() == PetAtomicLedger::LoadResult::Ready);
    assert(reloaded.Care().TotalStars() == ledger.Care().TotalStars());
    assert(GrowthScoreNow(reloaded.Care(), reloaded.Memory()) ==
           GrowthScoreNow(ledger.Care(), ledger.Memory()));
    assert(GrowthStageNow(reloaded.Care(), reloaded.Memory()) ==
           GrowthStageNow(ledger.Care(), ledger.Memory()));

    // Parent wipe resets both stars and growth stage back to 0.
    MemoryEvent wipe{};
    wipe.id = next_id++;
    wipe.kind = MemoryEventKind::MemoryCleared;
    wipe.source = MemorySource::Parent;
    wipe.day = 200;
    assert(ledger.RecordMemory(wipe, 200 * 1440u) == CommitResult::Committed);
    assert(ledger.Care().TotalStars() == 0);
    assert(GrowthScoreNow(ledger.Care(), ledger.Memory()) == 0);
    assert(GrowthStageNow(ledger.Care(), ledger.Memory()) == 0);
}

}  // namespace

int main() {
    TestCardGameProgression();
    TestPlaySessionProgression();
    TestMenuStarsAndDrawing();
    TestGrowthStageAndLedgerStars();
    std::puts("test_v9_2b_stars: ok");
    return 0;
}
