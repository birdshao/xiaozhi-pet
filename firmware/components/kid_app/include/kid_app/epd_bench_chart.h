#pragma once

#include "kid_app/epd_bench_labels.h"
#include "kid_app/scene_model.h"

namespace kid_app {

enum class EpdBenchMode { Factory, Cached, ShortCold, Held };

namespace epd_bench_chart {

inline void DrawLabel(MonoFrame& frame, const epd_bench_labels::Label& label, int x, int y) {
    const int stride = (label.width + 7) / 8;
    for (int row = 0; row < label.height; ++row) {
        int start = -1;
        for (int col = 0; col <= label.width; ++col) {
            const bool ink = col < label.width &&
                (label.pixels[row * stride + col / 8] & (0x80 >> (col % 8))) != 0;
            if (ink && start < 0) start = col;
            if (!ink && start >= 0) {
                frame.PaintSpan(x + start, x + col - 1, y + row, 0xFF, true);
                start = -1;
            }
        }
    }
}

inline void DrawCentered(MonoFrame& frame, const epd_bench_labels::Label& label, int y) {
    DrawLabel(frame, label, (MonoFrame::kWidth - label.width) / 2, y);
}

}  // namespace epd_bench_chart

inline void SetEpdBenchPattern(MonoFrame& frame, bool alternate) {
    for (int y = 232; y < 256; ++y) {
        frame.PaintSpan(352, 383, y, 0xFF, !alternate);
        frame.PaintSpan(416, 447, y, 0xFF, alternate);
    }
}

inline void ComposeEpdBenchChart(MonoFrame& frame, EpdBenchMode mode,
                                 int drive_scans = 0, int period_ms = 0, int round = 0) {
    using namespace epd_bench_labels;
    using namespace epd_bench_chart;
    frame.Clear();
    const Label* title = &kFactoryTitle;
    const Label* detail = nullptr;
    switch (mode) {
        case EpdBenchMode::Factory:
            detail = &kFactoryDetail;
            break;
        case EpdBenchMode::Cached:
            title = &kCachedTitle;
            detail = &kCachedDetail;
            break;
        case EpdBenchMode::ShortCold:
            title = &kShortColdTitle;
            break;
        case EpdBenchMode::Held:
            title = &kHeldTitle;
            break;
    }
    DrawCentered(frame, *title, 41);

    const Label* scan_label = nullptr;
    switch (drive_scans) {
        case 4: scan_label = &kScans4; break;
        case 8: scan_label = &kScans8; break;
        case 12: scan_label = &kScans12; break;
    }
    const Label* period_label = nullptr;
    if (period_ms == 100) period_label = &kPeriod100;
    if (period_ms == 250) period_label = &kPeriod250;
    const Label* const rounds[] = {&kRound1, &kRound2, &kRound3};
    const Label* round_label = round >= 1 && round <= 3 ? rounds[round - 1] : nullptr;

    constexpr int gap = 27;
    const Label* const metadata[] = {round_label, scan_label, period_label, detail};
    int width = -gap;
    for (const auto* label : metadata) {
        if (label) width += label->width + gap;
    }
    int x = (MonoFrame::kWidth - width) / 2;
    for (const auto* label : metadata) {
        if (!label) continue;
        DrawLabel(frame, *label, x, 108);
        x += label->width + gap;
    }

    frame.PaintSpan(104, 695, 146, 0xFF, true);
    DrawLabel(frame, kReferenceRow, 212, 177);
    DrawLabel(frame, kAlternatingRow, 212, 233);
    // Keep these patches unchanged for the existing camera and RAM checks.
    for (int y = 176; y < 200; ++y) frame.PaintSpan(416, 447, y, 0xFF, true);
    SetEpdBenchPattern(frame, false);
    DrawCentered(frame, kObservation, 323);
}

}  // namespace kid_app
