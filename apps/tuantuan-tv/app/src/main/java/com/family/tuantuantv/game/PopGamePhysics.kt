package com.family.tuantuantv.game

import com.family.tuantuantv.vision.NormPoint
import com.family.tuantuantv.vision.TrackedPerson
import kotlin.math.hypot

/**
 * 泡泡拍拍乐手部交互点（纯 Kotlin，零 Android 依赖，供 PopGameView 与 JVM 模拟自查共用同一份数学内核）
 */
data class HandTouchPoint(
    val slotKey: String,
    val x: Float,
    val y: Float,
    val isPalmHalo: Boolean,
    val colorSlot: Int
)

/**
 * 泡泡状态（纯 Kotlin，供模拟自查测试生成/位置/膨胀时序）
 */
data class BubbleState(
    val id: String,
    var normX: Float,
    var normY: Float,
    val phase: Float,
    var spawnScale: Float = 0.15f,
    var spawnAgeSec: Float = 0f
)

/**
 * V32.0 魔法百科拍拍乐物理与碰撞内核：
 * 1. 外推掌心点：不再把光环死缩在手腕上，而是用食指或肘→腕矢量外推到真实掌心（3 岁宝宝伸手就能直接拍中）；
 * 2. 扫描线段碰撞（Swept-Segment / Capsule Collision）：彻底解决 6~8 FPS 低帧率摄像头下快速挥手一帧穿泡（tunneling）漏判；
 * 3. 儿童友好可见度与身高自适应 Y 区间：保证 95cm 宝宝不踮脚也能轻松够到所有泡泡；
 * 4. 仅采集 isActive 活跃玩家点位，100% 隔离沙发旁观大人。
 */
object PopGamePhysics {

    /** V34.0 新泡泡浮现保护期：0.40s（防止刚出生就秒破，同时保持连拍跟手） */
    const val POPPABLE_AGE_SEC = 0.40f

    /** 降低有效关键点可见度门槛，适配 3 岁宝宝快速挥手时的低置信度 */
    const val HAND_MIN_VISIBILITY = 0.24f
    const val INDEX_MIN_VISIBILITY = 0.22f

    /** V34.0 收紧碰撞容差倍率，防止 236dp 巨型判定圈隔空误爆 */
    const val DEFAULT_HIT_RADIUS_MUL = 1.20f

    /** 泡泡近手预反馈提示距离倍率 */
    const val NEAR_HAND_HINT_MUL = 2.15f

    /**
     * 计算点 (px, py) 到线段 AB 的精确欧氏距离（用于 Swept-Segment 反穿模碰撞）
     */
    fun distancePointToSegment(
        px: Float,
        py: Float,
        ax: Float,
        ay: Float,
        bx: Float,
        by: Float
    ): Float {
        val abx = bx - ax
        val aby = by - ay
        val lenSq = abx * abx + aby * aby
        if (lenSq <= 1e-6f) return hypot(px - ax, py - ay)
        val t = (((px - ax) * abx + (py - ay) * aby) / lenSq).coerceIn(0f, 1f)
        val projX = ax + abx * t
        val projY = ay + aby * t
        return hypot(px - projX, py - projY)
    }

    /**
     * 根据活跃玩家骨架提取外推掌心与辅助碰撞点（屏幕坐标系由 mapper 转换）
     */
    fun extractHandTouchPoints(
        trackedPersons: List<TrackedPerson>,
        toScreenX: (Float) -> Float,
        toScreenY: (Float) -> Float
    ): List<HandTouchPoint> {
        val out = ArrayList<HandTouchPoint>(trackedPersons.size * 8)
        for (person in trackedPersons) {
            if (!person.isActive) continue
            val lm = person.landmarks
            if (lm.size < 21) continue
            val slot = person.colorSlot
            val id = person.trackId

            // 左手外推掌心 (elbow=13, wrist=15, index=19)
            computePalmPoint(lm[13], lm[15], lm[19])?.let { (px, py) ->
                out.add(HandTouchPoint("${id}_L_PALM", toScreenX(px), toScreenY(py), isPalmHalo = true, colorSlot = slot))
            }
            // 右手外推掌心 (elbow=14, wrist=16, index=20)
            computePalmPoint(lm[14], lm[16], lm[20])?.let { (px, py) ->
                out.add(HandTouchPoint("${id}_R_PALM", toScreenX(px), toScreenY(py), isPalmHalo = true, colorSlot = slot))
            }

            // V34.0 辅助触碰点仅保留双手（15..20），移除鼻尖(0)避免宝宝靠前/低头误爆泡泡
            val auxIndices = intArrayOf(15, 16, 17, 18, 19, 20)
            for (idx in auxIndices) {
                val p = lm[idx]
                if (p.visibility < HAND_MIN_VISIBILITY) continue
                out.add(HandTouchPoint("${id}_$idx", toScreenX(p.x), toScreenY(p.y), isPalmHalo = false, colorSlot = slot))
            }
        }
        return out
    }

