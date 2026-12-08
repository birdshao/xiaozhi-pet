#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/game_view.h"
#include "kid_app/mini_game.h"
#include "kid_app/sound_pack_reader.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// Categorized English Picture-Audio Flashcards + Per-Category 3-Option
// Listen & Pick Quiz.
//
// Entry: ActivityCategory::English ("学英语") on the level-1 Play menu, with
// 6 black-and-white-friendly categories (GameChoice 64..69, memory IDs 70..75
// so StarSlotOfGameId returns -1 and frozen 1924 B PetAtomicLedger v5 stays
// untouched).
//
// Controls inside a category:
//   - Browse mode (cards 0..7 = 8 words, card 8 = "Quiz!" entry, wrap-around):
//       * Dial Up/Down: flip card (auto-plays Pure English word + short phrase).
//       * Dial Short Press on word card: toggles Chinese meaning highlight &
//         reads Chinese meaning; pressing again replays Pure English.
//       * Dial Short Press on card 8 ("Quiz!"): starts the 3-round Listen &
//         Pick mini-quiz for this category.
//       * Dial Long Press: returns cleanly to the 6-category English menu.
//   - Quiz mode (3 rounds x 3 oversized picture cards):
//       * Speaks "Where is the <word>?" (English audio), Up/Down moves card
//         highlight, Short Press answers, Long Press returns to Browse mode.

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

// Dedicated artwork IDs for English flashcard items not already in GameArt/PlayArt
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

// KPS1 clip IDs inside /sdcard/sounds/english_cards.kps:
//   10..14   : session cues (quiz invite, right, try again, reveal, completed)
//   100..147 : pure English word + short playful phrase (auto-play on arrival)
//   200..247 : Chinese meaning (on Dial Short Press)
//   300..347 : English Listen & Pick question ("Where is the <word>?")
constexpr uint16_t kEngClipQuizInvite = 10;
constexpr uint16_t kEngClipQuizRight = 11;
constexpr uint16_t kEngClipQuizTryAgain = 12;
constexpr uint16_t kEngClipQuizReveal = 13;
constexpr uint16_t kEngClipQuizDone = 14;
constexpr uint16_t kEngClipEnBase = 100;
constexpr uint16_t kEngClipZhBase = 200;
constexpr uint16_t kEngClipQuizBase = 300;
constexpr const char* kEnglishSoundPackName = "english_cards.kps";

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

// Header-only vocabulary table (mirrors activity_list.h so scene_model.cc links
// standalone without adding english_cards.cc to every host test build line).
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

// Unified audio handle for /sdcard/sounds/english_cards.kps with gentle offline
// marimba/chime synthesis fallback when no SD pack is present.
class EnglishCardClip {
public:
    enum class Source : uint8_t { None = 0, Pack = 1, Synth = 2 };

    Source source = Source::None;
    size_t samples = 0;
    size_t Copy(size_t offset, int16_t* out, size_t max);

private:
    friend bool LoadEnglishCardClip(uint16_t clip_id, SoundPackReader* pack, EnglishCardClip* out);
    uint16_t clip_id_ = 0;
    SoundPackReader* pack_ = nullptr;
    SoundClipInfo info_{};
};

bool LoadEnglishCardClip(uint16_t clip_id, SoundPackReader* pack, EnglishCardClip* out);
const char* EnglishClipSourceName(EnglishCardClip::Source source);

struct EnglishCardOutput {
    bool redraw = false;
    uint16_t play_clip = 0;     // Clip ID in english_cards.kps (or synth fallback), 0 = none
    uint16_t tone_clip = 0;     // Built-in game tone (card tick / right chime), 0 = none
    bool clip_after_tone = false;
    bool stop_audio = false;    // Cancel any in-flight English audio before starting new
    bool right = false;         // Correct answer in quiz mode
    bool quiz_completed = false;// Finished the 3-round category quiz
    bool finished = false;      // Session over (return to English category menu or Home)
};

class EnglishCardSession {
public:
    static constexpr uint8_t kQuizRounds = 3;
    static constexpr uint8_t kMaxTries = GameSession::kMaxTries;
    static constexpr uint32_t kRightMs = 2400;
    static constexpr uint32_t kRevealMs = 3200;
    static constexpr uint32_t kRepeatPromptMs = 10000;
    static constexpr uint32_t kIdleExitMs = 90000;

    enum class Mode : uint8_t { Idle = 0, Browse = 1, Quiz = 2, Done = 3 };

    bool Start(EnglishCategory category, uint32_t seed, uint32_t now_ms, EnglishCardOutput* out);
    EnglishCardOutput Input(GameInput input, uint32_t now_ms);
    EnglishCardOutput Tick(uint32_t now_ms);
    void Interrupt();

    bool Active() const { return mode_ == Mode::Browse || mode_ == Mode::Quiz; }
    Mode CurrentMode() const { return mode_; }
    EnglishCategory Category() const { return category_; }
    uint8_t CardIndex() const { return card_index_; }
    bool ZhHighlighted() const { return zh_shown_; }
    GameView View() const;
    const GameResult& Result() const { return result_; }

private:
    enum class QuizPhase : uint8_t { Asking, Right, Reveal };
    struct QuizRound {
        uint8_t target_word = 0;  // 0..7 within category
        uint8_t correct_slot = 0; // 0..2
        std::array<uint8_t, 3> option_words{};
    };

    static bool Reached(uint32_t now_ms, uint32_t at_ms) {
        return static_cast<int32_t>(now_ms - at_ms) >= 0;
    }
    uint32_t NextRng();
    void StartQuiz(uint32_t now_ms, EnglishCardOutput* out);
    void BeginQuizRound(uint32_t now_ms, EnglishCardOutput* out);
    void Finish(GameEnd end, EnglishCardOutput* out);

    Mode mode_ = Mode::Idle;
    EnglishCategory category_ = EnglishCategory::Animals;
    uint8_t card_index_ = 0;  // 0..7 word cards, 8 = Quiz Challenge entry card
    bool zh_shown_ = false;
    uint32_t rng_ = 1;
    uint32_t last_input_ms_ = 0;

    // Quiz state
    std::array<QuizRound, kQuizRounds> quiz_rounds_{};
    uint8_t quiz_round_idx_ = 0;
    QuizPhase quiz_phase_ = QuizPhase::Asking;
    GameFeedback quiz_feedback_ = GameFeedback::None;
    IconChoice quiz_choice_;
    uint8_t quiz_tries_ = 0;
    bool quiz_repeated_ = false;
    uint32_t phase_until_ms_ = 0;
    GameResult result_{};
};

}  // namespace kid_app
