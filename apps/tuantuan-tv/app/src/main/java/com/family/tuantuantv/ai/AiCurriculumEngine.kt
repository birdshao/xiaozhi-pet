package com.family.tuantuantv.ai

import com.family.tuantuantv.core.DayPhase
import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.learning.GradedReadingLadder
import com.family.tuantuantv.library.BookItem
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime
import java.time.temporal.TemporalAdjusters

enum class AiLessonType {
    BOOK_READ,
    FLASHCARD_DRILL,
    MOTION_SPORT,
    PET_HABIT,
    LOGIC_MATH,
    MAGIC_DRAW
}

data class DailyThemeSpec(
    val dayOfWeek: DayOfWeek,
    val title: String,
    val icon: String,
    val themeKey: String,
    val desc: String,
    val bookKeywords: List<String>
)

data class WeeklyDayPlan(
    val date: String,
    val dayLabel: String,
    val themeTitle: String,
    val themeIcon: String,
    val focusSummary: String,
    val isToday: Boolean,
    val isPast: Boolean,
    val completedSteps: Int,
    val targetSteps: Int,
    val status: String // "done" | "partial" | "today" | "upcoming" | "rest"
)

data class AiLessonItem(
    val id: String,
    val stepLabel: String,
    val title: String,
    val subtitle: String,
    val aiReason: String,
    val type: AiLessonType,
    val completedToday: Boolean,
    val targetBookId: String? = null,
    val targetTheme: String? = null,
    val quizMode: Boolean = false,
    val sportKind: String? = null, // "pop" | "mimic" | "redlight" | "music"
    val durationMinutes: Int = 5,
    val parentTip: String = "",
    val voicePrompt: String = "",
    val badgeTag: String = ""
)

data class DailyAiPlan(
    val date: String,
    val focusLabel: String,
    val headline: String,
    val lessons: List<AiLessonItem>,
    val completedCount: Int,
    val paceMode: String = "standard",
    val paceLabel: String = "标准档 · 4 课约 25 分钟",
    val totalMinutes: Int = 25,
    val themeTitle: String = "快乐探索日",
    val themeIcon: String = "✨",
    val themeKey: String = "animals",
    val themeDesc: String = "",
    val timePhaseLabel: String = "日间启蒙档",
    val weakDimensionHint: String = "",
    val weeklyPlan: List<WeeklyDayPlan> = emptyList(),
    val streakDays: Int = 0,
    val levelUpTip: String? = null,
    val nextLessonIndex: Int = 0
)

/**
 * V17.0 全维 AI 学习计划与周路线图引擎（100% 端侧离线实时推演）：
 * 1. 7 天主题轮换周计划（动物/水果/交通/彩虹/数感/音乐/好习惯）跨课串联绘本、闪卡与体感游戏；
 * 2. 真实消费五维成长雷达最弱项（weakestDimension），在均衡模式下自动补齐短板；
 * 3. 时段动静自适应（17:30 傍晚/睡前自动将剧烈体感切换为舒缓习惯照护或五声音阶音乐）；
 * 4. 三档每日节奏（轻松 2 课 10 分 / 标准 3 课 15 分 / 充实 4 课 20 分）；
 * 5. 每节课内置「👴👵 陪读小锦囊」与「🐱 团团领学口播词」，零门槛陪 3 岁宝宝高效互动！
 */
object AiCurriculumEngine {

    private val WEEKLY_THEMES = listOf(
        DailyThemeSpec(
            dayOfWeek = DayOfWeek.MONDAY,
            title = "动物探险日",
            icon = "🦁",
            themeKey = "animals",
            desc = "认识可爱小动物的叫声与英文，伸伸懒腰学动物走！",
            bookKeywords = listOf("动物", "小猫", "小熊", "恐龙", "大象", "兔", "dog", "cat", "bear", "animal")
        ),
        DailyThemeSpec(
            dayOfWeek = DayOfWeek.TUESDAY,
            title = "水果集市日",
            icon = "🍎",
            themeKey = "fruits",
            desc = "认识酸甜水果与颜色味道，一起给团团挑健康零食！",
            bookKeywords = listOf("水果", "苹果", "香蕉", "吃", "蔬菜", "apple", "fruit", "food", "eat")
        ),
        DailyThemeSpec(
            dayOfWeek = DayOfWeek.WEDNESDAY,
            title = "交通小达人",
            icon = "🚂",
            themeKey = "vehicles",
            desc = "轰隆隆小火车、消防车与飞机出发，听声音认交通工具！",
            bookKeywords = listOf("车", "火车", "飞机", "船", "交通", "car", "bus", "train", "truck")
        ),
        DailyThemeSpec(
            dayOfWeek = DayOfWeek.THURSDAY,
            title = "彩虹色彩日",
            icon = "🌈",
            themeKey = "colors",
            desc = "发现红黄蓝绿的魔法世界，还能挥手隔空画彩虹！",
            bookKeywords = listOf("颜色", "彩虹", "红", "蓝", "画", "color", "red", "blue", "rainbow")
        ),
        DailyThemeSpec(
            dayOfWeek = DayOfWeek.FRIDAY,
            title = "快乐数感日",
            icon = "🔢",
            themeKey = "numbers",
            desc = "用可爱水果和图形点数 1~8、找规律，轻松启蒙数理思维！",
            bookKeywords = listOf("摩比", "数学", "数", "1", "2", "3", "count", "number", "shape")
        ),
        DailyThemeSpec(
            dayOfWeek = DayOfWeek.SATURDAY,
            title = "音乐律动日",
            icon = "🎵",
            themeKey = "animals",
            desc = "跟着五声音阶拍拍节拍、听有声韵律绘本，释放周末活力！",
            bookKeywords = listOf("歌", "音乐", "唱", "跳", "wow", "song", "music", "dance")
        ),
        DailyThemeSpec(
            dayOfWeek = DayOfWeek.SUNDAY,
            title = "温馨习惯日",
            icon = "💛",
            themeKey = "fruits",
            desc = "听温暖生活故事、陪团团打卡好习惯，开心迎接新一周！",
            bookKeywords = listOf("刷牙", "洗手", "晚安", "睡觉", "妈妈", "爸爸", "礼貌", "习惯", "bed", "sleep")
        )
    )

