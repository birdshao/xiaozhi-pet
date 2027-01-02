#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace el057 {

inline constexpr int kWidth = 600;
inline constexpr int kHeight = 448;
inline constexpr size_t kGray16Bytes = static_cast<size_t>(kWidth) * kHeight / 2;   // 134,400 B (2 px/byte, F0=black..F15=white)
inline constexpr size_t kPartialBytes = static_cast<size_t>(kWidth) * kHeight / 4;  // 67,200 B (4 px/byte, P0=white..P3=black)
inline constexpr size_t kBwBytes = static_cast<size_t>(kWidth) * kHeight / 8;       // 33,600 B (8 px/byte, 1=black, 0=white)
inline constexpr size_t kRowPackedBytes = static_cast<size_t>(kWidth) / 2;          // 300 B (2 nibbles/byte)
inline constexpr size_t kRowPartialBytes = static_cast<size_t>(kWidth) / 4;         // 150 B
inline constexpr size_t kRowBwBytes = static_cast<size_t>(kWidth) / 8;              // 75 B

inline constexpr uint8_t kDefaultVcom = 0x23;  // -1.75V per EL057TD1 panel sticker (R82H = -0.05V * 35)
inline constexpr int kDefaultTempSegment = 6;  // T6 (~24-27C indoor room temp, reference calibration point)
inline constexpr uint32_t kExpectedA24Crc32 = 0xd862a1dcU;
inline constexpr size_t kExpectedA24Size = 25031;

enum class LutBank : uint8_t {
    None = 0,
    Factory,     // Original A24 OTP/A24 temperature bank (fast B/W diff)
    BipolarFull, // 6-cycle bipolar zero-DC deep black / spotless white full refresh
    Steps4Gray,  // 8-slot signed-dose 4-gray zero-flicker partial bank (P0..P3)
    FastAnimBw,  // Custom 7+7 zero-DC ultra-fast B/W animation LUT (~151ms BUSY @ 100Hz)
};

enum class PanelImageState : uint8_t {
    Unknown = 0,
    Mono,
    Partial4,
    Gray16,
};

struct Rect {
    int x = 0;
    int y = 0;
    int w = 0;
    int h = 0;

    bool Empty() const { return w <= 0 || h <= 0; }
    Rect Clamped() const {
        int x0 = std::clamp(x, 0, kWidth);
        int y0 = std::clamp(y, 0, kHeight);
        int x1 = std::clamp(x + w, 0, kWidth);
        int y1 = std::clamp(y + h, 0, kHeight);
        return {x0, y0, std::max(0, x1 - x0), std::max(0, y1 - y0)};
    }
    void ExpandToInclude(int px, int py) {
        if (Empty()) {
            x = px;
            y = py;
            w = 1;
            h = 1;
            return;
        }
        int x0 = std::min(x, px);
        int y0 = std::min(y, py);
        int x1 = std::max(x + w, px + 1);
        int y1 = std::max(y + h, py + 1);
        x = x0;
        y = y0;
        w = x1 - x0;
        h = y1 - y0;
    }
    void Merge(const Rect& other) {
        if (other.Empty()) return;
        if (Empty()) {
            *this = other;
            return;
        }
        int x0 = std::min(x, other.x);
        int y0 = std::min(y, other.y);
        int x1 = std::max(x + w, other.x + other.w);
        int y1 = std::max(y + h, other.y + other.h);
        x = x0;
        y = y0;
        w = x1 - x0;
        h = y1 - y0;
    }
};

// Standard IEEE 802.3 CRC32 for panel_a24.bin integrity verification.
inline uint32_t ComputeCrc32(const uint8_t* data, size_t len) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (int b = 0; b < 8; ++b) {
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
        }
    }
    return ~crc;
}

inline bool ValidatePanelA24(const uint8_t* a24, size_t len) {
    return a24 != nullptr && len == kExpectedA24Size && ComputeCrc32(a24, len) == kExpectedA24Crc32;
}

// ============================================================================
// Verified waveform tables & LUT builders from Mr-Pian/EL057TD1_Driver
// ============================================================================

inline constexpr uint8_t kBwBlackLut[260] = {
    1, 0x20, 0, 0, 0, 16, 0, 0, 0, 0, 0, 0, 0,
    6, 0x12, 0, 0, 0, 3,  3, 0, 0, 0, 0, 0, 0,
    1, 0x10, 0, 0, 0, 16, 0, 0, 0, 0, 0, 0, 0,
    1, 0,    0, 0, 0, 1,  0, 0, 0, 0, 0, 0, 0,
};

