// V9-3B Rhythm Band scene & V9-3BC SoundArt icons (706..712).
// Included by scene_model.cc inside its anonymous namespace; pure 1-bit vector
// primitives only, clear of SceneComposer::InStatusBox and bottom corner boxes.

void DrumArtIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    // Two crossed drumsticks above the drum head.
    Stroke(f, cx - p(66), cy - p(78), cx - p(8), cy - p(24), w);
    Disk(f, cx - p(6), cy - p(22), std::max(4, p(10)));
    Stroke(f, cx + p(66), cy - p(78), cx + p(8), cy - p(24), w);
    Disk(f, cx + p(6), cy - p(22), std::max(4, p(10)));
    // Drum body + oval head + zigzag lacing.
    FillRoundRect(f, cx - p(68), cy - p(10), 2 * p(68), p(78), p(12));
    FillRect(f, cx - p(58), cy + p(4), 2 * p(58), p(52), false);
    FillEllipse(f, cx, cy - p(10), p(68), p(20), false);
    Ring(f, cx, cy - p(10), p(68), p(20), w);
    for (int k = -2; k <= 1; ++k) {
        const int x0 = cx + k * p(26), x1 = cx + (k + 1) * p(26);
        Stroke(f, x0, cy + p(8), (x0 + x1) / 2, cy + p(54), std::max(2, w - 1));
        Stroke(f, (x0 + x1) / 2, cy + p(54), x1, cy + p(8), std::max(2, w - 1));
    }
}

void MaracaArtIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    // Tilted shaker bulb, striped band, handle and shake arcs.
    Stroke(f, cx - p(10), cy + p(18), cx - p(46), cy + p(80), std::max(5, p(16)));
    Disk(f, cx - p(48), cy + p(82), std::max(4, p(11)));
    FillEllipse(f, cx + p(10), cy - p(20), p(46), p(54));
    FillRect(f, cx - p(34), cy - p(26), p(88), p(12), false);
    Disk(f, cx - p(8), cy - p(44), std::max(2, p(7)), false);
    Disk(f, cx + p(24), cy - p(42), std::max(2, p(7)), false);
    Disk(f, cx + p(12), cy + p(6), std::max(2, p(7)), false);
    Arc(f, cx + p(10), cy - p(20), p(66), p(66), -55, 25, w);
    Arc(f, cx + p(10), cy - p(20), p(66), p(66), 135, 215, w);
}

void HornArtIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    // Mouthpiece, tubing, three valves and flared bell with sound arcs.
    FillRect(f, cx - p(80), cy - p(8), p(18), p(16));
    Stroke(f, cx - p(64), cy, cx + p(20), cy, std::max(4, p(12)));
    RoundRectRing(f, cx - p(42), cy + p(2), p(54), p(28), p(10), w);
    for (int k = -1; k <= 1; ++k) {
        const int vx = cx - p(16) + k * p(16);
        Stroke(f, vx, cy - p(28), vx, cy, std::max(3, w));
        Disk(f, vx, cy - p(30), std::max(3, p(7)));
    }
    FillTriangle(f, cx + p(12), cy - p(8), cx + p(60), cy - p(44), cx + p(60), cy + p(44));
    for (int k = 1; k <= 2; ++k)
        Arc(f, cx + p(58), cy, p(18) * k, p(22) * k, -42, 42, std::max(2, w - 1));
}

void BellArtIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    Ring(f, cx, cy - p(68), p(14), p(14), w);
    Disk(f, cx, cy - p(16), p(48));
    FillTriangle(f, cx - p(48), cy - p(12), cx - p(70), cy + p(42), cx + p(70), cy + p(42));
    FillTriangle(f, cx - p(48), cy - p(12), cx + p(48), cy - p(12), cx + p(70), cy + p(42));
    FillRoundRect(f, cx - p(76), cy + p(34), 2 * p(76), p(18), p(8));
    Stroke(f, cx - p(44), cy + p(24), cx + p(44), cy + p(24), std::max(2, w - 1), false);
    Disk(f, cx, cy + p(60), p(16));
    Arc(f, cx, cy - p(6), p(76), p(60), -35, 25, w);
    Arc(f, cx, cy - p(6), p(76), p(60), 155, 215, w);
}

void XylophoneArtIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 12);
    // Rails behind five graduated tone bars, plus a mallet above.
    Stroke(f, cx - p(78), cy - p(20), cx + p(78), cy - p(8), w);
    Stroke(f, cx - p(78), cy + p(46), cx + p(78), cy + p(34), w);
    for (int i = 0; i < 5; ++i) {
        const int bx = cx - p(64) + i * p(32);
        const int bh = p(88) - i * p(10);
        const int by = cy + p(12) - bh / 2;
        FillRoundRect(f, bx - p(11), by, p(22), bh, p(5));
        Disk(f, bx, by + p(12), std::max(2, p(4)), false);
        Disk(f, bx, by + bh - p(12), std::max(2, p(4)), false);
    }
    Stroke(f, cx - p(40), cy - p(76), cx + p(18), cy - p(46), w);
    Disk(f, cx + p(24), cy - p(44), std::max(4, p(11)));
}

void AnimalSoundCardIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    CatHead(f, cx - p(22), cy + p(18), r * 78 / 165, Emotion::Happy);
    for (int k = 1; k <= 3; ++k)
        Arc(f, cx + p(26), cy - p(6), p(18) * k, p(22) * k, -42, 42, std::max(2, w - (k == 3)));
}

