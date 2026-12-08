#include "kid_app/sd_update.h"

#include "kid_app/content_pack_reader.h"
#include "kid_app/english_cards.h"
#include "kid_app/game_course_loader.h"
#include "kid_app/sound_pack_reader.h"
#include "kid_app/story_pack_file_port.h"
#include "content_crc32.h"

#include <cerrno>
#include <charconv>
#include <cstring>
#include <memory>
#include <new>
#include <sys/stat.h>
#include <unistd.h>
#ifdef _WIN32
#include <direct.h>
#include <io.h>
#endif

namespace kid_app {
namespace {

constexpr char kBackup[] = "active.bak";
constexpr char kStageName[] = "payload";

std::string_view Next(std::string_view& line) {
    const auto end = line.find(' ');
    const auto token = line.substr(0, end);
    line = end == line.npos ? std::string_view{} : line.substr(end + 1);
    return token;
}

bool Number(std::string_view word, uint32_t& result, int base = 10) {
    if (word.empty()) return false;
    const auto parsed = std::from_chars(word.data(), word.data() + word.size(), result, base);
    return parsed.ec == std::errc{} && parsed.ptr == word.data() + word.size();
}

bool BookId(std::string_view id) {
    if (id.size() < 3 || id.size() > 63) return false;
    for (size_t i = 0; i < id.size(); ++i) {
        const char c = id[i];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
              (i > 0 && (c == '-' || c == '_')))) return false;
    }
    return true;
}

bool Directory(const char* path) {
#ifdef _WIN32
    if (::mkdir(path) == 0) return true;
#else
    if (::mkdir(path, 0755) == 0) return true;
#endif
    struct stat info {};
    return errno == EEXIST && ::stat(path, &info) == 0 && S_ISDIR(info.st_mode);
}

bool Missing(const char* path) {
    struct stat info {};
    return ::stat(path, &info) != 0 && errno == ENOENT;
}

bool RemoveIfPresent(const char* path) {
    return std::remove(path) == 0 || errno == ENOENT;
}

bool Sync(FILE* file) {
    if (std::fflush(file) != 0) return false;
#ifdef _WIN32
    return ::_commit(::fileno(file)) == 0;
#else
    return ::fsync(::fileno(file)) == 0;
#endif
}

enum class FileCheck { Match, Mismatch, Io };

FileCheck CheckWrittenFile(const char* path, uint32_t size, uint32_t expected_crc) {
    FILE* file = std::fopen(path, "rb");
    if (!file) return FileCheck::Io;
    constexpr size_t kHeapChunk = 32768;
    std::unique_ptr<uint8_t[]> heap_chunk(new (std::nothrow) uint8_t[kHeapChunk]);
    uint8_t stack_chunk[1024];
    uint8_t* buf = heap_chunk ? heap_chunk.get() : stack_chunk;
    const size_t cap = heap_chunk ? kHeapChunk : sizeof(stack_chunk);
    uint32_t crc = 0, remaining = size;
    while (remaining > 0) {
        const size_t requested = remaining < cap ? remaining : cap;
        const size_t read = std::fread(buf, 1, requested, file);
        if (read != requested) break;
        crc = content_crc32::Update(buf, read, crc);
        remaining -= static_cast<uint32_t>(read);
    }
    const bool matches = remaining == 0 && crc == expected_crc && std::fgetc(file) == EOF;
    const bool failed = std::ferror(file) != 0;
    if (std::fclose(file) != 0 || failed) return FileCheck::Io;
    return matches ? FileCheck::Match : FileCheck::Mismatch;
}

int Hex(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

}  // namespace

void SdUpdate::Cancel() {
    if (file_) std::fclose(file_);
    file_ = nullptr;
    if (temporary_[0]) std::remove(temporary_);
    temporary_[0] = '\0';
    replace_ = false;
    id_[0] = '\0';
    backup_[0] = '\0';
}

bool SdUpdate::ParseKind(std::string_view type, Kind* out) {
    if (!out) return false;
    if (type == "book") {
        *out = Kind::Book;
        return true;
    }
    if (type == "game") {
        *out = Kind::Game;
        return true;
    }
    if (type == "sound") {
        *out = Kind::Sound;
        return true;
    }
    if (type == "english") {
        *out = Kind::English;
        return true;
    }
    return false;
}

