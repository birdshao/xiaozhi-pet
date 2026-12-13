#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/game_view.h"
#include "kid_app/mini_game.h"
#include "kid_app/server_sync.h"
#include "kid_app/sound_pack_reader.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

namespace kid_app {

// Categorized English Picture-Audio Flashcards + Per-Unit 3-Option Listen & Pick Quiz.
//
// Two seamless data layers:
//   1. TF-card KEP1 packs (/sdcard/english/*.kep, e.g. 15 categories / 500 words / 50 units
//      of 10 words, extensible indefinitely without reflashing firmware): each pack carries
//      OpenMoji-derived 1-bit hero (240x192) & card (144x112) illustrations, pre-rendered
//      22px bold Chinese bitmaps (zero firmware ROM glyph growth), and 24 kHz 4-bit IMA
//      ADPCM neural TTS clips.
//   2. Built-in 48-word / 6-category starter catalogue in ROM for offline / no-SD fallback.
//
// 4-mode navigation when opened via StartShelf():
//   CategorySelect -> UnitSelect (10 words/unit, auto-resume last unit) -> Browse -> Quiz.

enum class EnglishCategory : uint8_t {
    Animals = 0,
    Food = 1,
    Vehicles = 2,
    Daily = 3,
    Nature = 4,
    NumShape = 5,
};
constexpr size_t kEnglishCategoryCount = 6;
constexpr size_t kEnglishWordsPerCategory = 8;
constexpr size_t kEnglishTotalWords = kEnglishCategoryCount * kEnglishWordsPerCategory;
constexpr uint8_t kEnglishQuizCardIndex = static_cast<uint8_t>(kEnglishWordsPerCategory);

// Growth memory IDs (70..75, >= 40 so NVS ledger v5 star slots stay frozen).
constexpr uint16_t kEnglishBaseGameId = 70;
constexpr uint16_t EnglishGameId(EnglishCategory cat) {
    return static_cast<uint16_t>(kEnglishBaseGameId + static_cast<uint8_t>(cat));
}

// Dedicated artwork IDs for built-in English flashcard items not already in GameArt/PlayArt
// (range 260..265, strictly disjoint from MenuArt 201..209/250..255, ActionHint
// 210..249, and PlayArt 401..599).
enum class EnglishArt : uint16_t {
    Book = 260,
    Bed = 261,
    Cloud = 262,
    One = 263,
    Two = 264,
    Three = 265,
};
constexpr bool EnglishArtValid(uint16_t id) { return id >= 260 && id <= 265; }

// Virtual & KPS1 clip IDs:
//   1           : current KEP1 category intro clip ("Animals! 动物世界")
//   10..14      : session cues (quiz invite, right, try again, reveal, completed)
//   100..147    : built-in 48-word KPS1 pure English word + short phrase
//   200..247    : built-in 48-word KPS1 Chinese meaning
//   300..347    : built-in 48-word KPS1 Listen & Pick question
//   1000..1199  : active KEP1 word[0..199] pure English word + short phrase
//   2000..2199  : active KEP1 word[0..199] Chinese meaning
//   3000..3199  : active KEP1 word[0..199] Listen & Pick question
constexpr uint16_t kEngKepClipIntro = 1;
constexpr uint16_t kEngClipQuizInvite = 10;
constexpr uint16_t kEngClipQuizRight = 11;
constexpr uint16_t kEngClipQuizTryAgain = 12;
constexpr uint16_t kEngClipQuizReveal = 13;
constexpr uint16_t kEngClipQuizDone = 14;
constexpr uint16_t kEngClipEnBase = 100;
constexpr uint16_t kEngClipZhBase = 200;
constexpr uint16_t kEngClipQuizBase = 300;
constexpr uint16_t kEngKepClipEnBase = 1000;
constexpr uint16_t kEngKepClipZhBase = 2000;
constexpr uint16_t kEngKepClipQuizBase = 3000;
constexpr const char* kEnglishSoundPackName = "english_cards.kps";
constexpr const char* kEnglishSoundPackId = "english_cards";

// ---- KEP1 Binary Format Constants ----
constexpr uint16_t kKepVersion = 1;
constexpr uint16_t kKepCodecPcm16 = 0;
constexpr uint16_t kKepCodecImaAdpcm = 1;
constexpr uint16_t kKepMaxWords = 200;
constexpr uint8_t kKepWordsPerUnit = 10;
constexpr size_t kMaxEnglishDecks = 24;
constexpr uint32_t kKepMaxPackBytes = 16u * 1024u * 1024u;

constexpr int kKepTitleZhW = 160;
constexpr int kKepTitleZhH = 24;
constexpr size_t kKepTitleZhBytes = (kKepTitleZhW / 8) * kKepTitleZhH;  // 480

constexpr int kKepWordZhW = 192;
constexpr int kKepWordZhH = 24;
constexpr size_t kKepWordZhBytes = (kKepWordZhW / 8) * kKepWordZhH;  // 576

constexpr int kKepHeroW = 240;
constexpr int kKepHeroH = 192;
constexpr size_t kKepHeroBytes = (kKepHeroW / 8) * kKepHeroH;  // 5760

constexpr int kKepCardW = 144;
constexpr int kKepCardH = 112;
constexpr size_t kKepCardBytes = (kKepCardW / 8) * kKepCardH;  // 2016

constexpr size_t kKepWordArtBytes = kKepHeroBytes + kKepCardBytes + kKepWordZhBytes;  // 8352
constexpr uint32_t kKepHeaderBytes = 64;
constexpr uint32_t kKepCatMetaBytes = 8384;
constexpr uint32_t kKepDirectoryOffset = kKepHeaderBytes + kKepCatMetaBytes;  // 8448
constexpr uint32_t kKepWordRecBytes = 128;

// View sub-modes encoded in GameView::sd when GameView::sound == kSoundEnglish.
// Browse = 0 preserves zero-initialized GameView backward compatibility.
enum class EnglishViewMode : uint8_t {
    Browse = 0,
    CategorySelect = 1,
    UnitSelect = 2,
    Quiz = 3,
};

enum class EnglishDeckKind : uint8_t {
    English = 0,
    Hanzi = 1,
    Poetry = 2,
};

inline EnglishDeckKind DeckKindFromSlug(const char* slug) {
    if (!slug) return EnglishDeckKind::English;
    if (std::strncmp(slug, "hanzi", 5) == 0) return EnglishDeckKind::Hanzi;
    if (std::strncmp(slug, "poetry", 6) == 0) return EnglishDeckKind::Poetry;
    return EnglishDeckKind::English;
}

enum class EnglishFollowState : uint8_t {
    Idle = 0,
    Recording = 1,
    PlayingCompare = 2,
};

struct EngAudioSlice {
    uint32_t offset = 0;
    uint32_t bytes = 0;
    uint32_t samples = 0;
    uint32_t crc32 = 0;
};

struct KepWordRecord {
    char word_en[24]{};
    char sub_en[40]{};
    uint16_t zh_w = 0;
    uint16_t flags = 0;
    uint32_t art_offset = 0;
    uint32_t art_crc32 = 0;
    EngAudioSlice en_clip{};
    EngAudioSlice zh_clip{};
    EngAudioSlice quiz_clip{};
};

// Self-contained IEEE 802.3 CRC32 helper (zero external link dependencies so
// sd_update.cc can validate KEP1 packages in every standalone host test).
inline uint32_t EnglishPackCrc32(const uint8_t* data, size_t len, uint32_t prior = 0) {
    uint32_t crc = ~prior;
    for (size_t i = 0; i < len; ++i) {
        crc ^= static_cast<uint32_t>(data[i]);
        for (int b = 0; b < 8; ++b) {
            crc = (crc & 1u) ? ((crc >> 1) ^ 0xEDB88320u) : (crc >> 1);
        }
    }
    return ~crc;
}

inline uint16_t KepReadLe16(const uint8_t* p) {
    return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
}

inline uint32_t KepReadLe32(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24);
}

