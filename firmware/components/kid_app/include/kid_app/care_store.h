#pragma once

#include "kid_app/memory_store.h"
#include "kid_app/rhythm_scheduler.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// V8 care and growth (docs/V8_CARE_AND_GROWTH.md). Pure data and rules, no
// clock source of its own: every time is a local "care minute" (minutes
// since 1970-01-01 00:00 local wall clock, see CareMinute) passed in by the
// caller; 0 = the clock is unknown. Owned by PetAtomicLedger and committed
// in the same NVS transaction as the Pet checkpoint and the memory (ledger
// schema v4). Nothing here can punish: needs only ever drive a face and a
// small icon, there is no illness, death, score loss or level loss.

// Local minute number for a plausible wall clock, else 0 (unknown).
uint32_t CareMinute(const CivilTime& now, bool clock_ok);
// Local civil day (MemoryEvent::day convention) of a care minute.
constexpr uint32_t CareDay(uint32_t minute) { return minute / 1440u; }

// ---- Foods and taste ----
enum class Food : uint8_t {
    None, Fish, Milk, Apple, Carrot, Cookie, RiceBall,
    // V9 C4 seasonal foods, on the menu only around their festival
    // (care_calendar.h SeasonOn): 7 dumplings (Spring Festival .. Lantern),
    // 8 the festival treat (zongzi at Dragon Boat, mooncake at Mid-Autumn:
    // one id, the picture follows the season). Today's mask and last food
    // carry them; the per-food counts ("most fed") do not.
    Dumpling, FestiveTreat,
};
constexpr uint8_t kFoodCount = 6;      // everyday foods: always on the menu, counted
constexpr uint8_t kAllFoodCount = 8;   // + the two seasonal ones (fit today's 8-bit mask)
constexpr bool SeasonalFood(Food f) { return f == Food::Dumpling || f == Food::FestiveTreat; }
// No "dislike": every food is at least Okay.
enum class Taste : uint8_t { Okay, Like, Love };
Taste TasteOf(Temperament t, Food food);
const char* FoodName(Food food);

// ---- Needs ----
enum class Need : uint8_t { None, Hungry, Sleepy, Dirty, Bored };
constexpr uint8_t kNeedMax = 3;  // levels 0..3; >= 2 shows on the home face
struct NeedLevels {
    uint8_t hungry = 0, sleepy = 0, dirty = 0, bored = 0;
    bool operator==(const NeedLevels& o) const {
        return hungry == o.hungry && sleepy == o.sleepy && dirty == o.dirty && bored == o.bored;
    }
};

// ---- Stickers (one per growth milestone; ids are bit numbers, append-only) ----
enum class Sticker : uint8_t {
    FirstBook, FiveBooks, TenBooks, FirstGame, TenGames, FirstLike, SevenDays,
    FirstFeed, TenFeeds, FirstBath, FirstBrush, FirstTickle, FirstLull,
    Habit3, Habit7, Habit14, Birthday, Festival, CareStar,
    // V9 Batch 2 (ledger v5, bits 19..24):
    FirstTooth, Tooth7, TenStars, CategoryStars, SeriesDone, Explorer,
};
constexpr uint8_t kV4StickerCount = 19;
constexpr uint32_t kV4AllStickers = (1u << kV4StickerCount) - 1;
constexpr uint8_t kStickerCount = 25;
constexpr uint32_t kAllStickers = (1u << kStickerCount) - 1;
constexpr uint32_t StickerBit(Sticker s) { return 1u << static_cast<uint8_t>(s); }
const char* StickerName(Sticker s);

// ---- V9 Batch 2: child age band, weekly review bits, game stars (ledger v5 +32 B) ----
enum class ChildAgeBand : uint8_t { Unset = 0, Age3 = 1, Age4 = 2, Age5 = 3, Age6Plus = 4 };
constexpr uint8_t kChildAgeBandCount = 4;
const char* ChildAgeBandName(ChildAgeBand band);

constexpr uint8_t kWeekEat = 1u << 0;
constexpr uint8_t kWeekCare = 1u << 1;
constexpr uint8_t kWeekPlay = 1u << 2;
constexpr uint8_t kWeekHabit = 1u << 3;
constexpr uint8_t kWeekAllBits = 0x0Fu;
constexpr uint8_t kWeekDays = 7;

constexpr size_t kStarSlotCount = 24;
constexpr uint8_t kMaxGameStars = 3;
// Maps a built-in GAME_COMPLETED memory id (1..5, 21..29, 31..39) to its
// star slot 0..22; returns -1 for unknown / external pack ids.
int StarSlotOfGameId(uint16_t game_id);

