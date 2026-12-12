// V10 oversized vision-friendly cognitive, math, logic, emotion & daily safety PlayArt icons.
// Included by scene_model.cc inside its anonymous namespace before play_art_draw.inc.
// Every picture fills ~84-92% of the (cx, cy, r) square with bold strokes (w >= 4..6 px)
// and zero pixels outside [cx - r, cx + r] x [cy - r, cy + r].

void GameArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);

void BrainTinyItem(MonoFrame& f, int item, int cx, int cy, int ir) {
    const int sw = std::max(3, ir / 4);
    switch (item & 3) {
        case 0:  // plump glossy apple with white shine highlight, crisp stem & leaf
            Disk(f, cx, cy + 2, ir);
            Disk(f, cx - std::max(2, ir * 32 / 100), cy - std::max(1, ir * 22 / 100),
                 std::max(2, ir / 5), false);
            Stroke(f, cx, cy - ir + 2, cx + 2, cy - ir - std::max(4, ir * 36 / 100),
                   std::max(2, sw - 1));
            FillEllipse(f, cx + std::max(5, ir * 44 / 100), cy - ir - std::max(2, ir / 5),
                        std::max(4, ir * 36 / 100) + 1, std::max(2, ir / 5) + 1, false);
            FillEllipse(f, cx + std::max(5, ir * 44 / 100), cy - ir - std::max(2, ir / 5),
                        std::max(3, ir * 34 / 100), std::max(2, ir / 5));
            break;
        case 1:  // bold five-point star with white center twinkle
            FilledStar(f, cx, cy, ir + 2, true);
            if (ir >= 10) Disk(f, cx, cy + 1, std::max(2, ir / 5), false);
            break;
        case 2: {  // tactile outlined toy block (never a flat solid black square)
            const int b = std::max(3, ir / 4);
            const int rad = std::max(3, ir / 3);
            FillRoundRect(f, cx - ir, cy - ir, 2 * ir, 2 * ir, rad, true);
            if (ir - b >= 4) {
                FillRoundRect(f, cx - ir + b, cy - ir + b, 2 * (ir - b), 2 * (ir - b),
                              std::max(2, rad - b / 2), false);
                ShadeRect(f, cx - ir + b + 1, cy + 1, 2 * (ir - b) - 2, ir - b - 1, 5);
                Disk(f, cx, cy, std::max(2, ir / 4), true);
            }
            break;
        }
        default:  // smooth notch-free heart with specular shine
            ShinyHeart(f, cx, cy - ir / 4, std::max(5, ir));
            break;
    }
}

void DrawAddSubPlate(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    auto py_p = [r](int pct) { return r * pct / 100; };
    uint8_t base_u = 1, delta_u = 1, item_u = 0;
    bool sub = false;
    PlayAddSubDecode(art, &base_u, &sub, &delta_u, &item_u);
    const int item = item_u;
    const int delta = delta_u;
    const int base = base_u;

    if (!sub) {
        const int cy_b = (r <= 68) ? cy + 4 : cy;
        if (base > 5 || delta > 2) {
            // V21 10-within addition: crisp 2-row left bowl + clear white-gap '+' + right tray.
            const int bx = cx - px_p(48), by = cy_b + py_p(58);
            Arc(f, bx, by, px_p(44), py_p(15), 10, 170, w);
            Stroke(f, bx - px_p(42), by, bx + px_p(42), by, w);
            const int row0 = (base + 1) / 2;
            const int row1 = base - row0;
            const int l_step = row0 <= 3 ? px_p(24) : row0 == 4 ? px_p(20) : px_p(17);
            const int ir = row0 <= 3 ? std::min(px_p(11), py_p(15)) : std::min(px_p(9), py_p(13));
            for (int i = 0; i < row0; ++i) {
                const int x = bx + (2 * i - (row0 - 1)) * l_step / 2;
                BrainTinyItem(f, item, x, cy_b - py_p(28), ir);
            }
            for (int i = 0; i < row1; ++i) {
                const int x = bx + (2 * i - (row1 - 1)) * l_step / 2;
                BrainTinyItem(f, item, x, cy_b + py_p(22), ir);
            }
            // Bold '+' strictly inside the white air-gap between left bowl and right tray.
            const int sx = cx + px_p(12), sy = cy_b + py_p(2);
            const int arm = std::max(8, std::min(px_p(11), py_p(15)));
            Stroke(f, sx - arm - 2, sy, sx + arm + 2, sy, w + 5, false);
            Stroke(f, sx, sy - arm - 2, sx, sy + arm + 2, w + 5, false);
            Stroke(f, sx - arm, sy, sx + arm, sy, w + 1);
            Stroke(f, sx, sy - arm, sx, sy + arm, w + 1);
            // Right incoming group (1..7 items in 1 or 2 neat rows, clear of '+' on left).
            const int ix = cx + px_p(60);
            const int d0 = (delta + 1) / 2;
            const int d1 = delta - d0;
            const int r_step = d0 <= 2 ? px_p(24) : d0 == 3 ? px_p(20) : px_p(16);
            const int r_in = d0 <= 3 ? std::min(px_p(10), py_p(14)) : std::min(px_p(9), py_p(12));
            for (int k = 0; k < d0; ++k) {
                const int x = ix + (2 * k - (d0 - 1)) * r_step / 2;
                BrainTinyItem(f, item, x, d1 ? (cy_b - py_p(28)) : (cy_b + py_p(2)), r_in);
            }
            for (int k = 0; k < d1; ++k) {
                const int x = ix + (2 * k - (d1 - 1)) * r_step / 2;
                BrainTinyItem(f, item, x, cy_b + py_p(22), r_in);
            }
            Stroke(f, ix - px_p(30), by, ix + px_p(30), by, w);
            return;
        }
        // Landscape-aware wide bowl + bold white-haloed '+' + oversized incoming items.
        // On titled menu cards (r <= 68), nudge slightly lower so right-side items stay
        // 100% below the top-right 1..3 star badges.
        const int bx = cx - px_p(44), by = cy_b + py_p(52);
        Arc(f, bx, by, px_p(49), py_p(18), 10, 170, w + 1);
        Stroke(f, bx - px_p(47), by, bx + px_p(47), by, w + 1);
        if (base <= 2) {
            const int ir = std::min(px_p(20), py_p(29));
            for (int i = 0; i < base; ++i) {
                const int x = bx + (2 * i - (base - 1)) * px_p(24);
                BrainTinyItem(f, item, x, cy_b + py_p(10), ir);
            }
        } else {
            const int ir = base == 3 ? std::min(px_p(17), py_p(24)) : std::min(px_p(16), py_p(22));
            const int top = base - 2;
            for (int i = 0; i < 2; ++i) {
                BrainTinyItem(f, item, bx + (2 * i - 1) * px_p(22), cy_b + py_p(24), ir);
            }
            for (int i = 0; i < top; ++i) {
                const int x = bx + (2 * i - (top - 1)) * px_p(22);
                BrainTinyItem(f, item, x, cy_b - py_p(34), ir);
            }
        }
        // Bold white-haloed '+' cleanly separated from both sides.
        const int sx = cx + px_p(22), sy = cy_b + py_p(8);
        const int arm = std::max(10, py_p(21));
        Stroke(f, sx - arm - 3, sy, sx + arm + 3, sy, w + 7, false);
        Stroke(f, sx, sy - arm - 3, sx, sy + arm + 3, w + 7, false);
        Stroke(f, sx - arm, sy, sx + arm, sy, w + 2);
        Stroke(f, sx, sy - arm, sx, sy + arm, w + 2);

        const int ix = cx + px_p(68);
        if (delta == 1) {
            const int r_in = std::min(px_p(20), py_p(29));
            BrainTinyItem(f, item, ix, cy_b + py_p(10), r_in);
        } else {
            const int r_in = std::min(px_p(16), py_p(22));
            for (int k = 0; k < delta; ++k) {
                const int dy = k == 0 ? -py_p(34) : py_p(24);
                BrainTinyItem(f, item, ix, cy_b + dy, r_in);
            }
        }
        Stroke(f, ix - px_p(21), by, ix + px_p(21), by, w);
        return;
    }

    // Subtraction: wide full-span plate holding items; rightmost `delta` crossed out.
    Stroke(f, cx - px_p(26), cy - py_p(70), cx + px_p(26), cy - py_p(70), w + 2);
    Arc(f, cx, cy + py_p(60), px_p(88), py_p(18), 10, 170, w + 1);
    Stroke(f, cx - px_p(84), cy + py_p(60), cx + px_p(84), cy + py_p(60), w + 1);
    const int remain = base - delta;
    if (base > 5) {
        // V21 6..10 subtraction: clean ten-frame two rows (5 on top, remainder on bottom).
        const int ir = std::min(px_p(13), py_p(17));
        const int step = px_p(34);
        for (int i = 0; i < base; ++i) {
            const int row = i / 5;
            const int col = i % 5;
            const int cols_in_row = row == 0 ? 5 : (base - 5);
            const int x = cx + (2 * col - (cols_in_row - 1)) * step / 2;
            const int y = row == 0 ? (cy - py_p(28)) : (cy + py_p(24));
            if (i < remain) {
                BrainTinyItem(f, item, x, y, ir);
            } else {
                Ring(f, x, y, ir, ir, std::max(3, w - 1));
                Cross(f, x, y, ir + py_p(3), std::max(3, w - 1), true);
            }
        }
        return;
    }
    const int ir = base <= 3 ? std::min(px_p(21), py_p(27))
                   : base == 4 ? std::min(px_p(18), py_p(24))
                               : std::min(px_p(15), py_p(20));
    const int step = base <= 3 ? px_p(54) : base == 4 ? px_p(44) : px_p(36);
    for (int i = 0; i < base; ++i) {
        const int x = cx + (2 * i - (base - 1)) * step / 2;
        const int y = cy + py_p(10);
        if (i < remain) {
            BrainTinyItem(f, item, x, y, ir);
        } else {
            Ring(f, x, y, ir, ir, std::max(3, w - 1));
            Cross(f, x, y, ir + py_p(4), std::max(3, w - 1), true);
        }
    }
}

