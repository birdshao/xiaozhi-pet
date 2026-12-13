#include "kid_app/thinking_course.h"

#include <algorithm>
#include <cstring>
#ifdef ESP_PLATFORM
#include <nvs.h>
#endif

namespace kid_app {
namespace {

constexpr ThinkingCourseSpec kThinkingSpecs[] = {
    // 1. Number sense & arithmetic
    {GameChoice::Counting, 29, 6, 8, ThinkingDomain::Math, "数一数"},
    {GameChoice::CountCompare, 61, 6, 8, ThinkingDomain::Math, "比多少"},
    {GameChoice::AddSub, 60, 6, 8, ThinkingDomain::Math, "加减法"},
    {GameChoice::Quiz, kBuiltinGameId, 5, 8, ThinkingDomain::Math, "综合挑战"},
    // 2. Logic & reasoning
    {GameChoice::Pattern, 34, 6, 8, ThinkingDomain::Logic, "找规律"},
    {GameChoice::SequenceNext, 64, 6, 8, ThinkingDomain::Logic, "排顺序"},
    {GameChoice::OddOneOut, 62, 5, 8, ThinkingDomain::Logic, "找不同类"},
    {GameChoice::Classify, 35, 5, 8, ThinkingDomain::Logic, "分一分"},
    {GameChoice::SizeOrder, 33, 5, 8, ThinkingDomain::Logic, "排大小"},
    // 3. Space & geometry
    {GameChoice::Shapes, 28, 5, 8, ThinkingDomain::Space, "找形状"},
    {GameChoice::HalfMatch, 63, 6, 8, ThinkingDomain::Space, "拼一半"},
    {GameChoice::Shadow, 36, 5, 8, ThinkingDomain::Space, "找影子"},
    {GameChoice::WhereIsIt, 65, 5, 8, ThinkingDomain::Space, "在哪里"},
    {GameChoice::LeftRight, 37, 5, 8, ThinkingDomain::Space, "辨左右"},
    // 4. Observation & memory
    {GameChoice::SpotDiff, 31, 5, 8, ThinkingDomain::Observe, "找不同"},
    {GameChoice::Memory4, 21, 4, 0, ThinkingDomain::Observe, "翻翻乐"},
    {GameChoice::Memory6, 22, 4, 0, ThinkingDomain::Observe, "六牌记忆"},
    {GameChoice::MamaBaby, 32, 5, 8, ThinkingDomain::Observe, "找宝宝"},
    // 5. Time, emotion & daily life
    {GameChoice::Clock, 38, 4, 8, ThinkingDomain::Life, "认时钟"},
    {GameChoice::Weather, 39, 4, 8, ThinkingDomain::Life, "看天气"},
    {GameChoice::EmotionMatch, 66, 4, 8, ThinkingDomain::Life, "猜心情"},
    {GameChoice::DailySafety, 67, 4, 8, ThinkingDomain::Life, "讲安全"},
    // 6. Merged KPG1 TF-card enlightenment courses (level_count derived from pack rounds)
    {GameChoice::PostOffice, 20001, 0, 8, ThinkingDomain::Pack, "小邮局"},
    {GameChoice::AnimalSounds, 20002, 0, 8, ThinkingDomain::Pack, "听动物"},
    {GameChoice::PictureCount, 20003, 0, 8, ThinkingDomain::Pack, "数图卡"},
    {GameChoice::ShapesStars, 20031, 0, 8, ThinkingDomain::Pack, "小星星"},
    {GameChoice::SizeCompare, 20032, 0, 8, ThinkingDomain::Pack, "排大小课"},
    {GameChoice::CountPlus, 20033, 0, 8, ThinkingDomain::Pack, "数感课"},
    {GameChoice::AnimalHabits, 20034, 0, 8, ThinkingDomain::Pack, "动物朋友"},
    {GameChoice::BlockTower, 20035, 0, 8, ThinkingDomain::Pack, "积木塔"},
    {GameChoice::GoodHabits, 20036, 0, 8, ThinkingDomain::Pack, "好习惯"},
};

constexpr size_t kThinkingSpecCount = sizeof(kThinkingSpecs) / sizeof(kThinkingSpecs[0]);

uint32_t Crc32(const uint8_t* data, size_t len) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (int b = 0; b < 8; ++b)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return ~crc;
}

void PutLe16(uint8_t* p, uint16_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

void PutLe32(uint8_t* p, uint32_t v) {
    for (int i = 0; i < 4; ++i) p[i] = static_cast<uint8_t>((v >> (8 * i)) & 0xFFu);
}

uint16_t GetLe16(const uint8_t* p) {
    return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
}

uint32_t GetLe32(const uint8_t* p) {
    uint32_t v = 0;
    for (int i = 0; i < 4; ++i) v |= static_cast<uint32_t>(p[i]) << (8 * i);
    return v;
}

bool SameQuestion(const GameRound& a, const GameRound& b) {
    return a.kind == b.kind && a.question_art == b.question_art &&
           a.option_count == b.option_count && a.correct == b.correct &&
           a.option_art == b.option_art;
}

// Cross-domain challenge builder for GameChoice::Quiz (5 levels x 8 = 40 questions).
bool BuildQuizChallengeLevel(uint8_t level_index, GameRound* out, size_t max_out,
                             size_t* out_count) {
    if (level_index >= 5 || !out || max_out < kThinkingRoundsPerLevel || !out_count) return false;
    static const PlayGame kSources[8] = {
        PlayGame::Shapes,       PlayGame::Counting, PlayGame::AddSub,     PlayGame::CountCompare,
        PlayGame::Pattern,      PlayGame::HalfMatch, PlayGame::SequenceNext, PlayGame::OddOneOut,
    };
    size_t n = 0;
    for (size_t i = 0; i < 8 && n < max_out; ++i) {
        size_t bank_n = 0;
        const GameRound* bank = PlayBank(kSources[i], &bank_n);
        if (!bank || bank_n == 0) continue;
        // Pick a progressively harder question from each bank according to level_index (0..4).
        const size_t idx =
            std::min<size_t>(bank_n - 1, (bank_n * level_index) / 5 + ((i * 3 + level_index) % 6));
        if (GameRoundValid(bank[idx])) out[n++] = bank[idx];
    }
    *out_count = n;
    return n > 0;
}

// V22 Phase B: For 3-year-old toddlers on Level 0, simplify 3-option rounds into
// 2-option rounds (correct option + 1 distractor, slot 2 zeroed) so 3yo starts strong.
void SimplifyRoundForToddler(GameRound* r) {
    if (!r || r->option_count <= 2 || r->correct >= r->option_count) return;
    const uint8_t right = r->correct;
    const uint8_t keep_dist = (right == 0) ? 1 : 0;
    const uint8_t first = right < keep_dist ? right : keep_dist;
    const uint8_t second = right > keep_dist ? right : keep_dist;
    const uint16_t art0 = r->option_art[first];
    const uint16_t clip0 = r->option_clip[first];
    const uint16_t art1 = r->option_art[second];
    const uint16_t clip1 = r->option_clip[second];
    r->option_art[0] = art0;
    r->option_clip[0] = clip0;
    r->option_art[1] = art1;
    r->option_clip[1] = clip1;
    r->option_art[2] = 0;
    r->option_clip[2] = 0;
    r->option_count = 2;
    r->correct = (right == first) ? 0 : 1;
}

void ApplyToddlerAdapt(GameRound* out, size_t* out_count, uint8_t level_index, bool toddler_mode) {
    if (!toddler_mode || !out || !out_count || *out_count == 0) return;
    if (level_index <= 1 && *out_count > kThinkingToddlerRoundsPerLevel) {
        *out_count = kThinkingToddlerRoundsPerLevel;
    }
    if (level_index == 0) {
        for (size_t i = 0; i < *out_count; ++i) SimplifyRoundForToddler(&out[i]);
    }
}

}  // namespace

const ThinkingCourseSpec* ThinkingCourses(size_t* count) {
    if (count) *count = kThinkingSpecCount;
    return kThinkingSpecs;
}

const ThinkingCourseSpec* FindThinkingCourse(GameChoice choice) {
    for (const ThinkingCourseSpec& s : kThinkingSpecs)
        if (s.choice == choice) return &s;
    return nullptr;
}

bool IsThinkingCourseChoice(GameChoice choice) { return FindThinkingCourse(choice) != nullptr; }

bool IsMemoryThinkingChoice(GameChoice choice) {
    return choice == GameChoice::Memory4 || choice == GameChoice::Memory6;
}

uint8_t ThinkingCourseLevelCount(GameChoice choice, size_t kpg_round_count) {
    const ThinkingCourseSpec* spec = FindThinkingCourse(choice);
    if (!spec) return 0;
    if (spec->level_count > 0) return spec->level_count;
    if (kpg_round_count == 0) return 1;
    const size_t levels = (kpg_round_count + kThinkingRoundsPerLevel - 1) / kThinkingRoundsPerLevel;
    return static_cast<uint8_t>(std::min<size_t>(std::max<size_t>(1, levels), kThinkingMaxLevels));
}

uint16_t ThinkingCourseGameId(GameChoice choice, uint16_t kpg_content_id) {
    if (kpg_content_id != 0) return kpg_content_id;
    const ThinkingCourseSpec* spec = FindThinkingCourse(choice);
    return spec ? spec->game_id : uint16_t{0};
}

bool BuildThinkingLevelPool(GameChoice choice, uint8_t level_index, const ThinkingLiveEnv& env,
                            const GameRound* kpg_rounds, size_t kpg_count, GameRound* out,
                            size_t max_out, size_t* out_count, bool toddler_mode) {
    if (!out || max_out == 0 || !out_count) return false;
    *out_count = 0;
    const ThinkingCourseSpec* spec = FindThinkingCourse(choice);
    if (!spec || IsMemoryThinkingChoice(choice)) return false;

    // 1. KPG1 TF-card course: partition pack into sequential 8-round levels.
    if (spec->domain == ThinkingDomain::Pack) {
        if (!kpg_rounds || kpg_count == 0) return false;
        const uint8_t levels = ThinkingCourseLevelCount(choice, kpg_count);
        if (level_index >= levels) return false;
        const size_t start = static_cast<size_t>(level_index) * kThinkingRoundsPerLevel;
        if (start >= kpg_count) return false;
        const size_t avail = std::min<size_t>(kpg_count - start, kThinkingRoundsPerLevel);
        const size_t take = std::min<size_t>(avail, max_out);
        for (size_t i = 0; i < take; ++i) out[i] = kpg_rounds[start + i];
        *out_count = take;
        ApplyToddlerAdapt(out, out_count, level_index, toddler_mode);
        return *out_count > 0;
    }

    if (level_index >= spec->level_count) return false;

    // 2. Comprehensive Quiz challenge: 5 graduated cross-domain levels x 8 questions.
    if (choice == GameChoice::Quiz) {
        if (!BuildQuizChallengeLevel(level_index, out, max_out, out_count)) return false;
        ApplyToddlerAdapt(out, out_count, level_index, toddler_mode);
        return *out_count > 0;
    }

    // 3. Built-in PlayGame card courses: slice exact 8-question band from graduated bank.
    const PlayGame pg = PlayGameOf(choice);
    if (!IsCardGame(pg)) return false;
    size_t bank_count = 0;
    const GameRound* bank = PlayBank(pg, &bank_count);
    if (!bank || bank_count == 0) return false;

    const size_t want = std::min<size_t>(kThinkingRoundsPerLevel, max_out);
    size_t n = 0;

    // On Level 0 of Clock / Weather, anchor question 0 to the live RTC / SHTC3 reading,
    // then fill the remaining 7 questions cleanly from the expanded 32-round bank.
    if (level_index == 0 && pg == PlayGame::Clock) {
        GameRound live[3]{};
        if (BuildClockPool(env.clock_ok, env.hour24, env.minute, live) > 0 &&
            GameRoundValid(live[0])) {
            out[n++] = live[0];
        }
    } else if (level_index == 0 && pg == PlayGame::Weather) {
        GameRound live[3]{};
        if (BuildWeatherPool(env.temp_ok, env.temp_c10, live) > 0 && GameRoundValid(live[0])) {
            out[n++] = live[0];
        }
    }

    const size_t start = static_cast<size_t>(level_index) * kThinkingRoundsPerLevel;
    for (size_t offset = 0; offset < bank_count && n < want; ++offset) {
        const GameRound& candidate = bank[(start + offset) % bank_count];
        bool dup = false;
        for (size_t j = 0; j < n; ++j) {
            if (SameQuestion(out[j], candidate)) {
                dup = true;
                break;
            }
        }
        if (!dup && GameRoundValid(candidate)) out[n++] = candidate;
    }
    *out_count = n;
    ApplyToddlerAdapt(out, out_count, level_index, toddler_mode);
    return *out_count > 0;
}

uint8_t ThinkingLessonStars(uint8_t main_rounds, uint8_t first_try_correct, uint8_t total_correct) {
    if (total_correct == 0) return 0;
    if (main_rounds == 0) return 1;
    if (static_cast<uint16_t>(first_try_correct) * 4u >= static_cast<uint16_t>(main_rounds) * 3u)
        return 3;
    if (static_cast<uint16_t>(first_try_correct) * 2u >= static_cast<uint16_t>(main_rounds))
        return 2;
    return 1;
}

// ---- ThinkingProgressStore ----

void ThinkingProgressStore::Clear() {
    entries_.fill(CourseProgress{});
    count_ = 0;
}

const ThinkingProgressStore::CourseProgress* ThinkingProgressStore::Find(uint16_t game_id) const {
    if (game_id == 0) return nullptr;
    for (size_t i = 0; i < count_; ++i)
        if (entries_[i].game_id == game_id) return &entries_[i];
    return nullptr;
}

ThinkingProgressStore::CourseProgress* ThinkingProgressStore::FindOrInsert(uint16_t game_id) {
    if (game_id == 0) return nullptr;
    for (size_t i = 0; i < count_; ++i)
        if (entries_[i].game_id == game_id) return &entries_[i];
    if (count_ >= kMaxCourses) return nullptr;
    CourseProgress& e = entries_[count_++];
    e = CourseProgress{};
    e.game_id = game_id;
    return &e;
}

bool ThinkingProgressStore::RecordLevelComplete(uint16_t game_id, uint8_t level_index,
                                                uint8_t level_count, uint8_t earned_stars) {
    if (game_id == 0 || level_index >= kThinkingMaxLevels || level_count == 0 ||
        level_index >= level_count) {
        return false;
    }
    CourseProgress* e = FindOrInsert(game_id);
    if (!e) return false;
    const uint8_t clamped_stars = earned_stars == 0 ? 1 : (earned_stars > 3 ? 3 : earned_stars);
    e->cleared_mask |= static_cast<uint8_t>(1u << level_index);
    if (clamped_stars > e->level_stars[level_index]) e->level_stars[level_index] = clamped_stars;
    e->last_level = level_index;
    if (e->completed_count < 65535u) ++e->completed_count;
    return true;
}

uint8_t ThinkingProgressStore::ClearedMask(uint16_t game_id) const {
    const CourseProgress* e = Find(game_id);
    return e ? e->cleared_mask : 0;
}

uint8_t ThinkingProgressStore::ClearedCount(uint16_t game_id, uint8_t level_count) const {
    const uint8_t mask = ClearedMask(game_id);
    const uint8_t cap = std::min<uint8_t>(level_count, kThinkingMaxLevels);
    uint8_t n = 0;
    for (uint8_t i = 0; i < cap; ++i)
        if (mask & static_cast<uint8_t>(1u << i)) ++n;
    return n;
}

uint8_t ThinkingProgressStore::LevelStars(uint16_t game_id, uint8_t level_index) const {
    const CourseProgress* e = Find(game_id);
    if (!e || level_index >= kThinkingMaxLevels) return 0;
    return e->level_stars[level_index];
}

uint8_t ThinkingProgressStore::NextRecommendedLevel(uint16_t game_id, uint8_t level_count) const {
    if (level_count == 0) return 0;
    const uint8_t mask = ClearedMask(game_id);
    const uint8_t cap = std::min<uint8_t>(level_count, kThinkingMaxLevels);
    for (uint8_t i = 0; i < cap; ++i)
        if (!(mask & static_cast<uint8_t>(1u << i))) return i;
    return 0;  // all levels cleared: offer fresh replay from level 1
}

uint8_t ThinkingProgressStore::CourseSummaryStars(uint16_t game_id, uint8_t level_count) const {
    if (level_count == 0) return 0;
    const uint8_t cleared = ClearedCount(game_id, level_count);
    if (cleared == 0) return 0;
    if (cleared >= level_count) return 3;
    if (cleared * 2 >= level_count) return 2;
    return 1;
}

void ThinkingProgressStore::CopyLevelStars(uint16_t game_id,
                                           uint8_t out[kThinkingMaxLevels]) const {
    for (uint8_t i = 0; i < kThinkingMaxLevels; ++i) out[i] = LevelStars(game_id, i);
}

bool ThinkingProgressStore::Encode(uint8_t* out, size_t max_bytes, size_t* out_len) const {
    if (!out || !out_len) return false;
    const size_t need = kHeaderBytes + count_ * kEntryWireBytes + kCrcBytes;
    if (need > max_bytes) return false;
    out[0] = 'K';
    out[1] = 'T';
    out[2] = 'C';
    out[3] = 'P';
    PutLe16(out + 4, 1);  // schema version 1
    out[6] = static_cast<uint8_t>(count_);
    out[7] = 0;
    size_t pos = kHeaderBytes;
    for (size_t i = 0; i < count_; ++i) {
        const CourseProgress& e = entries_[i];
        PutLe16(out + pos, e.game_id);
        out[pos + 2] = e.cleared_mask;
        out[pos + 3] = e.last_level;
        for (size_t k = 0; k < kThinkingMaxLevels; ++k) out[pos + 4 + k] = e.level_stars[k];
        PutLe16(out + pos + 12, e.completed_count);
        pos += kEntryWireBytes;
    }
    PutLe32(out + pos, Crc32(out, pos));
    *out_len = pos + kCrcBytes;
    return true;
}

bool ThinkingProgressStore::Decode(const uint8_t* data, size_t len) {
    if (!data || len < kHeaderBytes + kCrcBytes) return false;
    if (data[0] != 'K' || data[1] != 'T' || data[2] != 'C' || data[3] != 'P') return false;
    if (GetLe16(data + 4) != 1) return false;
    const uint8_t n = data[6];
    if (n > kMaxCourses) return false;
    const size_t expect = kHeaderBytes + static_cast<size_t>(n) * kEntryWireBytes + kCrcBytes;
    if (len != expect) return false;
    if (GetLe32(data + expect - kCrcBytes) != Crc32(data, expect - kCrcBytes)) return false;

    Clear();
    size_t pos = kHeaderBytes;
    for (uint8_t i = 0; i < n; ++i) {
        CourseProgress e{};
        e.game_id = GetLe16(data + pos);
        e.cleared_mask = data[pos + 2];
        e.last_level = data[pos + 3];
        for (size_t k = 0; k < kThinkingMaxLevels; ++k)
            e.level_stars[k] = data[pos + 4 + k] > 3 ? 3 : data[pos + 4 + k];
        e.completed_count = GetLe16(data + pos + 12);
        pos += kEntryWireBytes;
        if (e.game_id != 0) entries_[count_++] = e;
    }
    return true;
}

bool ThinkingProgressStore::LoadFromNvs() {
#ifdef ESP_PLATFORM
    nvs_handle_t h = 0;
    if (nvs_open("pet_think", NVS_READONLY, &h) != ESP_OK) return false;
    std::array<uint8_t, kMaxWireBytes> buf{};
    size_t len = buf.size();
    bool ok = false;
    if (nvs_get_blob(h, "prog_v1", buf.data(), &len) == ESP_OK && len > 0) {
        ok = Decode(buf.data(), len);
    }
    nvs_close(h);
    return ok;
#else
    return false;
#endif
}

bool ThinkingProgressStore::SaveToNvs() const {
#ifdef ESP_PLATFORM
    std::array<uint8_t, kMaxWireBytes> buf{};
    size_t len = 0;
    if (!Encode(buf.data(), buf.size(), &len) || len == 0) return false;
    nvs_handle_t h = 0;
    if (nvs_open("pet_think", NVS_READWRITE, &h) != ESP_OK) return false;
    const bool ok = nvs_set_blob(h, "prog_v1", buf.data(), len) == ESP_OK &&
                    nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
#else
    return false;
#endif
}

void ThinkingProgressStore::Summarize(uint16_t* levels_cleared, uint16_t* total_stars,
                                      uint16_t* courses_started, uint8_t domain_cleared[6]) const {
    uint16_t lc = 0;
    uint16_t ts = 0;
    uint16_t cs = 0;
    uint8_t dom[6]{};
    for (size_t i = 0; i < count_; ++i) {
        const CourseProgress& e = entries_[i];
        if (e.cleared_mask == 0) continue;
        ++cs;
        uint8_t bits = 0;
        for (uint8_t lv = 0; lv < kThinkingMaxLevels; ++lv) {
            if ((e.cleared_mask & (1u << lv)) != 0) {
                ++bits;
                ts = static_cast<uint16_t>(ts + (e.level_stars[lv] > 3 ? 3 : e.level_stars[lv]));
            }
        }
        lc = static_cast<uint16_t>(lc + bits);
        size_t dom_idx = static_cast<size_t>(ThinkingDomain::Pack);
        for (const ThinkingCourseSpec& spec : kThinkingSpecs) {
            if (spec.game_id != 0 && spec.game_id == e.game_id) {
                dom_idx = static_cast<size_t>(spec.domain);
                break;
            }
        }
        if (dom_idx < 6) {
            const uint16_t next = static_cast<uint16_t>(dom[dom_idx] + bits);
            dom[dom_idx] = next > 255u ? 255u : static_cast<uint8_t>(next);
        }
    }
    if (levels_cleared) *levels_cleared = lc;
    if (total_stars) *total_stars = ts;
    if (courses_started) *courses_started = cs;
    if (domain_cleared) {
        for (size_t k = 0; k < 6; ++k) domain_cleared[k] = dom[k];
    }
}

// ---- ThinkingLevelMenu ----

ThinkingLevelOutput ThinkingLevelMenu::Open(GameChoice course, uint16_t course_art,
                                            uint8_t level_count, uint8_t start_level,
                                            uint8_t cleared_mask,
                                            const uint8_t level_stars[kThinkingMaxLevels],
                                            uint32_t now_ms) {
    ThinkingLevelOutput out{};
    if (level_count == 0 || course_art == 0) {
        active_ = false;
        out.finished = true;
        return out;
    }
    course_ = course;
    course_art_ = course_art;
    level_count_ = std::min<uint8_t>(level_count, kThinkingMaxLevels);
    index_ = std::min<uint8_t>(start_level, static_cast<uint8_t>(level_count_ - 1));
    cleared_mask_ = cleared_mask;
    level_stars_.fill(0);
    if (level_stars) {
        for (uint8_t i = 0; i < level_count_; ++i)
            level_stars_[i] = level_stars[i] > 3 ? 3 : level_stars[i];
    }
    active_ = true;
    last_input_ms_ = now_ms;
    out.redraw = true;
    out.clip = kClipPrompt;
    out.selected_level = index_;
    return out;
}

ThinkingLevelOutput ThinkingLevelMenu::Input(GameInput input, uint32_t now_ms) {
    ThinkingLevelOutput out{};
    if (!active_) return out;
    last_input_ms_ = now_ms;
    if (input == GameInput::Long) {
        active_ = false;
        out.back = true;
        return out;
    }
    if (input == GameInput::Up || input == GameInput::Down) {
        const uint8_t next = input == GameInput::Up
                                 ? static_cast<uint8_t>((index_ + level_count_ - 1) % level_count_)
                                 : static_cast<uint8_t>((index_ + 1) % level_count_);
        if (next == index_) return out;
        index_ = next;
        out.redraw = true;
        out.selected_level = index_;
        out.clip = GameArtTone(ThinkingLevelArt(static_cast<uint8_t>(index_ + 1),
                                                (cleared_mask_ & (1u << index_)) != 0));
        return out;
    }
    // Short press: launch selected level!
    active_ = false;
    out.chosen = true;
    out.selected_level = index_;
    out.clip = kGameClipRight;
    return out;
}

ThinkingLevelOutput ThinkingLevelMenu::PickSlot(uint8_t slot, uint32_t now_ms) {
    ThinkingLevelOutput out{};
    if (!active_ || level_count_ == 0) return out;
    if (slot >= level_count_) return out;
    index_ = slot;
    return Input(GameInput::Press, now_ms);
}

ThinkingLevelOutput ThinkingLevelMenu::PageStep(int delta, uint32_t now_ms) {
    ThinkingLevelOutput out{};
    if (!active_ || level_count_ <= 1 || delta == 0) return out;
    last_input_ms_ = now_ms;
    uint8_t next = index_;
    if (level_count_ <= 3) {
        next = static_cast<uint8_t>((index_ + level_count_ + (delta > 0 ? 1 : -1)) % level_count_);
    } else if (delta > 0) {
        next = (index_ + 1 >= level_count_)
                   ? 0u
                   : static_cast<uint8_t>(std::min<int>(level_count_ - 1, static_cast<int>(index_) + 3));
    } else {
        next = (index_ == 0)
                   ? static_cast<uint8_t>(level_count_ - 1)
                   : static_cast<uint8_t>(std::max<int>(0, static_cast<int>(index_) - 3));
    }
    if (next == index_) return out;
    index_ = next;
    out.redraw = true;
    out.selected_level = index_;
    out.clip = GameArtTone(ThinkingLevelArt(static_cast<uint8_t>(index_ + 1),
                                            (cleared_mask_ & (1u << index_)) != 0));
    return out;
}

ThinkingLevelOutput ThinkingLevelMenu::Tick(uint32_t now_ms) {
    ThinkingLevelOutput out{};
    if (active_ && static_cast<int32_t>(now_ms - (last_input_ms_ + SelfTestClock::Scaled(kIdleExitMs))) >= 0) {
        active_ = false;
        out.finished = true;
        out.clip = kGameClipBye;
    }
    return out;
}

GameView ThinkingLevelMenu::View() const {
    GameView v{};
    if (!active_ || level_count_ == 0) return v;
    v.question_art = course_art_;
    const uint8_t shown = std::min<uint8_t>(level_count_, 3);
    v.option_count = shown;
    // Sliding 3-card window keeping highlighted level centered when possible (matches GameMenu).
    uint8_t first = 0;
    if (level_count_ > 3) {
        if (index_ == 0) first = 0;
        else if (index_ + 1 >= level_count_) first = static_cast<uint8_t>(level_count_ - 3);
        else first = static_cast<uint8_t>(index_ - 1);
    }
    v.highlight = static_cast<uint8_t>(index_ - first);
    for (uint8_t i = 0; i < shown; ++i) {
        const uint8_t lvl = static_cast<uint8_t>(first + i);
        const bool cleared = (cleared_mask_ & static_cast<uint8_t>(1u << lvl)) != 0;
        v.options[i] = ThinkingLevelArt(static_cast<uint8_t>(lvl + 1), cleared);
        v.option_stars[i] = level_stars_[lvl];
    }
    return v;
}

}  // namespace kid_app