void VehicleSoundCardIcon(MonoFrame& f, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    FillRoundRect(f, cx - p(82), cy + p(4), p(128), p(38), p(10));
    FillRoundRect(f, cx - p(56), cy - p(28), p(76), p(38), p(10));
    FillRect(f, cx - p(44), cy - p(20), p(24), p(18), false);
    FillRect(f, cx - p(12), cy - p(20), p(22), p(18), false);
    for (int wx : {cx - p(50), cx + p(14)}) {
        Disk(f, wx, cy + p(44), p(18));
        Disk(f, wx, cy + p(44), p(7), false);
    }
    for (int k = 1; k <= 2; ++k)
        Arc(f, cx + p(48), cy - p(6), p(18) * k, p(22) * k, -42, 42, w);
}

void RhythmScene(MonoFrame& f, const GameView& g) {
    constexpr int kCardX = 336, kCardY = 34, kCardW = 292, kCardH = 244;
    const uint8_t phase = g.sa;  // 1 Demo, 2 Listen, 3 Cheer
    const uint8_t beats = std::max<uint8_t>(2, std::min<uint8_t>(g.sb, 4));
    const uint8_t mask = g.sc;
    const bool cheer = phase == 3 || g.feedback == GameFeedback::Right;
    const bool listen = phase == 2;

    const Emotion emotion = cheer                                  ? Emotion::Happy
                            : listen                               ? Emotion::Listening
                            : g.feedback == GameFeedback::TryAgain ? Emotion::Curious
                                                                   : Emotion::Speaking;
    const Eyes eyes = cheer ? Eyes::Laugh : Eyes::ByEmotion;
    const HalfBodyPose body_pose = cheer    ? HalfBodyPose::CheerUp
                                   : listen ? HalfBodyPose::CupEar
                                            : HalfBodyPose::PointRight;
    const int head_x = 150;
    const int head_y = cheer ? 172 : 166;
    HalfBodyBehind(f, head_x, head_y, 62, body_pose);
    CatHead(f, head_x, head_y, 62, emotion, eyes);
    HalfBodyFront(f, head_x, head_y, 62, body_pose);
    // Band headband across TuanTuan's forehead (stays well below y = 40).
    Stroke(f, head_x - 42, head_y - 44, head_x + 42, head_y - 44, 6);
    Disk(f, head_x + 46, head_y - 40, 6);

    if (cheer) {
        Heart(f, 52, 64, 22);
        Heart(f, 254, 54, 16);
        Sparkle(f, 276, 150, 14);
    } else if (listen) {
        // Listening arcs around TuanTuan's left ear too ("now your turn!").
        Arc(f, head_x - 66, head_y - 26, 22, 26, 140, 220, 4);
        if (g.sd) QuestionMark(f, 274, 84, 18, 6);
    } else {
        // Demo: musical notes floating beside TuanTuan while she plays.
        NoteIcon(f, 276, 92, 26);
        Sparkle(f, 56, 92, 12);
    }

    // Pattern card: draws the 2..4 drum / shaker beats in sequence, with a bold
    // 22x22 companion hint in the top-centre safe band above the card.
    DrawCardPlate(f, kCardX, kCardY, kCardW, kCardH, 26, 4, 4, 4);
    DrawTopSafeHintZh(f, 482, 3,
                      cheer    ? "节奏跟得真棒"
                      : listen ? "按拨轮或轻摇跟拍"
                               : "先听团团打节奏",
                      1);
    const int pitch = beats == 2 ? 116 : beats == 3 ? 84 : 64;
    const int icon_r = beats == 2 ? 42 : beats == 3 ? 34 : 27;
    const int x0 = 482 - (beats - 1) * pitch / 2;
    for (uint8_t i = 0; i < beats; ++i) {
        const int bx = x0 + i * pitch;
        const bool shaker = ((mask >> i) & 1u) != 0;
        if (shaker) MaracaArtIcon(f, bx, 146, icon_r);
        else DrumArtIcon(f, bx, 146, icon_r);
        if (cheer) Disk(f, bx, 228, 8);
        else Ring(f, bx, 228, 8, 8, 3);
    }

    // Round progress dots grouped at x = 668 beside the question card (40 px gap),
    // leaving ample breathing room before the (754, 86) action hint badge.
    const int total_rounds = std::min<int>(g.rounds ? g.rounds : 3, 5);
    for (int i = 0; i < total_rounds; ++i) {
        const int x = 668, y = 64 + i * 44;
        if (i + 1 < g.round) {
            Disk(f, x, y, 12);
        } else if (i + 1 == g.round) {
            Ring(f, x, y, 14, 14, 4);
            Disk(f, x, y, 5);
        } else {
            Ring(f, x, y, 9, 9, 3);
        }
    }

    // Rail area below kGameRailTop (y >= 296): stage drum during Demo, dial
    // press + gentle-shake cue during Listen, celebratory stage during Cheer.
    if (listen) {
        PressCue(f, 400, 388, false);
        MaracaArtIcon(f, 540, 388, 34);
        DrumArtIcon(f, 260, 388, 34);
    } else if (cheer) {
        DrumArtIcon(f, 400, 388, 48);
        Sparkle(f, 290, 368, 16);
        Sparkle(f, 510, 368, 16);
    } else {
        DrumArtIcon(f, 400, 388, 52);
        NoteIcon(f, 300, 376, 24);
        NoteIcon(f, 500, 376, 24);
    }
}
