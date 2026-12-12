#include "kid_app/action_guide.h"

#include "kid_app/activity_list.h"
#include "kid_app/book_reader.h"
#include "kid_app/care_view.h"
#include "kid_app/scene_model.h"
#include "kid_app/selftest_clock.h"
#include "kid_app/sound_view.h"
#include "kid_app/wav_clip.h"

#include <algorithm>
#include <cmath>
#include <cstring>

namespace kid_app {
namespace {

using H = ActionHint;
using K = GuidePhraseKind;

// Single source of truth for the 19 child-friendly Mandarin operation guide
// phrases (KPS1 clip ids 750..799). Read by tools/guide_phrases.py to build
// the adult audition checklist and draft manifest (approved = false by default).
constexpr GuidePhrase kGuidePhraseTable[] = {
    {kGuideClipDialSelectPress, H::DialSelectPress, K::FirstEntry, "first_dial_select",
     "上下拨一拨，选好轻轻按一下。"},
    {kGuideClipDialPressHoldBack, H::DialPressHoldBack, K::FirstEntry, "first_dial_hold_back",
     "上下挑一挑，按一下进去，长按回家。"},
    {kGuideClipBootTalk, H::BootTalk, K::FirstEntry, "first_boot_talk",
     "想和团团说话，按一下旁边的小圆键。"},
    {kGuideClipHoldDialRecord, H::HoldDialRecord, K::FirstEntry, "first_hold_record",
     "按住中间说话，松手听团团学你。"},
    {kGuideClipPressToStart, H::PressToStart, K::FirstEntry, "first_press_start",
     "准备好了吗？按一下中间试试吧。"},
    {kGuideClipTiltBoard, H::TiltBoard, K::FirstEntry, "first_tilt_board",
     "慢慢左右歪一歪，帮团团走过去吧。"},
    {kGuideClipShakeGentle, H::ShakeGentle, K::FirstEntry, "first_shake_gentle",
     "轻轻摇一摇团团，看看掉下什么。"},
    {kGuideClipFlipFaceDown, H::FlipFaceDown, K::FirstEntry, "first_flip_down",
     "把团团翻过来趴好，躲猫猫喽。"},
    {kGuideClipFlipFaceUp, H::FlipFaceUp, K::FirstEntry, "first_flip_up",
     "好啦，把团团翻回来面对你吧。"},
    {kGuideClipMicBlow, H::MicBlow, K::FirstEntry, "first_mic_blow",
     "对着小孔呼，轻轻吹一口气吧。"},
    {kGuideClipMicClap, H::MicClap, K::FirstEntry, "first_mic_clap",
     "仔细听节奏，跟着拍拍小手吧。"},
    {kGuideClipCorrectTilt, H::TiltBoard, K::WrongInput, "correct_tilt",
     "不用按啦，把团团轻轻歪一歪就好。"},
    {kGuideClipCorrectShake, H::ShakeGentle, K::WrongInput, "correct_shake",
     "不用转啦，轻轻摇一摇团团试试看。"},
    {kGuideClipCorrectFlipDown, H::FlipFaceDown, K::WrongInput, "correct_flip_down",
     "不用按啦，把团团翻过来趴下吧。"},
    {kGuideClipCorrectFlipUp, H::FlipFaceUp, K::WrongInput, "correct_flip_up",
     "把团团翻回来，就能看见团团啦。"},
    {kGuideClipCorrectBlow, H::MicBlow, K::WrongInput, "correct_mic_blow",
     "不用按啦，用小嘴呼，吹一口气。"},
    {kGuideClipCorrectClap, H::MicClap, K::WrongInput, "correct_mic_clap",
     "不用按啦，拍拍小手跟团团一起玩。"},
    {kGuideClipIdleSelect, H::DialPressHoldBack, K::IdleRemind, "idle_select_card",
     "上下挑一张喜欢的图，按一下开始吧。"},
    {kGuideClipIdleShelf, H::DialPressHoldBack, K::IdleRemind, "idle_pick_book",
     "挑一本想看的书，按一下翻开吧。"},
};

constexpr size_t kGuidePhraseCount = sizeof(kGuidePhraseTable) / sizeof(kGuidePhraseTable[0]);
static_assert(kGuidePhraseCount >= 16 && kGuidePhraseCount <= 20, "16..20 guide phrases");

// Single source of truth for V10+ spoken menu/card/book/wish/praise prompts
// (KPS1 clip ids 800..949). Parsed by tools/menu_prompts.py.
constexpr MenuPromptPhrase kMenuPromptTable[] = {
    {kMenuClipCatToday, "cat_today", "今日推荐"},
    {kMenuClipCatBrain, "cat_brain", "思维课"},
    {kMenuClipCatMove, "cat_move", "动一动"},
    {kMenuClipCatSound, "cat_sound", "听声音"},
    {kMenuClipCatCourses, "cat_courses", "小课堂"},
    {kMenuClipResultReplay, "result_replay", "再玩一次"},
    {kMenuClipResultHome, "result_home", "回团团家"},
    {kMenuClipCatEnglish, "cat_english", "学英语"},
    {811, "game_quiz", "综合思维挑战"},
    {812, "game_ball", "滚小球"},
    {813, "game_peekaboo", "躲猫猫"},
    {814, "game_candle", "吹蜡烛"},
    {815, "game_clap", "拍拍手"},
    {816, "care_feed", "喂好吃的"},
    {817, "care_bath", "洗泡泡澡"},
    {818, "care_brush", "梳梳毛"},
    {819, "care_tickle", "挠痒痒"},
    {820, "care_dress", "换漂亮衣服"},
    {821, "care_habit", "好习惯打卡"},
    {822, "game_stickers", "贴纸相册"},
    {823, "game_memory4", "记忆翻翻乐"},
    {824, "game_memory6", "大翻翻乐"},
    {825, "game_maze", "走迷宫"},
    {826, "game_dice", "摇骰子"},
    {827, "game_tree", "摇果树"},
    {828, "game_statue", "木头人"},
    {829, "game_day_night", "天黑天亮"},
    {830, "game_shapes", "找形状"},
    {831, "game_counting", "数一数"},
    {832, "game_spot_diff", "找不同"},
    {833, "game_mama_baby", "找妈妈"},
    {834, "game_size_order", "比大小"},
    {835, "game_pattern", "找规律"},
    {836, "game_classify", "分一分"},
    {837, "game_shadow", "猜影子"},
    {838, "game_left_right", "分左右"},
    {839, "game_clock", "看时钟"},
    {840, "game_weather", "看天气穿衣"},
    {841, "game_parrot", "学舌小鹦鹉"},
    {842, "game_songs", "听儿歌"},
    {843, "care_tooth_brush", "刷牙歌"},
    {844, "care_hand_wash", "洗手歌"},
    {845, "course_post_office", "小小邮局"},
    {846, "course_animal_sounds", "听声找动物"},
    {847, "course_picture_count", "数图卡"},
    {848, "course_shapes_stars", "图形与星星"},
    {849, "course_size_compare", "大小比一比"},
    {850, "course_count_plus", "数感小课堂"},
    {851, "course_animal_habits", "动物小百科"},
    {852, "course_block_tower", "积木高塔"},
    {853, "course_good_habits", "好习惯课堂"},
    {861, "game_sound_animals", "猜动物叫声"},
    {862, "game_sound_vehicles", "猜交通工具"},
    {863, "game_sound_music", "猜好听乐器"},
    {864, "game_sound_home", "猜家里声音"},
    {865, "game_rhythm_band", "节奏小乐队"},
    {866, "game_add_sub", "水果加减法"},
    {867, "game_count_compare", "比比谁更多"},
    {868, "game_odd_one_out", "找不同类"},
    {869, "game_half_match", "拼另一半"},
    {870, "game_sequence_next", "接下来是谁"},
    {871, "game_where_is_it", "它在哪里"},
    {872, "game_emotion_match", "猜猜小心情"},
    {873, "game_daily_safety", "安全小卫士"},
    {874, "eng_animals", "动物朋友英语"},
    {875, "eng_food", "美味食物英语"},
    {876, "eng_vehicles", "交通工具英语"},
    {877, "eng_daily", "日常物品英语"},
    {878, "eng_nature", "自然天气英语"},
    {879, "eng_num_shape", "数字形状英语"},
    {881, "food_fish", "吃小鱼"},
    {882, "food_milk", "喝牛奶"},
    {883, "food_apple", "吃红苹果"},
    {884, "food_carrot", "啃胡萝卜"},
    {885, "food_cookie", "吃小饼干"},
    {886, "food_riceball", "吃大饭团"},
    {887, "food_dumpling", "吃香粽子"},
    {888, "food_treat", "吃小月饼"},
    {889, "wear_cap", "小帽子"},
    {890, "wear_bow", "蝴蝶结"},
    {891, "wear_crown", "小皇冠"},
    {892, "wear_flower", "小红花"},
    {893, "wear_scarf", "小围巾"},
    {894, "wear_bowtie", "小领结"},
    {895, "wear_medal", "小奖牌"},
    {896, "wear_glasses", "小眼镜"},
    {897, "wear_sunglasses", "酷墨镜"},
    {898, "wear_bed", "暖暖小床"},
    {899, "wear_lamp", "小台灯"},
    {900, "wear_starlight", "星星夜灯"},
    {901, "wear_locked", "玩游戏就能解锁新装扮哦"},
    {902, "habit_brush_teeth", "认真刷牙"},
    {903, "habit_wash_hands", "勤洗小手"},
    {904, "habit_tidy_toys", "收拾玩具"},
    {905, "habit_drink_water", "多喝温水"},
    {906, "habit_dress_self", "自己穿衣"},
    {907, "habit_eat_veggies", "爱吃青菜"},
    {908, "habit_bed_on_time", "按时睡觉"},
    {909, "habit_read_book", "每天看书"},
    {910, "bedsong_yes", "听睡前摇篮曲"},
    {911, "bedsong_no", "盖被子睡觉"},
    {915, "book_tuantuan_star", "团团和小星星"},
    {916, "book_tuantuan_sleep", "团团睡觉啦"},
    {917, "book_tuantuan_moon", "晚安小月亮"},
    {918, "book_tuantuan_rain", "下雨天的音乐会"},
    {919, "book_tuantuan_road", "团团走哪条路"},
    {920, "book_tuantuan_market", "团团去买菜"},
    {921, "book_tuantuan_garden", "团团的小菜园"},
    {922, "book_tuantuan_doctor", "勇敢的小团团"},
    {923, "book_tuantuan_share", "轮流玩更开心"},
    {924, "book_rainy_post_office", "团团的雨天邮局"},
    {925, "book_turn_taking_wagon", "轮到谁推小车"},
    {926, "book_interactive_test", "团团机关互动书"},
    {927, "book_generic", "翻开这本故事书"},
    {928, "song_0", "一闪一闪小星星"},
    {929, "song_1", "两只老虎"},
    {930, "song_2", "玛丽有只小羊羔"},
    {931, "song_3", "勃拉姆斯摇篮曲"},
    {932, "song_generic", "听这首好听儿歌"},
    {kMenuClipWishHungry, "wish_hungry", "咕噜噜，团团肚子饿啦，按一下中间喂喂我吧！"},
    {kMenuClipWishDirty, "wish_dirty", "身上脏兮兮啦，按一下帮团团洗泡泡澡吧！"},
    {kMenuClipWishBored, "wish_bored", "团团想找你玩啦，按一下中间玩今日新游戏吧！"},
    {kMenuClipWishSleepy, "wish_sleepy", "哈欠，团团困啦，按一下哄我睡觉好不好？"},
    {kMenuClipWishStory, "wish_story", "有本超好看的故事书，按一下翻开听听吧！"},
    {kMenuClipEscapeHoldHome, "escape_hold_home", "想换别的玩吗？长按中间圆钮就能回团团家哦。"},
    {kMenuClipPraiseWin1, "praise_win_1", "哇，你太棒啦！团团给你鼓鼓掌！"},
    {kMenuClipPraiseWin2, "praise_win_2", "好厉害呀，自己就闯关成功啦！"},
    {943, "song_xiaoyazi", "快乐小鸭子"},
    {944, "song_lundunqiao", "伦敦桥"},
    {945, "song_huanlesong", "快乐欢乐颂"},
    {946, "song_huaxiaochuan", "划呀划小船"},
    {947, "song_wanglaoxiansheng", "王老先生有块地"},
    {948, "lullaby_shubote", "舒伯特摇篮曲"},
};
constexpr size_t kMenuPromptCount = sizeof(kMenuPromptTable) / sizeof(kMenuPromptTable[0]);

struct BookClipRow {
    const char* book_id;
    uint16_t clip_id;
};
constexpr BookClipRow kBookClipMap[] = {
    {"tuantuan_star", 915},
    {"tuantuan_sleep", 916},
    {"tuantuan_moon", 917},
    {"tuantuan_rain", 918},
    {"tuantuan_road", 919},
    {"tuantuan_market", 920},
    {"tuantuan_garden", 921},
    {"tuantuan_doctor", 922},
    {"tuantuan_share", 923},
    {"rainy_post_office", 924},
    {"turn_taking_wagon", 925},
    {"interactive_test", 926},
};

constexpr BookClipRow kSongClipMap[] = {
    {"song_xiaoxingxing", 928},
    {"song_liangzhilaohu", 929},
    {"song_xiaoyanggao", 930},
    {"lullaby_bolamusi", 931},
    {"song_xiaoyazi", 943},
    {"song_lundunqiao", 944},
    {"song_huanlesong", 945},
    {"song_huaxiaochuan", 946},
    {"song_wanglaoxiansheng", 947},
    {"lullaby_shubote", 948},
};

constexpr size_t kRate = WavClip::kSampleRate;
constexpr float kTwoPi = 6.283185307f;

size_t MsToSamples(uint16_t ms) { return kRate * static_cast<size_t>(ms) / 1000u; }

int16_t SoftSyllableSample(uint16_t hz, size_t len, size_t i) {
    if (hz == 0 || i >= len || len == 0) return 0;
    const float attack = 0.010f * static_cast<float>(kRate);
    const float release = 0.042f * static_cast<float>(kRate);
    const float env = std::min({1.0f, static_cast<float>(i) / attack,
                                static_cast<float>(len - i) / release});
    const float phase = kTwoPi * static_cast<float>(hz) * static_cast<float>(i) /
                        static_cast<float>(kRate);
    const float wave = std::sin(phase) + 0.22f * std::sin(2.0f * phase);
    return static_cast<int16_t>(0.18f * 32767.0f * env * wave / 1.22f);
}

bool ElapsedAtLeast(uint32_t now_ms, uint32_t since_ms, uint32_t wait_ms) {
    return static_cast<uint32_t>(now_ms - since_ms) >= wait_ms;
}

}  // namespace

const char* ActionHintName(ActionHint hint) {
    switch (hint) {
        case ActionHint::None: return "none";
        case ActionHint::DialSelectPress: return "dial_select_press";
        case ActionHint::DialPressHoldBack: return "dial_press_hold_back";
        case ActionHint::BootTalk: return "boot_talk";
        case ActionHint::HoldDialRecord: return "hold_dial_record";
        case ActionHint::PressToStart: return "press_to_start";
        case ActionHint::TiltBoard: return "tilt_board";
        case ActionHint::ShakeGentle: return "shake_gentle";
        case ActionHint::FlipFaceDown: return "flip_face_down";
        case ActionHint::FlipFaceUp: return "flip_face_up";
        case ActionHint::MicBlow: return "mic_blow";
        case ActionHint::MicClap: return "mic_clap";
    }
    return "none";
}

const char* GuideReasonName(GuideReason reason) {
    switch (reason) {
        case GuideReason::None: return "none";
        case GuideReason::FirstEntry: return "first_entry";
        case GuideReason::WrongInput: return "wrong_input";
        case GuideReason::IdleRemind: return "idle_remind";
        case GuideReason::ClearEmphasis: return "clear_emphasis";
        case GuideReason::CoachFrame: return "coach_frame";
    }
    return "none";
}

const MenuPromptPhrase* MenuPrompts(size_t* count) {
    if (count) *count = kMenuPromptCount;
    return kMenuPromptTable;
}

const MenuPromptPhrase* FindMenuPrompt(uint16_t id) {
    for (const MenuPromptPhrase& p : kMenuPromptTable)
        if (p.id == id) return &p;
    return nullptr;
}

uint16_t MenuPromptClipForCategory(ActivityCategory category) {
    switch (category) {
        case ActivityCategory::Today: return kMenuClipCatToday;
        case ActivityCategory::Brain: return kMenuClipCatBrain;
        case ActivityCategory::Move: return kMenuClipCatMove;
        case ActivityCategory::Sound: return kMenuClipCatSound;
        case ActivityCategory::Courses: return kMenuClipCatCourses;
        case ActivityCategory::English: return kMenuClipCatEnglish;
        case ActivityCategory::Album: return MenuPromptClipForGameChoice(GameChoice::Stickers);
        case ActivityCategory::None: break;
    }
    return 0;
}

uint16_t MenuPromptClipForGameChoice(GameChoice choice) {
    if (choice == GameChoice::None) return 0;
    const uint16_t id = static_cast<uint16_t>(kMenuClipChoiceBase + static_cast<uint8_t>(choice));
    return FindMenuPrompt(id) ? id : uint16_t{0};
}

uint16_t MenuPromptClipForCareView(const CareView& view) {
    if (view.phase != 0 || view.option_count == 0 || view.highlight >= view.option_count) return 0;
    if (view.kind == CareKind::Bedsong) {
        if (view.highlight == 0) return kMenuClipBedsongYes;
        if (view.option_count >= 3 && view.highlight == 1) return kMenuClipBookGeneric;
        return kMenuClipBedsongNo;
    }
    const uint16_t art = view.options[view.highlight];
    if (art >= static_cast<uint16_t>(CareArt::Fish) &&
        art <= static_cast<uint16_t>(CareArt::FestiveTreat)) {
        return static_cast<uint16_t>(kMenuClipCareFoodBase + (art - 610u));
    }
    if (art >= static_cast<uint16_t>(CareArt::WearFirst) &&
        art <= static_cast<uint16_t>(CareArt::WearLast)) {
        return static_cast<uint16_t>(kMenuClipCareWearBase + (art - 630u));
    }
    if (art == static_cast<uint16_t>(CareArt::Lock)) {
        return kMenuClipCareLock;
    }
    if (art >= static_cast<uint16_t>(CareArt::HabitFirst) &&
        art <= static_cast<uint16_t>(CareArt::HabitLast)) {
        return static_cast<uint16_t>(kMenuClipCareHabitBase + (art - 650u));
    }
    return 0;
}

uint16_t MenuPromptClipForResult(uint8_t highlight) {
    return highlight == 0 ? kMenuClipResultReplay : kMenuClipResultHome;
}

uint16_t MenuPromptClipForBookId(const char* book_id) {
    if (!book_id || !*book_id) return 0;
    for (const BookClipRow& row : kBookClipMap) {
        if (std::strcmp(row.book_id, book_id) == 0) return row.clip_id;
    }
    return kMenuClipBookGeneric;
}

uint16_t MenuPromptClipForSongSlot(uint8_t slot) {
    return slot < 4 ? static_cast<uint16_t>(kMenuClipSongBase + slot) : kMenuClipSongGeneric;
}

uint16_t MenuPromptClipForSongId(const char* song_id) {
    if (!song_id || !*song_id) return 0;
    for (const BookClipRow& row : kSongClipMap) {
        if (std::strcmp(row.book_id, song_id) == 0) return row.clip_id;
    }
    return kMenuClipSongGeneric;
}

void MenuPromptScheduler::OnSelect(uint16_t clip_id, uint32_t now_ms) {
    if (!IsMenuPromptClipId(clip_id)) {
        pending_ = false;
        return;
    }
    clip_id_ = clip_id;
    due_ms_ = now_ms + SelfTestClock::Scaled(kSettleMs);
    pending_ = true;
}

bool MenuPromptScheduler::Tick(uint32_t now_ms, uint16_t* clip_out) {
    if (!pending_ || static_cast<int32_t>(now_ms - due_ms_) < 0) return false;
    pending_ = false;
    if (clip_out) *clip_out = clip_id_;
    return true;
}

HomeWishPlan PlanHomeWishInvite(const HomeLook& look, bool has_books, uint32_t now_ms,
                                uint32_t last_invite_ms, bool has_invited, bool quiet_hours,
                                bool is_pickup_or_wake, uint32_t cycle_index) {
    HomeWishPlan plan{};
    const bool has_need = look.need != 0 && look.need_level >= 2;
    if (has_need) {
        switch (static_cast<Need>(look.need)) {
            case Need::Hungry:
                plan.active = true;
                plan.home_slot = 3;  // Feed
                plan.clip_id = kMenuClipWishHungry;
                break;
            case Need::Dirty:
                plan.active = true;
                plan.home_slot = 3;  // Feed / Care menu
                plan.clip_id = kMenuClipWishDirty;
                break;
            case Need::Sleepy:
                plan.active = true;
                plan.home_slot = 4;  // Sleep
                plan.clip_id = kMenuClipWishSleepy;
                break;
            case Need::Bored:
                plan.active = true;
                plan.home_slot = 2;  // Game
                plan.clip_id = kMenuClipWishBored;
                break;
            case Need::None:
                break;
        }
    } else if (is_pickup_or_wake) {
        plan.active = true;
        if (has_books && (cycle_index & 1u) != 0) {
            plan.home_slot = 1;  // Story
            plan.clip_id = kMenuClipWishStory;
        } else {
            plan.home_slot = 2;  // Game
            plan.clip_id = kMenuClipWishBored;
        }
    }
    if (!plan.active) return plan;
    const bool cooled =
        !has_invited ||
        ElapsedAtLeast(now_ms, last_invite_ms, SelfTestClock::Scaled(kHomeWishCooldownMs));
    if (quiet_hours || !cooled) {
        plan.speak = false;
        plan.clip_id = 0;
    } else {
        plan.speak = true;
    }
    return plan;
}

const GuidePhrase* GuidePhrases(size_t* count) {
    if (count) *count = kGuidePhraseCount;
    return kGuidePhraseTable;
}

const GuidePhrase* FindGuidePhrase(uint16_t id) {
    for (const GuidePhrase& p : kGuidePhraseTable)
        if (p.id == id) return &p;
    return nullptr;
}

size_t GuideFallbackSamples(uint16_t clip_id) {
    if (!IsGuideClipId(clip_id)) return 0;
    const GuideTonePair tones = GuideFallbackTones(clip_id);
    if (!tones.hz1 || !tones.hz2) return 0;
    return MsToSamples(tones.ms1) + MsToSamples(tones.gap_ms) + MsToSamples(tones.ms2);
}

size_t RenderGuideFallbackPcm(uint16_t clip_id, size_t offset, int16_t* out, size_t max) {
    const size_t total = GuideFallbackSamples(clip_id);
    if (!out || total == 0 || offset >= total) return 0;
    const GuideTonePair tones = GuideFallbackTones(clip_id);
    const size_t n1 = MsToSamples(tones.ms1);
    const size_t gap = MsToSamples(tones.gap_ms);
    const size_t n2 = MsToSamples(tones.ms2);
    const size_t count = std::min(max, total - offset);
    for (size_t k = 0; k < count; ++k) {
        const size_t pos = offset + k;
        if (pos < n1) {
            out[k] = SoftSyllableSample(tones.hz1, n1, pos);
        } else if (pos < n1 + gap) {
            out[k] = 0;
        } else {
            out[k] = SoftSyllableSample(tones.hz2, n2, pos - n1 - gap);
        }
    }
    return count;
}

ActionHint InferSceneActionHint(const SceneModel& scene, const GuideEnv& env) {
    if (scene.hint != ActionHint::None) return scene.hint;
    if (BookMissingOf(scene) != BookMissing::None) return ActionHint::PressToStart;
    switch (scene.kind) {
        case SceneKind::Home:
            if (scene.home_selection == 0 && env.mic_enabled && !env.quiet_hours)
                return ActionHint::BootTalk;
            return ActionHint::DialSelectPress;
        case SceneKind::Shelf:
            return scene.shelf.count > 0 ? ActionHint::DialPressHoldBack : ActionHint::None;
        case SceneKind::Reader: {
            const BookView bv = BookViewOf(scene);
            if (!bv.revealed && bv.question == 0 && bv.action_hint != PageAction::None) {
                switch (bv.action_hint) {
                    case PageAction::Shake:
                        return env.motion_enabled ? ActionHint::ShakeGentle
                                                  : ActionHint::DialPressHoldBack;
                    case PageAction::FaceDown:
                        return env.motion_enabled ? ActionHint::FlipFaceDown
                                                  : ActionHint::DialPressHoldBack;
                    case PageAction::DialTurn:
                        return ActionHint::DialSelectPress;
                    case PageAction::None:
                        break;
                }
            }
            if (bv.question != 0 && !bv.marked) return ActionHint::DialSelectPress;
            return ActionHint::DialPressHoldBack;
        }
        case SceneKind::Sleep:
        case SceneKind::Parent:
            return ActionHint::None;
        case SceneKind::Care: {
            const CareView& c = scene.care;
            switch (c.kind) {
                case CareKind::Feed:
                case CareKind::Dress:
                case CareKind::Bedsong:
                    return ActionHint::DialSelectPress;
                case CareKind::Habit:
                    return c.phase ? ActionHint::None : ActionHint::PressToStart;
                case CareKind::Bath:
                    if (c.hearts) return ActionHint::None;
                    if (!env.motion_enabled) return ActionHint::DialSelectPress;
                    return c.phase == 1 ? ActionHint::FlipFaceDown : ActionHint::ShakeGentle;
                case CareKind::Brush:
                    return c.hearts ? ActionHint::None : ActionHint::DialSelectPress;
                case CareKind::Tickle:
                    if (c.hearts) return ActionHint::None;
                    return (c.variant || !env.motion_enabled) ? ActionHint::DialSelectPress
                                                              : ActionHint::ShakeGentle;
                case CareKind::Tidy:
                case CareKind::Diary:
                    return ActionHint::PressToStart;
                case CareKind::Album:
                    return ActionHint::DialPressHoldBack;
                case CareKind::Lull:
                case CareKind::None:
                    return ActionHint::None;
            }
            return ActionHint::None;
        }
        case SceneKind::Game: {
            const GameView& g = scene.game;
            if (g.sound == kSoundParrot) {
                return static_cast<ParrotPhase>(g.sa) == ParrotPhase::Playing
                           ? ActionHint::None
                           : (env.mic_enabled ? ActionHint::HoldDialRecord
                                              : ActionHint::DialPressHoldBack);
            }
            if (g.sound == kSoundSongs) {
                return static_cast<SongPhase>(g.sa) == SongPhase::NoSongs
                           ? ActionHint::None
                           : ActionHint::DialPressHoldBack;
            }
            if (g.sound == kSoundBrush || g.sound == kSoundWash) {
                return static_cast<RoutinePhase>(g.sa) == RoutinePhase::Ready
                           ? ActionHint::PressToStart
                           : ActionHint::None;
            }
            if (g.sound == kSoundRhythm) {
                // RhythmBand Listen accepts both short dial presses and gentle shakes;
                // PressToStart keeps dial taps valid (never judged as wrong dial input).
                return static_cast<RhythmPhase>(g.sa) == RhythmPhase::Listen
                           ? ActionHint::PressToStart
                           : ActionHint::None;
            }
            if (g.sound == kSoundEnglish) {
                // EnglishCardScene draws its own right-side flip/zh/back dial coach.
                return ActionHint::None;
            }
            if (g.motion == 1) {
                return env.motion_enabled ? ActionHint::TiltBoard : ActionHint::DialPressHoldBack;
            }
            if (g.motion == 2) {
                if (!env.motion_enabled) return ActionHint::DialPressHoldBack;
                return g.hidden ? ActionHint::FlipFaceUp : ActionHint::FlipFaceDown;
            }
            if (g.play == 3) return ActionHint::DialSelectPress;  // Memory4 / Memory6
            if (g.play == 4) {
                return env.motion_enabled ? ActionHint::TiltBoard : ActionHint::DialPressHoldBack;
            }
            if (g.play == 5) {
                const bool waiting_shake =
                    g.question_art == static_cast<uint16_t>(PlayArt::ShakeMe) ||
                    g.question_art == static_cast<uint16_t>(PlayArt::Tree);
                if (waiting_shake) {
                    return env.motion_enabled ? ActionHint::ShakeGentle : ActionHint::PressToStart;
                }
                return ActionHint::DialSelectPress;
            }
            if (g.play == 6) {
                if (!env.motion_enabled) return ActionHint::DialPressHoldBack;
                return g.question_art == static_cast<uint16_t>(PlayArt::Dance)
                           ? ActionHint::ShakeGentle
                           : ActionHint::None;
            }
            if (g.play == 7) {
                if (!env.motion_enabled) return ActionHint::DialPressHoldBack;
                return g.night ? ActionHint::FlipFaceUp : ActionHint::FlipFaceDown;
            }
            if (g.question_art == static_cast<uint16_t>(MicArt::Blow)) {
                return env.mic_enabled ? ActionHint::MicBlow : ActionHint::DialPressHoldBack;
            }
            if (g.question_art == static_cast<uint16_t>(MicArt::Hand)) {
                return env.mic_enabled ? ActionHint::MicClap : ActionHint::DialPressHoldBack;
            }
            if (g.rounds == 0) {
                return g.option_count > 0 ? ActionHint::DialPressHoldBack : ActionHint::None;
            }
            return ActionHint::DialSelectPress;
        }
    }
    return ActionHint::None;
}

GuideIdleArea InferSceneIdleArea(const SceneModel& scene) {
    if (scene.kind == SceneKind::Shelf && scene.shelf.count > 0) return GuideIdleArea::Shelf;
    if (scene.kind == SceneKind::Care) {
        switch (scene.care.kind) {
            case CareKind::Feed:
            case CareKind::Dress:
            case CareKind::Habit:
            case CareKind::Bedsong:
                return scene.care.option_count > 0 && scene.care.phase == 0
                           ? GuideIdleArea::MenuOrCareSelect
                           : GuideIdleArea::None;
            default:
                return GuideIdleArea::None;
        }
    }
    if (scene.kind == SceneKind::Game) {
        const GameView& g = scene.game;
        if (g.sound == kSoundSongs &&
            static_cast<SongPhase>(g.sa) == SongPhase::List && g.option_count > 0) {
            return GuideIdleArea::MenuOrCareSelect;
        }
        if (g.sound == 0 && g.motion == 0 && g.play == 0 && g.rounds == 0 && g.option_count > 0) {
            return GuideIdleArea::MenuOrCareSelect;
        }
    }
    return GuideIdleArea::None;
}

void ActionGuideTracker::StartCoachAnimation(uint32_t now_ms) {
    coach_frame_ = 1;
    coach_toggles_left_ = kCoachMaxToggles;
    coach_started_ms_ = now_ms;
    coach_last_toggle_ms_ = now_ms;
}

void ActionGuideTracker::StopCoachAnimation() {
    coach_frame_ = 0;
    coach_toggles_left_ = 0;
}

void ActionGuideTracker::Reset() {
    seen_mask_ = 0;
    active_hint_ = ActionHint::None;
    idle_area_ = GuideIdleArea::None;
    wrong_streak_ = 0;
    wrong_triggers_in_scene_ = 0;
    emphasis_ = false;
    idle_reminded_ = false;
    has_prompted_ = false;
    StopCoachAnimation();
    entered_ms_ = 0;
    last_activity_ms_ = 0;
    last_prompt_ms_ = 0;
}

bool ActionGuideTracker::HasSeen(ActionHint hint) const {
    const uint8_t raw = static_cast<uint8_t>(hint);
    if (raw == 0 || raw >= kActionHintCount) return false;
    return (seen_mask_ & static_cast<uint16_t>(1u << raw)) != 0;
}

bool ActionGuideTracker::NeedsNonDialAction(ActionHint hint, const GuideEnv& env) {
    switch (hint) {
        case ActionHint::TiltBoard:
        case ActionHint::ShakeGentle:
        case ActionHint::FlipFaceDown:
        case ActionHint::FlipFaceUp:
            return env.motion_enabled;
        case ActionHint::MicBlow:
        case ActionHint::MicClap:
            return env.mic_enabled;
        default:
            return false;
    }
}

bool ActionGuideTracker::IsWrongDialForHint(ActionHint hint, InputKind input) {
    // DialLong is always the child's universal "go back / home" escape hatch.
    if (input != InputKind::DialUp && input != InputKind::DialDown &&
        input != InputKind::DialPress) {
        return false;
    }
    switch (hint) {
        case ActionHint::TiltBoard:
        case ActionHint::ShakeGentle:
        case ActionHint::FlipFaceDown:
        case ActionHint::FlipFaceUp:
        case ActionHint::MicBlow:
        case ActionHint::MicClap:
            return true;
        default:
            return false;
    }
}

bool ActionGuideTracker::CooledDown(uint32_t now_ms) const {
    if (!has_prompted_) return true;
    return ElapsedAtLeast(now_ms, last_prompt_ms_, SelfTestClock::Scaled(kCooldownMs));
}

GuideDecision ActionGuideTracker::EnterMode(ActionHint hint, GuideIdleArea idle_area,
                                            uint32_t now_ms, const GuideEnv& env) {
    GuideDecision out{};
    const bool mode_changed = (hint != active_hint_) || (idle_area != idle_area_);
    active_hint_ = hint;
    idle_area_ = idle_area;
    out.hint = active_hint_;
    if (mode_changed) {
        wrong_streak_ = 0;
        wrong_triggers_in_scene_ = 0;
        emphasis_ = false;
        idle_reminded_ = false;
        StopCoachAnimation();
        entered_ms_ = now_ms;
        last_activity_ms_ = now_ms;
    }
    out.emphasis = emphasis_;
    out.frame = coach_frame_;
    const uint8_t raw = static_cast<uint8_t>(hint);
    if (raw >= 1 && raw < kActionHintCount && !HasSeen(hint)) {
        seen_mask_ = static_cast<uint16_t>(seen_mask_ | static_cast<uint16_t>(1u << raw));
        out.reason = GuideReason::FirstEntry;
        if (!env.quiet_hours) {
            out.clip_id = FirstEntryGuideClip(hint);
        }
    }
    return out;
}

GuideDecision ActionGuideTracker::OnScene(const SceneModel& scene, uint32_t now_ms,
                                          const GuideEnv& env) {
    return EnterMode(InferSceneActionHint(scene, env), InferSceneIdleArea(scene), now_ms, env);
}

GuideDecision ActionGuideTracker::OnInput(InputKind input, uint32_t now_ms, const GuideEnv& env) {
    GuideDecision out{};
    out.hint = active_hint_;
    last_activity_ms_ = now_ms;
    idle_reminded_ = false;

    if (input == InputKind::DialLong || input == InputKind::SleepRequest ||
        input == InputKind::ParentCombo) {
        wrong_streak_ = 0;
        wrong_triggers_in_scene_ = 0;
        emphasis_ = false;
        StopCoachAnimation();
        out.emphasis = false;
        out.frame = 0;
        return out;
    }

    if (NeedsNonDialAction(active_hint_, env) && IsWrongDialForHint(active_hint_, input)) {
        if (wrong_streak_ < UINT8_MAX) ++wrong_streak_;
        if (wrong_streak_ >= WrongInputThreshold(env.age_band)) {
            wrong_streak_ = 0;
            if (CooledDown(now_ms)) {
                has_prompted_ = true;
                last_prompt_ms_ = now_ms;
                if (wrong_triggers_in_scene_ < UINT8_MAX) ++wrong_triggers_in_scene_;
                const bool was_emph = emphasis_;
                emphasis_ = true;
                StartCoachAnimation(now_ms);
                out.emphasis = true;
                out.frame = coach_frame_;
                out.redraw = !was_emph || coach_frame_ != 0;
                out.reason = GuideReason::WrongInput;
                if (!env.quiet_hours) {
                    out.clip_id = (wrong_triggers_in_scene_ >= 2)
                                      ? kMenuClipEscapeHoldHome
                                      : CorrectionGuideClip(active_hint_);
                }
            } else {
                out.emphasis = emphasis_;
                out.frame = coach_frame_;
            }
            return out;
        }
        out.emphasis = emphasis_;
        out.frame = coach_frame_;
        return out;
    }

    wrong_streak_ = 0;
    if (emphasis_) {
        emphasis_ = false;
        StopCoachAnimation();
        out.emphasis = false;
        out.frame = 0;
        out.redraw = true;
        out.reason = GuideReason::ClearEmphasis;
    } else {
        out.emphasis = false;
        out.frame = 0;
    }
    return out;
}

GuideDecision ActionGuideTracker::OnGesture(Gesture gesture, uint32_t now_ms) {
    GuideDecision out{};
    out.hint = active_hint_;
    out.emphasis = emphasis_;
    out.frame = coach_frame_;
    if (gesture == Gesture::None || gesture == Gesture::Level || gesture == Gesture::HardShake) {
        return out;
    }
    last_activity_ms_ = now_ms;
    idle_reminded_ = false;
    wrong_streak_ = 0;
    wrong_triggers_in_scene_ = 0;
    if (emphasis_) {
        emphasis_ = false;
        StopCoachAnimation();
        out.emphasis = false;
        out.frame = 0;
        out.redraw = true;
        out.reason = GuideReason::ClearEmphasis;
    }
    return out;
}

GuideDecision ActionGuideTracker::Tick(uint32_t now_ms, const GuideEnv& env) {
    GuideDecision out{};
    out.hint = active_hint_;
    out.emphasis = emphasis_;
    out.frame = coach_frame_;
    if (emphasis_ && coach_toggles_left_ > 0) {
        if (ElapsedAtLeast(now_ms, coach_started_ms_, SelfTestClock::Scaled(kCoachWindowMs))) {
            StopCoachAnimation();
            out.frame = 0;
        } else if (ElapsedAtLeast(now_ms, coach_last_toggle_ms_,
                                  SelfTestClock::Scaled(kCoachToggleMs))) {
            coach_last_toggle_ms_ = now_ms;
            --coach_toggles_left_;
            coach_frame_ = coach_toggles_left_ == 0 ? 0 : static_cast<uint8_t>(1u - coach_frame_);
            out.frame = coach_frame_;
            out.redraw = true;
            out.reason = GuideReason::CoachFrame;
            return out;
        }
    }
    if (idle_area_ == GuideIdleArea::None || active_hint_ == ActionHint::None || idle_reminded_) {
        return out;
    }
    const uint32_t wait_ms = SelfTestClock::Scaled(IdleRemindMs(env.age_band));
    if (!ElapsedAtLeast(now_ms, last_activity_ms_, wait_ms)) {
        return out;
    }
    if (!CooledDown(now_ms)) {
        return out;
    }
    idle_reminded_ = true;
    has_prompted_ = true;
    last_prompt_ms_ = now_ms;
    const bool was_emph = emphasis_;
    emphasis_ = true;
    StartCoachAnimation(now_ms);
    out.emphasis = true;
    out.frame = coach_frame_;
    out.redraw = !was_emph || coach_frame_ != 0;
    out.reason = GuideReason::IdleRemind;
    if (!env.quiet_hours) {
        out.clip_id = (idle_area_ == GuideIdleArea::Shelf) ? kGuideClipIdleShelf
                                                           : kGuideClipIdleSelect;
    }
    return out;
}

}  // namespace kid_app
