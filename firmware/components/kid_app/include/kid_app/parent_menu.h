#pragma once

#include "kid_app/care_store.h"
#include "kid_app/input_hub.h"
#include "kid_app/link_view.h"
#include "kid_app/parent_settings.h"

#include <array>
#include <cstdint>

namespace kid_app {

// Rows of the on-device parent menu, top to bottom. Times are edited in
// kTimeStepMin steps, volumes in ParentSettings::kVolumeStepPct steps; Nap,
// Motion and MicActivity are switches. Server (V5_V6 §5.1, last row of page 1)
// opens the "connect to the home server" page instead of editing a value.
// V8/V9 page 2: the child's good habit (a preset, 0 = none), birthday
// (month, day; 0 = not set), child age band (0 = unset, 3, 4, 5, 6+), and
// microphone-activity switch. They are care settings (CareStore, ledger v4/v5),
// not ParentSettings: saving them answers SavedCare.
// V9 page 3 (cursor == kParentOverviewCursor): read-only weekly overview.
#define KID_APP_HAS_PARENT_SAVE_ITEMS 1

enum class ParentItem : uint8_t {
    Wake, Evening, QuietStart, QuietEnd, Nap, Volume, QuietVolume, Motion, Server,
    Habit, BirthMonth, BirthDay, AgeBand, MicActivity,
    SaveSlot, SdBackup, SdRestore, HandsFree
};
constexpr uint8_t kParentItemCount = 18;
constexpr uint8_t kParentRowsPerPage = 9;  // rows that fit the panel
constexpr uint8_t kParentPageCount = 3;    // page 1..2 settings + page 3 overview
constexpr uint8_t kParentOverviewCursor = kParentItemCount;

enum class ParentSaveStatus : uint8_t {
    None = 0,
    BackupOk = 1,
    BackupFailed = 2,
    RestoreOk = 3,
    RestoreFailed = 4,
};

constexpr uint8_t ParentMenuPage(uint8_t cursor) {
    return cursor >= kParentOverviewCursor ? 2
         : cursor >= kParentRowsPerPage    ? 1
                                           : 0;
}

// V8/V9/V10 care & archive settings shown on page 2 of the parent menu:
// habit = Habit 0..8, birth month 0..12 and day 0..31, age_band = ChildAgeBand
// 0..4, mic_enabled = true by default, save_slot = 1..3 (active family archive
// slot), save_status = ParentSaveStatus 0..4 (last SD backup/restore status).
struct ParentCare {
    uint8_t habit = 0;
    uint8_t birth_month = 0;
    uint8_t birth_day = 0;
    uint8_t age_band = 0;
    bool mic_enabled = true;
    uint8_t save_slot = 1;
    uint8_t save_status = 0;
    bool hands_free = false;
    bool operator==(const ParentCare& o) const {
        return habit == o.habit && birth_month == o.birth_month && birth_day == o.birth_day &&
               age_band == o.age_band && mic_enabled == o.mic_enabled &&
               save_slot == o.save_slot && save_status == o.save_status &&
               hands_free == o.hands_free;
    }
    bool operator!=(const ParentCare& o) const { return !(*this == o); }
};

// V9 P3: read-only page 3 ("this week at a glance").
struct ParentOverview {
    std::array<uint8_t, kWeekDays> week_masks{};  // oldest .. newest, 4-bit kWeek* mask
    uint16_t books = 0;
    uint16_t games = 0;
    uint16_t cares = 0;
    uint16_t total_stars = 0;
    uint8_t growth_stage = 0;  // 0..3

    bool operator==(const ParentOverview& o) const {
        return week_masks == o.week_masks && books == o.books && games == o.games &&
               cares == o.cares && total_stars == o.total_stars &&
               growth_stage == o.growth_stage;
    }
    bool operator!=(const ParentOverview& o) const { return !(*this == o); }
};

inline ParentOverview MakeParentOverview(const CareStore& care, const MemoryStore& memory,
                                         uint32_t current_day = 0, uint8_t growth_stage = 0,
                                         uint16_t extra_stars = 0) {
    ParentOverview out{};
    const uint32_t anchor = current_day ? current_day : care.WeekAnchorDay();
    if (anchor > 0) {
        for (uint8_t i = 0; i < kWeekDays; ++i) {
            const uint32_t back = (kWeekDays - 1u) - i;
            if (anchor > back) out.week_masks[i] = care.WeekMaskOn(anchor - back);
        }
    }
    out.books = memory.GetGrowth().books_finished;
    out.games = memory.GetGrowth().games_completed;
    const uint32_t all_cares =
        care.GetTotals().All() + care.ToothBrushes() + care.HandWashes();
    out.cares = all_cares > UINT16_MAX ? UINT16_MAX : static_cast<uint16_t>(all_cares);
    const uint32_t stars = uint32_t(care.TotalStars()) + extra_stars;
    out.total_stars = stars > UINT16_MAX ? UINT16_MAX : static_cast<uint16_t>(stars);
    out.growth_stage = growth_stage > 3 ? 3 : growth_stage;
    return out;
}

// Which page of the parent entry SceneKind::Parent draws: the settings
// menu, a request from the parent panel waiting for confirmation (D5), or
// the server pairing page.
enum class ParentPage : uint8_t { Menu, Request, Link };

// D5 request page: what the parent panel asks for and the highlighted
// choice (check = confirm, cross = reject).
enum class RequestKind : uint8_t { MemoryClear, Temperament };
struct RequestView {
    RequestKind kind = RequestKind::MemoryClear;
    uint8_t temperament = 0;  // Temperament value (Temperament requests)
    bool confirm = false;     // highlight on the check mark (else the cross)
    uint8_t more = 0;         // further requests waiting after this one

