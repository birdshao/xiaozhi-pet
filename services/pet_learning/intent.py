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
    "PICK_ONE", "PICK_TWO", "PICK_THREE", "START_QUIZ",
    "OPEN_CARE", "PET_BATH", "PET_TICKLE", "PET_DRESS", "OPEN_ALBUM", "OPEN_DIARY",
    "VOL_UP", "VOL_DOWN", "CANCEL_SLEEP", "STOP_TALK",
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
        ("PAGE_NEXT", "我们翻到下一页。"): ("下一页", "下一页吧", "翻页", "翻到下一页", "往后翻", "翻下一页"),
        ("PAGE_PREV", "我们翻到上一页。"): ("上一页", "上一页吧", "翻到上一页", "返回上一页", "往前翻", "翻上一页"),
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
            "学动物英语", "学水果英语", "学颜色英语", "学数字英语",
            "学食物英语", "学身体英语", "学交通英语", "学家庭英语",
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
            "做加减法", "学加减法", "加减法", "玩加减法", "数一数", "学数数", "比多少",
            "找规律", "拼一半", "找不同", "排顺序", "玩小测验", "四维课", "思维科",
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
            "下一个", "下一张", "下一首", "下一关", "换一个", "换一张", "换一首", "换下一个",
            "换一首歌", "切歌", "切下一首", "往右", "往右选", "往下", "往下选",
            "看下一个", "看下一张", "下个", "下张", "下首",
        ),
        ("UI_PREV", "好的，上一个。"): (
            "上一个", "上一张", "上一首", "上一关", "回上一张", "换上一首",
            "往左", "往左选", "往上", "往上选", "看上一个", "看上一张", "上个", "上张", "上首",
        ),
        ("UI_CONFIRM", "好的。"): (
            "确认", "确定", "打开", "确认打开", "打开这个", "打开这本", "选这个", "就这个", "就是这个",
            "看这个", "进这个", "进入", "读中文", "中文意思", "什么意思", "看中文", "说中文",
            "开始", "暂停", "继续", "继续播放", "搓泡泡", "搓一搓", "洗一洗", "梳一下",
            "挠一下", "收玩具", "再玩一次", "再来一次", "再来一遍",
        ),
        ("UI_BACK", "好的，返回上一级。"): (
            "返回", "上一级", "回上一级", "返回上一级", "退回上一级", "退回菜单", "回菜单", "回去",
        ),
        ("UI_REPEAT", "好的，再听一遍。"): (
            "再读一遍", "再念一遍", "再听一遍", "再说一遍", "重读", "重读一遍", "重播",
            "再讲一遍", "再放一遍", "没听清题目", "再听一次", "再读一次", "重新读",
        ),
        ("PICK_ONE", "选第一个。"): (
            "第一个", "选第一个", "选一", "第一本", "看第一本", "打开第一本",
            "左边", "左边那个", "选左边", "最左边", "第一张", "第一关", "第一项",
        ),
        ("PICK_TWO", "选第二个。"): (
            "第二个", "选第二个", "选二", "第二本", "看第二本", "打开第二本",
            "中间", "中间那个", "选中间", "第二张", "第二关", "第二项",
        ),
        ("PICK_THREE", "选第三个。"): (
            "第三个", "选第三个", "选三", "第三本", "看第三本", "打开第三本",
            "右边", "右边那个", "选右边", "最右边", "第三张", "第三关", "第三项",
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


def match_fixed(text: str) -> FixedMatch | None:
    """Exact match of the normalised utterance against the reviewed whitelist,
    with optional trailing Chinese modal-particle strip (吧/呀/啊/哦/啦/嘛/呢)
    so natural 3yo utterances like '上思维课吧' or '今天玩什么呀' match deterministically."""
    norm = normalize_speech(text)
    match = _FIXED.get(norm)
    if match is None and len(norm) >= 3 and norm[-1] in "吧呀啊哦啦嘛呢":
        match = _FIXED.get(norm[:-1])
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
