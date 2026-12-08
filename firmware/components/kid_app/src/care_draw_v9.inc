// V9 care pictures (docs/V9_MENU_DEEPENING_PROPOSAL.md slice 1C), included
// by scene_model.cc next to the V8 care scenes. Everything is drawn from the
// primitives there (no bitmaps); dynamic care cues stay strictly above
// SceneComposer::kGameRailTop and away from the status corner boxes.

// ---- C1: what changes from day to day ----

// Eight places on the care pet's head (CatHead at scale 80), as offsets
// from its centre: mud spots sit on the face, knots on the fur edge.
constexpr int kMudSpots[kCareSpotSlots][2] = {
    {-62, -40}, {62, -40}, {-78, 8}, {78, 8}, {-46, 50}, {46, 50}, {-40, -64}, {40, -64},
};
constexpr int kKnots[kCareSpotSlots][2] = {
    {-92, -30}, {92, -30}, {-100, 22}, {100, 22}, {-72, 64}, {72, 64}, {-56, -76}, {56, -76},
};

// The places of `mask` in bit order, skipping the first `skip` of them
// (already scrubbed / combed out).
template <typename Draw>
void EachSpot(uint16_t mask, uint8_t skip, Draw draw) {
    uint8_t seen = 0;
    for (uint8_t i = 0; i < kCareSpotSlots; ++i) {
        if (!(mask & (1u << i))) continue;
        if (seen++ < skip) continue;
        draw(i);
    }
}

// Bath: a splash of mud per spot still on the face, each with a white knockout halo
// so mud stays crisp even when overlapping dark ear/forehead stripes.
void MudSpots(MonoFrame& f, const CareView& c, int hx, int hy) {
    auto draw_smudge = [&](int x, int y, int rx, int ry) {
        FillEllipse(f, x, y, rx + 2, ry + 2, false);
        Shade(f, x, y, rx, ry, 2);
        Ring(f, x, y, rx, ry, 2);
        Disk(f, x + rx - 1, y - ry + 2, 3);
        Disk(f, x - rx + 2, y + ry - 1, 2);
    };
    if (!c.variant) {
        static const int kClassicSpots[3][2] = {{-58, -32}, {62, 6}, {42, 46}};
        for (uint8_t i = c.progress; i < 3; ++i) {
            draw_smudge(hx + kClassicSpots[i][0], hy + kClassicSpots[i][1], 11, 7);
        }
        return;
    }
    EachSpot(c.variant, c.progress, [&](uint8_t i) {
        draw_smudge(hx + kMudSpots[i][0], hy + kMudSpots[i][1], 12, 8);
    });
}

void DrawSoapBubble(MonoFrame& f, int cx, int cy, int r, int w = 4) {
    Disk(f, cx, cy, r, false);
    Ring(f, cx, cy, r, r, w);
    Arc(f, cx, cy, std::max(3, r * 58 / 100), std::max(3, r * 58 / 100), 200, 265,
        std::max(2, w - 1));
}

