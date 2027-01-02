#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace elan_touch {

inline constexpr int kScreenW = 600;
inline constexpr int kScreenH = 448;
inline constexpr int kInkpadToolbarH = 56;  // Expanded to 56px (392px canvas = 49x8 JPEG MCU aligned!)
inline constexpr int kParentBottomBarY = 394;

struct Point {
    int x = 0;
    int y = 0;
};

struct RawContacts {
    uint8_t count = 0;  // 0, 1, or 2
    Point pt[2]{};
};

// 5-point crosshair targets matching Mr-Pian/EL057TD1_Driver touch_demo.c
inline constexpr Point kCalibTargets[5] = {
    {42, 42},
    {557, 42},
    {557, 405},
    {42, 405},
    {300, 224},
};

struct AffineCalib {
    double c[2][3] = {
        {17.8, 0.005, 0.303},
        {435.5, -0.308, 0.001},
    };
    bool is_calibrated = false;

    static AffineCalib DefaultLandscape() {
        AffineCalib m;
        // Exact least-squares fit of Mr-Pian/EL057TD1_Driver verified anchors:
        // {{1273,91}, {1278,1779}, {124,1804}, {91,117}, {710,930}} -> kCalibTargets
        m.c[0][0] = 17.8;
        m.c[0][1] = 0.005;
        m.c[0][2] = 0.303;
        m.c[1][0] = 435.5;
        m.c[1][1] = -0.308;
        m.c[1][2] = 0.001;
        m.is_calibrated = false;
        return m;
    }
};

// Parse 21-byte ELAN eKTF2536 I2C touch report.
inline bool ParseElanPacket(const uint8_t buf[21], RawContacts* out) {
    if (!buf || !out) return false;
    if (buf[0] != 0x5Au || buf[7] > 3u) return false;
    out->count = 0;
    for (unsigned slot = 0; slot < 2u; ++slot) {
        if (buf[7] & (1u << slot)) {
            const uint8_t* v = buf + 1 + slot * 3;
            int rx = (static_cast<int>(v[0] & 0xF0u) << 4) | static_cast<int>(v[1]);
            int ry = (static_cast<int>(v[0] & 0x0Fu) << 8) | static_cast<int>(v[2]);
            out->pt[out->count++] = {rx, ry};
        }
    }
    return true;
}

inline Point MapRawPoint(const AffineCalib& cal, Point raw) {
    double vx = cal.c[0][0] + raw.x * cal.c[0][1] + raw.y * cal.c[0][2];
    double vy = cal.c[1][0] + raw.x * cal.c[1][1] + raw.y * cal.c[1][2];
    int sx = static_cast<int>(std::lround(std::clamp(vx, 0.0, static_cast<double>(kScreenW - 1))));
    int sy = static_cast<int>(std::lround(std::clamp(vy, 0.0, static_cast<double>(kScreenH - 1))));
    return {sx, sy};
}

// 5-point centered least-squares affine solver (ported & hardened from touch_demo.c fit()).
inline bool FitFivePointAffine(const Point raw[5], AffineCalib* out) {
    if (!raw || !out) return false;
    double mx = 0.0, my = 0.0;
    for (int i = 0; i < 5; ++i) {
        mx += raw[i].x / 5.0;
        my += raw[i].y / 5.0;
    }
    double xx = 0.0, yy = 0.0, xy = 0.0;
    for (int i = 0; i < 5; ++i) {
        double dx = raw[i].x - mx;
        double dy = raw[i].y - my;
        xx += dx * dx;
        yy += dy * dy;
        xy += dx * dy;
    }
    double det = xx * yy - xy * xy;
    if (xx < 4096.0 || yy < 4096.0 || det < 0.04 * xx * yy) {
        return false;
    }

    AffineCalib res;
    for (int axis = 0; axis < 2; ++axis) {
        double xt = 0.0, yt = 0.0, mean = 0.0;
        for (int i = 0; i < 5; ++i) {
            double tv = (axis == 0) ? static_cast<double>(kCalibTargets[i].x)
                                    : static_cast<double>(kCalibTargets[i].y);
            xt += (raw[i].x - mx) * tv;
            yt += (raw[i].y - my) * tv;
            mean += tv / 5.0;
        }
        res.c[axis][1] = (yy * xt - xy * yt) / det;
        res.c[axis][2] = (xx * yt - xy * xt) / det;
        res.c[axis][0] = mean - mx * res.c[axis][1] - my * res.c[axis][2];
    }

    for (int i = 0; i < 5; ++i) {
        double ex = res.c[0][0] + res.c[0][1] * raw[i].x + res.c[0][2] * raw[i].y - kCalibTargets[i].x;
        double ey = res.c[1][0] + res.c[1][1] * raw[i].x + res.c[1][2] * raw[i].y - kCalibTargets[i].y;
        if (ex * ex + ey * ey > 900.0) {
            return false;
        }
    }
    res.is_calibrated = true;
    *out = res;
    return true;
}

