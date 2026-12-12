#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// V4-06 mini games: the built-in 1-bit picture catalogue. Game packs
// (KPG1, tools/game_pack.py ART) name pictures by these ids; the firmware
// draws them with the scene primitives, so every answer card has the same
// size and position and a highlight change is a small partial refresh.
// Ids are stable: append only, never renumber or reuse.
enum class GameArt : uint16_t {
    None = 0,
    Circle = 1, Square = 2, Triangle = 3, Star = 4, Heart = 5,
    Dots1 = 11, Dots2 = 12, Dots3 = 13, Dots4 = 14, Dots5 = 15,
    Blocks1 = 21, Blocks2 = 22, Blocks3 = 23, Blocks4 = 24, Blocks5 = 25,
    BallBig = 31, BallSmall = 32,
    Cat = 41, Dog = 42, Bird = 43, Fish = 44,
    Listen = 90,  // question card only: "listen to the sound"
};

// Sized shapes (shape 0..4 = circle square triangle star heart, size 0..2 =
// small medium large) are catalogue pictures too: KPG1 "big_small" rounds
// name them (tools/game_pack.py ART circle_small ... heart_large).
// A shape (0..4) drawn small / medium / large (size 0..2).
constexpr uint16_t PlaySizedArt(uint8_t shape, uint8_t size) {
    return static_cast<uint16_t>(0x3000 | (shape << 2) | size);
}
constexpr bool PlaySizedArtValid(uint16_t id) {
    return id >= 0x3000 && id < 0x3100 && (id & 3) < 3 && ((id >> 2) & 63) < 5;
}

// V10 KPG1 course clue / option pictures (content_pipeline/game_lessons.py):
//   0x3E01..0x3E16: question-only clue icons (7 animal, 8 habit, 5 shape, 2 size)
//   0x3E41..0x3E50: option icons (3 extended animals + 13 daily habit actions)
constexpr bool CourseClueArtValid(uint16_t id) { return id >= 0x3E01 && id <= 0x3E16; }
constexpr bool CourseOptionArtValid(uint16_t id) { return id >= 0x3E41 && id <= 0x3E50; }

constexpr std::array<uint16_t, 21> kGameArtIds = {
    1, 2, 3, 4, 5, 11, 12, 13, 14, 15, 21, 22, 23, 24, 25, 31, 32, 41, 42, 43, 44};
// kGameArtIds lists the answer pictures; Listen and CourseClueArt may only be questions.
constexpr bool GameArtIsOption(uint16_t id) {
    for (uint16_t known : kGameArtIds)
        if (known == id) return true;
    return PlaySizedArtValid(id) || CourseOptionArtValid(id);
}
constexpr bool GameArtIsQuestion(uint16_t id) {
    return id == static_cast<uint16_t>(GameArt::Listen) ||
           CourseClueArtValid(id) || GameArtIsOption(id);
}

