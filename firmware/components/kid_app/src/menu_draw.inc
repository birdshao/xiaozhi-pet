// Menu card pictures (MenuArt, activity_list.h).
// Included by scene_model.cc inside its anonymous namespace (it uses the
// file's drawing primitives); not a translation unit of its own. Same
// (cx, cy, r) square as the other game pictures: bold, clean silhouettes
// tailored for 3-5 yo visual recognition without fine clutter.

void MenuArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    auto p = [r](int percent) { return r * percent / 100; };
    const int w = std::max(4, r / 9);
    switch (static_cast<MenuArt>(art)) {
        case MenuArt::Today:
            CatHead(f, cx - p(6), cy + p(20), r * 90 / 150, Emotion::Happy);
            Disk(f, cx + p(78), cy - p(66), p(18), false);
            Sparkle(f, cx + p(78), cy - p(66), p(20));
            Disk(f, cx - p(82), cy - p(64), p(14), false);
            Sparkle(f, cx - p(82), cy - p(64), p(15));
            break;
        case MenuArt::Brain: {
            // Large rounded flashcard with a bold five-point wisdom star inside.
            const int cw = p(154), ch = p(172);
            RoundRectRing(f, cx - cw / 2, cy - ch / 2, cw, ch, p(24), w + 1);
            FilledStar(f, cx, cy - p(10), p(52), true);
            Disk(f, cx - p(28), cy + p(54), std::max(4, p(9)));
            Disk(f, cx, cy + p(54), std::max(4, p(9)));
            Disk(f, cx + p(28), cy + p(54), std::max(4, p(9)));
            break;
        }
        case MenuArt::Move:
            GameBall(f, cx + p(22), cy - p(2), p(62));
            for (int k = -1; k <= 1; ++k)  // bold motion speed lines
                Stroke(f, cx - p(90), cy - p(2) + k * p(32), cx - p(46) + (k == 0 ? 0 : p(10)),
                       cy - p(2) + k * p(32), w + 1);
            Stroke(f, cx - p(78), cy + p(74), cx + p(88), cy + p(74), w + 1);
            break;
        case MenuArt::Sound:
            FillEllipse(f, cx - p(38), cy + p(52), p(38), p(28));
            FillRoundRect(f, cx - p(10), cy - p(74), std::max(6, p(14)), p(130), p(5));
            FillTriangle(f, cx - p(10), cy - p(74), cx + p(52), cy - p(42), cx - p(10), cy - p(8));
            for (int k = 1; k <= 2; ++k)
                Arc(f, cx + p(24), cy - p(4), p(30 + 26 * k), p(30 + 26 * k), -45, 45, w + 1);
            break;
        case MenuArt::Courses: {
            // Oversized hardcover stacked lesson book with clean white occlusion & star emblem.
            const int width = p(148), height = p(136);
            const int left = cx - p(84), top = cy - p(50);
            FillRoundRect(f, left + p(22), top - p(26), width, height, p(16), false);
            RoundRectRing(f, left + p(22), top - p(26), width, height, p(16), w);
            FillRoundRect(f, left - 3, top - 3, width + 6, height + 6, p(18), false);
            RoundRectRing(f, left, top, width, height, p(16), w + 1);
            Stroke(f, left + p(24), top + p(10), left + p(24), top + height - p(10), std::max(3, w));
            FilledStar(f, left + p(86), top + p(68), p(38), true);
            break;
        }
        case MenuArt::Envelope: {
            const int width = p(176), height = p(122);
            const int left = cx - width / 2, top = cy - height / 2;
            RoundRectRing(f, left, top, width, height, p(16), w + 1);
            Stroke(f, left + p(10), top + p(10), cx, cy + p(14), w + 1);
            Stroke(f, left + width - p(10), top + p(10), cx, cy + p(14), w + 1);
            break;
        }
        case MenuArt::Replay:
            Arc(f, cx, cy + p(4), p(68), p(68), 35, 300, std::max(6, p(18)));
            FillTriangle(f, cx + p(24), cy - p(84), cx + p(74), cy - p(34),
                         cx + p(18), cy - p(40));
            break;
        case MenuArt::Home:
            FillTriangle(f, cx - p(90), cy, cx, cy - p(80), cx + p(90), cy);
            FillRoundRect(f, cx - p(64), cy - 2, 2 * p(64), p(76), p(10));
            FillRoundRect(f, cx - p(20), cy + p(22), 2 * p(20), p(54), p(6), false);
            break;
    }
}

