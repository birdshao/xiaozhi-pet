#pragma once

#include "kid_app/story_pack_reader.h"

#include <cstdio>
#include <cstdint>

namespace kid_app {

// Read-only file adapter for an ALREADY MOUNTED ESP VFS/FAT SD card.
// This class deliberately does not assume SD SPI pins, mount or AudioPort.
// Accepts only ASCII book IDs (not arbitrary relative paths).
class StoryPackFilePort final : public StoryPackFile {
public:
    ~StoryPackFilePort() override { Close(); }
    StoryPackFilePort() = default;
    // The caller owns this optional scratch buffer for the port's lifetime.
    StoryPackFilePort(uint8_t* read_ahead, size_t capacity)
        : read_ahead_(read_ahead), capacity_(capacity) {}
    StoryPackFilePort(const StoryPackFilePort&) = delete;
    StoryPackFilePort& operator=(const StoryPackFilePort&) = delete;

    bool OpenBook(const char* mounted_books_directory, const char* book_id);
    void Close();
    uint64_t Size() const override { return size_; }
    bool ReadAt(uint32_t offset, void* out, size_t size) override;

private:
    bool ReadDirect(uint32_t offset, void* out, size_t count);
    FILE* file_ = nullptr;
    uint64_t size_ = 0;
    uint8_t* read_ahead_ = nullptr;
    size_t capacity_ = 0;
    uint32_t cached_offset_ = 0;
    size_t cached_bytes_ = 0;
};

}  // namespace kid_app
