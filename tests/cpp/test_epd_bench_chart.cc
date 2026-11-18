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

void TestPattern(EpdBenchMode mode, int scans, int period, int round) {
    MonoFrame frame;
    ComposeEpdBenchChart(frame, mode, scans, period, round);
    assert(HasInk(frame, 40, 90));  // Mode title.
    assert(HasInk(frame, 320, 354));  // Observation prompt.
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

}  // namespace

int main() {
    TestPattern(EpdBenchMode::Factory, 0, 0, 0);
    TestPattern(EpdBenchMode::Cached, 0, 0, 0);
    TestPattern(EpdBenchMode::ShortCold, 4, 0, 0);
    TestPattern(EpdBenchMode::ShortCold, 8, 0, 0);
    TestPattern(EpdBenchMode::Held, 4, 100, 1);
    TestPattern(EpdBenchMode::Held, 8, 250, 2);
    TestPattern(EpdBenchMode::Held, 12, 100, 3);
    TestCaptions();
    std::puts("EPD chart labels preserve the 96x24 optical window");
    return 0;
}
