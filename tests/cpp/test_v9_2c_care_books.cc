// V9 Batch 2 slice 2C:
//   C2 tooth-brushing / hand-washing ledger commit + habit check-in link
//   C5 Sunday bedtime diary page 2 ("this week" 7x4 grid + deterministic lines)
//   B2 branching-book ending index / Explorer sticker + SeriesFinished / SeriesDone
//   B4 bedtime book picker + 3-card Bedsong ritual -> bedtime reader -> sleep
#include "kid_app/book_reader.h"
#include "kid_app/book_shelf.h"
#include "kid_app/care_calendar.h"
#include "kid_app/care_phrases.h"
#include "kid_app/care_session.h"
#include "kid_app/care_store.h"
#include "kid_app/content_pack_reader.h"
#include "kid_app/memory_store.h"
#include "kid_app/pet_atomic_ledger.h"
#include "kid_app/refresh_planner.h"
#include "kid_app/routine_timer.h"
#include "kid_app/rtc_clock.h"
#include "kid_app/scene_model.h"
#include "kid_app/story_pack_file_port.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

using namespace kid_app;

namespace {

#define CHECK(cond)                                                           \
    do {                                                                      \
        if (!(cond)) {                                                        \
            std::fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__,       \
                         __LINE__, #cond);                                    \
            std::exit(1);                                                     \
        }                                                                     \
    } while (0)

class FakeLedgerStore final : public PetAtomicLedger::Store {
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
    size_t lengths[2]{};
    Blob slots[2]{};
    int writes = 0;
};

struct TestLedger {
    FakeLedgerStore disk{};
    PetAtomicLedger ledger{disk};
    uint64_t next_id = 1;

    TestLedger() {
        ledger.SetProjection(false);
        CHECK(ledger.Load() == PetAtomicLedger::LoadResult::Empty);
        CHECK(ledger.InitializeFresh());
    }
    uint64_t NextId() { return (uint64_t{1} << 63) | (next_id++); }
};

CivilTime MakeCivil(uint16_t y, uint8_t m, uint8_t d, uint8_t h = 20, uint8_t min = 0) {
    CivilTime t{};
    t.year = y;
    t.month = m;
    t.day = d;
    t.hour = h;
    t.minute = min;
    return CivilFromEpoch(EpochFromCivil(t));
}

int DiffRows(const SceneModel& a, const SceneModel& b, int* top, int* bottom) {
    static MonoFrame fa, fb;
    SceneComposer::Render(a, fa);
    SceneComposer::Render(b, fb);
    int n = 0;
    *top = MonoFrame::kHeight;
    *bottom = -1;
    for (int y = 0; y < MonoFrame::kHeight; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            if (fa.IsBlack(x, y) == fb.IsBlack(x, y)) continue;
            ++n;
            if (y < *top) *top = y;
            if (y > *bottom) *bottom = y;
        }
    }
    return n;
}

void AssertCornersClear(const SceneModel& m) {
    static MonoFrame f;
    SceneComposer::Render(m, f);
    for (int y = 0; y < SceneComposer::kStatusBottom; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            CHECK(!SceneComposer::InStatusBox(x, y) || !f.IsBlack(x, y));
        }
    }
}

ShelfBook MakeShelfBook(const char* id, uint16_t content_id, uint8_t pages, uint8_t questions,
                        bool branching = false, uint16_t series_id = 0, uint16_t series_idx = 0,
                        uint8_t series_count = 0) {
    ShelfBook b{};
    std::snprintf(b.id, sizeof(b.id), "%s", id);
    b.entry.content_id = content_id;
    b.entry.series_id = series_id;
    b.entry.series_index = series_idx;
    b.series_count = series_count;
    b.page_count = pages;
    b.question_count = questions;
    b.branching = branching;
    return b;
}

// ---- 1. C2: ToothBrushed / HandWashed ledger + habit check-in link ---------

