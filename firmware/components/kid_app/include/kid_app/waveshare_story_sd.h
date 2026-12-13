#pragma once

#include "kid_app/book_shelf.h"
#include "kid_app/scene_model.h"
#include "kid_app/story_pack_file_port.h"
#include "kid_app/story_pack_reader.h"

#include <cstdint>


namespace kid_app {

// Waveshare ESP32-S3-ePaper-3.97 official 4-bit SDMMC mapping.
// Call Initialize() only on the Pet mode worker, never in a button ISR or
// the EPD/audio callbacks. Missing SD or missing book does not block Pet mode.
class WaveshareStorySd {
public:
    WaveshareStorySd() = default;
    WaveshareStorySd(const WaveshareStorySd&) = delete;
    WaveshareStorySd& operator=(const WaveshareStorySd&) = delete;

    // Read-only app intent. Does not format a card or write any story files.
    bool Initialize(const char* book_id);
    bool Ready() const { return ready_; }
    // Active .kpb stem currently opened by Initialize() (including V24 autopick) or SelectBook().
    const char* ActiveBookId() const { return active_book_id_[0] ? active_book_id_ : nullptr; }
    // The card itself is mounted at /sdcard (also when no book is on it).
    bool Mounted() const { return mounted_; }
    StoryPackReader* Reader() { return ready_ ? &reader_ : nullptr; }
    // Why Initialize() did not produce a book: NoCard (mount failed),
    // NoBook (card mounted, no such .kpb) or BadBook (file does not
    // validate). None once Ready().
    BookMissing Missing() const { return missing_; }
    // V9 bookshelf: switch to another book of the card (Pet mode, never
    // while the ePaper task reads pages: the board holds its screen lock).
    // Failure leaves no book open (Missing() says why).
    bool SelectBook(const char* book_id);
    // Close any open story book handle (for safe live USB replace/delete).
    void CloseBook();
    // V9 bookshelf: list /books once (a file named like a book that opens as
    // one; songs and lullabies skipped), keep the first BookShelf::kMaxBooks
    // in reading order (the rest are logged), read each kept book's series
    // info and a first-page thumbnail into `thumb_pool` (kMaxBooks *
    // ShelfView::kThumbBytes bytes, owned by the caller for the whole run).
    // Scan budget is checked between books. A validated book found before
    // stopping keeps its thumbnail (when memory and page data are available).
    // Call after Initialize() on the Pet mode worker. Returns the book count.
    // Sets `*timed_out` when the scan stopped early due to `budget_ms`.
    size_t ScanShelf(BookShelf* shelf, uint8_t* thumb_pool, uint32_t budget_ms = 6000,
                     bool* timed_out = nullptr) const;
    // V8 series: is the book with this content id on the card? Looked up by
    // the catalog's card name /books/c<content_id>.kpb (existence only).
    bool ContentBookPresent(uint16_t content_id) const;

private:
    bool mounted_ = false;
    bool ready_ = false;
    BookMissing missing_ = BookMissing::NoCard;
    char active_book_id_[32] = {};
    StoryPackFilePort file_{};
    StoryPackReader reader_{};
};

}  // namespace kid_app
