// V10 oversized vision-friendly cognitive, math, logic, emotion & daily safety PlayArt icons.
// Included by scene_model.cc inside its anonymous namespace before play_art_draw.inc.
// Every picture fills ~84-92% of the (cx, cy, r) square with bold strokes (w >= 4..6 px)
// and zero pixels outside [cx - r, cx + r] x [cy - r, cy + r].

void GameArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);

void BrainTinyItem(MonoFrame& f, int item, int cx, int cy, int ir) {
    const int sw = std::max(3, ir / 4);
    switch (item & 3) {
        case 0:  // plump big apple with stem & leaf
            Disk(f, cx, cy + 2, ir);
            Stroke(f, cx, cy - ir + 2, cx + 2, cy - ir - std::max(3, ir * 36 / 100), sw);
            FillEllipse(f, cx + std::max(4, ir * 36 / 100), cy - ir - std::max(1, ir / 6),
                        std::max(3, ir / 3), std::max(2, ir / 5));
            break;
        case 1:  // bold five-point star
            FilledStar(f, cx, cy, ir + 3, true);
            break;
        case 2:  // chunky rounded block
            FillRoundRect(f, cx - ir, cy - ir, 2 * ir, 2 * ir, std::max(3, ir / 3));
            break;
        default:  // plump heart
            Heart(f, cx, cy - ir / 3, std::max(5, ir));
            break;
    }
}

void DrawAddSubPlate(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int pct) { return r * pct / 100; };
    const int item = (art >> 6) & 3;
    const bool sub = (art & 0x20) != 0;
    const int delta = (art >> 3) & 3;
    const int base = art & 7;

    if (!sub) {
        // Left wide bowl with big `base` apples/stars + bold '+' + big incoming `delta` items!
        const int px = cx - p(36), py = cy + p(54);
        Arc(f, px, py, p(56), p(18), 10, 170, w + 1);
        Stroke(f, px - p(54), py, px + p(54), py, w);
        if (base <= 2) {
            const int ir = p(22);
            for (int i = 0; i < base; ++i) {
                const int x = px + (2 * i - (base - 1)) * p(24);
                BrainTinyItem(f, item, x, cy + p(18), ir);
            }
        } else {
            // Clean 2-on-bottom + (1 or 2)-on-top pyramid so every item stays huge (p(19..21))!
            const int ir = base == 3 ? p(20) : p(19);
            const int top = base - 2;
            for (int i = 0; i < 2; ++i) {
                BrainTinyItem(f, item, px + (2 * i - 1) * p(23), cy + p(24), ir);
            }
            for (int i = 0; i < top; ++i) {
                const int x = px + (2 * i - (top - 1)) * p(23);
                BrainTinyItem(f, item, x, cy - p(16), ir);
            }
        }
        const int sx = cx + p(28), sy = cy + p(6);
        Stroke(f, sx - p(18), sy, sx + p(18), sy, w + 2);
        Stroke(f, sx, sy - p(18), sx, sy + p(18), w + 2);
        const int r_in = p(21);
        for (int k = 0; k < delta; ++k) {
            const int dy = delta == 1 ? p(6) : (k == 0 ? -p(22) : p(28));
            BrainTinyItem(f, item, cx + p(68), cy + dy, r_in);
        }
        return;
    }

    // Subtraction: wide full-span plate holding `base` items; rightmost `delta` boldly crossed out!
    Stroke(f, cx - p(28), cy - p(66), cx + p(28), cy - p(66), w + 3);
    Arc(f, cx, cy + p(56), p(88), p(18), 10, 170, w + 1);
    Stroke(f, cx - p(84), cy + p(56), cx + p(84), cy + p(56), w);
    const int ir = base <= 3 ? p(21) : base == 4 ? p(19) : p(16);
    const int step = base <= 3 ? p(50) : base == 4 ? p(42) : p(35);
    const int remain = base - delta;
    for (int i = 0; i < base; ++i) {
        const int x = cx + (2 * i - (base - 1)) * step / 2;
        const int y = cy + p(8);
        if (i < remain) {
            BrainTinyItem(f, item, x, y, ir);
        } else {
            Ring(f, x, y, ir, ir, std::max(3, w - 1));
            Cross(f, x, y, ir + p(5), std::max(3, w - 1), true);
        }
    }
}

