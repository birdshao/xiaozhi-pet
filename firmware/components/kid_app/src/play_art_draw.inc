// V8 mini games: oversized vision-friendly PlayArt pictures and non-card boards.
// Included by scene_model.cc inside its anonymous namespace (it uses the
// file's drawing primitives); not a translation unit of its own. Pictures
// fill ~84-92% of the (cx, cy, r) square with bold strokes (w >= 4..6 px).

void GameArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);  // scene_model.cc
void DrawThinkingLevelIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r);  // menu_draw.inc

// Ten-frame crisp dots for 7..10 (top row 5 + bottom row 2..5) so 3-6yo subitize 5+N instantly.
void TenFrameDots(MonoFrame& f, int n, int cx, int cy, int r) {
    const int rx = CardWideRx(r);
    const int dot = std::max(5, std::min(rx * 13 / 100, r * 17 / 100));
    const int step_x = rx * 36 / 100;
    const int row0 = 5;
    const int row1 = std::max(1, n - 5);
    for (int i = 0; i < row0; ++i) {
        const int x = cx + (2 * i - (row0 - 1)) * step_x / 2;
        const int y = cy - r * 30 / 100;
        Disk(f, x, y, dot);
        if (dot >= 9) Disk(f, x - dot / 3, y - dot / 3, std::max(2, dot / 5), false);
    }
    for (int i = 0; i < row1; ++i) {
        const int x = cx + (2 * i - (row1 - 1)) * step_x / 2;
        const int y = cy + r * 32 / 100;
        Disk(f, x, y, dot);
        if (dot >= 9) Disk(f, x - dot / 3, y - dot / 3, std::max(2, dot / 5), false);
    }
}

// Ten-frame crisp outlined toy blocks for 6..10 (top row 5 + bottom row 1..5).
void TenFrameBlocks(MonoFrame& f, int n, int cx, int cy, int r) {
    const int rx = CardWideRx(r);
    const int bw = std::max(12, std::min(rx * 26 / 100, r * 36 / 100));
    const int step_x = rx * 36 / 100;
    const int b = std::max(3, bw / 6);
    const int row0 = 5;
    const int row1 = std::max(1, n - 5);
    auto draw_one = [&](int x, int y) {
        FillRoundRect(f, x - bw / 2, y - bw / 2, bw, bw, std::max(3, bw / 5), true);
        if (bw - 2 * b >= 6) {
            FillRoundRect(f, x - bw / 2 + b, y - bw / 2 + b, bw - 2 * b, bw - 2 * b,
                          std::max(2, bw / 7), false);
            Disk(f, x, y, std::max(2, bw / 8), true);
        }
    };
    for (int i = 0; i < row0; ++i)
        draw_one(cx + (2 * i - (row0 - 1)) * step_x / 2, cy - r * 30 / 100);
    for (int i = 0; i < row1; ++i)
        draw_one(cx + (2 * i - (row1 - 1)) * step_x / 2, cy + r * 32 / 100);
}

// Grey "shadow" of whatever the callback just drew in the square: every
// second black pixel is cleared (checkerboard).
void DitherSquare(MonoFrame& f, int cx, int cy, int r) {
    for (int y = Clamp(cy - r, 0, kH - 1); y <= Clamp(cy + r, 0, kH - 1); ++y)
        for (int x = Clamp(cx - r, 0, kW - 1); x <= Clamp(cx + r, 0, kW - 1); ++x)
            if (((x + y) & 1) && f.IsBlack(x, y)) f.SetPixel(x, y, false);
}

// The six classic dice layouts with enlarged high-contrast pips.
void DiceDots(MonoFrame& f, int n, int cx, int cy, int r) {
    if (n != 6) {
        GameDots(f, n, cx, cy, r);
        return;
    }
    const int rx_mid = (r + CardWideRx(r)) / 2;
    const int dot = std::max(5, r * 24 / 100);
    for (int col : {-1, 1}) {
        for (int row : {-1, 0, 1}) {
            const int dx = cx + col * rx_mid * 46 / 100;
            const int dy = cy + row * r * 54 / 100;
            Disk(f, dx, dy, dot);
            if (dot >= 10) {
                Disk(f, dx - dot * 32 / 100, dy - dot * 32 / 100, std::max(2, dot / 5), false);
            }
        }
    }
}