// ============================================================================
// High-Level Touch Events & 3-Year-Old Gesture State Machine
// ============================================================================

enum class GestureKind : uint8_t {
    None = 0,
    Tap,            // Debounced single-finger tap (350ms child anti-double-tap)
    LongPress,      // Single-finger hold >= 2000ms without dragging (Parent Menu child-lock)
    SwipeLeft,      // Horizontal swipe left (Next page / Maze left)
    SwipeRight,     // Horizontal swipe right (Prev page / Maze right)
    SwipeUp,        // Vertical swipe up (Maze up)
    SwipeDown,      // Vertical swipe down (Maze down)
    StrokeStart,    // Inkpad raw 1-finger stroke start
    StrokeMove,     // Inkpad raw 1-finger stroke segment (prev -> pt)
    StrokeEnd,      // Inkpad finger lifted
    TwoFingerErase, // Inkpad 2-finger midpoint erase
};

struct TouchEvent {
    GestureKind kind = GestureKind::None;
    Point pt{};
    Point prev_pt{};
    Point raw_pt{};
};

class TouchGestureTracker {
public:
    static constexpr int64_t kTapDebounceMs = 350;
    static constexpr int64_t kLongPressMs = 2000;
    static constexpr int kLongPressMaxMovePx = 28;
    static constexpr int kSwipeMinDistPx = 68;
    static constexpr int64_t kSwipeMaxDurationMs = 900;

