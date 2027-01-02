package com.family.tuantuantv.vision

import kotlin.math.abs
import kotlin.math.hypot

enum class MimicPose(
    val id: String,
    val title: String,
    val subtitle: String,
    val cardAsset: String,
    val accentHex: String
) {
    GIRAFFE_REACH(
        id = "giraffe",
        title = "长颈鹿摘叶子",
        subtitle = "两只小手高高举过头顶！",
        cardAsset = "cards/giraffe.png",
        accentHex = "#EFA94A"
    ),
    AIRPLANE_T(
        id = "airplane",
        title = "小飞机展翅飞",
        subtitle = "双臂向左右平平展开！",
        cardAsset = "cards/helicopter.png",
        accentHex = "#6AA4CF"
    ),
    ONE_HAND_STAR(
        id = "onehand",
        title = "摘星星举高高",
        subtitle = "高高举起一只小手挥一挥！",
        cardAsset = "cards/rocket.png",
        accentHex = "#9A8EC4"
    ),
    PENGUIN_TILT(
        id = "penguin",
        title = "小企鹅摇摇摆",
        subtitle = "歪歪小脑袋，左右摇摆！",
        cardAsset = "cards/penguin.png",
        accentHex = "#5C9E78"
    ),
    ELEPHANT_HEAD(
        id = "elephant",
        title = "大象拍拍头",
        subtitle = "两只小手轻轻抱住小脑袋！",
        cardAsset = "cards/elephant.png",
        accentHex = "#E37D6F"
    ),
    SUPER_CHEER_V(
        id = "cheer",
        title = "超人大风车",
        subtitle = "张开双臂举成大大的胜利 V！",
        cardAsset = "cards/lion.png",
        accentHex = "#E89B63"
    )
}

/**
 * V5.0 全身高尺度无关「动物模仿秀」姿态评判引擎（纯 Kotlin，100% 单元测试覆盖）：
 * - 所有几何阈值均以当前互动者自身肩宽（shW）与头肩距做归一化，95cm 3 岁圆圆与 185cm 爸爸同等友好精准；
 * - 返回 0f..1f 柔和匹配度（>= 0.72f 视为达标），配合宽容漏桶保持计时，绝不挫败小宝宝！
 */
object PoseMimicEvaluator {

    /**
     * V34.0 各向同性 16:9 物理比例校正：x 轴先乘以 aspectRatio（默认 16/9），
     * 消除横纵轴 44% 畸变导致的歪头 4° 误过关与大象抱胸误通过！
     */
    fun evaluate(pose: MimicPose, lm: List<NormPoint>, aspectRatio: Float = 16f / 9f): Float {
        if (lm.size < 21) return 0f
        val ar = aspectRatio.coerceIn(0.5f, 3.0f)
        fun isoDist(a: NormPoint, b: NormPoint): Float = hypot((a.x - b.x) * ar, a.y - b.y)
        fun isoDx(a: NormPoint, b: NormPoint): Float = abs(a.x - b.x) * ar

        val nose = lm[0]
        val ls = lm[11]
        val rs = lm[12]
        val le = lm[13]
        val re = lm[14]
        val lw = lm[15]
        val rw = lm[16]

        if (ls.visibility < 0.30f || rs.visibility < 0.30f) return 0f
        val shW = isoDist(ls, rs).coerceIn(0.06f, 0.75f)
        val shY = (ls.y + rs.y) * 0.5f
        val torsoX = (ls.x + rs.x) * 0.5f
        val noseOk = nose.visibility >= 0.30f
        val headY = if (noseOk) nose.y else (shY - shW * 0.65f)
        val lwOk = lw.visibility >= 0.30f
        val rwOk = rw.visibility >= 0.30f
        val leOk = le.visibility >= 0.30f
        val reOk = re.visibility >= 0.30f

        return when (pose) {
            MimicPose.GIRAFFE_REACH -> {
                val targetY = headY + shW * 0.25f
                val lHigh = (lwOk && lw.y <= targetY) || (!lwOk && leOk && le.y <= headY + shW * 0.32f)
                val rHigh = (rwOk && rw.y <= targetY) || (!rwOk && reOk && re.y <= headY + shW * 0.32f)
                when {
                    lHigh && rHigh -> 1.0f
                    lHigh || rHigh -> 0.45f
                    else -> 0f
                }
            }

            MimicPose.AIRPLANE_T -> {
                val lPt = if (lwOk) lw else if (leOk) le else return 0f
                val rPt = if (rwOk) rw else if (reOk) re else return 0f
                val span = isoDx(lPt, rPt)
                val lLevel = abs(lPt.y - shY) <= shW * 0.45f
                val rLevel = abs(rPt.y - shY) <= shW * 0.45f
                val wideEnough = span >= shW * 1.55f
                when {
                    wideEnough && lLevel && rLevel -> 1.0f
                    span >= shW * 1.35f && lLevel && rLevel -> 0.55f
                    else -> 0f
                }
            }

            MimicPose.ONE_HAND_STAR -> {
                val lPt = if (lwOk) lw else if (leOk) le else null
                val rPt = if (rwOk) rw else if (reOk) re else null
                if (lPt == null && rPt == null) return 0f
                val lUp = lPt != null && lPt.y <= headY + shW * 0.14f
                val rUp = rPt != null && rPt.y <= headY + shW * 0.14f
                val lLow = lPt == null || lPt.y >= shY - shW * 0.12f
                val rLow = rPt == null || rPt.y >= shY - shW * 0.12f
                when {
                    (lUp && rLow) || (rUp && lLow) -> 1.0f
                    lUp || rUp -> 0.78f
                    else -> 0f
                }
            }

            MimicPose.PENGUIN_TILT -> {
                // V34.0 各向同性角度：tan(13°) ≈ 0.231，歪头 5°(0.087) 不再误通过！
                val shoulderTilt = abs(ls.y - rs.y) / shW
                val headOffset = if (noseOk) abs(nose.x - torsoX) * ar / shW else 0f
                val shScore = ((shoulderTilt / 0.231f) * 0.72f).coerceIn(0f, 1f)
                val hdScore = ((headOffset / 0.28f) * 0.72f).coerceIn(0f, 1f)
                maxOf(shScore, hdScore)
            }

            MimicPose.ELEPHANT_HEAD -> {
                // V34.0 严格校验头部高度（双手必须在肩膀以上靠近头部），抱胸不再误通过！
                if (!noseOk || !lwOk || !rwOk) return 0f
                val dl = isoDist(lw, nose)
                val dr = isoDist(rw, nose)
                val maxR = shW * 0.85f
                val lAboveChest = lw.y <= shY - shW * 0.12f
                val rAboveChest = rw.y <= shY - shW * 0.12f
                when {
                    lAboveChest && rAboveChest && dl <= maxR && dr <= maxR -> 1.0f
                    (lAboveChest && dl <= maxR * 1.15f) || (rAboveChest && dr <= maxR * 1.15f) -> 0.45f
                    else -> 0f
                }
            }

            MimicPose.SUPER_CHEER_V -> {
                if (!lwOk || !rwOk) return 0f
                // V34.0 必须明显举过肩膀（shW * 0.35），而不是刚高出 1.7cm！
                val bothUp = lw.y <= shY - shW * 0.35f && rw.y <= shY - shW * 0.35f
                val wideV = isoDx(lw, rw) >= shW * 1.30f
                when {
                    bothUp && wideV -> 1.0f
                    bothUp -> 0.55f
                    else -> 0f
                }
            }
        }
    }
}