    /**
     * 计算归一化掌心坐标：
     * - 优先：食指可见 >= 0.22 且手腕可见 >= 0.24 -> wrist * 0.35 + index * 0.65
     * - 次优：手肘与手腕均可见 >= 0.24 -> wrist + (wrist - elbow) * 0.36（外推至真实手掌中心）
     * - 兜底：手腕本身（或高置信度食指）
     */
    fun computePalmPoint(elbow: NormPoint, wrist: NormPoint, index: NormPoint): Pair<Float, Float>? {
        val wOk = wrist.visibility >= HAND_MIN_VISIBILITY
        val iOk = index.visibility >= INDEX_MIN_VISIBILITY
        val eOk = elbow.visibility >= HAND_MIN_VISIBILITY
        return when {
            wOk && iOk -> (wrist.x * 0.35f + index.x * 0.65f) to (wrist.y * 0.35f + index.y * 0.65f)
            wOk && eOk -> {
                val dx = wrist.x - elbow.x
                val dy = wrist.y - elbow.y
                val len = hypot(dx, dy)
                // 限制异常外推，防止野点甩出屏幕
                val scale = if (len > 0.35f) (0.35f / len) * 0.36f else 0.36f
                (wrist.x + dx * scale).coerceIn(0f, 1f) to (wrist.y + dy * scale).coerceIn(0f, 1f)
            }
            wOk -> wrist.x to wrist.y
            iOk -> index.x to index.y
            else -> null
        }
    }

    /**
     * 根据活跃玩家的真实头肩位置动态计算泡泡安全生成 Y 区间（95cm 小朋友伸手自然够到）
     */
    fun computeChildBubbleYRange(activePersons: List<TrackedPerson>): Pair<Float, Float> {
        val primary = activePersons.firstOrNull { it.isPrimary } ?: activePersons.firstOrNull { it.isActive }
            ?: return 0.28f to 0.76f
        val headToShoulder = (primary.shoulderY - primary.headY).coerceIn(0.06f, 0.22f)
        val topY = (primary.headY - headToShoulder * 1.15f).coerceIn(0.20f, 0.46f)
        val bottomY = (primary.shoulderY + headToShoulder * 0.85f).coerceIn(topY + 0.18f, 0.80f)
        return topY to bottomY
    }

    /**
     * 规范化帧间隔（避免 60Hz/90Hz/120Hz 或掉帧导致泡泡动画与保护期时间失真）
     */
    fun clampDtSec(nowMs: Long, prevMs: Long): Float {
        if (prevMs <= 0L) return 0.016f
        return ((nowMs - prevMs) / 1000f).coerceIn(0.005f, 0.08f)
    }

    /**
     * 扫描线段碰撞追踪器：记录上一帧各手部触碰点位置与时间戳，做连续线段扫掠判定
     */
    class SweptCollisionTracker {
        private data class TimedPoint(val x: Float, val y: Float, val timeMs: Long)

        private val prevPoints = HashMap<String, TimedPoint>()

        fun reset() {
            prevPoints.clear()
        }

        fun checkBubbleHit(
            cx: Float,
            cy: Float,
            bubbleRadiusPx: Float,
            currentPoints: List<HandTouchPoint>,
            nowMs: Long,
            hitRadiusMul: Float = DEFAULT_HIT_RADIUS_MUL,
            maxSegmentAgeMs: Long = 380L
        ): Boolean {
            if (currentPoints.isEmpty() || bubbleRadiusPx <= 0f) return false
            val hitRadius = bubbleRadiusPx * hitRadiusMul
            // 最大允许单帧扫掠位移，过滤偶发跨屏瞬移野点误爆泡泡
            val maxJumpPx = bubbleRadiusPx * 8f

            for (pt in currentPoints) {
                if (hypot(pt.x - cx, pt.y - cy) <= hitRadius) {
                    return true
                }
                val prev = prevPoints[pt.slotKey] ?: continue
                val ageMs = nowMs - prev.timeMs
                if (ageMs in 0L..maxSegmentAgeMs) {
                    val segLen = hypot(pt.x - prev.x, pt.y - prev.y)
                    if (segLen in 0.5f..maxJumpPx) {
                        if (distancePointToSegment(cx, cy, prev.x, prev.y, pt.x, pt.y) <= hitRadius) {
                            return true
                        }
                    }
                }
            }
            return false
        }

        fun nearestHandDistance(
            cx: Float,
            cy: Float,
            currentPoints: List<HandTouchPoint>
        ): Float {
            if (currentPoints.isEmpty()) return Float.MAX_VALUE
            var best = Float.MAX_VALUE
            for (pt in currentPoints) {
                val d = hypot(pt.x - cx, pt.y - cy)
                if (d < best) best = d
            }
            return best
        }

        fun commitFrame(currentPoints: List<HandTouchPoint>, nowMs: Long, maxSegmentAgeMs: Long = 380L) {
            for (pt in currentPoints) {
                prevPoints[pt.slotKey] = TimedPoint(pt.x, pt.y, nowMs)
            }
            val it = prevPoints.entries.iterator()
            while (it.hasNext()) {
                val entry = it.next()
                if (nowMs - entry.value.timeMs > maxSegmentAgeMs) {
                    it.remove()
                }
            }
        }
    }
}