// The six animals that have a mama and a baby: 0 cat 1 dog 2 bird 3 fish
// 4 rabbit 5 duck.
void RabbitIcon(MonoFrame& f, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int percent) { return r * percent / 100; };
    for (int side : {-1, 1}) FillEllipse(f, cx + side * p(28), cy - p(42), p(17), p(50));
    Blob(f, cx, cy + p(22), p(62), p(56), w);
    for (int side : {-1, 1}) Disk(f, cx + side * p(24), cy + p(10), p(9));
    FillEllipse(f, cx, cy + p(30), p(11), p(8));
    Arc(f, cx, cy + p(38), p(15), p(11), 0, 180, std::max(3, w * 3 / 4));
}

void DuckIcon(MonoFrame& f, int cx, int cy, int r) {
    const int w = std::max(4, r / 9);
    auto p = [r](int percent) { return r * percent / 100; };
    Blob(f, cx - p(14), cy + p(36), p(70), p(46), w);
    Arc(f, cx - p(24), cy + p(32), p(34), p(22), 0, 180, w);
    Blob(f, cx + p(32), cy - p(28), p(38), p(38), w);
    FillTriangle(f, cx + p(62), cy - p(34), cx + p(94), cy - p(22), cx + p(62), cy - p(10));
    Disk(f, cx + p(40), cy - p(36), p(8));
}

void AnimalIcon(MonoFrame& f, int species, int cx, int cy, int r) {
    switch (species) {
        case 0: GameArtIcon(f, 41, cx, cy, r); break;
        case 1: GameArtIcon(f, 42, cx, cy, r); break;
        case 2: GameArtIcon(f, 43, cx, cy, r); break;
        case 3: GameArtIcon(f, 44, cx, cy, r); break;
        case 4: RabbitIcon(f, cx, cy, r); break;
        default: DuckIcon(f, cx, cy, r); break;
    }
}

// A face for "can eat / cannot eat": open mouth + tick, or closed mouth + cross.
void EatFace(MonoFrame& f, int cx, int cy, int r, bool yes) {
    const int w = std::max(4, r / 9);
    auto p = [r](int percent) { return r * percent / 100; };
    Blob(f, cx - p(12), cy + p(8), p(68), p(68), w);
    for (int side : {-1, 1}) Disk(f, cx - p(12) + side * p(26), cy - p(10), p(9));
    if (yes) FillEllipse(f, cx - p(12), cy + p(30), p(24), p(18));
    else Stroke(f, cx - p(36), cy + p(32), cx + p(12), cy + p(32), w + 1);
    if (yes) CheckMark(f, cx + p(68), cy - p(58), p(24), w + 1, true);
    else Cross(f, cx + p(68), cy - p(58), p(20), w + 1, true);
}

void Thermometer(MonoFrame& f, int cx, int cy, int r, bool hot) {
    const int w = std::max(4, r / 9);
    auto p = [r](int percent) { return r * percent / 100; };
    RoundRectRing(f, cx - p(20), cy - p(84), 2 * p(20), p(128), p(20), w);
    Disk(f, cx, cy + p(58), p(34));
    const int top = hot ? cy - p(66) : cy - p(4);
    FillRect(f, cx - p(9), top, 2 * p(9), cy + p(58) - top);
    if (hot) {
        for (int deg : {-60, -20, 20, 60}) Ray(f, cx + p(68), cy - p(30), deg, p(20), p(42), true);
    } else {
        Sparkle(f, cx + p(68), cy - p(38), p(20));
        Sparkle(f, cx + p(68), cy + p(14), p(12));
    }
}

void Snowflake(MonoFrame& f, int cx, int cy, int r) {
    const int w = std::max(4, r / 10);
    for (int deg : {0, 60, 120}) {
        Ray(f, cx, cy, deg, 0, r * 86 / 100, true);
        Ray(f, cx, cy, deg + 180, 0, r * 86 / 100, true);
    }
    for (int deg : {0, 60, 120, 180, 240, 300}) {
        const double a = deg * kPi / 180.0;
        const int tx = cx + static_cast<int>(std::lround(r * 0.58 * std::cos(a)));
        const int ty = cy + static_cast<int>(std::lround(r * 0.58 * std::sin(a)));
        Disk(f, tx, ty, w + 2);
    }
}