    fun themeForDate(date: LocalDate): DailyThemeSpec =
        WEEKLY_THEMES.firstOrNull { it.dayOfWeek == date.dayOfWeek } ?: WEEKLY_THEMES.first()

    fun focusDisplayName(focusMode: String): String = when (focusMode) {
        "english" -> "英语磨耳朵优先"
        "sport" -> "活力大运动优先"
        "habit" -> "好习惯与共情优先"
        "math" -> "数感与逻辑思维优先"
        else -> "五维均衡启蒙"
    }

    fun paceDisplayName(paceMode: String): String = when (paceMode) {
        "light" -> "轻松档 · 3 课约 15 分钟"
        "deep" -> "畅学档 · 5 课约 35 分钟"
        else -> "标准档 · 4 课约 25 分钟"
    }

    fun targetLessonCount(paceMode: String): Int = when (paceMode) {
        "light" -> 3
        "deep" -> 5
        else -> 4
    }

    fun buildDailyPlan(
        state: TuantuanState,
        config: AppConfig,
        visibleBooks: List<BookItem>,
        lastReadThemeHint: String? = null,
        today: LocalDate = LocalDate.now(),
        nowTime: LocalTime = LocalTime.now()
    ): DailyAiPlan {
        val todayStr = today.toString()
        val log = state.dailyLogs[todayStr]
        val childName = state.childName.ifBlank { "宝宝" }
        val ageTier = RhythmEngine.ageTierOf(state.birthYear, state.birthMonth, today)
        val childBooks = visibleBooks.filter { !it.isParentGuide && !it.isFutureLibrary }
            .ifEmpty { visibleBooks.filter { !it.isParentGuide } }
            .ifEmpty { visibleBooks }
        val dayTheme = themeForDate(today)
        val dayPhase = RhythmEngine.dayPhaseOf(nowTime)
        val isCalmEvening = dayPhase == DayPhase.EVENING || dayPhase == DayPhase.NIGHT
        val paceMode = config.dailyPlanPace.takeIf { it in listOf("light", "standard", "deep") } ?: "standard"
        val targetCount = targetLessonCount(paceMode)
        val isLightPace = paceMode == "light"

        val timePhaseLabel = when (dayPhase) {
            DayPhase.MORNING -> "上午活力档"
            DayPhase.DAY -> "午后启蒙档"
            DayPhase.EVENING -> "傍晚温柔档"
            DayPhase.NIGHT -> "睡前舒缓档"
        }

        // 0. 真实五维成长雷达分析与分级升级检测
        val radar = AiLearningProfiler.computeSkillRadar(state)
        val (weakName, _) = radar.weakestDimension()
        val weakKey = when (weakName) {
            "语言表达" -> "language"
            "大运动活力" -> "motor"
            "专注好习惯" -> "focus"
            "情感陪伴" -> "empathy"
            else -> "curiosity"
        }
        val weakDimensionHint = if (config.aiFocusMode == "balanced") {
            "今日自动温柔补齐「$weakName」短板"
        } else {
            "当前聚焦「${focusDisplayName(config.aiFocusMode)}」· 下次可多练「$weakName」"
        }

        val trackSummaries = GradedReadingLadder.buildTrackSummaries(childBooks, state)
        val readyTrack = trackSummaries.firstOrNull { it.readyToLevelUp }
        val levelUpTip = readyTrack?.let {
            "🎉 恭喜${childName}！「${it.track.displayName}」${it.currentLevelLabel} 进度已达 ${it.percent}%，可以进阶下一级啦！"
        }

        // 1. 第 1 课：AI 分级 & 每日主题联动绘本精读
        val (gradedBook, gradedBadge) = GradedReadingLadder.pickNextGradedBook(childBooks, state, config.aiFocusMode)
        val chosenBook = pickBestBookForToday(state, config, childBooks, dayTheme, isCalmEvening) ?: gradedBook
        val bookDoneToday = (log?.booksRead?.isNotEmpty() == true)
        val bookBadge = when {
            chosenBook != null && chosenBook.id in config.pinnedBookIds -> "家长精选"
            gradedBadge != null && chosenBook?.id == gradedBook?.id -> "科学分级"
            isCalmEvening -> "睡前共读"
            weakKey == "language" && config.aiFocusMode == "balanced" -> "弱项补齐 · 语言"
            else -> "${dayTheme.icon} ${dayTheme.title}"
        }
        val bookReason = when {
            chosenBook == null -> "去绘本馆挑一本今天最喜欢的有声故事吧"
            chosenBook.id in config.pinnedBookIds -> "爸爸妈妈特意置顶推荐给${childName}的精选绘本"
            state.bookProgress[chosenBook.id]?.let { it.lastPage > 0 && it.readCount == 0 } == true ->
                "上次看到第 ${(state.bookProgress[chosenBook.id]?.lastPage ?: 0) + 1} 页，团团陪你接着读完！"
            gradedBadge != null && chosenBook.id == gradedBook?.id -> "科学分级进阶：$gradedBadge"
            isCalmEvening -> "傍晚睡前听温暖有声绘本，舒缓情绪更好入睡哦"
            config.aiFocusMode == "english" -> "按「英语磨耳朵」模式精选分级英文有声读物"
            config.aiFocusMode == "habit" -> "结合「${RhythmEngine.HABIT_NAMES.getOrElse(state.activeHabitIndex) { "好习惯" }}」养成，选了温暖生活故事"
            else -> "呼应今天「${dayTheme.title}」，按${ageTier.displayName}推荐有声绘本"
        }
        val bookParentTip = buildBookParentTip(chosenBook, dayTheme, childName, isCalmEvening)
        val lessonBook = AiLessonItem(
            id = "lesson_book",
            stepLabel = "第 1 课 · 绘本精读",
            title = chosenBook?.displayTitle ?: "去圆圆绘本馆挑一本书",
            subtitle = chosenBook?.let { "${it.category}${if (it.subCategory.isNotBlank()) " · ${it.subCategory}" else ""}" } ?: "海量有声绘本等你翻开",
            aiReason = bookReason,
            type = AiLessonType.BOOK_READ,
            completedToday = bookDoneToday,
            targetBookId = chosenBook?.id,
            targetTheme = chosenBook?.themeHint ?: dayTheme.themeKey,
            durationMinutes = if (isLightPace) 6 else 8,
            parentTip = bookParentTip,
            voicePrompt = if (chosenBook != null) {
                "${childName}，第1课我们一起看绘本《${chosenBook.displayTitle.take(12)}》吧！"
            } else {
                "${childName}，第1课我们去绘本馆挑一本好听的故事书吧！"
            },
            badgeTag = bookBadge
        )

        // 2. 第 2 课：艾宾浩斯遗忘队列 + 主题联动双语闪卡
        val preferredThemeHint = lastReadThemeHint ?: chosenBook?.themeHint ?: dayTheme.themeKey
        val (flashTheme, flashReasonRaw) = AiLearningProfiler.suggestBestFlashcardTheme(state, preferredThemeHint, today)
        val themeSeenCount = state.cardMastery.values.count { it.theme == flashTheme && it.seenCount > 0 }
        val useQuiz = (config.aiFocusMode == "english" && themeSeenCount >= 2) ||
            (ageTier.directiveMode && themeSeenCount >= 3) || themeSeenCount >= 4
        val flashThemeZh = themeZhName(flashTheme)
        val flashDoneToday = (log?.flashcardsPracticed ?: 0) >= 3
        val flashBadge = if (weakKey == "language" && config.aiFocusMode == "balanced") {
            "弱项补齐 · 语言"
        } else if (useQuiz) {
            "艾宾浩斯巩固"
        } else {
            "${dayTheme.icon} 主题联动"
        }
        val lessonFlashcard = AiLessonItem(
            id = "lesson_flashcard",
            stepLabel = "第 2 课 · 双语闪卡",
            title = if (useQuiz) "$flashThemeZh · 听音找一找" else "$flashThemeZh · 看图双语点读",
            subtitle = if (useQuiz) "听中英文找出对应卡片 · 零惩罚趣味巩固" else "跟团团大声读中英文 · 3 张即打卡",
            aiReason = flashReasonRaw,
            type = AiLessonType.FLASHCARD_DRILL,
            completedToday = flashDoneToday,
            targetTheme = flashTheme,
            quizMode = useQuiz,
            durationMinutes = if (isLightPace) 4 else 5,
            parentTip = if (useQuiz) {
                "陪读锦囊：让${childName}先指一指屏幕再选，选对时大声夸「耳朵真灵呀！」"
            } else {
                "陪读锦囊：每翻一张卡，鼓励${childName}跟着团团念出英文词，或者指认家里的同类物品！"
            },
            voicePrompt = "${childName}，接下来是第2课「$flashThemeZh」，跟着团团一起认卡片吧！",
            badgeTag = flashBadge
        )

        // 3. 第 3 课：时段自适应 + 五维弱项自动补齐 + 家长侧重点
        val sportDoneToday = (log?.gamesCompleted ?: 0) >= 1
        val habitDoneToday = (log?.habitChecked == true || (log?.careCount ?: 0) >= 1)
        val mathDoneToday = (log?.mathSolved ?: 0) >= 2
        val musicDoneToday = (log?.musicSessions ?: 0) >= 1
        val drawDoneToday = (log?.drawingsCount ?: 0) >= 1
        val habitName = RhythmEngine.HABIT_NAMES.getOrElse(state.activeHabitIndex) { "刷牙" }

        val lessonThirdRaw = buildAdaptiveThirdLesson(
            state = state,
            config = config,
            childName = childName,
            dayTheme = dayTheme,
            flashTheme = flashTheme,
            isCalmEvening = isCalmEvening,
            weakKey = weakKey,
            habitName = habitName,
            sportDoneToday = sportDoneToday,
            habitDoneToday = habitDoneToday,
            mathDoneToday = mathDoneToday,
            musicDoneToday = musicDoneToday
        )
        val lessonThird = lessonThirdRaw.copy(durationMinutes = if (isLightPace) 5 else 6)

        // 4. 第 4 课（标准 25 分 / 畅学 35 分）：优先匹配圆圆 NAS 真实韵律儿歌/国学声律启蒙，缺省时用创意/思维/睡前照护补齐
        val songBook = pickWarmupSongOrChantBook(
            state = state,
            books = childBooks,
            dayTheme = dayTheme,
            isCalmEvening = isCalmEvening,
            excludeBookId = chosenBook?.id
        )
        val lessonFourth = if (songBook != null) {
            val songDone = log?.booksRead?.any { it == songBook.title || it == songBook.displayTitle } == true ||
                (log?.booksRead?.size ?: 0) >= 2
            val isClassic = "${songBook.category} ${songBook.subCategory} ${songBook.title}".let {
                it.contains("声律") || it.contains("三字经") || it.contains("国学")
            }
            AiLessonItem(
                id = "lesson_song",
                stepLabel = if (isClassic) "第 4 课 · 声律磨耳朵" else "第 4 课 · 韵律儿歌",
                title = songBook.displayTitle,
                subtitle = "${songBook.category}${if (songBook.subCategory.isNotBlank()) " · ${songBook.subCategory}" else ""}",
                aiReason = if (isClassic) {
                    "3 岁国学韵律启蒙黄金期：跟着清静朗诵拍拍手，语感悄悄扎根！"
                } else {
                    "圆圆最爱的英文律动儿歌：边唱边挥手，轻松巩固今日主题语感！"
                },
                type = AiLessonType.BOOK_READ,
                completedToday = songDone,
                targetBookId = songBook.id,
                targetTheme = songBook.themeHint ?: dayTheme.themeKey,
                durationMinutes = 6,
                parentTip = if (isClassic) {
                    "陪读锦囊：不需要要求${childName}背诵，大人跟着节奏轻拍膝盖，让声音像音乐一样流进耳朵就好！"
                } else {
                    "陪读锦囊：放儿歌时拉着${childName}的小手一起摇摆做动作，唱到动物或颜色词时夸张指一指画面！"
                },
                voicePrompt = "第4课是好听的「${songBook.displayTitle.take(12)}」，跟着团团一起摇摆磨耳朵吧！",
                badgeTag = if (isClassic) "国学韵律" else "儿歌磨耳朵"
            )
        } else {
            buildEnrichmentFourthLesson(
                childName = childName,
                lessonThird = lessonThird,
                isCalmEvening = isCalmEvening,
                weakKey = weakKey,
                habitName = habitName,
                drawDoneToday = drawDoneToday,
                mathDoneToday = mathDoneToday,
                musicDoneToday = musicDoneToday,
                habitDoneToday = habitDoneToday
            ).copy(durationMinutes = 6)
        }

        // 5. 第 5 课（畅学档 35 分钟专属深度拓展课：保证不与第 3/4 课重复）
        val lessonFifth = buildEnrichmentFifthLesson(
            childName = childName,
            lessonThird = lessonThird,
            lessonFourth = lessonFourth,
            isCalmEvening = isCalmEvening,
            weakKey = weakKey,
            habitName = habitName,
            drawDoneToday = drawDoneToday,
            mathDoneToday = mathDoneToday,
            musicDoneToday = musicDoneToday,
            habitDoneToday = habitDoneToday
        )

        val lessons = when (targetCount) {
            3 -> listOf(lessonBook, lessonFlashcard, lessonThird)
            5 -> listOf(lessonBook, lessonFlashcard, lessonThird, lessonFourth, lessonFifth)
            else -> listOf(lessonBook, lessonFlashcard, lessonThird, lessonFourth)
        }

        val completed = lessons.count { it.completedToday }
        val nextIndex = lessons.indexOfFirst { !it.completedToday }
        val totalMinutes = lessons.sumOf { it.durationMinutes }
        val streakDays = computeLearningStreak(state, today, completed > 0)
        val weeklyPlan = buildWeeklyRoadmap(state, today, targetCount, completed)

        val headline = when {
            completed == 0 -> "${dayTheme.icon} 今天是「${dayTheme.title}」！团团为${childName}排好 ${lessons.size} 节轻松微课（约 ${totalMinutes} 分钟），说「开始上课」就出发！"
            completed < lessons.size -> "太棒啦！今日已完成 $completed/${lessons.size} 课，下一课「${lessons[nextIndex].title.take(10)}」等你来玩！"
            else -> "🏆 哇！${childName}完成了今天全部 ${lessons.size} 节成长课${if (streakDays >= 2) "，已连续打卡 $streakDays 天" else ""}，团团给你鼓大掌！"
        }

        return DailyAiPlan(
            date = todayStr,
            focusLabel = focusDisplayName(config.aiFocusMode),
            headline = headline,
            lessons = lessons,
            completedCount = completed,
            paceMode = paceMode,
            paceLabel = paceDisplayName(paceMode),
            totalMinutes = totalMinutes,
            themeTitle = dayTheme.title,
            themeIcon = dayTheme.icon,
            themeKey = dayTheme.themeKey,
            themeDesc = dayTheme.desc,
            timePhaseLabel = timePhaseLabel,
            weakDimensionHint = weakDimensionHint,
            weeklyPlan = weeklyPlan,
            streakDays = streakDays,
            levelUpTip = levelUpTip,
            nextLessonIndex = nextIndex
        )
    }

