#include "kid_app/epd_bench_chart.h"

#include <cassert>
#include <cstdio>

#include "kid_app/epd_window.h"

using namespace kid_app;

namespace {

bool HasInk(const MonoFrame& frame, int top, int bottom) {
    for (int y = top; y < bottom; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            if (frame.IsBlack(x, y)) return true;
        }
    }
    return false;
}

void ExpectPatch(const MonoFrame& frame, int x0, int y0, bool black) {
    for (int y = y0; y < y0 + 24; ++y) {
        for (int x = x0; x < x0 + 32; ++x) assert(frame.IsBlack(x, y) == black);
    }
}

void TestPattern(EpdBenchMode mode, int scans, int period, int round, bool continuous = false) {
    MonoFrame frame;
    ComposeEpdBenchChart(frame, mode, scans, period, round, continuous);
    assert(HasInk(frame, 40, 90));  // Mode title.
    assert(HasInk(frame, 320, 354));  // Observation prompt.
    assert(HasInk(frame, 370, 399) == continuous);
    const auto before = frame.Data();
    ExpectPatch(frame, 352, 176, false);
    ExpectPatch(frame, 416, 176, true);
    ExpectPatch(frame, 352, 232, true);
    ExpectPatch(frame, 416, 232, false);
    SetEpdBenchPattern(frame, true);
    ExpectPatch(frame, 352, 176, false);
    ExpectPatch(frame, 416, 176, true);
    ExpectPatch(frame, 352, 232, false);
    ExpectPatch(frame, 416, 232, true);
    const auto window = ChangedEpdWindow(before.data(), frame.Data().data());
    assert(window.x_begin_byte == 352 / 8 && window.x_end_byte == 448 / 8);
    assert(window.y_begin == 232 && window.y_end == 256);
    assert(window.PayloadBytes() == 96 * 24 / 8);
    SetEpdBenchPattern(frame, false);
    assert(frame.Data() == before);
}

void TestCaptions() {
    MonoFrame frame;
    ComposeEpdBenchChart(frame, EpdBenchMode::Held);
    assert(!HasInk(frame, 108, 136));
    ComposeEpdBenchChart(frame, EpdBenchMode::Held, 4, 100, 1);
    assert(HasInk(frame, 108, 136));
    const auto before = frame.Data();
    ComposeEpdBenchChart(frame, EpdBenchMode::Held, 4, 250, 1);
    const auto interval_window = ChangedEpdWindow(before.data(), frame.Data().data());
    assert(!interval_window.Empty() && interval_window.y_begin >= 108 && interval_window.y_end <= 136);
    ComposeEpdBenchChart(frame, EpdBenchMode::Held, 12, 100, 3);
    const auto scan_window = ChangedEpdWindow(before.data(), frame.Data().data());
    assert(!scan_window.Empty() && scan_window.y_begin >= 108 && scan_window.y_end <= 136);
    ComposeEpdBenchChart(frame, EpdBenchMode::Factory);
    const auto mode_window = ChangedEpdWindow(before.data(), frame.Data().data());
    assert(!mode_window.Empty() && mode_window.y_begin >= 41 && mode_window.y_end <= 136);
}

