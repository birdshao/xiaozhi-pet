// V9 G2: earned game stars (1..3) and 3-star double border on play menu cards.
// Included by scene_model.cc inside its anonymous namespace.
// Everything stays strictly inside the card [x, x + kGameCardW] x
// [kGameCardY, kGameCardY + kGameCardH] (below SceneComposer::kGameRailTop,
// clear of the status corner boxes and clear of the outer highlight frame).

void DrawGameAnswerCard(MonoFrame& f, int x, uint16_t art, uint8_t raw_stars,
                        const char* title_zh = nullptr, bool selected = false) {
    const uint8_t stars = std::min<uint8_t>(raw_stars, 3);
    const int cx = x + kGameCardW / 2;
    if (selected) {
        // Playdate-style elevated card with tactile bottom-right drop shadow + focus chevron.
        DrawCardPlate(f, x, kGameCardY, kGameCardW, kGameCardH, 22, 4, 5, 5);
        FillTriangle(f, cx - 9, 298, cx + 9, 298, cx, 305);
    } else {
        DrawCardPlate(f, x, kGameCardY, kGameCardW, kGameCardH, 22, 3);
    }
    if (stars == 3) {
        // Full-star celebratory certificate mat strictly inside [x+4..x+233] x [312..463]:
        // airy Bayer halftone shimmer band + delicate 2 px inner hairline (no triple heavy rings).
        RoundRectShadeRing(f, x + 4, kGameCardY + 4, kGameCardW - 8, kGameCardH - 8, 18, 5, 6);
        RoundRectRing(f, x + 9, kGameCardY + 9, kGameCardW - 18, kGameCardH - 18, 14, 2);
    }
    if (title_zh && *title_zh != '\0') {
        GameArtIcon(f, art, cx, kGameCardY + 67, 64);
        const int w = MeasureZhTextWidth(title_zh, 2, ZhSize::Medium);
        if (selected) {
            const int pill_w = std::min(kGameCardW - 28, std::max(w + 24, 86));
            FillRoundRect(f, cx - pill_w / 2 - 2, kGameCardY + 123, pill_w + 4, 25, 12, false);
            FillRoundRect(f, cx - pill_w / 2, kGameCardY + 125, pill_w, 23, 11, true);
            DrawZhText(f, cx - w / 2, kGameCardY + 128, title_zh, false, 2, ZhSize::Medium);
        } else {
            FillRoundRect(f, cx - w / 2 - 5, kGameCardY + 126, w + 10, kZhMediumHeight + 3, 5,
                          false);
            DrawZhText(f, cx - w / 2, kGameCardY + 128, title_zh, true, 2, ZhSize::Medium);
        }
    } else {
        GameArtIcon(f, art, cx, kGameCardY + kGameCardH / 2, 76);
    }
    if (stars == 0) return;
    // 1..3 crisp stars in the card's top-right corner (right-aligned), each on a white halo
    // strictly inside [x + 130, x + 238) x [308, 362) for 1..2 stars.
    const int sy = kGameCardY + 21;
    for (uint8_t s = 0; s < stars; ++s) {
        const int sx = x + kGameCardW - 23 - static_cast<int>(s) * 20;
        Disk(f, sx, sy, 11, false);
        FilledStar(f, sx, sy, 9, true);
    }
}
