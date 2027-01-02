package com.family.tuantuantv.pet

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Shader
import android.util.AttributeSet
import android.view.View
import com.family.tuantuantv.core.ActiveNeed
import com.family.tuantuantv.core.DayPhase
import com.family.tuantuantv.core.NeedKind
import com.family.tuantuantv.core.PetEmotion
import com.family.tuantuantv.core.WornOutfit
import com.family.tuantuantv.ui.ArtAssets
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin
import kotlin.random.Random

/**
 * V2.0 温暖手绘水彩活体「团团」60 FPS 全景绘本舞台：
 * - 真实手绘水彩四时段场景背景（晨/昼/夕/夜树屋 & 暖光儿童房 & 透明嵌入舞台）
 * - 6 组精绘透明水彩团团立绘 + 60 FPS 呼吸弹性形变、随宝宝视差微倾、欢呼跳跃
 * - 真实互动特效：食物飞入咀嚼动画、手绘矢量漂浮爱心、满屏虹彩肥皂泡泡浴、萤火虫与阳光微尘
 * - 彻底零工程师色块与乱码符号
 */
class TuantuanAvatarView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {

    enum class PoseAction {
        IDLE, WAVE_GREET, LISTEN_EARS, CHEER_JUMP, EAT_HEARTS, COVER_EYES, SLEEP_BLANKET, BATH_BUBBLES
    }

    enum class StageStyle {
        TREEHOUSE, NURSERY, TRANSPARENT
    }

    private data class AmbientMote(
        var x: Float, var y: Float, var speedX: Float, var speedY: Float, var size: Float, var phase: Float
    )

    private data class FloatingHeart(
        var x: Float, var y: Float, var vx: Float, var vy: Float, var size: Float, var life: Float, var color: Int
    )

    private data class SoapBubble(
        var x: Float, var y: Float, var vy: Float, var radius: Float, var phase: Float, var alpha: Float
    )

    var stageStyle: StageStyle = StageStyle.TREEHOUSE
    var dayPhase: DayPhase = DayPhase.DAY
    var emotion: PetEmotion = PetEmotion.HAPPY
    var poseAction: PoseAction = PoseAction.IDLE
    var wornOutfit: WornOutfit = WornOutfit()
    var activeNeed: ActiveNeed = ActiveNeed(NeedKind.NONE, 0)
    var growthStage: Int = 0
    var festivalName: String? = null
    var showFloorMat: Boolean = false

    /** 允许外部微调团团中心位置（如首页居中偏上、照护页居中偏左） */
    var petCenterXRatio: Float = 0.5f
    var petCenterYRatio: Float = 0.48f
    var petScaleRatio: Float = 0.44f

    /** 摄像头追踪到的宝宝屏幕归一化坐标 (0..1) */
    var gazeTargetX: Float = 0.5f
    var gazeTargetY: Float = 0.5f
    var playerPresent: Boolean = false
    var playerTooClose: Boolean = false
    var holdProgress: Float = 0f
    var voiceAudioLevel: Float = 0f
    var heartCount: Int = 0
    /** V22.0 无人节能打盹模式：降至 ~12 FPS 省电降噪，有人靠近自动秒回 60 FPS */
    var ecoNapMode: Boolean = false

    private var tick = 0f
    private var smoothGazeX = 0.5f
    private var smoothGazeY = 0.5f
    private var actionAnimTimer = 0f
    private var actionTotalDuration = 2.6f

    // 食物飞入动画状态
    private var flyingFoodBitmap: Bitmap? = null
    private var flyingFoodProgress = 1f

    private val motes = MutableList(18) {
        AmbientMote(
            x = Random.nextFloat(),
            y = Random.nextFloat(),
            speedX = (Random.nextFloat() - 0.5f) * 0.00055f,
            speedY = -Random.nextFloat() * 0.00045f - 0.00015f,
            size = Random.nextFloat() * 5f + 3f,
            phase = Random.nextFloat() * 6.28f
        )
    }
    private val hearts = mutableListOf<FloatingHeart>()
    private val soapBubbles = mutableListOf<SoapBubble>()

