#pragma once

#include <cstdio>
#include <cstdint>
#include <cstddef>
#include <string_view>

namespace kid_app {

// Optional board hooks for safe live replacement and pack/shelf reload.
struct SdUpdateHooks {
    void* context = nullptr;
    void (*before_commit)(void* context, const char* type, const char* id) = nullptr;
    void (*after_commit)(void* context, const char* type, const char* id) = nullptr;
};

// One writer, owned by the USB task. Published packages are immutable under
// BEGIN; REPLACE performs a verified stage + atomic backup/rename swap.
class SdUpdate {
public:
    static constexpr size_t kChunkBytes = 512;
    static constexpr size_t kLineBytes = 2 * kChunkBytes + 32;

    explicit SdUpdate(const char* mounted_root, SdUpdateHooks hooks = {})
        : root_(mounted_root), hooks_(hooks) {}
    ~SdUpdate() { Cancel(); }
    SdUpdate(const SdUpdate&) = delete;
    SdUpdate& operator=(const SdUpdate&) = delete;

    // Ignore unrelated input. Replies always have the TUP1 prefix.
    void Handle(std::string_view line, char (&reply)[80]);
    void Cancel();

private:
    enum class Kind : uint8_t { Book, Game, Sound, English };

    static bool ParseKind(std::string_view type, Kind* out);
    static const char* KindName(Kind kind);
    static const char* KindDirectory(Kind kind);
    static const char* KindExtension(Kind kind);
    static uint32_t KindMaxBytes(Kind kind);

    bool ValidPackage(const char* directory, const char* id, Kind kind) const;
    const char* Begin(std::string_view type, std::string_view id, uint32_t size, uint32_t crc,
                      bool replace);
    const char* Check(std::string_view type, std::string_view id, uint32_t size, uint32_t crc) const;
    const char* Delete(std::string_view type, std::string_view id);
    const char* Finish();
    const char* Select(std::string_view id);

    const char* const root_;  // nullptr when the optional card failed to mount
    SdUpdateHooks hooks_{};
    FILE* file_ = nullptr;
    Kind kind_ = Kind::Book;
    bool replace_ = false;
    char id_[64]{};
    char stage_[192]{};
    char temporary_[256]{};
    char target_[272]{};
    char backup_[280]{};
    uint32_t expected_size_ = 0;
    uint32_t expected_crc_ = 0;
    uint32_t received_ = 0;
    uint32_t crc_ = 0;
};

// Starts after the existing SD mount and boot-course reads have finished.
void SetUsbSdUpdateHooks(SdUpdateHooks hooks);
void StartUsbSdUpdate(bool mounted, SdUpdateHooks hooks = {});

}  // namespace kid_app
