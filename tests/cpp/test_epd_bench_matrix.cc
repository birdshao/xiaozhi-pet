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

void CheckShortWaveformLut() {
    static_assert(CountSsd1677LutScans(BuildPetShortWaveformLut(12, 0, true)) == 13);
    static_assert(CountSsd1677LutScans(BuildPetShortWaveformLut(12, 2, true)) == 15);
    static_assert(CountSsd1677LutScans(BuildPetShortWaveformLut(12, 2, true, 0, 2)) == 15);
    static_assert(CountSsd1677LutScans(BuildPetShortWaveformLut(14, 2, true, 0, 2)) == 17);
    static_assert(CountSsd1677LutScans(BuildPetShortWaveformLut(16, 0, true)) == 17);
    static_assert(CountSsd1677LutScans(BuildPetShortWaveformLut(12, 2, true, 2, 2)) == 17);

    // Legacy 2026-11-19 LUTs stay byte-for-byte identical.
    const auto plain = BuildPetShortWaveformLut(12, 0, true);
    assert(plain[0] == 0x00 && plain[10] == 0x80 && plain[20] == 0x40 && plain[30] == 0x00);
    assert(plain[50] == 12 && plain[51] == 1 && plain[52] == 0);
    for (size_t i = 100; i < kSsd1677LutBytes; ++i) assert(plain[i] == 0x88);

    const auto hold2 = BuildPetShortWaveformLut(12, 2, true);
    assert(hold2[0] == 0x10 && hold2[10] == 0x80 && hold2[20] == 0x40 && hold2[30] == 0x00);
    assert(hold2[50] == 12 && hold2[51] == 2 && hold2[52] == 1 && hold2[53] == 0);

    const auto old_balance = BuildPetShortWaveformLut(12, 2, false);
    assert(old_balance[0] == 0x20 && old_balance[30] == 0x20);
    assert(old_balance[50] == 12 && old_balance[51] == 2 && old_balance[52] == 1);

    // Case 18: W->B (10) continues VSH1 during the 2-scan static-black hold.
    const auto boost_shared = BuildPetShortWaveformLut(12, 2, true, 0, 2);
    assert(boost_shared[0] == 0x10 && boost_shared[10] == 0x80 && boost_shared[20] == 0x50);
    assert(boost_shared[50] == 12 && boost_shared[51] == 2 && boost_shared[52] == 1);

    // Case 19: 14 main scans + 2 shared hold/boost scans = 16 VSH1 scans on W->B.
    const auto drive14 = BuildPetShortWaveformLut(14, 2, true, 0, 2);
    assert(drive14[0] == 0x10 && drive14[10] == 0x80 && drive14[20] == 0x50);
    assert(drive14[50] == 14 && drive14[51] == 2 && drive14[52] == 1);

    // Case 20: two-stage LUT group (Group 0 VSL pre-clear on W->B, Group 1 drive + hold/boost + neutral).
    const auto two_stage = BuildPetShortWaveformLut(12, 2, true, 2, 2);
    assert(two_stage[0] == 0x00 && two_stage[10] == 0x00 && two_stage[20] == 0x80 && two_stage[30] == 0x00);
    assert(two_stage[50] == 2 && two_stage[51] == 0 && two_stage[52] == 0 && two_stage[53] == 0);
    assert(two_stage[1] == 0x10 && two_stage[11] == 0x80 && two_stage[21] == 0x50 && two_stage[31] == 0x00);
    assert(two_stage[55] == 12 && two_stage[56] == 2 && two_stage[57] == 1 && two_stage[58] == 0);

    // Round 2 hardware-validated Case 19 recommended constants.
    const auto recommended = BuildPetShortWaveformLut(
        kSsd1677RecommendedDriveScans, kSsd1677RecommendedHoldScans, true, 0,
        kSsd1677RecommendedBlackBoostScans);
    assert(recommended == BuildPetShortWaveformLut(14, 2, true, 0, 2));
    assert(CountSsd1677LutScans(recommended) == 17);
    static_assert(kSsd1677RecommendedWindowRefreshBudget == 32);
}

