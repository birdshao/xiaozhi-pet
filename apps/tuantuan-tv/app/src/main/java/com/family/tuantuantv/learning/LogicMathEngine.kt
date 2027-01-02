package com.family.tuantuantv.learning

import com.family.tuantuantv.ai.AiAdaptiveDifficulty
import com.family.tuantuantv.core.AgeTier
import kotlin.random.Random

enum class MathQuestionKind(val label: String) {
    COUNT_ITEMS("数一数有几个"),
    COMPARE_MORE("哪一边更多呀"),
    ODD_ONE_OUT("找找谁不一样"),
    PATTERN_NEXT("排排队找规律")
}

data class VisualSlot(
    val emoji: String,
    val label: String,
    val count: Int = 1,
    val colorHex: String = "#EFA94A"
)

data class MathOption(
    val id: String,
    val title: String,
    val subtitle: String = "",
    val emoji: String = "",
    val count: Int = 0,
    val colorHex: String = "#5C9E78"
)

data class LogicMathQuestion(
    val kind: MathQuestionKind,
    val prompt: String,
    val stageSlots: List<VisualSlot>,
    val options: List<MathOption>,
    val correctOptionId: String,
    val praiseText: String
)

/**
 * V12.0 蒙氏具象化「数感与逻辑启蒙引擎」（对齐 3~5 岁摩比思维核心能力，100% 离线可单测）：
 * - 绝不出现枯燥抽象算式，全部用温暖可爱的苹果/小猫/星星/汽车实物具象呈现；
 * - 4 大核心思维题型轮转：点数（数量对应）、比较多少、分类找不同、ABAB 序列规律；
 * - 结合 AgeTier（3 岁起步 1~5，4 岁扩展至 1~8）与 AiAdaptiveDifficulty 动态调节，答偏零惩罚！
 */