void DrawCountBasket(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    auto py_p = [r](int pct) { return r * pct / 100; };
    uint8_t count_u = 1, item_u = 0;
    PlayBasketDecode(art, &count_u, &item_u);
    const int item = item_u;
    const int count = count_u;

    // Wide rounded basket + arched handle filling the landscape card boldly.
    Arc(f, cx, cy - py_p(42), px_p(46), py_p(30), 195, 345, w + 1);
    RoundRectRing(f, cx - px_p(84), cy - py_p(42), 2 * px_p(84), py_p(122), py_p(20), w + 1);

    if (count <= 3) {
        const int ir = std::min(px_p(22), py_p(25));
        for (int i = 0; i < count; ++i) {
            const int x = cx + (2 * i - (count - 1)) * px_p(27);
            BrainTinyItem(f, item, x, cy + py_p(18), ir);
        }
    } else if (count <= 6) {
        const int ir = std::min(px_p(19), py_p(21));
        const int row0 = (count + 1) / 2;
        const int row1 = count - row0;
        for (int i = 0; i < row0; ++i) {
            const int x = cx + (2 * i - (row0 - 1)) * px_p(26);
            BrainTinyItem(f, item, x, cy - py_p(6), ir);
        }
        for (int i = 0; i < row1; ++i) {
            const int x = cx + (2 * i - (row1 - 1)) * px_p(26);
            BrainTinyItem(f, item, x, cy + py_p(40), ir);
        }
    } else {
        // V21 7..10 basket: clean ten-frame two rows (5 on top + remainder on bottom).
        const int ir = std::min(px_p(13), py_p(16));
        const int row0 = 5;
        const int row1 = count - 5;
        for (int i = 0; i < row0; ++i) {
            const int x = cx + (2 * i - (row0 - 1)) * px_p(16);
            BrainTinyItem(f, item, x, cy - py_p(6), ir);
        }
        for (int i = 0; i < row1; ++i) {
            const int x = cx + (2 * i - (row1 - 1)) * px_p(16);
            BrainTinyItem(f, item, x, cy + py_p(42), ir);
        }
    }
}

void DrawOddOneOutRow(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    auto py_p = [r](int pct) { return r * pct / 100; };
    uint16_t items[3] = {};
    uint8_t odd_pos = 0;
    PlayOddRowDecode(art, items, &odd_pos);

    if (r <= 68) {
        // Level-2 menu entry card: 3 oversized icons spanning the full card width.
        const int ir = std::min(px_p(31), py_p(44));
        const int y_row = cy + py_p(6);
        for (int i = 0; i < 3; ++i) {
            const int x = cx + (i - 1) * px_p(66);
            GameArtIcon(f, items[i], x, y_row, ir);
        }
        const int ox = cx + (static_cast<int>(odd_pos) - 1) * px_p(66);
        Stroke(f, ox - px_p(22), y_row + py_p(54), ox + px_p(22), y_row + py_p(54), w + 1);
        Sparkle(f, ox, y_row - py_p(54), py_p(18));
        return;
    }

    QuestionMark(f, cx, cy - py_p(64), py_p(17), std::max(4, py_p(7)));
    const int ir = std::min(px_p(32), py_p(38));
    for (int i = 0; i < 3; ++i) {
        const int x = cx + (i - 1) * px_p(68);
        GameArtIcon(f, items[i], x, cy + py_p(18), ir);
    }
    for (int s : {-1, 1}) {
        const int dx = cx + s * px_p(34);
        for (int k = -1; k <= 1; ++k) {
            Disk(f, dx, cy + py_p(18) + k * py_p(22), std::max(2, py_p(3)));
        }
    }
}

void DrawHalfMatchIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    auto py_p = [r](int pct) { return r * pct / 100; };
    auto p = py_p;
    const int motif = art & 0x1F;
    const bool right_half = (art & 0x20) != 0;
    const int s = right_half ? 1 : -1;
    // Center the half-object on answer cards (right_half), and balance half + '?' on left-half cards.
    const int cut = right_half ? (cx - px_p(34)) : (cx + px_p(2));

    switch (motif) {
        case 0: {  // Smooth Heart half (clipped cleanly along cut)
            const int hr = std::min(px_p(80), py_p(84));
            const int rl = std::max(2, hr * 52 / 100);
            const int off = std::max(1, hr - rl);
            const int hy = cy - py_p(26);
            for (int dy = -rl; dy <= 0; ++dy) {
                const int hw = HalfWidth(dy, rl, rl);
                if (hw < 0) continue;
                int x0 = cut + s * off - hw, x1 = cut + s * off + hw;
                if (s > 0) x0 = std::max(x0, cut);
                else x1 = std::min(x1, cut);
                if (x0 <= x1) Span(f, x0, x1, hy + dy, true);
            }
            const int bot = std::max(3, hr * 126 / 100);
            for (int dy = 1; dy <= bot; ++dy) {
                const double t = static_cast<double>(dy) / static_cast<double>(bot);
                const double frac = std::pow(1.0 - t, 0.68) * (1.0 + 0.16 * t);
                const int hw = Clamp(static_cast<int>(std::lround(hr * frac)), 0, hr);
                if (s > 0) Span(f, cut, cut + hw, hy + dy, true);
                else Span(f, cut - hw, cut, hy + dy, true);
            }
            break;
        }
        case 1: {  // Clean five-point star half (exact solid half with no core hole)
            const int outer = std::min(px_p(84), py_p(90)), inner = outer * 44 / 100, sy = cy + p(4);
            int ox[5], oy[5], ix[5], iy[5];
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0, b = a + 36 * kPi / 180.0;
                ox[k] = cut + static_cast<int>(std::lround(outer * std::cos(a)));
                oy[k] = sy + static_cast<int>(std::lround(outer * std::sin(a)));
                ix[k] = cut + static_cast<int>(std::lround(inner * std::cos(b)));
                iy[k] = sy + static_cast<int>(std::lround(inner * std::sin(b)));
            }
            if (s > 0) {
                FillTriangle(f, cut, sy, ox[0], oy[0], ix[0], iy[0]);
                FillTriangle(f, cut, sy, ox[1], oy[1], ix[0], iy[0]);
                FillTriangle(f, cut, sy, ox[1], oy[1], ix[1], iy[1]);
                FillTriangle(f, cut, sy, ox[2], oy[2], ix[1], iy[1]);
                FillTriangle(f, cut, sy, ox[2], oy[2], cut, iy[2]);
            } else {
                FillTriangle(f, cut, sy, ox[0], oy[0], ix[4], iy[4]);
                FillTriangle(f, cut, sy, ox[4], oy[4], ix[4], iy[4]);
                FillTriangle(f, cut, sy, ox[4], oy[4], ix[3], iy[3]);
                FillTriangle(f, cut, sy, ox[3], oy[3], ix[3], iy[3]);
                FillTriangle(f, cut, sy, ox[3], oy[3], cut, iy[2]);
            }
            break;
        }
        case 2:  // Pine tree half
            FillTriangle(f, cut, cy - p(84), cut + s * px_p(46), cy - p(28), cut, cy - p(28));
            FillTriangle(f, cut, cy - p(48), cut + s * px_p(64), cy + p(12), cut, cy + p(12));
            FillTriangle(f, cut, cy - p(8), cut + s * px_p(80), cy + p(52), cut, cy + p(52));
            if (s > 0) FillRect(f, cut, cy + p(52), px_p(22), p(32));
            else FillRect(f, cut - px_p(22), cy + p(52), px_p(22), p(32));
            break;
        case 3: {  // Big bold picture-book butterfly wing half (also "拼一半" menu icon!)
            const int bw = std::max(4, w);
            // Sweeping outlined upper forewing with soft halftone shading & big ocellus dot.
            FillEllipse(f, cut + s * px_p(45), cy - p(26), px_p(42), p(40), true);
            FillEllipse(f, cut + s * px_p(45), cy - p(26), std::max(6, px_p(42) - bw),
                        std::max(5, p(40) - bw), false);
            Shade(f, cut + s * px_p(45), cy - p(26), std::max(4, px_p(38) - bw),
                  std::max(4, p(36) - bw), 4);
            Disk(f, cut + s * px_p(52), cy - p(28), p(15), true);
            Disk(f, cut + s * px_p(52), cy - p(28), p(6), false);
            // Rounded outlined lower hindwing with crisp white core & dot.
            FillEllipse(f, cut + s * px_p(34), cy + p(34), px_p(32), p(32), true);
            FillEllipse(f, cut + s * px_p(34), cy + p(34), std::max(5, px_p(32) - bw),
                        std::max(5, p(32) - bw), false);
            Disk(f, cut + s * px_p(38), cy + p(36), p(11), true);
            // Plump butterfly half-body & curved antenna along the cut axis.
            FillEllipse(f, cut + s * px_p(4), cy + p(4), px_p(11), p(50), true);
            Stroke(f, cut + s * px_p(6), cy - p(46), cut + s * px_p(28), cy - p(80),
                   std::max(3, w));
            Disk(f, cut + s * px_p(30), cy - p(82), p(8));
            // Clip anything that accidentally spilled past the symmetry line.
            if (s > 0) FillRect(f, cut - px_p(24), cy - p(94), px_p(24), p(188), false);
            else FillRect(f, cut + 1, cy - p(94), px_p(24), p(188), false);
            break;
        }
        case 4:  // Watermelon / apple slice half
            FillTriangle(f, cut, cy - p(82), cut + s * px_p(76), cy, cut, cy + p(82));
            Arc(f, cut, cy, px_p(76), p(82), s > 0 ? -90 : 90, s > 0 ? 90 : 270, w + 2);
            Disk(f, cut + s * px_p(26), cy - p(26), p(8), false);
            Disk(f, cut + s * px_p(42), cy, p(8), false);
            Disk(f, cut + s * px_p(26), cy + p(26), p(8), false);
            break;
        case 5:  // Flower half
            for (int dy : {-p(38), 0, p(38)}) {
                const int dx = dy == 0 ? px_p(54) : px_p(38);
                Disk(f, cut + s * dx, cy - p(14) + dy, p(25));
            }
            Disk(f, cut + s * px_p(10), cy - p(14), p(15), false);
            Stroke(f, cut, cy + p(28), cut, cy + p(84), w + 1);
            FillEllipse(f, cut + s * px_p(32), cy + p(58), px_p(24), p(12));
            break;
        case 6:  // Little house half
            FillTriangle(f, cut, cy - p(82), cut + s * px_p(78), cy - p(18), cut, cy - p(18));
            if (s > 0) {
                FillRect(f, cut, cy - p(18), px_p(66), p(96));
                FillRect(f, cut + px_p(26), cy + p(4), px_p(26), p(28), false);
                FillRect(f, cut, cy + p(34), px_p(16), p(44), false);
            } else {
                FillRect(f, cut - px_p(66), cy - p(18), px_p(66), p(96));
                FillRect(f, cut - px_p(52), cy + p(4), px_p(26), p(28), false);
                FillRect(f, cut - px_p(16), cy + p(34), px_p(16), p(44), false);
            }
            break;
        case 7:  // Bell half
            Disk(f, cut + s * px_p(18), cy - p(38), p(32));
            FillTriangle(f, cut, cy - p(64), cut + s * px_p(74), cy + p(48), cut, cy + p(48));
            Stroke(f, cut, cy + p(48), cut + s * px_p(78), cy + p(48), w + 3);
            Disk(f, cut + s * px_p(10), cy + p(68), p(16));
            break;
        case 8:  // Kite half
            Stroke(f, cut, cy - p(84), cut + s * px_p(72), cy - p(6), w + 2);
            Stroke(f, cut + s * px_p(72), cy - p(6), cut, cy + p(64), w + 2);
            Stroke(f, cut, cy - p(6), cut + s * px_p(70), cy - p(6), w + 1);
            FillTriangle(f, cut, cy - p(84), cut + s * px_p(66), cy - p(6), cut, cy - p(6), true, 6);
            FillTriangle(f, cut + s * px_p(16), cy + p(74), cut + s * px_p(40), cy + p(62),
                         cut + s * px_p(40), cy + p(86));
            break;
        case 9:  // Cat badge half
            FillTriangle(f, cut + s * px_p(12), cy - p(46), cut + s * px_p(54), cy - p(84),
                         cut + s * px_p(62), cy - p(26));
            Arc(f, cut, cy + p(6), px_p(64), p(62), s > 0 ? -90 : 90, s > 0 ? 90 : 270, w + 2);
            Disk(f, cut + s * px_p(30), cy - p(4), p(11));
            Stroke(f, cut + s * px_p(44), cy + p(14), cut + s * px_p(78), cy + p(6), w);
            Stroke(f, cut + s * px_p(44), cy + p(30), cut + s * px_p(78), cy + p(38), w);
            break;
        case 10:  // Crown half
            if (s > 0) FillRect(f, cut, cy + p(20), px_p(72), p(44));
            else FillRect(f, cut - px_p(72), cy + p(20), px_p(72), p(44));
            FillTriangle(f, cut, cy + p(22), cut, cy - p(66), cut + s * px_p(34), cy + p(22));
            FillTriangle(f, cut + s * px_p(22), cy + p(22), cut + s * px_p(68), cy - p(46),
                         cut + s * px_p(72), cy + p(22));
            Disk(f, cut + s * px_p(68), cy - p(54), p(11));
            Disk(f, cut + s * px_p(30), cy + p(42), p(9), false);
            break;
        case 11:  // Rocket half
            FillTriangle(f, cut, cy - p(86), cut + s * px_p(38), cy - p(34), cut, cy - p(34));
            if (s > 0) FillRect(f, cut, cy - p(34), px_p(38), p(90));
            else FillRect(f, cut - px_p(38), cy - p(34), px_p(38), p(90));
            FillTriangle(f, cut + s * px_p(38), cy + p(12), cut + s * px_p(76), cy + p(62),
                         cut + s * px_p(38), cy + p(56));
            Disk(f, cut + s * px_p(14), cy - p(6), p(12), false);
            FillTriangle(f, cut, cy + p(56), cut + s * px_p(22), cy + p(86), cut, cy + p(86));
            break;
        case 12:  // Mushroom half
            for (int dy = -p(68); dy <= 0; ++dy) {
                const int hw = HalfWidth(dy, px_p(78), p(68));
                if (hw < 0) continue;
                if (s > 0) Span(f, cut, cut + hw, cy - p(6) + dy, true);
                else Span(f, cut - hw, cut, cy - p(6) + dy, true);
            }
            Disk(f, cut + s * px_p(34), cy - p(34), p(13), false);
            Disk(f, cut + s * px_p(58), cy - p(16), p(9), false);
            if (s > 0) FillRect(f, cut, cy - p(6), px_p(32), p(78));
            else FillRect(f, cut - px_p(32), cy - p(6), px_p(32), p(78));
            break;
        case 13:  // Glasses half
            Ring(f, cut + s * px_p(44), cy + p(6), px_p(34), p(36), w + 2);
            Stroke(f, cut, cy - p(4), cut + s * px_p(14), cy - p(4), w + 2);
            Stroke(f, cut + s * px_p(76), cy - p(10), cut + s * px_p(76), cy - p(54), w + 1);
            break;
        case 14:  // Trophy half
            if (s > 0) FillRect(f, cut, cy - p(68), px_p(44), p(68));
            else FillRect(f, cut - px_p(44), cy - p(68), px_p(44), p(68));
            Arc(f, cut + s * px_p(46), cy - p(36), px_p(26), p(28), s > 0 ? -90 : 90,
                s > 0 ? 90 : 270, w + 1);
            if (s > 0) FillRect(f, cut, cy, px_p(16), p(48));
            else FillRect(f, cut - px_p(16), cy, px_p(16), p(48));
            if (s > 0) FillRect(f, cut, cy + p(46), px_p(52), p(24));
            else FillRect(f, cut - px_p(52), cy + p(46), px_p(52), p(24));
            break;
        case 15:  // Ladybug half
            for (int dy = -p(46); dy <= p(66); ++dy) {
                const int hw = HalfWidth(dy - p(10), px_p(66), p(60));
                if (hw < 0) continue;
                if (s > 0) Span(f, cut, cut + hw, cy + dy, true);
                else Span(f, cut - hw, cut, cy + dy, true);
            }
            Disk(f, cut + s * px_p(26), cy - p(8), p(12), false);
            Disk(f, cut + s * px_p(44), cy + p(28), p(12), false);
            Disk(f, cut + s * px_p(20), cy + p(50), p(9), false);
            Stroke(f, cut + s * px_p(14), cy - p(50), cut + s * px_p(34), cy - p(78), w);
            break;
        case 16:  // Sailboat half
            FillTriangle(f, cut, cy - p(80), cut + s * px_p(68), cy + p(16), cut, cy + p(16));
            if (s > 0) {
                FillRect(f, cut, cy + p(26), px_p(76), p(24));
                FillTriangle(f, cut, cy + p(50), cut + s * px_p(76), cy + p(50),
                             cut + s * px_p(54), cy + p(74));
                FillRect(f, cut, cy + p(50), px_p(54), p(24));
            } else {
                FillRect(f, cut - px_p(76), cy + p(26), px_p(76), p(24));
                FillTriangle(f, cut, cy + p(50), cut - px_p(76), cy + p(50),
                             cut - px_p(54), cy + p(74));
                FillRect(f, cut - px_p(54), cy + p(50), px_p(54), p(24));
            }
            break;
        case 17:  // Umbrella half
            for (int dy = -p(62); dy <= 0; ++dy) {
                const int hw = HalfWidth(dy, px_p(80), p(62));
                if (hw < 0) continue;
                if (s > 0) Span(f, cut, cut + hw, cy - p(4) + dy, true);
                else Span(f, cut - hw, cut, cy - p(4) + dy, true);
            }
            Stroke(f, cut, cy - p(76), cut, cy + p(68), w + 1);
            Arc(f, cut + s * px_p(18), cy + p(66), px_p(18), p(16), 0, 180, w + 1);
            break;
        case 18:  // Snowman half
            for (int dy = -p(30); dy <= p(30); ++dy) {
                const int hw = HalfWidth(dy, px_p(36), p(30));
                if (hw < 0) continue;
                if (s > 0) Span(f, cut, cut + hw, cy - p(44) + dy, true);
                else Span(f, cut - hw, cut, cy - p(44) + dy, true);
            }
            for (int dy = -p(46); dy <= p(46); ++dy) {
                const int hw = HalfWidth(dy, px_p(56), p(46));
                if (hw < 0) continue;
                if (s > 0) Span(f, cut, cut + hw, cy + p(30) + dy, true);
                else Span(f, cut - hw, cut, cy + p(30) + dy, true);
            }
            Disk(f, cut + s * px_p(16), cy - p(48), p(7), false);
            Stroke(f, cut + s * px_p(46), cy + p(8), cut + s * px_p(78), cy - p(16), w);
            break;
        default:  // 19: Leaf half
            FillTriangle(f, cut, cy - p(82), cut + s * px_p(74), cy - p(6), cut, cy + p(54));
            Stroke(f, cut, cy + p(46), cut, cy + p(84), w + 2);
            Stroke(f, cut, cy - p(24), cut + s * px_p(36), cy - p(40), std::max(3, w - 1), false);
            Stroke(f, cut, cy + p(10), cut + s * px_p(42), cy - p(6), std::max(3, w - 1), false);
            break;
    }

    // Clear a crisp white vertical lane along `cut` so the dashed symmetry axis never
    // vanishes into dark fills.
    FillRect(f, cut - 3, cy - p(90), 7, p(180), false);
    for (int k = -3; k <= 3; ++k)
        Stroke(f, cut, cy + k * p(25) - p(7), cut, cy + k * p(25) + p(7), std::max(3, w - 1));
    if (!right_half) {
        // Bold oversized '?' positioned safely below top-right stars on menu cards.
        QuestionMark(f, cut + px_p(48), cy + p(6), p(26), w + 1);
    }
}

void DrawSeqStripIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    auto py_p = [r](int pct) { return r * pct / 100; };
    if (r <= 68) {
        // Level-2 menu entry card ("排顺序"): oversized 3-panel story growth strip
        // spanning the wide card (plump sprout -> big 5-petal flower -> bold [?] card),
        // keeping the right card cleanly below y = 341 (clear of any 1..3 stars).
        const int py = cy + py_p(8);
        // Panel 1: plump V-leaf sprout rising from soil mound
        const int x0 = cx - px_p(68);
        Arc(f, x0, py + py_p(48), px_p(22), py_p(14), 185, 355, w);
        Stroke(f, x0 - px_p(22), py + py_p(48), x0 + px_p(22), py + py_p(48), w);
        Stroke(f, x0, py + py_p(46), x0, py - py_p(6), w + 1);
        Stroke(f, x0, py - py_p(4), x0 - px_p(14), py - py_p(24), w);
        Stroke(f, x0, py - py_p(4), x0 + px_p(14), py - py_p(24), w);
        FillEllipse(f, x0 - px_p(16), py - py_p(26), px_p(13), py_p(16));
        FillEllipse(f, x0 + px_p(16), py - py_p(26), px_p(13), py_p(16));
        Stroke(f, x0 - px_p(11), py - py_p(22), x0 - px_p(20), py - py_p(31), 2, false);
        Stroke(f, x0 + px_p(11), py - py_p(22), x0 + px_p(20), py - py_p(31), 2, false);
        // Arrow 1 -> 2
        Stroke(f, cx - px_p(42), py + py_p(6), cx - px_p(30), py + py_p(6), w);
        FillTriangle(f, cx - px_p(22), py + py_p(6), cx - px_p(33), py - py_p(10), cx - px_p(33),
                     py + py_p(22));
        // Panel 2: big blooming 5-petal flower
        const int x1 = cx - px_p(2);
        Stroke(f, x1, py - py_p(2), x1, py + py_p(48), w + 1);
        FillEllipse(f, x1 + px_p(12), py + py_p(30), px_p(10), py_p(8));
        for (int k = 0; k < 5; ++k) {
            const double a = (-90 + 72 * k) * kPi / 180.0;
            Disk(f, x1 + static_cast<int>(std::lround(py_p(25) * std::cos(a))),
                 py - py_p(18) + static_cast<int>(std::lround(py_p(25) * std::sin(a))), py_p(17));
        }
        Disk(f, x1, py - py_p(18), py_p(12), false);
        Ring(f, x1, py - py_p(18), py_p(12), py_p(12), 3);
        Disk(f, x1, py - py_p(18), py_p(5), true);
        // Arrow 2 -> 3
        Stroke(f, cx + px_p(23), py + py_p(6), cx + px_p(35), py + py_p(6), w);
        FillTriangle(f, cx + px_p(43), py + py_p(6), cx + px_p(32), py - py_p(10), cx + px_p(32),
                     py + py_p(22));
        // Panel 3: large rounded '?' mystery card (top >= 344, clear of top-right stars)
        const int x2 = cx + px_p(69);
        RoundRectRing(f, x2 - px_p(27), py - py_p(52), 2 * px_p(27), py_p(106), py_p(16), w);
        QuestionMark(f, x2, py + py_p(4), py_p(19), std::max(4, w - 1));
        return;
    }

    const uint8_t story = static_cast<uint8_t>((art >> 2) & 0x1F);
    const uint8_t hidden = static_cast<uint8_t>(art & 3);
    const int box_t = std::max(4, py_p(5));
    const int step_r = std::min(px_p(33), py_p(39));
    for (uint8_t i = 0; i < 3; ++i) {
        const int x = cx + (static_cast<int>(i) - 1) * px_p(66);
        if (i == hidden) {
            RoundRectRing(f, x - px_p(27), cy - py_p(49), 2 * px_p(27), py_p(98), py_p(14), box_t);
            QuestionMark(f, x, cy - py_p(2), py_p(18), std::max(5, py_p(7)));
        } else {
            GameArtIcon(f, PlaySeqStepArt(story, i), x, cy, step_r);
        }
    }
    // Crisp rightward flow arrows with clean air gap between panels.
    for (int a : {-1, 1}) {
        const int ax = cx + a * px_p(33);
        Stroke(f, ax - px_p(6), cy, ax + px_p(1), cy, std::max(4, py_p(4)));
        FillTriangle(f, ax + px_p(7), cy, ax, cy - py_p(9), ax, cy + py_p(9));
    }
}

void DrawWhereActor(MonoFrame& f, int actor, int cx, int cy, int ar) {
    const int w = std::max(4, ar / 5);
    switch (actor % 5) {
        case 0:  // Big striped ball
            GameBall(f, cx, cy, ar);
            break;
        case 1:  // Expressive little cat head (+50% larger!)
            FillTriangle(f, cx - ar, cy - 2, cx - ar * 62 / 100, cy - ar - ar / 4,
                         cx - 2, cy - ar / 2);
            FillTriangle(f, cx + ar, cy - 2, cx + ar * 62 / 100, cy - ar - ar / 4,
                         cx + 2, cy - ar / 2);
            Blob(f, cx, cy + 2, ar, ar * 9 / 10, w);
            Disk(f, cx - ar * 42 / 100, cy, std::max(3, ar * 22 / 100));
            Disk(f, cx + ar * 42 / 100, cy, std::max(3, ar * 22 / 100));
            FillTriangle(f, cx - ar / 6, cy + ar / 5, cx + ar / 6, cy + ar / 5,
                         cx, cy + ar * 36 / 100);
            break;
        case 2:  // Star
            FilledStar(f, cx, cy, ar + 3, true);
            break;
        case 3:  // Plump apple
            Disk(f, cx, cy + 3, ar);
            Stroke(f, cx, cy - ar + 2, cx + 3, cy - ar - std::max(4, ar / 4), w);
            FillEllipse(f, cx + ar / 2, cy - ar - 2, std::max(5, ar * 38 / 100),
                        std::max(3, ar / 5));
            break;
        default:  // Plump little bird / duckling facing clearly right!
            Blob(f, cx - ar / 6, cy + ar / 5, ar * 92 / 100, ar * 68 / 100, w);
            Arc(f, cx - ar / 4, cy + ar / 5, ar * 44 / 100, ar * 30 / 100, 10, 170,
                std::max(3, w - 1));
            Blob(f, cx + ar * 44 / 100, cy - ar * 42 / 100, ar * 58 / 100, ar * 56 / 100, w);
            FillTriangle(f, cx + ar * 92 / 100, cy - ar * 54 / 100,
                         cx + ar + std::max(6, ar * 36 / 100), cy - ar * 38 / 100,
                         cx + ar * 92 / 100, cy - ar * 22 / 100);
            Disk(f, cx + ar * 54 / 100, cy - ar * 50 / 100, std::max(3, ar * 20 / 100));
            break;
    }
}

// Unified open wooden crate used identically across ALL WhereIsIt question cues
// and ALL 3 answer option cards (inside / on top / under / left / right).
void DrawWhereWoodenBoxBack(MonoFrame& f, int bx, int by, int bw, int bh, int w) {
    ShadeRect(f, bx - bw + w, by - bh + 2, 2 * (bw - w), 2 * bh - w, 4);
    Stroke(f, bx - bw - std::max(8, bw / 4), by - bh + 6, bx - bw, by - bh, w);
    Stroke(f, bx + bw + std::max(8, bw / 4), by - bh + 6, bx + bw, by - bh, w);
}

void DrawWhereWoodenBoxFront(MonoFrame& f, int bx, int by, int bw, int bh, int w) {
    FillRect(f, bx - bw + w, by + 2, 2 * (bw - w), bh - 2, false);
    Stroke(f, bx - bw, by - bh, bx - bw, by + bh, w + 1);
    Stroke(f, bx + bw, by - bh, bx + bw, by + bh, w + 1);
    Stroke(f, bx - bw, by + bh, bx + bw, by + bh, w + 1);
    Stroke(f, bx - bw + 3, by + 2, bx + bw - 3, by + 2, w);
    Stroke(f, bx - bw / 3, by + bh * 52 / 100, bx + bw / 3, by + bh * 52 / 100, w);
}

void DrawWhereArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    auto p = [r](int pct) { return r * pct / 100; };
    const int pos = art & 7;
    const bool cue = art < 0x3D40;
    const int actor = (art >> 3) & 7;

    int bx = cx, by = cy, bw = px_p(52), bh = p(36);
    int ax = cx, ay = cy, ar = p(33);
    switch (pos) {
        case 0:  // On top (above box)
            by = cy + p(44);
            ay = by - bh - ar - p(5);
            break;
        case 1:  // Under (below table/crate on sturdy legs with generous ear clearance!)
            by = cy - p(46);
            bh = p(26);
            ar = p(28);
            ay = cy + p(36);
            break;
        case 2:  // Inside box
            by = cy + p(22);
            bw = px_p(58);
            bh = p(44);
            ar = p(34);
            ay = by - p(18);
            break;
        case 3:  // Left of box
            bw = px_p(40);
            bh = p(38);
            ar = p(32);
            bx = cx + px_p(36);
            by = cy + p(12);
            ax = cx - px_p(52);
            ay = by + bh - ar;
            break;
        default:  // 4: Right of box
            bw = px_p(40);
            bh = p(38);
            ar = p(32);
            bx = cx - px_p(36);
            by = cy + p(12);
            ax = cx + px_p(52);
            ay = by + bh - ar;
            break;
    }

    if (pos == 1) {
        // Anchor crate as a low table/shelf with two sturdy legs resting on a ground line
        // so "under" reads immediately with >= 14 px white clearance above the actor's ears.
        Stroke(f, bx - bw + p(4), by + bh, bx - bw + p(4), cy + p(74), w + 1);
        Stroke(f, bx + bw - p(4), by + bh, bx + bw - p(4), cy + p(74), w + 1);
        Stroke(f, cx - px_p(76), cy + p(74), cx + px_p(76), cy + p(74), std::max(3, w - 1));
    }

    DrawWhereWoodenBoxBack(f, bx, by, bw, bh, w);
    if (pos != 2) DrawWhereWoodenBoxFront(f, bx, by, bw, bh, w);

    if (cue) {
        // Crisp centered '?' badge with generous white breathing room inside the circle.
        const int br = p(30);
        Disk(f, ax, ay, br + 3, false);
        Blob(f, ax, ay, br, br, std::max(3, w - 1));
        QuestionMark(f, ax, ay + p(3), p(9), std::max(3, w - 2));
        if (pos == 0 || pos == 1) {
            Stroke(f, ax - p(64), ay, ax - br - p(8), ay, w);
            FillTriangle(f, ax - br - p(3), ay, ax - br - p(15), ay - p(9), ax - br - p(15),
                         ay + p(9));
        } else {
            Stroke(f, ax, ay - p(60), ax, ay - br - p(8), w);
            FillTriangle(f, ax, ay - br - p(3), ax - p(10), ay - br - p(15), ax + p(10),
                         ay - br - p(15));
        }
    } else {
        if (pos == 2) {
            // Crisp white halo behind the peeking actor so ears stand out over crate shading.
            FillEllipse(f, ax, ay - p(6), ar + 4, ar + 6, false);
        }
        DrawWhereActor(f, actor, ax, ay, ar);
    }

    if (pos == 2) DrawWhereWoodenBoxFront(f, bx, by, bw, bh, w);
}

