package com.family.tuantuantv.ai

import kotlin.random.Random

enum class RhythmMode {
    FREESTYLE,
    FOLLOW_BEAT
}

data class RhythmHitOutcome(
    val padIndex: Int,
    val matched: Boolean,
    val melodyCompleted: Boolean,
    val nextExpectedPad: Int?,
    val completedMelodies: Int
)

/**
 * V9.0 端侧 AI 五声音阶音乐节奏与记忆跟拍引擎：
 * - 4 枚暖色大乐器垫（Do / Re / Mi / Sol），无论自由乱拍还是跟拍都悦耳治愈；
 * - 跟拍模式结合 AiAdaptiveDifficulty 自动在 2~4 拍之间平滑调节，答偏零惩罚温柔重听！
 */
class RhythmBeatEngine(
    private val padCount: Int = 4,
    private val rng: Random = Random.Default
) {
    val difficulty = AiAdaptiveDifficulty()
    var currentPattern: List<Int> = emptyList()
        private set
    var progressIndex: Int = 0
        private set
    var completedMelodies: Int = 0
        private set

    fun nextPattern(): List<Int> {
        val len = when {
            difficulty.shouldShowGentleHint -> 2
            difficulty.consecutiveHits >= 3 -> 4
            completedMelodies >= 2 -> 3
            else -> 2
        }
        val seq = mutableListOf<Int>()
        repeat(len) { idx ->
            var pick = rng.nextInt(padCount)
            if (idx > 0 && pick == seq.last() && padCount > 1) {
                pick = (pick + 1) % padCount
            }
            seq.add(pick)
        }
        currentPattern = seq
        progressIndex = 0
        return seq
    }

    fun submitHit(padIndex: Int): RhythmHitOutcome {
        if (currentPattern.isEmpty()) nextPattern()
        val expected = currentPattern[progressIndex]
        return if (padIndex == expected) {
            progressIndex++
            if (progressIndex >= currentPattern.size) {
                completedMelodies++
                difficulty.recordHit()
                progressIndex = 0
                RhythmHitOutcome(
                    padIndex = padIndex,
                    matched = true,
                    melodyCompleted = true,
                    nextExpectedPad = null,
                    completedMelodies = completedMelodies
                )
            } else {
                RhythmHitOutcome(
                    padIndex = padIndex,
                    matched = true,
                    melodyCompleted = false,
                    nextExpectedPad = currentPattern[progressIndex],
                    completedMelodies = completedMelodies
                )
            }
        } else {
            // 零惩罚温柔纠偏：保留当前进度的期望提示
            difficulty.recordMiss()
            RhythmHitOutcome(
                padIndex = padIndex,
                matched = false,
                melodyCompleted = false,
                nextExpectedPad = expected,
                completedMelodies = completedMelodies
            )
        }
    }

    fun reset() {
        difficulty.reset()
        currentPattern = emptyList()
        progressIndex = 0
        completedMelodies = 0
    }
}
