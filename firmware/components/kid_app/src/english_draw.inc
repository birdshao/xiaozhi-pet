// Categorized English Picture-Audio Flashcard & Dedicated EnglishArt rendering.
// Included by scene_model.cc inside its anonymous namespace.

void EnglishArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    const int w = std::max(4, r / 10);
    switch (static_cast<EnglishArt>(art)) {
        case EnglishArt::Book: {
            // Bold open illustrated storybook with curved pages, spine, and star picture.
            const int bw = px_p(168), bh = p(122);
            const int bx = cx - bw / 2, by = cy - bh / 2 + p(6);
            FillRoundRect(f, bx, by, bw, bh, p(14), true);
            FillRoundRect(f, bx + w + 2, by + w + 2, bw - 2 * (w + 2), bh - 2 * (w + 2), p(8), false);
            Stroke(f, cx, by + w, cx, by + bh - w, w + 1);
            ShadeRect(f, cx - p(10), by + w + 3, p(8), bh - 2 * w - 6, 5);
            ShadeRect(f, cx + p(3), by + w + 3, p(8), bh - 2 * w - 6, 5);
            // Left page lines
            for (int k = 0; k < 3; ++k) {
                const int ly = by + p(34) + k * p(24);
                Stroke(f, bx + p(20), ly, cx - p(20), ly, std::max(3, w - 1));
            }
            // Right page big star picture
            FilledStar(f, cx + bw / 4, cy + p(6), p(30), true);
            break;
        }
        case EnglishArt::Bed: {
            // Cozy child bed: tall headboard, fluffy pillow, scalloped blanket, sturdy legs.
            const int left = cx - px_p(86), right = cx + px_p(86);
            const int top_y = cy - p(46), bed_y = cy + p(16), leg_bot = cy + p(62);
            // Headboard & footboard posts
            FillRoundRect(f, left, top_y, p(16), leg_bot - top_y, p(6), true);
            FillRoundRect(f, right - p(16), cy - p(10), p(16), leg_bot - (cy - p(10)), p(6), true);
            // Fluffy white pillow against headboard
            Blob(f, left + p(42), bed_y - p(18), p(28), p(18), w);
            // Cozy blanket arching over mattress
            FillRoundRect(f, left + p(14), bed_y - p(6), (right - left) - p(28), p(44), p(12), true);
            FillRoundRect(f, left + p(22), bed_y + p(2), (right - left) - p(44), p(28), p(8), false);
            ShadeRect(f, left + p(62), bed_y + p(2), (right - left) - p(86), p(28), 5);
            // Solid bed frame rail under mattress
            FillRoundRect(f, left + p(10), bed_y + p(30), (right - left) - p(20), p(14), p(4), true);
            break;
        }
        case EnglishArt::Cloud: {
            // Plump storybook cumulus cloud with soft underside halftone shading.
            const int lobes[5][3] = {
                {-px_p(46), p(12), p(36)},
                {-px_p(18), -p(18), p(44)},
                {px_p(24), -p(12), p(42)},
                {px_p(52), p(14), p(34)},
                {0, p(22), p(40)},
            };
            for (const auto& l : lobes) Disk(f, cx + l[0], cy + l[1], l[2] + w + 1, true);
            FillRoundRect(f, cx - px_p(54), cy + p(8), px_p(108), p(44) + w, p(14), true);
            for (const auto& l : lobes) Disk(f, cx + l[0], cy + l[1], l[2], false);
            FillRoundRect(f, cx - px_p(50), cy + p(8), px_p(100), p(42), p(12), false);
            Shade(f, cx, cy + p(32), px_p(52), p(12), 4);
            break;
        }
        case EnglishArt::One:
        case EnglishArt::Two:
        case EnglishArt::Three: {
            // Huge bold numeral on the left + matching solid stars on the right!
            const int n = art == static_cast<uint16_t>(EnglishArt::One)   ? 1
                        : art == static_cast<uint16_t>(EnglishArt::Two)   ? 2
                                                                          : 3;
            const char num_str[2] = {static_cast<char>('0' + n), '\0'};
            // Draw giant bold numeral scaled crisply (2x scaled EngLarge glyph for hero r >= 80,
            // or direct EngLarge inside compact quiz option cards).
            if (r >= 76) {
                const AsciiGlyph& g = kEngLargeGlyphs[static_cast<unsigned char>(num_str[0]) - 0x20];
                const int scale = 2;
                const int draw_w = g.w * scale;
                const int draw_h = g.h * scale;
                const int x0 = cx - px_p(34) - draw_w / 2;
                const int y0 = cy - draw_h / 2;
                const int stride = (g.w + 7) / 8;
                for (int row = 0; row < g.h; ++row) {
                    const uint8_t* rp = kEngLargeBitmap + g.offset + row * stride;
                    for (int col = 0; col < g.w; ++col) {
                        if (rp[col >> 3] & (0x80u >> (col & 7))) {
                            FillRect(f, x0 + col * scale, y0 + row * scale, scale, scale, true);
                        }
                    }
                }
            } else {
                DrawEngLargeCentered(f, cx - px_p(34), cy - kEngLargeLineH / 2 - 4, num_str, true, 0);
            }
            // Matching stars stacked cleanly on the right side of the card
            const int sx = cx + px_p(38);
            if (n == 1) {
                FilledStar(f, sx, cy, p(38), true);
            } else if (n == 2) {
                FilledStar(f, sx, cy - p(36), p(28), true);
                FilledStar(f, sx, cy + p(36), p(28), true);
            } else {
                FilledStar(f, sx, cy - p(46), p(24), true);
                FilledStar(f, sx - p(20), cy + p(12), p(24), true);
                FilledStar(f, sx + p(24), cy + p(38), p(24), true);
            }
            break;
        }
    }
}