    TouchEvent Update(uint8_t count, Point p0, Point p1, Point raw0, int64_t now_ms, bool inkpad_mode) {
        TouchEvent ev{};
        ev.raw_pt = raw0;

        if (count >= 2) {
            two_finger_seen_ = true;
            if (inkpad_mode) {
                Point mid = {(p0.x + p1.x) / 2, (p0.y + p1.y) / 2};
                ev.kind = GestureKind::TwoFingerErase;
                ev.pt = mid;
                ev.prev_pt = last_pt_;
                last_pt_ = mid;
                return ev;
            }
            down_ = false;
            return ev;
        }

        if (count == 1) {
            if (two_finger_seen_) return ev;
            if (!down_) {
                down_ = true;
                long_fired_ = false;
                down_ms_ = now_ms;
                start_pt_ = p0;
                last_pt_ = p0;
                max_move_sq_ = 0;
                if (inkpad_mode && p0.y >= kInkpadToolbarH) {
                    ev.kind = GestureKind::StrokeStart;
                    ev.pt = p0;
                    ev.prev_pt = p0;
                    return ev;
                }
                return ev;
            }

            int dx = p0.x - start_pt_.x;
            int dy = p0.y - start_pt_.y;
            int d2 = dx * dx + dy * dy;
            if (d2 > max_move_sq_) max_move_sq_ = d2;

            if (inkpad_mode && start_pt_.y >= kInkpadToolbarH) {
                if (p0.x != last_pt_.x || p0.y != last_pt_.y) {
                    ev.kind = GestureKind::StrokeMove;
                    ev.prev_pt = last_pt_;
                    ev.pt = p0;
                    last_pt_ = p0;
                }
                return ev;
            }

            last_pt_ = p0;
            if (!long_fired_ &&
                max_move_sq_ <= kLongPressMaxMovePx * kLongPressMaxMovePx &&
                (now_ms - down_ms_) >= kLongPressMs) {
                long_fired_ = true;
                ev.kind = GestureKind::LongPress;
                ev.pt = start_pt_;
                return ev;
            }
            return ev;
        }

        // count == 0 (all fingers lifted)
        if (two_finger_seen_) {
            two_finger_seen_ = false;
            down_ = false;
            if (inkpad_mode) {
                ev.kind = GestureKind::StrokeEnd;
                ev.pt = last_pt_;
            }
            return ev;
        }

        if (!down_) return ev;
        down_ = false;

        if (inkpad_mode && start_pt_.y >= kInkpadToolbarH) {
            ev.kind = GestureKind::StrokeEnd;
            ev.pt = last_pt_;
            return ev;
        }

        if (long_fired_) return ev;

        int dx = last_pt_.x - start_pt_.x;
        int dy = last_pt_.y - start_pt_.y;
        int64_t dur = now_ms - down_ms_;

        if (dur <= kSwipeMaxDurationMs) {
            if (std::abs(dx) >= kSwipeMinDistPx && std::abs(dx) * 10 >= std::abs(dy) * 16) {
                ev.kind = (dx < 0) ? GestureKind::SwipeLeft : GestureKind::SwipeRight;
                ev.pt = last_pt_;
                ev.prev_pt = start_pt_;
                last_tap_ms_ = now_ms;
                return ev;
            }
            if (std::abs(dy) >= kSwipeMinDistPx && std::abs(dy) * 10 >= std::abs(dx) * 16) {
                ev.kind = (dy < 0) ? GestureKind::SwipeUp : GestureKind::SwipeDown;
                ev.pt = last_pt_;
                ev.prev_pt = start_pt_;
                last_tap_ms_ = now_ms;
                return ev;
            }
        }

        if (last_tap_ms_ < 0 || (now_ms - last_tap_ms_) >= kTapDebounceMs) {
            last_tap_ms_ = now_ms;
            ev.kind = GestureKind::Tap;
            ev.pt = last_pt_;
            return ev;
        }
        return ev;
    }

    TouchEvent CheckLongPressTick(int64_t now_ms, bool inkpad_mode) {
        TouchEvent ev{};
        if (down_ && !two_finger_seen_ && !inkpad_mode && !long_fired_ &&
            max_move_sq_ <= kLongPressMaxMovePx * kLongPressMaxMovePx &&
            (now_ms - down_ms_) >= kLongPressMs) {
            long_fired_ = true;
            ev.kind = GestureKind::LongPress;
            ev.pt = start_pt_;
        }
        return ev;
    }

    void Reset() {
        down_ = false;
        two_finger_seen_ = false;
        long_fired_ = false;
        max_move_sq_ = 0;
    }

private:
    bool down_ = false;
    bool two_finger_seen_ = false;
    bool long_fired_ = false;
    int64_t down_ms_ = 0;
    int64_t last_tap_ms_ = -10000;
    Point start_pt_{};
    Point last_pt_{};
    int max_move_sq_ = 0;
};

// ============================================================================
// Zero-Physical-Key Full-Screen Hit-Test Helpers (100% host unit-testable)
// ============================================================================

enum class HomeHit : uint8_t {
    None = 0,
    DockSlot0,    // Chat
    DockSlot1,    // Story
    DockSlot2,    // Game
    DockSlot3,    // Feed/Care
    DockSlot4,    // Sleep
    SubtitleBar,  // Tap live subtitle bar to dismiss it & reveal 5-slot dock!
    PetHead,      // Pat head -> hearts & purr!
    PetBelly,     // Tickle belly -> giggle!
    CameraPill,        // Left floating camera badge [6..82, 48..122] (replaces K3 short-press!)
    InkpadPill,        // Right floating brush badge [518..596, 48..122]
    TreasurePill,      // Left-lower floating OV2640 treasure hunt badge [6..82, 134..208]
    DailyPlanCastPill, // Right-lower floating Daily Plan (standalone) / Cast-to-TV (companion) [518..596, 134..208]
    ClockChat,         // Top-left clock box [0..236, 0..46] (replaces K2 chat history toggle!)
    ParentZone,        // Top-right status bar [430..599, 0..52] (2s LongPress -> Parent Menu)
};

