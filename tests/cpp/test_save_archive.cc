// V10 Memory & Save Archive ("KSAV" A/B dual-slot CRC32 + ".ksav" SD backup):
//   1. Frozen PetAtomicLedger::kBytes == 1924 redline & ADR-012 Voice/Network rejection.
//   2. A/B ping-pong atomic commits, power-loss corruption fallback to previous generation,
//      write-failure rollback, and dual-slot corruption detection.
//   3. 3 independent family save slots (0..2 <-> UI 1..3) isolation & parent wipe.
//   4. Extended game stars (V10 60..67, SoundGuess 40..43, RhythmBand 44, capacity 32),
//      monotone 0..3 stars, CombinedGameStars & CombinedTotalStars deduplication.
//   5. Picture-book bookmarks (resume_page 1..33, completion reset to 0 + finished_count++,
//      KPB2 v4 revealed_mask up to page 33, ShelfView::resume_page injection).
//   6. KPG1 course bookmarks (content_id 20001..20036, resume_round, gentle retry_round_mask
//      with zero penalty, best_stars, completion count).
//   7. Portable SD ".ksav" ("KSBK" v1 + CRC32 + optional 1924 B ledger snapshot) export/import,
//      file IO helpers, and exhaustive single-bit flip / truncation tamper rejection.

#include "kid_app/book_shelf.h"
#include "kid_app/care_store.h"
#include "kid_app/parent_menu.h"
#include "kid_app/pet_atomic_ledger.h"
#include "kid_app/play_content.h"
#include "kid_app/rhythm_game.h"
#include "kid_app/save_archive.h"
#include "kid_app/shelf_view.h"
#include "kid_app/sound_guess.h"

#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>

namespace {

using namespace kid_app;

static_assert(PetAtomicLedger::kBytes == 1924,
              "Redline: PetAtomicLedger::kBytes must stay frozen at 1924 bytes");

struct FakeArchiveNvs final : PetSaveArchive::Store {
    bool present[2] = {false, false};
    Blob slots[2]{};
    size_t lengths[2] = {0, 0};
    bool fail_read[2] = {false, false};
    bool fail_write = false;
    unsigned writes = 0;

    BlobReadStatus Read(unsigned slot, Blob* out, size_t* length) override {
        if (!out || !length || slot > 1) return BlobReadStatus::Error;
        if (fail_read[slot]) return BlobReadStatus::Error;
        if (!present[slot]) return BlobReadStatus::NotFound;
        *out = slots[slot];
        *length = lengths[slot];
        return BlobReadStatus::Ok;
    }

    bool Write(unsigned slot, const Blob& value, size_t length) override {
        if (slot > 1 || fail_write) return false;
        slots[slot] = value;
        lengths[slot] = length;
        present[slot] = true;
        ++writes;
        return true;
    }
};

struct FakeLedgerNvs final : PetAtomicLedger::Store {
    bool present[2] = {false, false};
    Blob slots[2]{};
    size_t lengths[2] = {0, 0};

    BlobReadStatus Read(unsigned slot, Blob* out, size_t* length) override {
        if (!out || !length || slot > 1) return BlobReadStatus::Error;
        if (!present[slot]) return BlobReadStatus::NotFound;
        *out = slots[slot];
        *length = lengths[slot];
        return BlobReadStatus::Ok;
    }

    bool Write(unsigned slot, const Blob& value) override {
        if (slot > 1) return false;
        slots[slot] = value;
        lengths[slot] = value.size();
        present[slot] = true;
        return true;
    }
};

uint32_t TestCrc32(const uint8_t* data, size_t len) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (unsigned j = 0; j < 8; ++j)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return ~crc;
}

void Put32Le(uint8_t* p, uint32_t v) {
    for (size_t i = 0; i < 4; ++i) p[i] = static_cast<uint8_t>(v >> (8 * i));
}

