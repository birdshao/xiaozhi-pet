#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>

#include "el057_panel_a24_data.h"
#include "el057_waveform_core.h"
#include "elan_touch_math.h"

namespace {

void TestPanelA24IntegrityAndScaling() {
    assert(el057::ValidatePanelA24(kEl057PanelA24Bin, kEl057PanelA24Size));
    // T6 calibration reference is 14 scans on EL057TD1
    unsigned n_t6 = el057::FullFactoryScans(kEl057PanelA24Bin, 6);
    assert(n_t6 == 14);
    for (unsigned seg = 0; seg <= 9; ++seg) {
        unsigned n = el057::FullFactoryScans(kEl057PanelA24Bin, seg);
        assert(n >= 10 && n <= 60);
    }
    // Mutating 1 byte must fail CRC check
    std::vector<uint8_t> bad(kEl057PanelA24Bin, kEl057PanelA24Bin + kEl057PanelA24Size);
    bad[100] ^= 0x01;
    assert(!el057::ValidatePanelA24(bad.data(), bad.size()));
    std::printf("[PASS] panel_a24.bin integrity, CRC32 & T0..T9 factory scan scaling\n");
}

void TestZeroDcBalanceAcrossAllWaveforms() {
    uint8_t lut[260];

    // 1. FastAnimBw custom 7+7 LUT must have strictly 0 net DC scans
    assert(el057::ComputeSourceLutNetDcScans(el057::kFastAnimBlackLut) == 0);
    assert(el057::ComputeSourceLutNetDcScans(el057::kFastAnimWhiteLut) == 0);

    // 2. BipolarFull B/W and ALL 16 Gray16 LUTs must have strictly 0 net DC scans across ALL T0..T9
    for (unsigned seg = 0; seg <= 9; ++seg) {
        unsigned n = el057::FullFactoryScans(kEl057PanelA24Bin, seg);
        el057::BuildScaledBipolarLut(lut, el057::kBwBlackLut, 13, n);
        assert(el057::ComputeSourceLutNetDcScans(lut) == 0);
        el057::BuildScaledBipolarLut(lut, el057::kBwWhiteLut, 13, n);
        assert(el057::ComputeSourceLutNetDcScans(lut) == 0);

        for (unsigned level = 0; level < 16; ++level) {
            el057::BuildGray16Lut(n, level, lut);
            int net = el057::ComputeSourceLutNetDcScans(lut);
            assert(net == 0);
        }
        // Hold slot must also be 0 net DC
        el057::BuildGray16Lut(n, el057::kFullHold, lut);
        assert(el057::ComputeSourceLutNetDcScans(lut) == 0);
    }
    std::printf("[PASS] Zero net DC volt-second balance verified for B_FULL, FAST_ANIM, and GRAY16 (T0..T9 x F0..F15)\n");
}

void TestPartial4DoseAccountingAndRepayment() {
    // Verify BuildStepLut produces exact signed doses for all 8 slots
    uint8_t lut[260];
    for (unsigned code = 0; code < 8; ++code) {
        el057::BuildStepLut(13, code, lut);
        assert(el057::ComputeSourceLutNetDcScans(lut) == el057::kStepScans[code]);
    }

    // Verify ALL 16 (from -> to) 4-gray transitions yield exact delta nominal dose
    for (unsigned from = 0; from < 4; ++from) {
        for (unsigned to = 0; to < 4; ++to) {
            uint8_t c0 = el057::StepRouteCode(from, to, 0);
            uint8_t c1 = el057::StepRouteCode(from, to, 1);
            int delta = el057::kStepScans[c0] + el057::kStepScans[c1];
            int expected = el057::NominalDoseForPartial4(static_cast<uint8_t>(to)) -
                           el057::NominalDoseForPartial4(static_cast<uint8_t>(from));
            assert(delta == expected);
            // P0 <-> P3 must be single-pass (pass 1 == 0 HOLD) so Inkpad/anim stays ultra-fast!
            if ((from == 0 && to == 3) || (from == 3 && to == 0)) {
                assert(c1 == 0);
            }
        }
    }

    // Simulate a multi-stroke drawing sequence followed by repay() -> cumulative dose MUST return to 0!
    const uint8_t seq[] = {0, 3, 2, 1, 3, 0, 2, 3, 1, 0};
    int cumulative_dose = 0;
    uint8_t cur = 0;
    for (uint8_t next : seq) {
        uint8_t c0 = el057::StepRouteCode(cur, next, 0);
        uint8_t c1 = el057::StepRouteCode(cur, next, 1);
        cumulative_dose += el057::kStepScans[c0] + el057::kStepScans[c1];
        cur = next;
        assert(cumulative_dose == el057::NominalDoseForPartial4(cur));
    }
    assert(cur == 0 && cumulative_dose == 0);
    std::printf("[PASS] 4-gray STEPS dose accounting, single-pass P0<->P3, and exact repay()==0\n");
}

void TestBookRapidFlipGovernor() {
    el057::BookFlipGovernor gov;
    // First normal page flip -> DirectGray16
    assert(gov.OnBookFrameRequested(1000, false) == el057::BookFlipGovernor::Mode::DirectGray16);
    assert(!gov.HasPendingRefine());

    // Rapid second flip 900ms later -> FastGray4 + refine scheduled at 1900 + 2000 = 3900
    assert(gov.OnBookFrameRequested(1900, false) == el057::BookFlipGovernor::Mode::FastGray4);
    assert(gov.HasPendingRefine());
    assert(!gov.ShouldRefineNow(3899));
    assert(gov.ShouldRefineNow(3900));

    // Another rapid flip at 3000ms pushes refine out to 5000ms
    assert(gov.OnBookFrameRequested(3000, true) == el057::BookFlipGovernor::Mode::FastGray4);
    assert(!gov.ShouldRefineNow(4999));
    assert(gov.ShouldRefineNow(5000));
    gov.MarkRefined();
    assert(!gov.HasPendingRefine());

    // After long pause (10s later) -> back to DirectGray16
    assert(gov.OnBookFrameRequested(15000, false) == el057::BookFlipGovernor::Mode::DirectGray16);
    std::printf("[PASS] BookFlipGovernor rapid-flip debounce & 2s settle refine\n");
}

void TestElanPacketParser() {
    uint8_t pkt[21] = {};
    elan_touch::RawContacts rc{};

    // Bad header rejected
    pkt[0] = 0x55;
    assert(!elan_touch::ParseElanPacket(pkt, &rc));

    // 0-finger lift packet
    pkt[0] = 0x5A;
    pkt[7] = 0x00;
    assert(elan_touch::ParseElanPacket(pkt, &rc));
    assert(rc.count == 0);

    // 2-finger packet: finger0=(1234, 567), finger1=(890, 1020)
    // 1234 = 0x4D2 -> hi=0x4, lo=0xD2; 567 = 0x237 -> hi=0x2, lo=0x37
    // 890  = 0x37A -> hi=0x3, lo=0x7A; 1020= 0x3FC -> hi=0x3, lo=0xFC
    pkt[7] = 0x03;
    pkt[1] = 0x42; pkt[2] = 0xD2; pkt[3] = 0x37;
    pkt[4] = 0x33; pkt[5] = 0x7A; pkt[6] = 0xFC;
    assert(elan_touch::ParseElanPacket(pkt, &rc));
    assert(rc.count == 2);
    assert(rc.pt[0].x == 1234 && rc.pt[0].y == 567);
    assert(rc.pt[1].x == 890 && rc.pt[1].y == 1020);

    // Invalid bitmask (>3) rejected
    pkt[7] = 0x04;
    assert(!elan_touch::ParseElanPacket(pkt, &rc));
    std::printf("[PASS] ELAN eKTF2536 21-byte packet parser (0/1/2 fingers & invalid rejection)\n");
}

void TestFivePointAffineSolver() {
    // 1. Test 180-degree rotated + scaled glass with +/-4px touch noise
    elan_touch::Point raw_rot180[5];
    const int noise[5][2] = {{3, -2}, {-4, 3}, {2, 4}, {-3, -2}, {1, -1}};
    for (int i = 0; i < 5; ++i) {
        int sx = elan_touch::kCalibTargets[i].x;
        int sy = elan_touch::kCalibTargets[i].y;
        // Suppose raw_x = 1520 - sx * 2.4, raw_y = 1070 - sy * 2.2
        raw_rot180[i].x = static_cast<int>(std::lround(1520.0 - sx * 2.4)) + noise[i][0];
        raw_rot180[i].y = static_cast<int>(std::lround(1070.0 - sy * 2.2)) + noise[i][1];
    }
    elan_touch::AffineCalib cal{};
    assert(elan_touch::FitFivePointAffine(raw_rot180, &cal));
    assert(cal.is_calibrated);
    for (int i = 0; i < 5; ++i) {
        auto mapped = elan_touch::MapRawPoint(cal, raw_rot180[i]);
        int dx = mapped.x - elan_touch::kCalibTargets[i].x;
        int dy = mapped.y - elan_touch::kCalibTargets[i].y;
        assert(dx * dx + dy * dy <= 16);  // Within 4px!
    }

    // 2. Test 90-degree transposed + mirrored glass (rx <-> sy, ry <-> sx)
    elan_touch::Point raw_rot90[5];
    for (int i = 0; i < 5; ++i) {
        raw_rot90[i].x = 40 + elan_touch::kCalibTargets[i].y * 2;
        raw_rot90[i].y = 1400 - elan_touch::kCalibTargets[i].x * 2;
    }
    assert(elan_touch::FitFivePointAffine(raw_rot90, &cal));
    auto test_pt = elan_touch::MapRawPoint(cal, {40 + 224 * 2, 1400 - 300 * 2});
    assert(std::abs(test_pt.x - 300) <= 1 && std::abs(test_pt.y - 224) <= 1);

    // 3. Reject collinear/degenerate touches
    elan_touch::Point bad_collinear[5] = {{100, 100}, {200, 200}, {300, 300}, {400, 400}, {500, 500}};
    assert(!elan_touch::FitFivePointAffine(bad_collinear, &cal));

    // 4. Reject wildly mis-tapped outlier (>30px residual)
    elan_touch::Point bad_outlier[5];
    std::memcpy(bad_outlier, raw_rot180, sizeof(raw_rot180));
    bad_outlier[4].x += 300;
    assert(!elan_touch::FitFivePointAffine(bad_outlier, &cal));
    std::printf("[PASS] 5-point affine calibration solver (180deg, 90deg+mirror, degeneracy & outlier guards)\n");
}

void TestKidGesturesAndHitZones() {
    elan_touch::TouchGestureTracker tr;
    elan_touch::Point zero{0, 0};

    // Tap with 350ms child anti-double-tap debounce
    tr.Update(1, {300, 120}, zero, zero, 1000, false);
    auto ev1 = tr.Update(0, zero, zero, zero, 1080, false);
    assert(ev1.kind == elan_touch::GestureKind::Tap);
    assert(elan_touch::HitTestHome(ev1.pt) == elan_touch::HomeHit::PetHead);

    // Immediate second tap 120ms later MUST be suppressed!
    tr.Update(1, {300, 120}, zero, zero, 1150, false);
    auto ev2 = tr.Update(0, zero, zero, zero, 1200, false);
    assert(ev2.kind == elan_touch::GestureKind::None);

    // Tap after 400ms accepted -> PetBelly
    tr.Update(1, {300, 260}, zero, zero, 1550, false);
    auto ev3 = tr.Update(0, zero, zero, zero, 1620, false);
    assert(ev3.kind == elan_touch::GestureKind::Tap);
    assert(elan_touch::HitTestHome(ev3.pt) == elan_touch::HomeHit::PetBelly);

    // 2s LongPress top-right -> ParentZone
    tr.Update(1, {520, 22}, zero, zero, 2000, false);
    assert(tr.CheckLongPressTick(3900, false).kind == elan_touch::GestureKind::None);
    auto lp = tr.CheckLongPressTick(4050, false);
    assert(lp.kind == elan_touch::GestureKind::LongPress);
    assert(elan_touch::HitTestHome(lp.pt) == elan_touch::HomeHit::ParentZone);
    tr.Update(0, zero, zero, zero, 4100, false);

    // SwipeLeft in Reader -> NextPage
    tr.Update(1, {480, 220}, zero, zero, 5000, false);
    tr.Update(1, {340, 230}, zero, zero, 5180, false);
    auto sw = tr.Update(0, zero, zero, zero, 5200, false);
    assert(sw.kind == elan_touch::GestureKind::SwipeLeft);

    // Inkpad mode: 1-finger stroke & 2-finger midpoint erase
    auto st0 = tr.Update(1, {120, 180}, zero, zero, 6000, true);
    assert(st0.kind == elan_touch::GestureKind::StrokeStart);
    auto st1 = tr.Update(1, {160, 200}, zero, zero, 6020, true);
    assert(st1.kind == elan_touch::GestureKind::StrokeMove);
    assert(st1.prev_pt.x == 120 && st1.pt.x == 160);
    auto er = tr.Update(2, {100, 200}, {200, 300}, zero, 6050, true);
    assert(er.kind == elan_touch::GestureKind::TwoFingerErase);
    assert(er.pt.x == 150 && er.pt.y == 250);
    auto se = tr.Update(0, zero, zero, zero, 6100, true);
    assert(se.kind == elan_touch::GestureKind::StrokeEnd);

    // Verify all 5 Home dock slots + zero-key badges + subtitle dismiss + Inkpad 6 buttons + Reader
    for (int s = 0; s < 5; ++s) {
        auto h = elan_touch::HitTestHome({s * 120 + 60, 400}, false);
        assert(static_cast<int>(h) == static_cast<int>(elan_touch::HomeHit::DockSlot0) + s);
    }
    assert(elan_touch::HitTestHome({180, 400}, true) == elan_touch::HomeHit::SubtitleBar);
    assert(elan_touch::HitTestHome({42, 84}, false) == elan_touch::HomeHit::CameraPill);
    assert(elan_touch::HitTestHome({558, 84}, false) == elan_touch::HomeHit::InkpadPill);
    assert(elan_touch::HitTestHome({110, 20}, false) == elan_touch::HomeHit::ClockChat);

    // 2-card & 3-card exact hit-testing (with and without side page arrows)
    assert(elan_touch::HitTestOptionCards({120, 340}, 2, 240, 440, false) == 0);
    assert(elan_touch::HitTestOptionCards({480, 340}, 2, 240, 440, false) == 1);
    assert(elan_touch::HitTestOptionCards({100, 340}, 3, 240, 440, true) == 0);
    assert(elan_touch::HitTestOptionCards({300, 340}, 3, 240, 440, true) == 1);
    assert(elan_touch::HitTestOptionCards({500, 340}, 3, 240, 440, true) == 2);
    assert(elan_touch::HitTestPageArrow({20, 345}) == -1);
    assert(elan_touch::HitTestPageArrow({580, 345}) == +1);

    // Memory4 (2x2) & Memory6 (3x2) grid hit-testing
    assert(elan_touch::HitTestMemoryGrid({150, 150}, 2, 2) == 0);
    assert(elan_touch::HitTestMemoryGrid({420, 340}, 2, 2) == 3);
    assert(elan_touch::HitTestMemoryGrid({480, 340}, 3, 2) == 5);

    // Maze directional hit-test & vertical swipe
    assert(elan_touch::HitTestMazeDirection({300, 120}) == 1);  // Up
    assert(elan_touch::HitTestMazeDirection({460, 240}) == 2);  // Right
    assert(elan_touch::HitTestMazeDirection({300, 360}) == 3);  // Down
    assert(elan_touch::HitTestMazeDirection({120, 240}) == 4);  // Left
    tr.Update(1, {300, 320}, zero, zero, 7000, false);
    tr.Update(1, {305, 180}, zero, zero, 7150, false);
    assert(tr.Update(0, zero, zero, zero, 7180, false).kind == elan_touch::GestureKind::SwipeUp);

    // Parent Menu zero-key 9-row + 5 bottom bar buttons (120px each) + Back
    assert(elan_touch::HitTestParent({30, 25}).kind == elan_touch::ParentHitKind::Back);
    assert(elan_touch::HitTestParent({300, 80}).kind == elan_touch::ParentHitKind::Row);
    assert(elan_touch::HitTestParent({300, 80}).row_slot == 0);
    assert(elan_touch::HitTestParent({300, 365}).row_slot == 8);
    assert(elan_touch::HitTestParent({60, 420}).kind == elan_touch::ParentHitKind::PrevPage);
    assert(elan_touch::HitTestParent({180, 420}).kind == elan_touch::ParentHitKind::NextPage);
    assert(elan_touch::HitTestParent({300, 420}).kind == elan_touch::ParentHitKind::TouchCalib);
    assert(elan_touch::HitTestParent({420, 420}).kind == elan_touch::ParentHitKind::CleanRefresh);
    assert(elan_touch::HitTestParent({540, 420}).kind == elan_touch::ParentHitKind::OtaCheck);

    // Home V32 Treasure & DailyPlan/Cast floating badges
    assert(elan_touch::HitTestHome({42, 170}) == elan_touch::HomeHit::TreasurePill);
    assert(elan_touch::HitTestHome({558, 170}) == elan_touch::HomeHit::DailyPlanCastPill);

    // TV Companion 5-button touch remote bar
    assert(elan_touch::HitTestTvRemoteBar({300, 300}) == elan_touch::TvRemoteHit::None);
    assert(elan_touch::HitTestTvRemoteBar({60, 400}) == elan_touch::TvRemoteHit::Back);
    assert(elan_touch::HitTestTvRemoteBar({180, 400}) == elan_touch::TvRemoteHit::Prev);
    assert(elan_touch::HitTestTvRemoteBar({300, 400}) == elan_touch::TvRemoteHit::Confirm);
    assert(elan_touch::HitTestTvRemoteBar({420, 400}) == elan_touch::TvRemoteHit::Pause);
    assert(elan_touch::HitTestTvRemoteBar({540, 400}) == elan_touch::TvRemoteHit::Next);

    assert(elan_touch::HitTestInkpad({50, 28}) == elan_touch::InkpadToolHit::Back);
    assert(elan_touch::HitTestInkpad({150, 28}) == elan_touch::InkpadToolHit::BrushFine);
    assert(elan_touch::HitTestInkpad({250, 28}) == elan_touch::InkpadToolHit::BrushThick);
    assert(elan_touch::HitTestInkpad({350, 28}) == elan_touch::InkpadToolHit::BrushGray);
    assert(elan_touch::HitTestInkpad({450, 28}) == elan_touch::InkpadToolHit::Clear);
    assert(elan_touch::HitTestInkpad({550, 28}) == elan_touch::InkpadToolHit::AiPraise);
    assert(elan_touch::HitTestInkpad({300, 200}) == elan_touch::InkpadToolHit::Canvas);
    assert(elan_touch::HitTestReader({30, 30}) == elan_touch::ReaderHit::BackTopLeft);
    assert(elan_touch::HitTestReader({550, 30}) == elan_touch::ReaderHit::CastTvTopRight);
    assert(elan_touch::HitTestReader({80, 240}) == elan_touch::ReaderHit::PrevPage);
    assert(elan_touch::HitTestReader({300, 240}) == elan_touch::ReaderHit::ReplayAudio);
    assert(elan_touch::HitTestReader({520, 240}) == elan_touch::ReaderHit::NextPage);

    // Gray4 -> Gray8 export mapping for JPEG encoder
    assert(el057::Partial4ToLum8(0) == 255);
    assert(el057::Partial4ToLum8(1) == 178);
    assert(el057::Partial4ToLum8(2) == 96);
    assert(el057::Partial4ToLum8(3) == 0);
    std::printf("[PASS] 3-year-old touch gestures, debounce, Inkpad strokes/2-finger erase & all hit zones\n");
}

}  // namespace

int main() {
    TestPanelA24IntegrityAndScaling();
    TestZeroDcBalanceAcrossAllWaveforms();
    TestPartial4DoseAccountingAndRepayment();
    TestBookRapidFlipGovernor();
    TestElanPacketParser();
    TestFivePointAffineSolver();
    TestKidGesturesAndHitZones();
    std::printf("ALL 7 EL057TD1 + ELAN TOUCH UNIT TEST SUITES PASSED!\n");
    return 0;
}
