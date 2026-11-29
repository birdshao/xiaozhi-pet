#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>

#include "kid_app/scene_model.h"

namespace kid_app {

// Bounds use framebuffer bytes on X and rows on Y. Both ends are exclusive.
struct EpdWindow {
    int x_begin_byte = 0;
    int x_end_byte = 0;
    int y_begin = 0;
    int y_end = 0;

    constexpr bool Empty() const { return x_begin_byte == x_end_byte || y_begin == y_end; }
    constexpr int RowBytes() const { return x_end_byte - x_begin_byte; }
    constexpr size_t PayloadBytes() const { return static_cast<size_t>(RowBytes()) * (y_end - y_begin); }
};

inline constexpr EpdWindow kFullEpdWindow{0, MonoFrame::kStride, 0, MonoFrame::kHeight};

inline EpdWindow ChangedEpdWindow(const uint8_t* previous, const uint8_t* next) {
    EpdWindow result{MonoFrame::kStride, 0, MonoFrame::kHeight, 0};
    for (int row = 0; row < MonoFrame::kHeight; ++row) {
        const int offset = row * MonoFrame::kStride;
        const uint8_t* before = previous + offset;
        const uint8_t* after = next + offset;
        if (std::memcmp(before, after, MonoFrame::kStride) == 0) continue;

        int first = 0;
        while (before[first] == after[first]) ++first;
        int last = MonoFrame::kStride - 1;
        while (before[last] == after[last]) --last;

        result.x_begin_byte = std::min(result.x_begin_byte, first);
        result.x_end_byte = std::max(result.x_end_byte, last + 1);
        result.y_begin = std::min(result.y_begin, row);
        result.y_end = row + 1;
    }
    if (result.y_end == 0) return {};
    return result;
}

inline void PackEpdWindow(const uint8_t* frame, const EpdWindow& window, uint8_t* dest) {
    const int stride = window.RowBytes();
    for (int row = window.y_begin; row < window.y_end; ++row) {
        std::memcpy(dest, frame + row * MonoFrame::kStride + window.x_begin_byte, stride);
        dest += stride;
    }
}

struct Ssd1677RamWindow {
    uint16_t x_start;
    uint16_t x_end;
    uint16_t y_start;
    uint16_t y_end;
};

// Nonempty window with SSD1677 mode 0x01: X increases within the row and
// Y decreases. A full write and a window write must use the same row mapping.
constexpr Ssd1677RamWindow ToSsd1677RamWindow(const EpdWindow& window) {
    return {
        static_cast<uint16_t>(window.x_begin_byte * 8),
        static_cast<uint16_t>(window.x_end_byte * 8 - 1),
        static_cast<uint16_t>(MonoFrame::kHeight - 1 - window.y_begin),
        static_cast<uint16_t>(MonoFrame::kHeight - window.y_end),
    };
}

}  // namespace kid_app