    private fun buildAdaptiveThirdLesson(
        state: TuantuanState,
        config: AppConfig,
        childName: String,
        dayTheme: DailyThemeSpec,
        flashTheme: String,
        isCalmEvening: Boolean,
        weakKey: String,
        habitName: String,
        sportDoneToday: Boolean,
        habitDoneToday: Boolean,
        mathDoneToday: Boolean,
        musicDoneToday: Boolean
    ): AiLessonItem {
        // 傍晚/睡前保护（仅在均衡模式且今日第3课尚未完成时生效：既尊重家长显式指定的数感/英语/运动模式，也绝不抹掉孩子白天刚拿到的3/3通关奖杯！）
        if (isCalmEvening && config.aiFocusMode == "balanced" && !sportDoneToday && !mathDoneToday) {
            return if (!habitDoneToday) {
                AiLessonItem(
                    id = "lesson_habit",
                    stepLabel = "第 3 课 · 睡前好习惯",
                    title = "陪团团打卡「$habitName」",
                    subtitle = "给团团洗香香、喂小点心，温柔打卡好习惯",
                    aiReason = "现在是傍晚/睡前时段，用温和互动代替剧烈蹦跳，帮${childName}安静准备睡觉！",
                    type = AiLessonType.PET_HABIT,
                    completedToday = habitDoneToday,
                    durationMinutes = 4,
                    parentTip = "陪读锦囊：帮团团打卡「$habitName」后，可以笑着问${childName}「一会儿我们也像团团一样乖乖${habitName}好不好？」",
                    voicePrompt = "天色晚啦，第3课我们安安静静陪团团打卡$habitName，准备拿晚安星星吧！",
                    badgeTag = "睡前舒缓"
                )
            } else {
                AiLessonItem(
                    id = "lesson_music_calm",
                    stepLabel = "第 3 课 · 睡前律动",
                    title = "团团音乐节拍屋 · 轻柔五声音阶",
                    subtitle = "轻轻挥手敲出悦耳风铃与钢琴音色",
                    aiReason = "傍晚柔和五声音阶律动，放松情绪同时滋养听觉节奏感！",
                    type = AiLessonType.MOTION_SPORT,
                    completedToday = musicDoneToday || sportDoneToday,
                    sportKind = "music",
                    durationMinutes = 4,
                    parentTip = "陪读锦囊：可以和${childName}一左一右交替拍乐器，轻声哼唱小星星！",
                    voicePrompt = "第3课来团团音乐节拍屋，轻轻敲出好听的晚安小旋律吧！",
                    badgeTag = "睡前舒缓"
                )
            }
        }

        // 家长明确侧重数感，或周五快乐数感日/均衡模式「专注」偏弱（注意：若今日已做过运动打卡，不中途把已完成的第3课换掉！）
        if (config.aiFocusMode == "math" ||
            (config.aiFocusMode == "balanced" && !sportDoneToday && (dayTheme.dayOfWeek == DayOfWeek.FRIDAY || weakKey == "focus") && !mathDoneToday)
        ) {
            val badge = if (config.aiFocusMode == "balanced" && weakKey == "focus") "弱项补齐 · 专注" else "${dayTheme.icon} 数感启蒙"
            return AiLessonItem(
                id = "lesson_math",
                stepLabel = "第 3 课 · 数感逻辑屋",
                title = "蒙氏数感与规律启蒙",
                subtitle = "点数 1~8 · 比较多少 · 分类找不同 · 规律接龙",
                aiReason = if (weakKey == "focus" && config.aiFocusMode == "balanced") {
                    "五维雷达显示「专注」可多加滋养，2 道趣味点数题就能悄悄提升观察力！"
                } else {
                    "用可爱水果和动物培养 3 岁核心数理思维，答对 2 题即轻松打卡！"
                },
                type = AiLessonType.LOGIC_MATH,
                completedToday = mathDoneToday,
                durationMinutes = 5,
                parentTip = "陪读锦囊：引导${childName}伸出小手指屏幕「1、2、3」点着数，不要急着报答案，等 3 秒给她思考空间！",
                voicePrompt = "第3课来到数感逻辑屋，和团团一起数一数水果和可爱动物吧！",
                badgeTag = badge
            )
        }

        // 家长侧重好习惯，或周日温馨习惯日/均衡模式「共情」偏弱（同样不覆盖今日已完成的第 3 课打卡）
        if ((config.aiFocusMode == "habit" ||
                (config.aiFocusMode == "balanced" && !sportDoneToday && (weakKey == "empathy" || dayTheme.dayOfWeek == DayOfWeek.SUNDAY))) &&
            !habitDoneToday
        ) {
            val badge = if (config.aiFocusMode == "balanced" && weakKey == "empathy") "弱项补齐 · 共情" else "好习惯养成"
            return AiLessonItem(
                id = "lesson_habit",
                stepLabel = "第 3 课 · 情感与好习惯",
                title = "陪团团打卡「$habitName」",
                subtitle = "喂团团、洗泡泡澡，一起打卡连续好习惯",
                aiReason = if (weakKey == "empathy" && config.aiFocusMode == "balanced") {
                    "五维雷达建议多一点温暖照顾互动，在陪伴小猫团团中悄悄培养同理心！"
                } else {
                    "在照顾小猫团团的过程中潜移默化培养独立「$habitName」好习惯！"
                },
                type = AiLessonType.PET_HABIT,
                completedToday = habitDoneToday,
                durationMinutes = 4,
                parentTip = "陪读锦囊：让${childName}扮演「小大人」照顾小猫团团，并夸夸「${childName}照顾团团真细心！」",
                voicePrompt = "第3课我们去陪陪小猫团团，一起打卡${habitName}好习惯吧！",
                badgeTag = badge
            )
        }

        // 活力体感与音乐律动轮换（优先尊重上次运动轮换避免重复，未玩过时周六默认音乐律动）
        val nextSport = when {
            state.lastSportKind == "pop" -> "mimic"
            state.lastSportKind == "mimic" -> "redlight"
            state.lastSportKind == "redlight" -> "music"
            state.lastSportKind == "music" -> "pop"
            dayTheme.dayOfWeek == DayOfWeek.SATURDAY -> "music"
            config.aiFocusMode == "sport" || weakKey == "motor" -> "mimic"
            else -> "pop"
        }
        val (sportTitle, sportSub, sportReason, sportTip) = when (nextSport) {
            "mimic" -> Quad(
                "动物模仿秀 · 全身大肌肉体操",
                "长颈鹿伸高、小飞机展臂、小企鹅摇摆",
                "上次练过手眼拍泡泡，今天换成全身拉伸与平衡协调，越跳越高！",
                "陪读锦囊：大人可以在旁边一起伸长脖子学长颈鹿，3 岁宝宝最喜欢模仿家人的夸张动作啦！"
            )
            "redlight" -> Quad(
                "123 木头人 · 听觉与自控力游戏",
                "绿灯跑跳、红灯定格像雕塑",
                "3 岁宝宝前额叶自控力黄金训练，听指令立刻定住超厉害！",
                "陪读锦囊：红灯亮起时可以和${childName}比谁定得最稳，顺便做个搞怪定格表情逗她笑！"
            )
            "music" -> Quad(
                "团团音乐节拍屋 · 五声音阶律动",
                "左右手隔空拍击 4 枚发光乐器，自由演奏或跟拍",
                "激发听觉节奏感与左右脑手眼协调，轻松奏出小旋律！",
                "陪读锦囊：可以问${childName}「哪种乐器声音最清脆呀？」，一起打拍子数 1-2-3-4！"
            )
            else -> Quad(
                "百科拍拍乐 · 动感双手拍泡泡",
                "伸手拍破双语词卡泡泡，边动边学",
                "轻松上手的全身热身课，锻炼手眼协调和双语词汇听觉反应！",
                "陪读锦囊：提醒${childName}站在离电视 2 米左右的安全线，拍中金色泡泡时大声复读它的英文词！"
            )
        }
        val sportBadge = if (config.aiFocusMode == "balanced" && weakKey == "motor") {
            "弱项补齐 · 运动"
        } else {
            "动静结合"
        }
        val isDone = if (nextSport == "music") (musicDoneToday || sportDoneToday) else sportDoneToday
        return AiLessonItem(
            id = "lesson_sport",
            stepLabel = "第 3 课 · 活力体感",
            title = sportTitle,
            subtitle = sportSub,
            aiReason = sportReason,
            type = AiLessonType.MOTION_SPORT,
            completedToday = isDone,
            targetTheme = flashTheme,
            sportKind = nextSport,
            durationMinutes = 5,
            parentTip = sportTip,
            voicePrompt = "第3课动一动时间到！我们一起玩「${sportTitle.substringBefore(" ·")}」吧！",
            badgeTag = sportBadge
        )
    }