// V4-08 microphone games: pictures only they use (candles, the clapping
// hand, the blowing face). Not in kGameArtIds and not for KPG1 packs, which
// stay limited to the catalogue above; same append-only rule.
enum class MicArt : uint16_t {
    CandleLit = 101, CandleOut = 102, Hand = 103, HandHit = 104, Blow = 105,
};
constexpr bool MicArtValid(uint16_t id) { return id >= 101 && id <= 105; }
// V8 mini games (docs/V8_MINI_GAMES.md): pictures for the new learning
// rounds and motion games. Not in kGameArtIds and not for KPG1 packs (a
// pack may only name the catalogue above); append only, never renumber.
// Simple pictures are 401..599 (601.. are the care pictures, CareArt; 201..204 the
// menu pages, MenuArt). Composite pictures encode their parts in
// the id (see the PlayArt* helpers) so a round stays four small numbers:
//   0x2000 pattern strip   0x2800 spot-the-difference pair
//   0x3000 sized shape     0x3100 size-order strip
//   0x3200 clock face      0x3300 shadow of a catalogue picture
//   0x3500 tree with fruit  0x3600 arrow + shape  0x3700 shape in a box
//   0x3800 die face (1..6)
//   0x3900 add/sub plate    0x3A00 count basket   0x3B00 odd-one-out trio
//   0x3C00 half-match / sequence strip            0x3D00 spatial position
//   (514..549 reserved for sound_guess; 550..599 V10 brain/emotion/safety simple icons)
enum class PlayArt : uint16_t {
    Apple = 401, Carrot = 402, Cake = 403, Bread = 404, Shoe = 405, Hat = 406, Cup = 407,
    Rabbit = 408, Duck = 409,
    BabyCat = 411, BabyDog = 412, BabyBird = 413, BabyFish = 414, BabyRabbit = 415,
    BabyDuck = 416,
    EatYes = 421, EatNo = 422,
    Eat = 461, Sleep = 462, Play = 463, Bath = 464,
    Tshirt = 471, Scarf = 472, Umbrella = 473, Gloves = 474, Sunglasses = 475,
    Sun = 481, Snow = 482, Rain = 483, ThermoHot = 484, ThermoCold = 485,
    Dots6 = 491, Dots7 = 492, Dots8 = 493, Dots9 = 494, ShakeMe = 495, Dots10 = 496, Tree = 497,
    Blocks6 = 498, Blocks7 = 499, Blocks8 = 500,
    Pos1 = 501, Pos2 = 502, Pos3 = 503,
    Blocks9 = 504, Blocks10 = 505,
    Statue = 511, Dance = 512, Moon = 513,
    // V9-3C SoundGuess pictures (514..544; 514..549 reserved for rhythm-sound).
    Cow = 514, Pig = 515, Rooster = 516, Sheep = 517, Frog = 518, Horse = 519,
    VehCar = 520, Train = 521, VehBus = 522, Ambulance = 523, VehPlane = 524, VehBoat = 525,
    Bike = 526, FireTruck = 527,
    InstDrum = 528, InstPiano = 529, InstViolin = 530, InstGuitar = 531,
    InstTrumpet = 532, InstBell = 533, InstFlute = 534, InstXylophone = 535,
    InstTriangle = 536, InstWindChime = 537,
    Doorbell = 538, Phone = 539, Faucet = 540, AlarmClock = 541,
    DoorKnock = 542, ClapHands = 543, Kettle = 544,
    // V10 cognitive, math, logic, emotion & daily safety simple icons (550..599).
    CompareMore = 550, CompareLess = 551,
    Banana = 552, Grapes = 553,
    Car = 554, Bus = 555, Boat = 556, Plane = 557,
    Seed = 558, Sprout = 559, Flower = 560,
    EggWhole = 561, EggCrack = 562,
    AppleBite = 563, AppleCore = 564,
    DirtyHands = 565, SoapHands = 566, CleanHands = 567,
    Caterpillar = 568, Cocoon = 569, Butterfly = 570,
    Snowball1 = 571, Snowball2 = 572, Snowman = 573,
    CupEmpty = 574, CupHalf = 575, CupFull = 576,
    BalloonSmall = 577, BalloonMed = 578, BalloonBig = 579,
    DarkCloud = 580, Rainbow = 581,
    FaceHappy = 582, FaceSad = 583, FaceScared = 584, FaceSleepy = 585,
    SitGift = 586, SitIceCream = 587, SitTowerFall = 588, SitSpilledCup = 589,
    SitThunder = 590, SitLoudBoom = 591, SitBedMoon = 592,
    TrafficStop = 593, TrafficGo = 594, StopStand = 595, WalkCross = 596,
    HotKettle = 597, NoTouchHand = 598, ToyBoxTidy = 599,
};
constexpr bool PlayArtSimple(uint16_t id) {
    return (id >= 401 && id <= 409) || (id >= 411 && id <= 416) || id == 421 || id == 422 ||
           (id >= 461 && id <= 464) || (id >= 471 && id <= 475) || (id >= 481 && id <= 485) ||
           (id >= 491 && id <= 505) || (id >= 511 && id <= 544) || (id >= 550 && id <= 599);
}
// Shapes used inside composites: 0 circle 1 square 2 triangle 3 star 4 heart.
constexpr uint16_t kPlayShapeArt[5] = {1, 2, 3, 4, 5};
// Pattern strip: type 0 = ABAB?, 1 = AABAAB?, 2 = ABCABC?, 3 = ABBABB?, a/b/c shape 0..4.
constexpr uint16_t PlayPatternArt(uint8_t type, uint8_t a, uint8_t b, uint8_t c) {
    return static_cast<uint16_t>(0x2000 | ((type & 3) << 9) | (a << 6) | (b << 3) | c);
}
constexpr bool PlayPatternArtValid(uint16_t id) { return id >= 0x2000 && id < 0x2800; }
// Spot-the-difference: three shapes (0..3) on top; the copy below differs in
// cell `idx` (0..2), where shape (top + 1 + delta) % 4 (delta 0..2) is drawn.
constexpr uint16_t PlaySpotArt(uint8_t s0, uint8_t s1, uint8_t s2, uint8_t idx, uint8_t delta) {
    return static_cast<uint16_t>(0x2800 | (s0 << 8) | (s1 << 6) | (s2 << 4) | (idx << 2) | delta);
}
constexpr bool PlaySpotArtValid(uint16_t id) { return id >= 0x2800 && id < 0x3000; }
// Three sizes in a row (ascending or descending) with one cell hidden by "?".
constexpr uint16_t PlayRankArt(uint8_t shape, bool descending, uint8_t hidden) {
    return static_cast<uint16_t>(0x3100 | (shape << 3) | (descending ? 4 : 0) | hidden);
}
constexpr bool PlayRankArtValid(uint16_t id) {
    return id >= 0x3100 && id < 0x3200 && (id & 3) < 3 && ((id >> 3) & 31) < 5;
}
// Clock face showing hour24 (0..23) and half past (0/1); the sun or the moon
// beside it tells morning from evening.
constexpr uint16_t PlayClockArt(uint8_t hour24, bool half) {
    return static_cast<uint16_t>(0x3200 | (hour24 << 1) | (half ? 1 : 0));
}
constexpr bool PlayClockArtValid(uint16_t id) { return id >= 0x3200 && id < 0x3230; }
// Silhouette (grey checkerboard) of a solid picture: circle..heart (1..5),
// cat..fish (41..44), Apple..Duck (401..409 -> 101..109), Tshirt/Umbrella
// (471/473 -> 171/173), or Banana/Car (552/554 -> 252/254).
constexpr uint16_t PlayShadowArt(uint16_t base) {
    return static_cast<uint16_t>(0x3300 | (base >= 400 ? base - 300 : base));
}
constexpr uint16_t PlayShadowBase(uint16_t id) {
    return static_cast<uint16_t>((id & 0xFF) >= 100 ? (id & 0xFF) + 300 : (id & 0xFF));
}
constexpr bool PlayShadowArtValid(uint16_t id) {
    if (id < 0x3300 || id >= 0x3400) return false;
    const uint8_t low = static_cast<uint8_t>(id & 0xFF);
    return (low >= 1 && low <= 5) || (low >= 41 && low <= 44) || (low >= 101 && low <= 109) ||
           low == 171 || low == 173 || low == 252 || low == 254;
}
// Tree with 1..5 apples on the ground.
constexpr uint16_t PlayTreeArt(uint8_t fruit) { return static_cast<uint16_t>(0x3500 | fruit); }
constexpr bool PlayTreeArtValid(uint16_t id) { return id >= 0x3500 && id <= 0x3505; }