// Unified V10 bath composition: TuanTuan sits happily inside a foam-filled
// clawfoot bathtub (centre-left), with mud spots & shake splash cues in phase 0,
// a spraying shower head & sparkles in phase 1, and raised cheer paws when clean.
// All dynamic pixels (mud, bubbles, paws, shower, hearts) stay strictly at y <= 276 < 296.
void DrawBathTubScene(MonoFrame& f, const CareView& c) {
    const bool happy = c.hearts > 0;
    const Emotion emotion = happy ? Emotion::Happy : Emotion::Neutral;
    const Eyes eyes = happy ? Eyes::Laugh : Eyes::ByEmotion;
    constexpr int kTubCx = 356;
    constexpr int kHx = 330, kHy = 158, kScale = 82;

    // 1. Static bath mat under the clawfoot tub.
    Shade(f, kTubCx, 368, 210, 13, 4);
    Ring(f, kTubCx, 368, 210, 13, 2);

    // 2. Raised plush cheer arms behind the head once clean (strictly above kGameRailTop).
    if (happy) {
        for (int side : {-1, 1}) {
            DrawPlushCurve(f, kHx + side * 44, 226,
                           kHx + side * 96, 202,
                           kHx + side * 116, 160,
                           11, 12, 6);
        }
    }

    // 3. Rounded plush shoulders/upper chest & head nestled inside the foam tub.
    constexpr int kChestY = 222, kChestRx = 50, kChestRy = 22;
    constexpr int kShY = 244, kShRx = 72, kShRy = 24, kTorsoW = 6;
    FillEllipse(f, kHx, kChestY, kChestRx + kTorsoW, kChestRy + kTorsoW, true);
    FillEllipse(f, kHx, kShY, kShRx + kTorsoW, kShRy + kTorsoW, true);
    FillTriangle(f, kHx - kChestRx - kTorsoW, kChestY, kHx + kChestRx + kTorsoW, kChestY,
                 kHx - kShRx - kTorsoW, kShY, true);
    FillTriangle(f, kHx + kChestRx + kTorsoW, kChestY, kHx + kShRx + kTorsoW, kShY,
                 kHx - kShRx - kTorsoW, kShY, true);
    FillEllipse(f, kHx, kChestY, kChestRx, kChestRy, false);
    FillEllipse(f, kHx, kShY, kShRx, kShRy, false);
    FillTriangle(f, kHx - kChestRx, kChestY, kHx + kChestRx, kChestY,
                 kHx - kShRx, kShY, false);
    FillTriangle(f, kHx + kChestRx, kChestY, kHx + kShRx, kShY,
                 kHx - kShRx, kShY, false);
    Shade(f, kHx, 240, 34, 14, 3);
    CatHead(f, kHx, kHy, kScale, emotion, eyes);
    Accessories(f, c.worn, 0, kHx, kHy, kScale, /*neck=*/false);
    // Subtle curved collar & tiny round bell peeking above the foam rim.
    if (c.worn[kSlotNeck] == 0) {
        Arc(f, kHx, kHy + 56, 38, 22, 28, 152, 4);
        Disk(f, kHx, kHy + 82, 10, false);
        Ring(f, kHx, kHy + 82, 8, 8, 3);
        Disk(f, kHx, kHy + 84, 2);
    }

    if (!happy && c.phase == 0) {
        MudSpots(f, c, kHx, kHy);
    }

    // 4. Rich billowing foam cloud along the tub rim + floating rubber ducky.
    static const int kFoam[][3] = {
        {198, 246, 22}, {232, 238, 26}, {270, 242, 24}, {312, 246, 22},
        {356, 244, 25}, {398, 240, 27}, {438, 238, 24}, {482, 242, 24}, {514, 248, 20},
        {214, 226, 13}, {252, 224, 15}, {418, 222, 15}, {502, 228, 13},
    };
    for (const auto& fm : kFoam) Disk(f, fm[0], fm[1], fm[2] + 4);
    for (const auto& fm : kFoam) Disk(f, fm[0], fm[1], fm[2], false);

    // Mini rubber ducky companion lifted cleanly above the foam rim with white base halo.
    constexpr int kDx = 472, kDy = 213;
    FillEllipse(f, kDx - 4, kDy + 14, 26, 17, false);
    FillTriangle(f, kDx - 20, kDy + 7, kDx - 31, kDy + 2, kDx - 18, kDy + 16);
    Blob(f, kDx - 4, kDy + 14, 22, 14, 4);
    Arc(f, kDx - 5, kDy + 15, 11, 6, 15, 165, 3);
    Blob(f, kDx + 10, kDy - 4, 13, 13, 4);
    FillTriangle(f, kDx + 20, kDy - 7, kDx + 32, kDy - 3, kDx + 20, kDy + 1);
    Disk(f, kDx + 13, kDy - 7, 3);

    // 5. Rounded clawfoot bathtub body & rolled rim (static across bath steps).
    FillRoundRect(f, kTubCx - 172, 258, 344, 92, 38, false);
    RoundRectRing(f, kTubCx - 172, 258, 344, 92, 38, 7);
    Shade(f, kTubCx, 318, 138, 20, 3);
    Arc(f, kTubCx - 64, 298, 42, 10, 15, 165, 3);
    Arc(f, kTubCx + 58, 304, 42, 10, 15, 165, 3);
    FillRoundRect(f, kTubCx - 190, 246, 380, 24, 12, false);
    RoundRectRing(f, kTubCx - 190, 246, 380, 24, 12, 6);
    for (int side : {-1, 1}) Blob(f, kTubCx + side * 120, 354, 22, 11, 5);

    // 6. TuanTuan's plush arms & paws: resting on the tub rim or cheering up (y <= 274 < 296).
    DrawZhText(f, 26, 56,
               happy          ? "洗得干净香喷喷"
               : c.phase == 1 ? "翻面朝下冲干净"
                              : "轻轻摇晃搓泡泡",
               true, 1, ZhSize::Large);
    if (happy) {
        for (int side : {-1, 1}) {
            FillEllipse(f, kHx + side * 118, 156, 22, 24, false);
            DrawCutePaw(f, kHx + side * 118, 156, 20, 22, 5, /*pads_top=*/true);
        }
        Hearts(f, c.hearts, 580, 74);
        Sparkle(f, 204, 92, 16);
        Sparkle(f, 474, 88, 14);
        Sparkle(f, 574, 156, 12);
        // Clean glistening droplet accents around the ducky & foam.
        DrawSoapBubble(f, 232, 198, 10, 3);
        DrawSoapBubble(f, 526, 192, 9, 3);
        return;
    }

    for (int side : {-1, 1}) {
        DrawPlushCurve(f, kHx + side * 46, 234,
                       kHx + side * 66, 238,
                       kHx + side * 64, 254,
                       9, 9, 5, /*knockout_start=*/true);
        DrawCutePaw(f, kHx + side * 64, 256, 21, 14, 5, /*pads_top=*/false);
    }

    // 7. Phase-specific interactive bath cues (strictly 46 <= y <= 248 < 296).
    if (c.phase == 0) {
        static const int kBubbles[][3] = {
            {216, 174, 20}, {456, 162, 22}, {242, 106, 16}, {434, 98, 18}, {330, 62, 14},
        };
        const uint8_t n_bub = std::min<uint8_t>(c.progress, 5);
        for (uint8_t i = 0; i < n_bub; ++i) {
            DrawSoapBubble(f, kBubbles[i][0], kBubbles[i][1], kBubbles[i][2], 4);
        }
        // Gentle water-shake motion arcs beside the tub.
        for (int side : {-1, 1}) {
            const int a0 = side < 0 ? 135 : -45;
            const int a1 = side < 0 ? 225 : 45;
            Arc(f, kTubCx + side * 194, 196, 18, 30, a0, a1, 4);
            Arc(f, kTubCx + side * 208, 196, 18, 22, a0, a1, 3);
        }
    } else {
        // Phase 1 (rinse): overhead shower head spraying sparkling water streams!
        Arc(f, 606, 88, 36, 28, 180, 360, 7);
        Stroke(f, 642, 88, 642, 148, 7);
        FillTriangle(f, 570, 88, 542, 114, 592, 118);
        Stroke(f, 538, 114, 596, 120, 6);
        for (int row = 0; row < 3; ++row) {
            for (int col = -2; col <= 2; ++col) {
                const int wx = 556 + col * 16 - row * 18;
                const int wy = 136 + row * 32 + (col & 1) * 8;
                FillEllipse(f, wx, wy, 4, 8);
            }
        }
        Sparkle(f, 476, 126, 14);
        Sparkle(f, 212, 120, 12);
    }
}