void EnglishCardScene(MonoFrame& f, const GameView& g) {
    const auto cat = static_cast<EnglishCategory>(g.sa < kEnglishCategoryCount ? g.sa : 0);
    const uint8_t card_idx = g.sb <= kEnglishQuizCardIndex ? g.sb : 0;
    const bool is_quiz_card = (card_idx == kEnglishQuizCardIndex);
    const bool zh_active = (g.sc != 0) && !is_quiz_card;
    const EnglishWordEntry* entry = is_quiz_card ? nullptr : EnglishWordAt(cat, card_idx);

    // 1. Top center safe header (strictly inside x in [250..630], y < 38, ZERO U+00B7!).
    {
        const char* cat_zh = EnglishCategoryTitleZh(cat);
        if (is_quiz_card) {
            const char* q_tag = "听音挑战";
            const int w_cat = MeasureZhTextWidth(cat_zh, 1, ZhSize::Large);
            const int w_tag = MeasureZhTextWidth(q_tag, 1, ZhSize::Large);
            const int gap = 16;
            const int total_w = w_cat + gap + w_tag;
            int x0 = 486 - total_w / 2;
            if (x0 < 252) x0 = 252;
            if (x0 + total_w > 628) x0 = 628 - total_w;
            DrawZhText(f, x0, 6, cat_zh, true, 1, ZhSize::Large);
            DrawZhText(f, x0 + w_cat + gap, 6, q_tag, true, 1, ZhSize::Large);
        } else {
            // Render category title + ASCII "1 / 8" cleanly centered at x = 486.
            char idx_txt[16];
            std::snprintf(idx_txt, sizeof(idx_txt), "%u / %u",
                          static_cast<unsigned>(card_idx + 1),
                          static_cast<unsigned>(kEnglishWordsPerCategory));
            const int w_zh = MeasureZhTextWidth(cat_zh, 1, ZhSize::Large);
            const int w_en = MeasureAsciiText(idx_txt, kEngSmallGlyphs, 1);
            const int gap = 16;
            const int total_w = w_zh + gap + w_en;
            int x0 = 486 - total_w / 2;
            if (x0 < 252) x0 = 252;
            if (x0 + total_w > 628) x0 = 628 - total_w;
            DrawZhText(f, x0, 6, cat_zh, true, 1, ZhSize::Large);
            DrawAsciiText(f, x0 + w_zh + gap, 4, idx_txt, kEngSmallGlyphs, kEngSmallBitmap, true, 1);
        }
    }

    // 2. Left companion TuanTuan (y < 285, with redesigned cute seated lower body!).
    const Emotion emotion = is_quiz_card ? Emotion::Happy
                          : zh_active    ? Emotion::Curious
                                         : Emotion::Speaking;
    const Eyes eyes = is_quiz_card ? Eyes::Laugh : Eyes::ByEmotion;
    const HalfBodyPose pose = is_quiz_card ? HalfBodyPose::CheerUp
                            : zh_active    ? HalfBodyPose::PointRight
                                           : HalfBodyPose::PointRight;
    HalfBodyBehind(f, 146, 152, 70, pose);
    CatHead(f, 146, 152, 70, emotion, eyes);
    HalfBodyFront(f, 146, 152, 70, pose);

    // Speech bubble badge cleanly clear of TuanTuan's right ear and InStatusBox (y >= 42).
    {
        const int bx = 222, by = 42, bw = 54, bh = 30;
        if (zh_active) {
            FillRoundRect(f, bx, by, bw, bh, 11, true);
            const int zw = MeasureZhTextWidth("中文", 1, ZhSize::Medium);
            DrawZhText(f, bx + (bw - zw) / 2, by + 6, "中文", false, 1, ZhSize::Medium);
        } else {
            FillRoundRect(f, bx, by, bw, bh, 11, false);
            RoundRectRing(f, bx, by, bw, bh, 11, 3);
            DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", true, 0);
        }
    }

    // 3. Lower-left card deck progress panel (x = 40..252, y = 304..456).
    {
        DrawCardPlate(f, 40, 304, 212, 152, 20, 3, 3, 3);
        const char* sub_title = is_quiz_card ? "听音小挑战"
                              : zh_active    ? "中文释义"
                                             : "纯英文点读";
        const int tw = MeasureZhTextWidth(sub_title, 1, ZhSize::Medium);
        DrawZhText(f, 146 - tw / 2, 318, sub_title, true, 1, ZhSize::Medium);
        Stroke(f, 64, 344, 228, 344, 2);

        // 8 progress dots in 2 rows of 4 + star badge for Quiz card
        for (uint8_t i = 0; i < kEnglishWordsPerCategory; ++i) {
            const int row = i / 4;
            const int col = i % 4;
            const int dx = 76 + col * 34;
            const int dy = 368 + row * 32;
            if (i == card_idx) {
                Disk(f, dx, dy, 10, true);
                Disk(f, dx, dy, 4, false);
            } else {
                Ring(f, dx, dy, 8, 8, 2);
            }
        }
        // Quiz star pip on the right of the 2x4 grid
        if (is_quiz_card) {
            Disk(f, 220, 384, 16, true);
            FilledStar(f, 220, 384, 11, false);
        } else {
            FilledStar(f, 220, 384, 13, true);
        }

        const char* tip = is_quiz_card ? "短按开始闯关"
                        : zh_active    ? "再按重听英文"
                                       : "短按听中文";
        const int tip_w = MeasureZhTextWidth(tip, 1, ZhSize::Medium);
        DrawZhText(f, 146 - tip_w / 2, 424, tip, true, 1, ZhSize::Medium);
    }

    // 4. Center-Right Main Oversized Flashcard (x = 282..690, y = 42..460, strictly y >= 42!).
    constexpr int kCardX = 282, kCardY = 42, kCardW = 408, kCardH = 418;
    constexpr int kCx = kCardX + kCardW / 2;  // 486
    DrawCardPlate(f, kCardX, kCardY, kCardW, kCardH, 26, 4, 4, 4);

    if (is_quiz_card) {
        // Celebratory headphones + trophy star emblem
        Arc(f, kCx, 152, 68, 66, 185, 355, 11);
        FillRoundRect(f, kCx - 80, 144, 24, 52, 10, true);
        FillRoundRect(f, kCx + 56, 144, 24, 52, 10, true);
        FilledStar(f, kCx, 168, 46, true);
        Sparkle(f, kCx - 98, 92, 13);
        Sparkle(f, kCx + 98, 92, 13);

        Stroke(f, kCardX + 34, 268, kCardX + kCardW - 34, 268, 2);
        DrawEngLargeCentered(f, kCx, 276, "Quiz!", true, 2);

        // Bold solid CTA pill
        FillRoundRect(f, kCx - 126, 376, 252, 52, 26, true);
        const char* cta = "短按开始听音找卡";
        const int cw = MeasureZhTextWidth(cta, 1, ZhSize::Large);
        DrawZhText(f, kCx - cw / 2, 391, cta, false, 1, ZhSize::Large);
    } else if (entry) {
        // Huge high-contrast hero illustration (r = 88 -> ~190 x 180 px!)
        GameArtIcon(f, entry->art, kCx, 156, 88);

        // Crisp subtle dotted divider above the English word plate
        for (int dx = kCardX + 34; dx <= kCardX + kCardW - 34; dx += 12) {
            FillRect(f, dx, 272, 6, 2, true);
        }

        // Giant bold rounded Title-Case English word (~46 px tall)
        DrawEngLargeCentered(f, kCx, 284, entry->word_en, true, 1);

        // Interactive Chinese meaning pill (outline default; solid inverted + sound waves on Press)
        const int zh_w = MeasureZhTextWidth(entry->word_zh, 2, ZhSize::Large);
        const int pill_w = std::max(176, zh_w + 84);
        const int pill_h = 50;
        const int pill_x = kCx - pill_w / 2;
        const int pill_y = 382;
        if (zh_active) {
            FillRoundRect(f, pill_x, pill_y, pill_w, pill_h, 25, true);
            DrawZhText(f, kCx - zh_w / 2 - 8, pill_y + 14, entry->word_zh, false, 2, ZhSize::Large);
            // Crisp white speaker waves inside the inverted pill
            const int sx = kCx + zh_w / 2 + 6;
            const int sy = pill_y + pill_h / 2;
            Arc(f, sx, sy, 8, 10, -45, 45, 3, false);
            Arc(f, sx, sy, 15, 17, -45, 45, 3, false);
        } else {
            FillRoundRect(f, pill_x, pill_y, pill_w, pill_h, 25, false);
            RoundRectRing(f, pill_x, pill_y, pill_w, pill_h, 25, 3);
            DrawZhText(f, kCx - zh_w / 2, pill_y + 14, entry->word_zh, true, 2, ZhSize::Large);
        }
    }

    // 5. Compact right-side dial coach (x = 702..794, y = 70..230, clear of InStatusBox y < 40).
    {
        const int cx = 748;
        // Mini dial icon
        Ring(f, cx, 106, 15, 15, 3);
        Disk(f, cx, 106, 5, true);
        FillTriangle(f, cx, 78, cx - 9, 89, cx + 9, 89, true);
        FillTriangle(f, cx, 134, cx - 9, 123, cx + 9, 123, true);
        // Compact labels
        const char* lines[3] = {"拨轮翻卡", is_quiz_card ? "短按开始" : "短按中文", "长按返回"};
        for (int i = 0; i < 3; ++i) {
            const int lw = MeasureZhTextWidth(lines[i], 0, ZhSize::Medium);
            DrawZhText(f, cx - lw / 2, 148 + i * 28, lines[i], true, 0, ZhSize::Medium);
        }
    }
}