void TestC2RoutineCareAndHabitLink() {
    static_assert(RoutineCareEventKind(RoutineKind::Brush) == CareEventKind::ToothBrushed, "");
    static_assert(RoutineCareEventKind(RoutineKind::Wash) == CareEventKind::HandWashed, "");
    static_assert(RoutineMatchingHabit(RoutineKind::Brush) == Habit::BrushTeeth, "");
    static_assert(RoutineMatchingHabit(RoutineKind::Wash) == Habit::WashHands, "");
    static_assert(RoutineLinksHabit(RoutineKind::Brush, Habit::BrushTeeth, false, true), "");
    static_assert(!RoutineLinksHabit(RoutineKind::Brush, Habit::BrushTeeth, true, true), "");
    static_assert(!RoutineLinksHabit(RoutineKind::Brush, Habit::BrushTeeth, false, false), "");
    static_assert(!RoutineLinksHabit(RoutineKind::Brush, Habit::WashHands, false, true), "");
    static_assert(RoutineLinksHabit(RoutineKind::Wash, Habit::WashHands, false, true), "");

    TestLedger env;
    const CivilTime day1 = MakeCivil(2026, 11, 2, 20, 0);
    const uint32_t min1 = CareMinute(day1, true);
    const uint32_t d1 = CareDay(min1);

    // Parent sets Habit::BrushTeeth.
    CareEvent set_habit{};
    set_habit.id = env.NextId();
    set_habit.kind = CareEventKind::HabitSet;
    set_habit.source = MemorySource::Parent;
    set_habit.option = static_cast<uint16_t>(Habit::BrushTeeth);
    CHECK(env.ledger.RecordCare(set_habit) == CommitResult::Committed);

    // Stopping early: no record, no habit prompt, no NVS write.
    {
        RoutineTimer early;
        RoutineOutput out{};
        CHECK(early.Open(RoutineKind::Brush, 0, false, &out, /*habit_link=*/true));
        early.Input(GameInput::Press, 100);
        out = early.Input(GameInput::Long, 30000);
        CHECK(out.leave && !out.completed && !out.prompt_habit && !out.tick_habit);
        RoutineCareRecord rec{};
        CHECK(!early.TakeRecord(&rec));
    }

    // Incomplete or zero-id records are rejected by RoutineCareEvent.
    {
        CareEvent bad{};
        CHECK(!RoutineCareEvent({RoutineKind::Brush, 60}, env.NextId(), min1, &bad));
        CHECK(!RoutineCareEvent({RoutineKind::Brush, 120}, 0, min1, &bad));
    }

    // Voice / Network sources are strictly rejected by the ledger guard.
    for (MemorySource src : {MemorySource::Voice, MemorySource::Network, MemorySource::DialChoice,
                             MemorySource::Parent}) {
        const int writes_before = env.disk.writes;
        CareEvent forged{};
        forged.id = env.NextId();
        forged.kind = CareEventKind::ToothBrushed;
        forged.source = src;
        forged.minute = min1;
        CHECK(env.ledger.RecordCare(forged) == CommitResult::Rejected);
        forged.id = env.NextId();
        forged.kind = CareEventKind::HandWashed;
        CHECK(env.ledger.RecordCare(forged) == CommitResult::Rejected);
        CHECK(env.disk.writes == writes_before);
    }

    // Natural brush completion + pressing dial on Praise confirms HabitDone too.
    {
        const bool link = RoutineLinksHabit(RoutineKind::Brush, env.ledger.Care().GetHabit().habit,
                                            env.ledger.Care().GetHabit().last_day == d1, true);
        CHECK(link);
        RoutineTimer r;
        RoutineOutput rout{};
        CHECK(r.Open(RoutineKind::Brush, 0, false, &rout, link));
        r.Input(GameInput::Press, 1000);
        rout = r.Tick(1000 + RoutineTimer::kBrushMs);
        CHECK(rout.completed && !rout.leave);

        RoutineCareRecord rec{};
        CHECK(r.TakeRecord(&rec));
        CareEvent ce{};
        CHECK(RoutineCareEvent(rec, env.NextId(), min1, &ce));
        uint32_t news = 0;
        CHECK(env.ledger.RecordCare(ce, &news) == CommitResult::Committed);
        CHECK((news & StickerBit(Sticker::FirstTooth)) != 0);
        CHECK(env.ledger.Care().ToothBrushes() == 1);
        CHECK(env.ledger.Care().ToothStreak() == 1);
        CHECK((env.ledger.Care().WeekMaskOn(d1) & kWeekCare) != 0);

        // Child presses the dial on the Praise screen -> hands off and ticks Habit.
        rout = r.Input(GameInput::Press, 2000 + RoutineTimer::kBrushMs);
        CHECK(rout.leave && rout.tick_habit && !rout.prompt_habit);

        CareContext hctx{};
        hctx.temperament = Temperament::Gentle;
        hctx.habit = env.ledger.Care().GetHabit().habit;
        hctx.habit_done_today = env.ledger.Care().GetHabit().last_day == d1;
        hctx.clock_known = true;
        CareSession hs;
        CareOutput cout{};
        CHECK(hs.Start(CareKind::Habit, hctx, 3000, &cout));
        cout = hs.Input(GameInput::Press, 3010);
        CHECK(cout.record && cout.event.kind == CareEventKind::HabitDone);
        cout.event.id = env.NextId();
        cout.event.minute = min1;
        CHECK(env.ledger.RecordCare(cout.event) == CommitResult::Committed);
        cout = hs.Confirm(true, 3020);
        CHECK(cout.clip == CarePhraseId(CareLine::HabitTicked, 0, Temperament::Gentle));
        CHECK(env.ledger.Care().GetHabit().streak == 1);
        CHECK((env.ledger.Care().WeekMaskOn(d1) & kWeekHabit) != 0);
    }

    // Already ticked today -> next routine has habit_link = false; Praise ends quietly.
    {
        const bool link = RoutineLinksHabit(RoutineKind::Brush, env.ledger.Care().GetHabit().habit,
                                            env.ledger.Care().GetHabit().last_day == d1, true);
        CHECK(!link);
        RoutineTimer r;
        r.Open(RoutineKind::Wash, 0, false, nullptr, false);
        r.Input(GameInput::Press, 0);
        CHECK(r.Tick(RoutineTimer::kWashMs).completed);
        RoutineCareRecord rec{};
        CHECK(r.TakeRecord(&rec));
        CareEvent ce{};
        CHECK(RoutineCareEvent(rec, env.NextId(), min1 + 10, &ce));
        CHECK(env.ledger.RecordCare(ce) == CommitResult::Committed);
        CHECK(env.ledger.Care().HandWashes() == 1);
        const RoutineOutput end = r.Tick(RoutineTimer::kWashMs + RoutineTimer::kPraiseMs);
        CHECK(end.leave && !end.prompt_habit && !end.tick_habit);
    }

    // Praise timeout with habit_link = true sets prompt_habit (enter CareKind::Habit waiting).
    {
        RoutineTimer r;
        r.Open(RoutineKind::Wash, 0, false, nullptr, true);
        r.Input(GameInput::Press, 0);
        CHECK(r.Tick(RoutineTimer::kWashMs).completed);
        const RoutineOutput end = r.Tick(RoutineTimer::kWashMs + RoutineTimer::kPraiseMs);
        CHECK(end.leave && end.prompt_habit && !end.tick_habit);
    }

    // Long press or Interrupt during Praise cancels the habit prompt cleanly.
    {
        RoutineTimer r;
        r.Open(RoutineKind::Wash, 0, false, nullptr, true);
        r.Input(GameInput::Press, 0);
        CHECK(r.Tick(RoutineTimer::kWashMs).completed);
        const RoutineOutput held = r.Input(GameInput::Long, RoutineTimer::kWashMs + 500);
        CHECK(held.leave && !held.prompt_habit && !held.tick_habit);
    }

    // 7 consecutive days of tooth brushing unlock Sticker::Tooth7.
    for (uint32_t offset = 1; offset < 7; ++offset) {
        CareEvent ce{};
        ce.id = env.NextId();
        ce.kind = CareEventKind::ToothBrushed;
        ce.source = MemorySource::Device;
        ce.minute = min1 + offset * 1440u;
        uint32_t news = 0;
        CHECK(env.ledger.RecordCare(ce, &news) == CommitResult::Committed);
        if (offset == 6) CHECK((news & StickerBit(Sticker::Tooth7)) != 0);
    }
    CHECK(env.ledger.Care().ToothStreak() == 7);
}

