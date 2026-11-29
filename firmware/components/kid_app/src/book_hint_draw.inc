// V9 B3: 64x64 corner action-hint badge for interactive KPB2 v4 pages.
// Included inside an anonymous namespace where MonoFrame is visible.

constexpr uint16_t kHintBoxX = 720;  // multiple of 8, 16 px margin to right edge
constexpr uint16_t kHintBoxY = 400;  // well below status bar (y >= 40), 16 px margin to bottom
constexpr uint16_t kHintBoxW = 64;   // multiple of 8
constexpr uint16_t kHintBoxH = 64;

inline bool HintInRoundRect(int dx, int dy, int w, int h, int r) {
    if (dx < 0 || dy < 0 || dx >= w || dy >= h) return false;
    const int qx = dx < r ? (r - 1 - dx) : (dx >= w - r ? dx - (w - r) : 0);
    const int qy = dy < r ? (r - 1 - dy) : (dy >= h - r ? dy - (h - r) : 0);
    return qx * qx + qy * qy <= r * r;
}

inline void HintDisk(MonoFrame& f, int cx, int cy, int r, bool black = true) {
    for (int dy = -r; dy <= r; ++dy)
        for (int dx = -r; dx <= r; ++dx)
            if (dx * dx + dy * dy <= r * r) f.SetPixel(cx + dx, cy + dy, black);
}

inline void HintRect(MonoFrame& f, int x0, int y0, int w, int h, bool black = true) {
    for (int y = y0; y < y0 + h; ++y)
        for (int x = x0; x < x0 + w; ++x)
            f.SetPixel(x, y, black);
}

inline void DrawBookActionHintBadge(MonoFrame& f, uint8_t action_code) {
    if (action_code < 1 || action_code > 3) return;
    // White rounded card with a 3 px black border so it reads over any page tone.
    for (int dy = 0; dy < int(kHintBoxH); ++dy) {
        for (int dx = 0; dx < int(kHintBoxW); ++dx) {
            if (!HintInRoundRect(dx, dy, kHintBoxW, kHintBoxH, 12)) continue;
            const bool inner = HintInRoundRect(dx - 3, dy - 3, kHintBoxW - 6, kHintBoxH - 6, 9);
            f.SetPixel(int(kHintBoxX) + dx, int(kHintBoxY) + dy, !inner);
        }
    }
    const int cx = int(kHintBoxX) + int(kHintBoxW) / 2;
    const int cy = int(kHintBoxY) + int(kHintBoxH) / 2;
    if (action_code == 1) {
        // Shake: small tablet in the middle + double curved motion waves on both sides.
        HintRect(f, cx - 10, cy - 13, 20, 26, true);
        HintRect(f, cx - 7, cy - 10, 14, 20, false);
        HintDisk(f, cx - 3, cy - 2, 1, true);
        HintDisk(f, cx + 3, cy - 2, 1, true);
        HintRect(f, cx - 3, cy + 3, 7, 2, true);
        for (int side : {-1, 1}) {
            for (int dy = -11; dy <= 11; ++dy) {
                const int curve = (121 - dy * dy) / 36;  // 0..3 px bow outward
                for (int t = 0; t < 2; ++t) {
                    f.SetPixel(cx + side * (14 + curve) + t, cy + dy, true);
                    if (dy >= -8 && dy <= 8)
                        f.SetPixel(cx + side * (19 + curve) + t, cy + dy, true);
                }
            }
        }
    } else if (action_code == 2) {
        // FaceDown: outlined top board flipping down into a solid face-down board.
        HintRect(f, cx - 16, cy - 18, 32, 8, true);
        HintRect(f, cx - 14, cy - 16, 28, 4, false);
        // Vertical flip stem + downward arrowhead.
        HintRect(f, cx - 2, cy - 8, 4, 12, true);
        for (int row = 0; row < 7; ++row)
            HintRect(f, cx - (7 - row), cy + 2 + row, 2 * (7 - row) + 1, 1, true);
        // Solid face-down board at the bottom.
        HintRect(f, cx - 16, cy + 12, 32, 7, true);
    } else if (action_code == 3) {
        // DialTurn: knurled side dial wheel on the right + up/down arrows on the left.
        HintRect(f, cx + 6, cy - 16, 14, 32, true);
        HintRect(f, cx + 9, cy - 13, 8, 26, false);
        for (int ky = -10; ky <= 10; ky += 5)
            HintRect(f, cx + 8, cy + ky, 10, 2, true);
        // Up/down arrow shaft + two arrowheads.
        HintRect(f, cx - 9, cy - 10, 4, 20, true);
        for (int row = 0; row < 6; ++row) {
            HintRect(f, cx - 7 - row, cy - 16 + row, 2 * row + 2, 1, true);
            HintRect(f, cx - 7 - row, cy + 15 - row, 2 * row + 2, 1, true);
        }
    }
}