inline EngAudioSlice KepReadSlice(const uint8_t* p) {
    return EngAudioSlice{KepReadLe32(p), KepReadLe32(p + 4), KepReadLe32(p + 8),
                         KepReadLe32(p + 12)};
}

// Validates KEP1 magic, header fields, directory CRC32, and payload slice bounds
// using only a tiny 256-byte stack buffer (safe on usb_update task stack).
inline bool ValidateEnglishPackHeader(StoryPackFile& file) {
    const uint64_t fsize = file.Size();
    if (fsize < kKepDirectoryOffset || fsize > kKepMaxPackBytes) return false;
    uint8_t hdr[kKepHeaderBytes];
    if (!file.ReadAt(0, hdr, sizeof(hdr))) return false;
    if (std::memcmp(hdr, "KEP1", 4) != 0) return false;
    const uint16_t version = KepReadLe16(hdr + 4);
    const uint16_t word_count = KepReadLe16(hdr + 8);
    const uint16_t codec = KepReadLe16(hdr + 10);
    if (version != kKepVersion || word_count == 0 || word_count > kKepMaxWords) return false;
    if (codec != kKepCodecPcm16 && codec != kKepCodecImaAdpcm) return false;

    const uint64_t table_bytes = static_cast<uint64_t>(word_count) * kKepWordRecBytes;
    const uint64_t table_end = static_cast<uint64_t>(kKepDirectoryOffset) + table_bytes;
    if (fsize < table_end) return false;

    // Stream CRC32 over [0..kKepDirectoryOffset-4) in 256-byte chunks and check title_zh_w.
    uint8_t chunk[256];
    uint32_t crc = 0;
    uint32_t pos = 0;
    const uint32_t pre_crc_end = kKepDirectoryOffset - 4;
    while (pos < pre_crc_end) {
        const size_t want = (pre_crc_end - pos < sizeof(chunk)) ? (pre_crc_end - pos) : sizeof(chunk);
        if (!file.ReadAt(pos, chunk, want)) return false;
        if (pos == kKepHeaderBytes && KepReadLe16(chunk) > kKepTitleZhW) return false;
        crc = EnglishPackCrc32(chunk, want, crc);
        pos += static_cast<uint32_t>(want);
    }
    uint8_t stored_crc_buf[4];
    if (!file.ReadAt(pre_crc_end, stored_crc_buf, 4)) return false;
    const uint32_t stored_crc = KepReadLe32(stored_crc_buf);

    auto slice_ok = [&](const EngAudioSlice& s) -> bool {
        if (s.bytes == 0 && s.samples == 0) return true;
        if (s.bytes == 0 || s.samples == 0) return false;
        if (codec == kKepCodecImaAdpcm && s.bytes < 4) return false;
        if (s.offset < table_end) return false;
        return static_cast<uint64_t>(s.offset) + s.bytes <= fsize;
    };

    // Check category intro + 5 cue slices at offset 64 + 4 + 480 + 5760 + 2016 = 8324.
    uint8_t cues_buf[6 * 16];
    if (!file.ReadAt(8324, cues_buf, sizeof(cues_buf))) return false;
    for (int i = 0; i < 6; ++i) {
        if (!slice_ok(KepReadSlice(cues_buf + i * 16))) return false;
    }

    // Stream CRC32 over Word Table and validate every word's art & audio bounds.
    uint8_t rec[kKepWordRecBytes];
    for (uint16_t i = 0; i < word_count; ++i) {
        const uint32_t off = kKepDirectoryOffset + static_cast<uint32_t>(i) * kKepWordRecBytes;
        if (!file.ReadAt(off, rec, sizeof(rec))) return false;
        crc = EnglishPackCrc32(rec, sizeof(rec), crc);
        if (KepReadLe16(rec + 64) > kKepWordZhW) return false;
        const uint32_t art_off = KepReadLe32(rec + 68);
        if (art_off < table_end || static_cast<uint64_t>(art_off) + kKepWordArtBytes > fsize) {
            return false;
        }
        if (!slice_ok(KepReadSlice(rec + 80)) || !slice_ok(KepReadSlice(rec + 96)) ||
            !slice_ok(KepReadSlice(rec + 112))) {
            return false;
        }
    }
    return crc == stored_crc;
}

