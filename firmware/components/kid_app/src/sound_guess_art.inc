// V9-3C SoundGuess oversized vision-friendly picture cards (PlayArt 514..544).
// Included by scene_model.cc inside its anonymous namespace; fills ~86-92% of
// the (cx, cy, r) card square with bold strokes (w >= 4..6 px) for 3-6 yo eyes.

bool SoundGuessArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    if (art < 514 || art > 544) return false;
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(4, r / 9);
    switch (static_cast<PlayArt>(art)) {
        // ---- Animals (514..519) ----
        case PlayArt::Cow:  // horns, ears, wide snout, spots
            for (int side : {-1, 1}) {
                Arc(f, cx + side * p(48), cy - p(60), p(22), p(24), side < 0 ? 180 : 270,
                    side < 0 ? 270 : 360, w + 1);
                FillEllipse(f, cx + side * p(72), cy - p(30), p(20), p(12));
            }
            Blob(f, cx, cy - p(6), p(64), p(56), w);
            Disk(f, cx - p(30), cy - p(30), p(17));  // cow patch
            for (int side : {-1, 1}) Disk(f, cx + side * p(24), cy - p(14), p(9));
            FillRoundRect(f, cx - p(56), cy + p(16), 2 * p(56), p(48), p(20));
            FillRoundRect(f, cx - p(48), cy + p(24), 2 * p(48), p(32), p(14), false);
            for (int side : {-1, 1}) Disk(f, cx + side * p(20), cy + p(40), p(8));
            break;
        case PlayArt::Pig:  // pointed ears, big round head, oval two-hole snout
            for (int side : {-1, 1})
                FillTriangle(f, cx + side * p(30), cy - p(54), cx + side * p(74), cy - p(82),
                             cx + side * p(68), cy - p(32));
            Blob(f, cx, cy + p(8), p(76), p(68), w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(28), cy - p(14), p(9));
            Ring(f, cx, cy + p(24), p(34), p(24), w + 1);
            for (int side : {-1, 1}) Disk(f, cx + side * p(12), cy + p(24), p(8));
            break;
        case PlayArt::Rooster:  // three-lobed comb, beak, wattle, tail plumes
            for (int k = -1; k <= 1; ++k) Disk(f, cx + k * p(19), cy - p(68) + (k ? p(6) : 0), p(17));
            Blob(f, cx - p(4), cy + p(12), p(62), p(60), w);
            Disk(f, cx + p(18), cy - p(8), p(9));
            FillTriangle(f, cx + p(52), cy - p(8), cx + p(90), cy + p(8), cx + p(52), cy + p(22));
            FillEllipse(f, cx + p(50), cy + p(36), p(12), p(19));
            Arc(f, cx - p(62), cy + p(12), p(30), p(46), 110, 260, w + 1);
            break;
        case PlayArt::Sheep:  // fluffy wool cloud around face + drooping ears
            for (int deg = 0; deg < 360; deg += 45) {
                const double a = deg * kPi / 180.0;
                Disk(f, cx + static_cast<int>(std::lround(p(54) * std::cos(a))),
                     cy + static_cast<int>(std::lround(p(50) * std::sin(a))), p(30));
            }
            FillEllipse(f, cx, cy + p(8), p(50), p(46), false);
            Ring(f, cx, cy + p(8), p(50), p(46), w);
            for (int side : {-1, 1}) {
                FillEllipse(f, cx + side * p(68), cy + p(4), p(20), p(11));
                Disk(f, cx + side * p(20), cy, p(8));
            }
            Stroke(f, cx, cy + p(18), cx, cy + p(34), w);
            break;
        case PlayArt::Frog:  // two huge top eyes, wide smiling head
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(42), cy - p(48), p(28));
                Disk(f, cx + side * p(42), cy - p(48), p(17), false);
                Disk(f, cx + side * p(42), cy - p(48), p(9));
            }
            Blob(f, cx, cy + p(14), p(80), p(54), w);
            Arc(f, cx, cy + p(10), p(52), p(30), 15, 165, w + 1);
            for (int side : {-1, 1}) Disk(f, cx + side * p(12), cy - p(2), p(5));
            break;
        case PlayArt::Horse:  // upright ears, bold mane stripes, long muzzle
            FillTriangle(f, cx - p(20), cy - p(54), cx - p(4), cy - p(88), cx + p(10), cy - p(54));
            FillTriangle(f, cx + p(8), cy - p(54), cx + p(26), cy - p(86), cx + p(36), cy - p(48));
            Blob(f, cx - p(8), cy - p(12), p(46), p(50), w);
            Blob(f, cx + p(32), cy + p(26), p(42), p(32), w);
            for (int k = 0; k < 4; ++k)
                Stroke(f, cx - p(50), cy - p(40) + k * p(20), cx - p(74), cy - p(28) + k * p(20), w + 1);
            Disk(f, cx + p(6), cy - p(20), p(9));
            Disk(f, cx + p(54), cy + p(24), p(8));
            break;

        // ---- Vehicles (520..527) ----
        case PlayArt::VehCar:
            FillRoundRect(f, cx - p(88), cy + p(4), p(176), p(48), p(16));
            FillRoundRect(f, cx - p(54), cy - p(40), p(108), p(50), p(16));
            FillRoundRect(f, cx - p(42), cy - p(28), p(36), p(26), p(5), false);
            FillRoundRect(f, cx + p(6), cy - p(28), p(36), p(26), p(5), false);
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(52), cy + p(54), p(24), false);
                Disk(f, cx + side * p(52), cy + p(54), p(21));
                Disk(f, cx + side * p(52), cy + p(54), p(8), false);
            }
            break;
        case PlayArt::Train:  // locomotive with smokestack, cab, puff and three wheels
            FillRoundRect(f, cx - p(78), cy - p(14), p(102), p(58), p(8));
            FillRoundRect(f, cx + p(18), cy - p(50), p(64), p(94), p(8));
            FillRoundRect(f, cx + p(32), cy - p(36), p(36), p(30), p(5), false);
            FillRect(f, cx - p(60), cy - p(48), p(26), p(36));
            FillRoundRect(f, cx - p(66), cy - p(58), p(38), p(12), p(4));
            Ring(f, cx - p(40), cy - p(74), p(14), p(11), std::max(3, w - 1));
            Ring(f, cx - p(12), cy - p(80), p(11), p(9), std::max(3, w - 1));
            FillTriangle(f, cx - p(78), cy + p(44), cx - p(92), cy + p(44), cx - p(78), cy + p(16));
            for (int k = -1; k <= 1; ++k) {
                Disk(f, cx + k * p(50), cy + p(54), p(19));
                Disk(f, cx + k * p(50), cy + p(54), p(7), false);
            }
            break;
        case PlayArt::VehBus:  // boxy city bus with three big windows
            FillRoundRect(f, cx - p(88), cy - p(44), p(176), p(92), p(16));
            for (int k = -1; k <= 1; ++k)
                FillRoundRect(f, cx + k * p(52) - p(20), cy - p(28), p(40), p(32), p(6), false);
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(52), cy + p(54), p(21));
                Disk(f, cx + side * p(52), cy + p(54), p(8), false);
            }
            break;
        case PlayArt::Ambulance:  // van + roof siren + bold medical cross
            RoundRectRing(f, cx - p(86), cy - p(36), p(172), p(84), p(14), w + 1);
            FillRoundRect(f, cx - p(14), cy - p(58), p(28), p(22), p(6));
            Stroke(f, cx - p(32), cy + p(6), cx + p(8), cy + p(6), std::max(6, p(16)));
            Stroke(f, cx - p(12), cy - p(14), cx - p(12), cy + p(26), std::max(6, p(16)));
            Stroke(f, cx + p(34), cy - p(34), cx + p(34), cy + p(46), w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(50), cy + p(56), p(20));
            break;
        case PlayArt::VehPlane:  // wide fuselage, swept wings and tail fin
            FillEllipse(f, cx, cy, p(88), p(24));
            FillTriangle(f, cx - p(12), cy - p(18), cx + p(28), cy - p(18), cx - p(24), cy - p(84));
            FillTriangle(f, cx - p(12), cy + p(18), cx + p(28), cy + p(18), cx - p(24), cy + p(84));
            FillTriangle(f, cx - p(62), cy - p(12), cx - p(86), cy - p(54), cx - p(42), cy - p(12));
            for (int k = -1; k <= 2; ++k) Disk(f, cx + k * p(20), cy, std::max(3, p(6)), false);
            break;
        case PlayArt::VehBoat:  // hull, cabin, funnel and bold waves
            FillTriangle(f, cx - p(88), cy + p(14), cx + p(88), cy + p(14), cx + p(58), cy + p(58));
            FillTriangle(f, cx - p(88), cy + p(14), cx - p(58), cy + p(58), cx + p(58), cy + p(58));
            RoundRectRing(f, cx - p(48), cy - p(28), p(96), p(44), p(8), w);
            FillRoundRect(f, cx - p(14), cy - p(62), p(28), p(34), p(4));
            for (int k = -2; k <= 2; ++k)
                Arc(f, cx + k * p(34), cy + p(74), p(18), p(9), 0, 180, w);
            break;
        case PlayArt::Bike:  // two big wheels, bold frame triangle and handlebar bell
            for (int side : {-1, 1}) {
                Ring(f, cx + side * p(54), cy + p(30), p(34), p(34), w + 1);
                Disk(f, cx + side * p(54), cy + p(30), p(8));
            }
            Stroke(f, cx - p(54), cy + p(30), cx - p(10), cy - p(20), w + 1);
            Stroke(f, cx - p(10), cy - p(20), cx + p(44), cy - p(20), w + 1);
            Stroke(f, cx - p(54), cy + p(30), cx + p(10), cy + p(30), w + 1);
            Stroke(f, cx + p(10), cy + p(30), cx + p(44), cy - p(20), w + 1);
            Stroke(f, cx + p(54), cy + p(30), cx + p(38), cy - p(46), w + 1);
            Stroke(f, cx + p(24), cy - p(46), cx + p(58), cy - p(46), w + 1);
            Disk(f, cx + p(52), cy - p(60), p(12));  // bike bell + ring arc
            Arc(f, cx + p(52), cy - p(60), p(24), p(24), -80, 20, w);
            break;
        case PlayArt::FireTruck:  // truck with roof ladder and beacon
            FillRoundRect(f, cx - p(88), cy - p(14), p(176), p(62), p(12));
            FillRoundRect(f, cx + p(30), cy - p(42), p(58), p(50), p(10));
            FillRoundRect(f, cx + p(42), cy - p(30), p(34), p(22), p(4), false);
            Stroke(f, cx - p(82), cy - p(42), cx + p(20), cy - p(42), w);
            Stroke(f, cx - p(82), cy - p(24), cx + p(20), cy - p(24), w);
            for (int k = 0; k < 5; ++k)
                Stroke(f, cx - p(72) + k * p(22), cy - p(42), cx - p(72) + k * p(22), cy - p(24), w);
            Disk(f, cx + p(54), cy - p(54), p(10));
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(52), cy + p(54), p(21));
                Disk(f, cx + side * p(52), cy + p(54), p(8), false);
            }
            break;

        // ---- Musical Instruments (528..537) ----
        case PlayArt::InstDrum: {
            // Oversized marching snare drum + crossed mallets filling 88% of card!
            Stroke(f, cx - p(74), cy - p(84), cx - p(10), cy - p(24), w + 1);
            Disk(f, cx - p(8), cy - p(22), std::max(5, p(12)));
            Stroke(f, cx + p(74), cy - p(84), cx + p(10), cy - p(24), w + 1);
            Disk(f, cx + p(8), cy - p(22), std::max(5, p(12)));
            FillRoundRect(f, cx - p(78), cy - p(8), 2 * p(78), p(90), p(14));
            FillRect(f, cx - p(66), cy + p(8), 2 * p(66), p(60), false);
            FillEllipse(f, cx, cy - p(8), p(78), p(22), false);
            Ring(f, cx, cy - p(8), p(78), p(22), w + 1);
            for (int k = -2; k <= 1; ++k) {
                const int x0 = cx + k * p(30), x1 = cx + (k + 1) * p(30);
                Stroke(f, x0, cy + p(12), (x0 + x1) / 2, cy + p(64), std::max(3, w));
                Stroke(f, (x0 + x1) / 2, cy + p(64), x1, cy + p(12), std::max(3, w));
            }
            break;
        }
        case PlayArt::InstPiano:  // wide keyboard with white keys and bold black keys
            RoundRectRing(f, cx - p(86), cy - p(58), p(172), p(116), p(12), w + 1);
            for (int i = 1; i < 6; ++i) {
                const int kx = cx - p(86) + i * p(29);
                Stroke(f, kx, cy - p(54), kx, cy + p(54), std::max(3, w - 1));
            }
            for (int i : {1, 2, 4, 5}) {
                const int bx = cx - p(86) + i * p(29) - p(9);
                FillRoundRect(f, bx, cy - p(56), p(18), p(64), p(3));
            }
            break;
        case PlayArt::InstViolin:  // large figure-8 body, scroll and bold diagonal bow
            FillEllipse(f, cx - p(10), cy - p(6), p(42), p(32));
            FillEllipse(f, cx - p(10), cy + p(40), p(56), p(40));
            FillRoundRect(f, cx - p(18), cy - p(80), p(16), p(64), p(4));
            Disk(f, cx - p(10), cy - p(82), p(12));
            Stroke(f, cx - p(10), cy - p(72), cx - p(10), cy + p(64), std::max(3, w / 2), false);
            Stroke(f, cx - p(78), cy + p(54), cx + p(82), cy - p(50), w + 2);  // bold bow
            break;
        case PlayArt::InstGuitar:  // large acoustic body with sound hole + fretted neck
            FillEllipse(f, cx - p(16), cy + p(30), p(58), p(48));
            FillEllipse(f, cx - p(16), cy - p(8), p(44), p(34));
            Disk(f, cx - p(16), cy + p(16), p(18), false);
            Ring(f, cx - p(16), cy + p(16), p(18), p(18), std::max(3, w));
            Stroke(f, cx - p(16), cy - p(34), cx + p(62), cy - p(80), std::max(6, p(18)));
            Disk(f, cx + p(66), cy - p(82), p(14));
            break;
        case PlayArt::InstTrumpet: {
            // Bold brass trumpet spanning [-p(88)..+p(88)]!
            FillRoundRect(f, cx - p(88), cy - p(10), p(22), p(20), p(5));
            Stroke(f, cx - p(68), cy, cx + p(24), cy, std::max(6, p(16)));
            RoundRectRing(f, cx - p(46), cy + p(4), p(62), p(34), p(12), w + 1);
            for (int k = -1; k <= 1; ++k) {
                const int vx = cx - p(16) + k * p(18);
                Stroke(f, vx, cy - p(34), vx, cy, w);
                Disk(f, vx, cy - p(36), std::max(4, p(9)));
            }
            FillTriangle(f, cx + p(12), cy - p(10), cx + p(66), cy - p(54), cx + p(66), cy + p(54));
            for (int k = 1; k <= 2; ++k)
                Arc(f, cx + p(62), cy, p(16) * k, p(24) * k, -42, 42, w);
            break;
        }
        case PlayArt::InstBell: {
            // Oversized resonant handbell filling 88% of card!
            Ring(f, cx, cy - p(74), p(16), p(16), w);
            Disk(f, cx, cy - p(16), p(56));
            FillTriangle(f, cx - p(56), cy - p(12), cx - p(80), cy + p(48), cx + p(80), cy + p(48));
            FillTriangle(f, cx - p(56), cy - p(12), cx + p(56), cy - p(12), cx + p(80), cy + p(48));
            FillRoundRect(f, cx - p(86), cy + p(38), 2 * p(86), p(22), p(10));
            Stroke(f, cx - p(50), cy + p(26), cx + p(50), cy + p(26), std::max(3, w), false);
            Disk(f, cx, cy + p(68), p(18));
            Arc(f, cx, cy - p(6), p(86), p(68), -35, 25, w + 1);
            Arc(f, cx, cy - p(6), p(86), p(68), 155, 215, w + 1);
            break;
        }
        case PlayArt::InstFlute:  // bold diagonal concert flute with finger holes + big note
            Stroke(f, cx - p(80), cy + p(60), cx + p(74), cy - p(52), std::max(8, p(22)));
            Stroke(f, cx - p(74), cy + p(56), cx + p(68), cy - p(48), std::max(3, p(8)), false);
            for (int k = -1; k <= 2; ++k)
                Disk(f, cx + k * p(24), cy - k * p(18), std::max(4, p(7)));
            NoteIcon(f, cx - p(38), cy - p(44), p(38));
            break;
        case PlayArt::InstXylophone: {
            // Oversized five-bar xylophone + bold mallet filling 90% of card!
            Stroke(f, cx - p(88), cy - p(22), cx + p(88), cy - p(8), w + 1);
            Stroke(f, cx - p(88), cy + p(54), cx + p(88), cy + p(40), w + 1);
            for (int i = 0; i < 5; ++i) {
                const int bx = cx - p(70) + i * p(35);
                const int bh = p(104) - i * p(11);
                const int by = cy + p(16) - bh / 2;
                FillRoundRect(f, bx - p(13), by, p(26), bh, p(6));
                Disk(f, bx, by + p(14), std::max(3, p(5)), false);
                Disk(f, bx, by + bh - p(14), std::max(3, p(5)), false);
            }
            Stroke(f, cx - p(46), cy - p(84), cx + p(20), cy - p(50), w + 1);
            Disk(f, cx + p(28), cy - p(48), std::max(6, p(14)));
            break;
        }
        case PlayArt::InstTriangle:  // large metallic triangle + striker wand + sparkle
            Stroke(f, cx, cy - p(74), cx - p(78), cy + p(56), w + 3);
            Stroke(f, cx, cy - p(74), cx + p(78), cy + p(56), w + 3);
            Stroke(f, cx - p(78), cy + p(56), cx + p(48), cy + p(56), w + 3);
            Ring(f, cx, cy - p(82), p(12), p(12), std::max(3, w));
            Stroke(f, cx + p(34), cy - p(12), cx + p(86), cy + p(20), w + 1);
            Disk(f, cx + p(32), cy - p(14), std::max(4, p(9)));
            Sparkle(f, cx + p(74), cy - p(48), p(19));
            break;
        case PlayArt::InstWindChime:  // wide top bar + four bold hanging chime tubes
            FillRoundRect(f, cx - p(78), cy - p(58), p(156), p(18), p(8));
            Arc(f, cx, cy - p(58), p(50), p(28), 180, 360, w);
            for (int i = 0; i < 4; ++i) {
                const int tx = cx - p(54) + i * p(36);
                const int th = p(74) + ((i & 1) ? p(28) : p(8));
                Stroke(f, tx, cy - p(40), tx, cy - p(22), std::max(3, w - 1));
                FillRoundRect(f, tx - p(9), cy - p(22), p(18), th, p(6));
            }
            break;

        // ---- Home / Everyday Sounds (538..544) ----
        case PlayArt::Doorbell:  // big chime button plate + bold musical ring arcs
            RoundRectRing(f, cx - p(54), cy - p(76), p(108), p(152), p(20), w + 1);
            Disk(f, cx, cy + p(10), p(26));
            Disk(f, cx, cy + p(10), p(11), false);
            NoteIcon(f, cx, cy - p(36), p(28));
            for (int side : {-1, 1})
                Arc(f, cx + side * p(60), cy, p(24), p(38), side < 0 ? 135 : -45,
                    side < 0 ? 225 : 45, w + 1);
            break;
        case PlayArt::Phone:  // chunky curved handset + bold ringing arcs
            Disk(f, cx - p(52), cy + p(44), p(30));
            Disk(f, cx + p(52), cy - p(44), p(30));
            Stroke(f, cx - p(48), cy + p(36), cx + p(44), cy - p(38), std::max(8, p(26)));
            Arc(f, cx - p(16), cy - p(26), p(36), p(36), 200, 290, w + 1);
            Arc(f, cx - p(16), cy - p(26), p(56), p(56), 205, 285, w);
            break;
        case PlayArt::Faucet:  // big water tap + T-handle + plump droplets
            FillRoundRect(f, cx - p(84), cy - p(28), p(98), p(28), p(6));
            FillRoundRect(f, cx - p(4), cy - p(28), p(30), p(50), p(6));
            Stroke(f, cx - p(36), cy - p(28), cx - p(36), cy - p(60), w + 1);
            Stroke(f, cx - p(64), cy - p(60), cx - p(8), cy - p(60), w + 2);
            for (int k = 0; k < 3; ++k) {
                const int dx = cx + p(10) + (k - 1) * p(24), dy = cy + p(42) + (k & 1) * p(24);
                FillTriangle(f, dx, dy - p(18), dx - p(11), dy + p(2), dx + p(11), dy + p(2));
                Disk(f, dx, dy + p(4), p(11));
            }
            break;
        case PlayArt::AlarmClock:  // big twin top bells, legs and bold clock hands
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(54), cy - p(60), p(24));
                Stroke(f, cx + side * p(32), cy + p(54), cx + side * p(50), cy + p(80), w + 2);
            }
            Disk(f, cx, cy + p(6), p(64), false);
            Ring(f, cx, cy + p(6), p(64), p(64), w + 1);
            Stroke(f, cx, cy + p(6), cx, cy - p(34), w + 1);
            Stroke(f, cx, cy + p(6), cx + p(32), cy + p(18), w + 1);
            break;
        case PlayArt::DoorKnock:  // wide door panel with knocker ring + bold knock rays
            RoundRectRing(f, cx - p(60), cy - p(80), p(120), p(160), p(10), w + 1);
            Ring(f, cx, cy - p(12), p(26), p(26), w + 1);
            Disk(f, cx, cy - p(36), p(10));
            Disk(f, cx + p(36), cy + p(20), p(9));
            for (int deg : {-35, 0, 35})
                Ray(f, cx + p(62), cy - p(12), deg, p(10), p(28), true);
            break;
        case PlayArt::ClapHands:  // two plump palms meeting + clap burst rays
            FillRoundRect(f, cx - p(66), cy - p(16), p(60), p(78), p(20));
            FillRoundRect(f, cx + p(6), cy - p(16), p(60), p(78), p(20));
            Stroke(f, cx, cy - p(20), cx, cy + p(64), 4, false);
            for (int deg : {-135, -90, -45})
                Ray(f, cx, cy - p(32), deg, p(18), p(50), true);
            break;
        case PlayArt::Kettle:  // big rounded kettle body, arched handle, spout and steam
            Arc(f, cx, cy - p(30), p(44), p(38), 180, 360, w + 1);
            Blob(f, cx, cy + p(22), p(64), p(50), w + 1);
            Stroke(f, cx + p(52), cy + p(14), cx + p(86), cy - p(20), std::max(6, p(18)));
            Disk(f, cx, cy - p(28), p(10));
            Arc(f, cx + p(78), cy - p(50), p(11), p(15), 90, 270, w);
            Arc(f, cx + p(78), cy - p(74), p(11), p(15), -90, 90, w);
            break;
        default:
            return false;
    }
    return true;
}
