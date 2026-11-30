// V10 parent menu page-2 readability tests (parent_draw_v9.inc):
//   - AgeBand row displays hyphenated age ranges "3-4", "4-5", "5-6" (and "6+"),
//     never a bare lone digit that could be mistaken for a level number.
//   - BirthMonth and BirthDay rows display distinct 'M' / 'D' badges before
//     their two-digit values (e.g. "M 06" / "D 01"), in both normal and
//     inverted editing modes, while staying strictly inside each row's band.
#include "kid_app/care_store.h"
#include "kid_app/scene_model.h"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <vector>

namespace kid_app_test_parent_v9 {
namespace {

using namespace kid_app;

constexpr int kParentTop = 72;
constexpr int kParentRowH = 45;
constexpr int kParentValueX = 150;
constexpr int kDigitW = 18;
constexpr int kDigitH = 30;

void RenderParent(const ParentView& view, MonoFrame& out) {
    SceneModel model{};
    model.kind = SceneKind::Parent;
    model.parent = view;
    SceneComposer::Render(model, out);
}

int CountForeground(const MonoFrame& f, int x0, int y0, int x1, int y1, bool black_ink) {
    int count = 0;
    for (int y = y0; y <= y1; ++y) {
        for (int x = x0; x <= x1; ++x) {
            if (f.IsBlack(x, y) == black_ink) ++count;
        }
    }
    return count;
}

bool RectIdentical(const MonoFrame& a, int ax0, const MonoFrame& b, int bx0, int w, int y0,
                   int y1) {
    for (int y = y0; y <= y1; ++y) {
        for (int dx = 0; dx < w; ++dx) {
            if (a.IsBlack(ax0 + dx, y) != b.IsBlack(bx0 + dx, y)) return false;
        }
    }
    return true;
}

bool DiffersOnlyInRowBand(const MonoFrame& a, const MonoFrame& b, int y0, int y1) {
    bool any = false;
    for (int y = 0; y < MonoFrame::kHeight; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            if (a.IsBlack(x, y) == b.IsBlack(x, y)) continue;
            if (y < y0 || y >= y1) return false;
            any = true;
        }
    }
    return any;
}

void AssertStatusBoxesUntouched(const MonoFrame& base, const MonoFrame& f) {
    for (int y = 0; y < SceneComposer::kStatusBottom; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            if (SceneComposer::InStatusBox(x, y)) {
                assert(base.IsBlack(x, y) == f.IsBlack(x, y));
            }
        }
    }
}

void TestAgeBandHyphenatedRanges() {
    const uint8_t age_row = static_cast<uint8_t>(ParentItem::AgeBand);
    const int slot = age_row % kParentRowsPerPage;
    const int row_y0 = kParentTop + slot * kParentRowH;
    const int row_y1 = row_y0 + kParentRowH;
    const int cy = row_y0 + kParentRowH / 2;
    const int dy0 = cy - kDigitH / 2;
    const int dy1 = dy0 + kDigitH - 1;

    for (bool editing : {false, true}) {
        const bool fg_black = !editing;
        std::vector<MonoFrame> frames(5);
        for (uint8_t band = 0; band <= 4; ++band) {
            ParentView v{};
            v.cursor = age_row;
            v.editing = editing;
            v.care.age_band = band;
            RenderParent(v, frames[band]);
            for (uint8_t prev = 0; prev < band; ++prev) {
                assert(frames[band].Data() != frames[prev].Data());
                assert(DiffersOnlyInRowBand(frames[prev], frames[band], row_y0, row_y1));
                AssertStatusBoxesUntouched(frames[0], frames[band]);
            }
        }

        // Unset (band == 0): dash only at kParentValueX, no second digit at x >= 196.
        assert(CountForeground(frames[0], kParentValueX, cy - 3, kParentValueX + 43, cy + 2,
                               fg_black) == 44 * 6);
        assert(CountForeground(frames[0], kParentValueX + kDigitW + 28, dy0,
                               kParentValueX + 2 * kDigitW + 27, dy1, fg_black) == 0);

        // Bands 1..3 render "3-4", "4-5", "5-6" with clean air gaps around a 14x5 hyphen.
        const int left_x0 = kParentValueX;
        const int left_x1 = left_x0 + kDigitW - 1;
        const int gap1_x0 = left_x1 + 2;
        const int gap1_x1 = left_x0 + kDigitW + 5;
        const int hyph_x0 = left_x0 + kDigitW + 7;
        const int hyph_x1 = hyph_x0 + 13;
        const int gap2_x0 = hyph_x1 + 2;
        const int gap2_x1 = left_x0 + kDigitW + 26;
        const int right_x0 = left_x0 + kDigitW + 28;
        const int right_x1 = right_x0 + kDigitW - 1;

        for (uint8_t band : {uint8_t{1}, uint8_t{2}, uint8_t{3}}) {
            const MonoFrame& f = frames[band];
            assert(CountForeground(f, left_x0, dy0, left_x1, dy1, fg_black) >= 140);
            assert(CountForeground(f, gap1_x0, dy0, gap1_x1, dy1, fg_black) == 0);
            assert(CountForeground(f, hyph_x0, cy - 2, hyph_x1, cy + 2, fg_black) == 14 * 5);
            assert(CountForeground(f, hyph_x0, dy0, hyph_x1, cy - 5, fg_black) == 0);
            assert(CountForeground(f, hyph_x0, cy + 5, hyph_x1, dy1, fg_black) == 0);
            assert(CountForeground(f, gap2_x0, dy0, gap2_x1, dy1, fg_black) == 0);
            assert(CountForeground(f, right_x0, dy0, right_x1, dy1, fg_black) >= 140);
        }

        // Bridging digits prove exact ranges: "3-4" right '4' == "4-5" left '4',
        // and "4-5" right '5' == "5-6" left '5'.
        assert(RectIdentical(frames[1], right_x0, frames[2], left_x0, kDigitW, dy0, dy1));
        assert(RectIdentical(frames[2], right_x0, frames[3], left_x0, kDigitW, dy0, dy1));
        assert(!RectIdentical(frames[1], left_x0, frames[1], right_x0, kDigitW, dy0, dy1));

        // Band 4 ("6+") matches "5-6" right '6' on its left digit, plus a '+' sign.
        assert(RectIdentical(frames[3], right_x0, frames[4], left_x0, kDigitW, dy0, dy1));
        assert(CountForeground(frames[4], kParentValueX + kDigitW + 8, cy - 8,
                               kParentValueX + kDigitW + 23, cy + 7, fg_black) >= 90);
    }
}

