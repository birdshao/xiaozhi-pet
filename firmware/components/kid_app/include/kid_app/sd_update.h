#pragma once

#include <cstdio>
#include <cstdint>
#include <cstddef>
#include <string_view>

namespace kid_app {

// One writer, owned by the USB task. Published packages are immutable.
class SdUpdate {
public:
    static constexpr size_t kChunkBytes = 512;
    static constexpr size_t kLineBytes = 2 * kChunkBytes + 32;

    explicit SdUpdate(const char* mounted_root) : root_(mounted_root) {}
    ~SdUpdate() { Cancel(); }
    SdUpdate(const SdUpdate&) = delete;
    SdUpdate& operator=(const SdUpdate&) = delete;

    // Ignore unrelated input. Replies always have the TUP1 prefix.
    void Handle(std::string_view line, char (&reply)[80]);
    void Cancel();

private:
    bool ValidPackage(const char* directory, const char* id, bool book) const;
    const char* Begin(std::string_view type, std::string_view id, uint32_t size, uint32_t crc);
    const char* CheckGame(std::string_view type, std::string_view id, uint32_t size, uint32_t crc) const;
    const char* Finish();
    const char* Select(std::string_view id);

    const char* const root_;  // nullptr when the optional card failed to mount
    FILE* file_ = nullptr;
    bool book_ = false;
    char stage_[192]{};
    char temporary_[256]{};
    char target_[272]{};
    uint32_t expected_size_ = 0;
    uint32_t expected_crc_ = 0;
    uint32_t received_ = 0;
    uint32_t crc_ = 0;
};

// Starts after the existing SD mount and boot-course reads have finished.
void StartUsbSdUpdate(bool mounted);

}  // namespace kid_app
