// V10 cognitive, math, logic, emotion & daily safety PlayArt icons.
// Included by scene_model.cc inside its anonymous namespace before play_art_draw.inc.
// Every picture fits strictly inside the (cx, cy, r) square: no text, no bitmaps,
// and zero pixels outside [cx - r, cx + r] x [cy - r, cy + r] (so status corners
// and card borders stay untouched).

void GameArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);

void BrainTinyItem(MonoFrame& f, int item, int cx, int cy, int ir) {
    switch (item & 3) {
        case 0:  // mini apple
            Disk(f, cx, cy + 2, ir);
            Stroke(f, cx, cy - ir + 1, cx + 2, cy - ir - std::max(2, ir / 3), 2);
            break;
        case 1:  // mini star
            FilledStar(f, cx, cy, ir + 2, true);
            break;
        case 2:  // mini block
            FillRoundRect(f, cx - ir, cy - ir, 2 * ir, 2 * ir, std::max(2, ir / 3));
            break;
        default:  // mini heart
            Heart(f, cx, cy - ir / 3, std::max(4, ir * 9 / 10));
            break;
    }
}

void DrawAddSubPlate(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 10);
    auto p = [r](int pct) { return r * pct / 100; };
    const int item = (art >> 6) & 3;
    const bool sub = (art & 0x20) != 0;
    const int delta = (art >> 3) & 3;
    const int base = art & 7;

    if (!sub) {
        // Left plate with `base` items + bold '+' + `delta` incoming items on the right.
        const int px = cx - p(34), py = cy + p(42);
        Arc(f, px, py, p(50), p(15), 10, 170, w);
        Stroke(f, px - p(48), py, px + p(48), py, std::max(2, w - 1));
        const int ir = p(15);
        const int bottom = std::min(base, 3), top = base - bottom;
        for (int i = 0; i < bottom; ++i) {
            const int x = px + (2 * i - (bottom - 1)) * p(16);
            BrainTinyItem(f, item, x, cy + p(16), ir);
        }
        for (int i = 0; i < top; ++i) {
            const int x = px + (2 * i - (top - 1)) * p(17);
            BrainTinyItem(f, item, x, cy - p(16), ir);
        }
        const int sx = cx + p(24), sy = cy + p(4);
        Stroke(f, sx - p(15), sy, sx + p(15), sy, w + 1);
        Stroke(f, sx, sy - p(15), sx, sy + p(15), w + 1);
        for (int k = 0; k < delta; ++k) {
            const int dy = delta == 1 ? p(4) : (k == 0 ? -p(18) : p(24));
            BrainTinyItem(f, item, cx + p(62), cy + dy, ir);
        }
        return;
    }

    // Subtraction: wide plate holding `base` items; rightmost `delta` are crossed out.
    Stroke(f, cx - p(22), cy - p(64), cx + p(22), cy - p(64), w + 2);
    Arc(f, cx, cy + p(48), p(80), p(16), 10, 170, w);
    Stroke(f, cx - p(76), cy + p(48), cx + p(76), cy + p(48), std::max(2, w - 1));
    const int ir = base >= 5 ? p(12) : p(15);
    const int step = base >= 5 ? p(31) : p(36);
    const int remain = base - delta;
    for (int i = 0; i < base; ++i) {
        const int x = cx + (2 * i - (base - 1)) * step / 2;
        const int y = cy + p(8);
        if (i < remain) {
            BrainTinyItem(f, item, x, y, ir);
        } else {
            Ring(f, x, y, ir, ir, std::max(2, w - 1));
            Cross(f, x, y, ir + p(4), std::max(2, w - 1), true);
        }
    }
}

void DrawCountBasket(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    const int item = (art >> 3) & 3;
    const int count = art & 7;

    // Basket handle + rounded body.
    Arc(f, cx, cy - p(46), p(38), p(24), 195, 345, w);
    RoundRectRing(f, cx - p(76), cy - p(46), 2 * p(76), p(110), p(18), w + 1);

    const int ir = count >= 5 ? p(14) : p(17);
    if (count <= 3) {
        for (int i = 0; i < count; ++i) {
            const int x = cx + (2 * i - (count - 1)) * p(24);
            BrainTinyItem(f, item, x, cy + p(8), ir);
        }
    } else {
        const int row0 = (count + 1) / 2;
        const int row1 = count - row0;
        for (int i = 0; i < row0; ++i) {
            const int x = cx + (2 * i - (row0 - 1)) * p(22);
            BrainTinyItem(f, item, x, cy - p(14), ir);
        }
        for (int i = 0; i < row1; ++i) {
            const int x = cx + (2 * i - (row1 - 1)) * p(22);
            BrainTinyItem(f, item, x, cy + p(28), ir);
        }
    }
}

void DrawOddOneOutRow(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    uint16_t items[3] = {};
    uint8_t odd_pos = 0;
    PlayOddRowDecode(art, items, &odd_pos);

    if (r <= 68) {
        // Level-2 menu entry card (r = 58): bold oversized trio without tiny divider clutter!
        for (int i = 0; i < 3; ++i) {
            const int x = cx + (i - 1) * p(60);
            GameArtIcon(f, items[i], x, cy - p(4), p(30));
        }
        const int ox = cx + (static_cast<int>(odd_pos) - 1) * p(60);
        Stroke(f, ox - p(20), cy + p(42), ox + p(20), cy + p(42), w);
        Sparkle(f, ox, cy - p(50), p(14));
        return;
    }

    QuestionMark(f, cx, cy - p(60), p(12), w);
    for (int i = 0; i < 3; ++i) {
        const int x = cx + (i - 1) * p(60);
        GameArtIcon(f, items[i], x, cy + p(14), p(29));
    }
    Stroke(f, cx - p(30), cy - p(18), cx - p(30), cy + p(48), 2);
    Stroke(f, cx + p(30), cy - p(18), cx + p(30), cy + p(48), 2);
}

void DrawHalfMatchIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 10);
    auto p = [r](int pct) { return r * pct / 100; };
    const int motif = art & 0x1F;
    const bool right_half = (art & 0x20) != 0;
    const int s = right_half ? 1 : -1;
    const int cut = cx - s * p(12);

    switch (motif) {
        case 0:  // Heart half
            Disk(f, cut + s * p(30), cy - p(22), p(30));
            FillTriangle(f, cut, cy - p(36), cut + s * p(60), cy - p(14), cut, cy + p(68));
            break;
        case 1:  // Five-point star half
            FillTriangle(f, cut, cy - p(78), cut + s * p(24), cy - p(22), cut, cy + p(14));
            FillTriangle(f, cut, cy - p(22), cut + s * p(76), cy - p(18), cut + s * p(30), cy + p(18));
            FillTriangle(f, cut, cy + p(14), cut + s * p(30), cy + p(18), cut + s * p(48), cy + p(74));
            break;
        case 2:  // Pine tree half
            FillTriangle(f, cut, cy - p(76), cut + s * p(44), cy - p(26), cut, cy - p(26));
            FillTriangle(f, cut, cy - p(44), cut + s * p(60), cy + p(10), cut, cy + p(10));
            FillTriangle(f, cut, cy - p(8), cut + s * p(76), cy + p(46), cut, cy + p(46));
            if (s > 0) FillRect(f, cut, cy + p(46), p(18), p(28));
            else FillRect(f, cut - p(18), cy + p(46), p(18), p(28));
            break;
        case 3:  // Butterfly wing half (also the HalfMatch menu entry card!)
            FillTriangle(f, cut, cy - p(26), cut + s * p(68), cy - p(56), cut, cy + p(6));
            Disk(f, cut + s * p(46), cy - p(28), p(28));
            Disk(f, cut + s * p(46), cy - p(28), p(10), false);
            Disk(f, cut + s * p(34), cy + p(32), p(22));
            Disk(f, cut + s * p(34), cy + p(32), p(7), false);
            Stroke(f, cut, cy - p(44), cut, cy + p(52), w + 1);
            Stroke(f, cut, cy - p(46), cut + s * p(26), cy - p(76), w);
            Disk(f, cut + s * p(26), cy - p(76), p(6));
            break;
        case 4:  // Watermelon / apple slice half
            FillTriangle(f, cut, cy - p(68), cut + s * p(70), cy, cut, cy + p(68));
            Arc(f, cut, cy, p(70), p(70), s > 0 ? -90 : 90, s > 0 ? 90 : 270, w + 2);
            Disk(f, cut + s * p(24), cy - p(22), p(5), false);
            Disk(f, cut + s * p(38), cy, p(5), false);
            Disk(f, cut + s * p(24), cy + p(22), p(5), false);
            break;
        case 5:  // Flower half
            for (int dy : {-p(34), 0, p(34)}) {
                const int dx = dy == 0 ? p(48) : p(34);
                Disk(f, cut + s * dx, cy - p(12) + dy, p(19));
            }
            Disk(f, cut + s * p(8), cy - p(12), p(12), false);
            Stroke(f, cut, cy + p(24), cut, cy + p(74), w + 1);
            FillEllipse(f, cut + s * p(26), cy + p(54), p(20), p(9));
            break;
        case 6:  // Little house half
            FillTriangle(f, cut, cy - p(74), cut + s * p(72), cy - p(18), cut, cy - p(18));
            if (s > 0) {
                FillRect(f, cut, cy - p(18), p(58), p(84));
                FillRect(f, cut + p(22), cy + p(2), p(22), p(22), false);
                FillRect(f, cut, cy + p(28), p(14), p(38), false);
            } else {
                FillRect(f, cut - p(58), cy - p(18), p(58), p(84));
                FillRect(f, cut - p(44), cy + p(2), p(22), p(22), false);
                FillRect(f, cut - p(14), cy + p(28), p(14), p(38), false);
            }
            break;
        case 7:  // Bell half
            Disk(f, cut + s * p(16), cy - p(34), p(26));
            FillTriangle(f, cut, cy - p(54), cut + s * p(66), cy + p(42), cut, cy + p(42));
            Stroke(f, cut, cy + p(42), cut + s * p(70), cy + p(42), w + 2);
            Disk(f, cut + s * p(8), cy + p(60), p(12));
            break;
        case 8:  // Kite half
            Stroke(f, cut, cy - p(74), cut + s * p(64), cy - p(6), w + 1);
            Stroke(f, cut + s * p(64), cy - p(6), cut, cy + p(56), w + 1);
            Stroke(f, cut, cy - p(6), cut + s * p(62), cy - p(6), w);
            FillTriangle(f, cut, cy - p(74), cut + s * p(58), cy - p(6), cut, cy - p(6), true, 6);
            FillTriangle(f, cut + s * p(14), cy + p(68), cut + s * p(34), cy + p(58),
                         cut + s * p(34), cy + p(78));
            break;
        default:  // 9: Cat badge half
            FillTriangle(f, cut + s * p(10), cy - p(42), cut + s * p(48), cy - p(76),
                         cut + s * p(56), cy - p(24));
            Arc(f, cut, cy + p(4), p(58), p(52), s > 0 ? -90 : 90, s > 0 ? 90 : 270, w + 1);
            Disk(f, cut + s * p(26), cy - p(4), p(8));
            Stroke(f, cut + s * p(42), cy + p(12), cut + s * p(74), cy + p(6), std::max(2, w - 1));
            Stroke(f, cut + s * p(42), cy + p(26), cut + s * p(74), cy + p(32), std::max(2, w - 1));
            break;
    }

    // Crisp dashed symmetry axis along `cut`.
    for (int k = -3; k <= 3; ++k)
        Stroke(f, cut, cy + k * p(22) - p(6), cut, cy + k * p(22) + p(6), std::max(2, w - 2));
    if (!right_half) QuestionMark(f, cut + p(44), cy - p(6), p(16), w);
}

void DrawSeqStripIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    if (r <= 68) {
        // Level-2 menu entry card (r = 58): bold, high-contrast "● ▲ ● ?" blocks
        // instead of a tiny 3-panel ant-line!
        Disk(f, cx - p(68), cy + p(6), p(18));
        FillTriangle(f, cx - p(22), cy - p(14), cx - p(41), cy + p(24), cx - p(3), cy + p(24));
        Disk(f, cx + p(22), cy + p(6), p(18));
        QuestionMark(f, cx + p(68), cy - p(4), p(14), w);
        return;
    }

    const uint8_t story = static_cast<uint8_t>((art >> 2) & 0x0F);
    const uint8_t hidden = static_cast<uint8_t>(art & 3);
    for (uint8_t i = 0; i < 3; ++i) {
        const int x = cx + (static_cast<int>(i) - 1) * p(62);
        if (i == hidden) {
            RoundRectRing(f, x - p(24), cy - p(30), 2 * p(24), p(60), p(10), w);
            QuestionMark(f, x, cy - p(6), p(13), w);
        } else {
            GameArtIcon(f, PlaySeqStepArt(story, i), x, cy, p(28));
        }
    }
    // Rightward flow arrows between panels.
    for (int a : {-1, 1}) {
        const int ax = cx + a * p(31);
        Stroke(f, ax - p(6), cy, ax + p(3), cy, std::max(2, w - 1));
        FillTriangle(f, ax + p(8), cy, ax + p(1), cy - p(7), ax + p(1), cy + p(7));
    }
}

