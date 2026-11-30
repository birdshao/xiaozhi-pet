#include "kid_app/save_archive.h"

#include "kid_app/book_shelf.h"
#include "kid_app/shelf_view.h"

#include <algorithm>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <limits>
#include <memory>
#include <sys/stat.h>
#ifdef _WIN32
#include <direct.h>
#endif

namespace kid_app {
namespace {

static_assert(PetAtomicLedger::kBytes == 1924, "PetAtomicLedger::kBytes must remain frozen at 1924");
static_assert(PetSaveArchive::kMinBytes == 36, "empty archive wire size");
static_assert(PetSaveArchive::kMaxSlotWireBytes == 788, "single slot max wire size");
static_assert(PetSaveArchive::kMaxBytes == 2388, "archive max wire size");
static_assert(PetSaveArchive::kMaxPortableBytes == 2736, "portable save max wire size");

constexpr uint8_t kPortableFlagHasLedger = 0x01u;

void Put16(uint8_t* b, size_t p, uint16_t n) {
    b[p] = static_cast<uint8_t>(n);
    b[p + 1] = static_cast<uint8_t>(n >> 8);
}

void Put32(uint8_t* b, size_t p, uint32_t n) {
    for (size_t i = 0; i < 4; ++i) b[p + i] = static_cast<uint8_t>(n >> (8 * i));
}

void Put64(uint8_t* b, size_t p, uint64_t n) {
    for (size_t i = 0; i < 8; ++i) b[p + i] = static_cast<uint8_t>(n >> (8 * i));
}

uint16_t Get16(const uint8_t* b, size_t p) {
    return static_cast<uint16_t>(uint16_t(b[p]) | (uint16_t(b[p + 1]) << 8));
}

uint32_t Get32(const uint8_t* b, size_t p) {
    uint32_t n = 0;
    for (size_t i = 0; i < 4; ++i) n |= uint32_t(b[p + i]) << (8 * i);
    return n;
}

uint64_t Get64(const uint8_t* b, size_t p) {
    uint64_t n = 0;
    for (size_t i = 0; i < 8; ++i) n |= uint64_t(b[p + i]) << (8 * i);
    return n;
}

uint32_t Crc32Span(const uint8_t* data, size_t len) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (unsigned j = 0; j < 8; ++j)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return ~crc;
}

void Saturate16(uint16_t* v) {
    if (*v < UINT16_MAX) ++(*v);
}

size_t LedgerLengthForVersion(uint16_t version) {
    switch (version) {
        case 5: return PetAtomicLedger::kBytes;
        case 4: return PetAtomicLedger::kV4Bytes;
        case 3: return PetAtomicLedger::kV3Bytes;
        case 2: return PetAtomicLedger::kV2Bytes;
        case 1: return PetAtomicLedger::kV1Bytes;
        default: return 0;
    }
}

bool ValidLedgerSnapshot(const PetAtomicLedger::Store::Blob& blob) {
    if (blob[0] != 'K' || blob[1] != 'P' || blob[2] != 'A' || blob[3] != 'J') return false;
    const uint16_t version = Get16(blob.data(), 4);
    const size_t length = LedgerLengthForVersion(version);
    if (length == 0 || Get16(blob.data(), 6) != length) return false;
    if (Get64(blob.data(), 8) == 0 || blob[26] != 0 || blob[27] != 0) return false;
    if (Get32(blob.data(), length - 4) != Crc32Span(blob.data(), length - 4)) return false;
    for (size_t i = length; i < blob.size(); ++i) {
        if (blob[i] != 0) return false;
    }
    return true;
}

bool NonEmptyBook(const PetSaveArchive::BookBookmark& b) {
    return b.resume_page != 0 || b.finished_count != 0 || b.revealed_mask != 0;
}

bool NonEmptyCourse(const PetSaveArchive::CourseBookmark& c) {
    return c.resume_round != 0 || c.best_stars != 0 || c.completed_count != 0 ||
           c.retry_round_mask != 0;
}

bool EncodeSlot(const PetSaveArchive::SlotData& s, uint8_t* out, size_t max_bytes,
                size_t* written) {
    if (!out || !written) return false;
    if (s.ext_game_count > PetSaveArchive::kMaxExtGames ||
        s.book_count > PetSaveArchive::kMaxBookBookmarks ||
        s.course_count > PetSaveArchive::kMaxCourseBookmarks) {
        return false;
    }
    for (size_t i = s.ext_game_count; i < PetSaveArchive::kMaxExtGames; ++i) {
        if (s.ext_game_stars[i] != PetSaveArchive::ExtGameStar{}) return false;
    }
    for (size_t i = s.book_count; i < PetSaveArchive::kMaxBookBookmarks; ++i) {
        if (s.books[i] != PetSaveArchive::BookBookmark{}) return false;
    }
    for (size_t i = s.course_count; i < PetSaveArchive::kMaxCourseBookmarks; ++i) {
        if (s.courses[i] != PetSaveArchive::CourseBookmark{}) return false;
    }

    const size_t need =
        PetSaveArchive::kSlotHeaderBytes +
        size_t(s.ext_game_count) * PetSaveArchive::kExtGameWireBytes +
        size_t(s.book_count) * PetSaveArchive::kBookWireBytes +
        size_t(s.course_count) * PetSaveArchive::kCourseWireBytes;
    if (need > max_bytes) return false;

    out[0] = s.ext_game_count;
    out[1] = s.book_count;
    out[2] = s.course_count;
    out[3] = 0;
    size_t p = PetSaveArchive::kSlotHeaderBytes;

    uint16_t prev_game_id = 0;
    for (size_t i = 0; i < s.ext_game_count; ++i) {
        const auto& e = s.ext_game_stars[i];
        if (e.game_id <= prev_game_id || e.stars == 0 || e.stars > PetSaveArchive::kMaxStars)
            return false;
        prev_game_id = e.game_id;
        Put16(out, p, e.game_id);
        out[p + 2] = e.stars;
        p += PetSaveArchive::kExtGameWireBytes;
    }

    uint16_t prev_book_id = 0;
    for (size_t i = 0; i < s.book_count; ++i) {
        const auto& b = s.books[i];
        if (b.book_id <= prev_book_id || b.resume_page > PetSaveArchive::kMaxResumePage ||
            (b.revealed_mask & ~PetSaveArchive::kAllBookPageMask) != 0 || !NonEmptyBook(b))
            return false;
        prev_book_id = b.book_id;
        Put16(out, p, b.book_id);
        out[p + 2] = b.resume_page;
        out[p + 3] = 0;
        Put16(out, p + 4, b.finished_count);
        Put64(out, p + 6, b.revealed_mask);
        p += PetSaveArchive::kBookWireBytes;
    }

    uint16_t prev_course_id = 0;
    for (size_t i = 0; i < s.course_count; ++i) {
        const auto& c = s.courses[i];
        if (c.content_id <= prev_course_id || c.resume_round > PetSaveArchive::kMaxResumeRound ||
            c.best_stars > PetSaveArchive::kMaxStars || !NonEmptyCourse(c))
            return false;
        prev_course_id = c.content_id;
        Put16(out, p, c.content_id);
        out[p + 2] = c.resume_round;
        out[p + 3] = c.best_stars;
        Put16(out, p + 4, c.completed_count);
        Put32(out, p + 6, c.retry_round_mask);
        p += PetSaveArchive::kCourseWireBytes;
    }

    *written = p;
    return true;
}

bool DecodeSlot(const uint8_t* in, size_t avail, PetSaveArchive::SlotData* out, size_t* consumed) {
    if (!in || !out || !consumed || avail < PetSaveArchive::kSlotHeaderBytes) return false;
    const uint8_t ext_count = in[0];
    const uint8_t book_count = in[1];
    const uint8_t course_count = in[2];
    if (in[3] != 0 ||
        ext_count > PetSaveArchive::kMaxExtGames ||
        book_count > PetSaveArchive::kMaxBookBookmarks ||
        course_count > PetSaveArchive::kMaxCourseBookmarks) {
        return false;
    }

    const size_t need =
        PetSaveArchive::kSlotHeaderBytes +
        size_t(ext_count) * PetSaveArchive::kExtGameWireBytes +
        size_t(book_count) * PetSaveArchive::kBookWireBytes +
        size_t(course_count) * PetSaveArchive::kCourseWireBytes;
    if (need > avail) return false;

    PetSaveArchive::SlotData candidate{};
    candidate.ext_game_count = ext_count;
    candidate.book_count = book_count;
    candidate.course_count = course_count;

    size_t p = PetSaveArchive::kSlotHeaderBytes;
    uint16_t prev_game_id = 0;
    for (size_t i = 0; i < ext_count; ++i) {
        const uint16_t id = Get16(in, p);
        const uint8_t stars = in[p + 2];
        if (id <= prev_game_id || stars == 0 || stars > PetSaveArchive::kMaxStars) return false;
        prev_game_id = id;
        candidate.ext_game_stars[i] = {id, stars};
        p += PetSaveArchive::kExtGameWireBytes;
    }

    uint16_t prev_book_id = 0;
    for (size_t i = 0; i < book_count; ++i) {
        const uint16_t id = Get16(in, p);
        const uint8_t resume_page = in[p + 2];
        const uint8_t pad = in[p + 3];
        const uint16_t finished = Get16(in, p + 4);
        const uint64_t revealed = Get64(in, p + 6);
        PetSaveArchive::BookBookmark bm{id, resume_page, finished, revealed};
        if (id <= prev_book_id || pad != 0 || resume_page > PetSaveArchive::kMaxResumePage ||
            (revealed & ~PetSaveArchive::kAllBookPageMask) != 0 || !NonEmptyBook(bm)) {
            return false;
        }
        prev_book_id = id;
        candidate.books[i] = bm;
        p += PetSaveArchive::kBookWireBytes;
    }

    uint16_t prev_course_id = 0;
    for (size_t i = 0; i < course_count; ++i) {
        const uint16_t id = Get16(in, p);
        const uint8_t resume_round = in[p + 2];
        const uint8_t best_stars = in[p + 3];
        const uint16_t completed = Get16(in, p + 4);
        const uint32_t retry_mask = Get32(in, p + 6);
        PetSaveArchive::CourseBookmark cm{id, resume_round, best_stars, completed, retry_mask};
        if (id <= prev_course_id || resume_round > PetSaveArchive::kMaxResumeRound ||
            best_stars > PetSaveArchive::kMaxStars || !NonEmptyCourse(cm)) {
            return false;
        }
        prev_course_id = id;
        candidate.courses[i] = cm;
        p += PetSaveArchive::kCourseWireBytes;
    }

    *out = candidate;
    *consumed = p;
    return true;
}

int FindExtGameIdx(const PetSaveArchive::SlotData& s, uint16_t game_id) {
    for (size_t i = 0; i < s.ext_game_count; ++i) {
        if (s.ext_game_stars[i].game_id == game_id) return static_cast<int>(i);
    }
    return -1;
}

int FindBookIdx(const PetSaveArchive::SlotData& s, uint16_t book_id) {
    for (size_t i = 0; i < s.book_count; ++i) {
        if (s.books[i].book_id == book_id) return static_cast<int>(i);
    }
    return -1;
}

int FindCourseIdx(const PetSaveArchive::SlotData& s, uint16_t content_id) {
    for (size_t i = 0; i < s.course_count; ++i) {
        if (s.courses[i].content_id == content_id) return static_cast<int>(i);
    }
    return -1;
}

void UpsertExtGame(PetSaveArchive::SlotData* s, uint16_t game_id, uint8_t stars) {
    if (!s || game_id == 0 || stars == 0) return;
    const int idx = FindExtGameIdx(*s, game_id);
    if (idx >= 0) {
        auto& cur = s->ext_game_stars[static_cast<size_t>(idx)].stars;
        if (stars > cur) cur = stars;
        return;
    }
    if (s->ext_game_count < PetSaveArchive::kMaxExtGames) {
        s->ext_game_stars[s->ext_game_count++] = {game_id, stars};
    } else {
        size_t victim = 0;
        for (size_t i = 1; i < PetSaveArchive::kMaxExtGames; ++i) {
            if (s->ext_game_stars[i].stars < s->ext_game_stars[victim].stars) victim = i;
        }
        s->ext_game_stars[victim] = {game_id, stars};
    }
    std::sort(s->ext_game_stars.begin(), s->ext_game_stars.begin() + s->ext_game_count,
              [](const PetSaveArchive::ExtGameStar& a, const PetSaveArchive::ExtGameStar& b) {
                  return a.game_id < b.game_id;
              });
}

PetSaveArchive::BookBookmark* EnsureBookSlot(PetSaveArchive::SlotData* s, uint16_t book_id) {
    const int idx = FindBookIdx(*s, book_id);
    if (idx >= 0) return &s->books[static_cast<size_t>(idx)];
    size_t target = 0;
    if (s->book_count < PetSaveArchive::kMaxBookBookmarks) {
        target = s->book_count++;
    } else {
        target = 0;
        for (size_t i = 0; i < PetSaveArchive::kMaxBookBookmarks; ++i) {
            if (s->books[i].resume_page == 0) {
                target = i;
                break;
            }
        }
    }
    s->books[target] = PetSaveArchive::BookBookmark{};
    s->books[target].book_id = book_id;
    std::sort(s->books.begin(), s->books.begin() + s->book_count,
              [](const PetSaveArchive::BookBookmark& a, const PetSaveArchive::BookBookmark& b) {
                  return a.book_id < b.book_id;
              });
    const int after = FindBookIdx(*s, book_id);
    return after >= 0 ? &s->books[static_cast<size_t>(after)] : nullptr;
}

void PruneEmptyBooks(PetSaveArchive::SlotData* s) {
    size_t w = 0;
    for (size_t r = 0; r < s->book_count; ++r) {
        if (NonEmptyBook(s->books[r])) s->books[w++] = s->books[r];
    }
    for (size_t i = w; i < s->book_count; ++i) s->books[i] = PetSaveArchive::BookBookmark{};
    s->book_count = static_cast<uint8_t>(w);
}

PetSaveArchive::CourseBookmark* EnsureCourseSlot(PetSaveArchive::SlotData* s, uint16_t content_id) {
    const int idx = FindCourseIdx(*s, content_id);
    if (idx >= 0) return &s->courses[static_cast<size_t>(idx)];
    size_t target = 0;
    if (s->course_count < PetSaveArchive::kMaxCourseBookmarks) {
        target = s->course_count++;
    } else {
        target = 0;
        for (size_t i = 0; i < PetSaveArchive::kMaxCourseBookmarks; ++i) {
            if (s->courses[i].resume_round == 0) {
                target = i;
                break;
            }
        }
    }
    s->courses[target] = PetSaveArchive::CourseBookmark{};
    s->courses[target].content_id = content_id;
    std::sort(s->courses.begin(), s->courses.begin() + s->course_count,
              [](const PetSaveArchive::CourseBookmark& a, const PetSaveArchive::CourseBookmark& b) {
                  return a.content_id < b.content_id;
              });
    const int after = FindCourseIdx(*s, content_id);
    return after >= 0 ? &s->courses[static_cast<size_t>(after)] : nullptr;
}

void PruneEmptyCourses(PetSaveArchive::SlotData* s) {
    size_t w = 0;
    for (size_t r = 0; r < s->course_count; ++r) {
        if (NonEmptyCourse(s->courses[r])) s->courses[w++] = s->courses[r];
    }
    for (size_t i = w; i < s->course_count; ++i) s->courses[i] = PetSaveArchive::CourseBookmark{};
    s->course_count = static_cast<uint8_t>(w);
}

}  // namespace

