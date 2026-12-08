#pragma once

#include "kid_app/game_pack_reader.h"
#include "kid_app/pilot_course.h"

#include <cstddef>
#include <cstdint>
#include <memory>

namespace kid_app {

// LCP-10 V1: parent selects a pre-installed KPG1 before boot by writing
// /games/active.txt = <short ASCII pack id> + optional newline.
// Deliberately NO runtime hot switch: the audio worker and input task share
// GamePackReader and its underlying FILE* for the entire boot.
class GameCourseLoader {
public:
    static constexpr size_t kNameBytes = 16;  // 3..15 ASCII characters
    enum class Choice : uint8_t { Missing, Valid, Invalid };
    enum class Result : uint8_t {
        NotStarted, Selected, Default, FallbackDefault, Builtin,
    };

    // Strict, non-allocating parser; accepts optional LF or CRLF once.
    // Rejects traversal, spaces, non-ASCII and overlong names.
    static bool ParsePackId(const char* text, size_t size,
                            char (&output)[kNameBytes]);

    // Call exactly once, on the original pet_prompt initialization task
    // BEFORE any GameSession/PCM playback. Returns false => builtin questions.
    // The loader owns the one opened file and validated KPG1 for the lifetime
    // of the firmware instance. Calling again does not reload or swap it.
    bool LoadAtBoot(const char* games_directory);

    bool Ready() const { return pack_.Ready(); }
    GamePackReader* Pack() { return Ready() ? &pack_ : nullptr; }
    const GamePackReader* Pack() const { return Ready() ? &pack_ : nullptr; }
    const char* LoadedName() const { return loaded_name_; }
    Result State() const { return result_; }
    Choice Selection() const { return choice_; }
    uint16_t ContentId() const { return pack_.ContentId(); }
    size_t Rounds() const { return pack_.RoundCount(); }
    size_t Clips() const { return pack_.ClipCount(); }

private:
    friend class PilotCourseBank;
    Choice ReadActive(const char* root, char (&wanted)[kNameBytes]) const;
    bool TryOpen(const char* root, const char* id, uint16_t expected_id = 0);

    SoundPackFilePort file_;
    GamePackReader pack_;
    bool started_ = false;
    Choice choice_ = Choice::Missing;
    Result result_ = Result::NotStarted;
    char loaded_name_[kNameBytes] = "builtin";
};

// Validate all installed TF courses once before publishing the availability
// mask to other tasks. Validated round/clip tables stay in RAM while at most
// one shared FILE* handle is opened on demand (preserving FATFS max_files=8).
class PilotCourseBank {
public:
    PilotCourseBank();
    ~PilotCourseBank();
    PilotCourseBank(const PilotCourseBank&) = delete;
    PilotCourseBank& operator=(const PilotCourseBank&) = delete;

    uint16_t LoadAtBoot(const char* games_directory, GameCourseLoader& boot);
    GamePackReader* Pack(PilotCourse course) const;
    void ReleaseFile();

private:
    struct SharedFileCache;
    struct CourseSlot;

    std::unique_ptr<SharedFileCache> cache_;
    std::unique_ptr<CourseSlot> owned_[kPilotCourseCount];
    GamePackReader* packs_[kPilotCourseCount]{};
    uint16_t available_ = 0;
    bool started_ = false;
};

const char* GameCourseResultName(GameCourseLoader::Result result);
const char* GameCourseChoiceName(GameCourseLoader::Choice choice);

}  // namespace kid_app
