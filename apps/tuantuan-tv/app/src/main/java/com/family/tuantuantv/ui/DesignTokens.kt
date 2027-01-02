package com.family.tuantuantv.ui

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.view.View
import android.view.animation.DecelerateInterpolator
import android.view.animation.OvershootInterpolator
import com.family.tuantuantv.core.DayPhase

/**
 * V2.0 温暖手绘水彩绘本设计语言（低刺激护眼棉纸色板 + 统一 dp 标尺 + 柔和绘本动效）
 */
object DesignTokens {
    // 温暖水彩棉纸底色
    val BG_CREAM = Color.parseColor("#FAF3E6")
    val BG_EVENING = Color.parseColor("#F7DFC9")
    val BG_NIGHT = Color.parseColor("#1D2642")

    // 水彩主题色（柔和有机、低刺眼高辨识）
    val BRAND_GREEN = Color.parseColor("#5C9E78")
    val SAGE_SOFT = Color.parseColor("#DCECE1")
    val WARM_YELLOW = Color.parseColor("#EFA94A")
    val HONEY_SOFT = Color.parseColor("#FFF4DC")
    val CORAL_PEACH = Color.parseColor("#E37D6F")
    val SKY_BLUE = Color.parseColor("#6AA4CF")
    val LAVENDER = Color.parseColor("#9A8EC4")

    // 核桃木彩铅墨水字色（拒绝冰冷纯黑）
    val INK_COCOA = Color.parseColor("#423125")
    val MUTED_COCOA = Color.parseColor("#7D6B5D")
    val WOOD_BORDER = Color.parseColor("#DECBB3")
    val SOFT_GRASS = Color.parseColor("#C7E3CE")
    val CARD_WHITE = Color.parseColor("#F5FFFBF2")
    val GLASS_LIGHT = Color.parseColor("#DDFCF8EE")
    val GLASS_DARK = Color.parseColor("#B8212C4A")

    fun dp(context: Context, value: Float): Int =
        (value * context.resources.displayMetrics.density + 0.5f).toInt()

    fun dpF(context: Context, value: Float): Float =
        value * context.resources.displayMetrics.density

    fun skyBgColor(phase: DayPhase): Int = when (phase) {
        DayPhase.MORNING -> Color.parseColor("#FAF1DF")
        DayPhase.DAY -> Color.parseColor("#EFF6EE")
        DayPhase.EVENING -> Color.parseColor("#F6DDC5")
        DayPhase.NIGHT -> BG_NIGHT
    }

    fun makeBubbleDrawable(
        fillColor: Int,
        strokeColor: Int,
        strokePx: Int,
        radiusPx: Float
    ): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusPx
            setColor(fillColor)
            if (strokePx > 0 && strokeColor != Color.TRANSPARENT) {
                setStroke(strokePx, strokeColor)
            }
        }
    }

    /** 手绘水彩卡片：默认温润米白棉纸 + 极细木质描边；聚焦时亮起柔和暖蜜光晕与清晰 4dp 亮边 */
    fun makeParchmentCard(
        context: Context,
        focused: Boolean,
        accentColor: Int = WARM_YELLOW,
        radiusDp: Float = 24f
    ): GradientDrawable {
        val fill = if (focused) Color.parseColor("#FFFFFDF6") else Color.parseColor("#F2FFFBF2")
        val stroke = if (focused) accentColor else Color.parseColor("#B5DFCBB2")
        val strokeW = dp(context, if (focused) 4.0f else 1.5f)
        return makeBubbleDrawable(fill, stroke, strokeW, dpF(context, radiusDp))
    }

    /** 温润胶囊按钮（用于页签、返回、筛选） */
    fun makePill(
        context: Context,
        fillColor: Int,
        strokeColor: Int = Color.TRANSPARENT,
        strokeDp: Float = 0f,
        radiusDp: Float = 999f
    ): GradientDrawable {
        return makeBubbleDrawable(
            fillColor = fillColor,
            strokeColor = strokeColor,
            strokePx = dp(context, strokeDp),
            radiusPx = dpF(context, radiusDp)
        )
    }

    /** V33.1 遥控器 D-Pad 清晰高对比焦点胶囊样式（解决晚安日记与家长弹窗焦点不可见） */
    fun applyFocusPillStyle(
        view: View,
        focused: Boolean,
        fillColor: Int,
        normalStrokeColor: Int = Color.TRANSPARENT,
        normalStrokeDp: Float = 0f,
        focusStrokeColor: Int = WARM_YELLOW,
        focusStrokeDp: Float = 3.5f,
        radiusDp: Float = 999f
    ) {
        view.background = makePill(
            context = view.context,
            fillColor = fillColor,
            strokeColor = if (focused) focusStrokeColor else normalStrokeColor,
            strokeDp = if (focused) focusStrokeDp else normalStrokeDp,
            radiusDp = radiusDp
        )
        animateSquishyFocus(view, focused)
    }

    fun animateSquishyFocus(view: View, focused: Boolean) {
        val scale = if (focused) 1.06f else 1.0f
        val ty = if (focused) -6f else 0f
        view.animate()
            .scaleX(scale)
            .scaleY(scale)
            .translationY(ty)
            .setDuration(210)
            .setInterpolator(if (focused) OvershootInterpolator(1.3f) else DecelerateInterpolator())
            .start()
        view.elevation = if (focused) 18f else 6f
    }
}