// Memory flip card faces: face index 1..9 -> catalogue picture.
constexpr uint16_t kMemoryFaceArt[9] = {1, 2, 3, 4, 5, 41, 42, 43, 44};

// "Find the side" question: an arrow pointing left (0), right (1) or to the
// middle (2) with the shape/item (0..7) drawn under it; the answer cards show
// the shape/item at the left / right / middle of a box.
constexpr uint16_t PlayArrowArt(uint8_t side, uint8_t shape) {
    return static_cast<uint16_t>(0x3600 | (side << 3) | shape);
}
constexpr bool PlayArrowArtValid(uint16_t id) {
    return id >= 0x3600 && id < 0x3700 && ((id >> 3) & 31) < 3 && (id & 7) < 8;
}
constexpr uint16_t PlaySideArt(uint8_t side, uint8_t shape) {
    return static_cast<uint16_t>(0x3700 | (side << 3) | shape);
}
constexpr bool PlaySideArtValid(uint16_t id) {
    return id >= 0x3700 && id < 0x3800 && ((id >> 3) & 31) < 3 && (id & 7) < 8;
}

// A die showing 1..6 dots.
constexpr uint16_t PlayDiceArt(uint8_t n) { return static_cast<uint16_t>(0x3800 | n); }
constexpr bool PlayDiceArtValid(uint16_t id) { return id >= 0x3801 && id <= 0x3806; }