inline constexpr uint8_t kBwWhiteLut[260] = {
    1, 0x10, 0, 0, 0, 16, 0, 0, 0, 0, 0, 0, 0,
    6, 0x12, 0, 0, 0, 3,  3, 0, 0, 0, 0, 0, 0,
    1, 0x20, 0, 0, 0, 16, 0, 0, 0, 0, 0, 0, 0,
    1, 0,    0, 0, 0, 1,  0, 0, 0, 0, 0, 0, 0,
};

inline constexpr uint8_t kBwVcomLut[220] = {
    1, 0, 0, 16, 0, 0, 0, 0, 0, 0, 0,
    6, 0, 0, 3,  3, 0, 0, 0, 0, 0, 0,
    1, 0, 0, 16, 0, 0, 0, 0, 0, 0, 0,
    1, 0, 0, 1,  0, 0, 0, 0, 0, 0, 0,
};

// Fast animation 7+7 B/W LUT (~151ms BUSY @ 100Hz):
// Action 4 = black (7L + 7H, net DC = 0), Action 5 = white (7H + 7L, net DC = 0), Action 0 = 0V HOLD.
inline constexpr uint8_t kFastAnimBlackLut[260] = {
    1, 0x21, 0, 0, 0, 7, 7, 0, 0, 0, 0, 0, 0,
    1, 0x00, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0,
};

inline constexpr uint8_t kFastAnimWhiteLut[260] = {
    1, 0x12, 0, 0, 0, 7, 7, 0, 0, 0, 0, 0, 0,
    1, 0x00, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0,
};

inline constexpr uint8_t kFastAnimVcomLut[220] = {
    1, 0, 0, 7, 7, 0, 0, 0, 0, 0, 0,
    1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0,
};

// Panel-calibrated T6 nonlinear gray16 timing for F1..F14 (erase H, display leading L, display final H).
inline constexpr uint8_t kGray16Timing[14][3] = {
    {2, 1, 11}, {3, 2, 10}, {4, 2, 9}, {5, 3, 8}, {6, 4, 7},
    {7, 4, 6},  {7, 5, 5},  {8, 5, 5}, {8, 5, 4}, {8, 2, 4},
    {8, 5, 3},  {8, 2, 3},  {8, 4, 2}, {9, 5, 1},
};

inline constexpr unsigned kGray16TargetSlots = 7;
inline constexpr unsigned kGray16HoldReg = 0x21;
inline constexpr unsigned kFullHold = 16;
inline constexpr unsigned kFullVcom = 17;

// Signed scan doses for the 8 permanent 4-gray partial slots.
// Positive drives toward black (H), negative drives toward white (L), 0 holds.
// P0=0(white), P1=+3(light gray), P2=+5(dark gray), P3=+8(black).
inline constexpr int8_t kStepScans[8] = {0, 2, 3, 5, 8, -8, -3, -5};
inline constexpr unsigned kStepPasses = 2;

inline constexpr uint8_t Gray16Action(unsigned level, unsigned pass) {
    return (level / kGray16TargetSlots != pass) ? 0u : static_cast<uint8_t>(1u + (level % kGray16TargetSlots));
}

// UC8159C R10 KPixel action-code -> LUT register mapping with R50=0x77 (DDX=1).
inline constexpr uint8_t SourceRegForAction(uint8_t action) {
    constexpr uint8_t kMap[8] = {0x21, 0x23, 0x24, 0x22, 0x25, 0x26, 0x27, 0x28};
    return kMap[action & 7u];
}

inline constexpr uint8_t Gray16PackActions(uint8_t packed_two_px, unsigned pass) {
    return static_cast<uint8_t>(
        (Gray16Action(packed_two_px >> 4, pass) << 4) | Gray16Action(packed_two_px & 0x0Fu, pass));
}

inline uint8_t Gray16ToPartial4(uint8_t f) {
    return f <= 2 ? 3u : (f <= 7 ? 2u : (f <= 11 ? 1u : 0u));
}

// Map 8-bit luminance (0=black .. 255=white) to 16-level hardware gray (F0=black .. F15=white).
inline uint8_t Lum8ToGray16(uint8_t lum) {
    return static_cast<uint8_t>((static_cast<unsigned>(lum) * 15u + 127u) / 255u);
}

// Map 8-bit luminance (0=black .. 255=white) to 4-level partial dose (P0=white .. P3=black).
inline uint8_t Lum8ToPartial4(uint8_t lum) {
    if (lum < 64) return 3u;   // P3 black
    if (lum < 136) return 2u;  // P2 dark gray
    if (lum < 208) return 1u;  // P1 light gray
    return 0u;                 // P0 white
}

