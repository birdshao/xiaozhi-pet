package com.family.tuantuantv.library

import kotlin.random.Random

data class FlashcardQuizRound(
    val target: EncyclopediaCard,
    val options: List<EncyclopediaCard>
)

/**
 * V7.0 纯逻辑「双语听音找一找」三选一出题与零惩罚计分引擎（100% 单元测试覆盖）：
 * - 保证每轮 3 张选项互不重复且连续两轮目标不重复；
 * - 选对加星，选偏零扣分温柔重试。
 */
class FlashcardQuizEngine(
    private val pool: List<EncyclopediaCard>,
    private val rng: Random = Random.Default
) {
    var score: Int = 0
        private set
    private var lastTargetId: String? = null

    fun nextRound(): FlashcardQuizRound? {
        if (pool.isEmpty()) return null
        val candidates = pool.filter { it.id != lastTargetId }.ifEmpty { pool }
        val target = candidates[rng.nextInt(candidates.size)]
        lastTargetId = target.id

        val distractors = pool.filter { it.id != target.id }.shuffled(rng).take(2)
        val options = (listOf(target) + distractors).shuffled(rng)
        return FlashcardQuizRound(target = target, options = options)
    }

    fun checkAnswer(round: FlashcardQuizRound, picked: EncyclopediaCard): Boolean {
        val hit = picked.id == round.target.id
        if (hit) score++
        return hit
    }

    fun resetScore() {
        score = 0
        lastTargetId = null
    }
}
