// V9 2D parent menu additions (docs/V9_MENU_DEEPENING_PROPOSAL.md §2.5 P1-P3),
// included by scene_model.cc inside its anonymous namespace.
// Draws page-2 rows AgeBand and MicActivity and the read-only page-3 weekly
// overview; stays strictly clear of SceneComposer::InStatusBox.

void OverviewStar(MonoFrame& f, int cx, int cy, int outer, bool ink = true) {
    const int inner = outer * 42 / 100;
    int ox[5], oy[5], ix[5], iy[5];
    for (int k = 0; k < 5; ++k) {
        const double a = (-90 + 72 * k) * kPi / 180.0, b = a + 36 * kPi / 180.0;
        ox[k] = cx + static_cast<int>(std::lround(outer * std::cos(a)));
        oy[k] = cy + static_cast<int>(std::lround(outer * std::sin(a)));
        ix[k] = cx + static_cast<int>(std::lround(inner * std::cos(b)));
        iy[k] = cy + static_cast<int>(std::lround(inner * std::sin(b)));
    }
    for (int k = 0; k < 5; ++k) {
        FillTriangle(f, cx, cy, ox[k], oy[k], ix[k], iy[k], ink);
        FillTriangle(f, cx, cy, ox[k], oy[k], ix[(k + 4) % 5], iy[(k + 4) % 5], ink);
    }
}

void ParentIconV9(MonoFrame& f, ParentItem item, int cx, int cy, bool ink) {
    if (item == ParentItem::BirthMonth) {  // uppercase 'M' badge before two-digit month
        FillRect(f, 112, cy - 12, 4, 25, ink);
        FillRect(f, 132, cy - 12, 4, 25, ink);
        Stroke(f, 114, cy - 10, 124, cy + 2, 4, ink);
        Stroke(f, 133, cy - 10, 124, cy + 2, 4, ink);
    } else if (item == ParentItem::BirthDay) {  // uppercase 'D' badge before two-digit day
        FillRect(f, 114, cy - 12, 4, 25, ink);
        FillRect(f, 114, cy - 12, 10, 4, ink);
        FillRect(f, 114, cy + 9, 10, 4, ink);
        Arc(f, 123, cy, 11, 11, -85, 85, 4, ink);
    } else if (item == ParentItem::AgeBand) {  // child silhouette + height ruler ticks
        Disk(f, cx - 8, cy - 6, 6, ink);
        FillRoundRect(f, cx - 15, cy + 2, 14, 12, 4, ink);
        FillRect(f, cx + 6, cy - 15, 3, 30, ink);
        for (int k = 0; k < 4; ++k)
            FillRect(f, cx + 9, cy - 14 + k * 9, (k % 2 == 0) ? 9 : 6, 3, ink);
    } else if (item == ParentItem::MicActivity) {  // capsule microphone on stand
        FillRoundRect(f, cx - 6, cy - 16, 12, 18, 6, ink);
        Arc(f, cx, cy - 4, 11, 11, 0, 180, 3, ink);
        FillRect(f, cx - 2, cy + 7, 4, 7, ink);
        FillRect(f, cx - 9, cy + 13, 18, 3, ink);
    }
}

void ParentValueV9(MonoFrame& f, const ParentView& view, ParentItem item, int cy, bool ink) {
    if (item == ParentItem::AgeBand) {
        const uint8_t band = view.care.age_band;
        const int y = cy - kDigitH / 2;
        if (band == 0) {
            FillRect(f, kParentValueX, cy - 3, 44, 6, ink);
        } else if (band <= 3) {
            // Hyphenated age range: "3-4", "4-5", "5-6" (never a bare single digit).
            Digit(f, kParentValueX, y, 2 + band, ink);
            FillRect(f, kParentValueX + kDigitW + 7, cy - 2, 14, 5, ink);
            Digit(f, kParentValueX + kDigitW + 28, y, 3 + band, ink);
        } else {
            Digit(f, kParentValueX, y, 6, ink);
            FillRect(f, kParentValueX + kDigitW + 8, cy - 2, 16, 4, ink);
            FillRect(f, kParentValueX + kDigitW + 14, cy - 8, 4, 16, ink);
        }
    } else if (item == ParentItem::MicActivity) {
        Switch(f, kParentValueX, cy, view.care.mic_enabled, ink);
    }
}

void OverviewCount(MonoFrame& f, int cx, int y, uint16_t raw) {
    const int n = std::min<int>(raw, 999);
    constexpr int w = kDigitW, h = kDigitH, t = kSegT, gap = 6;
    if (n < 10) {
        SizedDigit(f, cx - w / 2, y, n, w, h, t, true);
    } else if (n < 100) {
        const int x0 = cx - (2 * w + gap) / 2;
        SizedDigit(f, x0, y, n / 10, w, h, t, true);
        SizedDigit(f, x0 + w + gap, y, n % 10, w, h, t, true);
    } else {
        const int x0 = cx - (3 * w + 2 * gap) / 2;
        SizedDigit(f, x0, y, n / 100, w, h, t, true);
        SizedDigit(f, x0 + w + gap, y, (n / 10) % 10, w, h, t, true);
        SizedDigit(f, x0 + 2 * (w + gap), y, n % 10, w, h, t, true);
    }
}

