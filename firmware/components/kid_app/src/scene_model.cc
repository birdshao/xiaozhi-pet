#include "kid_app/scene_model.h"
#include "kid_app/sound_view.h"

#include "kid_app/activity_list.h"
#include "kid_app/english_cards.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

namespace kid_app {

uint32_t PackScene(const SceneModel& scene) {
    return (static_cast<uint32_t>(scene.book_page) << 16) |
           ((static_cast<uint32_t>(scene.pose) & 0x0F) << 12) |
           ((static_cast<uint32_t>(scene.emotion) & 0x0F) << 8) |
           ((static_cast<uint32_t>(scene.home_selection) & 0x0F) << 4) |
           (static_cast<uint32_t>(scene.kind) & 0x0F);
}

SceneModel UnpackScene(uint32_t bits) {
    SceneModel scene;
    scene.kind = static_cast<SceneKind>(bits & 0x0F);
    scene.home_selection = static_cast<uint8_t>((bits >> 4) & 0x0F);
    scene.emotion = static_cast<Emotion>((bits >> 8) & 0x0F);
    scene.pose = static_cast<ScenePose>((bits >> 12) & 0x0F);
    scene.book_page = static_cast<uint16_t>(bits >> 16);
    return scene;
}

SceneModel BookMissingScene(BookMissing reason) {
    SceneModel scene{};
    scene.kind = SceneKind::Reader;
    scene.emotion = Emotion::Curious;
    scene.book_page = static_cast<uint16_t>(static_cast<uint16_t>(reason) << 8);
    return scene;
}

BookMissing BookMissingOf(const SceneModel& scene) {
    if (scene.kind != SceneKind::Reader || (scene.book_page & 0xFF) != 0) return BookMissing::None;
    const uint16_t reason = static_cast<uint16_t>(scene.book_page >> 8);
    return reason <= static_cast<uint16_t>(BookMissing::BadBook) ? static_cast<BookMissing>(reason)
                                                                 : BookMissing::None;
}

uint32_t PackLook(const HomeLook& look) {
    uint32_t bits = 0;
    for (size_t i = 0; i < look.worn.size(); ++i)
        if (look.worn[i] < 8) bits |= uint32_t(look.worn[i]) << (3 * i);
    if (look.wish <= kWishPictures) bits |= uint32_t(look.wish) << 15;  // V9 C4
    if (look.need < 16) bits |= uint32_t(look.need) << 20;
    if (look.need_level < 4) bits |= uint32_t(look.need_level) << 24;
    if (look.festival < 16) bits |= uint32_t(look.festival) << 26;
    if (look.stage < 4) bits |= uint32_t(look.stage) << 30;  // V9 C3
    return bits;
}

HomeLook UnpackLook(uint32_t bits) {
    HomeLook look{};
    for (size_t i = 0; i < look.worn.size(); ++i)
        look.worn[i] = static_cast<uint8_t>((bits >> (3 * i)) & 0x07);
    look.wish = static_cast<uint8_t>((bits >> 15) & 0x0F);
    look.need = static_cast<uint8_t>((bits >> 20) & 0x0F);
    look.need_level = static_cast<uint8_t>((bits >> 24) & 0x03);
    look.festival = static_cast<uint8_t>((bits >> 26) & 0x0F);
    look.stage = static_cast<uint8_t>((bits >> 30) & 0x03);
    return look;
}

void MonoFrame::Clear() { pixels_.fill(0xFF); }

void MonoFrame::SetPixel(int x, int y, bool black) {
    if (x < 0 || x >= kWidth || y < 0 || y >= kHeight) return;
    const auto index = static_cast<size_t>(y * kStride + x / 8);
    const uint8_t mask = static_cast<uint8_t>(0x80u >> (x % 8));
    if (black) pixels_[index] &= static_cast<uint8_t>(~mask);
    else pixels_[index] |= mask;
}

void MonoFrame::PaintSpan(int x0, int x1, int y, uint8_t mask, bool black) {
    if (y < 0 || y >= kHeight) return;
    x0 = std::max(x0, 0);
    x1 = std::min(x1, kWidth - 1);
    if (x0 > x1) return;
    uint8_t* row = pixels_.data() + y * kStride;
    const int first = x0 / 8, last = x1 / 8;
    for (int b = first; b <= last; ++b) {
        uint8_t m = mask;
        if (b == first) m = static_cast<uint8_t>(m & (0xFFu >> (x0 % 8)));
        if (b == last) m = static_cast<uint8_t>(m & (0xFFu << (7 - x1 % 8)));
        if (black) row[b] = static_cast<uint8_t>(row[b] & ~m);
        else row[b] = static_cast<uint8_t>(row[b] | m);
    }
}

bool MonoFrame::IsBlack(int x, int y) const {
    if (x < 0 || x >= kWidth || y < 0 || y >= kHeight) return false;
    const auto index = static_cast<size_t>(y * kStride + x / 8);
    return (pixels_[index] & (0x80u >> (x % 8))) == 0;
}

namespace {

// ---- 1-bit drawing kit ------------------------------------------------------
// Every primitive takes an ink colour (true = black) so the same shapes can be
// drawn white-on-black, e.g. the selected rail card. Grey does not exist on
// the panel; shading fakes it with an ordered 4x4 Bayer dither. Shapes are
// filled as horizontal spans (MonoFrame::PaintSpan), never pixel by pixel:
// the frame lives in PSRAM and is re-rendered for every partial refresh.

constexpr int kW = MonoFrame::kWidth, kH = MonoFrame::kHeight;
constexpr double kPi = 3.14159265358979323846;
constexpr uint8_t kSolid = 0xFF;

int Clamp(int v, int lo, int hi) { return std::max(lo, std::min(hi, v)); }

// 8-pixel dither mask for row y; level 0 (white) .. 16 (black).
uint8_t BayerMask(int y, int level) {
    static const uint8_t kM[4][4] = {{0, 8, 2, 10}, {12, 4, 14, 6}, {3, 11, 1, 9}, {15, 7, 13, 5}};
    uint8_t mask = 0;
    for (int i = 0; i < 8; ++i)
        if (kM[y & 3][i & 3] < level) mask = static_cast<uint8_t>(mask | (0x80u >> i));
    return mask;
}

// Largest dx with (dx/rx)^2 + (dy/ry)^2 <= 1, or -1 when row dy misses.
int HalfWidth(int dy, int rx, int ry) {
    if (rx <= 0 || ry <= 0 || dy < -ry || dy > ry) return -1;
    const int64_t rx2 = int64_t{rx} * rx, ry2 = int64_t{ry} * ry;
    const int64_t limit = rx2 * ry2 - int64_t{dy} * dy * rx2;
    int dx = static_cast<int>(std::sqrt(static_cast<float>(limit) / static_cast<float>(ry2)));
    while (dx > 0 && int64_t{dx} * dx * ry2 > limit) --dx;
    while (int64_t{dx + 1} * (dx + 1) * ry2 <= limit) ++dx;
    return dx;
}

void Span(MonoFrame& f, int x0, int x1, int y, bool ink, uint8_t mask = kSolid) {
    f.PaintSpan(x0, x1, y, mask, ink);
}

void FillEllipse(MonoFrame& f, int cx, int cy, int rx, int ry, bool ink = true) {
    for (int y = Clamp(cy - ry, 0, kH - 1); y <= Clamp(cy + ry, 0, kH - 1); ++y) {
        const int hw = HalfWidth(y - cy, rx, ry);
        if (hw >= 0) Span(f, cx - hw, cx + hw, y, ink);
    }
}

// Elliptical band of width w (inner edge = outer shrunk by w).
void Ring(MonoFrame& f, int cx, int cy, int rx, int ry, int w, bool ink = true) {
    for (int y = Clamp(cy - ry, 0, kH - 1); y <= Clamp(cy + ry, 0, kH - 1); ++y) {
        const int outer = HalfWidth(y - cy, rx, ry);
        if (outer < 0) continue;
        const int inner = HalfWidth(y - cy, rx - w, ry - w);
        if (inner < 0) {
            Span(f, cx - outer, cx + outer, y, ink);
        } else {
            Span(f, cx - outer, cx - inner - 1, y, ink);
            Span(f, cx + inner + 1, cx + outer, y, ink);
        }
    }
}

void Disk(MonoFrame& f, int cx, int cy, int r, bool ink = true) {
    FillEllipse(f, cx, cy, r, r, ink);
}

// White body with a black outline: the basic "sticker" shape.
void Blob(MonoFrame& f, int cx, int cy, int rx, int ry, int w) {
    FillEllipse(f, cx, cy, rx, ry, false);
    Ring(f, cx, cy, rx, ry, w);
}

// Dithered ellipse; only adds ink, white stays white under it.
void Shade(MonoFrame& f, int cx, int cy, int rx, int ry, int level) {
    for (int y = Clamp(cy - ry, 0, kH - 1); y <= Clamp(cy + ry, 0, kH - 1); ++y) {
        const int hw = HalfWidth(y - cy, rx, ry);
        if (hw >= 0) Span(f, cx - hw, cx + hw, y, true, BayerMask(y, level));
    }
}

void ShadeRect(MonoFrame& f, int x0, int y0, int w, int h, int level) {
    for (int y = Clamp(y0, 0, kH - 1); y < Clamp(y0 + h, 0, kH); ++y)
        Span(f, x0, x0 + w - 1, y, true, BayerMask(y, level));
}

// Round-capped stroke: disks stamped along a Bresenham line. Stamping every
// r/2 steps instead of every pixel leaves < 0.3 px of scalloping.
void Stroke(MonoFrame& f, int x0, int y0, int x1, int y1, int w, bool ink = true) {
    const int r = w / 2, every = std::max(1, r / 2);
    const int dx = std::abs(x1 - x0), sx = x0 < x1 ? 1 : -1;
    const int dy = -std::abs(y1 - y0), sy = y0 < y1 ? 1 : -1;
    int err = dx + dy;
    for (int i = 0;; ++i) {
        const bool last = x0 == x1 && y0 == y1;
        if (r <= 0) f.SetPixel(x0, y0, ink);
        else if (last || i % every == 0) Disk(f, x0, y0, r, ink);
        if (last) break;
        const int e2 = 2 * err;
        if (e2 >= dy) { err += dy; x0 += sx; }
        if (e2 <= dx) { err += dx; y0 += sy; }
    }
}

// Elliptical arc, degrees clockwise from +x (screen y grows downwards):
// 0..180 is the lower half, 180..360 the upper half.
void Arc(MonoFrame& f, int cx, int cy, int rx, int ry, int a0, int a1, int w, bool ink = true) {
    // Polyline with segments about a quarter of the stroke width long: short
    // enough to look round, long enough for Stroke() to skip disk stamps.
    const int length = std::abs(a1 - a0) * std::max(rx, ry) * 314 / 18000;
    const int steps = std::max(8, length / std::max(2, w / 4));
    int px = 0, py = 0;
    for (int i = 0; i <= steps; ++i) {
        const double a = (a0 + (a1 - a0) * static_cast<double>(i) / steps) * kPi / 180.0;
        const int x = cx + static_cast<int>(std::lround(rx * std::cos(a)));
        const int y = cy + static_cast<int>(std::lround(ry * std::sin(a)));
        if (i > 0) Stroke(f, px, py, x, y, w, ink);
        px = x;
        py = y;
    }
}

// level < 16 dithers the fill (see BayerMask) instead of painting it solid.
void FillTriangle(MonoFrame& f, int x0, int y0, int x1, int y1, int x2, int y2, bool ink = true,
                  int level = 16) {
    const int xs[3] = {x0, x1, x2}, ys[3] = {y0, y1, y2};
    const int miny = Clamp(std::min({y0, y1, y2}), 0, kH - 1);
    const int maxy = Clamp(std::max({y0, y1, y2}), 0, kH - 1);
    for (int y = miny; y <= maxy; ++y) {
        float lo = 1e9f, hi = -1e9f;
        for (int e = 0; e < 3; ++e) {
            const int ax = xs[e], ay = ys[e], bx = xs[(e + 1) % 3], by = ys[(e + 1) % 3];
            if (y < std::min(ay, by) || y > std::max(ay, by)) continue;
            if (ay == by) {
                lo = std::min(lo, static_cast<float>(std::min(ax, bx)));
                hi = std::max(hi, static_cast<float>(std::max(ax, bx)));
                continue;
            }
            const float x = ax + static_cast<float>(y - ay) * (bx - ax) / static_cast<float>(by - ay);
            lo = std::min(lo, x);
            hi = std::max(hi, x);
        }
        if (lo > hi) continue;
        Span(f, static_cast<int>(std::ceil(lo)), static_cast<int>(std::floor(hi)), y, ink,
             level >= 16 ? kSolid : BayerMask(y, level));
    }
}

// Horizontal extent of a rounded rectangle on row py: [*l, *r], or false.
bool RoundRectRow(int py, int x, int y, int w, int h, int r, int* l, int* rt) {
    if (w <= 0 || h <= 0 || py < y || py >= y + h) return false;
    const int qy = Clamp(py, y + r, y + h - 1 - r), d = py - qy;
    const int hw = d == 0 ? r : HalfWidth(d, r, r);
    if (hw < 0) return false;
    *l = x + r - hw;
    *rt = x + w - 1 - r + hw;
    return true;
}

void FillRoundRect(MonoFrame& f, int x, int y, int w, int h, int r, bool ink = true) {
    for (int py = Clamp(y, 0, kH - 1); py < Clamp(y + h, 0, kH); ++py) {
        int l = 0, rt = 0;
        if (RoundRectRow(py, x, y, w, h, r, &l, &rt)) Span(f, l, rt, py, ink);
    }
}

void RoundRectRing(MonoFrame& f, int x, int y, int w, int h, int r, int t, bool ink = true) {
    for (int py = Clamp(y, 0, kH - 1); py < Clamp(y + h, 0, kH); ++py) {
        int l = 0, rt = 0, il = 0, irt = 0;
        if (!RoundRectRow(py, x, y, w, h, r, &l, &rt)) continue;
        if (!RoundRectRow(py, x + t, y + t, w - 2 * t, h - 2 * t, std::max(0, r - t), &il, &irt)) {
            Span(f, l, rt, py, ink);
        } else {
            Span(f, l, il - 1, py, ink);
            Span(f, irt + 1, rt, py, ink);
        }
    }
}

// Bayer-dithered rounded-rect mat band (e.g. celebratory 3-star certificate frame).
void RoundRectShadeRing(MonoFrame& f, int x, int y, int w, int h, int r, int t, int level) {
    for (int py = Clamp(y, 0, kH - 1); py < Clamp(y + h, 0, kH); ++py) {
        int l = 0, rt = 0, il = 0, irt = 0;
        if (!RoundRectRow(py, x, y, w, h, r, &l, &rt)) continue;
        const uint8_t mask = BayerMask(py, level);
        if (!RoundRectRow(py, x + t, y + t, w - 2 * t, h - 2 * t, std::max(0, r - t), &il, &irt)) {
            Span(f, l, rt, py, true, mask);
        } else {
            Span(f, l, il - 1, py, true, mask);
            Span(f, irt + 1, rt, py, true, mask);
        }
    }
}

// Tactile e-paper card plate with optional Playdate-style offset drop shadow.
void DrawCardPlate(MonoFrame& f, int x, int y, int w, int h, int r, int border,
                   int shadow_dx = 0, int shadow_dy = 0) {
    if (shadow_dx > 0 || shadow_dy > 0) {
        FillRoundRect(f, x + shadow_dx, y + shadow_dy, w, h, r, true);
    }
    FillRoundRect(f, x, y, w, h, r, false);
    RoundRectRing(f, x, y, w, h, r, border, true);
}

#include "parent_zh_font.inc"  // V10: dual-size 18x18 & 22x22 1-bit Bold Chinese typography

// Four-point twinkle star.
void Sparkle(MonoFrame& f, int cx, int cy, int r, bool ink = true) {
    const int k = std::max(1, r / 4);
    FillTriangle(f, cx, cy - r, cx - k, cy, cx + k, cy, ink);
    FillTriangle(f, cx, cy + r, cx - k, cy, cx + k, cy, ink);
    FillTriangle(f, cx - r, cy, cx, cy - k, cx, cy + k, ink);
    FillTriangle(f, cx + r, cy, cx, cy - k, cx, cy + k, ink);
}

// Bold "Z" for sleep bubbles.
void LetterZ(MonoFrame& f, int x, int y, int size, int w, bool ink = true) {
    Stroke(f, x, y, x + size, y, w, ink);
    Stroke(f, x + size, y, x, y + size, w, ink);
    Stroke(f, x, y + size, x + size, y + size, w, ink);
}

// Thick-stroked "?" that floats beside a curious pet.
void QuestionMark(MonoFrame& f, int cx, int cy, int r, int w) {
    Arc(f, cx, cy - r, r, r, 180, 400, w);
    const int bx = cx + static_cast<int>(std::lround(r * std::cos(40 * kPi / 180)));
    const int by = cy - r + static_cast<int>(std::lround(r * std::sin(40 * kPi / 180)));
    Stroke(f, bx, by, cx, cy + r / 2, w);
    Disk(f, cx, cy + r + w + 2, w / 2 + 1);
}

// ---- TuanTuan, the pet ---------------------------------------------------------
// A round tabby kitten. (cx, cy) is the head centre, scale is percent of the
// home size. Shapes are drawn back to front: ears, head, markings, face.

// Eye override for animation poses: Closed whatever the emotion (blink,
// asleep), WinkLeft closes only the viewer's left eye, Laugh is ^ ^ and
// Spiral is dizzy swirls.
enum class Eyes : uint8_t { ByEmotion, Closed, WinkLeft, Laugh, Spiral };

// Archimedean swirl from the centre out, about two turns.
void Spiral(MonoFrame& f, int cx, int cy, int r, int w) {
    int px = cx, py = cy;
    const int steps = 48;
    for (int i = 1; i <= steps; ++i) {
        const double a = i * 4.0 * kPi / steps;
        const double rr = r * static_cast<double>(i) / steps;
        const int x = cx + static_cast<int>(std::lround(rr * std::cos(a)));
        const int y = cy + static_cast<int>(std::lround(rr * std::sin(a)));
        Stroke(f, px, py, x, y, w);
        px = x;
        py = y;
    }
}

// halo: a white rim around head and ears so the outline stays visible on a
// black background.
void CatHead(MonoFrame& f, int cx, int cy, int scale, Emotion emotion,
             Eyes eyes = Eyes::ByEmotion, bool halo = false) {
    auto s = [scale](int d) { return d * scale / 100; };
    const int line = std::max(2, s(7));
    const int perk = emotion == Emotion::Listening ? s(24) : 0;  // ears up, listening
    if (halo) {
        for (int side : {-1, 1})
            FillTriangle(f, cx + side * s(130), cy - s(4), cx + side * s(106), cy - s(154) - perk,
                         cx + side * s(12), cy - s(88), false);
        FillEllipse(f, cx, cy, s(124) + 8, s(100) + 8, false);
    }

    // Ears: soft rounded-tip plush triangles with clean white margin around inner ear.
    const int tip_r = std::max(2, s(5));
    for (int side : {-1, 1}) {
        const int tx = cx + side * s(98), ty = cy - s(133) - perk;
        FillTriangle(f, cx + side * s(118), cy - s(10), tx, ty, cx + side * s(22), cy - s(84));
        Disk(f, tx - side * (tip_r / 2), ty + tip_r, tip_r);
        const int ix0 = cx + side * s(94), iy0 = cy - s(40), ix1 = cx + side * s(90),
                  iy1 = cy - s(104) - perk, ix2 = cx + side * s(48), iy2 = cy - s(76);
        FillTriangle(f, ix0, iy0, ix1, iy1, ix2, iy2, false);
        FillTriangle(f, ix0, iy0, ix1, iy1, ix2, iy2, true, 5);
    }
    Blob(f, cx, cy, s(124), s(100), line);

    // Tabby stripes on the forehead.
    const int stripe = std::max(2, s(8));
    Stroke(f, cx - s(22), cy - s(88), cx - s(16), cy - s(66), stripe);
    Stroke(f, cx, cy - s(92), cx, cy - s(64), stripe);
    Stroke(f, cx + s(22), cy - s(88), cx + s(16), cy - s(66), stripe);

    // Blush cheeks.
    Shade(f, cx - s(80), cy + s(36), s(22), s(13), 5);
    Shade(f, cx + s(80), cy + s(36), s(22), s(13), 5);

    // Whiskers reach past the cheeks.
    const int whisker = std::max(1, s(3));
    for (int side : {-1, 1}) {
        Stroke(f, cx + side * s(102), cy + s(20), cx + side * s(148), cy + s(11), whisker);
        Stroke(f, cx + side * s(102), cy + s(38), cx + side * s(148), cy + s(43), whisker);
    }

    // Eyes.
    const int ex = s(50), ey = cy + s(2);
    for (int side : {-1, 1}) {
        const int x = cx + side * ex;
        if (eyes == Eyes::Closed) {  // peaceful closed eyes
            Arc(f, x, ey - s(6), s(20), s(13), 15, 165, std::max(2, s(8)));
            continue;
        }
        if (eyes == Eyes::Laugh || (eyes == Eyes::WinkLeft && side < 0)) {  // ^
            Arc(f, x, ey + s(8), s(20), s(17), 195, 345, std::max(2, s(9)));
            continue;
        }
        if (eyes == Eyes::Spiral) {
            Spiral(f, x, ey, s(22), std::max(2, s(5)));
            continue;
        }
        switch (emotion) {
            case Emotion::Happy:  // ^ ^
                Arc(f, x, ey + s(8), s(20), s(17), 195, 345, std::max(2, s(9)));
                break;
            case Emotion::Sleepy:  // drowsy: half-lidded lines with lashes
                Arc(f, x, ey - s(4), s(20), s(14), 15, 165, std::max(2, s(8)));
                Stroke(f, cx + side * (ex + s(18)), ey + s(4), cx + side * (ex + s(26)), ey + s(12),
                       std::max(1, s(4)));
                break;
            case Emotion::Surprised:  // wide rings, small pupils
                Ring(f, x, ey, s(22), s(26), std::max(2, s(6)));
                Disk(f, x, ey, std::max(2, s(9)));
                break;
            case Emotion::Listening:  // big eyes glancing towards the raised ear
                FillEllipse(f, x, ey, s(20), s(24));
                Disk(f, x + s(8), ey - s(8), std::max(1, s(7)), false);
                Disk(f, x - s(5), ey + s(9), std::max(1, s(3)), false);
                break;
            case Emotion::Thinking:  // open rings, pupils looking up at the cloud
                Ring(f, x, ey, s(21), s(24), std::max(2, s(6)));
                Disk(f, x + s(5), ey - s(10), std::max(2, s(10)));
                break;
            case Emotion::Curious:  // big shiny eyes glancing up
            case Emotion::Neutral:
            default: {
                const bool curious = emotion == Emotion::Curious;
                FillEllipse(f, x, ey, s(curious ? 21 : 18), s(curious ? 25 : 22));
                Disk(f, x + s(curious ? 6 : -5), ey - s(curious ? 10 : 8), std::max(1, s(7)), false);
                Disk(f, x + s(curious ? -6 : 6), ey + s(8), std::max(1, s(3)), false);
                break;
            }
        }
    }

    // Nose: small rounded triangle.
    FillTriangle(f, cx - s(11), cy + s(24), cx + s(11), cy + s(24), cx, cy + s(35));
    Disk(f, cx, cy + s(27), std::max(1, s(5)));

    // Mouth.
    const int mw = std::max(2, s(5));
    if (emotion == Emotion::Surprised) {
        Ring(f, cx, cy + s(58), s(12), s(15), mw);
    } else if (emotion == Emotion::Happy) {
        // Open laughing mouth with a dithered tongue.
        for (int dy = 0; dy <= s(26); ++dy) {
            const int hw = HalfWidth(dy, s(22), s(26));
            Span(f, cx - hw, cx + hw, cy + s(42) + dy, true);
        }
        FillEllipse(f, cx, cy + s(60), s(12), s(7), false);
        Shade(f, cx, cy + s(60), s(12), s(7), 6);
        Arc(f, cx - s(11), cy + s(36), s(11), s(9), 0, 180, mw);
        Arc(f, cx + s(11), cy + s(36), s(11), s(9), 0, 180, mw);
    } else if (emotion == Emotion::Curious) {
        Ring(f, cx + s(6), cy + s(54), s(8), s(8), mw);
    } else if (emotion == Emotion::Speaking) {
        // Round open mouth with a dithered tongue, under the "w" lips.
        FillEllipse(f, cx, cy + s(56), s(17), s(16));
        FillEllipse(f, cx, cy + s(64), s(10), s(6), false);
        Shade(f, cx, cy + s(64), s(10), s(6), 6);
        Arc(f, cx - s(11), cy + s(36), s(11), s(9), 0, 180, mw);
        Arc(f, cx + s(11), cy + s(36), s(11), s(9), 0, 180, mw);
    } else if (emotion == Emotion::Thinking) {
        // Small pondering squiggle, a little off to the side.
        Arc(f, cx - s(2), cy + s(52), s(8), s(5), 180, 360, mw);
        Arc(f, cx + s(14), cy + s(52), s(8), s(5), 0, 180, mw);
    } else {
        // Classic cat "w" mouth.
        const int r = emotion == Emotion::Sleepy ? s(8) : s(11);
        Arc(f, cx - r, cy + s(35), r, s(9), 0, 180, mw);
        Arc(f, cx + r, cy + s(35), r, s(9), 0, 180, mw);
    }
}

// Expressive half-body poses for Game, Sound, Care, and Diary scenes so
// TuanTuan never floats as a disembodied head. All pixels stay strictly above
// SceneComposer::kGameRailTop (296) whenever cy <= 176.
enum class HalfBodyPose : uint8_t { PointRight, ChinThink, CheerUp, CupEar, CozyRest };

void DrawCutePaw(MonoFrame& f, int px, int py, int rx, int ry, int w, bool pads_top = false) {
    Blob(f, px, py, rx, ry, w);
    if (pads_top) {
        const int pad_r = std::max(2, rx * 20 / 100);
        for (int dx : {-rx * 44 / 100, 0, rx * 44 / 100}) {
            Disk(f, px + dx, py - ry * 36 / 100, pad_r);
        }
        FillEllipse(f, px, py + ry * 18 / 100, std::max(3, rx * 38 / 100),
                    std::max(2, ry * 28 / 100));
    } else {
        const int pad_w = std::max(2, w - 1);
        Stroke(f, px - rx * 30 / 100, py + ry * 28 / 100, px - rx * 30 / 100, py + ry - 1, pad_w);
        Stroke(f, px + rx * 30 / 100, py + ry * 28 / 100, px + rx * 30 / 100, py + ry - 1, pad_w);
    }
}

// Tapered plush quadratic-Bezier limb or tail: black outer contour pass followed
// by continuous white inner fill so limbs never look like parallel sticks.
void DrawPlushCurve(MonoFrame& f, int x0, int y0, int xm, int ym, int x1, int y1,
                    int r0, int r1, int stroke_w, bool knockout_start = false,
                    bool tabby_tip = false) {
    constexpr int kSteps = 18;
    auto eval = [&](int i, int& ox, int& oy, int& orad) {
        const double t = static_cast<double>(i) / static_cast<double>(kSteps);
        const double u = 1.0 - t;
        ox = static_cast<int>(std::lround(u * u * x0 + 2.0 * u * t * xm + t * t * x1));
        oy = static_cast<int>(std::lround(u * u * y0 + 2.0 * u * t * ym + t * t * y1));
        orad = std::max(2, static_cast<int>(std::lround(r0 + (r1 - r0) * t)));
    };
    for (int i = 0; i <= kSteps; ++i) {
        int x, y, r;
        eval(i, x, y, r);
        Disk(f, x, y, r + stroke_w, true);
    }
    for (int i = 0; i <= kSteps; ++i) {
        int x, y, r;
        eval(i, x, y, r);
        Disk(f, x, y, r, false);
    }
    if (knockout_start) {
        Disk(f, x0, y0, r0 + stroke_w, false);
    }
    if (tabby_tip) {
        // Cute shaded tabby tip cap on the plump tail end.
        int tx, ty, tr;
        eval(kSteps, tx, ty, tr);
        Shade(f, tx, ty, std::max(2, tr - 1), std::max(2, tr - 1), 6);
        int bx, by, br;
        eval(kSteps - 3, bx, by, br);
        Stroke(f, bx - br + 1, by, bx + br - 1, by, std::max(2, stroke_w - 1));
    }
}

void HalfBodyBehind(MonoFrame& f, int cx, int cy, int scale, HalfBodyPose pose,
                    int max_bottom = 285) {
    auto s = [scale](int d) { return d * scale / 100; };
    const int w = std::max(3, s(7));
    const int chest_y = cy + s(96);
    const int chest_rx = s(44);
    const int chest_ry = s(28);
    const int haunch_ry = std::max(14, s(34));
    const int haunch_y = std::min(cy + s(134), (max_bottom - 11) - haunch_ry);
    const int haunch_rx = s(58);
    const int body_bot = haunch_y + haunch_ry;
    const int mat_ry = std::min(std::max(5, s(9)), 7);
    const int mat_y = std::min(body_bot + 4, max_bottom - mat_ry);

    // 1. Soft two-tone halftone ground shadow strictly above kGameRailTop (296).
    FillEllipse(f, cx, mat_y, s(96), mat_ry, false);
    Shade(f, cx, mat_y, s(96), mat_ry, 4);
    Shade(f, cx, mat_y, s(62), std::max(3, mat_ry * 65 / 100), 7);

    // 2. Plump tapered curved kitten tail rising organically behind the left haunch.
    DrawPlushCurve(f, cx - s(46), haunch_y + s(8), cx - s(98), haunch_y + s(4),
                   cx - s(84), haunch_y - s(34), std::max(4, s(7)), std::max(6, s(11)),
                   std::max(3, s(5)), /*knockout_start=*/false, /*tabby_tip=*/true);

    // 3. Raised arms behind the head for CheerUp and CupEar poses (cleared outside head contour).
    if (pose == HalfBodyPose::CheerUp) {
        for (int side : {-1, 1}) {
            DrawPlushCurve(f, cx + side * s(36), chest_y + s(12),
                           cx + side * s(106), cy + s(60),
                           cx + side * s(130), cy - s(10),
                           std::max(5, s(11)), std::max(6, s(12)), w);
        }
    } else if (pose == HalfBodyPose::CupEar) {
        DrawPlushCurve(f, cx + s(36), chest_y + s(12),
                       cx + s(106), cy + s(56),
                       cx + s(126), cy - s(8),
                       std::max(5, s(11)), std::max(6, s(12)), w);
    }

    // 4. Classic Japanese picture-book A-line / pear-shaped seated kitten torso:
    //    narrow shoulders tucking smoothly under the cheeks, flaring into plump
    //    seated haunches. Outer black silhouette first, then continuous white fill.
    const int flank_y0 = chest_y;
    const int flank_y1 = haunch_y;
    FillEllipse(f, cx, chest_y, chest_rx + w, chest_ry + w, true);
    FillEllipse(f, cx, haunch_y, haunch_rx + w, haunch_ry + w, true);
    FillTriangle(f, cx - chest_rx - w, flank_y0, cx + chest_rx + w, flank_y0,
                 cx - haunch_rx - w, flank_y1, true);
    FillTriangle(f, cx + chest_rx + w, flank_y0, cx + haunch_rx + w, flank_y1,
                 cx - haunch_rx - w, flank_y1, true);

    FillEllipse(f, cx, chest_y, chest_rx, chest_ry, false);
    FillEllipse(f, cx, haunch_y, haunch_rx, haunch_ry, false);
    FillTriangle(f, cx - chest_rx, flank_y0, cx + chest_rx, flank_y0,
                 cx - haunch_rx, flank_y1, false);
    FillTriangle(f, cx + chest_rx, flank_y0, cx + haunch_rx, flank_y1,
                 cx - haunch_rx, flank_y1, false);

    // Soft dithered cream-tummy patch centered low on the belly (clean white chest above).
    Shade(f, cx, haunch_y + s(2), s(28), std::max(5, haunch_ry * 52 / 100), 3);
}

void HalfBodyFront(MonoFrame& f, int cx, int cy, int scale, HalfBodyPose pose,
                   bool draw_bell = true, int max_bottom = 285) {
    auto s = [scale](int d) { return d * scale / 100; };
    const int chest_y = cy + s(96);
    const int haunch_ry = std::max(14, s(34));
    const int haunch_y = std::min(cy + s(134), (max_bottom - 11) - haunch_ry);
    const int body_bot = haunch_y + haunch_ry;

    // 1. Snug curved collar & white-haloed round bell hugging cleanly under the chin.
    if (draw_bell) {
        Arc(f, cx, cy + s(66), s(46), s(28), 26, 154, std::max(3, s(5)));
        const int bell_r = std::max(5, s(12));
        const int bell_y = cy + s(97);
        Disk(f, cx, bell_y, bell_r + 2, false);
        Ring(f, cx, bell_y, bell_r, bell_r, std::max(2, s(4)));
        Stroke(f, cx - bell_r + 3, bell_y - 1, cx + bell_r - 3, bell_y - 1, std::max(2, s(3)));
        Disk(f, cx, bell_y + std::max(1, bell_r / 3), std::max(2, s(3)));
    }

    const int paw_w = std::max(3, s(6));
    const int paw_ry = std::max(6, s(12));
    const int rest_y = std::min(body_bot - std::max(1, s(2)), (max_bottom - 7) - paw_ry);

    // Helper for a cute seated front leg & paw with subtle vertical chest-leg contour.
    auto draw_seated_front_leg = [&](int side) {
        const int px = cx + side * s(24);
        // Subtle inward front-leg contour rising from the paw into the white belly.
        Stroke(f, cx + side * s(10), haunch_y + s(6), cx + side * s(12), rest_y - paw_ry + 2,
               std::max(2, s(4)));
        DrawCutePaw(f, px, rest_y, s(19), paw_ry, paw_w, false);
    };
    // Subtle tucked seated hind-paw peek on the outer haunch when that side's foreleg is raised.
    auto draw_tucked_hind_paw = [&](int side) {
        DrawCutePaw(f, cx + side * s(42), rest_y, s(17), std::max(5, s(11)), paw_w, false);
    };

    switch (pose) {
        case HalfBodyPose::CheerUp:
            for (int side : {-1, 1}) {
                draw_tucked_hind_paw(side);
                FillEllipse(f, cx + side * s(134), cy - s(16), s(20) + 2, s(21) + 2, false);
                DrawCutePaw(f, cx + side * s(134), cy - s(16), s(20), s(21), paw_w, true);
            }
            break;
        case HalfBodyPose::CupEar:
            draw_seated_front_leg(-1);
            draw_tucked_hind_paw(1);
            FillEllipse(f, cx + s(130), cy - s(12), s(19) + 2, s(20) + 2, false);
            DrawCutePaw(f, cx + s(130), cy - s(12), s(19), s(20), paw_w, true);
            for (int k = 1; k <= 2; ++k) {
                Arc(f, cx + s(138), cy - s(18), s(17) + k * s(12), s(21) + k * s(12), -42, 38,
                    std::max(2, s(5) - (k == 2)));
            }
            break;
        case HalfBodyPose::ChinThink:
            draw_tucked_hind_paw(-1);
            draw_seated_front_leg(1);
            // Left plush foreleg curved smoothly from left shoulder up to the chin.
            DrawPlushCurve(f, cx - s(36), chest_y + s(16),
                           cx - s(56), chest_y - s(6),
                           cx - s(26), cy + s(68),
                           std::max(5, s(11)), std::max(5, s(11)), paw_w,
                           /*knockout_start=*/true);
            DrawCutePaw(f, cx - s(24), cy + s(64), s(17), s(15), paw_w, false);
            break;
        case HalfBodyPose::PointRight:
            draw_seated_front_leg(-1);
            draw_tucked_hind_paw(1);
            // Right plush waving foreleg curving seamlessly out of the right shoulder
            // (knockout_start merges white chest into arm with zero stick-on seam).
            DrawPlushCurve(f, cx + s(36), chest_y + s(14),
                           cx + s(76), chest_y + s(8),
                           cx + s(102), cy + s(78),
                           std::max(5, s(11)), std::max(6, s(13)), paw_w,
                           /*knockout_start=*/true);
            DrawCutePaw(f, cx + s(104), cy + s(74), s(19), s(18), paw_w, true);
            break;
        case HalfBodyPose::CozyRest:
            draw_seated_front_leg(-1);
            draw_seated_front_leg(1);
            break;
    }
}

// Smooth analytical heart: C1-continuous lobes into convex lower taper (zero side notches).
void Heart(MonoFrame& f, int cx, int cy, int r, bool ink = true) {
    if (r <= 0) return;
    const int rl = std::max(2, r * 52 / 100);
    const int off = std::max(1, r - rl);
    for (int dy = -rl; dy <= 0; ++dy) {
        const int hw = HalfWidth(dy, rl, rl);
        if (hw < 0) continue;
        Span(f, cx - off - hw, cx - off + hw, cy + dy, ink);
        Span(f, cx + off - hw, cx + off + hw, cy + dy, ink);
    }
    const int bot = std::max(3, r * 126 / 100);
    for (int dy = 1; dy <= bot; ++dy) {
        const double t = static_cast<double>(dy) / static_cast<double>(bot);
        const double frac = std::pow(1.0 - t, 0.68) * (1.0 + 0.16 * t);
        const int hw = Clamp(static_cast<int>(std::lround(r * frac)), 0, r);
        Span(f, cx - hw, cx + hw, cy + dy, ink);
    }
}

void ShinyHeart(MonoFrame& f, int cx, int cy, int r) {
    Heart(f, cx, cy, r, true);
    if (r >= 18) {
        Arc(f, cx - r * 46 / 100, cy - r * 2 / 100, std::max(3, r * 26 / 100),
            std::max(3, r * 24 / 100), 198, 258, std::max(2, r / 14), false);
    }
}

// Good-morning stretch (ScenePose::Sunrise): both plush arms up beside the head.
// Arms go behind the head, the paws are drawn on top of it.
void StretchArms(MonoFrame& f, int cx, int cy) {
    for (int side : {-1, 1}) {
        DrawPlushCurve(f, cx + side * 56, cy + 120,
                       cx + side * 124, cy + 54,
                       cx + side * 152, cy - 30,
                       15, 16, 7);
    }
}

void StretchPaws(MonoFrame& f, int cx, int cy) {
    for (int side : {-1, 1}) {
        const int px = cx + side * 156, py = cy - 42;
        FillEllipse(f, px, py, 31, 33, false);
        DrawCutePaw(f, px, py, 28, 30, 6, /*pads_top=*/true);
        // Little "stretch" lines above the paws.
        Arc(f, px, py, 50, 50, side < 0 ? 215 : 285, side < 0 ? 255 : 325, 5);
    }
}

// Good-morning sky (V3-04), top-left corner: a sun whose white halo clears
// the night twinkles. Rising: a cloud hides its lower half, short rays and
// sleepy eyes. Risen: rays all around and a smile.
void MorningSun(MonoFrame& f, bool risen) {
    const int cx = 132, cy = 140, r = 40;
    FillEllipse(f, cx, cy, 92, 88, false);
    const int rays = 12;
    for (int i = 0; i < rays; ++i) {
        const double a = (i * 360.0 / rays + 15) * kPi / 180.0;
        if (!risen && std::sin(a) > -0.2) continue;  // behind the cloud
        const int r0 = r + 12, r1 = r + (risen ? 40 : 26);
        Stroke(f, cx + static_cast<int>(std::lround(r0 * std::cos(a))),
               cy + static_cast<int>(std::lround(r0 * std::sin(a))),
               cx + static_cast<int>(std::lround(r1 * std::cos(a))),
               cy + static_cast<int>(std::lround(r1 * std::sin(a))), 7);
    }
    Blob(f, cx, cy, r, r, 6);
    Shade(f, cx, cy, r - 8, r - 8, 3);
    if (risen) {
        for (int side : {-1, 1}) Disk(f, cx + side * 14, cy - 6, 5);
        Arc(f, cx, cy + 4, 16, 12, 20, 160, 5);
    } else {
        for (int side : {-1, 1}) Arc(f, cx + side * 14, cy - 10, 9, 6, 15, 165, 4);
    }
    if (risen) return;
    // Cloud: dark bumps first, then the white inside, so only the outer
    // outline remains.
    const int bumps[][4] = {{-34, 26, 36, 24}, {14, 18, 40, 30}, {52, 34, 30, 20}, {-4, 42, 70, 20}};
    for (const auto& b : bumps) FillEllipse(f, cx + b[0], cy + b[1], b[2] + 6, b[3] + 6);
    for (const auto& b : bumps) FillEllipse(f, cx + b[0], cy + b[1], b[2], b[3], false);
}

// Thought cloud: overlapping lobes with one shared outline, three dots inside.
void ThoughtCloud(MonoFrame& f, int cx, int cy, bool dots = true) {
    static const int kLobes[][3] = {{-34, 6, 19}, {-13, -8, 22}, {13, -10, 21}, {34, 5, 18},
                                    {0, 11, 21}};
    for (const auto& l : kLobes) Disk(f, cx + l[0], cy + l[1], l[2] + 4);
    for (const auto& l : kLobes) Disk(f, cx + l[0], cy + l[1], l[2], false);
    if (dots)
        for (int i = -1; i <= 1; ++i) Disk(f, cx + i * 18, cy + 3, 5);
}

// Lightning bolt, h pixels tall around (cx, cy): two slanted triangles (the
// status band's charging mark, scaled). wide is the width in percent of
// that mark; negative mirrors it (top tip on the left). level < 16 dithers.
void Bolt(MonoFrame& f, int cx, int cy, int h, bool ink = true, int level = 16,
          int wide = 100) {
    auto k = [h](int d) { return d * h / 32; };
    auto w = [h, wide](int d) { return d * h * wide / 3200; };
    FillTriangle(f, cx + w(7), cy - k(16), cx - w(7), cy + k(2), cx + w(4), cy + k(2), ink,
                 level);
    FillTriangle(f, cx - w(4), cy - k(3), cx + w(9), cy - k(3), cx - w(5), cy + k(16), ink,
                 level);
}

// V3-05 "eating electricity" (ScenePose::Charging): the left arm holds up
// a chunky outlined bolt like an ice lolly, a bite out of the side facing
// the mouth, zaps around it. The arm goes behind the head.
void ChargingArm(MonoFrame& f, int cx, int cy) {
    DrawPlushCurve(f, cx - 58, cy + 122,
                   cx - 122, cy + 104,
                   cx - 164, cy + 56,
                   15, 15, 7);
}

void ChargingSnack(MonoFrame& f, int cx, int cy) {
    // In the free space left of the head; its lower tip sits on the paw.
    const int bx = cx - 192, by = cy - 28, wide = -150;
    Bolt(f, bx, by, 118, false, 16, wide);  // white rim over the background
    Bolt(f, bx, by, 100, true, 16, wide);
    Bolt(f, bx, by + 1, 62, false, 16, wide);
    Bolt(f, bx, by + 1, 62, true, 5, wide);
    Disk(f, bx + 6, by - 26, 10, false);  // the bite
    const int px = cx - 168, py = cy + 52;
    FillEllipse(f, px, py, 29, 25, false);
    DrawCutePaw(f, px, py, 26, 22, 6, /*pads_top=*/true);
    Sparkle(f, bx + 66, by - 62, 9);  // zaps
    Sparkle(f, bx - 62, by + 56, 9);
}

// V3-05 yawn (ScenePose::Yawn): a wide open mouth with a dithered tongue
// over the "w" lips, and a thought bubble with an almost empty battery.
void YawnMouth(MonoFrame& f, int cx, int cy) {
    FillEllipse(f, cx, cy + 58, 20, 26);
    FillEllipse(f, cx, cy + 72, 12, 8, false);
    Shade(f, cx, cy + 72, 12, 8, 6);
}

void BatteryBubble(MonoFrame& f, int cx, int cy) {
    // Where the thinking cloud goes: below the status band (y >= 40).
    Ring(f, cx + 128, cy - 50, 7, 7, 4);
    Ring(f, cx + 148, cy - 72, 10, 10, 4);
    ThoughtCloud(f, cx + 226, cy - 76, /*dots=*/false);
    const int bx = cx + 222, by = cy - 74;
    RoundRectRing(f, bx - 26, by - 12, 48, 26, 5, 4);
    FillRoundRect(f, bx + 22, by - 5, 5, 12, 1);  // terminal nub
    FillRoundRect(f, bx - 20, by - 6, 7, 14, 1);  // one last bar
}

// V4-03 life-tip bubbles (ScenePose::TipHot / TipCold): the thought cloud
// below the status band holds a glass of water or a coat.
void TipBubble(MonoFrame& f, int cx, int cy, bool hot) {
    Ring(f, cx + 128, cy - 50, 7, 7, 4);
    Ring(f, cx + 148, cy - 72, 10, 10, 4);
    ThoughtCloud(f, cx + 226, cy - 76, /*dots=*/false);
    const int bx = cx + 222, by = cy - 74;
    if (hot) {  // glass with water and a handle
        Ring(f, bx + 22, by + 2, 9, 9, 4);
        FillRoundRect(f, bx - 16, by - 20, 36, 40, 5);
        FillRoundRect(f, bx - 11, by - 16, 26, 32, 3, false);
        FillRoundRect(f, bx - 11, by - 3, 26, 19, 2);  // the water
        Sparkle(f, bx + 2, by - 11, 4, false);
    } else {  // coat: outlined sleeves and body, zip, collar
        for (int side : {-1, 1}) {
            Stroke(f, bx + side * 14, by - 8, bx + side * 31, by + 8, 14);
            Stroke(f, bx + side * 14, by - 8, bx + side * 31, by + 8, 7, false);
        }
        FillRoundRect(f, bx - 18, by - 14, 36, 38, 5);
        FillRoundRect(f, bx - 14, by - 10, 28, 30, 3, false);
        Stroke(f, bx, by - 4, bx, by + 20, 3);   // zip
        FillTriangle(f, bx - 11, by - 14, bx + 11, by - 14, bx, by - 1);  // collar
    }
}

// Sweat drops (hot) / shiver lines (cold) beside the head.
void TipFace(MonoFrame& f, int cx, int cy, bool hot) {
    if (hot) {
        for (int side : {-1, 1}) {
            const int dx = cx + side * 128, dy = cy - 46;
            FillTriangle(f, dx, dy - 22, dx - 9, dy, dx + 9, dy);
            Disk(f, dx, dy + 2, 9);
        }
    } else {
        for (int side : {-1, 1})
            for (int i = 0; i < 2; ++i)
                Arc(f, cx + side * (142 + i * 16), cy - 10, 26, 44, side < 0 ? 150 : -30,
                    side < 0 ? 210 : 30, 5);
    }
}

// Sitting pose for the home screen: cohesive A-line plush pear body, curved
// tabby-tipped left tail (x >= 248), rounded toe-bean front paws, collar bell,
// head, and animation pose overlays (strictly above y = kRailTop - 2 = 378).
void SittingCat(MonoFrame& f, int cx, int cy, Emotion emotion, ScenePose pose,
                bool draw_bell = true) {
    // Battery poses bring their own face and no expression ornaments.
    const bool charging = pose == ScenePose::Charging, yawn = pose == ScenePose::Yawn;
    const bool tip_hot = pose == ScenePose::TipHot, tip_cold = pose == ScenePose::TipCold;
    if (tip_hot || tip_cold) emotion = Emotion::Neutral;  // the bubble speaks, no ornaments
    if (charging) emotion = Emotion::Happy;
    if (yawn) emotion = Emotion::Neutral;

    const int w = 7;
    const int chest_y = cy + 100;   // 258: tucks cleanly under chin
    const int chest_rx = 66, chest_ry = 38;
    const int haunch_y = cy + 162;  // 320: bottom 320 + 44 + 7 = 371 < 378
    const int haunch_rx = 94, haunch_ry = 44;

    // 1. Curved tabby-tipped plush tail rising organically on the open side (flips right when Charging raises left arm).
    const int tail_side = charging ? 1 : -1;
    DrawPlushCurve(f, cx + tail_side * 76, haunch_y + 12,
                   cx + tail_side * 134, haunch_y + 10,
                   cx + tail_side * 122, haunch_y - 44,
                   10, 15, 6, /*knockout_start=*/false, /*tabby_tip=*/true);

    // 2. Raised plush Bezier arms behind the torso/head.
    const bool wave = pose == ScenePose::Wave || pose == ScenePose::Morning;
    if (wave) {
        DrawPlushCurve(f, cx + 58, chest_y + 24,
                       cx + 122, chest_y + 12,
                       cx + 154, cy + 58,
                       14, 15, 7);
    }
    const bool stretch = pose == ScenePose::Sunrise;
    if (stretch) StretchArms(f, cx, cy);
    const bool listening = emotion == Emotion::Listening && !wave && !stretch;
    if (listening) {  // plush arm up beside the perked ear, clear of cheek/whiskers
        DrawPlushCurve(f, cx + 62, chest_y + 18,
                       cx + 138, cy + 56,
                       cx + 156, cy - 18,
                       15, 16, 7);
    }
    if (charging) ChargingArm(f, cx, cy);

    // 3. Classic picture-book A-line / pear-shaped seated kitten torso.
    FillEllipse(f, cx, chest_y, chest_rx + w, chest_ry + w, true);
    FillEllipse(f, cx, haunch_y, haunch_rx + w, haunch_ry + w, true);
    FillTriangle(f, cx - chest_rx - w, chest_y, cx + chest_rx + w, chest_y,
                 cx - haunch_rx - w, haunch_y, true);
    FillTriangle(f, cx + chest_rx + w, chest_y, cx + haunch_rx + w, haunch_y,
                 cx - haunch_rx - w, haunch_y, true);

    FillEllipse(f, cx, chest_y, chest_rx, chest_ry, false);
    FillEllipse(f, cx, haunch_y, haunch_rx, haunch_ry, false);
    FillTriangle(f, cx - chest_rx, chest_y, cx + chest_rx, chest_y,
                 cx - haunch_rx, haunch_y, false);
    FillTriangle(f, cx + chest_rx, chest_y, cx + haunch_rx, haunch_y,
                 cx - haunch_rx, haunch_y, false);

    // Warm dotted tummy bib centered low on the belly.
    Shade(f, cx, haunch_y + 4, 46, 26, 3);

    // 4. Head.
    const bool dizzy = pose == ScenePose::Dizzy1 || pose == ScenePose::Dizzy2;
    Eyes eyes = Eyes::ByEmotion;
    if (pose == ScenePose::Blink || stretch || yawn) eyes = Eyes::Closed;
    if (charging) eyes = Eyes::Laugh;
    if (pose == ScenePose::Wave) eyes = Eyes::WinkLeft;
    if (pose == ScenePose::Giggle) eyes = Eyes::Laugh;
    if (dizzy) eyes = Eyes::Spiral;
    // Stretching TuanTuan yawns: the round "O" mouth.
    CatHead(f, cx, cy, 100, stretch ? Emotion::Surprised : emotion, eyes);

    // 5. Rounded front paws with toe-bean pads resting gently on the ground shadow (y <= 374 < 378).
    const int rest_y = cy + 198;  // 356, bottom 356 + 18 = 374 < 378
    const bool left_raised = stretch || charging;
    const bool right_raised = wave || stretch || listening;
    if (!left_raised) {
        Stroke(f, cx - 19, haunch_y + 14, cx - 22, rest_y - 16, 4);
        DrawCutePaw(f, cx - 38, rest_y, 26, 18, 6, /*pads_top=*/true);
    } else {
        DrawCutePaw(f, cx - 64, rest_y, 22, 15, 6, /*pads_top=*/false);
    }
    if (!right_raised) {
        Stroke(f, cx + 19, haunch_y + 14, cx + 22, rest_y - 16, 4);
        DrawCutePaw(f, cx + 38, rest_y, 26, 18, 6, /*pads_top=*/true);
    } else {
        DrawCutePaw(f, cx + 64, rest_y, 22, 15, 6, /*pads_top=*/false);
    }

    // 6. Snug curved collar & centered double-ring bell when no neck accessory is worn.
    if (draw_bell) {
        Arc(f, cx, cy + 74, 62, 34, 24, 156, 6);
        const int bell_r = 16;
        const int bell_y = cy + 112;
        Disk(f, cx, bell_y, bell_r + 3, false);
        Ring(f, cx, bell_y, bell_r, bell_r, 4);
        Ring(f, cx, bell_y, bell_r - 5, bell_r - 5, 2);
        Stroke(f, cx - bell_r + 5, bell_y - 1, cx + bell_r - 5, bell_y - 1, 3);
        Disk(f, cx, bell_y + 5, 3);
    }

    if (stretch) StretchPaws(f, cx, cy);
    if (charging) ChargingSnack(f, cx, cy);
    if (yawn) {
        YawnMouth(f, cx, cy);
        BatteryBubble(f, cx, cy);
    }
    if (tip_hot || tip_cold) {
        TipFace(f, cx, cy, tip_hot);
        TipBubble(f, cx, cy, tip_hot);
    }
    if (pose == ScenePose::Giggle) {  // wobble lines on both sides of the head
        for (int side : {-1, 1})
            for (int i = 0; i < 2; ++i)
                Arc(f, cx + side * (142 + i * 16), cy - 10, 26, 44, side < 0 ? 150 : -30,
                    side < 0 ? 210 : 30, 5);
    }
    if (dizzy) {  // stars on a dashed orbit over the head; frames alternate
        const int ox = cx, oy = cy - 112, rx = 132, ry = 26;
        for (int deg = 0; deg < 360; deg += 30) Arc(f, ox, oy, rx, ry, deg, deg + 16, 3);
        const int turn = pose == ScenePose::Dizzy1 ? 20 : 80;
        for (int i = 0; i < 3; ++i) {
            const double a = (turn + i * 120) * kPi / 180.0;
            const int sx = ox + static_cast<int>(std::lround(rx * std::cos(a)));
            const int sy = oy + static_cast<int>(std::lround(ry * std::sin(a)));
            Sparkle(f, sx, sy, 20);
        }
    }
    if (wave) {  // plush paw pads up, with motion lines
        const int px = cx + 144, py = cy + 46;
        FillEllipse(f, px, py, 31, 33, false);
        DrawCutePaw(f, px, py, 28, 30, 6, /*pads_top=*/true);
        Arc(f, px, py, 48, 48, -70, -20, 5);
        Arc(f, px, py, 62, 62, -66, -24, 5);
    }
    if (listening) {  // plush paw cupped at the ear, sound waves coming in
        const int px = cx + 148, py = cy - 28;
        FillEllipse(f, px, py, 33, 36, false);
        DrawCutePaw(f, px, py, 30, 33, 6, /*pads_top=*/true);
        for (int i = 0; i < 3; ++i) Arc(f, px, py, 58 + i * 20, 62 + i * 20, -40, 40, 6);
    }
    if (emotion == Emotion::Thinking) {  // bubbles rising to a thought cloud
        // The cloud stays below the status band's right box (y >= 40).
        Ring(f, cx + 128, cy - 50, 7, 7, 4);
        Ring(f, cx + 148, cy - 72, 10, 10, 4);
        ThoughtCloud(f, cx + 226, cy - 76);
    }
    if (emotion == Emotion::Speaking) {  // sound arcs spreading from the mouth
        for (int r : {166, 190}) {
            Arc(f, cx, cy + 56, r, r, -20, 20, 7);
            Arc(f, cx, cy + 56, r, r, 160, 200, 7);
        }
    }
    if (pose == ScenePose::Hearts1) Heart(f, cx + 150, cy - 64, 16);
    if (pose == ScenePose::Hearts2) {
        Heart(f, cx + 168, cy - 110, 26);
        Heart(f, cx + 136, cy - 40, 12);
        Heart(f, cx - 166, cy - 86, 16);
    }
    if (emotion == Emotion::Curious) QuestionMark(f, cx + 168, cy - 96, 20, 9);
    if (emotion == Emotion::Surprised) {
        Stroke(f, cx - 150, cy - 110, cx - 136, cy - 82, 8);
        Stroke(f, cx - 176, cy - 82, cx - 152, cy - 66, 8);
        Stroke(f, cx + 150, cy - 110, cx + 136, cy - 82, 8);
        Stroke(f, cx + 176, cy - 82, cx + 152, cy - 66, 8);
    }
    if (emotion == Emotion::Sleepy) {
        LetterZ(f, cx + 160, cy - 80, 22, 6);
        LetterZ(f, cx + 196, cy - 120, 30, 7);
    }
}

// ---- Home action rail -----------------------------------------------------------

// Rail icons: bold strokes centred on (cx, cy); `ink` false draws them
// white for the selected (black) card.
void RailIcon(MonoFrame& f, int slot, int cx, int cy, bool ink) {
    switch (slot) {
        case 0:  // Chat: oversized plump speech bubble with three bold dots
            RoundRectRing(f, cx - 42, cy - 28, 84, 50, 17, 6, ink);
            FillTriangle(f, cx - 26, cy + 16, cx - 6, cy + 16, cx - 30, cy + 30, ink);
            FillTriangle(f, cx - 21, cy + 15, cx - 10, cy + 15, cx - 24, cy + 22, !ink);
            for (int i = -1; i <= 1; ++i) Disk(f, cx + i * 20, cy - 3, 7, ink);
            break;
        case 1:  // Story: wide open hardcover book (clean left margin & (180, 400) black!)
            for (int side : {-1, 1}) {
                Stroke(f, cx, cy - 20, cx + side * 21, cy - 28, 6, ink);
                Stroke(f, cx + side * 21, cy - 28, cx + side * 42, cy - 22, 6, ink);
                Stroke(f, cx + side * 42, cy - 22, cx + side * 42, cy + 24, 6, ink);
                Stroke(f, cx + side * 42, cy + 24, cx + side * 21, cy + 19, 6, ink);
                Stroke(f, cx + side * 21, cy + 19, cx, cy + 27, 6, ink);
                for (int i = 0; i < 3; ++i)
                    Stroke(f, cx + side * 11, cy - 10 + i * 10, cx + side * 31, cy - 12 + i * 10, 4,
                           ink);
            }
            Stroke(f, cx, cy - 20, cx, cy + 27, 6, ink);
            break;
        case 2:  // Game: oversized chunky die showing five (right wall covers x=400, y=425)
            RoundRectRing(f, cx - 32, cy - 29, 64, 58, 15, 6, ink);
            for (int dx : {-14, 14})
                for (int dy : {-13, 13}) Disk(f, cx + dx, cy + dy, 6, ink);
            Disk(f, cx, cy, 6, ink);
            break;
        case 3:  // Feed: plump fish (clear of both left border and vertical label, (500,400) black)
            Ring(f, cx - 10, cy, 31, 21, 6, ink);
            FillTriangle(f, cx + 16, cy, cx + 42, cy - 21, cx + 42, cy + 21, ink);
            Disk(f, cx - 24, cy - 5, 5, ink);
            Arc(f, cx - 2, cy, 11, 15, -60, 60, 4, ink);
            break;
        case 4:  // Sleep: bold crescent moon and twinkling stars
            Disk(f, cx - 9, cy + 1, 28, ink);
            Disk(f, cx + 6, cy - 8, 22, !ink);
            Sparkle(f, cx + 26, cy - 20, 10, ink);
            Sparkle(f, cx + 33, cy + 14, 7, ink);
            break;
        default:
            break;
    }
}

void ActionRail(MonoFrame& f, uint8_t selection) {
    static constexpr const char* kHomeRailLabels[5] = {"对话", "绘本", "游戏", "照顾", "晚安"};
    static constexpr int kIconOffsetX[5] = {60, 63, 52, 62, 58};
    static constexpr int kIconCenterY[5] = {429, 432, 429, 429, 429};
    static constexpr int kTextOffsetX[5] = {125, 128, 118, 128, 125};
    const int top = SceneComposer::kRailTop, slot_w = SceneComposer::kRailSlotWidth;
    for (int slot = 0; slot < 5; ++slot) {
        const int base = slot * slot_w;
        const int x = base + 8, y = top + 6, w = slot_w - 16, h = 86;
        const bool selected = slot == selection;
        if (selected) {
            // Embossed tactile keycap: inverted black fill + crisp inner white hairline
            // (keeps (base + 20, 400) solid black for selection invariants).
            FillRoundRect(f, x, y, w, h, 18);
            RoundRectRing(f, x + 4, y + 4, w - 8, h - 8, 14, 2, false);
        } else {
            DrawCardPlate(f, x, y, w, h, 18, 3, 3, 3);
        }
        // Left: clean icon with breathing room; Right: bold 22x22 vertical label.
        RailIcon(f, slot, base + kIconOffsetX[slot], kIconCenterY[slot], !selected);
        DrawZhVertical(f, base + kTextOffsetX[slot], 429, kHomeRailLabels[slot], !selected, 4,
                       ZhSize::Large);
    }
}

// ---- Status band (V2-05) ---------------------------------------------------------
// No fonts on the device: numbers are chunky seven-segment digits built from
// solid rectangles; icons are strokes, disks and rings. Everything stays in
// the two SceneComposer status boxes, so a status change is a small partial
// refresh that never touches the pet or the rail.

void FillRect(MonoFrame& f, int x, int y, int w, int h, bool ink = true) {
    for (int py = std::max(y, 0); py < std::min(y + h, kH); ++py) Span(f, x, x + w - 1, py, ink);
}

constexpr uint8_t kSegA = 0x40, kSegB = 0x20, kSegC = 0x10, kSegD = 0x08, kSegE = 0x04,
                  kSegF = 0x02, kSegG = 0x01;  // a top, clockwise, g middle
constexpr uint8_t kDigitSegments[10] = {0x7E, 0x30, 0x6D, 0x79, 0x33,
                                        0x5B, 0x5F, 0x70, 0x7F, 0x7B};
constexpr int kDigitW = 18, kDigitH = 30, kSegT = 5, kStatusY = 5;

void SevenSegment(MonoFrame& f, int x, int y, uint8_t segments, int w = kDigitW,
                  bool ink = true) {
    const int h = kDigitH, t = kSegT, half = h / 2;
    if (segments & kSegA) FillRect(f, x, y, w, t, ink);
    if (segments & kSegB) FillRect(f, x + w - t, y, t, half + 1, ink);
    if (segments & kSegC) FillRect(f, x + w - t, y + half, t, h - half, ink);
    if (segments & kSegD) FillRect(f, x, y + h - t, w, t, ink);
    if (segments & kSegE) FillRect(f, x, y + half, t, h - half, ink);
    if (segments & kSegF) FillRect(f, x, y, t, half + 1, ink);
    if (segments & kSegG) FillRect(f, x, y + half - t / 2, w, t, ink);
}

void Digit(MonoFrame& f, int x, int y, int value, bool ink = true) {
    SevenSegment(f, x, y, kDigitSegments[Clamp(value, 0, 9)], kDigitW, ink);
}

// Left box: HH:MM, quiet-hours moon, Wi-Fi.
void StatusLeft(MonoFrame& f, const StatusBar& s) {
    if (s.hour < 24 && s.minute < 60) {
        Digit(f, 14, kStatusY, s.hour / 10);
        Digit(f, 37, kStatusY, s.hour % 10);
        FillRect(f, 60, kStatusY + 7, kSegT, kSegT);
        FillRect(f, 60, kStatusY + 18, kSegT, kSegT);
        Digit(f, 71, kStatusY, s.minute / 10);
        Digit(f, 94, kStatusY, s.minute % 10);
    }
    if (s.quiet) {  // crescent moon
        Disk(f, 136, 20, 13);
        Disk(f, 143, 14, 11, false);
    } else if (s.hands_free) {  // V23: mini mic-wave icon when direct hands-free talk is armed
        FillRoundRect(f, 129, 10, 8, 13, 4);
        Arc(f, 133, 18, 7, 7, 0, 180, 2);
        FillRect(f, 132, 25, 2, 5);
        FillRect(f, 128, 30, 10, 2);
        Arc(f, 139, 17, 6, 6, -45, 45, 2);
        Arc(f, 140, 17, 11, 11, -45, 45, 2);
    }
    if (s.network != NetworkState::Unknown) {
        const int cx = 190, cy = 32;
        Disk(f, cx, cy - 2, 3);
        for (int r : {9, 16, 23}) Arc(f, cx, cy, r, r, 225, 315, 4);
        if (s.network == NetworkState::Offline) {  // struck through
            Stroke(f, 172, 8, 208, 34, 9, false);
            Stroke(f, 172, 8, 208, 34, 4);
        }
    }
    if (s.parent_request) {  // D5: an envelope, a request waits for the parent
        RoundRectRing(f, 216, 11, 28, 20, 3, 3);
        Stroke(f, 218, 13, 230, 23, 3);
        Stroke(f, 242, 13, 230, 23, 3);
    } else if (s.link_repair) {  // the home server link needs pairing again
        Ring(f, 230, 21, 13, 13, 3);
        Stroke(f, 224, 15, 236, 27, 3);
        Stroke(f, 236, 15, 224, 27, 3);
    }
}

// Right box: temperature in degC, charging bolt, battery with four bars.
void StatusRight(MonoFrame& f, const StatusBar& s) {
    const int temp = s.temp_c;
    if (s.temp_c != StatusBar::kNoTemp && temp >= -9 && temp <= 99) {
        if (temp < 0) SevenSegment(f, 638, kStatusY, kSegG);
        else if (temp >= 10) Digit(f, 638, kStatusY, temp / 10);
        Digit(f, 661, kStatusY, std::abs(temp) % 10);
        Ring(f, 690, kStatusY + 5, 5, 5, 2);                               // degree
        SevenSegment(f, 699, kStatusY, kSegA | kSegD | kSegE | kSegF, 14);  // C
    }
    if (s.battery_bars > StatusBar::kBatteryBars) return;
    RoundRectRing(f, 744, 7, 42, 26, 4, 3);
    FillRect(f, 786, 14, 4, 12);  // terminal nub
    for (int i = 0; i < s.battery_bars; ++i) FillRect(f, 749 + i * 9, 12, 7, 16);
    if (s.charging) {
        FillTriangle(f, 734, 4, 720, 22, 731, 22);
        FillTriangle(f, 723, 17, 736, 17, 722, 36);
    }
}

void StatusBand(MonoFrame& f, const StatusBar& status) {
    StatusLeft(f, status);
    StatusRight(f, status);
}

// ---- Parent menu (V3-06) ---------------------------------------------------------
// One row per ParentItem under a header (gear = settings, house = a long
// press goes home). Still no text: an icon names each row, times are
// seven-segment HH:MM, volumes ten rising bars, switches a pill with a knob.
// The highlighted row has a thick frame; the row being edited turns black
// with white content and up/down arrows (the dial changes the value).

constexpr int kParentRowTop = 72, kParentRowH = 45, kParentValueX = 150;

// HH:MM from minutes after midnight, digits 30 px tall around row centre cy.
void ClockDigits(MonoFrame& f, int x, int cy, uint16_t minute, bool ink) {
    const int y = cy - kDigitH / 2, hour = (minute / 60) % 24, mins = minute % 60;
    Digit(f, x, y, hour / 10, ink);
    Digit(f, x + 23, y, hour % 10, ink);
    FillRect(f, x + 46, y + 7, kSegT, kSegT, ink);
    FillRect(f, x + 46, y + 18, kSegT, kSegT, ink);
    Digit(f, x + 57, y, mins / 10, ink);
    Digit(f, x + 80, y, mins % 10, ink);
}

// Ten bars rising left to right; filled up to pct (steps of 10 %).
// Kept <= 25 px tall so bars always keep >= 6 px breathing room inside the 37 px focus pill.
void VolumeBars(MonoFrame& f, int x, int cy, uint8_t pct, bool ink) {
    const int filled = Clamp(pct / 10, 0, 10);
    for (int i = 0; i < 10; ++i) {
        const int h = 7 + i * 2, bx = x + i * 28, by = cy + 12 - h;
        if (i < filled) {
            FillRoundRect(f, bx, by, 18, h, 3, ink);
        } else {  // empty bar: crisp rounded outline
            RoundRectRing(f, bx, by, 18, h, 3, 2, ink);
        }
    }
}

void Switch(MonoFrame& f, int x, int cy, bool on, bool ink) {
    if (on) {
        FillRoundRect(f, x, cy - 18, 96, 36, 18, ink);
        Disk(f, x + 78, cy, 12, !ink);
    } else {
        RoundRectRing(f, x, cy - 18, 96, 36, 18, 4, ink);
        Disk(f, x + 18, cy, 10, ink);
    }
}

void Speaker(MonoFrame& f, int cx, int cy, bool ink) {
    FillRect(f, cx - 20, cy - 7, 10, 14, ink);
    FillTriangle(f, cx - 10, cy - 7, cx + 2, cy - 16, cx + 2, cy + 16, ink);
    FillTriangle(f, cx - 10, cy - 7, cx - 10, cy + 7, cx + 2, cy + 16, ink);
}

// Sun ray at `deg` degrees (clockwise from +x), from radius r0 to r1.
void Ray(MonoFrame& f, int cx, int cy, int deg, int r0, int r1, bool ink) {
    const double a = deg * kPi / 180.0, c = std::cos(a), s = std::sin(a);
    Stroke(f, cx + static_cast<int>(std::lround(r0 * c)), cy + static_cast<int>(std::lround(r0 * s)),
           cx + static_cast<int>(std::lround(r1 * c)), cy + static_cast<int>(std::lround(r1 * s)), 4,
           ink);
}

void Moon(MonoFrame& f, int cx, int cy, int r, bool ink) {
    Disk(f, cx, cy, r, ink);
    Disk(f, cx + r / 2, cy - r / 2, r * 6 / 7, !ink);
}

// Cloud (the home server); scale 1 fits a menu row (about 36 x 26 px).
void Cloud(MonoFrame& f, int cx, int cy, int scale, bool ink) {
    Disk(f, cx - 9 * scale, cy + 3 * scale, 8 * scale, ink);
    Disk(f, cx + scale, cy - 3 * scale, 11 * scale, ink);
    Disk(f, cx + 11 * scale, cy + 3 * scale, 8 * scale, ink);
    FillRect(f, cx - 9 * scale, cy + 3 * scale, 20 * scale, 8 * scale + 1, ink);
}

void CheckMark(MonoFrame& f, int cx, int cy, int size, int w, bool ink) {
    Stroke(f, cx - size, cy, cx - size / 3, cy + size * 2 / 3, w, ink);
    Stroke(f, cx - size / 3, cy + size * 2 / 3, cx + size, cy - size * 2 / 3, w, ink);
}

void Cross(MonoFrame& f, int cx, int cy, int size, int w, bool ink) {
    Stroke(f, cx - size, cy - size, cx + size, cy + size, w, ink);
    Stroke(f, cx - size, cy + size, cx + size, cy - size, w, ink);
}

// Seven-segment digit of any size (the pairing code).
void SizedDigit(MonoFrame& f, int x, int y, int value, int w, int h, int t, bool ink = true) {
    const uint8_t s = kDigitSegments[Clamp(value, 0, 9)];
    const int half = h / 2;
    if (s & kSegA) FillRect(f, x, y, w, t, ink);
    if (s & kSegB) FillRect(f, x + w - t, y, t, half + 1, ink);
    if (s & kSegC) FillRect(f, x + w - t, y + half, t, h - half, ink);
    if (s & kSegD) FillRect(f, x, y + h - t, w, t, ink);
    if (s & kSegE) FillRect(f, x, y + half, t, h - half, ink);
    if (s & kSegF) FillRect(f, x, y, t, half + 1, ink);
    if (s & kSegG) FillRect(f, x, y + half - t / 2, w, t, ink);
}

// Six digits (leading zeros) left to right from x; digit w x h, gap apart.
void CodeDigits(MonoFrame& f, int x, int y, uint32_t code, int w, int h, int t, int gap, bool ink) {
    uint32_t divisor = 100000;
    for (int i = 0; i < 6; ++i, divisor /= 10)
        SizedDigit(f, x + i * (w + gap), y, static_cast<int>(code / divisor % 10), w, h, t, ink);
}

// Server link state around (cx, cy): check = connected, dots = working,
// dashes = not connected yet, cross = failed, ringed cross = pair again.
void LinkGlyph(MonoFrame& f, LinkState state, int cx, int cy, int scale, bool ink) {
    switch (state) {
        case LinkState::Paired: CheckMark(f, cx, cy, 16 * scale, 5 * scale, ink); break;
        case LinkState::Connecting:
        case LinkState::Saving:
        case LinkState::ShowCode:
            for (int i = -1; i <= 1; ++i) Disk(f, cx + i * 24 * scale, cy, 5 * scale, ink);
            break;
        case LinkState::Unpaired:
            for (int i = -1; i <= 1; ++i)
                FillRect(f, cx + i * 24 * scale - 8 * scale, cy - 2 * scale, 16 * scale, 5 * scale, ink);
            break;
        case LinkState::NoServer:
        case LinkState::Failed: Cross(f, cx, cy, 14 * scale, 5 * scale, ink); break;
        case LinkState::NeedsRepair:
            Ring(f, cx, cy, 20 * scale, 20 * scale, 4 * scale, ink);
            Cross(f, cx, cy, 10 * scale, 4 * scale, ink);
            break;
    }
}

void ParentIcon(MonoFrame& f, ParentItem item, int cx, int cy, bool ink) {
    switch (item) {
        case ParentItem::Wake:  // sun
            Disk(f, cx, cy, 11, ink);
            for (int a = 0; a < 360; a += 45) Ray(f, cx, cy, a, 14, 19, ink);
            break;
        case ParentItem::Evening:  // sun going down behind the horizon
            Disk(f, cx, cy + 8, 13, ink);
            FillRect(f, cx - 22, cy + 9, 44, 12, !ink);
            Stroke(f, cx - 24, cy + 12, cx + 24, cy + 12, 4, ink);
            for (int a : {210, 250, 290, 330}) Ray(f, cx, cy + 8, a, 17, 23, ink);
            break;
        case ParentItem::QuietStart:  // moon, arrow down: quiet hours begin
        case ParentItem::QuietEnd: {  // moon, arrow up: quiet hours end
            Moon(f, cx - 8, cy, 15, ink);
            const bool down = item == ParentItem::QuietStart;
            const int tip = down ? cy + 18 : cy - 18, tail = down ? cy - 14 : cy + 14;
            Stroke(f, cx + 20, tail, cx + 20, tip - (down ? 6 : -6), 4, ink);
            FillTriangle(f, cx + 12, tip + (down ? -8 : 8), cx + 28, tip + (down ? -8 : 8), cx + 20,
                         tip, ink);
            break;
        }
        case ParentItem::Nap:  // Zz
            LetterZ(f, cx - 20, cy - 2, 16, 4, ink);
            LetterZ(f, cx + 4, cy - 18, 11, 3, ink);
            break;
        case ParentItem::Volume:
            Speaker(f, cx - 4, cy, ink);
            Arc(f, cx, cy, 10, 10, -50, 50, 3, ink);
            Arc(f, cx, cy, 18, 18, -50, 50, 3, ink);
            break;
        case ParentItem::QuietVolume:
            Speaker(f, cx - 4, cy, ink);
            Moon(f, cx + 16, cy - 8, 9, ink);
            break;
        case ParentItem::Motion:  // the board, wobbling
            RoundRectRing(f, cx - 11, cy - 17, 22, 34, 5, 4, ink);
            Arc(f, cx, cy, 24, 18, 150, 210, 3, ink);
            Arc(f, cx, cy, 24, 18, -30, 30, 3, ink);
            break;
        case ParentItem::Server:  // the home server
            Cloud(f, cx, cy, 1, ink);
            break;
        case ParentItem::Habit:  // a tick in a box
            RoundRectRing(f, cx - 17, cy - 17, 34, 34, 7, 4, ink);
            CheckMark(f, cx, cy, 10, 5, ink);
            break;
        case ParentItem::BirthMonth:  // a cake
        case ParentItem::BirthDay:    // a cake with a candle
            FillRoundRect(f, cx - 18, cy - 2, 36, 18, 5, ink);
            FillRect(f, cx - 18, cy + 4, 36, 3, !ink);
            if (item == ParentItem::BirthDay) {
                FillRect(f, cx - 2, cy - 16, 4, 14, ink);
                Disk(f, cx, cy - 20, 3, ink);
            }
            break;
        case ParentItem::AgeBand:
        case ParentItem::MicActivity:
        default:
            break;  // drawn by parent_draw_v9.inc
    }
}

void HabitIcon(MonoFrame& f, uint8_t habit, int cx, int cy, int r);  // V8, below

// Two seven-segment digits (a month or a day); 0 = not set, a dash.
void TwoDigits(MonoFrame& f, int x, int cy, uint8_t value, bool ink) {
    const int y = cy - kDigitH / 2;
    if (!value) {
        FillRect(f, x, cy - 3, 2 * kDigitW + 8, 6, ink);
        return;
    }
    Digit(f, x, y, value / 10, ink);
    Digit(f, x + kDigitW + 8, y, value % 10, ink);
}

#include "parent_draw_v9.inc"  // V9 2D: age band, mic switch and page-3 weekly overview

void ParentRow(MonoFrame& f, const ParentView& view, uint8_t row) {
    const auto item = static_cast<ParentItem>(row);
    // V8: kParentRowsPerPage rows a page; the page follows the cursor.
    const uint8_t slot = row % kParentRowsPerPage;
    const int top = kParentRowTop + slot * kParentRowH, cy = top + kParentRowH / 2;
    const bool selected = row == view.cursor, editing = selected && view.editing;
    const bool last_on_page = slot + 1 == kParentRowsPerPage || row + 1 == kParentItemCount;
    if (editing) FillRoundRect(f, 16, top + 3, 768, kParentRowH - 6, 13);
    else if (selected) RoundRectRing(f, 16, top + 4, 768, kParentRowH - 8, 12, 3);
    else if (!last_on_page) f.PaintSpan(48, 751, top + kParentRowH - 1, 0xAA, true);
    const bool ink = !editing;
    ParentIcon(f, item, 72, cy, ink);
    ParentIconV9(f, item, 72, cy, ink);
    const auto& s = view.settings;
    switch (item) {
        case ParentItem::Wake: ClockDigits(f, kParentValueX, cy, s.schedule.wake_min, ink); break;
        case ParentItem::Evening: ClockDigits(f, kParentValueX, cy, s.schedule.evening_min, ink); break;
        case ParentItem::QuietStart:
            ClockDigits(f, kParentValueX, cy, s.schedule.quiet_start_min, ink);
            break;
        case ParentItem::QuietEnd:
            ClockDigits(f, kParentValueX, cy, s.schedule.quiet_end_min, ink);
            break;
        case ParentItem::Nap: Switch(f, kParentValueX, cy, s.schedule.nap_enabled, ink); break;
        case ParentItem::Volume: VolumeBars(f, kParentValueX, cy, s.volume_cap_pct, ink); break;
        case ParentItem::QuietVolume: VolumeBars(f, kParentValueX, cy, s.quiet_volume_pct, ink); break;
        case ParentItem::Motion: Switch(f, kParentValueX, cy, s.motion_enabled, ink); break;
        case ParentItem::Server:
            if (view.link.state == LinkState::ShowCode)
                CodeDigits(f, kParentValueX, cy - kDigitH / 2, view.link.code, kDigitW, kDigitH, kSegT,
                           5, ink);
            else
                LinkGlyph(f, view.link.state, kParentValueX + 40, cy, 1, ink);
            break;
        case ParentItem::Habit:
            if (view.care.habit) {
                HabitIcon(f, view.care.habit, kParentValueX + 20, cy, 18);
                if (const char* habit_zh = ParentHabitNameZh(view.care.habit)) {
                    DrawZhText(f, kParentValueX + 52, cy - kZhMediumHeight / 2, habit_zh, ink, 2,
                               ZhSize::Medium);
                }
            } else {
                FillRect(f, kParentValueX, cy - 3, 40, 6, ink);
            }
            break;
        case ParentItem::BirthMonth: TwoDigits(f, kParentValueX, cy, view.care.birth_month, ink); break;
        case ParentItem::BirthDay: TwoDigits(f, kParentValueX, cy, view.care.birth_day, ink); break;
        case ParentItem::AgeBand:
        case ParentItem::MicActivity:
#ifdef KID_APP_HAS_PARENT_SAVE_ITEMS
        case ParentItem::SaveSlot:
        case ParentItem::SdBackup:
        case ParentItem::SdRestore:
#endif
        case ParentItem::HandsFree:
        default:
            ParentValueV9(f, view, item, cy, ink);
            break;
    }
    if (const char* row_title = ParentRowTitleZh(item)) {
        const int tw = MeasureZhTextWidth(row_title, 2, ZhSize::Large);
        DrawZhText(f, 726 - tw, cy - kZhLargeHeight / 2, row_title, ink, 2, ZhSize::Large);
    }
    if (editing) {  // the dial changes this value
        FillTriangle(f, 740, cy - 4, 760, cy - 4, 750, cy - 18, false);
        FillTriangle(f, 740, cy + 4, 760, cy + 4, 750, cy + 18, false);
    }
}

// Header right: house = a long dial press leaves (home, or back to the menu).
void ParentHeader(MonoFrame& f) {
    FillTriangle(f, 726, 32, 752, 8, 778, 32);
    FillRect(f, 734, 32, 36, 24);
    FillRect(f, 747, 40, 10, 16, false);
    FillRect(f, 12, 62, 776, 3);
}

void Envelope(MonoFrame& f, int cx, int cy, int scale, bool ink = true) {
    RoundRectRing(f, cx - 14 * scale, cy - 10 * scale, 28 * scale, 20 * scale, 3 * scale, 3 * scale, ink);
    Stroke(f, cx - 12 * scale, cy - 8 * scale, cx, cy + 2 * scale, 3 * scale, ink);
    Stroke(f, cx + 12 * scale, cy - 8 * scale, cx, cy + 2 * scale, 3 * scale, ink);
}

// Temperament the request asks for, as a face: curious = round eyes and a
// question mark, gentle = smiling closed eyes, lively = big laugh, sparkles.
void TemperamentFace(MonoFrame& f, int cx, int cy, uint8_t temperament) {
    Ring(f, cx, cy, 70, 70, 7);
    switch (temperament) {
        case 0:  // Curious
            Disk(f, cx - 26, cy - 14, 11);
            Disk(f, cx + 26, cy - 14, 11);
            Ring(f, cx, cy + 30, 10, 10, 4);
            QuestionMark(f, cx + 110, cy - 10, 20, 7);
            break;
        case 1:  // Gentle
            Arc(f, cx - 26, cy - 6, 13, 10, 200, 340, 5);
            Arc(f, cx + 26, cy - 6, 13, 10, 200, 340, 5);
            Arc(f, cx, cy + 14, 24, 16, 20, 160, 5);
            break;
        default:  // Lively
            Disk(f, cx - 26, cy - 16, 9);
            Disk(f, cx + 26, cy - 16, 9);
            FillEllipse(f, cx, cy + 22, 28, 20);
            FillRect(f, cx - 30, cy, 60, 22, false);
            Sparkle(f, cx - 110, cy - 30, 22);
            Sparkle(f, cx + 110, cy - 30, 22);
            break;
    }
}

// One answer card: the highlighted one is black with a white glyph.
void ChoiceCard(MonoFrame& f, int x, bool selected, bool check) {
    const int y = 330, w = 220, h = 130, cx = x + w / 2, cy = y + h / 2;
    if (selected) FillRoundRect(f, x, y, w, h, 20);
    else RoundRectRing(f, x, y, w, h, 20, 6);
    if (check) CheckMark(f, cx, cy, 40, 14, !selected);
    else Cross(f, cx, cy, 34, 14, !selected);
}

// D5 request page: what the parent panel asks (wipe memory: a crossed-out
// heart; temperament: the new face), then check / cross. Dots: more to come.
void RequestPage(MonoFrame& f, const RequestView& r) {
    Envelope(f, 44, 32, 2);
    ParentHeader(f);
    for (int i = 0; i < std::min<int>(r.more, 7); ++i) Disk(f, 340 + i * 20, 32, 6);
    DrawZhCentered(f, 400, 74,
                   r.kind == RequestKind::MemoryClear ? "清空成长记忆" : "切换团团性格", true,
                   false, 2, ZhSize::Large);
    if (r.kind == RequestKind::MemoryClear) {
        Heart(f, 400, 180, 68);
        Stroke(f, 306, 114, 494, 294, 26, false);
        Stroke(f, 306, 114, 494, 294, 12);
    } else {
        TemperamentFace(f, 400, 198, r.temperament);
    }
    ChoiceCard(f, 150, r.confirm, true);
    ChoiceCard(f, 430, !r.confirm, false);
}

// "Connect to the home server" page: a big cloud, then the six-digit code
// to type into the parent panel, or the link state.
void LinkPage(MonoFrame& f, const LinkView& link) {
    Cloud(f, 44, 32, 1, true);
    ParentHeader(f);
    DrawZhCentered(f, 400, 20, "服务配对", true, false, 2, ZhSize::Large);
    Cloud(f, 400, 150, 4, true);
    if (link.state == LinkState::ShowCode) {
        constexpr int w = 64, h = 110, t = 14, gap = 22;
        CodeDigits(f, 400 - (6 * w + 5 * gap) / 2, 250, link.code, w, h, t, gap, true);
    } else {
        LinkGlyph(f, link.state, 400, 330, 3, true);
    }
}

void ParentScene(MonoFrame& f, const ParentView& view) {
    if (view.page == ParentPage::Request) {
        RequestPage(f, view.request);
        return;
    }
    if (view.page == ParentPage::Link) {
        LinkPage(f, view.link);
        return;
    }
    // Gear: settings.
    Disk(f, 44, 32, 17);
    for (int a = 0; a < 360; a += 45) Ray(f, 44, 32, a, 16, 22, true);
    Disk(f, 44, 32, 7, false);
    ParentHeader(f);
    // V9: three pages (page 1..2 settings, page 3 weekly overview); dots under
    // the header say which one. Page title stays strictly inside x in [248..631]
    // so InStatusBox pixels remain invariant across all pages.
    const uint8_t page = ParentMenuPage(view.cursor);
    for (uint8_t p = 0; p < kParentPageCount; ++p) {
        if (p == page) Disk(f, 376 + p * 24, 36, 7);
        else Ring(f, 376 + p * 24, 36, 7, 7, 3);
    }
    DrawZhText(f, 456, 21, ParentPageTitleZh(page), true, 1, ZhSize::Large);
    if (page >= 2) {
        ParentOverviewBody(f, view.overview);
        return;
    }
    const uint8_t first = static_cast<uint8_t>(page * kParentRowsPerPage);
    for (uint8_t row = first; row < kParentItemCount && row < first + kParentRowsPerPage; ++row)
        ParentRow(f, view, row);
}

// ---- Mini games (V4-06) ----------------------------------------------------------
// TuanTuan and the question card above SceneComposer::kGameRailTop, two or
// three answer cards below it. The dial highlight is a thick frame around
// one card, so moving it only touches the answer rail; TuanTuan's reaction
// only touches the question area. Pictures come from the GameArt catalogue
// (no text, no bitmaps from the card): (cx, cy) is the centre, r the
// half-size of the square the picture fits in.

constexpr int kGameCardW = 238, kGameCardH = 160, kGameCardY = 308, kGameFrame = 10;

// Top-centre safe 22x22 Bold Chinese companion hint: strictly clamped inside
// x in [250..630], y in [3..17] (bottom <= 38, or <= 24 when y == 3) so ZERO pixels
// ever enter SceneComposer::InStatusBox (x < 248 or x >= 632 on y < 40).
void DrawTopSafeHintZh(MonoFrame& f, int cx, int y, const char* utf8, int tracking = 1) {
    if (!utf8 || *utf8 == '\0') return;
    const int w = MeasureZhTextWidth(utf8, tracking, ZhSize::Large);
    if (w <= 0) return;
    int x0 = cx - w / 2;
    if (x0 < 250) x0 = 250;
    if (x0 + w > 630) x0 = 630 - w;
    if (x0 < 250) return;
    DrawZhText(f, x0, Clamp(y, 3, 17), utf8, true, tracking, ZhSize::Large);
}

// Landscape horizontal half-span for card (r=64..76 -> rx=94..98) and stage (r>=100 -> rx=132)
// canvases; stays isotropic (rx == r) for small inline sub-icons (r < 56).
inline int CardWideRx(int r) {
    if (r < 56) return r;
    if (r <= 68) return r * 148 / 100;
    if (r <= 84) return r * 130 / 100;
    return r * 118 / 100;
}

// Eye-friendly oversized dice-style dot positions in units of r / 100.
void GameDots(MonoFrame& f, int n, int cx, int cy, int r) {
    static const int kPos[5][5][2] = {
        {{0, 0}},
        {{-46, -42}, {46, 42}},
        {{-52, -48}, {0, 0}, {52, 48}},
        {{-46, -44}, {46, -44}, {-46, 44}, {46, 44}},
        {{-50, -48}, {50, -48}, {0, 0}, {-50, 48}, {50, 48}}};
    static const int kDotPct[5] = {40, 33, 30, 30, 27};
    const int idx = Clamp(n, 1, 5) - 1;
    const int rx_mid = (r + CardWideRx(r)) / 2;
    const int dot = std::max(5, r * kDotPct[idx] / 100);
    for (int i = 0; i < Clamp(n, 1, 5); ++i) {
        const int dx = cx + kPos[idx][i][0] * rx_mid / 100;
        const int dy = cy + kPos[idx][i][1] * r / 100;
        Disk(f, dx, dy, dot);
        if (dot >= 10) {
            Disk(f, dx - dot * 32 / 100, dy - dot * 32 / 100, std::max(2, dot / 5), false);
        }
    }
}

// Building blocks: tactile outlined toy blocks with halftone shading & pip.
void GameBlocks(MonoFrame& f, int n, int cx, int cy, int r) {
    const int b = n <= 1 ? r * 78 / 100 : n == 2 ? r * 66 / 100 : r * 56 / 100;
    const int gap = std::max(4, r / 10);
    const int rad = std::max(3, b / 7);
    const int sw = std::max(3, b / 10);
    const int bottom = std::min(n, 3), top = n - bottom;
    const int rows = top > 0 ? 2 : 1;
    const int y0 = cy - (rows * b + (rows - 1) * gap) / 2;
    for (int row = 0; row < rows; ++row) {
        const int count = row == rows - 1 ? bottom : top;
        const int width = count * b + (count - 1) * gap;
        const int y = y0 + row * (b + gap);
        for (int i = 0; i < count; ++i) {
            const int bx = cx - width / 2 + i * (b + gap);
            FillRoundRect(f, bx, y, b, b, rad, true);
            if (b - 2 * sw >= 8) {
                FillRoundRect(f, bx + sw, y + sw, b - 2 * sw, b - 2 * sw,
                              std::max(2, rad - sw / 2), false);
                ShadeRect(f, bx + sw + 1, y + b / 2, b - 2 * sw - 2, b / 2 - sw - 1, 5);
                Disk(f, bx + b / 2, y + b / 2, std::max(2, b / 8), true);
            }
        }
    }
}

void GameBall(MonoFrame& f, int cx, int cy, int radius) {
    const int w = std::max(4, radius / 7);
    Blob(f, cx, cy, radius, radius, w);
    Arc(f, cx, cy, radius * 6 / 10, radius * 6 / 10, 200, 340, w);
    Arc(f, cx, cy, radius * 6 / 10, radius * 6 / 10, 20, 160, w);
}

// V4-08 microphone games (MicArt): candles, the clapping hands, the blowing face.
void MicArtIcon(MonoFrame& f, MicArt art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int percent) { return r * percent / 100; };
    switch (art) {
        case MicArt::CandleLit:
        case MicArt::CandleOut:
            FillRoundRect(f, cx - p(28), cy - p(6), 2 * p(28), p(74), p(8));
            Stroke(f, cx, cy - p(6), cx, cy - p(26), std::max(3, w - 1));
            if (art == MicArt::CandleLit) {
                FillEllipse(f, cx, cy - p(48), p(18), p(24));
                FillTriangle(f, cx, cy - p(90), cx - p(17), cy - p(50), cx + p(17), cy - p(50));
            } else {  // bold curl of smoke
                Arc(f, cx - p(10), cy - p(46), p(15), p(15), -90, 90, w);
                Arc(f, cx + p(10), cy - p(74), p(15), p(15), 90, 270, w);
            }
            break;
        case MicArt::Hand:
        case MicArt::HandHit:
            for (int side : {-1, 1}) {  // two plump palms about to meet
                if (art == MicArt::HandHit) FillEllipse(f, cx + side * p(34), cy + p(4), p(30), p(56));
                else Blob(f, cx + side * p(38), cy + p(4), p(30), p(56), w);
            }
            if (art == MicArt::HandHit) {
                Sparkle(f, cx, cy - p(70), p(20));
                Sparkle(f, cx - p(74), cy - p(54), p(13));
                Sparkle(f, cx + p(74), cy - p(54), p(13));
            }
            break;
        case MicArt::Blow:
            Blob(f, cx - p(28), cy, p(58), p(58), w);
            Disk(f, cx - p(14), cy - p(14), p(8));
            Disk(f, cx - p(52), cy - p(14), p(8));
            Disk(f, cx - p(6), cy + p(18), p(11));  // the round mouth
            for (int k = -1; k <= 1; ++k)           // bold breeze lines
                Stroke(f, cx + p(38), cy + p(16) + k * p(26), cx + p(92), cy + p(16) + k * p(34), w);
            break;
    }
}

void FilledStar(MonoFrame& f, int cx, int cy, int outer, bool ink = true);  // V8, below
#include "game_sprites_v19.inc"  // V19: realistic encyclopedia 1-bit RLE game sprites
#include "brain_art_v10.inc"  // V10: cognitive, math, logic, emotion & safety PlayArt icons
#include "play_art_draw.inc"  // V8: PlayArt pictures and the non-card boards
#include "english_font.inc"   // Bold rounded dual-size ASCII font for English flashcards & ABC cards
#include "menu_draw.inc"      // V9 1A: the play menu category cards

void CareArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);  // V8, below
void SoundArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);  // V8 sound, below
bool SoundGuessArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);  // V9-3C, below
void EnglishArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);  // English cards, below
void SoundScene(MonoFrame& f, const GameView& g);
void CourseArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);

void GameArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    if ((art < 411u || art > 413u) && DrawGameSpriteV19(f, art, cx, cy, r)) {
        return;
    }
    if (CourseClueArtValid(art) || CourseOptionArtValid(art)) {
        CourseArtIcon(f, art, cx, cy, r);
        return;
    }
    if (MenuArtValid(art)) {  // V9 1A: play menu category cards
        MenuArtIcon(f, art, cx, cy, r);
        return;
    }
    if (EnglishArtValid(art)) {  // Categorized English flashcard dedicated icons
        EnglishArtIcon(f, art, cx, cy, r);
        return;
    }
    if (SoundArtValid(art)) {  // V8 sound activities
        SoundArtIcon(f, art, cx, cy, r);
        return;
    }
    if (CareArtValid(art)) {  // V8 care menu cards share the answer-card rail
        CareArtIcon(f, art, cx, cy, r);
        return;
    }
    if (PlayArtValid(art)) {
        if (!SoundGuessArtIcon(f, art, cx, cy, r)) PlayArtIcon(f, art, cx, cy, r);
        return;
    }
    if (MicArtValid(art)) {
        MicArtIcon(f, static_cast<MicArt>(art), cx, cy, r);
        return;
    }
    const int w = std::max(4, r / 9);
    auto p = [r](int percent) { return r * percent / 100; };
    switch (static_cast<GameArt>(art)) {
        case GameArt::Circle:
            Disk(f, cx, cy, p(86));
            break;
        case GameArt::Square:
            FillRoundRect(f, cx - p(78), cy - p(78), 2 * p(78), 2 * p(78), p(12));
            break;
        case GameArt::Triangle:
            FillTriangle(f, cx, cy - p(86), cx - p(90), cy + p(74), cx + p(90), cy + p(74));
            break;
        case GameArt::Star: {
            const int outer = p(94), inner = p(42), sy = cy + p(6);
            int ox[5], oy[5], ix[5], iy[5];
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0, b = a + 36 * kPi / 180.0;
                ox[k] = cx + static_cast<int>(std::lround(outer * std::cos(a)));
                oy[k] = sy + static_cast<int>(std::lround(outer * std::sin(a)));
                ix[k] = cx + static_cast<int>(std::lround(inner * std::cos(b)));
                iy[k] = sy + static_cast<int>(std::lround(inner * std::sin(b)));
            }
            for (int k = 0; k < 5; ++k) {
                FillTriangle(f, cx, sy, ox[k], oy[k], ix[k], iy[k]);
                FillTriangle(f, cx, sy, ox[k], oy[k], ix[(k + 4) % 5], iy[(k + 4) % 5]);
            }
            break;
        }
        case GameArt::Heart:
            ShinyHeart(f, cx, cy - p(24), p(74));
            break;
        case GameArt::Dots1: case GameArt::Dots2: case GameArt::Dots3:
        case GameArt::Dots4: case GameArt::Dots5:
            GameDots(f, art - static_cast<int>(GameArt::Dots1) + 1, cx, cy, r);
            break;
        case GameArt::Blocks1: case GameArt::Blocks2: case GameArt::Blocks3:
        case GameArt::Blocks4: case GameArt::Blocks5:
            GameBlocks(f, art - static_cast<int>(GameArt::Blocks1) + 1, cx, cy, r);
            break;
        case GameArt::BallBig:
            GameBall(f, cx, cy, p(90));
            break;
        case GameArt::BallSmall:
            GameBall(f, cx, cy + p(42), p(44));
            break;
        case GameArt::Cat:
            CatHead(f, cx, cy + p(16), r * 100 / 146, Emotion::Happy);
            break;
        case GameArt::Dog:
            for (int side : {-1, 1})  // floppy ears behind the head
                FillEllipse(f, cx + side * p(66), cy + p(10), p(24), p(50));
            Blob(f, cx, cy + p(8), p(66), p(64), w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(24), cy - p(8), p(11));
            FillEllipse(f, cx, cy + p(24), p(17), p(12));
            for (int side : {-1, 1})
                Arc(f, cx + side * p(12), cy + p(38), p(12), p(10), 0, 180, std::max(3, w * 3 / 4));
            break;
        case GameArt::Bird:
            for (int side : {-1, 1})
                Stroke(f, cx - p(10) + side * p(16), cy + p(54), cx - p(10) + side * p(20),
                       cy + p(88), w);
            Blob(f, cx - p(10), cy + p(6), p(68), p(54), w);
            FillTriangle(f, cx + p(48), cy - p(14), cx + p(92), cy - p(2), cx + p(48), cy + p(12));
            Disk(f, cx + p(22), cy - p(14), p(11));
            Arc(f, cx - p(22), cy + p(10), p(34), p(22), 0, 180, w);
            break;
        case GameArt::Fish:
            FillTriangle(f, cx + p(42), cy, cx + p(94), cy - p(48), cx + p(94), cy + p(48));
            Blob(f, cx - p(12), cy, p(68), p(48), w);
            Disk(f, cx - p(44), cy - p(8), p(11));
            Arc(f, cx - p(14), cy, p(16), p(30), -70, 70, w);
            break;
        case GameArt::Listen:
            FillRoundRect(f, cx - p(78), cy - p(26), p(32), p(52), p(6));
            FillTriangle(f, cx - p(46), cy - p(26), cx - p(2), cy - p(68), cx - p(2), cy + p(68));
            FillTriangle(f, cx - p(46), cy - p(26), cx - p(46), cy + p(26), cx - p(2), cy + p(68));
            for (int k = 1; k <= 3; ++k) Arc(f, cx + p(4), cy, p(24) * k, p(24) * k, -45, 45, w);
            break;
        case GameArt::None:
            break;
    }
}

