#pragma once

#include <array>
#include <cstdint>

#include "kid_app/scene_model.h"

namespace kid_app {

enum class EpdMatrixWork { PowerOnly, NoChange, ScanOnly, Update };
enum class EpdMatrixPattern {
    Pair, FourState, CornerTL, CornerTR, CornerBL, CornerBR,
    Unaligned, Checkerboard, ThinLines, FourCorners
};

inline constexpr size_t kSsd1677LutBytes = 105;
inline constexpr uint8_t kSsd1677ShortFrameRate = 8;
// Round 2 hardware-validated candidate (2026-12-01 Case 19: 85.71% dynamic pair
// contrast vs 68.18% Round 1 baseline, 97.32% static contrast retention, 79.7 ms
// median window refresh within the 100 ms budget at 27.5-28.0 C; 32-frame budget
// maintains >=95.5% static retention before a full cleanup refresh).
inline constexpr uint8_t kSsd1677RecommendedDriveScans = 14;
inline constexpr uint8_t kSsd1677RecommendedHoldScans = 2;
inline constexpr uint8_t kSsd1677RecommendedBlackBoostScans = 2;
inline constexpr uint8_t kSsd1677RecommendedWindowRefreshBudget = 32;

struct EpdMatrixCase {
    int id;
    EpdMatrixWork work;
    EpdMatrixPattern pattern;
    uint8_t drive_scans;
    uint8_t compensation_scans;
    int period_ms;
    int burst;
    bool redraw;
    uint8_t preclear_scans = 0;
    uint8_t black_boost_scans = 0;
};

constexpr int EpdMatrixCaseBurstCount(int case_id) {
    switch (case_id) {
        case 17: return 8;  // 64 cumulative frames (8 x 8).
        case 21: return 2;  // 16 cumulative frames (2 x 8) with 2 s final post-OFF window.
        case 22: return 4;  // 32 cumulative frames (4 x 8) with 2 s final post-OFF window.
        case 23: return 6;  // 48 cumulative frames (6 x 8) with 2 s final post-OFF window.
        default: return 1;
    }
}

inline constexpr std::array<uint8_t, kSsd1677LutBytes> BuildPetShortWaveformLut(
    uint8_t drive_frames, uint8_t compensation_scans, bool hold_black,
    uint8_t preclear_scans = 0, uint8_t black_boost_scans = 0) {
    // SSD1677 rev 1.0 §§6.6–6.7:
    // LUT0 (0..9)=00 static black, LUT1 (10..19)=01 B->W,
    // LUT2 (20..29)=10 W->B, LUT3 (30..39)=11 static white.
    // Phase levels: 0=VSS, 1=VSH1, 2=VSL.
    constexpr uint8_t kVss = 0;
    constexpr uint8_t kVsh1 = 1;
    constexpr uint8_t kVsl = 2;
    std::array<uint8_t, kSsd1677LutBytes> lut{};
    size_t phase_index = 0;
    auto append_phase = [&](uint8_t frames, uint8_t v00, uint8_t v01,
                            uint8_t v10, uint8_t v11) {
        if (frames == 0) return;
        const size_t group = phase_index / 4;
        const unsigned shift = 6u - 2u * static_cast<unsigned>(phase_index % 4);
        lut[0 + group] |= static_cast<uint8_t>(v00 << shift);
        lut[10 + group] |= static_cast<uint8_t>(v01 << shift);
        lut[20 + group] |= static_cast<uint8_t>(v10 << shift);
        lut[30 + group] |= static_cast<uint8_t>(v11 << shift);
        lut[50 + group * 5 + (phase_index % 4)] = frames;
        ++phase_index;
    };
    if (preclear_scans) {
        // Two-stage LUT group: Group 0 applies a short VSL pre-clear on W->B (10)
        // before Group 1 runs reciprocal drive, black hold/boost and neutral.
        lut[20] = static_cast<uint8_t>(kVsl << 6);
        lut[50] = preclear_scans;
        phase_index = 4;
    }
    append_phase(drive_frames, kVss, kVsl, kVsh1, kVss);
    const uint8_t hold_level = hold_black ? kVsh1 : kVsl;
    const uint8_t white_hold = hold_black ? kVss : kVsl;
    const uint8_t shared = compensation_scans < black_boost_scans
                               ? compensation_scans
                               : black_boost_scans;
    append_phase(shared, hold_level, kVss, kVsh1, white_hold);
    if (compensation_scans > shared) {
        append_phase(static_cast<uint8_t>(compensation_scans - shared),
                     hold_level, kVss, kVss, white_hold);
    }
    if (black_boost_scans > shared) {
        append_phase(static_cast<uint8_t>(black_boost_scans - shared),
                     kVss, kVss, kVsh1, kVss);
    }
    append_phase(1, kVss, kVss, kVss, kVss);
    for (size_t i = 100; i < kSsd1677LutBytes; ++i) {
        lut[i] = static_cast<uint8_t>((kSsd1677ShortFrameRate << 4) | kSsd1677ShortFrameRate);
    }
    return lut;
}

inline constexpr unsigned CountSsd1677LutScans(
    const std::array<uint8_t, kSsd1677LutBytes>& lut) {
    unsigned total = 0;
    for (size_t group = 0; group < 10; ++group) {
        const size_t base = 50 + group * 5;
        const unsigned group_scans = static_cast<unsigned>(lut[base]) + lut[base + 1] +
                                     lut[base + 2] + lut[base + 3];
        if (group_scans) total += group_scans * (static_cast<unsigned>(lut[base + 4]) + 1u);
    }
    return total;
}

inline constexpr std::array<EpdMatrixCase, 39> kEpdMatrixCases{{
    {1, EpdMatrixWork::PowerOnly, EpdMatrixPattern::Pair, 12, 0, 100, 1, true, 0, 0},
    {2, EpdMatrixWork::NoChange, EpdMatrixPattern::Pair, 12, 0, 100, 1, true, 0, 0},
    {3, EpdMatrixWork::ScanOnly, EpdMatrixPattern::FourState, 12, 0, 100, 1, true, 0, 0},
    {4, EpdMatrixWork::ScanOnly, EpdMatrixPattern::FourState, 12, 2, 100, 1, true, 0, 0},
    {5, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 0, 100, 1, true, 0, 0},
    {6, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 1, 100, 1, true, 0, 0},
    {7, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 2, 100, 1, true, 0, 0},
    {8, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 1, true, 0, 0},
    {9, EpdMatrixWork::Update, EpdMatrixPattern::CornerTL, 12, 2, 100, 1, true, 0, 0},
    {10, EpdMatrixWork::Update, EpdMatrixPattern::CornerTR, 12, 2, 100, 1, true, 0, 0},
    {11, EpdMatrixWork::Update, EpdMatrixPattern::CornerBL, 12, 2, 100, 1, true, 0, 0},
    {12, EpdMatrixWork::Update, EpdMatrixPattern::CornerBR, 12, 2, 100, 1, true, 0, 0},
    {13, EpdMatrixWork::Update, EpdMatrixPattern::Unaligned, 12, 2, 100, 1, true, 0, 0},
    {14, EpdMatrixWork::Update, EpdMatrixPattern::Checkerboard, 12, 2, 100, 1, true, 0, 0},
    {15, EpdMatrixWork::Update, EpdMatrixPattern::ThinLines, 12, 2, 100, 1, true, 0, 0},
    {16, EpdMatrixWork::Update, EpdMatrixPattern::FourCorners, 12, 2, 250, 1, true, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 1, true, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 2, false, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 3, false, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 4, false, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 5, false, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 6, false, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 7, false, 0, 0},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 8, false, 0, 0},
    // Round 2 dynamic-blackness candidates within the 100 ms small-window budget:
    // 18: extend W->B VSH1 through the 2-scan static-black hold (14 write-black scans, 15 total).
    // 19: 14 main drive scans + 2-scan hold/boost (16 write-black scans, 17 total).
    // 20: two-group 2-scan VSL pre-clear + 12 main drive + 2-scan hold/boost (17 total).
    {18, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 2, 100, 1, true, 0, 2},
    {19, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 14, 2, 100, 1, true, 0, 2},
    {20, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 2, 100, 1, true, 2, 2},
    // Round 2 steady-state accumulation endpoints (16 / 32 / 48 frames) with 2 s final post-OFF:
    {21, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 1, true, 0, 0},
    {21, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 2, false, 0, 0},
    {22, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 1, true, 0, 0},
    {22, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 2, false, 0, 0},
    {22, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 3, false, 0, 0},
    {22, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 4, false, 0, 0},
    {23, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 1, true, 0, 0},
    {23, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 2, false, 0, 0},
    {23, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 3, false, 0, 0},
    {23, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 4, false, 0, 0},
    {23, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 5, false, 0, 0},
    {23, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 6, false, 0, 0},
}};