// ---- 2. C5: Sunday weekly review ("this week" page 2 + drawing) ------------

void TestC5SundayWeeklyReview() {
    // 2026-11-02 is Monday .. 2026-11-08 is Sunday.
    for (uint8_t d = 2; d <= 7; ++d) {
        CivilTime raw{};
        raw.year = 2026;
        raw.month = 11;
        raw.day = d;
        raw.hour = 20;
        CHECK(!IsSunday(raw, true));
    }
    CivilTime sun_raw{};
    sun_raw.year = 2026;
    sun_raw.month = 11;
    sun_raw.day = 8;
    sun_raw.hour = 20;
    CHECK(IsSunday(sun_raw, true));
    CHECK(!IsSunday(sun_raw, false));

    TestLedger env;
    const uint32_t sun_min = CareMinute(sun_raw, true);
    const uint32_t sun_day = CareDay(sun_min);

    // Empty Sunday review: quiet line, deterministic.
    WeeklyReview empty_w = MakeWeeklyReview(env.ledger.Care(), sun_raw, true);
    CHECK(empty_w.enabled && empty_w.sunday == sun_day && !empty_w.Any());
    uint16_t lines_a[kMaxDiaryLines]{}, lines_b[kMaxDiaryLines]{};
    const size_t na = ComposeWeeklyReview(empty_w, Temperament::Curious, lines_a, kMaxDiaryLines);
    const size_t nb = ComposeWeeklyReview(empty_w, Temperament::Curious, lines_b, kMaxDiaryLines);
    CHECK(na == 3 && na == nb && std::memcmp(lines_a, lines_b, na * sizeof(uint16_t)) == 0);
    CHECK(lines_a[1] == CarePhraseId(CareLine::WeekQuiet, 0, Temperament::Curious));

    // Populate activities across [sun_day - 6 .. sun_day].
    CareEvent set_h{};
    set_h.id = env.NextId();
    set_h.kind = CareEventKind::HabitSet;
    set_h.source = MemorySource::Parent;
    set_h.option = static_cast<uint16_t>(Habit::ReadBook);
    CHECK(env.ledger.RecordCare(set_h) == CommitResult::Committed);

    for (uint32_t i = 0; i < 6; ++i) {  // 6 days of meals -> bucket 3
        CareEvent f{};
        f.id = env.NextId();
        f.kind = CareEventKind::Fed;
        f.source = MemorySource::DialChoice;
        f.minute = (sun_day - 6u + i) * 1440u + 480u;
        f.option = 1;
        CHECK(env.ledger.RecordCare(f) == CommitResult::Committed);
    }
    for (uint32_t i = 0; i < 4; ++i) {  // 4 days of care -> bucket 2
        CareEvent b{};
        b.id = env.NextId();
        b.kind = CareEventKind::ToothBrushed;
        b.source = MemorySource::Device;
        b.minute = (sun_day - 5u + i) * 1440u + 500u;
        CHECK(env.ledger.RecordCare(b) == CommitResult::Committed);
    }
    for (uint32_t i = 0; i < 2; ++i) {  // 2 days of games -> bucket 1
        MemoryEvent g{};
        g.id = env.NextId();
        g.kind = MemoryEventKind::GameCompleted;
        g.source = MemorySource::Device;
        g.day = sun_day - 1u + i;
        g.option = 21;
        CHECK(env.ledger.RecordMemory(g, g.day * 1440u + 600u) == CommitResult::Committed);
    }
    {  // 1 day of habit on Sunday -> bucket 1
        CareEvent h{};
        h.id = env.NextId();
        h.kind = CareEventKind::HabitDone;
        h.source = MemorySource::DialChoice;
        h.minute = sun_min;
        CHECK(env.ledger.RecordCare(h) == CommitResult::Committed);
    }

    const WeeklyReview w = MakeWeeklyReview(env.ledger.Care(), sun_raw, true);
    CHECK(w.enabled && w.Any());
    CHECK(w.eat_days == 6 && w.care_days == 4 && w.play_days == 2 && w.habit_days == 1);
    CHECK(WeekDayBucket(w.eat_days) == 3 && WeekDayBucket(w.care_days) == 2 &&
           WeekDayBucket(w.play_days) == 1 && WeekDayBucket(w.habit_days) == 1);
    CHECK((w.days[6] & (kWeekPlay | kWeekHabit)) == (kWeekPlay | kWeekHabit));

    for (Temperament t : {Temperament::Curious, Temperament::Gentle, Temperament::Lively}) {
        uint16_t ids[kMaxDiaryLines]{};
        const size_t n = ComposeWeeklyReview(w, t, ids, kMaxDiaryLines);
        CHECK(n == 6);
        for (size_t i = 0; i < n; ++i) CHECK(FindCarePhrase(ids[i]) != nullptr);
    }

    // Session paging on Sunday: page 0 -> page 1 (week_lines) -> back/forward -> Bedsong/Lull.
    CareContext ctx{};
    ctx.temperament = Temperament::Lively;
    ctx.day = sun_day;
    ctx.lullaby = true;
    ctx.week = w;
    CareSession s;
    CareOutput out{};
    CHECK(s.Start(CareKind::Diary, ctx, 0, &out));
    CHECK(s.View().page == 0 && s.View().pages == 2);
    out = s.Input(GameInput::Press, 100);
    CHECK(!out.finished && out.redraw && out.week_lines && !out.record);
    CHECK(s.View().page == 1 && s.View().week == w.days);
    // Dial Up goes back to today's page; timeout on page 0 advances to page 1, then finishes.
    out = s.Input(GameInput::Up, 200);
    CHECK(!out.finished && s.View().page == 0);
    out = s.Tick(200 + 45000);
    CHECK(!out.finished && out.week_lines && s.View().page == 1);
    out = s.Input(GameInput::Press, 46000);
    CHECK(out.finished && out.next == CareKind::Bedsong && !out.record);

    // Drawing & ePaper region rules: corners clear, every one of the 28 cells draws distinctly.
    SceneModel p0{};
    p0.kind = SceneKind::Care;
    p0.care.kind = CareKind::Diary;
    p0.care.pages = 2;
    p0.care.page = 0;
    AssertCornersClear(p0);

    SceneModel base_week = p0;
    base_week.care.page = 1;
    AssertCornersClear(base_week);

    int top = 0, bottom = 0;
    CHECK(DiffRows(p0, base_week, &top, &bottom) > 200);

    RefreshPlanner planner;
    planner.Completed(p0, RefreshMode::Full, true);
    CHECK(planner.Plan(base_week) == RefreshMode::Partial);
    planner.Completed(base_week, RefreshMode::Partial, true);
    CHECK(planner.PetPartials() == 1 && planner.RailPartials() == 0);

    for (uint8_t col = 0; col < kWeekDays; ++col) {
        for (uint8_t bit : {kWeekEat, kWeekCare, kWeekPlay, kWeekHabit}) {
            SceneModel one = base_week;
            one.care.week[col] = bit;
            AssertCornersClear(one);
            CHECK(DiffRows(base_week, one, &top, &bottom) > 20);
        }
    }
    SceneModel full_week = base_week;
    for (uint8_t& m : full_week.care.week) m = kWeekAllBits;
    AssertCornersClear(full_week);
}