// Left edge of answer card i of n, centred on the panel.
int GameCardX(uint8_t i, uint8_t n) {
    const int pitch = n >= 3 ? 258 : 300;
    const int centre = 400 + (2 * static_cast<int>(i) - (n - 1)) * pitch / 2;
    return centre - kGameCardW / 2;
}

// V4-07 tilt ball: seven cells on a line; the hole at its end (a ring while
// the ball sits in it), the ball (the GameBall picture) on its cell.
constexpr int kBallTrackY = 392, kBallCellPitch = 100, kBallTrackX = 100;

void BallTrack(MonoFrame& f, const GameView& g) {
    Stroke(f, kBallTrackX - 50, kBallTrackY + 52, kBallTrackX + 6 * kBallCellPitch + 50,
           kBallTrackY + 52, 5);
    for (int i = 0; i < 7; ++i) {
        const int x = kBallTrackX + i * kBallCellPitch;
        if (i == g.hole) {
            if (i == g.ball) Ring(f, x, kBallTrackY, 46, 46, 6);
            else Disk(f, x, kBallTrackY, 44);
        } else if (i != g.ball) {
            Disk(f, x, kBallTrackY + 40, 5);
        }
    }
    GameBall(f, kBallTrackX + g.ball * kBallCellPitch, kBallTrackY - (g.ball == g.hole ? 0 : 6),
             g.ball == g.hole ? 30 : 38);
}