    private val bitmapPaint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val srcRect = Rect()
    private val dstRect = RectF()
    private val holdArcRect = RectF()
    private val heartPath = Path()

    fun triggerAction(action: PoseAction, durationSec: Float = 2.8f, heartsCount: Int = 0) {
        poseAction = action
        actionAnimTimer = durationSec
        actionTotalDuration = durationSec.coerceAtLeast(0.5f)
        heartCount = heartsCount
        if (heartsCount > 0) {
            spawnHearts(heartsCount * 3)
        }
        if (action == PoseAction.BATH_BUBBLES) {
            spawnBathBubbles(22)
        }
        invalidate()
    }

    fun triggerFeedAnimation(foodId: Int, heartsCount: Int) {
        flyingFoodBitmap = ArtAssets.loadFoodIcon(context, foodId)
        flyingFoodProgress = 0f
        triggerAction(PoseAction.EAT_HEARTS, durationSec = 3.0f, heartsCount = heartsCount)
    }

    fun triggerBathBurst() {
        spawnBathBubbles(16)
        triggerAction(PoseAction.BATH_BUBBLES, durationSec = 3.4f, heartsCount = 2)
    }

    fun triggerBirdSurprise() {
        spawnHearts(3)
    }

    private fun spawnHearts(count: Int) {
        val cols = intArrayOf(
            Color.parseColor("#E87A6D"),
            Color.parseColor("#F4B860"),
            Color.parseColor("#F29AA0"),
            Color.parseColor("#7BC09A")
        )
        for (i in 0 until count) {
            hearts.add(
                FloatingHeart(
                    x = (Random.nextFloat() - 0.5f) * 160f,
                    y = -40f - Random.nextFloat() * 40f,
                    vx = (Random.nextFloat() - 0.5f) * 2.4f,
                    vy = -Random.nextFloat() * 2.8f - 1.8f,
                    size = Random.nextFloat() * 14f + 16f,
                    life = 1f,
                    color = cols[i % cols.size]
                )
            )
        }
    }