// ---- Built-In 48-Word Starter Catalogue (Zero-SD Offline Fallback) ----

struct EnglishWordEntry {
    uint8_t global_index;   // 0..47
    EnglishCategory category;
    uint16_t art;           // GameArt / PlayArt / CareArt / EnglishArt
    const char* word_en;    // Display word, Title Case (e.g. "Apple", "Fire Truck")
    const char* phrase_en;  // Pure English child-friendly spoken script
    const char* word_zh;    // Short Chinese meaning (e.g. "苹果")
    const char* quiz_en;    // Spoken quiz prompt (e.g. "Where is the apple?")
    uint16_t en_clip_id;    // 100 + global_index
    uint16_t zh_clip_id;    // 200 + global_index
    uint16_t quiz_clip_id;  // 300 + global_index
};

constexpr uint16_t EngArtG(GameArt a) { return static_cast<uint16_t>(a); }
constexpr uint16_t EngArtP(PlayArt a) { return static_cast<uint16_t>(a); }
constexpr uint16_t EngArtC(CareArt a) { return static_cast<uint16_t>(a); }
constexpr uint16_t EngArtE(EnglishArt a) { return static_cast<uint16_t>(a); }

constexpr EnglishWordEntry MakeEnglishWord(uint8_t idx, EnglishCategory cat, uint16_t art,
                                           const char* en, const char* phrase, const char* zh,
                                           const char* quiz) {
    return EnglishWordEntry{
        idx,
        cat,
        art,
        en,
        phrase,
        zh,
        quiz,
        static_cast<uint16_t>(kEngClipEnBase + idx),
        static_cast<uint16_t>(kEngClipZhBase + idx),
        static_cast<uint16_t>(kEngClipQuizBase + idx),
    };
}

