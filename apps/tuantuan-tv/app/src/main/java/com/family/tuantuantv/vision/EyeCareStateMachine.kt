package com.family.tuantuantv.vision

enum class EyeCareDistanceState {
    NO_PERSON, SAFE, TOO_CLOSE
}

data class EyeCareOutput(
    val distanceState: EyeCareDistanceState,
    val justEnteredTooClose: Boolean = false,
    val justReturnedSafe: Boolean = false,
    val justPersonLeftFromClose: Boolean = false,
    val shouldRemindDarkRoom: Boolean = false,
    val avgLuma: Int = 128
)

/**
 * 护眼距离 + 客厅暗光双防抖状态机（纯逻辑，完整单测）：
 * - 连续 >= 2000ms 超近阈值 -> TOO_CLOSE（触发团团捂眼温柔暂停）
 * - 在 TOO_CLOSE 下连续 >= 1800ms 退回安全距离 -> SAFE（自动恢复并奖励亮眼星）
 * - 连续 >= 5000ms 画面平均亮度过低 -> 温和提醒开灯（5 分钟冷却防刷屏）
 */
class EyeCareStateMachine(
    var shoulderThreshold: Float = 0.39f,
    var earThreshold: Float = 0.21f,
    var darkLumaThreshold: Int = 36,
    private val closeConfirmMs: Long = 2000L,
    private val safeConfirmMs: Long = 1800L,
    private val darkConfirmMs: Long = 5000L,
    private val darkCooldownMs: Long = 300_000L
) {
    private var currentState: EyeCareDistanceState = EyeCareDistanceState.NO_PERSON
    private var closeSinceMs: Long = -1L
    private var safeSinceMs: Long = -1L
    private var darkSinceMs: Long = -1L
    private var lastDarkRemindMs: Long = -darkCooldownMs

    fun reset() {
        currentState = EyeCareDistanceState.NO_PERSON
        closeSinceMs = -1L
        safeSinceMs = -1L
        darkSinceMs = -1L
    }

    fun update(
        hasPerson: Boolean,
        shoulderRatio: Float,
        earRatio: Float,
        avgLuma: Int,
        nowMs: Long
    ): EyeCareOutput {
        var enteredClose = false
        var returnedSafe = false
        var personLeftFromClose = false

        if (!hasPerson) {
            closeSinceMs = -1L
            if (currentState == EyeCareDistanceState.TOO_CLOSE) {
                if (safeSinceMs < 0L) safeSinceMs = nowMs
                if (nowMs - safeSinceMs >= safeConfirmMs) {
                    currentState = EyeCareDistanceState.NO_PERSON
                    safeSinceMs = -1L
                    // V34.0 区分「孩子离开画面」与「真正退回安全距离」，避免无人在场误发亮眼星！
                    personLeftFromClose = true
                }
            } else {
                currentState = EyeCareDistanceState.NO_PERSON
                safeSinceMs = -1L
            }
        } else {
            val isTooCloseNow = shoulderRatio > shoulderThreshold || earRatio > earThreshold
            // 增加 8% 回滞带防止临界点反复横跳
            val isDefinitelySafe = shoulderRatio < shoulderThreshold * 0.92f && earRatio < earThreshold * 0.92f

            if (currentState != EyeCareDistanceState.TOO_CLOSE) {
                safeSinceMs = -1L
                if (isTooCloseNow) {
                    if (closeSinceMs < 0L) closeSinceMs = nowMs
                    if (nowMs - closeSinceMs >= closeConfirmMs) {
                        currentState = EyeCareDistanceState.TOO_CLOSE
                        closeSinceMs = -1L
                        enteredClose = true
                    }
                } else {
                    closeSinceMs = -1L
                    currentState = EyeCareDistanceState.SAFE
                }
            } else {
                closeSinceMs = -1L
                if (isDefinitelySafe) {
                    if (safeSinceMs < 0L) safeSinceMs = nowMs
                    if (nowMs - safeSinceMs >= safeConfirmMs) {
                        currentState = EyeCareDistanceState.SAFE
                        safeSinceMs = -1L
                        returnedSafe = true
                    }
                } else {
                    safeSinceMs = -1L
                }
            }
        }

        // 客厅暗光监测
        var remindDark = false
        if (avgLuma in 1 until darkLumaThreshold) {
            if (darkSinceMs < 0L) darkSinceMs = nowMs
            if (nowMs - darkSinceMs >= darkConfirmMs && nowMs - lastDarkRemindMs >= darkCooldownMs) {
                lastDarkRemindMs = nowMs
                darkSinceMs = -1L
                remindDark = true
            }
        } else {
            darkSinceMs = -1L
        }

        return EyeCareOutput(
            distanceState = currentState,
            justEnteredTooClose = enteredClose,
            justReturnedSafe = returnedSafe,
            justPersonLeftFromClose = personLeftFromClose,
            shouldRemindDarkRoom = remindDark,
            avgLuma = avgLuma
        )
    }
}
