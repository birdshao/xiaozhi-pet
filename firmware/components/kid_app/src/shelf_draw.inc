// V9 bookshelf picture (SceneKind::Shelf). Included by scene_model.cc inside
// its anonymous namespace (it uses the file's drawing primitives); not a
// translation unit of its own. Hardcover picture-book framing: double vertical
// binding spine on the left, crisp cover illustration window, thick selection
// ring, recent-read check badge, series volume dots, shelf page dots, and
// bedtime moon at top. Nothing touches status-band or bottom corners.

constexpr int kShelfCardW = 232, kShelfCardH = 200, kShelfCardGap = 24;
constexpr int kShelfCardX0 = (kW - (3 * kShelfCardW + 2 * kShelfCardGap)) / 2;
constexpr int kShelfCardY = 150;

// Hardcover fallback for a book without a thumbnail: bound spine + star emblem.
void ShelfPlainCover(MonoFrame& f, int cx, int cy) {
    RoundRectRing(f, cx - 88, cy - 60, 176, 120, 12, 5);
    Stroke(f, cx - 68, cy - 56, cx - 68, cy + 56, 4);
    Stroke(f, cx - 60, cy - 56, cx - 60, cy + 56, 3);
    FilledStar(f, cx + 10, cy - 8, 32, true);
    Stroke(f, cx - 34, cy + 34, cx + 54, cy + 34, 5);
}

// V10 swallowtail bookmark ribbon at top-left of a book cover when reading is in progress.
void DrawBookResumeRibbon(MonoFrame& f, int card_x, int card_y, uint8_t resume_page) {
    if (resume_page == 0) return;
    const int rx = card_x + 24, ry = card_y + 2, rw = 48;
    // Crisp white halo so the swallowtail ribbon stands out over dark 1-bit cover art.
    FillRoundRect(f, rx - 3, ry + 1, rw + 6, 48, 4, false);
    FillTriangle(f, rx - 3, ry + 43, rx + rw / 2, ry + 43, rx - 3, ry + 62, false);
    FillTriangle(f, rx + rw / 2, ry + 43, rx + rw + 2, ry + 43, rx + rw + 2, ry + 62, false);
    // Solid black ribbon body + swallowtail V-notch.
    FillRect(f, rx, ry + 1, rw, 43, true);
    FillTriangle(f, rx, ry + 43, rx + rw / 2 - 1, ry + 43, rx, ry + 58, true);
    FillTriangle(f, rx + rw / 2, ry + 43, rx + rw - 1, ry + 43, rx + rw - 1, ry + 58, true);
    // White top fold stitch, 18x18 Bold "续读" micro-label, and tiny bookmark star.
    FillRect(f, rx + 6, ry + 4, rw - 12, 2, false);
    const int tw = MeasureZhTextWidth("续读", 1, ZhSize::Medium);
    DrawZhText(f, rx + (rw - tw) / 2, ry + 9, "续读", false, 1, ZhSize::Medium);
    Sparkle(f, rx + rw / 2, ry + 36, 5, false);
}

void ShelfCover(MonoFrame& f, const ShelfCard& card, int x, bool selected) {
    const int y = kShelfCardY;
    // Outer book board with rounded corners + hardcover double spine crease on left.
    RoundRectRing(f, x, y, kShelfCardW, kShelfCardH, 14, 4);
    if (selected) RoundRectRing(f, x - 10, y - 10, kShelfCardW + 20, kShelfCardH + 20, 20, 7);

    if (card.thumb) {
        // Hardcover binding spine double vertical lines on the left margin,
        // and cover illustration shifted slightly right of the spine crease.
        const int spine_x1 = x + 10, spine_x2 = x + 15;
        Stroke(f, spine_x1, y + 16, spine_x1, y + 152, 3);
        Stroke(f, spine_x2, y + 16, spine_x2, y + 152, 2);
        const int tx = x + 22, ty = y + 22;
        const int draw_w = std::min<int>(ShelfView::kThumbW, kShelfCardW - 30);
        // Strip any accidental home action-rail band from legacy full-screen captures
        // (rows >= 96 of a 120 px downsampled Home frame correspond to y >= 384) ONLY
        // if a raw Home rail slipped in; real story covers fill cleanly inside the frame.
        for (int row = 0; row < ShelfView::kThumbH; ++row) {
            for (int col = 0; col < draw_w; ++col) {
                if (!(card.thumb[row * ShelfView::kThumbStride + col / 8] & (0x80 >> (col % 8)))) {
                    f.SetPixel(tx + col, ty + row, true);
                }
            }
        }
        RoundRectRing(f, tx - 3, ty - 3, draw_w + 6, ShelfView::kThumbH + 6, 5, 3);
    } else {
        ShelfPlainCover(f, x + kShelfCardW / 2, y + 22 + ShelfView::kThumbH / 2);
    }
    if (card.series_count > 1) {  // where this book sits in its series
        const int n = std::min<int>(card.series_count, 8);
        const int step = 24;
        const int x0 = x + kShelfCardW / 2 - (n - 1) * step / 2;
        for (int i = 0; i < n; ++i) {
            const bool here = i + 1 == card.series_index;
            Disk(f, x0 + i * step, y + 172, 8);
            if (!here) Disk(f, x0 + i * step, y + 172, 5, false);
        }
    }
    if (card.read) {  // finished lately
        Disk(f, x + kShelfCardW - 26, y + 26, 22);
        CheckMark(f, x + kShelfCardW - 26, y + 26, 22, 5, false);
    }
#ifdef KID_APP_HAS_SHELF_RESUME_PAGE
    if (card.resume_page > 0) {
        DrawBookResumeRibbon(f, x, y, card.resume_page);
    }
#endif
}

void ShelfPicture(MonoFrame& f, const ShelfView& view) {
    if (view.bedtime) {
        Moon(f, 400, 68, 28, true);
        DrawZhCentered(f, 400, 106, "睡前绘本架 · 安静伴读", true, false, 2, ZhSize::Large);
    } else {
        DrawZhCentered(f, 400, 84, "绘本书架 · 拨轮挑书阅读", true, false, 2, ZhSize::Large);
    }
    for (size_t i = 0; i < ShelfView::kVisible; ++i) {
        if (!view.cards[i].present) continue;
        const int x = kShelfCardX0 + static_cast<int>(i) * (kShelfCardW + kShelfCardGap);
        ShelfCover(f, view.cards[i], x, view.first + static_cast<int>(i) == view.selected);
    }
    const int pages = (view.count + 2) / 3;
    if (pages > 1) {  // which row of the shelf
        const int step = 28;
        const int x0 = kW / 2 - (pages - 1) * step / 2;
        const int current = view.first / 3;
        for (int p = 0; p < pages && p < 8; ++p) {
            Disk(f, x0 + p * step, 420, 8);
            if (p != current) Disk(f, x0 + p * step, 420, 5, false);
        }
    }
}
