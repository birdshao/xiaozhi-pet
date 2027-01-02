package com.family.tuantuantv.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.view.MotionEvent
import android.view.View
import com.family.tuantuantv.ai.DrawingStats
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min

/**
 * V9.0 4K 暖纸隔空水彩魔法画布：
 * - 支持隔空猫爪移动直接画画 + 灵犀指针/鼠标触控绘画 + 一键贴纸印章
 * - 实时统计色彩、贴纸与画面舒展度，供 MagicDrawEngine 生成 AI 创意点评
 * - 一键导出高清 PNG 保存到「圆圆画廊」
 */
class MagicDrawView(context: Context) : View(context) {

    private data class DrawStroke(
        val path: Path,
        val color: Int,
        val widthPx: Float
    )

    private data class PlacedSticker(
        val key: String,
        val emoji: String,
        val x: Float,
        val y: Float,
        val sizePx: Float
    )

    private data class Sparkle(
        var x: Float,
        var y: Float,
        var radius: Float,
        var color: Int,
        var alpha: Int
    )

    private val strokes = mutableListOf<DrawStroke>()
    private val stickers = mutableListOf<PlacedSticker>()
    private val sparkles = mutableListOf<Sparkle>()

    private val colorCounts = mutableMapOf<String, Int>()
    private val stickerCounts = mutableMapOf<String, Int>()
    private var totalPoints = 0
    private var minX = Float.MAX_VALUE
    private var maxX = 0f
    private var minY = Float.MAX_VALUE
    private var maxY = 0f

    var activeColorKey: String = "rainbow"
    var stickerMode: Boolean = false
    var activeStickerKey: String = "star"
    var onStrokeFeedback: (() -> Unit)? = null

    private var rainbowHue = 0f
    private var lastTouchX = -1f
    private var lastTouchY = -1f
    private var handDrawingActive = false
    private var lastHandX = -1f
    private var lastHandY = -1f
    private var lastHandStickerMs = 0L