// Plump child figure: standing still (Statue) or dancing with raised arms and motion arcs.
void StickFigure(MonoFrame& f, int cx, int cy, int r, bool dance) {
    const int w = std::max(5, r / 8);
    auto p = [r](int percent) { return r * percent / 100; };
    Disk(f, cx, cy - p(60), p(24));
    FillRoundRect(f, cx - p(16), cy - p(34), 2 * p(16), p(56), p(10));
    if (dance) {
        Stroke(f, cx - p(10), cy - p(24), cx - p(52), cy - p(46), w);
        Stroke(f, cx + p(10), cy - p(24), cx + p(54), cy - p(10), w);
        Stroke(f, cx - p(6), cy + p(20), cx - p(40), cy + p(74), w + 1);
        Stroke(f, cx + p(6), cy + p(20), cx + p(48), cy + p(58), w + 1);
        // Side motion arcs clear of the head & arms (never resembling horns).
        Arc(f, cx - p(54), cy + p(12), p(24), p(38), 140, 215, std::max(3, w - 1));
        Arc(f, cx + p(56), cy + p(12), p(24), p(38), -35, 40, std::max(3, w - 1));
    } else {
        Stroke(f, cx - p(12), cy - p(24), cx - p(38), cy + p(18), w);
        Stroke(f, cx + p(12), cy - p(24), cx + p(38), cy + p(18), w);
        Stroke(f, cx - p(8), cy + p(20), cx - p(24), cy + p(82), w + 1);
        Stroke(f, cx + p(8), cy + p(20), cx + p(24), cy + p(82), w + 1);
    }
}

void ClockFace(MonoFrame& f, int cx, int cy, int r, int hour24, bool half) {
    const int w = std::max(4, r / 10);
    auto p = [r](int percent) { return r * percent / 100; };
    Ring(f, cx, cy, p(74), p(74), w);
    for (int k = 0; k < 12; ++k) {
        const double a = k * 30 * kPi / 180.0;
        const bool major = k % 3 == 0;
        Stroke(f, cx + static_cast<int>(std::lround(p(major ? 50 : 58) * std::sin(a))),
               cy - static_cast<int>(std::lround(p(major ? 50 : 58) * std::cos(a))),
               cx + static_cast<int>(std::lround(p(66) * std::sin(a))),
               cy - static_cast<int>(std::lround(p(66) * std::cos(a))),
               major ? w : std::max(3, w - 1));
    }
    const double hour_deg = ((hour24 % 12) + (half ? 0.5 : 0.0)) * 30.0;
    const double ha = hour_deg * kPi / 180.0;
    Stroke(f, cx, cy, cx + static_cast<int>(std::lround(p(38) * std::sin(ha))),
           cy - static_cast<int>(std::lround(p(38) * std::cos(ha))), w + 2);
    // Minute hand: 12 for o'clock, 6 for half past.
    Stroke(f, cx, cy, cx, cy + (half ? p(54) : -p(54)), w);
    Disk(f, cx, cy, w + 2);
    // The sun or the moon tells morning from evening.
    const bool day = hour24 >= 6 && hour24 < 18;
    if (day) {
        Disk(f, cx + p(86), cy - p(68), p(16));
        for (int deg = 0; deg < 360; deg += 60) Ray(f, cx + p(86), cy - p(68), deg, p(21), p(30), true);
    } else {
        Moon(f, cx + p(84), cy - p(68), p(22), true);
    }
}

void SmallShape(MonoFrame& f, int shape, int cx, int cy, int r) {
    GameArtIcon(f, kPlayShapeArt[shape % 5], cx, cy, r);
}

void SideObjectIcon(MonoFrame& f, int shape, int cx, int cy, int r) {
    static const uint16_t kSideArt[8] = {1, 2, 3, 4, 5, 401, 41, 554};
    GameArtIcon(f, kSideArt[shape & 7], cx, cy, r);
}

void PlayArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    if (ThinkingLevelArtValid(art)) {
        DrawThinkingLevelIcon(f, art, cx, cy, r);
        return;
    }
    if (BrainArtV10Icon(f, art, cx, cy, r)) return;
    const int w = std::max(4, r / 9);
    auto p = [r](int percent) { return r * percent / 100; };
    if (PlayPatternArtValid(art)) {
        const int rx = CardWideRx(r);
        auto px_p = [rx](int pct) { return rx * pct / 100; };
        const int type = (art >> 9) & 3, a = (art >> 6) & 7, b = (art >> 3) & 7, c = art & 7;
        int seq[6], n = 0;
        if (type == 0) { seq[n++] = a; seq[n++] = b; seq[n++] = a; seq[n++] = b; }
        else if (type == 1) { seq[n++] = a; seq[n++] = a; seq[n++] = b; seq[n++] = a; seq[n++] = a; }
        else if (type == 2) { seq[n++] = a; seq[n++] = b; seq[n++] = c; seq[n++] = a; seq[n++] = b; }
        else { seq[n++] = a; seq[n++] = b; seq[n++] = b; seq[n++] = a; seq[n++] = b; }  // ABBAB? -> B
        const int total = n + 1;
        const int step = total <= 5 ? px_p(38) : px_p(31);
        const int sr = total <= 5 ? std::min(px_p(18), p(29)) : std::min(px_p(15), p(25));
        for (int i = 0; i < total; ++i) {
            const int x = cx + (2 * i - (total - 1)) * step / 2;
            if (i < n) SmallShape(f, seq[i], x, cy, sr);
            else QuestionMark(f, x, cy - p(4), std::min(px_p(14), p(20)), w);
        }
        return;
    }
    if (PlaySpotArtValid(art)) {
        const int rx = CardWideRx(r);
        auto px_p = [rx](int pct) { return rx * pct / 100; };
        const int s[3] = {(art >> 8) & 3, (art >> 6) & 3, (art >> 4) & 3};
        const int idx = (art >> 2) & 3, delta = art & 3;
        const int step = px_p(62);
        const int sr = std::min(px_p(26), p(33));
        for (int row = 0; row < 2; ++row) {
            for (int i = 0; i < 3; ++i) {
                int shape = s[i];
                if (row == 1 && i == idx) shape = (s[i] + 1 + delta) % 4;
                SmallShape(f, shape, cx + (i - 1) * step, cy + (row ? 1 : -1) * p(48), sr);
            }
        }
        Stroke(f, cx - px_p(88), cy, cx + px_p(88), cy, std::max(3, w - 1));
        return;
    }
    if (PlaySizedArtValid(art)) {
        static const int kScale[3] = {38, 64, 92};
        SmallShape(f, (art >> 2) & 63, cx, cy, p(kScale[art & 3]));
        return;
    }
    if (PlayRankArtValid(art)) {
        static const int kScale[3] = {34, 56, 78};
        const int rx = CardWideRx(r);
        auto px_p = [rx](int pct) { return rx * pct / 100; };
        const int shape = (art >> 3) & 31, hidden = art & 3;
        const bool desc = (art & 4) != 0;
        const int step = px_p(62);
        for (int i = 0; i < 3; ++i) {
            const int x = cx + (i - 1) * step;
            if (i == hidden) QuestionMark(f, x, cy - p(4), p(25), w + 1);
            else SmallShape(f, shape, x, cy, std::min(px_p(30), p(kScale[desc ? 2 - i : i])));
        }
        return;
    }
    if (PlayClockArtValid(art)) {
        ClockFace(f, cx - p(10), cy + p(6), r, (art >> 1) & 31, (art & 1) != 0);
        return;
    }
    if (PlayShadowArtValid(art)) {
        GameArtIcon(f, PlayShadowBase(art), cx, cy, r);
        DitherSquare(f, cx, cy, r);
        return;
    }
    if (PlayTreeArtValid(art)) {
        const int fruit = art & 7;
        Blob(f, cx, cy - p(30), p(72), p(56), w);
        FillRoundRect(f, cx - p(13), cy + p(16), 2 * p(13), p(52), p(4));
        for (int k = 0; k < fruit; ++k)
            Disk(f, cx + (2 * k - (fruit - 1)) * p(18), cy + p(80), p(13));
        Disk(f, cx - p(24), cy - p(36), p(9));
        Disk(f, cx + p(26), cy - p(24), p(9));
        return;
    }
    if (PlayArrowArtValid(art)) {
        const int side = (art >> 3) & 31, shape = art & 7;
        if (side == 2) {  // down: the middle
            Stroke(f, cx, cy - p(84), cx, cy - p(20), w + 3);
            FillTriangle(f, cx - p(28), cy - p(28), cx + p(28), cy - p(28), cx, cy + p(4));
        } else {
            const int d = side == 0 ? -1 : 1;
            Stroke(f, cx - d * p(58), cy - p(46), cx + d * p(32), cy - p(46), w + 3);
            FillTriangle(f, cx + d * p(68), cy - p(46), cx + d * p(28), cy - p(76),
                         cx + d * p(28), cy - p(16));
        }
        SideObjectIcon(f, shape, cx, cy + p(44), p(38));
        return;
    }
    if (PlaySideArtValid(art)) {
        const int rx = CardWideRx(r);
        auto px_p = [rx](int pct) { return rx * pct / 100; };
        const int side = (art >> 3) & 31, shape = art & 7;
        RoundRectRing(f, cx - px_p(86), cy - p(54), 2 * px_p(86), p(108), p(20), w);
        SideObjectIcon(f, shape, cx + (side - 1) * px_p(52), cy, std::min(px_p(30), p(40)));
        return;
    }
    if (PlayDiceArtValid(art)) {
        RoundRectRing(f, cx - p(82), cy - p(82), 2 * p(82), 2 * p(82), p(24), w + 1);
        DiceDots(f, art & 7, cx, cy, p(70));
        return;
    }
    switch (static_cast<PlayArt>(art)) {
        case PlayArt::Apple:
            Disk(f, cx, cy + p(14), p(70));
            Stroke(f, cx, cy - p(52), cx + p(8), cy - p(86), w);
            FillEllipse(f, cx + p(32), cy - p(72), p(26), p(12));
            break;
        case PlayArt::Carrot:
            FillTriangle(f, cx - p(36), cy - p(46), cx + p(36), cy - p(46), cx, cy + p(88));
            for (int k = -1; k <= 1; ++k)
                Stroke(f, cx + k * p(6), cy - p(46), cx + k * p(30), cy - p(88), w);
            Stroke(f, cx - p(20), cy - p(14), cx + p(12), cy - p(14), std::max(3, w / 2), false);
            Stroke(f, cx - p(12), cy + p(20), cx + p(8), cy + p(20), std::max(3, w / 2), false);
            break;
        case PlayArt::Cake:
            FillRoundRect(f, cx - p(82), cy + p(10), 2 * p(82), p(58), p(10));
            FillRoundRect(f, cx - p(58), cy - p(32), 2 * p(58), p(46), p(8));
            Stroke(f, cx - p(80), cy + p(34), cx + p(80), cy + p(34), 4, false);
            Stroke(f, cx, cy - p(32), cx, cy - p(66), w);
            FillEllipse(f, cx, cy - p(76), p(10), p(14));
            break;
        case PlayArt::Bread:
            FillRoundRect(f, cx - p(88), cy - p(46), 2 * p(88), p(92), p(38));
            for (int k = -1; k <= 1; ++k)
                Stroke(f, cx + k * p(36) - p(10), cy - p(20), cx + k * p(36) + p(10), cy + p(10),
                       4, false);
            break;
        case PlayArt::Shoe:
            FillRoundRect(f, cx - p(88), cy + p(10), 2 * p(88), p(42), p(16));
            FillRoundRect(f, cx - p(88), cy - p(52), p(84), p(74), p(20));
            Stroke(f, cx - p(62), cy - p(28), cx - p(24), cy - p(28), 4, false);
            Stroke(f, cx - p(62), cy - p(10), cx - p(24), cy - p(10), 4, false);
            break;
        case PlayArt::Hat:
            FillEllipse(f, cx, cy + p(38), p(90), p(18));
            FillRoundRect(f, cx - p(52), cy - p(56), 2 * p(52), p(96), p(24));
            Stroke(f, cx - p(50), cy + p(8), cx + p(50), cy + p(8), 4, false);
            break;
        case PlayArt::Cup:
            FillRoundRect(f, cx - p(58), cy - p(50), 2 * p(58), p(110), p(18));
            FillRoundRect(f, cx - p(42), cy - p(36), 2 * p(42), p(60), p(10), false);
            Ring(f, cx + p(68), cy + p(2), p(28), p(34), w);
            break;
        case PlayArt::Rabbit:
            RabbitIcon(f, cx, cy, r);
            break;
        case PlayArt::Duck:
            DuckIcon(f, cx, cy, r);
            break;
        case PlayArt::BabyCat: case PlayArt::BabyDog: case PlayArt::BabyBird:
            DrawGameSpriteV19(f, art, cx, cy + p(14), p(82));
            Sparkle(f, cx + p(62), cy - p(56), p(16));
            break;
        case PlayArt::BabyFish: case PlayArt::BabyRabbit: case PlayArt::BabyDuck:
            AnimalIcon(f, art - static_cast<int>(PlayArt::BabyCat), cx, cy + p(20), p(72));
            Sparkle(f, cx + p(62), cy - p(56), p(16));
            break;
        case PlayArt::EatYes:
            EatFace(f, cx, cy, r, true);
            break;
        case PlayArt::EatNo:
            EatFace(f, cx, cy, r, false);
            break;
        case PlayArt::Eat:
            FillEllipse(f, cx, cy + p(8), p(84), p(62));
            FillRect(f, cx - p(88), cy - p(64), 2 * p(88), p(72), false);
            Stroke(f, cx - p(34), cy - p(74), cx + p(44), cy - p(10), w + 1);
            Stroke(f, cx - p(16), cy - p(78), cx + p(60), cy - p(18), w + 1);
            break;
        case PlayArt::Sleep:
            Moon(f, cx - p(18), cy + p(8), p(66), true);
            LetterZ(f, cx + p(32), cy - p(62), p(28), w);
            LetterZ(f, cx + p(60), cy - p(88), p(18), std::max(3, w - 1));
            break;
        case PlayArt::Play:
            GameBall(f, cx - p(10), cy + p(8), p(70));
            Sparkle(f, cx + p(62), cy - p(56), p(20));
            Sparkle(f, cx + p(74), cy - p(10), p(12));
            break;
        case PlayArt::Bath:
            FillRoundRect(f, cx - p(88), cy - p(4), 2 * p(88), p(60), p(24));
            Stroke(f, cx - p(64), cy + p(56), cx - p(64), cy + p(78), w + 1);
            Stroke(f, cx + p(64), cy + p(56), cx + p(64), cy + p(78), w + 1);
            Ring(f, cx - p(42), cy - p(36), p(20), p(20), std::max(4, w - 1));
            Ring(f, cx + p(10), cy - p(56), p(14), p(14), std::max(3, w - 1));
            Ring(f, cx + p(48), cy - p(32), p(18), p(18), std::max(4, w - 1));
            break;
        case PlayArt::Tshirt:
            FillRoundRect(f, cx - p(48), cy - p(46), 2 * p(48), p(116), p(8));
            FillTriangle(f, cx - p(48), cy - p(46), cx - p(92), cy - p(6), cx - p(48), cy + p(18));
            FillTriangle(f, cx + p(48), cy - p(46), cx + p(92), cy - p(6), cx + p(48), cy + p(18));
            Disk(f, cx, cy - p(50), p(20), false);
            break;
        case PlayArt::Scarf:
            FillRoundRect(f, cx - p(86), cy - p(48), 2 * p(86), p(48), p(24));
            FillRect(f, cx + p(18), cy - p(4), p(40), p(86));
            for (int k = 0; k < 3; ++k)
                Stroke(f, cx + p(18), cy + p(20) + k * p(22), cx + p(58), cy + p(20) + k * p(22), 4,
                       false);
            break;
        case PlayArt::Umbrella:
            Disk(f, cx, cy - p(8), p(86));
            FillRect(f, cx - p(90), cy - p(8), 2 * p(90), p(92), false);
            Stroke(f, cx, cy - p(8), cx, cy + p(68), w + 1);
            Arc(f, cx - p(16), cy + p(68), p(16), p(16), 0, 180, w + 1);
            break;
        case PlayArt::Gloves:
            FillRoundRect(f, cx - p(48), cy - p(12), 2 * p(48), p(64), p(16));
            for (int k = 0; k < 4; ++k)
                FillRoundRect(f, cx - p(48) + k * p(25), cy - p(68) + (k == 1 || k == 2 ? 0 : p(10)),
                              p(21), p(72), p(10));
            FillEllipse(f, cx + p(58), cy + p(14), p(22), p(16));
            FillRect(f, cx - p(50), cy + p(46), 2 * p(50), p(28));
            Stroke(f, cx - p(50), cy + p(54), cx + p(50), cy + p(54), 4, false);
            break;
        case PlayArt::Sunglasses:
            for (int side : {-1, 1}) FillEllipse(f, cx + side * p(46), cy + p(4), p(40), p(32));
            Stroke(f, cx - p(12), cy, cx + p(12), cy, w + 1);
            Stroke(f, cx - p(82), cy - p(6), cx - p(92), cy - p(28), w);
            Stroke(f, cx + p(82), cy - p(6), cx + p(92), cy - p(28), w);
            break;
        case PlayArt::Sun:
            Disk(f, cx, cy, p(50));
            for (int deg = 0; deg < 360; deg += 45) Ray(f, cx, cy, deg, p(62), p(90), true);
            break;
        case PlayArt::Snow:
            Snowflake(f, cx, cy, r);
            break;
        case PlayArt::Rain:
            Cloud(f, cx, cy - p(30), std::max(2, r / 13), true);
            for (int k = -2; k <= 2; ++k)
                Stroke(f, cx + k * p(32), cy + p(30), cx + k * p(32) - p(12), cy + p(68), w);
            break;
        case PlayArt::ThermoHot:
            Thermometer(f, cx - p(10), cy, r, true);
            break;
        case PlayArt::ThermoCold:
            Thermometer(f, cx - p(10), cy, r, false);
            break;
        case PlayArt::Dots6:
            DiceDots(f, 6, cx, cy, r);
            break;
        case PlayArt::Dots7:
            TenFrameDots(f, 7, cx, cy, r);
            break;
        case PlayArt::Dots8:
            TenFrameDots(f, 8, cx, cy, r);
            break;
        case PlayArt::Dots9:
            TenFrameDots(f, 9, cx, cy, r);
            break;
        case PlayArt::Dots10:
            TenFrameDots(f, 10, cx, cy, r);
            break;
        case PlayArt::Blocks6:
            TenFrameBlocks(f, 6, cx, cy, r);
            break;
        case PlayArt::Blocks7:
            TenFrameBlocks(f, 7, cx, cy, r);
            break;
        case PlayArt::Blocks8:
            TenFrameBlocks(f, 8, cx, cy, r);
            break;
        case PlayArt::Blocks9:
            TenFrameBlocks(f, 9, cx, cy, r);
            break;
        case PlayArt::Blocks10:
            TenFrameBlocks(f, 10, cx, cy, r);
            break;
        case PlayArt::ShakeMe:
            RoundRectRing(f, cx - p(40), cy - p(74), 2 * p(40), 2 * p(74), p(16), w + 1);
            Disk(f, cx, cy + p(54), p(8));
            for (int side : {-1, 1}) {
                Arc(f, cx + side * p(66), cy, p(20), p(48), side < 0 ? 100 : -80,
                    side < 0 ? 260 : 80, w);
                Arc(f, cx + side * p(88), cy, p(20), p(32), side < 0 ? 110 : -70,
                    side < 0 ? 250 : 70, w);
            }
            break;
        case PlayArt::Tree:
            Blob(f, cx, cy - p(30), p(72), p(56), w);
            FillRoundRect(f, cx - p(13), cy + p(16), 2 * p(13), p(62), p(4));
            break;
        case PlayArt::Pos1: case PlayArt::Pos2: case PlayArt::Pos3: {
            const int rx = CardWideRx(r);
            const int mark = art - static_cast<int>(PlayArt::Pos1);
            for (int i = 0; i < 3; ++i) {
                const int x = cx + (i - 1) * (rx * 60 / 100);
                if (i == mark) Disk(f, x, cy, p(30));
                else Ring(f, x, cy, p(30), p(30), w);
            }
            break;
        }
        case PlayArt::Statue:
            StickFigure(f, cx, cy, r, false);
            break;
        case PlayArt::Dance:
            StickFigure(f, cx, cy, r, true);
            break;
        case PlayArt::Moon:
            Moon(f, cx - p(10), cy + p(2), p(76), true);
            Sparkle(f, cx + p(60), cy - p(52), p(20));
            Sparkle(f, cx + p(74), cy + p(22), p(12));
            break;
        default:
            break;
    }
}

