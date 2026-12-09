#include "kid_app/game_course_loader.h"

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <new>
#include <vector>

#ifndef _MSC_VER
#include <dirent.h>
#include <sys/stat.h>
#endif

#ifdef ESP_PLATFORM
#include "esp_log.h"
#endif

namespace kid_app {
namespace {
constexpr char kDefault[] = "default";
constexpr char kSelectionFile[] = "active.txt";
constexpr struct {
    const char* name;
    uint16_t content_id;
} kPilotPacks[kPilotCourseCount] = {
    {"post_office", 20021},
    {"animal_listen", 20022},
    {"picture_count", 20023},
    {"shapes_stars", 20031},
    {"size_compare", 20032},
    {"count_plus", 20033},
    {"animal_habits", 20034},
    {"block_tower", 20035},
    {"good_habits", 20036},
};

bool ValidRoot(const char* base) {
    if (!base) return false;
    const size_t n = std::strlen(base);
    return n >= 2 && n <= 150 && base[0] == '/' &&
           std::strstr(base, "..") == nullptr && std::strchr(base, '\\') == nullptr;
}

#if defined(__GNUC__) || defined(__clang__)
#define KID_COURSE_NOINLINE __attribute__((noinline))
#else
#define KID_COURSE_NOINLINE
#endif

constexpr char kCoursesIdxMagic[8] = {'C', 'I', 'D', 'X', '0', '0', '0', '1'};
constexpr uint32_t kCoursesIdxVersion = 1;
constexpr size_t kCoursesIdxHeaderBytes = 24;
constexpr size_t kCoursesIdxSlotBytes = 24;
constexpr size_t kCoursesIdxBodyBytes = kPilotCourseCount * kCoursesIdxSlotBytes;
constexpr size_t kCoursesIdxTotalBytes = kCoursesIdxHeaderBytes + kCoursesIdxBodyBytes;

struct CourseIdxSlotMeta {
    uint8_t valid = 0;
    uint8_t uses_default = 0;
    uint16_t content_id = 0;
    uint32_t revision = 0;
    uint16_t round_count = 0;
    uint16_t clip_count = 0;
    uint64_t file_size = 0;
};

uint16_t CourseReadLe16(const uint8_t* p) {
    return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
}

uint32_t CourseReadLe32(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}

uint64_t CourseReadLe64(const uint8_t* p) {
    uint64_t v = 0;
    for (int i = 0; i < 8; ++i) {
        v |= static_cast<uint64_t>(p[i]) << (i * 8);
    }
    return v;
}

void CourseWriteLe16(uint8_t* p, uint16_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

void CourseWriteLe32(uint8_t* p, uint32_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
    p[2] = static_cast<uint8_t>((v >> 16) & 0xFFu);
    p[3] = static_cast<uint8_t>((v >> 24) & 0xFFu);
}

void CourseWriteLe64(uint8_t* p, uint64_t v) {
    for (int i = 0; i < 8; ++i) {
        p[i] = static_cast<uint8_t>((v >> (i * 8)) & 0xFFu);
    }
}

#ifndef _MSC_VER
struct KpgDirEntry {
    char name[68]{};
    uint64_t size = 0;
    int64_t mtime_sec = 0;
    int64_t mtime_nsec = 0;
};

int64_t CourseStatMtimeNsec(const struct stat& st) {
#if defined(__linux__)
    return static_cast<int64_t>(st.st_mtim.tv_nsec);
#else
    (void)st;
    return 0;
#endif
}

KID_COURSE_NOINLINE bool ComputeGamesDirSig(const char* dir, uint32_t* sig_out,
                                            size_t* kpg_count_out) {
    if (!dir || !dir[0] || !sig_out || !kpg_count_out) return false;
    *sig_out = 0;
    *kpg_count_out = 0;

    DIR* d = ::opendir(dir);
    if (!d) return false;

    std::vector<KpgDirEntry> entries;
    char path[256];
    while (struct dirent* ent = ::readdir(d)) {
        const char* name = ent->d_name;
        const size_t len = std::strlen(name);
        if (len <= 4 || len >= sizeof(KpgDirEntry::name)) continue;
        if (std::strcmp(name + len - 4, ".kpg") != 0) continue;

        KpgDirEntry item{};
        std::memcpy(item.name, name, len + 1);
        const int pn = std::snprintf(path, sizeof(path), "%s/%s", dir, item.name);
        if (pn <= 0 || static_cast<size_t>(pn) >= sizeof(path)) continue;
        struct stat st{};
        if (::stat(path, &st) != 0 || !S_ISREG(st.st_mode)) continue;
        item.size = static_cast<uint64_t>(st.st_size);
        item.mtime_sec = static_cast<int64_t>(st.st_mtime);
        item.mtime_nsec = CourseStatMtimeNsec(st);
        entries.push_back(item);
    }
    ::closedir(d);

    std::sort(entries.begin(), entries.end(),
              [](const KpgDirEntry& a, const KpgDirEntry& b) {
                  return std::strcmp(a.name, b.name) < 0;
              });

    uint32_t crc = 0;
    uint8_t meta[8];
    CourseWriteLe32(meta, static_cast<uint32_t>(kPilotCourseCount));
    CourseWriteLe32(meta + 4, static_cast<uint32_t>(entries.size()));
    crc = SoundPackReader::Crc32(meta, sizeof(meta), crc);

    uint8_t num_buf[24];
    for (const auto& e : entries) {
        const size_t nlen = std::strlen(e.name);
        crc = SoundPackReader::Crc32(reinterpret_cast<const uint8_t*>(e.name), nlen + 1, crc);
        CourseWriteLe64(num_buf, e.size);
        CourseWriteLe64(num_buf + 8, static_cast<uint64_t>(e.mtime_sec));
        CourseWriteLe64(num_buf + 16, static_cast<uint64_t>(e.mtime_nsec));
        crc = SoundPackReader::Crc32(num_buf, sizeof(num_buf), crc);
    }
    *sig_out = crc;
    *kpg_count_out = entries.size();
    return true;
}

KID_COURSE_NOINLINE bool TryLoadCoursesIndex(
        const char* dir, uint32_t dir_sig_hash,
        CourseIdxSlotMeta (&slots)[kPilotCourseCount]) {
    char path[224];
    const int pn = std::snprintf(path, sizeof(path), "%s/courses.idx", dir);
    if (pn <= 0 || static_cast<size_t>(pn) >= sizeof(path)) return false;

    FILE* f = std::fopen(path, "rb");
    if (!f) return false;

    uint8_t buf[kCoursesIdxTotalBytes]{};
    const bool read_ok = std::fread(buf, 1, sizeof(buf), f) == sizeof(buf);
    uint8_t extra = 0;
    const bool at_eof = std::fread(&extra, 1, 1, f) == 0 && std::feof(f) != 0;
    std::fclose(f);
    if (!read_ok || !at_eof) return false;

    if (std::memcmp(buf, kCoursesIdxMagic, sizeof(kCoursesIdxMagic)) != 0) return false;
    const uint32_t version = CourseReadLe32(buf + 8);
    const uint32_t stored_sig = CourseReadLe32(buf + 12);
    const uint32_t stored_mask = CourseReadLe32(buf + 16);
    const uint32_t stored_crc = CourseReadLe32(buf + 20);
    if (version != kCoursesIdxVersion || stored_sig != dir_sig_hash ||
        (stored_mask & ~static_cast<uint32_t>(kAllPilotCoursesMask)) != 0) {
        return false;
    }

    const uint32_t calc_crc =
        SoundPackReader::Crc32(buf + kCoursesIdxHeaderBytes, kCoursesIdxBodyBytes);
    if (calc_crc != stored_crc) return false;

    uint32_t rebuilt_mask = 0;
    for (uint8_t i = 0; i < kPilotCourseCount; ++i) {
        const uint8_t* p = buf + kCoursesIdxHeaderBytes + static_cast<size_t>(i) * kCoursesIdxSlotBytes;
        CourseIdxSlotMeta& m = slots[i];
        m = CourseIdxSlotMeta{};
        m.valid = p[0];
        m.uses_default = p[1];
        m.content_id = CourseReadLe16(p + 2);
        m.revision = CourseReadLe32(p + 4);
        m.round_count = CourseReadLe16(p + 8);
        m.clip_count = CourseReadLe16(p + 10);
        m.file_size = CourseReadLe64(p + 16);
        if (m.valid > 1 || m.uses_default > 1) return false;
        if (m.valid) {
            if (m.content_id != kPilotPacks[i].content_id || m.round_count == 0 ||
                m.clip_count == 0 || m.file_size == 0 || (i != 0 && m.uses_default != 0)) {
                return false;
            }
            rebuilt_mask |= (1u << i);
        }
    }
    return rebuilt_mask == stored_mask;
}

KID_COURSE_NOINLINE void SaveCoursesIndex(
        const char* dir, uint32_t dir_sig_hash, uint16_t mask,
        const CourseIdxSlotMeta (&slots)[kPilotCourseCount]) {
    char tmp_path[224];
    char dst_path[224];
    const int tn = std::snprintf(tmp_path, sizeof(tmp_path), "%s/courses.idx.tmp", dir);
    const int dn = std::snprintf(dst_path, sizeof(dst_path), "%s/courses.idx", dir);
    if (tn <= 0 || static_cast<size_t>(tn) >= sizeof(tmp_path) || dn <= 0 ||
        static_cast<size_t>(dn) >= sizeof(dst_path)) {
        return;
    }

    uint8_t buf[kCoursesIdxTotalBytes]{};
    for (uint8_t i = 0; i < kPilotCourseCount; ++i) {
        const CourseIdxSlotMeta& m = slots[i];
        uint8_t* p = buf + kCoursesIdxHeaderBytes + static_cast<size_t>(i) * kCoursesIdxSlotBytes;
        p[0] = m.valid;
        p[1] = m.uses_default;
        CourseWriteLe16(p + 2, m.content_id);
        CourseWriteLe32(p + 4, m.revision);
        CourseWriteLe16(p + 8, m.round_count);
        CourseWriteLe16(p + 10, m.clip_count);
        CourseWriteLe64(p + 16, m.file_size);
    }

    const uint32_t data_crc =
        SoundPackReader::Crc32(buf + kCoursesIdxHeaderBytes, kCoursesIdxBodyBytes);
    std::memcpy(buf, kCoursesIdxMagic, sizeof(kCoursesIdxMagic));
    CourseWriteLe32(buf + 8, kCoursesIdxVersion);
    CourseWriteLe32(buf + 12, dir_sig_hash);
    CourseWriteLe32(buf + 16, static_cast<uint32_t>(mask));
    CourseWriteLe32(buf + 20, data_crc);

    FILE* f = std::fopen(tmp_path, "wb");
    if (!f) return;
    const bool ok = std::fwrite(buf, 1, sizeof(buf), f) == sizeof(buf) && std::fflush(f) == 0;
    const bool closed = std::fclose(f) == 0;
    if (!ok || !closed) {
        std::remove(tmp_path);
        return;
    }
    std::remove(dst_path);
    if (std::rename(tmp_path, dst_path) != 0) {
        std::remove(tmp_path);
    }
}
#endif
}  // namespace

bool GameCourseLoader::ParsePackId(const char* text, size_t bytes,
                                   char (&output)[kNameBytes]) {
    output[0] = '\0';
    if (!text || bytes == 0 || bytes > kNameBytes + 2) return false;
    // Trim exactly one line ending, not arbitrary whitespace. The file is
    // a single pack basename, never a path or a multi-line program.
    if (bytes && text[bytes - 1] == '\n') {
        --bytes;
        if (bytes && text[bytes - 1] == '\r') --bytes;
    }
    if (bytes < 3 || bytes >= kNameBytes) return false;
    for (size_t i = 0; i < bytes; ++i) {
        const char c = text[i];
        const bool alpha = c >= 'a' && c <= 'z';
        const bool digit = c >= '0' && c <= '9';
        const bool delimiter = i > 0 && (c == '_' || c == '-');
        if (!alpha && !digit && !delimiter) return false;
    }
    std::memcpy(output, text, bytes);
    output[bytes] = '\0';
    return true;
}

GameCourseLoader::Choice GameCourseLoader::ReadActive(
        const char* root, char (&wanted)[kNameBytes]) const {
    char file_name[192]{};
    const int n = std::snprintf(file_name, sizeof(file_name), "%s/%s",
                                root, kSelectionFile);
    if (n <= 0 || static_cast<size_t>(n) >= sizeof(file_name))
        return Choice::Invalid;
    FILE* input = std::fopen(file_name, "rb");
    if (!input && errno == ENOENT) {
        // The USB writer moves the previous selection here before publishing
        // the new one. Recover it if power was lost between the two renames.
        const int backup = std::snprintf(file_name, sizeof(file_name), "%s/active.bak", root);
        if (backup > 0 && static_cast<size_t>(backup) < sizeof(file_name))
            input = std::fopen(file_name, "rb");
    }
    if (!input) return Choice::Missing;
    // A valid line is max 17 bytes (15 ASCII + CRLF); reading 32 detects
    // oversized or multi-line config without any dynamic allocation.
    char buffer[32]{};
    const size_t len = std::fread(buffer, 1, sizeof(buffer), input);
    const bool failed = std::ferror(input) != 0;
    const bool ended = std::feof(input) != 0;
    std::fclose(input);
    if (failed || !ended || !ParsePackId(buffer, len, wanted))
        return Choice::Invalid;
    return Choice::Valid;
}

bool GameCourseLoader::TryOpen(const char* root, const char* id, uint16_t expected_id) {
    pack_.Close();
    file_.Close();
    if (!file_.Open(root, id, "kpg")) return false;
    if (!pack_.Open(file_) || (expected_id && pack_.ContentId() != expected_id)) {
        pack_.Close();
        file_.Close();
        return false;
    }
    std::snprintf(loaded_name_, sizeof(loaded_name_), "%s", id);
    return true;
}

bool GameCourseLoader::LoadAtBoot(const char* games_directory) {
    if (started_) return Ready();  // never replace an in-use FILE*
    started_ = true;
    if (!ValidRoot(games_directory)) {
        result_ = Result::Builtin;
        return false;
    }
    char selected[kNameBytes] = "default";
    choice_ = ReadActive(games_directory, selected);
    if (choice_ != Choice::Valid)
        std::snprintf(selected, sizeof(selected), "%s", kDefault);

    if (TryOpen(games_directory, selected)) {
        result_ = (std::strcmp(selected, kDefault) == 0)
                  ? Result::Default : Result::Selected;
        return true;
    }
    if (std::strcmp(selected, kDefault) != 0 &&
        TryOpen(games_directory, kDefault)) {
        result_ = Result::FallbackDefault;
        return true;
    }
    result_ = Result::Builtin;
    return false;
}

struct PilotCourseBank::SharedFileCache {
    std::mutex mu;
    char root[160]{};
    SoundPackFilePort port;
    int active_slot = -1;

