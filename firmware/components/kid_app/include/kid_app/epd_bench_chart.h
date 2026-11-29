#pragma once

#include "kid_app/epd_bench_labels.h"
#include "kid_app/scene_model.h"

namespace kid_app {

enum class EpdBenchMode {
    Factory, Cached, ShortCold, Held,
    PowerOnly, ScanOnly, FadeBurst,
    BiasOriginal, BiasOne, BiasTwo,
    BlackHoldOne, BlackHoldTwo,
};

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

inline constexpr const epd_bench_labels::Label* kMatrixTitles[] = {
    &epd_bench_labels::kMatrix01Title, &epd_bench_labels::kMatrix02Title,
    &epd_bench_labels::kMatrix03Title, &epd_bench_labels::kMatrix04Title,
    &epd_bench_labels::kMatrix05Title, &epd_bench_labels::kMatrix06Title,
    &epd_bench_labels::kMatrix07Title, &epd_bench_labels::kMatrix08Title,
    &epd_bench_labels::kMatrix09Title, &epd_bench_labels::kMatrix10Title,
    &epd_bench_labels::kMatrix11Title, &epd_bench_labels::kMatrix12Title,
    &epd_bench_labels::kMatrix13Title, &epd_bench_labels::kMatrix14Title,
    &epd_bench_labels::kMatrix15Title, &epd_bench_labels::kMatrix16Title,
    &epd_bench_labels::kMatrix17Title, &epd_bench_labels::kMatrix18Title,
    &epd_bench_labels::kMatrix19Title, &epd_bench_labels::kMatrix20Title,
    &epd_bench_labels::kMatrix21Title, &epd_bench_labels::kMatrix22Title,
    &epd_bench_labels::kMatrix23Title,
};

}  // namespace epd_bench_chart

inline void SetEpdBenchPattern(MonoFrame& frame, bool alternate) {
    for (int y = 232; y < 256; ++y) {
        frame.PaintSpan(352, 383, y, 0xFF, !alternate);
        frame.PaintSpan(416, 447, y, 0xFF, alternate);
    }
}

inline void ComposeEpdBenchChart(MonoFrame& frame, EpdBenchMode mode,
                                 int drive_scans = 0, int period_ms = 0, int round = 0,
                                 bool continuous = false) {
    using namespace epd_bench_labels;
    using namespace epd_bench_chart;
    frame.Clear();
    const Label* title = &kFactoryTitle;
    const Label* detail = nullptr;
    const bool black_hold_test = mode == EpdBenchMode::BlackHoldOne || mode == EpdBenchMode::BlackHoldTwo;
    const bool bias_test = black_hold_test || mode == EpdBenchMode::BiasOriginal ||
                           mode == EpdBenchMode::BiasOne || mode == EpdBenchMode::BiasTwo;
    const bool fade_test = bias_test || mode == EpdBenchMode::PowerOnly ||
                           mode == EpdBenchMode::ScanOnly || mode == EpdBenchMode::FadeBurst;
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
        case EpdBenchMode::PowerOnly:
            title = &kPowerOnlyTitle;
            detail = &kPowerOnlyDetail;
            break;
        case EpdBenchMode::ScanOnly:
            title = &kScanOnlyTitle;
            detail = &kScanOnlyDetail;
            break;
        case EpdBenchMode::FadeBurst:
            title = &kFadeBurstTitle;
            break;
        case EpdBenchMode::BiasOriginal:
            title = &kBiasOriginalTitle;
            break;
        case EpdBenchMode::BiasOne:
            title = &kBiasOneTitle;
            break;
        case EpdBenchMode::BiasTwo:
            title = &kBiasTwoTitle;
            break;
        case EpdBenchMode::BlackHoldOne:
            title = &kBlackHoldOneTitle;
            break;
        case EpdBenchMode::BlackHoldTwo:
            title = &kBlackHoldTwoTitle;
            break;
    }
    DrawCentered(frame, *title, 41);

    const Label* scan_label = nullptr;
    switch (drive_scans) {
        case 4: scan_label = &kScans4; break;
        case 8: scan_label = &kScans8; break;
        case 12: scan_label = bias_test ? &kMainScans12 : &kScans12; break;
        case 14: scan_label = &kMainScans14; break;
        case 16: scan_label = &kMainScans16; break;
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
    DrawLabel(frame, fade_test ? kFadeTestRow : kAlternatingRow, 212, 233);
    // Keep these patches unchanged for the existing camera and RAM checks.
    for (int y = 176; y < 200; ++y) frame.PaintSpan(416, 447, y, 0xFF, true);
    SetEpdBenchPattern(frame, false);
    const Label* observation = &kObservation;
    if (black_hold_test || mode == EpdBenchMode::BiasOriginal) observation = &kBlackHoldObservation;
    else if (fade_test) observation = &kFadeObservation;
    DrawCentered(frame, *observation, 323);
    if (continuous) DrawCentered(frame, kExitLoop, 370);
}

inline void ComposeEpdMatrixChart(MonoFrame& frame, int case_id, int drive_scans,
                                  int compensation_scans, int period_ms,
                                  int preclear_scans = 0, int black_boost_scans = 0) {
    using namespace epd_bench_labels;
    using namespace epd_bench_chart;
    ComposeEpdBenchChart(frame, EpdBenchMode::Held, 0, 0, 0, true);
    for (int y = 30; y <= 136; ++y) frame.PaintSpan(0, MonoFrame::kWidth - 1, y, 0xFF, false);
    const Label* title = &kHeldTitle;
    constexpr int kMatrixTitleCount = static_cast<int>(sizeof(kMatrixTitles) / sizeof(kMatrixTitles[0]));
    if (case_id >= 1 && case_id <= kMatrixTitleCount) title = kMatrixTitles[case_id - 1];
    DrawCentered(frame, *title, 41);

    if (case_id == 1 || case_id == 2 || drive_scans <= 0) {
        DrawCentered(frame, kPowerOnlyDetail, 108);
    } else {
        const Label* preclear_label = preclear_scans == 2 ? &kMatrixPreclear2 : nullptr;
        const Label* scan_label = &kMainScans12;
        if (drive_scans == 4) scan_label = &kScans4;
        if (drive_scans == 8) scan_label = &kScans8;
        if (drive_scans == 14) scan_label = &kMainScans14;
        if (drive_scans == 16) scan_label = &kMainScans16;
        const Label* const compensation[] = {&kMatrixHold0, &kMatrixHold1, &kMatrixHold2};
        const int hold_index = compensation_scans >= 0 && compensation_scans <= 2 ? compensation_scans : 0;
        const Label* hold_label = (compensation_scans == 2 && black_boost_scans == 2)
                                      ? &kMatrixBlackBoost2
                                      : compensation[hold_index];
        const Label* period = period_ms == 250 ? &kPeriod250 : &kPeriod100;
        constexpr int gap = 27;
        const Label* const metadata[] = {preclear_label, scan_label, hold_label, period};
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
    }
    for (int y = 323; y < 354; ++y) frame.PaintSpan(0, MonoFrame::kWidth - 1, y, 0xFF, false);
    DrawCentered(frame, kBlackHoldObservation, 323);
}

}  // namespace kid_app
