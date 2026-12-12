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

// V10 parent menu archive icons & values (SaveSlot, SdBackup, SdRestore on page 2).
// Every pixel stays strictly inside [cy - 16, cy + 16] so per-row partial refreshes
// never cross [72 + slot * 45, 72 + (slot + 1) * 45).
void DrawParentSaveSlotIcon(MonoFrame& f, int cx, int cy, bool ink) {
    FillRoundRect(f, cx - 18, cy - 15, 16, 6, 2, ink);
    RoundRectRing(f, cx - 18, cy - 11, 36, 26, 5, 3, ink);
    FillRect(f, cx - 11, cy + 1, 22, 4, ink);
}

void DrawParentSdCardIcon(MonoFrame& f, int cx, int cy, bool restore, bool ink) {
    // SD card body on left with clipped top-right corner + 3 contact pins.
    const int x0 = cx - 18, y0 = cy - 15, w = 24, h = 30;
    RoundRectRing(f, x0, y0, w, h, 4, 3, ink);
    FillTriangle(f, x0 + w - 7, y0, x0 + w - 1, y0, x0 + w - 1, y0 + 6, !ink);
    Stroke(f, x0 + w - 7, y0 + 1, x0 + w - 2, y0 + 6, 3, ink);
    for (int k = 0; k < 3; ++k) FillRect(f, x0 + 5 + k * 5, y0 + 5, 3, 7, ink);
    // Directional transfer arrow on right: down = backup to card, up = restore from card.
    const int ax = cx + 16;
    if (!restore) {
        FillRect(f, ax - 2, cy - 13, 5, 16, ink);
        FillTriangle(f, ax - 8, cy + 2, ax + 8, cy + 2, ax, cy + 13, ink);
    } else {
        FillTriangle(f, ax - 8, cy - 2, ax + 8, cy - 2, ax, cy - 13, ink);
        FillRect(f, ax - 2, cy - 3, 5, 16, ink);
    }
}

void DrawParentSaveSlotValue(MonoFrame& f, uint8_t raw_slot, int cy, bool ink) {
    const int active = Clamp(raw_slot == 0 ? 1 : static_cast<int>(raw_slot), 1, 3);
    for (int s = 1; s <= 3; ++s) {
        const int bx = kParentValueX + (s - 1) * 74;
        const int by = cy - 16, bw = 58, bh = 32;
        const bool chosen = (s == active);
        if (chosen) {
            FillRoundRect(f, bx, by, bw, bh, 9, ink);
            SizedDigit(f, bx + (bw - 14) / 2, cy - 11, s, 14, 22, 4, !ink);
        } else {
            RoundRectRing(f, bx, by, bw, bh, 9, 3, ink);
            SizedDigit(f, bx + (bw - 14) / 2, cy - 11, s, 14, 22, 4, ink);
        }
    }
}

void DrawParentSdActionValue(MonoFrame& f, bool restore, uint8_t save_status, int cy, bool ink) {
    if (!restore) {
        if (save_status == 1) {
            CheckMark(f, kParentValueX + 16, cy, 11, 4, ink);
            DrawZhText(f, kParentValueX + 38, cy - kZhMediumHeight / 2, "已备份", ink, 2,
                       ZhSize::Medium);
            return;
        }
        if (save_status == 2) {
            Cross(f, kParentValueX + 16, cy, 10, 4, ink);
            DrawZhText(f, kParentValueX + 38, cy - kZhMediumHeight / 2, "失败", ink, 2,
                       ZhSize::Medium);
            return;
        }
        RoundRectRing(f, kParentValueX, cy - 16, 108, 32, 9, 3, ink);
        DrawZhCentered(f, kParentValueX + 54, cy - kZhMediumHeight / 2, "短按备份", ink, false, 1,
                       ZhSize::Medium);
        return;
    }
    if (save_status == 3) {
        CheckMark(f, kParentValueX + 16, cy, 11, 4, ink);
        DrawZhText(f, kParentValueX + 38, cy - kZhMediumHeight / 2, "已恢复", ink, 2,
                   ZhSize::Medium);
        return;
    }
    if (save_status == 4) {
        Cross(f, kParentValueX + 16, cy, 10, 4, ink);
        DrawZhText(f, kParentValueX + 38, cy - kZhMediumHeight / 2, "失败", ink, 2,
                   ZhSize::Medium);
        return;
    }
    RoundRectRing(f, kParentValueX, cy - 16, 108, 32, 9, 3, ink);
    DrawZhCentered(f, kParentValueX + 54, cy - kZhMediumHeight / 2, "短按恢复", ink, false, 1,
                   ZhSize::Medium);
}

