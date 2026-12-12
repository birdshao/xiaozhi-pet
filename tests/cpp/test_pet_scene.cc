#include "kid_app/scene_model.h"

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <vector>

using kid_app::Emotion;
using kid_app::MonoFrame;
using kid_app::SceneComposer;
using kid_app::SceneKind;
using kid_app::SceneModel;

int main() {
    static_assert(MonoFrame::kSize == 48000, "Expected 800*480/8");
    MonoFrame frame;
    assert(frame.Data().size() == 48000);
    assert(std::all_of(frame.Data().begin(), frame.Data().end(),
                       [](uint8_t n) { return n == 0xFF; }));
    frame.SetPixel(0, 0, true);
    frame.SetPixel(799, 479, true);
    frame.SetPixel(-1, 0, true);  // Bounds safety.
    frame.SetPixel(800, 10, true);
    assert(frame.IsBlack(0, 0));
    assert(frame.IsBlack(799, 479));
    assert(!frame.IsBlack(-1, 0));

    // Byte-wise spans: exact inclusive ends inside and across bytes, clipping,
    // repeating masks, and painting white back.
    {
        MonoFrame span;
        span.PaintSpan(3, 20, 5, 0xFF, true);
        for (int x = 0; x < 30; ++x) assert(span.IsBlack(x, 5) == (x >= 3 && x <= 20));
        assert(!span.IsBlack(10, 4) && !span.IsBlack(10, 6));
        span.PaintSpan(-50, 2000, 7, 0xAA, true);  // every other pixel, clipped
        for (int x = 0; x < MonoFrame::kWidth; ++x) assert(span.IsBlack(x, 7) == (x % 2 == 0));
        span.PaintSpan(5, 5, 5, 0xFF, false);
        assert(!span.IsBlack(5, 5) && span.IsBlack(4, 5) && span.IsBlack(6, 5));
        span.PaintSpan(9, 2, 9, 0xFF, true);  // empty
        span.PaintSpan(0, 799, 480, 0xFF, true);  // off-frame row
        for (int x = 0; x < MonoFrame::kWidth; ++x) assert(!span.IsBlack(x, 9));
    }

    MonoFrame happy, sleepy, book;
    SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Happy, 1}, happy);
    SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Sleepy, 1}, sleepy);
    SceneComposer::Render(SceneModel{SceneKind::Reader, Emotion::Curious, 2}, book);
    assert(happy.Data() != sleepy.Data());
    assert(happy.Data() != book.Data());
    assert(sleepy.Data() != book.Data());
    assert(book.IsBlack(38, 30));     // Reader outer frame.

    SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Happy, 1}, book);
    assert(book.Data() == happy.Data());  // Rendering is deterministic.

    // Home action rail: five 160 px card slots on y 380..479; the selected
    // card is inverted (solid black). Selection changes only touch the rail.
    {
        static_assert(SceneComposer::kRailTop == 380, "rail band");
        static_assert(SceneComposer::kRailSlotWidth * 5 == MonoFrame::kWidth, "slots");
        MonoFrame story, feed;
        SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Neutral, 1, 1}, story);
        SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Neutral, 1, 3}, feed);
        assert(story.Data() != feed.Data());
        for (int y = 0; y < SceneComposer::kRailTop; ++y) {
            for (int x = 0; x < MonoFrame::kWidth; ++x)
                assert(story.IsBlack(x, y) == feed.IsBlack(x, y));
        }
        // Card interiors near the top-left corner: black only when selected.
        assert(story.IsBlack(180, 400) && !feed.IsBlack(180, 400));
        assert(feed.IsBlack(500, 400) && !story.IsBlack(500, 400));
        // Every slot shows an icon (some ink near its centre band).
        for (int slot = 0; slot < 5; ++slot) {
            bool ink = false;
            for (int y = 395; y < 465 && !ink; ++y)
                for (int x = slot * 160 + 40; x < slot * 160 + 120 && !ink; ++x)
                    ink = story.IsBlack(x, y);
            assert(ink);
        }
        // Out-of-range selection draws no highlight instead of crashing.
        MonoFrame none;
        SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Neutral, 1, 9}, none);
        assert(!none.IsBlack(180, 400) && !none.IsBlack(500, 400));
        // The pet face stays fully above the rail.
        for (int x = 0; x < MonoFrame::kWidth; ++x)
            assert(!story.IsBlack(x, SceneComposer::kRailTop - 2));
    }

    // Expression and animation poses only touch the pet area: the action
    // rail band is identical (RefreshPlanner keeps separate budgets).
    {
        MonoFrame still;
        SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Neutral, 1, 2}, still);
        for (Emotion emotion : {Emotion::Neutral, Emotion::Happy, Emotion::Curious,
                                Emotion::Sleepy, Emotion::Surprised, Emotion::Listening,
                                Emotion::Thinking, Emotion::Speaking}) {
            for (kid_app::ScenePose pose :
                 {kid_app::ScenePose::Still, kid_app::ScenePose::Blink, kid_app::ScenePose::Wave,
                  kid_app::ScenePose::Hearts1, kid_app::ScenePose::Hearts2,
                  kid_app::ScenePose::Giggle, kid_app::ScenePose::Dizzy1,
                  kid_app::ScenePose::Dizzy2, kid_app::ScenePose::Sunrise,
                  kid_app::ScenePose::Morning, kid_app::ScenePose::Charging,
                  kid_app::ScenePose::Yawn, kid_app::ScenePose::TipHot,
                  kid_app::ScenePose::TipCold}) {
                MonoFrame other;
                SceneComposer::Render(SceneModel{SceneKind::Home, emotion, 1, 2, pose}, other);
                for (int y = SceneComposer::kRailTop - 2; y < MonoFrame::kHeight; ++y)
                    for (int x = 0; x < MonoFrame::kWidth; ++x)
                        assert(other.IsBlack(x, y) == still.IsBlack(x, y));
            }
        }
        // Each pose is visibly different from the resting picture.
        for (kid_app::ScenePose pose :
             {kid_app::ScenePose::Blink, kid_app::ScenePose::Wave, kid_app::ScenePose::Hearts1,
              kid_app::ScenePose::Hearts2, kid_app::ScenePose::Giggle, kid_app::ScenePose::Dizzy1,
              kid_app::ScenePose::Dizzy2, kid_app::ScenePose::Sunrise,
              kid_app::ScenePose::Morning, kid_app::ScenePose::Charging,
              kid_app::ScenePose::Yawn, kid_app::ScenePose::TipHot,
              kid_app::ScenePose::TipCold}) {
            MonoFrame other;
            SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Neutral, 1, 2, pose}, other);
            assert(other.Data() != still.Data());
        }
        // Good morning (V3-04): a sun in the top-left corner (rising behind
        // a cloud, then up), the stretch differs from the wave, and the pet
        // still clears the rail.
        {
            MonoFrame sunrise, morning;
            SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Happy, 1, 2,
                                             kid_app::ScenePose::Sunrise}, sunrise);
            SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Happy, 1, 2,
                                             kid_app::ScenePose::Morning}, morning);
            assert(sunrise.Data() != morning.Data());
            auto ink = [](const MonoFrame& f, int x0, int y0, int x1, int y1) {
                int n = 0;
                for (int y = y0; y < y1; ++y)
                    for (int x = x0; x < x1; ++x) n += f.IsBlack(x, y) ? 1 : 0;
                return n;
            };
            // Sun outline and rays near (132, 140); none on the resting home.
            assert(ink(morning, 40, 50, 230, 230) > 1500 && ink(sunrise, 40, 50, 230, 230) > 1500);
            assert(ink(still, 60, 60, 210, 210) < 600);
            // Rays above the sun: longer once it is up.
            assert(ink(morning, 60, 50, 210, 92) > ink(sunrise, 60, 50, 210, 92));
            // The cloud's lower outline only while rising.
            assert(ink(sunrise, 60, 196, 210, 216) > ink(morning, 60, 196, 210, 216));
            // Stretching: both paws up beside the head; waving: right paw only.
            assert(ink(sunrise, 216, 90, 272, 140) > 300 && ink(sunrise, 528, 90, 584, 140) > 300);
            assert(ink(morning, 216, 90, 272, 140) < 100);
            for (int x = 0; x < MonoFrame::kWidth; ++x)
                assert(!sunrise.IsBlack(x, SceneComposer::kRailTop - 2) &&
                       !morning.IsBlack(x, SceneComposer::kRailTop - 2));
        }
        // V6-01 voice faces: each one differs from the resting picture and
        // from the others, and all of them stay inside the screen above the
        // rail (rail band checked in the loop above).
        {
            const Emotion voice[] = {Emotion::Listening, Emotion::Thinking, Emotion::Speaking};
            MonoFrame faces[3];
            for (int i = 0; i < 3; ++i) {
                SceneComposer::Render(SceneModel{SceneKind::Home, voice[i], 1, 2}, faces[i]);
                assert(faces[i].Data() != still.Data());
                for (int x = 0; x < MonoFrame::kWidth; ++x)
                    assert(!faces[i].IsBlack(x, SceneComposer::kRailTop - 2));
            }
            assert(faces[0].Data() != faces[1].Data() && faces[1].Data() != faces[2].Data() &&
                   faces[0].Data() != faces[2].Data());
            // Listening: sound waves right of the raised paw. Thinking: a
            // cloud top right. Speaking: sound arcs on both sides.
            auto ink = [](const MonoFrame& f, int x0, int y0, int x1, int y1) {
                for (int y = y0; y < y1; ++y)
                    for (int x = x0; x < x1; ++x)
                        if (f.IsBlack(x, y)) return true;
                return false;
            };
            assert(ink(faces[0], 600, 90, 650, 170) && !ink(still, 600, 90, 650, 170));
            assert(ink(faces[1], 600, 20, 680, 80) && !ink(still, 600, 20, 680, 60));
            assert(ink(faces[2], 200, 160, 240, 240) && ink(faces[2], 560, 160, 600, 240));
            assert(!ink(still, 200, 160, 240, 240));
        }
        // V3-05 battery poses: eating electricity (a bolt left of the head,
        // whatever the expression) and the yawn with its "charge me" bubble
        // (top right, below the status band).
        {
            auto count = [](const MonoFrame& f, int x0, int y0, int x1, int y1) {
                int n = 0;
                for (int y = y0; y < y1; ++y)
                    for (int x = x0; x < x1; ++x) n += f.IsBlack(x, y) ? 1 : 0;
                return n;
            };
            MonoFrame eat, eat_curious, yawn, yawn_thinking;
            SceneComposer::Render(
                SceneModel{SceneKind::Home, Emotion::Neutral, 1, 2, kid_app::ScenePose::Charging},
                eat);
            SceneComposer::Render(
                SceneModel{SceneKind::Home, Emotion::Curious, 1, 2, kid_app::ScenePose::Charging},
                eat_curious);
            SceneComposer::Render(
                SceneModel{SceneKind::Home, Emotion::Neutral, 1, 2, kid_app::ScenePose::Yawn}, yawn);
            SceneComposer::Render(
                SceneModel{SceneKind::Home, Emotion::Thinking, 1, 2, kid_app::ScenePose::Yawn},
                yawn_thinking);
            assert(eat.Data() != yawn.Data());
            // The pose decides the face: no "?" or thought dots on top.
            assert(eat.Data() == eat_curious.Data() && yawn.Data() == yawn_thinking.Data());
            assert(count(eat, 170, 80, 240, 170) > 1200 && count(still, 170, 80, 240, 170) < 100);
            assert(count(yawn, 596, 70, 650, 100) > 400 && count(still, 596, 70, 650, 100) < 50);
            assert(count(yawn, 390, 196, 410, 218) > 350 && count(still, 390, 196, 410, 218) < 150);
            // The bubble keeps the thinking cloud's place: below the band.
            for (int y = 0; y < 44; ++y)
                for (int x = 560; x < 700; ++x) assert(!yawn.IsBlack(x, y));
        }
        // Falling asleep: Zzz1 < Zzz2 < Still (all three letters).
        MonoFrame z1, z2, z3;
        SceneComposer::Render(SceneModel{SceneKind::Sleep, Emotion::Sleepy, 1, 1,
                                         kid_app::ScenePose::Zzz1}, z1);
        SceneComposer::Render(SceneModel{SceneKind::Sleep, Emotion::Sleepy, 1, 1,
                                         kid_app::ScenePose::Zzz2}, z2);
        SceneComposer::Render(SceneModel{SceneKind::Sleep, Emotion::Sleepy, 1, 1}, z3);
        assert(z1.Data() != z2.Data() && z2.Data() != z3.Data());
        auto white = [](const MonoFrame& f) {
            int n = 0;
            for (int y = 0; y < 300; ++y)
                for (int x = 0; x < 300; ++x) n += f.IsBlack(x, y) ? 0 : 1;
            return n;
        };
        assert(white(z1) < white(z2) && white(z2) < white(z3));  // white letters on the sky
    }

    // Sleep scene: what the ePaper keeps after power-off. No action rail
    // (nothing to press while asleep), sleeping eyes, a moon and "Zzz".
    {
        MonoFrame sleep, home;
        SceneComposer::Render(SceneModel{SceneKind::Sleep, Emotion::Happy, 3, 2}, sleep);
        SceneComposer::Render(SceneModel{SceneKind::Home, Emotion::Sleepy, 1, 1}, home);
        assert(sleep.Data() != home.Data());
        for (int x = 0; x < MonoFrame::kWidth; ++x)
            assert(!sleep.IsBlack(x, SceneComposer::kRailTop));  // no rail line
        // Always the sleeping face, whatever emotion/page/selection it gets.
        MonoFrame other;
        SceneComposer::Render(SceneModel{SceneKind::Sleep, Emotion::Surprised, 9, 0}, other);
        assert(other.Data() == sleep.Data());
        bool moon = false;  // top-right corner holds the moon
        for (int y = 30; y < 140 && !moon; ++y)
            for (int x = 600; x < 760 && !moon; ++x) moon = sleep.IsBlack(x, y);
        assert(moon);
    }

    // Status band (V2-05): two top corner boxes. Status changes only touch
    // pixels inside them (never the pet or the rail), nothing else on the
    // home screen ever draws there, and reader/sleep ignore the status.
    {
        using kid_app::NetworkState;
        using kid_app::ScenePose;
        using kid_app::StatusBar;
        static_assert(SceneComposer::kStatusBottom <= 40, "thin band");
        static_assert(SceneComposer::kStatusLeftEnd < SceneComposer::kStatusRightStart, "boxes");
        assert(SceneComposer::InStatusBox(0, 0) && SceneComposer::InStatusBox(799, 39));
        assert(!SceneComposer::InStatusBox(400, 10) && !SceneComposer::InStatusBox(10, 40));
        auto home = [](const StatusBar& status, Emotion emotion = Emotion::Neutral,
                       ScenePose pose = ScenePose::Still) {
            SceneModel model{SceneKind::Home, emotion, 1, 1, pose};
            model.status = status;
            return model;
        };
        auto ink_in = [](const MonoFrame& f, int x0, int x1, int y0, int y1) {
            for (int y = y0; y <= y1; ++y)
                for (int x = x0; x <= x1; ++x)
                    if (f.IsBlack(x, y)) return true;
            return false;
        };
        StatusBar full;
        full.hour = 21;
        full.minute = 58;
        full.temp_c = -8;
        full.battery_bars = 4;
        full.charging = true;
        full.quiet = true;
        full.network = NetworkState::Offline;
        StatusBar other;
        other.hour = 10;
        other.minute = 36;
        other.temp_c = 47;
        other.battery_bars = 2;
        other.network = NetworkState::Online;
        MonoFrame none, a, b;
        SceneComposer::Render(home(StatusBar{}), none);
        SceneComposer::Render(home(full), a);
        SceneComposer::Render(home(other), b);
        assert(a.Data() != none.Data() && b.Data() != none.Data() && a.Data() != b.Data());
        for (int y = 0; y < MonoFrame::kHeight; ++y)
            for (int x = 0; x < MonoFrame::kWidth; ++x)
                if (!SceneComposer::InStatusBox(x, y))
                    assert(a.IsBlack(x, y) == none.IsBlack(x, y) &&
                           b.IsBlack(x, y) == none.IsBlack(x, y));

        // The boxes are reserved: blank for every expression and pose while
        // the status is unknown (so the planner's regions never overlap).
        for (Emotion emotion : {Emotion::Neutral, Emotion::Happy, Emotion::Curious,
                                Emotion::Sleepy, Emotion::Surprised, Emotion::Listening,
                                Emotion::Thinking, Emotion::Speaking}) {
            for (ScenePose pose : {ScenePose::Still, ScenePose::Blink, ScenePose::Wave,
                                   ScenePose::Hearts1, ScenePose::Hearts2, ScenePose::Giggle,
                                   ScenePose::Dizzy1, ScenePose::Dizzy2, ScenePose::Sunrise,
                                   ScenePose::Morning, ScenePose::Charging, ScenePose::Yawn,
                                   ScenePose::TipHot, ScenePose::TipCold}) {
                MonoFrame f;
                SceneComposer::Render(home(StatusBar{}, emotion, pose), f);
                for (int y = 0; y < SceneComposer::kStatusBottom; ++y)
                    for (int x = 0; x < MonoFrame::kWidth; ++x)
                        if (SceneComposer::InStatusBox(x, y)) assert(!f.IsBlack(x, y));
            }
        }

        // Each field appears in its own place and only when known.
        auto only = [&](const StatusBar& s, int x0, int x1) {
            MonoFrame f;
            SceneComposer::Render(home(s), f);
            for (int y = 0; y < SceneComposer::kStatusBottom; ++y)
                for (int x = 0; x < MonoFrame::kWidth; ++x)
                    if (SceneComposer::InStatusBox(x, y) && (x < x0 || x > x1))
                        assert(!f.IsBlack(x, y));
            assert(ink_in(f, x0, x1, 0, SceneComposer::kStatusBottom - 1));
        };
        StatusBar s;
        s.hour = 7;
        s.minute = 42;
        only(s, 0, 115);  // clock
        s = StatusBar{};
        s.quiet = true;
        only(s, 120, 156);  // moon
        s = StatusBar{};
        s.network = NetworkState::Online;
        only(s, 160, 215);  // Wi-Fi
        s.network = NetworkState::Offline;
        only(s, 160, 215);
        s = StatusBar{};
        s.temp_c = 24;
        only(s, 632, 715);  // temperature
        s = StatusBar{};
        s.battery_bars = 0;
        only(s, 740, 799);  // empty battery outline
        s.charging = true;
        only(s, 716, 799);  // bolt next to it
        s = StatusBar{};
        s.charging = true;  // no battery reading: no bolt either
        MonoFrame f;
        SceneComposer::Render(home(s), f);
        assert(f.Data() == none.Data());
        s = StatusBar{};
        s.hour = 7;  // a clock needs both hour and minute
        SceneComposer::Render(home(s), f);
        assert(f.Data() == none.Data());

        // Every digit, battery level, sign and network state looks different.
        std::vector<MonoFrame> digits(10);  // heap: 48 KB each
        for (int d = 0; d < 10; ++d) {
            s = StatusBar{};
            s.hour = 12;
            s.minute = static_cast<uint8_t>(50 + d);
            SceneComposer::Render(home(s), digits[d]);
            for (int e = 0; e < d; ++e) assert(digits[d].Data() != digits[e].Data());
        }
        std::vector<MonoFrame> levels(StatusBar::kBatteryBars + 1);
        for (int n = 0; n <= StatusBar::kBatteryBars; ++n) {
            s = StatusBar{};
            s.battery_bars = static_cast<uint8_t>(n);
            SceneComposer::Render(home(s), levels[n]);
            for (int m = 0; m < n; ++m) assert(levels[n].Data() != levels[m].Data());
        }
        MonoFrame minus, plus, teen;
        s = StatusBar{};
        s.temp_c = -5;
        SceneComposer::Render(home(s), minus);
        s.temp_c = 5;
        SceneComposer::Render(home(s), plus);
        s.temp_c = 15;
        SceneComposer::Render(home(s), teen);
        assert(minus.Data() != plus.Data() && plus.Data() != teen.Data());
        s.temp_c = 100;  // cannot be drawn: hidden
        SceneComposer::Render(home(s), f);
        assert(f.Data() == none.Data());

        // Reader and sleep pictures never show the band.
        for (SceneKind kind : {SceneKind::Reader, SceneKind::Sleep}) {
            SceneModel plain{kind, Emotion::Happy, 2, 1};
            SceneModel with = plain;
            with.status = full;
            MonoFrame p, w;
            SceneComposer::Render(plain, p);
            SceneComposer::Render(with, w);
            assert(p.Data() == w.Data());
        }
    }

    // Packed scene word shared between board tasks: every field survives.
    {
        for (SceneKind kind : {SceneKind::Home, SceneKind::Reader, SceneKind::Sleep}) {
            for (Emotion emotion : {Emotion::Neutral, Emotion::Happy, Emotion::Curious,
                                    Emotion::Sleepy, Emotion::Surprised, Emotion::Listening,
                                    Emotion::Thinking, Emotion::Speaking}) {
                for (uint16_t page : {uint16_t{1}, uint16_t{2}, uint16_t{65535}}) {
                    for (uint8_t sel = 0; sel < 5; ++sel) {
                        for (uint8_t pose = 0; pose <= static_cast<uint8_t>(kid_app::ScenePose::TipCold);
                             ++pose) {
                            const SceneModel in{kind, emotion, page, sel,
                                                static_cast<kid_app::ScenePose>(pose)};
                            const SceneModel out = kid_app::UnpackScene(kid_app::PackScene(in));
                            assert(out.kind == kind && out.emotion == emotion &&
                                   out.book_page == page && out.home_selection == sel &&
                                   out.pose == in.pose);
                        }
                    }
                }
            }
        }
        // Selection is 4 bits: larger values are masked, never spill.
        const SceneModel wide{SceneKind::Reader, Emotion::Happy, 7, 0x1F};
        const SceneModel masked = kid_app::UnpackScene(kid_app::PackScene(wide));
        assert(masked.kind == SceneKind::Reader && masked.home_selection == 0x0F);
        assert(masked.emotion == Emotion::Happy && masked.book_page == 7);
        assert(masked.pose == kid_app::ScenePose::Still);
    }

    // V3-06 parent menu: one row per setting; a value, the highlight or the
    // edit state changes only the rows involved (small partial refreshes).
    {
        using kid_app::ParentItem;
        using kid_app::ParentView;
        const int top = 72, row_h = 45;
        auto render = [](const ParentView& view, MonoFrame& out) {
            SceneModel model{SceneKind::Parent};
            model.parent = view;
            SceneComposer::Render(model, out);
        };
        // Differs from `a` somewhere, and only on rows y0..y1-1.
        auto only_rows = [](const MonoFrame& a, const MonoFrame& b, int y0, int y1) {
            bool any = false;
            for (int y = 0; y < MonoFrame::kHeight; ++y)
                for (int x = 0; x < MonoFrame::kWidth; x += 8) {
                    const size_t i = static_cast<size_t>(y * MonoFrame::kStride + x / 8);
                    if (a.Data()[i] == b.Data()[i]) continue;
                    if (y < y0 || y >= y1) return false;
                    any = true;
                }
            return any;
        };
        const ParentView view;
        MonoFrame base, f;
        render(view, base);
        MonoFrame home;
        SceneComposer::Render(SceneModel{}, home);
        assert(base.Data() != home.Data());
        // Home-only pieces never show: the status band stays off.
        SceneModel with_status{SceneKind::Parent};
        with_status.status.hour = 7;
        with_status.status.minute = 42;
        with_status.status.battery_bars = 2;
        SceneComposer::Render(with_status, f);
        assert(f.Data() == base.Data());

        // Every value lives in its own row (V8 rows on page 2, where the
        // cursor shows them; row band = row % rows per page).
        for (uint8_t row = 0; row < kid_app::kParentItemCount; ++row) {
            const bool page2 = row >= kid_app::kParentRowsPerPage;
            ParentView paged = view;
            if (page2) paged.cursor = kid_app::kParentRowsPerPage;
            MonoFrame page_base;
            render(paged, page_base);
            ParentView changed = paged;
            auto& s = changed.settings;
            switch (static_cast<ParentItem>(row)) {
                case ParentItem::Wake: s.schedule.wake_min = 6 * 60 + 45; break;
                case ParentItem::Evening: s.schedule.evening_min = 19 * 60; break;
                case ParentItem::QuietStart: s.schedule.quiet_start_min = 21 * 60; break;
                case ParentItem::QuietEnd: s.schedule.quiet_end_min = 6 * 60; break;
                case ParentItem::Nap: s.schedule.nap_enabled = true; break;
                case ParentItem::Volume: s.volume_cap_pct = 50; break;
                case ParentItem::QuietVolume: s.quiet_volume_pct = 0; break;
                case ParentItem::Motion: s.motion_enabled = false; break;
                case ParentItem::Server: changed.link.state = kid_app::LinkState::Paired; break;
                case ParentItem::Habit: changed.care.habit = 6; break;
                case ParentItem::BirthMonth: changed.care.birth_month = 12; break;
                case ParentItem::BirthDay: changed.care.birth_day = 25; break;
                case ParentItem::AgeBand: changed.care.age_band = 3; break;
                case ParentItem::MicActivity: changed.care.mic_enabled = false; break;
                case ParentItem::SaveSlot: changed.care.save_slot = 2; break;
                case ParentItem::SdBackup: changed.care.save_status = 1; break;
                case ParentItem::SdRestore: changed.care.save_status = 3; break;
                case ParentItem::HandsFree: changed.care.hands_free = false; break;
            }
            render(changed, f);
            const int slot = row % kid_app::kParentRowsPerPage;
            assert(only_rows(page_base, f, top + slot * row_h, top + (slot + 1) * row_h));
        }
        // V9 2D: every age band value (0..4) looks distinct in its own row, and
        // page 3 renders the weekly overview without touching status corners.
        {
            std::vector<MonoFrame> ages(5);
            for (uint8_t b = 0; b <= 4; ++b) {
                ParentView v = view;
                v.cursor = static_cast<uint8_t>(ParentItem::AgeBand);
                v.care.age_band = b;
                render(v, ages[b]);
                for (uint8_t j = 0; j < b; ++j) assert(ages[b].Data() != ages[j].Data());
            }
            ParentView ov_base = view;
            ov_base.cursor = kid_app::kParentOverviewCursor;
            MonoFrame ov0, ov1;
            render(ov_base, ov0);
            assert(ov0.Data() != base.Data());
            ParentView ov_changed = ov_base;
            ov_changed.overview.week_masks = {0x01, 0x02, 0x04, 0x08, 0x05, 0x0A, 0x0F};
            ov_changed.overview.books = 12;
            ov_changed.overview.games = 34;
            ov_changed.overview.cares = 125;
            ov_changed.overview.total_stars = 18;
            ov_changed.overview.growth_stage = 2;
            render(ov_changed, ov1);
            assert(ov1.Data() != ov0.Data());
            // Overview body changes stay strictly below the header and never touch InStatusBox.
            for (int y = 0; y < MonoFrame::kHeight; ++y)
                for (int x = 0; x < MonoFrame::kWidth; ++x)
                    if (SceneComposer::InStatusBox(x, y))
                        assert(ov0.IsBlack(x, y) == ov1.IsBlack(x, y) &&
                               ov0.IsBlack(x, y) == base.IsBlack(x, y));
        }
        // Moving the highlight redraws the two rows involved.
        ParentView moved = view;
        moved.cursor = 1;
        render(moved, f);
        assert(only_rows(base, f, top, top + 2 * row_h));
        // Editing turns the row black (white digits and arrows on it).
        ParentView editing = view;
        editing.editing = true;
        render(editing, f);
        assert(only_rows(base, f, top, top + row_h));
        int black = 0;
        for (int y = top + 4; y < top + row_h - 4; ++y)
            for (int x = 20; x < 780; ++x) black += f.IsBlack(x, y) ? 1 : 0;
        assert(black > (row_h - 8) * 760 * 6 / 10);
        // Every wake-up minute looks different (seven-segment HH:MM).
        std::vector<MonoFrame> clocks(4);  // heap: 48 KB each
        const uint16_t times[] = {7 * 60, 7 * 60 + 15, 8 * 60, 17 * 60 + 15};
        for (size_t i = 0; i < 4; ++i) {
            ParentView t = view;
            t.settings.schedule.wake_min = times[i];
            render(t, clocks[i]);
            for (size_t j = 0; j < i; ++j) assert(clocks[i].Data() != clocks[j].Data());
        }
        // Volume bars: each step of 10 % looks different.
        std::vector<MonoFrame> bars(10);
        for (int i = 0; i < 10; ++i) {
            ParentView v = view;
            v.settings.volume_cap_pct = static_cast<uint8_t>(10 + i * 10);
            render(v, bars[i]);
            for (int j = 0; j < i; ++j) assert(bars[i].Data() != bars[j].Data());
        }
        // Server row: every link state and every pairing code look different
        // and stay in the last row.
        {
            using kid_app::LinkState;
            std::vector<MonoFrame> links(8);
            for (uint8_t i = 0; i < 8; ++i) {
                ParentView v = view;
                v.link.state = static_cast<LinkState>(i);
                v.link.code = v.link.state == LinkState::ShowCode ? 123456 : 0;
                render(v, links[i]);
                if (i) assert(only_rows(links[0], links[i], top + 8 * row_h, top + 9 * row_h));
                for (uint8_t j = 0; j < i; ++j) {
                    // Connecting and Saving are both "working" dots.
                    if (!(i == static_cast<uint8_t>(LinkState::Saving) &&
                          j == static_cast<uint8_t>(LinkState::Connecting)) &&
                        !(i == static_cast<uint8_t>(LinkState::Failed) &&
                          j == static_cast<uint8_t>(LinkState::NoServer)))
                        assert(links[i].Data() != links[j].Data());
                }
            }
            ParentView a = view, b = view;
            a.link = {LinkState::ShowCode, 12345};
            b.link = {LinkState::ShowCode, 12346};
            MonoFrame fa, fb;
            render(a, fa);
            render(b, fb);
            assert(fa.Data() != fb.Data());
        }
        // Link page: a big code; the request page: a crossed heart or a face,
        // and the highlighted answer card is black.
        {
            using kid_app::LinkState;
            using kid_app::ParentPage;
            using kid_app::RequestKind;
            ParentView link = view;
            link.page = ParentPage::Link;
            link.link = {LinkState::ShowCode, 7};
            MonoFrame code, paired;
            render(link, code);
            assert(code.Data() != base.Data());
            link.link = {LinkState::Paired, 0};
            render(link, paired);
            assert(paired.Data() != code.Data());

            ParentView ask = view;
            ask.page = ParentPage::Request;
            MonoFrame wipe, reject, confirm;
            render(ask, reject);
            ask.request.confirm = true;
            render(ask, confirm);
            assert(reject.Data() != confirm.Data());
            // Reject highlighted: the right card (cross) is black, the left is not.
            assert(reject.IsBlack(460, 360) && !reject.IsBlack(180, 360));
            assert(confirm.IsBlack(180, 360) && !confirm.IsBlack(460, 360));
            std::vector<MonoFrame> faces(3);
            for (uint8_t t = 0; t < 3; ++t) {
                ParentView face = view;
                face.page = ParentPage::Request;
                face.request.kind = RequestKind::Temperament;
                face.request.temperament = t;
                render(face, faces[t]);
                assert(faces[t].Data() != reject.Data());
                for (uint8_t j = 0; j < t; ++j) assert(faces[t].Data() != faces[j].Data());
            }
            ParentView more = view;
            more.page = ParentPage::Request;
            more.request.more = 2;
            render(more, wipe);
            assert(wipe.Data() != reject.Data());
        }
        // The packed scene word never carries the menu (the board keeps it apart).
        SceneModel packed{SceneKind::Parent};
        packed.parent.cursor = 5;
        const SceneModel back = kid_app::UnpackScene(kid_app::PackScene(packed));
        assert(back.kind == SceneKind::Parent && back.parent == ParentView{});
    }

    // V14 live Home weather badge: icon 1..5 + temperature in top-left sky,
    // never touching the status boxes, TuanTuan, NeedBubble, or the action rail.
    {
        SceneModel base{SceneKind::Home, Emotion::Neutral, 1, 1};
        MonoFrame plain;
        SceneComposer::Render(base, plain);

        // icon 0 or >5 renders identically to plain Home.
        for (uint8_t bad_icon : {uint8_t{0}, uint8_t{6}, uint8_t{255}}) {
            SceneModel m = base;
            m.weather_icon = bad_icon;
            m.weather_temp_c = 18;
            MonoFrame f;
            SceneComposer::Render(m, f);
            assert(f.Data() == plain.Data());
        }

        // All 5 icons look visibly distinct and stay strictly inside x=16..155, y=46..118.
        std::vector<MonoFrame> icons(5);
        for (uint8_t ic = 1; ic <= 5; ++ic) {
            SceneModel m = base;
            m.weather_icon = ic;
            m.weather_temp_c = 18;
            SceneComposer::Render(m, icons[ic - 1]);
            assert(icons[ic - 1].Data() != plain.Data());
            for (uint8_t prev = 1; prev < ic; ++prev) {
                assert(icons[ic - 1].Data() != icons[prev - 1].Data());
            }
            for (int y = 0; y < MonoFrame::kHeight; ++y) {
                for (int x = 0; x < MonoFrame::kWidth; ++x) {
                    if (SceneComposer::InStatusBox(x, y)) assert(!icons[ic - 1].IsBlack(x, y));
                    const bool in_badge_or_sparkle = (x >= 16 && x <= 156 && y >= 46 && y <= 120);
                    if (!in_badge_or_sparkle) {
                        assert(icons[ic - 1].IsBlack(x, y) == plain.IsBlack(x, y));
                    }
                }
            }
        }

        // Distinct temperatures (including negative and unknown 127) render differently.
        const int8_t temps[] = {-12, 0, 5, 18, 35, 127};
        std::vector<MonoFrame> tframes(sizeof(temps) / sizeof(temps[0]));
        for (size_t i = 0; i < tframes.size(); ++i) {
            SceneModel m = base;
            m.weather_icon = 1;
            m.weather_temp_c = temps[i];
            SceneComposer::Render(m, tframes[i]);
            for (size_t j = 0; j < i; ++j) assert(tframes[i].Data() != tframes[j].Data());
        }

        // Non-Home scenes ignore weather fields.
        for (SceneKind kind : {SceneKind::Reader, SceneKind::Sleep, SceneKind::Parent}) {
            SceneModel p{kind, Emotion::Happy, 1, 1};
            SceneModel w = p;
            w.weather_icon = 3;
            w.weather_temp_c = 22;
            MonoFrame fp, fw;
            SceneComposer::Render(p, fp);
            SceneComposer::Render(w, fw);
            assert(fp.Data() == fw.Data());
        }

        // PackScene / UnpackScene leave weather fields at defaults.
        SceneModel w = base;
        w.weather_icon = 4;
        w.weather_temp_c = -5;
        const SceneModel unpacked = kid_app::UnpackScene(kid_app::PackScene(w));
        assert(unpacked.weather_icon == 0 && unpacked.weather_temp_c == 127);
    }

    // V15 Home parent voice-mailbox envelope badge: x=18..151, y=118..154,
    // strictly isolated from Weather badge, FestivalProp, NeedBubble and TuanTuan.
    {
        SceneModel base{SceneKind::Home, Emotion::Neutral, 1, 1};
        MonoFrame plain;
        SceneComposer::Render(base, plain);

        // unread_mail == 0 renders identically to plain Home.
        {
            SceneModel m = base;
            m.unread_mail = 0;
            MonoFrame f;
            SceneComposer::Render(m, f);
            assert(f.Data() == plain.Data());
        }

        // Counts 1, 2, 9, 10 render distinctly and strictly inside x=18..151, y=118..154;
        // counts > 9 cap at "9+" (so 10 and 99 match).
        const uint8_t counts[] = {1, 2, 9, 10};
        std::vector<MonoFrame> cframes(sizeof(counts) / sizeof(counts[0]));
        for (size_t i = 0; i < cframes.size(); ++i) {
            SceneModel m = base;
            m.unread_mail = counts[i];
            SceneComposer::Render(m, cframes[i]);
            assert(cframes[i].Data() != plain.Data());
            for (size_t j = 0; j < i; ++j) assert(cframes[i].Data() != cframes[j].Data());
            for (int y = 0; y < MonoFrame::kHeight; ++y) {
                for (int x = 0; x < MonoFrame::kWidth; ++x) {
                    if (SceneComposer::InStatusBox(x, y)) assert(!cframes[i].IsBlack(x, y));
                    const bool in_mail_box = (x >= 18 && x <= 151 && y >= 118 && y <= 154);
                    if (!in_mail_box) {
                        assert(cframes[i].IsBlack(x, y) == plain.IsBlack(x, y));
                    }
                }
            }
        }
        {
            SceneModel m99 = base;
            m99.unread_mail = 99;
            MonoFrame f99;
            SceneComposer::Render(m99, f99);
            assert(f99.Data() == cframes[3].Data());
        }

        // Strict isolation alongside Weather badge, FestivalProp, NeedBubble and TuanTuan.
        {
            SceneModel crowded = base;
            crowded.weather_icon = 1;
            crowded.weather_temp_c = 22;
            crowded.look.festival = 2;
            crowded.look.need = 1;
            crowded.look.need_level = 3;
            MonoFrame without_mail, with_mail;
            SceneComposer::Render(crowded, without_mail);
            crowded.unread_mail = 3;
            SceneComposer::Render(crowded, with_mail);
            assert(with_mail.Data() != without_mail.Data());
            for (int y = 0; y < MonoFrame::kHeight; ++y) {
                for (int x = 0; x < MonoFrame::kWidth; ++x) {
                    const bool in_mail_box = (x >= 18 && x <= 151 && y >= 118 && y <= 154);
                    if (!in_mail_box) {
                        assert(with_mail.IsBlack(x, y) == without_mail.IsBlack(x, y));
                    }
                }
            }
        }

        // Suppressed on Sunrise and Morning poses.
        for (kid_app::ScenePose pose : {kid_app::ScenePose::Sunrise, kid_app::ScenePose::Morning}) {
            SceneModel p = base;
            p.pose = pose;
            SceneModel pm = p;
            pm.unread_mail = 4;
            MonoFrame fp, fpm;
            SceneComposer::Render(p, fp);
            SceneComposer::Render(pm, fpm);
            assert(fp.Data() == fpm.Data());
        }

        // Ignored on non-Home scenes.
        for (SceneKind kind : {SceneKind::Reader, SceneKind::Sleep, SceneKind::Parent}) {
            SceneModel p{kind, Emotion::Happy, 1, 1};
            SceneModel pm = p;
            pm.unread_mail = 5;
            MonoFrame fp, fpm;
            SceneComposer::Render(p, fp);
            SceneComposer::Render(pm, fpm);
            assert(fp.Data() == fpm.Data());
        }

        // PackScene / UnpackScene leave unread_mail at default 0.
        {
            SceneModel m = base;
            m.unread_mail = 7;
            const SceneModel unpacked = kid_app::UnpackScene(kid_app::PackScene(m));
            assert(unpacked.unread_mail == 0);
        }

        // Star-milestone wearable pixel art (Head #5, Neck #4, Face #3) stays above rail and off corners.
        const std::pair<uint8_t, uint8_t> star_wearables[] = {{0, 5}, {1, 4}, {2, 3}};
        for (const auto& sw : star_wearables) {
            SceneModel m = base;
            m.look.worn[sw.first] = sw.second;
            MonoFrame f;
            SceneComposer::Render(m, f);
            assert(f.Data() != plain.Data());
            for (int y = 0; y < MonoFrame::kHeight; ++y) {
                for (int x = 0; x < MonoFrame::kWidth; ++x) {
                    if (SceneComposer::InStatusBox(x, y)) assert(!f.IsBlack(x, y));
                    if (y >= SceneComposer::kRailTop) assert(f.IsBlack(x, y) == plain.IsBlack(x, y));
                }
            }
        }
    }

    std::cout << "PASS: 1-bit frame size, clipping, deterministic scene changes, home rail\n";
    return 0;
}
