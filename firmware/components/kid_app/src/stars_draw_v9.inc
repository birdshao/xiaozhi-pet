// V9 G2: earned game stars (1..3) and 3-star double border on play menu cards.
// Included by scene_model.cc inside its anonymous namespace.
// Everything stays strictly inside the card [x, x + kGameCardW] x
// [kGameCardY, kGameCardY + kGameCardH] (below SceneComposer::kGameRailTop,
// clear of the status corner boxes and clear of the outer highlight frame).

void DrawGameAnswerCard(MonoFrame& f, int x, uint16_t art, uint8_t raw_stars,
                        const char* title_zh = nullptr) {
    const uint8_t stars = std::min<uint8_t>(raw_stars, 3);
    if (stars == 3) {
        // Full-star "gold" frame: thickened outer ring + crisp inner ring.
        RoundRectRing(f, x, kGameCardY, kGameCardW, kGameCardH, 24, 6);
        RoundRectRing(f, x + 9, kGameCardY + 9, kGameCardW - 18, kGameCardH - 18, 16, 3);
    } else {
        RoundRectRing(f, x, kGameCardY, kGameCardW, kGameCardH, 24, 5);
    }
    const int cx = x + kGameCardW / 2;
    if (title_zh && *title_zh != '\0') {
        GameArtIcon(f, art, cx, kGameCardY + 59, 48);
        // Stay strictly inside y in [433..448], clear of the 3-star inner ring at y=450..452.
        const int w = MeasureZhTextWidth(title_zh, 1);
        FillRoundRect(f, cx - w / 2 - 3, kGameCardY + 111, w + 6, kZhFontHeight + 2, 4, false);
        DrawZhText(f, cx - w / 2, kGameCardY + 112, title_zh, true, 1);
    } else {
        GameArtIcon(f, art, cx, kGameCardY + kGameCardH / 2, 58);
    }
    if (stars == 0) return;
    // 1..3 small stars in the card's top-right corner (right-aligned), each
    // on a small white halo so it stays legible over wide card pictures
    // without touching the inner 3-star ring (inset 9..12 px).
    const int sy = kGameCardY + 26;
    for (uint8_t s = 0; s < stars; ++s) {
        const int sx = x + kGameCardW - 26 - static_cast<int>(s) * 22;
        Disk(f, sx, sy, 11, false);
        FilledStar(f, sx, sy, 9, true);
    }
}
