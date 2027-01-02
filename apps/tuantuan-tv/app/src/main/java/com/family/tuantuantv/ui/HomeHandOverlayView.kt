package com.family.tuantuantv.ui

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.util.AttributeSet
import android.view.View
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * V6.0 全场景统一高辨识度猫爪光标层：
 * - 4 米客厅清晰可见的大号暖金奶白猫爪 + 17sp 顶部提示胶囊；
 * - 挥手半程即时在顶部弹出大号暖黄引导胶囊（「👋 再挥一下，小猫爪就出来啦！」），老人 3.5 米外一眼看清；
 * - 握拳命中瞬间绽放嫩绿+金星光涟漪波纹（triggerGrabBurst），给 3 岁宝宝即时“抓到了！”的愉悦正反馈。
 */
class HomeHandOverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {

    var handVisible: Boolean = false
        set(value) {
            if (field != value) {
                field = value
                postInvalidateOnAnimation()
            }
        }
    var targetNormX: Float = 0.5f
    var targetNormY: Float = 0.72f
    var isFistGrabbing: Boolean = false
    var fistProgress: Float = 0f
    var hoveredLabel: String? = null
    var waveHintText: String? = null
    /** V16.0 举掌 0.40s 唤醒微动效进度（0..1） */
    var engageProgress: Float = 0f
    /** V16.0 极简自然模式：去掉嘈杂的黑底大字提示胶囊，让卡片发光+进度环自己说话！ */
    var minimalMode: Boolean = true

    private var smoothX = 0.5f
    private var smoothY = 0.72f
    private var visibleAlpha = 0f
    private var squeezeAnim = 0f
    private var tick = 0f

    // 握拳命中星光涟漪动画
    private var burstProgress = 1f
    private var burstNormX = 0.5f
    private var burstNormY = 0.5f