const char* ParentRowTitleZh(ParentItem item) {
    switch (item) {
        case ParentItem::Wake: return "早起时间";
        case ParentItem::Evening: return "晚睡时间";
        case ParentItem::QuietStart: return "安静开始";
        case ParentItem::QuietEnd: return "安静结束";
        case ParentItem::Nap: return "午休开关";
        case ParentItem::Volume: return "音量上限";
        case ParentItem::QuietVolume: return "夜间音量";
        case ParentItem::Motion: return "体感开关";
        case ParentItem::Server: return "服务配对";
        case ParentItem::Habit: return "习惯提醒";
        case ParentItem::BirthMonth: return "生日月份";
        case ParentItem::BirthDay: return "生日日期";
        case ParentItem::AgeBand: return "孩子年龄";
        case ParentItem::MicActivity: return "麦克风";
    }
    return nullptr;
}

void ParentOverviewBody(MonoFrame& f, const ParentOverview& ov) {
    // Upper band (y 82..258): 4 row icons + 2-char Chinese row legends on the left + 7 daily columns.
    Disk(f, 30, 108, 10);
    FillRect(f, 29, 94, 3, 6);
    Ring(f, 25, 146, 8, 8, 3);
    Ring(f, 37, 153, 5, 5, 2);
    Sparkle(f, 30, 190, 12);
    CheckMark(f, 30, 232, 9, 4, true);
    DrawZhText(f, 54, 106 - kZhFontHeight / 2, "喂食", true, 1);
    DrawZhText(f, 54, 148 - kZhFontHeight / 2, "洗护", true, 1);
    DrawZhText(f, 54, 190 - kZhFontHeight / 2, "游戏", true, 1);
    DrawZhText(f, 54, 232 - kZhFontHeight / 2, "习惯", true, 1);

    for (int d = 0; d < 7; ++d) {
        const int x0 = 112 + d * 96;
        RoundRectRing(f, x0, 82, 80, 176, 12, d == 6 ? 5 : 3);
        const uint8_t mask = ov.week_masks[static_cast<size_t>(d)];
        for (int b = 0; b < 4; ++b) {
            const int cy = 106 + b * 42;
            if ((mask & (1u << b)) != 0) {
                FillRoundRect(f, x0 + 22, cy - 13, 36, 26, 7);
                CheckMark(f, x0 + 40, cy, 7, 3, false);
            } else {
                Ring(f, x0 + 40, cy, 5, 5, 2);
            }
        }
    }

    DrawZhCentered(f, 400, 264, "近七天陪伴打卡 · 累计成长统计", true, false, 1);

    // Lower band (y 284..452): 5 summary tiles (books, games, cares, stars, stage).
    static constexpr const char* kTileLabels[5] = {"绘本", "游戏", "照顾", "星星", "成长"};
    for (int i = 0; i < 5; ++i) {
        const int x0 = 24 + i * 153, cx = x0 + 70, cy = 324;
        RoundRectRing(f, x0, 284, 140, 168, 14, 3);
        switch (i) {
            case 0:  // books
                RoundRectRing(f, cx - 26, cy - 18, 25, 34, 3, 3);
                RoundRectRing(f, cx + 1, cy - 18, 25, 34, 3, 3);
                FillRect(f, cx - 19, cy - 8, 11, 3);
                FillRect(f, cx - 19, cy, 11, 3);
                FillRect(f, cx + 8, cy - 8, 11, 3);
                FillRect(f, cx + 8, cy, 11, 3);
                OverviewCount(f, cx, 382, ov.books);
                break;
            case 1:  // games
                RoundRectRing(f, cx - 20, cy - 20, 40, 40, 8, 3);
                Disk(f, cx - 9, cy - 9, 4);
                Disk(f, cx, cy, 4);
                Disk(f, cx + 9, cy + 9, 4);
                OverviewCount(f, cx, 382, ov.games);
                break;
            case 2:  // cares
                Heart(f, cx, cy - 4, 20);
                OverviewCount(f, cx, 382, ov.cares);
                break;
            case 3:  // total stars
                OverviewStar(f, cx, cy, 22, true);
                OverviewCount(f, cx, 382, ov.total_stars);
                break;
            case 4: {  // growth stage (0..3)
                const int st = Clamp(static_cast<int>(ov.growth_stage), 0, 3);
                CatHead(f, cx, cy + 4, 20 + st * 3, Emotion::Happy);
                for (int s = 0; s < 4; ++s) {
                    const int px = cx - 36 + s * 24;
                    if (s <= st) Disk(f, px, 398, 7);
                    else Ring(f, px, 398, 7, 7, 3);
                }
                break;
            }
        }
        DrawZhCentered(f, cx, 428, kTileLabels[i], true, false, 2);
    }
}