    bool operator==(const RequestView& o) const {
        return kind == o.kind && temperament == o.temperament && confirm == o.confirm &&
               more == o.more;
    }
    bool operator!=(const RequestView& o) const { return !(*this == o); }
};

// What SceneKind::Parent draws: the highlighted row, whether it is being
// edited and the values shown (the draft while editing); on the other
// pages the request or the server link. `link` also marks the Server row.
struct ParentView {
    uint8_t cursor = 0;
    bool editing = false;
    ParentSettings settings{};
    ParentPage page = ParentPage::Menu;
    RequestView request{};
    LinkView link{};
    ParentCare care{};          // V8/V9 page 2 values (the draft while editing)
    ParentOverview overview{};  // V9 page 3 read-only weekly overview

    bool operator==(const ParentView& o) const {
        return cursor == o.cursor && editing == o.editing && settings == o.settings &&
               page == o.page && request == o.request && link == o.link && care == o.care &&
               overview == o.overview;
    }
    bool operator!=(const ParentView& o) const { return !(*this == o); }
};

enum class ParentMenuAction : uint8_t {
    None,    // nothing changed on screen
    Redraw,  // cursor or draft moved: draw View()
    Saved,   // Settings() changed: persist and apply them, then draw View()
    Exit,    // back to the pet (long press or 30 s without input)
    OpenLink,  // press on the Server row: show the server pairing page
    SavedCare,  // V8/V9/V10: Care() changed (habit / birthday / age / mic / save_slot)
    BackupSave,  // V10: press on SdBackup row: export current slot to SD .ksav
    RestoreSave, // V10: press on SdRestore row: import current slot from SD .ksav
};

// PRD v0.2 §4: entered with BOOT + dial press held 5 s (InputHub
// ParentCombo); the parent works the dial on screen. Dial up/down moves
// the highlight; a press starts editing a value (or flips a switch); while
// editing up/down change the value and a press saves it. A long press
// leaves at once (an unsaved draft is dropped), as does 30 s without input.
// Every reachable value keeps the whole plan valid: a step that would break
// RhythmScheduler::Valid is refused (the value stops there).
//
// Pure UI state: opening, moving and leaving never touch the pet. Single
// owner (board input task); uint32 ms clock, wrap-safe.
class ParentMenu {
public:
    static constexpr uint32_t kIdleExitMs = 30000;
    static constexpr uint16_t kTimeStepMin = 15;

    void Open(const ParentSettings& current, uint32_t now_ms, const ParentCare& care = {},
              const ParentOverview& overview = {});
    void Close() { open_ = false; editing_ = false; }
    // Input elsewhere in the parent entry (request / server pages) keeps
    // the menu from timing out underneath them.
    void Touch(uint32_t now_ms) { last_input_ms_ = now_ms; }
    bool IsOpen() const { return open_; }
    bool Editing() const { return open_ && editing_; }
    bool OnOverview() const { return open_ && cursor_ >= kParentOverviewCursor; }
    uint8_t Page() const { return ParentMenuPage(cursor_); }

    ParentMenuAction OnInput(InputKind kind, uint32_t now_ms);
    // Exit once kIdleExitMs pass without input.
    ParentMenuAction Tick(uint32_t now_ms);
    // Persisting failed: show `previous` again (stays open, not editing).
    void Revert(const ParentSettings& previous);

    // Saved values (what the device should run with).
    const ParentSettings& Settings() const { return settings_; }
    const ParentCare& Care() const { return care_; }
    const ParentOverview& Overview() const { return overview_; }
    void SetOverview(const ParentOverview& overview) { overview_ = overview; }
    void SetSaveStatus(uint8_t status);
    // Recording the care settings failed: show `previous` again.
    void RevertCare(const ParentCare& previous);
    ParentItem Selected() const { return static_cast<ParentItem>(cursor_); }
    ParentView View() const;

private:
    // Moves the draft value of the selected item one step; false at the end
    // of its range or where the day plan would become invalid.
    bool Step(int direction);

    bool open_ = false;
    bool editing_ = false;
    uint8_t cursor_ = 0;
    uint32_t last_input_ms_ = 0;
    ParentSettings settings_{};
    ParentSettings draft_{};
    ParentCare care_{};
    ParentCare care_draft_{};
    ParentOverview overview_{};
};

const char* ParentItemName(ParentItem item);

}  // namespace kid_app