    void CloseLocked() {
        port.Close();
        active_slot = -1;
    }

    void Close() {
        std::lock_guard<std::mutex> lock(mu);
        CloseLocked();
    }

    bool EnsureOpenLocked(int slot, const char* pack_id, uint64_t expected_size) {
        if (active_slot == slot && port.Size() > 0 &&
            (expected_size == 0 || port.Size() == expected_size)) {
            return true;
        }
        CloseLocked();
        if (!port.Open(root, pack_id, "kpg")) return false;
        if (expected_size != 0 && port.Size() != expected_size) {
            CloseLocked();
            return false;
        }
        active_slot = slot;
        return true;
    }

    bool PrepareSlot(int slot, const char* pack_id, uint64_t* size_out) {
        std::lock_guard<std::mutex> lock(mu);
        if (!EnsureOpenLocked(slot, pack_id, 0)) return false;
        *size_out = port.Size();
        return true;
    }

    void ResetSlot(int slot) {
        std::lock_guard<std::mutex> lock(mu);
        if (active_slot == slot) CloseLocked();
    }

    bool ReadSlotAt(int slot, const char* pack_id, uint64_t expected_size,
                    uint32_t offset, void* out, size_t count) {
        std::lock_guard<std::mutex> lock(mu);
        if (!EnsureOpenLocked(slot, pack_id, expected_size)) return false;
        return port.ReadAt(offset, out, count);
    }
};

struct PilotCourseBank::CourseSlot {
    class CachedFile final : public StoryPackFile {
    public:
        CachedFile(SharedFileCache& cache, int slot) : cache_(cache), slot_(slot) {}