void DrawWhereActor(MonoFrame& f, int actor, int cx, int cy, int ar) {
    const int w = std::max(2, ar / 6);
    switch (actor % 5) {
        case 0:  // Ball
            GameBall(f, cx, cy, ar);
            break;
        case 1:  // Little cat head
            FillTriangle(f, cx - ar, cy - 2, cx - ar * 6 / 10, cy - ar - 6, cx - 2, cy - ar / 2);
            FillTriangle(f, cx + ar, cy - 2, cx + ar * 6 / 10, cy - ar - 6, cx + 2, cy - ar / 2);
            Blob(f, cx, cy + 2, ar, ar * 9 / 10, w + 1);
            Disk(f, cx - ar * 4 / 10, cy, std::max(2, ar / 5));
            Disk(f, cx + ar * 4 / 10, cy, std::max(2, ar / 5));
            break;
        case 2:  // Star
            FilledStar(f, cx, cy, ar + 2, true);
            break;
        case 3:  // Apple
            Disk(f, cx, cy + 3, ar);
            Stroke(f, cx, cy - ar + 2, cx + 3, cy - ar - 5, w);
            FillEllipse(f, cx + ar / 2, cy - ar - 2, std::max(4, ar / 3), std::max(2, ar / 6));
            break;
        default:  // Little bird / duckling
            Blob(f, cx - 3, cy + 4, ar * 9 / 10, ar * 7 / 10, w + 1);
            Blob(f, cx + ar / 2, cy - ar / 2, ar * 6 / 10, ar * 6 / 10, w + 1);
            FillTriangle(f, cx + ar, cy - ar / 2 - 3, cx + ar + 7, cy - ar / 2 + 1,
                         cx + ar, cy - ar / 2 + 5);
            Disk(f, cx + ar * 6 / 10, cy - ar * 6 / 10, std::max(2, ar / 6));
            break;
    }
}

// Unified open wooden crate used identically across ALL WhereIsIt question cues
// and ALL 3 answer option cards (inside / on top / under / left / right).
void DrawWhereWoodenBoxBack(MonoFrame& f, int bx, int by, int bw, int bh, int w) {
    ShadeRect(f, bx - bw + w, by - bh + 2, 2 * (bw - w), 2 * bh - w, 3);
    Stroke(f, bx - bw - 8, by - bh + 5, bx - bw, by - bh, std::max(2, w - 1));
    Stroke(f, bx + bw + 8, by - bh + 5, bx + bw, by - bh, std::max(2, w - 1));
}

void DrawWhereWoodenBoxFront(MonoFrame& f, int bx, int by, int bw, int bh, int w) {
    FillRect(f, bx - bw + w, by + 2, 2 * (bw - w), bh - 2, false);
    Stroke(f, bx - bw, by - bh, bx - bw, by + bh, w + 1);
    Stroke(f, bx + bw, by - bh, bx + bw, by + bh, w + 1);
    Stroke(f, bx - bw, by + bh, bx + bw, by + bh, w + 1);
    Stroke(f, bx - bw + 3, by + 2, bx + bw - 3, by + 2, std::max(2, w - 1));
    Stroke(f, bx - bw / 3, by + bh / 2, bx + bw / 3, by + bh / 2, std::max(2, w - 1));
}

void DrawWhereArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    const int pos = art & 7;
    const bool cue = art < 0x3D40;
    const int actor = (art >> 3) & 7;

    int bx = cx, by = cy, bw = p(38), bh = p(26);
    int ax = cx, ay = cy, ar = p(21);
    switch (pos) {
        case 0:  // On top (above box)
            by = cy + p(30);
            ay = by - bh - ar - p(5);
            break;
        case 1:  // Under (below box)
            by = cy - p(26);
            ay = by + bh + ar + p(6);
            break;
        case 2:  // Inside box
            by = cy + p(14);
            bw = p(44);
            bh = p(30);
            ay = by - p(10);
            break;
        case 3:  // Left of box
            bx = cx + p(28);
            by = cy + p(8);
            ax = bx - bw - ar - p(11);
            ay = by + bh - ar;
            break;
        default:  // 4: Right of box
            bx = cx - p(28);
            by = cy + p(8);
            ax = bx + bw + ar + p(11);
            ay = by + bh - ar;
            break;
    }

    DrawWhereWoodenBoxBack(f, bx, by, bw, bh, w);
    if (pos != 2) DrawWhereWoodenBoxFront(f, bx, by, bw, bh, w);

    if (cue) {
        Disk(f, ax, ay, p(16));
        Ring(f, ax, ay, p(22), p(22), 2);
        if (pos == 0 || pos == 1) {
            Stroke(f, ax - p(46), ay, ax - p(28), ay, w);
            FillTriangle(f, ax - p(24), ay, ax - p(34), ay - p(8), ax - p(34), ay + p(8));
        } else {
            Stroke(f, ax, ay - p(52), ax, ay - p(28), w);
            FillTriangle(f, ax, ay - p(24), ax - p(9), ay - p(35), ax + p(9), ay - p(35));
        }
    } else {
        DrawWhereActor(f, actor, ax, ay, ar);
    }

    if (pos == 2) DrawWhereWoodenBoxFront(f, bx, by, bw, bh, w);
}

void DrawPalmIcon(MonoFrame& f, int cx, int cy, int r, bool outlined = false) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    if (outlined) {
        for (int k = 0; k < 4; ++k) {
            const int fx = cx - p(28) + k * p(16);
            const int top = cy - p(54) + (k == 1 || k == 2 ? 0 : p(9));
            FillRoundRect(f, fx - w, top - w, p(13) + 2 * w, cy - top + p(8) + 2 * w, p(7) + w);
        }
        Blob(f, cx + p(36), cy + p(10), p(16), p(11), w);
        FillRoundRect(f, cx - p(32) - w, cy - p(8) - w, 2 * p(32) + 2 * w, p(54) + 2 * w,
                      p(16) + w);
        for (int k = 0; k < 4; ++k) {
            const int fx = cx - p(28) + k * p(16);
            const int top = cy - p(54) + (k == 1 || k == 2 ? 0 : p(9));
            FillRoundRect(f, fx, top, p(13), cy - top + p(12), p(6), false);
        }
        FillRoundRect(f, cx - p(32), cy - p(8), 2 * p(32), p(54), p(15), false);
        FillEllipse(f, cx + p(34), cy + p(10), p(13), p(8), false);
        return;
    }
    FillRoundRect(f, cx - p(32), cy - p(6), 2 * p(32), p(52), p(14));
    for (int k = 0; k < 4; ++k) {
        const int fx = cx - p(30) + k * p(16);
        const int top = cy - p(52) + (k == 1 || k == 2 ? 0 : p(8));
        FillRoundRect(f, fx, top, p(12), cy - top + p(4), p(6));
    }
    FillEllipse(f, cx + p(38), cy + p(12), p(14), p(10));
}