// V10 composite pictures (0x3900..0x3DFF) + V21 1-10 math & extended courses (0x3400..0x34FF, 0x3E80..0x3EBF):
// 1. AddSub (0x3900..0x39FF): `base` (1..5) items on a plate, `sub` (false = +delta,
//    true = -delta crossed out), `delta` (1..2), `item` (0 apple, 1 star, 2 block).
//    Extended AddSub10 (0x3400..0x34FF): `base` (1..10), `sub`, `delta` (1..9), 1 <= result <= 10.
constexpr uint16_t PlayAddSubArt(uint8_t base, bool sub, uint8_t delta, uint8_t item) {
    return static_cast<uint16_t>(0x3900 | ((item & 3) << 6) | (sub ? 0x20 : 0) |
                                 ((delta & 3) << 3) | (base & 7));
}
constexpr uint16_t PlayAddSub10Art(uint8_t base, bool sub, uint8_t delta) {
    return static_cast<uint16_t>(0x3400 | (sub ? 0x80 : 0) |
                                 static_cast<uint16_t>((base - 1) * 10 + (delta - 1)));
}
constexpr bool PlayAddSub10ArtValid(uint16_t id) {
    if (id < 0x3400 || id >= 0x3500) return false;
    const bool sub = (id & 0x80) != 0;
    const uint8_t code = static_cast<uint8_t>(id & 0x7F);
    if (code >= 100) return false;
    const uint8_t base = static_cast<uint8_t>(code / 10 + 1);
    const uint8_t delta = static_cast<uint8_t>(code % 10 + 1);
    if (base < 1 || base > 10 || delta < 1 || delta > 9) return false;
    const int res = sub ? static_cast<int>(base) - static_cast<int>(delta)
                        : static_cast<int>(base) + static_cast<int>(delta);
    return res >= 1 && res <= 10;
}
constexpr void PlayAddSubDecode(uint16_t id, uint8_t* base, bool* sub, uint8_t* delta,
                                uint8_t* item) {
    if (id >= 0x3400 && id < 0x3500) {
        const uint8_t code = static_cast<uint8_t>(id & 0x7F);
        const uint8_t b = static_cast<uint8_t>(code / 10 + 1);
        const uint8_t d = static_cast<uint8_t>(code % 10 + 1);
        if (base) *base = b;
        if (sub) *sub = (id & 0x80) != 0;
        if (delta) *delta = d;
        if (item) *item = static_cast<uint8_t>((b + d) % 3);
        return;
    }
    if (base) *base = static_cast<uint8_t>(id & 7);
    if (sub) *sub = (id & 0x20) != 0;
    if (delta) *delta = static_cast<uint8_t>((id >> 3) & 3);
    if (item) *item = static_cast<uint8_t>((id >> 6) & 3);
}
constexpr bool PlayAddSubArtValid(uint16_t id) {
    if (PlayAddSub10ArtValid(id)) return true;
    if (id < 0x3900 || id >= 0x3A00) return false;
    const uint8_t item = static_cast<uint8_t>((id >> 6) & 3);
    const bool sub = (id & 0x20) != 0;
    const uint8_t delta = static_cast<uint8_t>((id >> 3) & 3);
    const uint8_t base = static_cast<uint8_t>(id & 7);
    if (item >= 3 || delta < 1 || delta > 2 || base < 1 || base > 5) return false;
    const int res = sub ? static_cast<int>(base) - static_cast<int>(delta)
                        : static_cast<int>(base) + static_cast<int>(delta);
    return res >= 1 && res <= 6;
}