inline constexpr EnglishWordEntry kEnglishWords[kEnglishTotalWords] = {
    // 0. Animals (动物朋友)
    MakeEnglishWord(0, EnglishCategory::Animals, EngArtG(GameArt::Cat),
                    "Cat", "Cat! Meow, a cute little cat!", "小猫", "Where is the cat?"),
    MakeEnglishWord(1, EnglishCategory::Animals, EngArtG(GameArt::Dog),
                    "Dog", "Dog! Woof, a happy little dog!", "小狗", "Where is the dog?"),
    MakeEnglishWord(2, EnglishCategory::Animals, EngArtG(GameArt::Bird),
                    "Bird", "Bird! Tweet tweet, a singing bird!", "小鸟", "Where is the bird?"),
    MakeEnglishWord(3, EnglishCategory::Animals, EngArtG(GameArt::Fish),
                    "Fish", "Fish! Splash, a swimming little fish!", "小鱼", "Where is the fish?"),
    MakeEnglishWord(4, EnglishCategory::Animals, EngArtP(PlayArt::Rabbit),
                    "Rabbit", "Rabbit! Hop hop, a cute rabbit!", "兔子", "Where is the rabbit?"),
    MakeEnglishWord(5, EnglishCategory::Animals, EngArtP(PlayArt::Duck),
                    "Duck", "Duck! Quack quack, little duck!", "鸭子", "Where is the duck?"),
    MakeEnglishWord(6, EnglishCategory::Animals, EngArtP(PlayArt::Cow),
                    "Cow", "Cow! Moo, says the big cow!", "奶牛", "Where is the cow?"),
    MakeEnglishWord(7, EnglishCategory::Animals, EngArtP(PlayArt::Frog),
                    "Frog", "Frog! Ribbit, jumps the happy frog!", "青蛙", "Where is the frog?"),

    // 1. Food (美味食物)
    MakeEnglishWord(8, EnglishCategory::Food, EngArtP(PlayArt::Apple),
                    "Apple", "Apple! A sweet crunchy apple!", "苹果", "Where is the apple?"),
    MakeEnglishWord(9, EnglishCategory::Food, EngArtP(PlayArt::Banana),
                    "Banana", "Banana! A yummy curved banana!", "香蕉", "Where is the banana?"),
    MakeEnglishWord(10, EnglishCategory::Food, EngArtP(PlayArt::Grapes),
                    "Grapes", "Grapes! Sweet and juicy grapes!", "葡萄", "Where is the grapes?"),
    MakeEnglishWord(11, EnglishCategory::Food, EngArtP(PlayArt::Carrot),
                    "Carrot", "Carrot! A crunchy bunny carrot!", "胡萝卜", "Where is the carrot?"),
    MakeEnglishWord(12, EnglishCategory::Food, EngArtP(PlayArt::Cake),
                    "Cake", "Cake! A yummy birthday cake!", "蛋糕", "Where is the cake?"),
    MakeEnglishWord(13, EnglishCategory::Food, EngArtP(PlayArt::Bread),
                    "Bread", "Bread! Warm and soft bread!", "面包", "Where is the bread?"),
    MakeEnglishWord(14, EnglishCategory::Food, EngArtC(CareArt::Milk),
                    "Milk", "Milk! Drink your healthy milk!", "牛奶", "Where is the milk?"),
    MakeEnglishWord(15, EnglishCategory::Food, EngArtP(PlayArt::EggWhole),
                    "Egg", "Egg! A smooth little egg!", "鸡蛋", "Where is the egg?"),

    // 2. Vehicles (交通工具)
    MakeEnglishWord(16, EnglishCategory::Vehicles, EngArtP(PlayArt::VehCar),
                    "Car", "Car! Beep beep goes the car!", "小汽车", "Where is the car?"),
    MakeEnglishWord(17, EnglishCategory::Vehicles, EngArtP(PlayArt::VehBus),
                    "Bus", "Bus! The big bus goes to town!", "公交车", "Where is the bus?"),
    MakeEnglishWord(18, EnglishCategory::Vehicles, EngArtP(PlayArt::Train),
                    "Train", "Train! Choo choo goes the train!", "火车", "Where is the train?"),
    MakeEnglishWord(19, EnglishCategory::Vehicles, EngArtP(PlayArt::VehPlane),
                    "Plane", "Plane! Flying high in the sky!", "飞机", "Where is the plane?"),
    MakeEnglishWord(20, EnglishCategory::Vehicles, EngArtP(PlayArt::VehBoat),
                    "Boat", "Boat! Sailing on the water!", "小船", "Where is the boat?"),
    MakeEnglishWord(21, EnglishCategory::Vehicles, EngArtP(PlayArt::Bike),
                    "Bike", "Bike! Pedal your happy bike!", "自行车", "Where is the bike?"),
    MakeEnglishWord(22, EnglishCategory::Vehicles, EngArtP(PlayArt::FireTruck),
                    "Fire Truck", "Fire truck! Woo woo, here to help!", "消防车", "Where is the fire truck?"),
    MakeEnglishWord(23, EnglishCategory::Vehicles, EngArtP(PlayArt::Ambulance),
                    "Ambulance", "Ambulance! Beep boo, helping everyone!", "救护车", "Where is the ambulance?"),

    // 3. Daily (日常物品)
    MakeEnglishWord(24, EnglishCategory::Daily, EngArtP(PlayArt::Hat),
                    "Hat", "Hat! Put on your cozy hat!", "帽子", "Where is the hat?"),
    MakeEnglishWord(25, EnglishCategory::Daily, EngArtP(PlayArt::Shoe),
                    "Shoe", "Shoe! Put on your little shoe!", "鞋子", "Where is the shoe?"),
    MakeEnglishWord(26, EnglishCategory::Daily, EngArtP(PlayArt::Cup),
                    "Cup", "Cup! Sip water from your cup!", "杯子", "Where is the cup?"),
    MakeEnglishWord(27, EnglishCategory::Daily, EngArtP(PlayArt::Umbrella),
                    "Umbrella", "Umbrella! Open up on rainy days!", "雨伞", "Where is the umbrella?"),
    MakeEnglishWord(28, EnglishCategory::Daily, EngArtG(GameArt::BallBig),
                    "Ball", "Ball! Bounce the bouncy ball!", "皮球", "Where is the ball?"),
    MakeEnglishWord(29, EnglishCategory::Daily, EngArtP(PlayArt::InstBell),
                    "Bell", "Bell! Ding dong rings the bell!", "铃铛", "Where is the bell?"),
    MakeEnglishWord(30, EnglishCategory::Daily, EngArtE(EnglishArt::Book),
                    "Book", "Book! Open up a story book!", "书本", "Where is the book?"),
    MakeEnglishWord(31, EnglishCategory::Daily, EngArtE(EnglishArt::Bed),
                    "Bed", "Bed! Rest in your cozy bed!", "小床", "Where is the bed?"),

    // 4. Nature (自然天气)
    MakeEnglishWord(32, EnglishCategory::Nature, EngArtP(PlayArt::Sun),
                    "Sun", "Sun! Good morning, bright sun!", "太阳", "Where is the sun?"),
    MakeEnglishWord(33, EnglishCategory::Nature, EngArtP(PlayArt::Moon),
                    "Moon", "Moon! Good night, sleepy moon!", "月亮", "Where is the moon?"),
    MakeEnglishWord(34, EnglishCategory::Nature, EngArtG(GameArt::Star),
                    "Star", "Star! Twinkle twinkle, little star!", "星星", "Where is the star?"),
    MakeEnglishWord(35, EnglishCategory::Nature, EngArtE(EnglishArt::Cloud),
                    "Cloud", "Cloud! A fluffy cloud in the sky!", "云朵", "Where is the cloud?"),
    MakeEnglishWord(36, EnglishCategory::Nature, EngArtP(PlayArt::Rain),
                    "Rain", "Rain! Pitter patter falls the rain!", "下雨", "Where is the rain?"),
    MakeEnglishWord(37, EnglishCategory::Nature, EngArtP(PlayArt::Snow),
                    "Snow", "Snow! Soft little snowflakes!", "雪花", "Where is the snow?"),
    MakeEnglishWord(38, EnglishCategory::Nature, EngArtP(PlayArt::Flower),
                    "Flower", "Flower! A pretty blooming flower!", "花朵", "Where is the flower?"),
    MakeEnglishWord(39, EnglishCategory::Nature, EngArtP(PlayArt::Tree),
                    "Tree", "Tree! A tall and leafy tree!", "大树", "Where is the tree?"),

    // 5. Numbers & Shapes (数字形状)
    MakeEnglishWord(40, EnglishCategory::NumShape, EngArtE(EnglishArt::One),
                    "One", "One! Count with me, one!", "数字一", "Where is number one?"),
    MakeEnglishWord(41, EnglishCategory::NumShape, EngArtE(EnglishArt::Two),
                    "Two", "Two! Count with me, one, two!", "数字二", "Where is number two?"),
    MakeEnglishWord(42, EnglishCategory::NumShape, EngArtE(EnglishArt::Three),
                    "Three", "Three! Count with me, one, two, three!", "数字三", "Where is number three?"),
    MakeEnglishWord(43, EnglishCategory::NumShape, EngArtG(GameArt::Circle),
                    "Circle", "Circle! Round and round like a wheel!", "圆形", "Where is the circle?"),
    MakeEnglishWord(44, EnglishCategory::NumShape, EngArtG(GameArt::Square),
                    "Square", "Square! Four neat sides make a square!", "正方形", "Where is the square?"),
    MakeEnglishWord(45, EnglishCategory::NumShape, EngArtG(GameArt::Triangle),
                    "Triangle", "Triangle! Three pointy corners!", "三角形", "Where is the triangle?"),
    MakeEnglishWord(46, EnglishCategory::NumShape, EngArtG(GameArt::Heart),
                    "Heart", "Heart! A big loving heart!", "爱心", "Where is the heart?"),
    MakeEnglishWord(47, EnglishCategory::NumShape, EngArtP(PlayArt::Butterfly),
                    "Butterfly", "Butterfly! Flutter flutter, pretty butterfly!", "蝴蝶", "Where is the butterfly?"),
};

