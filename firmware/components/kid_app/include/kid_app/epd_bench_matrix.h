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

struct EpdMatrixCase {
    int id;
    EpdMatrixWork work;
    EpdMatrixPattern pattern;
    uint8_t drive_scans;
    uint8_t compensation_scans;
    int period_ms;
    int burst;
    bool redraw;
};

inline constexpr std::array<EpdMatrixCase, 24> kEpdMatrixCases{{
    {1, EpdMatrixWork::PowerOnly, EpdMatrixPattern::Pair, 12, 0, 100, 1, true},
    {2, EpdMatrixWork::NoChange, EpdMatrixPattern::Pair, 12, 0, 100, 1, true},
    {3, EpdMatrixWork::ScanOnly, EpdMatrixPattern::FourState, 12, 0, 100, 1, true},
    {4, EpdMatrixWork::ScanOnly, EpdMatrixPattern::FourState, 12, 2, 100, 1, true},
    {5, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 0, 100, 1, true},
    {6, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 1, 100, 1, true},
    {7, EpdMatrixWork::Update, EpdMatrixPattern::Pair, 12, 2, 100, 1, true},
    {8, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 1, true},
    {9, EpdMatrixWork::Update, EpdMatrixPattern::CornerTL, 12, 2, 100, 1, true},
    {10, EpdMatrixWork::Update, EpdMatrixPattern::CornerTR, 12, 2, 100, 1, true},
    {11, EpdMatrixWork::Update, EpdMatrixPattern::CornerBL, 12, 2, 100, 1, true},
    {12, EpdMatrixWork::Update, EpdMatrixPattern::CornerBR, 12, 2, 100, 1, true},
    {13, EpdMatrixWork::Update, EpdMatrixPattern::Unaligned, 12, 2, 100, 1, true},
    {14, EpdMatrixWork::Update, EpdMatrixPattern::Checkerboard, 12, 2, 100, 1, true},
    {15, EpdMatrixWork::Update, EpdMatrixPattern::ThinLines, 12, 2, 100, 1, true},
    {16, EpdMatrixWork::Update, EpdMatrixPattern::FourCorners, 12, 2, 250, 1, true},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 1, true},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 2, false},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 3, false},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 4, false},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 5, false},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 6, false},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 7, false},
    {17, EpdMatrixWork::Update, EpdMatrixPattern::FourState, 12, 2, 100, 8, false},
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