// ---- SlotData queries ----

uint8_t PetSaveArchive::SlotData::GameStars(uint16_t game_id) const {
    if (game_id == 0) return 0;
    const int idx = FindExtGameIdx(*this, game_id);
    return idx >= 0 ? ext_game_stars[static_cast<size_t>(idx)].stars : 0;
}

uint16_t PetSaveArchive::SlotData::TotalExtGameStars() const {
    uint16_t sum = 0;
    for (size_t i = 0; i < ext_game_count; ++i) sum = static_cast<uint16_t>(sum + ext_game_stars[i].stars);
    return sum;
}

const PetSaveArchive::BookBookmark* PetSaveArchive::SlotData::FindBook(uint16_t book_id) const {
    if (book_id == 0) return nullptr;
    const int idx = FindBookIdx(*this, book_id);
    return idx >= 0 ? &books[static_cast<size_t>(idx)] : nullptr;
}

uint8_t PetSaveArchive::SlotData::BookResumePage(uint16_t book_id) const {
    const BookBookmark* b = FindBook(book_id);
    return b ? b->resume_page : 0;
}

uint16_t PetSaveArchive::SlotData::BookFinishedCount(uint16_t book_id) const {
    const BookBookmark* b = FindBook(book_id);
    return b ? b->finished_count : 0;
}

