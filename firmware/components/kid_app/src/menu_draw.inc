// Menu card pictures (MenuArt, activity_list.h).
// Included by scene_model.cc inside its anonymous namespace (it uses the
// file's drawing primitives); not a translation unit of its own. Same
// (cx, cy, r) square as the other game pictures: bold, clean silhouettes
// tailored for 3-5 yo visual recognition without fine clutter.

void MenuArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int rx = CardWideRx(r);
    auto px_p = [rx](int percent) { return rx * percent / 100; };
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(4, r / 9);
    switch (static_cast<MenuArt>(art)) {
        case MenuArt::Today:
            CatHead(f, cx - p(4), cy + p(18), r * 106 / 150, Emotion::Happy);
            Disk(f, cx + px_p(68), cy - p(54), p(18), false);
            Sparkle(f, cx + px_p(68), cy - p(54), p(21));
            Disk(f, cx - px_p(72), cy - p(58), p(15), false);
            Sparkle(f, cx - px_p(72), cy - p(58), p(17));
            break;
        case MenuArt::Brain: {
            // Wide landscape wisdom card with oversized five-point star inside.
            const int cw = px_p(148), ch = p(168);
            RoundRectRing(f, cx - cw / 2, cy - ch / 2, cw, ch, p(24), w + 1);
            FilledStar(f, cx, cy - p(12), p(56), true);
            Disk(f, cx - px_p(26), cy + p(54), std::max(4, p(10)));
            Disk(f, cx, cy + p(54), std::max(4, p(10)));
            Disk(f, cx + px_p(26), cy + p(54), std::max(4, p(10)));
            break;
        }
        case MenuArt::Move:
            GameBall(f, cx + px_p(24), cy - p(2), p(72));
            for (int k = -1; k <= 1; ++k)  // bold motion speed lines across the wide card
                Stroke(f, cx - px_p(86), cy - p(2) + k * p(34),
                       cx - px_p(34) + (k == 0 ? 0 : px_p(8)), cy - p(2) + k * p(34), w + 1);
            Stroke(f, cx - px_p(78), cy + p(76), cx + px_p(84), cy + p(76), w + 1);
            break;
        case MenuArt::Sound:
            FillEllipse(f, cx - px_p(36), cy + p(50), px_p(32), p(28));
            FillRoundRect(f, cx - px_p(12), cy - p(76), std::max(7, p(16)), p(130), p(5));
            FillTriangle(f, cx - px_p(12), cy - p(76), cx + px_p(42), cy - p(42), cx - px_p(12),
                         cy - p(8));
            for (int k = 1; k <= 3; ++k)
                Arc(f, cx + px_p(16), cy - p(2), px_p(22 + 20 * k), p(28 + 22 * k), -45, 45, w + 1);
            break;
        case MenuArt::Courses: {
            // Wide hardcover stacked lesson book with clean white occlusion & big star emblem.
            const int width = px_p(136), height = p(142);
            const int left = cx - px_p(78), top = cy - p(52);
            FillRoundRect(f, left + px_p(20), top - p(24), width, height, p(16), false);
            RoundRectRing(f, left + px_p(20), top - p(24), width, height, p(16), w);
            FillRoundRect(f, left - 3, top - 3, width + 6, height + 6, p(18), false);
            RoundRectRing(f, left, top, width, height, p(16), w + 1);
            Stroke(f, left + px_p(22), top + p(10), left + px_p(22), top + height - p(10),
                   std::max(3, w));
            FilledStar(f, left + width * 58 / 100, top + height / 2, p(44), true);
            break;
        }
        case MenuArt::Envelope: {
            const int width = px_p(156), height = p(132);
            const int left = cx - width / 2, top = cy - height / 2;
            RoundRectRing(f, left, top, width, height, p(16), w + 1);
            Stroke(f, left + p(10), top + p(10), cx, cy + p(16), w + 1);
            Stroke(f, left + width - p(10), top + p(10), cx, cy + p(16), w + 1);
            break;
        }
        case MenuArt::Replay:
            Arc(f, cx, cy + p(4), p(74), p(74), 35, 300, std::max(7, p(20)));
            FillTriangle(f, cx + p(26), cy - p(88), cx + p(80), cy - p(34),
                         cx + p(20), cy - p(40));
            break;
        case MenuArt::Home:
            FillTriangle(f, cx - px_p(82), cy + p(2), cx, cy - p(82), cx + px_p(82), cy + p(2));
            FillRoundRect(f, cx - px_p(58), cy, 2 * px_p(58), p(78), p(10));
            FillRoundRect(f, cx - px_p(18), cy + p(24), 2 * px_p(18), p(54), p(6), false);
            break;
        case MenuArt::English: {
            // Bold storybook ABC flashcard blocks for level-1 "学英语" card!
            const int cw = px_p(156), ch = p(148);
            RoundRectRing(f, cx - cw / 2, cy - ch / 2, cw, ch, p(22), w + 1);
            ShadeRect(f, cx - cw / 2 + w + 2, cy + p(26), cw - 2 * w - 4, ch / 2 - p(26) - w - 1, 4);
            DrawEngLargeCentered(f, cx, cy - p(54), "ABC", true, 2);
            Sparkle(f, cx - px_p(58), cy - p(54), p(14));
            Sparkle(f, cx + px_p(60), cy + p(42), p(14));
            break;
        }
        case MenuArt::EngAnimals: {
            // Cute cat + top-right ABC badge with clean white separation from right ear
            CatHead(f, cx - px_p(22), cy + p(14), r * 64 / 100, Emotion::Happy);
            const int bx = cx + px_p(34), by = cy - p(84), bw = px_p(56), bh = std::max(26, p(46));
            FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, p(12), false);
            FillRoundRect(f, bx, by, bw, bh, p(10), true);
            DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", false, 0);
            break;
        }
        case MenuArt::EngFood: {
            // Plump apple + ABC badge for "美味食物"
            Blob(f, cx - px_p(18), cy + p(14), p(52), p(48), w + 1);
            Stroke(f, cx - px_p(18), cy - p(34), cx - px_p(8), cy - p(62), w);
            FillEllipse(f, cx + px_p(4), cy - p(50), p(18), p(10));
            const int bx = cx + px_p(34), by = cy - p(84), bw = px_p(56), bh = std::max(26, p(46));
            FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, p(12), false);
            FillRoundRect(f, bx, by, bw, bh, p(10), true);
            DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", false, 0);
            break;
        }
        case MenuArt::EngVehicles: {
            // Bold cute car silhouette + ABC badge for "交通工具"
            FillRoundRect(f, cx - px_p(80), cy + p(4), px_p(134), p(44), p(14), true);
            FillRoundRect(f, cx - px_p(56), cy - p(34), px_p(82), p(44), p(14), true);
            FillRoundRect(f, cx - px_p(44), cy - p(24), px_p(26), p(24), p(6), false);
            FillRoundRect(f, cx - px_p(10), cy - p(24), px_p(28), p(24), p(6), false);
            Disk(f, cx - px_p(46), cy + p(50), p(19), true);
            Disk(f, cx - px_p(46), cy + p(50), p(8), false);
            Disk(f, cx + px_p(20), cy + p(50), p(19), true);
            Disk(f, cx + px_p(20), cy + p(50), p(8), false);
            const int bx = cx + px_p(34), by = cy - p(84), bw = px_p(56), bh = std::max(26, p(46));
            FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, p(12), false);
            FillRoundRect(f, bx, by, bw, bh, p(10), true);
            DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", false, 0);
            break;
        }
        case MenuArt::EngDaily: {
            // Cozy umbrella + ABC badge for "日常物品"
            const int ux = cx - px_p(18), uy = cy + p(8);
            Arc(f, ux, uy, p(60), p(52), 180, 360, w + 2);
            Stroke(f, ux - p(60), uy, ux + p(60), uy, w);
            Stroke(f, ux, uy, ux, uy + p(54), w);
            Arc(f, ux + p(12), uy + p(52), p(12), p(12), 0, 180, w);
            const int bx = cx + px_p(34), by = cy - p(84), bw = px_p(56), bh = std::max(26, p(46));
            FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, p(12), false);
            FillRoundRect(f, bx, by, bw, bh, p(10), true);
            DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", false, 0);
            break;
        }
        case MenuArt::EngNature: {
            // Smiling sun + ABC badge for "自然天气"
            const int sx = cx - px_p(24), sy = cy + p(10);
            Blob(f, sx, sy, p(34), p(34), w);
            for (int a = 0; a < 360; a += 45) {
                const double rad = a * kPi / 180.0;
                Stroke(f, sx + static_cast<int>(std::lround(p(42) * std::cos(rad))),
                       sy + static_cast<int>(std::lround(p(42) * std::sin(rad))),
                       sx + static_cast<int>(std::lround(p(60) * std::cos(rad))),
                       sy + static_cast<int>(std::lround(p(60) * std::sin(rad))), std::max(3, w - 1));
            }
            const int bx = cx + px_p(34), by = cy - p(84), bw = px_p(56), bh = std::max(26, p(46));
            FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, p(12), false);
            FillRoundRect(f, bx, by, bw, bh, p(10), true);
            DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", false, 0);
            break;
        }
        case MenuArt::EngNumShape: {
            // Bold "123" + star + ABC badge for "数字形状"
            DrawEngLargeCentered(f, cx - px_p(14), cy - p(6), "123", true, 1);
            FilledStar(f, cx - px_p(54), cy - p(48), p(20), true);
            const int bx = cx + px_p(34), by = cy - p(84), bw = px_p(56), bh = std::max(26, p(46));
            FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, p(12), false);
            FillRoundRect(f, bx, by, bw, bh, p(10), true);
            DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", false, 0);
            break;
        }
        case MenuArt::NextLevel: {
            // Bold forward play emblem + twinkling star for "下一关"
            Ring(f, cx - px_p(4), cy + p(2), p(66), p(66), std::max(6, w + 1));
            FillTriangle(f, cx - px_p(24), cy - p(34), cx + px_p(36), cy + p(2),
                         cx - px_p(24), cy + p(38));
            Sparkle(f, cx + px_p(58), cy - p(54), p(22));
            Sparkle(f, cx - px_p(66), cy + p(54), p(14));
            break;
        }
        case MenuArt::CoursesBack: {
            // Crisp 2x2 grid of course cards for "换一门课"
            const int bw = px_p(54), bh = p(54), gapx = px_p(18), gapy = p(16);
            for (int r0 = 0; r0 < 2; ++r0) {
                for (int c0 = 0; c0 < 2; ++c0) {
                    const int x = cx + (c0 == 0 ? -(bw + gapx / 2) : (gapx / 2));
                    const int y = cy + (r0 == 0 ? -(bh + gapy / 2) : (gapy / 2));
                    if (r0 == 0 && c0 == 0) FillRoundRect(f, x, y, bw, bh, p(12), true);
                    else RoundRectRing(f, x, y, bw, bh, p(12), std::max(4, w));
                }
            }
            break;
        }
    }
}

void DrawThinkingLevelIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    const int rx = CardWideRx(r);
    auto px_p = [rx](int percent) { return rx * percent / 100; };
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(4, r / 9);
    const uint8_t lvl = ThinkingLevelArtNumber(art);
    const bool cleared = ThinkingLevelArtCleared(art);

    // Bold circular level medallion + big crisp level number (1..12)
    const int rad = p(64);
    if (cleared) {
        FillRoundRect(f, cx - px_p(62), cy - p(60), px_p(124), p(124), p(26), true);
        FillRoundRect(f, cx - px_p(54), cy - p(52), px_p(108), p(108), p(20), false);
        // Checkmark ribbon at bottom-right
        Disk(f, cx + px_p(54), cy + p(42), p(24), false);
        Disk(f, cx + px_p(54), cy + p(42), p(20), true);
        CheckMark(f, cx + px_p(54), cy + p(42), p(14), std::max(3, w - 1), false);
    } else {
        Ring(f, cx, cy + p(2), rad, rad, std::max(5, w + 1));
        Sparkle(f, cx - px_p(62), cy - p(46), p(16));
    }
    char num_buf[4]{};
    if (lvl >= 10) {
        num_buf[0] = static_cast<char>('0' + (lvl / 10));
        num_buf[1] = static_cast<char>('0' + (lvl % 10));
        num_buf[2] = '\0';
    } else {
        num_buf[0] = static_cast<char>('0' + lvl);
        num_buf[1] = '\0';
    }
    DrawEngLargeCentered(f, cx, cy - kEngLargeLineH / 2 + 2, num_buf, true, 1);
}