void TestMatrixCharts() {
    using namespace epd_bench_chart;
    using namespace epd_bench_labels;
    const Label* const scans[] = {&kMainScans12, &kMainScans14, &kMainScans16};
    const Label* const holds[] = {&kMatrixHold0, &kMatrixHold1, &kMatrixHold2, &kMatrixBlackBoost2};
    const Label* const periods[] = {&kPeriod100, &kPeriod250};
    for (const auto* scan : scans) {
        assert(108 + scan->height <= 137);
        for (const auto* hold : holds) {
            for (const auto* period : periods) {
                assert(scan->width + hold->width + period->width + 54 <= MonoFrame::kWidth);
                assert(kMatrixPreclear2.width + scan->width + hold->width + period->width + 81 <= MonoFrame::kWidth);
                assert(108 + hold->height <= 137 && 108 + period->height <= 137);
            }
        }
    }
    assert(108 + kMatrixPreclear2.height <= 137);
    assert(kPowerOnlyDetail.width <= MonoFrame::kWidth && 108 + kPowerOnlyDetail.height <= 137);
    MonoFrame baseline;
    ComposeEpdBenchChart(baseline, EpdBenchMode::Held, 0, 0, 0, true);
    for (int case_id = 1; case_id <= 23; ++case_id) {
        const auto* title = kMatrixTitles[case_id - 1];
        assert(title->width <= MonoFrame::kWidth && 41 + title->height <= 137);
        for (int drive : {12, 14, 16}) {
            for (int hold = 0; hold <= 2; ++hold) {
                for (int period : {100, 250}) {
                    for (int preclear : {0, 2}) {
                        for (int boost : {0, 2}) {
                            MonoFrame frame;
                            ComposeEpdMatrixChart(frame, case_id, case_id <= 2 ? 0 : drive,
                                                  hold, period, preclear, boost);
                            assert(HasInk(frame, 41, 90) && HasInk(frame, 108, 137));
                            assert(HasInk(frame, 323, 354) && HasInk(frame, 370, 399));
                            const int x0 = (MonoFrame::kWidth - title->width) / 2;
                            const int stride = (title->width + 7) / 8;
                            for (int y = 0; y < title->height; ++y) {
                                for (int x = 0; x < title->width; ++x) {
                                    const bool black =
                                        (title->pixels[y * stride + x / 8] & (0x80 >> (x % 8))) != 0;
                                    assert(frame.IsBlack(x0 + x, 41 + y) == black);
                                }
                            }
                            for (int y = 0; y < MonoFrame::kHeight; ++y) {
                                if ((y >= 30 && y <= 136) || (y >= 323 && y < 354)) continue;
                                for (int x = 0; x < MonoFrame::kWidth; ++x)
                                    assert(frame.IsBlack(x, y) == baseline.IsBlack(x, y));
                            }
                            ExpectPatch(frame, 352, 176, false);
                            ExpectPatch(frame, 416, 176, true);
                            ExpectPatch(frame, 352, 232, true);
                            ExpectPatch(frame, 416, 232, false);
                            const auto before = frame.Data();
                            SetEpdBenchPattern(frame, true);
                            const auto window = ChangedEpdWindow(before.data(), frame.Data().data());
                            assert(window.x_begin_byte == 352 / 8 && window.x_end_byte == 448 / 8);
                            assert(window.y_begin == 232 && window.y_end == 256);
                        }
                    }
                }
            }
        }
    }
}

}  // namespace

int main() {
    TestPattern(EpdBenchMode::Factory, 0, 0, 0);
    TestPattern(EpdBenchMode::Cached, 0, 0, 0);
    TestPattern(EpdBenchMode::ShortCold, 4, 0, 0);
    TestPattern(EpdBenchMode::ShortCold, 8, 0, 0);
    TestPattern(EpdBenchMode::Held, 4, 100, 1);
    TestPattern(EpdBenchMode::Held, 8, 250, 2);
    TestPattern(EpdBenchMode::Held, 12, 100, 3);
    TestPattern(EpdBenchMode::Factory, 0, 0, 0, true);
    TestPattern(EpdBenchMode::Held, 12, 100, 3, true);
    TestPattern(EpdBenchMode::PowerOnly, 0, 0, 0, true);
    TestPattern(EpdBenchMode::ScanOnly, 12, 100, 0, true);
    TestPattern(EpdBenchMode::FadeBurst, 12, 100, 0, true);
    TestPattern(EpdBenchMode::BiasOriginal, 12, 100, 0, true);
    TestPattern(EpdBenchMode::BiasOne, 12, 100, 0, true);
    TestPattern(EpdBenchMode::BiasTwo, 12, 100, 0, true);
    TestPattern(EpdBenchMode::BlackHoldOne, 12, 100, 0, true);
    TestPattern(EpdBenchMode::BlackHoldTwo, 12, 100, 0, true);
    TestCaptions();
    TestMatrixCharts();
    std::puts("EPD chart labels preserve the 96x24 optical window");
    return 0;
}
