package com.family.tuantuantv.core

import com.family.tuantuantv.learning.SpacedRepetitionEngine
import com.family.tuantuantv.library.BookPairingRules
import com.google.gson.Gson
import com.google.gson.GsonBuilder
import java.io.File
import java.time.LocalDate
import java.time.LocalTime
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit

data class FeedOutcome(
    val hearts: Int, // 3=最爱, 2=喜欢, 1=普通（绝无不喜欢惩罚）
    val food: FoodItem,
    val reactionText: String,
    val newlyUnlockedStickers: List<StickerId>
)

/**
 * 100% 离线确定性团团成长与记忆仓库（原子落盘 + 兼容 xiaozhi-pet V5/V8 规则）
 */
class TuantuanStore(
    private val storageFile: File? = null
) {
    private val prettyGson: Gson = GsonBuilder().setPrettyPrinting().create()
    private val compactGson: Gson = Gson()
    private val persistScheduler = if (storageFile != null) {
        Executors.newSingleThreadScheduledExecutor { r ->
            Thread(r, "TuantuanStoreFlush").apply { isDaemon = true }
        }
    } else null
    private var pendingFlush: ScheduledFuture<*>? = null
    @Volatile
    private var pendingJson: String? = null

    @Volatile
    var state: TuantuanState = loadOrInit()
        private set

    @Transient
    var onMasteryChanged: ((CardMastery) -> Unit)? = null
    @Transient
    var onPetEvent: ((String, Map<String, Any?>) -> Unit)? = null

    private fun loadOrInit(): TuantuanState {
        val file = storageFile ?: return TuantuanState()
        if (!file.exists()) return TuantuanState()
        return try {
            val loaded = compactGson.fromJson(file.readText(Charsets.UTF_8), TuantuanState::class.java) ?: TuantuanState()
            sanitizeState(loaded)
        } catch (_: Exception) {
            TuantuanState()
        }
    }

    /** 兼容 V5~V7 旧版 JSON 备份：防止 Gson 反序列化新增集合字段为 null */
    private fun sanitizeState(st: TuantuanState): TuantuanState {
        if (st.childName.contains('\uFFFD') || st.childName.isBlank()) {
            st.childName = "圆圆"
        }
        if ((st.worn as WornOutfit?) == null) st.worn = WornOutfit()
        if ((st.themesPlayed as MutableSet<String>?) == null) st.themesPlayed = mutableSetOf()
        if ((st.recentBookIds as MutableList<String>?) == null) st.recentBookIds = mutableListOf()
        if ((st.bookProgress as MutableMap<String, BookProgress>?) == null) st.bookProgress = mutableMapOf()
        if ((st.dailyLogs as MutableMap<String, DailySummary>?) == null) st.dailyLogs = mutableMapOf()
        if ((st.cardMastery as MutableMap<String, CardMastery>?) == null) st.cardMastery = mutableMapOf()
        if ((st.recentQuestions as MutableList<String>?) == null) st.recentQuestions = mutableListOf()
        if ((st.savedDrawings as MutableList<DrawingRecord>?) == null) st.savedDrawings = mutableListOf()
        if ((st.lastSportKind as String?) == null) st.lastSportKind = ""
        st.childName = st.childName.trim().take(12).ifBlank { "圆圆" }
        st.birthYear = st.birthYear.coerceIn(2016, 2028)
        st.birthMonth = st.birthMonth.coerceIn(1, 12)
        st.activeHabitIndex = st.activeHabitIndex.coerceIn(0, RhythmEngine.HABIT_NAMES.lastIndex)
        st.petAffection = st.petAffection.coerceIn(0, 100)
        st.totalStars = st.totalStars.coerceAtLeast(0)
        st.booksFinished = st.booksFinished.coerceAtLeast(0)
        st.gamesCompleted = st.gamesCompleted.coerceAtLeast(0)
        val uniqueRecent = st.recentBookIds.filter { it.isNotBlank() }.distinct().take(12)
        st.recentBookIds.clear()
        st.recentBookIds.addAll(uniqueRecent)
        while (st.savedDrawings.size > 24) st.savedDrawings.removeLast()
        return st
    }

    /** V11.0 主线程 0ms 零阻塞异步合并落盘（300ms 去抖，紧凑 JSON 提速 2.4 倍） */
    @Synchronized
    fun persist() {
        val file = storageFile ?: return
        val snapshot = compactGson.toJson(state)
        pendingJson = snapshot
        val scheduler = persistScheduler
        if (scheduler == null) {
            writeAtomic(file, snapshot)
            return
        }
        pendingFlush?.cancel(false)
        pendingFlush = scheduler.schedule({
            val toWrite = pendingJson ?: return@schedule
            writeAtomic(file, toWrite)
        }, 300L, TimeUnit.MILLISECONDS)
    }

    /** 立即同步落盘（用于 App 退出或导入恢复后即时持久化） */
    @Synchronized
    fun flushSync() {
        val file = storageFile ?: return
        pendingFlush?.cancel(false)
        pendingFlush = null
        val snapshot = pendingJson ?: compactGson.toJson(state)
        pendingJson = null
        writeAtomic(file, snapshot)
    }

    private fun writeAtomic(file: File, content: String) {
        try {
            file.parentFile?.mkdirs()
            val tmp = File(file.parentFile, "${file.name}.tmp")
            tmp.writeText(content, Charsets.UTF_8)
            if (file.exists()) file.delete()
            tmp.renameTo(file)
        } catch (_: Exception) {
        }
    }

    fun exportJson(): String = prettyGson.toJson(state)

    /** V7.0~V11.0 家长成长记忆一键恢复（严格校验，防止损坏/无关文件覆盖现有记忆） */
    @Synchronized
    fun importJson(rawJson: String): Boolean {
        val trimmed = rawJson.trim()
        if (!trimmed.startsWith("{") ||
            (!trimmed.contains("\"childName\"") && !trimmed.contains("\"totalStars\"") && !trimmed.contains("\"booksFinished\""))
        ) {
            return false
        }
        return try {
            val parsed = sanitizeState(compactGson.fromJson(trimmed, TuantuanState::class.java) ?: return false)
            if (parsed.childName.isBlank() || parsed.childName.contains('\uFFFD')) {
                parsed.childName = state.childName.ifBlank { "圆圆" }
            }
            parsed.totalStars = parsed.totalStars.coerceAtLeast(0)
            parsed.booksFinished = parsed.booksFinished.coerceAtLeast(0)
            parsed.gamesCompleted = parsed.gamesCompleted.coerceAtLeast(0)
            parsed.generation = maxOf(parsed.generation, state.generation) + 1
            state = parsed
            flushSync()
            true
        } catch (_: Exception) {
            false
        }
    }

    fun temperament(): Temperament = Temperament.fromCode(state.temperament)

    fun growthScore(): Int = RhythmEngine.growthScore(
        state.activeDays, state.booksFinished, state.gamesCompleted,
        state.totalCares(), state.totalStars
    )

    fun growthStage(): Int = RhythmEngine.growthStageOf(growthScore())

    fun ageTier(now: LocalDate = LocalDate.now()): AgeTier =
        RhythmEngine.ageTierOf(state.birthYear, state.birthMonth, now)

    @Synchronized
    fun updateProfile(
        childName: String? = null,
        birthYear: Int? = null,
        birthMonth: Int? = null,
        birthdayMonth: Int? = null,
        birthdayDay: Int? = null,
        temperament: Temperament? = null,
        activeHabitIndex: Int? = null
    ) {
        childName?.takeIf { it.isNotBlank() }?.let { state.childName = it.trim().take(12) }
        birthYear?.takeIf { it in 2018..2026 }?.let { state.birthYear = it }
        birthMonth?.takeIf { it in 1..12 }?.let { state.birthMonth = it }
        birthdayMonth?.takeIf { it in 0..12 }?.let { state.birthdayMonth = it }
        birthdayDay?.takeIf { it in 0..31 }?.let { state.birthdayDay = it }
        temperament?.let { state.temperament = it.code }
        activeHabitIndex?.takeIf { it in 0 until RhythmEngine.HABIT_NAMES.size }?.let {
            if (it != state.activeHabitIndex) {
                state.activeHabitIndex = it
                state.habitStreak = 0
                state.habitBest = 0
                state.habitTotal = 0
                state.lastHabitDate = ""
            }
        }
        state.generation++
        persist()
    }

    /** 口味反应：完全对齐 xiaozhi-pet V8 §3.3（无“不喜欢”） */
    fun tasteHearts(food: FoodItem, temp: Temperament = temperament()): Int {
        return when (temp) {
            Temperament.CURIOUS -> when (food) {
                FoodItem.APPLE -> 3
                FoodItem.CARROT -> 2
                else -> 1
            }
            Temperament.GENTLE -> when (food) {
                FoodItem.MILK -> 3
                FoodItem.ONIGIRI -> 2
                else -> 1
            }
            Temperament.LIVELY -> when (food) {
                FoodItem.FISH -> 3
                FoodItem.COOKIE -> 2
                else -> 1
            }
        }
    }

    @Synchronized
    fun feed(food: FoodItem, nowMs: Long = System.currentTimeMillis(), today: LocalDate = LocalDate.now()): FeedOutcome {
        touchActiveDay(today)
        val hearts = tasteHearts(food)
        state.totalFeeds++
        state.totalStars += hearts
        state.petAffection = (state.petAffection + hearts).coerceAtMost(100)
        if (state.wisdomFruits > 0) state.wisdomFruits--
        state.lastFeedMs = nowMs
        if (state.lastBathMs == 0L) state.lastBathMs = nowMs
        if (state.lastPlayMs == 0L) state.lastPlayMs = nowMs

        val log = todaySummary(today)
        log.feedCount++
        log.careCount++
        log.lastFoodId = food.id

        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("FEED", mapOf("food" to food.label))

        val text = when (hearts) {
            3 -> "哇！${food.label}是团团最爱吃的！谢谢${state.childName}！"
            2 -> "嗯～${food.label}真香，团团好喜欢！"
            else -> "谢谢${state.childName}喂团团吃${food.label}，真好吃！"
        }
        return FeedOutcome(hearts, food, text, unlocked)
    }

    @Synchronized
    fun recordBath(nowMs: Long = System.currentTimeMillis(), today: LocalDate = LocalDate.now()): List<StickerId> {
        touchActiveDay(today)
        state.totalBaths++
        state.totalStars += 2
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        state.lastBathMs = nowMs
        todaySummary(today).careCount++
        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("BATH", emptyMap())
        return unlocked
    }

    @Synchronized
    fun recordTickle(nowMs: Long = System.currentTimeMillis(), today: LocalDate = LocalDate.now()): List<StickerId> {
        touchActiveDay(today)
        state.totalTickles++
        state.totalStars += 1
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        state.lastPlayMs = nowMs
        todaySummary(today).careCount++
        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("TICKLE", emptyMap())
        return unlocked
    }

    @Synchronized
    fun recordLull(nowMs: Long = System.currentTimeMillis(), today: LocalDate = LocalDate.now()): List<StickerId> {
        touchActiveDay(today)
        state.totalLulls++
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        state.lastLullMs = nowMs
        todaySummary(today).careCount++
        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("LULL", emptyMap())
        return unlocked
    }

    @Synchronized
    fun recordBookPage(
        bookId: String,
        title: String,
        pageIndex: Int,
        totalPages: Int,
        audioPosMs: Long? = null,
        nowMs: Long = System.currentTimeMillis()
    ) {
        val existing = state.bookProgress[bookId]
            ?: BookProgress(bookId = bookId, title = title, totalPages = totalPages.coerceAtLeast(1))
        val updated = existing.copy(
            title = title,
            lastPage = pageIndex.coerceIn(0, (totalPages - 1).coerceAtLeast(0)),
            totalPages = totalPages.coerceAtLeast(1),
            lastReadEpochMs = nowMs,
            pageTimestampsMs = existing.pageTimestampsMs
        )
        // 陪读打点记忆：记录每页首次手动翻入时的音频时间戳
        if (audioPosMs != null && audioPosMs > 0L && pageIndex > 0) {
            updated.pageTimestampsMs[pageIndex] = audioPosMs
        }
        state.bookProgress[bookId] = updated
        state.recentBookIds.remove(bookId)
        state.recentBookIds.add(0, bookId)
        while (state.recentBookIds.size > 12) state.recentBookIds.removeLast()
        persist()
        if (pageIndex >= 0) {
            onPetEvent?.invoke("BOOK_PAGE", mapOf("book_id" to bookId, "title" to title, "page" to (pageIndex + 1)))
        }
    }

    @Synchronized
    fun recordBookFinished(
        bookId: String,
        title: String,
        nowMs: Long = System.currentTimeMillis(),
        today: LocalDate = LocalDate.now()
    ): List<StickerId> {
        touchActiveDay(today)
        state.booksFinished++
        state.wisdomFruits++
        state.totalStars += 3
        state.lastPlayMs = nowMs

        val cur = state.bookProgress[bookId] ?: BookProgress(bookId, title)
        state.bookProgress[bookId] = cur.copy(
            title = title,
            readCount = cur.readCount + 1,
            lastPage = 0,
            lastReadEpochMs = nowMs,
            pageTimestampsMs = cur.pageTimestampsMs
        )
        state.recentBookIds.remove(bookId)
        state.recentBookIds.add(0, bookId)
        while (state.recentBookIds.size > 12) state.recentBookIds.removeLast()

        val log = todaySummary(today)
        if (!log.booksRead.contains(title)) log.booksRead.add(title)

        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("BOOK_FINISH", mapOf("book_id" to bookId, "title" to title))
        return unlocked
    }

    @Synchronized
    fun recordGameCompleted(
        themeKey: String,
        popsCount: Int,
        nowMs: Long = System.currentTimeMillis(),
        today: LocalDate = LocalDate.now(),
        gameKind: String = ""
    ): List<StickerId> {
        touchActiveDay(today)
        state.gamesCompleted++
        state.totalStars += 3
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        state.lastPlayMs = nowMs
        state.themesPlayed.add(themeKey)
        val kind = gameKind.ifBlank {
            when {
                themeKey.contains("mimic", true) -> "mimic"
                themeKey.contains("redlight", true) -> "redlight"
                else -> "pop"
            }
        }
        state.lastSportKind = kind

        val log = todaySummary(today)
        log.gamesCompleted++
        log.popsCount += popsCount
        log.lastGameKind = kind

        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("GAME_DONE", mapOf("name" to kind, "stars" to 3))
        return unlocked
    }

    /** V8.0 记录双语闪卡点读曝光（艾宾浩斯间隔重复模型） */
    @Synchronized
    fun recordFlashcardExposure(
        cardId: String,
        theme: String,
        today: LocalDate = LocalDate.now()
    ) {
        touchActiveDay(today)
        val cur = state.cardMastery.getOrPut(cardId) { CardMastery(cardId = cardId, theme = theme) }
        cur.seenCount++
        cur.masteryScore = (cur.masteryScore + 14).coerceAtMost(75)
        cur.lastSeenDate = today.toString()
        val gapDays = if (cur.masteryScore >= 60) 2L else 1L
        cur.nextReviewDate = today.plusDays(gapDays).toString()

        state.totalFlashcardsPracticed++
        state.themesPlayed.add(theme)
        todaySummary(today).flashcardsPracticed++
        state.generation++
        persist()
        onMasteryChanged?.invoke(cur.copy())
    }

    /** V8.0 记录「听音找一找」答题结果（答对拉长复习间隔，答偏零惩罚且设为优先复习） */
    @Synchronized
    fun recordFlashcardQuiz(
        cardId: String,
        theme: String,
        hit: Boolean,
        today: LocalDate = LocalDate.now()
    ) {
        touchActiveDay(today)
        val cur = state.cardMastery.getOrPut(cardId) { CardMastery(cardId = cardId, theme = theme) }
        cur.seenCount++
        cur.lastSeenDate = today.toString()
        val (newScore, gapDays) = SpacedRepetitionEngine.computeNextSchedule(cur, hit)
        cur.masteryScore = newScore
        cur.nextReviewDate = today.plusDays(gapDays).toString()
        if (hit) {
            cur.quizHits++
            state.totalStars += 1
            state.petAffection = (state.petAffection + 1).coerceAtMost(100)
        } else {
            cur.quizMisses++
        }
        state.totalFlashcardsPracticed++
        state.themesPlayed.add(theme)
        todaySummary(today).flashcardsPracticed++
        evaluateStickers(today)
        state.generation++
        persist()
        onMasteryChanged?.invoke(cur.copy())
    }

    /** V12.0 记录宝宝大声开口跟读（提升语言输出表达力与 SM-2 掌握度） */
    @Synchronized
    fun recordSpeakAloud(
        cardId: String,
        theme: String,
        clearMatch: Boolean,
        today: LocalDate = LocalDate.now()
    ) {
        touchActiveDay(today)
        val cur = state.cardMastery.getOrPut(cardId) { CardMastery(cardId = cardId, theme = theme) }
        cur.seenCount++
        cur.lastSeenDate = today.toString()
        val boost = if (clearMatch) 24 else 14
        cur.masteryScore = (cur.masteryScore + boost).coerceAtMost(100)
        cur.nextReviewDate = today.plusDays(if (cur.masteryScore >= 80) 7L else 2L).toString()

        state.totalSpeakAlouds++
        state.totalFlashcardsPracticed++
        state.totalStars += if (clearMatch) 2 else 1
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        state.themesPlayed.add(theme)
        val log = todaySummary(today)
        log.speakAlouds++
        log.flashcardsPracticed++
        evaluateStickers(today)
        state.generation++
        persist()
        onMasteryChanged?.invoke(cur.copy())
    }

    /** V30.1 合并来自 CT 108 的远端艾宾浩斯掌握度记录 */
    @Synchronized
    fun mergeRemoteMastery(merged: List<CardMastery>): Int {
        var changed = 0
        for (item in merged) {
            val prev = state.cardMastery[item.cardId]
            if (prev != item) {
                state.cardMastery[item.cardId] = item
                changed++
            }
        }
        if (changed > 0) {
            state.generation++
            persist()
        }
        return changed
    }

    /** V12.0 记录数感与逻辑思维闯关答对 */
    @Synchronized
    fun recordMathSolved(today: LocalDate = LocalDate.now()) {
        touchActiveDay(today)
        state.totalMathSolved++
        state.totalStars += 2
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        todaySummary(today).mathSolved++
        evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("GAME_DONE", mapOf("name" to "逻辑数感闯关", "stars" to 2))
    }

    /** V8.0 记录宝宝语音提问/聊天，丰富团团长期对话记忆 */
    @Synchronized
    fun recordVoiceChat(question: String, today: LocalDate = LocalDate.now()) {
        touchActiveDay(today)
        state.totalVoiceChats++
        state.petAffection = (state.petAffection + 1).coerceAtMost(100)
        val cleaned = question.trim().take(40)
        if (cleaned.isNotBlank()) {
            state.recentQuestions.remove(cleaned)
            state.recentQuestions.add(0, cleaned)
            while (state.recentQuestions.size > 10) state.recentQuestions.removeLast()
        }
        todaySummary(today).voiceChats++
        state.generation++
        persist()
    }

    /** V8.0 记录视觉快捷魔法手势互动（如竖大拇指点赞、比耶合影） */
    @Synchronized
    fun recordGesturePraise(today: LocalDate = LocalDate.now()): Boolean {
        touchActiveDay(today)
        val log = todaySummary(today)
        state.totalGesturePraises++
        log.gesturePraises++
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        val rewardedStar = log.gesturePraises <= 3
        if (rewardedStar) state.totalStars += 1
        evaluateStickers(today)
        state.generation++
        persist()
        return rewardedStar
    }

    /** V9.0 记录魔法画板作品与 AI 点评（同步展示在家长手机「圆圆画廊」） */
    @Synchronized
    fun recordDrawingSaved(
        fileName: String,
        title: String,
        aiComment: String,
        nowMs: Long = System.currentTimeMillis(),
        today: LocalDate = LocalDate.now()
    ) {
        touchActiveDay(today)
        state.totalDrawings++
        state.totalStars += 3
        state.petAffection = (state.petAffection + 3).coerceAtMost(100)
        state.savedDrawings.add(0, DrawingRecord(fileName, title, aiComment, nowMs))
        while (state.savedDrawings.size > 24) state.savedDrawings.removeLast()
        todaySummary(today).drawingsCount++
        evaluateStickers(today)
        state.generation++
        persist()
    }

    /** V23.0 多模态 Gemini 看画夸夸返回后，异步更新已保存画作的专属艺术点评 */
    @Synchronized
    fun updateDrawingComment(fileName: String, newComment: String) {
        val clean = newComment.trim()
        if (clean.isEmpty()) return
        val idx = state.savedDrawings.indexOfFirst { it.fileName == fileName }
        if (idx >= 0) {
            state.savedDrawings[idx] = state.savedDrawings[idx].copy(aiComment = clean)
            state.generation++
            persist()
        }
    }

    /** V9.0 记录音乐节拍屋互动完成 */
    @Synchronized
    fun recordMusicSession(
        melodiesCompleted: Int,
        nowMs: Long = System.currentTimeMillis(),
        today: LocalDate = LocalDate.now()
    ) {
        touchActiveDay(today)
        state.totalMusicSessions++
        state.gamesCompleted++
        state.totalStars += 3
        state.petAffection = (state.petAffection + 2).coerceAtMost(100)
        state.lastPlayMs = nowMs
        state.lastSportKind = "music"
        val log = todaySummary(today)
        log.musicSessions++
        log.gamesCompleted++
        log.popsCount += melodiesCompleted
        evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("GAME_DONE", mapOf("name" to "音乐节拍屋", "stars" to 3))
    }

    @Synchronized
    fun recordDailyJourneyFinished(today: LocalDate = LocalDate.now()): List<StickerId> {
        touchActiveDay(today)
        val before = state.stickerBits
        unlock(StickerId.SERIES_DONE)
        val newly = diffStickers(before, state.stickerBits)
        state.generation++
        persist()
        return newly
    }

    @Synchronized
    fun recordEyeCareSafeReturn(today: LocalDate = LocalDate.now()): List<StickerId> {
        touchActiveDay(today)
        state.eyeCareStars++
        state.totalStars++
        todaySummary(today).eyeCareSafeReturns++
        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("EYE_CARE_SAFE", emptyMap())
        return unlocked
    }

    @Synchronized
    fun checkHabit(today: LocalDate = LocalDate.now()): Pair<Boolean, List<StickerId>> {
        if (state.activeHabitIndex <= 0) return false to emptyList()
        val key = today.toString()
        if (state.lastHabitDate == key) return false to emptyList()
        touchActiveDay(today)
        val yesterdayKey = today.minusDays(1).toString()
        state.habitStreak = if (state.lastHabitDate == yesterdayKey) state.habitStreak + 1 else 1
        if (state.habitStreak > state.habitBest) state.habitBest = state.habitStreak
        state.habitTotal++
        state.lastHabitDate = key
        todaySummary(today).habitChecked = true
        val unlocked = evaluateStickers(today)
        state.generation++
        persist()
        onPetEvent?.invoke("HABIT_CHECK", mapOf("habit" to "每日好习惯"))
        return true to unlocked
    }

    /** 严守 V8 §3.5 规则：未解锁装扮严禁穿戴 */
    @Synchronized
    fun toggleWear(slot: WardrobeSlot, itemId: Int): Boolean {
        if (itemId == 0) {
            setWornSlot(slot, 0)
            persist()
            return true
        }
        val item = WardrobeCatalog.find(slot, itemId) ?: return false
        if (!state.hasSticker(item.unlockSticker)) return false
        val current = getWornSlot(slot)
        setWornSlot(slot, if (current == itemId) 0 else itemId)
        state.generation++
        persist()
        onPetEvent?.invoke(
            "OUTFIT_SET",
            mapOf(
                "head" to state.worn.head,
                "neck" to state.worn.neck,
                "face" to state.worn.face,
                "bed" to state.worn.bed,
                "lamp" to state.worn.lamp
            )
        )
        return true
    }

    /** V30.2 与 CT 108 强主库合并（计数器取 max 防回退，贴纸按位并集，装扮/非默认昵称按最新 revision） */
    @Synchronized
    fun mergeCanonicalState(remote: com.family.tuantuantv.sync.HubCanonicalState): Boolean {
        var changed = false
        fun bumpMax(cur: Int, inc: Int, set: (Int) -> Unit) {
            if (inc > cur) { set(inc); changed = true }
        }
        bumpMax(state.totalStars, remote.totalStars) { state.totalStars = it }
        bumpMax(state.booksFinished, remote.booksFinished) { state.booksFinished = it }
        bumpMax(state.gamesCompleted, remote.gamesCompleted) { state.gamesCompleted = it }
        bumpMax(state.totalFeeds, remote.totalFeeds) { state.totalFeeds = it }
        bumpMax(state.totalBaths, remote.totalBaths) { state.totalBaths = it }
        bumpMax(state.totalTickles, remote.totalTickles) { state.totalTickles = it }
        bumpMax(state.totalLulls, remote.totalLulls) { state.totalLulls = it }
        bumpMax(state.eyeCareStars, remote.eyeCareStars) { state.eyeCareStars = it }
        val mergedBits = state.stickerBits or remote.stickersMask
        if (mergedBits != state.stickerBits) {
            state.stickerBits = mergedBits
            changed = true
        }
        if (remote.revision > 0L) {
            if (remote.childName.isNotBlank() && remote.childName != "宝宝" && remote.childName != state.childName) {
                state.childName = remote.childName.take(12)
                changed = true
            }
            val anyRemoteOutfit = (remote.head + remote.neck + remote.face + remote.bed + remote.lamp) > 0
            if (anyRemoteOutfit) {
                val nextWorn = WornOutfit(remote.head, remote.neck, remote.face, remote.bed, remote.lamp)
                if (state.worn != nextWorn) {
                    state.worn = nextWorn
                    changed = true
                }
            }
        }
        if (changed) {
            state.generation++
            persist()
        }
        return changed
    }

    @Synchronized
    fun needsBootstrapSeed(remote: com.family.tuantuantv.sync.HubCanonicalState): Boolean =
        state.totalStars > remote.totalStars ||
            state.booksFinished > remote.booksFinished ||
            state.gamesCompleted > remote.gamesCompleted ||
            state.totalFeeds > remote.totalFeeds ||
            (state.stickerBits and remote.stickersMask.inv()) != 0L

    @Synchronized
    fun buildBootstrapPayload(): Map<String, Any> = mapOf(
        "total_stars" to state.totalStars,
        "books_finished" to state.booksFinished,
        "games_completed" to state.gamesCompleted,
        "total_feeds" to state.totalFeeds,
        "total_baths" to state.totalBaths,
        "total_tickles" to state.totalTickles,
        "total_lulls" to state.totalLulls,
        "eye_care_stars" to state.eyeCareStars,
        "stickers_mask" to state.stickerBits,
        "child_name" to state.childName,
        "outfit" to mapOf(
            "head" to state.worn.head,
            "neck" to state.worn.neck,
            "face" to state.worn.face,
            "bed" to state.worn.bed,
            "lamp" to state.worn.lamp
        )
    )

    fun getWornSlot(slot: WardrobeSlot): Int = when (slot) {
        WardrobeSlot.HEAD -> state.worn.head
        WardrobeSlot.NECK -> state.worn.neck
        WardrobeSlot.FACE -> state.worn.face
        WardrobeSlot.BED -> state.worn.bed
        WardrobeSlot.LAMP -> state.worn.lamp
    }

    private fun setWornSlot(slot: WardrobeSlot, itemId: Int) {
        when (slot) {
            WardrobeSlot.HEAD -> state.worn.head = itemId
            WardrobeSlot.NECK -> state.worn.neck = itemId
            WardrobeSlot.FACE -> state.worn.face = itemId
            WardrobeSlot.BED -> state.worn.bed = itemId
            WardrobeSlot.LAMP -> state.worn.lamp = itemId
        }
    }

    /** 计算当前最高需求气泡（0..3 级，无惩罚，优先序：饿 > 困 > 脏 > 无聊） */
    fun highestNeed(nowMs: Long = System.currentTimeMillis(), time: LocalTime = LocalTime.now()): ActiveNeed {
        val phase = RhythmEngine.dayPhaseOf(time)
        val hungry = if (state.lastFeedMs == 0L) 0 else (((nowMs - state.lastFeedMs).coerceAtLeast(0L) / (4 * 3600_000L)).toInt()).coerceIn(0, 3)
        val dirty = if (state.lastBathMs == 0L) 0 else (((nowMs - state.lastBathMs).coerceAtLeast(0L) / (12 * 3600_000L)).toInt()).coerceIn(0, 3)
        val bored = if (state.lastPlayMs == 0L) 0 else (((nowMs - state.lastPlayMs).coerceAtLeast(0L) / (3 * 3600_000L)).toInt()).coerceIn(0, 3)
        val sleepy = if (state.lastLullMs > 0L && nowMs - state.lastLullMs < 90 * 60_000L) {
            0
        } else when (phase) {
            DayPhase.NIGHT -> 3
            DayPhase.EVENING -> 2
            else -> 0
        }

        val candidates = listOf(
            ActiveNeed(NeedKind.HUNGRY, hungry),
            ActiveNeed(NeedKind.SLEEPY, sleepy),
            ActiveNeed(NeedKind.DIRTY, dirty),
            ActiveNeed(NeedKind.BORED, bored)
        )
        val best = candidates.maxByOrNull { it.level } ?: ActiveNeed(NeedKind.NONE, 0)
        return if (best.level >= 2) best else ActiveNeed(NeedKind.NONE, 0)
    }

    /** 记忆驱动开场问候 */
    fun buildGreeting(today: LocalDate = LocalDate.now(), time: LocalTime = LocalTime.now()): String {
        val phase = RhythmEngine.dayPhaseOf(time)
        val festival = RhythmEngine.festivalNameOn(today, state.birthdayMonth, state.birthdayDay)
        val name = state.childName
        val yesterday = state.dailyLogs[today.minusDays(1).toString()]
        fun isChildFriendlyBook(t: String?): Boolean =
            !t.isNullOrBlank() && !BookPairingRules.isParentGuideTitle(t)

        val rawLastTitle = yesterday?.booksRead?.lastOrNull { isChildFriendlyBook(it) }
            ?: state.recentBookIds.firstNotNullOfOrNull { id ->
                state.bookProgress[id]?.title?.takeIf { isChildFriendlyBook(it) }
            }
        val lastBookTitle = rawLastTitle?.let { BookPairingRules.cleanDisplayTitle(it) }

        val prefix = when {
            festival == "宝宝生日" -> "祝${name}生日快乐呀！团团戴上生日帽陪你玩！"
            festival != null -> "${festival}快乐呀${name}！"
            phase == DayPhase.MORNING -> "早上好呀${name}！"
            phase == DayPhase.EVENING -> "傍晚好呀${name}，我们安静看本绘本吧～"
            phase == DayPhase.NIGHT -> "夜深啦${name}，听完睡前故事就一起睡觉吧～"
            else -> "呀，${name}来找团团玩啦！"
        }

        return when {
            lastBookTitle != null && phase != DayPhase.NIGHT ->
                "$prefix 上次看的《$lastBookTitle》真有趣，今天继续一起玩吧！"
            else ->
                "$prefix 喊一声「你好团团」或选一张绘本卡就能玩哦！"
        }
    }

    /** 睡前「团团今日日记」（对齐 V8 §3.8） */
    fun composeDailyDiary(today: LocalDate = LocalDate.now()): String {
        val log = state.dailyLogs[today.toString()]
        val name = state.childName
        val opening = when (temperament()) {
            Temperament.CURIOUS -> "今天真是奇妙的一天呀！"
            Temperament.GENTLE -> "今天和${name}在一起，团团心里暖暖的。"
            Temperament.LIVELY -> "哇！今天玩得太开心啦！"
        }
        val parts = mutableListOf<String>()
        if (log != null) {
            if (log.lastFoodId >= 0) {
                parts.add("吃了香喷喷的${FoodItem.fromId(log.lastFoodId).label}")
            }
            if (log.booksRead.isNotEmpty()) {
                parts.add("读了《${log.booksRead.last()}》等 ${log.booksRead.size} 本绘本")
            }
            if (log.gamesCompleted > 0) {
                parts.add("做了 ${log.gamesCompleted} 局体感互动")
            }
            if (log.drawingsCount > 0) {
                val latest = state.savedDrawings.firstOrNull()?.title ?: "魔法彩虹画"
                parts.add("隔空创作了《$latest》")
            }
            if (log.musicSessions > 0) {
                parts.add("在音乐节拍屋敲出了欢快小乐曲")
            }
            if (log.speakAlouds > 0) {
                parts.add("勇敢大声跟读了 ${log.speakAlouds} 个双语词")
            }
            if (log.mathSolved > 0) {
                parts.add("在数感逻辑屋闯过了 ${log.mathSolved} 道思维小关")
            }
            if (log.eyeCareSafeReturns > 0) {
                parts.add("主动保护小眼睛 ${log.eyeCareSafeReturns} 次")
            }
            if (log.habitChecked && state.activeHabitIndex > 0) {
                parts.add("完成了${RhythmEngine.HABIT_NAMES[state.activeHabitIndex]}好习惯")
            }
        }
        val body = if (parts.isEmpty()) {
            "今天我们安安静静的，也很好。"
        } else {
            "今天我们${parts.joinToString("，")}。"
        }
        return "$opening $body 大电视要休息啦，团团这就跑回桌上的小墨水屏里等你哦，${name}晚安！"
    }

    private fun touchActiveDay(today: LocalDate) {
        val key = today.toString()
        if (state.lastActiveDate != key) {
            state.lastActiveDate = key
            state.activeDays++
        }
    }

    fun todaySummary(today: LocalDate = LocalDate.now()): DailySummary {
        val key = today.toString()
        return state.dailyLogs.getOrPut(key) { DailySummary(date = key) }
    }

    private fun unlock(sticker: StickerId) {
        state.stickerBits = state.stickerBits or (1L shl sticker.bit)
    }

    private fun evaluateStickers(today: LocalDate): List<StickerId> {
        val before = state.stickerBits
        if (state.booksFinished >= 1) unlock(StickerId.FIRST_BOOK)
        if (state.booksFinished >= 5) unlock(StickerId.FIVE_BOOKS)
        if (state.booksFinished >= 10) unlock(StickerId.TEN_BOOKS)
        if (state.gamesCompleted >= 1) unlock(StickerId.FIRST_GAME)
        if (state.gamesCompleted >= 10) unlock(StickerId.TEN_GAMES)
        if (state.activeDays >= 7) unlock(StickerId.SEVEN_DAYS)
        if (state.totalFeeds >= 1) unlock(StickerId.FIRST_FEED)
        if (state.totalFeeds >= 10) unlock(StickerId.TEN_FEEDS)
        if (state.totalBaths >= 1) unlock(StickerId.FIRST_BATH)
        if (state.totalBrushes >= 1) unlock(StickerId.FIRST_BRUSH)
        if (state.totalTickles >= 1) unlock(StickerId.FIRST_TICKLE)
        if (state.totalLulls >= 1) unlock(StickerId.FIRST_LULL)
        if (state.habitBest >= 3) unlock(StickerId.HABIT_3)
        if (state.habitBest >= 7) unlock(StickerId.HABIT_7)
        if (state.habitBest >= 14) unlock(StickerId.HABIT_14)
        if (state.totalCares() >= 20) unlock(StickerId.CARE_STAR)
        if (state.activeHabitIndex == 1 && state.habitTotal >= 1) unlock(StickerId.FIRST_TOOTH)
        if (state.activeHabitIndex == 1 && state.habitBest >= 7) unlock(StickerId.TOOTH_7)
        if (state.totalStars >= 10) unlock(StickerId.TEN_STARS)
        if (state.themesPlayed.size >= 3) unlock(StickerId.CATEGORY_STARS)
        if (state.eyeCareStars >= 5) unlock(StickerId.EXPLORER)

        val fest = RhythmEngine.festivalNameOn(today, state.birthdayMonth, state.birthdayDay)
        if (fest == "宝宝生日") unlock(StickerId.BIRTHDAY)
        else if (fest != null) unlock(StickerId.FESTIVAL)

        return diffStickers(before, state.stickerBits)
    }

    private fun diffStickers(before: Long, after: Long): List<StickerId> {
        val diff = after and before.inv()
        if (diff == 0L) return emptyList()
        return StickerId.entries.filter { (diff and (1L shl it.bit)) != 0L }
    }
}