    private fun spawnBathBubbles(count: Int) {
        for (i in 0 until count) {
            soapBubbles.add(
                SoapBubble(
                    x = (Random.nextFloat() - 0.5f) * 320f,
                    y = Random.nextFloat() * 140f + 40f,
                    vy = -Random.nextFloat() * 2.6f - 1.2f,
                    radius = Random.nextFloat() * 24f + 14f,
                    phase = Random.nextFloat() * 6.28f,
                    alpha = 1f
                )
            )
        }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val w = width.toFloat()
        val h = height.toFloat()
        if (w <= 0f || h <= 0f) return

        tick += 0.048f
        smoothGazeX += (gazeTargetX - smoothGazeX) * 0.10f
        smoothGazeY += (gazeTargetY - smoothGazeY) * 0.10f

        if (actionAnimTimer > 0f &&
            poseAction != PoseAction.COVER_EYES &&
            poseAction != PoseAction.SLEEP_BLANKET &&
            poseAction != PoseAction.LISTEN_EARS
        ) {
            actionAnimTimer -= 0.016f
            if (actionAnimTimer <= 0f) {
                poseAction = PoseAction.IDLE
                heartCount = 0
            }
        }

        // 1. 手绘水彩全景背景
        drawWatercolorBackground(canvas, w, h)

        // 2. 环境氛围微粒（白天暖阳微尘 / 傍晚暖灯微光 / 夜晚萤火虫）
        if (stageStyle != StageStyle.TRANSPARENT) {
            drawAmbientMotes(canvas, w, h)
        }

        // 3. 团团活体水彩舞台（呼吸弹性 + 视差微倾 + 真实动作立绘 + 装扮）
        val cx = w * petCenterXRatio
        val cy = h * petCenterYRatio
        val size = min(w, h) * (petScaleRatio + growthStage * 0.014f)
        drawLivingTuantuan(canvas, cx, cy, size)

        // 4. 食物飞入弧线动画
        if (flyingFoodProgress < 1f && flyingFoodBitmap != null) {
            flyingFoodProgress = (flyingFoodProgress + 0.032f).coerceAtMost(1f)
            val t = flyingFoodProgress
            val inv = 1f - t
            val startX = cx + size * 0.85f
            val startY = cy + size * 0.25f
            val ctrlX = cx + size * 0.35f
            val ctrlY = cy - size * 0.45f
            val fx = inv * inv * startX + 2f * inv * t * ctrlX + t * t * cx
            val fy = inv * inv * startY + 2f * inv * t * ctrlY + t * t * (cy + size * 0.04f)
            val foodSize = size * 0.26f * (1f - t * 0.55f)
            bitmapPaint.alpha = ((1f - t * 0.8f) * 255).toInt().coerceIn(0, 255)
            dstRect.set(fx - foodSize / 2f, fy - foodSize / 2f, fx + foodSize / 2f, fy + foodSize / 2f)
            canvas.drawBitmap(flyingFoodBitmap!!, null, dstRect, bitmapPaint)
            bitmapPaint.alpha = 255
            if (flyingFoodProgress >= 1f) flyingFoodBitmap = null
        }

        // 5. 飘浮手绘矢量爱心 & 虹彩泡泡浴粒子
        drawFloatingHearts(canvas, cx, cy)
        drawSoapBubbles(canvas, cx, cy)

        // 6. 仅在举手确认进行中时，在团团脚下温柔绽放金色水彩光环（平时彻底隐身，不遮画卷）
        if (holdProgress > 0.04f) {
            val rr = size * 0.48f
            strokePaint.color = Color.parseColor("#CCF4B860")
            strokePaint.strokeWidth = 10f
            holdArcRect.set(cx - rr, cy - rr, cx + rr, cy + rr)
            canvas.drawArc(holdArcRect, -90f, 360f * holdProgress, false, strokePaint)
        }

        if (ecoNapMode) {
            postInvalidateDelayed(83L)
        } else {
            postInvalidateOnAnimation()
        }
    }

    private fun drawWatercolorBackground(canvas: Canvas, w: Float, h: Float) {
        if (stageStyle == StageStyle.TRANSPARENT) return

        val bgAsset = when (stageStyle) {
            StageStyle.NURSERY -> "art/bg_care_room.jpg"
            StageStyle.TREEHOUSE -> when (dayPhase) {
                DayPhase.EVENING -> "art/bg_treehouse_evening.jpg"
                DayPhase.NIGHT -> "art/bg_treehouse_night.jpg"
                else -> "art/bg_treehouse_day.jpg"
            }
            StageStyle.TRANSPARENT -> return
        }

        val bmp = ArtAssets.loadBitmap(context, bgAsset, maxDim = 1920)
        if (bmp != null) {
            // Center-crop cover fill so 16:9 watercolor fills any TV resolution edge-to-edge cleanly
            val bw = bmp.width.toFloat()
            val bh = bmp.height.toFloat()
            val scale = maxOf(w / bw, h / bh)
            val sw = w / scale
            val sh = h / scale
            val sx = ((bw - sw) / 2f).toInt().coerceAtLeast(0)
            val sy = ((bh - sh) / 2f).toInt().coerceAtLeast(0)
            srcRect.set(sx, sy, (sx + sw).toInt().coerceAtMost(bmp.width), (sy + sh).toInt().coerceAtMost(bmp.height))
            dstRect.set(0f, 0f, w, h)
            canvas.drawBitmap(bmp, srcRect, dstRect, bitmapPaint)
        } else {
            canvas.drawColor(Color.parseColor("#FAF3E6"))
        }
    }