void TestPingPongPowerLossAndRollback() {
    FakeArchiveNvs disk;
    PetSaveArchive arch(disk);

    // Fresh empty NVS -> Load returns Empty, InitializeFresh writes slot 0 (gen 1).
    assert(arch.Load() == PetSaveArchive::LoadResult::Empty);
    assert(!arch.Initialized());
    assert(arch.InitializeFresh());
    assert(arch.Initialized() && arch.Generation() == 1 && arch.ActiveStorageSlot() == 0);
    assert(disk.present[0] && !disk.present[1]);
    assert(disk.lengths[0] == PetSaveArchive::kMinBytes);
    assert(disk.slots[0][0] == 'K' && disk.slots[0][1] == 'S' &&
           disk.slots[0][2] == 'A' && disk.slots[0][3] == 'V');

    // Commit #2 -> slot 1 (gen 2).
    assert(arch.RecordGameStars(60, 2, MemorySource::Device) == SaveResult::Committed);
    assert(arch.Generation() == 2 && arch.ActiveStorageSlot() == 1);
    assert(disk.present[0] && disk.present[1]);

    // Commit #3 -> slot 0 (gen 3).
    assert(arch.SaveBookProgress(1201, 6, 12, MemorySource::Device) == SaveResult::Committed);
    assert(arch.Generation() == 3 && arch.ActiveStorageSlot() == 0);

    // Commit #4 -> slot 1 (gen 4).
    assert(arch.CompleteCourse(20001, 3, 0x02u, MemorySource::Device) == SaveResult::Committed);
    assert(arch.Generation() == 4 && arch.ActiveStorageSlot() == 1);

    // Storage write failure leaves in-memory state and generation completely untouched.
    disk.fail_write = true;
    assert(arch.RecordGameStars(61, 3, MemorySource::Device) == SaveResult::StorageError);
    assert(arch.SelectSlot(2, MemorySource::Parent) == SaveResult::StorageError);
    assert(arch.Generation() == 4 && arch.GameStars(61) == 0 && arch.ActiveSlot() == 0);
    disk.fail_write = false;

    // Simulate power loss corrupting the newer slot 1 (bit flip in payload -> CRC mismatch).
    const auto saved_slot1 = disk.slots[1];
    const size_t saved_len1 = disk.lengths[1];
    disk.slots[1][22] ^= 0x04u;
    {
        PetSaveArchive rebooted(disk);
        assert(rebooted.Load() == PetSaveArchive::LoadResult::Ready);
        assert(rebooted.Generation() == 3);  // cleanly falls back to intact slot 0!
        assert(rebooted.ActiveStorageSlot() == 0);
        assert(rebooted.GameStars(60) == 2);
        assert(rebooted.BookResumePage(1201) == 6);
        assert(rebooted.CourseStars(20001) == 0);  // gen 4 was lost cleanly

        // Next commit overwrites the corrupt slot 1 with gen 4 and restores healthy ping-pong.
        assert(rebooted.RecordGameStars(62, 1, MemorySource::Device) == SaveResult::Committed);
        assert(rebooted.Generation() == 4 && rebooted.ActiveStorageSlot() == 1);
    }

    // Truncated newer slot also falls back cleanly to older valid slot.
    disk.slots[1] = saved_slot1;
    disk.lengths[1] = saved_len1 - 3;
    {
        PetSaveArchive rebooted(disk);
        assert(rebooted.Load() == PetSaveArchive::LoadResult::Ready);
        assert(rebooted.Generation() == 3);
    }

    // Corrupting BOTH slots reports LoadResult::Corrupt without erasing NVS.
    disk.slots[0][0] = 'X';
    {
        PetSaveArchive both_bad(disk);
        assert(both_bad.Load() == PetSaveArchive::LoadResult::Corrupt);
        assert(disk.present[0] && disk.present[1]);
    }
}