namespace epd_matrix_pattern {

inline void Pair(MonoFrame& frame, int x, int y, bool alternate) {
    for (int row = y; row < y + 24; ++row) {
        frame.PaintSpan(x, x + 31, row, 0xFF, !alternate);
        frame.PaintSpan(x + 64, x + 95, row, 0xFF, alternate);
    }
}

}  // namespace epd_matrix_pattern

inline void SetEpdMatrixPattern(MonoFrame& frame, EpdMatrixPattern pattern, bool alternate) {
    using namespace epd_matrix_pattern;
    switch (pattern) {
        case EpdMatrixPattern::Pair:
            Pair(frame, 352, 232, alternate);
            return;
        case EpdMatrixPattern::CornerTL:
            Pair(frame, 0, 0, alternate);
            return;
        case EpdMatrixPattern::CornerTR:
            Pair(frame, 704, 0, alternate);
            return;
        case EpdMatrixPattern::CornerBL:
            Pair(frame, 0, 456, alternate);
            return;
        case EpdMatrixPattern::CornerBR:
            Pair(frame, 704, 456, alternate);
            return;
        case EpdMatrixPattern::FourCorners:
            Pair(frame, 0, 0, alternate);
            Pair(frame, 704, 0, alternate);
            Pair(frame, 0, 456, alternate);
            Pair(frame, 704, 456, alternate);
            return;
        case EpdMatrixPattern::FourState: {
            // Raw bits 0011 -> 1010 yield transitions 01, 00, 11, 10.
            const bool ink[] = {!alternate, true, false, alternate};
            for (int y = 232; y < 256; ++y)
                for (int cell = 0; cell < 4; ++cell)
                    frame.PaintSpan(352 + cell * 24, 375 + cell * 24, y, 0xFF, ink[cell]);
            return;
        }
        case EpdMatrixPattern::Unaligned:
            for (int y = 232; y < 256; ++y) {
                frame.PaintSpan(352, 447, y, 0xFF, false);
                frame.PaintSpan(352, 358, y, 0xFF, true);
                frame.PaintSpan(440, 447, y, 0xFF, true);
                frame.PaintSpan(359, 381, y, 0xFF, !alternate);
                frame.PaintSpan(417, 439, y, 0xFF, alternate);
            }
            return;
        case EpdMatrixPattern::Checkerboard:
            for (int y = 232; y < 256; ++y)
                for (int x = 352; x < 448; ++x)
                    frame.SetPixel(x, y, (((x - 352) / 4 + (y - 232) / 4) % 2 == 0) != alternate);
            return;
        case EpdMatrixPattern::ThinLines:
            for (int y = 232; y < 256; ++y)
                for (int x = 352; x < 448; ++x)
                    frame.SetPixel(x, y, ((x - 352) % 2 == 0) != alternate);
            return;
    }
}

}  // namespace kid_app