inline HomeHit HitTestHome(Point p, bool subtitle_active = false) {
    if (p.y >= 352 && p.y < kScreenH) {
        if (subtitle_active) return HomeHit::SubtitleBar;
        int slot = std::clamp(p.x / 120, 0, 4);
        return static_cast<HomeHit>(static_cast<uint8_t>(HomeHit::DockSlot0) + slot);
    }
    if (p.x <= 236 && p.y >= 0 && p.y <= 46) {
        return HomeHit::ClockChat;
    }
    if (p.x >= 430 && p.y >= 0 && p.y <= 52) {
        return HomeHit::ParentZone;
    }
    if (p.x >= 6 && p.x <= 82 && p.y >= 48 && p.y <= 122) {
        return HomeHit::CameraPill;
    }
    if (p.x >= 518 && p.x < kScreenW && p.y >= 48 && p.y <= 122) {
        return HomeHit::InkpadPill;
    }
    if (p.x >= 6 && p.x <= 82 && p.y >= 134 && p.y <= 208) {
        return HomeHit::TreasurePill;
    }
    if (p.x >= 518 && p.x < kScreenW && p.y >= 134 && p.y <= 208) {
        return HomeHit::DailyPlanCastPill;
    }
    if (p.x >= 165 && p.x <= 435) {
        if (p.y >= 50 && p.y <= 190) return HomeHit::PetHead;
        if (p.y > 190 && p.y <= 348) return HomeHit::PetBelly;
    }
    return HomeHit::None;
}

enum class InkpadToolHit : uint8_t {
    Canvas = 0,
    Back,
    BrushFine,
    BrushThick,
    BrushGray,
    Clear,
    AiPraise,
};

inline InkpadToolHit HitTestInkpad(Point p) {
    if (p.y >= kInkpadToolbarH) return InkpadToolHit::Canvas;
    int btn = std::clamp(p.x / 100, 0, 5);
    static constexpr InkpadToolHit kBtns[6] = {
        InkpadToolHit::Back,
        InkpadToolHit::BrushFine,
        InkpadToolHit::BrushThick,
        InkpadToolHit::BrushGray,
        InkpadToolHit::Clear,
        InkpadToolHit::AiPraise,
    };
    return kBtns[btn];
}

enum class ReaderHit : uint8_t {
    BackTopLeft = 0,
    CastTvTopRight,
    PrevPage,
    ReplayAudio,
    NextPage,
};

inline ReaderHit HitTestReader(Point p) {
    if (p.x <= 96 && p.y <= 60) return ReaderHit::BackTopLeft;
    if (p.x >= 504 && p.y <= 60) return ReaderHit::CastTvTopRight;
    if (p.x < 190) return ReaderHit::PrevPage;
    if (p.x >= 410) return ReaderHit::NextPage;
    return ReaderHit::ReplayAudio;
}

// Unified visible "< 返回" pill hit-zone at top-left [0..96, 0..60] for ALL sub-pages
inline bool HitTestTopLeftBack(Point p) {
    return p.x <= 96 && p.y <= 60;
}

// Side page-turn arrows on multi-page menus/shelf: -1 = prev (<), +1 = next (>), 0 = none
inline int HitTestPageArrow(Point p) {
    if (p.y < 250 || p.y > 440) return 0;
    if (p.x <= 48) return -1;
    if (p.x >= 552) return +1;
    return 0;
}