inline const char* EnglishCategoryName(EnglishCategory cat) {
    static constexpr const char* kNames[kEnglishCategoryCount] = {
        "animals", "food", "vehicles", "daily", "nature", "num_shape",
    };
    const auto i = static_cast<size_t>(cat);
    return i < kEnglishCategoryCount ? kNames[i] : "animals";
}

inline const char* EnglishCategoryTitleZh(EnglishCategory cat) {
    static constexpr const char* kTitles[kEnglishCategoryCount] = {
        "动物朋友", "美味食物", "交通工具", "日常物品", "自然天气", "数字形状",
    };
    const auto i = static_cast<size_t>(cat);
    return i < kEnglishCategoryCount ? kTitles[i] : "学英语";
}

inline const char* EnglishCategoryTitleEn(EnglishCategory cat) {
    static constexpr const char* kTitles[kEnglishCategoryCount] = {
        "Animals", "Food", "Vehicles", "Daily", "Nature", "Numbers",
    };
    const auto i = static_cast<size_t>(cat);
    return i < kEnglishCategoryCount ? kTitles[i] : "English";
}

inline EnglishCategory EnglishCategoryOfChoice(GameChoice choice) {
    if (!IsEnglishChoice(choice)) return EnglishCategory::Animals;
    return static_cast<EnglishCategory>(static_cast<uint8_t>(choice) -
                                        static_cast<uint8_t>(GameChoice::EngAnimals));
}

inline GameChoice ChoiceOfEnglishCategory(EnglishCategory cat) {
    const auto idx = static_cast<uint8_t>(cat);
    if (idx >= kEnglishCategoryCount) return GameChoice::EngAnimals;
    return static_cast<GameChoice>(static_cast<uint8_t>(GameChoice::EngAnimals) + idx);
}

inline const EnglishWordEntry* EnglishWordsInCategory(EnglishCategory cat, size_t* count) {
    const auto idx = static_cast<size_t>(cat);
    if (idx >= kEnglishCategoryCount) {
        if (count) *count = 0;
        return nullptr;
    }
    if (count) *count = kEnglishWordsPerCategory;
    return &kEnglishWords[idx * kEnglishWordsPerCategory];
}

inline const EnglishWordEntry* EnglishWordAt(EnglishCategory cat, uint8_t card_index) {
    const auto c = static_cast<size_t>(cat);
    if (c >= kEnglishCategoryCount || card_index >= kEnglishWordsPerCategory) return nullptr;
    return &kEnglishWords[c * kEnglishWordsPerCategory + card_index];
}

inline const EnglishWordEntry* EnglishWordByGlobalIndex(size_t global_index) {
    return global_index < kEnglishTotalWords ? &kEnglishWords[global_index] : nullptr;
}

// ---- Heap-Owned Visual Snapshot Passed Safely to SceneComposer::Render ----

struct EnglishCardThumb {
    bool present = false;
    bool starred = false;
    bool has_art_bits = false;
    bool has_zh_bits = false;
    uint16_t fallback_art = 0;
    uint16_t zh_w = 0;
    char top_ascii[16]{};
    char bot_ascii[20]{};
    char zh_fallback[24]{};
    uint8_t zh_bits[kKepTitleZhBytes]{};
    uint8_t art_bits[kKepCardBytes]{};
};

struct EnglishVisualSnap {
    EnglishViewMode view_mode = EnglishViewMode::Browse;
    uint8_t deck_kind = 0;      // 0=English, 1=Hanzi, 2=Poetry
    bool hero_present = false;
    bool has_hero_bits = false;
    bool has_title_zh_bits = false;
    bool has_word_zh_bits = false;
    bool is_quiz_card = false;
    bool zh_active = false;
    bool follow_allowed = false;
    bool follow_star_burst = false;
    EnglishFollowState follow_state = EnglishFollowState::Idle;
    uint16_t star_count = 0;
    uint16_t hero_fallback_art = 0;
    uint16_t title_zh_w = 0;
    uint16_t word_zh_w = 0;
    uint8_t deck_words = 0;     // 1..10 words in current unit
    uint8_t deck_cursor = 0;    // 0..deck_words (== deck_words is Quiz entry card)
    uint8_t rail_count = 0;     // 0..3 visible bottom cards
    uint8_t rail_highlight = 0; // 0..2 highlighted bottom card
    uint8_t quiz_round = 0;     // 1..3
    uint8_t quiz_rounds = 0;    // 3
    GameFeedback quiz_feedback = GameFeedback::None;
    char header_ascii[28]{};
    char title_zh_fallback[24]{};
    char hero_title_en[24]{};
    char hero_sub_en[40]{};
    char word_en[24]{};
    char sub_en[40]{};
    char word_zh_fallback[24]{};
    uint8_t title_zh_bits[kKepTitleZhBytes]{};
    uint8_t hero_bits[kKepHeroBytes]{};
    uint8_t word_zh_bits[kKepWordZhBytes]{};
    std::array<EnglishCardThumb, 3> rail_cards{};
};