inline uint8_t Partial4ToLum8(uint8_t p) {
    static constexpr uint8_t kLut[4] = {255, 178, 96, 0};
    return kLut[p & 3u];
}

inline unsigned FullSegmentFromEighthsC(const uint8_t* a24, int eighths_c) {
    unsigned t = 0;
    while (t < 9 && eighths_c >= 4 * static_cast<int>(a24[25002 + t])) {
        ++t;
    }
    return t;
}

inline unsigned FullFactoryScans(const uint8_t* a24, unsigned seg) {
    if (seg > 9) seg = 9;
    return a24[(seg * 8u + 4u) * 260u + 5u];
}

inline unsigned FullScale(unsigned scans, unsigned n) {
    return (scans * n + 7u) / 14u;
}

inline void BuildScaledBipolarLut(uint8_t* dst, const uint8_t* base, unsigned width, unsigned n) {
    std::memcpy(dst, base, width * 20u);
    unsigned p = width - 8u;
    dst[p] = dst[2u * width + p] = static_cast<uint8_t>(FullScale(16u, n));
    dst[width + p] = dst[width + p + 1u] = static_cast<uint8_t>(FullScale(3u, n));
}

inline void BuildGray16Lut(unsigned n, unsigned level, uint8_t* table) {
    const unsigned width = (level == kFullVcom) ? 11u : 13u;
    const unsigned count = width - 8u;
    const unsigned stage = FullScale(16u, n);
    const unsigned blocks = (stage + 7u) / 8u;
    unsigned erase_h = 0, leading_l = 0, final_h = 0;
    if (level > 0 && level < 15) {
        const uint8_t* timing = kGray16Timing[level - 1];
        erase_h = n - FullScale(14u - timing[0], n);
        leading_l = FullScale(timing[1], n);
        final_h = FullScale(timing[2], n);
        if (final_h > n - erase_h) final_h = n - erase_h;
    }

    std::memset(table, 0, 20u * width);
    for (unsigned scan = 0; scan < stage; ++scan) {
        unsigned e = 0, d = 0;
        if (level == 0 || level == 15) {
            e = (level == 0) ? 2u : 1u;
            d = (level == 0) ? 1u : 2u;
        } else if (level < 15) {
            const unsigned pad = stage - n;
            if (scan >= pad) e = (scan < pad + erase_h) ? 1u : 2u;
            if (scan < n) {
                const unsigned first_h_end = leading_l + n - erase_h - final_h;
                d = ((scan >= leading_l && scan < first_h_end) || scan >= n - final_h) ? 1u : 2u;
            }
        }
        const unsigned p = scan % 8u;
        uint8_t* erase = table + (scan / 8u) * width;
        uint8_t* display = erase + (blocks + 1u) * width;
        erase[0] = display[0] = 1u;
        erase[count + p] = display[count + p] = 1u;
        if (level < 16) {
            unsigned shift = (p % 2u == 0) ? 4u : 0u;
            erase[1u + p / 2u] |= static_cast<uint8_t>(e << shift);
            display[1u + p / 2u] |= static_cast<uint8_t>(d << shift);
        }
    }
    uint8_t* activation = table + blocks * width;
    activation[0] = 6u;
    if (level < 16) activation[1] = 0x12u;
    activation[count] = activation[count + 1u] = static_cast<uint8_t>(FullScale(3u, n));
    uint8_t* zero = table + (2u * blocks + 1u) * width;
    zero[0] = zero[count] = 1u;
}

inline void BuildStepLut(unsigned width, unsigned code, uint8_t* table) {
    int scans = kStepScans[code & 7u];
    unsigned active = static_cast<unsigned>(scans < 0 ? -scans : scans);
    unsigned elapsed = 0;
    std::memset(table, 0, width * 20u);
    table[0] = 1u;
    for (unsigned phase = 0; phase < 8u; ++phase) {
        unsigned duration = (phase == 0u) ? 2u : 1u;
        table[width - 8u + phase] = static_cast<uint8_t>(duration);
        if (width == 13u && elapsed < active) {
            table[1u + phase / 2u] |= static_cast<uint8_t>((scans < 0 ? 2u : 1u) << (phase % 2u ? 0u : 4u));
        }
        elapsed += duration;
    }
}