const char* SdUpdate::KindName(Kind kind) {
    switch (kind) {
        case Kind::Book: return "book";
        case Kind::Game: return "game";
        case Kind::Sound: return "sound";
        case Kind::English: return "english";
    }
    return "book";
}

const char* SdUpdate::KindDirectory(Kind kind) {
    switch (kind) {
        case Kind::Book: return "books";
        case Kind::Game: return "games";
        case Kind::Sound: return "sounds";
        case Kind::English: return "english";
    }
    return "books";
}

const char* SdUpdate::KindExtension(Kind kind) {
    switch (kind) {
        case Kind::Book: return "kpb";
        case Kind::Game: return "kpg";
        case Kind::Sound: return "kps";
        case Kind::English: return "kep";
    }
    return "kpb";
}

uint32_t SdUpdate::KindMaxBytes(Kind kind) {
    switch (kind) {
        case Kind::Book: return ContentPackReader::kMaxBytes;
        case Kind::Game: return GamePackReader::kMaxBytes;
        case Kind::Sound: return SoundPackReader::kMaxBytes;
        case Kind::English: return kKepMaxPackBytes;
    }
    return 0;
}

bool SdUpdate::ValidPackage(const char* directory, const char* id, Kind kind) const {
    if (kind == Kind::Book) {
        StoryPackFilePort file;
        auto reader = std::unique_ptr<ContentPackReader>(new (std::nothrow) ContentPackReader);
        return reader && file.OpenBook(directory, id) && reader->Open(file);
    }
    if (kind == Kind::Sound) {
        SoundPackFilePort file;
        auto reader = std::unique_ptr<SoundPackReader>(new (std::nothrow) SoundPackReader);
        return reader && file.Open(directory, id, "kps") && reader->Open(file);
    }
    if (kind == Kind::English) {
        SoundPackFilePort file;
        return file.Open(directory, id, "kep") && ValidateEnglishPackHeader(file);
    }
    SoundPackFilePort file;
    auto reader = std::unique_ptr<GamePackReader>(new (std::nothrow) GamePackReader);
    return reader && file.Open(directory, id, "kpg") && reader->Open(file);
}

const char* SdUpdate::Begin(std::string_view type, std::string_view id, uint32_t size, uint32_t crc,
                            bool replace) {
    if (file_) return "ERR busy";
    if (!root_) return "ERR no_sd";
    Kind kind = Kind::Book;
    char game[GameCourseLoader::kNameBytes];
    if (!ParseKind(type, &kind) || !BookId(id) ||
        (kind == Kind::Game && !GameCourseLoader::ParsePackId(id.data(), id.size(), game)))
        return "ERR name";
    if (size == 0 || size > KindMaxBytes(kind)) return "ERR size";

    // Only paths constructed from a validated basename and a fixed extension reach FatFs.
    char directory[192];
    std::snprintf(directory, sizeof(directory), "%s/%s", root_, KindDirectory(kind));
    std::snprintf(stage_, sizeof(stage_), "%s/_tupstage", root_);
    const char* extension = KindExtension(kind);
    std::snprintf(target_, sizeof(target_), "%s/%.*s.%s", directory,
                  static_cast<int>(id.size()), id.data(), extension);
    std::snprintf(backup_, sizeof(backup_), "%s/%s.bak", stage_, kStageName);
    if (!Directory(directory) || !Directory(stage_)) return "ERR io";
    if (!replace && !Missing(target_)) return "ERR exists";
    std::snprintf(temporary_, sizeof(temporary_), "%s/%s.%s", stage_, kStageName, extension);
    file_ = std::fopen(temporary_, "wb");
    if (!file_) {
        temporary_[0] = '\0';
        return "ERR io";
    }
    kind_ = kind;
    replace_ = replace;
    std::snprintf(id_, sizeof(id_), "%.*s", static_cast<int>(id.size()), id.data());
    expected_size_ = size;
    expected_crc_ = crc;
    received_ = crc_ = 0;
    return "OK BEGIN";
}

