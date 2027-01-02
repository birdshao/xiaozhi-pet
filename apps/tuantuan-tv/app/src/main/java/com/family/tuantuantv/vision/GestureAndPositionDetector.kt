package com.family.tuantuantv.vision

import kotlin.math.abs
import kotlin.math.hypot

enum class GestureTrigger {
    NONE,
    RAISE_HAND_LISTEN, // 举手 0.8s 抗回声静音倾听（幼儿园举手发言）
    HOLD_CONFIRM,      // 举手 1.2s 确认进入当前高亮卡片
    SWIPE_NEXT,        // 右手向左大挥 -> 下一页
    SWIPE_PREV,        // 左手向右大挥 -> 上一页
    BOTH_HANDS_EXIT    // 双手高举 1.5s -> 安全暂停/退出
}

data class GestureSnapshot(
    /** 空间站位映射到屏幕横向区域（0=左, 1=中, 2=右，已镜像到屏幕坐标系） */
    val zoneIndex: Int,
    /** 单手举手确认进度 0f..1f（用于绘制金色圆环） */
    val confirmProgress: Float,
    /** 双手高举退出进度 0f..1f */
    val exitProgress: Float,
    /** 全身实时运动能量（供 123 木头人判断蹦跳 vs 冻住不动） */
    val motionEnergy: Float,
    val trigger: GestureTrigger
)

/**
 * 专为 3 岁宝宝 + 客厅 2.5 米优化的大动作手势与站位交互检测器：
 * - 带滞回防抖的左/中/右站位映射
 * - 0.8s 举手静音发言 + 1.2s 举手确认进入
 * - 挥手翻页带 1.5s 冷却防连翻
 * - 双手高举 1.5s 安全退出防误触
 * - 全身关键点位移能量（驱动 123 木头人红绿灯）
 */
