#include "kid_app/waveshare_story_sd.h"

#include "content_crc32.h"
#include "driver/sdmmc_host.h"
#include "sdmmc_cmd.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_vfs_fat.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <new>

namespace kid_app {
namespace {
constexpr char kTag[] = "kid_story_sd";
constexpr char kMount[] = "/sdcard";
constexpr char kBooks[] = "/sdcard/books";

// Pin definitions are from official Waveshare 3.97 04_SD_Test BSP.
// EPD SPI is on 9/10/11/12, ES8311 I2S is on 13/14/21/47/48.
constexpr int kClk = 16;
constexpr int kCmd = 17;
constexpr int kD0 = 15;
constexpr int kD1 = 7;
constexpr int kD2 = 8;
constexpr int kD3 = 18;

// Read-only card diagnostics: what the board actually sees on the card.
// 2026-11-05: packs were "absent" although the card mounted; this tells a
// wrong name/folder apart from a file-name support problem.
void LogDirectory(const char* path) {
    DIR* dir = opendir(path);
    if (!dir) {
        ESP_LOGW(kTag, "SD_DIR path=%s open_errno=%d", path, errno);
        return;
    }
    int shown = 0;
    while (const dirent* entry = readdir(dir)) {
        if (++shown > 24) {
            ESP_LOGI(kTag, "SD_DIR path=%s more=1", path);
            break;
        }
        char full[32 + sizeof(entry->d_name)];  // "/sdcard/books/" + longest name
        std::snprintf(full, sizeof(full), "%s/%s", path, entry->d_name);
        struct stat info {};
        const bool ok = stat(full, &info) == 0;
        ESP_LOGI(kTag, "SD_ENTRY path=%s name=%s dir=%d size=%ld", path, entry->d_name,
                 ok && S_ISDIR(info.st_mode) ? 1 : 0, ok ? static_cast<long>(info.st_size) : -1L);
    }
    closedir(dir);
}

void LogFileNameSupport() {
#if defined(CONFIG_FATFS_LFN_NONE)
    ESP_LOGW(kTag, "SD_LFN mode=none max=0");
#elif defined(CONFIG_FATFS_LFN_HEAP)
    ESP_LOGI(kTag, "SD_LFN mode=heap max=%d", CONFIG_FATFS_MAX_LFN);
#elif defined(CONFIG_FATFS_LFN_STACK)
    ESP_LOGI(kTag, "SD_LFN mode=stack max=%d", CONFIG_FATFS_MAX_LFN);
#else
    ESP_LOGW(kTag, "SD_LFN mode=unknown");
#endif
}

#if defined(__GNUC__) || defined(__clang__)
#define KID_SD_NOINLINE __attribute__((noinline))
#else
#define KID_SD_NOINLINE
#endif

constexpr char kBooksIdxMagic[8] = {'B', 'I', 'D', 'X', '0', '0', '0', '1'};
constexpr uint32_t kBooksIdxVersion = 1;
constexpr size_t kBooksIdxHeaderBytes = 24;
constexpr size_t kBooksIdxMetaBytes = 80;
constexpr size_t kBooksIdxEntryBytes = kBooksIdxMetaBytes + ShelfView::kThumbBytes;
constexpr size_t kBooksMaxSigEntries = 128;

void* AllocPsramOrHeap(size_t bytes) {
    if (bytes == 0) return nullptr;
#ifdef ESP_PLATFORM
    void* p = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (p) return p;
#endif
    return std::malloc(bytes);
}

void FreePsramOrHeap(void* p) {
    if (!p) return;
#ifdef ESP_PLATFORM
    heap_caps_free(p);
#else
    std::free(p);
#endif
}

struct PsramDeleter {
    void operator()(uint8_t* p) const { FreePsramOrHeap(p); }
};
using PsramBuf = std::unique_ptr<uint8_t, PsramDeleter>;

struct ContentPackDeleter {
    void operator()(ContentPackReader* p) const {
        if (!p) return;
        p->~ContentPackReader();
        FreePsramOrHeap(p);
    }
};

uint16_t SdReadLe16(const uint8_t* p) {
    return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
}

uint32_t SdReadLe32(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}

void SdWriteLe16(uint8_t* p, uint16_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

void SdWriteLe32(uint8_t* p, uint32_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
    p[2] = static_cast<uint8_t>((v >> 16) & 0xFFu);
    p[3] = static_cast<uint8_t>((v >> 24) & 0xFFu);
}

void SdWriteLe64(uint8_t* p, uint64_t v) {
    for (int i = 0; i < 8; ++i) {
        p[i] = static_cast<uint8_t>((v >> (i * 8)) & 0xFFu);
    }
}

struct BookSigEntry {
    char id[kShelfIdBytes]{};
    uint64_t size = 0;
    int64_t mtime = 0;
};

struct BookSigDeleter {
    void operator()(BookSigEntry* p) const { FreePsramOrHeap(p); }
};

KID_SD_NOINLINE bool ComputeBooksDirSig(uint32_t* sig_out, size_t* book_files_out) {
    if (!sig_out || !book_files_out) return false;
    *sig_out = 0;
    *book_files_out = 0;

    DIR* dir = opendir(kBooks);
    if (!dir) return false;

    std::unique_ptr<BookSigEntry, BookSigDeleter> entries(static_cast<BookSigEntry*>(
        AllocPsramOrHeap(kBooksMaxSigEntries * sizeof(BookSigEntry))));
    if (!entries) {
        closedir(dir);
        return false;
    }

    size_t n = 0;
    bool overflow = false;
    char id[kShelfIdBytes];
    char full[32 + sizeof(dirent::d_name)];
    while (const dirent* entry = readdir(dir)) {
        if (!ShelfBookId(entry->d_name, id)) continue;
        const int pn = std::snprintf(full, sizeof(full), "%s/%s", kBooks, entry->d_name);
        if (pn <= 0 || static_cast<size_t>(pn) >= sizeof(full)) continue;
        struct stat st{};
        if (stat(full, &st) != 0 || !S_ISREG(st.st_mode)) continue;
        if (n >= kBooksMaxSigEntries) {
            overflow = true;
            break;
        }
        BookSigEntry& e = entries.get()[n++];
        std::memcpy(e.id, id, kShelfIdBytes);
        e.size = static_cast<uint64_t>(st.st_size);
        e.mtime = static_cast<int64_t>(st.st_mtime);
    }
    closedir(dir);
    if (overflow) return false;

    std::sort(entries.get(), entries.get() + n,
              [](const BookSigEntry& a, const BookSigEntry& b) {
                  return std::strcmp(a.id, b.id) < 0;
              });

    uint32_t crc = 0;
    uint8_t meta[8];
    SdWriteLe32(meta, static_cast<uint32_t>(kBooksIdxEntryBytes));
    SdWriteLe32(meta + 4, static_cast<uint32_t>(n));
    crc = content_crc32::Update(meta, sizeof(meta), crc);

    uint8_t num_buf[16];
    for (size_t i = 0; i < n; ++i) {
        const BookSigEntry& e = entries.get()[i];
        const size_t len = std::strlen(e.id);
        crc = content_crc32::Update(reinterpret_cast<const uint8_t*>(e.id), len + 1, crc);
        SdWriteLe64(num_buf, e.size);
        SdWriteLe64(num_buf + 8, static_cast<uint64_t>(e.mtime));
        crc = content_crc32::Update(num_buf, sizeof(num_buf), crc);
    }
    *sig_out = crc;
    *book_files_out = n;
    return true;
}

bool ReadExactFd(int fd, uint8_t* dst, size_t len) {
    size_t got = 0;
    while (got < len) {
        const ssize_t n = ::read(fd, dst + got, len - got);
        if (n <= 0) return false;
        got += static_cast<size_t>(n);
    }
    return true;
}

bool WriteExactFd(int fd, const uint8_t* src, size_t len) {
    size_t sent = 0;
    while (sent < len) {
        const ssize_t n = ::write(fd, src + sent, len - sent);
        if (n <= 0) return false;
        sent += static_cast<size_t>(n);
    }
    return true;
}

KID_SD_NOINLINE bool TryLoadBooksIndex(uint32_t dir_sig_hash, BookShelf* shelf,
                                       uint8_t* thumb_pool) {
    char path[96];
    std::snprintf(path, sizeof(path), "%s/books.idx", kBooks);
    const int fd = ::open(path, O_RDONLY);
    if (fd < 0) return false;

    uint8_t hdr[kBooksIdxHeaderBytes]{};
    const bool hdr_ok = ReadExactFd(fd, hdr, sizeof(hdr));
    if (!hdr_ok || std::memcmp(hdr, kBooksIdxMagic, sizeof(kBooksIdxMagic)) != 0) {
        ::close(fd);
        return false;
    }
    const uint32_t version = SdReadLe32(hdr + 8);
    const uint32_t stored_sig = SdReadLe32(hdr + 12);
    const uint32_t count = SdReadLe32(hdr + 16);
    const uint32_t stored_crc = SdReadLe32(hdr + 20);
    if (version != kBooksIdxVersion || stored_sig != dir_sig_hash ||
        count > BookShelf::kMaxBooks) {
        ::close(fd);
        return false;
    }

    const size_t body_bytes = static_cast<size_t>(count) * kBooksIdxEntryBytes;
    PsramBuf body;
    if (body_bytes > 0) {
        body.reset(static_cast<uint8_t*>(AllocPsramOrHeap(body_bytes)));
        if (!body) {
            ::close(fd);
            return false;
        }
        if (!ReadExactFd(fd, body.get(), body_bytes)) {
            ::close(fd);
            return false;
        }
    }
    uint8_t extra = 0;
    const bool at_eof = ::read(fd, &extra, 1) == 0;
    ::close(fd);
    if (!at_eof) return false;

    const uint32_t calc_crc =
        body_bytes > 0 ? content_crc32::Update(body.get(), body_bytes) : 0u;
    if (calc_crc != stored_crc) return false;

    shelf->Truncate(0);
    for (uint32_t i = 0; i < count; ++i) {
        const uint8_t* rec = body.get() + static_cast<size_t>(i) * kBooksIdxEntryBytes;
        ShelfBook book{};
        std::memcpy(book.id, rec, kShelfIdBytes);
        book.id[kShelfIdBytes - 1] = '\0';
        if (book.id[0] == '\0') {
            shelf->Truncate(0);
            return false;
        }
        book.entry.content_id = SdReadLe16(rec + 64);
        book.entry.series_id = SdReadLe16(rec + 66);
        book.entry.series_index = SdReadLe16(rec + 68);
        book.series_count = rec[70];
        book.page_count = rec[71];
        book.question_count = rec[72];
        const uint8_t flags = rec[73];
        book.branching = (flags & 0x01u) != 0;
        const bool has_thumb = (flags & 0x02u) != 0;

        if (!shelf->Add(book)) {
            shelf->Truncate(0);
            return false;
        }
        if (has_thumb) {
            uint8_t* slot = thumb_pool + static_cast<size_t>(i) * ShelfView::kThumbBytes;
            std::memcpy(slot, rec + kBooksIdxMetaBytes, ShelfView::kThumbBytes);
            shelf->SetThumb(i, slot);
        }
    }
    ESP_LOGI(kTag, "SHELF_IDX_HIT books=%u", static_cast<unsigned>(shelf->Count()));
    return true;
}

KID_SD_NOINLINE void SaveBooksIndex(uint32_t dir_sig_hash, const BookShelf& shelf) {
    const uint32_t count = static_cast<uint32_t>(shelf.Count());
    if (count > BookShelf::kMaxBooks) return;

    const size_t body_bytes = static_cast<size_t>(count) * kBooksIdxEntryBytes;
    const size_t total_bytes = kBooksIdxHeaderBytes + body_bytes;
    PsramBuf buf(static_cast<uint8_t*>(AllocPsramOrHeap(total_bytes)));
    if (!buf) return;
    std::memset(buf.get(), 0, total_bytes);

    for (uint32_t i = 0; i < count; ++i) {
        const ShelfBook& book = shelf.At(i);
        uint8_t* rec = buf.get() + kBooksIdxHeaderBytes + static_cast<size_t>(i) * kBooksIdxEntryBytes;
        std::memcpy(rec, book.id, kShelfIdBytes);
        SdWriteLe16(rec + 64, book.entry.content_id);
        SdWriteLe16(rec + 66, book.entry.series_id);
        SdWriteLe16(rec + 68, book.entry.series_index);
        rec[70] = book.series_count;
        rec[71] = book.page_count;
        rec[72] = book.question_count;
        rec[73] = static_cast<uint8_t>((book.branching ? 0x01u : 0u) |
                                       (book.thumb ? 0x02u : 0u));
        if (book.thumb) {
            std::memcpy(rec + kBooksIdxMetaBytes, book.thumb, ShelfView::kThumbBytes);
        }
    }

    const uint32_t data_crc =
        body_bytes > 0 ? content_crc32::Update(buf.get() + kBooksIdxHeaderBytes, body_bytes) : 0u;
    std::memcpy(buf.get(), kBooksIdxMagic, sizeof(kBooksIdxMagic));
    SdWriteLe32(buf.get() + 8, kBooksIdxVersion);
    SdWriteLe32(buf.get() + 12, dir_sig_hash);
    SdWriteLe32(buf.get() + 16, count);
    SdWriteLe32(buf.get() + 20, data_crc);

    char tmp_path[96];
    char dst_path[96];
    std::snprintf(tmp_path, sizeof(tmp_path), "%s/books.idx.tmp", kBooks);
    std::snprintf(dst_path, sizeof(dst_path), "%s/books.idx", kBooks);

    const int fd = ::open(tmp_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    const bool ok = WriteExactFd(fd, buf.get(), total_bytes);
    const bool closed = ::close(fd) == 0;
    if (!ok || !closed) {
        std::remove(tmp_path);
        return;
    }
    std::remove(dst_path);
    if (std::rename(tmp_path, dst_path) != 0) {
        std::remove(tmp_path);
    }
}
}  // namespace

bool WaveshareStorySd::ContentBookPresent(uint16_t content_id) const {
    if (!mounted_ || content_id == 0) return false;
    char path[64];
    std::snprintf(path, sizeof(path), "%s/c%u.kpb", kBooks, static_cast<unsigned>(content_id));
    struct stat info {};
    return stat(path, &info) == 0 && S_ISREG(info.st_mode);
}

bool WaveshareStorySd::SelectBook(const char* book_id) {
    if (!mounted_ || !book_id) return false;
    ready_ = false;
    active_book_id_[0] = '\0';
    missing_ = BookMissing::NoBook;
    if (!file_.OpenBook(kBooks, book_id)) {
        reader_.Content().Close();
        ESP_LOGW(kTag, "SHELF_BOOK_ABSENT id=%s", book_id);
        return false;
    }
    if (!reader_.Open(file_)) {
        file_.Close();
        missing_ = BookMissing::BadBook;
        ESP_LOGW(kTag, "SHELF_BOOK_BAD id=%s", book_id);
        return false;
    }
    ready_ = true;
    std::snprintf(active_book_id_, sizeof(active_book_id_), "%s", book_id);
    missing_ = BookMissing::None;
    ESP_LOGI(kTag, "SHELF_BOOK_READY id=%s pages=%u", book_id,
             static_cast<unsigned>(reader_.PageCount()));
    return true;
}

void WaveshareStorySd::CloseBook() {
    ready_ = false;
    active_book_id_[0] = '\0';
    missing_ = mounted_ ? BookMissing::NoBook : BookMissing::NoCard;
    reader_.Content().Close();
    file_.Close();
}

size_t WaveshareStorySd::ScanShelf(BookShelf* shelf, uint8_t* thumb_pool,
                                   uint32_t budget_ms, bool* timed_out) const {
    if (timed_out) *timed_out = false;
    if (!mounted_ || !shelf || !thumb_pool) return 0;

    uint32_t dir_sig = 0;
    size_t book_files = 0;
    const bool have_sig = ComputeBooksDirSig(&dir_sig, &book_files);
    if (have_sig) {
        if (book_files == 0) {
            shelf->Truncate(0);
            return 0;
        }
        if (TryLoadBooksIndex(dir_sig, shelf, thumb_pool)) {
            return shelf->Count();
        }
    }

    const int64_t deadline = esp_timer_get_time() + static_cast<int64_t>(budget_ms) * 1000;
    auto late = [deadline]() { return esp_timer_get_time() > deadline; };
    DIR* dir = opendir(kBooks);
    if (!dir) return 0;
    // The reader holds the page tables (kilobytes): allocate in PSRAM, not internal SRAM or stack.
    std::unique_ptr<ContentPackReader, ContentPackDeleter> content;
    if (void* mem = AllocPsramOrHeap(sizeof(ContentPackReader))) {
        content.reset(new (mem) ContentPackReader());
    }
    if (!content) {
        closedir(dir);
        ESP_LOGW(kTag, "SHELF_SCAN_NO_MEMORY");
        return 0;
    }
    // Retain thumbnails by candidate until the shelf has been sorted. Each
    // candidate's package is fully validated once while its file is open.
    constexpr size_t kReadAheadBytes = 32 * 1024;
    PsramBuf scratch(static_cast<uint8_t*>(AllocPsramOrHeap(
        ContentPackReader::kMonoBytes + BookShelf::kCollectMax * ShelfView::kThumbBytes)));
    if (!scratch) ESP_LOGW(kTag, "SHELF_THUMB_NO_MEMORY");
    PsramBuf read_ahead(static_cast<uint8_t*>(AllocPsramOrHeap(kReadAheadBytes)));
    // KPB validation requests 512-byte chunks. Read sequential sectors into
    // one block per request to the card, with an unbuffered fallback.
    StoryPackFilePort port(read_ahead.get(), read_ahead ? kReadAheadBytes : 0);
    bool hit_timeout = false;
    while (const dirent* entry = readdir(dir)) {
        ShelfBook book{};
        if (!ShelfBookId(entry->d_name, book.id)) continue;
        if (late()) {
            hit_timeout = true;
            if (timed_out) *timed_out = true;
            ESP_LOGW(kTag, "SHELF_SCAN_TIMEOUT budget_ms=%u found=%u",
                     static_cast<unsigned>(budget_ms), static_cast<unsigned>(shelf->Count()));
            break;
        }
        if (!port.OpenBook(kBooks, book.id) || !content->Open(port)) {
            ESP_LOGI(kTag, "SHELF_SKIP name=%s", entry->d_name);
            continue;
        }
        book.entry.content_id = content->ContentId();
        book.entry.series_id = content->SeriesId();
        book.entry.series_index = content->SeriesIndex();
        book.series_count = static_cast<uint8_t>(content->SeriesCount());
        book.page_count = static_cast<uint8_t>(content->PageCount());
        book.question_count = static_cast<uint8_t>(content->QuestionCount());
        book.branching = content->Branching();
        const size_t index = shelf->Count();
        if (!shelf->Add(book)) {
            ESP_LOGW(kTag, "SHELF_SKIP_FULL id=%s", book.id);
            continue;
        }
        if (scratch && content->ReadMono(1, scratch.get(), ContentPackReader::kMonoBytes)) {
            uint8_t* thumb = scratch.get() + ContentPackReader::kMonoBytes + index * ShelfView::kThumbBytes;
            if (DownsampleThumb(scratch.get(), thumb)) shelf->SetThumb(index, thumb);
        }
    }
    closedir(dir);
    shelf->Sort();
    for (size_t i = BookShelf::kMaxBooks; i < shelf->Count(); ++i)
        ESP_LOGW(kTag, "SHELF_DROP id=%s (more than %u books)", shelf->At(i).id,
                 static_cast<unsigned>(BookShelf::kMaxBooks));
    shelf->Truncate(BookShelf::kMaxBooks);
    // Move retained results into the board-owned thumbnail pool.
    for (size_t i = 0; i < shelf->Count(); ++i) {
        const ShelfBook& book = shelf->At(i);
        if (scratch && book.thumb) {
            uint8_t* slot = thumb_pool + i * ShelfView::kThumbBytes;
            std::memcpy(slot, book.thumb, ShelfView::kThumbBytes);
            shelf->SetThumb(i, slot);
        }
        ESP_LOGI(kTag, "SHELF_BOOK id=%s content=%u series=%u:%u/%u thumb=%d", book.id,
                 static_cast<unsigned>(book.entry.content_id),
                 static_cast<unsigned>(book.entry.series_id),
                 static_cast<unsigned>(book.entry.series_index),
                 static_cast<unsigned>(book.series_count), book.thumb ? 1 : 0);
    }
    if (have_sig && !hit_timeout) {
        SaveBooksIndex(dir_sig, *shelf);
    }
    return shelf->Count();
}

bool WaveshareStorySd::Initialize(const char* book_id) {
    if (ready_) return true;
    if (!book_id) return false;
    missing_ = mounted_ ? BookMissing::NoBook : BookMissing::NoCard;
    if (!mounted_) {
        esp_vfs_fat_sdmmc_mount_config_t config{};
        config.format_if_mount_failed = false;
        // Book + narration + sound pack + game pack, plus the USB staging file.
        // The boot quiz and three pilot readers may all stay open. Preserve
        // the original allowance for the KPS, bookshelf and USB staging.
        config.max_files = 8;
        config.allocation_unit_size = 16 * 1024;
        sdmmc_host_t host = SDMMC_HOST_DEFAULT();
        host.max_freq_khz = SDMMC_FREQ_DEFAULT; // conservative 20 MHz
        sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
        slot.width = 4;
        slot.clk = static_cast<gpio_num_t>(kClk);
        slot.cmd = static_cast<gpio_num_t>(kCmd);
        slot.d0 = static_cast<gpio_num_t>(kD0);
        slot.d1 = static_cast<gpio_num_t>(kD1);
        slot.d2 = static_cast<gpio_num_t>(kD2);
        slot.d3 = static_cast<gpio_num_t>(kD3);
        sdmmc_card_t* card = nullptr;
        static constexpr int kAttemptFreqKhz[3] = {
            SDMMC_FREQ_DEFAULT, SDMMC_FREQ_DEFAULT, 10000
        };
        static constexpr uint32_t kRetryDelayMs[3] = {0, 200, 350};
        esp_err_t result = ESP_FAIL;
        unsigned used_attempt = 0;
        int used_freq = SDMMC_FREQ_DEFAULT;
        for (unsigned attempt = 0; attempt < 3; ++attempt) {
            if (kRetryDelayMs[attempt] > 0) {
                vTaskDelay(pdMS_TO_TICKS(kRetryDelayMs[attempt]));
            }
            host.max_freq_khz = kAttemptFreqKhz[attempt];
            result = esp_vfs_fat_sdmmc_mount(kMount, &host, &slot, &config, &card);
            if (result == ESP_OK) {
                used_attempt = attempt + 1;
                used_freq = host.max_freq_khz;
                break;
            }
            ESP_LOGW(kTag, "SD mount attempt %u/3 failed (%s, %d kHz)",
                     attempt + 1, esp_err_to_name(result), host.max_freq_khz);
        }
        if (result != ESP_OK) {
            ESP_LOGW(kTag, "Optional SD mount unavailable: %s",
                     esp_err_to_name(result));
            return false;
        }
        mounted_ = true;
        ESP_LOGI(kTag, "PET_SD_MOUNT_OK attempt=%u freq_khz=%d", used_attempt, used_freq);
        ESP_LOGI(kTag, "SD mounted with official 4-bit GPIO mapping");
        LogFileNameSupport();
        LogDirectory(kMount);
        LogDirectory(kBooks);
    }

    if (!file_.OpenBook(kBooks, book_id)) {
        // V24: When the default boot book id ("forest_friends") is absent on the SD card,
        // auto-discover the first valid reviewed .kpb story in /sdcard/books so offline
        // reading and voice "OPEN_READER" work immediately without a placeholder fallback.
        bool auto_opened = false;
        char picked[32]{};
        if (std::strcmp(book_id, "forest_friends") == 0) {
            if (DIR* dir = opendir(kBooks)) {
                char best_real[32]{};
                char best_any[32]{};
                while (dirent* ent = readdir(dir)) {
                    const char* name = ent->d_name;
                    const size_t len = std::strlen(name);
                    if (len < 5 || len - 4 >= sizeof(picked)) continue;
                    if (std::strcmp(name + len - 4, ".kpb") != 0) continue;
                    char stem[32]{};
                    std::memcpy(stem, name, len - 4);
                    stem[len - 4] = '\0';
                    const bool is_test = std::strcmp(stem, "interactive_test") == 0;
                    if (!best_any[0] || std::strcmp(stem, best_any) < 0) {
                        std::strncpy(best_any, stem, sizeof(best_any) - 1);
                    }
                    if (!is_test && (!best_real[0] || std::strcmp(stem, best_real) < 0)) {
                        std::strncpy(best_real, stem, sizeof(best_real) - 1);
                    }
                }
                closedir(dir);
                const char* choice = best_real[0] ? best_real : best_any;
                if (choice[0] && file_.OpenBook(kBooks, choice)) {
                    std::strncpy(picked, choice, sizeof(picked) - 1);
                    auto_opened = true;
                }
            }
        }
        if (!auto_opened) {
            char path[96];
            std::snprintf(path, sizeof(path), "%s/%s.kpb", kBooks, book_id);
            struct stat info {};
            const int found = stat(path, &info);
            ESP_LOGW(kTag, "SD_BOOK_ABSENT path=%s stat=%d errno=%d size=%ld", path, found,
                     found == 0 ? 0 : errno, found == 0 ? static_cast<long>(info.st_size) : -1L);
            ESP_LOGW(kTag, "Approved story .kpb absent; using reader placeholder");
            missing_ = BookMissing::NoBook;
            return false;
        }
        if (!reader_.Open(file_)) {
            file_.Close();
            ESP_LOGW(kTag, "Story package validation failed; no SD content displayed");
            missing_ = BookMissing::BadBook;
            return false;
        }
        ready_ = true;
        std::snprintf(active_book_id_, sizeof(active_book_id_), "%s", picked);
        missing_ = BookMissing::None;
        ESP_LOGI(kTag, "PET_SD_BOOK_AUTOPICK id=%s pages=%u", picked,
                 static_cast<unsigned>(reader_.PageCount()));
        ESP_LOGI(kTag, "Offline story ready; pages=%u",
                 static_cast<unsigned>(reader_.PageCount()));
        return true;
    }
    if (!reader_.Open(file_)) {
        file_.Close();
        ESP_LOGW(kTag, "Story package validation failed; no SD content displayed");
        missing_ = BookMissing::BadBook;
        return false;
    }
    ready_ = true;
    std::snprintf(active_book_id_, sizeof(active_book_id_), "%s", book_id);
    missing_ = BookMissing::None;
    ESP_LOGI(kTag, "Offline story ready; pages=%u",
             static_cast<unsigned>(reader_.PageCount()));
    return true;
}

}  // namespace kid_app
