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
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    const int item = (art >> 6) & 3;
    const bool sub = (art & 0x20) != 0;
    const int delta = (art >> 3) & 3;
    const int base = art & 7;

    if (!sub) {
        // Left plate with `base` items + '+' + `delta` incoming items on the right.
        const int px = cx - p(34), py = cy + p(42);
        Arc(f, px, py, p(48), p(14), 10, 170, w);
        Stroke(f, px - p(46), py, px + p(46), py, std::max(2, w - 1));
        const int ir = p(13);
        const int bottom = std::min(base, 3), top = base - bottom;
        for (int i = 0; i < bottom; ++i) {
            const int x = px + (2 * i - (bottom - 1)) * p(15);
            BrainTinyItem(f, item, x, cy + p(18), ir);
        }
        for (int i = 0; i < top; ++i) {
            const int x = px + (2 * i - (top - 1)) * p(16);
            BrainTinyItem(f, item, x, cy - p(14), ir);
        }
        // Bold '+' sign.
        const int sx = cx + p(24), sy = cy + p(4);
        Stroke(f, sx - p(14), sy, sx + p(14), sy, w + 1);
        Stroke(f, sx, sy - p(14), sx, sy + p(14), w + 1);
        // Incoming `delta` (1..2) items on the right.
        for (int k = 0; k < delta; ++k) {
            const int dy = delta == 1 ? p(4) : (k == 0 ? -p(18) : p(24));
            BrainTinyItem(f, item, cx + p(62), cy + dy, ir);
        }
        return;
    }

    // Subtraction: wide plate holding `base` items; rightmost `delta` are crossed out.
    Stroke(f, cx - p(20), cy - p(64), cx + p(20), cy - p(64), w + 2);  // minus badge
    Arc(f, cx, cy + p(48), p(80), p(16), 10, 170, w);
    Stroke(f, cx - p(76), cy + p(48), cx + p(76), cy + p(48), std::max(2, w - 1));
    const int ir = base >= 5 ? p(12) : p(14);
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
    Arc(f, cx, cy - p(46), p(36), p(24), 195, 345, std::max(2, w - 1));
    RoundRectRing(f, cx - p(76), cy - p(46), 2 * p(76), p(110), p(18), w);

    const int ir = count >= 5 ? p(13) : p(16);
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
    PlayOddRowDecode(art, items, nullptr);
    QuestionMark(f, cx, cy - p(62), p(11), std::max(2, w - 1));
    for (int i = 0; i < 3; ++i) {
        const int x = cx + (i - 1) * p(58);
        GameArtIcon(f, items[i], x, cy + p(12), p(25));
    }
    Stroke(f, cx - p(29), cy - p(20), cx - p(29), cy + p(46), 2);
    Stroke(f, cx + p(29), cy - p(20), cx + p(29), cy + p(46), 2);
}

void DrawHalfMatchIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    const int motif = art & 0x1F;
    const bool right_half = (art & 0x20) != 0;
    const int s = right_half ? 1 : -1;
    const int cut = cx - s * p(16);

    switch (motif) {
        case 0:  // Heart
            Disk(f, cut + s * p(28), cy - p(22), p(28));
            FillTriangle(f, cut, cy - p(34), cut + s * p(56), cy - p(16), cut, cy + p(64));
            break;
        case 1:  // Five-point star half
            FillTriangle(f, cut, cy - p(76), cut + s * p(22), cy - p(22), cut, cy + p(12));
            FillTriangle(f, cut, cy - p(22), cut + s * p(74), cy - p(18), cut + s * p(28), cy + p(16));
            FillTriangle(f, cut, cy + p(12), cut + s * p(28), cy + p(16), cut + s * p(46), cy + p(72));
            break;
        case 2:  // Pine tree half
            FillTriangle(f, cut, cy - p(76), cut + s * p(42), cy - p(28), cut, cy - p(28));
            FillTriangle(f, cut, cy - p(44), cut + s * p(58), cy + p(8), cut, cy + p(8));
            FillTriangle(f, cut, cy - p(8), cut + s * p(74), cy + p(44), cut, cy + p(44));
            if (s > 0) FillRect(f, cut, cy + p(44), p(16), p(28));
            else FillRect(f, cut - p(16), cy + p(44), p(16), p(28));
            break;
        case 3:  // Butterfly wing half
            FillTriangle(f, cut, cy - p(18), cut + s * p(66), cy - p(54), cut + s * p(58), cy + p(4));
            Disk(f, cut + s * p(46), cy - p(28), p(26));
            Disk(f, cut + s * p(46), cy - p(28), p(10), false);
            Disk(f, cut + s * p(36), cy + p(28), p(24));
            Disk(f, cut + s * p(38), cy + p(30), p(7), false);
            Stroke(f, cut, cy - p(46), cut, cy + p(54), w + 1);
            Stroke(f, cut, cy - p(46), cut + s * p(28), cy - p(76), std::max(2, w - 1));
            Disk(f, cut + s * p(28), cy - p(76), p(5));
            break;
        case 4:  // Watermelon / fruit slice half
            FillTriangle(f, cut, cy - p(66), cut + s * p(68), cy, cut, cy + p(66));
            Arc(f, cut, cy, p(68), p(68), s > 0 ? -90 : 90, s > 0 ? 90 : 270, w + 2);
            Disk(f, cut + s * p(24), cy - p(22), p(5), false);
            Disk(f, cut + s * p(36), cy, p(5), false);
            Disk(f, cut + s * p(24), cy + p(22), p(5), false);
            break;
        case 5:  // Flower half
            for (int dy : {-p(34), 0, p(34)}) {
                const int dx = dy == 0 ? p(46) : p(32);
                Disk(f, cut + s * dx, cy - p(12) + dy, p(18));
            }
            Disk(f, cut + s * p(8), cy - p(12), p(12), false);
            Stroke(f, cut, cy + p(24), cut, cy + p(74), w);
            FillEllipse(f, cut + s * p(24), cy + p(54), p(18), p(8));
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
            Disk(f, cut + s * p(16), cy - p(34), p(24));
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

    // Dashed symmetry axis along `cut`.
    for (int k = -3; k <= 3; ++k)
        Stroke(f, cut, cy + k * p(22) - p(5), cut, cy + k * p(22) + p(5), 2);
    if (!right_half) QuestionMark(f, cx + p(48), cy - p(8), p(15), w);
}

void DrawSeqStripIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    const uint8_t story = static_cast<uint8_t>((art >> 2) & 0x0F);
    const uint8_t hidden = static_cast<uint8_t>(art & 3);
    for (uint8_t i = 0; i < 3; ++i) {
        const int x = cx + (static_cast<int>(i) - 1) * p(60);
        if (i == hidden) {
            RoundRectRing(f, x - p(24), cy - p(28), 2 * p(24), p(56), p(10), std::max(2, w - 1));
            QuestionMark(f, x, cy - p(6), p(13), w);
        } else {
            GameArtIcon(f, PlaySeqStepArt(story, i), x, cy, p(24));
        }
    }
    // Small right arrows between panels.
    for (int a : {-1, 1}) {
        const int ax = cx + a * p(30);
        Stroke(f, ax - p(6), cy, ax + p(4), cy, std::max(2, w - 1));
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
            Disk(f, cx, cy + 2, ar);
            FillTriangle(f, cx - ar, cy - 2, cx - ar / 2, cy - ar - 6, cx - 2, cy - ar / 2);
            FillTriangle(f, cx + ar, cy - 2, cx + ar / 2, cy - ar - 6, cx + 2, cy - ar / 2);
            Disk(f, cx - ar / 2 + 1, cy, std::max(2, ar / 5), false);
            Disk(f, cx + ar / 2 - 1, cy, std::max(2, ar / 5), false);
            break;
        case 2:  // Star
            FilledStar(f, cx, cy, ar + 2, true);
            break;
        case 3:  // Apple
            Disk(f, cx, cy + 2, ar);
            Stroke(f, cx, cy - ar, cx + 3, cy - ar - 5, w);
            break;
        default:  // Duckling
            Disk(f, cx - 2, cy + 3, ar * 9 / 10);
            Disk(f, cx + ar / 2, cy - ar / 2, ar * 6 / 10);
            FillTriangle(f, cx + ar, cy - ar / 2 - 2, cx + ar + 6, cy - ar / 2 + 1,
                         cx + ar, cy - ar / 2 + 4);
            break;
    }
}