class GestureAndPositionDetector(
    private val zoneCount: Int = 3,
    private val listenHoldMs: Long = 800L,
    private val confirmHoldMs: Long = 1200L,
    private val exitHoldMs: Long = 1500L,
    private val swipeCooldownMs: Long = 1500L
) {
    private var currentZone: Int = (zoneCount / 2).coerceAtLeast(0)
    private var singleHandSinceMs: Long = -1L
    private var listenFiredForCurrentHold = false
    private var confirmFiredForCurrentHold = false
    private var bothHandsSinceMs: Long = -1L
    private var exitFiredForCurrentHold = false

    private var lastSwipeMs: Long = -swipeCooldownMs
    private var prevSwipeSampleMs: Long = -1L
    private var prevScreenRightWristX: Float? = null
    private var prevScreenLeftWristX: Float? = null
    private var prevKeypoints: List<NormPoint>? = null
    private var handRaiseAccumMs: Long = 0L
    private var lastUpdateMs: Long = -1L

    fun reset() {
        singleHandSinceMs = -1L
        handRaiseAccumMs = 0L
        lastUpdateMs = -1L
        listenFiredForCurrentHold = false
        confirmFiredForCurrentHold = false
        bothHandsSinceMs = -1L
        exitFiredForCurrentHold = false
        prevSwipeSampleMs = -1L
        prevScreenRightWristX = null
        prevScreenLeftWristX = null
        prevKeypoints = null
    }

    fun update(
        player: TrackedPlayer?,
        mirrorX: Boolean,
        nowMs: Long,
        enableRaiseHandListen: Boolean = false,
        enableHoldConfirm: Boolean = true,
        enableSwipe: Boolean = false
    ): GestureSnapshot {
        val dt = if (lastUpdateMs >= 0L) (nowMs - lastUpdateMs).coerceIn(16L, 400L) else 100L
        lastUpdateMs = nowMs
        if (player == null || player.landmarks.size < 21) {
            // V34.0 人物丢失时清零历史挥手坐标与运动关键点，防止重入瞬间误翻页或爆运动能量
            singleHandSinceMs = -1L
            handRaiseAccumMs = 0L
            bothHandsSinceMs = -1L
            listenFiredForCurrentHold = false
            confirmFiredForCurrentHold = false
            exitFiredForCurrentHold = false
            prevSwipeSampleMs = -1L
            prevScreenRightWristX = null
            prevScreenLeftWristX = null
            prevKeypoints = null
            return GestureSnapshot(currentZone, 0f, 0f, 0f, GestureTrigger.NONE)
        }

        val lm = player.landmarks
        fun sx(normX: Float): Float = if (mirrorX) 1f - normX else normX

        // 1. 滞回站位分区（屏幕从左到右 0..zoneCount-1）
        val screenCenterX = sx(player.centerX)
        updateZoneWithHysteresis(screenCenterX)

        // 2. 全身运动能量（木头人红绿灯用：追踪头、双肩、双手腕、双肘位移总和）
        val motion = computeMotionEnergy(lm)

        // 3. 判定单手/双手高举（V34.0 适配 3 岁短臂：可见度 >= 0.28f）
        val lw = lm[15]
        val rw = lm[16]
        val leftUp = lw.visibility >= 0.28f && lw.y < player.shoulderY - 0.03f
        val rightUp = rw.visibility >= 0.28f && rw.y < player.shoulderY - 0.03f
        val bothUp = leftUp && rightUp && lw.y < player.headY + 0.06f && rw.y < player.headY + 0.06f

        var trigger = GestureTrigger.NONE
        var exitProgress = 0f
        var confirmProgress = 0f

        if (bothUp) {
            singleHandSinceMs = -1L
            handRaiseAccumMs = 0L
            listenFiredForCurrentHold = false
            confirmFiredForCurrentHold = false
            if (bothHandsSinceMs < 0L) bothHandsSinceMs = nowMs
            val held = (nowMs - bothHandsSinceMs).coerceAtLeast(0L)
            exitProgress = (held.toFloat() / exitHoldMs).coerceIn(0f, 1f)
            if (held >= exitHoldMs && !exitFiredForCurrentHold) {
                exitFiredForCurrentHold = true
                trigger = GestureTrigger.BOTH_HANDS_EXIT
            }
        } else {
            bothHandsSinceMs = -1L
            exitFiredForCurrentHold = false

            // 4. V34.0 挥手翻页检测：支持单手左右双向挥动，冷却期及 dt>400ms 时清零旧坐标防止误翻
            if (enableSwipe && nowMs - lastSwipeMs >= swipeCooldownMs) {
                val sampleValid = prevSwipeSampleMs >= 0L && (nowMs - prevSwipeSampleMs) <= 400L
                val curRx = if (rw.visibility >= 0.28f) sx(rw.x) else null
                val curLx = if (lw.visibility >= 0.28f) sx(lw.x) else null
                if (sampleValid) {
                    val prx = prevScreenRightWristX
                    val plx = prevScreenLeftWristX
                    val rDelta = if (curRx != null && prx != null) curRx - prx else 0f
                    val lDelta = if (curLx != null && plx != null) curLx - plx else 0f
                    val maxDelta = if (abs(rDelta) >= abs(lDelta)) rDelta else lDelta
                    if (maxDelta < -0.15f) {
                        lastSwipeMs = nowMs
                        trigger = GestureTrigger.SWIPE_NEXT
                        prevScreenRightWristX = null
                        prevScreenLeftWristX = null
                        prevSwipeSampleMs = -1L
                    } else if (maxDelta > 0.15f) {
                        lastSwipeMs = nowMs
                        trigger = GestureTrigger.SWIPE_PREV
                        prevScreenRightWristX = null
                        prevScreenLeftWristX = null
                        prevSwipeSampleMs = -1L
                    } else {
                        prevScreenRightWristX = curRx
                        prevScreenLeftWristX = curLx
                        prevSwipeSampleMs = nowMs
                    }
                } else {
                    prevScreenRightWristX = curRx
                    prevScreenLeftWristX = curLx
                    prevSwipeSampleMs = nowMs
                }
            } else {
                prevScreenRightWristX = null
                prevScreenLeftWristX = null
                prevSwipeSampleMs = -1L
            }

            // 5. 单手举手：漏桶式累积防抖，单帧掉点不归零
            if (trigger == GestureTrigger.NONE && (leftUp xor rightUp)) {
                if (singleHandSinceMs < 0L) singleHandSinceMs = nowMs
                val maxTarget = if (enableHoldConfirm) confirmHoldMs else listenHoldMs
                handRaiseAccumMs = (handRaiseAccumMs + dt).coerceAtMost(maxTarget + 200L)

                if (enableHoldConfirm) {
                    confirmProgress = (handRaiseAccumMs.toFloat() / confirmHoldMs).coerceIn(0f, 1f)
                    if (handRaiseAccumMs >= confirmHoldMs && !confirmFiredForCurrentHold) {
                        confirmFiredForCurrentHold = true
                        trigger = GestureTrigger.HOLD_CONFIRM
                    }
                } else if (enableRaiseHandListen) {
                    confirmProgress = (handRaiseAccumMs.toFloat() / listenHoldMs).coerceIn(0f, 1f)
                    if (handRaiseAccumMs >= listenHoldMs && !listenFiredForCurrentHold) {
                        listenFiredForCurrentHold = true
                        trigger = GestureTrigger.RAISE_HAND_LISTEN
                    }
                }
            } else if (trigger == GestureTrigger.NONE) {
                handRaiseAccumMs = (handRaiseAccumMs - (dt * 0.6f).toLong()).coerceAtLeast(0L)
                if (handRaiseAccumMs == 0L) {
                    singleHandSinceMs = -1L
                    listenFiredForCurrentHold = false
                    confirmFiredForCurrentHold = false
                }
            }
        }

        return GestureSnapshot(
            zoneIndex = currentZone,
            confirmProgress = confirmProgress,
            exitProgress = exitProgress,
            motionEnergy = motion,
            trigger = trigger
        )
    }

    private fun updateZoneWithHysteresis(screenX: Float) {
        if (zoneCount <= 1) {
            currentZone = 0
            return
        }
        val step = 1f / zoneCount
        val margin = 0.045f // 4.5% 滞回保护，站在分界线上不闪烁
        val raw = (screenX / step).toInt().coerceIn(0, zoneCount - 1)
        if (raw == currentZone) return
        val boundary = if (raw > currentZone) (currentZone + 1) * step else currentZone * step
        if (abs(screenX - boundary) >= margin) {
            currentZone = raw
        }
    }

    private fun computeMotionEnergy(lm: List<NormPoint>): Float {
        val indices = intArrayOf(0, 11, 12, 13, 14, 15, 16)
        val prev = prevKeypoints
        val curSample = indices.map { lm[it] }
        prevKeypoints = curSample
        if (prev == null || prev.size != curSample.size) return 0f
        var sum = 0f
        var cnt = 0
        for (i in curSample.indices) {
            if (curSample[i].visibility >= 0.4f && prev[i].visibility >= 0.4f) {
                sum += hypot(curSample[i].x - prev[i].x, curSample[i].y - prev[i].y)
                cnt++
            }
        }
        return if (cnt > 0) sum / cnt else 0f
    }
}