// V4-07 peekaboo: the board as a phone-sized card, hollow face up, solid
// while TuanTuan hides (face down).
void PeekabooCard(MonoFrame& f, const GameView& g) {
    if (g.hidden) {
        FillRoundRect(f, 300, 336, 200, 112, 22);
    } else {
        RoundRectRing(f, 300, 336, 200, 112, 22, 6);
        Disk(f, 400, 392, 14);
    }
}

#include "stars_draw_v9.inc"  // V9 2B: game card stars and 3-star double border

// Upper-band parent companion hint (strictly depends only on question/top fields,
// NEVER on highlight or options, keeping dial partial refreshes untouched).
const char* GameParentHintZh(const GameView& g) {
    const uint16_t q = g.question_art;
    if (g.rounds == 0) {
        if (g.option_count > 0 && ThinkingLevelArtValid(g.options[0])) {
            return "思维课  短按选关开始";
        }
        if (q == static_cast<uint16_t>(MenuArt::Courses)) {
            if (g.option_count > 0 && g.options[0] == static_cast<uint16_t>(MenuArt::NextLevel))
                return "闯关成功  短按进下一关";
            if (g.option_count >= 2 && g.options[1] == static_cast<uint16_t>(MenuArt::CoursesBack))
                return "本课通关  再练或换课";
            return "再玩一次 · 或回主页";
        }
        if (q == static_cast<uint16_t>(GameArt::Heart)) return "互动游乐园  短按选卡开始";
        return nullptr;
    }
    if (g.motion != 0 || g.play != 0) {
        if (g.feedback == GameFeedback::Right) return "太棒啦 · 挑战成功";
        if (g.motion == 1) return "倾斜让小球进圈";
        if (g.motion == 2) return g.hidden ? "翻回正面找到团团" : "把团团翻面躲猫猫";
        if (g.play == 3) return "翻牌找相同配对";
        if (g.play == 4) return "左右倾斜走出迷宫";
        if (g.play == 5) {
            if (q == static_cast<uint16_t>(PlayArt::ShakeMe) ||
                q == static_cast<uint16_t>(PlayArt::Tree)) {
                return "轻轻摇晃再数一数";
            }
            return PlayDiceArtValid(q) ? "数一数骰子有几点" : "数一数掉下几个果子";
        }
        if (g.play == 6) {
            return q == static_cast<uint16_t>(PlayArt::Statue) ? "木头人定格 · 保持不动"
                                                               : "音乐响摇晃 · 停下不动";
        }
        if (g.play == 7) return g.night ? "翻回正面迎接白天" : "翻面切换白天黑夜";
    }
    if (g.feedback == GameFeedback::Right) return "答对啦 · 真棒";
    if (g.feedback == GameFeedback::TryAgain) return "别急 · 换一张试试";
    if (g.feedback == GameFeedback::Reveal) return "看看正确是这一张";
    if (q == static_cast<uint16_t>(MicArt::Blow)) return "对着麦克风吹一口气";
    if (q == static_cast<uint16_t>(MicArt::Hand)) return "跟着拍拍小手";
    if (q == 0 || q == static_cast<uint16_t>(GameArt::Listen) ||
        q == static_cast<uint16_t>(SoundArt::AnimalEar) ||
        q == static_cast<uint16_t>(SoundArt::CarHorn)) {
        return "仔细听是哪种声音";
    }
    if (PlayAddSubArtValid(q)) {
        bool sub = false;
        PlayAddSubDecode(q, nullptr, &sub, nullptr, nullptr);
        return sub ? "算一算还剩几个" : "算一算合起来是几";
    }
    if (q == static_cast<uint16_t>(PlayArt::CompareMore)) return "数一数哪边更多";
    if (q == static_cast<uint16_t>(PlayArt::CompareLess)) return "数一数哪边更少";
    if (PlayOddRowArtValid(q)) return "找出不同类的一个";
    if (PlayHalfArtValid(q)) return "找出配对的另一半";
    if (PlaySeqStripArtValid(q) || PlayPatternArtValid(q)) return "看看接着排什么";
    if (PlayWhereArtValid(q)) return "看看小家伙在哪里";
    if (q == static_cast<uint16_t>(PlayArt::FaceHappy) ||
        q == static_cast<uint16_t>(PlayArt::FaceSad) ||
        q == static_cast<uint16_t>(PlayArt::FaceScared) ||
        q == static_cast<uint16_t>(PlayArt::FaceSleepy) ||
        q == static_cast<uint16_t>(PlayArt::SitGift) ||
        q == static_cast<uint16_t>(PlayArt::SitIceCream) ||
        q == static_cast<uint16_t>(PlayArt::Cake) ||
        q == static_cast<uint16_t>(PlayArt::SitSpilledCup) ||
        q == static_cast<uint16_t>(PlayArt::SitThunder) ||
        q == static_cast<uint16_t>(PlayArt::SitLoudBoom) ||
        q == static_cast<uint16_t>(PlayArt::Moon) ||
        q == static_cast<uint16_t>(PlayArt::Sleep)) {
        return "猜猜现在什么心情";
    }
    if (q == static_cast<uint16_t>(PlayArt::TrafficStop) ||
        q == static_cast<uint16_t>(PlayArt::TrafficGo) ||
        q == static_cast<uint16_t>(PlayArt::HotKettle) ||
        q == static_cast<uint16_t>(PlayArt::DirtyHands)) {
        return "选一选怎样更安全";
    }
    if (q == static_cast<uint16_t>(PlayArt::Sun) ||
        q == static_cast<uint16_t>(PlayArt::Snow) ||
        q == static_cast<uint16_t>(PlayArt::Rain) ||
        q == static_cast<uint16_t>(PlayArt::ThermoHot) ||
        q == static_cast<uint16_t>(PlayArt::ThermoCold)) {
        return "看天气选合适物品";
    }
    if (q == static_cast<uint16_t>(PlayArt::SitTowerFall) ||
        q == static_cast<uint16_t>(PlayArt::SitBedMoon)) {
        return "想一想哪张最合适";
    }
    if (PlaySpotArtValid(q)) return "找一找哪一格不同";
    if (PlayRankArtValid(q)) return "按大小排队补空缺";
    if (PlayClockArtValid(q)) return "看看这个时间做什么";
    if (PlayArrowArtValid(q)) return "按箭头方向选位置";
    if (q == static_cast<uint16_t>(PlayArt::EatYes)) return "找一找哪个可以吃";
    if (q == static_cast<uint16_t>(PlayArt::EatNo)) return "找一找哪个不能吃";
    if ((q >= static_cast<uint16_t>(GameArt::Dots1) && q <= static_cast<uint16_t>(GameArt::Dots5)) ||
        (q >= static_cast<uint16_t>(GameArt::Blocks1) && q <= static_cast<uint16_t>(GameArt::Blocks5)) ||
        q == static_cast<uint16_t>(PlayArt::Dots6) || q == static_cast<uint16_t>(PlayArt::Dots7) ||
        q == static_cast<uint16_t>(PlayArt::Dots8) || q == static_cast<uint16_t>(PlayArt::Dots9) ||
        q == static_cast<uint16_t>(PlayArt::Dots10) || q == static_cast<uint16_t>(PlayArt::Blocks6) ||
        q == static_cast<uint16_t>(PlayArt::Blocks7) || q == static_cast<uint16_t>(PlayArt::Blocks8) ||
        q == static_cast<uint16_t>(PlayArt::Blocks9) || q == static_cast<uint16_t>(PlayArt::Blocks10)) {
        return "数一数一共有几个";
    }
    return "观察大图选配对卡";
}