// Exact card rail hit-test for 1, 2, or 3 visible cards in y=[y0..y1].
// Respects side page arrows [0..48] and [552..599] when has_page_arrows=true.
inline int HitTestOptionCards(Point p, int option_count, int y0, int y1, bool has_page_arrows = false) {
    if (option_count <= 0 || p.y < y0 || p.y > y1) return -1;
    int x0 = has_page_arrows ? 48 : 0;
    int x1 = has_page_arrows ? 552 : kScreenW;
    if (p.x < x0 || p.x >= x1) return -1;
    int span = x1 - x0;
    int slot = ((p.x - x0) * option_count) / span;
    return std::clamp(slot, 0, option_count - 1);
}

// Backwards-compatible 3-card helper
inline int HitTestThreeCards(Point p, int y0, int y1) {
    return HitTestOptionCards(p, 3, y0, y1, false);
}

// Memory flip grid (2x2 for Memory4, 3x2 for Memory6) mapped inside [40..560, 70..430]
inline int HitTestMemoryGrid(Point p, int cols, int rows) {
    if (cols <= 0 || rows <= 0) return -1;
    if (p.x < 40 || p.x >= 560 || p.y < 70 || p.y >= 430) return -1;
    int c = ((p.x - 40) * cols) / 520;
    int r = ((p.y - 70) * rows) / 360;
    c = std::clamp(c, 0, cols - 1);
    r = std::clamp(r, 0, rows - 1);
    return r * cols + c;
}

// Maze directional quadrant tap relative to screen center (300, 240):
// 1=Up, 2=Right, 3=Down, 4=Left, 0=none
inline int HitTestMazeDirection(Point p) {
    int dx = p.x - 300;
    int dy = p.y - 240;
    if (std::abs(dx) < 25 && std::abs(dy) < 25) return 0;
    if (std::abs(dx) >= std::abs(dy)) {
        return dx < 0 ? 4 : 2;
    }
    return dy < 0 ? 1 : 3;
}

// Parent Menu zero-physical-key layout:
// - Top-left [0..96, 0..60]: Back
// - Bottom 54px bar [y=394..447]: 5 equal 120px buttons: PrevPage, NextPage, TouchCalib, CleanRefresh, OtaCheck
// - Rows 0..8 across [y=66..390] (36px per row)
enum class ParentHitKind : uint8_t {
    None = 0,
    Back,
    Row,
    PrevPage,
    NextPage,
    TouchCalib,
    CleanRefresh,
    OtaCheck,
};

struct ParentHitResult {
    ParentHitKind kind = ParentHitKind::None;
    int row_slot = -1;  // 0..8 when kind == Row
};

inline ParentHitResult HitTestParent(Point p) {
    if (HitTestTopLeftBack(p)) return {ParentHitKind::Back, -1};
    if (p.y >= kParentBottomBarY) {
        int btn = std::clamp(p.x / 120, 0, 4);
        static constexpr ParentHitKind kBar[5] = {
            ParentHitKind::PrevPage,
            ParentHitKind::NextPage,
            ParentHitKind::TouchCalib,
            ParentHitKind::CleanRefresh,
            ParentHitKind::OtaCheck,
        };
        return {kBar[btn], -1};
    }
    if (p.y >= 66 && p.y < kParentBottomBarY) {
        int row = std::clamp((p.y - 66) / 36, 0, 8);
        return {ParentHitKind::Row, row};
    }
    return {ParentHitKind::None, -1};
}

// TV Companion bottom 5-button touch remote bar [y=352..447]:
// [0..119] BACK | [120..239] PREV | [240..359] CONFIRM | [360..479] PAUSE | [480..599] NEXT
enum class TvRemoteHit : uint8_t {
    None = 0,
    Back,
    Prev,
    Confirm,
    Pause,
    Next,
};

inline TvRemoteHit HitTestTvRemoteBar(Point p) {
    if (p.y < 352 || p.y >= kScreenH) return TvRemoteHit::None;
    int slot = std::clamp(p.x / 120, 0, 4);
    static constexpr TvRemoteHit kSlots[5] = {
        TvRemoteHit::Back,
        TvRemoteHit::Prev,
        TvRemoteHit::Confirm,
        TvRemoteHit::Pause,
        TvRemoteHit::Next,
    };
    return kSlots[slot];
}

}  // namespace elan_touch