    private fun buildEnrichmentFourthLesson(
        childName: String,
        lessonThird: AiLessonItem,
        isCalmEvening: Boolean,
        weakKey: String,
        habitName: String,
        drawDoneToday: Boolean,
        mathDoneToday: Boolean,
        musicDoneToday: Boolean,
        habitDoneToday: Boolean
    ): AiLessonItem {
        // 充实档第 4 课：优先创意表达（魔法画板）/ 睡前照顾 / 数感补充，不与第 3 课撞车
        if (isCalmEvening && lessonThird.type != AiLessonType.PET_HABIT) {
            return AiLessonItem(
                id = "lesson_enrich_habit",
                stepLabel = "第 4 课 · 晚安照护",
                title = "陪团团打卡「$habitName」",
                subtitle = "给小猫团团喂小鱼、盖好小被子",
                aiReason = "充实档收尾课：用温暖的睡前仪式感给今天画上圆满句号！",
                type = AiLessonType.PET_HABIT,
                completedToday = habitDoneToday,
                durationMinutes = 4,
                parentTip = "陪读锦囊：照顾完团团后，跟${childName}聊聊「今天最喜欢哪一节课呀？」",
                voicePrompt = "最后一课啦，来给团团喂点好吃的、打卡好习惯吧！",
                badgeTag = "睡前仪式"
            )
        }
        if (weakKey == "curiosity" || (!drawDoneToday && lessonThird.type != AiLessonType.MAGIC_DRAW)) {
            return AiLessonItem(
                id = "lesson_enrich_draw",
                stepLabel = "第 4 课 · 创意表达",
                title = "隔空彩虹魔法画板",
                subtitle = "挥动小手在空中画出星星、太阳与彩虹",
                aiReason = if (weakKey == "curiosity") {
                    "五维雷达建议多激发「探索与创造力」，画完还能在手机端珍藏！"
                } else {
                    "充实档创意收尾课：把今天看到的动物或水果画出来，团团还会给出专属点评！"
                },
                type = AiLessonType.MAGIC_DRAW,
                completedToday = drawDoneToday,
                durationMinutes = 5,
                parentTip = "陪读锦囊：画完请${childName}讲讲「画里藏着什么小故事」，无论像不像都先肯定色彩和线条！",
                voicePrompt = "第4课创意时间！挥动小手在彩虹魔法画板上画一幅大作吧！",
                badgeTag = if (weakKey == "curiosity") "弱项补齐 · 探索" else "艺术表达"
            )
        }
        return if (lessonThird.type != AiLessonType.LOGIC_MATH) {
            AiLessonItem(
                id = "lesson_enrich_math",
                stepLabel = "第 4 课 · 思维拓展",
                title = "蒙氏数感与规律启蒙",
                subtitle = "点数 1~8 · 比较多少 · 规律接龙",
                aiReason = "充实档思维加餐：2 道轻松小游戏巩固数感观察力！",
                type = AiLessonType.LOGIC_MATH,
                completedToday = mathDoneToday,
                durationMinutes = 5,
                parentTip = "陪读锦囊：让${childName}自己说出「哪边多、哪边少」，培养比较概念！",
                voicePrompt = "第4课来数感逻辑屋玩两道有趣的找规律小游戏吧！",
                badgeTag = "思维加餐"
            )
        } else {
            AiLessonItem(
                id = "lesson_enrich_music",
                stepLabel = "第 4 课 · 音乐律动",
                title = "团团音乐节拍屋 · 五声音阶",
                subtitle = "自由演奏或跟着团团拍出小旋律",
                aiReason = "动静平衡收尾：用轻松音乐节奏释放能量！",
                type = AiLessonType.MOTION_SPORT,
                completedToday = musicDoneToday,
                sportKind = "music",
                durationMinutes = 5,
                parentTip = "陪读锦囊：跟着节拍轻轻拍手，夸夸${childName}是个小小音乐家！",
                voicePrompt = "最后一课来音乐节拍屋敲出快乐的小旋律吧！",
                badgeTag = "律动加餐"
            )
        }
    }