void GameScene(MonoFrame& f, const GameView& g) {
    if (g.sound) {  // V8: parrot, songs, brushing, washing
        SoundScene(f, g);
        return;
    }
    const bool listen_prompt =
        !g.hidden && g.feedback == GameFeedback::None && g.rounds > 0 && g.motion == 0 &&
        g.play == 0 &&
        (g.question_art == 0 || g.question_art == static_cast<uint16_t>(GameArt::Listen) ||
         g.question_art == static_cast<uint16_t>(SoundArt::AnimalEar) ||
         g.question_art == static_cast<uint16_t>(SoundArt::CarHorn));
    // TuanTuan watches with an expressive half-body pose; a correct answer gets cheers & hearts.
    const Emotion emotion = g.hidden                               ? Emotion::Sleepy
                            : g.feedback == GameFeedback::Right    ? Emotion::Happy
                            : g.feedback == GameFeedback::TryAgain ? Emotion::Curious
                            : listen_prompt                        ? Emotion::Listening
                                                                   : Emotion::Neutral;
    const Eyes eyes = g.hidden                             ? Eyes::Closed
                      : g.feedback == GameFeedback::Right  ? Eyes::Laugh
                      : g.feedback == GameFeedback::Reveal ? Eyes::WinkLeft
                                                           : Eyes::ByEmotion;
    const HalfBodyPose body_pose = g.hidden                               ? HalfBodyPose::CozyRest
                                   : g.feedback == GameFeedback::Right    ? HalfBodyPose::CheerUp
                                   : g.feedback == GameFeedback::TryAgain ? HalfBodyPose::ChinThink
                                   : listen_prompt                        ? HalfBodyPose::CupEar
                                                                          : HalfBodyPose::PointRight;
    HalfBodyBehind(f, 154, 152, 70, body_pose);
    CatHead(f, 154, 152, 70, emotion, eyes);
    HalfBodyFront(f, 154, 152, 70, body_pose);
    if (g.feedback == GameFeedback::Right) {
        Heart(f, 52, 64, 22);
        Heart(f, 254, 54, 16);
        Sparkle(f, 276, 150, 14);
    } else if (g.feedback == GameFeedback::TryAgain) {
        QuestionMark(f, 274, 84, 22, 8);
    } else if (g.feedback == GameFeedback::Reveal) {
        Sparkle(f, 262, 74, 16);
        Sparkle(f, 44, 104, 10);
    }
    // Companion hint placed in the top-centre safe pocket (y = 3..24, x in [250..630]),
    // leaving a generous white breathing band above the question card and answer rail!
    if (const char* hint_zh = GameParentHintZh(g)) {
        DrawTopSafeHintZh(f, 482, 3, hint_zh, 1);
    }
    // Enlarged vision-friendly stage card with 10 px breathing room below top hint and
    // subtle Playdate drop shadow (y = 34..283, r = 30 keeps x <= 620 on y < 40, clear of InStatusBox).
    DrawCardPlate(f, 324, 34, 316, 246, 30, 4, 4, 4);
    const bool is_menu_stage =
        g.rounds == 0 && g.option_count > 0 && g.question_art == static_cast<uint16_t>(GameArt::Heart);
    if (is_menu_stage) {
        DrawMenuShowcaseStage(f, 482, 157);
    } else {
        GameArtIcon(f, g.question_art ? g.question_art : static_cast<uint16_t>(GameArt::Listen),
                    482, 157, 112);
    }
    // Progress grouped beside the question card at x = 676, leaving clean paper
    // before the (754, 86) operation hint badge.
    if (g.rounds > 0 && g.rounds <= 5) {
        for (int i = 0; i < g.rounds; ++i) {
            const int x = 676, y = 64 + i * 44;
            if (i + 1 < g.round) {
                Disk(f, x, y, 12);
            } else if (i + 1 == g.round) {
                Ring(f, x, y, 14, 14, 4);
                Disk(f, x, y, 5);
            } else {
                Ring(f, x, y, 9, 9, 3);
            }
        }
    } else if (g.rounds > 5) {
        // V21 6..12 round compact progress column: crisp "r/N" counter on top + compact dots below.
        char prog[8]{};
        int pi = 0;
        const int r_cur = std::min<int>(g.round, g.rounds);
        if (r_cur >= 10) prog[pi++] = static_cast<char>('0' + (r_cur / 10));
        prog[pi++] = static_cast<char>('0' + (r_cur % 10));
        prog[pi++] = '/';
        if (g.rounds >= 10) prog[pi++] = static_cast<char>('0' + (g.rounds / 10));
        prog[pi++] = static_cast<char>('0' + (g.rounds % 10));
        prog[pi] = '\0';
        DrawEngSmallCentered(f, 676, 36, prog, true, 0);
        const int count = std::min<int>(g.rounds, 12);
        const int y_top = 74;
        const int y_bot = 266;
        const int step = count > 1 ? (y_bot - y_top) / (count - 1) : 24;
        for (int i = 0; i < count; ++i) {
            const int x = 676;
            const int y = y_top + i * step;
            if (i + 1 < g.round) {
                Disk(f, x, y, 7);
            } else if (i + 1 == g.round) {
                Ring(f, x, y, 9, 9, 3);
                Disk(f, x, y, 3);
            } else {
                Ring(f, x, y, 6, 6, 2);
            }
        }
    }
    // V8 games: their own boards, or the answer cards once the shake game asks.
    if (g.play != 0 && g.play != 5) {
        PlayBoard(f, g);
        return;
    }
    if (g.play == 5 && g.option_count == 0) return;
    // Motion games draw their own rail (no answer cards).
    if (g.motion == 1) {
        BallTrack(f, g);
        return;
    }
    if (g.motion == 2) {
        PeekabooCard(f, g);
        return;
    }
    // Answer rail.
    const bool menu_cards = g.rounds == 0 && g.question_art != 0;
    const uint8_t n = std::min<uint8_t>(g.option_count, 3);
    for (uint8_t i = 0; i < n; ++i) {
        const int x = GameCardX(i, n);
        const char* card_title = menu_cards ? MenuEntryCardTitle(g.options[i]) : nullptr;
        DrawGameAnswerCard(f, x, g.options[i], g.option_stars[i], card_title, i == g.highlight);
    }
}

// ---- V8 care and growth ----------------------------------------------------------
// Clothes, the little room, festival props, the "I need something" bubble
// and the care / diary / sticker-album scenes. Everything is drawn from
// the primitives above (no bitmaps). Accessories take the same (cx, cy,
// scale) as CatHead, so the home pet (scale 100) and the care pet (70)
// wear the same things. Item numbers follow the wardrobe table in
// care_store.cc (WardrobeItem::item per WearSlot).

constexpr uint8_t kSlotHead = 0, kSlotNeck = 1, kSlotFace = 2, kSlotBed = 3, kSlotLamp = 4;

void FilledStar(MonoFrame& f, int cx, int cy, int outer, bool ink) {
    const int inner = outer * 42 / 100;
    int ox[5], oy[5], ix[5], iy[5];
    for (int k = 0; k < 5; ++k) {
        const double a = (-90 + 72 * k) * kPi / 180.0, b = a + 36 * kPi / 180.0;
        ox[k] = cx + static_cast<int>(std::lround(outer * std::cos(a)));
        oy[k] = cy + static_cast<int>(std::lround(outer * std::sin(a)));
        ix[k] = cx + static_cast<int>(std::lround(inner * std::cos(b)));
        iy[k] = cy + static_cast<int>(std::lround(inner * std::sin(b)));
    }
    for (int k = 0; k < 5; ++k) {
        FillTriangle(f, cx, cy, ox[k], oy[k], ix[k], iy[k], ink);
        FillTriangle(f, cx, cy, ox[k], oy[k], ix[(k + 4) % 5], iy[(k + 4) % 5], ink);
    }
}

// Head items sit between the ears, above the forehead stripes.
void HeadItem(MonoFrame& f, uint8_t item, int cx, int cy, int scale) {
    auto s = [scale](int d) { return d * scale / 100; };
    const int w = std::max(2, s(6));
    switch (item) {
        case 1:  // cap: a dome with a brim to the right and a button
            for (int dy = -s(38); dy <= 0; ++dy) {
                const int hw = HalfWidth(dy, s(64), s(38));
                if (hw >= 0) Span(f, cx - hw, cx + hw, cy - s(86) + dy, true);
            }
            Stroke(f, cx - s(10), cy - s(86), cx + s(98), cy - s(78), std::max(3, s(12)));
            Disk(f, cx, cy - s(126), std::max(2, s(8)));
            Arc(f, cx, cy - s(86), s(40), s(28), 200, 340, w, false);
            break;
        case 2:  // bow on the right ear with white knockout halo so it pops over the dark ear
            FillTriangle(f, cx + s(70), cy - s(96), cx + s(26), cy - s(127), cx + s(26), cy - s(65),
                         false);
            FillTriangle(f, cx + s(70), cy - s(96), cx + s(114), cy - s(127), cx + s(114), cy - s(65),
                         false);
            Disk(f, cx + s(70), cy - s(96), std::max(4, s(15)), false);
            FillTriangle(f, cx + s(70), cy - s(96), cx + s(32), cy - s(120), cx + s(32), cy - s(72));
            FillTriangle(f, cx + s(70), cy - s(96), cx + s(108), cy - s(120), cx + s(108), cy - s(72));
            Stroke(f, cx + s(56), cy - s(96), cx + s(40), cy - s(104), std::max(2, s(3)), false);
            Stroke(f, cx + s(84), cy - s(96), cx + s(100), cy - s(104), std::max(2, s(3)), false);
            Disk(f, cx + s(70), cy - s(96), std::max(3, s(12)), false);
            Ring(f, cx + s(70), cy - s(96), std::max(3, s(12)), std::max(3, s(12)), w);
            break;
        case 3: {  // crown with three points and crisp rim jewels
            const int top = cy - s(98);
            FillRect(f, cx - s(56), top, 2 * s(56), s(18));
            for (int k = -1; k <= 1; ++k) {
                const int x = cx + k * s(40);
                FillTriangle(f, x - s(22), top + 1, x + s(22), top + 1, x, top - s(34));
                Disk(f, x, top - s(36), std::max(2, s(7)));
            }
            Disk(f, cx, top + s(9), std::max(2, s(6)), false);
            for (int side : {-1, 1}) Disk(f, cx + side * s(34), top + s(9), std::max(1, s(4)), false);
            break;
        }
        case 4:  // flower on the left ear with white knockout halo for crisp ear contrast
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0;
                Disk(f, cx - s(68) + static_cast<int>(std::lround(s(16) * std::cos(a))),
                     cy - s(98) + static_cast<int>(std::lround(s(16) * std::sin(a))),
                     std::max(4, s(14)), false);
            }
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0;
                Disk(f, cx - s(68) + static_cast<int>(std::lround(s(16) * std::cos(a))),
                     cy - s(98) + static_cast<int>(std::lround(s(16) * std::sin(a))),
                     std::max(3, s(11)));
            }
            Disk(f, cx - s(68), cy - s(98), std::max(3, s(9)), false);
            Ring(f, cx - s(68), cy - s(98), std::max(3, s(9)), std::max(3, s(9)), std::max(1, s(3)));
            break;
        case 5: {  // star crown (star-milestone head wearable)
            const int top = cy - s(98);
            FillRoundRect(f, cx - s(54), top, 2 * s(54), s(16), std::max(2, s(5)));
            for (int side : {-1, 1}) {
                const int px = cx + side * s(38);
                FillTriangle(f, px - s(14), top + 1, px + s(14), top + 1, px, top - s(24));
                Disk(f, px, top - s(26), std::max(2, s(5)));
                Disk(f, cx + side * s(30), top + s(8), std::max(1, s(3)), false);
            }
            FilledStar(f, cx, top - s(22), std::max(6, s(22)), false);
            FilledStar(f, cx, top - s(22), std::max(5, s(18)), true);
            Disk(f, cx, top - s(22), std::max(2, s(5)), false);
            Disk(f, cx, top + s(8), std::max(2, s(4)), false);
            break;
        }
        default:
            break;
    }
}

// Festival hat for New Year (replaces the head item for the day).
void PartyHat(MonoFrame& f, int cx, int cy, int scale) {
    auto s = [scale](int d) { return d * scale / 100; };
    FillTriangle(f, cx - s(36), cy - s(84), cx + s(36), cy - s(84), cx + s(8), cy - s(146));
    for (int k = 1; k <= 2; ++k)
        Stroke(f, cx - s(36) + k * s(16), cy - s(84) - k * s(20), cx + s(36) - k * s(8),
               cy - s(84) - k * s(20), std::max(2, s(5)), false);
    Disk(f, cx + s(8), cy - s(146), std::max(3, s(12)));
}

void NeckItem(MonoFrame& f, uint8_t item, int cx, int cy, int scale) {
    auto s = [scale](int d) { return d * scale / 100; };
    switch (item) {
        case 1:  // striped scarf with a hanging end
            FillRoundRect(f, cx - s(86), cy + s(92), 2 * s(86), s(28), s(13));
            FillRoundRect(f, cx + s(36), cy + s(104), s(30), s(62), s(10));
            for (int k = -3; k <= 3; ++k)
                Stroke(f, cx + k * s(22), cy + s(96), cx + k * s(22) + s(8), cy + s(116),
                       std::max(2, s(5)), false);
            break;
        case 2:  // bow tie with white knockout halo over collar line
            FillTriangle(f, cx, cy + s(108), cx - s(44), cy + s(84), cx - s(44), cy + s(132), false);
            FillTriangle(f, cx, cy + s(108), cx + s(44), cy + s(84), cx + s(44), cy + s(132), false);
            Disk(f, cx, cy + s(108), std::max(4, s(14)), false);
            FillTriangle(f, cx, cy + s(108), cx - s(38), cy + s(90), cx - s(38), cy + s(126));
            FillTriangle(f, cx, cy + s(108), cx + s(38), cy + s(90), cx + s(38), cy + s(126));
            Stroke(f, cx - s(16), cy + s(108), cx - s(29), cy + s(108), std::max(2, s(3)), false);
            Stroke(f, cx + s(16), cy + s(108), cx + s(29), cy + s(108), std::max(2, s(3)), false);
            Disk(f, cx, cy + s(108), std::max(3, s(10)), false);
            Ring(f, cx, cy + s(108), std::max(3, s(10)), std::max(3, s(10)), std::max(2, s(4)));
            break;
        case 3:  // medal on a ribbon
            Stroke(f, cx - s(26), cy + s(96), cx - s(4), cy + s(136), std::max(3, s(9)));
            Stroke(f, cx + s(26), cy + s(96), cx + s(4), cy + s(136), std::max(3, s(9)));
            Disk(f, cx, cy + s(150), std::max(6, s(22)));
            FilledStar(f, cx, cy + s(151), std::max(4, s(14)), false);
            break;
        case 4:  // explorer scarf (bandana neckerchief with compass star)
            FillTriangle(f, cx - s(76), cy + s(92), cx + s(76), cy + s(92), cx, cy + s(162), false);
            FillTriangle(f, cx - s(70), cy + s(94), cx + s(70), cy + s(94), cx, cy + s(156));
            FillRoundRect(f, cx - s(78), cy + s(88), 2 * s(78), s(16), std::max(2, s(7)));
            Stroke(f, cx - s(54), cy + s(96), cx + s(54), cy + s(96), std::max(1, s(3)), false);
            FilledStar(f, cx, cy + s(122), std::max(4, s(13)), false);
            break;
        default:
            break;
    }
}

void FaceItem(MonoFrame& f, uint8_t item, int cx, int cy, int scale) {
    auto s = [scale](int d) { return d * scale / 100; };
    const int w = std::max(2, s(6)), ex = s(50), ey = cy + s(2);
    if (item == 1) {  // round glasses
        for (int side : {-1, 1}) Ring(f, cx + side * ex, ey, s(32), s(30), w);
        Arc(f, cx, ey + s(4), s(18), s(12), 200, 340, w);
    } else if (item == 2) {  // sunglasses
        for (int side : {-1, 1}) {
            FillEllipse(f, cx + side * ex, ey, s(34), s(26));
            Arc(f, cx + side * ex - s(10), ey - s(8), s(12), s(8), 200, 290, std::max(1, s(4)),
                false);
        }
        Stroke(f, cx - s(18), ey - s(6), cx + s(18), ey - s(6), w);
    } else if (item == 3) {  // star glasses (star-milestone face wearable)
        for (int side : {-1, 1}) {
            const int sx = cx + side * ex;
            FilledStar(f, sx, ey, std::max(8, s(30)), true);
            FilledStar(f, sx, ey, std::max(4, s(16)), false);
        }
        Stroke(f, cx - s(20), ey - s(2), cx + s(20), ey - s(2), w);
    }
}

void Accessories(MonoFrame& f, const std::array<uint8_t, 5>& worn, uint8_t festival, int cx,
                 int cy, int scale, bool neck = true) {
    if (neck) NeckItem(f, worn[kSlotNeck], cx, cy, scale);
    FaceItem(f, worn[kSlotFace], cx, cy, scale);
    if (festival == 1) PartyHat(f, cx, cy, scale);  // Festival::NewYear
    else HeadItem(f, worn[kSlotHead], cx, cy, scale);
}

// The little room: a bed bottom left, a lamp on the right (home only).
void RoomBed(MonoFrame& f) {
    RoundRectRing(f, 36, 268, 22, 104, 8, 6);                    // headboard
    FillRoundRect(f, 40, 318, 196, 40, 12, false);
    RoundRectRing(f, 40, 318, 196, 40, 12, 6);                    // mattress
    ShadeRect(f, 110, 324, 120, 28, 5);                           // blanket
    Blob(f, 84, 310, 30, 16, 5);                                  // pillow
    Stroke(f, 48, 358, 48, 374, 6);
    Stroke(f, 228, 358, 228, 374, 6);
}

void RoomLamp(MonoFrame& f, uint8_t item) {
    if (item == 2) {  // star night light
        FilledStar(f, 704, 300, 44);
        Sparkle(f, 650, 250, 10);
        Sparkle(f, 760, 240, 8);
        FillRoundRect(f, 676, 346, 56, 20, 8);
        return;
    }
    FillTriangle(f, 666, 222, 742, 222, 724, 176);
    FillTriangle(f, 666, 222, 684, 176, 724, 176);
    Stroke(f, 704, 222, 704, 348, 7);
    FillEllipse(f, 704, 356, 40, 12);
    for (int deg : {60, 90, 120}) Ray(f, 704, 222, deg, 18, 36, false);  // light (white on cushion)
}