// ---- KEP1 Pack Reader & Directory Scanner ----

struct EnglishDeckSummary {
    char pack_id[64]{};
    char slug[24]{};
    char title_en[24]{};
    uint16_t category_order = 0;
    uint16_t word_count = 0;
    uint8_t unit_count = 0;
    uint16_t title_zh_w = 0;
    uint8_t title_zh_bits[kKepTitleZhBytes]{};
    uint8_t cover_card_bits[kKepCardBytes]{};
    bool is_kep = false;
    bool is_review_deck = false;
    uint16_t fallback_art = 0;
    EnglishCategory fallback_cat = EnglishCategory::Animals;
};

struct ReviewWordRef {
    uint8_t source_deck_idx = 0;
    char source_file[80]{};
    char source_slug[24]{};
    uint16_t source_word_idx = 0;
    uint8_t mistake_count = 0;
};

class EnglishPackReader {
public:
    bool Open(StoryPackFile& file);
    void Close();
    bool Ready() const { return file_ != nullptr; }

    uint16_t CategoryOrder() const { return category_order_; }
    uint16_t WordCount() const { return static_cast<uint16_t>(words_.size()); }
    uint8_t UnitCount() const {
        return static_cast<uint8_t>((words_.size() + kKepWordsPerUnit - 1) / kKepWordsPerUnit);
    }
    uint16_t AudioCodec() const { return audio_codec_; }
    uint32_t Revision() const { return revision_; }
    const char* Slug() const { return slug_; }
    const char* TitleEn() const { return title_en_; }
    uint16_t TitleZhW() const { return title_zh_w_; }
    const uint8_t* TitleZhBits() const { return title_zh_bits_; }
    const uint8_t* CoverHeroBits() const { return cover_hero_bits_; }
    const uint8_t* CoverCardBits() const { return cover_card_bits_; }
    const EngAudioSlice& IntroClip() const { return intro_clip_; }
    const EngAudioSlice& CueClip(size_t i) const { return cue_clips_[i < 5 ? i : 0]; }
    const KepWordRecord* Word(size_t i) const { return i < words_.size() ? &words_[i] : nullptr; }

    bool ReadWordVisual(size_t word_idx, uint8_t* hero_out /* 5760 */,
                        uint8_t* card_out /* 2016 */, uint8_t* zh_out /* 576 */);
    bool ReadWordCardArt(size_t word_idx, uint8_t* card_out /* 2016 */);
    bool ReadAudioBytes(const EngAudioSlice& slice, uint32_t rel_offset, void* out, size_t bytes);
    bool VerifyAudioSlice(const EngAudioSlice& slice);

private:
    StoryPackFile* file_ = nullptr;
    uint16_t category_order_ = 0;
    uint16_t audio_codec_ = kKepCodecImaAdpcm;
    uint32_t revision_ = 0;
    char slug_[24]{};
    char title_en_[24]{};
    uint16_t title_zh_w_ = 0;
    uint8_t title_zh_bits_[kKepTitleZhBytes]{};
    uint8_t cover_hero_bits_[kKepHeroBytes]{};
    uint8_t cover_card_bits_[kKepCardBytes]{};
    EngAudioSlice intro_clip_{};
    std::array<EngAudioSlice, 5> cue_clips_{};
    std::vector<KepWordRecord> words_;
};

// Scans `<dir>/*.kep` for valid KEP1 packs, sorted by (category_order, pack_id).
size_t ScanEnglishDecks(const char* dir, std::vector<EnglishDeckSummary>* out);

// Unified cross-deck progress breakdown (English / Hanzi / Poetry) + star motivation.
struct EnglishProgressSummary {
    uint16_t english_learned = 0;
    uint16_t hanzi_learned = 0;
    uint16_t poetry_learned = 0;
    uint16_t units_done = 0;
    uint16_t stars = 0;
};

// Lightweight TF-card unit progress store (/sdcard/english/progress.dat + RAM cache).
// Never touches PetAtomicLedger (kBytes == 1924 stays frozen).
class EnglishProgressStore {
public:
    static constexpr size_t kMaxSlugs = 32;
    static constexpr size_t kMaxReviewWords = 32;

    struct Entry {
        char slug[24]{};
        uint8_t last_unit = 0;
        uint32_t completed_mask = 0;
    };

    struct ReviewEntry {
        char slug[24]{};
        uint16_t word_idx = 0;
        uint8_t mistake_count = 0;
        uint8_t rank = 0;  // bumped on study/mistake for recency
    };

    bool Load(const char* dir);
    bool Save(const char* dir) const;
    void Clear();

    uint8_t LastUnit(const char* slug) const;
    uint32_t CompletedMask(const char* slug) const;
    uint8_t CompletedCount(const char* slug, uint8_t unit_count) const;
    void SetLastUnit(const char* slug, uint8_t unit);
    void MarkUnitCompleted(const char* slug, uint8_t unit, uint8_t unit_count);

