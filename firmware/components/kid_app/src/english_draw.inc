// Categorized English Picture-Audio Flashcards (4-mode KEP1 + 48-word offline fallback)
// & Dedicated EnglishArt rendering. Included by scene_model.cc inside its anonymous namespace.

void BlitMonoMask(MonoFrame& f, int x0, int y0, int w, int h, int stride_bytes,
                  const uint8_t* bits, bool black) {
    if (!bits || w <= 0 || h <= 0) return;
    for (int row = 0; row < h; ++row) {
        const int py = y0 + row;
        if (py < 0 || py >= MonoFrame::kHeight) continue;
        const uint8_t* rp = bits + row * stride_bytes;
        for (int col = 0; col < w; ++col) {
            if (rp[col >> 3] & (0x80u >> (col & 7))) {
                const int px = x0 + col;
                if (px >= 0 && px < MonoFrame::kWidth && !SceneComposer::InStatusBox(px, py)) {
                    f.SetPixel(px, py, black);
                }
            }
        }
    }
}

void DrawEnglishWordFit(MonoFrame& f, int cx, int y, const char* word) {
    if (!word || !word[0]) return;
    const int large_w = MeasureAsciiText(word, kEngLargeGlyphs, 1);
    if (large_w <= 372) {
        DrawEngLargeCentered(f, cx, y, word, true, 1);
        return;
    }
    const int tight_w = MeasureAsciiText(word, kEngLargeGlyphs, 0);
    if (tight_w <= 376) {
        DrawEngLargeCentered(f, cx, y, word, true, 0);
        return;
    }
    DrawEngSmallCentered(f, cx, y + 14, word, true, 1);
}

void DrawEnglishRightCoach(MonoFrame& f, const char* l0, const char* l1, const char* l2) {
    const int cx = 748;
    Ring(f, cx, 106, 15, 15, 3);
    Disk(f, cx, 106, 5, true);
    FillTriangle(f, cx, 78, cx - 9, 89, cx + 9, 89, true);
    FillTriangle(f, cx, 134, cx - 9, 123, cx + 9, 123, true);
    const char* lines[3] = {l0, l1, l2};
    for (int i = 0; i < 3; ++i) {
        if (!lines[i] || !lines[i][0]) continue;
        const int lw = MeasureZhTextWidth(lines[i], 0, ZhSize::Medium);
        DrawZhText(f, cx - lw / 2, 148 + i * 28, lines[i], true, 0, ZhSize::Medium);
    }
}

void DrawEnglishTopHeader(MonoFrame& f, const EnglishVisualSnap* snap, const char* fallback_zh,
                          const char* ascii_right) {
    int zh_w = 0;
    const bool use_bits = snap && snap->has_title_zh_bits && snap->title_zh_w > 0;
    if (use_bits) {
        zh_w = snap->title_zh_w;
    } else if (fallback_zh && fallback_zh[0]) {
        zh_w = MeasureZhTextWidth(fallback_zh, 1, ZhSize::Large);
    }
    const bool has_ascii = ascii_right && ascii_right[0];
    const int asc_w = has_ascii ? MeasureAsciiText(ascii_right, kEngSmallGlyphs, 1) : 0;
    const int gap = (zh_w > 0 && asc_w > 0) ? 16 : 0;
    const int total_w = zh_w + gap + asc_w;
    int x0 = 482 - total_w / 2;
    if (x0 < 252) x0 = 252;
    if (x0 + total_w > 628) x0 = 628 - total_w;
    if (use_bits) {
        BlitMonoMask(f, x0, 5, snap->title_zh_w, kKepTitleZhH, kKepTitleZhW / 8,
                     snap->title_zh_bits, true);
    } else if (fallback_zh && fallback_zh[0]) {
        DrawZhText(f, x0, 6, fallback_zh, true, 1, ZhSize::Large);
    }
    if (has_ascii) {
        DrawAsciiText(f, x0 + zh_w + gap, 4, ascii_right, kEngSmallGlyphs, kEngSmallBitmap, true, 1);
    }
}