// ---- 3. B2: Branching endings (Explorer) & full series (SeriesDone) --------

void TestB2ReadingAchievements(const std::string& branch_dir, const std::string& series_dir) {
    TestLedger env;
    const uint32_t min = CareMinute(MakeCivil(2026, 11, 5, 18, 0), true);
    const uint32_t day = CareDay(min);

    // Load the real KPB2 v3 branch test book (content_id 901, 2 endings: pages 5 and 6).
    StoryPackFilePort port;
    ContentPackReader pack;
    CHECK(port.OpenBook(branch_dir.c_str(), "branch_test"));
    CHECK(pack.Open(port));
    BookOutline branch{};
    CHECK(BuildBookOutline(pack, &branch));
    CHECK(branch.branching && BranchEndingCount(branch) == 2);
    CHECK(BranchEndingIndex(branch, 5) == 0);
    CHECK(BranchEndingIndex(branch, 6) == 1);
    CHECK(BranchEndingIndex(branch, 2) == -1);

    // Guards reject Voice / Network on BranchEnding & SeriesFinished.
    for (MemorySource src : {MemorySource::Voice, MemorySource::Network}) {
        CareEvent bad{};
        bad.id = env.NextId();
        bad.kind = CareEventKind::BranchEnding;
        bad.source = src;
        bad.slot = branch.content_id;
        bad.option = 0;
        CHECK(env.ledger.RecordCare(bad) == CommitResult::Rejected);
        bad.id = env.NextId();
        bad.kind = CareEventKind::SeriesFinished;
        bad.slot = 0;
        bad.option = 1;
        CHECK(env.ledger.RecordCare(bad) == CommitResult::Rejected);
    }

    // Bedtime auto-play on the branch book must NOT emit Finished or branch_ending.
    {
        BookReader bed;
        bed.Open(&branch, 0, BookMissing::None, /*bedtime=*/true);
        uint32_t t = 0;
        int guard = 0;
        while (!bed.AtEnd()) {
            CHECK(++guard <= 32);
            bed.OnShown(bed.View(), t);
            t += branch.page[bed.View().page - 1].narration_ms + BookReader::kBedtimePauseMs;
            const BookStep st = bed.Tick(t);
            CHECK(st.publish);
            CHECK(st.memory.kind == BookMemoryKind::None);
            CHECK(st.branch_ending == kNoBranchEnding);
        }
        CHECK(bed.LastEnding() == kNoBranchEnding);
    }

    // Normal reading: walk left branch -> ending 0, then restart and walk right -> ending 1 -> Explorer!
    {
        BookReader r;
        r.Open(&branch, 0);
        r.OnInput(InputKind::DialDown, 10);   // page 2
        r.OnInput(InputKind::DialDown, 20);   // ask branch question
        r.OnInput(InputKind::DialPress, 30);  // option 0 -> page 3
        r.Tick(30 + BookReader::kReactionMs + 10);
        CHECK(r.View().page == 3);
        r.OnInput(InputKind::DialDown, 4000);  // page 5 (ending A)
        const BookStep end0 = r.OnInput(InputKind::DialDown, 4100);
        CHECK(r.AtEnd() && end0.memory.kind == BookMemoryKind::Finished);
        CHECK(end0.branch_ending == 0 && r.LastEnding() == 0);

        CareEvent ce0{};
        CHECK(BookBranchEndingEvent(branch, end0.branch_ending, env.NextId(), min, &ce0));
        uint32_t news = 0;
        CHECK(env.ledger.RecordCare(ce0, &news) == CommitResult::Committed);
        CHECK((news & StickerBit(Sticker::Explorer)) == 0);
        CHECK(env.ledger.Care().BranchBookId() == branch.content_id);
        CHECK(env.ledger.Care().BranchEndingsMask() == 0x01);

        // Press at End to restart and explore the right road -> ending 1.
        r.OnInput(InputKind::DialPress, 5000);  // page 1
        r.OnInput(InputKind::DialDown, 5100);   // page 2
        r.OnInput(InputKind::DialDown, 5200);   // ask branch
        r.OnInput(InputKind::DialDown, 5300);   // highlight option 1
        r.OnInput(InputKind::DialPress, 5400);  // choose option 1 -> page 4
        r.Tick(5400 + BookReader::kReactionMs + 10);
        CHECK(r.View().page == 4);
        r.OnInput(InputKind::DialDown, 9000);  // page 6 (ending B)
        const BookStep end1 = r.OnInput(InputKind::DialDown, 9100);
        CHECK(r.AtEnd() && end1.branch_ending == 1 && r.LastEnding() == 1);

        CareEvent ce1{};
        CHECK(BookBranchEndingEvent(branch, end1.branch_ending, env.NextId(), min + 5, &ce1));
        CHECK(env.ledger.RecordCare(ce1, &news) == CommitResult::Committed);
        CHECK((news & StickerBit(Sticker::Explorer)) != 0);
        CHECK(env.ledger.Care().BranchEndingsMask() == 0x03);
    }

    // Load the 3-book TuanTuan series from series_dir onto a BookShelf.
    const char* const kSeriesIds[3] = {"tuantuan_road", "tuantuan_star", "tuantuan_sleep"};
    BookShelf shelf;
    BookOutline outlines[3]{};
    for (int i = 0; i < 3; ++i) {
        StoryPackFilePort sp;
        ContentPackReader cp;
        CHECK(sp.OpenBook(series_dir.c_str(), kSeriesIds[i]));
        CHECK(cp.Open(sp));
        CHECK(BuildBookOutline(cp, &outlines[i]));
        CHECK(shelf.Add(MakeShelfBook(kSeriesIds[i], cp.ContentId(),
                                       static_cast<uint8_t>(cp.PageCount()),
                                       static_cast<uint8_t>(cp.QuestionCount()), cp.Branching(),
                                       cp.SeriesId(), cp.SeriesIndex(),
                                       static_cast<uint8_t>(cp.SeriesCount()))));
    }
    shelf.Sort();

    // Linear book (tuantuan_rain) never reports a branch ending.
    CHECK(!outlines[1].branching && BranchEndingCount(outlines[1]) == 0);
    CareEvent dummy{};
    CHECK(!BookBranchEndingEvent(outlines[1], 0, env.NextId(), min, &dummy));

    // Finish books 1 and 2 in memory: series (count=3) is not complete yet.
    for (int i = 0; i < 2; ++i) {
        MemoryEvent me{};
        me.id = env.NextId();
        me.kind = MemoryEventKind::BookFinished;
        me.source = MemorySource::Device;
        me.day = day;
        me.option = outlines[i].content_id;
        CHECK(env.ledger.RecordMemory(me, min + 10u + static_cast<uint32_t>(i)) ==
               CommitResult::Committed);
    }
    uint16_t recent[MemoryStore::kRecentBookCapacity]{};
    size_t recent_n = env.ledger.Memory().RecentBookCount();
    for (size_t i = 0; i < recent_n; ++i) recent[i] = env.ledger.Memory().RecentBookAt(i);

    CHECK(!IsSeriesFinished(shelf, 1, 3, recent, recent_n));
    // With the 3rd volume passed as just_finished_id (before async memory snapshot updates): true!
    CHECK(IsSeriesFinished(shelf, 1, 3, recent, recent_n, outlines[2].content_id));

    CareEvent se{};
    CHECK(BookSeriesFinishedEvent(1, env.NextId(), min + 20, &se));
    uint32_t snews = 0;
    CHECK(env.ledger.RecordCare(se, &snews) == CommitResult::Committed);
    CHECK((snews & StickerBit(Sticker::SeriesDone)) != 0);
    CHECK((env.ledger.Care().Stickers() & StickerBit(Sticker::SeriesDone)) != 0);
}