void DrawEmotionFace(MonoFrame& f, PlayArt art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    for (int side : {-1, 1})
        Blob(f, cx + side * p(72), cy + p(6), p(11), p(15), std::max(2, w - 1));
    Blob(f, cx, cy + p(4), p(70), p(68), w + 1);
    Shade(f, cx - p(42), cy + p(16), p(14), p(9), 5);
    Shade(f, cx + p(42), cy + p(16), p(14), p(9), 5);
    switch (art) {
        case PlayArt::FaceHappy:
            for (int side : {-1, 1})
                Arc(f, cx + side * p(26), cy - p(6), p(16), p(14), 195, 345, w + 1);
            FillEllipse(f, cx, cy + p(24), p(28), p(22));
            FillRect(f, cx - p(30), cy + p(2), 2 * p(30), p(20), false);
            FillEllipse(f, cx, cy + p(36), p(14), p(7), false);
            Stroke(f, cx - p(28), cy + p(22), cx + p(28), cy + p(22), w);
            Heart(f, cx + p(70), cy - p(56), p(15));
            break;
        case PlayArt::FaceSad:
            for (int side : {-1, 1}) {
                Stroke(f, cx + side * p(14), cy - p(30), cx + side * p(38), cy - p(18), w);
                Disk(f, cx + side * p(26), cy - p(6), p(9));
                Disk(f, cx + side * p(24), cy - p(9), p(3), false);
            }
            Arc(f, cx, cy + p(42), p(26), p(16), 200, 340, w + 1);
            // Expressive teardrop on cheek.
            FillTriangle(f, cx + p(42), cy + p(4), cx + p(33), cy + p(24), cx + p(51), cy + p(24));
            Disk(f, cx + p(42), cy + p(26), p(9));
            break;
        case PlayArt::FaceScared:
            for (int side : {-1, 1}) {
                Arc(f, cx + side * p(26), cy - p(24), p(16), p(10), 200, 340, std::max(2, w - 1));
                Ring(f, cx + side * p(26), cy - p(10), p(16), p(18), w);
                Disk(f, cx + side * p(26), cy - p(10), p(6));
                // Little hands hugging cheeks in surprise/fear.
                Blob(f, cx + side * p(56), cy + p(30), p(17), p(22), w);
            }
            Ring(f, cx, cy + p(26), p(14), p(18), w + 1);
            break;
        default:  // FaceSleepy
            for (int side : {-1, 1}) {
                Arc(f, cx + side * p(26), cy - p(8), p(16), p(11), 18, 162, w + 1);
                Stroke(f, cx + side * p(40), cy - p(2), cx + side * p(46), cy + p(5), 2);
            }
            Ring(f, cx, cy + p(26), p(10), p(12), w);
            LetterZ(f, cx + p(58), cy - p(70), p(22), w);
            LetterZ(f, cx + p(76), cy - p(42), p(14), std::max(2, w - 1));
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

    const int w = std::max(3, r / 10);
    auto p = [r](int pct) { return r * pct / 100; };

    // Upgraded everyday gear & weather icons shared by DailySafety, Weather & Classify
    // (eliminates the ambiguous black T-hammer scarf, top-hat & stiff fork-hand!).
    switch (static_cast<PlayArt>(art)) {
        case PlayArt::Hat: {
            // Cute wide-brim child sun/safety hat with ribbon bow & chin strap!
            FillEllipse(f, cx, cy + p(18), p(86), p(20));
            FillEllipse(f, cx, cy + p(18), p(76), p(12), false);
            FillEllipse(f, cx, cy - p(6), p(54), p(44));
            FillRect(f, cx - p(56), cy + p(8), 2 * p(56), p(34), false);
            Arc(f, cx, cy + p(14), p(84), p(18), 0, 180, w + 2);
            Arc(f, cx, cy + p(14), p(84), p(18), 180, 360, w);
            Stroke(f, cx - p(48), cy + p(2), cx + p(48), cy + p(2), std::max(3, w), false);
            FillTriangle(f, cx + p(28), cy + p(2), cx + p(12), cy - p(9), cx + p(12), cy + p(13));
            FillTriangle(f, cx + p(28), cy + p(2), cx + p(44), cy - p(9), cx + p(44), cy + p(13));
            Arc(f, cx, cy + p(26), p(36), p(34), 20, 160, std::max(2, w - 1));
            return true;
        }
        case PlayArt::Scarf: {
            // Soft cosy winter scarf with neck loop, two striped hanging ends & tassels!
            FillRoundRect(f, cx - p(40), cy - p(10), p(32), p(62), p(8));
            FillRoundRect(f, cx + p(8), cy - p(10), p(34), p(74), p(8));
            Stroke(f, cx - p(36), cy + p(24), cx - p(12), cy + p(24), std::max(2, w - 1), false);
            Stroke(f, cx + p(12), cy + p(24), cx + p(38), cy + p(24), std::max(2, w - 1), false);
            Stroke(f, cx + p(12), cy + p(42), cx + p(38), cy + p(42), std::max(2, w - 1), false);
            for (int dx : {-p(34), -p(24), -p(14)})
                Stroke(f, cx + dx, cy + p(52), cx + dx, cy + p(66), 2);
            for (int dx : {p(14), p(25), p(36)})
                Stroke(f, cx + dx, cy + p(64), cx + dx, cy + p(78), 2);
            FillRoundRect(f, cx - p(68), cy - p(46), 2 * p(68), p(44), p(20), false);
            FillRoundRect(f, cx - p(64), cy - p(42), 2 * p(64), p(38), p(18));
            FillEllipse(f, cx, cy - p(36), p(38), p(10), false);
            for (int k = -2; k <= 2; ++k)
                Stroke(f, cx + k * p(22), cy - p(24), cx + k * p(22) + p(6), cy - p(8),
                       std::max(2, w - 1), false);
            return true;
        }
        case PlayArt::Umbrella: {
            // Scalloped sun/rain umbrella with continuous shaft & curved J-hook handle!
            FillEllipse(f, cx, cy - p(8), p(80), p(58));
            FillRect(f, cx - p(84), cy - p(8), 2 * p(84), p(66), false);
            for (int k : {-1, 0, 1}) Disk(f, cx + k * p(50), cy + p(2), p(24), false);
            Arc(f, cx, cy - p(8), p(34), p(56), 185, 355, 2, false);
            Stroke(f, cx, cy - p(76), cx, cy + p(60), w + 1);
            Disk(f, cx, cy - p(74), p(6));
            Arc(f, cx - p(16), cy + p(60), p(16), p(15), 0, 180, w + 1);
            return true;
        }
        case PlayArt::Gloves: {
            // Plump warm mitten with ribbed cuff & snowflake sparkle!
            FillRoundRect(f, cx - p(42), cy - p(58), p(76), p(92), p(36));
            FillEllipse(f, cx + p(40), cy - p(2), p(24), p(16));
            Stroke(f, cx + p(22), cy + p(10), cx + p(46), cy - p(8), p(22));
            Blob(f, cx - p(4), cy + p(46), p(48), p(16), w);
            for (int dx : {-p(24), 0, p(24)})
                Stroke(f, cx - p(4) + dx, cy + p(36), cx - p(4) + dx, cy + p(54), 2);
            Sparkle(f, cx - p(6), cy - p(16), p(16), false);
            return true;
        }
        case PlayArt::Snow: {
            // Crisp six-branch crystal snowflake with chevron tips!
            for (int deg : {0, 60, 120}) {
                Ray(f, cx, cy, deg, 0, p(80), true);
                Ray(f, cx, cy, deg + 180, 0, p(80), true);
            }
            for (int deg = 0; deg < 360; deg += 60) {
                const double a = deg * kPi / 180.0;
                const int bx = cx + static_cast<int>(std::lround(p(48) * std::cos(a)));
                const int by = cy + static_cast<int>(std::lround(p(48) * std::sin(a)));
                for (int branch : {-35, 35}) {
                    const double ba = (deg + branch) * kPi / 180.0;
                    Stroke(f, bx, by,
                           bx + static_cast<int>(std::lround(p(22) * std::cos(ba))),
                           by + static_cast<int>(std::lround(p(22) * std::sin(ba))),
                           std::max(2, w - 1));
                }
            }
            Disk(f, cx, cy, p(10));
            Disk(f, cx, cy, p(4), false);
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
            RoundRectRing(f, cx - p(82), cy - p(16), p(66), p(66), p(12), std::max(2, w - 1));
            Disk(f, cx - p(49), cy + p(17), p(9));
            RoundRectRing(f, cx + p(16), cy - p(16), p(66), p(66), p(12), std::max(2, w - 1));
            for (int dx : {-14, 14})
                for (int dy : {-14, 14}) Disk(f, cx + p(49) + p(dx), cy + p(17) + p(dy), p(7));
            Disk(f, cx + p(49), cy + p(17), p(7));
            const int tx = more ? cx + p(49) : cx - p(49);
            Stroke(f, tx, cy - p(72), tx, cy - p(34), w + 1);
            FillTriangle(f, tx, cy - p(22), tx - p(16), cy - p(40), tx + p(16), cy - p(40));
            FilledStar(f, tx + (more ? -p(30) : p(30)), cy - p(58), p(13), true);
            return true;
        }
        case PlayArt::Banana:
            Arc(f, cx - p(18), cy - p(14), p(66), p(62), -10, 125, p(22));
            Stroke(f, cx + p(46), cy - p(28), cx + p(54), cy - p(44), w + 1);
            return true;
        case PlayArt::Grapes:
            for (int i = -1; i <= 1; ++i) Disk(f, cx + i * p(24), cy - p(14), p(15));
            for (int i = 0; i < 2; ++i) Disk(f, cx + (2 * i - 1) * p(13), cy + p(14), p(15));
            Disk(f, cx, cy + p(42), p(15));
            Stroke(f, cx, cy - p(30), cx + p(6), cy - p(66), w);
            FillEllipse(f, cx - p(20), cy - p(54), p(18), p(9));
            return true;
        case PlayArt::Car:
            FillRoundRect(f, cx - p(78), cy - p(4), 2 * p(78), p(40), p(14));
            FillRoundRect(f, cx - p(46), cy - p(42), 2 * p(46), p(44), p(14));
            FillRoundRect(f, cx - p(34), cy - p(32), p(30), p(24), p(5), false);
            FillRoundRect(f, cx + p(4), cy - p(32), p(30), p(24), p(5), false);
            for (int s : {-1, 1}) {
                Disk(f, cx + s * p(46), cy + p(38), p(20), false);
                Disk(f, cx + s * p(46), cy + p(38), p(17));
                Disk(f, cx + s * p(46), cy + p(38), p(6), false);
            }
            return true;
        case PlayArt::Bus:
            FillRoundRect(f, cx - p(80), cy - p(44), 2 * p(80), p(78), p(14));
            for (int i = -1; i <= 1; ++i)
                FillRoundRect(f, cx + i * p(44) - p(16), cy - p(30), p(32), p(26), p(5), false);
            for (int s : {-1, 1}) {
                Disk(f, cx + s * p(48), cy + p(38), p(19), false);
                Disk(f, cx + s * p(48), cy + p(38), p(16));
                Disk(f, cx + s * p(48), cy + p(38), p(6), false);
            }
            return true;
        case PlayArt::Boat:
            FillTriangle(f, cx - p(78), cy + p(24), cx + p(78), cy + p(24), cx + p(48), cy + p(62));
            FillTriangle(f, cx - p(78), cy + p(24), cx + p(48), cy + p(62), cx - p(48), cy + p(62));
            Stroke(f, cx - p(4), cy - p(68), cx - p(4), cy + p(24), w);
            FillTriangle(f, cx, cy - p(66), cx + p(58), cy + p(12), cx, cy + p(12));
            FillTriangle(f, cx - p(10), cy - p(50), cx - p(52), cy + p(12), cx - p(10), cy + p(12), true, 8);
            return true;
        case PlayArt::Plane:
            FillEllipse(f, cx, cy, p(76), p(20));
            FillTriangle(f, cx - p(10), cy - p(14), cx + p(22), cy - p(14), cx - p(18), cy - p(68));
            FillTriangle(f, cx - p(10), cy + p(14), cx + p(22), cy + p(14), cx - p(18), cy + p(68));
            FillTriangle(f, cx - p(72), cy - p(6), cx - p(48), cy - p(6), cx - p(76), cy - p(42));
            Disk(f, cx + p(42), cy - p(3), p(6), false);
            return true;
        case PlayArt::Seed:
            Stroke(f, cx - p(74), cy + p(32), cx + p(74), cy + p(32), w + 1);
            FillEllipse(f, cx, cy + p(14), p(30), p(22));
            Disk(f, cx - p(8), cy + p(8), p(6), false);
            Stroke(f, cx, cy + p(34), cx + p(8), cy + p(58), w);
            return true;
        case PlayArt::Sprout:
            Stroke(f, cx - p(74), cy + p(46), cx + p(74), cy + p(46), w + 1);
            Stroke(f, cx, cy + p(46), cx, cy - p(22), w + 2);
            FillEllipse(f, cx - p(28), cy - p(26), p(26), p(14));
            FillEllipse(f, cx + p(28), cy - p(26), p(26), p(14));
            return true;
        case PlayArt::Flower:
            Stroke(f, cx, cy - p(6), cx, cy + p(70), w + 1);
            FillEllipse(f, cx - p(24), cy + p(42), p(20), p(9));
            FillEllipse(f, cx + p(24), cy + p(34), p(20), p(9));
            for (int k = 0; k < 5; ++k) {
                const double a = (-90 + 72 * k) * kPi / 180.0;
                Disk(f, cx + static_cast<int>(std::lround(p(28) * std::cos(a))),
                     cy - p(24) + static_cast<int>(std::lround(p(28) * std::sin(a))), p(18));
            }
            Disk(f, cx, cy - p(24), p(13), false);
            Ring(f, cx, cy - p(24), p(13), p(13), 3);
            return true;
        case PlayArt::EggWhole:
            Blob(f, cx, cy + p(4), p(50), p(66), w + 1);
            Disk(f, cx - p(14), cy - p(18), p(6));
            Disk(f, cx + p(16), cy + p(8), p(5));
            Disk(f, cx - p(8), cy + p(28), p(4));
            return true;
        case PlayArt::EggCrack:
            Blob(f, cx, cy + p(10), p(50), p(62), w + 1);
            Stroke(f, cx - p(46), cy + p(6), cx - p(18), cy - p(12), w + 1);
            Stroke(f, cx - p(18), cy - p(12), cx + p(4), cy + p(10), w + 1);
            Stroke(f, cx + p(4), cy + p(10), cx + p(24), cy - p(10), w + 1);
            Stroke(f, cx + p(24), cy - p(10), cx + p(46), cy + p(8), w + 1);
            Sparkle(f, cx, cy - p(68), p(14));
            return true;
        case PlayArt::AppleBite:
            Disk(f, cx - p(4), cy + p(12), p(58));
            Disk(f, cx + p(52), cy + p(12), p(30), false);
            Stroke(f, cx - p(4), cy - p(44), cx + p(6), cy - p(74), w);
            FillEllipse(f, cx + p(24), cy - p(62), p(20), p(9));
            return true;
        case PlayArt::AppleCore:
            FillEllipse(f, cx, cy - p(34), p(38), p(16));
            FillEllipse(f, cx, cy + p(48), p(36), p(16));
            FillRect(f, cx - p(14), cy - p(30), 2 * p(14), p(78));
            Disk(f, cx - p(4), cy + p(4), p(4), false);
            Disk(f, cx + p(5), cy + p(18), p(4), false);
            Stroke(f, cx, cy - p(48), cx + p(6), cy - p(74), w);
            return true;
        case PlayArt::DirtyHands:
            // Muddy/wet dripping hand: solid dark hand + dripping mud/water drops!
            DrawPalmIcon(f, cx - p(10), cy + p(6), r, /*outlined=*/false);
            Disk(f, cx - p(20), cy + p(16), p(7), false);
            for (int k = 0; k < 3; ++k) {
                const int dx = cx + p(52) + (k == 1 ? p(12) : 0);
                const int dy = cy - p(32) + k * p(32);
                FillTriangle(f, dx, dy - p(14), dx - p(7), dy, dx + p(7), dy);
                Disk(f, dx, dy + p(2), p(7));
            }
            Disk(f, cx - p(58), cy - p(18), p(9));
            return true;
        case PlayArt::SoapHands:
            // Washing with soap bubbles: clean outlined hand + rich glossy bubbles!
            DrawPalmIcon(f, cx - p(10), cy + p(12), r, /*outlined=*/true);
            Ring(f, cx + p(50), cy - p(36), p(19), p(19), 3);
            Arc(f, cx + p(50), cy - p(36), p(11), p(11), 200, 265, 2);
            Ring(f, cx + p(62), cy + p(8), p(13), p(13), 3);
            Ring(f, cx - p(54), cy - p(32), p(15), p(15), 3);
            return true;
        case PlayArt::CleanHands:
            // Bright clean outlined hand + big twinkling sparkles!
            DrawPalmIcon(f, cx - p(8), cy + p(12), r, /*outlined=*/true);
            Sparkle(f, cx + p(54), cy - p(44), p(19));
            Sparkle(f, cx - p(56), cy - p(36), p(15));
            Sparkle(f, cx + p(62), cy + p(12), p(12));
            return true;
        case PlayArt::Caterpillar:
            for (int i = 0; i < 4; ++i) {
                const int x = cx - p(48) + i * p(30);
                const int y = cy + (i % 2 ? -p(6) : p(12));
                Disk(f, x, y, p(20));
            }
            Disk(f, cx + p(48), cy - p(12), p(24));
            Disk(f, cx + p(54), cy - p(16), p(5), false);
            Stroke(f, cx + p(44), cy - p(34), cx + p(36), cy - p(56), 3);
            Stroke(f, cx + p(56), cy - p(34), cx + p(68), cy - p(54), 3);
            return true;
        case PlayArt::Cocoon:
            Stroke(f, cx - p(68), cy - p(54), cx + p(68), cy - p(42), w + 1);
            Stroke(f, cx, cy - p(48), cx, cy - p(26), w);
            Blob(f, cx, cy + p(18), p(28), p(46), w + 1);
            for (int k = -1; k <= 1; ++k)
                Stroke(f, cx - p(20), cy + p(18) + k * p(18), cx + p(20), cy + p(18) + k * p(18), 3);
            return true;
        case PlayArt::Butterfly:
            for (int s : {-1, 1}) {
                Disk(f, cx + s * p(38), cy - p(20), p(30));
                Disk(f, cx + s * p(40), cy - p(22), p(10), false);
                Disk(f, cx + s * p(30), cy + p(26), p(22));
                Stroke(f, cx, cy - p(34), cx + s * p(24), cy - p(66), 3);
                Disk(f, cx + s * p(24), cy - p(66), p(5));
            }
            FillRoundRect(f, cx - p(8), cy - p(40), 2 * p(8), p(88), p(8));
            return true;
        case PlayArt::Snowball1:
            Stroke(f, cx - p(74), cy + p(58), cx + p(74), cy + p(58), w);
            Blob(f, cx, cy + p(24), p(36), p(34), w + 1);
            return true;
        case PlayArt::Snowball2:
            Stroke(f, cx - p(74), cy + p(64), cx + p(74), cy + p(64), w);
            Blob(f, cx, cy + p(32), p(38), p(32), w + 1);
            Blob(f, cx, cy - p(18), p(28), p(26), w + 1);
            return true;
        case PlayArt::Snowman:
            Blob(f, cx, cy + p(34), p(38), p(32), w);
            Blob(f, cx, cy - p(16), p(28), p(26), w);
            FillRect(f, cx - p(30), cy - p(46), 2 * p(30), p(7));
            FillRect(f, cx - p(18), cy - p(72), 2 * p(18), p(26));
            Disk(f, cx - p(9), cy - p(22), p(4));
            Disk(f, cx + p(9), cy - p(22), p(4));
            FillTriangle(f, cx, cy - p(16), cx + p(22), cy - p(12), cx, cy - p(8));
            Stroke(f, cx - p(36), cy + p(22), cx - p(66), cy + p(2), w);
            Stroke(f, cx + p(36), cy + p(22), cx + p(66), cy + p(2), w);
            return true;
        case PlayArt::CupEmpty:
        case PlayArt::CupHalf:
        case PlayArt::CupFull: {
            // Friendly warm-water mug with handle; CupFull adds gentle water & cool sparkle!
            RoundRectRing(f, cx - p(48), cy - p(42), 2 * p(48), p(98), p(16), w + 1);
            Ring(f, cx + p(56), cy + p(6), p(20), p(26), w);
            if (art == static_cast<uint16_t>(PlayArt::CupHalf)) {
                FillRoundRect(f, cx - p(38), cy + p(8), 2 * p(38), p(38), p(8));
            } else if (art == static_cast<uint16_t>(PlayArt::CupFull)) {
                ShadeRect(f, cx - p(38), cy - p(20), 2 * p(38), p(66), 6);
                Arc(f, cx - p(18), cy - p(20), p(18), p(6), 15, 165, 3);
                Arc(f, cx + p(18), cy - p(20), p(18), p(6), 195, 345, 3);
                Sparkle(f, cx - p(22), cy - p(64), p(13));
                Sparkle(f, cx + p(24), cy - p(60), p(10));
            }
            return true;
        }
        case PlayArt::BalloonSmall:
        case PlayArt::BalloonMed:
        case PlayArt::BalloonBig: {
            const int br = art == static_cast<uint16_t>(PlayArt::BalloonSmall) ? p(22)
                           : art == static_cast<uint16_t>(PlayArt::BalloonMed) ? p(36)
                                                                               : p(52);
            const int by = cy - p(18);
            Blob(f, cx, by, br, br * 11 / 10, w + 1);
            Arc(f, cx, by, br * 6 / 10, br * 6 / 10, 200, 260, std::max(2, w - 1));
            FillTriangle(f, cx, by + br * 11 / 10, cx - p(8), by + br * 11 / 10 + p(10),
                         cx + p(8), by + br * 11 / 10 + p(10));
            Stroke(f, cx, by + br * 11 / 10 + p(10), cx + p(6), cy + p(74), 3);
            return true;
        }
        case PlayArt::DarkCloud:
            Disk(f, cx - p(34), cy + p(10), p(28));
            Disk(f, cx + p(4), cy - p(10), p(38));
            Disk(f, cx + p(40), cy + p(10), p(28));
            FillRect(f, cx - p(34), cy + p(10), p(74), p(28));
            return true;
        case PlayArt::Rainbow:
            for (int k = 0; k < 3; ++k)
                Arc(f, cx, cy + p(38), p(74 - k * 18), p(70 - k * 18), 185, 355, w + 1);
            Disk(f, cx - p(60), cy + p(42), p(18));
            Disk(f, cx + p(60), cy + p(42), p(18));
            return true;
        case PlayArt::FaceHappy:
        case PlayArt::FaceSad:
        case PlayArt::FaceScared:
        case PlayArt::FaceSleepy:
            DrawEmotionFace(f, static_cast<PlayArt>(art), cx, cy, r);
            return true;
        case PlayArt::SitGift:
            // Ribbon gift box with lid overhang, cross ribbon & big bow loops (Happy!)
            RoundRectRing(f, cx - p(54), cy - p(14), 2 * p(54), p(82), p(12), w + 1);
            FillRoundRect(f, cx - p(60), cy - p(28), 2 * p(60), p(22), p(8), false);
            RoundRectRing(f, cx - p(60), cy - p(28), 2 * p(60), p(22), p(8), w + 1);
            FillRect(f, cx - p(10), cy - p(28), 2 * p(10), p(96));
            FillRect(f, cx - p(54), cy + p(18), 2 * p(54), p(16));
            Ring(f, cx - p(24), cy - p(46), p(22), p(16), w + 1);
            Ring(f, cx + p(24), cy - p(46), p(22), p(16), w + 1);
            Disk(f, cx, cy - p(34), p(9));
            Sparkle(f, cx + p(68), cy - p(56), p(14));
            return true;
        case PlayArt::SitIceCream:
            // Yummy waffle cone with cherry on top & happy sparkles (Happy!)
            FillTriangle(f, cx - p(40), cy + p(4), cx + p(40), cy + p(4), cx, cy + p(78));
            Stroke(f, cx - p(22), cy + p(20), cx + p(16), cy + p(44), 2, false);
            Stroke(f, cx + p(22), cy + p(20), cx - p(16), cy + p(44), 2, false);
            Blob(f, cx, cy - p(16), p(44), p(34), w + 1);
            Disk(f, cx, cy - p(58), p(12));
            Sparkle(f, cx + p(58), cy - p(44), p(12));
            return true;
        case PlayArt::SitTowerFall:
            // Tumbled toy blocks toppling onto the floor (Sad / comfort & rebuild!)
            Stroke(f, cx - p(78), cy + p(62), cx + p(78), cy + p(62), w);
            RoundRectRing(f, cx - p(64), cy + p(22), p(40), p(40), p(6), w);
            RoundRectRing(f, cx - p(60), cy - p(18), p(36), p(36), p(6), w);
            // Falling tilted blocks + motion arc.
            FillTriangle(f, cx - p(4), cy + p(6), cx + p(30), cy - p(16), cx + p(48), cy + p(18));
            FillTriangle(f, cx - p(4), cy + p(6), cx + p(48), cy + p(18), cx + p(14), cy + p(40));
            FillRoundRect(f, cx + p(38), cy + p(28), p(34), p(34), p(6));
            Arc(f, cx + p(8), cy - p(34), p(38), p(24), 210, 340, w);
            return true;
        case PlayArt::SitSpilledCup:
            // Dropped ice-cream cone melting on the ground (Sad!)
            Stroke(f, cx - p(78), cy + p(56), cx + p(78), cy + p(56), std::max(2, w - 1));
            FillEllipse(f, cx - p(24), cy + p(42), p(42), p(14));
            Blob(f, cx - p(16), cy + p(20), p(30), p(24), w);
            FillTriangle(f, cx - p(2), cy + p(4), cx + p(68), cy - p(36), cx + p(24), cy + p(36));
            Stroke(f, cx + p(16), cy + p(14), cx + p(42), cy - p(16), 2, false);
            Stroke(f, cx + p(14), cy - p(2), cx + p(34), cy + p(16), 2, false);
            Disk(f, cx - p(64), cy + p(28), p(5));
            Disk(f, cx - p(52), cy + p(12), p(4));
            return true;
        case PlayArt::SitThunder:
            // Dark storm cloud with lightning bolt & slanted rain streaks (Scared!)
            Disk(f, cx - p(34), cy - p(32), p(24));
            Disk(f, cx + p(2), cy - p(48), p(34));
            Disk(f, cx + p(38), cy - p(32), p(24));
            FillRect(f, cx - p(34), cy - p(32), p(72), p(24));
            Bolt(f, cx - p(4), cy + p(28), p(82), true, 16, 120);
            Stroke(f, cx - p(46), cy + p(8), cx - p(56), cy + p(36), 3);
            Stroke(f, cx + p(44), cy + p(8), cx + p(34), cy + p(36), 3);
            return true;
        case PlayArt::SitLoudBoom:
            // Concrete rumbling thundercloud + big jagged lightning + boom shockwave arcs
            // (replaces the abstract radial exclamation mark!).
            Disk(f, cx - p(38), cy - p(26), p(26));
            Disk(f, cx - p(2), cy - p(44), p(36));
            Disk(f, cx + p(38), cy - p(26), p(26));
            FillRect(f, cx - p(38), cy - p(26), p(76), p(26));
            Bolt(f, cx - p(2), cy + p(28), p(90), false, 16, 135);
            Bolt(f, cx - p(2), cy + p(28), p(80), true, 16, 125);
            for (int side : {-1, 1}) {
                const int a0 = side < 0 ? 140 : -40;
                const int a1 = side < 0 ? 220 : 40;
                Arc(f, cx + side * p(34), cy + p(22), p(34), p(38), a0, a1, w);
                Arc(f, cx + side * p(46), cy + p(22), p(42), p(46), a0 + 5, a1 - 5,
                    std::max(2, w - 1));
            }
            return true;
        case PlayArt::SitBedMoon:
            // Plump cosy pillow + crescent moon & stars above bed (Sleepy!)
            Moon(f, cx + p(38), cy - p(44), p(26), true);
            Sparkle(f, cx - p(24), cy - p(52), p(13));
            Sparkle(f, cx + p(4), cy - p(64), p(8));
            RoundRectRing(f, cx - p(76), cy + p(8), 2 * p(76), p(46), p(12), w);
            Blob(f, cx - p(40), cy, p(28), p(16), w);
            ShadeRect(f, cx - p(8), cy + p(14), p(78), p(34), 8);
            return true;
        case PlayArt::TrafficStop:
        case PlayArt::TrafficGo: {
            const bool stop = art == static_cast<uint16_t>(PlayArt::TrafficStop);
            const int lx = cx - p(30);
            RoundRectRing(f, lx - p(34), cy - p(72), 2 * p(34), p(126), p(18), w + 1);
            Stroke(f, lx, cy + p(54), lx, cy + p(78), w + 1);
            Stroke(f, lx - p(20), cy + p(78), lx + p(20), cy + p(78), w);
            if (stop) {
                Disk(f, lx, cy - p(36), p(20));
                Ring(f, lx, cy + p(18), p(18), p(18), std::max(2, w - 1));
                for (int deg : {145, 180, 215}) Ray(f, lx, cy - p(36), deg, p(38), p(52), true);
                // Red-man standing figure waiting safely behind line.
                const int px = cx + p(44);
                Disk(f, px, cy - p(34), p(14));
                FillRoundRect(f, px - p(12), cy - p(16), 2 * p(12), p(38), p(6));
                Stroke(f, px - p(6), cy + p(22), px - p(6), cy + p(56), w);
                Stroke(f, px + p(6), cy + p(22), px + p(6), cy + p(56), w);
                Stroke(f, px - p(24), cy + p(64), px + p(24), cy + p(64), w);
            } else {
                Ring(f, lx, cy - p(36), p(18), p(18), std::max(2, w - 1));
                Disk(f, lx, cy + p(18), p(20));
                // Green-man walking figure stepping forward!
                const int px = cx + p(42);
                Disk(f, px, cy - p(36), p(14));
                Stroke(f, px, cy - p(18), px - p(4), cy + p(18), w + 2);
                Stroke(f, px - p(2), cy - p(10), px - p(22), cy + p(8), w);
                Stroke(f, px - p(2), cy - p(10), px + p(20), cy + p(4), w);
                Stroke(f, px - p(4), cy + p(18), px - p(22), cy + p(54), w);
                Stroke(f, px - p(4), cy + p(18), px + p(18), cy + p(54), w);
            }
            return true;
        }
        case PlayArt::StopStand:
            // Child standing calmly behind curb line + clear stop-hand sign!
            Disk(f, cx - p(24), cy - p(48), p(16));
            FillRoundRect(f, cx - p(38), cy - p(28), p(28), p(42), p(8));
            Stroke(f, cx - p(31), cy + p(14), cx - p(31), cy + p(56), w);
            Stroke(f, cx - p(17), cy + p(14), cx - p(17), cy + p(56), w);
            Stroke(f, cx - p(54), cy + p(66), cx + p(6), cy + p(66), w + 1);
            Stroke(f, cx + p(38), cy - p(8), cx + p(38), cy + p(66), w + 1);
            Ring(f, cx + p(38), cy - p(36), p(26), p(26), w);
            DrawPalmIcon(f, cx + p(36), cy - p(30), p(28), /*outlined=*/false);
            return true;
        case PlayArt::WalkCross:
            // Crisp zebra crosswalk stripes + child walking safely across!
            for (int k = -2; k <= 2; ++k)
                FillRoundRect(f, cx - p(76) + (k + 2) * p(32), cy + p(44), p(22), p(26), p(3));
            Disk(f, cx, cy - p(54), p(16));
            Stroke(f, cx, cy - p(34), cx - p(2), cy + p(6), w + 2);
            Stroke(f, cx, cy - p(24), cx - p(28), cy - p(4), w);
            Stroke(f, cx, cy - p(24), cx + p(28), cy - p(10), w);
            Stroke(f, cx - p(2), cy + p(6), cx - p(26), cy + p(40), w + 1);
            Stroke(f, cx - p(2), cy + p(6), cx + p(26), cy + p(40), w + 1);
            return true;
        case PlayArt::HotKettle:
            // Boiling kettle with arched handle posts, spout, lid knob & rising steam!
            Arc(f, cx + p(4), cy - p(4), p(34), p(30), 190, 350, w + 1);
            Stroke(f, cx - p(28), cy - p(4), cx - p(28), cy + p(14), w);
            Stroke(f, cx + p(36), cy - p(4), cx + p(36), cy + p(14), w);
            FillRoundRect(f, cx - p(46), cy + p(10), 2 * p(48), p(62), p(22));
            Disk(f, cx + p(2), cy + p(2), p(8));
            Stroke(f, cx - p(32), cy + p(24), cx + p(36), cy + p(24), 3, false);
            Stroke(f, cx - p(42), cy + p(38), cx - p(72), cy + p(10), w + 3);
            for (int k = -1; k <= 1; ++k) {
                const int sx = cx + k * p(26);
                Arc(f, sx - p(5), cy - p(48), p(7), p(10), -75, 75, std::max(2, w - 1));
                Arc(f, sx + p(5), cy - p(68), p(7), p(10), 105, 255, std::max(2, w - 1));
            }
            return true;
        case PlayArt::NoTouchHand:
            DrawPalmIcon(f, cx - p(2), cy + p(10), p(68), /*outlined=*/false);
            Ring(f, cx, cy, p(78), p(78), w + 2);
            Stroke(f, cx - p(52), cy - p(52), cx + p(52), cy + p(52), w + 4, false);
            Stroke(f, cx - p(52), cy - p(52), cx + p(52), cy + p(52), w + 1);
            return true;
        case PlayArt::ToyBoxTidy:
            DrawWhereWoodenBoxBack(f, cx, cy + p(28), p(60), p(32), w);
            FillRoundRect(f, cx - p(38), cy + p(2), p(30), p(30), p(6));
            GameBall(f, cx + p(22), cy + p(12), p(20));
            DrawWhereWoodenBoxFront(f, cx, cy + p(28), p(60), p(32), w);
            Stroke(f, cx, cy - p(68), cx, cy - p(22), w + 1);
            FillTriangle(f, cx, cy - p(10), cx - p(16), cy - p(28), cx + p(16), cy - p(28));
            return true;
        default:
            break;
    }
    return false;
}