// Brush: a tangle per knot not combed out yet (one back-and-forth each).
void FurKnots(MonoFrame& f, const CareView& c, int hx, int hy) {
    if (!c.variant) return;
    EachSpot(c.variant, static_cast<uint8_t>(c.progress / 2), [&](uint8_t i) {
        const int x = hx + kKnots[i][0], y = hy + kKnots[i][1];
        Disk(f, x, y, 14, false);
        Ring(f, x, y, 12, 9, 3);
        Stroke(f, x - 12, y - 8, x + 12, y + 8, 3);
        Stroke(f, x - 10, y + 9, x + 10, y - 9, 3);
    });
}

// Tickle (dated): a little TuanTuan on the right with head, belly and feet;
// wavy itch marks beside today's spot and the feather where the dial put
// it. A hit on the most ticklish spot shakes the big head with laughter.
constexpr int kTickleX = 470, kTickleY[3] = {82, 168, 246};

void TickleBody(MonoFrame& f, const CareView& c, int hx, int hy) {
    const uint8_t target = TickleTargetOf(c.variant), feather = TickleFeatherOf(c.variant);
    if (TickleLaughOf(c.variant)) {  // the big laugh: wobble lines around the head
        for (int side : {-1, 1})
            for (int i = 0; i < 2; ++i)
                Arc(f, hx + side * (112 + i * 14), hy - 8, 22, 36, side < 0 ? 150 : -30,
                    side < 0 ? 210 : 30, 5);
    }
    if (c.hearts) return;  // done: the hearts take the right side
    // The little body, top to bottom.
    CatHead(f, kTickleX, kTickleY[0], 30, Emotion::Happy, Eyes::ByEmotion);
    Blob(f, kTickleX, kTickleY[1], 46, 40, 5);
    for (int side : {-1, 1}) Blob(f, kTickleX + side * 26, kTickleY[2], 20, 13, 4);
    // Itch: wavy marks on both sides of the spot (not after the last one).
    if (c.progress < c.goal) {
        const int y = kTickleY[target];
        for (int side : {-1, 1})
            for (int k = 0; k < 2; ++k)
                Arc(f, kTickleX + side * (64 + 12 * k), y, 10, 18, side < 0 ? 120 : -60,
                    side < 0 ? 240 : 60, 3);
    }
    // The feather, pointing at its spot.
    CareArtIcon(f, static_cast<uint16_t>(CareArt::Feather), 620, kTickleY[feather], 40);
    ProgressDots(f, c.progress, c.goal, 640, 272);
}