    /** V19.0 畅学档（5 课约 35 分钟）专属第 5 课拓展：创意画板 / 数感逻辑 / 音乐律动 / 睡前照护，避免与前 4 课重复 */
    private fun buildEnrichmentFifthLesson(
        childName: String,
        lessonThird: AiLessonItem,
        lessonFourth: AiLessonItem,
        isCalmEvening: Boolean,
        weakKey: String,
        habitName: String,
        drawDoneToday: Boolean,
        mathDoneToday: Boolean,
        musicDoneToday: Boolean,
        habitDoneToday: Boolean
    ): AiLessonItem {
        val usedTypes = setOf(lessonThird.type, lessonFourth.type)
        if (isCalmEvening && AiLessonType.PET_HABIT !in usedTypes) {
            return AiLessonItem(
                id = "lesson_deep_habit",
                stepLabel = "第 5 课 · 晚安仪式",
                title = "陪团团打卡「$habitName」",
                subtitle = "给小猫团团喂小鱼、洗香香、准备睡觉",
                aiReason = "畅学档温柔收尾：用满满仪式感总结今天学到的新本领！",
                type = AiLessonType.PET_HABIT,
                completedToday = habitDoneToday,
                durationMinutes = 10,
                parentTip = "陪读锦囊：照顾完团团后，跟${childName}复盘「今天印象最深的小动物或英文词是哪一个呀？」",
                voicePrompt = "第5课收尾时间！我们来照顾小猫团团、一起打卡${habitName}吧！",
                badgeTag = "畅学收尾"
            )
        }
        if (AiLessonType.LOGIC_MATH !in usedTypes && (weakKey == "focus" || !mathDoneToday)) {
            return AiLessonItem(
                id = "lesson_deep_math",
                stepLabel = "第 5 课 · 思维拓展",
                title = "蒙氏数感与规律启蒙",
                subtitle = "点数 1~8 · 比较多少 · 分类找不同 · 规律接龙",
                aiReason = "畅学档思维拓展：在听读与运动后做 2 道趣味数理小挑战，左右脑全面开花！",
                type = AiLessonType.LOGIC_MATH,
                completedToday = mathDoneToday,
                durationMinutes = 10,
                parentTip = "陪读锦囊：让${childName}用语音大声说出第几个答案，答对时击掌庆祝！",
                voicePrompt = "第5课思维拓展来啦！一起到数感逻辑屋闯两关吧！",
                badgeTag = "数感加餐"
            )
        }
        if (AiLessonType.MAGIC_DRAW !in usedTypes) {
            return AiLessonItem(
                id = "lesson_deep_draw",
                stepLabel = "第 5 课 · 艺术涂鸦",
                title = "隔空彩虹魔法画板",
                subtitle = "自由创作今天的动物/水果记忆画，手机端可珍藏",
                aiReason = "畅学档创意表达：把今天学到的画面画出来，记忆留存率提升 2 倍！",
                type = AiLessonType.MAGIC_DRAW,
                completedToday = drawDoneToday,
                durationMinutes = 10,
                parentTip = "陪读锦囊：鼓励${childName}说出自己画了什么，用手机保存进家庭成长相册！",
                voicePrompt = "第5课艺术时间到！去魔法画板画出今天最喜欢的画面吧！",
                badgeTag = "艺术拓展"
            )
        }
        return AiLessonItem(
            id = "lesson_deep_music",
            stepLabel = "第 5 课 · 音乐律动",
            title = "团团音乐节拍屋 · 五声音阶",
            subtitle = "自由演奏或跟着团团拍出快乐小旋律",
            aiReason = "畅学档律动收尾：轻松愉快的五声音阶游戏，释放满满好心情！",
            type = AiLessonType.MOTION_SPORT,
            completedToday = musicDoneToday,
            sportKind = "music",
            durationMinutes = 10,
            parentTip = "陪读锦囊：和${childName}轮流拍鼓打节拍，玩一场亲子音乐接龙吧！",
            voicePrompt = "第5课来团团音乐节拍屋，敲出今天最开心的收尾旋律吧！",
            badgeTag = "律动加餐"
        )
    }

