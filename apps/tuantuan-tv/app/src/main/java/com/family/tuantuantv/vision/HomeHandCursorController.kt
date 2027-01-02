package com.family.tuantuantv.vision

import kotlin.math.hypot

data class HomeHandCursorState(
    val visible: Boolean = false,
    val normX: Float = 0.5f,
    val normY: Float = 0.72f,
    val hoveredCardIndex: Int = -1,
    val dwellProgress: Float = 0f,
    val confirmedCardIndex: Int = -1,
    val statusHint: String? = null
)

/**
 * V2.2.1 首页严格防误触手势光标状态机（彻底解决“站着不动就乱选”的 Midas Touch 问题）：
 * 1. 激活门槛：单手必须明确高举过肩部上方（wrist.y < shoulderY - 0.05f）并持续 >= 380ms 才唤醒猫爪光标；
 *    双手自然垂放、抱手、拿遥控器/手机、快速挠头 100% 不唤醒！
 * 2. 放下即灭：一旦手部降回肩线下方（wrist.y > shoulderY + 0.03f），光标立即消失并清空一切进度。
 * 3. 稳停确认：光标水平指向 4 张卡片之一，且手部保持平稳（帧间抖动 < 0.045）连续停留 1.6s 才真正打开，
 *    手快速扫过绝不误触发；确认后自动进入 2.2s 冷却期。
 */
class HomeHandCursorController(
    private val cardCount: Int = 4,
    private val engageHoldMs: Long = 380L,
    private val confirmDwellMs: Long = 1600L,
    private val cooldownAfterConfirmMs: Long = 2200L,
    private val maxSteadyMoveDelta: Float = 0.045f
) {
    private var engaged = false
    private var raiseSinceMs = -1L
    private var lastHoveredIdx = -1
    private var dwellAccumMs = 0L
    private var lastUpdateMs = -1L
    private var prevCursorX = -1f
    private var prevCursorY = -1f
    private var cooldownUntilMs = 0L

    fun reset(nowMs: Long = 0L) {
        engaged = false
        raiseSinceMs = -1L
        lastHoveredIdx = -1
        dwellAccumMs = 0L
        lastUpdateMs = -1L
        prevCursorX = -1f
        prevCursorY = -1f
        cooldownUntilMs = nowMs + 800L
    }

    fun update(player: TrackedPerson?, mirrorX: Boolean, nowMs: Long): HomeHandCursorState {
        val dt = if (lastUpdateMs >= 0L) (nowMs - lastUpdateMs).coerceIn(10L, 250L) else 60L
        lastUpdateMs = nowMs

        if (player == null || player.landmarks.size < 21) {
            clearEngagement()
            return HomeHandCursorState(visible = false)
        }

        val lm = player.landmarks
        val lw = lm[15]
        val rw = lm[16]
        val engageLineY = player.shoulderY - 0.05f
        val disengageLineY = player.shoulderY + 0.03f

        // 选取两只手中举得更高且可见度可靠的一只
        val leftValid = lw.visibility >= 0.48f
        val rightValid = rw.visibility >= 0.48f
        val activeWrist = when {
            leftValid && rightValid -> if (lw.y <= rw.y) lw else rw
            leftValid -> lw
            rightValid -> rw
            else -> null
        }

        if (activeWrist == null) {
            clearEngagement()
            return HomeHandCursorState(visible = false)
        }

        if (!engaged) {
            // 未唤醒状态：手必须明显高举过肩部上方并保持 380ms 才激活，站立/垂手/拿遥控器完全忽略
            if (activeWrist.y < engageLineY) {
                if (raiseSinceMs < 0L) raiseSinceMs = nowMs
                if (nowMs - raiseSinceMs >= engageHoldMs) {
                    engaged = true
                    prevCursorX = -1f
                    prevCursorY = -1f
                    dwellAccumMs = 0L
                    lastHoveredIdx = -1
                } else {
                    return HomeHandCursorState(visible = false)
                }
            } else {
                raiseSinceMs = -1L
                return HomeHandCursorState(visible = false)
            }
        } else {
            // 已唤醒状态：手一放下低于肩线立刻关闭光标，杜绝误触
            if (activeWrist.y > disengageLineY) {
                clearEngagement()
                return HomeHandCursorState(visible = false)
            }
        }

        // 将举起的手掌水平位置自然映射到 4 张底部卡片
        val rawScreenX = if (mirrorX) 1f - activeWrist.x else activeWrist.x
        val cursorX = ((rawScreenX - 0.16f) / 0.68f).coerceIn(0.06f, 0.94f)
        // 举手时猫爪稳定悬浮在底部卡片上方区域（0.74..0.82），清晰指向当前卡片
        val cursorY = 0.77f

        val cardIdx = ((cursorX * cardCount).toInt()).coerceIn(0, cardCount - 1)
        val movedDist = if (prevCursorX >= 0f) hypot(cursorX - prevCursorX, cursorY - prevCursorY) else 0f
        prevCursorX = cursorX
        prevCursorY = cursorY

        if (nowMs < cooldownUntilMs) {
            return HomeHandCursorState(
                visible = true,
                normX = cursorX,
                normY = cursorY,
                hoveredCardIndex = cardIdx,
                dwellProgress = 0f,
                confirmedCardIndex = -1,
                statusHint = "左右移动选卡片"
            )
        }

        var confirmed = -1
        if (cardIdx != lastHoveredIdx) {
            lastHoveredIdx = cardIdx
            dwellAccumMs = 0L
        } else if (movedDist <= maxSteadyMoveDelta) {
            // 仅当手稳稳停在目标卡片上才累积进度；快速划过不累积
            dwellAccumMs += dt
            if (dwellAccumMs >= confirmDwellMs) {
                confirmed = cardIdx
                dwellAccumMs = 0L
                cooldownUntilMs = nowMs + cooldownAfterConfirmMs
            }
        } else {
            // 正在快速移动换卡时温和回退进度，避免路过误触
            dwellAccumMs = (dwellAccumMs - dt * 2).coerceAtLeast(0L)
        }

        val progress = (dwellAccumMs.toFloat() / confirmDwellMs).coerceIn(0f, 1f)
        return HomeHandCursorState(
            visible = true,
            normX = cursorX,
            normY = cursorY,
            hoveredCardIndex = cardIdx,
            dwellProgress = progress,
            confirmedCardIndex = confirmed,
            statusHint = if (progress > 0.15f) "保持不动即将打开…" else "稳停 1.5 秒打开 · 放手取消"
        )
    }

    private fun clearEngagement() {
        engaged = false
        raiseSinceMs = -1L
        lastHoveredIdx = -1
        dwellAccumMs = 0L
        prevCursorX = -1f
        prevCursorY = -1f
    }
}