// 2. CountCompare basket (0x3A00..0x3A2F): a basket holding `count` (1..10) of
//    `item` (0 apple, 1 star, 2 block, 3 heart). 1..6 keep V10 encoding; 7..10 use 0x3A20..0x3A2F.
constexpr uint16_t PlayBasketArt(uint8_t count, uint8_t item) {
    if (count >= 7 && count <= 10) {
        return static_cast<uint16_t>(0x3A20 | ((item & 3) << 2) | ((count - 7) & 3));
    }
    return static_cast<uint16_t>(0x3A00 | ((item & 3) << 3) | (count & 7));
}
constexpr void PlayBasketDecode(uint16_t id, uint8_t* count, uint8_t* item) {
    if (id >= 0x3A20 && id < 0x3A30) {
        if (count) *count = static_cast<uint8_t>(7 + (id & 3));
        if (item) *item = static_cast<uint8_t>((id >> 2) & 3);
        return;
    }
    if (count) *count = static_cast<uint8_t>(id & 7);
    if (item) *item = static_cast<uint8_t>((id >> 3) & 3);
}
constexpr bool PlayBasketArtValid(uint16_t id) {
    if (id >= 0x3A20 && id < 0x3A30) return true;
    if (id < 0x3A00 || id >= 0x3B00 || (id & 0xE0) != 0) return false;
    const uint8_t count = static_cast<uint8_t>(id & 7);
    return count >= 1 && count <= 6;
}

// 3. OddOneOut trio:
//    - V10 base (0x3B00..0x3BD7): categories 0..3 x 6 pairs x 3 odd choices x 3 positions = 216.
//    - V21 ext  (0x3D80..0x3DEB): categories 4..5 (instruments, home) x 6 pairs x 3 odd choices x 3 pos = 108.
constexpr uint16_t kOddCatArts[6][4] = {
    {401, 402, 552, 553},  // 0: fruits / veggies (apple, carrot, banana, grapes)
    {41, 42, 408, 409},    // 1: animals (cat, dog, rabbit, duck)
    {554, 555, 556, 557},  // 2: vehicles (car, bus, boat, plane)
    {405, 406, 471, 473},  // 3: wearables / gear (shoe, hat, tshirt, umbrella)
    {528, 529, 530, 531},  // 4: instruments (drum, piano, violin, guitar)
    {407, 538, 539, 541},  // 5: home items (cup, doorbell, phone, alarm clock)
};
constexpr int PlayOddItemCategory(uint16_t art) {
    for (int c = 0; c < 6; ++c)
        for (int i = 0; i < 4; ++i)
            if (kOddCatArts[c][i] == art) return c;
    return -1;
}
constexpr uint16_t PlayOddRowArt(uint8_t cat, uint8_t pair_idx, uint8_t odd_choice,
                                 uint8_t odd_pos) {
    if (cat >= 4 && cat < 6) {
        return static_cast<uint16_t>(
            0x3D80 +
            (((static_cast<uint16_t>(cat - 4u) * 6u + pair_idx) * 3u + odd_choice) * 3u + odd_pos));
    }
    return static_cast<uint16_t>(
        0x3B00 + (((static_cast<uint16_t>(cat) * 6u + pair_idx) * 3u + odd_choice) * 3u + odd_pos));
}
constexpr bool PlayOddRowArtValid(uint16_t id) {
    return (id >= 0x3B00 && id < 0x3B00 + 216) || (id >= 0x3D80 && id < 0x3D80 + 108);
}
constexpr void PlayOddRowDecode(uint16_t id, uint16_t out_items[3], uint8_t* out_odd_pos) {
    constexpr uint8_t kPairs[6][2] = {{0, 1}, {0, 2}, {0, 3}, {1, 2}, {1, 3}, {2, 3}};
    const bool ext = id >= 0x3D80;
    const uint16_t v = static_cast<uint16_t>(ext ? (id - 0x3D80) : (id - 0x3B00));
    const uint8_t odd_pos = static_cast<uint8_t>(v % 3u);
    const uint8_t odd_choice = static_cast<uint8_t>((v / 3u) % 3u);
    const uint8_t pair_idx = static_cast<uint8_t>((v / 9u) % 6u);
    const uint8_t cat = static_cast<uint8_t>(ext ? (4u + (v / 54u) % 2u) : ((v / 54u) % 4u));
    const uint8_t odd_cat = ext ? static_cast<uint8_t>((cat + 1u + odd_choice) % 6u)
                                : static_cast<uint8_t>((cat + 1u + odd_choice) % 4u);
    const uint16_t odd_art = kOddCatArts[odd_cat][(pair_idx + odd_choice) % 4u];
    const uint16_t same[2] = {kOddCatArts[cat][kPairs[pair_idx][0]],
                              kOddCatArts[cat][kPairs[pair_idx][1]]};
    uint8_t si = 0;
    for (uint8_t k = 0; k < 3; ++k) out_items[k] = (k == odd_pos) ? odd_art : same[si++];
    if (out_odd_pos) *out_odd_pos = odd_pos;
}