void DrawCountBasket(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int pct) { return r * pct / 100; };
    const int item = (art >> 3) & 3;
    const int count = art & 7;

    // Large rounded basket + thick arched handle filling 88% of the card.
    Arc(f, cx, cy - p(42), p(46), p(30), 195, 345, w + 1);
    RoundRectRing(f, cx - p(86), cy - p(42), 2 * p(86), p(120), p(20), w + 1);

    const int ir = count <= 3 ? p(21) : p(18);
    if (count <= 3) {
        for (int i = 0; i < count; ++i) {
            const int x = cx + (2 * i - (count - 1)) * p(26);
            BrainTinyItem(f, item, x, cy + p(16), ir);
        }
    } else {
        const int row0 = (count + 1) / 2;
        const int row1 = count - row0;
        for (int i = 0; i < row0; ++i) {
            const int x = cx + (2 * i - (row0 - 1)) * p(25);
            BrainTinyItem(f, item, x, cy - p(6), ir);
        }
        for (int i = 0; i < row1; ++i) {
            const int x = cx + (2 * i - (row1 - 1)) * p(25);
            BrainTinyItem(f, item, x, cy + p(38), ir);
        }
    }
}

void DrawOddOneOutRow(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int pct) { return r * pct / 100; };
    uint16_t items[3] = {};
    uint8_t odd_pos = 0;
    PlayOddRowDecode(art, items, &odd_pos);

    if (r <= 68) {
        // Level-2 menu entry card (r = 62): huge bold trio spanning 88% of card!
        for (int i = 0; i < 3; ++i) {
            const int x = cx + (i - 1) * p(62);
            GameArtIcon(f, items[i], x, cy - p(2), p(33));
        }
        const int ox = cx + (static_cast<int>(odd_pos) - 1) * p(62);
        Stroke(f, ox - p(24), cy + p(48), ox + p(24), cy + p(48), w + 1);
        Sparkle(f, ox, cy - p(54), p(17));
        return;
    }

    QuestionMark(f, cx, cy - p(62), p(16), std::max(4, p(7)));
    for (int i = 0; i < 3; ++i) {
        const int x = cx + (i - 1) * p(68);
        GameArtIcon(f, items[i], x, cy + p(16), p(29));
    }
    for (int s : {-1, 1}) {
        const int dx = cx + s * p(34);
        for (int k = -1; k <= 1; ++k) {
            Disk(f, dx, cy + p(16) + k * p(20), std::max(2, p(3)));
        }
    }
}

void DrawHalfMatchIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int pct) { return r * pct / 100; };
    const int motif = art & 0x1F;
    const bool right_half = (art & 0x20) != 0;
    const int s = right_half ? 1 : -1;
    const int cut = cx - s * p(10);

    switch (motif) {
        case 0:  // Heart half
            Disk(f, cut + s * p(36), cy - p(26), p(36));
            FillTriangle(f, cut, cy - p(42), cut + s * p(72), cy - p(16), cut, cy + p(80));
            break;
        case 1:  // Five-point star half
            FillTriangle(f, cut, cy - p(86), cut + s * p(28), cy - p(24), cut, cy + p(18));
            FillTriangle(f, cut, cy - p(24), cut + s * p(84), cy - p(20), cut + s * p(34), cy + p(22));
            FillTriangle(f, cut, cy + p(18), cut + s * p(34), cy + p(22), cut + s * p(54), cy + p(82));
            break;
        case 2:  // Pine tree half
            FillTriangle(f, cut, cy - p(84), cut + s * p(50), cy - p(28), cut, cy - p(28));
            FillTriangle(f, cut, cy - p(48), cut + s * p(68), cy + p(12), cut, cy + p(12));
            FillTriangle(f, cut, cy - p(8), cut + s * p(84), cy + p(52), cut, cy + p(52));
            if (s > 0) FillRect(f, cut, cy + p(52), p(22), p(32));
            else FillRect(f, cut - p(22), cy + p(52), p(22), p(32));
            break;
        case 3:  // Butterfly wing half (also the HalfMatch menu entry card!)
            FillTriangle(f, cut, cy - p(30), cut + s * p(78), cy - p(64), cut, cy + p(8));
            Disk(f, cut + s * p(52), cy - p(32), p(34));
            Disk(f, cut + s * p(52), cy - p(32), p(12), false);
            Disk(f, cut + s * p(40), cy + p(38), p(27));
            Disk(f, cut + s * p(40), cy + p(38), p(9), false);
            Stroke(f, cut, cy - p(52), cut, cy + p(62), w + 2);
            Stroke(f, cut, cy - p(52), cut + s * p(32), cy - p(84), w);
            Disk(f, cut + s * p(32), cy - p(84), p(8));
            break;
        case 4:  // Watermelon / apple slice half
            FillTriangle(f, cut, cy - p(80), cut + s * p(80), cy, cut, cy + p(80));
            Arc(f, cut, cy, p(80), p(80), s > 0 ? -90 : 90, s > 0 ? 90 : 270, w + 2);
            Disk(f, cut + s * p(28), cy - p(26), p(7), false);
            Disk(f, cut + s * p(44), cy, p(7), false);
            Disk(f, cut + s * p(28), cy + p(26), p(7), false);
            break;
        case 5:  // Flower half
            for (int dy : {-p(38), 0, p(38)}) {
                const int dx = dy == 0 ? p(56) : p(40);
                Disk(f, cut + s * dx, cy - p(14) + dy, p(23));
            }
            Disk(f, cut + s * p(10), cy - p(14), p(14), false);
            Stroke(f, cut, cy + p(28), cut, cy + p(82), w + 1);
            FillEllipse(f, cut + s * p(32), cy + p(58), p(24), p(11));
            break;
        case 6:  // Little house half
            FillTriangle(f, cut, cy - p(82), cut + s * p(80), cy - p(18), cut, cy - p(18));
            if (s > 0) {
                FillRect(f, cut, cy - p(18), p(66), p(94));
                FillRect(f, cut + p(26), cy + p(4), p(26), p(26), false);
                FillRect(f, cut, cy + p(34), p(16), p(42), false);
            } else {
                FillRect(f, cut - p(66), cy - p(18), p(66), p(94));
                FillRect(f, cut - p(52), cy + p(4), p(26), p(26), false);
                FillRect(f, cut - p(16), cy + p(34), p(16), p(42), false);
            }
            break;
        case 7:  // Bell half
            Disk(f, cut + s * p(18), cy - p(38), p(30));
            FillTriangle(f, cut, cy - p(62), cut + s * p(76), cy + p(48), cut, cy + p(48));
            Stroke(f, cut, cy + p(48), cut + s * p(80), cy + p(48), w + 3);
            Disk(f, cut + s * p(10), cy + p(68), p(15));
            break;
        case 8:  // Kite half
            Stroke(f, cut, cy - p(82), cut + s * p(74), cy - p(6), w + 2);
            Stroke(f, cut + s * p(74), cy - p(6), cut, cy + p(62), w + 2);
            Stroke(f, cut, cy - p(6), cut + s * p(72), cy - p(6), w + 1);
            FillTriangle(f, cut, cy - p(82), cut + s * p(68), cy - p(6), cut, cy - p(6), true, 6);
            FillTriangle(f, cut + s * p(16), cy + p(74), cut + s * p(40), cy + p(62),
                         cut + s * p(40), cy + p(86));
            break;
        default:  // 9: Cat badge half
            FillTriangle(f, cut + s * p(12), cy - p(46), cut + s * p(56), cy - p(84),
                         cut + s * p(64), cy - p(26));
            Arc(f, cut, cy + p(6), p(66), p(60), s > 0 ? -90 : 90, s > 0 ? 90 : 270, w + 2);
            Disk(f, cut + s * p(30), cy - p(4), p(10));
            Stroke(f, cut + s * p(46), cy + p(14), cut + s * p(82), cy + p(6), w);
            Stroke(f, cut + s * p(46), cy + p(30), cut + s * p(82), cy + p(38), w);
            break;
    }

    // Crisp dashed symmetry axis along `cut`.
    for (int k = -3; k <= 3; ++k)
        Stroke(f, cut, cy + k * p(24) - p(7), cut, cy + k * p(24) + p(7), std::max(3, w - 1));
    if (!right_half) QuestionMark(f, cut + p(48), cy - p(8), p(20), w + 1);
}

void DrawSeqStripIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int pct) { return r * pct / 100; };
    if (r <= 68) {
        // Level-2 menu entry card (r = 62): bold oversized "● ▲ ● ?" + flow arrow!
        Disk(f, cx - p(68), cy - p(4), p(23));
        FillTriangle(f, cx - p(20), cy - p(28), cx - p(43), cy + p(18), cx + p(3), cy + p(18));
        Disk(f, cx + p(26), cy - p(4), p(23));
        QuestionMark(f, cx + p(70), cy - p(14), p(18), w + 1);
        Stroke(f, cx - p(72), cy + p(46), cx + p(54), cy + p(46), w);
        FillTriangle(f, cx + p(74), cy + p(46), cx + p(50), cy + p(33), cx + p(50), cy + p(59));
        return;
    }

    const uint8_t story = static_cast<uint8_t>((art >> 2) & 0x0F);
    const uint8_t hidden = static_cast<uint8_t>(art & 3);
    const int box_t = std::max(4, p(6));
    for (uint8_t i = 0; i < 3; ++i) {
        const int x = cx + (static_cast<int>(i) - 1) * p(66);
        if (i == hidden) {
            RoundRectRing(f, x - p(27), cy - p(38), 2 * p(27), p(76), p(12), box_t);
            QuestionMark(f, x, cy - p(8), p(16), std::max(4, p(6)));
        } else {
            GameArtIcon(f, PlaySeqStepArt(story, i), x, cy, p(31));
        }
    }
    // Crisp rightward flow arrows between panels.
    for (int a : {-1, 1}) {
        const int ax = cx + a * p(33);
        Stroke(f, ax - p(6), cy, ax + p(2), cy, std::max(4, p(5)));
        FillTriangle(f, ax + p(8), cy, ax, cy - p(8), ax, cy + p(8));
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
    auto p = [r](int pct) { return r * pct / 100; };
    const int pos = art & 7;
    const bool cue = art < 0x3D40;
    const int actor = (art >> 3) & 7;

    int bx = cx, by = cy, bw = p(54), bh = p(33);
    int ax = cx, ay = cy, ar = p(30);
    switch (pos) {
        case 0:  // On top (above box)
            by = cy + p(42);
            ay = by - bh - ar - p(5);
            break;
        case 1:  // Under (below box)
            by = cy - p(38);
            ay = by + bh + ar + p(6);
            break;
        case 2:  // Inside box
            by = cy + p(20);
            bw = p(64);
            bh = p(42);
            ar = p(33);
            ay = by - p(16);
            break;
        case 3:  // Left of box
            bw = p(44);
            bh = p(34);
            ar = p(28);
            bx = cx + p(36);
            by = cy + p(12);
            ax = cx - p(54);
            ay = by + bh - ar;
            break;
        default:  // 4: Right of box
            bw = p(44);
            bh = p(34);
            ar = p(28);
            bx = cx - p(36);
            by = cy + p(12);
            ax = cx + p(54);
            ay = by + bh - ar;
            break;
    }

    DrawWhereWoodenBoxBack(f, bx, by, bw, bh, w);
    if (pos != 2) DrawWhereWoodenBoxFront(f, bx, by, bw, bh, w);

    if (cue) {
        Disk(f, ax, ay, p(22));
        Ring(f, ax, ay, p(31), p(31), std::max(3, w - 1));
        if (pos == 0 || pos == 1) {
            Stroke(f, ax - p(60), ay, ax - p(38), ay, w + 1);
            FillTriangle(f, ax - p(33), ay, ax - p(46), ay - p(11), ax - p(46), ay + p(11));
        } else {
            Stroke(f, ax, ay - p(62), ax, ay - p(38), w + 1);
            FillTriangle(f, ax, ay - p(33), ax - p(12), ay - p(47), ax + p(12), ay - p(47));
        }
    } else {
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
                Arc(f, cx + side * p(30), cy - p(28), p(18), p(11), 200, 340, w);
                Ring(f, cx + side * p(30), cy - p(10), p(19), p(21), w);
                Disk(f, cx + side * p(30), cy - p(10), p(8));
                // Little hands hugging cheeks in surprise/fear.
                Blob(f, cx + side * p(64), cy + p(34), p(19), p(25), w);
            }
            Ring(f, cx, cy + p(28), p(16), p(21), w + 1);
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
            RoundRectRing(f, cx - p(88), cy - p(12), p(76), p(76), p(14), w);
            Disk(f, cx - p(50), cy + p(26), p(13));
            RoundRectRing(f, cx + p(12), cy - p(12), p(76), p(76), p(14), w);
            for (int dx : {-17, 17})
                for (int dy : {-17, 17}) Disk(f, cx + p(50) + p(dx), cy + p(26) + p(dy), p(9));
            Disk(f, cx + p(50), cy + p(26), p(9));
            const int tx = more ? cx + p(50) : cx - p(50);
            Stroke(f, tx, cy - p(78), tx, cy - p(34), w + 2);
            FillTriangle(f, tx, cy - p(20), tx - p(19), cy - p(42), tx + p(19), cy - p(42));
            FilledStar(f, tx + (more ? -p(34) : p(34)), cy - p(60), p(16), true);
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
            Stroke(f, cx, cy - p(6), cx, cy + p(78), w + 2);
            FillEllipse(f, cx - p(28), cy + p(46), p(24), p(11));
            FillEllipse(f, cx + p(28), cy + p(36), p(24), p(11));
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0;
                Disk(f, cx + static_cast<int>(std::lround(p(33) * std::cos(a))),
                     cy - p(26) + static_cast<int>(std::lround(p(33) * std::sin(a))), p(22));
            }
            Disk(f, cx, cy - p(26), p(16), false);
            Ring(f, cx, cy - p(26), p(16), p(16), std::max(3, w - 1));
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
                Disk(f, cx + s * p(46), cy - p(22), p(36));
                Disk(f, cx + s * p(48), cy - p(24), p(12), false);
                Disk(f, cx + s * p(36), cy + p(30), p(26));
                Stroke(f, cx, cy - p(38), cx + s * p(28), cy - p(74), w);
                Disk(f, cx + s * p(28), cy - p(74), p(7));
            }
            FillRoundRect(f, cx - p(10), cy - p(46), 2 * p(10), p(100), p(10));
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
            RoundRectRing(f, cx - p(64), cy - p(14), 2 * p(64), p(96), p(14), w + 1);
            FillRoundRect(f, cx - p(72), cy - p(32), 2 * p(72), p(26), p(10), false);
            RoundRectRing(f, cx - p(72), cy - p(32), 2 * p(72), p(26), p(10), w + 1);
            FillRect(f, cx - p(12), cy - p(32), 2 * p(12), p(114));
            FillRect(f, cx - p(64), cy + p(24), 2 * p(64), p(18));
            Ring(f, cx - p(28), cy - p(54), p(26), p(19), w + 1);
            Ring(f, cx + p(28), cy - p(54), p(26), p(19), w + 1);
            Disk(f, cx, cy - p(38), p(11));
            Sparkle(f, cx + p(74), cy - p(62), p(16));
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
            RoundRectRing(f, lx - p(40), cy - p(80), 2 * p(40), p(142), p(20), w + 1);
            Stroke(f, lx, cy + p(62), lx, cy + p(84), w + 1);
            Stroke(f, lx - p(24), cy + p(84), lx + p(24), cy + p(84), w + 1);
            if (stop) {
                Disk(f, lx, cy - p(40), p(24));
                Ring(f, lx, cy + p(22), p(22), p(22), std::max(3, w - 1));
                for (int deg : {150, 180, 210}) Ray(f, lx, cy - p(40), deg, p(42), p(54), true);
                const int px = cx + p(48);
                Disk(f, px, cy - p(38), p(18));
                FillRoundRect(f, px - p(16), cy - p(16), 2 * p(16), p(46), p(8));
                Stroke(f, px - p(8), cy + p(30), px - p(8), cy + p(68), w + 1);
                Stroke(f, px + p(8), cy + p(30), px + p(8), cy + p(68), w + 1);
                Stroke(f, px - p(30), cy + p(76), px + p(30), cy + p(76), w + 1);
            } else {
                Ring(f, lx, cy - p(40), p(22), p(22), std::max(3, w - 1));
                Disk(f, lx, cy + p(22), p(24));
                const int px = cx + p(46);
                Disk(f, px, cy - p(42), p(18));
                FillRoundRect(f, px - p(12), cy - p(20), 2 * p(12), p(40), p(8));
                Stroke(f, px - p(4), cy - p(12), px - p(28), cy + p(12), w);
                Stroke(f, px + p(4), cy - p(12), px + p(26), cy + p(6), w);
                Stroke(f, px - p(4), cy + p(20), px - p(26), cy + p(66), w + 1);
                Stroke(f, px + p(4), cy + p(20), px + p(24), cy + p(66), w + 1);
            }
            return true;
        }
        case PlayArt::StopStand:
            // Large child standing safely behind curb line + big stop-hand sign!
            Disk(f, cx - p(30), cy - p(54), p(20));
            FillRoundRect(f, cx - p(48), cy - p(30), p(36), p(50), p(10));
            Stroke(f, cx - p(39), cy + p(20), cx - p(39), cy + p(68), w + 1);
            Stroke(f, cx - p(21), cy + p(20), cx - p(21), cy + p(68), w + 1);
            Stroke(f, cx - p(66), cy + p(78), cx + p(6), cy + p(78), w + 2);
            Stroke(f, cx + p(42), cy - p(2), cx + p(42), cy + p(78), w + 2);
            Ring(f, cx + p(42), cy - p(38), p(34), p(34), w + 1);
            DrawPalmIcon(f, cx + p(40), cy - p(30), p(36), /*outlined=*/false);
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