uint64_t PetSaveArchive::SlotData::BookRevealedMask(uint16_t book_id) const {
    const BookBookmark* b = FindBook(book_id);
    return b ? b->revealed_mask : 0;
}

bool PetSaveArchive::SlotData::IsBookPageRevealed(uint16_t book_id, uint8_t page) const {
    const BookBookmark* b = FindBook(book_id);
    return b != nullptr && b->IsPageRevealed(page);
}

uint16_t PetSaveArchive::SlotData::TotalBooksFinished() const {
    uint32_t sum = 0;
    for (size_t i = 0; i < book_count; ++i) sum += books[i].finished_count;
    return sum > UINT16_MAX ? UINT16_MAX : static_cast<uint16_t>(sum);
}

uint8_t PetSaveArchive::SlotData::BooksInProgressCount() const {
    uint8_t n = 0;
    for (size_t i = 0; i < book_count; ++i) {
        if (books[i].resume_page >= 2) ++n;
    }
    return n;
}

const PetSaveArchive::CourseBookmark* PetSaveArchive::SlotData::FindCourse(
    uint16_t content_id) const {
    if (content_id == 0) return nullptr;
    const int idx = FindCourseIdx(*this, content_id);
    return idx >= 0 ? &courses[static_cast<size_t>(idx)] : nullptr;
}