    void RecordStudied(const char* slug, uint16_t word_idx);
    void RecordMistake(const char* slug, uint16_t word_idx);
    void ResolveMistake(const char* slug, uint16_t word_idx);
    uint8_t MistakeCount(const char* slug, uint16_t word_idx) const;
    size_t EntryCount() const { return count_; }
    const Entry* EntryAt(size_t i) const { return i < count_ ? &entries_[i] : nullptr; }
    size_t ReviewWordCount() const { return review_count_; }
    const ReviewEntry* ReviewAt(size_t i) const {
        return i < review_count_ ? &review_entries_[i] : nullptr;
    }
    size_t CollectReviewWords(const std::vector<EnglishDeckSummary>& decks, ReviewWordRef* out,
                              size_t max_out) const;
    EnglishProgressSummary Summarize(uint16_t words_per_unit = kKepWordsPerUnit) const;

private:
    int FindIndex(const char* slug) const;
    int EnsureIndex(const char* slug);
    int FindReviewIndex(const char* slug, uint16_t word_idx) const;
    int EnsureReviewIndex(const char* slug, uint16_t word_idx, bool allow_evict_mistake);
    void TouchReviewRank(int idx);

    std::array<Entry, kMaxSlugs> entries_{};
    size_t count_ = 0;
    std::array<ReviewEntry, kMaxReviewWords> review_entries_{};
    size_t review_count_ = 0;
};

// Builds a compact EnglishSyncSummary for parent-panel server upload using
// < 512 B stack and zero heap (reads only 64 B headers and 24 B word_en fields
// from `<dir>/*.kep`, or falls back to the 48 built-in ROM words).
void BuildEnglishSyncSummary(const char* dir, const EnglishProgressStore& store,
                             EnglishSyncSummary* out);

// ---- Unified Audio Clip Handle (KEP1 IMA-ADPCM / KEP1 PCM16 / KPS1 / Synth) ----

class EnglishCardClip {
public:
    enum class Source : uint8_t { None = 0, Pack = 1, Synth = 2, KepAdpcm = 3, KepPcm = 4 };

    Source source = Source::None;
    size_t samples = 0;
    size_t Copy(size_t offset, int16_t* out, size_t max);

private:
    friend bool LoadEnglishCardClip(uint16_t clip_id, SoundPackReader* pack,
                                    EnglishPackReader* kep, EnglishCardClip* out);
    bool ResetAdpcm();

    uint16_t clip_id_ = 0;
    SoundPackReader* pack_ = nullptr;
    SoundClipInfo info_{};
    EnglishPackReader* kep_ = nullptr;
    EngAudioSlice kep_slice_{};
    // Streaming IMA ADPCM decoder state
    size_t adpcm_pos_ = 0;
    int32_t adpcm_predictor_ = 0;
    int32_t adpcm_step_index_ = 0;
    uint32_t adpcm_byte_pos_ = 0;
    bool adpcm_high_nibble_ = false;
    uint8_t adpcm_cur_byte_ = 0;
};

bool LoadEnglishCardClip(uint16_t clip_id, SoundPackReader* pack, EnglishPackReader* kep,
                         EnglishCardClip* out);
inline bool LoadEnglishCardClip(uint16_t clip_id, SoundPackReader* pack, EnglishCardClip* out) {
    return LoadEnglishCardClip(clip_id, pack, nullptr, out);
}
const char* EnglishClipSourceName(EnglishCardClip::Source source);

struct EnglishCardOutput {
    bool redraw = false;
    uint16_t play_clip = 0;     // Virtual clip ID (1, 10..14, 100..347, 1000..3199), 0 = none
    uint16_t tone_clip = 0;     // Built-in game tone (card tick / right chime), 0 = none
    bool clip_after_tone = false;
    bool stop_audio = false;    // Cancel any in-flight English audio before starting new
    bool right = false;         // Correct answer in quiz mode
    bool quiz_completed = false;// Finished the 3-round unit quiz
    bool finished = false;      // Session over (return to Play menu or Home)
    bool start_follow_playback = false;  // Play recorded child audio then play_clip model
};

class EnglishCardSession {
public:
    static constexpr uint8_t kQuizRounds = 3;
    static constexpr uint8_t kMaxTries = GameSession::kMaxTries;
    static constexpr uint32_t kRightMs = 2400;
    static constexpr uint32_t kRevealMs = 3200;
    static constexpr uint32_t kRepeatPromptMs = 10000;
    static constexpr uint32_t kIntroSettleMs = 320;
    static constexpr uint32_t kIdleExitMs = 90000;
    static constexpr size_t kSnapRingSize = 8;

    enum class Mode : uint8_t {
        Idle = 0,
        Browse = 1,
        Quiz = 2,
        Done = 3,
        CategorySelect = 4,
        UnitSelect = 5,
    };

    // Legacy single-category offline entry (preserves existing tests & API).
    bool Start(EnglishCategory category, uint32_t seed, uint32_t now_ms, EnglishCardOutput* out);
    // 500-word TF-card shelf entry (scans <english_dir>/*.kep; falls back to 6 built-in categories).
    bool StartShelf(const char* english_dir, EnglishProgressStore* progress, uint32_t seed,
                    uint32_t now_ms, EnglishCardOutput* out);
    // Opens the first non-review deck whose slug starts with slug_prefix directly;
    // falls back gracefully to the shelf if no deck matches.
    bool StartWithSlugPrefix(const char* english_dir, EnglishProgressStore* progress,
                             const char* slug_prefix, uint32_t seed, uint32_t now_ms,
                             EnglishCardOutput* out);
    void ClosePack();

    EnglishCardOutput Input(GameInput input, uint32_t now_ms);
    // V25/V26 zero-button voice helpers: pick rail slot 0..5, page jump, replay clip, or launch quiz.
    EnglishCardOutput PickVisibleOption(uint8_t slot, uint32_t now_ms);
    EnglishCardOutput PageStep(int delta, uint32_t now_ms);
    EnglishCardOutput ReplayCurrent(uint32_t now_ms);
    EnglishCardOutput StartQuizNow(uint32_t now_ms);
    EnglishCardOutput Tick(uint32_t now_ms);
    void Interrupt();