inline uint8_t StepRouteCode(unsigned from_p, unsigned to_p, unsigned pass) {
    static constexpr uint8_t kRoute[4][4][kStepPasses] = {
        {{0, 0}, {2, 0}, {3, 0}, {4, 0}},  // P0 white
        {{6, 0}, {0, 0}, {6, 3}, {6, 4}},  // P1 light gray
        {{7, 0}, {7, 2}, {0, 0}, {7, 4}},  // P2 dark gray
        {{5, 0}, {5, 2}, {5, 3}, {0, 0}},  // P3 black
    };
    return kRoute[from_p & 3u][to_p & 3u][pass & 1u];
}

// Compute net signed DC scan balance of a 20-state 13-byte source LUT (+1 per H scan, -1 per L scan).
inline int ComputeSourceLutNetDcScans(const uint8_t* lut260) {
    int net = 0;
    for (int st = 0; st < 20; ++st) {
        const uint8_t* row = lut260 + st * 13;
        int rep = row[0];
        if (rep == 0) continue;
        int st_net = 0;
        for (int ph = 0; ph < 8; ++ph) {
            uint8_t pol = (row[1 + ph / 2] >> ((ph % 2 == 0) ? 4 : 0)) & 0x03u;
            int dur = row[5 + ph];
            if (pol == 1u) st_net += dur;       // H (drive toward black)
            else if (pol == 2u) st_net -= dur;  // L (drive toward white)
        }
        net += rep * st_net;
    }
    return net;
}

// 2-bit packed pixel helpers (MSB first: pixel 0 in bits 7..6, pixel 3 in bits 1..0).
inline uint8_t GetPacked2(const uint8_t* row, int x) {
    return static_cast<uint8_t>((row[x >> 2] >> (6 - 2 * (x & 3))) & 0x03u);
}

inline void SetPacked2(uint8_t* row, int x, uint8_t level) {
    unsigned shift = static_cast<unsigned>(6 - 2 * (x & 3));
    row[x >> 2] = static_cast<uint8_t>((row[x >> 2] & ~(3u << shift)) | ((level & 3u) << shift));
}

// 4-bit packed gray16 helpers (high nibble = even x, low nibble = odd x).
inline uint8_t GetPacked4(const uint8_t* row, int x) {
    uint8_t b = row[x >> 1];
    return (x & 1) ? static_cast<uint8_t>(b & 0x0Fu) : static_cast<uint8_t>(b >> 4);
}

inline void SetPacked4(uint8_t* row, int x, uint8_t val) {
    uint8_t& dst = row[x >> 1];
    if ((x & 1) == 0) {
        dst = static_cast<uint8_t>((dst & 0x0Fu) | ((val & 0x0Fu) << 4));
    } else {
        dst = static_cast<uint8_t>((dst & 0xF0u) | (val & 0x0Fu));
    }
}

// Nominal dose in scans for each 4-gray level P0..P3.
inline constexpr int NominalDoseForPartial4(uint8_t p) {
    constexpr int kDose[4] = {0, 3, 5, 8};
    return kDose[p & 3u];
}

// ============================================================================
// Book Rapid-Flip Debounce Governor (host unit-testable)
// ============================================================================
// Normal single page flip -> DirectGray16 (no double flash!).
// Rapid consecutive flip (< kRapidWindowMs or while busy) -> FastGray4 (~0.45s),
// and schedules a settle refine to Gray16 after kSettleMs (2.0s) of inactivity.
class BookFlipGovernor {
public:
    static constexpr int64_t kRapidWindowMs = 2800;
    static constexpr int64_t kSettleMs = 2000;

    enum class Mode : uint8_t {
        DirectGray16,
        FastGray4,
    };

    Mode OnBookFrameRequested(int64_t now_ms, bool panel_busy) {
        bool rapid = panel_busy || (last_flip_ms_ >= 0 && (now_ms - last_flip_ms_) < kRapidWindowMs);
        last_flip_ms_ = now_ms;
        if (rapid) {
            pending_refine_ = true;
            refine_due_ms_ = now_ms + kSettleMs;
            return Mode::FastGray4;
        }
        pending_refine_ = false;
        refine_due_ms_ = 0;
        return Mode::DirectGray16;
    }

    bool ShouldRefineNow(int64_t now_ms) const {
        return pending_refine_ && now_ms >= refine_due_ms_;
    }

    void MarkRefined() {
        pending_refine_ = false;
        refine_due_ms_ = 0;
    }

    void Reset() {
        last_flip_ms_ = -1;
        pending_refine_ = false;
        refine_due_ms_ = 0;
    }

    bool HasPendingRefine() const { return pending_refine_; }
    int64_t RefineDueMs() const { return refine_due_ms_; }

private:
    int64_t last_flip_ms_ = -1;
    bool pending_refine_ = false;
    int64_t refine_due_ms_ = 0;
};

}  // namespace el057
