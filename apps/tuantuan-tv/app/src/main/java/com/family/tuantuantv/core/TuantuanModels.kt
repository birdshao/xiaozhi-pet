package com.family.tuantuantv.core

import java.time.LocalDate
import java.time.LocalTime

enum class Temperament(val code: String, val displayName: String) {
    CURIOUS("curious", "好奇型"),
    GENTLE("gentle", "温柔型"),
    LIVELY("lively", "活泼型");

    companion object {
        fun fromCode(code: String?): Temperament =
            entries.firstOrNull { it.code.equals(code, ignoreCase = true) } ?: GENTLE
    }
}

enum class PetEmotion {
    NEUTRAL, HAPPY, CURIOUS, THINKING, SLEEPY, SURPRISED, DIZZY, SHY
}

enum class DayPhase(val displayName: String) {
    MORNING("清晨"),
    DAY("白天"),
    EVENING("傍晚"),
    NIGHT("晚安时段")
}

enum class AgeTier(val displayName: String, val balloonSpeedMul: Float, val balloonRadiusDp: Float, val directiveMode: Boolean) {
    SPROUT("萌芽档(3.0-3.5岁)", 0.78f, 64f, false),
    EXPLORER("探索档(3.5-4.5岁)", 1.0f, 54f, true),
    GROWING("成长档(4.5岁+)", 1.22f, 46f, true)
}

enum class FoodItem(val id: Int, val label: String, val emoji: String) {
    FISH(0, "小鱼", "鱼"),
    MILK(1, "牛奶", "奶"),
    APPLE(2, "苹果", "吃"),
    CARROT(3, "胡萝卜", "菜"),
    COOKIE(4, "小饼干", "饼"),
    ONIGIRI(5, "饭团", "饭");

    companion object {
        fun fromId(id: Int): FoodItem = entries.firstOrNull { it.id == id } ?: APPLE
    }
}

/**
 * 100% 对齐 xiaozhi-pet/services/pet_learning/sync.py 的 STICKERS (0..24) 位图编号
 */
enum class StickerId(val bit: Int, val key: String, val title: String, val desc: String) {
    FIRST_BOOK(0, "first_book", "第一本绘本", "读完第 1 本绘本"),
    FIVE_BOOKS(1, "five_books", "小小书虫", "累计读完 5 本绘本"),
    TEN_BOOKS(2, "ten_books", "故事大王", "累计读完 10 本绘本"),
    FIRST_GAME(3, "first_game", "运动初体验", "完成第 1 局体感运动"),
    TEN_GAMES(4, "ten_games", "活力小冠军", "累计完成 10 局运动"),
    FIRST_LIKE(5, "first_like", "我知道我喜欢", "第一次做出偏好选择"),
    SEVEN_DAYS(6, "seven_days", "七天好朋友", "累计陪伴 7 个活跃日"),
    FIRST_FEED(7, "first_feed", "贴心小厨师", "第一次选食物喂团团"),
    TEN_FEEDS(8, "ten_feeds", "美食好朋友", "累计喂食团团 10 次"),
    FIRST_BATH(9, "first_bath", "香香泡泡浴", "第一次给团团洗澡"),
    FIRST_BRUSH(10, "first_brush", "柔柔梳毛", "第一次给团团梳毛"),
    FIRST_TICKLE(11, "first_tickle", "咯咯笑不停", "第一次给团团挠痒痒"),
    FIRST_LULL(12, "first_lull", "温柔哄睡官", "第一次哄团团睡觉"),
    HABIT_3(13, "habit_3", "习惯 3 天星", "好习惯连续 3 天"),
    HABIT_7(14, "habit_7", "习惯 7 天星", "好习惯连续 7 天"),
    HABIT_14(15, "habit_14", "习惯 14 天星", "好习惯连续 14 天"),
    BIRTHDAY(16, "birthday", "生日快乐", "在宝宝生日当天相遇"),
    FESTIVAL(17, "festival", "节日小惊喜", "一起度过传统节日"),
    CARE_STAR(18, "care_star", "超级照顾官", "累计照顾团团 20 次"),
    FIRST_TOOTH(19, "first_tooth", "亮晶晶小牙", "第一次刷牙好习惯"),
    TOOTH_7(20, "tooth_7", "刷牙小卫士", "刷牙习惯 7 天"),
    TEN_STARS(21, "ten_stars", "摘星小能手", "累计赢得 10 颗星星"),
    CATEGORY_STARS(22, "category_stars", "百科小博士", "体验多个百科主题"),
    SERIES_DONE(23, "series_done", "旅程达人", "完成今日小旅程"),
    EXPLORER(24, "explorer", "护眼小模范", "主动退后护眼 5 次");
}

enum class WardrobeSlot { HEAD, NECK, FACE, BED, LAMP }

data class WardrobeItem(
    val slot: WardrobeSlot,
    val itemId: Int,
    val title: String,
    val unlockSticker: StickerId
)

