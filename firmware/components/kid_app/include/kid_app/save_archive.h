#pragma once

#include "kid_app/care_store.h"
#include "kid_app/memory_store.h"
#include "kid_app/pet_atomic_ledger.h"
#include "kid_app/pet_persistence.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

class BookShelf;
struct ShelfView;

enum class SaveResult : uint8_t {
    Committed,
    Rejected,
    StorageError,
};

enum class PortableSaveStatus : uint8_t {
    Ok,
    Corrupt,
    SlotMismatch,
    Rejected,
    StorageError,
};

// V10 power-fail-safe extended companion archive ("KSAV" schema v1).
//
// Keeps PetAtomicLedger::kBytes == 1924 frozen and adds:
//  - 3 independent family save slots (0..2 -> UI 1..3),
//  - up to 32 extended game star entries per slot (V10 brain games 60..67,
//    Sound Guess 40..43, Rhythm Band 44, and future ids; 0..3 monotone),
//  - up to 32 picture-book bookmarks per slot (resume_page 1..33, cleared to 0
//    on completion with finished_count++, plus KPB2 v4 revealed_mask),
//  - up to 24 KPG1 course bookmarks per slot (content_id, resume_round,
//    best_stars 0..3, completed_count, gentle retry_round_mask),
//  - portable SD card ".ksav" ("KSBK" v1 + CRC32) export/import with optional
//    1924-byte PetAtomicLedger::Store::Blob snapshot.
//
// ADR-012 redlines: MemorySource::Voice and MemorySource::Network are strictly
// Rejected on every mutating method; no raw audio or free text is ever stored.
class PetSaveArchive {
public:
    static constexpr uint8_t kSlotCount = 3;
    static constexpr size_t kMaxExtGames = 32;
    static constexpr size_t kMaxBookBookmarks = 32;
    static constexpr size_t kMaxCourseBookmarks = 24;
    static constexpr uint8_t kMaxResumePage = 33;
    static constexpr uint8_t kMaxResumeRound = 64;
    static constexpr uint8_t kMaxStars = kMaxGameStars;
    static constexpr uint64_t kAllBookPageMask = (uint64_t{1} << kMaxResumePage) - 1u;

    static constexpr uint16_t kSchemaVersion = 1;
    static constexpr uint16_t kPortableVersion = 1;

    static constexpr size_t kHeaderBytes = 20;
    static constexpr size_t kSlotHeaderBytes = 4;
    static constexpr size_t kExtGameWireBytes = 3;
    static constexpr size_t kBookWireBytes = 14;
    static constexpr size_t kCourseWireBytes = 10;
    static constexpr size_t kCrcBytes = 4;

    static constexpr size_t kMaxSlotWireBytes =
        kSlotHeaderBytes + kMaxExtGames * kExtGameWireBytes +
        kMaxBookBookmarks * kBookWireBytes + kMaxCourseBookmarks * kCourseWireBytes;
    static constexpr size_t kMinBytes =
        kHeaderBytes + kSlotCount * kSlotHeaderBytes + kCrcBytes;
    static constexpr size_t kMaxBytes =
        kHeaderBytes + kSlotCount * kMaxSlotWireBytes + kCrcBytes;

    static constexpr size_t kPortableHeaderBytes = 20;
    static constexpr size_t kMinPortableBytes =
        kPortableHeaderBytes + kSlotHeaderBytes + kCrcBytes;
    static constexpr size_t kMaxPortableBytes =
        kPortableHeaderBytes + kMaxSlotWireBytes + PetAtomicLedger::kBytes + kCrcBytes;

    using PortableBlob = std::array<uint8_t, kMaxPortableBytes>;

    class Store {
    public:
        using Blob = std::array<uint8_t, kMaxBytes>;
        virtual ~Store() = default;
        virtual BlobReadStatus Read(unsigned slot, Blob* out, size_t* length) = 0;
        virtual bool Write(unsigned slot, const Blob& value, size_t length) = 0;
    };

    enum class LoadResult : uint8_t { Ready, Empty, Corrupt, StorageError };

    struct ExtGameStar {
        uint16_t game_id = 0;
        uint8_t stars = 0;  // 1..3 when stored