// Storybook playroom vignette rendered inside the Menu stage box (324, 34, 316, 246)
// instead of a giant notched solid-black heart placeholder.
void DrawMenuShowcaseStage(MonoFrame& f, int cx, int cy) {
    // 1. Festive bunting garland curved gently across the top of the stage card.
    const int gx[7] = {cx - 126, cx - 84, cx - 42, cx, cx + 42, cx + 84, cx + 126};
    const int gy[7] = {cy - 98, cy - 86, cy - 78, cy - 75, cy - 78, cy - 86, cy - 98};
    for (int i = 0; i < 6; ++i) {
        Stroke(f, gx[i], gy[i], gx[i + 1], gy[i + 1], 3);
    }
    for (int i = 0; i < 5; ++i) {
        const int x0 = (gx[i] + gx[i + 1]) / 2 + 4;
        const int x1 = (gx[i + 1] + gx[i + 2]) / 2 - 4;
        const int y0 = (gy[i] + gy[i + 1]) / 2 + 1;
        const int y1 = (gy[i + 1] + gy[i + 2]) / 2 + 1;
        const int mx = (x0 + x1) / 2;
        const int my = std::max(y0, y1) + 21;
        if (i % 2 == 0) {
            FillTriangle(f, x0, y0, x1, y1, mx, my, true, 16);
        } else {
            FillTriangle(f, x0, y0, x1, y1, mx, my, false);
            FillTriangle(f, x0, y0, x1, y1, mx, my, true, 5);
            Stroke(f, x0, y0, mx, my, 2);
            Stroke(f, x1, y1, mx, my, 2);
        }
    }

    // 2. Soft halftone rug grounding the open pop-up storybook below.
    Shade(f, cx, cy + 84, 112, 13, 4);
    Shade(f, cx, cy + 84, 72, 7, 7);

    // 3. Open illustrated storybook at bottom-center with clean gutter shading.
    FillRoundRect(f, cx - 96, cy + 36, 192, 46, 10, true);
    FillRoundRect(f, cx - 90, cy + 40, 180, 36, 7, false);
    for (int side : {-1, 1}) {
        const int bx = cx + side * 86;
        Stroke(f, cx, cy + 72, cx + side * 42, cy + 66, 3);
        Stroke(f, cx + side * 42, cy + 66, bx, cy + 70, 3);
        Stroke(f, cx, cy + 40, cx + side * 42, cy + 34, 3);
        Stroke(f, cx + side * 42, cy + 34, bx, cy + 38, 3);
        Stroke(f, bx, cy + 38, bx, cy + 70, 3);
    }
    Stroke(f, cx, cy + 40, cx, cy + 72, 4);
    ShadeRect(f, cx - 10, cy + 42, 8, 26, 5);
    ShadeRect(f, cx + 3, cy + 42, 8, 26, 5);

    // 4. Three airy white-knockout play emblems rising out of the book:
    // (a) Left: beveled star toy block.
    {
        const int bx = cx - 72, by = cy + 2;
        FillRoundRect(f, bx - 26, by - 26, 52, 52, 11, false);
        FillRoundRect(f, bx - 22, by - 22, 44, 44, 9, true);
        FillRoundRect(f, bx - 18, by - 18, 36, 36, 6, false);
        ShadeRect(f, bx - 16, by + 6, 32, 10, 4);
        FilledStar(f, bx, by - 1, 13, true);
    }
    // (b) Center: smooth shiny heart balloon floating on a delicate string.
    {
        const int hx = cx, hy = cy - 18;
        Arc(f, hx - 5, hy + 46, 7, 11, -70, 85, 2);
        Arc(f, hx + 5, hy + 62, 7, 10, 105, 260, 2);
        Heart(f, hx, hy, 31, false);
        ShinyHeart(f, hx, hy, 27);
        FillTriangle(f, hx - 5, hy + 38, hx + 5, hy + 38, hx, hy + 33, true);
    }
    // (c) Right: beamed double eighth-note.
    {
        const int nx = cx + 72, ny = cy + 2;
        FillRoundRect(f, nx - 28, ny - 28, 56, 56, 14, false);
        FillEllipse(f, nx - 13, ny + 15, 11, 8, true);
        FillEllipse(f, nx + 13, ny + 10, 11, 8, true);
        Stroke(f, nx - 4, ny + 13, nx - 4, ny - 18, 4);
        Stroke(f, nx + 22, ny + 8, nx + 22, ny - 23, 4);
        Stroke(f, nx - 4, ny - 18, nx + 22, ny - 23, 7);
        Stroke(f, nx - 4, ny - 9, nx + 22, ny - 14, 3);
    }
    // (d) Twinkling sparkles in the open air.
    Sparkle(f, cx - 108, cy - 34, 10);
    Sparkle(f, cx + 108, cy - 36, 11);
    Sparkle(f, cx + 44, cy - 50, 7);
    Sparkle(f, cx - 46, cy - 48, 6);
}

// Short parent-legible title (2..4 Chinese chars) for level-1 category cards,
// level-2 game entry cards, course result cards, and care menu cards.
const char* MenuEntryCardTitle(uint16_t art) {
    if (art == 0) return nullptr;
    switch (art) {
        // Level-1 play menu categories & course result cards
        case static_cast<uint16_t>(MenuArt::Today): return "今日推荐";
        case static_cast<uint16_t>(MenuArt::Brain): return "动脑筋";
        case static_cast<uint16_t>(MenuArt::Move): return "动一动";
        case static_cast<uint16_t>(MenuArt::Sound): return "听声音";
        case static_cast<uint16_t>(MenuArt::Courses): return "小课堂";
        case static_cast<uint16_t>(CareArt::Sticker): return "贴纸册";
        case static_cast<uint16_t>(MenuArt::Replay): return "再玩一次";
        case static_cast<uint16_t>(MenuArt::Home): return "回主页";
        // Level-2 play menu games & pilot courses
        case static_cast<uint16_t>(GameArt::Star): return "小问答";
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