    private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
    }
    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textAlign = Paint.Align.CENTER
        isFakeBoldText = true
    }
    // V10.0 预分配复用矩形，彻底消除 60 FPS onDraw 逐帧对象分配与 GC 抖动
    private val hintRect = RectF()
    private val pawPadRect = RectF()
    private val ringRect = RectF()
    private val pillRect = RectF()

    fun updateCursor(
        visible: Boolean,
        normX: Float,
        normY: Float,
        isFist: Boolean,
        fistProg: Float,
        label: String?,
        waveHint: String? = null
    ) {
        val justAppeared = !handVisible && visible
        handVisible = visible
        targetNormX = normX
        targetNormY = normY
        if (justAppeared) {
            smoothX = normX
            smoothY = normY
        }
        isFistGrabbing = isFist
        fistProgress = fistProg
        hoveredLabel = label
        waveHintText = waveHint
        if (visible || visibleAlpha > 0.01f || !waveHint.isNullOrBlank() || burstProgress < 1f || engageProgress > 0.05f) {
            postInvalidateOnAnimation()
        }
    }

    fun triggerGrabBurst(normX: Float = smoothX, normY: Float = smoothY) {
        burstNormX = normX
        burstNormY = normY
        burstProgress = 0f
        postInvalidateOnAnimation()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val w = width.toFloat()
        val h = height.toFloat()
        if (w <= 0f || h <= 0f) return

        tick += 0.08f
        val d = resources.displayMetrics.density

        // 0. 握拳命中瞬间绽放的星光涟漪（即便随后切页也能顺滑绽放）
        if (burstProgress < 1f) {
            burstProgress = (burstProgress + 0.06f).coerceAtMost(1f)
            val bx = burstNormX * w
            val by = burstNormY * h
            val inv = 1f - burstProgress
            val ringR = (36f + burstProgress * 72f) * d
            strokePaint.color = Color.argb((240 * inv).toInt(), 92, 158, 120)
            strokePaint.strokeWidth = (6f * inv + 2f) * d
            canvas.drawCircle(bx, by, ringR, strokePaint)
            for (i in 0 until 10) {
                val ang = (i / 10.0) * PI * 2.0 + burstProgress * 0.4
                val sr = (28f + burstProgress * 64f) * d
                val sx = bx + (cos(ang) * sr).toFloat()
                val sy = by + (sin(ang) * sr).toFloat()
                fillPaint.color = if (i % 2 == 0) Color.argb((245 * inv).toInt(), 239, 169, 74)
                else Color.argb((245 * inv).toInt(), 92, 158, 120)
                canvas.drawCircle(sx, sy, (6.5f * inv + 1.5f) * d, fillPaint)
            }
        }

        // 1. 举掌稳举唤醒柔和微光点（无嘈杂大字条！）
        if (!handVisible && engageProgress > 0.12f) {
            val ex = w * 0.5f
            val ey = 58f * d
            val er = 18f * d
            fillPaint.color = Color.argb(145, 255, 248, 232)
            canvas.drawCircle(ex, ey, er, fillPaint)
            strokePaint.color = DesignTokens.WARM_YELLOW
            strokePaint.strokeWidth = 4.5f * d
            ringRect.set(ex - er, ey - er, ex + er, ey + er)
            canvas.drawArc(ringRect, -90f, 360f * engageProgress.coerceIn(0f, 1f), false, strokePaint)
        } else if (!minimalMode && !handVisible && !waveHintText.isNullOrBlank()) {
            val hint = waveHintText!!
            textPaint.textSize = 19f * d
            val tw = textPaint.measureText(hint)
            val bw = tw + 44f * d
            val bh = 40f * d
            val cy = 96f * d
            hintRect.set((w - bw) / 2f, cy - bh / 2f, (w + bw) / 2f, cy + bh / 2f)
            fillPaint.color = Color.parseColor("#EEF4C059")
            canvas.drawRoundRect(hintRect, bh / 2f, bh / 2f, fillPaint)
            strokePaint.color = Color.WHITE
            strokePaint.strokeWidth = 2.4f * d
            canvas.drawRoundRect(hintRect, bh / 2f, bh / 2f, strokePaint)
            textPaint.color = DesignTokens.INK_COCOA
            canvas.drawText(hint, w * 0.5f, cy + 7f * d, textPaint)
        }

        val targetAlpha = if (handVisible) 1f else 0f
        visibleAlpha += (targetAlpha - visibleAlpha) * 0.30f
        if (!handVisible && visibleAlpha < 0.02f) {
            visibleAlpha = 0f
            if (burstProgress < 1f || engageProgress > 0.12f) postInvalidateOnAnimation()
            return
        }

        // V34.0 去除第三层 0.48f EMA 拖尾，直接跟随 1-Euro 自适应平滑坐标
        smoothX = targetNormX.coerceIn(0.04f, 0.96f)
        smoothY = targetNormY.coerceIn(0.08f, 0.94f)
        val activeConfirm = isFistGrabbing || fistProgress > 0.06f
        val targetSqueeze = if (isFistGrabbing) 1f else 0f
        squeezeAnim += (targetSqueeze - squeezeAnim) * 0.34f

        val cx = smoothX * w
        val cy = smoothY * h
        val breathe = if (activeConfirm) 0f else sin(tick * 2.2f) * 1.8f * d
        // V16.0 轻盈精致的 23dp 半透明小猫爪（取代笨重的 35dp 大圆盘）
        val baseR = (23f - squeezeAnim * 4f) * d + breathe

        // 2. 柔和呼吸光晕（瞄准为暖蜜金，悬停/握拳确认中为嫩叶绿）
        val haloR = if (activeConfirm) 92 else 255
        val haloG = if (activeConfirm) 168 else 214
        val haloB = if (activeConfirm) 124 else 98
        fillPaint.color = Color.argb((34 * visibleAlpha).toInt(), haloR, haloG, haloB)
        canvas.drawCircle(cx, cy, baseR * 1.88f, fillPaint)
        fillPaint.color = Color.argb((76 * visibleAlpha).toInt(), haloR, haloG, haloB)
        canvas.drawCircle(cx, cy, baseR * 1.32f, fillPaint)

        // 3. 轻柔投影 + 半透明奶白猫爪底盘
        fillPaint.color = Color.argb((52 * visibleAlpha).toInt(), 66, 49, 37)
        canvas.drawCircle(cx, cy + 3f * d, baseR * 1.02f, fillPaint)

        fillPaint.color = Color.argb((226 * visibleAlpha).toInt(), 255, 251, 242)
        canvas.drawCircle(cx, cy, baseR, fillPaint)
        val borderCol = if (activeConfirm) DesignTokens.BRAND_GREEN else DesignTokens.WARM_YELLOW
        strokePaint.color = Color.argb((235 * visibleAlpha).toInt(), Color.red(borderCol), Color.green(borderCol), Color.blue(borderCol))
        strokePaint.strokeWidth = (3.2f + squeezeAnim * 1.2f) * d
        canvas.drawCircle(cx, cy, baseR, strokePaint)

        // 4. 精致小猫爪肉垫
        val padColor = if (activeConfirm) DesignTokens.BRAND_GREEN else DesignTokens.CORAL_PEACH
        fillPaint.color = Color.argb((228 * visibleAlpha).toInt(), Color.red(padColor), Color.green(padColor), Color.blue(padColor))
        val spread = 1f - squeezeAnim * 0.40f
        pawPadRect.set(
            cx - 7.4f * d, cy + (1.0f - squeezeAnim * 2.2f) * d,
            cx + 7.4f * d, cy + (10.2f - squeezeAnim * 2.2f) * d
        )
        canvas.drawOval(pawPadRect, fillPaint)
        val toeR = (3.6f - squeezeAnim * 0.4f) * d
        canvas.drawCircle(cx - 10.6f * spread * d, cy - 2.8f * spread * d, toeR, fillPaint)
        canvas.drawCircle(cx - 3.9f * spread * d, cy - 9.6f * spread * d, toeR, fillPaint)
        canvas.drawCircle(cx + 3.9f * spread * d, cy - 9.6f * spread * d, toeR, fillPaint)
        canvas.drawCircle(cx + 10.6f * spread * d, cy - 2.8f * spread * d, toeR, fillPaint)

        // 5. 丝滑 0→360° 悬停/握拳确认进度环（无字胜有字！）
        if (fistProgress > 0.04f) {
            val ringR = baseR + 7f * d
            strokePaint.color = Color.argb((250 * visibleAlpha).toInt(), 92, 172, 124)
            strokePaint.strokeWidth = 5.4f * d
            ringRect.set(cx - ringR, cy - ringR, cx + ringR, cy + ringR)
            canvas.drawArc(ringRect, -90f, 360f * fistProgress.coerceIn(0f, 1f), false, strokePaint)
        }

        // 6. 极简模式下隐藏嘈杂的黑底文字条（仅非极简模式显示）
        val tip = if (minimalMode) null else hoveredLabel
        if (!tip.isNullOrBlank()) {
            textPaint.textSize = 17f * d
            val tw = textPaint.measureText(tip)
            val bw = tw + 34f * d
            val bh = 34f * d
            val ty = (cy - baseR - 30f * d).coerceAtLeast(44f * d)
            val pillBg = if (isFistGrabbing) Color.argb((246 * visibleAlpha).toInt(), 68, 138, 96)
            else Color.argb((238 * visibleAlpha).toInt(), 66, 49, 37)
            fillPaint.color = pillBg
            pillRect.set(cx - bw / 2f, ty - bh / 2f, cx + bw / 2f, ty + bh / 2f)
            canvas.drawRoundRect(pillRect, bh / 2f, bh / 2f, fillPaint)
            textPaint.color = Color.argb((255 * visibleAlpha).toInt(), 255, 251, 242)
            canvas.drawText(tip, cx, ty + 6f * d, textPaint)
        }

        postInvalidateOnAnimation()
    }
}