// Festival props on the left, beside the pet.
void FestivalProp(MonoFrame& f, uint8_t festival) {
    const int x = 196, y = 232;
    switch (festival) {
        case 2:  // Spring Festival
        case 3:  // Lantern
            Stroke(f, x, y - 70, x, y - 40, 4);
            FillRect(f, x - 22, y - 44, 44, 10);
            FillEllipse(f, x, y, 46, 38);
            for (int k = -1; k <= 1; ++k) Arc(f, x, y, 16 + 14 * (k + 1), 38, 270 - 20, 270 + 20, 3, false);
            FillRect(f, x - 22, y + 34, 44, 10);
            for (int k = -1; k <= 1; ++k) Stroke(f, x + k * 10, y + 46, x + k * 12, y + 74, 4);
            break;
        case 4:  // Children's Day: a balloon
            Ring(f, x, y - 30, 36, 44, 6);
            Shade(f, x, y - 30, 30, 38, 6);
            FillTriangle(f, x - 8, y + 18, x + 8, y + 18, x, y + 8);
            Arc(f, x + 14, y + 44, 14, 26, 120, 240, 3);
            Arc(f, x - 12, y + 68, 14, 22, -60, 60, 3);
            break;
        case 5:  // Dragon Boat: a rice dumpling
            FillTriangle(f, x, y - 44, x - 50, y + 40, x + 50, y + 40);
            FillTriangle(f, x, y - 30, x - 34, y + 30, x + 34, y + 30, false);
            FillTriangle(f, x, y - 30, x - 34, y + 30, x + 34, y + 30, true, 6);
            Stroke(f, x - 40, y + 10, x + 40, y + 10, 6);
            break;
        case 6:  // Mid-Autumn: moon and a mooncake
            Moon(f, x - 96, y - 28, 24, true);
            Disk(f, x, y + 10, 44);
            Ring(f, x, y + 10, 30, 30, 4, false);
            FilledStar(f, x, y + 12, 16, false);
            break;
        case 7: {  // Birthday: a cake with a candle
            FillRoundRect(f, x - 52, y + 2, 104, 50, 10);
            FillRoundRect(f, x - 52, y + 2, 104, 18, 8, false);
            RoundRectRing(f, x - 52, y + 2, 104, 50, 10, 5);
            for (int k = -2; k <= 2; ++k) Disk(f, x + k * 20, y + 20, 6, false);
            FillRect(f, x - 5, y - 34, 10, 34);
            FillEllipse(f, x, y - 46, 8, 12);
            break;
        }
        default:
            break;
    }
}

// "I would like ...": a thought bubble left of the head (level >= 2).
void FoodIcon(MonoFrame& f, uint8_t food, int cx, int cy, int r);  // below

void NeedBubble(MonoFrame& f, uint8_t need, uint8_t level, uint8_t wish) {
    if (!need || level < 2) return;
    const int bx = 214, by = 104, w = level >= 3 ? 7 : 4;
    Blob(f, bx, by, 46, 38, w);
    Ring(f, 262, 140, 8, 8, 3);
    Ring(f, 278, 156, 5, 5, 3);
    switch (need) {
        case 1:  // hungry: today's wish (V9 C4), else a fish
            if (wish) FoodIcon(f, wish, bx, by, 26);
            else GameArtIcon(f, static_cast<uint16_t>(GameArt::Fish), bx, by, 26);
            break;
        case 2:  // sleepy: moon and a Z
            Moon(f, bx - 8, by + 2, 18, true);
            LetterZ(f, bx + 18, by - 10, 14, 4);
            break;
        case 3:  // dirty: mud spots and a water drop
            for (int k = 0; k < 3; ++k) Shade(f, bx - 20 + k * 12, by + 12 - (k % 2) * 8, 8, 6, 10);
            FillEllipse(f, bx + 18, by - 2, 10, 13);
            FillTriangle(f, bx + 10, by - 6, bx + 26, by - 6, bx + 18, by - 24);
            break;
        case 4:  // bored: a ball
            GameBall(f, bx, by, 22);
            break;
        default:
            break;
    }
}

// ---- care pictures for cards (CareArt) ----

void HabitIcon(MonoFrame& f, uint8_t habit, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(4, r / 9);
    switch (habit) {
        case 1:  // brush teeth: a bold toothbrush
            Stroke(f, cx - p(84), cy + p(44), cx + p(42), cy - p(20), std::max(5, p(18)));
            FillRoundRect(f, cx + p(22), cy - p(60), p(58), p(32), p(8));
            for (int k = 0; k < 4; ++k)
                Stroke(f, cx + p(28) + k * p(15), cy - p(60), cx + p(28) + k * p(15), cy - p(84), w);
            break;
        case 2:  // wash hands: plump palm and water drops
            Blob(f, cx - p(12), cy + p(14), p(48), p(58), w);
            for (int k = 0; k < 3; ++k) {
                const int x = cx + p(54) + (k % 2) * p(16), y = cy - p(52) + k * p(36);
                FillEllipse(f, x, y, p(11), p(14));
                FillTriangle(f, x - p(10), y - p(4), x + p(10), y - p(4), x, y - p(24));
            }
            break;
        case 3:  // tidy toys: big toy box
            FillRoundRect(f, cx - p(78), cy - p(8), p(156), p(78), p(12));
            GameBall(f, cx - p(28), cy - p(32), p(28));
            FillRoundRect(f, cx + p(10), cy - p(56), p(46), p(46), p(6));
            break;
        case 4:  // drink water: bold cup with handle
            FillTriangle(f, cx - p(52), cy - p(64), cx + p(52), cy - p(64), cx + p(36), cy + p(74));
            FillTriangle(f, cx - p(52), cy - p(64), cx - p(36), cy + p(74), cx + p(36), cy + p(74));
            FillTriangle(f, cx - p(38), cy - p(50), cx + p(38), cy - p(50), cx, cy - p(32), false);
            Arc(f, cx + p(50), cy + p(2), p(24), p(28), -80, 80, w);
            break;
        case 5:  // dress self: chunky T-shirt
            FillRoundRect(f, cx - p(44), cy - p(54), p(88), p(118), p(8));
            FillTriangle(f, cx - p(44), cy - p(54), cx - p(92), cy - p(10), cx - p(44), cy + p(14));
            FillTriangle(f, cx + p(44), cy - p(54), cx + p(92), cy - p(10), cx + p(44), cy + p(14));
            Disk(f, cx, cy - p(54), p(20), false);
            break;
        case 6:  // eat veggies: plump broccoli
            Stroke(f, cx, cy + p(74), cx, cy, std::max(5, p(24)));
            for (int k = -1; k <= 1; ++k) Disk(f, cx + k * p(38), cy - p(20) - (k == 0) * p(26), p(36));
            break;
        case 7:  // bed on time: moon over a plump pillow
            Moon(f, cx, cy - p(30), p(50), true);
            Blob(f, cx, cy + p(58), p(78), p(24), w);
            break;
        case 8:  // read: open hardcover book
            for (int side : {-1, 1}) {
                Stroke(f, cx, cy - p(42), cx + side * p(42), cy - p(58), w);
                Stroke(f, cx + side * p(42), cy - p(58), cx + side * p(82), cy - p(48), w);
                Stroke(f, cx + side * p(82), cy - p(48), cx + side * p(82), cy + p(48), w);
                Stroke(f, cx + side * p(82), cy + p(48), cx + side * p(42), cy + p(38), w);
                Stroke(f, cx + side * p(42), cy + p(38), cx, cy + p(54), w);
            }
            Stroke(f, cx, cy - p(42), cx, cy + p(54), w);
            break;
        default:
            break;
    }
}

void SeasonalFoodIcon(MonoFrame& f, uint8_t picture, int cx, int cy, int r);  // V9 C4

void FoodIcon(MonoFrame& f, uint8_t food, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(4, r / 9);
    switch (food) {
        case 1:  // fish
            GameArtIcon(f, static_cast<uint16_t>(GameArt::Fish), cx, cy, r);
            break;
        case 2:  // milk bottle
            FillRoundRect(f, cx - p(42), cy - p(40), p(84), p(118), p(18));
            FillRect(f, cx - p(24), cy - p(72), p(48), p(36));
            FillRoundRect(f, cx - p(30), cy - p(88), p(60), p(18), p(6));
            ShadeRect(f, cx - p(30), cy - p(8), p(60), p(66), 4);
            break;
        case 3:  // plump big apple
            Disk(f, cx - p(24), cy + p(12), p(54));
            Disk(f, cx + p(24), cy + p(12), p(54));
            Stroke(f, cx, cy - p(44), cx + p(8), cy - p(84), w);
            FillEllipse(f, cx + p(34), cy - p(70), p(26), p(12));
            Disk(f, cx - p(32), cy - p(10), p(12), false);
            break;
        case 4:  // chunky carrot
            FillTriangle(f, cx - p(36), cy - p(42), cx + p(36), cy - p(42), cx, cy + p(90));
            for (int k = 0; k < 3; ++k)
                Stroke(f, cx - p(16) + k * p(8), cy - p(10) + k * p(26), cx + p(12) - k * p(4),
                       cy - p(4) + k * p(26), std::max(3, w / 2), false);
            for (int k = -1; k <= 1; ++k) Stroke(f, cx, cy - p(42), cx + k * p(32), cy - p(88), w);
            break;
        case 5:  // big chocolate-chip cookie
            Disk(f, cx, cy, p(82));
            for (int k = 0; k < 5; ++k) {
                const double a = (k * 72 + 20) * kPi / 180.0;
                Disk(f, cx + static_cast<int>(std::lround(p(44) * std::cos(a))),
                     cy + static_cast<int>(std::lround(p(44) * std::sin(a))), p(12), false);
            }
            break;
        case 6:  // plump onigiri rice ball
            FillTriangle(f, cx, cy - p(84), cx - p(86), cy + p(64), cx + p(86), cy + p(64), false);
            Stroke(f, cx, cy - p(84), cx - p(86), cy + p(64), w + 1);
            Stroke(f, cx, cy - p(84), cx + p(86), cy + p(64), w + 1);
            Stroke(f, cx - p(86), cy + p(64), cx + p(86), cy + p(64), w + 1);
            FillRoundRect(f, cx - p(34), cy + p(10), p(68), p(54), p(6));
            break;
        default:  // V9 C4: 7 dumplings, 8 zongzi, 9 mooncake (care_draw_v9.inc)
            SeasonalFoodIcon(f, food, cx, cy, r);
            break;
    }
}

void CareArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(4, r / 9);
    if (art >= static_cast<uint16_t>(CareArt::Fish) && art <= static_cast<uint16_t>(CareArt::FestiveTreat)) {
        FoodIcon(f, static_cast<uint8_t>(art - static_cast<uint16_t>(CareArt::Fish) + 1), cx, cy, r);
        return;
    }
    if (art >= static_cast<uint16_t>(CareArt::HabitFirst) && art <= static_cast<uint16_t>(CareArt::HabitLast)) {
        HabitIcon(f, static_cast<uint8_t>(art - static_cast<uint16_t>(CareArt::HabitFirst) + 1), cx, cy, r);
        return;
    }
    if (art >= static_cast<uint16_t>(CareArt::WearFirst) && art <= static_cast<uint16_t>(CareArt::WearLast)) {
        // The wardrobe item on a larger TuanTuan head (wardrobe table order).
        static const uint8_t kSlot[12] = {0, 0, 0, 0, 1, 1, 1, 2, 2, 3, 4, 4};
        static const uint8_t kItem[12] = {1, 2, 3, 4, 1, 2, 3, 1, 2, 1, 1, 2};
        const size_t i = art - static_cast<uint16_t>(CareArt::WearFirst);
        if (kSlot[i] == kSlotBed) {
            FillRoundRect(f, cx - p(84), cy, p(168), p(44), p(12));
            Blob(f, cx - p(48), cy - p(12), p(32), p(18), w);
            FillRoundRect(f, cx - p(90), cy - p(44), p(14), p(96), p(5));
            return;
        }
        if (kSlot[i] == kSlotLamp) {
            if (kItem[i] == 2) {
                FilledStar(f, cx, cy, p(86));
            } else {
                FillTriangle(f, cx - p(56), cy - p(18), cx + p(56), cy - p(18), cx + p(30), cy - p(82));
                FillTriangle(f, cx - p(56), cy - p(18), cx - p(30), cy - p(82), cx + p(30), cy - p(82));
                Stroke(f, cx, cy - p(18), cx, cy + p(72), w + 1);
                FillEllipse(f, cx, cy + p(78), p(48), p(14));
            }
            return;
        }
        const int scale = r * 110 / 146;
        const int hy = cy + p(16);
        CatHead(f, cx, hy, scale, Emotion::Happy);
        std::array<uint8_t, 5> worn{};
        worn[kSlot[i]] = kItem[i];
        Accessories(f, worn, 0, cx, hy, scale);
        return;
    }
    switch (static_cast<CareArt>(art)) {
        case CareArt::Bubbles:
            Ring(f, cx - p(32), cy + p(22), p(46), p(46), w);
            Ring(f, cx + p(38), cy - p(12), p(34), p(34), w);
            Ring(f, cx + p(8), cy - p(62), p(22), p(22), w);
            Arc(f, cx - p(32), cy + p(22), p(24), p(24), 200, 260, std::max(3, w - 1));
            break;
        case CareArt::Comb:
            FillRoundRect(f, cx - p(86), cy - p(52), p(172), p(40), p(14));
            for (int k = 0; k < 8; ++k)
                FillRoundRect(f, cx - p(78) + k * p(21), cy - p(16), p(11), p(68), p(4));
            break;
        case CareArt::Feather:
            FillEllipse(f, cx + p(8), cy - p(10), p(36), p(76));
            Stroke(f, cx - p(42), cy + p(82), cx + p(28), cy - p(72), std::max(3, w / 2), false);
            Stroke(f, cx - p(42), cy + p(82), cx - p(20), cy + p(38), w + 1);
            break;
        case CareArt::Hanger:
            Arc(f, cx, cy - p(58), p(20), p(20), 180, 400, w);
            Stroke(f, cx, cy - p(38), cx - p(88), cy + p(40), w + 1);
            Stroke(f, cx, cy - p(38), cx + p(88), cy + p(40), w + 1);
            Stroke(f, cx - p(88), cy + p(40), cx + p(88), cy + p(40), w + 1);
            break;
        case CareArt::Check:
            RoundRectRing(f, cx - p(76), cy - p(76), p(152), p(152), p(22), w + 1);
            CheckMark(f, cx, cy, p(50), std::max(5, p(16)), true);
            break;
        case CareArt::Sticker:  // the album: a big star sticker with a peeled corner
            Disk(f, cx, cy, p(86));
            FilledStar(f, cx, cy + p(4), p(56), false);
            FillTriangle(f, cx + p(42), cy + p(74), cx + p(84), cy + p(32), cx + p(88), cy + p(88),
                         false);
            Stroke(f, cx + p(42), cy + p(74), cx + p(84), cy + p(32), w);
            break;
        case CareArt::ToyBlock:
            FillRoundRect(f, cx - p(58), cy - p(58), p(116), p(116), p(12));
            FillRoundRect(f, cx - p(34), cy - p(34), p(68), p(68), p(8), false);
            Disk(f, cx, cy, p(16));
            break;
        case CareArt::ToyBall:
            GameBall(f, cx, cy, p(78));
            break;
        case CareArt::ToyBear:
            for (int side : {-1, 1}) Disk(f, cx + side * p(48), cy - p(50), p(24));
            Blob(f, cx, cy + p(2), p(64), p(60), w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(22), cy - p(8), p(9));
            FillEllipse(f, cx, cy + p(20), p(14), p(10));
            break;
        case CareArt::Lock:
            Arc(f, cx, cy - p(20), p(40), p(48), 180, 360, std::max(5, p(16)));
            FillRoundRect(f, cx - p(62), cy - p(20), p(124), p(96), p(16));
            Disk(f, cx, cy + p(18), p(14), false);
            FillRect(f, cx - p(6), cy + p(18), p(12), p(32), false);
            break;
        default:
            break;
    }
}

// ---- care scenes ----

// Progress as dots: done filled, the rest rings (right panel, y = 250).
void ProgressDots(MonoFrame& f, uint8_t done, uint8_t goal, int cx, int y) {
    if (!goal) return;
    const int pitch = 44, x0 = cx - (goal - 1) * pitch / 2;
    for (uint8_t i = 0; i < goal; ++i) {
        if (i < done) Disk(f, x0 + i * pitch, y, 14);
        else Ring(f, x0 + i * pitch, y, 13, 13, 4);
    }
}

void Hearts(MonoFrame& f, uint8_t n, int cx, int cy) {
    for (uint8_t i = 0; i < n && i < 3; ++i) Heart(f, cx + (static_cast<int>(i) - (n - 1) / 2) * 70, cy, 20);
}

// One sticker badge: earned = a ringed picture, not yet = a dashed ring
// with a question mark. Pictures reuse the rail and care icons.
void StickerBadge(MonoFrame& f, uint8_t id, bool earned, int cx, int cy) {
    if (!earned) {
        for (int deg = 0; deg < 360; deg += 30) Arc(f, cx, cy, 54, 54, deg, deg + 16, 4);
        QuestionMark(f, cx, cy - 6, 18, 7);
        return;
    }
    Ring(f, cx, cy, 56, 56, 7);
    auto count_dots = [&](int n) {
        for (int k = 0; k < n; ++k) Disk(f, cx - (n - 1) * 9 + k * 18, cy + 36, 5);
    };
    switch (id) {
        case 0: case 1: case 2:  // books 1 / 5 / 10
            RailIcon(f, 1, cx, cy - 8, true);
            count_dots(id + 1);
            break;
        case 3: case 4:  // games 1 / 10
            RailIcon(f, 2, cx, cy - 8, true);
            count_dots(id - 2);
            break;
        case 5: Heart(f, cx, cy - 16, 22); break;                     // first like
        case 6: FilledStar(f, cx, cy - 2, 36); count_dots(3); break;  // seven days
        case 7: case 8:                                               // feeds 1 / 10
            FoodIcon(f, 1, cx, cy - 8, 32);
            count_dots(id - 6);
            break;
        case 9: CareArtIcon(f, static_cast<uint16_t>(CareArt::Bubbles), cx, cy, 36); break;
        case 10: CareArtIcon(f, static_cast<uint16_t>(CareArt::Comb), cx, cy, 36); break;
        case 11: CareArtIcon(f, static_cast<uint16_t>(CareArt::Feather), cx, cy, 36); break;
        case 12: Moon(f, cx - 4, cy, 28, true); break;
        case 13: case 14: case 15:  // habit 3 / 7 / 14 days
            CheckMark(f, cx, cy - 10, 24, 8, true);
            count_dots(id - 12);
            break;
        case 16:  // birthday: a small cake with a candle
            FillRoundRect(f, cx - 32, cy - 4, 64, 32, 8);
            FillRect(f, cx - 4, cy - 28, 8, 24);
            FillEllipse(f, cx, cy - 35, 6, 8);
            break;
        case 17:  // festival: a lantern
            FillEllipse(f, cx, cy, 28, 22);
            FillRect(f, cx - 14, cy - 28, 28, 8);
            FillRect(f, cx - 14, cy + 20, 28, 8);
            break;
        case 18: FilledStar(f, cx, cy, 42); break;  // care star
        case 19:  // first tooth: toothbrush
            FillRect(f, cx - 32, cy - 4, 54, 12);
            FillRect(f, cx + 8, cy - 20, 22, 16);
            break;
        case 20:  // tooth 7: brush + mini star
            FillRect(f, cx - 32, cy + 8, 54, 10);
            FillRect(f, cx + 8, cy - 8, 20, 16);
            FilledStar(f, cx - 14, cy - 20, 15);
            break;
        case 21:  // ten stars: big star + twin mini stars
            FilledStar(f, cx, cy + 6, 28);
            FilledStar(f, cx - 26, cy - 22, 11);
            FilledStar(f, cx + 26, cy - 22, 11);
            break;
        case 22:  // category stars: crown over star
            FillRect(f, cx - 26, cy + 8, 52, 12);
            FillRect(f, cx - 26, cy - 10, 10, 18);
            FillRect(f, cx - 5, cy - 18, 10, 26);
            FillRect(f, cx + 16, cy - 10, 10, 18);
            FilledStar(f, cx, cy - 28, 11);
            break;
        case 23:  // series done: stacked books
            FillRect(f, cx - 26, cy - 22, 52, 13);
            FillRect(f, cx - 20, cy - 5, 52, 13);
            FillRect(f, cx - 26, cy + 12, 52, 13);
            break;
        case 24:  // explorer: waving pennant flag with finial ball & sparkle
            Disk(f, cx - 19, cy - 30, 5);
            FillRect(f, cx - 22, cy - 28, 6, 54);
            FillRoundRect(f, cx - 30, cy + 23, 22, 6, 3);
            FillTriangle(f, cx - 16, cy - 28, cx + 30, cy - 13, cx - 16, cy + 2);
            FillTriangle(f, cx - 11, cy - 21, cx + 14, cy - 13, cx - 11, cy - 5, false);
            Sparkle(f, cx + 18, cy + 16, 8);
            break;
        default: QuestionMark(f, cx, cy - 6, 18, 7); break;
    }
}

void DrawDashedRoundSlot(MonoFrame& f, int cx, int cy, int w, int h, int r) {
    const int x0 = cx - w / 2, x1 = cx + w / 2;
    const int y0 = cy - h / 2, y1 = cy + h / 2;
    for (int x = x0 + r; x <= x1 - r - 10; x += 20) {
        Stroke(f, x, y0, std::min(x + 11, x1 - r), y0, 3);
        Stroke(f, x, y1, std::min(x + 11, x1 - r), y1, 3);
    }
    for (int y = y0 + r; y <= y1 - r - 10; y += 20) {
        Stroke(f, x0, y, x0, std::min(y + 11, y1 - r), 3);
        Stroke(f, x1, y, x1, std::min(y + 11, y1 - r), 3);
    }
    Arc(f, x0 + r, y0 + r, r, r, 195, 255, 3);
    Arc(f, x1 - r, y0 + r, r, r, 285, 345, 3);
    Arc(f, x1 - r, y1 - r, r, r, 15, 75, 3);
    Arc(f, x0 + r, y1 - r, r, r, 105, 165, 3);
}

void AlbumScene(MonoFrame& f, const CareView& c) {
    DrawZhCentered(f, 400, 26, "贴纸收藏册 · 拨轮翻页", true, false, 1, ZhSize::Large);
    // Album binder rings along the left margin (strictly y >= 80 > 40).
    for (int ry : {96, 174, 258, 336}) {
        Arc(f, 32, ry, 13, 11, 105, 255, 4);
        Disk(f, 44, ry, 5);
    }
    // Fixed 3x2 rounded collector grid on every page (rightmost edge 686 < 720,
    // top edge 64 > 40) so page 5 looks like a real sticker book, never blank.
    const int per_page = 6;
    for (int i = 0; i < per_page; ++i) {
        const int id = c.page * per_page + i;
        const int cx = 166 + (i % 3) * 216, cy = 136 + (i / 3) * 170;
        if (id < 25) {
            const bool earned = ((c.stickers >> id) & 1u) != 0;
            if (earned) {
                RoundRectRing(f, cx - 88, cy - 72, 176, 144, 22, 4);
                Sparkle(f, cx - 68, cy - 52, 5);
                Sparkle(f, cx + 68, cy - 52, 5);
            } else {
                DrawDashedRoundSlot(f, cx, cy, 176, 144, 22);
            }
            StickerBadge(f, static_cast<uint8_t>(id), earned, cx, cy);
        } else {
            // Trailing collector slots on page 5: dashed rounded frame + corner
            // ornaments + dainty star emblem.
            DrawDashedRoundSlot(f, cx, cy, 176, 144, 22);
            Sparkle(f, cx + 66, cy - 50, 6);
            Sparkle(f, cx - 66, cy + 50, 6);
            Disk(f, cx - 66, cy - 50, 2);
            Disk(f, cx + 66, cy + 50, 2);
            for (int deg = 0; deg < 360; deg += 36) Arc(f, cx, cy, 34, 34, deg, deg + 18, 3);
            FilledStar(f, cx, cy + 2, 20, true);
            FilledStar(f, cx, cy + 2, 10, false);
        }
    }
    for (int p = 0; p < c.pages; ++p) {
        if (p == c.page) Disk(f, 400 + (2 * p - (c.pages - 1)) * 22, 440, 11);
        else Ring(f, 400 + (2 * p - (c.pages - 1)) * 22, 440, 9, 9, 3);
    }
}

#include "care_week_draw.inc"  // V9 C5: Sunday weekly review diary page