uint8_t PetSaveArchive::SlotData::CourseStars(uint16_t content_id) const {
    const CourseBookmark* c = FindCourse(content_id);
    return c ? c->best_stars : 0;
}

uint8_t PetSaveArchive::SlotData::CourseResumeRound(uint16_t content_id) const {
    const CourseBookmark* c = FindCourse(content_id);
    return c ? c->resume_round : 0;
}

uint32_t PetSaveArchive::SlotData::CourseRetryMask(uint16_t content_id) const {
    const CourseBookmark* c = FindCourse(content_id);
    return c ? c->retry_round_mask : 0;
}

uint16_t PetSaveArchive::SlotData::TotalCourseStars() const {
    uint16_t sum = 0;
    for (size_t i = 0; i < course_count; ++i) sum = static_cast<uint16_t>(sum + courses[i].best_stars);
    return sum;
}

uint8_t PetSaveArchive::SlotData::CoursesCompletedCount() const {
    uint8_t n = 0;
    for (size_t i = 0; i < course_count; ++i) {
        if (courses[i].completed_count > 0) ++n;
    }
    return n;
}

bool PetSaveArchive::SlotData::operator==(const SlotData& o) const {
    return ext_game_count == o.ext_game_count && ext_game_stars == o.ext_game_stars &&
           book_count == o.book_count && books == o.books &&
           course_count == o.course_count && courses == o.courses;
}

// ---- PetSaveArchive codec & persistence ----

bool PetSaveArchive::ChildWriteAllowed(MemorySource source) {
    switch (source) {
        case MemorySource::DialChoice:
        case MemorySource::Button:
        case MemorySource::Device:
        case MemorySource::Parent:
            return true;
        case MemorySource::Voice:
        case MemorySource::Network:
            return false;
    }
    return false;
}

bool PetSaveArchive::SlotAdminAllowed(MemorySource source) {
    switch (source) {
        case MemorySource::Parent:
        case MemorySource::Device:
            return true;
        case MemorySource::DialChoice:
        case MemorySource::Button:
        case MemorySource::Voice:
        case MemorySource::Network:
            return false;
    }
    return false;
}

bool PetSaveArchive::EncodeArchive(const std::array<SlotData, kSlotCount>& slots,
                                   uint8_t active_slot, uint64_t generation,
                                   Store::Blob* out, size_t* out_len) {
    if (!out || !out_len || generation == 0 || active_slot >= kSlotCount) return false;
    auto scratch = std::make_unique<Store::Blob>();
    Store::Blob& b = *scratch;
    b[0] = 'K';
    b[1] = 'S';
    b[2] = 'A';
    b[3] = 'V';
    Put16(b.data(), 4, kSchemaVersion);
    Put64(b.data(), 8, generation);
    b[16] = active_slot;
    b[17] = 0;
    b[18] = 0;
    b[19] = 0;

    size_t pos = kHeaderBytes;
    for (size_t s = 0; s < kSlotCount; ++s) {
        size_t written = 0;
        if (!EncodeSlot(slots[s], b.data() + pos, b.size() - kCrcBytes - pos, &written))
            return false;
        pos += written;
    }
    const size_t total = pos + kCrcBytes;
    if (total < kMinBytes || total > kMaxBytes) return false;
    Put16(b.data(), 6, static_cast<uint16_t>(total));
    Put32(b.data(), pos, Crc32Span(b.data(), pos));
    *out = b;
    *out_len = total;
    return true;
}

bool PetSaveArchive::DecodeArchive(const Store::Blob& blob, size_t length,
                                   std::array<SlotData, kSlotCount>* slots,
                                   uint8_t* active_slot, uint64_t* generation) {
    if (!slots || !active_slot || !generation ||
        length < kMinBytes || length > kMaxBytes) {
        return false;
    }
    const uint8_t* b = blob.data();
    if (b[0] != 'K' || b[1] != 'S' || b[2] != 'A' || b[3] != 'V') return false;
    if (Get16(b, 4) != kSchemaVersion || Get16(b, 6) != length) return false;
    const uint64_t gen = Get64(b, 8);
    const uint8_t act = b[16];
    if (gen == 0 || act >= kSlotCount || b[17] != 0 || b[18] != 0 || b[19] != 0) return false;
    if (Get32(b, length - kCrcBytes) != Crc32Span(b, length - kCrcBytes)) return false;

    auto decoded = std::make_unique<std::array<SlotData, kSlotCount>>();
    size_t pos = kHeaderBytes;
    const size_t payload_end = length - kCrcBytes;
    for (size_t s = 0; s < kSlotCount; ++s) {
        size_t consumed = 0;
        if (!DecodeSlot(b + pos, payload_end - pos, &(*decoded)[s], &consumed)) return false;
        pos += consumed;
    }
    if (pos != payload_end) return false;

    // Canonical round-trip check: every byte in [0, length) must match exactly.
    auto check = std::make_unique<Store::Blob>();
    size_t check_len = 0;
    if (!EncodeArchive(*decoded, act, gen, check.get(), &check_len) || check_len != length)
        return false;
    for (size_t i = 0; i < length; ++i) {
        if ((*check)[i] != blob[i]) return false;
    }

    *slots = *decoded;
    *active_slot = act;
    *generation = gen;
    return true;
}