// ---- Wardrobe and the little room ----
enum class WearSlot : uint8_t { Head, Neck, Face, Bed, Lamp };
constexpr uint8_t kWearSlots = 5;
// Item ids per slot start at 1 (0 = nothing worn). Each item is unlocked by
// one sticker, so dressing up is a deterministic function of growth.
struct WardrobeItem {
    WearSlot slot;
    uint8_t item;
    Sticker unlock;
    const char* name;
};
size_t WardrobeCount();
const WardrobeItem& WardrobeAt(size_t i);
const WardrobeItem* FindWardrobe(WearSlot slot, uint8_t item);
bool WardrobeUnlocked(const WardrobeItem& w, uint32_t stickers);
uint8_t WardrobeItemsIn(WearSlot slot);  // highest item id of the slot

// ---- Good habits (the parent picks one preset) ----
enum class Habit : uint8_t {
    None, BrushTeeth, WashHands, TidyToys, DrinkWater, DressSelf, EatVeggies, BedOnTime, ReadBook,
};
constexpr uint8_t kHabitCount = 8;
const char* HabitName(Habit h);

// ---- Festivals (detected in care_calendar.h; listed here for the sticker) ----
enum class Festival : uint8_t {
    None, NewYear, SpringFestival, Lantern, ChildrensDay, DragonBoat, MidAutumn, Birthday,
};
constexpr uint8_t kFestivalCount = 7;
const char* FestivalName(Festival f);

// ---- Events ----
enum class CareEventKind : uint8_t {
    Fed,           // option = Food, from a dial choice in the food menu
    Bathed,        // the bath session finished (shake bubbles, flip to rinse)
    Brushed,       // the brush session finished (dial back and forth)
    Tickled,       // the tickle session finished (gentle shakes)
    Lulled,        // the lullaby finished (face down / resting)
    HabitDone,     // the child ticked today's habit
    Dressed,       // slot = WearSlot, option = item (0 = take off)
    HabitSet,      // option = Habit (parent menu)
    BirthdaySet,   // slot = month (0 clears), option = day
    FestivalSeen,  // option = Festival (care_calendar.h), the device saw it
    // V9 Batch 2 (ledger v5):
    ToothBrushed,    // tooth-brushing routine finished (Device)
    HandWashed,      // hand-washing routine finished (Device)
    SeriesFinished,  // option = series id >= 1 (Device)
    BranchEnding,    // slot = book id >= 1, option = ending index 0..7 (Device)
    AgeBandSet,      // option = ChildAgeBand 0..4 (Parent)
    MicEnabledSet,   // option = 0 (off) or 1 (on) (Parent)
};

struct CareEvent {
    uint64_t id = 0;  // shares the Pet replay window
    CareEventKind kind = CareEventKind::Fed;
    MemorySource source = MemorySource::Device;
    uint32_t minute = 0;  // CareMinute, 0 = clock unknown
    uint16_t slot = 0;
    uint16_t option = 0;
};

enum class CareResult : uint8_t { Applied, Rejected };

class CareStore {
public:
    static constexpr size_t kBytes = 96;       // stable LE encoding (ledger v4 base)
    static constexpr size_t kV5ExtBytes = 32;  // stable LE encoding (ledger v5 extension)
    static constexpr uint8_t kTodayCap = 250;
    // Need growth per level (minutes). Slow on purpose: the pet "asks",
    // never suffers.
    static constexpr uint32_t kHungryStepMin = 4 * 60;
    static constexpr uint32_t kDirtyStepMin = 12 * 60;
    static constexpr uint32_t kBoredStepMin = 3 * 60;
    static constexpr uint32_t kRestedMin = 90;  // a lullaby keeps sleepiness away

    struct Today {
        uint32_t day = 0;
        uint8_t foods = 0;      // bit (food - 1) per food eaten today
        uint8_t last_food = 0;  // Food
        uint8_t feeds = 0, baths = 0, brushes = 0, tickles = 0, lulls = 0;
        bool habit_done = false;
        uint16_t Cares() const {
            return static_cast<uint16_t>(feeds + baths + brushes + tickles + lulls);
        }
        bool operator==(const Today& o) const;
    };
    struct Totals {
        uint16_t feeds = 0, baths = 0, brushes = 0, tickles = 0, lulls = 0;
        uint32_t All() const {
            return uint32_t(feeds) + baths + brushes + tickles + lulls;
        }
    };
    struct HabitTrack {
        Habit habit = Habit::None;
        uint16_t streak = 0;     // consecutive days ending on last_day
        uint16_t best = 0;
        uint16_t total = 0;      // days ticked, ever
        uint32_t last_day = 0;   // civil day of the last tick, 0 = never
    };

    // Guards the source, validates the payload, then mutates; Rejected
    // leaves the store unchanged. Voice / Network never apply. Stickers
    // are NOT re-evaluated here: the ledger calls EarnStickers with the
    // memory growth inside the same commit.
    CareResult Apply(const CareEvent& event);
    // Books and games keep the pet from getting bored (same commit as the
    // MemoryEvent). minute 0 = unknown: nothing changes.
    void NotePlay(uint32_t minute);
    // V9 Batch 2: GAME_COMPLETED{Device} advances the game's star count (0..3,
    // never decreases), resets boredom if minute != 0, and marks the 7-day
    // review play bit for `day ? day : CareDay(minute)`.
    void NoteGameCompleted(uint16_t game_id, uint32_t minute, uint32_t day = 0);
    // Marks one or more kWeek* bits for civil `day` (no-op when day == 0).
    void NoteWeekActivity(uint32_t day, uint8_t bits);
    // Sticky: a sticker once earned stays (only a parent memory wipe clears
    // it). Returns the newly earned bits.
    uint32_t EarnStickers(const MemoryStore::Growth& growth);
    // Parent "forget everything": back to just met, the parent's choices
    // (habit preset, birthday, age band, mic switch) are kept.
    void WipeChildData();

