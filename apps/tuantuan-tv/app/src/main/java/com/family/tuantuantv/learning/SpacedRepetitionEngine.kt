package com.family.tuantuantv.learning

import com.family.tuantuantv.core.CardMastery
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.library.EncyclopediaCard
import java.time.LocalDate

enum class MemoryStage(val label: String) {
    NEW("未学新词"),
    LEARNING("初识中"),
    REVIEWING("巩固中"),
    MASTERED("已熟练")
}

data class ThemeMasteryStats(
    val theme: String,
    val themeZh: String,
    val totalCards: Int,
    val masteredCount: Int,
    val learningCount: Int,
    val dueCount: Int,
    val masteryPercent: Int
)

/**
 * V12.0 轻量化 SM-2 间隔重复记忆引擎：
 * - 四阶记忆曲线（未学 -> 初识 1天 -> 巩固 3/6天 -> 长期掌握 14/30天）；
 * - 每日智能混排复习队列（优先到期复习词，穿插不超过 3 张新词，防止 3 岁宝宝一次接收太多新词产生挫败）；
 * - 按主题输出 0~100% 真实词汇掌握率，供电视闪卡页与家长手机学习看板直观展示。
 */
object SpacedRepetitionEngine {

    fun stageOf(mastery: CardMastery?): MemoryStage = when {
        mastery == null || mastery.seenCount == 0 -> MemoryStage.NEW
        mastery.masteryScore >= 80 && mastery.quizHits >= 2 -> MemoryStage.MASTERED
        mastery.masteryScore >= 45 -> MemoryStage.REVIEWING
        else -> MemoryStage.LEARNING
    }

    /** SM-2 轻量化评分更新：返回（新掌握度 0..100, 下次复习间隔天数） */
    fun computeNextSchedule(current: CardMastery, hit: Boolean): Pair<Int, Long> {
        return if (hit) {
            val streakBoost = (current.quizHits + 1).coerceAtMost(5)
            val newScore = (current.masteryScore + 24 + streakBoost * 3).coerceAtMost(100)
            val nextGapDays = when {
                newScore >= 95 && current.quizHits >= 3 -> 21L
                newScore >= 82 -> 10L
                newScore >= 60 -> 4L
                else -> 1L
            }
            newScore to nextGapDays
        } else {
            val newScore = (current.masteryScore - 12).coerceAtLeast(12)
            newScore to 0L // 当天立刻回到复习池，零惩罚温和巩固
        }
    }

    /** 构造适合 3 岁宝宝的每日科学混排复习队列：到期薄弱词优先 + 穿插少量新词 + 末尾已掌握词 */
    fun buildSmartDeck(
        themeCards: List<EncyclopediaCard>,
        state: TuantuanState,
        today: LocalDate = LocalDate.now(),
        maxNewCardsFront: Int = 3
    ): List<EncyclopediaCard> {
        val todayStr = today.toString()
        val due = mutableListOf<EncyclopediaCard>()
        val fresh = mutableListOf<EncyclopediaCard>()
        val active = mutableListOf<EncyclopediaCard>()
        val mastered = mutableListOf<EncyclopediaCard>()

        for (c in themeCards) {
            val m = state.cardMastery[c.id]
            when {
                m == null || m.seenCount == 0 -> fresh.add(c)
                m.nextReviewDate.isNotBlank() && m.nextReviewDate <= todayStr -> due.add(c)
                stageOf(m) == MemoryStage.MASTERED -> mastered.add(c)
                else -> active.add(c)
            }
        }
        due.sortBy { state.cardMastery[it.id]?.masteryScore ?: 0 }
        active.sortBy { state.cardMastery[it.id]?.masteryScore ?: 0 }

        val result = ArrayList<EncyclopediaCard>(themeCards.size)
        result.addAll(due)
        result.addAll(fresh.take(maxNewCardsFront))
        result.addAll(active)
        result.addAll(fresh.drop(maxNewCardsFront))
        result.addAll(mastered)
        return result
    }

    fun computeThemeStats(
        allThemes: List<Pair<String, String>>,
        cardsProvider: (String) -> List<EncyclopediaCard>,
        state: TuantuanState,
        today: LocalDate = LocalDate.now()
    ): List<ThemeMasteryStats> {
        val todayStr = today.toString()
        return allThemes.map { (key, zh) ->
            val list = cardsProvider(key)
            var mastered = 0
            var learning = 0
            var due = 0
            var scoreSum = 0
            for (c in list) {
                val m = state.cardMastery[c.id]
                val st = stageOf(m)
                if (st == MemoryStage.MASTERED) mastered++
                else if (st == MemoryStage.LEARNING || st == MemoryStage.REVIEWING) learning++
                if (m != null && m.nextReviewDate.isNotBlank() && m.nextReviewDate <= todayStr && st != MemoryStage.MASTERED) {
                    due++
                }
                scoreSum += (m?.masteryScore ?: 0)
            }
            val pct = if (list.isEmpty()) 0 else (scoreSum / list.size).coerceIn(0, 100)
            ThemeMasteryStats(
                theme = key,
                themeZh = zh,
                totalCards = list.size,
                masteredCount = mastered,
                learningCount = learning,
                dueCount = due,
                masteryPercent = pct
            )
        }
    }
}
