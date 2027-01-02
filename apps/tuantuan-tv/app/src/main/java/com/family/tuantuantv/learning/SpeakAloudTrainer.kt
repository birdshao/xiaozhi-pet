package com.family.tuantuantv.learning

import com.family.tuantuantv.library.EncyclopediaCard

enum class SpeakMatchLevel {
    EXACT_CLEAR,     // ASR 明确命中目标词（含童声近音）
    BRAVE_VOICE,     // 3 岁奶音勇敢大声开口发声，给予温暖正向鼓励
    WAITING          // 尚未检测到开口声音
}

data class SpeakCheckOutcome(
    val level: SpeakMatchLevel,
    val message: String
)

/**
 * V12.0 3 岁童声友好型「跟读开口鼓励」判定引擎：
 * - 支持叠字/单字/常见童声近音容错（如 小猫/猫猫/喵、苹果/平果、小狗/狗狗/汪、banana/香蕉）；
 * - 零挫败保护：只要宝宝勇敢大声对着电视跟读，即便 ASR 没听清全部音节，也会夸奖「勇敢大声读出来啦」！
 */
object SpeakAloudTrainer {

    private val CHILD_ALIASES = mapOf(
        "cat" to listOf("猫", "喵", "小猫", "猫猫"),
        "dog" to listOf("狗", "汪", "小狗", "狗狗"),
        "duck" to listOf("鸭", "嘎", "小鸭", "鸭鸭"),
        "bird" to listOf("鸟", "小鸟", "鸟鸟"),
        "pig" to listOf("猪", "小猪", "猪猪"),
        "cow" to listOf("牛", "奶牛", "哞"),
        "sheep" to listOf("羊", "绵羊", "咩"),
        "apple" to listOf("苹果", "平果", "果果"),
        "banana" to listOf("香蕉", "香焦", "焦焦"),
        "watermelon" to listOf("西瓜", "西瓜瓜"),
        "car" to listOf("车", "汽车", "车车", "小车"),
        "bus" to listOf("公交", "巴士", "大车"),
        "airplane" to listOf("飞机", "大飞机")
    )

    fun evaluate(
        card: EncyclopediaCard,
        recognizedText: String,
        peakAudioLevel: Float,
        childName: String
    ): SpeakCheckOutcome {
        val clean = recognizedText.trim().lowercase().replace(Regex("[\\s，。！？,\\.!?]"), "")
        val zh = card.zh.trim()
        val en = card.en.trim().lowercase()
        val aliases = CHILD_ALIASES[card.id].orEmpty()

        val matchedExact = clean.isNotEmpty() && (
            clean.contains(zh) ||
                (zh.length >= 2 && clean.contains(zh.last())) ||
                (en.length >= 3 && clean.contains(en)) ||
                aliases.any { a -> clean.contains(a) }
            )

        return when {
            matchedExact -> SpeakCheckOutcome(
                level = SpeakMatchLevel.EXACT_CLEAR,
                message = "太棒啦！${childName}把「${card.zh} · ${card.en}」读得又清楚又响亮！★"
            )
            peakAudioLevel >= 0.22f || clean.isNotEmpty() -> SpeakCheckOutcome(
                level = SpeakMatchLevel.BRAVE_VOICE,
                message = "好勇敢！团团听到${childName}大声跟着读「${card.zh}」啦，给你一颗开口星！★"
            )
            else -> SpeakCheckOutcome(
                level = SpeakMatchLevel.WAITING,
                message = "跟着团团大声读出来：「${card.zh} · ${card.en}」吧！"
            )
        }
    }
}
