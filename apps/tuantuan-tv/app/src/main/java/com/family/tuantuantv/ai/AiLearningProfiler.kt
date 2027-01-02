package com.family.tuantuantv.ai

import com.family.tuantuantv.core.CardMastery
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.library.EncyclopediaCard
import java.time.LocalDate

data class SkillRadar(
    val language: Int,   // 语言表达与双语启蒙 (0..100)
    val motor: Int,      // 大运动与身体协调 (0..100)
    val focus: Int,      // 专注力与好习惯 (0..100)
    val empathy: Int,    // 情感陪伴与共情 (0..100)
    val curiosity: Int   // 百科探索广度 (0..100)
) {
    fun weakestDimension(): Pair<String, Int> {
        val list = listOf(
            "语言表达" to language,
            "大运动活力" to motor,
            "专注好习惯" to focus,
            "情感陪伴" to empathy,
            "百科探索" to curiosity
        )
        return list.minByOrNull { it.second } ?: ("语言表达" to language)
    }

    fun strongestDimension(): Pair<String, Int> {
        val list = listOf(
            "语言表达" to language,
            "大运动活力" to motor,
            "专注好习惯" to focus,
            "情感陪伴" to empathy,
            "百科探索" to curiosity
        )
        return list.maxByOrNull { it.second } ?: ("语言表达" to language)
    }

    fun toMap(): Map<String, Int> = mapOf(
        "language" to language,
        "motor" to motor,
        "focus" to focus,
        "empathy" to empathy,
        "curiosity" to curiosity
    )
}

data class MasterySummary(
    val masteredCount: Int,
    val learningCount: Int,
    val dueTodayCount: Int,
    val weakestCardIds: List<String>,
    val masteredCardIds: List<String>
)

/**
 * V8.0 端侧 AI 学情画像与艾宾浩斯遗忘复习调度器：
 * - 计算 3~5 岁五维早期发展能力雷达（0..100，永不制造焦虑，起点温暖保底）
 * - 基于艾宾浩斯复习时间与掌握度动态排序闪卡，让薄弱词优先复现
 * - 自动生成家长端可读的温暖育儿周报洞察
 */
object AiLearningProfiler {

    fun computeSkillRadar(state: TuantuanState): SkillRadar {
        val masteredCards = state.cardMastery.values.count { it.masteryScore >= 70 }
        val avgMastery = if (state.cardMastery.isEmpty()) 0
        else state.cardMastery.values.sumOf { it.masteryScore } / state.cardMastery.size

        val language = (24 + state.booksFinished * 7 + masteredCards * 3 + state.totalFlashcardsPracticed / 2 + state.totalSpeakAlouds * 3 + state.totalVoiceChats * 2)
            .coerceIn(20, 100)
        val motor = (22 + state.gamesCompleted * 8 + state.totalMusicSessions * 4 + state.totalGesturePraises * 3)
            .coerceIn(20, 100)
        val focus = (25 + state.eyeCareStars * 6 + state.habitBest * 5 + state.habitTotal * 2 + state.totalMathSolved * 3 + state.activeDays * 2)
            .coerceIn(20, 100)
        val empathy = (26 + state.totalCares() * 3 + state.totalDrawings * 3 + (state.petAffection / 3))
            .coerceIn(20, 100)
        val curiosity = (22 + state.themesPlayed.size * 10 + state.totalVoiceChats * 4 + state.totalDrawings * 5 + state.totalMathSolved * 3 + avgMastery / 3)
            .coerceIn(20, 100)

        return SkillRadar(
            language = language,
            motor = motor,
            focus = focus,
            empathy = empathy,
            curiosity = curiosity
        )
    }

    fun summarizeMastery(state: TuantuanState, today: LocalDate = LocalDate.now()): MasterySummary {
        val todayStr = today.toString()
        val entries = state.cardMastery.values
        val mastered = entries.filter { it.masteryScore >= 75 }.sortedByDescending { it.masteryScore }
        val learning = entries.filter { it.masteryScore in 1..74 }.sortedBy { it.masteryScore }
        val due = entries.filter { it.nextReviewDate.isNotBlank() && it.nextReviewDate <= todayStr }
        return MasterySummary(
            masteredCount = mastered.size,
            learningCount = learning.size,
            dueTodayCount = due.size,
            weakestCardIds = learning.take(6).map { it.cardId },
            masteredCardIds = mastered.take(8).map { it.cardId }
        )
    }