        bool Prepare(const char* id) {
            Reset();
            std::snprintf(pack_id_, sizeof(pack_id_), "%s", id);
            uint64_t sz = 0;
            if (!cache_.PrepareSlot(slot_, pack_id_, &sz)) {
                pack_id_[0] = '\0';
                return false;
            }
            size_ = sz;
            return true;
        }

        void Reset() {
            cache_.ResetSlot(slot_);
            pack_id_[0] = '\0';
            size_ = 0;
        }

        uint64_t Size() const override { return size_; }

        bool ReadAt(uint32_t offset, void* out, size_t count) override {
            if (size_ == 0 || pack_id_[0] == '\0') return false;
            return cache_.ReadSlotAt(slot_, pack_id_, size_, offset, out, count);
        }

    private:
        SharedFileCache& cache_;
        int slot_ = -1;
        char pack_id_[GameCourseLoader::kNameBytes]{};
        uint64_t size_ = 0;
    };

    CourseSlot(SharedFileCache& cache, int slot) : file(cache, slot) {}

    bool TryOpen(const char* id, uint16_t expected_id) {
        pack.Close();
        if (!file.Prepare(id)) return false;
        if (!pack.Open(file) || (expected_id && pack.ContentId() != expected_id)) {
            pack.Close();
            file.Reset();
            return false;
        }
        return true;
    }