PetSaveArchive::LoadResult PetSaveArchive::Load() {
    if (initialized_ || storage_empty_) return LoadResult::StorageError;
    bool corrupt = false;
    bool failed = false;
    uint64_t best_gen = 0;
    int best_slot = -1;
    auto best_slots = std::make_unique<std::array<SlotData, kSlotCount>>();
    auto cand_slots = std::make_unique<std::array<SlotData, kSlotCount>>();
    auto b = std::make_unique<Store::Blob>();
    uint8_t best_active = 0;

    for (unsigned slot = 0; slot < 2; ++slot) {
        b->fill(0);
        size_t length = 0;
        const BlobReadStatus st = store_.Read(slot, b.get(), &length);
        if (st == BlobReadStatus::Error) {
            failed = true;
            continue;
        }
        if (st == BlobReadStatus::NotFound) continue;

        *cand_slots = {};
        uint8_t cand_active = 0;
        uint64_t cand_gen = 0;
        if (!DecodeArchive(*b, length, cand_slots.get(), &cand_active, &cand_gen)) {
            corrupt = true;
            continue;
        }
        if (cand_gen > best_gen) {
            best_gen = cand_gen;
            *best_slots = *cand_slots;
            best_active = cand_active;
            best_slot = static_cast<int>(slot);
        }
    }

    if (failed && best_slot < 0) return LoadResult::StorageError;
    if (best_slot < 0) {
        if (corrupt) return LoadResult::Corrupt;
        storage_empty_ = true;
        return LoadResult::Empty;
    }
    if (failed) return LoadResult::StorageError;

    slots_ = *best_slots;
    active_slot_ = best_active;
    generation_ = best_gen;
    active_storage_slot_ = best_slot;
    initialized_ = true;
    return LoadResult::Ready;
}

bool PetSaveArchive::Commit(const std::array<SlotData, kSlotCount>& next_slots,
                            uint8_t next_active_slot) {
    if (generation_ == std::numeric_limits<uint64_t>::max() || next_active_slot >= kSlotCount)
        return false;
    auto next_blob = std::make_unique<Store::Blob>();
    size_t next_len = 0;
    if (!EncodeArchive(next_slots, next_active_slot, generation_ + 1u, next_blob.get(), &next_len))
        return false;
    const unsigned target_slot = active_storage_slot_ == 0 ? 1u : 0u;
    if (!store_.Write(target_slot, *next_blob, next_len)) return false;

    slots_ = next_slots;
    active_slot_ = next_active_slot;
    ++generation_;
    active_storage_slot_ = static_cast<int>(target_slot);
    initialized_ = true;
    storage_empty_ = false;
    return true;
}

bool PetSaveArchive::InitializeFresh() {
    if (!storage_empty_ || initialized_) return false;
    auto fresh = std::make_unique<std::array<SlotData, kSlotCount>>();
    return Commit(*fresh, 0);
}

bool PetSaveArchive::LoadOrInitialize() {
    if (initialized_) return true;
    const LoadResult lr = Load();
    if (lr == LoadResult::Ready) return true;
    if (lr == LoadResult::Empty) return InitializeFresh();
    return false;
}

const PetSaveArchive::SlotData& PetSaveArchive::Slot(uint8_t slot_index) const {
    static const SlotData kEmpty{};
    return slot_index < kSlotCount ? slots_[slot_index] : kEmpty;
}

// ---- Mutations ----