// 4a. HalfMatch (0x3C00..0x3C3F): `motif` (0..19), `right_half` (false = left half + symmetry line,
//     true = matching right half).
constexpr uint8_t kHalfMatchMotifCount = 20;
constexpr uint16_t PlayHalfArt(uint8_t motif, bool right_half) {
    return static_cast<uint16_t>(0x3C00 | (right_half ? 0x20 : 0) | (motif & 0x1F));
}
constexpr bool PlayHalfArtValid(uint16_t id) {
    return id >= 0x3C00 && id < 0x3C40 && (id & 0x1F) < kHalfMatchMotifCount;
}

// 4b. SequenceNext strip (0x3C80..0x3CFF): 3-step story `story` (0..17) with step `hidden` (0..2)
//     masked by "?".
constexpr uint8_t kSeqStoryCount = 18;
constexpr uint16_t kSeqStoryArts[kSeqStoryCount][3] = {
    {558, 559, 560},  // 0: seed -> sprout -> flower
    {561, 562, 43},   // 1: whole egg -> cracked egg -> bird
    {21, 22, 23},     // 2: 1 block -> 2 blocks -> 3 blocks
    {401, 563, 564},  // 3: whole apple -> bitten apple -> apple core
    {565, 566, 567},  // 4: dirty hands -> soapy hands -> clean hands
    {568, 569, 570},  // 5: caterpillar -> cocoon -> butterfly
    {571, 572, 573},  // 6: 1 snowball -> 2 snowballs -> snowman
    {574, 575, 576},  // 7: empty cup -> half cup -> full cup
    {577, 578, 579},  // 8: small balloon -> medium balloon -> big balloon
    {580, 483, 581},  // 9: dark cloud -> rain -> rainbow
    // V21 extended causal & daily sequence stories (10..17):
    {481, 463, 513},  // 10: sun -> play -> moon
    {559, 560, 401},  // 11: sprout -> flower -> apple fruit
    {23, 24, 25},     // 12: 3 blocks -> 4 blocks -> 5 blocks
    {561, 562, 409},  // 13: egg -> cracked egg -> duckling
    {580, 483, 473},  // 14: dark cloud -> rain -> open umbrella
    {588, 599, 582},  // 15: fallen blocks -> tidy toy box -> happy face
    {565, 566, 401},  // 16: dirty hands -> wash with soap -> eat apple
    {464, 592, 462},  // 17: bath -> bedtime moon -> sleep
};
constexpr uint16_t PlaySeqStepArt(uint8_t story, uint8_t step) {
    return (story < kSeqStoryCount && step < 3) ? kSeqStoryArts[story][step] : 0;
}
constexpr uint16_t PlaySeqStripArt(uint8_t story, uint8_t hidden) {
    return static_cast<uint16_t>(0x3C80 | ((story & 0x1F) << 2) | (hidden & 3));
}
constexpr bool PlaySeqStripArtValid(uint16_t id) {
    return id >= 0x3C80 && id < 0x3D00 && ((id >> 2) & 0x1F) < kSeqStoryCount && (id & 3) < 3;
}