class LogicMathEngine(
    private val ageTier: AgeTier = AgeTier.SPROUT,
    private val rng: Random = Random.Default
) {
    val difficulty = AiAdaptiveDifficulty()
    var score: Int = 0
        private set
    private var roundIndex = 0

    private val countItems = listOf(
        Triple("🍎", "红苹果", "#E37D6F"),
        Triple("⭐", "小星星", "#EFA94A"),
        Triple("🐱", "小橘猫", "#E89A48"),
        Triple("🍓", "甜草莓", "#E06A6A"),
        Triple("🚗", "小汽车", "#5699C9"),
        Triple("🌸", "小花朵", "#D97AA6")
    )

    private val categoryPools = listOf(
        "小动物" to listOf("🐱" to "小猫", "🐶" to "小狗", "🐼" to "熊猫", "🐘" to "大象", "🦆" to "小鸭"),
        "好吃水果" to listOf("🍎" to "苹果", "🍌" to "香蕉", "🍉" to "西瓜", "🍓" to "草莓", "🍇" to "葡萄"),
        "交通工具" to listOf("🚗" to "汽车", "🚌" to "公交", "✈️" to "飞机", "🚀" to "火箭", "🚢" to "轮船")
    )

    fun nextQuestion(preferredKind: MathQuestionKind? = null): LogicMathQuestion {
        val kind = preferredKind ?: MathQuestionKind.entries[roundIndex % MathQuestionKind.entries.size]
        roundIndex++
        return when (kind) {
            MathQuestionKind.COUNT_ITEMS -> buildCountQuestion()
            MathQuestionKind.COMPARE_MORE -> buildCompareQuestion()
            MathQuestionKind.ODD_ONE_OUT -> buildOddOneOutQuestion()
            MathQuestionKind.PATTERN_NEXT -> buildPatternQuestion()
        }
    }

    fun checkAnswer(q: LogicMathQuestion, optionId: String): Boolean {
        val hit = q.correctOptionId == optionId
        if (hit) {
            score++
            difficulty.recordHit()
        } else {
            difficulty.recordMiss()
        }
        return hit
    }

    private fun buildCountQuestion(): LogicMathQuestion {
        val maxN = when {
            difficulty.shouldShowGentleHint -> 4
            ageTier == AgeTier.SPROUT -> if (difficulty.consecutiveHits >= 3) 6 else 5
            ageTier == AgeTier.EXPLORER -> 8
            else -> 9
        }
        val target = rng.nextInt(1, maxN + 1)
        val (emoji, name, hex) = countItems[rng.nextInt(countItems.size)]

        val distractors = ((1..maxN).filter { it != target }).shuffled(rng).take(2)
        val nums = (listOf(target) + distractors).shuffled(rng)
        val options = nums.map { n ->
            MathOption(
                id = "num_$n",
                title = "$n",
                subtitle = "$n 个",
                colorHex = hex
            )
        }
        return LogicMathQuestion(
            kind = MathQuestionKind.COUNT_ITEMS,
            prompt = "数一数，画面里一共有几个$name 呀？",
            stageSlots = listOf(VisualSlot(emoji = emoji, label = name, count = target, colorHex = hex)),
            options = options,
            correctOptionId = "num_$target",
            praiseText = "数得太准啦！不多不少正好是 $target 个$name！"
        )
    }

    private fun buildCompareQuestion(): LogicMathQuestion {
        val (emoji, name, _) = countItems[rng.nextInt(countItems.size)]
        val minDiff = if (ageTier == AgeTier.SPROUT || difficulty.shouldShowGentleHint) 2 else 1
        val small = rng.nextInt(1, 5)
        val large = (small + rng.nextInt(minDiff, 4)).coerceAtMost(8)
        val leftMore = rng.nextBoolean()
        val leftCount = if (leftMore) large else small
        val rightCount = if (leftMore) small else large

        val opts = listOf(
            MathOption("left", "左边更多", "左边有 $leftCount 个", emoji, leftCount, "#E37D6F"),
            MathOption("right", "右边更多", "右边有 $rightCount 个", emoji, rightCount, "#5699C9")
        )
        return LogicMathQuestion(
            kind = MathQuestionKind.COMPARE_MORE,
            prompt = "比一比，哪一个篮子里的$name 更多呀？",
            stageSlots = listOf(
                VisualSlot(emoji, "左边篮子", leftCount, "#E37D6F"),
                VisualSlot(emoji, "右边篮子", rightCount, "#5699C9")
            ),
            options = opts,
            correctOptionId = if (leftMore) "left" else "right",
            praiseText = "火眼金睛！${if (leftMore) "左边" else "右边"}有 $large 个$name，真的更多哦！"
        )
    }

    private fun buildOddOneOutQuestion(): LogicMathQuestion {
        val shuffledCats = categoryPools.shuffled(rng)
        val (mainCatName, mainItems) = shuffledCats[0]
        val (oddCatName, oddItems) = shuffledCats[1]

        val pair = mainItems.shuffled(rng).take(2)
        val odd = oddItems[rng.nextInt(oddItems.size)]

        val rawOpts = listOf(
            MathOption("m0", pair[0].second, mainCatName, pair[0].first, 1, "#5C9E78"),
            MathOption("m1", pair[1].second, mainCatName, pair[1].first, 1, "#5C9E78"),
            MathOption("odd", odd.second, oddCatName, odd.first, 1, "#EFA94A")
        ).shuffled(rng)

        return LogicMathQuestion(
            kind = MathQuestionKind.ODD_ONE_OUT,
            prompt = "找找谁不一样！哪一张不是「$mainCatName」呀？",
            stageSlots = emptyList(),
            options = rawOpts,
            correctOptionId = "odd",
            praiseText = "观察力太棒啦！「${odd.second}」属于$oddCatName，另外两个才是$mainCatName！"
        )
    }

    private fun buildPatternQuestion(): LogicMathQuestion {
        val chosen = countItems.shuffled(rng).take(3)
        val a = chosen[0]
        val b = chosen[1]
        val c = chosen[2]
        // ABAB? -> 答案是 A！3 岁宝宝最容易建立的规律直觉
        val seq = listOf(
            VisualSlot(a.first, a.second, 1, a.third),
            VisualSlot(b.first, b.second, 1, b.third),
            VisualSlot(a.first, a.second, 1, a.third),
            VisualSlot(b.first, b.second, 1, b.third),
            VisualSlot("❓", "该谁啦", 1, "#EFA94A")
        )
        val opts = listOf(
            MathOption("ans_a", a.second, "选我排后面", a.first, 1, a.third),
            MathOption("ans_b", b.second, "选我排后面", b.first, 1, b.third),
            MathOption("ans_c", c.second, "选我排后面", c.first, 1, c.third)
        ).shuffled(rng)

        return LogicMathQuestion(
            kind = MathQuestionKind.PATTERN_NEXT,
            prompt = "排排队找规律：${a.second}、${b.second}、${a.second}、${b.second}，下一个该轮到谁呀？",
            stageSlots = seq,
            options = opts,
            correctOptionId = "ans_a",
            praiseText = "规律大师！一排一排轮流来，下一个果然是「${a.second}」！"
        )
    }
}