void DrawEnglishStarBadge(MonoFrame& f, int right_x, int top_y, uint16_t stars, bool highlight) {
    if (stars == 0) return;
    char num[12]{};
    const unsigned shown = stars > 9999u ? 9999u : static_cast<unsigned>(stars);
    std::snprintf(num, sizeof(num), "%u", shown);
    const int tw = MeasureAsciiText(num, kEngSmallGlyphs, 0);
    const int bw = std::max(58, tw + 36);
    const int bh = 28;
    const int bx = right_x - bw;
    const int by = top_y;
    if (highlight) {
        FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, 16, false);
        FillRoundRect(f, bx, by, bw, bh, 14, true);
        FilledStar(f, bx + 16, by + bh / 2, 9, false);
        DrawAsciiText(f, bx + 28, by - 1, num, kEngSmallGlyphs, kEngSmallBitmap, false, 0);
    } else {
        FillRoundRect(f, bx, by, bw, bh, 14, false);
        RoundRectRing(f, bx, by, bw, bh, 14, 2);
        FilledStar(f, bx + 16, by + bh / 2, 9, true);
        DrawAsciiText(f, bx + 28, by - 1, num, kEngSmallGlyphs, kEngSmallBitmap, true, 0);
    }
}

void DrawEnglishRailCard(MonoFrame& f, int x, const EnglishCardThumb& card, bool selected,
                         bool show_label) {
    const int cx = x + kGameCardW / 2;
    if (selected) {
        DrawCardPlate(f, x, kGameCardY, kGameCardW, kGameCardH, 22, 4, 5, 5);
        RoundRectRing(f, x + 5, kGameCardY + 5, kGameCardW - 10, kGameCardH - 10, 17, 2);
        FillTriangle(f, cx - 9, 298, cx + 9, 298, cx, 305, true);
    } else {
        DrawCardPlate(f, x, kGameCardY, kGameCardW, kGameCardH, 22, 3);
    }

    // Reserve clean horizontal clearance when a top-right count label (e.g. "10W") is shown
    // so it never collides with the 144x112 inner illustration frame border.
    const bool has_top_badge = !card.starred && card.top_ascii[0] != '\0';
    const int top_tw = has_top_badge ? MeasureAsciiText(card.top_ascii, kEngSmallGlyphs, 0) : 0;
    const int top_x = x + kGameCardW - 14 - top_tw;
    int art_x = cx - kKepCardW / 2;
    if (has_top_badge && art_x + kKepCardW + 6 > top_x) {
        art_x = std::max(x + 14, top_x - 6 - kKepCardW);
    }
    const int art_cx = art_x + kKepCardW / 2;

    // Main artwork (144x112 KEP1 bitmap or fallback GameArtIcon)
    const int art_cy = show_label ? (kGameCardY + 66) : (kGameCardY + kGameCardH / 2);
    if (card.has_art_bits) {
        BlitMonoMask(f, art_x, art_cy - kKepCardH / 2, kKepCardW, kKepCardH,
                     kKepCardW / 8, card.art_bits, true);
    } else if (card.fallback_art != 0) {
        GameArtIcon(f, card.fallback_art, art_cx, art_cy, show_label ? 58 : 66);
    }

    // Top-right progress tag or completion star
    if (card.starred) {
        FilledStar(f, x + kGameCardW - 24, kGameCardY + 22, 13, true);
    } else if (has_top_badge) {
        DrawAsciiText(f, top_x, kGameCardY + 10, card.top_ascii,
                      kEngSmallGlyphs, kEngSmallBitmap, true, 0);
    }

    if (!show_label) return;

    // Bottom title pill (Chinese KEP1 bitmap, Chinese fallback, or ASCII "Unit N")
    const int pill_y = kGameCardY + 124;
    const int pill_h = 28;
    if (card.has_zh_bits && card.zh_w > 0) {
        const int pill_w = std::min(kGameCardW - 24, std::max<int>(card.zh_w + 26, 92));
        if (selected) {
            FillRoundRect(f, cx - pill_w / 2, pill_y, pill_w, pill_h, 14, true);
            BlitMonoMask(f, cx - card.zh_w / 2, pill_y + 2, card.zh_w, kKepTitleZhH,
                         kKepTitleZhW / 8, card.zh_bits, false);
        } else {
            BlitMonoMask(f, cx - card.zh_w / 2, pill_y + 2, card.zh_w, kKepTitleZhH,
                         kKepTitleZhW / 8, card.zh_bits, true);
        }
    } else if (card.zh_fallback[0]) {
        const int zw = MeasureZhTextWidth(card.zh_fallback, 2, ZhSize::Medium);
        const int pill_w = std::min(kGameCardW - 24, std::max(zw + 24, 88));
        if (selected) {
            FillRoundRect(f, cx - pill_w / 2, pill_y, pill_w, pill_h, 14, true);
            DrawZhText(f, cx - zw / 2, pill_y + 5, card.zh_fallback, false, 2, ZhSize::Medium);
        } else {
            DrawZhText(f, cx - zw / 2, pill_y + 5, card.zh_fallback, true, 2, ZhSize::Medium);
        }
    } else if (card.bot_ascii[0]) {
        const int aw = MeasureAsciiText(card.bot_ascii, kEngSmallGlyphs, 1);
        const int pill_w = std::min(kGameCardW - 24, std::max(aw + 28, 96));
        if (selected) {
            FillRoundRect(f, cx - pill_w / 2, pill_y, pill_w, pill_h, 14, true);
            DrawEngSmallCentered(f, cx, pill_y + 2, card.bot_ascii, false, 1);
        } else {
            DrawEngSmallCentered(f, cx, pill_y + 2, card.bot_ascii, true, 1);
        }
    }
}

void EnglishArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int rx = CardWideRx(r);
    auto px_p = [rx](int pct) { return rx * pct / 100; };
    const int w = std::max(4, r / 10);
    switch (static_cast<EnglishArt>(art)) {
        case EnglishArt::Book: {
            const int bw = px_p(168), bh = p(122);
            const int bx = cx - bw / 2, by = cy - bh / 2 + p(6);
            FillRoundRect(f, bx, by, bw, bh, p(14), true);
            FillRoundRect(f, bx + w + 2, by + w + 2, bw - 2 * (w + 2), bh - 2 * (w + 2), p(8), false);
            Stroke(f, cx, by + w, cx, by + bh - w, w + 1);
            ShadeRect(f, cx - p(10), by + w + 3, p(8), bh - 2 * w - 6, 5);
            ShadeRect(f, cx + p(3), by + w + 3, p(8), bh - 2 * w - 6, 5);
            for (int k = 0; k < 3; ++k) {
                const int ly = by + p(34) + k * p(24);
                Stroke(f, bx + p(20), ly, cx - p(20), ly, std::max(3, w - 1));
            }
            FilledStar(f, cx + bw / 4, cy + p(6), p(30), true);
            break;
        }
        case EnglishArt::Bed: {
            const int left = cx - px_p(86), right = cx + px_p(86);
            const int top_y = cy - p(46), bed_y = cy + p(16), leg_bot = cy + p(62);
            FillRoundRect(f, left, top_y, p(16), leg_bot - top_y, p(6), true);
            FillRoundRect(f, right - p(16), cy - p(10), p(16), leg_bot - (cy - p(10)), p(6), true);
            Blob(f, left + p(42), bed_y - p(18), p(28), p(18), w);
            FillRoundRect(f, left + p(14), bed_y - p(6), (right - left) - p(28), p(44), p(12), true);
            FillRoundRect(f, left + p(22), bed_y + p(2), (right - left) - p(44), p(28), p(8), false);
            ShadeRect(f, left + p(62), bed_y + p(2), (right - left) - p(86), p(28), 5);
            FillRoundRect(f, left + p(10), bed_y + p(30), (right - left) - p(20), p(14), p(4), true);
            break;
        }
        case EnglishArt::Cloud: {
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
            const int n = art == static_cast<uint16_t>(EnglishArt::One)   ? 1
                        : art == static_cast<uint16_t>(EnglishArt::Two)   ? 2
                                                                          : 3;
            const char num_str[2] = {static_cast<char>('0' + n), '\0'};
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
    const EnglishVisualSnap* snap = g.eng_snap;
    const auto vmode = snap ? snap->view_mode : static_cast<EnglishViewMode>(g.sd);

    // ---- Mode 0 & 1: CategorySelect / UnitSelect (Shelf + Upper Hero + 3-Card Rail) ----
    if (vmode == EnglishViewMode::CategorySelect || vmode == EnglishViewMode::UnitSelect) {
        const bool is_cat = (vmode == EnglishViewMode::CategorySelect);
        DrawEnglishTopHeader(f, snap, snap ? snap->title_zh_fallback : "学英语",
                             snap ? snap->header_ascii : "");

        // Left seated TuanTuan (y < 285 strictly above kGameRailTop = 296)
        HalfBodyBehind(f, 154, 152, 70, HalfBodyPose::PointRight);
        CatHead(f, 154, 152, 70, Emotion::Happy, Eyes::ByEmotion);
        HalfBodyFront(f, 154, 152, 70, HalfBodyPose::PointRight);
        if (snap && snap->star_count > 0) {
            DrawEnglishStarBadge(f, 314, 44, snap->star_count, snap->follow_star_burst);
        }

        // Upper Hero Stage Card (x = 324..640, y = 34..280, center x = 482)
        DrawCardPlate(f, 324, 34, 316, 246, 28, 4, 4, 4);
        if (snap && snap->hero_present) {
            if (snap->has_hero_bits) {
                BlitMonoMask(f, 482 - kKepHeroW / 2, 42, kKepHeroW, kKepHeroH, kKepHeroW / 8,
                             snap->hero_bits, true);
            } else if (snap->hero_fallback_art != 0) {
                GameArtIcon(f, snap->hero_fallback_art, 482, 138, 76);
            }
            char line[80]{};
            if (snap->hero_title_en[0] && snap->hero_sub_en[0]) {
                std::snprintf(line, sizeof(line), "%s  %s", snap->hero_title_en, snap->hero_sub_en);
            } else if (snap->hero_title_en[0]) {
                std::snprintf(line, sizeof(line), "%s", snap->hero_title_en);
            }
            if (line[0]) {
                DrawEngSmallCentered(f, 482, 242, line, true, 0);
            }
        }

        DrawEnglishRightCoach(f, is_cat ? "拨轮选类" : "拨轮选卡",
                              is_cat ? "短按进入" : "短按开始", "长按返回");

        // Bottom 3-Card Rail
        if (snap) {
            const uint8_t n = std::min<uint8_t>(snap->rail_count, 3);
            for (uint8_t i = 0; i < n; ++i) {
                DrawEnglishRailCard(f, GameCardX(i, n), snap->rail_cards[i],
                                    i == snap->rail_highlight, /*show_label=*/true);
            }
        }
        return;
    }

    // ---- Mode 3: Unit Listen & Pick Quiz (3-Option Picture Cards) ----
    if (vmode == EnglishViewMode::Quiz) {
        const GameFeedback fb = snap ? snap->quiz_feedback : g.feedback;
        const char* hint_zh = fb == GameFeedback::Right    ? "答对啦 真棒"
                            : fb == GameFeedback::TryAgain ? "别急 换一张试试"
                            : fb == GameFeedback::Reveal   ? "看看正确是这一张"
                                                           : "仔细听是哪种声音";
        DrawTopSafeHintZh(f, 482, 3, hint_zh, 1);

        const Emotion emo = fb == GameFeedback::Right    ? Emotion::Happy
                          : fb == GameFeedback::TryAgain ? Emotion::Curious
                                                         : Emotion::Listening;
        const Eyes eyes = fb == GameFeedback::Right  ? Eyes::Laugh
                        : fb == GameFeedback::Reveal ? Eyes::WinkLeft
                                                     : Eyes::ByEmotion;
        const HalfBodyPose pose = fb == GameFeedback::Right    ? HalfBodyPose::CheerUp
                                : fb == GameFeedback::TryAgain ? HalfBodyPose::ChinThink
                                                               : HalfBodyPose::CupEar;
        HalfBodyBehind(f, 154, 152, 70, pose);
        CatHead(f, 154, 152, 70, emo, eyes);
        HalfBodyFront(f, 154, 152, 70, pose);
        if (fb == GameFeedback::Right) {
            Heart(f, 52, 64, 22);
            Heart(f, 254, 54, 16);
            Sparkle(f, 276, 150, 14);
        } else if (fb == GameFeedback::TryAgain) {
            QuestionMark(f, 274, 84, 22, 8);
        } else if (fb == GameFeedback::Reveal) {
            Sparkle(f, 262, 74, 16);
        }

        // Upper Stage Card
        DrawCardPlate(f, 324, 34, 316, 246, 28, 4, 4, 4);
        if (snap && snap->star_count > 0) {
            DrawEnglishStarBadge(f, 626, 44, snap->star_count, snap->follow_star_burst);
        }
        if ((fb == GameFeedback::Right || fb == GameFeedback::Reveal) && snap && snap->word_en[0]) {
            DrawEngSmallCentered(f, 482, 54, snap->header_ascii, true, 0);
            DrawEnglishWordFit(f, 482, 108, snap->word_en);
            if (snap->has_word_zh_bits && snap->word_zh_w > 0) {
                const int pw = std::max<int>(140, snap->word_zh_w + 48);
                FillRoundRect(f, 482 - pw / 2, 198, pw, 42, 21, true);
                BlitMonoMask(f, 482 - snap->word_zh_w / 2, 207, snap->word_zh_w, kKepWordZhH,
                             kKepWordZhW / 8, snap->word_zh_bits, false);
            } else if (snap->word_zh_fallback[0]) {
                const int zw = MeasureZhTextWidth(snap->word_zh_fallback, 2, ZhSize::Large);
                const int pw = std::max(140, zw + 48);
                FillRoundRect(f, 482 - pw / 2, 198, pw, 42, 21, true);
                DrawZhText(f, 482 - zw / 2, 208, snap->word_zh_fallback, false, 2, ZhSize::Large);
            }
        } else {
            GameArtIcon(f, static_cast<uint16_t>(GameArt::Listen), 482, 138, 72);
            if (snap && snap->header_ascii[0]) {
                DrawEngSmallCentered(f, 482, 236, snap->header_ascii, true, 1);
            }
        }

        DrawEnglishRightCoach(f, "拨轮选卡", "短按确认", "长按返回");

        // Bottom 3-Option Picture Cards
        if (snap) {
            const uint8_t n = std::min<uint8_t>(snap->rail_count, 3);
            for (uint8_t i = 0; i < n; ++i) {
                DrawEnglishRailCard(f, GameCardX(i, n), snap->rail_cards[i],
                                    i == snap->rail_highlight, /*show_label=*/false);
            }
        } else {
            const uint8_t n = std::min<uint8_t>(g.option_count, 3);
            for (uint8_t i = 0; i < n; ++i) {
                DrawGameAnswerCard(f, GameCardX(i, n), g.options[i], 0, nullptr, i == g.highlight);
            }
        }
        return;
    }

    // ---- Mode 2: Browse Flashcard Deck (1..10 Words + Quiz Entry Card) ----
    const auto cat = static_cast<EnglishCategory>(g.sa < kEnglishCategoryCount ? g.sa : 0);
    const uint8_t deck_words = (snap && snap->deck_words > 0) ? snap->deck_words : kEnglishWordsPerCategory;
    const uint8_t card_idx = snap ? snap->deck_cursor : (g.sb <= deck_words ? g.sb : 0);
    const bool is_quiz_card = snap ? snap->is_quiz_card : (card_idx >= deck_words);
    const bool zh_active = snap ? snap->zh_active : ((g.sc != 0) && !is_quiz_card);
    const uint8_t deck_kind = snap ? snap->deck_kind : 0;
    const bool follow_allowed = snap && snap->follow_allowed && !is_quiz_card;
    const EnglishFollowState follow_state =
        (snap && !is_quiz_card) ? snap->follow_state : EnglishFollowState::Idle;
    const EnglishWordEntry* fallback_entry =
        (!snap && !is_quiz_card) ? EnglishWordAt(cat, card_idx) : nullptr;

    // 1. Top Safe Header (strictly inside x in [250..630], y < 38, ZERO U+00B7)
    if (follow_state == EnglishFollowState::Recording) {
        DrawTopSafeHintZh(f, 486, 6, "正在录音 松手对比", 1);
    } else if (follow_state == EnglishFollowState::PlayingCompare) {
        DrawTopSafeHintZh(f, 486, 6, "先听自己 再听示范", 1);
    } else if (is_quiz_card) {
        const char* cat_zh = snap ? snap->title_zh_fallback : EnglishCategoryTitleZh(cat);
        const char* q_tag = "听音挑战";
        const bool use_bits = snap && snap->has_title_zh_bits && snap->title_zh_w > 0;
        const int w_cat = use_bits ? snap->title_zh_w : MeasureZhTextWidth(cat_zh, 1, ZhSize::Large);
        const int w_tag = MeasureZhTextWidth(q_tag, 1, ZhSize::Large);
        const int gap = 16;
        const int total_w = w_cat + gap + w_tag;
        int x0 = 486 - total_w / 2;
        if (x0 < 252) x0 = 252;
        if (x0 + total_w > 628) x0 = 628 - total_w;
        if (use_bits) {
            BlitMonoMask(f, x0, 5, snap->title_zh_w, kKepTitleZhH, kKepTitleZhW / 8,
                         snap->title_zh_bits, true);
        } else {
            DrawZhText(f, x0, 6, cat_zh, true, 1, ZhSize::Large);
        }
        DrawZhText(f, x0 + w_cat + gap, 6, q_tag, true, 1, ZhSize::Large);
    } else {
        char idx_fallback[20]{};
        if (!snap || !snap->header_ascii[0]) {
            std::snprintf(idx_fallback, sizeof(idx_fallback), "%u / %u",
                          static_cast<unsigned>(card_idx + 1), static_cast<unsigned>(deck_words));
        }
        DrawEnglishTopHeader(f, snap, snap ? snap->title_zh_fallback : EnglishCategoryTitleZh(cat),
                             (snap && snap->header_ascii[0]) ? snap->header_ascii : idx_fallback);
    }

    // 2. Left Companion TuanTuan (y < 285, cute seated lower body)
    const Emotion emotion = follow_state == EnglishFollowState::Recording      ? Emotion::Listening
                          : follow_state == EnglishFollowState::PlayingCompare ? Emotion::Happy
                          : is_quiz_card                                       ? Emotion::Happy
                          : zh_active                                          ? Emotion::Curious
                                                                               : Emotion::Speaking;
    const Eyes eyes = (is_quiz_card || follow_state == EnglishFollowState::PlayingCompare)
                          ? Eyes::Laugh
                          : Eyes::ByEmotion;
    const HalfBodyPose pose = follow_state == EnglishFollowState::Recording      ? HalfBodyPose::CupEar
                            : follow_state == EnglishFollowState::PlayingCompare ? HalfBodyPose::CheerUp
                            : is_quiz_card                                       ? HalfBodyPose::CheerUp
                                                                                 : HalfBodyPose::PointRight;
    HalfBodyBehind(f, 146, 152, 70, pose);
    CatHead(f, 146, 152, 70, emotion, eyes);
    HalfBodyFront(f, 146, 152, 70, pose);
    if (follow_state == EnglishFollowState::Recording) {
        Arc(f, 224, 134, 12, 14, -45, 45, 3, true);
        Arc(f, 224, 134, 22, 24, -45, 45, 3, true);
    } else if (follow_state == EnglishFollowState::PlayingCompare) {
        Sparkle(f, 238, 110, 11);
    }

    // Speech bubble badge (y >= 42, clear of InStatusBox)
    {
        const int bx = 222, by = 42, bw = 54, bh = 30;
        if (zh_active) {
            const char* badge = deck_kind == 1 ? "讲解"
                              : deck_kind == 2 ? "赏析"
                                               : "中文";
            FillRoundRect(f, bx, by, bw, bh, 11, true);
            const int zw = MeasureZhTextWidth(badge, 1, ZhSize::Medium);
            DrawZhText(f, bx + (bw - zw) / 2, by + 6, badge, false, 1, ZhSize::Medium);
        } else {
            FillRoundRect(f, bx, by, bw, bh, 11, false);
            RoundRectRing(f, bx, by, bw, bh, 11, 3);
            if (deck_kind == 1 || deck_kind == 2) {
                const char* badge = deck_kind == 1 ? "字" : "诗";
                const int zw = MeasureZhTextWidth(badge, 1, ZhSize::Medium);
                DrawZhText(f, bx + (bw - zw) / 2, by + 6, badge, true, 1, ZhSize::Medium);
            } else {
                DrawEngSmallCentered(f, bx + bw / 2, by + (bh - kEngSmallLineH) / 2 - 1, "ABC", true, 0);
            }
        }
    }

    // 3. Lower-left Deck Progress Panel (up to 10 dots in 2x5 grid + Quiz star badge)
    {
        DrawCardPlate(f, 40, 304, 212, 152, 20, 3, 3, 3);
        const char* sub_title = is_quiz_card   ? "听音小挑战"
                              : deck_kind == 1 ? (zh_active ? "字形讲解" : "象形识字")
                              : deck_kind == 2 ? (zh_active ? "古诗赏析" : "古诗朗诵")
                                               : (zh_active ? "中文释义" : "纯英文点读");
        const int tw = MeasureZhTextWidth(sub_title, 1, ZhSize::Medium);
        DrawZhText(f, 146 - tw / 2, 318, sub_title, true, 1, ZhSize::Medium);
        Stroke(f, 64, 344, 228, 344, 2);

        const uint8_t cols = deck_words > 8 ? 5 : 4;
        const int pitch = cols == 5 ? 28 : 34;
        const int x_start = cols == 5 ? 64 : 76;
        for (uint8_t i = 0; i < deck_words && i < 10; ++i) {
            const int row = i / cols;
            const int col = i % cols;
            const int dx = x_start + col * pitch;
            const int dy = 368 + row * 32;
            if (i == card_idx) {
                Disk(f, dx, dy, 9, true);
                Disk(f, dx, dy, 4, false);
            } else {
                Ring(f, dx, dy, 7, 7, 2);
            }
        }
        const int star_x = cols == 5 ? 226 : 220;
        if (is_quiz_card) {
            Disk(f, star_x, 384, 15, true);
            FilledStar(f, star_x, 384, 10, false);
        } else {
            FilledStar(f, star_x, 384, 12, true);
        }

        const char* tip = is_quiz_card   ? "短按开始闯关"
                        : deck_kind == 1 ? (zh_active ? "再按听读音" : "短按听讲解")
                        : deck_kind == 2 ? (zh_active ? "再按听朗诵" : "短按听赏析")
                                         : (zh_active ? "再按重听英文" : "短按听中文");
        const int tip_w = MeasureZhTextWidth(tip, 1, ZhSize::Medium);
        DrawZhText(f, 146 - tip_w / 2, 424, tip, true, 1, ZhSize::Medium);
    }

    // 4. Center-Right Main Oversized Flashcard (x = 282..690, y = 42..460)
    constexpr int kCardX = 282, kCardY = 42, kCardW = 408, kCardH = 418;
    constexpr int kCx = kCardX + kCardW / 2;  // 486
    DrawCardPlate(f, kCardX, kCardY, kCardW, kCardH, 26, 4, 4, 4);

    if (is_quiz_card) {
        Arc(f, kCx, 152, 68, 66, 185, 355, 11);
        FillRoundRect(f, kCx - 80, 144, 24, 52, 10, true);
        FillRoundRect(f, kCx + 56, 144, 24, 52, 10, true);
        FilledStar(f, kCx, 168, 46, true);
        Sparkle(f, kCx - 98, 92, 13);
        Sparkle(f, kCx + 98, 92, 13);

        Stroke(f, kCardX + 34, 268, kCardX + kCardW - 34, 268, 2);
        DrawEngLargeCentered(f, kCx, 276, "Quiz!", true, 2);

        FillRoundRect(f, kCx - 126, 376, 252, 52, 26, true);
        const char* cta = "短按开始听音找卡";
        const int cw = MeasureZhTextWidth(cta, 1, ZhSize::Large);
        DrawZhText(f, kCx - cw / 2, 391, cta, false, 1, ZhSize::Large);
        if (snap && snap->star_count > 0) {
            DrawEnglishStarBadge(f, kCardX + kCardW - 14, kCardY + 12, snap->star_count, false);
        }
    } else {
        // Hero illustration (240x192 KEP1 bitmap or fallback GameArtIcon)
        if (snap && snap->has_hero_bits) {
            BlitMonoMask(f, kCx - kKepHeroW / 2, 54, kKepHeroW, kKepHeroH, kKepHeroW / 8,
                         snap->hero_bits, true);
        } else {
            const uint16_t art_id = (snap && snap->hero_fallback_art) ? snap->hero_fallback_art
                                  : (fallback_entry ? fallback_entry->art : 0);
            if (art_id) GameArtIcon(f, art_id, kCx, 150, 86);
        }

        if (follow_state == EnglishFollowState::Recording) {
            const char* badge = "跟读对比";
            const int bw_txt = MeasureZhTextWidth(badge, 1, ZhSize::Medium);
            const int bw = std::max(94, bw_txt + 22);
            const int bh = 28;
            const int bx = kCardX + kCardW - 14 - bw;
            const int by = kCardY + 12;
            FillRoundRect(f, bx - 2, by - 2, bw + 4, bh + 4, 16, false);
            FillRoundRect(f, bx, by, bw, bh, 14, true);
            DrawZhText(f, bx + (bw - bw_txt) / 2, by + 5, badge, false, 1, ZhSize::Medium);
        } else if (snap && snap->star_count > 0) {
            DrawEnglishStarBadge(f, kCardX + kCardW - 14, kCardY + 12, snap->star_count,
                                 snap->follow_star_burst);
        }

        // Dotted divider
        for (int dx = kCardX + 34; dx <= kCardX + kCardW - 34; dx += 12) {
            FillRect(f, dx, 256, 6, 2, true);
        }

        const char* word_en = (snap && snap->word_en[0]) ? snap->word_en
                            : (fallback_entry ? fallback_entry->word_en : "");
        const char* sub_en = (snap && snap->sub_en[0]) ? snap->sub_en : "";
        const bool has_sub = sub_en[0] != '\0';
        DrawEnglishWordFit(f, kCx, has_sub ? 264 : 284, word_en);
        if (has_sub) {
            DrawEngSmallCentered(f, kCx, 330, sub_en, true, 0);
        }

        // Interactive Chinese meaning pill (KEP1 22px bitmap or ROM fallback)
        const bool use_zh_bits = snap && snap->has_word_zh_bits && snap->word_zh_w > 0;
        const char* word_zh = (snap && snap->word_zh_fallback[0]) ? snap->word_zh_fallback
                            : (fallback_entry ? fallback_entry->word_zh : "");
        const int zh_w = use_zh_bits ? snap->word_zh_w : MeasureZhTextWidth(word_zh, 2, ZhSize::Large);
        const int pill_w = std::min(kCardW - 44, std::max(176, zh_w + 84));
        const int pill_h = 50;
        const int pill_x = kCx - pill_w / 2;
        const int pill_y = 382;
        if (zh_active) {
            FillRoundRect(f, pill_x, pill_y, pill_w, pill_h, 25, true);
            if (use_zh_bits) {
                BlitMonoMask(f, kCx - zh_w / 2 - 8, pill_y + 13, snap->word_zh_w, kKepWordZhH,
                             kKepWordZhW / 8, snap->word_zh_bits, false);
            } else {
                DrawZhText(f, kCx - zh_w / 2 - 8, pill_y + 14, word_zh, false, 2, ZhSize::Large);
            }
            const int sx = kCx + zh_w / 2 + 6;
            const int sy = pill_y + pill_h / 2;
            Arc(f, sx, sy, 8, 10, -45, 45, 3, false);
            Arc(f, sx, sy, 15, 17, -45, 45, 3, false);
        } else {
            FillRoundRect(f, pill_x, pill_y, pill_w, pill_h, 25, false);
            RoundRectRing(f, pill_x, pill_y, pill_w, pill_h, 25, 3);
            if (use_zh_bits) {
                BlitMonoMask(f, kCx - zh_w / 2, pill_y + 13, snap->word_zh_w, kKepWordZhH,
                             kKepWordZhW / 8, snap->word_zh_bits, true);
            } else {
                DrawZhText(f, kCx - zh_w / 2, pill_y + 14, word_zh, true, 2, ZhSize::Large);
            }
        }
    }

    // 5. Right-side dial coach
    if (follow_state == EnglishFollowState::Recording) {
        DrawEnglishRightCoach(f, "按住侧键", "跟读对比", "长按返回");
    } else if (follow_state == EnglishFollowState::PlayingCompare) {
        DrawEnglishRightCoach(f, "跟读对比", "拨轮翻卡", "长按返回");
    } else {
        const char* press_coach = is_quiz_card   ? "短按开始"
                                : deck_kind == 1 ? "短按讲解"
                                : deck_kind == 2 ? "短按赏析"
                                                 : "短按中文";
        DrawEnglishRightCoach(f, "拨轮翻卡", press_coach,
                              follow_allowed ? "按住跟读" : "长按返回");
    }
}