// ---- C3: TuanTuan grows up (home picture, SittingCat at scale 100) ----
// Drawn around SittingCat at (cx, cy): GrowthBehind first (SittingCat
// covers the inner parts, so only the bigger edges show), GrowthFront
// after it. Stage 0 draws nothing: the V8 picture exactly.

void GrowthBehind(MonoFrame& f, uint8_t stage, int cx, int cy) {
    if (!stage || stage > 3) return;
    // Slightly taller rounded ears as TuanTuan grows.
    const int longer = 5 + 4 * (stage - 1);
    for (int side : {-1, 1}) {
        const int tx = cx + side * 100, ty = cy - 134 - longer;
        FillTriangle(f, cx + side * 118, cy - 10, tx, ty, cx + side * 22, cy - 84);
        Disk(f, tx, ty + 3, 6);
    }
    // Smoothly fuller plush left tail contour matching SittingCat (strictly x >= 248).
    DrawPlushCurve(f, cx - 76, cy + 174,
                   cx - 128, cy + 170,
                   cx - 120, cy + 112 - stage * 4,
                   10 + stage, 15 + stage * 2, 6, /*knockout_start=*/false, /*tabby_tip=*/true);
    // Stage 2+: soft white-filled fluffy flank tufts tucked neatly on the A-line torso.
    if (stage >= 2) {
        for (int side : {-1, 1}) {
            FillEllipse(f, cx + side * 86, cy + 126, 18, 14, false);
            FillEllipse(f, cx + side * 94, cy + 150, 17, 14, false);
            Blob(f, cx + side * 86, cy + 126, 14, 11, 5);
            Blob(f, cx + side * 94, cy + 150, 13, 11, 5);
        }
    }
}

void GrowthFront(MonoFrame& f, uint8_t stage, int cx, int cy) {
    if (stage < 3) return;
    // Captain TuanTuan: neat star emblem with white knockout halo & tiny V-ribbon on chest.
    const int bx = cx + 44, by = cy + 136;
    FillTriangle(f, bx - 12, by + 12, bx - 4, by + 12, bx - 14, by + 30, false);
    FillTriangle(f, bx + 12, by + 12, bx + 4, by + 12, bx + 14, by + 30, false);
    Disk(f, bx, by, 21, false);
    FillTriangle(f, bx - 10, by + 13, bx - 3, by + 13, bx - 11, by + 27);
    FillTriangle(f, bx + 10, by + 13, bx + 3, by + 13, bx + 11, by + 27);
    Disk(f, bx, by, 18, false);
    Ring(f, bx, by, 18, 18, 4);
    FilledStar(f, bx, by + 1, 12);
}

// ---- S4: "a lullaby?" after the diary: the moon is up ----

void BedsongPicture(MonoFrame& f, int px) {
    Moon(f, px - 20, 120, 50, true);
    Sparkle(f, px + 70, 80, 14);
    Sparkle(f, px + 90, 190, 10);
}

// ---- C4: seasonal foods (food pictures 7..9, the FoodIcon size rules) ----

void SeasonalFoodIcon(MonoFrame& f, uint8_t picture, int cx, int cy, int r);