// ---- Boards of the non-card games (below GameScene's question area) ----

constexpr int kPlayRailTop = 300;  // a few px under SceneComposer::kGameRailTop

// Memory flip: cards face down (solid with a dot), face up (the picture),
// matched (the picture with a ring); the dial cursor is a thick frame.
void MemoryBoard(MonoFrame& f, const GameView& g) {
    const int cw = g.cols == 2 ? 204 : g.cols == 3 ? 172 : 148, ch = 76;
    const int gx = g.cols >= 4 ? 18 : 24, gy = 12;
    const int total_w = g.cols * cw + (g.cols - 1) * gx;
    const int x0 = 400 - total_w / 2, y0 = kPlayRailTop + 6;
    for (int i = 0; i < g.cols * g.rows; ++i) {
        const int x = x0 + (i % g.cols) * (cw + gx), y = y0 + (i / g.cols) * (ch + gy);
        const uint8_t cell = g.cells[i];
        const bool up = (cell & 0x80) || (cell & 0x40);
        if (up) {
            RoundRectRing(f, x, y, cw, ch, 18, (cell & 0x40) ? 8 : 5);
            GameArtIcon(f, kMemoryFaceArt[(cell & 0x1F) - 1], x + cw / 2, y + ch / 2, 35);
        } else {
            FillRoundRect(f, x, y, cw, ch, 18);
            Disk(f, x + cw / 2, y + ch / 2, 9, false);
        }
        if (i == g.cursor && !(cell & 0x40))
            RoundRectRing(f, x - 8, y - 6, cw + 16, ch + 12, 22, 6);
    }
}