// Storybook playroom vignette rendered inside the Menu stage box (324, 34, 316, 246)
// sized boldly to fill ~272 x 212 px for effortless toddler viewing.
void DrawMenuShowcaseStage(MonoFrame& f, int cx, int cy) {
    // 1. Festive bunting garland curved boldly across the top of the stage card.
    const int gx[7] = {cx - 134, cx - 89, cx - 44, cx, cx + 44, cx + 89, cx + 134};
    const int gy[7] = {cy - 102, cy - 88, cy - 79, cy - 76, cy - 79, cy - 88, cy - 102};
    for (int i = 0; i < 6; ++i) {
        Stroke(f, gx[i], gy[i], gx[i + 1], gy[i + 1], 4);
    }
    for (int i = 0; i < 5; ++i) {
        const int x0 = (gx[i] + gx[i + 1]) / 2 + 3;
        const int x1 = (gx[i + 1] + gx[i + 2]) / 2 - 3;
        const int y0 = (gy[i] + gy[i + 1]) / 2 + 1;
        const int y1 = (gy[i + 1] + gy[i + 2]) / 2 + 1;
        const int mx = (x0 + x1) / 2;
        const int my = std::max(y0, y1) + 27;
        if (i % 2 == 0) {
            FillTriangle(f, x0, y0, x1, y1, mx, my, true, 16);
        } else {
            FillTriangle(f, x0, y0, x1, y1, mx, my, false);
            FillTriangle(f, x0, y0, x1, y1, mx, my, true, 5);
            Stroke(f, x0, y0, mx, my, 3);
            Stroke(f, x1, y1, mx, my, 3);
        }
    }

    // 2. Soft halftone rug grounding the open pop-up storybook below.
    Shade(f, cx, cy + 94, 128, 14, 4);
    Shade(f, cx, cy + 94, 84, 8, 7);

    // 3. Large open illustrated storybook at bottom-center with clean gutter shading.
    FillRoundRect(f, cx - 116, cy + 36, 232, 56, 12, true);
    FillRoundRect(f, cx - 109, cy + 41, 218, 44, 8, false);
    for (int side : {-1, 1}) {
        const int bx = cx + side * 104;
        Stroke(f, cx, cy + 80, cx + side * 52, cy + 73, 4);
        Stroke(f, cx + side * 52, cy + 73, bx, cy + 78, 4);
        Stroke(f, cx, cy + 40, cx + side * 52, cy + 33, 4);
        Stroke(f, cx + side * 52, cy + 33, bx, cy + 38, 4);
        Stroke(f, bx, cy + 38, bx, cy + 78, 4);
    }
    Stroke(f, cx, cy + 40, cx, cy + 80, 5);
    ShadeRect(f, cx - 12, cy + 43, 10, 32, 5);
    ShadeRect(f, cx + 3, cy + 43, 10, 32, 5);

    // 4. Three oversized white-knockout play emblems rising out of the book:
    // (a) Left: chunky beveled star toy block (62 x 62 px).
    {
        const int bx = cx - 86, by = cy - 4;
        FillRoundRect(f, bx - 35, by - 35, 70, 70, 14, false);
        FillRoundRect(f, bx - 31, by - 31, 62, 62, 12, true);
        FillRoundRect(f, bx - 25, by - 25, 50, 50, 8, false);
        ShadeRect(f, bx - 23, by + 8, 46, 14, 4);
        FilledStar(f, bx, by - 2, 19, true);
    }
    // (b) Center: plump glossy heart balloon (74 px wide) floating on a delicate string.
    {
        const int hx = cx, hy = cy - 22;
        Arc(f, hx - 5, hy + 52, 7, 11, -70, 85, 3);
        Arc(f, hx + 5, hy + 68, 7, 10, 105, 260, 3);
        Heart(f, hx, hy, 41, false);
        ShinyHeart(f, hx, hy, 37);
        FillTriangle(f, hx - 6, hy + 49, hx + 6, hy + 49, hx, hy + 43, true);
    }
    // (c) Right: oversized beamed double eighth-note (62 x 64 px).
    {
        const int nx = cx + 84, ny = cy - 4;
        FillRoundRect(f, nx - 35, ny - 35, 70, 70, 16, false);
        FillEllipse(f, nx - 17, ny + 19, 14, 10, true);
        FillEllipse(f, nx + 16, ny + 13, 14, 10, true);
        Stroke(f, nx - 5, ny + 17, nx - 5, ny - 24, 5);
        Stroke(f, nx + 28, ny + 11, nx + 28, ny - 30, 5);
        Stroke(f, nx - 5, ny - 24, nx + 28, ny - 30, 8);
        Stroke(f, nx - 5, ny - 13, nx + 28, ny - 19, 4);
    }
    // (d) Crisp outer twinkling sparkles (clear of bunting flag tips).
    Sparkle(f, cx - 122, cy - 44, 12);
    Sparkle(f, cx + 122, cy - 44, 12);
}