void TestBirthMonthAndDayBadges() {
    const uint8_t month_row = static_cast<uint8_t>(ParentItem::BirthMonth);
    const uint8_t day_row = static_cast<uint8_t>(ParentItem::BirthDay);
    const int m_slot = month_row % kParentRowsPerPage;
    const int d_slot = day_row % kParentRowsPerPage;
    const int m_cy = kParentTop + m_slot * kParentRowH + kParentRowH / 2;
    const int d_cy = kParentTop + d_slot * kParentRowH + kParentRowH / 2;

    ParentView v{};
    v.cursor = month_row;
    v.care.birth_month = 6;
    v.care.birth_day = 6;  // identical digits ("06" vs "06"): 'M' vs 'D' still distinguishes!
    MonoFrame f;
    RenderParent(v, f);

    const int m_ink = CountForeground(f, 110, m_cy - 13, 138, m_cy + 13, true);
    const int d_ink = CountForeground(f, 110, d_cy - 13, 138, d_cy + 13, true);
    assert(m_ink >= 140);
    assert(d_ink >= 140);

    // Clear visual separation between 'M'/'D' badge and two-digit value at x = 150.
    assert(CountForeground(f, 140, m_cy - 15, 148, m_cy + 15, true) == 0);
    assert(CountForeground(f, 140, d_cy - 15, 148, d_cy + 15, true) == 0);

    // 'M' and 'D' glyph slices are distinct even when both values are 06.
    bool glyph_differs = false;
    for (int dy = -13; dy <= 13; ++dy) {
        for (int x = 110; x <= 138; ++x) {
            if (f.IsBlack(x, m_cy + dy) != f.IsBlack(x, d_cy + dy)) {
                glyph_differs = true;
            }
        }
    }
    assert(glyph_differs);

    // Editing mode inverts 'M' and 'D' cleanly to white-on-black within their own rows.
    ParentView edit_m = v;
    edit_m.cursor = month_row;
    edit_m.editing = true;
    MonoFrame fm;
    RenderParent(edit_m, fm);
    assert(DiffersOnlyInRowBand(f, fm, kParentTop + m_slot * kParentRowH,
                                kParentTop + (m_slot + 1) * kParentRowH));
    assert(CountForeground(fm, 110, m_cy - 13, 138, m_cy + 13, false) >= 140);

    ParentView edit_d = v;
    edit_d.cursor = day_row;
    edit_d.editing = true;
    ParentView sel_d = v;
    sel_d.cursor = day_row;
    ParentView sel_d_val = sel_d;
    sel_d_val.care.birth_day = 25;
    MonoFrame fsel_d, fsel_d_val, fd;
    RenderParent(sel_d, fsel_d);
    RenderParent(sel_d_val, fsel_d_val);
    RenderParent(edit_d, fd);
    // Changing BirthDay value stays strictly in its 45 px row; editing also flips
    // V8's candle-flame tip at (x=72, y = row_top - 1), while x >= 100 ('D' + digits)
    // stays strictly inside [row_top, row_bottom).
    assert(DiffersOnlyInRowBand(fsel_d, fsel_d_val, kParentTop + d_slot * kParentRowH,
                                kParentTop + (d_slot + 1) * kParentRowH));
    assert(DiffersOnlyInRowBand(fsel_d, fd, kParentTop + d_slot * kParentRowH - 1,
                                kParentTop + (d_slot + 1) * kParentRowH));
    for (int y = 0; y < MonoFrame::kHeight; ++y) {
        if (y >= kParentTop + d_slot * kParentRowH && y < kParentTop + (d_slot + 1) * kParentRowH)
            continue;
        for (int x = 100; x < MonoFrame::kWidth; ++x) {
            assert(fsel_d.IsBlack(x, y) == fd.IsBlack(x, y));
        }
    }
    assert(CountForeground(fd, 110, d_cy - 13, 138, d_cy + 13, false) >= 140);
}

}  // namespace

void RunParentMenuV9DrawTests() {
    TestAgeBandHyphenatedRanges();
    TestBirthMonthAndDayBadges();
}

}  // namespace kid_app_test_parent_v9

#ifndef KID_APP_EMBED_PARENT_MENU_V9_TEST
int main() {
    kid_app_test_parent_v9::RunParentMenuV9DrawTests();
    std::puts("PASS: V10 parent menu page-2 age ranges (3-4/4-5/5-6/6+) and M/D birthday badges");
    return 0;
}
#endif