    private val bgPaint = Paint().apply { color = Color.parseColor("#FFFDF7") }
    private val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#EFE5D4") }
    private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val glowPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val stickerPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textAlign = Paint.Align.CENTER
    }
    private val sparklePaint = Paint(Paint.ANTI_ALIAS_FLAG)

    private val colorHexMap = mapOf(
        "coral" to Color.parseColor("#E37D6F"),
        "yellow" to Color.parseColor("#EFA94A"),
        "blue" to Color.parseColor("#5699C9"),
        "green" to Color.parseColor("#5C9E78"),
        "purple" to Color.parseColor("#9A72C9")
    )

    private val stickerEmojiMap = mapOf(
        "star" to "⭐",
        "heart" to "❤️",
        "flower" to "🌸",
        "sun" to "☀️",
        "cat" to "🐱"
    )

    private fun resolveBrushColor(): Int {
        if (activeColorKey == "rainbow") {
            rainbowHue = (rainbowHue + 5.5f) % 360f
            return Color.HSVToColor(floatArrayOf(rainbowHue, 0.62f, 0.94f))
        }
        return colorHexMap[activeColorKey] ?: Color.parseColor("#EFA94A")
    }

    fun clearCanvas() {
        strokes.clear()
        stickers.clear()
        sparkles.clear()
        colorCounts.clear()
        stickerCounts.clear()
        totalPoints = 0
        minX = Float.MAX_VALUE
        maxX = 0f
        minY = Float.MAX_VALUE
        maxY = 0f
        handDrawingActive = false
        invalidate()
    }

    fun placeStickerAt(x: Float, y: Float) {
        val emoji = stickerEmojiMap[activeStickerKey] ?: "⭐"
        val sz = DesignTokens.dpF(context, 48f)
        stickers.add(PlacedSticker(activeStickerKey, emoji, x, y, sz))
        stickerCounts[activeStickerKey] = (stickerCounts[activeStickerKey] ?: 0) + 1
        recordBounds(x, y)
        spawnSparkles(x, y, Color.parseColor("#EFA94A"))
        onStrokeFeedback?.invoke()
        invalidate()
    }

    /** 隔空猫爪平滑绘画入口（传入全屏归一化坐标与是否处于画布绘画状态） */
    fun updateHandStroke(screenNormX: Float, screenNormY: Float, drawing: Boolean, nowMs: Long) {
        if (!drawing || width <= 0 || height <= 0) {
            handDrawingActive = false
            lastHandX = -1f
            lastHandY = -1f
            return
        }
        val loc = IntArray(2)
        getLocationOnScreen(loc)
        val rootW = rootView.width.coerceAtLeast(1)
        val rootH = rootView.height.coerceAtLeast(1)
        val lx = screenNormX * rootW - loc[0]
        val ly = screenNormY * rootH - loc[1]

        if (lx < 0f || lx > width || ly < 0f || ly > height) {
            handDrawingActive = false
            return
        }

        if (stickerMode) {
            if (nowMs - lastHandStickerMs >= 900L) {
                lastHandStickerMs = nowMs
                placeStickerAt(lx, ly)
            }
            return
        }

        if (!handDrawingActive || lastHandX < 0f) {
            handDrawingActive = true
            lastHandX = lx
            lastHandY = ly
            return
        }
        val dist = hypot((lx - lastHandX).toDouble(), (ly - lastHandY).toDouble()).toFloat()
        if (dist >= DesignTokens.dpF(context, 4f) && dist < width * 0.28f) {
            addSegment(lastHandX, lastHandY, lx, ly)
            lastHandX = lx
            lastHandY = ly
        }
    }

    private fun addSegment(x0: Float, y0: Float, x1: Float, y1: Float) {
        val c = resolveBrushColor()
        val p = Path().apply {
            moveTo(x0, y0)
            quadTo(x0, y0, x1, y1)
        }
        val strokeW = DesignTokens.dpF(context, 13f)
        strokes.add(DrawStroke(p, c, strokeW))
        if (strokes.size > 1600) strokes.removeFirst()

        colorCounts[activeColorKey] = (colorCounts[activeColorKey] ?: 0) + 1
        totalPoints++
        recordBounds(x1, y1)
        if (totalPoints % 5 == 0) spawnSparkles(x1, y1, c)
        if (totalPoints % 18 == 1) onStrokeFeedback?.invoke()
        invalidate()
    }

    private fun recordBounds(x: Float, y: Float) {
        minX = min(minX, x)
        maxX = max(maxX, x)
        minY = min(minY, y)
        maxY = max(maxY, y)
    }

    private fun spawnSparkles(x: Float, y: Float, color: Int) {
        sparkles.add(Sparkle(x + (Math.random().toFloat() - 0.5f) * 28f, y + (Math.random().toFloat() - 0.5f) * 28f, 9f, color, 210))
        if (sparkles.size > 48) sparkles.removeFirst()
    }

    fun hasContent(): Boolean = totalPoints > 0 || stickers.isNotEmpty()

    fun collectStats(): DrawingStats {
        val spanX = if (width > 0 && maxX > minX) ((maxX - minX) / width).coerceIn(0f, 1f) else 0f
        val spanY = if (height > 0 && maxY > minY) ((maxY - minY) / height).coerceIn(0f, 1f) else 0f
        return DrawingStats(
            strokePoints = totalPoints,
            colorCounts = colorCounts.toMap(),
            stickerCounts = stickerCounts.toMap(),
            spanXRatio = spanX,
            spanYRatio = spanY
        )
    }

    fun exportBitmap(): Bitmap {
        val w = width.coerceAtLeast(640)
        val h = height.coerceAtLeast(360)
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        draw(c)
        return bmp
    }

    override fun performClick(): Boolean {
        super.performClick()
        return true
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        val x = event.x
        val y = event.y
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                performClick()
                if (stickerMode) {
                    placeStickerAt(x, y)
                } else {
                    lastTouchX = x
                    lastTouchY = y
                }
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                if (!stickerMode && lastTouchX >= 0f) {
                    if (hypot((x - lastTouchX).toDouble(), (y - lastTouchY).toDouble()) >= 4.0) {
                        addSegment(lastTouchX, lastTouchY, x, y)
                        lastTouchX = x
                        lastTouchY = y
                    }
                }
                return true
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                lastTouchX = -1f
                lastTouchY = -1f
                return true
            }
        }
        return super.onTouchEvent(event)
    }

    private val clipPath = Path()
    private val clipRect = android.graphics.RectF()

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val r = DesignTokens.dpF(context, 18f)
        clipRect.set(0f, 0f, width.toFloat(), height.toFloat())
        clipPath.reset()
        clipPath.addRoundRect(clipRect, r, r, Path.Direction.CW)
        canvas.save()
        canvas.clipPath(clipPath)
        canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), bgPaint)

        // 柔和手账水彩纸点阵底纹
        val step = DesignTokens.dpF(context, 34f)
        var gx = step
        while (gx < width) {
            var gy = step
            while (gy < height) {
                canvas.drawCircle(gx, gy, 2.2f, dotPaint)
                gy += step
            }
            gx += step
        }

        for (s in strokes) {
            glowPaint.color = Color.argb(46, Color.red(s.color), Color.green(s.color), Color.blue(s.color))
            glowPaint.strokeWidth = s.widthPx * 1.7f
            canvas.drawPath(s.path, glowPaint)

            strokePaint.color = s.color
            strokePaint.strokeWidth = s.widthPx
            canvas.drawPath(s.path, strokePaint)
        }

        for (st in stickers) {
            stickerPaint.textSize = st.sizePx
            canvas.drawText(st.emoji, st.x, st.y + st.sizePx * 0.35f, stickerPaint)
        }

        val it = sparkles.iterator()
        var needAnim = false
        while (it.hasNext()) {
            val sp = it.next()
            sp.alpha -= 14
            sp.radius *= 0.96f
            if (sp.alpha <= 10) {
                it.remove()
            } else {
                sparklePaint.color = Color.argb(sp.alpha, Color.red(sp.color), Color.green(sp.color), Color.blue(sp.color))
                canvas.drawCircle(sp.x, sp.y, sp.radius, sparklePaint)
                needAnim = true
            }
        }
        if (needAnim) postInvalidateOnAnimation()
        canvas.restore()
    }
}