void DrawOpenBox(MonoFrame& f, int bx, int by, int bw, int bh, int w) {
    Stroke(f, bx - bw, by - bh, bx - bw, by + bh, w);
    Stroke(f, bx + bw, by - bh, bx + bw, by + bh, w);
    Stroke(f, bx - bw, by + bh, bx + bw, by + bh, w);
    Stroke(f, bx - bw - 6, by - bh, bx - bw + 4, by - bh + 6, std::max(2, w - 1));
    Stroke(f, bx + bw + 6, by - bh, bx + bw - 4, by - bh + 6, std::max(2, w - 1));
}

void DrawWhereArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int w = std::max(3, r / 11);
    auto p = [r](int pct) { return r * pct / 100; };
    const int pos = art & 7;
    const bool cue = art < 0x3D40;
    const int actor = (art >> 3) & 7;

    int bx = cx, by = cy, bw = p(36), bh = p(28);
    int ax = cx, ay = cy, ar = p(20);
    switch (pos) {
        case 0:  // On top (above)
            by = cy + p(28);
            ay = by - bh - ar - p(4);
            break;
        case 1:  // Under (below)
            by = cy - p(26);
            ay = by + bh + ar + p(6);
            break;
        case 2:  // Inside
            by = cy + p(10);
            bw = p(44);
            bh = p(34);
            ay = by + p(4);
            break;
        case 3:  // Left of box
            bx = cx + p(24);
            ax = bx - bw - ar - p(10);
            break;
        default:  // 4: Right of box
            bx = cx - p(24);
            ax = bx + bw + ar + p(10);
            break;
    }

    if (pos != 2) {
        // Closed box / table platform so above/below/left/right are crystal clear.
        RoundRectRing(f, bx - bw, by - bh, 2 * bw, 2 * bh, p(8), w);
        Stroke(f, bx - bw + 4, by, bx + bw - 4, by, 2);
    }

    if (cue) {
        Disk(f, ax, ay, p(16));
        Ring(f, ax, ay, p(22), p(22), 2);
        // Pointer arrow towards the dot.
        if (pos == 0) {
            Stroke(f, ax - p(44), ay, ax - p(26), ay, w);
            FillTriangle(f, ax - p(22), ay, ax - p(32), ay - p(8), ax - p(32), ay + p(8));
        } else if (pos == 1) {
            Stroke(f, ax - p(44), ay, ax - p(26), ay, w);
            FillTriangle(f, ax - p(22), ay, ax - p(32), ay - p(8), ax - p(32), ay + p(8));
        } else if (pos == 2) {
            Stroke(f, ax, ay - p(54), ax, ay - p(28), w);
            FillTriangle(f, ax, ay - p(22), ax - p(9), ay - p(34), ax + p(9), ay - p(34));
        } else if (pos == 3) {
            Stroke(f, ax, ay - p(44), ax, ay - p(26), w);
            FillTriangle(f, ax, ay - p(22), ax - p(8), ay - p(32), ax + p(8), ay - p(32));
        } else {
            Stroke(f, ax, ay - p(44), ax, ay - p(26), w);
            FillTriangle(f, ax, ay - p(22), ax - p(8), ay - p(32), ax + p(8), ay - p(32));
        }
    } else {
        DrawWhereActor(f, actor, ax, ay, ar);
    }

    if (pos == 2) DrawOpenBox(f, bx, by, bw, bh, w + 1);
}

void DrawPalmIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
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
    Blob(f, cx, cy + p(4), p(66), p(64), w + 1);
    switch (art) {
        case PlayArt::FaceHappy:
            for (int side : {-1, 1})
                Arc(f, cx + side * p(24), cy - p(6), p(14), p(12), 195, 345, w);
            FillEllipse(f, cx, cy + p(24), p(24), p(18));
            FillRect(f, cx - p(26), cy + p(6), 2 * p(26), p(18), false);
            Stroke(f, cx - p(24), cy + p(22), cx + p(24), cy + p(22), std::max(2, w - 1));
            Heart(f, cx + p(68), cy - p(52), p(14));
            break;
        case PlayArt::FaceSad:
            for (int side : {-1, 1}) {
                Stroke(f, cx + side * p(14), cy - p(28), cx + side * p(34), cy - p(20),
                       std::max(2, w - 1));
                Disk(f, cx + side * p(24), cy - p(6), p(7));
            }
            Arc(f, cx, cy + p(38), p(22), p(14), 200, 340, w);
            // Teardrop on right cheek.
            FillTriangle(f, cx + p(38), cy + p(4), cx + p(31), cy + p(20), cx + p(45), cy + p(20));
            Disk(f, cx + p(38), cy + p(22), p(7));
            break;
        case PlayArt::FaceScared:
            for (int side : {-1, 1}) {
                Ring(f, cx + side * p(24), cy - p(10), p(14), p(16), std::max(2, w - 1));
                Disk(f, cx + side * p(24), cy - p(10), p(5));
                // Little paws hugging cheeks.
                Blob(f, cx + side * p(52), cy + p(28), p(16), p(20), std::max(2, w - 1));
            }
            Ring(f, cx, cy + p(24), p(12), p(14), w);
            break;
        default:  // FaceSleepy
            for (int side : {-1, 1})
                Arc(f, cx + side * p(24), cy - p(8), p(14), p(10), 20, 160, w);
            FillEllipse(f, cx, cy + p(24), p(13), p(16));
            LetterZ(f, cx + p(58), cy - p(68), p(20), std::max(2, w - 1));
            LetterZ(f, cx + p(74), cy - p(42), p(13), 2);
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
    if (art < 550 || art > 599) return false;

    const int w = std::max(3, r / 10);
    auto p = [r](int pct) { return r * pct / 100; };

    switch (static_cast<PlayArt>(art)) {
        case PlayArt::CompareMore:
        case PlayArt::CompareLess: {
            const bool more = art == static_cast<uint16_t>(PlayArt::CompareMore);
            // Left small basket (1 dot) vs right full basket (5 dots), arrow marks target.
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
            Stroke(f, cx - p(74), cy + p(28), cx + p(74), cy + p(28), w);
            FillEllipse(f, cx, cy + p(16), p(24), p(18));
            Disk(f, cx - p(6), cy + p(12), p(5), false);
            Stroke(f, cx, cy + p(34), cx + p(6), cy + p(56), std::max(2, w - 1));
            return true;
        case PlayArt::Sprout:
            Stroke(f, cx - p(74), cy + p(44), cx + p(74), cy + p(44), w);
            Stroke(f, cx, cy + p(44), cx, cy - p(18), w + 1);
            FillEllipse(f, cx - p(26), cy - p(24), p(24), p(12));
            FillEllipse(f, cx + p(26), cy - p(24), p(24), p(12));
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
            DrawPalmIcon(f, cx - p(8), cy + p(10), r);
            Disk(f, cx - p(20), cy + p(18), p(8), false);
            Disk(f, cx + p(4), cy + p(28), p(6), false);
            Disk(f, cx + p(52), cy - p(36), p(10));
            Disk(f, cx + p(64), cy - p(8), p(7));
            Disk(f, cx - p(58), cy - p(24), p(8));
            return true;
        case PlayArt::SoapHands:
            DrawPalmIcon(f, cx - p(10), cy + p(14), r);
            Ring(f, cx + p(48), cy - p(38), p(18), p(18), 3);
            Ring(f, cx + p(62), cy + p(2), p(12), p(12), 3);
            Ring(f, cx - p(54), cy - p(34), p(14), p(14), 3);
            return true;
        case PlayArt::CleanHands:
            DrawPalmIcon(f, cx - p(8), cy + p(14), r);
            Sparkle(f, cx + p(54), cy - p(44), p(18));
            Sparkle(f, cx - p(56), cy - p(36), p(14));
            Sparkle(f, cx + p(62), cy + p(8), p(11));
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
            RoundRectRing(f, cx - p(48), cy - p(48), 2 * p(48), p(104), p(14), w + 1);
            Ring(f, cx + p(56), cy + p(2), p(20), p(26), w);
            if (art == static_cast<uint16_t>(PlayArt::CupHalf)) {
                FillRoundRect(f, cx - p(40), cy + p(6), 2 * p(40), p(42), p(8));
            } else if (art == static_cast<uint16_t>(PlayArt::CupFull)) {
                FillRoundRect(f, cx - p(40), cy - p(34), 2 * p(40), p(82), p(8));
                Sparkle(f, cx - p(14), cy - p(16), p(9), false);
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
            RoundRectRing(f, cx - p(54), cy - p(24), 2 * p(54), p(88), p(12), w + 1);
            FillRect(f, cx - p(10), cy - p(24), 2 * p(10), p(88));
            FillRect(f, cx - p(54), cy + p(12), 2 * p(54), p(16));
            Ring(f, cx - p(22), cy - p(42), p(20), p(16), w);
            Ring(f, cx + p(22), cy - p(42), p(20), p(16), w);
            Sparkle(f, cx + p(68), cy - p(54), p(13));
            return true;
        case PlayArt::SitIceCream:
            FillTriangle(f, cx - p(38), cy + p(2), cx + p(38), cy + p(2), cx, cy + p(76));
            Stroke(f, cx - p(20), cy + p(20), cx + p(16), cy + p(42), 2, false);
            Stroke(f, cx + p(20), cy + p(20), cx - p(16), cy + p(42), 2, false);
            Blob(f, cx, cy - p(18), p(40), p(32), w + 1);
            Disk(f, cx, cy - p(58), p(11));
            return true;
        case PlayArt::SitTowerFall:
            Stroke(f, cx - p(76), cy + p(60), cx + p(76), cy + p(60), w);
            FillRect(f, cx - p(58), cy + p(24), p(36), p(36));
            // Tumbled tilted blocks + motion lines.
            FillTriangle(f, cx - p(8), cy + p(16), cx + p(28), cy - p(6), cx + p(44), cy + p(28));
            FillTriangle(f, cx - p(8), cy + p(16), cx + p(44), cy + p(28), cx + p(8), cy + p(48));
            FillRect(f, cx + p(38), cy + p(30), p(32), p(30));
            Arc(f, cx + p(10), cy - p(28), p(38), p(26), 210, 330, w);
            return true;
        case PlayArt::SitSpilledCup:
            // Cup tipped sideways + dark liquid puddle.
            RoundRectRing(f, cx - p(74), cy - p(28), p(68), p(52), p(10), w);
            Arc(f, cx - p(40), cy - p(34), p(18), p(12), 180, 360, std::max(2, w - 1));
            FillEllipse(f, cx + p(34), cy + p(26), p(44), p(20));
            FillEllipse(f, cx + p(2), cy + p(6), p(18), p(10));
            return true;
        case PlayArt::SitThunder:
            Disk(f, cx - p(30), cy - p(32), p(24));
            Disk(f, cx + p(4), cy - p(46), p(32));
            Disk(f, cx + p(36), cy - p(32), p(24));
            FillRect(f, cx - p(30), cy - p(32), p(66), p(24));
            Bolt(f, cx + p(4), cy + p(28), p(84), true, 16, 120);
            return true;
        case PlayArt::SitLoudBoom:
            for (int deg = 0; deg < 360; deg += 45)
                Ray(f, cx, cy, deg, p(28), p(74), true);
            FillRoundRect(f, cx - p(8), cy - p(28), 2 * p(8), p(36), p(6));
            Disk(f, cx, cy + p(22), p(8));
            return true;
        case PlayArt::SitBedMoon:
            Moon(f, cx + p(40), cy - p(44), p(24), true);
            Sparkle(f, cx - p(18), cy - p(52), p(11));
            RoundRectRing(f, cx - p(76), cy + p(10), 2 * p(76), p(42), p(10), w);
            Blob(f, cx - p(44), cy + p(4), p(22), p(12), std::max(2, w - 1));
            FillRect(f, cx - p(18), cy + p(16), p(88), p(30));
            return true;
        case PlayArt::TrafficStop:
        case PlayArt::TrafficGo: {
            const bool stop = art == static_cast<uint16_t>(PlayArt::TrafficStop);
            RoundRectRing(f, cx - p(38), cy - p(74), 2 * p(38), p(134), p(20), w + 1);
            Stroke(f, cx, cy + p(60), cx, cy + p(80), w + 1);
            if (stop) {
                Disk(f, cx, cy - p(36), p(22));
                Ring(f, cx, cy + p(22), p(20), p(20), std::max(2, w - 1));
                for (int deg : {-30, 0, 30, 150, 180, 210})
                    Ray(f, cx, cy - p(36), deg, p(44), p(64), true);
            } else {
                Ring(f, cx, cy - p(36), p(20), p(20), std::max(2, w - 1));
                Disk(f, cx, cy + p(22), p(22));
                Stroke(f, cx + p(48), cy + p(22), cx + p(74), cy + p(22), w + 1);
                FillTriangle(f, cx + p(82), cy + p(22), cx + p(64), cy + p(8),
                             cx + p(64), cy + p(36));
            }
            return true;
        }
        case PlayArt::StopStand:
            // Standing figure behind stop line + raised stop bar.
            Disk(f, cx - p(14), cy - p(54), p(16));
            Stroke(f, cx - p(14), cy - p(34), cx - p(14), cy + p(16), w + 1);
            Stroke(f, cx - p(14), cy - p(24), cx - p(34), cy + p(6), w);
            Stroke(f, cx - p(14), cy - p(24), cx + p(14), cy - p(24), w);
            Stroke(f, cx - p(14), cy + p(16), cx - p(24), cy + p(58), w);
            Stroke(f, cx - p(14), cy + p(16), cx - p(4), cy + p(58), w);
            Stroke(f, cx + p(28), cy - p(48), cx + p(28), cy + p(64), w + 2);
            Ring(f, cx + p(54), cy - p(36), p(18), p(18), w);
            Stroke(f, cx + p(42), cy - p(36), cx + p(66), cy - p(36), w);
            return true;
        case PlayArt::WalkCross:
            // Zebra crosswalk stripes + walking figure.
            for (int k = -2; k <= 2; ++k)
                FillRect(f, cx - p(72), cy + p(42) + k * p(8), 2 * p(72), p(4));
            Disk(f, cx, cy - p(56), p(16));
            Stroke(f, cx, cy - p(36), cx, cy + p(8), w + 1);
            Stroke(f, cx, cy - p(26), cx - p(28), cy - p(4), w);
            Stroke(f, cx, cy - p(26), cx + p(28), cy - p(12), w);
            Stroke(f, cx, cy + p(8), cx - p(26), cy + p(44), w);
            Stroke(f, cx, cy + p(8), cx + p(28), cy + p(44), w);
            return true;
        case PlayArt::HotKettle:
            FillRoundRect(f, cx - p(46), cy - p(10), 2 * p(46), p(74), p(18));
            Ring(f, cx + p(52), cy + p(24), p(20), p(24), w);
            FillTriangle(f, cx - p(46), cy + p(4), cx - p(76), cy - p(14), cx - p(46), cy + p(28));
            for (int k = -1; k <= 1; ++k) {
                const int sx = cx + k * p(24);
                Arc(f, sx - p(6), cy - p(34), p(8), p(12), -70, 70, std::max(2, w - 1));
                Arc(f, sx + p(6), cy - p(56), p(8), p(12), 110, 250, std::max(2, w - 1));
            }
            return true;
        case PlayArt::NoTouchHand:
            DrawPalmIcon(f, cx, cy + p(10), p(76));
            Ring(f, cx, cy, p(76), p(76), w + 2);
            Stroke(f, cx - p(52), cy - p(52), cx + p(52), cy + p(52), w + 2);
            return true;
        case PlayArt::ToyBoxTidy:
            DrawOpenBox(f, cx, cy + p(26), p(62), p(36), w + 1);
            FillRoundRect(f, cx - p(38), cy + p(16), p(28), p(28), p(5));
            GameBall(f, cx + p(22), cy + p(28), p(18));
            Stroke(f, cx, cy - p(68), cx, cy - p(18), w + 1);
            FillTriangle(f, cx, cy - p(8), cx - p(16), cy - p(28), cx + p(16), cy - p(28));
            return true;
        default:
            break;
    }
    return false;
}