// ---- 4. B4: Bedtime book picker + 3-card Bedsong -> bedtime reader ---------

void TestB4BedtimeStoryRitual(const std::string& series_dir) {
    BookShelf empty_shelf;
    CHECK(PickBedtimeBook(empty_shelf, nullptr, 0) == -1);

    // Priority 1: unread question-free short book beats quiz/branch/long books.
    BookShelf shelf;
    CHECK(shelf.Add(MakeShelfBook("quiz_book", 201, 6, 3, false)));
    CHECK(shelf.Add(MakeShelfBook("long_calm", 202, 14, 0, false)));
    CHECK(shelf.Add(MakeShelfBook("short_calm", 203, 5, 0, false)));
    CHECK(shelf.Add(MakeShelfBook("branch_fun", 204, 6, 1, true)));
    shelf.Sort();
    const int pick1 = PickBedtimeBook(shelf, nullptr, 0);
    CHECK(pick1 >= 0 && std::strcmp(shelf.At(static_cast<size_t>(pick1)).id, "short_calm") == 0);

    // Priority 2: within a series of short calm books, reading vol 1 picks vol 2 next (never skips to 3).
    BookShelf ser;
    CHECK(ser.Add(MakeShelfBook("other_short", 300, 4, 0, false)));
    CHECK(ser.Add(MakeShelfBook("bed_s1", 301, 6, 0, false, /*series=*/9, 1, 3)));
    CHECK(ser.Add(MakeShelfBook("bed_s2", 302, 6, 0, false, /*series=*/9, 2, 3)));
    CHECK(ser.Add(MakeShelfBook("bed_s3", 303, 5, 0, false, /*series=*/9, 3, 3)));
    ser.Sort();
    const uint16_t read_s1[] = {301};
    const int pick_s2 = PickBedtimeBook(ser, read_s1, 1);
    CHECK(pick_s2 >= 0 && std::strcmp(ser.At(static_cast<size_t>(pick_s2)).id, "bed_s2") == 0);
    CHECK(PickBedtimeBook(ser, read_s1, 1) == pick_s2);  // deterministic

    // CareSession::Bedsong compatibility: 2 cards without bedtime_book, 3 cards with bedtime_book.
    {
        CareContext ctx2{};
        ctx2.temperament = Temperament::Gentle;
        ctx2.lullaby = true;
        ctx2.bedtime_book = false;
        CareSession s2;
        CareOutput out{};
        CHECK(s2.Start(CareKind::Bedsong, ctx2, 0, &out));
        CHECK(s2.View().option_count == 2);
        CHECK(out.clip == CarePhraseId(CareLine::SongAsk, 0, Temperament::Gentle));
    }
    {
        CareContext ctx3{};
        ctx3.temperament = Temperament::Gentle;
        ctx3.lullaby = false;       // even without a lullaby flag, bedtime_book triggers Bedsong
        ctx3.bedtime_book = true;
        CareSession diary;
        CareOutput out{};
        CHECK(diary.Start(CareKind::Diary, ctx3, 0, &out));
        out = diary.Input(GameInput::Press, 10);
        CHECK(out.finished && out.next == CareKind::Bedsong);

        CareSession s3;
        CHECK(s3.Start(CareKind::Bedsong, ctx3, 20, &out));
        CHECK(out.clip == CarePhraseId(CareLine::BedtimeAsk, 0, Temperament::Gentle));
        const CareView v0 = s3.View();
        CHECK(v0.option_count == 3 && v0.highlight == 0);
        CHECK(v0.options[0] == static_cast<uint16_t>(SoundArt::Lullaby));
        CHECK(v0.options[1] == HabitArt(Habit::ReadBook));
        CHECK(v0.options[2] == static_cast<uint16_t>(PlayArt::Sleep));

        SceneModel m0{};
        m0.kind = SceneKind::Care;
        m0.care = v0;
        AssertCornersClear(m0);

        // Select card 1 (bedtime story): sets out.story, never writes a preference/record.
        out = s3.Input(GameInput::Down, 30);
        CHECK(out.redraw && s3.View().highlight == 1);
        SceneModel m1{};
        m1.kind = SceneKind::Care;
        m1.care = s3.View();
        AssertCornersClear(m1);
        int top = 0, bottom = 0;
        CHECK(DiffRows(m0, m1, &top, &bottom) > 0 && top >= SceneComposer::kGameRailTop);

        out = s3.Input(GameInput::Press, 40);
        CHECK(out.finished && out.story && !out.song && out.next == CareKind::None && !out.record);

        // Select card 2 (straight to sleep): sets out.next = CareKind::Lull.
        CHECK(s3.Start(CareKind::Bedsong, ctx3, 50, &out));
        s3.Input(GameInput::Down, 60);
        s3.Input(GameInput::Down, 70);
        CHECK(s3.View().highlight == 2);
        out = s3.Input(GameInput::Press, 80);
        CHECK(out.finished && !out.story && !out.song && out.next == CareKind::Lull && !out.record);
    }

    // End-to-end handoff: bedtime story opens in bedtime mode, skips questions, writes no
    // BookFinished, and asks for the sleep flow after the yawn pause.
    StoryPackFilePort sp;
    ContentPackReader cp;
    CHECK(sp.OpenBook(series_dir.c_str(), "tuantuan_sleep"));
    CHECK(cp.Open(sp));
    BookOutline sleep_book{};
    CHECK(BuildBookOutline(cp, &sleep_book));
    CHECK(sleep_book.QuestionTotal() == 1);  // has a like question in normal mode

    BookReader reader;
    reader.Open(&sleep_book, 0, BookMissing::None, /*bedtime=*/true);
    CHECK(reader.Bedtime() && reader.View().bedtime);
    uint32_t now = 0;
    int guard = 0;
    while (!reader.AtEnd()) {
        CHECK(++guard <= 32);
        reader.OnShown(reader.View(), now);
        now += sleep_book.page[reader.View().page - 1].narration_ms + BookReader::kBedtimePauseMs;
        const BookStep st = reader.Tick(now);
        CHECK(st.publish);
        CHECK(!reader.Asking());
        CHECK(st.memory.kind == BookMemoryKind::None);
        CHECK(st.branch_ending == kNoBranchEnding);
    }
    CHECK(!reader.Tick(now + BookReader::kBedtimeYawnMs - 100).sleep);
    CHECK(reader.Tick(now + BookReader::kBedtimeYawnMs + 100).sleep);
}

}  // namespace

int main(int argc, char** argv) {
    CHECK(argc == 3 && "usage: test_v9_2c_care_books <branch-test/books> <series-test>");
    TestC2RoutineCareAndHabitLink();
    TestC5SundayWeeklyReview();
    TestB2ReadingAchievements(argv[1], argv[2]);
    TestB4BedtimeStoryRitual(argv[2]);
    std::puts("PASS: V9 2C routine care/habit link, Sunday weekly review, book achievements, bedtime story ritual");
    return 0;
}
