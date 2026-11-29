#include "kid_app/epd_bench_matrix.h"
#include "kid_app/epd_window.h"

#include <array>
#include <cassert>
#include <cstdint>
#include <iostream>
#include <vector>

using namespace kid_app;

namespace {

struct PatternWindow {
    EpdMatrixPattern pattern;
    int left;
    int right;
    int top;
    int bottom;
};

constexpr PatternWindow kPatterns[] = {
    {EpdMatrixPattern::Pair, 44, 56, 232, 256},
    {EpdMatrixPattern::FourState, 44, 56, 232, 256},
    {EpdMatrixPattern::CornerTL, 0, 12, 0, 24},
    {EpdMatrixPattern::CornerTR, 88, 100, 0, 24},
    {EpdMatrixPattern::CornerBL, 0, 12, 456, 480},
    {EpdMatrixPattern::CornerBR, 88, 100, 456, 480},
    {EpdMatrixPattern::Unaligned, 44, 55, 232, 256},
    {EpdMatrixPattern::Checkerboard, 44, 56, 232, 256},
    {EpdMatrixPattern::ThinLines, 44, 56, 232, 256},
    {EpdMatrixPattern::FourCorners, 0, 100, 0, 480},
};

void CheckTransfer(const MonoFrame& before, const MonoFrame& after, const EpdWindow& window) {
    std::vector<uint8_t> packed(window.PayloadBytes() + 2, 0x5A);
    PackEpdWindow(after.Data().data(), window, packed.data() + 1);
    assert(packed.front() == 0x5A && packed.back() == 0x5A);
    auto ram = before.Data();
    const auto address = ToSsd1677RamWindow(window);
    int x = address.x_start;
    int y = address.y_start;
    for (size_t i = 1; i + 1 < packed.size(); ++i) {
        assert(y >= address.y_end);
        const int row = MonoFrame::kHeight - 1 - y;
        ram[row * MonoFrame::kStride + x / 8] = packed[i];
        x += 8;
        if (x > address.x_end) {
            x = address.x_start;
            --y;
        }
    }
    assert(ram == after.Data());
    assert(x == address.x_start && y == address.y_end - 1);
}

void CheckPattern(const PatternWindow& expected) {
    MonoFrame frame;
    frame.Clear();
    for (int y = 0; y < MonoFrame::kHeight; ++y)
        frame.PaintSpan(0, 799, y, static_cast<uint8_t>(y * 53), true);
    SetEpdMatrixPattern(frame, EpdMatrixPattern::Pair, false);
    SetEpdMatrixPattern(frame, expected.pattern, false);
    const MonoFrame before = frame;
    SetEpdMatrixPattern(frame, expected.pattern, true);
    const MonoFrame after = frame;
    const auto window = ChangedEpdWindow(before.Data().data(), after.Data().data());
    assert(window.x_begin_byte == expected.left && window.x_end_byte == expected.right);
    assert(window.y_begin == expected.top && window.y_end == expected.bottom);
    CheckTransfer(before, after, window);
    SetEpdMatrixPattern(frame, expected.pattern, true);
    assert(frame.Data() == after.Data());  // Repeating the same state is a no-op.
    SetEpdMatrixPattern(frame, expected.pattern, false);
    assert(frame.Data() == before.Data());
    CheckTransfer(after, before, window);
}

void CheckFourStates() {
    MonoFrame before;
    before.Clear();
    SetEpdMatrixPattern(before, EpdMatrixPattern::FourState, false);
    MonoFrame after = before;
    SetEpdMatrixPattern(after, EpdMatrixPattern::FourState, true);
    unsigned transitions[4] = {};
    for (int y = 232; y < 256; ++y) {
        for (int x = 352; x < 448; ++x) {
            const int old_bit = !before.IsBlack(x, y);
            const int new_bit = !after.IsBlack(x, y);
            ++transitions[old_bit * 2 + new_bit];
        }
    }
    for (unsigned count : transitions) assert(count == 24 * 24);
    assert(after.IsBlack(376, 244) && !after.IsBlack(400, 244));
}

void CheckUnalignedGuards() {
    MonoFrame frame;
    frame.Clear();
    for (bool alternate : {false, true, false}) {
        SetEpdMatrixPattern(frame, EpdMatrixPattern::Unaligned, alternate);
        for (int y = 232; y < 256; ++y) {
            for (int x = 352; x <= 358; ++x) assert(frame.IsBlack(x, y));
            for (int x = 440; x <= 447; ++x) assert(frame.IsBlack(x, y));
            for (int x = 382; x <= 416; ++x) assert(!frame.IsBlack(x, y));
        }
    }
}

void CheckDescriptors() {
    static_assert(kEpdMatrixCases.size() == 24);
    for (size_t i = 0; i < kEpdMatrixCases.size(); ++i) {
        const auto& test = kEpdMatrixCases[i];
        assert(test.id == static_cast<int>(i < 17 ? i + 1 : 17));
        assert(test.drive_scans == 12);
        assert(test.compensation_scans <= 2);
        assert(test.period_ms == (test.id == 16 ? 250 : 100));
        assert(test.redraw == (i < 17));
        assert(test.burst == (i < 17 ? 1 : static_cast<int>(i - 15)));
        if (test.id >= 5) assert(test.work == EpdMatrixWork::Update);
    }
    assert(kEpdMatrixCases[0].work == EpdMatrixWork::PowerOnly);
    assert(kEpdMatrixCases[1].work == EpdMatrixWork::NoChange);
    assert(kEpdMatrixCases[2].work == EpdMatrixWork::ScanOnly);
    assert(kEpdMatrixCases[3].work == EpdMatrixWork::ScanOnly);
}

}  // namespace

int main() {
    CheckDescriptors();
    CheckFourStates();
    CheckUnalignedGuards();
    for (const auto& pattern : kPatterns) CheckPattern(pattern);
    std::cout << "PASS: matrix descriptors, four RAM states, guarded patterns, boundaries and packed transfers\n";
}