void DrawPalmIcon(MonoFrame& f, int cx, int cy, int r, bool outlined = false) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(4, r / 10);
    if (outlined) {
        for (int k = 0; k < 4; ++k) {
            const int fx = cx - p(32) + k * p(18);
            const int top = cy - p(60) + (k == 1 || k == 2 ? 0 : p(10));
            FillRoundRect(f, fx - w, top - w, p(15) + 2 * w, cy - top + p(10) + 2 * w, p(7) + w);
        }
        Blob(f, cx + p(40), cy + p(10), p(18), p(13), w);
        FillRoundRect(f, cx - p(36) - w, cy - p(8) - w, 2 * p(36) + 2 * w, p(60) + 2 * w,
                      p(18) + w);
        for (int k = 0; k < 4; ++k) {
            const int fx = cx - p(32) + k * p(18);
            const int top = cy - p(60) + (k == 1 || k == 2 ? 0 : p(10));
            FillRoundRect(f, fx, top, p(15), cy - top + p(14), p(7), false);
        }
        FillRoundRect(f, cx - p(36), cy - p(8), 2 * p(36), p(60), p(16), false);
        FillEllipse(f, cx + p(38), cy + p(10), p(15), p(10), false);
        return;
    }
    FillRoundRect(f, cx - p(36), cy - p(6), 2 * p(36), p(58), p(16));
    for (int k = 0; k < 4; ++k) {
        const int fx = cx - p(34) + k * p(18);
        const int top = cy - p(58) + (k == 1 || k == 2 ? 0 : p(9));
        FillRoundRect(f, fx, top, p(14), cy - top + p(6), p(7));
    }
    FillEllipse(f, cx + p(42), cy + p(12), p(16), p(11));
}

void DrawEmotionFace(MonoFrame& f, PlayArt art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int pct) { return r * pct / 100; };
    for (int side : {-1, 1})
        Blob(f, cx + side * p(83), cy + p(6), p(10), p(17), std::max(3, w - 1));
    Blob(f, cx, cy + p(4), p(82), p(78), w + 1);
    Shade(f, cx - p(48), cy + p(18), p(16), p(10), 5);
    Shade(f, cx + p(48), cy + p(18), p(16), p(10), 5);
    switch (art) {
        case PlayArt::FaceHappy:
            for (int side : {-1, 1})
                Arc(f, cx + side * p(30), cy - p(8), p(19), p(16), 195, 345, w + 1);
            FillEllipse(f, cx, cy + p(26), p(34), p(26));
            FillRect(f, cx - p(36), cy + p(2), 2 * p(36), p(22), false);
            FillEllipse(f, cx, cy + p(40), p(17), p(9), false);
            Stroke(f, cx - p(34), cy + p(24), cx + p(34), cy + p(24), w);
            Heart(f, cx + p(74), cy - p(62), p(17));
            break;
        case PlayArt::FaceSad:
            for (int side : {-1, 1}) {
                Stroke(f, cx + side * p(16), cy - p(34), cx + side * p(44), cy - p(20), w);
                Disk(f, cx + side * p(30), cy - p(6), p(11));
                Disk(f, cx + side * p(27), cy - p(10), p(4), false);
            }
            Arc(f, cx, cy + p(46), p(30), p(18), 200, 340, w + 1);
            // Big expressive teardrop on cheek.
            FillTriangle(f, cx + p(48), cy + p(4), cx + p(37), cy + p(26), cx + p(59), cy + p(26));
            Disk(f, cx + p(48), cy + p(28), p(11));
            break;
        case PlayArt::FaceScared:
            for (int side : {-1, 1}) {
                Arc(f, cx + side * p(30), cy - p(30), p(18), p(10), 200, 340, w);
                FillEllipse(f, cx + side * p(30), cy - p(8), p(16), p(20));
                Disk(f, cx + side * p(30) - p(5), cy - p(14), p(6), false);
                Disk(f, cx + side * p(30) + p(4), cy - p(2), p(3), false);
                // Little hands hugging cheeks with crisp white knockout halo.
                FillEllipse(f, cx + side * p(66), cy + p(36), p(21), p(26), false);
                Blob(f, cx + side * p(66), cy + p(36), p(18), p(23), w);
            }
            Ring(f, cx, cy + p(30), p(15), p(20), w + 1);
            break;
        default:  // FaceSleepy
            for (int side : {-1, 1}) {
                Arc(f, cx + side * p(30), cy - p(8), p(19), p(13), 18, 162, w + 1);
                Stroke(f, cx + side * p(46), cy - p(2), cx + side * p(54), cy + p(6),
                       std::max(3, w - 1));
            }
            Ring(f, cx, cy + p(30), p(12), p(14), w);
            LetterZ(f, cx + p(62), cy - p(76), p(24), w);
            LetterZ(f, cx + p(78), cy - p(46), p(15), std::max(3, w - 1));
            break;
    }
}

