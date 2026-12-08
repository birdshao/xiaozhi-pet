// V10 KPG1 course clue (0x3E01..0x3E16) and extended option (0x3E41..0x3E50) icons.
// Included by scene_model.cc inside its anonymous namespace right after english_draw.inc.
// Pure 1-bit storybook silhouettes scaled cleanly to (cx, cy, r) with zero text clutter.

void CourseArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(4, r / 10);
    switch (art) {
        // ---- Animal clues (0x3E01..0x3E07) ----
        case 0x3E01: {  // clue_cat_paw
            FillEllipse(f, cx, cy + p(24), p(44), p(34));
            FillEllipse(f, cx - p(46), cy - p(18), p(16), p(20));
            FillEllipse(f, cx - p(16), cy - p(44), p(16), p(22));
            FillEllipse(f, cx + p(16), cy - p(44), p(16), p(22));
            FillEllipse(f, cx + p(46), cy - p(18), p(16), p(20));
            break;
        }
        case 0x3E02:  // clue_rabbit_carrot
            CareArtIcon(f, static_cast<uint16_t>(CareArt::Carrot), cx, cy, r);
            break;
        case 0x3E03: {  // clue_bird_nest
            FillEllipse(f, cx - p(20), cy - p(16), p(18), p(24));
            FillEllipse(f, cx - p(20), cy - p(16), p(12), p(18), false);
            FillEllipse(f, cx + p(20), cy - p(14), p(18), p(24));
            FillEllipse(f, cx + p(20), cy - p(14), p(12), p(18), false);
            FillEllipse(f, cx, cy + p(26), p(74), p(38));
            FillRect(f, cx - p(78), cy - p(16), p(156), p(42), false);
            Stroke(f, cx - p(72), cy + p(22), cx + p(72), cy + p(22), w);
            Arc(f, cx, cy + p(24), p(72), p(38), 10, 170, w);
            Stroke(f, cx - p(54), cy + p(38), cx + p(54), cy + p(28), std::max(3, w - 1), false);
            Stroke(f, cx - p(46), cy + p(48), cx + p(44), cy + p(40), std::max(3, w - 1), false);
            break;
        }
        case 0x3E04: {  // clue_bee_flower
            for (int k = 0; k < 6; ++k) {
                const double a = k * 60.0 * kPi / 180.0;
                const int px = cx + static_cast<int>(std::lround(p(44) * std::cos(a)));
                const int py = cy - p(12) + static_cast<int>(std::lround(p(44) * std::sin(a)));
                Blob(f, px, py, p(24), p(24), w);
            }
            Disk(f, cx, cy - p(12), p(24));
            Disk(f, cx, cy - p(12), p(11), false);
            Stroke(f, cx, cy + p(34), cx, cy + p(84), w + 1);
            FillEllipse(f, cx + p(24), cy + p(62), p(20), p(10));
            break;
        }
        case 0x3E05: {  // clue_frog_lily (notched lily pad + 3-petal lotus bud + water ripples)
            FillEllipse(f, cx, cy + p(24), p(76), p(38));
            FillEllipse(f, cx, cy + p(24), p(66), p(30), false);
            Shade(f, cx - p(8), cy + p(26), p(56), p(22), 4);
            // Narrow right-side V-notch so it clearly reads as a lily pad, not Pac-Man.
            FillTriangle(f, cx + p(8), cy + p(24), cx + p(82), cy + p(12), cx + p(82), cy + p(34), false);
            Stroke(f, cx + p(10), cy + p(24), cx + p(74), cy + p(14), std::max(3, w - 1));
            Stroke(f, cx + p(10), cy + p(24), cx + p(74), cy + p(32), std::max(3, w - 1));
            // Cute 3-petal lotus flower sitting above the pad.
            Blob(f, cx - p(18), cy - p(24), p(18), p(28), w);
            Blob(f, cx + p(18), cy - p(24), p(18), p(28), w);
            Blob(f, cx, cy - p(34), p(20), p(34), w);
            // Twin water ripples underneath.
            Arc(f, cx - p(28), cy + p(74), p(28), p(10), 190, 350, std::max(3, w - 1));
            Arc(f, cx + p(28), cy + p(74), p(28), p(10), 190, 350, std::max(3, w - 1));
            break;
        }
        case 0x3E06: {  // clue_dog_bone
            Stroke(f, cx - p(46), cy, cx + p(46), cy, std::max(10, p(28)));
            for (int sx : {-1, 1}) {
                Disk(f, cx + sx * p(52), cy - p(16), p(20));
                Disk(f, cx + sx * p(52), cy + p(16), p(20));
            }
            Stroke(f, cx - p(34), cy, cx + p(34), cy, std::max(4, p(10)), false);
            break;
        }
        case 0x3E07: {  // clue_fish_bubbles
            Ring(f, cx - p(28), cy - p(36), p(26), p(26), w);
            Disk(f, cx - p(36), cy - p(44), std::max(3, p(5)));
            Ring(f, cx + p(30), cy - p(14), p(20), p(20), w);
            Ring(f, cx - p(8), cy + p(20), p(14), p(14), std::max(3, w - 1));
            for (int k = -1; k <= 1; ++k) {
                Arc(f, cx + k * p(46), cy + p(64), p(24), p(14), 190, 350, w);
            }
            break;
        }
        // ---- Daily habit clues (0x3E08..0x3E0F) ----
        case 0x3E08: {  // clue_dirty_hands (5-finger open hand with angled thumb + dirt specks)
            // Angled thumb sticking out to the left from the lower palm.
            Stroke(f, cx - p(28), cy + p(36), cx - p(66), cy + p(8), std::max(10, p(22)));
            Stroke(f, cx - p(28), cy + p(36), cx - p(62), cy + p(10), std::max(4, p(10)), false);
            for (int i = 0; i < 4; ++i) {
                const int fx = cx - p(22) + i * p(19);
                const int fh = (i == 1 || i == 2) ? p(54) : p(44);
                RoundRectRing(f, fx - p(8), cy + p(10) - fh, p(16), fh, p(7), std::max(3, w - 1));
            }
            FillRoundRect(f, cx - p(34), cy + p(4), p(76), p(62), p(24));
            FillRoundRect(f, cx - p(28), cy + p(10), p(64), p(50), p(18), false);
            // Dithered mud smudges on palm + tiny floating dirt specks.
            Shade(f, cx - p(6), cy + p(34), p(16), p(14), 2);
            Shade(f, cx + p(18), cy + p(24), p(14), p(12), 2);
            Disk(f, cx - p(46), cy - p(24), std::max(3, p(6)));
            Disk(f, cx + p(54), cy - p(18), std::max(3, p(5)));
            Disk(f, cx + p(58), cy + p(14), std::max(3, p(4)));
            break;
        }
        case 0x3E09: {  // clue_sweet_bedtime
            Moon(f, cx + p(38), cy - p(34), p(26), true);
            Blob(f, cx - p(18), cy + p(22), p(34), p(24), w);
            FillTriangle(f, cx - p(50), cy + p(22), cx - p(76), cy + p(2), cx - p(76), cy + p(42));
            FillTriangle(f, cx + p(14), cy + p(22), cx + p(40), cy + p(2), cx + p(40), cy + p(42));
            Stroke(f, cx - p(30), cy + p(10), cx - p(10), cy + p(34), w);
            Stroke(f, cx - p(12), cy + p(8), cx + p(4), cy + p(32), w);
            break;
        }
        case 0x3E0A: {  // clue_messy_toys
            RoundRectRing(f, cx - p(72), cy - p(10), p(52), p(52), p(8), w);
            Stroke(f, cx - p(56), cy + p(6), cx - p(36), cy + p(26), w);
            GameBall(f, cx + p(36), cy + p(28), p(34));
            FillTriangle(f, cx + p(6), cy - p(66), cx - p(24), cy - p(16), cx + p(36), cy - p(16));
            break;
        }
        case 0x3E0B: {  // clue_sneeze_nose
            Blob(f, cx - p(22), cy - p(4), p(48), p(48), w);
            Disk(f, cx - p(36), cy - p(16), p(7));
            Disk(f, cx - p(8), cy - p(16), p(7));
            Disk(f, cx - p(22), cy + p(4), p(9));
            for (int k = 0; k < 3; ++k) {
                Stroke(f, cx + p(28), cy + p(6), cx + p(74), cy - p(16) + k * p(22), std::max(3, w - 1));
            }
            Sparkle(f, cx + p(64), cy + p(46), p(14));
            break;
        }
        case 0x3E0C: {  // clue_hot_sun
            Disk(f, cx, cy, p(36));
            Disk(f, cx, cy, p(26), false);
            for (int a = 0; a < 360; a += 45) {
                const double rad = a * kPi / 180.0;
                Stroke(f, cx + static_cast<int>(std::lround(p(46) * std::cos(rad))),
                       cy + static_cast<int>(std::lround(p(46) * std::sin(rad))),
                       cx + static_cast<int>(std::lround(p(74) * std::cos(rad))),
                       cy + static_cast<int>(std::lround(p(74) * std::sin(rad))), w);
            }
            break;
        }
        case 0x3E0D: {  // clue_morning_sun
            Arc(f, cx, cy + p(30), p(44), p(44), 180, 360, w + 1);
            Stroke(f, cx - p(80), cy + p(34), cx + p(80), cy + p(34), w + 1);
            for (int a = 200; a <= 340; a += 35) {
                const double rad = a * kPi / 180.0;
                Stroke(f, cx + static_cast<int>(std::lround(p(54) * std::cos(rad))),
                       cy + p(30) + static_cast<int>(std::lround(p(54) * std::sin(rad))),
                       cx + static_cast<int>(std::lround(p(76) * std::cos(rad))),
                       cy + p(30) + static_cast<int>(std::lround(p(76) * std::sin(rad))), w);
            }
            break;
        }
        case 0x3E0E: {  // clue_sweaty_cup
            RoundRectRing(f, cx - p(44), cy - p(16), p(74), p(76), p(12), w);
            Arc(f, cx + p(30), cy + p(20), p(24), p(22), -90, 90, w);
            FillTriangle(f, cx - p(8), cy - p(74), cx - p(24), cy - p(42), cx + p(8), cy - p(42));
            Disk(f, cx - p(8), cy - p(40), p(16));
            break;
        }
        case 0x3E0F: {  // clue_sleepy_moon
            Moon(f, cx - p(18), cy + p(6), p(48), true);
            Sparkle(f, cx + p(46), cy - p(42), p(16));
            Sparkle(f, cx + p(54), cy + p(10), p(11));
            break;
        }
        // ---- Shape & size clues (0x3E10..0x3E16) ----
        case 0x3E10: {  // clue_shape_wheel
            Ring(f, cx, cy, p(74), p(74), w + 2);
            Ring(f, cx, cy, p(22), p(22), w);
            for (int a = 0; a < 180; a += 45) {
                const double rad = a * kPi / 180.0;
                const int dx = static_cast<int>(std::lround(p(70) * std::cos(rad)));
                const int dy = static_cast<int>(std::lround(p(70) * std::sin(rad)));
                Stroke(f, cx - dx, cy - dy, cx + dx, cy + dy, std::max(3, w - 1));
            }
            break;
        }
        case 0x3E11: {  // clue_shape_window
            RoundRectRing(f, cx - p(68), cy - p(68), p(136), p(136), p(10), w + 1);
            Stroke(f, cx, cy - p(64), cx, cy + p(64), w);
            Stroke(f, cx - p(64), cy, cx + p(64), cy, w);
            break;
        }
        case 0x3E12: {  // clue_shape_tent
            FillTriangle(f, cx, cy - p(74), cx - p(80), cy + p(64), cx + p(80), cy + p(64));
            FillTriangle(f, cx, cy + p(4), cx - p(28), cy + p(64), cx + p(28), cy + p(64), false);
            Stroke(f, cx - p(84), cy + p(66), cx + p(84), cy + p(66), w);
            break;
        }
        case 0x3E13: {  // clue_shape_night_star
            Moon(f, cx - p(46), cy - p(40), p(22), true);
            FilledStar(f, cx + p(14), cy + p(12), p(56), true);
            Sparkle(f, cx + p(56), cy - p(48), p(14));
            break;
        }
        case 0x3E14: {  // clue_shape_gift_heart
            RoundRectRing(f, cx - p(64), cy - p(28), p(128), p(96), p(12), w + 1);
            Stroke(f, cx, cy - p(24), cx, cy + p(64), w);
            Stroke(f, cx - p(60), cy + p(18), cx + p(60), cy + p(18), w);
            ShinyHeart(f, cx, cy - p(54), p(30));
            break;
        }
        case 0x3E15: {  // clue_size_big
            Ring(f, cx, cy, p(68), p(68), w + 2);
            Stroke(f, cx - p(34), cy, cx + p(34), cy, w);
            FillTriangle(f, cx - p(48), cy, cx - p(26), cy - p(16), cx - p(26), cy + p(16));
            FillTriangle(f, cx + p(48), cy, cx + p(26), cy - p(16), cx + p(26), cy + p(16));
            break;
        }
        case 0x3E16: {  // clue_size_small
            Disk(f, cx, cy, p(24));
            Stroke(f, cx - p(74), cy, cx - p(42), cy, w);
            FillTriangle(f, cx - p(32), cy, cx - p(50), cy - p(14), cx - p(50), cy + p(14));
            Stroke(f, cx + p(74), cy, cx + p(42), cy, w);
            FillTriangle(f, cx + p(32), cy, cx + p(50), cy - p(14), cx + p(50), cy + p(14));
            break;
        }
        // ---- Extended animals (0x3E41..0x3E43) ----
        case 0x3E41: {  // rabbit
            for (int sx : {-1, 1}) {
                Blob(f, cx + sx * p(26), cy - p(46), p(17), p(44), w);
                FillEllipse(f, cx + sx * p(26), cy - p(46), p(7), p(24));
            }
            Blob(f, cx, cy + p(24), p(56), p(48), w);
            Disk(f, cx - p(20), cy + p(14), p(8));
            Disk(f, cx + p(20), cy + p(14), p(8));
            FillEllipse(f, cx, cy + p(30), p(10), p(7));
            Stroke(f, cx, cy + p(36), cx - p(10), cy + p(46), std::max(3, w - 1));
            Stroke(f, cx, cy + p(36), cx + p(10), cy + p(46), std::max(3, w - 1));
            break;
        }
        case 0x3E42: {  // frog
            for (int sx : {-1, 1}) {
                Blob(f, cx + sx * p(38), cy - p(40), p(24), p(24), w);
                Disk(f, cx + sx * p(38), cy - p(40), p(10));
            }
            Blob(f, cx, cy + p(18), p(72), p(50), w);
            Arc(f, cx, cy + p(22), p(44), p(22), 15, 165, w);
            break;
        }
        case 0x3E43: {  // bee
            Blob(f, cx - p(18), cy - p(42), p(22), p(26), w);
            Blob(f, cx + p(18), cy - p(42), p(22), p(26), w);
            Blob(f, cx, cy + p(10), p(62), p(42), w);
            FillRect(f, cx - p(24), cy - p(26), p(16), p(72));
            FillRect(f, cx + p(10), cy - p(26), p(16), p(72));
            Disk(f, cx - p(40), cy + p(2), p(7));
            FillTriangle(f, cx + p(60), cy + p(10), cx + p(82), cy + p(2), cx + p(82), cy + p(18));
            break;
        }
        // ---- Habit option icons (0x3E44..0x3E50) ----
        case 0x3E44: {  // habit_wash_soap
            RoundRectRing(f, cx - p(60), cy + p(4), p(120), p(62), p(24), w + 1);
            RoundRectRing(f, cx - p(40), cy + p(18), p(80), p(34), p(14), std::max(3, w - 1));
            Ring(f, cx - p(34), cy - p(34), p(18), p(18), w);
            Ring(f, cx + p(12), cy - p(44), p(24), p(24), w);
            Ring(f, cx + p(48), cy - p(22), p(14), p(14), std::max(3, w - 1));
            break;
        }
        case 0x3E45: {  // habit_toothbrush
            Stroke(f, cx - p(70), cy + p(54), cx + p(58), cy - p(42), std::max(7, p(16)));
            FillRoundRect(f, cx + p(18), cy - p(66), p(50), p(26), p(6));
            for (int i = 0; i < 4; ++i) {
                Stroke(f, cx + p(24) + i * p(12), cy - p(66),
                       cx + p(24) + i * p(12), cy - p(44), std::max(2, w / 2), false);
            }
            Sparkle(f, cx - p(36), cy - p(36), p(16));
            break;
        }
        case 0x3E46: {  // habit_toy_box
            RoundRectRing(f, cx - p(68), cy - p(12), p(136), p(82), p(12), w + 1);
            FillRoundRect(f, cx - p(76), cy - p(36), p(152), p(26), p(8));
            FilledStar(f, cx, cy + p(28), p(26), true);
            break;
        }
        case 0x3E47: {  // habit_tissue
            RoundRectRing(f, cx - p(68), cy + p(4), p(136), p(66), p(12), w + 1);
            FillEllipse(f, cx, cy + p(4), p(28), p(9));
            FillTriangle(f, cx - p(22), cy + p(2), cx - p(42), cy - p(54), cx + p(4), cy - p(36));
            FillTriangle(f, cx + p(22), cy + p(2), cx + p(42), cy - p(62), cx - p(6), cy - p(36));
            break;
        }
        case 0x3E48: {  // habit_sun_hat (clean occluded crown dome in front of wide brim)
            // 1. Full outer brim ring (back edge will be cleanly occluded by the crown).
            FillEllipse(f, cx, cy + p(24), p(84), p(26));
            FillEllipse(f, cx, cy + p(24), p(74), p(17), false);
            // 2. Occlude crown interior with white before stroking dome so back brim never cuts across.
            FillEllipse(f, cx, cy + p(6), p(50), p(48), false);
            Arc(f, cx, cy + p(10), p(48), p(48), 180, 360, w + 1);
            // 3. Solid ribbon band along the base of the crown + crisp front brim smile arc.
            FillRoundRect(f, cx - p(48), cy + p(6), p(96), p(14), p(5));
            Arc(f, cx, cy + p(24), p(78), p(21), 15, 165, w + 1);
            break;
        }
        case 0x3E49: {  // habit_warm_water
            RoundRectRing(f, cx - p(48), cy - p(6), p(80), p(74), p(14), w + 1);
            Arc(f, cx + p(32), cy + p(30), p(24), p(24), -90, 90, w + 1);
            for (int k : {-1, 0, 1}) {
                Arc(f, cx - p(8) + k * p(22), cy - p(42), p(10), p(22), 110, 260, std::max(3, w - 1));
            }
            break;
        }
        case 0x3E4A:  // habit_sleep_bed
            EnglishArtIcon(f, static_cast<uint16_t>(EnglishArt::Bed), cx, cy, r);
            break;
        case 0x3E4B: {  // habit_share_hands
            ShinyHeart(f, cx, cy - p(30), p(38));
            Arc(f, cx - p(34), cy + p(38), p(42), p(26), 10, 170, w + 1);
            Arc(f, cx + p(34), cy + p(38), p(42), p(26), 10, 170, w + 1);
            break;
        }
        case 0x3E4C: {  // habit_mud_apple
            Blob(f, cx, cy + p(12), p(56), p(52), w + 1);
            Stroke(f, cx, cy - p(38), cx + p(10), cy - p(66), w);
            FillEllipse(f, cx + p(22), cy - p(54), p(18), p(10));
            Shade(f, cx - p(18), cy + p(14), p(18), p(16), 2);
            Shade(f, cx + p(20), cy + p(26), p(16), p(14), 2);
            break;
        }
        case 0x3E4D: {  // habit_candy_jar
            FillRoundRect(f, cx - p(38), cy - p(68), p(76), p(20), p(6));
            RoundRectRing(f, cx - p(54), cy - p(44), p(108), p(114), p(22), w + 1);
            Disk(f, cx - p(20), cy + p(34), p(16));
            Disk(f, cx + p(18), cy + p(36), p(16));
            Disk(f, cx, cy + p(4), p(16));
            Disk(f, cx - p(22), cy - p(16), p(14));
            Disk(f, cx + p(20), cy - p(14), p(14));
            break;
        }
        case 0x3E4E: {  // habit_kick_ball
            GameBall(f, cx + p(16), cy, p(58));
            for (int k : {-1, 0, 1}) {
                Stroke(f, cx - p(80), cy + k * p(26), cx - p(48), cy + k * p(26), w);
            }
            break;
        }
        case 0x3E4F: {  // habit_ice_cone
            FillTriangle(f, cx - p(42), cy - p(2), cx + p(42), cy - p(2), cx, cy + p(78));
            Stroke(f, cx - p(24), cy + p(18), cx + p(18), cy + p(38), std::max(2, w / 2), false);
            Stroke(f, cx + p(24), cy + p(18), cx - p(18), cy + p(38), std::max(2, w / 2), false);
            Blob(f, cx, cy - p(30), p(44), p(38), w + 1);
            Disk(f, cx, cy - p(66), p(11));
            break;
        }
        case 0x3E50:  // habit_loud_drum
            DrumArtIcon(f, cx, cy, r);
            break;
        default:
            FilledStar(f, cx, cy, p(54), true);
            break;
    }
}