void DiaryScene(MonoFrame& f, const CareView& c) {
    if (c.page == 1) {
        WeekDiaryScene(f, c);
        return;
    }
    DrawZhCentered(f, 192, 54, "今日陪伴日记", true, false, 1, ZhSize::Large);
    HalfBodyBehind(f, 150, 182, 60, HalfBodyPose::PointRight);
    CatHead(f, 150, 182, 60, Emotion::Happy, Eyes::Laugh);
    Accessories(f, c.worn, 0, 150, 182, 60);
    HalfBodyFront(f, 150, 182, 60, HalfBodyPose::PointRight, c.worn[kSlotNeck] == 0);
    // The page: one milestone badge row per thing that happened today.
    RoundRectRing(f, 300, 40, 460, 400, 24, 6);
    Stroke(f, 330, 44, 330, 436, 3);
    int y = 86;
    auto row = [&](const char* label) {
        const int at = y;
        y += 66;
        RoundRectRing(f, 348, at - 26, 394, 52, 14, 2);
        DrawZhText(f, 452, at - kZhLargeHeight / 2, label, true, 2, ZhSize::Large);
        return at;
    };
    auto draw_badge_done = [&](int at) {
        Ring(f, 706, at, 15, 15, 3);
        CheckMark(f, 706, at, 8, 3, true);
    };
    if (c.food) {
        const int at = row("开心喂食");
        FoodIcon(f, c.food, 396, at, 20);
        draw_badge_done(at);
    }
    if (c.book) {
        const int at = row("听读绘本");
        RoundRectRing(f, 375, at - 14, 21, 28, 3, 3);
        RoundRectRing(f, 396, at - 14, 21, 28, 3, 3);
        FillRect(f, 381, at - 6, 9, 3);
        FillRect(f, 381, at + 2, 9, 3);
        FillRect(f, 402, at - 6, 9, 3);
        FillRect(f, 402, at + 2, 9, 3);
        draw_badge_done(at);
    }
    if (c.game) {
        const int at = row("互动游戏");
        RoundRectRing(f, 379, at - 17, 34, 34, 8, 3);
        for (int dx : {-8, 8})
            for (int dy : {-8, 8}) Disk(f, 396 + dx, at + dy, 3);
        Disk(f, 396, at, 3);
        FilledStar(f, 706, at + 1, 13, true);
    }
    if (c.cares) {
        const int at = row("洗护照顾");
        Heart(f, 396, at - 6, 15);
        const int hearts_shown = std::min<int>(c.cares, 3);
        for (int k = 0; k < hearts_shown; ++k) Heart(f, 710 - k * 28, at - 5, 10);
    }
    if (c.habit_done) {
        const int at = row("习惯打卡");
        CheckMark(f, 396, at, 15, 6, true);
        FilledStar(f, 706, at + 1, 13, true);
    }
    if (y == 86) {  // a quiet day: warm heart and invitation
        ShinyHeart(f, 540, 186, 54);
        Sparkle(f, 456, 144, 14);
        Sparkle(f, 628, 138, 12);
        DrawZhCentered(f, 540, 294, "今天一起去玩吧", true, false, 2, ZhSize::Large);
    }
    if (c.pages == 2) DiaryPageDots(f, 0);
}

#include "care_draw_v9.inc"  // V9: daily care variations, growth, seasonal foods

void CareScene(MonoFrame& f, const CareView& c) {
    if (c.kind == CareKind::Album) {
        AlbumScene(f, c);
        return;
    }
    if (c.kind == CareKind::Diary) {
        DiaryScene(f, c);
        return;
    }
    if (c.kind == CareKind::Bath) {
        DrawBathTubScene(f, c);
        return;
    }
    const bool resting = c.kind == CareKind::Lull && c.goal && c.progress * 2 >= c.goal;
    const bool happy = c.hearts > 0;
    const Emotion emotion = happy ? Emotion::Happy : resting ? Emotion::Sleepy : Emotion::Neutral;
    const Eyes eyes = happy ? Eyes::Laugh : resting ? Eyes::Closed : Eyes::ByEmotion;
    const bool dress = c.kind == CareKind::Dress;
    const HalfBodyPose body_pose =
        happy                                         ? HalfBodyPose::CheerUp
        : (resting || dress || c.kind == CareKind::Lull) ? HalfBodyPose::CozyRest
                                                      : HalfBodyPose::PointRight;
    const int hx = dress ? 400 : 200, hy = 150, scale = 74;
    HalfBodyBehind(f, hx, hy, scale, body_pose);
    CatHead(f, hx, hy, scale, emotion, eyes);
    Accessories(f, c.worn, 0, hx, hy, scale);
    HalfBodyFront(f, hx, hy, scale, body_pose, c.worn[kSlotNeck] == 0);
    // Hearts after a care, top right (clear of the corner boxes).
    if (happy && !dress && c.kind != CareKind::Feed) Hearts(f, c.hearts, 580, 64);
    if (dress) {
        if (happy) Heart(f, 560, 70, 20);
        DrawTopSafeHintZh(f, 440, 8, happy ? "新装扮真好看" : "小衣柜 · 拨轮试穿", 1);
    } else {
        const int px = 580;
        switch (c.kind) {
            case CareKind::Feed:  // the bowl
                FillEllipse(f, px, 210, 110, 34);
                FillEllipse(f, px, 196, 96, 18, false);
                Ring(f, px, 196, 96, 18, 5);
                if (c.hearts) Hearts(f, c.hearts, px, 100);
                DrawTopSafeHintZh(f, 440, 8, happy ? "团团吃得好开心" : "拨轮挑选今日美食", 1);
                break;
            case CareKind::Brush:
                FurKnots(f, c, hx, hy);  // V9 (dated only)
                CareArtIcon(f, static_cast<uint16_t>(CareArt::Comb), px, 130, 70);
                ProgressDots(f, c.progress, c.goal, px, 250);
                DrawTopSafeHintZh(f, 440, 8, happy ? "毛发梳得真蓬松" : "按一下帮团团梳顺", 1);
                break;
            case CareKind::Tickle:
                if (c.variant) {  // V9: the feather goes to today's itch
                    TickleBody(f, c, hx, hy);
                    DrawTopSafeHintZh(f, 440, 8,
                                      happy ? "逗得团团哈哈笑" : "轻轻摇晃或按一下", 1);
                    break;
                }
                CareArtIcon(f, static_cast<uint16_t>(CareArt::Feather), px, 130, 70);
                ProgressDots(f, c.progress, c.goal, px, 250);
                DrawTopSafeHintZh(f, 440, 8, happy ? "逗得团团哈哈笑" : "轻轻摇晃或按一下", 1);
                break;
            case CareKind::Lull:
                Moon(f, px - 20, 110, 50, true);
                LetterZ(f, px + 60, 80, 26, 6);
                ProgressDots(f, static_cast<uint8_t>(c.progress / 2), static_cast<uint8_t>(c.goal / 2), px,
                             250);
                DrawTopSafeHintZh(f, 440, 8, resting ? "团团快要睡着啦" : "轻轻放平哄团团睡", 1);
                break;
            case CareKind::Habit:
                if (c.option_count) {
                    CareArtIcon(f, c.options[0], px, 150, 80);
                    if (c.phase) {  // ticked today: a big check in a ring
                        Disk(f, px + 90, 230, 44, false);
                        Ring(f, px + 90, 230, 44, 44, 7);
                        CheckMark(f, px + 90, 230, 26, 9, true);
                    }
                }
                DrawTopSafeHintZh(f, 440, 8, c.phase ? "今日好习惯已打卡" : "按一下完成打卡", 1);
                break;
            case CareKind::Bedsong:
                BedsongPicture(f, px);
                DrawTopSafeHintZh(f, 440, 8, "睡前仪式 · 挑一项准备晚安", 1);
                break;  // V9 S4
            case CareKind::Tidy: {  // toys go into the box one by one
                // V9 G5: the third toy is today's game prop (any game picture).
                const uint16_t toys[3] = {static_cast<uint16_t>(CareArt::ToyBlock),
                                          static_cast<uint16_t>(CareArt::ToyBall),
                                          c.toy ? c.toy : static_cast<uint16_t>(CareArt::ToyBear)};
                for (uint8_t i = 0; i < 3; ++i) {  // in the box: peeking over the edge
                    if (i < c.progress) GameArtIcon(f, toys[i], 520 + i * 80, 160, 34);
                }
                FillRoundRect(f, 460, 178, 260, 100, 16);
                FillRoundRect(f, 476, 194, 228, 20, 8, false);
                for (uint8_t i = 0; i < 3; ++i) {  // still on the floor
                    if (i >= c.progress) GameArtIcon(f, toys[i], 380 + (i % 2) * 40, 80 + i * 90, 38);
                }
                DrawTopSafeHintZh(f, 440, 8, happy ? "玩具全都收好啦" : "按一下收好玩具", 1);
                break;
            }
            default:
                break;
        }
    }
    // Cards, matching the Playdate-elevated game answer rail.
    const uint8_t n = std::min<uint8_t>(c.option_count, 3);
    for (uint8_t i = 0; i < n; ++i) {
        const int x = GameCardX(i, n);
        const bool selected = i == c.highlight;
        const int cx = x + kGameCardW / 2;
        if (selected) {
            DrawCardPlate(f, x, kGameCardY, kGameCardW, kGameCardH, 22, 4, 5, 5);
            FillTriangle(f, cx - 9, 298, cx + 9, 298, cx, 305);
        } else {
            DrawCardPlate(f, x, kGameCardY, kGameCardW, kGameCardH, 22, 3);
        }
        const char* card_title = CareOptionCardTitle(c, c.options[i]);
        if (card_title && *card_title != '\0') {
            if (!SeasonalCardIcon(f, c, i, cx, kGameCardY + 67, 64))  // V9 C4
                GameArtIcon(f, c.options[i], cx, kGameCardY + 67, 64);
            const int w = MeasureZhTextWidth(card_title, 2, ZhSize::Medium);
            if (selected) {
                const int pill_w = std::min(kGameCardW - 28, std::max(w + 24, 86));
                FillRoundRect(f, cx - pill_w / 2 - 2, kGameCardY + 123, pill_w + 4, 25, 12, false);
                FillRoundRect(f, cx - pill_w / 2, kGameCardY + 125, pill_w, 23, 11, true);
                DrawZhText(f, cx - w / 2, kGameCardY + 128, card_title, false, 2, ZhSize::Medium);
            } else {
                FillRoundRect(f, cx - w / 2 - 5, kGameCardY + 126, w + 10, kZhMediumHeight + 3, 5,
                              false);
                DrawZhText(f, cx - w / 2, kGameCardY + 128, card_title, true, 2, ZhSize::Medium);
            }
        } else {
            if (!SeasonalCardIcon(f, c, i, cx, kGameCardY + kGameCardH / 2, 76))  // V9 C4
                GameArtIcon(f, c.options[i], cx, kGameCardY + kGameCardH / 2, 76);
        }
    }
}

// V14 live outdoor weather badge on Home scene: cozy picture-book window card
// in the top-left sky (x=18..151, y=50..113), clear of the status band (y<40),
// NeedBubble (x>=164), TuanTuan (x>=200), FestivalProp (y>=162) and rail (y>=380).
void HomeWeatherBadge(MonoFrame& f, uint8_t icon, int8_t temp_c) {
    if (icon == 0 || icon > 5) return;
    const bool has_temp = (temp_c >= -40 && temp_c <= 60);
    const int x = 18, y = 50, h = 62;
    const int w = has_temp ? 132 : 60;
    DrawCardPlate(f, x, y, w, h, 16, 3, 2, 2);
    // Cozy window pane frame on the left holding the 1-bit weather motif.
    RoundRectRing(f, x + 7, y + 7, 46, 48, 10, 2);
    FillRect(f, x + 5, y + 54, 50, 3);
    const int icx = x + 30, icy = y + 30;
    switch (icon) {
        case 1:  // Sunny: crisp sun disk with 8 short rays
            Disk(f, icx, icy, 7);
            for (int deg = 0; deg < 360; deg += 45) {
                const double a = deg * kPi / 180.0;
                const double c = std::cos(a), s = std::sin(a);
                Stroke(f, icx + static_cast<int>(std::lround(10.0 * c)),
                       icy + static_cast<int>(std::lround(10.0 * s)),
                       icx + static_cast<int>(std::lround(15.0 * c)),
                       icy + static_cast<int>(std::lround(15.0 * s)), 2);
            }
            break;
        case 2:  // Cloudy: crisp puffy cloud
            Disk(f, icx - 9, icy + 5, 7);
            Disk(f, icx - 1, icy - 2, 9);
            Disk(f, icx + 9, icy + 4, 7);
            FillRect(f, icx - 9, icy + 4, 19, 8);
            Disk(f, icx - 9, icy + 5, 4, false);
            Disk(f, icx - 1, icy - 2, 6, false);
            Disk(f, icx + 9, icy + 4, 4, false);
            FillRect(f, icx - 9, icy + 4, 19, 5, false);
            break;
        case 3:  // Rain: puffy cloud + 3 angled raindrops
            Disk(f, icx - 8, icy - 3, 6);
            Disk(f, icx, icy - 9, 8);
            Disk(f, icx + 8, icy - 4, 6);
            FillRect(f, icx - 8, icy - 4, 17, 7);
            Disk(f, icx - 8, icy - 3, 3, false);
            Disk(f, icx, icy - 9, 5, false);
            Disk(f, icx + 8, icy - 4, 3, false);
            FillRect(f, icx - 8, icy - 4, 17, 4, false);
            for (int k = -1; k <= 1; ++k) {
                Stroke(f, icx + k * 8 + 1, icy + 7, icx + k * 8 - 2, icy + 15, 2);
            }
            break;
        case 4:  // Snow: crisp 6-branch snowflake crystal
            for (int deg = 0; deg < 180; deg += 60) {
                const double a = deg * kPi / 180.0;
                const int dx = static_cast<int>(std::lround(13.0 * std::cos(a)));
                const int dy = static_cast<int>(std::lround(13.0 * std::sin(a)));
                Stroke(f, icx - dx, icy - dy, icx + dx, icy + dy, 2);
            }
            for (int deg = 0; deg < 360; deg += 60) {
                const double a = deg * kPi / 180.0;
                const int bx = icx + static_cast<int>(std::lround(8.0 * std::cos(a)));
                const int by = icy + static_cast<int>(std::lround(8.0 * std::sin(a)));
                for (int off : {-42, 42}) {
                    const double b = (deg + off) * kPi / 180.0;
                    Stroke(f, bx, by, bx + static_cast<int>(std::lround(4.0 * std::cos(b))),
                           by + static_cast<int>(std::lround(4.0 * std::sin(b))), 1);
                }
            }
            Disk(f, icx, icy, 2, false);
            Disk(f, icx - 13, icy - 12, 1);
            Disk(f, icx + 13, icy + 12, 1);
            break;
        case 5:  // Cold: crisp breeze curls + frost twinkles
            Stroke(f, icx - 14, icy - 8, icx + 6, icy - 8, 2);
            Arc(f, icx + 6, icy - 12, 4, 4, -90, 90, 2);
            Stroke(f, icx - 16, icy + 1, icx + 11, icy + 1, 2);
            Arc(f, icx + 11, icy - 3, 4, 4, -90, 90, 2);
            Stroke(f, icx - 12, icy + 10, icx + 5, icy + 10, 2);
            Arc(f, icx + 5, icy + 14, 4, 4, -90, 90, 2);
            Sparkle(f, icx - 12, icy - 14, 3);
            Sparkle(f, icx + 13, icy + 12, 3);
            break;
        default:
            break;
    }
    if (!has_temp) return;
    const int dw = 11, dh = 20, dt = 3, gap = 3;
    const bool neg = temp_c < 0;
    const int mag = std::abs(static_cast<int>(temp_c));
    const bool two_digits = mag >= 10;
    const int total_w = (neg ? 10 : 0) + (two_digits ? dw + gap : 0) + dw + gap + 8 + 9;
    int tx = x + 57 + (70 - total_w) / 2;
    const int ty = y + (h - dh) / 2;
    if (neg) {
        FillRect(f, tx, ty + dh / 2 - 1, 7, 3);
        tx += 10;
    }
    if (two_digits) {
        SizedDigit(f, tx, ty, mag / 10, dw, dh, dt);
        tx += dw + gap;
    }
    SizedDigit(f, tx, ty, mag % 10, dw, dh, dt);
    tx += dw + gap;
    Ring(f, tx + 3, ty + 3, 3, 3, 2);  // degree mark
    tx += 8;
    // Crisp capital C.
    FillRect(f, tx, ty, 9, dt);
    FillRect(f, tx, ty, dt, dh);
    FillRect(f, tx, ty + dh - dt, 9, dt);
}

// V15 parent voice-mailbox badge on Home scene: crisp rounded card right below
// HomeWeatherBadge (x=18..149, y=118..153), strictly within x=18..151, y=118..154,
// clear of StatusBand (y<40), HomeWeatherBadge (y<=113), Sparkle(160,150,9) (x>=151),
// FestivalProp (y>=158), NeedBubble (x>=164), TuanTuan (x>=200) and ActionRail (y>=380).
void HomeMailBadge(MonoFrame& f, uint8_t unread_mail) {
    if (unread_mail == 0) return;
    const int x = 18, y = 118, w = 130, h = 34;
    DrawCardPlate(f, x, y, w, h, 10, 2, 2, 2);

    // Mini sealed envelope on the left (x=27..56, y=125..144).
    const int ex = x + 9, ey = y + 7, ew = 30, eh = 20;
    RoundRectRing(f, ex, ey, ew, eh, 3, 2);
    Stroke(f, ex + 2, ey + eh - 2, ex + 10, ey + 11, 1);
    Stroke(f, ex + ew - 3, ey + eh - 2, ex + ew - 11, ey + 11, 1);
    Stroke(f, ex + 2, ey + 2, ex + ew / 2, ey + 11, 2);
    Stroke(f, ex + ew - 3, ey + 2, ex + ew / 2, ey + 11, 2);
    Disk(f, ex + ew / 2, ey + 11, 4, false);
    Heart(f, ex + ew / 2, ey + 11, 3, true);

    // Crisp 1-bit pixel-drawn "MAIL" label (x=64..105, y=129..140).
    const int my = y + 11, lh = 12;
    const int mx = x + 46;
    FillRect(f, mx, my, 2, lh);
    FillRect(f, mx + 9, my, 2, lh);
    Stroke(f, mx + 1, my + 1, mx + 5, my + 6, 2);
    Stroke(f, mx + 9, my + 1, mx + 5, my + 6, 2);
    const int ax = mx + 14;
    FillRect(f, ax + 2, my, 5, 2);
    FillRect(f, ax, my + 2, 2, lh - 2);
    FillRect(f, ax + 7, my + 2, 2, lh - 2);
    FillRect(f, ax + 2, my + 6, 5, 2);
    const int ix = ax + 12;
    FillRect(f, ix, my, 6, 2);
    FillRect(f, ix + 2, my, 2, lh);
    FillRect(f, ix, my + lh - 2, 6, 2);
    const int lx = ix + 9;
    FillRect(f, lx, my, 2, lh);
    FillRect(f, lx, my + lh - 2, 7, 2);

    // Compact inverted count pill on the right (x=110..141, y=124..145): 1..9 or 9+.
    const int px = x + 92, py = y + 6, pw = 32, ph = 22;
    FillRoundRect(f, px, py, pw, ph, 8, true);
    if (unread_mail <= 9) {
        SizedDigit(f, px + 11, py + 4, static_cast<int>(unread_mail), 10, 14, 2, false);
    } else {
        SizedDigit(f, px + 5, py + 4, 9, 9, 14, 2, false);
        FillRect(f, px + 18, py + 10, 8, 2, false);
        FillRect(f, px + 21, py + 7, 2, 8, false);
    }
}

// ---- Scenes --------------------------------------------------------------------

void HomeScene(MonoFrame& f, const SceneModel& model) {
    const HomeLook& look = model.look;
    const bool bed = look.worn[kSlotBed] != 0, lamp = look.worn[kSlotLamp] != 0;
    const bool prop = look.festival >= 2, bubble = look.need && look.need_level >= 2;
    const bool show_weather = model.weather_icon >= 1 && model.weather_icon <= 5 &&
                              model.pose != ScenePose::Sunrise &&
                              model.pose != ScenePose::Morning;
    const bool show_mail = model.unread_mail > 0 &&
                           model.pose != ScenePose::Sunrise &&
                           model.pose != ScenePose::Morning;
    // Background twinkles and a dithered cushion under the pet (V8: none
    // under the room items, the festival prop or the need bubble).
    if (!bubble && !show_weather) Sparkle(f, 110, 90, 18);
    if (!prop && !bubble) Sparkle(f, 160, 150, 9);
    // Not under the thought cloud or the low-battery bubble.
    if (model.emotion != Emotion::Thinking && model.pose != ScenePose::Yawn &&
        model.pose != ScenePose::TipHot && model.pose != ScenePose::TipCold)
        Sparkle(f, 690, 80, 14);
    if (!lamp) Sparkle(f, 640, 220, 10);
    if (!bed) Sparkle(f, 96, 280, 8);
    if (!lamp) Disk(f, 720, 300, 4);
    if (!prop) Disk(f, 70, 190, 4);
    Shade(f, 400, 356, 198, 19, 4);
    Shade(f, 400, 356, 142, 11, 7);
    if (bed) RoomBed(f);
    if (lamp) RoomLamp(f, look.worn[kSlotLamp]);
    if (prop) FestivalProp(f, look.festival);
    if (model.pose == ScenePose::Sunrise || model.pose == ScenePose::Morning)
        MorningSun(f, model.pose == ScenePose::Morning);
    // V8: a resting, neutral TuanTuan shows how she feels; voice faces,
    // animations and battery / tip pictures keep their own face.
    Emotion emotion = model.emotion;
    const bool resting = model.pose == ScenePose::Still && emotion == Emotion::Neutral;
    if (resting && bubble && look.need == 2) emotion = Emotion::Sleepy;   // Need::Sleepy
    if (resting && bubble && look.need == 4) emotion = Emotion::Curious;  // Need::Bored
    GrowthBehind(f, look.stage, 400, 158);  // V9 C3: longer ears, fluffier tail, bigger
    SittingCat(f, 400, 158, emotion, model.pose, look.worn[kSlotNeck] == 0);
    GrowthFront(f, look.stage, 400, 158);
    Accessories(f, look.worn, look.festival, 400, 158, 100);
    if (bubble && model.pose == ScenePose::Still) NeedBubble(f, look.need, look.need_level, look.wish);
    ActionRail(f, model.home_selection);
    if (model.home_wish_ready && model.home_selection < 5) {
        const int slot_cx = static_cast<int>(model.home_selection) * SceneComposer::kRailSlotWidth +
                            SceneComposer::kRailSlotWidth / 2;
        FillRoundRect(f, slot_cx - 34, SceneComposer::kRailTop - 16, 68, 17, 6, false);
        FillTriangle(f, slot_cx, SceneComposer::kRailTop - 1, slot_cx - 10,
                     SceneComposer::kRailTop - 13, slot_cx + 10, SceneComposer::kRailTop - 13);
        Sparkle(f, slot_cx - 22, SceneComposer::kRailTop - 8, 6);
        Sparkle(f, slot_cx + 22, SceneComposer::kRailTop - 8, 6);
    }
    if (show_weather) HomeWeatherBadge(f, model.weather_icon, model.weather_temp_c);
    if (show_mail) HomeMailBadge(f, model.unread_mail);
    StatusBand(f, model.status);
}

#include "book_hint_draw.inc"  // V9 B3: corner action-hint icon on interactive pages

void ReaderScene(MonoFrame& f, const SceneModel& model) {
    // Hardcover, two pages, shaded gutter and page edges at the bottom.
    FillRoundRect(f, 24, 18, 752, 446, 24);
    for (int side : {0, 1}) {
        const int x = side ? 404 : 44;
        FillRoundRect(f, x, 34, 352, 404, 16, false);
        for (int i = 0; i < 3; ++i) {  // gutter shadow, darker towards the spine
            const int gx = side ? 404 + i * 5 : 391 - i * 5;
            ShadeRect(f, gx, 44, 5, 384, 6 - i * 2);
        }
        for (int i = 0; i < 2; ++i)
            Stroke(f, x + 18, 444 + i * 6, x + 334, 444 + i * 6, 1, false);
    }
    HalfBodyBehind(f, 220, 204, 58, HalfBodyPose::CozyRest, /*max_bottom=*/420);
    CatHead(f, 220, 204, 58, model.emotion);
    HalfBodyFront(f, 220, 204, 58, HalfBodyPose::CozyRest, /*draw_bell=*/true, /*max_bottom=*/420);
    Sparkle(f, 96, 86, 12);
    Sparkle(f, 340, 96, 8);
    Sparkle(f, 330, 360, 10);
    // Right page: soft text bars and a page indicator.
    const int bars[] = {260, 230, 270, 200, 250, 150};
    for (int i = 0; i < 6; ++i) {
        const int y = 92 + i * 44;
        Stroke(f, 452, y + 8, 452 + bars[i], y + 8, 8);
    }
    const int indicators = 5;
    for (int i = 0; i < indicators; ++i) {
        const int x = 520 + i * 30, y = 400;
        if (static_cast<int>(model.book_page % indicators) == i) Disk(f, x, y, 9);
        else Ring(f, x, y, 7, 7, 3);
    }
    // V8 series: a small book with an arrow, "the next book is waiting"
    // (book_page bit 14, see BookScene).
    if ((model.book_page & 0x4000) != 0) {
        FillRoundRect(f, 640, 330, 70, 50, 8);
        FillRoundRect(f, 646, 336, 58, 38, 4, false);
        Stroke(f, 722, 355, 756, 355, 6);
        Stroke(f, 744, 343, 756, 355, 6);
        Stroke(f, 744, 367, 756, 355, 6);
    }
    // V9 B3: corner action-hint badge when an unrevealed interactive page is shown.
    const uint16_t r_overlay = static_cast<uint16_t>((model.book_page >> 8) & 0x3F);
    if (r_overlay >= 13 && r_overlay <= 15)
        DrawBookActionHintBadge(f, static_cast<uint8_t>(r_overlay - 12));
}