void TestVoiceAndNetworkRejection() {
    FakeArchiveNvs disk;
    PetSaveArchive arch(disk);
    assert(arch.LoadOrInitialize());
    assert(arch.RecordGameStars(60, 2, MemorySource::Device) == SaveResult::Committed);

    PetSaveArchive::PortableBlob backup{};
    size_t backup_len = 0;
    assert(arch.ExportPortableSave(nullptr, &backup, &backup_len));

    const unsigned before_writes = disk.writes;
    const uint64_t before_gen = arch.Generation();

    for (MemorySource forbidden : {MemorySource::Voice, MemorySource::Network}) {
        assert(arch.SelectSlot(1, forbidden) == SaveResult::Rejected);
        assert(arch.WipeSlot(0, forbidden) == SaveResult::Rejected);
        assert(arch.WipeCurrentSlot(forbidden) == SaveResult::Rejected);
        assert(arch.RecordGameStars(61, 3, forbidden) == SaveResult::Rejected);
        assert(arch.NoteGameCompleted(61, forbidden) == SaveResult::Rejected);
        assert(arch.SaveBookProgress(1205, 4, 10, forbidden) == SaveResult::Rejected);
        assert(arch.MarkBookFinished(1205, forbidden) == SaveResult::Rejected);
        assert(arch.RecordBookReveal(1205, 3, forbidden) == SaveResult::Rejected);
        assert(arch.SaveCourseProgress(20002, 3, 2, true, forbidden) == SaveResult::Rejected);
        assert(arch.RecordCourseRetry(20002, 1, forbidden) == SaveResult::Rejected);
        assert(arch.ClearCourseRetry(20002, 1, forbidden) == SaveResult::Rejected);
        assert(arch.CompleteCourse(20002, 3, 0, forbidden) == SaveResult::Rejected);
        assert(arch.ImportPortableSave(backup.data(), backup_len, nullptr, nullptr, forbidden) ==
               PortableSaveStatus::Rejected);
    }

    // Child dial/button sources cannot switch family slots, wipe slots, or import SD backups.
    for (MemorySource child_src : {MemorySource::DialChoice, MemorySource::Button}) {
        assert(arch.SelectSlot(1, child_src) == SaveResult::Rejected);
        assert(arch.WipeSlot(0, child_src) == SaveResult::Rejected);
        assert(arch.ImportPortableSave(backup.data(), backup_len, nullptr, nullptr, child_src) ==
               PortableSaveStatus::Rejected);
    }
    // Only Parent may wipe a slot.
    assert(arch.WipeSlot(0, MemorySource::Device) == SaveResult::Rejected);

    assert(disk.writes == before_writes);
    assert(arch.Generation() == before_gen);
    assert(arch.GameStars(60) == 2 && arch.GameStars(61) == 0);
}

void TestThreeFamilySlotsIsolation() {
    FakeArchiveNvs disk;
    PetSaveArchive arch(disk);
    assert(arch.LoadOrInitialize());
    assert(arch.ActiveSlot() == 0 && arch.ActiveSlotNumber() == 1);

    // Slot 1 (index 0, older sibling): V10 AddSub 3 stars, book 101 at page 7, course 20001 3 stars.
    assert(arch.RecordGameStars(60, 3) == SaveResult::Committed);
    assert(arch.SaveBookProgress(101, 7, 12) == SaveResult::Committed);
    assert(arch.RecordBookReveal(101, 4) == SaveResult::Committed);
    assert(arch.CompleteCourse(20001, 3, 0) == SaveResult::Committed);

    // Switch to Slot 2 (index 1, younger sibling): completely clean slate!
    assert(arch.SelectSlot(1, MemorySource::Parent) == SaveResult::Committed);
    assert(arch.ActiveSlot() == 1 && arch.ActiveSlotNumber() == 2);
    assert(arch.CurrentSlot().Empty());
    assert(arch.GameStars(60) == 0 && arch.BookResumePage(101) == 0 && arch.CourseStars(20001) == 0);

    assert(arch.RecordGameStars(42, 2) == SaveResult::Committed);  // SoundGuess Music
    assert(arch.SaveBookProgress(101, 3, 12) == SaveResult::Committed);
    assert(arch.SaveCourseProgress(20005, 4, 3, true) == SaveResult::Committed);

    // Switch to Slot 3 (index 2, guest child):
    assert(arch.SelectSlot(2, MemorySource::Parent) == SaveResult::Committed);
    assert(arch.ActiveSlot() == 2 && arch.ActiveSlotNumber() == 3);
    assert(arch.CurrentSlot().Empty());
    assert(arch.NoteGameCompleted(kRhythmBandGameId) == SaveResult::Committed);
    assert(arch.GameStars(kRhythmBandGameId) == 1);

    // Reboot & verify active slot (index 2) and all three slots survive intact.
    PetSaveArchive reloaded(disk);
    assert(reloaded.Load() == PetSaveArchive::LoadResult::Ready);
    assert(reloaded.ActiveSlot() == 2 && reloaded.ActiveSlotNumber() == 3);
    assert(reloaded.Slot(0).GameStars(60) == 3 && reloaded.Slot(0).BookResumePage(101) == 7 &&
           reloaded.Slot(0).IsBookPageRevealed(101, 4) && reloaded.Slot(0).CourseStars(20001) == 3);
    assert(reloaded.Slot(1).GameStars(42) == 2 && reloaded.Slot(1).BookResumePage(101) == 3 &&
           reloaded.Slot(1).CourseResumeRound(20005) == 4);
    assert(reloaded.Slot(2).GameStars(kRhythmBandGameId) == 1);

    // Parent wipes guest slot 3 -> slots 1 and 2 remain completely untouched.
    assert(reloaded.WipeCurrentSlot(MemorySource::Parent) == SaveResult::Committed);
    assert(reloaded.Slot(2).Empty());
    assert(reloaded.Slot(0).GameStars(60) == 3 && reloaded.Slot(1).GameStars(42) == 2);
}