    /** 构建周一~周日 7 天学习路线图与真实每日打卡状态 */
    fun buildWeeklyRoadmap(
        state: TuantuanState,
        today: LocalDate,
        targetSteps: Int,
        todayCompletedSteps: Int
    ): List<WeeklyDayPlan> {
        val monday = today.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
        val labels = listOf("周一", "周二", "周三", "周四", "周五", "周六", "周日")
        return (0..6).map { offset ->
            val d = monday.plusDays(offset.toLong())
            val spec = themeForDate(d)
            val isToday = d == today
            val isPast = d.isBefore(today)
            val doneSteps = if (isToday) {
                todayCompletedSteps
            } else {
                countHistoricalSteps(state, d.toString()).coerceAtMost(targetSteps)
            }
            val status = when {
                doneSteps >= targetSteps -> "done"
                isToday -> "today"
                isPast && doneSteps > 0 -> "partial"
                isPast -> "rest"
                else -> "upcoming"
            }
            val focusSummary = when (spec.dayOfWeek) {
                DayOfWeek.MONDAY -> "绘本 + 动物双语 + 模仿秀"
                DayOfWeek.TUESDAY -> "绘本 + 水果词汇 + 拍泡泡"
                DayOfWeek.WEDNESDAY -> "绘本 + 交通认知 + 木头人"
                DayOfWeek.THURSDAY -> "绘本 + 色彩闪卡 + 魔法画"
                DayOfWeek.FRIDAY -> "绘本 + 数字词卡 + 数感屋"
                DayOfWeek.SATURDAY -> "韵律绘本 + 闪卡 + 音乐屋"
                DayOfWeek.SUNDAY -> "故事精读 + 复习 + 好习惯"
            }
            WeeklyDayPlan(
                date = d.toString(),
                dayLabel = labels[offset],
                themeTitle = spec.title,
                themeIcon = spec.icon,
                focusSummary = focusSummary,
                isToday = isToday,
                isPast = isPast,
                completedSteps = doneSteps,
                targetSteps = targetSteps,
                status = status
            )
        }
    }

