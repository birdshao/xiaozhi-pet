package com.family.tuantuantv.sim

import com.family.tuantuantv.vision.NormPoint
import kotlin.random.Random

/**
 * 客厅 3D/2D 合成人物与摄像头噪声模型（固定 seed 可复现），用于零真机交互模拟自查：
 * - 模拟 95cm 3 岁小朋友（小肩宽 0.13、低头高 0.58、短臂、18% 关键点掉帧、7 FPS 采样、高速挥手）；
 * - 模拟 175cm 成年家长（大肩宽 0.27、高头高 0.28、沙发静坐/挥手干扰/横穿遮挡）；
 * - 模拟 MediaPipe 偶发置信度抖动与单帧野点。
 */
object SyntheticSceneActors {

    data class HandPoseSpec(
        val leftX: Float,
        val leftY: Float,
        val rightX: Float,
        val rightY: Float,
        val handVis: Float = 0.78f,
        val indexReachX: Float = 0.0f,
        val indexReachY: Float = -0.045f
    )

    fun buildPose(
        cx: Float,
        headY: Float,
        shoulderW: Float,
        hands: HandPoseSpec,
        baseVis: Float = 0.85f,
        bodyVisJitter: Float = 0f,
        rng: Random? = null,
        wristDropProb: Float = 0f,
        posNoiseStd: Float = 0f
    ): List<NormPoint> {
        fun noisy(v: Float): Float =
            if (rng != null && posNoiseStd > 0f) (v + (rng.nextFloat() * 2f - 1f) * posNoiseStd).coerceIn(0f, 1f) else v

        fun vis(base: Float): Float {
            if (rng == null || bodyVisJitter <= 0f) return base
            return (base + (rng.nextFloat() * 2f - 1f) * bodyVisJitter).coerceIn(0.05f, 1f)
        }

        val shY = headY + shoulderW * 0.90f
        val list = MutableList(33) { NormPoint(noisy(cx), noisy(shY + 0.14f), vis(baseVis)) }

        list[0] = NormPoint(noisy(cx), noisy(headY), vis(baseVis))
        list[7] = NormPoint(noisy(cx - shoulderW * 0.24f), noisy(headY), vis(baseVis))
        list[8] = NormPoint(noisy(cx + shoulderW * 0.24f), noisy(headY), vis(baseVis))
        list[11] = NormPoint(noisy(cx - shoulderW * 0.5f), noisy(shY), vis(baseVis))
        list[12] = NormPoint(noisy(cx + shoulderW * 0.5f), noisy(shY), vis(baseVis))

        // 手肘位于肩与手腕之间略外偏
        val lElbowX = cx - shoulderW * 0.58f + (hands.leftX - (cx - shoulderW * 0.5f)) * 0.45f
        val lElbowY = shY + (hands.leftY - shY) * 0.52f + 0.03f
        val rElbowX = cx + shoulderW * 0.58f + (hands.rightX - (cx + shoulderW * 0.5f)) * 0.45f
        val rElbowY = shY + (hands.rightY - shY) * 0.52f + 0.03f

        val lwDrop = rng != null && rng.nextFloat() < wristDropProb
        val rwDrop = rng != null && rng.nextFloat() < wristDropProb
        val lwVis = if (lwDrop) 0.12f else vis(hands.handVis)
        val rwVis = if (rwDrop) 0.12f else vis(hands.handVis)
        val idxVisL = if (lwDrop) 0.10f else vis((hands.handVis - 0.08f).coerceAtLeast(0.24f))
        val idxVisR = if (rwDrop) 0.10f else vis((hands.handVis - 0.08f).coerceAtLeast(0.24f))

        list[13] = NormPoint(noisy(lElbowX), noisy(lElbowY), vis(baseVis * 0.9f))
        list[14] = NormPoint(noisy(rElbowX), noisy(rElbowY), vis(baseVis * 0.9f))
        list[15] = NormPoint(noisy(hands.leftX), noisy(hands.leftY), lwVis)
        list[16] = NormPoint(noisy(hands.rightX), noisy(hands.rightY), rwVis)
        list[17] = NormPoint(noisy(hands.leftX - 0.01f), noisy(hands.leftY + hands.indexReachY * 0.7f), idxVisL)
        list[18] = NormPoint(noisy(hands.rightX + 0.01f), noisy(hands.rightY + hands.indexReachY * 0.7f), idxVisR)
        list[19] = NormPoint(noisy(hands.leftX - hands.indexReachX), noisy(hands.leftY + hands.indexReachY), idxVisL)
        list[20] = NormPoint(noisy(hands.rightX + hands.indexReachX), noisy(hands.rightY + hands.indexReachY), idxVisR)
        return list
    }

    /** 95cm 3 岁小朋友（圆圆）标准比例 */
    fun childPose(
        cx: Float = 0.50f,
        headY: Float = 0.58f,
        shoulderW: Float = 0.13f,
        lx: Float = cx - 0.09f,
        ly: Float = 0.74f,
        rx: Float = cx + 0.09f,
        ry: Float = 0.74f,
        baseVis: Float = 0.48f,
        handVis: Float = 0.42f,
        rng: Random? = null,
        wristDropProb: Float = 0f,
        posNoiseStd: Float = 0f
    ): List<NormPoint> = buildPose(
        cx = cx,
        headY = headY,
        shoulderW = shoulderW,
        hands = HandPoseSpec(lx, ly, rx, ry, handVis = handVis, indexReachX = 0.012f, indexReachY = -0.042f),
        baseVis = baseVis,
        bodyVisJitter = if (rng != null) 0.10f else 0f,
        rng = rng,
        wristDropProb = wristDropProb,
        posNoiseStd = posNoiseStd
    )

    /** 175cm 成年家长标准比例 */
    fun adultPose(
        cx: Float = 0.78f,
        headY: Float = 0.28f,
        shoulderW: Float = 0.27f,
        lx: Float = cx - 0.15f,
        ly: Float = 0.64f,
        rx: Float = cx + 0.15f,
        ry: Float = 0.64f,
        baseVis: Float = 0.88f,
        handVis: Float = 0.84f
    ): List<NormPoint> = buildPose(
        cx = cx,
        headY = headY,
        shoulderW = shoulderW,
        hands = HandPoseSpec(lx, ly, rx, ry, handVis = handVis, indexReachX = 0.018f, indexReachY = -0.06f),
        baseVis = baseVis
    )
}