const char* SdUpdate::Finish() {
    if (!file_) return "ERR idle";
    if (received_ != expected_size_ || crc_ != expected_crc_) {
        Cancel();
        return "ERR checksum";
    }
    const bool synced = Sync(file_);
    const bool closed = std::fclose(file_) == 0;
    file_ = nullptr;
    const Kind committed_kind = kind_;
    char committed_id[64]{};
    std::snprintf(committed_id, sizeof(committed_id), "%s", id_);
    const char* result = "ERR io";
    if (synced && closed) {
        if (CheckWrittenFile(temporary_, expected_size_, expected_crc_) != FileCheck::Match)
            result = "ERR readback";
        else if (!ValidPackage(stage_, kStageName, kind_)) result = "ERR package";
        else if (!replace_ && !Missing(target_)) result = "ERR exists";
        else {
            if (hooks_.before_commit)
                hooks_.before_commit(hooks_.context, KindName(committed_kind), committed_id);
            const bool existed = !Missing(target_);
            bool moved_old = false;
            if (existed) {
                if (!replace_) {
                    result = "ERR exists";
                } else if (RemoveIfPresent(backup_) && std::rename(target_, backup_) == 0) {
                    moved_old = true;
                }
            }
            if (!existed || moved_old) {
                if (std::rename(temporary_, target_) == 0) {
                    temporary_[0] = '\0';
                    if (moved_old) RemoveIfPresent(backup_);
                    result = "OK END";
                } else if (moved_old && Missing(target_)) {
                    std::rename(backup_, target_);
                }
            }
        }
    }
    Cancel();
    if (result[0] == 'O' && hooks_.after_commit)
        hooks_.after_commit(hooks_.context, KindName(committed_kind), committed_id);
    return result;
}

const char* SdUpdate::Check(
        std::string_view type, std::string_view id, uint32_t size, uint32_t crc) const {
    if (file_) return "ERR busy";
    if (!root_) return "ERR no_sd";
    Kind kind = Kind::Book;
    char game[GameCourseLoader::kNameBytes];
    if (!ParseKind(type, &kind) || !BookId(id) ||
        (kind == Kind::Game && !GameCourseLoader::ParsePackId(id.data(), id.size(), game)))
        return "ERR name";
    if (size == 0 || size > KindMaxBytes(kind)) return "ERR size";

    char path[272];
    std::snprintf(path, sizeof(path), "%s/%s/%.*s.%s", root_, KindDirectory(kind),
                  static_cast<int>(id.size()), id.data(), KindExtension(kind));
    struct stat info {};
    if (::stat(path, &info) != 0) return errno == ENOENT ? "ERR missing" : "ERR io";
    if (!S_ISREG(info.st_mode) || info.st_size != static_cast<decltype(info.st_size)>(size))
        return "ERR mismatch";
    switch (CheckWrittenFile(path, size, crc)) {
        case FileCheck::Match: return "OK CHECK";
        case FileCheck::Mismatch: return "ERR mismatch";
        case FileCheck::Io: return "ERR io";
    }
    return "ERR io";
}

const char* SdUpdate::Delete(std::string_view type, std::string_view id) {
    if (file_) return "ERR busy";
    if (!root_) return "ERR no_sd";
    Kind kind = Kind::Book;
    char game[GameCourseLoader::kNameBytes];
    if (!ParseKind(type, &kind) || !BookId(id) ||
        (kind == Kind::Game && !GameCourseLoader::ParsePackId(id.data(), id.size(), game)))
        return "ERR name";
    if ((kind == Kind::Sound || kind == Kind::Game) && id == "default") return "ERR active";
    if (kind == Kind::Game) {
        char active_path[224];
        std::snprintf(active_path, sizeof(active_path), "%s/games/active.txt", root_);
        if (FILE* af = std::fopen(active_path, "rb")) {
            char buf[32]{};
            const size_t n = std::fread(buf, 1, sizeof(buf) - 1, af);
            std::fclose(af);
            char active_game[GameCourseLoader::kNameBytes];
            if (n > 0 && GameCourseLoader::ParsePackId(buf, n, active_game) &&
                std::strcmp(active_game, game) == 0)
                return "ERR active";
        }
    }
    char path[272];
    std::snprintf(path, sizeof(path), "%s/%s/%.*s.%s", root_, KindDirectory(kind),
                  static_cast<int>(id.size()), id.data(), KindExtension(kind));
    struct stat info {};
    if (::stat(path, &info) != 0) return errno == ENOENT ? "ERR missing" : "ERR io";
    if (!S_ISREG(info.st_mode)) return "ERR io";
    char target_id[64]{};
    std::snprintf(target_id, sizeof(target_id), "%.*s", static_cast<int>(id.size()), id.data());
    if (hooks_.before_commit) hooks_.before_commit(hooks_.context, KindName(kind), target_id);
    if (std::remove(path) != 0) return errno == ENOENT ? "ERR missing" : "ERR io";
    if (hooks_.after_commit) hooks_.after_commit(hooks_.context, KindName(kind), target_id);
    return "OK DELETE";
}