    /** 统计截至今日的连续学习打卡天数 */
    fun computeLearningStreak(state: TuantuanState, today: LocalDate, hasActivityToday: Boolean): Int {
        var streak = 0
        var cursor = if (hasActivityToday) today else today.minusDays(1)
        while (streak < 365) {
            val steps = countHistoricalSteps(state, cursor.toString())
            if (steps > 0 || (cursor == today && hasActivityToday)) {
                streak++
                cursor = cursor.minusDays(1)
            } else {
                break
            }
        }
        return streak
    }

    private fun countHistoricalSteps(state: TuantuanState, dateStr: String): Int {
        val log = state.dailyLogs[dateStr] ?: return 0
        var count = 0
        if (log.booksRead.isNotEmpty()) count++
        if (log.booksRead.size >= 2) count++
        if (log.flashcardsPracticed >= 3) count++
        if (log.gamesCompleted >= 1 || log.mathSolved >= 2 || log.habitChecked || log.musicSessions >= 1) count++
        if (log.drawingsCount >= 1 || (log.gamesCompleted >= 1 && log.mathSolved >= 2)) count++
        return count
    }

    private fun buildBookParentTip(
        book: BookItem?,
        dayTheme: DailyThemeSpec,
        childName: String,
        isCalmEvening: Boolean
    ): String {
        if (isCalmEvening) {
            return "陪读锦囊：调柔和音量搂着${childName}一起看，读完轻声问「书里的小朋友现在要去睡觉了吗？」"
        }
        val title = book?.displayTitle ?: ""
        val joined = "${book?.category.orEmpty()} ${book?.subCategory.orEmpty()} $title".lowercase()
        return when {
            joined.contains("海尼曼") || joined.contains("raz") || joined.contains("牛津") || joined.contains("wow") ->
                "陪读锦囊：英文原音读完一页后，可以指着插图里的主角问${childName}「这是什么呀？」，不强迫逐字翻译！"
            joined.contains("摩比") || joined.contains("数") ->
                "陪读锦囊：看到画面里有好几个小物体时，牵着${childName}的小手一起点数，把数感融入故事里！"
            dayTheme.themeKey == "animals" ->
                "陪读锦囊：翻到小动物页面时，和${childName}一起学它的叫声或走路样子，故事瞬间变立体！"
            dayTheme.themeKey == "fruits" ->
                "陪读锦囊：问问${childName}「你最想吃画里的哪一个呀？是什么颜色的？」，激发语言表达！"
            dayTheme.themeKey == "vehicles" ->
                "陪读锦囊：可以一起模仿小汽车滴答、小火车呜呜的声音，边听边演最有趣！"
            else ->
                "陪读锦囊：每看 2~3 页停下来问一个开放小问题，比如「你猜下一页会发生什么呀？」，多听${childName}天马行空的回答！"
        }
    }

    fun themeZhName(theme: String): String = when (theme) {
        "animals" -> "认识动物"
        "fruits" -> "认识水果"
        "vehicles" -> "交通工具"
        "colors" -> "认识颜色"
        "numbers" -> "快乐数数"
        else -> "百科启蒙"
    }

