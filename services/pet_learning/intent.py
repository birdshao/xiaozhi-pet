"""Deterministic speech intents, intentionally *not* a general LLM safety filter.

Every speech response here is fixed and reviewed, or an approved book page.
No arbitrary model output is accepted or sent to TTS by this adapter.
"""
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable


def _normalize(text: str) -> str:
    return re.sub(r"[\s，。？！、!?,.]+", "", text.strip()).lower()


def resolve(text: str, snapshot: dict[str, Any],
            approved_page: Callable[[str, int], dict[str, Any] | None]) -> dict[str, Any]:
    if not isinstance(text, str) or not 0 < len(text) <= 120:
        return {
            "kind": "fallback", "action": None,
            "tts_text": "我没听清，可以请大人帮我们再说一次吗？",
        }

    phrase = _normalize(text)
    # Fixed commands are proposals only: the device's durable PetController
    # must perform and ACK the action. No LLM is permitted to award points.
    commands = {
        "喂宠物": ("PET_FEED", "好呀，我们给小宠物喂一口。"),
        "喂食": ("PET_FEED", "好呀，我们给小宠物喂一口。"),
        "下一页": ("PAGE_NEXT", "我们翻到下一页。"),
        "翻页": ("PAGE_NEXT", "我们翻到下一页。"),
        "继续故事": ("PAGE_NEXT", "我们翻到下一页。"),
        "结束故事": ("STORY_STOP", "故事先读到这里。"),
        "退出故事": ("STORY_STOP", "故事先读到这里。"),
    }
    if phrase in commands:
        action, response = commands[phrase]
        if snapshot["quiet"]:
            return {"kind": "fallback", "action": None, "tts_text": "现在是安静时间，我们轻轻休息吧。"}
        if action in {"PAGE_NEXT", "STORY_STOP"} and snapshot["mode"] != "STORY":
            return {"kind": "fallback", "action": None, "tts_text": "我们先选一本绘本吧。"}
        if action == "PAGE_NEXT" and (
            not snapshot["active_book"] or
            approved_page(snapshot["active_book"], snapshot["active_page"] + 1) is None
        ):
            return {"kind": "fallback", "action": None, "tts_text": "这本故事已经到最后一页啦。"}
        return {"kind": "local_command", "action": action, "tts_text": response}

    if phrase in {"这一页讲了什么", "当前页是什么", "读这一页", "这一页是什么"}:
        if snapshot["mode"] == "STORY" and snapshot["active_book"]:
            page = approved_page(snapshot["active_book"], snapshot["active_page"])
            if page is not None:
                return {
                    "kind": "approved_content", "action": None,
                    "tts_text": page["text"], "book_id": page["book_id"],
                    "page": page["page"],
                }
        return {"kind": "fallback", "action": None, "tts_text": "我们先选一本家长准备好的绘本吧。"}

    # Safe, conservative MVP: never send unknown ASR to an LLM or TTS.
    # Parents can enable chat later, only after a separate end-to-end content
    # review layer is implemented and proven to gate *every* TTS fragment.
    return {
        "kind": "fallback", "action": None,
        "tts_text": "我们可以看看绘本，或者请家人一起聊聊这个问题。",
    }


# --- S5 fixed-command matcher (V5_V6_SERVER_PLAN §6.2) -----------------------
#
# The ONLY producer of device actions. Page Q&A and (later) open chat never
# call it for an action, and nothing here accepts model output.

ACTIONS = frozenset({
    "SLEEP_REQUEST", "PAGE_NEXT", "PAGE_PREV", "OPEN_READER", "OPEN_GAME",
    "PET_FEED", "PET_GROOM", "GO_HOME",
    # V8-03: proposals only; the device decides, voice never rewards.
    "ASK_NEEDS", "PLAY_SONG", "TELL_JOKE", "START_BRUSH", "START_WASH",
    # V11: English flashcards shelf proposal.
    "OPEN_ENGLISH",
    # V17: Direct Hanzi & Classical Poetry card-deck launches.
    "OPEN_HANZI", "OPEN_POETRY",
    # V22: Direct Thinking Courses ("思维课") launch for 3-year-old zero-menu UX.
    "OPEN_THINKING",
    # V23: Voice toggle for wake-word-free direct talk (persisted to NVS).
    "HANDS_FREE_ON", "HANDS_FREE_OFF",
    # V25: Universal zero-button UI primitives, full care/album/diary direct launches,
    # volume control, sleep cancel, and quiet stop-talk.
    "UI_NEXT", "UI_PREV", "UI_CONFIRM", "UI_BACK", "UI_REPEAT",
    "PICK_ONE", "PICK_TWO", "PICK_THREE", "PICK_FOUR", "PICK_FIVE", "PICK_SIX",
    "START_QUIZ",
    "OPEN_CARE", "PET_BATH", "PET_TICKLE", "PET_DRESS", "OPEN_ALBUM", "OPEN_DIARY",
    "VOL_UP", "VOL_DOWN", "CANCEL_SLEEP", "STOP_TALK",
    # V26: Direct submenu categories, Sound/Move games, all Thinking Courses & 15 English decks.
    "OPEN_TODAY", "OPEN_MOVE", "OPEN_SOUND",
    "PLAY_GUESS", "PLAY_GUESS_CAR", "PLAY_GUESS_MUS", "PLAY_GUESS_HOM",
    "OPEN_RHYTHM", "OPEN_PARROT", "PLAY_CANDLE", "PLAY_CLAP",
    "PLAY_BALL", "PLAY_PEEK", "PLAY_MAZE", "PLAY_STATUE", "PLAY_TREE", "PLAY_DICE", "PLAY_DAYNIGHT",
    "COURSE_COUNT", "COURSE_COMPARE", "COURSE_ADDSUB", "COURSE_PATTERN", "COURSE_SEQ",
    "COURSE_ODD", "COURSE_CLASS", "COURSE_SIZE", "COURSE_SHAPE", "COURSE_HALF",
    "COURSE_SHADOW", "COURSE_WHERE", "COURSE_LR", "COURSE_DIFF", "COURSE_MEM", "COURSE_MEM_SIX",
    "COURSE_BABY", "COURSE_CLOCK", "COURSE_WEATH", "COURSE_EMOT", "COURSE_SAFE", "COURSE_QUIZ",
    "ENG_ANIMALS", "ENG_FRUITS", "ENG_FOOD", "ENG_VEHICLES", "ENG_BODY", "ENG_CLOTHES",
    "ENG_DAILY", "ENG_NATURE", "ENG_COLORS", "ENG_NUMBERS", "ENG_ACTIONS", "ENG_FEELINGS",
    "ENG_SCHOOL", "ENG_SPORTS", "ENG_FAMILY",
})
# Spoken as a question on purpose ("团团饿了吗？"): the question mark is allowed.
QUESTION_OK = frozenset({"ASK_NEEDS"})
# Bedtime talk is welcome in quiet hours (the device runs its one sleep flow); "唱首歌"
# then opens the player with lullabies only, quietly (the device filters).
QUIET_OK = frozenset({
    "SLEEP_REQUEST", "PLAY_SONG", "HANDS_FREE_OFF",
    "VOL_DOWN", "STOP_TALK", "CANCEL_SLEEP",
})