void CheckDescriptors() {
    static_assert(kEpdMatrixCases.size() == 39);
    static_assert(EpdMatrixCaseBurstCount(7) == 1);
    static_assert(EpdMatrixCaseBurstCount(17) == 8);
    static_assert(EpdMatrixCaseBurstCount(21) == 2);
    static_assert(EpdMatrixCaseBurstCount(22) == 4);
    static_assert(EpdMatrixCaseBurstCount(23) == 6);

    for (size_t i = 0; i < 24; ++i) {
        const auto& test = kEpdMatrixCases[i];
        assert(test.id == static_cast<int>(i < 17 ? i + 1 : 17));
        assert(test.drive_scans == 12);
        assert(test.compensation_scans <= 2);
        assert(test.preclear_scans == 0 && test.black_boost_scans == 0);
        assert(test.period_ms == (test.id == 16 ? 250 : 100));
        assert(test.redraw == (i < 17));
        assert(test.burst == (i < 17 ? 1 : static_cast<int>(i - 15)));
        if (test.id >= 5) assert(test.work == EpdMatrixWork::Update);
    }
    assert(kEpdMatrixCases[0].work == EpdMatrixWork::PowerOnly);
    assert(kEpdMatrixCases[1].work == EpdMatrixWork::NoChange);
    assert(kEpdMatrixCases[2].work == EpdMatrixWork::ScanOnly);
    assert(kEpdMatrixCases[3].work == EpdMatrixWork::ScanOnly);

    // Round 2 dynamic-blackness candidates (Cases 18..20).
    for (size_t i = 24; i < 27; ++i) {
        const auto& test = kEpdMatrixCases[i];
        assert(test.id == static_cast<int>(i - 6));
        assert(test.work == EpdMatrixWork::Update && test.pattern == EpdMatrixPattern::Pair);
        assert(test.period_ms == 100 && test.burst == 1 && test.redraw);
        assert(test.compensation_scans == 2 && test.black_boost_scans == 2);
        const auto lut = BuildPetShortWaveformLut(
            test.drive_scans, test.compensation_scans, true,
            test.preclear_scans, test.black_boost_scans);
        assert(CountSsd1677LutScans(lut) <= 17);
    }
    assert(kEpdMatrixCases[24].drive_scans == 12 && kEpdMatrixCases[24].preclear_scans == 0);
    assert(kEpdMatrixCases[25].drive_scans == 14 && kEpdMatrixCases[25].preclear_scans == 0);
    assert(kEpdMatrixCases[26].drive_scans == 12 && kEpdMatrixCases[26].preclear_scans == 2);

    // Round 2 steady-state accumulation endpoints: 21 (2x8=16), 22 (4x8=32), 23 (6x8=48).
    size_t cursor = 27;
    for (int case_id : {21, 22, 23}) {
        const int bursts = EpdMatrixCaseBurstCount(case_id);
        for (int burst = 1; burst <= bursts; ++burst, ++cursor) {
            const auto& test = kEpdMatrixCases[cursor];
            assert(test.id == case_id && test.burst == burst);
            assert(test.redraw == (burst == 1));
            assert(test.work == EpdMatrixWork::Update);
            assert(test.pattern == EpdMatrixPattern::FourState);
            assert(test.drive_scans == 12 && test.compensation_scans == 2);
            assert(test.preclear_scans == 0 && test.black_boost_scans == 0);
            assert(test.period_ms == 100);
        }
    }
    assert(cursor == kEpdMatrixCases.size());
}

}  // namespace

int main() {
    CheckShortWaveformLut();
    CheckDescriptors();
    CheckFourStates();
    CheckUnalignedGuards();
    for (const auto& pattern : kPatterns) CheckPattern(pattern);
    std::cout << "PASS: matrix descriptors, short LUT groups, four RAM states, guarded patterns, boundaries and packed transfers\n";
}