const char* SdUpdate::Select(std::string_view id) {
    if (file_) return "ERR busy";
    if (!root_) return "ERR no_sd";
    char game[GameCourseLoader::kNameBytes];
    if (!BookId(id) || !GameCourseLoader::ParsePackId(id.data(), id.size(), game)) return "ERR name";
    char directory[192];
    std::snprintf(directory, sizeof(directory), "%s/games", root_);
    if (!ValidPackage(directory, game, Kind::Game)) return "ERR package";
    char active[224], next[224], backup[224];
    std::snprintf(active, sizeof(active), "%s/active.txt", directory);
    std::snprintf(next, sizeof(next), "%s/active.tmp", directory);
    std::snprintf(backup, sizeof(backup), "%s/%s", directory, kBackup);
    FILE* file = std::fopen(next, "wb");
    if (!file) return "ERR io";
    const bool saved = std::fprintf(file, "%s\n", game) > 0 && Sync(file);
    const bool closed = std::fclose(file) == 0;
    if (saved && closed &&
        (Missing(active) || (RemoveIfPresent(backup) && std::rename(active, backup) == 0))) {
        if (std::rename(next, active) == 0) {
            RemoveIfPresent(backup);
            return "OK SELECT";
        }
        if (Missing(active) && !Missing(backup)) std::rename(backup, active);
    }
    RemoveIfPresent(next);
    return "ERR io";
}

void SdUpdate::Handle(std::string_view line, char (&reply)[80]) {
    reply[0] = '\0';
    if (Next(line) != "TUP1") return;
    const auto command = Next(line);
    const char* result = "ERR syntax";
    if (command == "HELLO" && line.empty()) result = root_ ? "OK HELLO" : "ERR no_sd";
    else if (command == "CANCEL" && line.empty()) {
        Cancel();
        result = "OK CANCEL";
    } else if (command == "BEGIN" || command == "REPLACE" || command == "CHECK") {
        const auto type = Next(line);
        const auto id = Next(line);
        uint32_t size = 0, crc = 0;
        if (Number(Next(line), size) && line.size() == 8 && Number(line, crc, 16))
            result = command == "CHECK"
                         ? Check(type, id, size, crc)
                         : Begin(type, id, size, crc, command == "REPLACE");
    } else if (command == "END" && line.empty()) result = Finish();
    else if (command == "DELETE") {
        const auto type = Next(line);
        if (!type.empty() && !line.empty() && line.find(' ') == line.npos)
            result = Delete(type, line);
    } else if (command == "SELECT") result = Select(line);
    else if (command == "DATA") {
        uint32_t offset = 0;
        if (!file_) result = "ERR idle";
        else if (!Number(Next(line), offset) || offset != received_) result = "ERR offset";
        else if (!line.empty() && line.size() % 2 == 0 && line.size() <= 2 * kChunkBytes &&
                 line.size() / 2 <= expected_size_ - received_) {
            uint8_t decoded[kChunkBytes];
            const size_t size = line.size() / 2;
            for (size_t i = 0; i < size; ++i) {
                const int high = Hex(line[2 * i]), low = Hex(line[2 * i + 1]);
                if (high < 0 || low < 0) {
                    std::snprintf(reply, sizeof(reply), "TUP1 ERR syntax\n");
                    return;
                }
                decoded[i] = static_cast<uint8_t>((high << 4) | low);
            }
            if (std::fwrite(decoded, 1, size, file_) == size) {
                crc_ = content_crc32::Update(decoded, size, crc_);
                received_ += static_cast<uint32_t>(size);
                std::snprintf(reply, sizeof(reply), "TUP1 OK DATA %u\n", static_cast<unsigned>(received_));
                return;
            }
            Cancel();
            result = "ERR io";
        }
    }
    std::snprintf(reply, sizeof(reply), "TUP1 %s\n", result);
}

}  // namespace kid_app