    private fun drawAmbientMotes(canvas: Canvas, w: Float, h: Float) {
        val isNight = stageStyle == StageStyle.TREEHOUSE && dayPhase == DayPhase.NIGHT
        val moteColor = if (isNight) Color.parseColor("#FFE484") else Color.parseColor("#FFF8DC")
        for (m in motes) {
            m.x += m.speedX + sin(tick * 0.6f + m.phase) * 0.00025f
            m.y += m.speedY
            if (m.y < -0.05f) {
                m.y = 1.05f
                m.x = Random.nextFloat()
            }
            if (m.x < -0.05f) m.x = 1.05f
            if (m.x > 1.05f) m.x = -0.05f
            val twinkle = (sin(tick * 1.4f + m.phase) * 0.5f + 0.5f)
            val alpha = if (isNight) (60 + twinkle * 170).toInt() else (45 + twinkle * 95).toInt()
            fillPaint.color = moteColor
            fillPaint.alpha = alpha
            canvas.drawCircle(m.x * w, m.y * h, m.size * (0.7f + twinkle * 0.5f), fillPaint)
            if (isNight && twinkle > 0.55f) {
                fillPaint.alpha = (alpha * 0.35f).toInt()
                canvas.drawCircle(m.x * w, m.y * h, m.size * 2.4f, fillPaint)
            }
        }
        fillPaint.alpha = 255
    }

    private fun drawLivingTuantuan(canvas: Canvas, cx: Float, baseCy: Float, size: Float) {
        // 呼吸节律 + 欢呼弹性跳跃
        val breath = sin(tick * 1.25f)
        val isSleep = poseAction == PoseAction.SLEEP_BLANKET || emotion == PetEmotion.SLEEPY
        val isJump = poseAction == PoseAction.CHEER_JUMP || poseAction == PoseAction.BATH_BUBBLES
        val isEat = poseAction == PoseAction.EAT_HEARTS

        val jumpArc = if (isJump) abs(sin(tick * 3.6f)) else 0f
        val jumpOffset = -jumpArc * size * 0.16f

        val scaleX = when {
            isJump -> 1f + (0.06f - jumpArc * 0.10f)
            isEat -> 1f + sin(tick * 6.5f) * 0.035f
            else -> 1f + breath * 0.022f
        }
        val scaleY = when {
            isJump -> 1f - (0.05f - jumpArc * 0.10f)
            isEat -> 1f - sin(tick * 6.5f) * 0.035f
            else -> 1f - breath * 0.024f
        }

        // 随前景宝宝位置自然微倾（活体回应感）
        val gazeLeanX = if (isSleep) 0f else (smoothGazeX - 0.5f) * size * 0.06f
        val gazeTiltDeg = if (isSleep) 0f else (smoothGazeX - 0.5f) * 6.5f +
            if (poseAction == PoseAction.WAVE_GREET) sin(tick * 4.5f) * 4.5f else 0f

        val drawCx = cx + gazeLeanX
        val footY = baseCy + size * 0.44f

        // 1. 柔和暖水彩地面投影（跳起时自然缩小变淡）
        val shadowScale = (1f - jumpArc * 0.28f).coerceIn(0.6f, 1.05f)
        val shadowRx = size * 0.34f * shadowScale
        val shadowRy = size * 0.075f * shadowScale
        fillPaint.shader = RadialGradient(
            drawCx, footY, shadowRx,
            Color.argb((68 * shadowScale).toInt(), 66, 49, 37),
            Color.TRANSPARENT,
            Shader.TileMode.CLAMP
        )
        canvas.drawOval(RectF(drawCx - shadowRx, footY - shadowRy, drawCx + shadowRx, footY + shadowRy), fillPaint)
        fillPaint.shader = null

        // 2. 语音倾听时的温润金色水彩声波光环
        if (poseAction == PoseAction.LISTEN_EARS) {
            for (ring in 0..1) {
                val p = ((tick * 0.6f + ring * 0.5f) % 1f)
                val r = size * (0.44f + p * 0.28f + voiceAudioLevel * 0.14f)
                strokePaint.color = Color.argb(((1f - p) * 150).toInt(), 239, 169, 74)
                strokePaint.strokeWidth = 6f * (1f - p * 0.5f)
                canvas.drawCircle(drawCx, baseCy, r, strokePaint)
            }
        }

        // 3. 选取对应水彩精绘立绘
        val poseKey = when {
            isSleep -> "sleep"
            poseAction == PoseAction.COVER_EYES -> "cover_eyes"
            poseAction == PoseAction.EAT_HEARTS -> "eat"
            poseAction == PoseAction.LISTEN_EARS -> "listen"
            poseAction == PoseAction.CHEER_JUMP || poseAction == PoseAction.BATH_BUBBLES -> "happy"
            else -> "idle"
        }
        val sprite = ArtAssets.loadTuantuanPose(context, poseKey)
            ?: ArtAssets.loadTuantuanPose(context, "idle")

        canvas.save()
        canvas.translate(drawCx, footY + jumpOffset)
        canvas.rotate(gazeTiltDeg)
        canvas.scale(scaleX, scaleY)

        if (sprite != null) {
            val half = size * 0.5f
            dstRect.set(-half, -size * 0.94f, half, size * 0.06f)
            canvas.drawBitmap(sprite, null, dstRect, bitmapPaint)
        }

        // 4. 贴纸解锁的精致水彩配饰叠加（头饰/领结/小皇冠等）
        if (!isSleep && poseAction != PoseAction.COVER_EYES) {
            drawDelicateOutfitOverlay(canvas, size)
        }

        canvas.restore()
    }