const char* ParentArchiveRowTitleZh(uint8_t raw_row) {
    switch (raw_row) {
        case 14: return "存档槽位";
        case 15: return "备份到卡";
        case 16: return "从卡恢复";
        default: return nullptr;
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
#ifdef KID_APP_HAS_PARENT_SAVE_ITEMS
    else if (item == ParentItem::SaveSlot) {
        DrawParentSaveSlotIcon(f, cx, cy, ink);
    } else if (item == ParentItem::SdBackup) {
        DrawParentSdCardIcon(f, cx, cy, /*restore=*/false, ink);
    } else if (item == ParentItem::SdRestore) {
        DrawParentSdCardIcon(f, cx, cy, /*restore=*/true, ink);
    }
#endif
    else if (item == ParentItem::HandsFree) {  // speech wave / direct talk icon
        RoundRectRing(f, cx - 16, cy - 13, 24, 19, 6, 3, ink);
        FillTriangle(f, cx - 10, cy + 5, cx - 2, cy + 5, cx - 12, cy + 13, ink);
        Arc(f, cx + 10, cy - 3, 7, 7, -45, 45, 3, ink);
        Arc(f, cx + 11, cy - 3, 12, 12, -45, 45, 3, ink);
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
#ifdef KID_APP_HAS_PARENT_SAVE_ITEMS
    else if (item == ParentItem::SaveSlot) {
        DrawParentSaveSlotValue(f, view.care.save_slot, cy, ink);
    } else if (item == ParentItem::SdBackup) {
        DrawParentSdActionValue(f, /*restore=*/false, view.care.save_status, cy, ink);
    } else if (item == ParentItem::SdRestore) {
        DrawParentSdActionValue(f, /*restore=*/true, view.care.save_status, cy, ink);
    }
#endif
    else if (item == ParentItem::HandsFree) {
        Switch(f, kParentValueX, cy, view.care.hands_free, ink);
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
#ifdef KID_APP_HAS_PARENT_SAVE_ITEMS
        case ParentItem::SaveSlot: return "存档槽位";
        case ParentItem::SdBackup: return "备份到卡";
        case ParentItem::SdRestore: return "从卡恢复";
#endif
        case ParentItem::HandsFree: return "直接对话";
        default: return ParentArchiveRowTitleZh(static_cast<uint8_t>(item));
    }
}

const char* ParentPageTitleZh(uint8_t page) {
    if (page == 0) return "时间与音量";
    if (page == 1) return "成长与存档";
    return "七天统计";
}

const char* ParentHabitNameZh(uint8_t habit) {
    switch (habit) {
        case 1: return "刷牙";
        case 2: return "洗手";
        case 3: return "整理";
        case 4: return "喝水";
        case 5: return "穿衣";
        case 6: return "蔬菜";
        case 7: return "早睡";
        case 8: return "阅读";
        default: return nullptr;
    }
}

void ParentOverviewBody(MonoFrame& f, const ParentOverview& ov) {
    // Upper band (y 78..251): 4 row icons + 18x18 Bold Chinese row legends + 7 daily columns.
    Disk(f, 24, 104, 10);
    FillRect(f, 23, 90, 3, 6);
    Ring(f, 19, 141, 8, 8, 3);
    Ring(f, 31, 148, 5, 5, 2);
    Sparkle(f, 24, 184, 12);
    CheckMark(f, 24, 225, 9, 4, true);
    DrawZhText(f, 46, 102 - kZhMediumHeight / 2, "喂食", true, 2, ZhSize::Medium);
    DrawZhText(f, 46, 143 - kZhMediumHeight / 2, "洗护", true, 2, ZhSize::Medium);
    DrawZhText(f, 46, 184 - kZhMediumHeight / 2, "游戏", true, 2, ZhSize::Medium);
    DrawZhText(f, 46, 225 - kZhMediumHeight / 2, "习惯", true, 2, ZhSize::Medium);

    for (int d = 0; d < 7; ++d) {
        const int x0 = 112 + d * 96;
        RoundRectRing(f, x0, 78, 80, 174, 12, d == 6 ? 5 : 3);
        const uint8_t mask = ov.week_masks[static_cast<size_t>(d)];
        for (int b = 0; b < 4; ++b) {
            const int cy = 102 + b * 41;
            if ((mask & (1u << b)) != 0) {
                FillRoundRect(f, x0 + 22, cy - 13, 36, 26, 7);
                CheckMark(f, x0 + 40, cy, 7, 3, false);
            } else {
                Ring(f, x0 + 40, cy, 5, 5, 2);
            }
        }
    }

    DrawZhCentered(f, 400, 258, "近七天陪伴打卡 · 累计成长统计", true, false, 1, ZhSize::Large);

    // Lower band (y 286..453): 5 summary tiles (books, games, cares, stars, stage) with 22x22 Bold labels.
    static constexpr const char* kTileLabels[5] = {"绘本", "游戏", "照顾", "星星", "成长"};
    for (int i = 0; i < 5; ++i) {
        const int x0 = 24 + i * 153, cx = x0 + 70, cy = 324;
        RoundRectRing(f, x0, 286, 140, 168, 14, 3);
        switch (i) {
            case 0:  // books
                RoundRectRing(f, cx - 26, cy - 18, 25, 34, 3, 3);
                RoundRectRing(f, cx + 1, cy - 18, 25, 34, 3, 3);
                FillRect(f, cx - 19, cy - 8, 11, 3);
                FillRect(f, cx - 19, cy, 11, 3);
                FillRect(f, cx + 8, cy - 8, 11, 3);
                FillRect(f, cx + 8, cy, 11, 3);
                OverviewCount(f, cx, 376, ov.books);
                break;
            case 1:  // games
                RoundRectRing(f, cx - 20, cy - 20, 40, 40, 8, 3);
                Disk(f, cx - 9, cy - 9, 4);
                Disk(f, cx, cy, 4);
                Disk(f, cx + 9, cy + 9, 4);
                OverviewCount(f, cx, 376, ov.games);
                break;
            case 2:  // cares
                Heart(f, cx, cy - 4, 20);
                OverviewCount(f, cx, 376, ov.cares);
                break;
            case 3:  // total stars
                OverviewStar(f, cx, cy, 22, true);
                OverviewCount(f, cx, 376, ov.total_stars);
                break;
            case 4: {  // growth stage (0..3)
                const int st = Clamp(static_cast<int>(ov.growth_stage), 0, 3);
                CatHead(f, cx, cy + 2, 20 + st * 3, Emotion::Happy);
                for (int s = 0; s < 4; ++s) {
                    const int px = cx - 36 + s * 24;
                    if (s <= st) Disk(f, px, 392, 7);
                    else Ring(f, px, 392, 7, 7, 3);
                }
                break;
            }
        }
        DrawZhCentered(f, cx, 420, kTileLabels[i], true, false, 3, ZhSize::Large);
    }
}