        bool operator==(const ExtGameStar& o) const {
            return game_id == o.game_id && stars == o.stars;
        }
        bool operator!=(const ExtGameStar& o) const { return !(*this == o); }
    };

    struct BookBookmark {
        uint16_t book_id = 0;
        uint8_t resume_page = 0;       // 0 = start from page 1, 1..33 = saved page
        uint16_t finished_count = 0;   // saturating completion count
        uint64_t revealed_mask = 0;    // bit (page - 1) for KPB2 v4 interactive reveals

        static constexpr uint64_t PageBit(uint8_t page) {
            return (page >= 1 && page <= kMaxResumePage) ? (uint64_t{1} << (page - 1)) : 0;
        }
        bool IsPageRevealed(uint8_t page) const {
            const uint64_t bit = PageBit(page);
            return bit != 0 && (revealed_mask & bit) != 0;
        }
        bool operator==(const BookBookmark& o) const {
            return book_id == o.book_id && resume_page == o.resume_page &&
                   finished_count == o.finished_count && revealed_mask == o.revealed_mask;
        }
        bool operator!=(const BookBookmark& o) const { return !(*this == o); }
    };

    struct CourseBookmark {
        uint16_t content_id = 0;        // e.g. 20001..20036 (or >= 100 KPG1 pack id)
        uint8_t resume_round = 0;       // 0 = none, 1..64 = 1-based next round
        uint8_t best_stars = 0;         // 0..3 monotone, never decreases
        uint16_t completed_count = 0;   // saturating completion count
        uint32_t retry_round_mask = 0;  // bit (round - 1) for rounds 1..32 needing gentle review

        static constexpr uint32_t RoundBit(uint8_t round_1based) {
            return (round_1based >= 1 && round_1based <= 32)
                       ? (uint32_t{1} << (round_1based - 1))
                       : 0u;
        }
        bool NeedsRetry(uint8_t round_1based) const {
            const uint32_t bit = RoundBit(round_1based);
            return bit != 0 && (retry_round_mask & bit) != 0;
        }
        bool operator==(const CourseBookmark& o) const {
            return content_id == o.content_id && resume_round == o.resume_round &&
                   best_stars == o.best_stars && completed_count == o.completed_count &&
                   retry_round_mask == o.retry_round_mask;
        }
        bool operator!=(const CourseBookmark& o) const { return !(*this == o); }
    };

    struct SlotData {
        uint8_t ext_game_count = 0;
        std::array<ExtGameStar, kMaxExtGames> ext_game_stars{};
        uint8_t book_count = 0;
        std::array<BookBookmark, kMaxBookBookmarks> books{};
        uint8_t course_count = 0;
        std::array<CourseBookmark, kMaxCourseBookmarks> courses{};

        uint8_t GameStars(uint16_t game_id) const;
        uint16_t TotalExtGameStars() const;

        const BookBookmark* FindBook(uint16_t book_id) const;
        uint8_t BookResumePage(uint16_t book_id) const;
        uint16_t BookFinishedCount(uint16_t book_id) const;
        uint64_t BookRevealedMask(uint16_t book_id) const;
        bool IsBookPageRevealed(uint16_t book_id, uint8_t page) const;
        uint16_t TotalBooksFinished() const;
        uint8_t BooksInProgressCount() const;

        const CourseBookmark* FindCourse(uint16_t content_id) const;
        uint8_t CourseStars(uint16_t content_id) const;
        uint8_t CourseResumeRound(uint16_t content_id) const;
        uint32_t CourseRetryMask(uint16_t content_id) const;
        uint16_t TotalCourseStars() const;
        uint8_t CoursesCompletedCount() const;

        bool Empty() const {
            return ext_game_count == 0 && book_count == 0 && course_count == 0;
        }
        bool operator==(const SlotData& o) const;
        bool operator!=(const SlotData& o) const { return !(*this == o); }
    };

    explicit PetSaveArchive(Store& storage) : store_(storage) {}

    LoadResult Load();
    bool InitializeFresh();
    bool LoadOrInitialize();