@dataclass(frozen=True)
class FixedMatch:
    """`action` is set only for local_command rows; `topic` for server-answered rows."""
    kind: str                  # "local_command" | "time" | "date" | "weather" | "battery" | "mailbox"
    reason: str
    action: str | None = None
    tts_text: str = ""


def normalize_speech(text: str) -> str:
    """NFKC, casefold, then drop whitespace, punctuation and control characters."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in folded if unicodedata.category(c)[0] not in "PZC")


# The device may still refuse (low battery, a book is open ...), so commands whose
# activity can be refused get a neutral confirmation instead of a promise.
NEUTRAL = "好的，我们来准备一下。"


# The reviewed confirmation for each action (its first row below): open chat speaks this,
# never model text, when the model asks the device for an action (ADR-016).
ACTION_REPLIES: dict[str, str] = {}


def _commands() -> dict[str, FixedMatch]:
    rows = {
        ("SLEEP_REQUEST", "好的，我们准备睡觉啦。"): (
            "团团睡觉", "团团睡觉吧", "我们睡觉吧", "我们睡觉了",
            "去睡觉", "去睡觉吧", "我要睡觉", "我要睡觉了", "我想睡觉", "我想睡觉了",
            "团团去睡觉", "团团睡觉了", "睡觉吧", "睡觉啦",
        ),
        ("PAGE_NEXT", "我们翻到下一页。"): (
            "下一页", "下一页吧", "翻页", "翻到下一页", "往后翻", "翻下一页",
            "换一页", "换一批", "往后看", "后面一页", "往右翻",
        ),
        ("PAGE_PREV", "我们翻到上一页。"): (
            "上一页", "上一页吧", "翻到上一页", "返回上一页", "往前翻", "翻上一页",
            "前面一页", "往前看", "往左翻", "回到上一页",
        ),
        ("OPEN_READER", "好呀，我们来讲故事。"): (
            "讲故事", "讲故事吧", "讲个故事", "读绘本", "读绘本吧", "看绘本", "打开绘本", "听故事", "我要听故事", "看故事",
            "团团讲故事", "团团讲个故事", "给我讲故事", "给我讲个故事", "我想听故事", "我要看绘本", "我想看绘本",
            "团团读绘本", "团团看绘本", "听个故事", "读个绘本", "讲一个故事", "给我读绘本",
        ),
        ("OPEN_GAME", "好呀，我们来玩游戏。"): (
            "玩游戏", "玩游戏吧", "玩个游戏", "我要玩游戏", "打开游戏", "做游戏", "和团团玩",
            "团团玩游戏", "团团玩个游戏", "我想玩游戏", "陪我玩", "陪我玩吧", "和我玩",
            "一起玩", "一起玩吧", "来玩游戏", "我们来玩游戏", "玩个小游戏", "玩小游戏",
        ),
        ("PET_FEED", "好呀，选一样好吃的喂团团吧。"): (
            "喂宠物", "喂团团", "喂食", "喂宠物吧", "喂团团吧", "给团团喂食", "给团团吃饭",
            "给团团吃东西", "给团团喂东西", "喂点吃的", "喂它吃东西", "喂团团吃饭",
            "团团吃饭", "团团吃饭吧", "喂一下团团", "我要喂团团", "我想喂团团",
        ),
        ("PET_GROOM", "好呀，我们给团团梳梳毛。"): (
            "给团团梳毛", "团团梳毛", "梳毛", "给团团梳梳毛", "梳梳毛", "帮团团梳毛",
            "帮团团梳梳毛", "给它梳毛", "给小宠物梳毛",
        ),
        ("GO_HOME", "好的，我们回首页。"): (
            "回家", "回首页", "回到首页", "回家吧", "回到主页", "回主页", "返回首页", "返回主页",
            "团团回首页", "团团回家", "回到主页面", "回主页面", "退出", "退回首页", "首页吧",
            "回首页吧", "我们回首页", "我们回首页吧", "团团回首页吧", "团团我们回首页",
            "团团我们回首页吧", "我要回首页", "我想回首页", "回到首页吧", "返回首页吧", "回主页吧",
        ),
        ("ASK_NEEDS", "我来看看团团的小肚子。"): ("团团饿了吗", "团团饿不饿", "团团饿了没有", "团团肚子饿吗", "你饿了吗", "你饿不饿", "团团渴了吗", "团团困了吗"),
        ("PLAY_SONG", NEUTRAL): (
            "唱首歌", "唱首歌吧", "唱个歌", "唱歌", "团团唱首歌", "团团唱歌", "放首歌", "听儿歌", "唱儿歌", "放儿歌", "唱摇篮曲",
            "唱一首歌", "给我唱首歌", "给我唱一首歌", "团团唱一首歌", "团团唱个歌", "放一首歌",
            "我想听歌", "我要听歌", "听首歌", "听歌", "放首儿歌", "唱首儿歌", "放摇篮曲",
        ),
        ("SLEEP_REQUEST", "晚安，做个好梦。"): ("晚安", "团团晚安", "晚安团团", "说晚安"),
        ("TELL_JOKE", ""): (
            "讲个笑话", "讲笑话", "讲个笑话吧", "说个笑话", "团团讲个笑话",
            "团团讲笑话", "给我讲个笑话", "给我讲笑话", "讲一个笑话", "再来个笑话", "再讲个笑话", "听笑话", "听个笑话",
        ),
        ("START_BRUSH", NEUTRAL): (
            "刷牙", "刷牙吧", "团团刷牙", "我们刷牙", "该刷牙了",
            "去刷牙", "去刷牙吧", "我要刷牙", "我想刷牙", "我们刷牙吧", "一起刷牙",
        ),
        ("START_WASH", NEUTRAL): (
            "洗手", "洗手吧", "团团洗手", "我们洗手", "去洗手",
            "去洗手吧", "我要洗手", "我想洗手", "我们洗手吧", "一起洗手", "洗洗手",
        ),
        ("OPEN_ENGLISH", "好呀，我们一起学英语。"): (
            "我要学英语", "学英语", "学英语吧", "我想学英语", "团团学英语",
            "打开英语", "英语卡片", "看英语卡片", "打开英语卡片", "英语词卡",
            "背单词", "读英语", "学单词", "团团学单词", "玩英语",
            "学英文", "读英文", "打开英文", "学英文卡片", "学英语单词",
            "团团教我学英语", "教我学英语",
            "english", "learn english", "english cards",
        ),
        ("OPEN_HANZI", "好呀，我们一起学象形识字。"): (
            "识字", "学识字", "学汉字", "认汉字", "认字", "象形识字", "识字卡片",
            "打开识字", "团团教我认字", "团团学识字", "我想学识字", "我要学识字", "看识字卡片",
            "我想学象形识字", "我要学象形识字", "学象形识字", "学象形字", "看象形识字",
        ),
        ("OPEN_POETRY", "好呀，我们一起来读古诗。"): (
            "古诗", "背古诗", "读古诗", "学古诗", "听古诗", "古诗童谣", "朗诵古诗",
            "古诗卡片", "打开古诗", "团团背古诗", "团团读古诗", "我想背古诗", "我要听古诗",
            "我想背一首古诗", "我要背一首古诗", "背一首古诗", "读一首古诗", "听一首古诗",
            "来一首古诗", "来首古诗", "我想读古诗", "我要背古诗", "背首古诗",
        ),
        ("OPEN_THINKING", "好呀，我们一起上思维课动动小脑筋。"): (
            "思维课", "上思维课", "打开思维课", "玩思维课", "我想上思维课", "我要上思维课",
            "团团上思维课", "动脑筋", "玩动脑筋", "我想动脑筋", "我要动脑筋",
            "四维课", "思维科",
        ),
        ("HANDS_FREE_ON", "好的，已经开启直接对话啦，以后在首页可以直接和我说话哦。"): (
            "开启免唤醒", "打开免唤醒", "开启直接对话", "打开直接对话", "开启免唤醒模式",
            "打开免唤醒模式", "不用叫名字", "可以直接说话", "开启自由对话", "打开自由对话",
        ),
        ("HANDS_FREE_OFF", "好的，已经关闭免唤醒啦，想找我时叫你好团团就可以。"): (
            "关闭免唤醒", "关掉免唤醒", "关闭直接对话", "关掉直接对话", "关闭免唤醒模式",
            "关掉免唤醒模式", "取消免唤醒", "要叫团团才说话", "关闭自由对话", "关掉自由对话",
        ),
        ("UI_NEXT", "好的，下一个。"): (
            "下一个", "下一张", "下一首", "下一关", "下一项", "后一个", "换一个", "换一张",
            "换一首", "换下一个", "换一首歌", "切歌", "切下一首", "往右", "往右选", "右移",
            "往下", "往下选", "看下一个", "看下一张", "下个", "下张", "下首", "下一单元",
        ),
        ("UI_PREV", "好的，上一个。"): (
            "上一个", "上一张", "上一首", "上一关", "上一项", "前一个", "回上一张", "换上一首",
            "往左", "往左选", "左移", "往上", "往上选", "看上一个", "看上一张",
            "上个", "上张", "上首", "上一单元",
        ),
        ("UI_CONFIRM", "好的。"): (
            "确认", "确定", "打开", "确认打开", "打开这个", "打开这本", "打开它", "选这个",
            "就这个", "就是这个", "就选这个", "选它", "点这个", "看这个", "进这个", "进入",
            "进这个菜单", "翻面", "看背面", "读中文", "中文意思", "什么意思", "看中文", "说中文",
            "开始", "开始玩", "暂停", "继续", "继续播放", "搓泡泡", "搓一搓", "洗一洗", "梳一下",
            "挠一下", "收玩具", "再玩一次", "再来一次", "再来一遍",
        ),
        ("UI_BACK", "好的，返回上一级。"): (
            "返回", "上一级", "回上一级", "返回上一级", "返回上级", "退回上一级", "退回上级",
            "退回", "退回菜单", "回菜单", "回去", "退出当前", "不玩这个了",
        ),
        ("UI_REPEAT", "好的，再听一遍。"): (
            "再读一遍", "再念一遍", "再听一遍", "再说一遍", "重读", "重读一遍", "重播",
            "再讲一遍", "再放一遍", "没听清题目", "再听一次", "再读一次", "重新读", "听发音", "怎么读",
        ),
        ("PICK_ONE", "选第一个。"): (
            "第一个", "选第一个", "选一", "第一本", "看第一本", "打开第一本",
            "左边", "左边那个", "选左边", "最左边", "第一张", "第一关", "第一项",
            "第一单元", "第一首", "选第一关", "玩第一关", "选第一单元",
        ),
        ("PICK_TWO", "选第二个。"): (
            "第二个", "选第二个", "选二", "第二本", "看第二本", "打开第二本",
            "中间", "中间那个", "选中间", "第二张", "第二关", "第二项",
            "第二单元", "第二首", "选第二关", "玩第二关", "选第二单元",
        ),
        ("PICK_THREE", "选第三个。"): (
            "第三个", "选第三个", "选三", "第三本", "看第三本", "打开第三本",
            "右边", "右边那个", "选右边", "最右边", "第三张", "第三关", "第三项",
            "第三单元", "第三首", "选第三关", "玩第三关", "选第三单元",
        ),
        ("PICK_FOUR", "选第四个。"): (
            "第四个", "选第四个", "选四", "第四本", "看第四本", "打开第四本",
            "第四张", "第四关", "第四项", "第四单元", "第四首", "选第四关", "玩第四关", "选第四单元",
        ),
        ("PICK_FIVE", "选第五个。"): (
            "第五个", "选第五个", "选五", "第五本", "看第五本", "打开第五本",
            "第五张", "第五关", "第五项", "第五单元", "第五首", "选第五关", "玩第五关", "选第五单元",
        ),
        ("PICK_SIX", "选第六个。"): (
            "第六个", "选第六个", "选六", "第六本", "看第六本", "打开第六本",
            "第六张", "第六关", "第六项", "第六单元", "第六首", "选第六关", "玩第六关", "选第六单元",
        ),
        ("START_QUIZ", "好呀，开始小测验吧。"): (
            "开始测验", "小测验", "单词测验", "英语测验", "考考我", "考我一下", "做测试", "开始测试",
        ),
        ("OPEN_CARE", "好呀，我们来看看怎么照顾团团。"): (
            "照顾团团", "照料团团", "打开照料", "宠物照料", "照顾宠物", "帮团团",
        ),
        ("PET_BATH", "好呀，给团团洗个泡泡澡。"): (
            "洗澡", "给团团洗澡", "团团洗澡", "洗泡泡澡", "洗个澡", "帮团团洗澡",
        ),
        ("PET_TICKLE", "哈哈，来给团团挠痒痒吧。"): (
            "挠痒痒", "给团团挠痒痒", "挠挠团团", "团团挠痒痒", "逗团团",
        ),
        ("PET_DRESS", "好呀，给团团挑身新衣服。"): (
            "换衣服", "换装", "给团团换衣服", "团团换衣服", "穿衣服", "打扮团团", "给团团换装",
        ),
        ("OPEN_ALBUM", "好呀，看看团团的贴纸册。"): (
            "贴纸册", "看贴纸", "打开贴纸册", "我的贴纸", "贴纸本", "看贴纸本",
        ),
        ("OPEN_DIARY", "好呀，看看今天的成长日记。"): (
            "成长日记", "看日记", "打开日记", "今天的日记", "团团日记", "看成长日记",
        ),
        ("VOL_UP", "声音调大一点啦。"): (
            "大点声", "声音大一点", "调大音量", "音量大一点", "大声一点", "声音大些", "加大音量",
        ),
        ("VOL_DOWN", "声音调小一点啦。"): (
            "小点声", "声音小一点", "调小音量", "音量小一点", "小声一点", "声音小些", "减小音量", "轻一点",
        ),
        ("CANCEL_SLEEP", "好的，先不睡啦。"): (
            "不睡了", "先不睡", "先不睡了", "取消睡觉", "别睡了", "不要睡觉", "不睡觉",
        ),
        ("STOP_TALK", "好的，我先安静。"): (
            "别说了", "停一下", "停止", "先停一下", "安静", "安静一下", "不要说了", "闭嘴", "停",
        ),
        # V26: Direct submenu categories, Sound/Move games, all Thinking Courses & 15 English decks.
        ("OPEN_TODAY", "好呀，看看今日推荐的游戏。"): (
            "今日推荐", "今天推荐", "打开今日推荐", "推荐游戏", "看今日推荐",
        ),
        ("OPEN_MOVE", "好呀，我们来玩动一动游戏。"): (
            "动一动", "玩动一动", "打开动一动", "运动游戏", "体感游戏", "动一动游戏",
        ),
        ("OPEN_SOUND", "好呀，我们来玩听声音游戏。"): (
            "听声音", "玩听声音", "打开听声音", "声音游戏", "音乐游戏", "玩声音",
        ),
        ("PLAY_GUESS", "好呀，一起来听一听谁在叫。"): (
            "听一听谁在叫", "谁在叫", "听动物叫", "猜动物声音", "猜声音", "动物声音", "玩谁在叫", "听一听",
        ),
        ("PLAY_GUESS_CAR", "好呀，来猜猜交通工具的声音。"): (
            "听交通声", "听汽车声", "猜车子声音", "听车声", "交通声音",
        ),
        ("PLAY_GUESS_MUS", "好呀，来猜猜乐器的声音。"): (
            "听乐器声", "听音乐声", "猜乐器", "猜乐器声音", "乐器声音",
        ),
        ("PLAY_GUESS_HOM", "好呀，来猜猜家里的声音。"): (
            "听家里声音", "生活声音", "猜家里声音", "家里声音",
        ),
        ("OPEN_RHYTHM", "好呀，一起来玩节奏乐队。"): (
            "节奏乐队", "玩节奏乐队", "打节奏", "敲鼓", "打鼓", "玩乐队", "打开节奏乐队",
        ),
        ("OPEN_PARROT", "好呀，团团来学你说话。"): (
            "学说话", "鹦鹉学舌", "小鹦鹉", "复读机", "玩学说话", "打开学说话",
        ),
        ("PLAY_CANDLE", "好呀，我们来玩吹蜡烛。"): (
            "吹蜡烛", "玩吹蜡烛", "打开吹蜡烛",
        ),
        ("PLAY_CLAP", "好呀，一起来拍拍手。"): (
            "拍拍手", "玩拍拍手", "拍手游戏", "打开拍拍手",
        ),
        ("PLAY_BALL", "好呀，我们来玩滚小球。"): (
            "滚小球", "玩滚小球", "打开滚小球", "小球游戏",
        ),
        ("PLAY_PEEK", "好呀，我们来玩躲猫猫。"): (
            "躲猫猫", "玩躲猫猫", "藏猫猫", "玩藏猫猫", "打开躲猫猫",
        ),
        ("PLAY_MAZE", "好呀，我们来玩走迷宫。"): (
            "走迷宫", "玩迷宫", "玩走迷宫", "小迷宫", "打开迷宫",
        ),
        ("PLAY_STATUE", "好呀，来玩一二三木头人。"): (
            "木头人", "一二三木头人", "玩木头人", "打开木头人",
        ),
        ("PLAY_TREE", "好呀，我们来玩摇大树。"): (
            "摇大树", "摇树", "摇苹果树", "玩摇大树",
        ),
        ("PLAY_DICE", "好呀，我们来玩摇骰子。"): (
            "摇骰子", "掷骰子", "玩骰子", "玩摇骰子",
        ),
        ("PLAY_DAYNIGHT", "好呀，我们来玩白天黑夜。"): (
            "白天黑夜", "白天和黑夜", "玩白天黑夜",
        ),
        ("COURSE_COUNT", "好呀，我们打开数一数。"): (
            "数一数", "学数数", "玩数一数", "打开数一数", "数一数思维课",
        ),
        ("COURSE_COMPARE", "好呀，我们打开比多少。"): (
            "比多少", "比一比多少", "玩比多少", "打开比多少",
        ),
        ("COURSE_ADDSUB", "好呀，我们打开加减法。"): (
            "加减法", "做加减法", "学加减法", "玩加减法", "打开加减法", "算术",
        ),
        ("COURSE_PATTERN", "好呀，我们打开找规律。"): (
            "找规律", "玩找规律", "打开找规律",
        ),
        ("COURSE_SEQ", "好呀，我们打开排顺序。"): (
            "排顺序", "按顺序", "玩排顺序", "打开排顺序", "排一排",
        ),
        ("COURSE_ODD", "好呀，我们打开找不同类。"): (
            "找不同类", "挑不同类", "哪个不一样", "玩找不同类", "打开找不同类",
        ),
        ("COURSE_CLASS", "好呀，我们打开分一分。"): (
            "分一分", "玩分一分", "打开分一分", "分类游戏",
        ),
        ("COURSE_SIZE", "好呀，我们打开排大小。"): (
            "排大小", "比大小", "玩排大小", "打开排大小",
        ),
        ("COURSE_SHAPE", "好呀，我们打开找形状。"): (
            "找形状", "认形状", "认识形状", "玩找形状", "打开找形状",
        ),
        ("COURSE_HALF", "好呀，我们打开拼一半。"): (
            "拼一半", "拼一拼", "找另一半", "玩拼一半", "打开拼一半",
        ),
        ("COURSE_SHADOW", "好呀，我们打开找影子。"): (
            "找影子", "配影子", "猜影子", "玩找影子", "打开找影子",
        ),
        ("COURSE_WHERE", "好呀，我们打开在哪里。"): (
            "在哪里", "找位置", "玩在哪里", "打开在哪里",
        ),
        ("COURSE_LR", "好呀，我们打开辨左右。"): (
            "辨左右", "分左右", "认左右", "玩辨左右", "打开辨左右",
        ),
        ("COURSE_DIFF", "好呀，我们打开找不同。"): (
            "找不同", "玩找不同", "打开找不同", "大家来找茬",
        ),
        ("COURSE_MEM", "好呀，我们打开翻翻乐。"): (
            "翻翻乐", "玩翻翻乐", "打开翻翻乐", "记忆翻牌", "翻牌游戏",
        ),
        ("COURSE_MEM_SIX", "好呀，我们打开六牌记忆。"): (
            "六牌记忆", "玩六牌记忆", "打开六牌记忆",
        ),
        ("COURSE_BABY", "好呀，我们打开找宝宝。"): (
            "找宝宝", "找妈妈", "玩找宝宝", "打开找宝宝", "动物宝宝",
        ),
        ("COURSE_CLOCK", "好呀，我们打开认时钟。"): (
            "认时钟", "看时钟", "学看时钟", "玩认时钟", "打开认时钟",
        ),
        ("COURSE_WEATH", "好呀，我们打开看天气游戏。"): (
            "认天气", "天气游戏", "玩看天气", "打开看天气",
        ),
        ("COURSE_EMOT", "好呀，我们打开猜心情。"): (
            "猜心情", "认表情", "看表情", "玩猜心情", "打开猜心情",
        ),
        ("COURSE_SAFE", "好呀，我们打开讲安全。"): (
            "讲安全", "安全课", "安全知识", "玩讲安全", "打开讲安全",
        ),
        ("COURSE_QUIZ", "好呀，我们打开综合挑战。"): (
            "综合挑战", "玩小测验", "综合测验", "玩综合挑战", "打开综合挑战",
        ),
        ("ENG_ANIMALS", "好呀，打开动物英语卡片。"): (
            "动物", "动物英语", "学动物英语", "动物卡片", "动物单词", "看动物英语", "打开动物", "选动物",
        ),
        ("ENG_FRUITS", "好呀，打开水果蔬菜英语卡片。"): (
            "水果", "水果蔬菜", "水果英语", "学水果英语", "水果卡片", "水果单词", "蔬菜英语", "打开水果", "选水果",
        ),
        ("ENG_FOOD", "好呀，打开食物饮料英语卡片。"): (
            "食物", "食物饮料", "美食", "食物英语", "学食物英语", "食物卡片", "饮料英语", "打开食物", "选食物",
        ),
        ("ENG_VEHICLES", "好呀，打开交通工具英语卡片。"): (
            "交通", "交通工具", "交通英语", "学交通英语", "汽车英语", "车子卡片", "打开交通", "选交通",
        ),
        ("ENG_BODY", "好呀，打开身体部位英语卡片。"): (
            "身体", "身体部位", "身体英语", "学身体英语", "五官英语", "打开身体", "选身体",
        ),
        ("ENG_CLOTHES", "好呀，打开衣服穿搭英语卡片。"): (
            "衣服", "衣服英语", "学衣服英语", "服装英语", "衣服卡片", "打开衣服", "选衣服",
        ),
        ("ENG_DAILY", "好呀，打开家居日常英语卡片。"): (
            "日常", "家居日常", "生活用品", "日常英语", "学日常英语", "家居英语", "打开日常", "选日常",
        ),
        ("ENG_NATURE", "好呀，打开自然太空英语卡片。"): (
            "自然", "大自然", "自然太空", "自然英语", "学自然英语", "太空英语", "打开自然", "选自然",
        ),
        ("ENG_COLORS", "好呀，打开颜色形状英语卡片。"): (
            "颜色", "颜色形状", "颜色英语", "学颜色英语", "颜色卡片", "学颜色", "打开颜色", "选颜色",
        ),
        ("ENG_NUMBERS", "好呀，打开数字时间英语卡片。"): (
            "数字", "数字时间", "数字英语", "学数字英语", "数字卡片", "打开数字", "选数字",
        ),
        ("ENG_ACTIONS", "好呀，打开常见动作英语卡片。"): (
            "动作", "常见动作", "动作英语", "学动作英语", "动词英语", "打开动作", "选动作",
        ),
        ("ENG_FEELINGS", "好呀，打开情绪感受英语卡片。"): (
            "心情英语", "情绪英语", "情绪感受", "感受英语", "表情英语",
        ),
        ("ENG_SCHOOL", "好呀，打开校园文具英语卡片。"): (
            "学校", "校园文具", "文具", "学校英语", "学学校英语", "文具英语", "打开学校", "选学校",
        ),
        ("ENG_SPORTS", "好呀，打开运动音乐英语卡片。"): (
            "运动英语", "音乐英语", "运动音乐", "体育英语", "乐器英语",
        ),
        ("ENG_FAMILY", "好呀，打开家庭人物英语卡片。"): (
            "家庭", "人物", "人物场所", "家庭英语", "学家庭英语", "家人英语", "人物英语", "打开家庭", "选家庭",
        ),
    }
    table = {}
    for (action, reply), phrases in rows.items():
        assert action in ACTIONS
        ACTION_REPLIES.setdefault(action, reply)
        for phrase in phrases:
            table[normalize_speech(phrase)] = FixedMatch("local_command", "fixed_command", action, reply)
    for phrase in (
        "几点了", "现在几点", "现在几点了", "现在几点钟", "几点钟了",
        "团团几点了", "团团现在几点", "团团现在几点了", "请问现在几点", "请问几点了", "现在什么时间",
    ):
        table[normalize_speech(phrase)] = FixedMatch("time", "tell_time")
    for phrase in (
        "今天几号", "今天是几号", "今天几月几号", "今天几月几日",
        "今天星期几", "今天是星期几", "今天周几", "今天是周几", "今天礼拜几",
        "今天是什么日子", "团团今天几号", "团团今天星期几",
        "星期几", "星期几啊", "星期几呀", "今天星期几啊", "今天星期几呀",
        "今天是星期几啊", "今天是星期几呀", "几号", "几号啊", "今天几号啊",
    ):
        table[normalize_speech(phrase)] = FixedMatch("date", "tell_date", None, "today")
    for phrase in (
        "明天几号", "明天是几号", "明天星期几", "明天是星期几", "明天周几", "明天是周几", "团团明天星期几",
    ):
        table[normalize_speech(phrase)] = FixedMatch("date", "tell_date", None, "tomorrow")
    for phrase in (
        "还有多少电", "还剩多少电", "电量还有多少", "团团还有多少电",
        "团团还剩多少电", "团团电量还有多少", "电量多少", "还有电吗", "快没电了吗",
    ):
        table[normalize_speech(phrase)] = FixedMatch("battery", "tell_battery")
    for phrase in (
        "天气怎么样", "天气如何", "今天天气怎么样", "今天天气怎么样啊", "今天天气如何",
        "今天什么天气", "今天冷不冷", "今天热不热", "外面冷不冷", "外面热不热",
        "外面下雨吗", "今天下雨吗", "今天会下雨吗", "现在下雨吗", "现在天气怎么样",
        "团团今天天气怎么样", "团团天气怎么样", "天气预报", "查天气", "看看天气",
    ):
        table[normalize_speech(phrase)] = FixedMatch("weather", "tell_weather", None, "today")
    for phrase in (
        "明天天气怎么样", "明天天气怎么样啊", "明天天气如何", "明天什么天气",
        "明天下雨吗", "明天会下雨吗", "明天冷不冷", "明天热不热", "团团明天天气怎么样",
    ):
        table[normalize_speech(phrase)] = FixedMatch("weather", "tell_weather", None, "tomorrow")
    for phrase in (
        "听留言", "听妈妈留言", "听爸爸留言", "妈妈留言", "爸爸留言", "爸爸妈妈留言",
        "有留言吗", "有什么留言", "听信", "收信", "读留言", "看看留言", "爸爸妈妈说什么",
    ):
        table[normalize_speech(phrase)] = FixedMatch("mailbox", "read_mailbox")
    for phrase in (
        "今天玩什么", "今天学什么", "今日计划", "今日成长计划", "今天做什么",
        "推荐玩什么", "团团今天玩什么", "团团今天学什么", "团团推荐玩什么", "今天玩点什么",
    ):
        table[normalize_speech(phrase)] = FixedMatch("daily_plan", "daily_plan")
    # Explicit alias table: only mis-recognitions confirmed on the real board
    # (docs/voice baseline 2026-11-09 & 2026-12-08) that cannot be another sentence. No edit
    # distance, no substring matching. Too short / ambiguous ones ("一页", "半业",
    # "一年了", "松下") are deliberately absent.
    for alias, canonical in _ALIASES.items():
        table[normalize_speech(alias)] = table[normalize_speech(canonical)]
    return table


_ALIASES = {
    "团睡觉": "团团睡觉",
    "团讲个笑话": "团团讲个笑话",
    "团讲笑话": "团团讲笑话",
    "团讲故事": "团团讲故事",
    "团现在几点了": "团团现在几点了",
    "团几点了": "团团几点了",
    "打开书下": "讲故事",
    "文团讲故事": "讲故事",
    # "讲故事" is also the shelf entry: V9 shows the shelf first when the card has 2+ books.
    "书架": "讲故事",
    "打开书架": "讲故事",
    "去书架": "讲故事",
    "看书架": "讲故事",
    # FunASR homophones confirmed on real board.
    "我想学校行识字": "我想学识字",
    "请妈妈留言": "听妈妈留言",
    "请爸爸留言": "听爸爸留言",
    "第一哥": "第一个",
    "第二哥": "第二个",
    "第三哥": "第三个",
    "第四哥": "第四个",
    "第五哥": "第五个",
    "第六哥": "第六个",
    "平一半": "拼一半",
    "拼一把": "拼一半",
    "思维克": "思维课",
    "听一听谁在教": "听一听谁在叫",
    # SherpaParaformerASR confirmed homophones for "看绘本" (kàn huì běn -> kāi huì ba).
    "开会": "看绘本",
    "开会吧": "看绘本",
    "开会本": "看绘本",
    "看会": "看绘本",
    "看会本": "看绘本",
    "看会吧": "看绘本",
    "看回本": "看绘本",
    "看慧本": "看绘本",
    "看灰本": "看绘本",
    "看绘吧": "看绘本",
    "读会本": "读绘本",
    "打开会本": "打开绘本",
    "我要开会": "我要看绘本",
    "我要开会吧": "我要看绘本",
    "我想开会": "我想看绘本",
    "我想开会吧": "我想看绘本",
    "大点生": "大点声",
    "小点生": "小点声",
}

_WAKE_NAMES = ("小智", "团团", "小知", "晓智")  # 小知/晓智: ASR mis-hearings seen on the board
_WAKE_FILLERS = ("团团", "呀", "啊", "哦", "哇", "啦", "嘿", "哎")
_F = "(?:%s)*" % "|".join(_WAKE_FILLERS)
_N = "(?:%s)" % "|".join(_WAKE_NAMES)
_WAKE_RE = re.compile("^%s(?:你好%s%s|%s%s你好)%s$" % (_F, _F, _N, _N, _F, _F))


def is_wake_only(text: str) -> bool:
    """True when the whole utterance is just the wake word (plus fillers)."""
    return _WAKE_RE.fullmatch(normalize_speech(text)) is not None


_FIXED = _commands()
PAGE_QA_PHRASES = frozenset(normalize_speech(p) for p in (
    "这一页讲了什么", "这页讲了什么", "当前页是什么", "读这一页", "这一页是什么"))


def _is_command_shaped(text: str) -> bool:
    """Reject utterances whose punctuation changes the meaning once stripped.

    A question ("团团睡觉？") is not a command, and "喂，团团！" is a call for
    attention, not "feed Tuantuan".
    """
    folded = unicodedata.normalize("NFKC", text)
    if "?" in folded:
        return False
    for index, char in enumerate(folded[:-1]):
        if char == "喂" and unicodedata.category(folded[index + 1])[0] in "PZ":
            return False
    return True


def _lookup_fixed(norm: str) -> FixedMatch | None:
    match = _FIXED.get(norm)
    if match is None and len(norm) >= 3 and norm[-1] in "吧呀啊哦啦嘛呢":
        match = _FIXED.get(norm[:-1])
    return match


def match_fixed(text: str) -> FixedMatch | None:
    """Exact match of the normalised utterance against the reviewed whitelist,
    with optional leading '团团' address strip and trailing Chinese modal-particle
    strip (吧/呀/啊/哦/啦/嘛/呢) so natural 3yo utterances like '团团拼一半吧' or
    '上思维课吧' match deterministically."""
    norm = normalize_speech(text)
    match = _lookup_fixed(norm)
    if match is None and norm.startswith("团团") and len(norm) >= 4:
        match = _lookup_fixed(norm[2:])
    # Questions about time/battery are natural ("几点了？"); only actions need the check.
    if (match is not None and match.kind == "local_command" and match.action not in QUESTION_OK
            and not _is_command_shaped(text)):
        return None
    return match


def is_page_question(text: str) -> bool:
    return normalize_speech(text) in PAGE_QA_PHRASES


GOODBYE_REPLY = "我们下次再聊吧，拜拜。"
_GOODBYE_PHRASES = frozenset(normalize_speech(p) for p in (
    "拜拜", "拜拜啦", "拜拜咯", "团团拜拜", "团团拜拜啦", "团拜拜", "拜拜团团",
    "再见", "再见啦", "再见咯", "团团再见", "团团再见啦", "再见团团",
    "不聊了", "不玩了", "先这样吧", "下次再聊", "下次再聊拜拜", "下次再聊吧拜拜",
    "团团下次再聊", "团下次再聊", "待会儿再聊", "一会儿再聊", "回见", "好了拜拜",
))


def match_goodbye(text: str) -> str | None:
    """Exact reviewed farewell phrases that politely end the voice session."""
    return GOODBYE_REPLY if normalize_speech(text) in _GOODBYE_PHRASES else None


def _build_social() -> dict[str, tuple[str, str]]:
    groups = (
        ("social_greeting", "你好呀，我在这里陪你呢。", (
            "你好", "你好呀", "你好啊", "你好哦", "哈喽", "嗨", "嗨团团",
            "团团在吗", "你在吗", "在不在", "在吗",
        )),
        ("social_morning", "早上好呀，今天也要开开心心的。", (
            "早安", "早上好", "团团早上好", "团团早安", "早呀",
        )),
        ("social_greeting", "你好呀，今天过得开心吗？", (
            "下午好", "晚上好", "中午好", "团团下午好", "团团晚上好",
        )),
        ("social_identity", "我是你的小宠物团团呀。", (
            "你是谁", "你叫什么", "你叫什么名字", "团团是谁",
        )),
        ("social_thanks", "不客气呀，能陪你我很开心。", (
            "谢谢", "谢谢你", "谢谢团团", "太谢谢了", "多谢",
        )),
        ("social_affection", "我也好喜欢你呀，抱抱你。", (
            "我喜欢你", "喜欢你", "最喜欢团团", "团团真棒",
            "你好可爱", "团团好可爱", "团好可爱", "团团好可", "团团真可爱", "抱抱", "抱抱团团",
        )),
        ("social_status", "我正在这里等你陪我玩呢。", (
            "你在干嘛", "你在干什么", "团团你在干嘛", "团你在干嘛", "团团你在干什么", "团你在干什么",
            "在干嘛", "你开心吗", "团团开心吗",
        )),
    )
    table: dict[str, tuple[str, str]] = {}
    for reason, reply_text, phrases in groups:
        for phrase in phrases:
            table[normalize_speech(phrase)] = (reason, reply_text)
    return table


_SOCIAL = _build_social()


def match_social(text: str) -> tuple[str, str] | None:
    """Exact reviewed social replies when open chat is off; never produces a device action."""
    return _SOCIAL.get(normalize_speech(text))