// No book to read (no fonts: the child reads the icons). TuanTuan wonders
// on the left; on the right a memory card with an arrow into the slot (no
// card) or an open book with blank pages (no book); at the bottom the home
// card that a press / long press goes back to.
void BookMissingPicture(MonoFrame& f, BookMissing reason) {
    HalfBodyBehind(f, 190, 166, 72, HalfBodyPose::PointRight, /*max_bottom=*/320);
    CatHead(f, 190, 166, 72, Emotion::Curious);
    HalfBodyFront(f, 190, 166, 72, HalfBodyPose::PointRight, /*draw_bell=*/true, /*max_bottom=*/320);
    QuestionMark(f, 318, 82, 26, 10);
    const int cx = 560;
    if (reason == BookMissing::NoCard) {
        // Card with a clipped corner and contacts, an arrow down into a slot.
        const int x = 490, y = 40, w = 140, h = 180, cut = 40;
        FillRoundRect(f, x, y, w, h, 14);
        FillRoundRect(f, x + 10, y + 10, w - 20, h - 20, 8, false);
        FillTriangle(f, x + w - cut - 1, y - 1, x + w + 1, y - 1, x + w + 1, y + cut + 1, false);
        Stroke(f, x + w - cut, y + 2, x + w - 2, y + cut, 10);
        for (int i = 0; i < 4; ++i) FillRoundRect(f, x + 24 + i * 22, y + 26, 12, 40, 4);
        Stroke(f, cx, y + h + 14, cx, 300, 16);
        FillTriangle(f, cx - 40, 290, cx + 40, 290, cx, 336);
        FillRoundRect(f, cx - 110, 344, 220, 16, 8);
    } else {
        // Open book, both pages left blank.
        for (int side : {-1, 1}) {
            Stroke(f, cx, 96, cx + side * 90, 66, 10);
            Stroke(f, cx + side * 90, 66, cx + side * 170, 84, 10);
            Stroke(f, cx + side * 170, 84, cx + side * 170, 290, 10);
            Stroke(f, cx + side * 170, 290, cx + side * 90, 272, 10);
            Stroke(f, cx + side * 90, 272, cx, 302, 10);
        }
        Stroke(f, cx, 96, cx, 302, 10);
        for (int i = 0; i < 3; ++i) Disk(f, cx - 40 + i * 40, 336, 7);  // "nothing here"
    }
    // Home: the inverted rail card with the cat's house.
    const int hx = 400, hy = 420;
    FillRoundRect(f, hx - 72, hy - 46, 144, 92, 20);
    FillTriangle(f, hx - 40, hy - 4, hx + 40, hy - 4, hx, hy - 36, false);
    FillRoundRect(f, hx - 28, hy - 6, 56, 38, 4, false);
    FillRoundRect(f, hx - 9, hy + 10, 18, 22, 3);
}

// Fixed picture kept on the unpowered ePaper: night sky, moon, and TuanTuan
// curled up asleep on a cushion.
void SleepScene(MonoFrame& f, ScenePose pose) {
    // Black sky above a rolling white hill with a stippled horizon.
    for (int y = 0; y < kH; ++y) Span(f, 0, kW - 1, y, true);
    FillEllipse(f, 400, 660, 720, 350, false);
    for (int i = 0; i < 4; ++i)
        for (int y = 280; y < kH; ++y) {
            const int outer = HalfWidth(y - 660, 726 + i * 6, 356 + i * 6);
            if (outer < 0) continue;
            const int inner = HalfWidth(y - 660, 720 + i * 6, 350 + i * 6);
            const uint8_t light = static_cast<uint8_t>(~BayerMask(y, 6 + i * 3));
            if (inner < 0) {
                Span(f, 400 - outer, 400 + outer, y, false, light);
            } else {
                Span(f, 400 - outer, 400 - inner - 1, y, false, light);
                Span(f, 400 + inner + 1, 400 + outer, y, false, light);
            }
        }

    // Moon with a halo ring, and stars.
    Disk(f, 676, 88, 46, false);
    Disk(f, 700, 70, 40, true);
    Ring(f, 676, 88, 64, 64, 2, false);
    const int stars[][3] = {{60, 40, 12}, {250, 70, 8}, {360, 40, 11}, {470, 110, 7},
                            {560, 40, 9}, {430, 200, 6}, {770, 190, 8}, {30, 200, 6}};
    for (const auto& s : stars) Sparkle(f, s[0], s[1], s[2], false);
    const int dots[][2] = {{300, 20}, {400, 150}, {120, 230}, {600, 150}, {730, 250},
                           {520, 230}, {500, 20}, {190, 30}};
    for (const auto& d : dots) Disk(f, d[0], d[1], 2, false);

    // Cozy quilted cushion (strictly y <= 373 < kRailTop = 380).
    FillEllipse(f, 420, 348, 236, 25, false);
    Shade(f, 420, 348, 236, 25, 5);
    Ring(f, 420, 348, 236, 25, 5);
    Arc(f, 420, 348, 218, 17, 15, 165, 2);
    for (int side : {-1, 1}) {
        Disk(f, 420 + side * 238, 348, 7);
        Disk(f, 420 + side * 238, 348, 3, false);
    }

    // Sculpted curled-up plush back & haunch, belly dither, tucked paws, and striped curled tail.
    const int bx = 468, by = 288;
    const int hx_haunch = 546, hy_haunch = 310;
    FillEllipse(f, bx, by, 146, 76, false);  // white halo against the night sky
    FillEllipse(f, hx_haunch, hy_haunch, 76, 54, false);
    // Outer black silhouette combining arched back and fuller curled haunch.
    FillEllipse(f, bx, by, 136, 66, true);
    FillEllipse(f, hx_haunch, hy_haunch, 68, 46, true);
    // Continuous white inner plush fill.
    FillEllipse(f, bx, by, 129, 59, false);
    FillEllipse(f, hx_haunch, hy_haunch, 61, 39, false);
    // Soft belly dither accent tucked low in the curl.
    Shade(f, 456, 326, 76, 20, 3);
    // Curved tabby back stripes along the arched spine.
    Stroke(f, bx - 6, by - 58, bx - 14, by - 36, 8);
    Stroke(f, bx + 28, by - 56, bx + 20, by - 34, 8);
    Stroke(f, bx + 64, by - 46, bx + 54, by - 26, 8);

    // Sleeping head with tucked toe-bean paw beneath cheek and plush curled tail wrapping front.
    const int hx = 326, hy = 278;
    CatHead(f, hx, hy, 72, Emotion::Neutral, Eyes::Closed, /*halo=*/true);
    DrawCutePaw(f, hx - 26, hy + 64, 24, 15, 5, /*pads_top=*/true);
    DrawCutePaw(f, hx + 36, hy + 70, 24, 14, 5, /*pads_top=*/false);
    // Plush striped curled tail wrapping smoothly along the cushion front (y <= 371 < 380).
    DrawPlushCurve(f, 596, 334, 512, 364, 416, 344, 11, 14, 6,
                   /*knockout_start=*/true, /*tabby_tip=*/true);
    Stroke(f, 514, 340, 510, 360, 4);

    // Zzz rising into the sky; the falling-asleep animation adds one at a time.
    const int letters = pose == ScenePose::Zzz1 ? 1 : pose == ScenePose::Zzz2 ? 2 : 3;
    LetterZ(f, 196, 170, 20, 6, false);
    if (letters >= 2) LetterZ(f, 146, 110, 28, 7, false);
    if (letters >= 3) LetterZ(f, 84, 42, 38, 8, false);
}

// ---- V8 sound activities (sound_view.h): parrot, songs, brushing / washing --------

// Music note (quarter note with a flag).
void NoteIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(5, r / 8);
    FillEllipse(f, cx - p(32), cy + p(48), p(34), p(26));
    Stroke(f, cx + p(0), cy + p(40), cx + p(0), cy - p(70), w);
    FillTriangle(f, cx, cy - p(70), cx + p(56), cy - p(36), cx, cy - p(26));
}

// Crescent moon: a lullaby.
void MoonIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    Disk(f, cx, cy, p(78));
    Disk(f, cx + p(34), cy - p(20), p(66), false);
    Sparkle(f, cx + p(62), cy - p(50), p(20));
}

// Tooth brush: slanted handle, head with bristles.
void ToothBrushIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(8, r / 6);
    Stroke(f, cx - p(70), cy + p(66), cx + p(26), cy - p(30), w);
    FillTriangle(f, cx + p(8), cy - p(36), cx + p(44), cy - p(72), cx + p(62), cy - p(54));
    for (int i = 0; i < 4; ++i)
        Stroke(f, cx + p(26) + i * p(12), cy - p(62) - i * p(12), cx + p(46) + i * p(12),
               cy - p(82) - i * p(12), std::max(3, w / 3));
    Sparkle(f, cx - p(50), cy - p(48), p(22));
}

// Water drop with bubbles: hand washing.
void HandWashIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    FillTriangle(f, cx, cy - p(86), cx - p(46), cy + p(8), cx + p(46), cy + p(8));
    Disk(f, cx, cy + p(18), p(48));
    Ring(f, cx + p(70), cy - p(30), p(18), p(18), std::max(3, r / 14));
    Ring(f, cx - p(76), cy + p(40), p(12), p(12), std::max(3, r / 16));
    Ring(f, cx + p(62), cy + p(50), p(10), p(10), std::max(3, r / 16));
}

void PressCue(MonoFrame& f, int cx, int cy, bool filled);  // below

#include "rhythm_draw.inc"       // V9-3B: rhythm band scene & SoundArt 706..712
#include "sound_guess_art.inc"   // V9-3C: sound guess PlayArt 514..544

void SoundArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    switch (static_cast<SoundArt>(art)) {
        case SoundArt::Parrot: GameArtIcon(f, static_cast<uint16_t>(GameArt::Bird), cx, cy, r); break;
        case SoundArt::Song: NoteIcon(f, cx, cy, r); break;
        case SoundArt::Lullaby: MoonIcon(f, cx, cy, r); break;
        case SoundArt::ToothBrush: ToothBrushIcon(f, cx, cy, r); break;
        case SoundArt::HandWash: HandWashIcon(f, cx, cy, r); break;
        case SoundArt::Drum: DrumArtIcon(f, cx, cy, r); break;
        case SoundArt::Maraca: MaracaArtIcon(f, cx, cy, r); break;
        case SoundArt::Horn: HornArtIcon(f, cx, cy, r); break;
        case SoundArt::Bell: BellArtIcon(f, cx, cy, r); break;
        case SoundArt::Xylophone: XylophoneArtIcon(f, cx, cy, r); break;
        case SoundArt::AnimalEar: AnimalSoundCardIcon(f, cx, cy, r); break;
        case SoundArt::CarHorn: VehicleSoundCardIcon(f, cx, cy, r); break;
        default: break;
    }
}

// Hourglass: the sand moves from the top bulb to the bottom as step grows
// 0..steps. Fills first, then the outline on top so the frame stays clean.
void Hourglass(MonoFrame& f, int cx, int cy, int r, int step, int steps) {
    const int h = r, w = r * 62 / 100, bar = std::max(6, r / 9);
    const int steps_safe = std::max(1, steps);
    const int done = std::min(step, steps_safe);
    // Top bulb (apex down) and bottom bulb (apex up).
    const int top_y = cy - h, bot_y = cy + h;
    FillTriangle(f, cx - w, top_y, cx + w, top_y, cx, cy);
    FillTriangle(f, cx - w, bot_y, cx + w, bot_y, cx, cy);
    // Top sand level drops, bottom pile rises.
    const int top_gone = (cy - top_y) * done / steps_safe;
    if (top_gone > 0) FillRect(f, cx - w - 2, top_y, 2 * w + 4, top_gone, false);
    const int bottom_empty = (bot_y - cy) * (steps_safe - done) / steps_safe;
    if (bottom_empty > 0) FillRect(f, cx - w - 2, cy + 1, 2 * w + 4, bottom_empty, false);
    // A thin falling stream while the sand runs.
    if (done > 0 && done < steps_safe) Stroke(f, cx, cy, cx, cy + (bot_y - cy) * 6 / 10, 4);
    // Outline and the two caps.
    for (int side : {-1, 1}) {
        Stroke(f, cx + side * w, top_y, cx, cy, 6);
        Stroke(f, cx + side * w, bot_y, cx, cy, 6);
    }
    FillRoundRect(f, cx - w - 14, top_y - bar, 2 * w + 28, bar, bar / 2);
    FillRoundRect(f, cx - w - 14, bot_y, 2 * w + 28, bar, bar / 2);
}

// The dial centre: "press (and hold)". Filled while it is held / running.
void PressCue(MonoFrame& f, int cx, int cy, bool filled) {
    Ring(f, cx, cy, 44, 44, 7);
    if (filled) Disk(f, cx, cy, 30);
    else Ring(f, cx, cy, 22, 22, 5);
}

#include "sound_draw_v9.inc"  // V9: the parrot's voice cards and scene
#include "english_draw.inc"   // Categorized English flashcards & dedicated EnglishArt icons
#include "course_art_v10.inc" // V10: KPG1 course clue & extended option icons (0x3E01..0x3E50)

const char* SongTitleZh(uint8_t title_code, bool lullaby) {
    switch (title_code) {
        case 1: return "小星星";
        case 2: return "两只老虎";
        case 3: return "小羊羔";
        case 4: return "小鸭子";
        case 5: return "轻柔摇篮曲";
        case 6: return "伦敦桥";
        case 7: return "欢乐颂";
        case 8: return "划小船";
        case 9: return "王老先生";
        case 10: return "晚安摇篮曲";
        case 11: return "精选儿歌";
        case 12: return "伴睡摇篮曲";
        default: return lullaby ? "伴睡摇篮曲" : "精选儿歌";
    }
}

void SoundScene(MonoFrame& f, const GameView& g) {
    if (g.sound == kSoundEnglish) {
        EnglishCardScene(f, g);
        return;
    }
    if (g.sound == kSoundParrot) {  // V9
        ParrotScene(f, g);
        return;
    }
    if (g.sound == kSoundRhythm) {  // V9-3B
        RhythmScene(f, g);
        return;
    }
    constexpr int kCardX = 324, kCardY = 34, kCardW = 316, kCardH = 246, kCx = 482, kCy = 157;
    int head_x = 154;
    Emotion emotion = Emotion::Neutral;
    Eyes eyes = Eyes::ByEmotion;
    HalfBodyPose body_pose = HalfBodyPose::PointRight;
    if (g.sound == kSoundSongs && g.sa == static_cast<uint8_t>(SongPhase::NoSongs)) {
        const uint8_t missing = g.sb >> 4;
        BookMissingPicture(f, missing == static_cast<uint8_t>(SongMissing::NoCard)
                                  ? BookMissing::NoCard
                                  : BookMissing::NoBook);
        return;
    }
    switch (g.sound) {
        case kSoundSongs: {
            const bool lullaby = (g.sb & 0x0F) == static_cast<uint8_t>(SongKind::Lullaby);
            if (g.sa == static_cast<uint8_t>(SongPhase::Playing)) {
                static const int kSway[4] = {-20, 0, 20, 0};
                head_x += kSway[g.sc & 3];
                emotion = lullaby ? Emotion::Sleepy : Emotion::Happy;
                eyes = lullaby ? Eyes::Closed : Eyes::ByEmotion;
                body_pose = lullaby ? HalfBodyPose::CozyRest : HalfBodyPose::CupEar;
            } else if (g.sa == static_cast<uint8_t>(SongPhase::Loading)) {
                emotion = Emotion::Thinking;
                body_pose = HalfBodyPose::ChinThink;
            } else {
                emotion = Emotion::Happy;
                body_pose = HalfBodyPose::PointRight;
            }
            break;
        }
        default: {  // brush / wash
            const auto phase = static_cast<RoutinePhase>(g.sa);
            emotion = phase == RoutinePhase::Praise ? Emotion::Happy : Emotion::Neutral;
            eyes = phase == RoutinePhase::Praise ? Eyes::Laugh : Eyes::ByEmotion;
            body_pose =
                phase == RoutinePhase::Praise ? HalfBodyPose::CheerUp : HalfBodyPose::PointRight;
            break;
        }
    }
    HalfBodyBehind(f, head_x, 152, 70, body_pose);
    CatHead(f, head_x, 152, 70, emotion, eyes);
    HalfBodyFront(f, head_x, 152, 70, body_pose);
    DrawCardPlate(f, kCardX, kCardY, kCardW, kCardH, 30, 4, 4, 4);

    if (g.sound == kSoundSongs) {
        const bool lullaby = (g.sb & 0x0F) == static_cast<uint8_t>(SongKind::Lullaby);
        const auto sp = static_cast<SongPhase>(g.sa);
        const char* song_tip =
            sp == SongPhase::Playing ? (lullaby ? "摇篮曲轻柔伴睡中" : "儿歌播放中 短按选歌")
            : sp == SongPhase::Timer ? "拨轮选时长 短按开始"
            : sp == SongPhase::Loading ? "正在打开儿歌"
                                       : "上下选儿歌 短按播放";
        DrawTopSafeHintZh(f, kCx, 3, song_tip, 1);

        if (sp == SongPhase::List || sp == SongPhase::Loading || sp == SongPhase::Playing) {
            const char* title = SongTitleZh(g.round, lullaby);
            const int tw = MeasureZhTextWidth(title, 2, ZhSize::Large);
            const int cap_w = Clamp(tw + 40, 148, 268);
            FillRoundRect(f, kCx - cap_w / 2, 48, cap_w, 34, 17, false);
            RoundRectRing(f, kCx - cap_w / 2, 48, cap_w, 34, 17, 3);
            DrawZhCentered(f, kCx, 54, title, true, false, 2, ZhSize::Large);
            SoundArtIcon(f, static_cast<uint16_t>(lullaby ? SoundArt::Lullaby : SoundArt::Song),
                         kCx, 158, 74);
            const int clamped_n = std::min<int>(g.option_count, static_cast<int>(kMaxSongs));
            if (clamped_n > 0) {
                const int idx = Clamp(static_cast<int>(g.highlight) + 1, 1, clamped_n);
                char track_buf[16];
                std::snprintf(track_buf, sizeof(track_buf), "%d / %d", idx, clamped_n);
                DrawEngSmallCentered(f, kCx, 236, track_buf, true, 1);
            }
        } else {
            SoundArtIcon(f, static_cast<uint16_t>(lullaby ? SoundArt::Lullaby : SoundArt::Song),
                         kCx, kCy, 110);
        }

        if (sp == SongPhase::Playing) {
            Sparkle(f, 268, 96, 14);
            Sparkle(f, 40, 120, 10);
            if (g.sd) GameDots(f, g.sd, 400, 392, 62);  // bedtime: 10 / 20 / 30 minutes
        } else if (sp == SongPhase::Timer) {
            GameDots(f, std::max<int>(1, g.sd), 400, 392, 62);
        } else if (sp == SongPhase::List) {
            // One dot per song, the chosen one big and ringed.
            const int n = std::min<int>(g.option_count, static_cast<int>(kMaxSongs));
            const int pitch = n > 1 ? std::min(64, 640 / n) : 0;
            const int x0 = 400 - pitch * (n - 1) / 2;
            for (int i = 0; i < n; ++i) {
                const int x = x0 + i * pitch, y = 392;
                if (i == g.highlight) {
                    Ring(f, x, y, 26, 26, 6);
                    Disk(f, x, y, 12);
                } else {
                    Disk(f, x, y, 8);
                }
            }
        }
        return;
    }

    // Brushing / washing: the hourglass in the card, the activity badge above it.
    const auto phase = static_cast<RoutinePhase>(g.sa);
    const bool is_brush = g.sound == kSoundBrush;
    const char* routine_tip =
        phase == RoutinePhase::Praise ? (is_brush ? "小牙齿刷得真干净" : "小手洗得真干净")
        : phase == RoutinePhase::Running ? (is_brush ? "跟着沙漏刷满两分钟" : "搓搓小手洗满二十秒")
                                         : (is_brush ? "按一下开始两分钟计时" : "按一下开始洗手计时");
    DrawTopSafeHintZh(f, kCx, 3, routine_tip, 1);
    Hourglass(f, kCx, kCy + 6, 92, phase == RoutinePhase::Praise ? g.sc : g.sb, g.sc);
    SoundArtIcon(f, static_cast<uint16_t>(g.sound == kSoundBrush ? SoundArt::ToothBrush
                                                                : SoundArt::HandWash),
                 kCardX + 66, kCardY + 68, 44);
    if (phase == RoutinePhase::Ready) {
        PressCue(f, 400, 392, false);
    } else if (phase == RoutinePhase::Running) {
        Disk(f, 400, 392, 10);  // quietly counting
    } else if (phase == RoutinePhase::Praise) {
        Heart(f, 52, 64, 22);
        Heart(f, 254, 54, 16);
        Sparkle(f, 276, 150, 14);
        Sparkle(f, 560, 330, 14);
    }
}

#include "shelf_draw.inc"  // V9: the bookshelf picture
#include "guide_draw.inc"  // V10: compact child action hint badges

}  // namespace

void SceneComposer::Render(const SceneModel& model, MonoFrame& output) {
    output.Clear();
    if (BookMissingOf(model) != BookMissing::None) {
        BookMissingPicture(output, BookMissingOf(model));
    } else if (model.kind == SceneKind::Reader) {
        ReaderScene(output, model);
    } else if (model.kind == SceneKind::Sleep) {
        SleepScene(output, model.pose);
    } else if (model.kind == SceneKind::Parent) {
        ParentScene(output, model.parent);
    } else if (model.kind == SceneKind::Game) {
        GameScene(output, model.game);
    } else if (model.kind == SceneKind::Care) {
        CareScene(output, model.care);  // V8
    } else if (model.kind == SceneKind::Shelf) {
        ShelfPicture(output, model.shelf);  // V9
    } else {
        HomeScene(output, model);
    }
    RenderActionGuideOverlay(output, model);
}

void RenderShelfBookmarkPreview(const SceneModel& model,
                                const std::array<uint8_t, 3>& resume_pages,
                                MonoFrame& output) {
    SceneComposer::Render(model, output);
    for (size_t i = 0; i < ShelfView::kVisible; ++i) {
        if (!model.shelf.cards[i].present || resume_pages[i] == 0) continue;
        const int x = kShelfCardX0 + static_cast<int>(i) * (kShelfCardW + kShelfCardGap);
        DrawBookResumeRibbon(output, x, kShelfCardY, resume_pages[i]);
    }
}

void RenderParentArchivePage2Preview(const SceneModel& base_model, uint8_t save_slot,
                                     uint8_t save_status, uint8_t active_row, bool editing,
                                     MonoFrame& output) {
#ifdef KID_APP_HAS_PARENT_SAVE_ITEMS
    SceneModel m = base_model;
    m.kind = SceneKind::Parent;
    m.parent.cursor = active_row;
    m.parent.editing = editing;
    m.parent.care.save_slot = save_slot;
    m.parent.care.save_status = save_status;
    SceneComposer::Render(m, output);
#else
    output.Clear();
    ParentView pv = base_model.parent;
    pv.page = ParentPage::Menu;
    pv.cursor = active_row;
    pv.editing = editing;
    Disk(output, 44, 32, 17);
    for (int a = 0; a < 360; a += 45) Ray(output, 44, 32, a, 16, 22, true);
    Disk(output, 44, 32, 7, false);
    ParentHeader(output);
    for (uint8_t p = 0; p < kParentPageCount; ++p) {
        if (p == 1) Disk(output, 376 + p * 24, 36, 7);
        else Ring(output, 376 + p * 24, 36, 7, 7, 3);
    }
    for (uint8_t row = 9; row < 14; ++row) {
        ParentRow(output, pv, row);
    }
    if (active_row != 13) {
        FillRect(output, 40, kParentRowTop + 5 * kParentRowH - 1, 720, 1);
    }
    for (uint8_t row = 14; row <= 16; ++row) {
        const uint8_t slot = row % kParentRowsPerPage;
        const int top = kParentRowTop + slot * kParentRowH;
        const int cy = top + kParentRowH / 2;
        const bool sel = (row == active_row);
        const bool ed = sel && editing;
        if (ed) FillRoundRect(output, 12, top + 2, 776, kParentRowH - 4, 14);
        else if (sel) RoundRectRing(output, 12, top + 2, 776, kParentRowH - 4, 14, 5);
        else if (row < 16) FillRect(output, 40, top + kParentRowH - 1, 720, 1);
        const bool ink = !ed;
        if (row == 14) {
            DrawParentSaveSlotIcon(output, 72, cy, ink);
            DrawParentSaveSlotValue(output, save_slot, cy, ink);
        } else if (row == 15) {
            DrawParentSdCardIcon(output, 72, cy, /*restore=*/false, ink);
            DrawParentSdActionValue(output, /*restore=*/false, save_status, cy, ink);
        } else {
            DrawParentSdCardIcon(output, 72, cy, /*restore=*/true, ink);
            DrawParentSdActionValue(output, /*restore=*/true, save_status, cy, ink);
        }
        if (const char* title = ParentArchiveRowTitleZh(row)) {
            DrawZhText(output, 588, cy - kZhLargeHeight / 2, title, ink, 2, ZhSize::Large);
        }
        if (ed) {
            FillTriangle(output, 740, cy - 4, 760, cy - 4, 750, cy - 18, false);
            FillTriangle(output, 740, cy + 4, 760, cy + 4, 750, cy + 18, false);
        }
    }
#endif
}

}  // namespace kid_app
