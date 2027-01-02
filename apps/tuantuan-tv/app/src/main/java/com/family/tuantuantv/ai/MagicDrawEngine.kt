package com.family.tuantuantv.ai

data class DrawingStats(
    val strokePoints: Int,
    val colorCounts: Map<String, Int>,
    val stickerCounts: Map<String, Int>,
    val spanXRatio: Float, // 0..1 画作横向舒展度
    val spanYRatio: Float  // 0..1 画作纵向舒展度
)

data class DrawingPraiseResult(
    val title: String,
    val comment: String,
    val dominantColorLabel: String
)

/**
 * V9.0 端侧 AI 涂鸦色彩与构图创意夸奖引擎（100% 离线纯逻辑可单测）：
 * 针对 3 岁宝宝的抽象涂鸦，绝不评判“像不像”，而是真实捕捉色彩搭配、画面舒展度与贴纸元素，
 * 生成充满想象力、每次都不一样的温暖艺术点评！
 */
object MagicDrawEngine {

    private val COLOR_NAMES = mapOf(
        "rainbow" to "彩虹星光",
        "coral" to "草莓红",
        "yellow" to "太阳金",
        "blue" to "天空蓝",
        "green" to "森林绿",
        "purple" to "梦幻紫"
    )

    private val STICKER_NAMES = mapOf(
        "star" to "小星星",
        "heart" to "小爱心",
        "flower" to "小花朵",
        "sun" to "暖太阳",
        "cat" to "团团小猫"
    )

    fun analyzeAndPraise(stats: DrawingStats, childName: String): DrawingPraiseResult {
        val sortedColors = stats.colorCounts.entries
            .filter { it.value > 0 }
            .sortedByDescending { it.value }
        val topKey = sortedColors.firstOrNull()?.key ?: "rainbow"
        val topLabel = COLOR_NAMES[topKey] ?: "彩虹星光"
        val colorVariety = sortedColors.size

        val topStickerKey = stats.stickerCounts.entries
            .filter { it.value > 0 }
            .maxByOrNull { it.value }?.key
        val stickerLabel = topStickerKey?.let { STICKER_NAMES[it] }

        val boldStroke = (stats.spanXRatio >= 0.45f || stats.spanYRatio >= 0.45f || stats.strokePoints >= 80)

        val title = when {
            topKey == "rainbow" || colorVariety >= 4 -> "${childName}的魔法彩虹乐园"
            stickerLabel != null -> "${childName}的${topLabel}${stickerLabel}画"
            topKey == "blue" -> "${childName}的蓝色大海梦"
            topKey == "green" -> "${childName}的秘密小森林"
            topKey == "yellow" -> "${childName}的暖暖太阳花"
            topKey == "coral" -> "${childName}的甜美草莓园"
            else -> "${childName}的梦幻星空画"
        }

        val compositionPhrase = when {
            stats.strokePoints < 12 && stickerLabel != null -> "贴纸排得整整齐齐像在开派对"
            boldStroke -> "大笔一挥舒展开来，整个画面都充满活力"
            else -> "细心又专注地勾勒出精致的小世界"
        }
        val colorPhrase = if (colorVariety >= 3) {
            "一口气搭配了 $colorVariety 种明快的颜色（最亮眼的是$topLabel）"
        } else {
            "用了温柔的$topLabel"
        }
        val stickerPhrase = if (stickerLabel != null) "，还点缀了可爱的$stickerLabel" else ""

        val comment = "哇！${childName}这幅《$title》太有想象力啦！$colorPhrase$stickerPhrase，$compositionPhrase，团团已经帮你存进爸妈手机画廊啦！"
        return DrawingPraiseResult(title = title, comment = comment, dominantColorLabel = topLabel)
    }
}
