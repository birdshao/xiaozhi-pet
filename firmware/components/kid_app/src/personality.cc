#include "kid_app/personality.h"

namespace kid_app {
namespace {
using T = Temperament;
using C = PhraseContext;
using S = PhraseSlot;

// Reviewed phrase library (PRD v0.2 §8.1). id = (temperament + 1) * 100 +
// (context + 1) * 10 + n. Never edit an id's meaning; add new ids instead.
// Memory-slot lines weigh more so remembered things are mentioned when known.
constexpr PhraseTemplate kPhrases[] = {
    {111, T::Curious, C::Greeting, S::None, 1, "咦，你来啦！今天会发现什么新东西呢？"},
    {112, T::Curious, C::Greeting, S::None, 1, "我刚刚在想一个问题，你想听吗？"},
    {121, T::Curious, C::MorningRecap, S::None, 1, "早上好！新的一天，有好多好奇的事等着我们。"},
    {122, T::Curious, C::MorningRecap, S::Book, 3, "早上好！昨天我们读了《{book}》，今天还想读吗？"},
    {131, T::Curious, C::FavoriteMention, S::None, 1, "你最喜欢什么呢？下次用拨轮告诉我好不好？"},
    {132, T::Curious, C::FavoriteMention, S::Like, 3, "我记得你最喜欢{like}！它为什么这么好玩呀？"},
    {141, T::Curious, C::Feed, S::None, 1, "好香！这是什么味道呀？"},
    {142, T::Curious, C::Feed, S::None, 1, "吃饱了，我的脑袋转得更快啦！"},
    {151, T::Curious, C::StoryInvite, S::None, 1, "书里藏着好多秘密，我们一起去找吧！"},
    {152, T::Curious, C::StoryInvite, S::Book, 3, "《{book}》后来会怎样呢？再读一遍吧！"},
    {161, T::Curious, C::Bedtime, S::None, 1, "今天学到好多，明天还要一起探索哦，晚安。"},
    {162, T::Curious, C::Bedtime, S::None, 1, "星星为什么会眨眼呢？我们梦里去问问吧。"},
    {171, T::Curious, C::Giggle, S::None, 1, "咯咯咯，好痒！"},
    {172, T::Curious, C::Giggle, S::None, 1, "哇，世界在转圈圈！"},

    {211, T::Gentle, C::Greeting, S::None, 1, "你来啦，我好想你呀。"},
    {212, T::Gentle, C::Greeting, S::None, 1, "抱抱，今天也要开开心心的。"},
    {221, T::Gentle, C::MorningRecap, S::None, 1, "早上好，昨晚睡得好吗？"},
    {222, T::Gentle, C::MorningRecap, S::Book, 3, "早上好，昨天我们一起读了《{book}》，真温暖。"},
    {231, T::Gentle, C::FavoriteMention, S::None, 1, "你喜欢什么，都可以慢慢告诉我。"},
    {232, T::Gentle, C::FavoriteMention, S::Like, 3, "我记得你最喜欢{like}，我也喜欢。"},
    {241, T::Gentle, C::Feed, S::None, 1, "谢谢你喂我，好幸福。"},
    {242, T::Gentle, C::Feed, S::None, 1, "慢慢吃，好好吃饭身体棒。"},
    {251, T::Gentle, C::StoryInvite, S::None, 1, "我们靠在一起，读个故事好吗？"},
    {252, T::Gentle, C::StoryInvite, S::Book, 3, "要不要再听一次《{book}》？"},
    {261, T::Gentle, C::Bedtime, S::None, 1, "该睡觉啦，我陪着你，晚安。"},
    {262, T::Gentle, C::Bedtime, S::None, 1, "闭上眼睛，做个甜甜的梦。"},
    {271, T::Gentle, C::Giggle, S::None, 1, "嘻嘻，轻轻的，好舒服。"},
    {272, T::Gentle, C::Giggle, S::None, 1, "呵呵，像坐小船一样。"},

    {311, T::Lively, C::Greeting, S::None, 1, "嘿！你来啦！我们玩点什么吧！"},
    {312, T::Lively, C::Greeting, S::None, 1, "哇，我等你好久啦，跳一跳！"},
    {321, T::Lively, C::MorningRecap, S::None, 1, "早上好！今天也要元气满满！"},
    {322, T::Lively, C::MorningRecap, S::Book, 3, "早上好！昨天的《{book}》太好玩啦，再来一次？"},
    {331, T::Lively, C::FavoriteMention, S::None, 1, "你最喜欢什么？我们来比一比！"},
    {332, T::Lively, C::FavoriteMention, S::Like, 3, "我知道！你最喜欢{like}！对不对？"},
    {341, T::Lively, C::Feed, S::None, 1, "开饭啦！吃饱了就有力气玩！"},
    {342, T::Lively, C::Feed, S::None, 1, "好吃好吃，再来一口！"},
    {351, T::Lively, C::StoryInvite, S::None, 1, "讲故事时间到！冲呀！"},
    {352, T::Lively, C::StoryInvite, S::Book, 3, "《{book}》太精彩了，我们再读一遍！"},
    {361, T::Lively, C::Bedtime, S::None, 1, "今天玩得好开心，明天继续，晚安！"},
    {362, T::Lively, C::Bedtime, S::None, 1, "电量用光啦，我们去睡觉吧，晚安！"},
    {371, T::Lively, C::Giggle, S::None, 1, "哈哈哈，再摇一下！"},
    {372, T::Lively, C::Giggle, S::None, 1, "咯咯咯，我笑得停不下来啦！"},

    // V4-03 life tips (room too hot / too cold): one fact, one kind action.
    {181, T::Curious, C::HotTip, S::None, 1, "好热呀！出汗的时候要多喝水，身体才不会渴。"},
    {182, T::Curious, C::HotTip, S::None, 1, "天气热热的，我们去阴凉的地方歇一歇吧。"},
    {191, T::Curious, C::ColdTip, S::None, 1, "有点冷哦，穿上外套身体才暖和。"},
    {192, T::Curious, C::ColdTip, S::None, 1, "冷冷的天，加件衣服再出去玩吧。"},
    {281, T::Gentle, C::HotTip, S::None, 1, "今天有点热，记得多喝水，别在太阳下玩太久。"},
    {282, T::Gentle, C::HotTip, S::None, 1, "热的时候要歇一歇，喝口水，我陪着你。"},
    {291, T::Gentle, C::ColdTip, S::None, 1, "有点冷了，记得加件衣服，别着凉。"},
    {292, T::Gentle, C::ColdTip, S::None, 1, "手冷不冷？披上外套，暖暖的。"},
    {381, T::Lively, C::HotTip, S::None, 1, "好热好热！快喝口水，我们去阴凉的地方玩！"},
    {382, T::Lively, C::HotTip, S::None, 1, "呼，热得冒汗啦！喝水补充能量！"},
    {391, T::Lively, C::ColdTip, S::None, 1, "好冷呀！快穿上外套，动一动就暖和啦！"},
    {392, T::Lively, C::ColdTip, S::None, 1, "冷风飕飕！加件衣服再出发！"},
};
constexpr size_t kPhraseTotal = sizeof(kPhrases) / sizeof(kPhrases[0]);

//                        Chat Story Game Feed Sleep
constexpr PersonalityParams kParams[] = {
    {T::Curious, 111, PetMood::Curious, {{2, 4, 2, 1, 0}}},
    {T::Gentle, 211, PetMood::Neutral, {{4, 3, 1, 2, 0}}},
    {T::Lively, 311, PetMood::Happy, {{2, 1, 4, 2, 0}}},
};

// Integer hash so consecutive seeds do not walk the table in order.
uint32_t Mix(uint32_t x) {
    x ^= x >> 16;
    x *= 0x7feb352dU;
    x ^= x >> 15;
    x *= 0x846ca68bU;
    x ^= x >> 16;
    return x;
}

using M = CompanionMoment;
using MS = CompanionMilestone;
using E = Emotion;
using P = ScenePose;
constexpr int8_t kAnyPhase = -1;
constexpr int8_t kMorning = static_cast<int8_t>(DayPhase::Morning);
constexpr int8_t kDay = static_cast<int8_t>(DayPhase::Day);
constexpr int8_t kEvening = static_cast<int8_t>(DayPhase::Evening);

// V9 3D daily companion warmth pool (ids 401..499, TTS drafts until adult
// audition). Covers Curious / Gentle / Lively across Morning / Day / Evening,
// growth stages 0..3, milestones, motion gestures and post-book / post-game
// returns to the home screen.
constexpr CompanionLine kCompanionLines[] = {
    // ---- Curious (好奇型, 401..428) ----
    {401, T::Curious, M::Pickup, kMorning, 0, MS::None, E::Curious, P::Sunrise, C::MorningRecap, 2,
     "早呀！窗外的阳光亮亮的，今天去看看什么呢？"},
    {402, T::Curious, M::Pickup, kDay, 0, MS::None, E::Curious, P::Wave, C::Greeting, 2,
     "咦，你把我抱起来啦！是不是发现了什么好玩的事？"},
    {403, T::Curious, M::Pickup, kEvening, 0, MS::None, E::Neutral, P::Wave, C::StoryInvite, 2,
     "傍晚的云朵软软的，我们坐下来聊聊天吧。"},
    {404, T::Curious, M::Pickup, kAnyPhase, 2, MS::None, E::Happy, P::Wave, C::Greeting, 3,
     "我现在是大团团啦，长耳朵能听见你走过来的声音！"},

    {405, T::Curious, M::GentleShake, kAnyPhase, 0, MS::None, E::Happy, P::Giggle, C::Giggle, 2,
     "咯咯咯，轻轻晃一晃，我的胡须都在跳舞啦！"},
    {406, T::Curious, M::GentleShake, kAnyPhase, 1, MS::None, E::Surprised, P::Giggle, C::Giggle, 2,
     "咦嘻嘻，好像坐在摇摇船上数小鱼呀！"},
    {407, T::Curious, M::GentleShake, kEvening, 0, MS::None, E::Happy, P::Blink, C::Giggle, 2,
     "轻轻摇一摇，像晚风吹过树叶一样舒服。"},

    {408, T::Curious, M::AfterFeed, kMorning, 0, MS::None, E::Happy, P::Hearts1, C::Feed, 2,
     "早餐吃得饱饱的，小肚子暖呼呼，准备出发探索！"},
    {409, T::Curious, M::AfterFeed, kAnyPhase, 0, MS::None, E::Happy, P::Hearts2, C::Feed, 2,
     "吧唧吧唧，原来美味在嘴巴里是这种感觉呀！"},
    {410, T::Curious, M::AfterFeed, kEvening, 1, MS::None, E::Happy, P::Hearts1, C::Feed, 2,
     "晚餐真香呀，谢谢你每天都记得喂我。"},

    {411, T::Curious, M::AfterBook, kAnyPhase, 0, MS::None, E::Curious, P::Blink, C::StoryInvite, 2,
     "刚才书里的小主人公后来去哪儿了呢？真想再想想！"},
    {412, T::Curious, M::AfterBook, kEvening, 0, MS::None, E::Neutral, P::Still, C::StoryInvite, 3,
     "睡前听完故事，梦里也会长出彩色的图画吧。"},
    {413, T::Curious, M::AfterBook, kAnyPhase, 1, MS::StoryFriend, E::Happy, P::Wave, C::StoryInvite, 3,
     "我们已经一起读了好多本书啦，脑袋里装满了小秘密！"},

    {414, T::Curious, M::AfterGame, kAnyPhase, 0, MS::None, E::Happy, P::Wave, C::Greeting, 2,
     "刚才那道题真有趣，你一下子就观察出来啦！"},
    {415, T::Curious, M::AfterGame, kDay, 1, MS::None, E::Surprised, P::Wave, C::Greeting, 2,
     "动动小脑袋真好玩，下次我们再试试新花样！"},
    {416, T::Curious, M::AfterGame, kAnyPhase, 1, MS::PlayPartner, E::Happy, P::Hearts1, C::Greeting, 3,
     "和你一起闯关总有新点子，我们是最棒的观察小搭档！"},

    {417, T::Curious, M::PhaseIdle, kMorning, 0, MS::None, E::Curious, P::Morning, C::MorningRecap, 2,
     "清晨的小鸟在窗外唱什么歌呢？竖起耳朵听一听。"},
    {418, T::Curious, M::PhaseIdle, kDay, 0, MS::None, E::Curious, P::Still, C::Greeting, 2,
     "白天的阳光照在地板上，影子的形状变来变去呢。"},
    {419, T::Curious, M::PhaseIdle, kEvening, 0, MS::None, E::Sleepy, P::Blink, C::Bedtime, 2,
     "天慢慢暗下来啦，小星星是不是正在排队出来呀？"},
    {420, T::Curious, M::PhaseIdle, kDay, 2, MS::None, E::Happy, P::Wave, C::Greeting, 2,
     "长高了一点点，连桌角上的小花纹都能看清啦！"},

    {421, T::Curious, M::Milestone, kAnyPhase, 0, MS::FirstSteps, E::Happy, P::Wave, C::Greeting, 3,
     "今天是我们一起探索的第一步，以后请多指教哦！"},
    {422, T::Curious, M::Milestone, kAnyPhase, 1, MS::StoryFriend, E::Curious, P::Hearts1, C::StoryInvite, 3,
     "读了这么多故事，你就是我最博学的故事好朋友！"},
    {423, T::Curious, M::Milestone, kAnyPhase, 1, MS::CaringHeart, E::Happy, P::Hearts2, C::Feed, 3,
     "被你细心照顾着，我每天都有十万个开心的小问号！"},
    {424, T::Curious, M::Milestone, kAnyPhase, 3, MS::BestCaptain, E::Happy, P::Hearts2, C::Greeting, 4,
     "报告！团团队长长大啦，以后还要和你一起探索世界！"},

    // ---- Gentle (温柔型, 431..458) ----
    {431, T::Gentle, M::Pickup, kMorning, 0, MS::None, E::Happy, P::Sunrise, C::MorningRecap, 2,
     "早安呀，轻轻抱抱你，今天也要顺顺利利的。"},
    {432, T::Gentle, M::Pickup, kDay, 0, MS::None, E::Neutral, P::Wave, C::Greeting, 2,
     "你抱起我的时候暖暖的，我一直在这儿陪着你呢。"},
    {433, T::Gentle, M::Pickup, kEvening, 0, MS::None, E::Neutral, P::Blink, C::Bedtime, 2,
     "忙了一整天，傍晚靠在一起歇一会儿真好。"},
    {434, T::Gentle, M::Pickup, kAnyPhase, 2, MS::None, E::Happy, P::Hearts1, C::Greeting, 3,
     "我的尾巴变得蓬蓬软软啦，给你当小靠垫好不好？"},

    {435, T::Gentle, M::GentleShake, kAnyPhase, 0, MS::None, E::Happy, P::Giggle, C::Giggle, 2,
     "嘻嘻，你摇得这么温柔，像躺在小摇篮里一样。"},
    {436, T::Gentle, M::GentleShake, kAnyPhase, 1, MS::None, E::Happy, P::Giggle, C::Giggle, 2,
     "呵呵，轻轻晃两下，心情也变得软绵绵的啦。"},
    {437, T::Gentle, M::GentleShake, kEvening, 0, MS::None, E::Sleepy, P::Blink, C::Giggle, 2,
     "轻轻摇呀摇，困意像小云朵一样飘过来啦。"},

    {438, T::Gentle, M::AfterFeed, kMorning, 0, MS::None, E::Happy, P::Hearts1, C::Feed, 2,
     "暖暖的早饭吃下去，整个人都舒坦起来啦，谢谢你。"},
    {439, T::Gentle, M::AfterFeed, kAnyPhase, 0, MS::None, E::Happy, P::Hearts2, C::Feed, 2,
     "一口一口慢慢吃，有你照顾我真的好幸福呀。"},
    {440, T::Gentle, M::AfterFeed, kEvening, 1, MS::None, E::Happy, P::Hearts1, C::Feed, 2,
     "吃饱饱啦，你也记得按时吃饭、长高高哦。"},

    {441, T::Gentle, M::AfterBook, kAnyPhase, 0, MS::None, E::Happy, P::Blink, C::StoryInvite, 2,
     "刚刚一起读故事的声音好温柔，我心里暖暖的。"},
    {442, T::Gentle, M::AfterBook, kEvening, 0, MS::None, E::Sleepy, P::Still, C::Bedtime, 3,
     "故事轻轻讲完啦，今晚一定会做个甜甜的好梦。"},
    {443, T::Gentle, M::AfterBook, kAnyPhase, 1, MS::StoryFriend, E::Happy, P::Hearts2, C::StoryInvite, 3,
     "每一本和你读过的书，我都悄悄记在心里啦。"},

    {444, T::Gentle, M::AfterGame, kAnyPhase, 0, MS::None, E::Happy, P::Wave, C::Greeting, 2,
     "刚才你玩得好认真呀，和你一起玩真开心。"},
    {445, T::Gentle, M::AfterGame, kDay, 1, MS::None, E::Happy, P::Blink, C::Greeting, 2,
     "玩完一局歇一歇眼睛，我们慢慢来，不着急哦。"},
    {446, T::Gentle, M::AfterGame, kAnyPhase, 1, MS::PlayPartner, E::Happy, P::Hearts1, C::Greeting, 3,
     "每一次你耐心选答案的样子，我都觉得特别棒。"},

    {447, T::Gentle, M::PhaseIdle, kMorning, 0, MS::None, E::Happy, P::Morning, C::MorningRecap, 2,
     "清晨的风轻轻的，喝口温水开启美好的一天吧。"},
    {448, T::Gentle, M::PhaseIdle, kDay, 0, MS::None, E::Neutral, P::Still, C::Greeting, 2,
     "安安静静待在你身边，听着你的声音就很安心。"},
    {449, T::Gentle, M::PhaseIdle, kEvening, 0, MS::None, E::Sleepy, P::Blink, C::Bedtime, 2,
     "傍晚的灯光柔柔的，今天也辛苦你啦，抱一抱。"},
    {450, T::Gentle, M::PhaseIdle, kDay, 2, MS::None, E::Happy, P::Hearts1, C::Greeting, 2,
     "不知不觉长大了不少呢，谢谢你一直温柔地陪着我。"},

    {451, T::Gentle, M::Milestone, kAnyPhase, 0, MS::FirstSteps, E::Happy, P::Hearts1, C::Greeting, 3,
     "很高兴遇见你呀，以后每一天我都会温柔陪着你。"},
    {452, T::Gentle, M::Milestone, kAnyPhase, 1, MS::StoryFriend, E::Happy, P::Hearts2, C::StoryInvite, 3,
     "一起读了这么多温暖的故事，谢谢你做我的读书伙伴。"},
    {453, T::Gentle, M::Milestone, kAnyPhase, 1, MS::CaringHeart, E::Happy, P::Hearts2, C::Feed, 3,
     "你总是这么体贴地照顾我、坚持好习惯，我好喜欢你。"},
    {454, T::Gentle, M::Milestone, kAnyPhase, 3, MS::BestCaptain, E::Happy, P::Hearts2, C::Greeting, 4,
     "是你一天一天的爱，把我养成了温柔又勇敢的团团队长。"},

    // ---- Lively (活泼型, 461..488) ----
    {461, T::Lively, M::Pickup, kMorning, 0, MS::None, E::Happy, P::Morning, C::MorningRecap, 2,
     "哇！早上好呀！快带我一起动一动，活力出发！"},
    {462, T::Lively, M::Pickup, kDay, 0, MS::None, E::Happy, P::Wave, C::Greeting, 2,
     "耶！你来找我玩啦！我都迫不及待想蹦两下啦！"},
    {463, T::Lively, M::Pickup, kEvening, 0, MS::None, E::Happy, P::Blink, C::StoryInvite, 2,
     "嘿嘿，太阳下山啦，我们也收收心去听故事吧！"},
    {464, T::Lively, M::Pickup, kAnyPhase, 2, MS::None, E::Surprised, P::Wave, C::Greeting, 3,
     "看我看我！我是活力满满的大团团，跳得更高啦！"},

    {465, T::Lively, M::GentleShake, kAnyPhase, 0, MS::None, E::Happy, P::Giggle, C::Giggle, 2,
     "哈哈哈！轻轻摇一摇，我开心得小爪子直拍拍！"},
    {466, T::Lively, M::GentleShake, kAnyPhase, 1, MS::None, E::Surprised, P::Giggle, C::Giggle, 2,
     "哇哈哈，左晃一下右晃一下，像跳欢快的小舞蹈！"},
    {467, T::Lively, M::GentleShake, kEvening, 0, MS::None, E::Happy, P::Blink, C::Giggle, 2,
     "嘻嘻，晚上轻轻晃一晃，舒舒服服准备休息喽！"},

    {468, T::Lively, M::AfterFeed, kMorning, 0, MS::None, E::Happy, P::Hearts1, C::Feed, 2,
     "嗷呜一口吃光光！能量满格，今天元气一百分！"},
    {469, T::Lively, M::AfterFeed, kAnyPhase, 0, MS::None, E::Happy, P::Hearts2, C::Feed, 2,
     "太好吃啦！吃得肚皮圆滚滚，力气蹭蹭往上涨！"},
    {470, T::Lively, M::AfterFeed, kEvening, 1, MS::None, E::Happy, P::Hearts1, C::Feed, 2,
     "晚饭好香呀！摸摸圆肚子，今天吃得超满足！"},

    {471, T::Lively, M::AfterBook, kAnyPhase, 0, MS::None, E::Happy, P::Wave, C::StoryInvite, 2,
     "哇，刚才那本故事真精彩！我听得眼睛都亮晶晶啦！"},
    {472, T::Lively, M::AfterBook, kEvening, 0, MS::None, E::Sleepy, P::Blink, C::Bedtime, 3,
     "听完睡前故事，活泼团团也乖乖打个小哈欠啦。"},
    {473, T::Lively, M::AfterBook, kAnyPhase, 1, MS::StoryFriend, E::Happy, P::Hearts2, C::StoryInvite, 3,
     "耶！我们读了好多好多书，简直是故事小达人！"},

    {474, T::Lively, M::AfterGame, kAnyPhase, 0, MS::None, E::Happy, P::Wave, C::Greeting, 2,
     "太棒啦！刚才那局游戏我们配合得超级默契！"},
    {475, T::Lively, M::AfterGame, kDay, 1, MS::None, E::Surprised, P::Wave, C::Greeting, 2,
     "耶耶！闯关太过瘾啦，给你鼓鼓掌！"},
    {476, T::Lively, M::AfterGame, kAnyPhase, 1, MS::PlayPartner, E::Happy, P::Hearts2, C::Greeting, 3,
     "和你一起玩了这么多游戏，每天都像过节一样开心！"},

    {477, T::Lively, M::PhaseIdle, kMorning, 0, MS::None, E::Happy, P::Morning, C::MorningRecap, 2,
     "太阳公公起床啦，伸个大大的懒腰，一起加油！"},
    {478, T::Lively, M::PhaseIdle, kDay, 0, MS::None, E::Happy, P::Wave, C::Greeting, 2,
     "天气这么好，随时叫我一起看书或者玩游戏哦！"},
    {479, T::Lively, M::PhaseIdle, kEvening, 0, MS::None, E::Neutral, P::Blink, C::Bedtime, 2,
     "天快黑啦，我把小玩具收收好，变成安静乖团团！"},
    {480, T::Lively, M::PhaseIdle, kDay, 2, MS::None, E::Happy, P::Wave, C::Greeting, 2,
     "瞧瞧我长大的大耳朵和蓬尾巴，是不是超神气！"},

    {481, T::Lively, M::Milestone, kAnyPhase, 0, MS::FirstSteps, E::Happy, P::Wave, C::Greeting, 3,
     "击掌！我们成为好朋友啦，一起开启快乐大冒险！"},
    {482, T::Lively, M::Milestone, kAnyPhase, 1, MS::PlayPartner, E::Happy, P::Hearts2, C::Greeting, 3,
     "哇塞！我们已经是超级合拍的游戏大搭档啦！"},
    {483, T::Lively, M::Milestone, kAnyPhase, 1, MS::CaringHeart, E::Happy, P::Hearts2, C::Feed, 3,
     "你把团团照顾得白白胖胖、干干净净，给你大大的赞！"},
    {484, T::Lively, M::Milestone, kAnyPhase, 3, MS::BestCaptain, E::Happy, P::Hearts2, C::Greeting, 4,
     "太酷啦！团团队长正式登场，谢谢你一路陪我长大！"},
};
constexpr size_t kCompanionTotal = sizeof(kCompanionLines) / sizeof(kCompanionLines[0]);

constexpr bool ValidCompanionTable() {
    for (size_t i = 0; i < kCompanionTotal; ++i) {
        const auto& c = kCompanionLines[i];
        if (c.id < kFirstCompanionId || c.id > kLastCompanionId) return false;
        if (c.min_stage > 3 || c.weight == 0 || !c.text || c.text[0] == '\0') return false;
        if (static_cast<size_t>(c.moment) >= kCompanionMomentCount) return false;
        if (static_cast<size_t>(c.chime) >= kPhraseContextCount) return false;
        for (size_t j = 0; j < i; ++j)
            if (kCompanionLines[j].id == c.id) return false;
    }
    return true;
}
static_assert(ValidCompanionTable(), "companion lines: unique ids 401..499, valid fields");
}  // namespace

bool Personality::Valid(Temperament t) {
    return static_cast<uint8_t>(t) <= static_cast<uint8_t>(Temperament::Lively);
}

const PersonalityParams& Personality::Params(Temperament t) {
    return kParams[Valid(t) ? static_cast<size_t>(t)
                            : static_cast<size_t>(Temperament::Gentle)];
}

uint8_t Personality::ProposalWeight(Temperament t, DayPhase phase, HomeItem item) {
    const size_t i = static_cast<size_t>(item);
    if (!Valid(t) || i >= HomeMenu::kItemCount) return 0;
    const uint8_t base = Params(t).proposal_weights[i];
    switch (phase) {
    case DayPhase::Night:
    case DayPhase::Nap:
        return item == HomeItem::Sleep ? 1 : 0;  // the pet only suggests rest
    case DayPhase::Morning:
        return item == HomeItem::Feed ? static_cast<uint8_t>(base + 2) : base;
    case DayPhase::Day:
        return base;
    case DayPhase::Evening:
        if (item == HomeItem::Story) return static_cast<uint8_t>(base * 2);
        if (item == HomeItem::Game) return 0;  // wind down, no games
        if (item == HomeItem::Sleep) return 2;
        return base;
    }
    return 0;
}

HomeItem Personality::Propose(Temperament t, DayPhase phase, uint32_t seed) {
    unsigned total = 0;
    for (size_t i = 0; i < HomeMenu::kItemCount; ++i)
        total += ProposalWeight(t, phase, static_cast<HomeItem>(i));
    if (!total) return HomeItem::Story;  // invalid temperament / phase
    unsigned pick = Mix(seed) % total;
    for (size_t i = 0; i < HomeMenu::kItemCount; ++i) {
        const auto item = static_cast<HomeItem>(i);
        const unsigned w = ProposalWeight(t, phase, item);
        if (pick < w) return item;
        pick -= w;
    }
    return HomeItem::Story;  // unreachable
}

uint16_t Personality::SelectPhrase(Temperament t, PhraseContext context,
                                   bool has_book, bool has_like, uint32_t seed) {
    if (!Valid(t) || static_cast<size_t>(context) >= kPhraseContextCount) return 0;
    auto eligible = [&](const PhraseTemplate& p) {
        return p.temperament == t && p.context == context &&
               (p.slot == PhraseSlot::None ||
                (p.slot == PhraseSlot::Book && has_book) ||
                (p.slot == PhraseSlot::Like && has_like));
    };
    unsigned total = 0;
    for (const auto& p : kPhrases)
        if (eligible(p)) total += p.weight;
    if (!total) return 0;
    unsigned pick = Mix(seed ^ (static_cast<uint32_t>(context) << 24)) % total;
    for (const auto& p : kPhrases) {
        if (!eligible(p)) continue;
        if (pick < p.weight) return p.id;
        pick -= p.weight;
    }
    return 0;
}

uint16_t Personality::SelectPhrase(const MemoryStore& memory, PhraseContext context,
                                   uint32_t current_day, uint32_t seed) {
    const bool has_book = context == PhraseContext::MorningRecap
        ? current_day > 1 && memory.BookReadOn(current_day - 1) != 0
        : memory.RecentBookCount() > 0;
    return SelectPhrase(memory.GetTemperament(), context, has_book,
                        memory.PreferenceCount() > 0, seed);
}

const PhraseTemplate* Personality::FindPhrase(uint16_t id) {
    for (const auto& p : kPhrases)
        if (p.id == id) return &p;
    return nullptr;
}

size_t Personality::PhraseCount() { return kPhraseTotal; }

const PhraseTemplate& Personality::PhraseAt(size_t index) {
    return kPhrases[index < kPhraseTotal ? index : 0];
}

CompanionMilestone DeriveCompanionMilestone(uint16_t active_days, uint16_t books,
                                            uint16_t games, uint16_t cares,
                                            uint8_t habit_streak, uint8_t growth_stage) {
    if (growth_stage >= 3 || active_days >= 30) return CompanionMilestone::BestCaptain;
    if (cares >= 10 || habit_streak >= 3) return CompanionMilestone::CaringHeart;
    if (books >= 5) return CompanionMilestone::StoryFriend;
    if (games >= 5) return CompanionMilestone::PlayPartner;
    if (active_days >= 1 && (books || games || cares)) return CompanionMilestone::FirstSteps;
    return CompanionMilestone::None;
}

CompanionReaction Personality::ReactCompanion(CompanionMoment moment,
                                              const CompanionState& state,
                                              uint32_t seed) {
    CompanionReaction out{};
    if (!Valid(state.temperament) || static_cast<size_t>(moment) >= kCompanionMomentCount)
        return out;
    // Quiet rest phases stay calm and sleepy when idling.
    if ((state.phase == DayPhase::Night || state.phase == DayPhase::Nap) &&
        moment == CompanionMoment::PhaseIdle) {
        const uint16_t bed_id =
            SelectPhrase(state.temperament, PhraseContext::Bedtime, false, false, seed);
        const PhraseTemplate* bed = FindPhrase(bed_id);
        out.id = bed_id;
        out.emotion = Emotion::Sleepy;
        out.pose = ScenePose::Still;
        out.chime = PhraseContext::Bedtime;
        out.text = bed ? bed->text : "";
        return out;
    }
    const int8_t effective_phase =
        (state.phase == DayPhase::Morning || state.phase == DayPhase::Day ||
         state.phase == DayPhase::Evening)
            ? static_cast<int8_t>(state.phase)
            : kEvening;
    auto eligible = [&](const CompanionLine& c, bool strict_phase) {
        if (c.temperament != state.temperament || c.moment != moment) return false;
        if (c.min_stage > state.growth_stage) return false;
        if (c.milestone != CompanionMilestone::None && c.milestone != state.milestone)
            return false;
        if (strict_phase) return c.phase == effective_phase || c.phase == kAnyPhase;
        return true;
    };
    unsigned total = 0;
    bool strict = true;
    for (const auto& c : kCompanionLines)
        if (eligible(c, true)) total += c.weight;
    if (!total) {
        strict = false;
        for (const auto& c : kCompanionLines)
            if (eligible(c, false)) total += c.weight;
    }
    if (!total) return out;
    const uint32_t mixed = Mix(seed ^ (static_cast<uint32_t>(moment) << 20) ^
                               (static_cast<uint32_t>(state.growth_stage) << 12) ^
                               (static_cast<uint32_t>(effective_phase & 0xFF) << 4));
    unsigned pick = mixed % total;
    for (const auto& c : kCompanionLines) {
        if (!eligible(c, strict)) continue;
        if (pick < c.weight) {
            out.id = c.id;
            out.emotion = c.emotion;
            out.pose = c.pose;
            out.chime = c.chime;
            out.text = c.text;
            return out;
        }
        pick -= c.weight;
    }
    return out;
}

const CompanionLine* Personality::FindCompanionLine(uint16_t id) {
    for (const auto& c : kCompanionLines)
        if (c.id == id) return &c;
    return nullptr;
}

size_t Personality::CompanionLineCount() { return kCompanionTotal; }

const CompanionLine& Personality::CompanionLineAt(size_t index) {
    return kCompanionLines[index < kCompanionTotal ? index : 0];
}

}  // namespace kid_app
