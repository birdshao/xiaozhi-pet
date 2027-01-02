package com.family.tuantuantv.ui

import android.view.View
import kotlin.math.hypot

data class MagneticTarget(
    val view: View,
    val label: String
)

data class MagneticHit(
    val target: MagneticTarget,
    val pullNormX: Float,
    val pullNormY: Float
)

data class MagneticRect(
    val id: String,
    val left: Float,
    val top: Float,
    val right: Float,
    val bottom: Float
)

data class MagneticRectHit(
    val id: String,
    val pullNormX: Float,
    val pullNormY: Float,
    val edgeDistPx: Float
)

/**
 * V10.0 全场景 32dp 磁吸目标命中器（含 22% 柔和视觉磁力牵引 + 纯逻辑可单测内核）：
 * - 猫爪落在控件内部时 0 距离精准命中；
 * - 猫爪停在卡片边缘外 32dp 容错圈内时自动磁吸，并给予 22% 柔和向心牵引，大幅提升老人和 3 岁宝宝瞄准手感！
 */
object MagneticTargetFinder {

    /** 纯几何磁吸内核（无 Android View 依赖，100% 单元测试覆盖） */
    fun findNearestRect(
        rects: List<MagneticRect>,
        overlayWidth: Int,
        overlayHeight: Int,
        normX: Float,
        normY: Float,
        magnetPadPx: Float,
        pullStrength: Float = 0.22f
    ): MagneticRectHit? {
        if (overlayWidth <= 0 || overlayHeight <= 0 || rects.isEmpty()) return null
        val px = normX * overlayWidth
        val py = normY * overlayHeight

        var best: MagneticRect? = null
        var bestDist = Float.MAX_VALUE

        for (r in rects) {
            if (r.right <= r.left || r.bottom <= r.top) continue
            if (px in r.left..r.right && py in r.top..r.bottom) {
                best = r
                bestDist = 0f
                break
            }
            val dx = when {
                px < r.left -> r.left - px
                px > r.right -> px - r.right
                else -> 0f
            }
            val dy = when {
                py < r.top -> r.top - py
                py > r.bottom -> py - r.bottom
                else -> 0f
            }
            val edgeDist = hypot(dx, dy)
            if (edgeDist <= magnetPadPx && edgeDist < bestDist) {
                bestDist = edgeDist
                best = r
            }
        }
        val winner = best ?: return null
        val cx = (winner.left + winner.right) * 0.5f / overlayWidth
        val cy = (winner.top + winner.bottom) * 0.5f / overlayHeight
        val pull = pullStrength.coerceIn(0f, 0.5f)
        return MagneticRectHit(
            id = winner.id,
            pullNormX = (normX + (cx - normX) * pull).coerceIn(0.03f, 0.97f),
            pullNormY = (normY + (cy - normY) * pull).coerceIn(0.05f, 0.95f),
            edgeDistPx = bestDist
        )
    }

    fun findNearestWithPull(
        targets: List<MagneticTarget>,
        overlayWidth: Int,
        overlayHeight: Int,
        normX: Float,
        normY: Float,
        magnetPadPx: Float,
        pullStrength: Float = 0.22f,
        overlayView: View? = null
    ): MagneticHit? {
        if (overlayWidth <= 0 || overlayHeight <= 0 || targets.isEmpty()) return null
        val overlayLoc = IntArray(2)
        overlayView?.getLocationInWindow(overlayLoc)
        val density = overlayView?.resources?.displayMetrics?.density ?: 1f
        val smallPillMaxPad = 20f * density
        val px = normX * overlayWidth
        val py = normY * overlayHeight
        val loc = IntArray(2)
        var best: MagneticTarget? = null
        var bestDist = Float.MAX_VALUE
        var bestL = 0f
        var bestT = 0f
        var bestR = 0f
        var bestB = 0f
        for (t in targets) {
            if (t.view.visibility != View.VISIBLE || t.view.width <= 0 || t.view.height <= 0) continue
            t.view.getLocationInWindow(loc)
            val l = (loc[0] - overlayLoc[0]).toFloat()
            val top = (loc[1] - overlayLoc[1]).toFloat()
            val r = l + t.view.width
            val b = top + t.view.height
            if (px in l..r && py in top..b) {
                best = t; bestDist = 0f; bestL = l; bestT = top; bestR = r; bestB = b
                break
            }
            val dx = when {
                px < l -> l - px
                px > r -> px - r
                else -> 0f
            }
            val dy = when {
                py < top -> top - py
                py > b -> py - b
                else -> 0f
            }
            val edgeDist = hypot(dx, dy)
            val isSmallPill = minOf(t.view.width, t.view.height) < 88f * density
            val effPad = if (isSmallPill) minOf(magnetPadPx, smallPillMaxPad) else magnetPadPx
            if (edgeDist <= effPad && edgeDist < bestDist) {
                bestDist = edgeDist; best = t; bestL = l; bestT = top; bestR = r; bestB = b
            }
        }
        val winner = best ?: return null
        val cx = (bestL + bestR) * 0.5f / overlayWidth
        val cy = (bestT + bestB) * 0.5f / overlayHeight
        val pull = pullStrength.coerceIn(0f, 0.5f)
        return MagneticHit(
            target = winner,
            pullNormX = (normX + (cx - normX) * pull).coerceIn(0.03f, 0.97f),
            pullNormY = (normY + (cy - normY) * pull).coerceIn(0.05f, 0.95f)
        )
    }

    fun findNearest(
        targets: List<MagneticTarget>,
        overlayWidth: Int,
        overlayHeight: Int,
        normX: Float,
        normY: Float,
        magnetPadPx: Float
    ): MagneticTarget? = findNearestWithPull(targets, overlayWidth, overlayHeight, normX, normY, magnetPadPx)?.target
}