    NeedLevels Needs(uint32_t minute, DayPhase phase) const;
    // Most pressing need of level >= 2 (ties: hungry, sleepy, dirty, bored).
    static Need TopNeed(const NeedLevels& n, uint8_t* level = nullptr);
    // Favourite by count (ties: lower food id); None before the first meal.
    Food MostFed() const;
    uint8_t Worn(WearSlot slot) const { return wear_[static_cast<uint8_t>(slot)]; }
    uint32_t Stickers() const { return stickers_; }
    const Today& GetToday() const { return today_; }
    // Today's counters only when they belong to `day` (else empty).
    Today TodayOn(uint32_t day) const;
    const Totals& GetTotals() const { return totals_; }
    const HabitTrack& GetHabit() const { return habit_; }
    uint16_t FoodCount(Food f) const;
    uint8_t BirthMonth() const { return birth_month_; }
    uint8_t BirthDay() const { return birth_day_; }

    // V9 Batch 2 (ledger v5 extension) accessors:
    ChildAgeBand GetAgeBand() const { return age_band_; }
    bool MicEnabled() const { return mic_enabled_; }
    uint16_t BranchBookId() const { return branch_book_id_; }
    uint8_t BranchEndingsMask() const { return branch_endings_mask_; }
    uint8_t GameStars(uint16_t game_id) const;
    uint8_t StarAt(size_t slot) const;
    uint16_t TotalStars() const;
    bool AnyCategoryAllStarred() const;
    uint16_t ToothBrushes() const { return tooth_brushes_; }
    uint16_t HandWashes() const { return hand_washes_; }
    uint16_t ToothStreak() const { return tooth_streak_; }
    uint16_t ToothBest() const { return tooth_best_; }
    uint32_t ToothLastDay() const { return tooth_last_day_; }
    uint32_t WeekAnchorDay() const { return week_anchor_day_; }
    uint32_t WeekBits() const { return week_bits_; }
    // 4-bit kWeek* mask for civil `day` if within [anchor-6, anchor], else 0.
    uint8_t WeekMaskOn(uint32_t day) const;
    bool HasV5Data() const;

    bool Encode(uint8_t* out, size_t size) const;
    // Strict canonical decode of the 96-byte v4 base section; false leaves *out unchanged.
    static bool Decode(const uint8_t* in, size_t size, CareStore* out);
    bool EncodeV5Ext(uint8_t* out, size_t size) const;
    // Strict canonical decode of the 32-byte v5 extension onto *this; false leaves *this unchanged.
    bool DecodeV5Ext(const uint8_t* in, size_t size);
    bool operator==(const CareStore& o) const;
    bool operator!=(const CareStore& o) const { return !(*this == o); }

private:
    static bool SourceAllowed(CareEventKind kind, MemorySource source);
    void RollTo(uint32_t day);
    bool CountsToday(uint32_t day) const { return !day || day == today_.day; }
    void SeedAnchors(uint32_t minute);
    void MarkWeek(uint32_t day, uint8_t bits);

    uint8_t birth_month_ = 0, birth_day_ = 0;
    std::array<uint8_t, kWearSlots> wear_{};
    // Need anchors (care minutes, 0 = never / unknown).
    uint32_t fed_at_ = 0, rested_at_ = 0, bathed_at_ = 0, played_at_ = 0;
    std::array<uint16_t, kFoodCount> food_counts_{};
    uint32_t stickers_ = 0;
    HabitTrack habit_{};
    Totals totals_{};
    Today today_{};
    // V9 Batch 2 (ledger v5 +32 B extension):
    ChildAgeBand age_band_ = ChildAgeBand::Unset;
    bool mic_enabled_ = true;
    uint16_t branch_book_id_ = 0;
    uint8_t branch_endings_mask_ = 0;
    std::array<uint8_t, kStarSlotCount> stars_{};  // 0..3 per slot, packed 2-bit in wire form
    uint16_t tooth_brushes_ = 0;
    uint16_t hand_washes_ = 0;
    uint16_t tooth_streak_ = 0;
    uint16_t tooth_best_ = 0;
    uint32_t tooth_last_day_ = 0;
    uint32_t week_anchor_day_ = 0;
    uint32_t week_bits_ = 0;  // 7 days x 4 bits (bits 0..27; slot 0 = anchor_day)
};

bool ValidBirthday(uint8_t month, uint8_t day);

}  // namespace kid_app