object WardrobeCatalog {
    // 完全对齐 xiaozhi-pet V8_CARE_AND_GROWTH.md §3.5
    val items: List<WardrobeItem> = listOf(
        WardrobeItem(WardrobeSlot.HEAD, 1, "小草帽", StickerId.FIRST_FEED),
        WardrobeItem(WardrobeSlot.HEAD, 2, "蝴蝶结", StickerId.FIRST_BATH),
        WardrobeItem(WardrobeSlot.HEAD, 3, "小皇冠", StickerId.TEN_BOOKS),
        WardrobeItem(WardrobeSlot.HEAD, 4, "太阳花", StickerId.FIRST_LIKE),
        WardrobeItem(WardrobeSlot.NECK, 1, "暖围巾", StickerId.FIRST_BRUSH),
        WardrobeItem(WardrobeSlot.NECK, 2, "小领结", StickerId.FIRST_GAME),
        WardrobeItem(WardrobeSlot.NECK, 3, "荣誉奖牌", StickerId.SEVEN_DAYS),
        WardrobeItem(WardrobeSlot.FACE, 1, "圆框眼镜", StickerId.FIRST_BOOK),
        WardrobeItem(WardrobeSlot.FACE, 2, "酷酷墨镜", StickerId.TEN_GAMES),
        WardrobeItem(WardrobeSlot.BED, 1, "云朵小床", StickerId.FIRST_LULL),
        WardrobeItem(WardrobeSlot.LAMP, 1, "暖光台灯", StickerId.FIVE_BOOKS),
        WardrobeItem(WardrobeSlot.LAMP, 2, "星星夜灯", StickerId.HABIT_7)
    )

    fun find(slot: WardrobeSlot, itemId: Int): WardrobeItem? =
        items.firstOrNull { it.slot == slot && it.itemId == itemId }
}

enum class NeedKind(val label: String, val emoji: String) {
    NONE("", ""),
    HUNGRY("想吃点东西", "鱼"),
    SLEEPY("有点困啦", "晚安"),
    DIRTY("想洗泡泡澡", "泡泡"),
    BORED("想一起玩", "玩")
}

data class ActiveNeed(val kind: NeedKind, val level: Int)

data class BookProgress(
    val bookId: String,
    val title: String,
    val lastPage: Int = 0,
    val totalPages: Int = 1,
    val readCount: Int = 0,
    val lastReadEpochMs: Long = 0L,
    /** 整本 MP3 陪读一次后自动记录的翻页时间戳：pageIndex -> audioPosMs */
    val pageTimestampsMs: MutableMap<Int, Long> = mutableMapOf()
)

data class CardMastery(
    val cardId: String,
    val theme: String,
    var seenCount: Int = 0,
    var quizHits: Int = 0,
    var quizMisses: Int = 0,
    var masteryScore: Int = 0, // 0..100 艾宾浩斯掌握度
    var lastSeenDate: String = "",
    var nextReviewDate: String = ""
)

data class DrawingRecord(
    val fileName: String,
    val title: String,
    val aiComment: String,
    val createdAtMs: Long = System.currentTimeMillis()
)

data class DailySummary(
    val date: String,
    val booksRead: MutableList<String> = mutableListOf(),
    var gamesCompleted: Int = 0,
    var popsCount: Int = 0,
    var feedCount: Int = 0,
    var lastFoodId: Int = -1,
    var careCount: Int = 0,
    var eyeCareSafeReturns: Int = 0,
    var habitChecked: Boolean = false,
    var flashcardsPracticed: Int = 0,
    var voiceChats: Int = 0,
    var gesturePraises: Int = 0,
    var lastGameKind: String = "",
    var drawingsCount: Int = 0,
    var musicSessions: Int = 0,
    var mathSolved: Int = 0,
    var speakAlouds: Int = 0
)

data class WornOutfit(
    var head: Int = 0,
    var neck: Int = 0,
    var face: Int = 0,
    var bed: Int = 0,
    var lamp: Int = 0
)