// 6. V21 Thinking Course level card badge (0x3E80..0x3EBF): level 1..12 + cleared flag.
constexpr uint16_t ThinkingLevelArt(uint8_t level_1based, bool cleared) {
    return static_cast<uint16_t>(0x3E80 | (cleared ? 0x20 : 0) | (level_1based & 0x1F));
}
constexpr bool ThinkingLevelArtValid(uint16_t id) {
    const uint8_t lvl = static_cast<uint8_t>(id & 0x1F);
    return id >= 0x3E80 && id < 0x3EC0 && lvl >= 1 && lvl <= 12;
}
constexpr uint8_t ThinkingLevelArtNumber(uint16_t id) { return static_cast<uint8_t>(id & 0x1F); }
constexpr bool ThinkingLevelArtCleared(uint16_t id) { return (id & 0x20) != 0; }

// 5. WhereIsIt spatial position (0x3D00..0x3DFF):
//    pos: 0 = on top (above), 1 = under (below), 2 = inside, 3 = left, 4 = right.
//    Cue card: 0x3D00 | pos. Scene card: 0x3D40 | (actor << 3) | pos (actor 0..4).
constexpr uint16_t PlayWhereCueArt(uint8_t pos) {
    return static_cast<uint16_t>(0x3D00 | (pos & 7));
}
constexpr uint16_t PlayWhereSceneArt(uint8_t pos, uint8_t actor) {
    return static_cast<uint16_t>(0x3D40 | ((actor & 7) << 3) | (pos & 7));
}
constexpr bool PlayWhereArtValid(uint16_t id) {
    if (id >= 0x3D00 && id < 0x3D05) return true;
    if (id >= 0x3D40 && id < 0x3D68) return ((id >> 3) & 7) < 5 && (id & 7) < 5;
    return false;
}

constexpr bool PlayArtV10CompositeValid(uint16_t id) {
    return PlayAddSubArtValid(id) || PlayBasketArtValid(id) || PlayOddRowArtValid(id) ||
           PlayHalfArtValid(id) || PlaySeqStripArtValid(id) || PlayWhereArtValid(id);
}

constexpr bool PlayArtValid(uint16_t id) {
    return PlayArtSimple(id) || PlayPatternArtValid(id) || PlaySpotArtValid(id) ||
           PlaySizedArtValid(id) || PlayRankArtValid(id) || PlayClockArtValid(id) ||
           PlayShadowArtValid(id) || PlayTreeArtValid(id) || PlayArrowArtValid(id) ||
           PlaySideArtValid(id) || PlayDiceArtValid(id) || PlayArtV10CompositeValid(id) ||
           ThinkingLevelArtValid(id);
}

static_assert(PlayArtValid(PlayAddSubArt(1, false, 1, 0)) &&
                  PlayArtValid(PlayAddSubArt(5, true, 2, 2)) &&
                  PlayArtValid(PlayAddSub10Art(6, false, 4)) &&
                  PlayArtValid(PlayAddSub10Art(10, true, 3)) &&
                  PlayArtValid(PlayBasketArt(6, 3)) &&
                  PlayArtValid(PlayBasketArt(10, 2)) &&
                  PlayArtValid(PlayOddRowArt(3, 5, 2, 2)) &&
                  PlayArtValid(PlayOddRowArt(5, 5, 2, 2)) &&
                  PlayArtValid(PlayHalfArt(19, false)) &&
                  PlayArtValid(PlayHalfArt(19, true)) &&
                  PlayArtValid(PlaySeqStripArt(17, 2)) &&
                  PlayArtValid(PlayWhereCueArt(4)) &&
                  PlayArtValid(PlayWhereSceneArt(4, 4)) &&
                  PlayArtValid(ThinkingLevelArt(6, true)),
              "V10/V21 composite PlayArt encodings valid across full domain");

constexpr size_t kMaxPlayCells = 30;  // up to 6x5 maze (V9 G2)