    void SetFollowReadAllowed(bool allowed);
    bool FollowReadAllowed() const { return follow_allowed_; }
    bool CanFollowRead() const;
    EnglishFollowState FollowState() const { return follow_state_; }
    EnglishCardOutput BeginFollowRecord(uint32_t now_ms);
    EnglishCardOutput EndFollowRecord(uint32_t recorded_ms, uint32_t now_ms);
    EnglishCardOutput FinishFollowPlayback(uint32_t now_ms);

    bool Active() const {
        return mode_ == Mode::CategorySelect || mode_ == Mode::UnitSelect ||
               mode_ == Mode::Browse || mode_ == Mode::Quiz;
    }
    Mode CurrentMode() const { return mode_; }
    EnglishCategory Category() const { return category_; }
    const char* ActiveSlug() const;
    bool IsReviewDeck() const;
    size_t ReviewWordCount() const { return review_words_.size(); }
    uint8_t DeckCount() const { return static_cast<uint8_t>(decks_.size()); }
    uint8_t DeckIndex() const { return deck_idx_; }
    uint8_t UnitIndex() const { return unit_idx_; }
    uint8_t UnitCount() const { return unit_count_; }
    uint8_t UnitWordCount() const { return unit_words_; }
    uint8_t CardIndex() const { return card_index_; }
    bool ZhHighlighted() const { return zh_shown_; }
    bool UsingKepPack() const { return open_pack_ && open_pack_->Ready(); }
    EnglishPackReader* ActivePack() { return (open_pack_ && open_pack_->Ready()) ? open_pack_.get() : nullptr; }
    uint16_t SessionStars() const { return session_stars_; }
    EnglishProgressSummary ProgressSummary() const;

    GameView View() const;
    const GameResult& Result() const { return result_; }

private:
    enum class QuizPhase : uint8_t { Asking, Right, Reveal };
    struct QuizRound {
        uint8_t target_word = 0;  // 0..unit_words_-1 within current unit
        uint8_t correct_slot = 0; // 0..2
        std::array<uint8_t, 3> option_words{};
    };

    static bool Reached(uint32_t now_ms, uint32_t at_ms) {
        return static_cast<int32_t>(now_ms - at_ms) >= 0;
    }
    uint32_t NextRng();
    void EnsureSnapRing();
    bool OpenPackFile(const char* pack_id);
    bool OpenDeckPack(uint8_t deck_idx);
    bool EnsureWordPackOpen(uint8_t unit_local_idx);
    void FlushProgress();
    void EnterCategorySelect(uint32_t now_ms, EnglishCardOutput* out);
    void EnterUnitSelect(uint32_t now_ms, EnglishCardOutput* out);
    void EnterBrowseUnit(uint8_t unit_idx, uint32_t now_ms, EnglishCardOutput* out);
    void StartQuiz(uint32_t now_ms, EnglishCardOutput* out);
    void BeginQuizRound(uint32_t now_ms, EnglishCardOutput* out);
    void Finish(GameEnd end, EnglishCardOutput* out);
    void PublishSnap();

    const char* ActiveWordSlug(uint8_t unit_local_idx) const;
    uint16_t ActiveWordIndex(uint8_t unit_local_idx) const;
    uint16_t WordEnClipId(uint8_t unit_local_idx) const;
    uint16_t WordZhClipId(uint8_t unit_local_idx) const;
    uint16_t WordQuizClipId(uint8_t unit_local_idx) const;

    Mode mode_ = Mode::Idle;
    bool shelf_mode_ = false;
    EnglishCategory category_ = EnglishCategory::Animals;

    // Shelf & KEP1 state
    char english_dir_[160]{};
    EnglishProgressStore* progress_ = nullptr;
    EnglishProgressStore local_progress_{};
    bool progress_dirty_ = false;
    std::vector<EnglishDeckSummary> decks_;
    std::vector<ReviewWordRef> review_words_;
    uint8_t deck_idx_ = 0;
    uint8_t unit_idx_ = 0;
    uint8_t unit_count_ = 1;
    uint8_t unit_words_ = kEnglishWordsPerCategory;
    std::unique_ptr<SoundPackFilePort> open_file_;
    std::unique_ptr<EnglishPackReader> open_pack_;
    int opened_deck_idx_ = -1;
    char opened_file_name_[80]{};
    bool intro_pending_ = false;
    uint32_t intro_due_ms_ = 0;

    // Browse & Follow-Read state
    uint8_t card_index_ = 0;  // 0..unit_words_-1 word cards, unit_words_ = Quiz entry card
    bool zh_shown_ = false;
    bool follow_allowed_ = false;
    EnglishFollowState follow_state_ = EnglishFollowState::Idle;
    uint32_t follow_until_ms_ = 0;
    uint16_t session_stars_ = 0;
    uint32_t rng_ = 1;
    uint32_t last_input_ms_ = 0;

    // Quiz state
    std::array<QuizRound, kQuizRounds> quiz_rounds_{};
    uint8_t quiz_round_count_ = kQuizRounds;
    uint8_t quiz_round_idx_ = 0;
    QuizPhase quiz_phase_ = QuizPhase::Asking;
    GameFeedback quiz_feedback_ = GameFeedback::None;
    IconChoice quiz_choice_;
    uint8_t quiz_tries_ = 0;
    bool quiz_repeated_ = false;
    uint32_t phase_until_ms_ = 0;
    GameResult result_{};

    // Thread-safe 8-slot heap visual snapshot ring
    std::unique_ptr<EnglishVisualSnap[]> snap_ring_;
    const EnglishVisualSnap* cur_snap_ = nullptr;
    uint32_t snap_seq_ = 0;
};

}  // namespace kid_app
