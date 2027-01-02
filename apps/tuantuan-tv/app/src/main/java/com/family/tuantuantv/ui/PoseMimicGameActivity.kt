package com.family.tuantuantv.ui

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.RectF
import android.media.AudioManager
import android.os.Bundle
import android.os.SystemClock
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.view.PreviewView
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.vision.CameraVisionEngine
import com.family.tuantuantv.vision.GestureAndPositionDetector
import com.family.tuantuantv.vision.GestureTrigger
import com.family.tuantuantv.vision.MimicPose
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.PoseMimicEvaluator
import com.family.tuantuantv.vision.TrackedPerson
import com.family.tuantuantv.vision.VisionFrameResult
import com.family.tuantuantv.vision.VisionMode
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

/**
 * V5.0 全新第 3 款早教全身大运动游戏——「动物模仿秀（做体操）」：
 * - 6 套 3 岁友好全身伸展与平衡动作（长颈鹿、小飞机、摘星星、小企鹅、大象拍头、超人大风车）；
 * - 100% 身高尺度无关评判 + Ready-Gate 举手报到 + 3.5s 离场温柔暂停 + 漏桶容错保持环 + 满屏水彩礼花！
 */
class PoseMimicGameActivity : AppCompatActivity(),
    CameraVisionEngine.Listener,
    VoiceAssistantEngine.Listener {

    private data class Spark(var x: Float, var y: Float, var vx: Float, var vy: Float, val color: Int, var life: Float, var size: Float)

    private inner class MimicCanvasOverlay(ctx: Context) : View(ctx) {
        @Volatile var readyLobbyActive: Boolean = true
        @Volatile var readyJoinedCount: Int = 0
        @Volatile var readyRequiredCount: Int = 1
        @Volatile var playerMissingPaused: Boolean = false
        @Volatile var currentPose: MimicPose = MimicPose.GIRAFFE_REACH
        @Volatile var poseBitmap: Bitmap? = null
        @Volatile var holdProgress: Float = 0f
        @Volatile var celebrating: Boolean = false
        @Volatile var persons: List<TrackedPerson> = emptyList()
        @Volatile var imgW: Int = 320
        @Volatile var imgH: Int = 240

        private var tick = 0f
        private val displayRect = RectF()
        private val sparks = mutableListOf<Spark>()
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
        private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
        }
        private val dashedPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
        }
        private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textAlign = Paint.Align.CENTER
            isFakeBoldText = true
        }
        private val playerColors = intArrayOf(
            Color.parseColor("#EFA94A"),
            Color.parseColor("#E37D6F"),
            Color.parseColor("#6AA4CF")
        )
        private val cardRect = RectF()
        private val ringRect = RectF()
        private val imgRect = RectF()

        fun triggerConfetti() {
            val cx = width * 0.5f
            val cy = height * 0.45f
            val cols = intArrayOf(DesignTokens.WARM_YELLOW, DesignTokens.BRAND_GREEN, DesignTokens.CORAL_PEACH, DesignTokens.SKY_BLUE, Color.WHITE)
            for (i in 0 until 36) {
                val ang = (i / 36.0) * PI * 2.0 + Random.nextDouble(-0.15, 0.15)
                val spd = Random.nextFloat() * 14f + 6f
                sparks.add(Spark(cx, cy, (cos(ang) * spd).toFloat(), (sin(ang) * spd).toFloat() - 5f, cols[i % cols.size], 1f, Random.nextFloat() * 9f + 7f))
            }
            postInvalidateOnAnimation()
        }

        private fun updateDisplayRect() {
            val vw = width.toFloat(); val vh = height.toFloat()
            if (vw <= 0f || vh <= 0f) return
            val vr = vw / vh; val ir = imgW.toFloat() / imgH.toFloat()
            if (ir > vr) {
                val dw = vh * ir
                displayRect.set((vw - dw) / 2f, 0f, (vw + dw) / 2f, vh)
            } else {
                val dh = vw / ir
                displayRect.set(0f, (vh - dh) / 2f, vw, (vh + dh) / 2f)
            }
        }

        override fun performClick(): Boolean {
            super.performClick()
            return true
        }

        override fun onTouchEvent(event: MotionEvent): Boolean {
            if (event.action == MotionEvent.ACTION_DOWN) {
                performClick()
                updateDisplayRect()
                if (displayRect.width() > 1f && displayRect.height() > 1f) {
                    val nx = ((event.x - displayRect.left) / displayRect.width()).coerceIn(0f, 1f)
                    val ny = ((event.y - displayRect.top) / displayRect.height()).coerceIn(0f, 1f)
                    val picked = multiTracker.selectAtScreenNorm(nx, ny, app.config.mirrorCamera)
                    if (picked != null) {
                        app.voicePlayer.playConfirm()
                        if (multiTracker.readyLobbyActive && multiTracker.isReadyLobbyComplete()) {
                            completeReadyLobbyAndStart(SystemClock.uptimeMillis(), announceLocked = true)
                        }
                        return true
                    }
                }
            }
            return super.onTouchEvent(event)
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            updateDisplayRect()
            tick += 0.065f
            val d = resources.displayMetrics.density
            val accent = try { Color.parseColor(currentPose.accentHex) } catch (_: Exception) { DesignTokens.WARM_YELLOW }

            // 温暖边框光晕
            strokePaint.color = if (celebrating) DesignTokens.WARM_YELLOW else accent
            strokePaint.alpha = (150 + sin(tick * 2.4f) * 40).toInt().coerceIn(80, 220)
            strokePaint.strokeWidth = 16f * d
            canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), strokePaint)
            strokePaint.alpha = 255

            if (readyLobbyActive) {
                drawReadyLobby(canvas, d)
                postInvalidateOnAnimation()
                return
            }

            // 右上漂浮「动物示范水彩卡片 + 发光保持进度环」
            val cardW = 228f * d
            val cardH = 264f * d
            val right = width - 26f * d
            val left = right - cardW
            val top = 86f * d
            cardRect.set(left, top, right, top + cardH)
            fillPaint.color = Color.parseColor("#ECFFFDF7")
            canvas.drawRoundRect(cardRect, 28f * d, 28f * d, fillPaint)
            strokePaint.color = if (celebrating) DesignTokens.BRAND_GREEN else accent
            strokePaint.strokeWidth = 3.5f * d
            canvas.drawRoundRect(cardRect, 28f * d, 28f * d, strokePaint)

            val cx = left + cardW / 2f
            val imgCy = top + 102f * d
            val ringR = 66f * d
            // 环底槽
            strokePaint.color = Color.parseColor("#30423125")
            strokePaint.strokeWidth = 8f * d
            canvas.drawCircle(cx, imgCy, ringR, strokePaint)
            // 发光保持进度环
            if (holdProgress > 0.01f) {
                strokePaint.color = if (celebrating) DesignTokens.WARM_YELLOW else DesignTokens.BRAND_GREEN
                strokePaint.strokeWidth = 9f * d
                ringRect.set(cx - ringR, imgCy - ringR, cx + ringR, imgCy + ringR)
                canvas.drawArc(ringRect, -90f, 360f * holdProgress.coerceIn(0f, 1f), false, strokePaint)
            }
            poseBitmap?.let { bmp ->
                val imgR = 48f * d
                imgRect.set(cx - imgR, imgCy - imgR, cx + imgR, imgCy + imgR)
                canvas.drawBitmap(bmp, null, imgRect, null)
            }

            textPaint.color = DesignTokens.INK_COCOA
            textPaint.textSize = 20f * d
            canvas.drawText(currentPose.title, cx, top + 204f * d, textPaint)
            textPaint.color = DesignTokens.BRAND_GREEN
            textPaint.textSize = 14f * d
            canvas.drawText(currentPose.subtitle, cx, top + 234f * d, textPaint)

            // 活跃玩家头顶标签（多人同框防干扰）
            val mirror = app.config.mirrorCamera
            for (p in persons) {
                if (persons.size > 1 || multiTracker.mode != PlayerSelectMode.LOCK_ONE) {
                    val sx = displayRect.left + (if (mirror) 1f - p.headX else p.headX) * displayRect.width()
                    val sy = (displayRect.top + p.headY * displayRect.height() - 44f * d).coerceIn(76f * d, height - 96f * d)
                    val label = if (p.isActive) "★ 玩家${p.colorSlot + 1}" else "旁观 · 点我切换"
                    val bg = if (p.isActive) playerColors[p.colorSlot.coerceIn(0, 2)] else Color.parseColor("#B8FFFBF2")
                    val fg = if (p.isActive) Color.WHITE else DesignTokens.MUTED_COCOA
                    drawBadge(canvas, sx, sy, label, bg, fg, d)
                }
            }

            if (playerMissingPaused) {
                drawCenterNotice(canvas, d, "咦，团团找不到圆圆啦！", "快回到画面中间，一起学小动物做体操吧~", 0.48f)
            }

            // 礼花粒子
            val it = sparks.iterator()
            while (it.hasNext()) {
                val s = it.next()
                s.x += s.vx; s.y += s.vy; s.vy += 0.38f; s.life -= 0.03f
                if (s.life <= 0f) it.remove() else {
                    fillPaint.color = s.color
                    fillPaint.alpha = (s.life * 245).toInt().coerceIn(0, 255)
                    canvas.drawCircle(s.x, s.y, s.size * s.life, fillPaint)
                }
            }
            fillPaint.alpha = 255

            postInvalidateOnAnimation()
        }

        private fun drawReadyLobby(canvas: Canvas, d: Float) {
            val title = if (readyRequiredCount >= 2) {
                "动物模仿秀双人报到（$readyJoinedCount/$readyRequiredCount）"
            } else {
                "动物模仿秀报到：请站到框里举起一只小手！"
            }
            // V34.3 提示卡下移留出顶部按钮栏 18dp 净空，收窄宽度 0.48f 留出右侧预告卡 36dp 净空
            val noticeH = 78f * d
            val cardTop = maxOf(height * 0.185f, 102f * d)
            val cy = cardTop + noticeH / 2f
            drawCenterNotice(
                canvas, d, title,
                "举手 1 秒锁定主角 · 也可点画面或右下角「直接开始」",
                yRatio = cy / height.coerceAtLeast(1),
                cardHeightDp = 78f,
                cardWidthRatio = 0.48f
            )

            val boxTop = cardTop + noticeH + 16f * d
            val standBox = RectF(width * 0.24f, boxTop, width * 0.76f, height - 86f * d)
            fillPaint.color = Color.parseColor("#24FFFBF2")
            canvas.drawRoundRect(standBox, 36f * d, 36f * d, fillPaint)
            dashedPaint.color = DesignTokens.WARM_YELLOW
            dashedPaint.strokeWidth = 4.5f * d
            dashedPaint.pathEffect = DashPathEffect(floatArrayOf(18f * d, 12f * d), tick * 12f)
            canvas.drawRoundRect(standBox, 36f * d, 36f * d, dashedPaint)

            // 报到页右上角预热首动作示范卡片，不再空屏
            val cardW = 190f * d
            val cardH = 224f * d
            val right = width - 24f * d
            val left = right - cardW
            val top = 90f * d
            cardRect.set(left, top, right, top + cardH)
            fillPaint.color = Color.parseColor("#ECFFFDF7")
            canvas.drawRoundRect(cardRect, 24f * d, 24f * d, fillPaint)
            strokePaint.color = DesignTokens.WARM_YELLOW
            strokePaint.strokeWidth = 2.8f * d
            canvas.drawRoundRect(cardRect, 24f * d, 24f * d, strokePaint)
            val cx = left + cardW / 2f
            val imgCy = top + 84f * d
            poseBitmap?.let { bmp ->
                val imgR = 46f * d
                imgRect.set(cx - imgR, imgCy - imgR, cx + imgR, imgCy + imgR)
                canvas.drawBitmap(bmp, null, imgRect, null)
            }
            textPaint.color = DesignTokens.MUTED_COCOA
            textPaint.textSize = 12.5f * d
            canvas.drawText("第一个动作预告", cx, top + 152f * d, textPaint)
            textPaint.color = DesignTokens.INK_COCOA
            textPaint.textSize = 18f * d
            canvas.drawText(currentPose.title, cx, top + 180f * d, textPaint)
            textPaint.color = DesignTokens.BRAND_GREEN
            textPaint.textSize = 12.5f * d
            canvas.drawText(currentPose.subtitle, cx, top + 204f * d, textPaint)

            val mirror = app.config.mirrorCamera
            for (p in persons) {
                val sx = displayRect.left + (if (mirror) 1f - p.headX else p.headX) * displayRect.width()
                val sy = (displayRect.top + p.headY * displayRect.height() - 44f * d).coerceIn(136f * d, height - 104f * d)
                if (p.isActive) {
                    drawBadge(canvas, sx, sy, "✓ 玩家${p.colorSlot + 1} 已就位！", playerColors[p.colorSlot.coerceIn(0, 2)], Color.WHITE, d)
                } else if (p.claimProgress > 0.02f) {
                    drawBadge(canvas, sx, sy, "举手报到中…", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA, d)
                    strokePaint.color = DesignTokens.BRAND_GREEN
                    strokePaint.strokeWidth = 5.5f * d
                    val rr = 34f * d
                    canvas.drawArc(RectF(sx - rr, sy - rr, sx + rr, sy + rr), -90f, 360f * p.claimProgress, false, strokePaint)
                } else {
                    drawBadge(canvas, sx, sy, "举手加入 · 或点我", Color.parseColor("#DCFFFDF7"), DesignTokens.INK_COCOA, d)
                }
            }
        }

        private fun drawBadge(canvas: Canvas, sx: Float, sy: Float, label: String, bg: Int, fg: Int, d: Float) {
            textPaint.textSize = 14f * d
            val boxW = textPaint.measureText(label) + 28f * d
            val boxH = 28f * d
            val r = RectF(sx - boxW / 2f, sy - boxH / 2f, sx + boxW / 2f, sy + boxH / 2f)
            fillPaint.color = bg
            canvas.drawRoundRect(r, boxH / 2f, boxH / 2f, fillPaint)
            strokePaint.color = Color.WHITE
            strokePaint.strokeWidth = 1.8f * d
            canvas.drawRoundRect(r, boxH / 2f, boxH / 2f, strokePaint)
            textPaint.color = fg
            canvas.drawText(label, sx, sy + 5f * d, textPaint)
        }

        private fun drawCenterNotice(
            canvas: Canvas,
            d: Float,
            title: String,
            subtitle: String,
            yRatio: Float,
            cardHeightDp: Float = 98f,
            cardWidthRatio: Float = 0.56f
        ) {
            val cardW = width * cardWidthRatio; val cardH = cardHeightDp * d; val cy = height * yRatio
            val box = RectF((width - cardW) / 2f, cy - cardH / 2f, (width + cardW) / 2f, cy + cardH / 2f)
            fillPaint.color = Color.parseColor("#ECFFFDF7")
            canvas.drawRoundRect(box, 30f * d, 30f * d, fillPaint)
            strokePaint.color = DesignTokens.WARM_YELLOW
            strokePaint.strokeWidth = 3f * d
            canvas.drawRoundRect(box, 30f * d, 30f * d, strokePaint)
            val compact = cardHeightDp <= 82f
            textPaint.color = DesignTokens.INK_COCOA; textPaint.textSize = (if (compact) 19f else 22f) * d
            canvas.drawText(title, width * 0.5f, cy - (if (compact) 7f else 6f) * d, textPaint)
            textPaint.color = DesignTokens.BRAND_GREEN; textPaint.textSize = (if (compact) 13.5f else 15f) * d
            canvas.drawText(subtitle, width * 0.5f, cy + (if (compact) 19f else 23f) * d, textPaint)
        }
    }

    private lateinit var app: TuantuanApp
    private lateinit var previewView: PreviewView
    private lateinit var overlay: MimicCanvasOverlay
    private lateinit var tvPromptBanner: TextView
    private lateinit var tvStars: TextView
    private lateinit var btnModeToggle: TextView
    private lateinit var btnSkipReady: TextView
    private lateinit var miniAvatar: TuantuanAvatarView
    private lateinit var voiceHudBar: GlobalVoiceHudBar

    private val poseQueue = MimicPose.entries.toList()
    private var poseIndex = 0
    @Volatile private var holdAccumMs = 0L
    private val holdTargetMs = 1150L
    private var lastFrameMs = 0L
    @Volatile private var isCelebrating = false
    @Volatile private var isMissingPaused = false
    @Volatile private var roundGen = 0
    private val mainHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var celebrateFallbackRunnable: Runnable? = null
    private var startRoundFallbackRunnable: Runnable? = null
    private val bitmapCache = mutableMapOf<String, Bitmap>()

    private lateinit var visionEngine: CameraVisionEngine
    private val multiTracker = MultiPlayerTracker()
    private val gesture = GestureAndPositionDetector(zoneCount = 3)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        multiTracker.setMode(if (app.config.twoPlayerSport) PlayerSelectMode.LOCK_TWO else PlayerSelectMode.LOCK_ONE)
        visionEngine = CameraVisionEngine(this).apply { setListener(this@PoseMimicGameActivity) }

        buildUi()
        enterReadyLobby(announce = true)
    }

    private fun buildUi() {
        val root = FrameLayout(this).apply { setBackgroundColor(DesignTokens.BG_CREAM) }

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            scaleX = if (app.config.mirrorCamera) -1f else 1f
            alpha = 0f
        }
        // V34.2 未真实出流前保持透明以露出温暖奶油底色，彻底告别黑底屏
        previewView.previewStreamState.observe(this) { state ->
            if (state == PreviewView.StreamState.STREAMING) {
                previewView.animate().alpha(1f).setDuration(220L).start()
            } else {
                previewView.animate().cancel()
                previewView.alpha = 0f
            }
        }
        root.addView(previewView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        overlay = MimicCanvasOverlay(this)
        root.addView(overlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(22f), dp(40f), dp(22f), dp(6f))
        }
        topBar.addView(makePill("◀ 回树屋", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() })
        topBar.addView(makePill("拍拍乐", DesignTokens.BRAND_GREEN, Color.WHITE) {
            startActivity(Intent(this, PopGameActivity::class.java)); finish()
        })
        topBar.addView(makePill("木头人", DesignTokens.LAVENDER, Color.WHITE) {
            startActivity(Intent(this, RedLightGameActivity::class.java)); finish()
        })

        btnModeToggle = makePill(multiTracker.mode.label, DesignTokens.SKY_BLUE, Color.WHITE) {
            val next = if (multiTracker.mode == PlayerSelectMode.LOCK_ONE) PlayerSelectMode.LOCK_TWO else PlayerSelectMode.LOCK_ONE
            multiTracker.setMode(next)
            btnModeToggle.text = next.label
            enterReadyLobby(announce = true)
        }
        topBar.addView(btnModeToggle)
        topBar.addView(makePill("重新选人", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            enterReadyLobby(announce = true)
        })
        topBar.addView(makePill("换个动作", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
            if (!multiTracker.readyLobbyActive && !isCelebrating) {
                poseIndex = (poseIndex + 1) % poseQueue.size
                beginPoseRound()
            }
        })
        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        tvStars = TextView(this).apply {
            text = "★ 0/${poseQueue.size}"
            textSize = 18f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@PoseMimicGameActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1.5f)
            setPadding(dp(16f), dp(8f), dp(16f), dp(8f))
        }
        topBar.addView(tvStars)
        root.addView(topBar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP
        ))

        tvPromptBanner = TextView(this).apply {
            text = "动物模仿秀：站进框里举起小手报到吧！"
            textSize = 17.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@PoseMimicGameActivity, Color.parseColor("#F0FFFDF7"), DesignTokens.WOOD_BORDER, 1.5f, 22f)
            setPadding(dp(22f), dp(8f), dp(22f), dp(8f))
            maxWidth = dp(540f)
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
            elevation = 8f
        }
        root.addView(tvPromptBanner, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(18f) })

        btnSkipReady = makePill("直接开始 ▶", DesignTokens.BRAND_GREEN, Color.WHITE) {
            completeReadyLobbyAndStart(SystemClock.uptimeMillis(), announceLocked = false)
        }.apply {
            textSize = 16.5f
            setPadding(dp(20f), dp(10f), dp(20f), dp(10f))
            elevation = 8f
        }
        root.addView(btnSkipReady, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.END
        ).apply { setMargins(0, 0, dp(22f), dp(18f)) })

        val avatarFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@PoseMimicGameActivity, true, DesignTokens.WOOD_BORDER, 22f)
            elevation = 8f
            setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
        }
        miniAvatar = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.86f
            wornOutfit = app.store.state.worn
            isFocusable = false
            isFocusableInTouchMode = false
        }
        avatarFrame.addView(miniAvatar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(avatarFrame, FrameLayout.LayoutParams(dp(104f), dp(104f), Gravity.BOTTOM or Gravity.START).apply {
            setMargins(dp(20f), 0, 0, dp(16f))
        })
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
    }

    private fun makePill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        textSize = 15f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(this@PoseMimicGameActivity, bg)
        setPadding(dp(13f), dp(7f), dp(13f), dp(7f))
        isFocusable = true
        isClickable = true
        layoutParams = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(7f) }
        setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
        setOnClickListener {
            app.voicePlayer.playConfirm()
            onClick()
        }
    }

    private fun enterReadyLobby(announce: Boolean) {
        roundGen++
        celebrateFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        celebrateFallbackRunnable = null
        startRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        startRoundFallbackRunnable = null
        val now = SystemClock.uptimeMillis()
        isMissingPaused = false
        isCelebrating = false
        poseIndex = 0
        holdAccumMs = 0L
        multiTracker.beginReadyLobby(now)

        overlay.readyLobbyActive = true
        overlay.readyJoinedCount = 0
        overlay.readyRequiredCount = multiTracker.requiredReadyCount()
        overlay.playerMissingPaused = false
        if (poseQueue.isNotEmpty()) {
            overlay.currentPose = poseQueue[0]
            overlay.poseBitmap = loadCardBmp(poseQueue[0].cardAsset)
        }
        btnSkipReady.visibility = View.VISIBLE
        btnSkipReady.requestFocus()
        tvStars.text = "★ 0/${poseQueue.size}"
        tvPromptBanner.text = "动物模仿秀：站进框里举起小手，或点「直接开始」"
        if (announce) {
            app.voiceOrchestrator.speak(R.raw.v_mimic_intro, VoicePriority.GAME_CUE, cooldownKey = "mimic_intro", cooldownMs = 3000L)
        }
    }

    private fun completeReadyLobbyAndStart(nowMs: Long, announceLocked: Boolean) {
        multiTracker.finishReadyLobby(nowMs)
        overlay.readyLobbyActive = false
        overlay.playerMissingPaused = false
        isMissingPaused = false
        btnSkipReady.visibility = View.GONE
        btnModeToggle.requestFocus()
        if (announceLocked) {
            app.voicePlayer.playCelebrate()
            miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 1.6f, heartsCount = 3)
            val myGen = ++roundGen
            val startOnce = java.util.concurrent.atomic.AtomicBoolean(false)
            val goRound: () -> Unit = {
                if (startOnce.compareAndSet(false, true)) {
                    runOnUiThread { if (!isFinishing && !isDestroyed && myGen == roundGen) beginPoseRound() }
                }
            }
            startRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
            startRoundFallbackRunnable = Runnable { goRound() }.also { mainHandler.postDelayed(it, 3500L) }
            app.voiceOrchestrator.speak(R.raw.v_player_locked, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
                goRound()
            }
        } else {
            beginPoseRound()
        }
    }

    private fun beginPoseRound() {
        roundGen++
        celebrateFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        celebrateFallbackRunnable = null
        startRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        startRoundFallbackRunnable = null
        isCelebrating = false
        holdAccumMs = 0L
        val pose = poseQueue[poseIndex % poseQueue.size]
        overlay.currentPose = pose
        overlay.poseBitmap = loadCardBmp(pose.cardAsset)
        overlay.holdProgress = 0f
        overlay.celebrating = false
        tvPromptBanner.text = "模仿「${pose.title}」：${pose.subtitle}"
        miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.2f)

        val resId = when (pose) {
            MimicPose.GIRAFFE_REACH -> R.raw.v_mimic_giraffe
            MimicPose.AIRPLANE_T -> R.raw.v_mimic_airplane
            MimicPose.ONE_HAND_STAR -> R.raw.v_mimic_onehand
            MimicPose.PENGUIN_TILT -> R.raw.v_mimic_penguin
            MimicPose.ELEPHANT_HEAD -> R.raw.v_mimic_elephant
            MimicPose.SUPER_CHEER_V -> R.raw.v_mimic_cheer
        }
        app.voiceOrchestrator.speak(resId, VoicePriority.INTERACTIVE)
    }

    private fun onPoseMatched() {
        if (isCelebrating) return
        isCelebrating = true
        overlay.celebrating = true
        overlay.holdProgress = 1f
        overlay.triggerConfetti()

        val doneCount = poseIndex + 1
        tvStars.text = "★ $doneCount/${poseQueue.size}"
        tvPromptBanner.text = "太像啦！「${poseQueue[poseIndex].title}」模仿大成功！★"
        miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.4f, heartsCount = 4)
        app.voicePlayer.playCelebrate()

        val praiseRes = when {
            doneCount >= poseQueue.size -> R.raw.v_praise_5
            doneCount == poseQueue.size / 2 -> R.raw.v_game_halfway
            else -> intArrayOf(R.raw.v_praise_1, R.raw.v_praise_2, R.raw.v_praise_3, R.raw.v_praise_4)[poseIndex % 4]
        }
        val myGen = ++roundGen
        val advanceOnce = java.util.concurrent.atomic.AtomicBoolean(false)
        val proceedNext: () -> Unit = {
            if (advanceOnce.compareAndSet(false, true)) {
                runOnUiThread {
                    if (isFinishing || isDestroyed || myGen != roundGen) return@runOnUiThread
                    if (doneCount >= poseQueue.size) {
                        app.store.recordGameCompleted("pose_mimic", poseQueue.size)
                        val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                            AiLessonType.MOTION_SPORT,
                            app.store.state.childName
                        )
                        if (guidedHandoff != null) {
                            LessonCompleteBridgeDialog.show(this, app, guidedHandoff) {
                                if (!isFinishing && !isDestroyed) {
                                    poseIndex = 0
                                    tvStars.text = "★ 0/${poseQueue.size}"
                                    beginPoseRound()
                                }
                            }
                            return@runOnUiThread
                        }
                        poseIndex = 0
                        tvStars.text = "★ 0/${poseQueue.size}"
                        beginPoseRound()
                    } else {
                        poseIndex++
                        beginPoseRound()
                    }
                }
            }
        }
        celebrateFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        celebrateFallbackRunnable = Runnable { proceedNext() }.also {
            mainHandler.postDelayed(it, 4200L)
        }
        app.voiceOrchestrator.speak(praiseRes, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
            proceedNext()
        }
    }

    private fun loadCardBmp(assetPath: String): Bitmap? {
        bitmapCache[assetPath]?.let { return it }
        return try {
            assets.open(assetPath).use { BitmapFactory.decodeStream(it) }?.also { bitmapCache[assetPath] = it }
        } catch (_: Exception) {
            null
        }
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        val focused = currentFocus ?: window.decorView.findFocus()
        if (multiTracker.readyLobbyActive &&
            (keyCode == KeyEvent.KEYCODE_DPAD_CENTER || keyCode == KeyEvent.KEYCODE_ENTER) &&
            (focused == null || focused === btnSkipReady)
        ) {
            app.voicePlayer.playConfirm()
            completeReadyLobbyAndStart(SystemClock.uptimeMillis(), announceLocked = false)
            return true
        }
        return super.onKeyDown(keyCode, event)
    }

    override fun onResume() {
        super.onResume()
        visionEngine.start(this, VisionMode.SPORT_DUO, previewView)
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.setMotionGameMode(true)
            app.voiceAssistant.start()
        }
        // V34.0 若切到后台时处于庆祝态，切回自动进入下一个动作避免卡死
        if (isCelebrating && !multiTracker.readyLobbyActive) {
            poseIndex = (poseIndex + 1) % poseQueue.size
            beginPoseRound()
        }
    }

    override fun onPause() {
        super.onPause()
        roundGen++
        celebrateFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        celebrateFallbackRunnable = null
        startRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        startRoundFallbackRunnable = null
        mainHandler.removeCallbacksAndMessages(null)
        visionEngine.stop()
        app.voiceAssistant.setMotionGameMode(false)
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        visionEngine.release()
    }

    override fun onVisionFrame(frame: VisionFrameResult) {
        val now = SystemClock.uptimeMillis()
        val dt = if (lastFrameMs > 0L) (now - lastFrameMs).coerceIn(16L, 250L) else 60L
        lastFrameMs = now

        val persons = multiTracker.update(frame.poses, now)
        overlay.persons = persons
        overlay.imgW = frame.inputWidth
        overlay.imgH = frame.inputHeight

        if (multiTracker.readyLobbyActive) {
            overlay.readyJoinedCount = multiTracker.joinedReadyCount()
            overlay.readyRequiredCount = multiTracker.requiredReadyCount()
            if (multiTracker.isReadyLobbyComplete()) {
                runOnUiThread {
                    if (multiTracker.readyLobbyActive) completeReadyLobbyAndStart(now, announceLocked = true)
                }
            }
            return
        }

        val activePlayers = persons.filter { it.isActive }
        // V32.0 移除 BOTH_HANDS_EXIT：长颈鹿摘叶子/超人大风车本来就需要举高双手，防止宝宝做动作被误踢出！

        val missingMs = multiTracker.activePlayerMissingMs(now)
        if (missingMs >= 3500L && !isMissingPaused && !isCelebrating) {
            isMissingPaused = true
            overlay.playerMissingPaused = true
            runOnUiThread {
                app.voiceOrchestrator.speak(R.raw.v_player_lost, VoicePriority.GAME_CUE, cooldownKey = "player_lost", cooldownMs = 7000L)
            }
            return
        } else if (missingMs < 1000L && isMissingPaused) {
            isMissingPaused = false
            overlay.playerMissingPaused = false
        }

        if (isMissingPaused || isCelebrating || activePlayers.isEmpty()) return

        val pose = poseQueue[poseIndex % poseQueue.size]
        val aspect = if (frame.inputHeight > 0) frame.inputWidth.toFloat() / frame.inputHeight.toFloat() else (16f / 9f)
        val bestMatch = activePlayers.maxOf { PoseMimicEvaluator.evaluate(pose, it.landmarks, aspect) }
        if (bestMatch >= 0.72f) {
            holdAccumMs += dt
        } else {
            // 宽容漏桶缓降，小宝宝重心晃一下也不会前功尽弃
            holdAccumMs = (holdAccumMs - (dt * 0.45f).toLong()).coerceAtLeast(0L)
        }
        val prog = (holdAccumMs.toFloat() / holdTargetMs).coerceIn(0f, 1f)
        runOnUiThread {
            overlay.holdProgress = prog
            if (holdAccumMs >= holdTargetMs && !isCelebrating) {
                onPoseMatched()
            }
        }
    }

    override fun onVisionStatus(available: Boolean, message: String) {
        if (!available) runOnUiThread { tvPromptBanner.text = message }
    }
    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread { voiceHudBar.renderState(state) }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app)
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        if (text.contains("直接开始")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                if (multiTracker.readyLobbyActive) completeReadyLobbyAndStart(SystemClock.uptimeMillis(), announceLocked = false)
            }
            return
        }
        if (text.contains("暂停")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                isMissingPaused = true
                tvPromptBanner.text = "已暂停模仿秀，说「继续」就回来哦~"
            }
            return
        }
        if (text.contains("继续")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                isMissingPaused = false
                if (!multiTracker.readyLobbyActive && !isCelebrating) tvPromptBanner.text = "模仿「${poseQueue[poseIndex % poseQueue.size].title}」"
            }
            return
        }
        if (text.contains("下一个") || text.contains("换一个") || text.contains("换个动作")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                if (!multiTracker.readyLobbyActive) {
                    poseIndex = (poseIndex + 1) % poseQueue.size
                    beginPoseRound()
                }
            }
            return
        }
        val action = VoiceIntentParser.parse(text, emptyList(), inReaderScene = false)
        runOnUiThread {
            if (action == null) {
                VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, null)
                return@runOnUiThread
            }
            voiceHudBar.flashHeard(text)
            when (action) {
                AppAction.GoTreehouse, AppAction.NavigateBack -> finish()
                AppAction.SwitchBatch -> if (!multiTracker.readyLobbyActive) {
                    poseIndex = (poseIndex + 1) % poseQueue.size
                    beginPoseRound()
                }
                AppAction.StartRedLightGame -> { startActivity(Intent(this, RedLightGameActivity::class.java)); finish() }
                is AppAction.StartPopGame -> { startActivity(Intent(this, PopGameActivity::class.java)); finish() }
                AppAction.GoSleepDiary -> { startActivity(Intent(this, BedtimeDiaryActivity::class.java)); finish() }
                is AppAction.VolumeDelta -> {
                    val am = getSystemService(Context.AUDIO_SERVICE) as? AudioManager
                    val dir = if (action.deltaSteps >= 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER
                    am?.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, AudioManager.FLAG_SHOW_UI)
                }
                else -> AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)
            }
        }
    }
}
