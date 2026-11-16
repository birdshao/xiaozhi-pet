#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

namespace content_crc32 {
constexpr std::array<uint32_t, 256> MakeTable() {
    std::array<uint32_t, 256> table{};
    for (uint32_t i = 0; i < table.size(); ++i) {
        uint32_t crc = i;
        for (int bit = 0; bit < 8; ++bit)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xedb88320u : 0u);
        table[i] = crc;
    }
    return table;
}

inline constexpr auto kTable = MakeTable();

// Accepts the finalized CRC of the previous chunk (zero for the first).
inline uint32_t Update(const uint8_t* data, size_t bytes, uint32_t prior = 0) {
    uint32_t crc = ~prior;
    for (size_t i = 0; i < bytes; ++i) crc = kTable[(crc ^ data[i]) & 0xffu] ^ (crc >> 8);
    return ~crc;
}
}  // namespace content_crc32

}  // namespace kid_app