    void SetLazy(const char* id, uint16_t expected_id) {
        std::snprintf(lazy_id, sizeof(lazy_id), "%s", id);
        lazy_expected_id = expected_id;
        lazy_pending.store(true, std::memory_order_release);
    }

    bool EnsureOpened() {
        if (!lazy_pending.load(std::memory_order_acquire)) {
            return pack.Ready();
        }
        std::lock_guard<std::mutex> lock(open_mu);
        if (lazy_pending.load(std::memory_order_relaxed)) {
            TryOpen(lazy_id, lazy_expected_id);
            lazy_pending.store(false, std::memory_order_release);
        }
        return pack.Ready();
    }

    CachedFile file;
    GamePackReader pack;
    std::mutex open_mu;
    std::atomic<bool> lazy_pending{false};
    char lazy_id[GameCourseLoader::kNameBytes]{};
    uint16_t lazy_expected_id = 0;
};

PilotCourseBank::PilotCourseBank() = default;
PilotCourseBank::~PilotCourseBank() = default;

void PilotCourseBank::ReleaseFile() {
    if (cache_) cache_->Close();
}

uint16_t PilotCourseBank::LoadAtBoot(const char* games_directory, GameCourseLoader& boot) {
    if (started_) return available_;
    started_ = true;
    if (!ValidRoot(games_directory)) return 0;
    cache_.reset(new (std::nothrow) SharedFileCache);
    if (!cache_) return 0;
    std::snprintf(cache_->root, sizeof(cache_->root), "%s", games_directory);

#ifndef _MSC_VER
    uint32_t dir_sig = 0;
    size_t kpg_count = 0;
    const bool have_sig = ComputeGamesDirSig(games_directory, &dir_sig, &kpg_count);
    CourseIdxSlotMeta cached_slots[kPilotCourseCount]{};
    if (have_sig && kpg_count > 0 && TryLoadCoursesIndex(games_directory, dir_sig, cached_slots)) {
        for (uint8_t i = 0; i < kPilotCourseCount; ++i) {
            const auto& spec = kPilotPacks[i];
            if (boot.Ready() && boot.ContentId() == spec.content_id &&
                (std::strcmp(boot.LoadedName(), spec.name) == 0 ||
                 (i == 0 && std::strcmp(boot.LoadedName(), kDefault) == 0))) {
                packs_[i] = boot.Pack();
            } else if (cached_slots[i].valid) {
                std::unique_ptr<CourseSlot> slot(new (std::nothrow) CourseSlot(*cache_, i));
                if (!slot) continue;
                slot->SetLazy(cached_slots[i].uses_default ? kDefault : spec.name, spec.content_id);
                packs_[i] = &slot->pack;
                owned_[i] = std::move(slot);
            }
            if (packs_[i]) available_ |= static_cast<uint16_t>(1u << i);
        }
#ifdef ESP_PLATFORM
        ESP_LOGI("kid_game_loader", "COURSES_IDX_HIT mask=%u",
                 static_cast<unsigned>(available_));
#endif
        return available_;
    }
#endif

    CourseIdxSlotMeta scanned_slots[kPilotCourseCount]{};
    for (uint8_t i = 0; i < kPilotCourseCount; ++i) {
        const auto& spec = kPilotPacks[i];
        bool uses_default = false;
        uint64_t fsize = 0;
        if (boot.Ready() && boot.ContentId() == spec.content_id &&
            (std::strcmp(boot.LoadedName(), spec.name) == 0 ||
             (i == 0 && std::strcmp(boot.LoadedName(), kDefault) == 0))) {
            packs_[i] = boot.Pack();
            uses_default = (i == 0 && std::strcmp(boot.LoadedName(), kDefault) == 0);
            fsize = boot.file_.Size();
        } else {
            std::unique_ptr<CourseSlot> slot(new (std::nothrow) CourseSlot(*cache_, i));
            if (!slot) continue;
            if (slot->TryOpen(spec.name, spec.content_id)) {
                fsize = slot->file.Size();
                packs_[i] = &slot->pack;
                owned_[i] = std::move(slot);
            } else if (i == 0) {
                // Early pilot cards installed the postal course as default.kpg.
                if (boot.Ready() && boot.ContentId() == spec.content_id &&
                    std::strcmp(boot.LoadedName(), kDefault) == 0) {
                    packs_[i] = boot.Pack();
                    uses_default = true;
                    fsize = boot.file_.Size();
                } else if (slot->TryOpen(kDefault, spec.content_id)) {
                    fsize = slot->file.Size();
                    uses_default = true;
                    packs_[i] = &slot->pack;
                    owned_[i] = std::move(slot);
                }
            }
        }
        if (packs_[i]) {
            available_ |= static_cast<uint16_t>(1u << i);
            CourseIdxSlotMeta& m = scanned_slots[i];
            m.valid = 1;
            m.uses_default = uses_default ? 1 : 0;
            m.content_id = packs_[i]->ContentId();
            m.revision = packs_[i]->Revision();
            m.round_count = static_cast<uint16_t>(packs_[i]->RoundCount());
            m.clip_count = static_cast<uint16_t>(packs_[i]->ClipCount());
            m.file_size = fsize;
        }
    }
    // Close the single temporary FILE* after boot validation; PCM streaming
    // re-opens at most one active course file on demand.
    cache_->Close();
#ifndef _MSC_VER
    if (have_sig && kpg_count > 0) {
        SaveCoursesIndex(games_directory, dir_sig, available_, scanned_slots);
    }
#endif
    return available_;
}

GamePackReader* PilotCourseBank::Pack(PilotCourse course) const {
    if (!PilotCourseBit(course)) return nullptr;
    const uint8_t idx = static_cast<uint8_t>(course) - 1;
    if (!packs_[idx]) return nullptr;
    if (owned_[idx] && !owned_[idx]->EnsureOpened()) {
        return nullptr;
    }
    return packs_[idx];
}

const char* GameCourseResultName(GameCourseLoader::Result result) {
    switch (result) {
        case GameCourseLoader::Result::NotStarted: return "not_started";
        case GameCourseLoader::Result::Selected: return "selected";
        case GameCourseLoader::Result::Default: return "default";
        case GameCourseLoader::Result::FallbackDefault: return "fallback_default";
        case GameCourseLoader::Result::Builtin: return "builtin";
    }
    return "unknown";
}

const char* GameCourseChoiceName(GameCourseLoader::Choice choice) {
    switch (choice) {
        case GameCourseLoader::Choice::Missing: return "missing";
        case GameCourseLoader::Choice::Valid: return "valid";
        case GameCourseLoader::Choice::Invalid: return "invalid";
    }
    return "unknown";
}

}  // namespace kid_app
