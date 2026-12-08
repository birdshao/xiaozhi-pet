// V9 C5: Sunday bedtime diary page 2 ("this week"), included by scene_model.cc
// right above DiaryScene. Draws a 7-day x 4-activity grid inside the diary
// notebook (y = 44..440), keeping the status corner boxes (y < 40) clear.

void DiaryPageDots(MonoFrame& f, uint8_t page) {
    for (uint8_t p = 0; p < 2; ++p) {
        const int x = 516 + static_cast<int>(p) * 32, y = 418;
        if (p == page) Disk(f, x, y, 7);
        else Ring(f, x, y, 6, 6, 2);
    }
}

void WeekDiaryScene(MonoFrame& f, const CareView& c) {
    DrawZhCentered(f, 192, 54, "本周陪伴回顾", true, false, 1, ZhSize::Large);
    HalfBodyBehind(f, 150, 182, 60, HalfBodyPose::PointRight);
    CatHead(f, 150, 182, 60, Emotion::Happy, Eyes::Laugh);
    Accessories(f, c.worn, 0, 150, 182, 60);
    HalfBodyFront(f, 150, 182, 60, HalfBodyPose::PointRight, c.worn[kSlotNeck] == 0);
    // Notebook frame (stays strictly at y >= 44, clear of y < 40 status boxes).
    RoundRectRing(f, 300, 44, 468, 396, 24, 6);
    Stroke(f, 368, 52, 368, 432, 2);

    constexpr int kRowY[4] = {124, 194, 264, 334};
    constexpr uint8_t kRowBits[4] = {
        kCareWeekEat, kCareWeekCare, kCareWeekPlay, kCareWeekHabit,
    };

    // Row legend icons in the left margin of the notebook (x = 336).
    FoodIcon(f, 1, 336, kRowY[0], 18);
    Ring(f, 330, kRowY[1] + 4, 9, 9, 3);
    Ring(f, 344, kRowY[1] - 6, 6, 6, 2);
    FilledStar(f, 336, kRowY[2], 14);
    CheckMark(f, 336, kRowY[3], 12, 4, true);

    // 7 day columns: oldest (day - 6) .. Sunday (day).
    for (uint8_t col = 0; col < kCareWeekDays; ++col) {
        const int cx = 402 + static_cast<int>(col) * 54;
        if (col + 1 == kCareWeekDays) FilledStar(f, cx, 74, 8);
        else Disk(f, cx, 74, 4);

        const uint8_t mask = c.week[col];
        for (int r = 0; r < 4; ++r) {
            const int ry = kRowY[r];
            RoundRectRing(f, cx - 20, ry - 22, 40, 44, 8, 2);
            if (!(mask & kRowBits[r])) continue;
            switch (r) {
                case 0: Heart(f, cx, ry - 8, 10); break;
                case 1: Sparkle(f, cx, ry, 11); break;
                case 2: FilledStar(f, cx, ry + 1, 12); break;
                case 3: CheckMark(f, cx, ry, 11, 4, true); break;
            }
        }
    }
    DrawZhCentered(f, 566, 376, "喂食 · 洗护 · 游戏 · 习惯", true, false, 1, ZhSize::Medium);
    DiaryPageDots(f, 1);
}