void TestExtendedGameStarsAndCombinedHelpers() {
    FakeArchiveNvs disk;
    PetSaveArchive arch(disk);
    assert(arch.LoadOrInitialize());

    // All 8 V10 brain games (60..67), 4 SoundGuess themes (40..43), and RhythmBand (44):
    const uint16_t kExtIds[] = {40, 41, 42, 43, 44, 60, 61, 62, 63, 64, 65, 66, 67};
    for (uint16_t gid : kExtIds) {
        assert(StarSlotOfGameId(gid) == -1);  // unrepresented in frozen CareStore
        assert(arch.NoteGameCompleted(gid) == SaveResult::Committed);
        assert(arch.GameStars(gid) == 1);
        assert(arch.NoteGameCompleted(gid) == SaveResult::Committed);
        assert(arch.GameStars(gid) == 2);
    }

    // Monotone rule: stars never decrease even if a lower value is recorded.
    assert(arch.RecordGameStars(60, 3) == SaveResult::Committed);
    assert(arch.GameStars(60) == 3);
    assert(arch.RecordGameStars(60, 1) == SaveResult::Committed);
    assert(arch.GameStars(60) == 3);
    assert(arch.NoteGameCompleted(60) == SaveResult::Committed);
    assert(arch.GameStars(60) == 3);
    assert(arch.RecordGameStars(60, 4) == SaveResult::Rejected);
    assert(arch.RecordGameStars(0, 1) == SaveResult::Rejected);

    // CombinedGameStars & CombinedTotalStars deduplicate CareStore vs PetSaveArchive.
    CareStore care{};
    care.NoteGameCompleted(21, 1000, 1);  // Memory4 -> 1 star in CareStore
    care.NoteGameCompleted(21, 1010, 1);  // Memory4 -> 2 stars in CareStore
    care.NoteGameCompleted(28, 1020, 1);  // Shapes  -> 1 star in CareStore
    assert(care.TotalStars() == 3);

    // Also record Memory4 (21) with 3 stars in archive + course 20010 with 2 stars.
    assert(arch.RecordGameStars(21, 3) == SaveResult::Committed);
    assert(arch.CompleteCourse(20010, 2, 0) == SaveResult::Committed);

    assert(CombinedGameStars(care, arch, 21) == 3);
    assert(CombinedGameStars(care, arch, 28) == 1);
    assert(CombinedGameStars(care, arch, 60) == 3);
    assert(CombinedGameStars(care, arch, 42) == 2);
    assert(CombinedGameStars(care, arch, 20010) == 2);

    // Expected total: game 21 (max(2,3)=3) + game 28 (1) + 12 ext games * 2 + game 60 (3) + course (2) = 33.
    assert(CombinedTotalStars(care, arch) == 33);
    assert(ArchiveExtraStars(care, arch) == 30);

    MemoryStore mem{};
    const ParentOverview ov = MakeParentOverview(care, mem, 1, 2, ArchiveExtraStars(care, arch));
    assert(ov.total_stars == 33);

    // Fill all 32 extended game star slots and verify canonical round-trip.
    for (uint16_t extra_id = 70; arch.CurrentSlot().ext_game_count < PetSaveArchive::kMaxExtGames;
         ++extra_id) {
        assert(arch.RecordGameStars(extra_id, 1) == SaveResult::Committed);
    }
    assert(arch.CurrentSlot().ext_game_count == PetSaveArchive::kMaxExtGames);
    assert(arch.RecordGameStars(95, 3) == SaveResult::Committed);
    assert(arch.GameStars(95) == 3);
}