    private fun drawDelicateOutfitOverlay(canvas: Canvas, size: Float) {
        val topY = -size * 0.84f
        val neckY = -size * 0.34f
        // 头饰：小皇冠 / 蝴蝶结 / 太阳花 / 生日派对帽
        when {
            festivalName == "宝宝生日" || festivalName == "新年" -> {
                val p = Path().apply {
                    moveTo(-size * 0.11f, topY + size * 0.06f)
                    lineTo(0f, topY - size * 0.15f)
                    lineTo(size * 0.11f, topY + size * 0.06f)
                    close()
                }
                fillPaint.color = Color.parseColor("#E37D6F")
                canvas.drawPath(p, fillPaint)
                strokePaint.color = Color.parseColor("#5A4232")
                strokePaint.strokeWidth = 3f
                canvas.drawPath(p, strokePaint)
                fillPaint.color = Color.parseColor("#F5C364")
                canvas.drawCircle(0f, topY - size * 0.15f, size * 0.032f, fillPaint)
            }
            wornOutfit.head == 2 -> {
                fillPaint.color = Color.parseColor("#E88578")
                canvas.drawCircle(-size * 0.06f, topY + size * 0.04f, size * 0.048f, fillPaint)
                canvas.drawCircle(size * 0.06f, topY + size * 0.04f, size * 0.048f, fillPaint)
                fillPaint.color = Color.parseColor("#F4C462")
                canvas.drawCircle(0f, topY + size * 0.04f, size * 0.026f, fillPaint)
            }
            wornOutfit.head == 3 -> {
                val crown = Path().apply {
                    moveTo(-size * 0.12f, topY + size * 0.05f)
                    lineTo(-size * 0.10f, topY - size * 0.08f)
                    lineTo(-size * 0.04f, topY - size * 0.02f)
                    lineTo(0f, topY - size * 0.11f)
                    lineTo(size * 0.04f, topY - size * 0.02f)
                    lineTo(size * 0.10f, topY - size * 0.08f)
                    lineTo(size * 0.12f, topY + size * 0.05f)
                    close()
                }
                fillPaint.color = Color.parseColor("#F4C059")
                canvas.drawPath(crown, fillPaint)
                strokePaint.color = Color.parseColor("#6D4F33")
                strokePaint.strokeWidth = 3f
                canvas.drawPath(crown, strokePaint)
            }
            wornOutfit.head == 4 -> {
                fillPaint.color = Color.parseColor("#F4C059")
                val fx = size * 0.16f
                val fy = topY + size * 0.07f
                for (i in 0 until 8) {
                    val a = i * PI / 4.0
                    canvas.drawCircle(fx + cos(a).toFloat() * size * 0.045f, fy + sin(a).toFloat() * size * 0.045f, size * 0.022f, fillPaint)
                }
                fillPaint.color = Color.parseColor("#E37D6F")
                canvas.drawCircle(fx, fy, size * 0.028f, fillPaint)
            }
        }
        // 颈部配饰：暖围巾 / 小领结 / 荣誉奖牌
        when (wornOutfit.neck) {
            1 -> {
                fillPaint.color = Color.parseColor("#E37D6F")
                canvas.drawRoundRect(
                    RectF(-size * 0.19f, neckY - size * 0.03f, size * 0.19f, neckY + size * 0.045f),
                    size * 0.03f, size * 0.03f, fillPaint
                )
            }
            2 -> {
                fillPaint.color = Color.parseColor("#6AA4CF")
                canvas.drawCircle(-size * 0.045f, neckY, size * 0.032f, fillPaint)
                canvas.drawCircle(size * 0.045f, neckY, size * 0.032f, fillPaint)
                fillPaint.color = Color.parseColor("#F4C059")
                canvas.drawCircle(0f, neckY, size * 0.02f, fillPaint)
            }
            3 -> {
                fillPaint.color = Color.parseColor("#F4C059")
                canvas.drawCircle(0f, neckY + size * 0.02f, size * 0.042f, fillPaint)
                strokePaint.color = Color.parseColor("#7A5835")
                strokePaint.strokeWidth = 2.5f
                canvas.drawCircle(0f, neckY + size * 0.02f, size * 0.042f, strokePaint)
            }
        }
    }