SaveResult PetSaveArchive::SelectSlot(uint8_t slot_index, MemorySource source) {
    if (!SlotAdminAllowed(source) || slot_index >= kSlotCount) return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;
    return Commit(slots_, slot_index) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::WipeSlot(uint8_t slot_index, MemorySource source) {
    if (source != MemorySource::Parent || slot_index >= kSlotCount) return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;
    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    (*next)[slot_index] = SlotData{};
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::RecordGameStars(uint16_t game_id, uint8_t stars, MemorySource source) {
    if (!ChildWriteAllowed(source) || game_id == 0 || stars > kMaxStars)
        return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;
    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    if (stars > 0) UpsertExtGame(&(*next)[active_slot_], game_id, stars);
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::NoteGameCompleted(uint16_t game_id, MemorySource source) {
    if (!ChildWriteAllowed(source) || game_id == 0) return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;
    const uint8_t cur = CurrentSlot().GameStars(game_id);
    const uint8_t next_stars = cur < kMaxStars ? static_cast<uint8_t>(cur + 1u) : kMaxStars;
    return RecordGameStars(game_id, next_stars, source);
}

SaveResult PetSaveArchive::SaveBookProgress(uint16_t book_id, uint8_t page, uint8_t total_pages,
                                            MemorySource source) {
    if (!ChildWriteAllowed(source) || book_id == 0 || page == 0 || page > kMaxResumePage ||
        total_pages > kMaxResumePage) {
        return SaveResult::Rejected;
    }
    if (!initialized_) return SaveResult::StorageError;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    BookBookmark* bm = EnsureBookSlot(&(*next)[active_slot_], book_id);
    if (!bm) return SaveResult::Rejected;
    if (total_pages > 0 && page >= total_pages) {
        bm->resume_page = 0;
        Saturate16(&bm->finished_count);
    } else {
        bm->resume_page = page;
    }
    PruneEmptyBooks(&(*next)[active_slot_]);
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::MarkBookFinished(uint16_t book_id, MemorySource source) {
    if (!ChildWriteAllowed(source) || book_id == 0) return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    BookBookmark* bm = EnsureBookSlot(&(*next)[active_slot_], book_id);
    if (!bm) return SaveResult::Rejected;
    bm->resume_page = 0;
    Saturate16(&bm->finished_count);
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::RecordBookReveal(uint16_t book_id, uint8_t page, MemorySource source) {
    const uint64_t bit = BookBookmark::PageBit(page);
    if (!ChildWriteAllowed(source) || book_id == 0 || bit == 0) return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    BookBookmark* bm = EnsureBookSlot(&(*next)[active_slot_], book_id);
    if (!bm) return SaveResult::Rejected;
    bm->revealed_mask |= bit;
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::SaveCourseProgress(uint16_t content_id, uint8_t resume_round,
                                              uint8_t answered_round, bool needed_retry,
                                              MemorySource source) {
    if (!ChildWriteAllowed(source) || content_id == 0 || resume_round > kMaxResumeRound ||
        answered_round > 32) {
        return SaveResult::Rejected;
    }
    if (!initialized_) return SaveResult::StorageError;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    CourseBookmark* cm = EnsureCourseSlot(&(*next)[active_slot_], content_id);
    if (!cm) return SaveResult::Rejected;
    cm->resume_round = resume_round;
    if (answered_round >= 1 && needed_retry) {
        cm->retry_round_mask |= CourseBookmark::RoundBit(answered_round);
    }
    PruneEmptyCourses(&(*next)[active_slot_]);
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::RecordCourseRetry(uint16_t content_id, uint8_t round_1based,
                                             MemorySource source) {
    const uint32_t bit = CourseBookmark::RoundBit(round_1based);
    if (!ChildWriteAllowed(source) || content_id == 0 || bit == 0) return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    CourseBookmark* cm = EnsureCourseSlot(&(*next)[active_slot_], content_id);
    if (!cm) return SaveResult::Rejected;
    cm->retry_round_mask |= bit;
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::ClearCourseRetry(uint16_t content_id, uint8_t round_1based,
                                            MemorySource source) {
    const uint32_t bit = CourseBookmark::RoundBit(round_1based);
    if (!ChildWriteAllowed(source) || content_id == 0 || bit == 0) return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    const int idx = FindCourseIdx((*next)[active_slot_], content_id);
    if (idx >= 0) {
        (*next)[active_slot_].courses[static_cast<size_t>(idx)].retry_round_mask &= ~bit;
        PruneEmptyCourses(&(*next)[active_slot_]);
    }
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

SaveResult PetSaveArchive::CompleteCourse(uint16_t content_id, uint8_t earned_stars,
                                          uint32_t session_retry_mask, MemorySource source) {
    if (!ChildWriteAllowed(source) || content_id == 0 || earned_stars > kMaxStars)
        return SaveResult::Rejected;
    if (!initialized_) return SaveResult::StorageError;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    CourseBookmark* cm = EnsureCourseSlot(&(*next)[active_slot_], content_id);
    if (!cm) return SaveResult::Rejected;
    cm->resume_round = 0;
    const uint8_t effective = earned_stars == 0 ? 1u : earned_stars;
    if (effective > cm->best_stars) cm->best_stars = effective;
    Saturate16(&cm->completed_count);
    cm->retry_round_mask |= session_retry_mask;
    return Commit(*next, active_slot_) ? SaveResult::Committed : SaveResult::StorageError;
}

// ---- Portable SD card ".ksav" ("KSBK" v1) backup & restore ----

bool PetSaveArchive::ExportPortableSave(uint8_t slot_index,
                                        const PetAtomicLedger::Store::Blob* ledger_blob,
                                        PortableBlob* out, size_t* out_len) const {
    if (!initialized_ || !out || !out_len || slot_index >= kSlotCount) return false;
    if (ledger_blob && !ValidLedgerSnapshot(*ledger_blob)) return false;

    auto scratch = std::make_unique<PortableBlob>();
    PortableBlob& buf = *scratch;
    buf[0] = 'K';
    buf[1] = 'S';
    buf[2] = 'B';
    buf[3] = 'K';
    Put16(buf.data(), 4, kPortableVersion);
    buf[8] = slot_index;
    buf[9] = ledger_blob ? kPortableFlagHasLedger : 0u;
    Put16(buf.data(), 10, 0);
    Put64(buf.data(), 12, generation_);

    size_t slot_bytes = 0;
    if (!EncodeSlot(slots_[slot_index], buf.data() + kPortableHeaderBytes,
                    kMaxSlotWireBytes, &slot_bytes)) {
        return false;
    }
    size_t pos = kPortableHeaderBytes + slot_bytes;
    if (ledger_blob) {
        std::memcpy(buf.data() + pos, ledger_blob->data(), ledger_blob->size());
        pos += ledger_blob->size();
    }
    const size_t total = pos + kCrcBytes;
    if (total < kMinPortableBytes || total > kMaxPortableBytes) return false;
    Put16(buf.data(), 6, static_cast<uint16_t>(total));
    Put32(buf.data(), pos, Crc32Span(buf.data(), pos));

    *out = buf;
    *out_len = total;
    return true;
}

PortableSaveStatus PetSaveArchive::InspectPortableSave(
    const uint8_t* data, size_t len, uint8_t* out_slot_index, SlotData* out_slot,
    PetAtomicLedger::Store::Blob* out_ledger_blob, bool* out_has_ledger) {
    if (out_has_ledger) *out_has_ledger = false;
    if (!data || len < kMinPortableBytes || len > kMaxPortableBytes)
        return PortableSaveStatus::Corrupt;
    if (data[0] != 'K' || data[1] != 'S' || data[2] != 'B' || data[3] != 'K')
        return PortableSaveStatus::Corrupt;
    if (Get16(data, 4) != kPortableVersion || Get16(data, 6) != len)
        return PortableSaveStatus::Corrupt;

    const uint8_t slot_idx = data[8];
    const uint8_t flags = data[9];
    const uint16_t reserved = Get16(data, 10);
    const uint64_t gen = Get64(data, 12);
    if (slot_idx >= kSlotCount || (flags & ~kPortableFlagHasLedger) != 0 ||
        reserved != 0 || gen == 0) {
        return PortableSaveStatus::Corrupt;
    }
    if (Get32(data, len - kCrcBytes) != Crc32Span(data, len - kCrcBytes))
        return PortableSaveStatus::Corrupt;

    const size_t payload_end = len - kCrcBytes;
    auto decoded_slot = std::make_unique<SlotData>();
    size_t slot_consumed = 0;
    if (!DecodeSlot(data + kPortableHeaderBytes, payload_end - kPortableHeaderBytes,
                    decoded_slot.get(), &slot_consumed)) {
        return PortableSaveStatus::Corrupt;
    }
    const size_t after_slot = kPortableHeaderBytes + slot_consumed;
    const bool has_ledger = (flags & kPortableFlagHasLedger) != 0;
    const size_t expected_end = after_slot + (has_ledger ? PetAtomicLedger::kBytes : 0u);
    if (expected_end != payload_end) return PortableSaveStatus::Corrupt;

    auto canonical_slot = std::make_unique<std::array<uint8_t, kMaxSlotWireBytes>>();
    size_t canonical_len = 0;
    if (!EncodeSlot(*decoded_slot, canonical_slot->data(), canonical_slot->size(), &canonical_len) ||
        canonical_len != slot_consumed ||
        std::memcmp(canonical_slot->data(), data + kPortableHeaderBytes, slot_consumed) != 0) {
        return PortableSaveStatus::Corrupt;
    }

    auto ledger_copy = std::make_unique<PetAtomicLedger::Store::Blob>();
    if (has_ledger) {
        std::memcpy(ledger_copy->data(), data + after_slot, ledger_copy->size());
        if (!ValidLedgerSnapshot(*ledger_copy)) return PortableSaveStatus::Corrupt;
    }

    if (out_slot_index) *out_slot_index = slot_idx;
    if (out_slot) *out_slot = *decoded_slot;
    if (out_has_ledger) *out_has_ledger = has_ledger;
    if (has_ledger && out_ledger_blob) *out_ledger_blob = *ledger_copy;
    return PortableSaveStatus::Ok;
}

PortableSaveStatus PetSaveArchive::ImportPortableSave(
    const uint8_t* data, size_t len, uint8_t target_slot,
    PetAtomicLedger::Store::Blob* out_ledger_blob, bool* has_ledger_blob,
    MemorySource source) {
    if (has_ledger_blob) *has_ledger_blob = false;
    if (!SlotAdminAllowed(source) || target_slot >= kSlotCount)
        return PortableSaveStatus::Rejected;
    if (!initialized_) return PortableSaveStatus::StorageError;

    uint8_t file_slot = 0;
    auto imported_slot = std::make_unique<SlotData>();
    auto ledger_copy = std::make_unique<PetAtomicLedger::Store::Blob>();
    bool has_ledger = false;
    const PortableSaveStatus st = InspectPortableSave(
        data, len, &file_slot, imported_slot.get(), ledger_copy.get(), &has_ledger);
    if (st != PortableSaveStatus::Ok) return st;
    (void)file_slot;

    auto next = std::make_unique<std::array<SlotData, kSlotCount>>(slots_);
    (*next)[target_slot] = *imported_slot;
    if (!Commit(*next, active_slot_)) return PortableSaveStatus::StorageError;

    if (has_ledger_blob) *has_ledger_blob = has_ledger;
    if (has_ledger && out_ledger_blob) *out_ledger_blob = *ledger_copy;
    return PortableSaveStatus::Ok;
}

// ---- Free helpers ----

uint8_t CombinedGameStars(const CareStore& care, const PetSaveArchive& archive, uint16_t game_id) {
    if (game_id == 0) return 0;
    const uint8_t base = care.GameStars(game_id);
    if (!archive.Initialized()) return base;
    const uint8_t ext = archive.GameStars(game_id);
    const uint8_t course = archive.CourseStars(game_id);
    return std::max(base, std::max(ext, course));
}

uint16_t CombinedTotalStars(const CareStore& care, const PetSaveArchive& archive) {
    if (!archive.Initialized()) return care.TotalStars();
    const auto& slot = archive.CurrentSlot();
    uint32_t total = 0;

    static constexpr uint16_t kCareIds[] = {
        1,  2,  3,  4,  5,
        21, 22, 23, 24, 25, 26, 27, 28, 29,
        31, 32, 33, 34, 35, 36, 37, 38, 39,
    };
    for (uint16_t id : kCareIds) {
        total += std::max(care.GameStars(id), slot.GameStars(id));
    }
    total += care.StarAt(23);  // unmapped reserve slot in CareStore, if ever populated

    for (size_t i = 0; i < slot.ext_game_count; ++i) {
        const uint16_t id = slot.ext_game_stars[i].game_id;
        if (StarSlotOfGameId(id) >= 0) continue;
        if (slot.FindCourse(id) != nullptr) continue;
        total += slot.ext_game_stars[i].stars;
    }
    for (size_t i = 0; i < slot.course_count; ++i) {
        const uint16_t cid = slot.courses[i].content_id;
        total += std::max(slot.courses[i].best_stars, slot.GameStars(cid));
    }
    return total > UINT16_MAX ? UINT16_MAX : static_cast<uint16_t>(total);
}

uint16_t ArchiveExtraStars(const CareStore& care, const PetSaveArchive& archive) {
    const uint16_t combined = CombinedTotalStars(care, archive);
    const uint16_t base = care.TotalStars();
    return combined > base ? static_cast<uint16_t>(combined - base) : 0;
}

uint8_t StarsForCourseResult(uint8_t rounds, uint8_t correct, uint8_t retried_rounds,
                             uint8_t previous_stars) {
    if (rounds == 0 || correct == 0) return previous_stars;
    uint8_t stars = 1;
    if (uint16_t(correct) * 3u >= uint16_t(rounds) * 2u) stars = 2;
    if (correct >= rounds && retried_rounds == 0) stars = 3;
    if (previous_stars >= 2 && correct >= rounds) stars = 3;
    return std::max<uint8_t>(previous_stars, std::min<uint8_t>(stars, kMaxGameStars));
}

void ApplyShelfBookmarks(const BookShelf& shelf, const PetSaveArchive& archive, ShelfView* view) {
    if (!view || !archive.Initialized()) return;
    for (size_t i = 0; i < ShelfView::kVisible; ++i) {
        ShelfCard& card = view->cards[i];
        card.resume_page = 0;
        if (!card.present) continue;
        const size_t at = size_t(view->first) + i;
        if (at >= shelf.Count()) continue;
        const uint16_t book_id = shelf.At(at).entry.content_id;
        if (book_id == 0) continue;
        const uint8_t resume = archive.BookResumePage(book_id);
        if (resume >= 2) card.resume_page = resume;
    }
}

bool FormatPortableSavePath(const char* base_dir, uint8_t slot_number_1based,
                            char* out, size_t out_size) {
    if (!base_dir || !out || out_size < 16 ||
        slot_number_1based < 1 || slot_number_1based > PetSaveArchive::kSlotCount) {
        return false;
    }
    const size_t dir_len = std::strlen(base_dir);
    if (dir_len == 0 || std::strstr(base_dir, "..") != nullptr) return false;
    const bool trailing = base_dir[dir_len - 1] == '/';
    const int n = std::snprintf(out, out_size, "%s%sslot_%u.ksav",
                                base_dir, trailing ? "" : "/",
                                static_cast<unsigned>(slot_number_1based));
    return n > 0 && static_cast<size_t>(n) < out_size;
}

namespace {

bool EnsureDirOne(const char* path) {
    if (!path || !path[0]) return false;
#ifdef _WIN32
    if (::_mkdir(path) == 0) return true;
    struct stat info {};
    return errno == EEXIST && ::stat(path, &info) == 0 && (info.st_mode & S_IFDIR) != 0;
#else
    if (::mkdir(path, 0755) == 0) return true;
    struct stat info {};
    return errno == EEXIST && ::stat(path, &info) == 0 && S_ISDIR(info.st_mode);
#endif
}

bool EnsureDirTree(const char* base_dir) {
    if (!base_dir || !base_dir[0]) return false;
    char buf[160]{};
    const size_t len = std::strlen(base_dir);
    if (len >= sizeof(buf)) return false;
    std::memcpy(buf, base_dir, len + 1);
    for (size_t i = 1; i < len; ++i) {
        if (buf[i] == '/') {
            buf[i] = '\0';
            (void)EnsureDirOne(buf);
            buf[i] = '/';
        }
    }
    return EnsureDirOne(buf);
}

}  // namespace

bool WritePortableSaveFile(const char* base_dir, uint8_t slot_number_1based,
                           const PetSaveArchive& archive,
                           const PetAtomicLedger::Store::Blob* ledger_blob,
                           size_t* out_bytes) {
    if (out_bytes) *out_bytes = 0;
    char path[160]{};
    if (!FormatPortableSavePath(base_dir, slot_number_1based, path, sizeof(path))) return false;
    if (!EnsureDirTree(base_dir)) return false;

    auto portable = std::make_unique<PetSaveArchive::PortableBlob>();
    size_t len = 0;
    const uint8_t slot_idx = static_cast<uint8_t>(slot_number_1based - 1u);
    if (!archive.ExportPortableSave(slot_idx, ledger_blob, portable.get(), &len) || len == 0)
        return false;

    FILE* fp = std::fopen(path, "wb");
    if (!fp) return false;
    const bool ok = (std::fwrite(portable->data(), 1, len, fp) == len) && (std::fflush(fp) == 0);
    std::fclose(fp);
    if (ok && out_bytes) *out_bytes = len;
    return ok;
}

PortableSaveStatus ReadPortableSaveFile(
    const char* base_dir, uint8_t slot_number_1based,
    PetSaveArchive* archive,
    PetAtomicLedger::Store::Blob* out_ledger_blob,
    bool* has_ledger_blob,
    MemorySource source,
    size_t* out_bytes) {
    if (out_bytes) *out_bytes = 0;
    if (has_ledger_blob) *has_ledger_blob = false;
    if (!archive) return PortableSaveStatus::Rejected;
    if (source == MemorySource::Voice || source == MemorySource::Network)
        return PortableSaveStatus::Rejected;

    char path[160]{};
    if (!FormatPortableSavePath(base_dir, slot_number_1based, path, sizeof(path)))
        return PortableSaveStatus::Rejected;

    FILE* fp = std::fopen(path, "rb");
    if (!fp) return PortableSaveStatus::Corrupt;

    auto portable = std::make_unique<PetSaveArchive::PortableBlob>();
    const size_t len = std::fread(portable->data(), 1, portable->size(), fp);
    const int extra = std::fgetc(fp);
    const bool io_ok = !std::ferror(fp) && (extra == EOF);
    std::fclose(fp);
    if (out_bytes) *out_bytes = len;
    if (!io_ok || len < PetSaveArchive::kMinPortableBytes) return PortableSaveStatus::Corrupt;

    const uint8_t target_slot = static_cast<uint8_t>(slot_number_1based - 1u);
    return archive->ImportPortableSave(portable->data(), len, target_slot,
                                       out_ledger_blob, has_ledger_blob, source);
}

}  // namespace kid_app
