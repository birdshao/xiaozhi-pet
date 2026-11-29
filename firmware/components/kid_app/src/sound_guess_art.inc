// V9-3C SoundGuess simple picture cards (PlayArt 514..544).
// Included by scene_model.cc inside its anonymous namespace; fits every icon
// strictly inside the (cx, cy, r) card square using 1-bit primitives only.

bool SoundGuessArtIcon(MonoFrame& f, uint16_t art, int cx, int cy, int r) {
    if (art < 514 || art > 544) return false;
    auto p = [r](int pct) { return r * pct / 100; };
    const int w = std::max(3, r / 11);
    switch (static_cast<PlayArt>(art)) {
        // ---- Animals (514..519) ----
        case PlayArt::Cow:  // horns, ears, wide snout, spots
            for (int side : {-1, 1}) {
                Arc(f, cx + side * p(42), cy - p(54), p(18), p(20), side < 0 ? 180 : 270,
                    side < 0 ? 270 : 360, w);
                FillEllipse(f, cx + side * p(62), cy - p(28), p(18), p(10));
            }
            Blob(f, cx, cy - p(8), p(54), p(48), w);
            Disk(f, cx - p(26), cy - p(28), p(14));  // cow patch
            for (int side : {-1, 1}) Disk(f, cx + side * p(20), cy - p(14), p(7));
            FillRoundRect(f, cx - p(46), cy + p(12), 2 * p(46), p(40), p(16));
            FillRoundRect(f, cx - p(40), cy + p(18), 2 * p(40), p(28), p(12), false);
            for (int side : {-1, 1}) Disk(f, cx + side * p(16), cy + p(32), p(6));
            break;
        case PlayArt::Pig:  // pointed ears, round head, oval two-hole snout
            for (int side : {-1, 1})
                FillTriangle(f, cx + side * p(26), cy - p(48), cx + side * p(64), cy - p(72),
                             cx + side * p(58), cy - p(28));
            Blob(f, cx, cy + p(6), p(64), p(58), w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(24), cy - p(12), p(7));
            Ring(f, cx, cy + p(20), p(28), p(20), w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(10), cy + p(20), p(6));
            break;
        case PlayArt::Rooster:  // three-lobed comb, beak, wattle, tail plumes
            for (int k = -1; k <= 1; ++k) Disk(f, cx + k * p(16), cy - p(62) + (k ? p(6) : 0), p(14));
            Blob(f, cx - p(4), cy + p(10), p(52), p(52), w);
            Disk(f, cx + p(14), cy - p(8), p(7));
            FillTriangle(f, cx + p(44), cy - p(6), cx + p(82), cy + p(6), cx + p(44), cy + p(18));
            FillEllipse(f, cx + p(42), cy + p(30), p(10), p(16));
            Arc(f, cx - p(56), cy + p(10), p(28), p(40), 110, 260, w);
            break;
        case PlayArt::Sheep:  // fluffy wool cloud around face + drooping ears
            for (int deg = 0; deg < 360; deg += 45) {
                const double a = deg * kPi / 180.0;
                Disk(f, cx + static_cast<int>(std::lround(p(46) * std::cos(a))),
                     cy + static_cast<int>(std::lround(p(42) * std::sin(a))), p(26));
            }
            FillEllipse(f, cx, cy + p(8), p(42), p(38), false);
            Ring(f, cx, cy + p(8), p(42), p(38), w);
            for (int side : {-1, 1}) {
                FillEllipse(f, cx + side * p(58), cy + p(4), p(16), p(9));
                Disk(f, cx + side * p(16), cy, p(6));
            }
            Stroke(f, cx, cy + p(16), cx, cy + p(28), w);
            break;
        case PlayArt::Frog:  // two big top eyes, wide smiling head
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(36), cy - p(44), p(24));
                Disk(f, cx + side * p(36), cy - p(44), p(14), false);
                Disk(f, cx + side * p(36), cy - p(44), p(7));
            }
            Blob(f, cx, cy + p(10), p(68), p(46), w);
            Arc(f, cx, cy + p(8), p(44), p(26), 15, 165, w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(10), cy - p(4), p(4));
            break;
        case PlayArt::Horse:  // upright ears, mane stripes, long muzzle
            FillTriangle(f, cx - p(18), cy - p(48), cx - p(4), cy - p(82), cx + p(8), cy - p(48));
            FillTriangle(f, cx + p(6), cy - p(48), cx + p(22), cy - p(80), cx + p(30), cy - p(44));
            Blob(f, cx - p(8), cy - p(12), p(38), p(42), w);
            Blob(f, cx + p(26), cy + p(22), p(34), p(26), w);
            for (int k = 0; k < 4; ++k)
                Stroke(f, cx - p(44), cy - p(36) + k * p(18), cx - p(64), cy - p(26) + k * p(18), w);
            Disk(f, cx + p(4), cy - p(18), p(7));
            Disk(f, cx + p(44), cy + p(20), p(6));
            break;

        // ---- Vehicles (520..527) ----
        case PlayArt::VehCar:
            FillRoundRect(f, cx - p(80), cy + p(4), p(160), p(40), p(12));
            FillRoundRect(f, cx - p(48), cy - p(32), p(96), p(42), p(12));
            FillRect(f, cx - p(36), cy - p(22), p(32), p(22), false);
            FillRect(f, cx + p(4), cy - p(22), p(32), p(22), false);
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(46), cy + p(46), p(20));
                Disk(f, cx + side * p(46), cy + p(46), p(8), false);
            }
            break;
        case PlayArt::Train:  // locomotive with smokestack, cab, puff and three wheels
            FillRect(f, cx - p(72), cy - p(12), p(92), p(50));
            FillRect(f, cx + p(16), cy - p(44), p(56), p(82));
            FillRect(f, cx + p(28), cy - p(32), p(32), p(26), false);
            FillRect(f, cx - p(54), cy - p(42), p(22), p(32));
            FillRect(f, cx - p(60), cy - p(50), p(34), p(10));
            Ring(f, cx - p(36), cy - p(68), p(12), p(10), 3);
            Ring(f, cx - p(12), cy - p(76), p(9), p(8), 3);
            FillTriangle(f, cx - p(72), cy + p(38), cx - p(90), cy + p(38), cx - p(72), cy + p(14));
            for (int k = -1; k <= 1; ++k) {
                Disk(f, cx + k * p(44), cy + p(46), p(16));
                Disk(f, cx + k * p(44), cy + p(46), p(6), false);
            }
            break;
        case PlayArt::VehBus:  // boxy city bus with three windows
            FillRoundRect(f, cx - p(82), cy - p(38), p(164), p(80), p(14));
            for (int k = -1; k <= 1; ++k)
                FillRect(f, cx + k * p(48) - p(18), cy - p(24), p(36), p(28), false);
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(48), cy + p(46), p(18));
                Disk(f, cx + side * p(48), cy + p(46), p(7), false);
            }
            break;
        case PlayArt::Ambulance:  // van + roof siren + medical cross
            RoundRectRing(f, cx - p(80), cy - p(32), p(160), p(74), p(12), w);
            FillRect(f, cx - p(10), cy - p(50), p(20), p(18));
            Stroke(f, cx - p(24), cy + p(4), cx + p(8), cy + p(4), std::max(5, p(14)));
            Stroke(f, cx - p(8), cy - p(12), cx - p(8), cy + p(20), std::max(5, p(14)));
            Stroke(f, cx + p(32), cy - p(30), cx + p(32), cy + p(40), w);
            for (int side : {-1, 1}) Disk(f, cx + side * p(46), cy + p(48), p(17));
            break;
        case PlayArt::VehPlane:  // fuselage, swept wings and tail fin
            FillEllipse(f, cx, cy, p(78), p(20));
            FillTriangle(f, cx - p(10), cy - p(16), cx + p(24), cy - p(16), cx - p(22), cy - p(76));
            FillTriangle(f, cx - p(10), cy + p(16), cx + p(24), cy + p(16), cx - p(22), cy + p(76));
            FillTriangle(f, cx - p(56), cy - p(10), cx - p(78), cy - p(48), cx - p(38), cy - p(10));
            for (int k = -1; k <= 2; ++k) Disk(f, cx + k * p(18), cy, std::max(2, p(5)), false);
            break;
        case PlayArt::VehBoat:  // hull, cabin, funnel and waves
            FillTriangle(f, cx - p(82), cy + p(12), cx + p(82), cy + p(12), cx + p(54), cy + p(52));
            FillTriangle(f, cx - p(82), cy + p(12), cx - p(54), cy + p(52), cx + p(54), cy + p(52));
            RoundRectRing(f, cx - p(42), cy - p(24), p(84), p(38), p(6), w);
            FillRect(f, cx - p(12), cy - p(54), p(22), p(30));
            for (int k = -2; k <= 2; ++k)
                Arc(f, cx + k * p(32), cy + p(66), p(16), p(8), 0, 180, std::max(2, w - 1));
            break;
        case PlayArt::Bike:  // two spoked wheels, frame triangle and handlebar bell
            for (int side : {-1, 1}) {
                Ring(f, cx + side * p(48), cy + p(26), p(30), p(30), w);
                Disk(f, cx + side * p(48), cy + p(26), p(6));
            }
            Stroke(f, cx - p(48), cy + p(26), cx - p(8), cy - p(18), w);
            Stroke(f, cx - p(8), cy - p(18), cx + p(40), cy - p(18), w);
            Stroke(f, cx - p(48), cy + p(26), cx + p(8), cy + p(26), w);
            Stroke(f, cx + p(8), cy + p(26), cx + p(40), cy - p(18), w);
            Stroke(f, cx + p(48), cy + p(26), cx + p(34), cy - p(42), w);
            Stroke(f, cx + p(22), cy - p(42), cx + p(52), cy - p(42), w);
            Disk(f, cx + p(48), cy - p(54), p(10));  // bike bell + ring arc
            Arc(f, cx + p(48), cy - p(54), p(20), p(20), -80, 20, std::max(2, w - 1));
            break;
        case PlayArt::FireTruck:  // truck with roof ladder and beacon
            FillRoundRect(f, cx - p(82), cy - p(12), p(164), p(54), p(10));
            FillRoundRect(f, cx + p(28), cy - p(36), p(54), p(44), p(8));
            FillRect(f, cx + p(40), cy - p(26), p(30), p(20), false);
            Stroke(f, cx - p(76), cy - p(36), cx + p(18), cy - p(36), w);
            Stroke(f, cx - p(76), cy - p(22), cx + p(18), cy - p(22), w);
            for (int k = 0; k < 5; ++k)
                Stroke(f, cx - p(68) + k * p(20), cy - p(36), cx - p(68) + k * p(20), cy - p(22),
                       std::max(2, w - 1));
            Disk(f, cx + p(50), cy - p(46), p(8));
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(48), cy + p(46), p(18));
                Disk(f, cx + side * p(48), cy + p(46), p(7), false);
            }
            break;

        // ---- Musical Instruments (528..537) ----
        case PlayArt::InstDrum:
            DrumArtIcon(f, cx, cy, r);
            break;
        case PlayArt::InstPiano:  // keyboard with white keys and 2+3 black keys
            RoundRectRing(f, cx - p(78), cy - p(52), p(156), p(104), p(10), w + 1);
            for (int i = 1; i < 6; ++i) {
                const int kx = cx - p(78) + i * p(26);
                Stroke(f, kx, cy - p(48), kx, cy + p(48), std::max(2, w - 1));
            }
            for (int i : {1, 2, 4, 5}) {
                const int bx = cx - p(78) + i * p(26) - p(8);
                FillRect(f, bx, cy - p(50), p(16), p(58));
            }
            break;
        case PlayArt::InstViolin:  // figure-8 body, neck, scroll and diagonal bow
            FillEllipse(f, cx - p(10), cy - p(6), p(32), p(26));
            FillEllipse(f, cx - p(10), cy + p(34), p(42), p(32));
            FillRect(f, cx - p(16), cy - p(74), p(12), p(56));
            Disk(f, cx - p(10), cy - p(78), p(10));
            Stroke(f, cx - p(10), cy - p(68), cx - p(10), cy + p(52), 2, false);
            Stroke(f, cx - p(62), cy + p(46), cx + p(68), cy - p(44), w);  // bow
            break;
        case PlayArt::InstGuitar:  // acoustic body with round sound hole + fretted neck
            FillEllipse(f, cx - p(14), cy + p(26), p(48), p(40));
            FillEllipse(f, cx - p(14), cy - p(6), p(36), p(28));
            Disk(f, cx - p(14), cy + p(14), p(15), false);
            Ring(f, cx - p(14), cy + p(14), p(15), p(15), std::max(2, w - 1));
            Stroke(f, cx - p(14), cy - p(30), cx + p(52), cy - p(76), std::max(5, p(14)));
            Disk(f, cx + p(56), cy - p(78), p(12));
            break;
        case PlayArt::InstTrumpet:
            HornArtIcon(f, cx, cy, r);
            break;
        case PlayArt::InstBell:
            BellArtIcon(f, cx, cy, r);
            break;
        case PlayArt::InstFlute:  // diagonal concert flute with finger holes + note
            Stroke(f, cx - p(74), cy + p(54), cx + p(66), cy - p(46), std::max(6, p(18)));
            Stroke(f, cx - p(68), cy + p(50), cx + p(60), cy - p(42), std::max(2, p(6)), false);
            for (int k = -1; k <= 2; ++k)
                Disk(f, cx + k * p(22), cy - k * p(16), std::max(3, p(6)));
            NoteIcon(f, cx - p(36), cy - p(42), p(32));
            break;
        case PlayArt::InstXylophone:
            XylophoneArtIcon(f, cx, cy, r);
            break;
        case PlayArt::InstTriangle:  // open-corner metallic triangle + striker wand + sparkle
            Stroke(f, cx, cy - p(66), cx - p(68), cy + p(48), w + 2);
            Stroke(f, cx, cy - p(66), cx + p(68), cy + p(48), w + 2);
            Stroke(f, cx - p(68), cy + p(48), cx + p(42), cy + p(48), w + 2);
            Ring(f, cx, cy - p(76), p(10), p(10), std::max(2, w - 1));
            Stroke(f, cx + p(30), cy - p(10), cx + p(78), cy + p(18), w);
            Disk(f, cx + p(28), cy - p(12), std::max(3, p(7)));
            Sparkle(f, cx + p(68), cy - p(44), p(16));
            break;
        case PlayArt::InstWindChime:  // top bar + four hanging chime tubes of varied lengths
            FillRoundRect(f, cx - p(68), cy - p(54), p(136), p(14), p(6));
            Arc(f, cx, cy - p(54), p(44), p(24), 180, 360, w);
            for (int i = 0; i < 4; ++i) {
                const int tx = cx - p(48) + i * p(32);
                const int th = p(64) + ((i & 1) ? p(26) : p(8));
                Stroke(f, tx, cy - p(40), tx, cy - p(24), 2);
                FillRoundRect(f, tx - p(7), cy - p(24), p(14), th, p(5));
            }
            break;

        // ---- Home / Everyday Sounds (538..544) ----
        case PlayArt::Doorbell:  // chime button plate + musical ring arcs
            RoundRectRing(f, cx - p(46), cy - p(68), p(92), p(136), p(18), w + 1);
            Disk(f, cx, cy + p(8), p(22));
            Disk(f, cx, cy + p(8), p(9), false);
            NoteIcon(f, cx, cy - p(34), p(24));
            for (int side : {-1, 1})
                Arc(f, cx + side * p(52), cy, p(22), p(34), side < 0 ? 135 : -45,
                    side < 0 ? 225 : 45, w);
            break;
        case PlayArt::Phone:  // classic curved handset + ringing arcs
            Disk(f, cx - p(46), cy + p(38), p(26));
            Disk(f, cx + p(46), cy - p(38), p(26));
            Stroke(f, cx - p(42), cy + p(30), cx + p(38), cy - p(34), std::max(6, p(22)));
            Arc(f, cx - p(14), cy - p(24), p(32), p(32), 200, 290, w);
            Arc(f, cx - p(14), cy - p(24), p(50), p(50), 205, 285, std::max(2, w - 1));
            break;
        case PlayArt::Faucet:  // water tap + T-handle + falling droplets
            FillRect(f, cx - p(76), cy - p(26), p(88), p(24));
            FillRect(f, cx - p(4), cy - p(26), p(26), p(44));
            Stroke(f, cx - p(32), cy - p(26), cx - p(32), cy - p(54), w + 1);
            Stroke(f, cx - p(56), cy - p(54), cx - p(8), cy - p(54), w + 2);
            for (int k = 0; k < 3; ++k) {
                const int dx = cx + p(8) + (k - 1) * p(20), dy = cy + p(36) + (k & 1) * p(22);
                FillTriangle(f, dx, dy - p(16), dx - p(9), dy + p(2), dx + p(9), dy + p(2));
                Disk(f, dx, dy + p(4), p(9));
            }
            break;
        case PlayArt::AlarmClock:  // twin top bells, legs and clock hands
            for (int side : {-1, 1}) {
                Disk(f, cx + side * p(48), cy - p(54), p(20));
                Stroke(f, cx + side * p(28), cy + p(48), cx + side * p(44), cy + p(72), w + 1);
            }
            Disk(f, cx, cy + p(4), p(56), false);
            Ring(f, cx, cy + p(4), p(56), p(56), w + 1);
            Stroke(f, cx, cy + p(4), cx, cy - p(30), w);
            Stroke(f, cx, cy + p(4), cx + p(28), cy + p(14), w);
            break;
        case PlayArt::DoorKnock:  // door panel with knocker ring + knock rays
            RoundRectRing(f, cx - p(54), cy - p(74), p(108), p(148), p(8), w + 1);
            Ring(f, cx, cy - p(12), p(22), p(22), w + 1);
            Disk(f, cx, cy - p(32), p(8));
            Disk(f, cx + p(32), cy + p(18), p(7));
            for (int deg : {-35, 0, 35})
                Ray(f, cx + p(56), cy - p(12), deg, p(10), p(26), true);
            break;
        case PlayArt::ClapHands:  // two angled palms meeting + clap burst rays
            FillRoundRect(f, cx - p(58), cy - p(16), p(52), p(68), p(18));
            FillRoundRect(f, cx + p(6), cy - p(16), p(52), p(68), p(18));
            Stroke(f, cx, cy - p(20), cx, cy + p(54), 4, false);
            for (int deg : {-135, -90, -45})
                Ray(f, cx, cy - p(30), deg, p(16), p(44), true);
            break;
        case PlayArt::Kettle:  // rounded kettle body, arched handle, spout and steam
            Arc(f, cx, cy - p(28), p(38), p(34), 180, 360, w + 1);
            Blob(f, cx, cy + p(20), p(56), p(44), w + 1);
            Stroke(f, cx + p(46), cy + p(12), cx + p(78), cy - p(18), std::max(5, p(16)));
            Disk(f, cx, cy - p(26), p(8));
            Arc(f, cx + p(76), cy - p(46), p(10), p(14), 90, 270, std::max(2, w - 1));
            Arc(f, cx + p(76), cy - p(68), p(10), p(14), -90, 90, std::max(2, w - 1));
            break;
        default:
            return false;
    }
    return true;
}