// Short parent-legible title (2..4 Chinese chars) for level-1 category cards,
// level-2 game entry cards, course result cards, and care menu cards.
const char* MenuEntryCardTitle(uint16_t art) {
    if (art == 0) return nullptr;
    if (ThinkingLevelArtValid(art)) {
        static const char* const kLevelTitles[12] = {
            "第一关", "第二关", "第三关", "第四关", "第五关",  "第六关",
            "第七关", "第八关", "第九关", "第十关", "第十一关", "第十二关",
        };
        const uint8_t lvl = ThinkingLevelArtNumber(art);
        return (lvl >= 1 && lvl <= 12) ? kLevelTitles[lvl - 1] : nullptr;
    }
    switch (art) {
        // Level-1 play menu categories & course result cards
        case static_cast<uint16_t>(MenuArt::Today): return "今日推荐";
        case static_cast<uint16_t>(MenuArt::Brain): return "思维课";
        case static_cast<uint16_t>(MenuArt::Move): return "动一动";
        case static_cast<uint16_t>(MenuArt::Sound): return "听声音";
        case static_cast<uint16_t>(MenuArt::Courses): return "小课堂";
        case static_cast<uint16_t>(MenuArt::English): return "学英语";
        case static_cast<uint16_t>(MenuArt::NextLevel): return "下一关";
        case static_cast<uint16_t>(MenuArt::CoursesBack): return "换一门课";
        case static_cast<uint16_t>(MenuArt::EngAnimals): return "动物朋友";
        case static_cast<uint16_t>(MenuArt::EngFood): return "美味食物";
        case static_cast<uint16_t>(MenuArt::EngVehicles): return "交通工具";
        case static_cast<uint16_t>(MenuArt::EngDaily): return "日常物品";
        case static_cast<uint16_t>(MenuArt::EngNature): return "自然天气";
        case static_cast<uint16_t>(MenuArt::EngNumShape): return "数字形状";
        case static_cast<uint16_t>(CareArt::Sticker): return "贴纸册";
        case static_cast<uint16_t>(MenuArt::Replay): return "再玩一次";
        case static_cast<uint16_t>(MenuArt::Home): return "回主页";
        // Level-2 play menu games & pilot courses
        case static_cast<uint16_t>(GameArt::Star): return "综合挑战";
        case static_cast<uint16_t>(GameArt::BallBig): return "滚小球";
        case static_cast<uint16_t>(GameArt::Cat): return "躲猫猫";
        case static_cast<uint16_t>(MicArt::CandleLit): return "吹蜡烛";
        case static_cast<uint16_t>(MicArt::Hand): return "拍拍手";
        case static_cast<uint16_t>(GameArt::Triangle): return "找形状";
        case static_cast<uint16_t>(GameArt::Dots3): return "数一数";
        case static_cast<uint16_t>(PlayArt::Moon): return "昼与夜";
        case static_cast<uint16_t>(GameArt::Blocks4): return "翻翻乐";
        case static_cast<uint16_t>(PlayArt::BabyCat): return "找宝宝";
        case static_cast<uint16_t>(PlayArt::Apple): return "分一分";
        case PlayTreeArt(3): return "摇果树";
        case PlayShadowArt(static_cast<uint16_t>(GameArt::Star)): return "找影子";
        case static_cast<uint16_t>(PlayArt::Statue): return "木头人";
        case static_cast<uint16_t>(PlayArt::Sun): return "看天气";
        case PlayArrowArt(0, 3): return "辨左右";
        case static_cast<uint16_t>(PlayArt::Pos2): return "找不同";
        case PlayDiceArt(5): return "摇骰子";
        case static_cast<uint16_t>(PlayArt::Dots6): return "六牌记忆";
        case PlaySizedArt(0, 2): return "排大小";
        case PlayPatternArt(0, 0, 1, 0): return "找规律";
        case static_cast<uint16_t>(PlayArt::Carrot): return "走迷宫";
        case PlayClockArt(3, false): return "认时钟";
        case static_cast<uint16_t>(SoundArt::Parrot): return "学说话";
        case static_cast<uint16_t>(SoundArt::Song): return "儿歌台";
        case static_cast<uint16_t>(MenuArt::Envelope): return "小邮局";
        case static_cast<uint16_t>(GameArt::Dog): return "听动物";
        case PlaySizedArt(3, 2): return "小星星";
        case PlayRankArt(0, false, 2): return "排大小";
        case static_cast<uint16_t>(GameArt::Dots5): return "数一数";
        case static_cast<uint16_t>(PlayArt::Rabbit): return "动物朋友";
        case static_cast<uint16_t>(GameArt::Blocks5): return "比多少";
        case static_cast<uint16_t>(PlayArt::CleanHands): return "好习惯";
        case static_cast<uint16_t>(SoundArt::AnimalEar): return "猜动物";
        case static_cast<uint16_t>(SoundArt::CarHorn): return "猜车声";
        case static_cast<uint16_t>(SoundArt::Xylophone): return "猜乐器";
        case static_cast<uint16_t>(SoundArt::Bell): return "猜声音";
        case static_cast<uint16_t>(SoundArt::Drum): return "节奏队";
        case static_cast<uint16_t>(PlayArt::FaceHappy): return "猜心情";
        case PlayOddRowArt(0, 0, 0, 2): return "找不同类";
        case PlayWhereSceneArt(2, 1): return "在哪里";
        case static_cast<uint16_t>(PlayArt::TrafficGo): return "讲安全";
        case static_cast<uint16_t>(PlayArt::CompareMore): return "比多少";
        case PlayHalfArt(3, false): return "拼一半";
        case PlaySeqStripArt(0, 2): return "排顺序";
        case PlayAddSubArt(2, false, 1, 0): return "加减法";
        // Care menu entries
        case static_cast<uint16_t>(CareArt::Fish): return "喂食";
        case static_cast<uint16_t>(CareArt::Bubbles): return "洗澡";
        case static_cast<uint16_t>(CareArt::Comb): return "梳毛";
        case static_cast<uint16_t>(CareArt::Feather): return "挠痒痒";
        case static_cast<uint16_t>(CareArt::Hanger): return "换新衣";
        case static_cast<uint16_t>(CareArt::Check): return "好习惯";
        case static_cast<uint16_t>(SoundArt::ToothBrush): return "刷牙";
        case static_cast<uint16_t>(SoundArt::HandWash): return "洗手";
        default: break;
    }
    return nullptr;
}