    bool Initialized() const { return initialized_; }
    uint64_t Generation() const { return generation_; }
    int ActiveStorageSlot() const { return active_storage_slot_; }
    uint8_t ActiveSlot() const { return active_slot_; }
    uint8_t ActiveSlotNumber() const { return static_cast<uint8_t>(active_slot_ + 1u); }

    const SlotData& CurrentSlot() const { return slots_[active_slot_]; }
    const SlotData& Slot(uint8_t slot_index) const;

    // Convenience forwarding onto CurrentSlot():
    uint8_t GameStars(uint16_t game_id) const { return CurrentSlot().GameStars(game_id); }
    const BookBookmark* FindBook(uint16_t book_id) const { return CurrentSlot().FindBook(book_id); }
    uint8_t BookResumePage(uint16_t book_id) const { return CurrentSlot().BookResumePage(book_id); }
    uint16_t BookFinishedCount(uint16_t book_id) const {
        return CurrentSlot().BookFinishedCount(book_id);
    }
    uint64_t BookRevealedMask(uint16_t book_id) const {
        return CurrentSlot().BookRevealedMask(book_id);
    }
    bool IsBookPageRevealed(uint16_t book_id, uint8_t page) const {
        return CurrentSlot().IsBookPageRevealed(book_id, page);
    }
    const CourseBookmark* FindCourse(uint16_t content_id) const {
        return CurrentSlot().FindCourse(content_id);
    }
    uint8_t CourseStars(uint16_t content_id) const { return CurrentSlot().CourseStars(content_id); }
    uint8_t CourseResumeRound(uint16_t content_id) const {
        return CurrentSlot().CourseResumeRound(content_id);
    }
    uint32_t CourseRetryMask(uint16_t content_id) const {
        return CurrentSlot().CourseRetryMask(content_id);
    }

    // Slot switching & parent slot wipe (Parent / Device only; Voice/Network rejected).
    SaveResult SelectSlot(uint8_t slot_index, MemorySource source = MemorySource::Parent);
    SaveResult WipeSlot(uint8_t slot_index, MemorySource source = MemorySource::Parent);
    SaveResult WipeCurrentSlot(MemorySource source = MemorySource::Parent) {
        return WipeSlot(active_slot_, source);
    }

    // Extended game stars (0..3 monotone, never decreases).
    SaveResult RecordGameStars(uint16_t game_id, uint8_t stars,
                               MemorySource source = MemorySource::Device);
    SaveResult NoteGameCompleted(uint16_t game_id,
                                 MemorySource source = MemorySource::Device);

    // Picture-book reading progress & KPB2 v4 interactive reveal bitmap.
    // When total_pages > 0 and page >= total_pages, resume_page resets to 0
    // (start fresh next time) and finished_count increments, keeping revealed_mask.
    SaveResult SaveBookProgress(uint16_t book_id, uint8_t page, uint8_t total_pages = 0,
                                MemorySource source = MemorySource::Device);
    SaveResult MarkBookFinished(uint16_t book_id,
                                MemorySource source = MemorySource::Device);
    SaveResult RecordBookReveal(uint16_t book_id, uint8_t page,
                                MemorySource source = MemorySource::Device);

    // KPG1 enlightenment course progress, gentle retry memory & star completion.
    SaveResult SaveCourseProgress(uint16_t content_id, uint8_t resume_round,
                                  uint8_t answered_round = 0, bool needed_retry = false,
                                  MemorySource source = MemorySource::Device);
    SaveResult RecordCourseRetry(uint16_t content_id, uint8_t round_1based,
                                 MemorySource source = MemorySource::Device);
    SaveResult ClearCourseRetry(uint16_t content_id, uint8_t round_1based,
                                MemorySource source = MemorySource::Device);
    SaveResult CompleteCourse(uint16_t content_id, uint8_t earned_stars,
                              uint32_t session_retry_mask = 0,
                              MemorySource source = MemorySource::Device);