    private fun pickBestBookForToday(
        state: TuantuanState,
        config: AppConfig,
        books: List<BookItem>,
        dayTheme: DailyThemeSpec,
        isCalmEvening: Boolean
    ): BookItem? {
        if (books.isEmpty()) return null

        // 1. 家长置顶的未读/最近绘本优先
        for (pinId in config.pinnedBookIds) {
            val b = books.firstOrNull { it.id == pinId }
            if (b != null) return b
        }

        // 2. 正在读但还没读完的绘本续读
        for (recentId in state.recentBookIds) {
            val prog = state.bookProgress[recentId]
            if (prog != null && prog.lastPage > 0 && prog.readCount == 0) {
                val b = books.firstOrNull { it.id == recentId }
                if (b != null) return b
            }
        }

        // 3. 根据 AI 学习侧重点 / 睡前时段 / 每日主题，优先从圆圆 NAS 3 岁核心黄金库挑选未读有声课
        val unread = books.filter { (state.bookProgress[it.id]?.readCount ?: 0) == 0 }.ifEmpty { books }
        val scored = unread.map { b ->
            val joined = "${b.category} ${b.subCategory} ${b.displayTitle} ${b.remotePath}".lowercase()
            var score = 0
            if (b.hasAudio) score += 25
            if (b.mediaType == com.family.tuantuantv.library.BookMediaType.VIDEO) score += 10

            // 识别 3 岁黄金系列（含即将下载完成的摩比/RAZ AA/火火兔）
            val isHeinemannCore = joined.contains("海尼曼") &&
                (joined.contains("ck唱读") || joined.contains("gk") || joined.contains("精讲") || b.hasAudio)
            val isWowOrEnglishGold = joined.contains("wow english") || joined.contains("brown bear") ||
                joined.contains("biscuit") || joined.contains("美国儿童启蒙") || joined.contains("牛津树") ||
                (joined.contains("raz") && !joined.contains("g2"))
            val isMathGold = (joined.contains("斑马思维") && !joined.contains("s3")) ||
                joined.contains("摩比") || joined.contains("数感") || joined.contains("数学")
            val isStoryGold = joined.contains("国内国外经典绘本") || joined.contains("火火兔") ||
                joined.contains("音频故事") || joined.contains("斑马语文") ||
                listOf("刷牙", "洗手", "睡觉", "晚安", "礼貌", "小熊", "习惯", "妈妈").any { joined.contains(it) }

            when {
                config.aiFocusMode == "english" -> {
                    if (isHeinemannCore) score += 60
                    else if (isWowOrEnglishGold || joined.contains("english")) score += 48
                }
                config.aiFocusMode == "math" -> {
                    if (isMathGold) score += 70
                    else if (joined.contains("逻辑") || joined.contains("数")) score += 45
                }
                config.aiFocusMode == "habit" || isCalmEvening -> {
                    if (isStoryGold) score += 60
                }
                else -> {
                    // 均衡模式：按周几科学轮换圆圆 NAS 真实主课（周一/三/六英文海尼曼/Wow，周二/五斑马思维S1/摩比，周四双语绘本，周日经典故事）
                    when (dayTheme.dayOfWeek) {
                        DayOfWeek.MONDAY, DayOfWeek.WEDNESDAY, DayOfWeek.SATURDAY -> {
                            if (isHeinemannCore) score += 45
                            else if (isWowOrEnglishGold) score += 38
                        }
                        DayOfWeek.TUESDAY, DayOfWeek.FRIDAY -> {
                            if (isMathGold) score += 42
                            else if (isHeinemannCore || isWowOrEnglishGold) score += 28
                        }
                        DayOfWeek.THURSDAY -> {
                            if (isWowOrEnglishGold || isHeinemannCore) score += 38
                            else if (isStoryGold) score += 30
                        }
                        DayOfWeek.SUNDAY -> {
                            if (isStoryGold) score += 48
                        }
                    }
                }
            }

            if (b.themeHint == dayTheme.themeKey || dayTheme.bookKeywords.any { kw -> joined.contains(kw) }) {
                score += 24
            }
            // 尽量避开把纯儿歌留给第 4 课「韵律儿歌」
            if (joined.contains("super simple") || joined.contains("超级宝贝jojo") || joined.contains("01.儿歌")) {
                score -= 12
            }
            b to score
        }

        return scored.maxByOrNull { it.second }?.first
            ?: unread.firstOrNull { it.hasAudio }
            ?: unread.firstOrNull()
    }

    /** V19.0 从圆圆 NAS 精选 3 岁韵律儿歌 / 凯叔声律启蒙 / 三字经（供标准档第 4 课使用） */
    private fun pickWarmupSongOrChantBook(
        state: TuantuanState,
        books: List<BookItem>,
        dayTheme: DailyThemeSpec,
        isCalmEvening: Boolean,
        excludeBookId: String?
    ): BookItem? {
        val candidates = books.filter { b ->
            if (b.id == excludeBookId || !b.hasAudio) return@filter false
            val s = "${b.category} ${b.subCategory} ${b.title} ${b.remotePath}".lowercase()
            if (isCalmEvening || dayTheme.dayOfWeek == DayOfWeek.SUNDAY) {
                listOf("声律启蒙", "三字经", "国学", "super simple", "摇篮曲", "晚安", "火火兔").any { s.contains(it) }
            } else {
                listOf(
                    "super simple", "超级宝贝jojo", "super jojo", "01.儿歌",
                    "wheels on the bus", "five little monkeys", "声律启蒙", "三字经"
                ).any { s.contains(it) }
            }
        }
        if (candidates.isEmpty()) return null
        val unread = candidates.filter { (state.bookProgress[it.id]?.readCount ?: 0) == 0 }.ifEmpty { candidates }
        return unread.firstOrNull { b ->
            val s = "${b.title} ${b.subCategory}".lowercase()
            b.themeHint == dayTheme.themeKey || dayTheme.bookKeywords.any { s.contains(it) }
        } ?: unread.firstOrNull()
    }

    private data class Quad<A, B, C, D>(val first: A, val second: B, val third: C, val fourth: D)
}