    private fun drawFloatingHearts(canvas: Canvas, cx: Float, cy: Float) {
        val it = hearts.iterator()
        while (it.hasNext()) {
            val ht = it.next()
            ht.x += ht.vx + sin(tick * 2f + ht.size) * 0.7f
            ht.y += ht.vy
            ht.life -= 0.014f
            if (ht.life <= 0f) {
                it.remove()
            } else {
                val px = cx + ht.x
                val py = cy + ht.y
                val s = ht.size * (0.7f + ht.life * 0.35f)
                fillPaint.color = ht.color
                fillPaint.alpha = (ht.life * 235).toInt().coerceIn(0, 255)
                drawVectorHeart(canvas, px, py, s)
            }
        }
        fillPaint.alpha = 255
    }

    private fun drawVectorHeart(canvas: Canvas, x: Float, y: Float, s: Float) {
        heartPath.reset()
        heartPath.moveTo(x, y + s * 0.35f)
        heartPath.cubicTo(x - s * 0.9f, y - s * 0.2f, x - s * 0.55f, y - s * 0.95f, x, y - s * 0.32f)
        heartPath.cubicTo(x + s * 0.55f, y - s * 0.95f, x + s * 0.9f, y - s * 0.2f, x, y + s * 0.35f)
        heartPath.close()
        canvas.drawPath(heartPath, fillPaint)
    }

    private fun drawSoapBubbles(canvas: Canvas, cx: Float, cy: Float) {
        val it = soapBubbles.iterator()
        while (it.hasNext()) {
            val b = it.next()
            b.y += b.vy
            b.x += sin(tick * 2.2f + b.phase) * 1.4f
            b.alpha -= 0.008f
            if (b.alpha <= 0f) {
                it.remove()
            } else {
                val bx = cx + b.x
                val by = cy + b.y
                val a = (b.alpha * 190).toInt().coerceIn(0, 255)
                fillPaint.color = Color.argb((a * 0.35f).toInt(), 205, 240, 255)
                canvas.drawCircle(bx, by, b.radius, fillPaint)
                strokePaint.color = Color.argb(a, 255, 255, 255)
                strokePaint.strokeWidth = 3f
                canvas.drawCircle(bx, by, b.radius, strokePaint)
                // 泡泡虹彩高光点
                fillPaint.color = Color.argb((a * 0.85f).toInt(), 255, 255, 255)
                canvas.drawCircle(bx - b.radius * 0.32f, by - b.radius * 0.32f, b.radius * 0.22f, fillPaint)
            }
        }
    }
}