// Tilt maze: the walls as lines, TuanTuan (a small cat) and the carrot.
void MazeBoard(MonoFrame& f, const GameView& g) {
    const int cell = 176 / g.rows;  // 58 px for 3 rows, 44 px for 4 rows
    const int x0 = 400 - g.cols * cell / 2, y0 = kPlayRailTop + 2;
    for (int i = 0; i < g.cols * g.rows; ++i) {
        const int x = x0 + (i % g.cols) * cell, y = y0 + (i / g.cols) * cell;
        const uint8_t open = g.cells[i];
        if (!(open & 1)) Stroke(f, x, y, x + cell, y, 5);
        if (!(open & 2)) Stroke(f, x + cell, y, x + cell, y + cell, 5);
        if (!(open & 4)) Stroke(f, x, y + cell, x + cell, y + cell, 5);
        if (!(open & 8)) Stroke(f, x, y, x, y + cell, 5);
    }
    auto centre = [&](int idx, int* cx, int* cy) {
        *cx = x0 + (idx % g.cols) * cell + cell / 2;
        *cy = y0 + (idx / g.cols) * cell + cell / 2;
    };
    int cx, cy;
    centre(g.goal, &cx, &cy);
    GameArtIcon(f, static_cast<uint16_t>(PlayArt::Carrot), cx, cy, cell * 40 / 100);
    centre(g.pos, &cx, &cy);
    const int k = cell / 4;
    Disk(f, cx, cy + 2, k + 4);
    FillTriangle(f, cx - k - 3, cy - 2, cx - k / 2, cy - k - 10, cx - 1, cy - 6);
    FillTriangle(f, cx + k + 3, cy - 2, cx + k / 2, cy - k - 10, cx + 1, cy - 6);
    Disk(f, cx - k / 2 - 1, cy, 3, false);
    Disk(f, cx + k / 2 + 1, cy, 3, false);
}