    // Portable SD card ".ksav" ("KSBK" v1 + CRC32) backup export & import.
    bool ExportPortableSave(uint8_t slot_index,
                            const PetAtomicLedger::Store::Blob* ledger_blob,
                            PortableBlob* out, size_t* out_len) const;
    bool ExportPortableSave(const PetAtomicLedger::Store::Blob* ledger_blob,
                            PortableBlob* out, size_t* out_len) const {
        return ExportPortableSave(active_slot_, ledger_blob, out, out_len);
    }

    static PortableSaveStatus InspectPortableSave(
        const uint8_t* data, size_t len, uint8_t* out_slot_index, SlotData* out_slot,
        PetAtomicLedger::Store::Blob* out_ledger_blob = nullptr,
        bool* out_has_ledger = nullptr);

    PortableSaveStatus ImportPortableSave(
        const uint8_t* data, size_t len, uint8_t target_slot,
        PetAtomicLedger::Store::Blob* out_ledger_blob = nullptr,
        bool* has_ledger_blob = nullptr,
        MemorySource source = MemorySource::Parent);

    PortableSaveStatus ImportPortableSave(
        const uint8_t* data, size_t len,
        PetAtomicLedger::Store::Blob* out_ledger_blob = nullptr,
        bool* has_ledger_blob = nullptr,
        MemorySource source = MemorySource::Parent) {
        return ImportPortableSave(data, len, active_slot_, out_ledger_blob, has_ledger_blob,
                                  source);
    }

    static bool EncodeArchive(const std::array<SlotData, kSlotCount>& slots,
                              uint8_t active_slot, uint64_t generation,
                              Store::Blob* out, size_t* out_len);
    static bool DecodeArchive(const Store::Blob& blob, size_t length,
                              std::array<SlotData, kSlotCount>* slots,
                              uint8_t* active_slot, uint64_t* generation);

private:
    static bool ChildWriteAllowed(MemorySource source);
    static bool SlotAdminAllowed(MemorySource source);
    bool Commit(const std::array<SlotData, kSlotCount>& next_slots, uint8_t next_active_slot);

    Store& store_;
    std::array<SlotData, kSlotCount> slots_{};
    uint8_t active_slot_ = 0;
    uint64_t generation_ = 0;
    int active_storage_slot_ = -1;
    bool initialized_ = false;
    bool storage_empty_ = false;
};

// Unified game star lookup across CareStore (legacy 24-slot table) and
// PetSaveArchive's active slot (extended built-in games + KPG1 courses).
uint8_t CombinedGameStars(const CareStore& care, const PetSaveArchive& archive, uint16_t game_id);
uint16_t CombinedTotalStars(const CareStore& care, const PetSaveArchive& archive);
uint16_t ArchiveExtraStars(const CareStore& care, const PetSaveArchive& archive);

// Gentle monotone star calculation for a completed KPG1 course session (1..3, never punishes).
uint8_t StarsForCourseResult(uint8_t rounds, uint8_t correct, uint8_t retried_rounds = 0,
                             uint8_t previous_stars = 0);

// Injects mid-book resume_page (>= 2) from `archive` into visible ShelfView cards.
void ApplyShelfBookmarks(const BookShelf& shelf, const PetSaveArchive& archive, ShelfView* view);

// Formats "<base_dir>/slot_<1..3>.ksav"; rejects invalid slot numbers or directory traversal.
bool FormatPortableSavePath(const char* base_dir, uint8_t slot_number_1based,
                            char* out, size_t out_size);

// File-backed SD ".ksav" export & import helpers (creates base_dir if missing on write;
// rejects truncated, overlong or tampered files with PortableSaveStatus::Corrupt on read).
bool WritePortableSaveFile(const char* base_dir, uint8_t slot_number_1based,
                           const PetSaveArchive& archive,
                           const PetAtomicLedger::Store::Blob* ledger_blob = nullptr,
                           size_t* out_bytes = nullptr);

PortableSaveStatus ReadPortableSaveFile(
    const char* base_dir, uint8_t slot_number_1based,
    PetSaveArchive* archive,
    PetAtomicLedger::Store::Blob* out_ledger_blob = nullptr,
    bool* has_ledger_blob = nullptr,
    MemorySource source = MemorySource::Parent,
    size_t* out_bytes = nullptr);

}  // namespace kid_app