data class TuantuanState(
    var schemaVersion: Int = 5,
    var generation: Long = 1L,
    var childName: String = "宝宝",
    var birthYear: Int = 2023,
    var birthMonth: Int = 12,
    var birthdayMonth: Int = 0,
    var birthdayDay: Int = 0,
    var temperament: String = Temperament.GENTLE.code,
    var activeHabitIndex: Int = 1, // 1=刷牙
    var habitStreak: Int = 0,
    var habitBest: Int = 0,
    var habitTotal: Int = 0,
    var lastHabitDate: String = "",
    var activeDays: Int = 0,
    var lastActiveDate: String = "",
    var booksFinished: Int = 0,
    var gamesCompleted: Int = 0,
    var totalFeeds: Int = 0,
    var totalBaths: Int = 0,
    var totalBrushes: Int = 0,
    var totalTickles: Int = 0,
    var totalLulls: Int = 0,
    var totalStars: Int = 0,
    var wisdomFruits: Int = 0,
    var eyeCareStars: Int = 0,
    var stickerBits: Long = 0L,
    var lastFeedMs: Long = 0L,
    var lastBathMs: Long = 0L,
    var lastPlayMs: Long = 0L,
    var lastLullMs: Long = 0L,
    var worn: WornOutfit = WornOutfit(),
    var themesPlayed: MutableSet<String> = mutableSetOf(),
    var recentBookIds: MutableList<String> = mutableListOf(),
    var bookProgress: MutableMap<String, BookProgress> = mutableMapOf(),
    var dailyLogs: MutableMap<String, DailySummary> = mutableMapOf(),
    // V8.0 AI 宠物亲密度、间隔重复闪卡掌握度与语音探索记忆
    var petAffection: Int = 12,
    var totalFlashcardsPracticed: Int = 0,
    var totalVoiceChats: Int = 0,
    var totalGesturePraises: Int = 0,
    var lastSportKind: String = "",
    var cardMastery: MutableMap<String, CardMastery> = mutableMapOf(),
    var recentQuestions: MutableList<String> = mutableListOf(),
    // V9.0 隔空魔法画廊 & 音乐节拍屋成长记录
    var totalDrawings: Int = 0,
    var totalMusicSessions: Int = 0,
    var savedDrawings: MutableList<DrawingRecord> = mutableListOf(),
    // V12.0 分级学习系统：数感逻辑闯关与开口跟读记录
    var totalMathSolved: Int = 0,
    var totalSpeakAlouds: Int = 0
) {
    fun hasSticker(sticker: StickerId): Boolean = (stickerBits and (1L shl sticker.bit)) != 0L
    fun unlockedStickerIds(): List<Int> =
        StickerId.entries.filter { hasSticker(it) }.map { it.bit }.sorted()

    fun totalCares(): Int = totalFeeds + totalBaths + totalBrushes + totalTickles + totalLulls
}

object RhythmEngine {
    val HABIT_NAMES = listOf(
        "未设置", "刷牙", "洗手", "收玩具", "喝水", "自己穿衣服", "吃蔬菜", "按时睡觉", "看书"
    )

    fun dayPhaseOf(time: LocalTime = LocalTime.now()): DayPhase {
        val mins = time.hour * 60 + time.minute
        return when {
            mins in (6 * 60 + 30) until (11 * 60) -> DayPhase.MORNING
            mins in (11 * 60) until (17 * 60 + 30) -> DayPhase.DAY
            mins in (17 * 60 + 30) until (20 * 60) -> DayPhase.EVENING
            else -> DayPhase.NIGHT
        }
    }

    fun festivalNameOn(date: LocalDate, birthdayMonth: Int, birthdayDay: Int): String? {
        if (birthdayMonth > 0 && birthdayDay > 0) {
            val targetDay = if (birthdayMonth == 2 && birthdayDay == 29 && !date.isLeapYear) 28 else birthdayDay
            if (date.monthValue == birthdayMonth && date.dayOfMonth == targetDay) return "宝宝生日"
        }
        if (date.monthValue == 1 && date.dayOfMonth == 1) return "新年"
        if (date.monthValue == 6 && date.dayOfMonth == 1) return "儿童节"
        // 2024-2030 主要传统节日公历日期表
        val key = "%04d-%02d-%02d".format(date.year, date.monthValue, date.dayOfMonth)
        return LUNAR_FESTIVALS[key]
    }

    private val LUNAR_FESTIVALS = mapOf(
        "2026-02-17" to "春节", "2026-02-18" to "春节", "2026-02-19" to "春节",
        "2026-03-03" to "元宵节", "2026-06-19" to "端午节", "2026-09-25" to "中秋节",
        "2027-02-06" to "春节", "2027-02-07" to "春节", "2027-02-08" to "春节",
        "2027-02-20" to "元宵节", "2027-06-09" to "端午节", "2027-09-15" to "中秋节",
        "2028-01-26" to "春节", "2028-01-27" to "春节", "2028-01-28" to "春节",
        "2028-02-09" to "元宵节", "2028-05-28" to "端午节", "2028-10-03" to "中秋节"
    )

    fun growthScore(activeDays: Int, books: Int, games: Int, cares: Int, stars: Int): Int {
        return activeDays * 3 + books * 5 + games * 4 + cares * 2 + stars
    }

    /** 4 阶段成长阶梯（0..3） */
    fun growthStageOf(score: Int): Int = when {
        score >= 120 -> 3
        score >= 55 -> 2
        score >= 18 -> 1
        else -> 0
    }

    fun growthStageTitle(stage: Int): String = when (stage) {
        0 -> "萌芽小团子"
        1 -> "好奇小团团"
        2 -> "活力小团团"
        else -> "探索大团团"
    }

    fun ageTierOf(birthYear: Int, birthMonth: Int, now: LocalDate = LocalDate.now()): AgeTier {
        val months = (now.year - birthYear) * 12 + (now.monthValue - birthMonth)
        return when {
            months < 42 -> AgeTier.SPROUT
            months < 54 -> AgeTier.EXPLORER
            else -> AgeTier.GROWING
        }
    }
}