// Wooden man: three seconds as three discs that fill while holding still.
void StatueBoard(MonoFrame& f, const GameView& g) {
    for (int i = 0; i < 3; ++i) {
        const int x = 290 + i * 110, y = 392;
        if (i < g.count) Disk(f, x, y, 34);
        else Ring(f, x, y, 34, 34, 7);
    }
}

// Day and night: a night sky strip (stars) or a day strip (sun, cloud, ground).
void SkyBoard(MonoFrame& f, const GameView& g) {
    if (g.night) {
        FillRoundRect(f, 110, kPlayRailTop + 12, 580, 154, 28);
        Sparkle(f, 210, 360, 15, false);
        Sparkle(f, 326, 404, 10, false);
        Sparkle(f, 476, 350, 14, false);
        Sparkle(f, 590, 410, 10, false);
        Moon(f, 400, 386, 40, false);
    } else {
        RoundRectRing(f, 110, kPlayRailTop + 12, 580, 154, 28, 6);
        Disk(f, 246, 372, 32);
        for (int deg = 0; deg < 360; deg += 45) Ray(f, 246, 372, deg, 42, 58, true);
        Cloud(f, 476, 366, 4, true);
        Stroke(f, 144, 442, 656, 442, 6);
    }
}

void PlayBoard(MonoFrame& f, const GameView& g) {
    switch (g.play) {
        case 3: MemoryBoard(f, g); break;
        case 4: MazeBoard(f, g); break;
        case 6: StatueBoard(f, g); break;
        case 7: SkyBoard(f, g); break;
        default: break;
    }
}
