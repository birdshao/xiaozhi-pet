// Menu card pictures (MenuArt, activity_list.h).
// Included by scene_model.cc inside its anonymous namespace (it uses the
// file's drawing primitives); not a translation unit of its own. Same
// (cx, cy, r) square as the other game pictures: bold, clean silhouettes
// tailored for 3-5 yo visual recognition without fine clutter.

void MenuArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(3, r / 10);
    switch (static_cast<MenuArt>(art)) {
        case MenuArt::Today:
            CatHead(f, cx - p(8), cy + p(20), r * 100 / 182, Emotion::Happy);
            Sparkle(f, cx + p(68), cy - p(56), p(28));
            Sparkle(f, cx - p(72), cy - p(44), p(16));
            break;
        case MenuArt::Brain: {
            // Rounded puzzle/flashcard with a bold five-point wisdom star inside.
            const int cw = p(136), ch = p(164);
            RoundRectRing(f, cx - cw / 2, cy - ch / 2, cw, ch, p(22), w + 1);
            FilledStar(f, cx, cy - p(8), p(44), true);
            Disk(f, cx - p(24), cy + p(50), std::max(3, p(7)));
            Disk(f, cx, cy + p(50), std::max(3, p(7)));
            Disk(f, cx + p(24), cy + p(50), std::max(3, p(7)));
            break;
        }
        case MenuArt::Move:
            GameBall(f, cx + p(24), cy + p(2), p(54));
            for (int k = -1; k <= 1; ++k)  // bold motion speed lines
                Stroke(f, cx - p(90), cy + p(2) + k * p(30), cx - p(44) + (k == 0 ? 0 : p(12)),
                       cy + p(2) + k * p(30), w + 1);
            Stroke(f, cx - p(72), cy + p(70), cx + p(88), cy + p(70), w);
            break;
        case MenuArt::Sound:
            FillEllipse(f, cx - p(36), cy + p(50), p(32), p(24));
            FillRect(f, cx - p(10), cy - p(66), std::max(5, p(12)), p(118));
            FillTriangle(f, cx - p(10), cy - p(66), cx + p(44), cy - p(38), cx - p(10), cy - p(8));
            for (int k = 1; k <= 2; ++k)
                Arc(f, cx + p(22), cy - p(8), p(28 + 24 * k), p(28 + 24 * k), -45, 45, w + 1);
            break;
        case MenuArt::Courses: {
            // Hardcover stacked lesson book with a bold star emblem on the cover.
            const int width = p(138), height = p(128);
            const int left = cx - p(76), top = cy - p(48);
            RoundRectRing(f, left + p(18), top - p(24), width, height, p(14), w);
            FillRoundRect(f, left, top, width, height, p(14), false);
            RoundRectRing(f, left, top, width, height, p(14), w + 1);
            Stroke(f, left + p(22), top + p(6), left + p(22), top + height - p(6), std::max(2, w - 1));
            FilledStar(f, left + p(80), top + p(62), p(34), true);
            break;
        }
        case MenuArt::Envelope: {
            const int width = p(168), height = p(112);
            const int left = cx - width / 2, top = cy - height / 2;
            RoundRectRing(f, left, top, width, height, p(14), w + 1);
            Stroke(f, left + p(8), top + p(8), cx, cy + p(12), w);
            Stroke(f, left + width - p(8), top + p(8), cx, cy + p(12), w);
            break;
        }
        case MenuArt::Replay:
            Arc(f, cx, cy, p(62), p(62), 35, 300, p(16));
            FillTriangle(f, cx + p(24), cy - p(79), cx + p(69), cy - p(32),
                         cx + p(18), cy - p(39));
            break;
        case MenuArt::Home:
            FillTriangle(f, cx - p(84), cy, cx, cy - p(74), cx + p(84), cy);
            FillRoundRect(f, cx - p(58), cy - 2, 2 * p(58), p(68), p(8));
            FillRoundRect(f, cx - p(18), cy + p(20), 2 * p(18), p(48), p(6), false);
            break;
    }
}
