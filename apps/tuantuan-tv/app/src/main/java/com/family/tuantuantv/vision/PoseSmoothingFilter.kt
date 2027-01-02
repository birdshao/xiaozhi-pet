package com.family.tuantuantv.vision

import kotlin.math.hypot

data class NormPoint(
    val x: Float,
    val y: Float,
    val visibility: Float = 1f
)

/**
 * V32.0 速度自适应平滑滤波器（One-Euro 思想）：
 * - 静止/微抖时强滤波（minAlpha=0.30f）稳如磐石；
 * - 快速挥手拍泡泡时自适应抬高响应（fastAlpha=0.84f），告别滞后拖尾与挥手钳制；
 * - 单帧异常跳变野点仍保留抑制（alpha * 0.45f），防止骨骼瞬移。
 */
class PoseSmoothingFilter(
    private val alpha: Float = 0.42f,
    private val maxJumpDelta: Float = 0.28f,
    private val minAlpha: Float = 0.30f,
    private val fastAlpha: Float = 0.84f,
    private val handIndices: Set<Int> = setOf(15, 16, 17, 18, 19, 20),
    private val maxHoldLostFrames: Int = 6
) {
    private var smoothed: Array<NormPoint?>? = null
    private var lostFrames: IntArray? = null

    fun reset() {
        smoothed = null
        lostFrames = null
    }

    fun filter(raw: List<NormPoint>): List<NormPoint> {
        if (raw.isEmpty()) return emptyList()
        val prev = smoothed
        if (prev == null || prev.size != raw.size) {
            smoothed = Array(raw.size) { raw[it] }
            lostFrames = IntArray(raw.size)
            return raw
        }
        val lost = lostFrames?.takeIf { it.size == raw.size } ?: IntArray(raw.size).also { lostFrames = it }

        val isFullPose = raw.size >= 21
        val out = ArrayList<NormPoint>(raw.size)
        for (i in raw.indices) {
            val cur = raw[i]
            val p = prev[i]
            if (p == null) {
                prev[i] = cur
                lost[i] = 0
                out.add(cur)
                continue
            }
            if (cur.visibility < 0.20f) {
                if (lost[i] < maxHoldLostFrames) {
                    // V34.0 短时遮挡/低置信帧保留上一帧稳定坐标，防止幻觉跳点污染平滑器
                    lost[i]++
                    out.add(NormPoint(p.x, p.y, cur.visibility))
                } else {
                    lost[i] = 0
                    prev[i] = cur
                    out.add(cur)
                }
                continue
            }
            lost[i] = 0
            val dx = cur.x - p.x
            val dy = cur.y - p.y
            val delta = hypot(dx, dy)
            // 完整骨架的手部关键点允许更大高速挥手步长，避免拍泡泡挥手被误钳制
            val jumpLimit = if (isFullPose && i in handIndices) maxOf(maxJumpDelta, 0.46f) else maxJumpDelta
            val effAlpha = if (delta > jumpLimit) {
                alpha * 0.45f
            } else {
                val speedT = ((delta - 0.015f) / (0.14f - 0.015f)).coerceIn(0f, 1f)
                minAlpha + (fastAlpha - minAlpha) * speedT
            }
            val nx = p.x + effAlpha * dx
            val ny = p.y + effAlpha * dy
            val np = NormPoint(nx, ny, cur.visibility)
            prev[i] = np
            out.add(np)
        }
        return out
    }
}