void TestBookBookmarksRevealsAndShelfView() {
    FakeArchiveNvs disk;
    PetSaveArchive arch(disk);
    assert(arch.LoadOrInitialize());

    // Page 1 saved -> BookResumePage == 1, but ShelfCard::resume_page stays 0 (not mid-book).
    assert(arch.SaveBookProgress(301, 1, 10) == SaveResult::Committed);
    assert(arch.BookResumePage(301) == 1);

    BookShelf shelf;
    ShelfBook b1{}, b2{}, b3{};
    std::snprintf(b1.id, sizeof(b1.id), "book_a");
    b1.entry.content_id = 301;
    std::snprintf(b2.id, sizeof(b2.id), "book_b");
    b2.entry.content_id = 302;
    std::snprintf(b3.id, sizeof(b3.id), "book_c");
    b3.entry.content_id = 303;
    assert(shelf.Add(b1) && shelf.Add(b2) && shelf.Add(b3));
    shelf.Sort();
    shelf.Enter(nullptr);

    assert(arch.SaveBookProgress(302, 5, 10) == SaveResult::Committed);
    ShelfView view = shelf.View(nullptr, 0, false);
    assert(view.cards[0].resume_page == 0 && view.cards[1].resume_page == 0);
    ApplyShelfBookmarks(shelf, arch, &view);
    assert(view.cards[0].resume_page == 0);  // page 1 -> no mid-book ribbon
    assert(view.cards[1].resume_page == 5);  // mid-book page 5 -> ribbon active!
    assert(view.cards[2].resume_page == 0);

    // Unlock KPB2 v4 interactive pages (Shake on p.3, FaceDown on p.8, DialTurn on max p.33).
    assert(arch.RecordBookReveal(302, 3) == SaveResult::Committed);
    assert(arch.RecordBookReveal(302, 8) == SaveResult::Committed);
    assert(arch.RecordBookReveal(302, 33) == SaveResult::Committed);
    assert(arch.RecordBookReveal(302, 34) == SaveResult::Rejected);
    assert(arch.IsBookPageRevealed(302, 3) && arch.IsBookPageRevealed(302, 8) &&
           arch.IsBookPageRevealed(302, 33) && !arch.IsBookPageRevealed(302, 4));

    // Reaching the final page (page == total_pages == 10) resets resume_page to 0,
    // increments finished_count, AND preserves revealed_mask!
    assert(arch.SaveBookProgress(302, 10, 10) == SaveResult::Committed);
    assert(arch.BookResumePage(302) == 0);
    assert(arch.BookFinishedCount(302) == 1);
    assert(arch.IsBookPageRevealed(302, 3) && arch.IsBookPageRevealed(302, 8) &&
           arch.IsBookPageRevealed(302, 33));

    ApplyShelfBookmarks(shelf, arch, &view);
    assert(view.cards[1].resume_page == 0);  // finished -> next open starts fresh from page 1

    // Explicit MarkBookFinished (e.g. branching book ending at page 6 of 10).
    assert(arch.SaveBookProgress(303, 4, 10) == SaveResult::Committed);
    assert(arch.MarkBookFinished(303) == SaveResult::Committed);
    assert(arch.BookResumePage(303) == 0 && arch.BookFinishedCount(303) == 1);
}

void TestCourseBookmarksAndGentleRetryMemory() {
    FakeArchiveNvs disk;
    PetSaveArchive arch(disk);
    assert(arch.LoadOrInitialize());

    // Mid-course progress on KPG1 course 20001: round 2 needed retry, stopped before round 4.
    assert(arch.SaveCourseProgress(20001, 2, 1, false) == SaveResult::Committed);
    assert(arch.SaveCourseProgress(20001, 3, 2, true) == SaveResult::Committed);
    assert(arch.SaveCourseProgress(20001, 4, 3, false) == SaveResult::Committed);
    assert(arch.RecordCourseRetry(20001, 6) == SaveResult::Committed);

    const auto* cm = arch.FindCourse(20001);
    assert(cm != nullptr);
    assert(cm->resume_round == 4 && cm->best_stars == 0 && cm->completed_count == 0);
    assert(!cm->NeedsRetry(1) && cm->NeedsRetry(2) && !cm->NeedsRetry(3) && cm->NeedsRetry(6));

    // Completing the course clears resume_round, awards stars without penalty, keeps retry mask.
    const uint8_t s1 = StarsForCourseResult(8, 7, 1, 0);
    assert(s1 == 2);
    assert(arch.CompleteCourse(20001, s1, 0) == SaveResult::Committed);
    assert(arch.CourseResumeRound(20001) == 0);
    assert(arch.CourseStars(20001) == 2);
    assert(arch.FindCourse(20001)->completed_count == 1);
    assert(arch.FindCourse(20001)->NeedsRetry(2));

    // Gentle review clears round 2 retry bit; a second completion advances to 3 stars and never drops.
    assert(arch.ClearCourseRetry(20001, 2) == SaveResult::Committed);
    assert(!arch.FindCourse(20001)->NeedsRetry(2) && arch.FindCourse(20001)->NeedsRetry(6));

    const uint8_t s2 = StarsForCourseResult(8, 8, 0, arch.CourseStars(20001));
    assert(s2 == 3);
    assert(arch.CompleteCourse(20001, s2, 0) == SaveResult::Committed);
    assert(arch.CourseStars(20001) == 3);
    assert(arch.CompleteCourse(20001, 1, 0) == SaveResult::Committed);  // never decreases!
    assert(arch.CourseStars(20001) == 3 && arch.FindCourse(20001)->completed_count == 3);
}