// The feed rail: food 8 is one card id whose picture follows the season
// (CareView::variant). True when this card was drawn here.
bool SeasonalCardIcon(MonoFrame& f, const CareView& c, uint8_t i, int cx, int cy, int r = 72) {
    if (c.kind != CareKind::Feed || c.variant != kFeedVariantMooncake ||
        c.options[i] != static_cast<uint16_t>(CareArt::FestiveTreat))
        return false;
    SeasonalFoodIcon(f, 9, cx, cy, r);
    return true;
}

void SeasonalFoodIcon(MonoFrame& f, uint8_t picture, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(4, r / 9);
    switch (picture) {
        case 7: {  // dumpling: a plump half moon with bold pleats on top
            FillEllipse(f, cx, cy + p(16), p(90), p(56));
            FillEllipse(f, cx, cy + p(26), p(74), p(38), false);
            FillRect(f, cx - p(92), cy + p(20), p(184), p(56), false);
            Arc(f, cx, cy + p(20), p(90), p(56), 180, 360, w);
            Stroke(f, cx - p(90), cy + p(20), cx + p(90), cy + p(20), w);
            for (int k = -2; k <= 2; ++k)
                Stroke(f, cx + k * p(28), cy - p(32) + std::abs(k) * p(8), cx + k * p(24),
                       cy - p(8), w);
            break;
        }
        case 8:  // zongzi: a big leaf triangle tied with a bold cord
            FillTriangle(f, cx, cy - p(78), cx - p(86), cy + p(62), cx + p(86), cy + p(62));
            FillTriangle(f, cx, cy - p(52), cx - p(58), cy + p(44), cx + p(58), cy + p(44), false);
            FillTriangle(f, cx, cy - p(52), cx - p(58), cy + p(44), cx + p(58), cy + p(44), true, 6);
            Stroke(f, cx - p(66), cy + p(16), cx + p(66), cy + p(16), w + 2);
            break;
        case 9:  // mooncake: a large scalloped round cake with a bold ring and star
            Disk(f, cx, cy, p(84));
            Disk(f, cx, cy, p(68), false);
            Ring(f, cx, cy, p(54), p(54), w);
            FilledStar(f, cx, cy + p(2), p(32));
            for (int deg = 0; deg < 360; deg += 45)
                Disk(f, cx + static_cast<int>(std::lround(p(76) * std::cos(deg * kPi / 180))),
                     cy + static_cast<int>(std::lround(p(76) * std::sin(deg * kPi / 180))), p(9),
                     false);
            break;
        default:
            break;
    }
}

const char* CareOptionCardTitle(const CareView& c, uint16_t art) {
    if (art == 0) return nullptr;
    if (c.kind == CareKind::Bedsong) {
        if (art == static_cast<uint16_t>(SoundArt::Lullaby)) return "摇篮曲";
        if (art == static_cast<uint16_t>(PlayArt::Sleep)) return "直接睡";
        return "睡前书";
    }
    if (art == static_cast<uint16_t>(CareArt::FestiveTreat)) {
        return c.variant == kFeedVariantMooncake ? "圆月饼" : "甜粽子";
    }
    switch (art) {
        case static_cast<uint16_t>(CareArt::Fish): return "小鱼";
        case static_cast<uint16_t>(CareArt::Milk): return "牛奶";
        case static_cast<uint16_t>(CareArt::Apple): return "苹果";
        case static_cast<uint16_t>(CareArt::Carrot): return "胡萝卜";
        case static_cast<uint16_t>(CareArt::Cookie): return "小饼干";
        case static_cast<uint16_t>(CareArt::RiceBall): return "饭团";
        case static_cast<uint16_t>(CareArt::Dumpling): return "热饺子";
        case 631: return "小帽子";
        case 632: return "蝴蝶结";
        case 633: return "小皇冠";
        case 634: return "小花朵";
        case 635: return "暖围巾";
        case 636: return "小领结";
        case 637: return "星奖章";
        case 638: return "圆眼镜";
        case 639: return "太阳镜";
        case 640: return "小窝床";
        case 641: return "小台灯";
        case 642: return "星星灯";
        case 651: return "刷牙";
        case 652: return "洗手";
        case 653: return "收玩具";
        case 654: return "喝温水";
        case 655: return "自己穿";
        case 656: return "吃蔬菜";
        case 657: return "早睡觉";
        case 658: return "读绘本";
        case static_cast<uint16_t>(CareArt::Lock): return "待解锁";
        default: break;
    }
    return nullptr;
}