bool BrainArtV10Icon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    if (PlayAddSubArtValid(art)) {
        DrawAddSubPlate(f, art, cx, cy, r);
        return true;
    }
    if (PlayBasketArtValid(art)) {
        DrawCountBasket(f, art, cx, cy, r);
        return true;
    }
    if (PlayOddRowArtValid(art)) {
        DrawOddOneOutRow(f, art, cx, cy, r);
        return true;
    }
    if (PlayHalfArtValid(art)) {
        DrawHalfMatchIcon(f, art, cx, cy, r);
        return true;
    }
    if (PlaySeqStripArtValid(art)) {
        DrawSeqStripIcon(f, art, cx, cy, r);
        return true;
    }
    if (PlayWhereArtValid(art)) {
        DrawWhereArtIcon(f, art, cx, cy, r);
        return true;
    }

    const int w = std::max(4, r / 9);
    auto p = [r](int pct) { return r * pct / 100; };

    // Upgraded everyday gear & weather icons shared by DailySafety, Weather & Classify.
    switch (static_cast<PlayArt>(art)) {
        case PlayArt::Hat: {
            // Wide-brim child sun/safety hat with ribbon bow & chin strap filling 90% of card!
            FillEllipse(f, cx, cy + p(20), p(90), p(22));
            FillEllipse(f, cx, cy + p(20), p(80), p(13), false);
            FillEllipse(f, cx, cy - p(8), p(60), p(48));
            FillRect(f, cx - p(62), cy + p(8), 2 * p(62), p(36), false);
            Arc(f, cx, cy + p(16), p(88), p(20), 0, 180, w + 2);
            Arc(f, cx, cy + p(16), p(88), p(20), 180, 360, w);
            Stroke(f, cx - p(54), cy + p(2), cx + p(54), cy + p(2), w, false);
            FillTriangle(f, cx + p(30), cy + p(2), cx + p(12), cy - p(10), cx + p(12), cy + p(14));
            FillTriangle(f, cx + p(30), cy + p(2), cx + p(48), cy - p(10), cx + p(48), cy + p(14));
            Arc(f, cx, cy + p(28), p(40), p(38), 20, 160, std::max(3, w - 1));
            return true;
        }
        case PlayArt::Scarf: {
            // Plump cosy winter scarf with neck loop, two striped hanging ends & bold tassels!
            FillRoundRect(f, cx - p(46), cy - p(10), p(38), p(68), p(9));
            FillRoundRect(f, cx + p(8), cy - p(10), p(40), p(80), p(9));
            Stroke(f, cx - p(42), cy + p(26), cx - p(12), cy + p(26), std::max(3, w - 1), false);
            Stroke(f, cx + p(12), cy + p(26), cx + p(44), cy + p(26), std::max(3, w - 1), false);
            Stroke(f, cx + p(12), cy + p(46), cx + p(44), cy + p(46), std::max(3, w - 1), false);
            for (int dx : {-p(38), -p(27), -p(16)})
                Stroke(f, cx + dx, cy + p(58), cx + dx, cy + p(74), std::max(3, w - 2));
            for (int dx : {p(16), p(28), p(40)})
                Stroke(f, cx + dx, cy + p(70), cx + dx, cy + p(86), std::max(3, w - 2));
            FillRoundRect(f, cx - p(78), cy - p(52), 2 * p(78), p(50), p(22), false);
            FillRoundRect(f, cx - p(74), cy - p(48), 2 * p(74), p(44), p(20));
            FillEllipse(f, cx, cy - p(40), p(44), p(12), false);
            for (int k = -2; k <= 2; ++k)
                Stroke(f, cx + k * p(25), cy - p(28), cx + k * p(25) + p(7), cy - p(10),
                       std::max(3, w - 1), false);
            return true;
        }
        case PlayArt::Umbrella: {
            // Large scalloped sun/rain umbrella with bold shaft & curved J-hook handle!
            FillEllipse(f, cx, cy - p(8), p(88), p(64));
            FillRect(f, cx - p(92), cy - p(8), 2 * p(92), p(72), false);
            for (int k : {-1, 0, 1}) Disk(f, cx + k * p(56), cy + p(4), p(26), false);
            Arc(f, cx, cy - p(8), p(38), p(62), 185, 355, std::max(3, w - 2), false);
            Stroke(f, cx, cy - p(82), cx, cy + p(66), w + 1);
            Disk(f, cx, cy - p(80), p(8));
            Arc(f, cx - p(18), cy + p(66), p(18), p(16), 0, 180, w + 1);
            return true;
        }
        case PlayArt::Gloves: {
            // Big warm mitten with ribbed cuff & snowflake sparkle!
            FillRoundRect(f, cx - p(48), cy - p(66), p(86), p(104), p(40));
            FillEllipse(f, cx + p(46), cy - p(2), p(28), p(19));
            Stroke(f, cx + p(24), cy + p(12), cx + p(52), cy - p(8), p(26));
            Blob(f, cx - p(4), cy + p(54), p(54), p(18), w);
            for (int dx : {-p(26), 0, p(26)})
                Stroke(f, cx - p(4) + dx, cy + p(42), cx - p(4) + dx, cy + p(64),
                       std::max(3, w - 1));
            Sparkle(f, cx - p(6), cy - p(18), p(19), false);
            return true;
        }
        case PlayArt::Snow: {
            // Bold six-branch crystal snowflake with chevron tips filling 88% of card!
            for (int deg : {0, 60, 120}) {
                Ray(f, cx, cy, deg, 0, p(88), true);
                Ray(f, cx, cy, deg + 180, 0, p(88), true);
            }
            for (int deg = 0; deg < 360; deg += 60) {
                const double a = deg * kPi / 180.0;
                const int bx = cx + static_cast<int>(std::lround(p(52) * std::cos(a)));
                const int by = cy + static_cast<int>(std::lround(p(52) * std::sin(a)));
                for (int branch : {-35, 35}) {
                    const double ba = (deg + branch) * kPi / 180.0;
                    Stroke(f, bx, by,
                           bx + static_cast<int>(std::lround(p(25) * std::cos(ba))),
                           by + static_cast<int>(std::lround(p(25) * std::sin(ba))), w);
                }
            }
            Disk(f, cx, cy, p(12));
            Disk(f, cx, cy, p(5), false);
            return true;
        }
        default:
            break;
    }

    if (art < 550 || art > 599) return false;

    switch (static_cast<PlayArt>(art)) {
        case PlayArt::CompareMore:
        case PlayArt::CompareLess: {
            const bool more = art == static_cast<uint16_t>(PlayArt::CompareMore);
            const int rx = CardWideRx(r);
            auto px_p = [rx](int pct) { return rx * pct / 100; };
            const int box_w = px_p(78), box_h = p(84);
            const int lx = cx - px_p(48), rx_c = cx + px_p(48);
            RoundRectRing(f, lx - box_w / 2, cy - p(8), box_w, box_h, p(14), w);
            Disk(f, lx, cy + p(34), p(16));
            RoundRectRing(f, rx_c - box_w / 2, cy - p(8), box_w, box_h, p(14), w);
            for (int dx : {-21, 21})
                for (int dy : {-20, 20}) Disk(f, rx_c + px_p(dx), cy + p(34) + p(dy), p(11));
            Disk(f, rx_c, cy + p(34), p(11));
            const int tx = more ? rx_c : lx;
            Stroke(f, tx, cy - p(78), tx, cy - p(32), w + 2);
            FillTriangle(f, tx, cy - p(16), tx - p(21), cy - p(40), tx + p(21), cy - p(40));
            FilledStar(f, tx + (more ? -px_p(34) : px_p(34)), cy - p(58), p(17), true);
            return true;
        }
        case PlayArt::Banana:
            Arc(f, cx - p(18), cy - p(14), p(74), p(70), -10, 125, p(26));
            Stroke(f, cx + p(52), cy - p(30), cx + p(62), cy - p(50), w + 2);
            return true;
        case PlayArt::Grapes:
            for (int i = -1; i <= 1; ++i) Disk(f, cx + i * p(29), cy - p(14), p(19));
            for (int i = 0; i < 2; ++i) Disk(f, cx + (2 * i - 1) * p(16), cy + p(18), p(19));
            Disk(f, cx, cy + p(50), p(19));
            Stroke(f, cx, cy - p(34), cx + p(8), cy - p(74), w + 1);
            FillEllipse(f, cx - p(24), cy - p(60), p(22), p(11));
            return true;
        case PlayArt::Car:
            FillRoundRect(f, cx - p(88), cy - p(4), 2 * p(88), p(46), p(16));
            FillRoundRect(f, cx - p(52), cy - p(48), 2 * p(52), p(50), p(16));
            FillRoundRect(f, cx - p(40), cy - p(36), p(34), p(28), p(6), false);
            FillRoundRect(f, cx + p(6), cy - p(36), p(34), p(28), p(6), false);
            for (int s : {-1, 1}) {
                Disk(f, cx + s * p(52), cy + p(44), p(23), false);
                Disk(f, cx + s * p(52), cy + p(44), p(20));
                Disk(f, cx + s * p(52), cy + p(44), p(7), false);
            }
            return true;
        case PlayArt::Bus:
            FillRoundRect(f, cx - p(88), cy - p(48), 2 * p(88), p(88), p(16));
            for (int i = -1; i <= 1; ++i)
                FillRoundRect(f, cx + i * p(50) - p(19), cy - p(32), p(38), p(30), p(6), false);
            for (int s : {-1, 1}) {
                Disk(f, cx + s * p(52), cy + p(44), p(22), false);
                Disk(f, cx + s * p(52), cy + p(44), p(19));
                Disk(f, cx + s * p(52), cy + p(44), p(7), false);
            }
            return true;
        case PlayArt::Boat:
            FillTriangle(f, cx - p(86), cy + p(26), cx + p(86), cy + p(26), cx + p(54), cy + p(70));
            FillTriangle(f, cx - p(86), cy + p(26), cx + p(54), cy + p(70), cx - p(54), cy + p(70));
            Stroke(f, cx - p(4), cy - p(76), cx - p(4), cy + p(26), w + 1);
            FillTriangle(f, cx, cy - p(74), cx + p(66), cy + p(14), cx, cy + p(14));
            FillTriangle(f, cx - p(12), cy - p(56), cx - p(60), cy + p(14), cx - p(12), cy + p(14), true, 8);
            return true;
        case PlayArt::Plane:
            FillEllipse(f, cx, cy, p(86), p(24));
            FillTriangle(f, cx - p(12), cy - p(16), cx + p(26), cy - p(16), cx - p(20), cy - p(78));
            FillTriangle(f, cx - p(12), cy + p(16), cx + p(26), cy + p(16), cx - p(20), cy + p(78));
            FillTriangle(f, cx - p(80), cy - p(8), cx - p(52), cy - p(8), cx - p(84), cy - p(48));
            Disk(f, cx + p(48), cy - p(3), p(7), false);
            return true;
        case PlayArt::Seed:
            Stroke(f, cx - p(82), cy + p(36), cx + p(82), cy + p(36), w + 1);
            FillEllipse(f, cx, cy + p(12), p(38), p(28));
            Disk(f, cx - p(10), cy + p(4), p(8), false);
            Stroke(f, cx, cy + p(38), cx + p(10), cy + p(68), w + 1);
            return true;
        case PlayArt::Sprout:
            Stroke(f, cx - p(82), cy + p(52), cx + p(82), cy + p(52), w + 1);
            Stroke(f, cx, cy + p(52), cx, cy - p(26), w + 2);
            FillEllipse(f, cx - p(34), cy - p(30), p(32), p(18));
            FillEllipse(f, cx + p(34), cy - p(30), p(32), p(18));
            return true;
        case PlayArt::Flower:
            Stroke(f, cx, cy - p(4), cx, cy + p(78), w + 1);
            FillEllipse(f, cx - p(28), cy + p(46), p(24), p(11));
            FillEllipse(f, cx + p(28), cy + p(36), p(24), p(11));
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0;
                const int px = cx + static_cast<int>(std::lround(p(35) * std::cos(a)));
                const int py = cy - p(26) + static_cast<int>(std::lround(p(35) * std::sin(a)));
                Disk(f, px, py, p(22), true);
            }
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0;
                const int px = cx + static_cast<int>(std::lround(p(35) * std::cos(a)));
                const int py = cy - p(26) + static_cast<int>(std::lround(p(35) * std::sin(a)));
                Disk(f, px, py, std::max(4, p(12)), false);
                Shade(f, px, py, std::max(3, p(11)), std::max(3, p(11)), 5);
            }
            Disk(f, cx, cy - p(26), p(17), false);
            Ring(f, cx, cy - p(26), p(17), p(17), std::max(3, w - 1));
            Disk(f, cx, cy - p(26), p(6), true);
            return true;
        case PlayArt::EggWhole:
            Blob(f, cx, cy + p(4), p(58), p(76), w + 1);
            Disk(f, cx - p(16), cy - p(20), p(8));
            Disk(f, cx + p(18), cy + p(10), p(7));
            Disk(f, cx - p(10), cy + p(34), p(6));
            return true;
        case PlayArt::EggCrack:
            Blob(f, cx, cy + p(10), p(58), p(70), w + 1);
            Stroke(f, cx - p(54), cy + p(6), cx - p(22), cy - p(14), w + 1);
            Stroke(f, cx - p(22), cy - p(14), cx + p(4), cy + p(12), w + 1);
            Stroke(f, cx + p(4), cy + p(12), cx + p(28), cy - p(12), w + 1);
            Stroke(f, cx + p(28), cy - p(12), cx + p(54), cy + p(10), w + 1);
            Sparkle(f, cx, cy - p(74), p(17));
            return true;
        case PlayArt::AppleBite:
            Disk(f, cx - p(4), cy + p(14), p(68));
            Disk(f, cx + p(60), cy + p(14), p(34), false);
            Stroke(f, cx - p(4), cy - p(50), cx + p(8), cy - p(82), w + 1);
            FillEllipse(f, cx + p(28), cy - p(68), p(24), p(11));
            return true;
        case PlayArt::AppleCore:
            FillEllipse(f, cx, cy - p(38), p(44), p(19));
            FillEllipse(f, cx, cy + p(54), p(42), p(19));
            FillRect(f, cx - p(17), cy - p(34), 2 * p(17), p(88));
            Disk(f, cx - p(5), cy + p(4), p(5), false);
            Disk(f, cx + p(6), cy + p(22), p(5), false);
            Stroke(f, cx, cy - p(54), cx + p(8), cy - p(82), w + 1);
            return true;
        case PlayArt::DirtyHands:
            DrawPalmIcon(f, cx - p(10), cy + p(8), r, /*outlined=*/false);
            Disk(f, cx - p(22), cy + p(18), p(8), false);
            for (int k = 0; k < 3; ++k) {
                const int dx = cx + p(58) + (k == 1 ? p(12) : 0);
                const int dy = cy - p(34) + k * p(34);
                FillTriangle(f, dx, dy - p(16), dx - p(9), dy, dx + p(9), dy);
                Disk(f, dx, dy + p(2), p(9));
            }
            Disk(f, cx - p(64), cy - p(20), p(11));
            return true;
        case PlayArt::SoapHands:
            DrawPalmIcon(f, cx - p(10), cy + p(12), r, /*outlined=*/true);
            Ring(f, cx + p(54), cy - p(38), p(22), p(22), w);
            Arc(f, cx + p(54), cy - p(38), p(13), p(13), 200, 265, std::max(3, w - 1));
            Ring(f, cx + p(66), cy + p(10), p(15), p(15), std::max(3, w - 1));
            Ring(f, cx - p(58), cy - p(34), p(17), p(17), w);
            return true;
        case PlayArt::CleanHands:
            DrawPalmIcon(f, cx - p(8), cy + p(12), r, /*outlined=*/true);
            Sparkle(f, cx + p(58), cy - p(46), p(22));
            Sparkle(f, cx - p(60), cy - p(38), p(17));
            Sparkle(f, cx + p(66), cy + p(14), p(14));
            return true;
        case PlayArt::Caterpillar:
            for (int i = 0; i < 4; ++i) {
                const int x = cx - p(56) + i * p(34);
                const int y = cy + (i % 2 ? -p(6) : p(14));
                Disk(f, x, y, p(24));
            }
            Disk(f, cx + p(54), cy - p(12), p(28));
            Disk(f, cx + p(60), cy - p(16), p(6), false);
            Stroke(f, cx + p(48), cy - p(38), cx + p(38), cy - p(64), w);
            Stroke(f, cx + p(62), cy - p(38), cx + p(76), cy - p(62), w);
            return true;
        case PlayArt::Cocoon:
            Stroke(f, cx - p(78), cy - p(58), cx + p(78), cy - p(44), w + 2);
            Stroke(f, cx, cy - p(52), cx, cy - p(28), w);
            Blob(f, cx, cy + p(20), p(34), p(54), w + 1);
            for (int k = -1; k <= 1; ++k)
                Stroke(f, cx - p(24), cy + p(20) + k * p(20), cx + p(24), cy + p(20) + k * p(20),
                       std::max(3, w - 1));
            return true;
        case PlayArt::Butterfly:
            for (int s : {-1, 1}) {
                FillEllipse(f, cx + s * p(46), cy - p(20), p(38), p(32), true);
                FillEllipse(f, cx + s * p(46), cy - p(20), std::max(6, p(31)), std::max(5, p(25)),
                            false);
                Shade(f, cx + s * p(46), cy - p(20), std::max(5, p(28)), std::max(4, p(22)), 4);
                Disk(f, cx + s * p(50), cy - p(22), p(11), true);
                Disk(f, cx + s * p(50), cy - p(22), p(4), false);
                FillEllipse(f, cx + s * p(34), cy + p(28), p(28), p(24), true);
                FillEllipse(f, cx + s * p(34), cy + p(28), std::max(5, p(21)), std::max(5, p(17)),
                            false);
                Disk(f, cx + s * p(36), cy + p(30), p(8), true);
                Stroke(f, cx, cy - p(38), cx + s * p(26), cy - p(74), std::max(3, w - 1));
                Disk(f, cx + s * p(26), cy - p(74), p(7));
            }
            FillRoundRect(f, cx - p(12), cy - p(46), 2 * p(12), p(98), p(12), false);
            FillRoundRect(f, cx - p(9), cy - p(44), 2 * p(9), p(94), p(9), true);
            return true;
        case PlayArt::Snowball1:
            Stroke(f, cx - p(82), cy + p(64), cx + p(82), cy + p(64), w + 1);
            Blob(f, cx, cy + p(22), p(44), p(42), w + 1);
            return true;
        case PlayArt::Snowball2:
            Stroke(f, cx - p(82), cy + p(68), cx + p(82), cy + p(68), w + 1);
            Blob(f, cx, cy + p(32), p(46), p(38), w + 1);
            Blob(f, cx, cy - p(24), p(34), p(30), w + 1);
            return true;
        case PlayArt::Snowman:
            Blob(f, cx, cy + p(38), p(46), p(38), w);
            Blob(f, cx, cy - p(18), p(34), p(30), w);
            FillRect(f, cx - p(36), cy - p(52), 2 * p(36), p(9));
            FillRect(f, cx - p(22), cy - p(82), 2 * p(22), p(30));
            Disk(f, cx - p(11), cy - p(24), p(5));
            Disk(f, cx + p(11), cy - p(24), p(5));
            FillTriangle(f, cx, cy - p(18), cx + p(26), cy - p(12), cx, cy - p(6));
            Stroke(f, cx - p(44), cy + p(24), cx - p(76), cy + p(2), w + 1);
            Stroke(f, cx + p(44), cy + p(24), cx + p(76), cy + p(2), w + 1);
            return true;
        case PlayArt::CupEmpty:
        case PlayArt::CupHalf:
        case PlayArt::CupFull: {
            RoundRectRing(f, cx - p(54), cy - p(44), 2 * p(54), p(112), p(18), w + 1);
            Ring(f, cx + p(64), cy + p(8), p(22), p(30), w);
            if (art == static_cast<uint16_t>(PlayArt::CupHalf)) {
                FillRoundRect(f, cx - p(42), cy + p(12), 2 * p(42), p(44), p(10));
            } else if (art == static_cast<uint16_t>(PlayArt::CupFull)) {
                ShadeRect(f, cx - p(42), cy - p(20), 2 * p(42), p(76), 6);
                Arc(f, cx - p(20), cy - p(20), p(20), p(7), 15, 165, std::max(3, w - 1));
                Arc(f, cx + p(20), cy - p(20), p(20), p(7), 195, 345, std::max(3, w - 1));
                Sparkle(f, cx - p(26), cy - p(68), p(15));
                Sparkle(f, cx + p(26), cy - p(64), p(12));
            }
            return true;
        }
        case PlayArt::BalloonSmall:
        case PlayArt::BalloonMed:
        case PlayArt::BalloonBig: {
            const int br = art == static_cast<uint16_t>(PlayArt::BalloonSmall) ? p(26)
                           : art == static_cast<uint16_t>(PlayArt::BalloonMed) ? p(42)
                                                                               : p(58);
            const int by = cy - p(18);
            Blob(f, cx, by, br, br * 11 / 10, w + 1);
            Arc(f, cx, by, br * 6 / 10, br * 6 / 10, 200, 260, std::max(3, w - 1));
            FillTriangle(f, cx, by + br * 11 / 10, cx - p(10), by + br * 11 / 10 + p(12),
                         cx + p(10), by + br * 11 / 10 + p(12));
            Stroke(f, cx, by + br * 11 / 10 + p(12), cx + p(6), cy + p(80), std::max(3, w - 1));
            return true;
        }
        case PlayArt::DarkCloud:
            Disk(f, cx - p(42), cy + p(12), p(34));
            Disk(f, cx + p(4), cy - p(12), p(46));
            Disk(f, cx + p(48), cy + p(12), p(34));
            FillRect(f, cx - p(42), cy + p(12), p(90), p(34));
            return true;
        case PlayArt::Rainbow:
            for (int k = 0; k < 3; ++k)
                Arc(f, cx, cy + p(42), p(84 - k * 20), p(78 - k * 20), 185, 355, w + 1);
            Disk(f, cx - p(68), cy + p(46), p(20));
            Disk(f, cx + p(68), cy + p(46), p(20));
            return true;
        case PlayArt::FaceHappy:
        case PlayArt::FaceSad:
        case PlayArt::FaceScared:
        case PlayArt::FaceSleepy:
            DrawEmotionFace(f, static_cast<PlayArt>(art), cx, cy, r);
            return true;
        case PlayArt::SitGift:
            RoundRectRing(f, cx - p(62), cy - p(12), 2 * p(62), p(92), p(12), w);
            ShadeRect(f, cx - p(11), cy - p(10), 2 * p(11), p(86), 8);
            ShadeRect(f, cx - p(58), cy + p(24), 2 * p(58), p(16), 8);
            Stroke(f, cx - p(11), cy - p(10), cx - p(11), cy + p(76), std::max(2, w - 1));
            Stroke(f, cx + p(11), cy - p(10), cx + p(11), cy + p(76), std::max(2, w - 1));
            FillRoundRect(f, cx - p(70), cy - p(32), 2 * p(70), p(24), p(9), false);
            RoundRectRing(f, cx - p(70), cy - p(32), 2 * p(70), p(24), p(9), w);
            FillRect(f, cx - p(11), cy - p(30), 2 * p(11), p(20));
            Ring(f, cx - p(26), cy - p(52), p(24), p(17), w);
            Ring(f, cx + p(26), cy - p(52), p(24), p(17), w);
            Disk(f, cx, cy - p(36), p(10));
            Sparkle(f, cx + p(74), cy - p(60), p(15));
            return true;
        case PlayArt::SitIceCream:
            FillTriangle(f, cx - p(48), cy + p(6), cx + p(48), cy + p(6), cx, cy + p(86));
            Stroke(f, cx - p(26), cy + p(24), cx + p(18), cy + p(52), 3, false);
            Stroke(f, cx + p(26), cy + p(24), cx - p(18), cy + p(52), 3, false);
            Blob(f, cx, cy - p(18), p(52), p(40), w + 1);
            Disk(f, cx, cy - p(66), p(15));
            Sparkle(f, cx + p(66), cy - p(50), p(15));
            return true;
        case PlayArt::SitTowerFall:
            Stroke(f, cx - p(86), cy + p(68), cx + p(86), cy + p(68), w + 1);
            RoundRectRing(f, cx - p(72), cy + p(22), p(46), p(46), p(7), w);
            RoundRectRing(f, cx - p(66), cy - p(24), p(42), p(42), p(7), w);
            FillTriangle(f, cx - p(4), cy + p(6), cx + p(36), cy - p(20), cx + p(56), cy + p(18));
            FillTriangle(f, cx - p(4), cy + p(6), cx + p(56), cy + p(18), cx + p(16), cy + p(44));
            FillRoundRect(f, cx + p(44), cy + p(28), p(40), p(40), p(7));
            Arc(f, cx + p(10), cy - p(40), p(44), p(28), 210, 340, w);
            return true;
        case PlayArt::SitSpilledCup:
            Stroke(f, cx - p(86), cy + p(64), cx + p(86), cy + p(64), w);
            FillEllipse(f, cx - p(26), cy + p(48), p(50), p(16));
            Blob(f, cx - p(18), cy + p(22), p(36), p(28), w);
            FillTriangle(f, cx - p(2), cy + p(4), cx + p(78), cy - p(42), cx + p(28), cy + p(40));
            Stroke(f, cx + p(18), cy + p(16), cx + p(48), cy - p(18), 3, false);
            Stroke(f, cx + p(16), cy - p(2), cx + p(40), cy + p(18), 3, false);
            Disk(f, cx - p(70), cy + p(30), p(7));
            Disk(f, cx - p(56), cy + p(10), p(6));
            return true;
        case PlayArt::SitThunder:
            Disk(f, cx - p(40), cy - p(34), p(28));
            Disk(f, cx + p(2), cy - p(52), p(40));
            Disk(f, cx + p(44), cy - p(34), p(28));
            FillRect(f, cx - p(40), cy - p(34), p(84), p(28));
            Bolt(f, cx - p(4), cy + p(32), p(96), true, 16, 128);
            Stroke(f, cx - p(54), cy + p(10), cx - p(66), cy + p(42), w);
            Stroke(f, cx + p(52), cy + p(10), cx + p(40), cy + p(42), w);
            return true;
        case PlayArt::SitLoudBoom:
            Disk(f, cx - p(44), cy - p(28), p(30));
            Disk(f, cx - p(2), cy - p(48), p(42));
            Disk(f, cx + p(44), cy - p(28), p(30));
            FillRect(f, cx - p(44), cy - p(28), p(88), p(30));
            Bolt(f, cx - p(2), cy + p(30), p(100), false, 16, 140);
            Bolt(f, cx - p(2), cy + p(30), p(90), true, 16, 130);
            for (int side : {-1, 1}) {
                const int a0 = side < 0 ? 140 : -40;
                const int a1 = side < 0 ? 220 : 40;
                Arc(f, cx + side * p(38), cy + p(24), p(38), p(42), a0, a1, w);
                Arc(f, cx + side * p(52), cy + p(24), p(34), p(48), a0 + 5, a1 - 5,
                    std::max(3, w - 1));
            }
            return true;
        case PlayArt::SitBedMoon:
            Moon(f, cx + p(42), cy - p(46), p(30), true);
            Sparkle(f, cx - p(28), cy - p(56), p(16));
            Sparkle(f, cx + p(4), cy - p(70), p(10));
            RoundRectRing(f, cx - p(84), cy + p(10), 2 * p(84), p(54), p(14), w + 1);
            Blob(f, cx - p(44), cy, p(34), p(20), w);
            ShadeRect(f, cx - p(6), cy + p(18), p(84), p(38), 8);
            return true;
        case PlayArt::TrafficStop:
        case PlayArt::TrafficGo: {
            const bool stop = art == static_cast<uint16_t>(PlayArt::TrafficStop);
            const int lx = cx - p(34);
            RoundRectRing(f, lx - p(38), cy - p(80), 2 * p(38), p(142), p(18), w);
            Stroke(f, lx, cy + p(62), lx, cy + p(84), w);
            Stroke(f, lx - p(24), cy + p(84), lx + p(24), cy + p(84), w);
            if (stop) {
                // Lit TOP red stop lamp: solid disk + crisp white horizontal STOP bar + symmetric rays!
                Disk(f, lx, cy - p(40), p(25));
                FillRoundRect(f, lx - p(14), cy - p(45), p(28), p(10), p(4), false);
                for (int deg : {155, 180, 205, -25, 0, 25})
                    Ray(f, lx, cy - p(40), deg, p(40), p(50), true);
                // Dim bottom lamp (light halftone + thin ring).
                Shade(f, lx, cy + p(22), p(18), p(18), 3);
                Ring(f, lx, cy + p(22), p(20), p(20), std::max(2, w - 2));
                const int px = cx + p(50);
                Disk(f, px, cy - p(38), p(17));
                FillRoundRect(f, px - p(15), cy - p(16), 2 * p(15), p(44), p(8));
                Stroke(f, px - p(8), cy + p(28), px - p(8), cy + p(68), w);
                Stroke(f, px + p(8), cy + p(28), px + p(8), cy + p(68), w);
                Stroke(f, px - p(28), cy + p(76), px + p(28), cy + p(76), w + 1);
            } else {
                // Dim top lamp + lit BOTTOM green go lamp with white forward arrow + walking child!
                Shade(f, lx, cy - p(40), p(18), p(18), 3);
                Ring(f, lx, cy - p(40), p(20), p(20), std::max(2, w - 2));
                Disk(f, lx, cy + p(22), p(25));
                FillTriangle(f, lx + p(12), cy + p(22), lx - p(6), cy + p(11), lx - p(6),
                             cy + p(33), false);
                const int px = cx + p(48);
                Disk(f, px, cy - p(42), p(17));
                FillRoundRect(f, px - p(11), cy - p(20), 2 * p(11), p(40), p(8));
                Stroke(f, px - p(4), cy - p(12), px - p(26), cy + p(12), w);
                Stroke(f, px + p(4), cy - p(12), px + p(26), cy + p(6), w);
                Stroke(f, px - p(4), cy + p(20), px - p(24), cy + p(66), w);
                Stroke(f, px + p(4), cy + p(20), px + p(24), cy + p(66), w);
            }
            return true;
        }
        case PlayArt::StopStand:
            // Child standing safely behind curb + clear open-palm STOP sign on post.
            Disk(f, cx - p(34), cy - p(52), p(19));
            FillRoundRect(f, cx - p(50), cy - p(28), p(32), p(48), p(10));
            Stroke(f, cx - p(41), cy + p(20), cx - p(41), cy + p(66), w);
            Stroke(f, cx - p(27), cy + p(20), cx - p(27), cy + p(66), w);
            Stroke(f, cx - p(68), cy + p(76), cx + p(4), cy + p(76), w + 1);
            Stroke(f, cx + p(40), cy + p(2), cx + p(40), cy + p(76), w + 1);
            Disk(f, cx + p(40), cy - p(36), p(38), false);
            Ring(f, cx + p(40), cy - p(36), p(36), p(36), w);
            DrawPalmIcon(f, cx + p(38), cy - p(30), p(32), /*outlined=*/true);
            return true;
        case PlayArt::WalkCross:
            // Wide bold zebra crosswalk stripes + big child walking safely across!
            for (int k = -2; k <= 2; ++k)
                FillRoundRect(f, cx - p(86) + (k + 2) * p(37), cy + p(48), p(25), p(32), p(4));
            Disk(f, cx, cy - p(62), p(20));
            FillRoundRect(f, cx - p(12), cy - p(38), 2 * p(12), p(42), p(8));
            Stroke(f, cx - p(6), cy - p(28), cx - p(36), cy - p(4), w + 1);
            Stroke(f, cx + p(6), cy - p(28), cx + p(36), cy - p(10), w + 1);
            Stroke(f, cx - p(4), cy + p(4), cx - p(30), cy + p(44), w + 2);
            Stroke(f, cx + p(4), cy + p(4), cx + p(30), cy + p(44), w + 2);
            return true;
        case PlayArt::HotKettle:
            Arc(f, cx + p(4), cy - p(4), p(40), p(34), 190, 350, w + 1);
            Stroke(f, cx - p(34), cy - p(4), cx - p(34), cy + p(16), w);
            Stroke(f, cx + p(42), cy - p(4), cx + p(42), cy + p(16), w);
            FillRoundRect(f, cx - p(54), cy + p(12), 2 * p(56), p(70), p(24));
            Disk(f, cx + p(2), cy + p(4), p(10));
            Stroke(f, cx - p(38), cy + p(28), cx + p(42), cy + p(28), 4, false);
            Stroke(f, cx - p(48), cy + p(44), cx - p(84), cy + p(12), w + 4);
            for (int k = -1; k <= 1; ++k) {
                const int sx = cx + k * p(30);
                Arc(f, sx - p(6), cy - p(52), p(8), p(12), -75, 75, std::max(3, w - 1));
                Arc(f, sx + p(6), cy - p(74), p(8), p(12), 105, 255, std::max(3, w - 1));
            }
            return true;
        case PlayArt::NoTouchHand:
            DrawPalmIcon(f, cx - p(2), cy + p(10), p(74), /*outlined=*/false);
            Ring(f, cx, cy, p(86), p(86), w + 2);
            Stroke(f, cx - p(58), cy - p(58), cx + p(58), cy + p(58), w + 5, false);
            Stroke(f, cx - p(58), cy - p(58), cx + p(58), cy + p(58), w + 2);
            return true;
        case PlayArt::ToyBoxTidy:
            DrawWhereWoodenBoxBack(f, cx, cy + p(32), p(68), p(38), w);
            FillRoundRect(f, cx - p(44), cy + p(2), p(36), p(36), p(7));
            GameBall(f, cx + p(26), cy + p(14), p(24));
            DrawWhereWoodenBoxFront(f, cx, cy + p(32), p(68), p(38), w);
            Stroke(f, cx, cy - p(76), cx, cy - p(24), w + 2);
            FillTriangle(f, cx, cy - p(10), cx - p(20), cy - p(32), cx + p(20), cy - p(32));
            return true;
        default:
            break;
    }
    return false;
}