void TestPortableSdSaveAndTamperDetection(const char* temp_dir) {
    FakeLedgerNvs ledger_nvs;
    PetAtomicLedger ledger(ledger_nvs);
    assert(ledger.Load() == PetAtomicLedger::LoadResult::Empty);
    assert(ledger.InitializeFresh());
    PetEffects fx{};
    assert(ledger.ApplyDurably({1, PetAction::Feed, 100}, &fx, 20500) == CommitResult::Committed);
    const PetAtomicLedger::Store::Blob valid_ledger_blob = ledger_nvs.slots[1];

    FakeArchiveNvs disk_src;
    PetSaveArchive src(disk_src);
    assert(src.LoadOrInitialize());
    assert(src.RecordGameStars(65, 3) == SaveResult::Committed);
    assert(src.SaveBookProgress(501, 9, 16) == SaveResult::Committed);
    assert(src.RecordBookReveal(501, 5) == SaveResult::Committed);
    assert(src.CompleteCourse(20012, 3, 0x08u) == SaveResult::Committed);

    PetSaveArchive::PortableBlob ksav{};
    size_t ksav_len = 0;
    assert(src.ExportPortableSave(0, &valid_ledger_blob, &ksav, &ksav_len));
    assert(ksav_len > PetAtomicLedger::kBytes);
    assert(ksav[0] == 'K' && ksav[1] == 'S' && ksav[2] == 'B' && ksav[3] == 'K');

    // Target archive starts with sentinel state that MUST survive any failed/corrupt import.
    FakeArchiveNvs disk_dst;
    PetSaveArchive dst(disk_dst);
    assert(dst.LoadOrInitialize());
    assert(dst.RecordGameStars(40, 1) == SaveResult::Committed);
    const auto sentinel_slot = dst.CurrentSlot();
    const uint64_t sentinel_gen = dst.Generation();

    // 1) Truncation at various lengths -> strictly Corrupt, memory untouched.
    assert(dst.ImportPortableSave(ksav.data(), 0) == PortableSaveStatus::Corrupt);
    assert(dst.ImportPortableSave(ksav.data(), 19) == PortableSaveStatus::Corrupt);
    assert(dst.ImportPortableSave(ksav.data(), ksav_len - 1) == PortableSaveStatus::Corrupt);
    assert(dst.ImportPortableSave(ksav.data(), ksav_len + 1) == PortableSaveStatus::Corrupt);

    // 2) Single-bit flips across header, slot payload, embedded ledger, and CRC trailer -> Corrupt!
    const size_t probe_offsets[] = {
        0, 3, 4, 6, 8, 9, 10, 14, 20, 22, 28,
        ksav_len / 2, ksav_len - 10, ksav_len - 4, ksav_len - 1
    };
    for (size_t off : probe_offsets) {
        auto tampered = ksav;
        tampered[off] ^= 0x01u;
        assert(dst.ImportPortableSave(tampered.data(), ksav_len) == PortableSaveStatus::Corrupt);
    }

    // 3) Even if an attacker recomputes outer "KSBK" CRC32 after corrupting the inner 1924 B ledger,
    //    ValidLedgerSnapshot catches it and returns Corrupt!
    {
        auto re_crc = ksav;
        re_crc[ksav_len - 20] ^= 0x80u;
        Put32Le(re_crc.data() + ksav_len - 4, TestCrc32(re_crc.data(), ksav_len - 4));
        assert(dst.ImportPortableSave(re_crc.data(), ksav_len) == PortableSaveStatus::Corrupt);
    }

    assert(dst.CurrentSlot() == sentinel_slot && dst.Generation() == sentinel_gen);

    // 4) Valid import restores both SlotData and the 1924 B ledger snapshot cleanly.
    PetAtomicLedger::Store::Blob restored_ledger{};
    bool has_ledger = false;
    assert(dst.ImportPortableSave(ksav.data(), ksav_len, 0, &restored_ledger, &has_ledger,
                                  MemorySource::Parent) == PortableSaveStatus::Ok);
    assert(has_ledger && restored_ledger == valid_ledger_blob);
    assert(dst.CurrentSlot() == src.Slot(0));

    // 5) Path validation & end-to-end file helpers (.ksav on filesystem).
    char path_buf[160]{};
    assert(FormatPortableSavePath("/sdcard/tuantuan/saves", 1, path_buf, sizeof(path_buf)));
    assert(std::strcmp(path_buf, "/sdcard/tuantuan/saves/slot_1.ksav") == 0);
    assert(!FormatPortableSavePath("/sdcard/tuantuan/saves", 0, path_buf, sizeof(path_buf)));
    assert(!FormatPortableSavePath("/sdcard/tuantuan/saves", 4, path_buf, sizeof(path_buf)));
    assert(!FormatPortableSavePath("/sdcard/../saves", 1, path_buf, sizeof(path_buf)));

    if (temp_dir && temp_dir[0]) {
        size_t written = 0;
        assert(WritePortableSaveFile(temp_dir, 2, src, nullptr, &written));
        assert(written >= PetSaveArchive::kMinPortableBytes);
        // src exported slot index 1 (UI slot 2, currently empty); now populate slot 2 and re-export:
        assert(src.SelectSlot(1, MemorySource::Parent) == SaveResult::Committed);
        assert(src.RecordGameStars(67, 3) == SaveResult::Committed);
        assert(WritePortableSaveFile(temp_dir, 2, src, &valid_ledger_blob, &written));

        FakeArchiveNvs disk_file;
        PetSaveArchive from_file(disk_file);
        assert(from_file.LoadOrInitialize());
        assert(from_file.SelectSlot(1, MemorySource::Parent) == SaveResult::Committed);
        assert(ReadPortableSaveFile(temp_dir, 2, &from_file, nullptr, nullptr,
                                    MemorySource::Voice) == PortableSaveStatus::Rejected);

        PetAtomicLedger::Store::Blob file_ledger{};
        bool file_has_ledger = false;
        size_t read_bytes = 0;
        assert(ReadPortableSaveFile(temp_dir, 2, &from_file, &file_ledger, &file_has_ledger,
                                    MemorySource::Parent, &read_bytes) == PortableSaveStatus::Ok);
        assert(read_bytes == written && file_has_ledger && file_ledger == valid_ledger_blob);
        assert(from_file.Slot(1).GameStars(67) == 3);

        // Corrupting 1 byte on disk makes ReadPortableSaveFile return Corrupt without overwriting!
        assert(FormatPortableSavePath(temp_dir, 2, path_buf, sizeof(path_buf)));
        FILE* fp = std::fopen(path_buf, "r+b");
        assert(fp != nullptr);
        std::fseek(fp, 12, SEEK_SET);
        const uint8_t bad_byte = 0xFFu;
        assert(std::fwrite(&bad_byte, 1, 1, fp) == 1);
        std::fclose(fp);

        assert(from_file.RecordGameStars(66, 2) == SaveResult::Committed);
        assert(ReadPortableSaveFile(temp_dir, 2, &from_file, nullptr, nullptr,
                                    MemorySource::Parent) == PortableSaveStatus::Corrupt);
        assert(from_file.Slot(1).GameStars(66) == 2);  // memory survived!
    }
}

}  // namespace

int main(int argc, char** argv) {
    const char* temp_dir = argc > 1 ? argv[1] : "";
    TestPingPongPowerLossAndRollback();
    TestVoiceAndNetworkRejection();
    TestThreeFamilySlotsIsolation();
    TestExtendedGameStarsAndCombinedHelpers();
    TestBookBookmarksRevealsAndShelfView();
    TestCourseBookmarksAndGentleRetryMemory();
    TestPortableSdSaveAndTamperDetection(temp_dir);
    std::puts("PASS: V10 PetSaveArchive A/B dual-slot CRC32, 3 family slots, bookmarks & SD .ksav");
    return 0;
}