// How TuanTuan reacts in the question area. Right is the only reward
// (hearts, happy face) and only follows a correct dial answer.
enum class GameFeedback : uint8_t { None, Right, TryAgain, Reveal };

struct EnglishVisualSnap;

// SceneKind::Game contents (not packed into the scene word, like the
// parent menu). The question area (pet, question card, progress dots) is
// above SceneComposer::kGameRailTop, the answer cards and the highlight
// below it.
struct GameView {
    uint8_t round = 0;         // 1-based round of this session
    uint8_t rounds = 0;        // rounds in the session (progress dots)
    uint8_t option_count = 0;  // 2..3 answer cards
    uint8_t highlight = 0;     // 0-based card under the dial
    GameFeedback feedback = GameFeedback::None;
    uint16_t question_art = 0;  // GameArt id; 0 = Listen
    std::array<uint16_t, 3> options{};
    std::array<uint8_t, 3> option_stars{};  // V9 G2: 0..3 earned stars on play menu game cards
    // V4-07 motion games (0 = the V4-06 answer cards above).
    // 1 = tilt ball: the track under the line, `ball` rolls towards `hole`
    // (cells 0..kBallCells-1). 2 = peekaboo: `hidden` while the board lies
    // face down.
    uint8_t motion = 0;
    uint8_t ball = 0;
    uint8_t hole = 0;
    bool hidden = false;
    // V8 sound activities (sound_view.h): 0 = none; 1 parrot, 2 songs,
    // 3 tooth brushing, 4 hand washing. sa..sd are their small fields.
    uint8_t sound = 0;
    uint8_t sa = 0, sb = 0, sc = 0, sd = 0;
    // V8 non-card games (0 = none): 3 memory flip, 4 maze, 5 shake (dice /
    // tree, uses the answer cards once something fell), 6 wooden man,
    // 7 day and night. `cells` holds per-cell state: memory = face index
    // (low 5 bits) | 0x80 face up | 0x40 matched; maze = open-wall bits
    // (1 up, 2 right, 4 down, 8 left) of each cell, row by row.
    uint8_t play = 0;
    uint8_t cols = 0, rows = 0;
    std::array<uint8_t, kMaxPlayCells> cells{};
    uint8_t cursor = 0;  // memory: card under the dial
    uint8_t pos = 0;     // maze: where TuanTuan is
    uint8_t goal = 0;    // maze: where the carrot is
    uint8_t count = 0;   // wooden man: seconds held still so far
    bool night = false;  // day and night: the moon is up
    uint32_t result_frame = 0;  // board acknowledgement token for a course result
    // 500-word KEP1 English flashcard visual snapshot (owned by EnglishCardSession
    // 8-slot heap ring buffer; eng_token increments monotonically on every change).
    const EnglishVisualSnap* eng_snap = nullptr;
    uint32_t eng_token = 0;

    // Changes drawn below kGameRailTop.
    bool RailDiffers(const GameView& o) const {
        return option_count != o.option_count || highlight != o.highlight || options != o.options ||
               option_stars != o.option_stars ||
               motion != o.motion || ball != o.ball || hole != o.hole || hidden != o.hidden ||
               sound != o.sound || sa != o.sa || sb != o.sb || sc != o.sc || sd != o.sd ||
               eng_token != o.eng_token ||
               play != o.play || cols != o.cols || rows != o.rows || cells != o.cells ||
               cursor != o.cursor || pos != o.pos || goal != o.goal;
    }
    // Changes drawn above it.
    bool QuestionDiffers(const GameView& o) const {
        return round != o.round || rounds != o.rounds || feedback != o.feedback ||
               question_art != o.question_art || motion != o.motion || hidden != o.hidden ||
               sound != o.sound || sa != o.sa || sb != o.sb || sc != o.sc || sd != o.sd ||
               eng_token != o.eng_token ||
               count != o.count || night != o.night;
    }
    bool operator==(const GameView& o) const {
        return result_frame == o.result_frame && !RailDiffers(o) && !QuestionDiffers(o);
    }
    bool operator!=(const GameView& o) const { return !(*this == o); }
};

}  // namespace kid_app