    /**
     * 按艾宾浩斯遗忘优先级对当前主题卡片排序：
     * 1) 已到期复习且掌握度偏低 -> 最优先
     * 2) 还没见过的新词 -> 次优先
     * 3) 已熟练掌握的词 -> 排后穿插复习
     */
    fun prioritizeCards(
        cards: List<EncyclopediaCard>,
        state: TuantuanState,
        today: LocalDate = LocalDate.now()
    ): List<EncyclopediaCard> {
        val todayStr = today.toString()
        return cards.sortedBy { card ->
            val m: CardMastery? = state.cardMastery[card.id]
            when {
                m == null -> 35 // 新词，适度靠前
                m.nextReviewDate.isNotBlank() && m.nextReviewDate <= todayStr -> m.masteryScore / 4 // 到期复习最优先 (0..25)
                m.masteryScore < 60 -> 26 + m.masteryScore / 8 // 薄弱词
                else -> 60 + m.masteryScore // 已掌握词排后巩固
            }
        }
    }

    /** 自动挑选今天最值得巩固的百科闪卡主题 */
    fun suggestBestFlashcardTheme(
        state: TuantuanState,
        lastReadThemeHint: String? = null,
        today: LocalDate = LocalDate.now()
    ): Pair<String, String> {
        val themes = listOf("animals", "fruits", "vehicles", "colors", "numbers")
        val themeNames = mapOf(
            "animals" to "动物",
            "fruits" to "水果",
            "vehicles" to "交通工具",
            "colors" to "颜色",
            "numbers" to "数字"
        )
        val todayStr = today.toString()

        // 1. 若有已到期复习的薄弱主题，优先巩固
        val dueByTheme = state.cardMastery.values
            .filter { it.theme in themes && it.nextReviewDate.isNotBlank() && it.nextReviewDate <= todayStr && it.masteryScore < 85 }
            .groupBy { it.theme }
        val topDue = dueByTheme.maxByOrNull { it.value.size }
        if (topDue != null) {
            return topDue.key to "有 ${topDue.value.size} 张「${themeNames[topDue.key]}」词卡刚好到艾宾浩斯复习期"
        }

        // 2. 若刚读过某主题绘本，趁热打铁联动双语闪卡
        if (lastReadThemeHint != null && lastReadThemeHint in themes) {
            return lastReadThemeHint to "衔接刚看过的绘本主题，趁热打铁认识「${themeNames[lastReadThemeHint]}」双语词"
        }

        // 3. 挑选还没探索过或练习最少的主题
        val unseen = themes.firstOrNull { it !in state.themesPlayed }
        if (unseen != null) {
            return unseen to "探索全新的「${themeNames[unseen]}」双语百科，拓宽词汇面"
        }

        val leastMastered = themes.minByOrNull { t ->
            state.cardMastery.values.filter { it.theme == t }.sumOf { it.masteryScore }
        } ?: "animals"
        return leastMastered to "巩固「${themeNames[leastMastered]}」双语听辨，提升听音反应速度"
    }

    /** 生成温暖、具体、零焦虑的家长 AI 成长洞察 */
    fun composeParentInsight(
        state: TuantuanState,
        radar: SkillRadar = computeSkillRadar(state),
        today: LocalDate = LocalDate.now()
    ): String {
        val name = state.childName
        val (strongName, strongScore) = radar.strongestDimension()
        val (weakName, weakScore) = radar.weakestDimension()
        val mastery = summarizeMastery(state, today)

        val masteryHint = when {
            mastery.dueTodayCount > 0 -> "今天有 ${mastery.dueTodayCount} 张双语闪卡到了黄金复习点，点开「听音找一找」2 分钟就能牢牢记住。"
            mastery.masteredCount >= 5 -> "已经熟练掌握 ${mastery.masteredCount} 张中英双语词卡，词汇积累非常稳！"
            else -> "平时看绘本间隙可以带${name}刷 3~5 张双语闪卡，建立「图像→双语语音」直觉。"
        }
        val balanceHint = if (strongScore - weakScore >= 12) {
            "${name}在「$strongName」表现亮眼（$strongScore 分），接下来团团会在今日课表里温柔多安排一点「$weakName」互动，帮${name}均衡长高长大。"
        } else {
            "${name}的五维启蒙非常均衡（最高「$strongName」$strongScore 分），继续保持每天 15 分钟轻松陪伴就最棒啦！"
        }
        return "$balanceHint $masteryHint"
    }
}
