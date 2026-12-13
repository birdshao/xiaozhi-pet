#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/game_view.h"
#include "kid_app/mini_game.h"
#include "kid_app/play_content.h"
#include "kid_app/selftest_clock.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// V21 Unified Thinking Courses ("思维课"):
// Merges built-in cognitive courses (former "动脑筋") and TF-card KPG1 courses
// (former "小课堂") into one structured multi-level curriculum:
//   - 8 questions per level (or multi-board pairs for Memory4/Memory6),
//   - 4..6 graduated levels per built-in course (32..48 unique questions/course),
//   - dynamic 8-question levels for KPG1 TF-card courses,
//   - auto-resuming level picker, gentle end-of-lesson retry, and Next-Level loop,
//   - independent NVS-serializable ThinkingProgressStore ("KTCP" v1 + CRC32).

constexpr uint8_t kThinkingRoundsPerLevel = 8;
constexpr uint8_t kThinkingToddlerRoundsPerLevel = 5;  // V22: ~1 min/level for 3-year-olds
constexpr uint8_t kThinkingMaxLevels = 8;

enum class ThinkingDomain : uint8_t {
    Math = 0,
    Logic = 1,
    Space = 2,
    Observe = 3,
    Life = 4,
    Pack = 5,
};

struct ThinkingCourseSpec {
    GameChoice choice;
    uint16_t game_id;
    uint8_t level_count;       // 4..6 for built-in; 0 for dynamic KPG1 courses
    uint8_t rounds_per_level;  // 8 for card courses; 0 for Memory4/Memory6 multi-board
    ThinkingDomain domain;
    const char* title_zh;
};

struct ThinkingLiveEnv {
    bool clock_ok = false;
    uint8_t hour24 = 8;
    uint8_t minute = 0;
    bool temp_ok = false;
    int temp_c10 = 220;
};

const ThinkingCourseSpec* ThinkingCourses(size_t* count);
const ThinkingCourseSpec* FindThinkingCourse(GameChoice choice);
bool IsThinkingCourseChoice(GameChoice choice);
bool IsMemoryThinkingChoice(GameChoice choice);

// Effective level count for a thinking course (4..6 for built-in; ceil(kpg/8) for KPG1).
uint8_t ThinkingCourseLevelCount(GameChoice choice, size_t kpg_round_count = 0);

// Game id used by progress store & growth memory (1 for Quiz, PlayGameInfo::id for PlayGame,
// or KPG1 content_id when provided for TF-card courses).
uint16_t ThinkingCourseGameId(GameChoice choice, uint16_t kpg_content_id = 0);

// Build the deterministic lesson pool (up to 8 rounds; or 5 rounds with 2-choice
// simplification on Level 0 when `toddler_mode` is true for 3-year-olds).
// Returns false if choice is not a card thinking course or level_index is out of range.
bool BuildThinkingLevelPool(GameChoice choice, uint8_t level_index, const ThinkingLiveEnv& env,
                            const GameRound* kpg_rounds, size_t kpg_count, GameRound* out,
                            size_t max_out, size_t* out_count, bool toddler_mode = false);

// Gentle child-friendly star rating (always 1..3 on completion).
uint8_t ThinkingLessonStars(uint8_t main_rounds, uint8_t first_try_correct, uint8_t total_correct);

// Compact per-course / per-level progress store (independent of PetAtomicLedger/PetSaveArchive).
class ThinkingProgressStore {
public:
    static constexpr size_t kMaxCourses = 36;
    static constexpr size_t kEntryWireBytes = 14;
    static constexpr size_t kHeaderBytes = 8;
    static constexpr size_t kCrcBytes = 4;
    static constexpr size_t kMaxWireBytes = kHeaderBytes + kMaxCourses * kEntryWireBytes + kCrcBytes;

    struct CourseProgress {
        uint16_t game_id = 0;
        uint8_t cleared_mask = 0;  // bit i = level i cleared (0..7)
        uint8_t last_level = 0;    // most recently completed level index
        std::array<uint8_t, kThinkingMaxLevels> level_stars{};
        uint16_t completed_count = 0;
    };

    void Clear();
    bool RecordLevelComplete(uint16_t game_id, uint8_t level_index, uint8_t level_count,
                             uint8_t earned_stars);

    const CourseProgress* Find(uint16_t game_id) const;
    uint8_t ClearedMask(uint16_t game_id) const;
    uint8_t ClearedCount(uint16_t game_id, uint8_t level_count) const;
    uint8_t LevelStars(uint16_t game_id, uint8_t level_index) const;
    uint8_t NextRecommendedLevel(uint16_t game_id, uint8_t level_count) const;
    // Summary 0..3 star badge for the course catalog card.
    uint8_t CourseSummaryStars(uint16_t game_id, uint8_t level_count) const;
    void CopyLevelStars(uint16_t game_id, uint8_t out[kThinkingMaxLevels]) const;

    bool Encode(uint8_t* out, size_t max_bytes, size_t* out_len) const;
    bool Decode(const uint8_t* data, size_t len);
    bool LoadFromNvs();
    bool SaveToNvs() const;
    size_t Count() const { return count_; }
    // Aggregate summary for cloud sync (domain_cleared[6], totals, age_band).
    void Summarize(uint16_t* levels_cleared, uint16_t* total_stars, uint16_t* courses_started,
                   uint8_t domain_cleared[6]) const;

private:
    CourseProgress* FindOrInsert(uint16_t game_id);

    std::array<CourseProgress, kMaxCourses> entries_{};
    size_t count_ = 0;
};

struct ThinkingLevelOutput {
    bool redraw = false;
    uint16_t clip = 0;
    bool chosen = false;
    bool back = false;
    bool finished = false;
    uint8_t selected_level = 0;
};

// Pure level-selector menu for any Thinking Course (sliding 3-card rail of 第1关..第N关).
class ThinkingLevelMenu {
public:
    static constexpr uint32_t kIdleExitMs = GameSession::kIdleExitMs;
    static constexpr uint16_t kClipPrompt = kGameTonePrompt;

    ThinkingLevelOutput Open(GameChoice course, uint16_t course_art, uint8_t level_count,
                             uint8_t start_level, uint8_t cleared_mask,
                             const uint8_t level_stars[kThinkingMaxLevels], uint32_t now_ms);
    ThinkingLevelOutput Input(GameInput input, uint32_t now_ms);
    ThinkingLevelOutput PickSlot(uint8_t slot, uint32_t now_ms);
    ThinkingLevelOutput PageStep(int delta, uint32_t now_ms);
    ThinkingLevelOutput Tick(uint32_t now_ms);
    void Close() { active_ = false; }

    bool Active() const { return active_; }
    GameChoice Course() const { return course_; }
    uint8_t LevelCount() const { return level_count_; }
    uint8_t SelectedLevel() const { return index_; }
    GameView View() const;

private:
    GameChoice course_ = GameChoice::None;
    uint16_t course_art_ = 0;
    uint8_t level_count_ = 0;
    uint8_t index_ = 0;
    uint8_t cleared_mask_ = 0;
    std::array<uint8_t, kThinkingMaxLevels> level_stars_{};
    bool active_ = false;
    uint32_t last_input_ms_ = 0;
};

}  // namespace kid_app
