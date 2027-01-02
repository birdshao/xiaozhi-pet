package com.family.tuantuantv.vision

import kotlin.math.hypot

data class TrackedPlayer(
    val poseIndex: Int,
    val landmarks: List<NormPoint>,
    val centerX: Float,
    val headX: Float,
    val headY: Float,
    val shoulderY: Float,
    val shoulderWidth: Float,
    val earWidth: Float,
    /** 宝宝身高自适应黄金触达区（归一化 Y 坐标：[reachTopY, reachBottomY]） */
    val reachTopY: Float,
    val reachBottomY: Float
)

/**
 * 客厅多人在场「前景主角锁定 + 宝宝身高自适应」追踪器：
 * - 自动优先锁定前景（离电视更近/肩宽更大/画面中下部且有互动动作）的宝宝；
 * - 忽略后方沙发上静坐不动、像素占比小的老人，避免骨骼乱跳和护眼误触；
 * - 动态输出基于宝宝当前头高/肩高的黄金触达区，让 95cm 的 3 岁小不点伸手就能轻松拍到目标。
 */
class PrimaryPlayerTracker {

    private var lastCenterX: Float? = null
    private var lastHeadY: Float? = null
    private var lastShoulderW: Float? = null
    private var lastWristPos: Pair<Float, Float>? = null

    fun reset() {
        lastCenterX = null
        lastHeadY = null
        lastShoulderW = null
        lastWristPos = null
    }

    fun selectPrimary(poses: List<List<NormPoint>>): TrackedPlayer? {
        if (poses.isEmpty()) return null

        var bestPlayer: TrackedPlayer? = null
        var bestScore = -1f

        for ((idx, lm) in poses.withIndex()) {
            if (lm.size < 21) continue
            val nose = lm[0]
            val ls = lm[11]
            val rs = lm[12]
            val le = lm[7]
            val re = lm[8]

            val shoulderVisible = ls.visibility >= 0.28f && rs.visibility >= 0.28f
            val shoulderWidth = if (shoulderVisible) hypot(ls.x - rs.x, ls.y - rs.y) else 0f
            val earWidth = if (le.visibility >= 0.30f && re.visibility >= 0.30f) {
                hypot(le.x - re.x, le.y - re.y)
            } else 0f

            val centerX = if (shoulderVisible) (ls.x + rs.x) * 0.5f else nose.x
            val shoulderY = if (shoulderVisible) (ls.y + rs.y) * 0.5f else (nose.y + 0.14f).coerceAtMost(0.9f)
            val headX = nose.x
            val headY = nose.y

            // 1. 前景权重：适度奖励近处清晰目标，但封顶肩宽避免路过的大人抢走宝宝焦点
            val sizeScore = (shoulderWidth.coerceAtMost(0.24f) * 2.1f + earWidth.coerceAtMost(0.14f) * 2.6f).coerceAtMost(0.95f)
            // 2. 画面中心偏好（站在客厅电视正前方互动区）
            val centerScore = (1f - kotlin.math.abs(centerX - 0.5f) * 1.4f).coerceAtLeast(0f) * 0.55f
            // 3. 连续性粘性（位置 + 头高 + 肩宽三重记忆，防大人路过抢镜）
            val continuityScore = if (lastCenterX != null && lastHeadY != null && lastShoulderW != null) {
                val dxScore = (1f - kotlin.math.abs(centerX - lastCenterX!!) * 2.4f).coerceAtLeast(0f)
                val dyScore = (1f - kotlin.math.abs(headY - lastHeadY!!) * 3.0f).coerceAtLeast(0f)
                val swScore = (1f - kotlin.math.abs(shoulderWidth - lastShoulderW!!) * 5.0f).coerceAtLeast(0f)
                (dxScore * 0.45f + dyScore * 0.30f + swScore * 0.25f) * 0.65f
            } else 0f
            // 4. 活跃动作加分（举手/挥手的宝宝优先级远高于静坐或路过的旁人）
            val lw = lm[15]
            val rw = lm[16]
            val raisedHandBonus = if ((lw.visibility > 0.28f && lw.y < shoulderY - 0.02f) || (rw.visibility > 0.28f && rw.y < shoulderY - 0.02f)) {
                0.85f
            } else 0f

            val totalScore = sizeScore + centerScore + continuityScore + raisedHandBonus
            if (totalScore > bestScore) {
                bestScore = totalScore
                // 基于宝宝实时头/肩位置动态计算黄金触达区（伸手微微一抬就够到！）
                val headToShoulder = (shoulderY - headY).coerceIn(0.06f, 0.22f)
                val reachTop = (headY - headToShoulder * 1.15f).coerceIn(0.12f, 0.48f)
                val reachBottom = (shoulderY + headToShoulder * 0.85f).coerceIn(reachTop + 0.18f, 0.78f)
                bestPlayer = TrackedPlayer(
                    poseIndex = idx,
                    landmarks = lm,
                    centerX = centerX,
                    headX = headX,
                    headY = headY,
                    shoulderY = shoulderY,
                    shoulderWidth = shoulderWidth,
                    earWidth = earWidth,
                    reachTopY = reachTop,
                    reachBottomY = reachBottom
                )
            }
        }

        bestPlayer?.let { p ->
            lastCenterX = p.centerX
            lastHeadY = p.headY
            lastShoulderW = p.shoulderWidth
            val rw = p.landmarks[16]
            lastWristPos = rw.x to rw.y
        }
        return bestPlayer
    }
}
