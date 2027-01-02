package com.family.tuantuantv.ui

import android.content.Context
import android.content.Intent
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.RectF
import android.media.AudioManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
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
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.TrackedPerson
import com.family.tuantuantv.vision.VisionFrameResult
import com.family.tuantuantv.vision.VisionMode
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState
import kotlin.math.sin

/**
 * V3.0 水彩绘本风「123 木头人」体感互动屋：
 * - Ready-Gate 报到仪式：站进画面中央举手 0.7s（或灵犀点选 / 点「直接开始」）锁定主角，旁观大人走动绝不误判；
 * - 四拍亲子节奏：绿灯欢快木琴蹦跳(5s) → 黄灯「预备一二三！」(1.3s) → 红灯小雕像定格(2.4s) → 金星礼花过关；
 * - 温柔防挫败纠偏：轻微晃动仅轻柔回退少量进度并轻声鼓励（4.5s 冷却），离场超 3.5s 自动暂停并呼唤圆圆归队。
 */
class RedLightGameActivity : AppCompatActivity(),
    CameraVisionEngine.Listener,
    VoiceAssistantEngine.Listener {

    private enum class Phase { READY_LOBBY, GREEN_DANCE, YELLOW_PREPARE, RED_FREEZE, ROUND_WIN }

    private inner class AmbientGlowOverlay(ctx: Context) : View(ctx) {
        var glowColor: Int = DesignTokens.BRAND_GREEN
        var freezeProgress: Float = 0f
        var showFreezeBar: Boolean = false
        var readyLobbyActive: Boolean = false
        var readyJoinedCount: Int = 0
        var readyRequiredCount: Int = 1
        var playerMissingPaused: Boolean = false
        var persons: List<TrackedPerson> = emptyList()
        var imgW: Int = 320
        var imgH: Int = 240

        private var tick = 0f
        private val displayRect = RectF()
        private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
        private val dashedPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
        }
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
        private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textAlign = Paint.Align.CENTER
            isFakeBoldText = true
        }
        private val playerColors = intArrayOf(
            Color.parseColor("#EFA94A"),
            Color.parseColor("#E37D6F"),
            Color.parseColor("#6AA4CF")
        )
        private val barTrackRect = RectF()
        private val barFillRect = RectF()

        private fun updateDisplayRect() {
            val vw = width.toFloat()
            val vh = height.toFloat()
            if (vw <= 0f || vh <= 0f) return
            val vr = vw / vh
            val ir = imgW.toFloat() / imgH.toFloat()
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
                        } else {
                            tvFreezePetals.text = "已锁定主角！旁人走动绝不干扰定格"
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
            tick += 0.07f
            val density = resources.displayMetrics.density
            val pulse = 0.72f + sin(tick * 2.2f) * 0.28f

            // 全屏柔和氛围水彩边框光晕
            val baseW = 18f * density
            strokePaint.color = glowColor
            strokePaint.alpha = (165 * pulse).toInt().coerceIn(60, 210)
            strokePaint.strokeWidth = baseW
            canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), strokePaint)

            strokePaint.alpha = (70 * pulse).toInt().coerceIn(25, 110)
            strokePaint.strokeWidth = baseW * 2.4f
            canvas.drawRect(baseW * 0.5f, baseW * 0.5f, width - baseW * 0.5f, height - baseW * 0.5f, strokePaint)

            if (readyLobbyActive) {
                drawReadyLobby(canvas, density, pulse)
                strokePaint.alpha = 255
                postInvalidateOnAnimation()
                return
            }

            // 多人同框时在每个人头顶绘制「★ 玩家 / 旁观 · 点我切换」身份签
            if (persons.size > 1 || multiTracker.mode != PlayerSelectMode.LOCK_ONE) {
                val mirror = app.config.mirrorCamera
                for (p in persons) {
                    val sx = displayRect.left + (if (mirror) 1f - p.headX else p.headX) * displayRect.width()
                    val sy = (displayRect.top + p.headY * displayRect.height() - 44f * density)
                        .coerceIn(78f * density, height - 110f * density)
                    val label = if (p.isActive) {
                        if (multiTracker.mode == PlayerSelectMode.LOCK_ONE) "★ 主角" else "★ 玩家${p.colorSlot + 1}"
                    } else "旁观 · 点我切换"
                    val bg = if (p.isActive) playerColors[p.colorSlot.coerceIn(0, 2)] else Color.parseColor("#B8FFFBF2")
                    val fg = if (p.isActive) Color.WHITE else DesignTokens.MUTED_COCOA
                    drawBadge(canvas, sx, sy, label, bg, fg, density)
                }
            }

            // 红灯定格期：底部居中发光水彩进度条
            if (showFreezeBar) {
                val barW = width * 0.36f
                val barH = 14f * density
                val left = (width - barW) / 2f
                val top = height - 92f * density
                fillPaint.color = Color.parseColor("#CCFFFDF7")
                barTrackRect.set(left, top, left + barW, top + barH)
                canvas.drawRoundRect(barTrackRect, barH / 2f, barH / 2f, fillPaint)
                if (freezeProgress > 0.01f) {
                    fillPaint.color = DesignTokens.WARM_YELLOW
                    barFillRect.set(left, top, left + barW * freezeProgress.coerceIn(0f, 1f), top + barH)
                    canvas.drawRoundRect(barFillRect, barH / 2f, barH / 2f, fillPaint)
                }
            }

            if (playerMissingPaused) {
                drawCenterNotice(
                    canvas, density,
                    title = "咦，团团找不到圆圆啦！",
                    subtitle = "快回到画面中间，木头人游戏正等着你呢~",
                    centerYRatio = 0.48f
                )
            }

            strokePaint.alpha = 255
            postInvalidateOnAnimation()
        }

        private fun drawReadyLobby(canvas: Canvas, density: Float, pulse: Float) {
            val standBox = RectF(width * 0.24f, height * 0.22f, width * 0.76f, height * 0.80f)
            fillPaint.color = Color.parseColor("#24FFFBF2")
            canvas.drawRoundRect(standBox, 36f * density, 36f * density, fillPaint)

            dashedPaint.color = DesignTokens.WARM_YELLOW
            dashedPaint.alpha = (225 * pulse).toInt().coerceIn(130, 245)
            dashedPaint.strokeWidth = 4.5f * density
            dashedPaint.pathEffect = DashPathEffect(floatArrayOf(18f * density, 12f * density), tick * 12f)
            canvas.drawRoundRect(standBox, 36f * density, 36f * density, dashedPaint)

            val title = if (readyRequiredCount >= 2) {
                "木头人双人报到：请两位举起小手（$readyJoinedCount/$readyRequiredCount）"
            } else {
                "木头人报到：请站到框里举起一只小手！"
            }
            drawCenterNotice(
                canvas, density,
                title = title,
                subtitle = "举手 1 秒自动锁定 · 也可以直接点画面人物或右下角「直接开始」",
                centerYRatio = 0.25f
            )

            val mirror = app.config.mirrorCamera
            for (p in persons) {
                val sx = displayRect.left + (if (mirror) 1f - p.headX else p.headX) * displayRect.width()
                val sy = (displayRect.top + p.headY * displayRect.height() - 44f * density)
                    .coerceIn(136f * density, height - 104f * density)
                if (p.isActive) {
                    val c = playerColors[p.colorSlot.coerceIn(0, 2)]
                    drawBadge(canvas, sx, sy, "✓ 玩家${p.colorSlot + 1} 已就位！", c, Color.WHITE, density)
                } else if (p.claimProgress > 0.02f) {
                    drawBadge(canvas, sx, sy, "举手报到中…", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA, density)
                    strokePaint.color = DesignTokens.BRAND_GREEN
                    strokePaint.alpha = 240
                    strokePaint.strokeWidth = 5.5f * density
                    val rr = 34f * density
                    canvas.drawArc(
                        RectF(sx - rr, sy - rr, sx + rr, sy + rr),
                        -90f, 360f * p.claimProgress, false, strokePaint
                    )
                } else {
                    drawBadge(canvas, sx, sy, "举手加入 · 或点我", Color.parseColor("#DCFFFDF7"), DesignTokens.INK_COCOA, density)
                }
            }
        }

        private fun drawBadge(canvas: Canvas, sx: Float, sy: Float, label: String, bg: Int, fg: Int, density: Float) {
            textPaint.textSize = 14f * density
            val boxW = textPaint.measureText(label) + 28f * density
            val boxH = 28f * density
            val r = RectF(sx - boxW / 2f, sy - boxH / 2f, sx + boxW / 2f, sy + boxH / 2f)
            fillPaint.color = bg
            canvas.drawRoundRect(r, boxH / 2f, boxH / 2f, fillPaint)
            strokePaint.color = Color.WHITE
            strokePaint.alpha = 210
            strokePaint.strokeWidth = 1.8f * density
            canvas.drawRoundRect(r, boxH / 2f, boxH / 2f, strokePaint)
            textPaint.color = fg
            canvas.drawText(label, sx, sy + 5f * density, textPaint)
        }

        private fun drawCenterNotice(canvas: Canvas, density: Float, title: String, subtitle: String, centerYRatio: Float) {
            val cardW = width * 0.58f
            val cardH = 98f * density
            val cy = height * centerYRatio
            val box = RectF((width - cardW) / 2f, cy - cardH / 2f, (width + cardW) / 2f, cy + cardH / 2f)
            fillPaint.color = Color.parseColor("#ECFFFDF7")
            canvas.drawRoundRect(box, 30f * density, 30f * density, fillPaint)
            strokePaint.color = DesignTokens.WARM_YELLOW
            strokePaint.alpha = 235
            strokePaint.strokeWidth = 3f * density
            canvas.drawRoundRect(box, 30f * density, 30f * density, strokePaint)

            textPaint.color = DesignTokens.INK_COCOA
            textPaint.textSize = 23f * density
            canvas.drawText(title, width * 0.5f, cy - 6f * density, textPaint)
            textPaint.color = DesignTokens.BRAND_GREEN
            textPaint.textSize = 15.5f * density
            canvas.drawText(subtitle, width * 0.5f, cy + 25f * density, textPaint)
        }
    }

    private lateinit var app: TuantuanApp
    private lateinit var previewView: PreviewView
    private lateinit var ambientOverlay: AmbientGlowOverlay
    private lateinit var tvTrafficLight: TextView
    private lateinit var tvFreezePetals: TextView
    private lateinit var tvStars: TextView
    private lateinit var btnModeToggle: TextView
    private lateinit var btnSwitchPlayer: TextView
    private lateinit var btnSkipReady: TextView
    private lateinit var miniAvatar: TuantuanAvatarView

    @Volatile private var phase = Phase.READY_LOBBY
    @Volatile private var phaseStartMs = 0L
    @Volatile private var stillAccumMs = 0L
    @Volatile private var sessionGen = 0
    private var danceFrames = 0
    private var lastFrameMs = 0L
    private var starsWon = 0
    private val goalStars = 5
    @Volatile private var isMissingPaused = false
    private var launchGreenRunnable: Runnable? = null
    private var proceedAfterWinRunnable: Runnable? = null

    private val handler = Handler(Looper.getMainLooper())
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var visionEngine: CameraVisionEngine
    private val multiTracker = MultiPlayerTracker()
    private val gesture = GestureAndPositionDetector(zoneCount = 3)

    private val greenToYellowRunnable = Runnable {
        if (phase == Phase.GREEN_DANCE && !isMissingPaused) enterYellowPhase()
    }
    private val yellowToRedRunnable = Runnable {
        if (phase == Phase.YELLOW_PREPARE && !isMissingPaused) enterRedPhase()
    }
    private val redTimeoutRunnable = Runnable {
        if (phase == Phase.RED_FREEZE && !isMissingPaused) {
            tvFreezePetals.text = "时间到啦，再跟着绿灯跳起来吧！"
            enterGreenPhase()
        }
    }
    private val danceBeatRunnable = object : Runnable {
        override fun run() {
            if (phase == Phase.GREEN_DANCE && !isMissingPaused) {
                app.voicePlayer.playMarimba()
                handler.postDelayed(this, 680L)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        multiTracker.setMode(PlayerSelectMode.LOCK_ONE)
        visionEngine = CameraVisionEngine(this).apply { setListener(this@RedLightGameActivity) }

        buildUi()
        enterReadyLobby(announce = true)
    }

    private fun buildUi() {
        val root = FrameLayout(this).apply { setBackgroundColor(DesignTokens.BG_CREAM) }

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            scaleX = if (app.config.mirrorCamera) -1f else 1f
        }
        root.addView(previewView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        ambientOverlay = AmbientGlowOverlay(this)
        root.addView(ambientOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(22f), dp(40f), dp(22f), dp(6f))
        }
        topBar.addView(makePill("◀ 回树屋", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() })
        topBar.addView(makePill("模仿秀", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            startActivity(Intent(this, PoseMimicGameActivity::class.java))
            finish()
        })

        tvTrafficLight = TextView(this).apply {
            text = "准备开始：一二三，木头人！"
            textSize = 18.5f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            isSingleLine = true
            ellipsize = android.text.TextUtils.TruncateAt.END
            background = DesignTokens.makePill(this@RedLightGameActivity, Color.parseColor("#E65C9E78"), Color.WHITE, 2f)
            setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
        }
        topBar.addView(tvTrafficLight, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
            setMargins(dp(12f), 0, dp(12f), 0)
        })

        btnModeToggle = makePill(multiTracker.mode.label, DesignTokens.SKY_BLUE, Color.WHITE) {
            val next = if (multiTracker.mode == PlayerSelectMode.LOCK_ONE) PlayerSelectMode.LOCK_TWO else PlayerSelectMode.LOCK_ONE
            multiTracker.setMode(next)
            btnModeToggle.text = next.label
            enterReadyLobby(announce = true)
        }
        topBar.addView(btnModeToggle)

        btnSwitchPlayer = makePill("重新选人", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            enterReadyLobby(announce = true)
        }
        topBar.addView(btnSwitchPlayer)

        tvStars = TextView(this).apply {
            text = "★ 0/$goalStars"
            textSize = 18f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@RedLightGameActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1.5f)
            setPadding(dp(16f), dp(8f), dp(16f), dp(8f))
        }
        topBar.addView(tvStars)
        root.addView(topBar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP
        ))

        tvFreezePetals = TextView(this).apply {
            text = "请站到框里举起小手报到吧！"
            textSize = 17.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@RedLightGameActivity, Color.parseColor("#F0FFFDF7"), DesignTokens.WOOD_BORDER, 1.6f, 22f)
            setPadding(dp(22f), dp(8f), dp(22f), dp(8f))
            maxWidth = dp(540f)
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
            elevation = 8f
        }
        root.addView(tvFreezePetals, FrameLayout.LayoutParams(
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
        ).apply {
            setMargins(0, 0, dp(22f), dp(18f))
        })

        val avatarFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@RedLightGameActivity, true, DesignTokens.WOOD_BORDER, 22f)
            elevation = 8f
            setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
        }
        miniAvatar = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.55f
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

    private fun makePill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView {
        return TextView(this).apply {
            text = label
            textSize = 15f
            setTextColor(fg)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@RedLightGameActivity, bg)
            setPadding(dp(14f), dp(8f), dp(14f), dp(8f))
            isFocusable = true
            isClickable = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(8f) }
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun cancelAllPhaseTimers() {
        handler.removeCallbacks(greenToYellowRunnable)
        handler.removeCallbacks(yellowToRedRunnable)
        handler.removeCallbacks(redTimeoutRunnable)
        handler.removeCallbacks(danceBeatRunnable)
        launchGreenRunnable?.let { handler.removeCallbacks(it) }
        launchGreenRunnable = null
        proceedAfterWinRunnable?.let { handler.removeCallbacks(it) }
        proceedAfterWinRunnable = null
    }

    private fun enterReadyLobby(announce: Boolean) {
        cancelAllPhaseTimers()
        phase = Phase.READY_LOBBY
        isMissingPaused = false
        val now = SystemClock.uptimeMillis()
        multiTracker.beginReadyLobby(now)

        ambientOverlay.readyLobbyActive = true
        ambientOverlay.readyJoinedCount = 0
        ambientOverlay.readyRequiredCount = multiTracker.requiredReadyCount()
        ambientOverlay.playerMissingPaused = false
        ambientOverlay.showFreezeBar = false
        ambientOverlay.glowColor = DesignTokens.BRAND_GREEN

        btnSkipReady.visibility = View.VISIBLE
        btnSkipReady.requestFocus()
        tvTrafficLight.text = "准备报到：一二三，木头人！"
        tvTrafficLight.background = DesignTokens.makePill(this, Color.parseColor("#E65C9E78"), Color.WHITE, 2f)
        tvFreezePetals.text = "站到中央举起一只小手，或点右下角「直接开始」"
        miniAvatar.poseAction = TuantuanAvatarView.PoseAction.WAVE_GREET

        if (announce) {
            val readyRes = if (multiTracker.mode == PlayerSelectMode.LOCK_TWO) R.raw.v_game_ready_duo else R.raw.v_game_ready_one
            app.voiceOrchestrator.speak(
                resId = readyRes,
                priority = VoicePriority.GAME_CUE,
                cooldownKey = "redlight_ready_lobby",
                cooldownMs = 2500L
            )
        }
    }

    private fun completeReadyLobbyAndStart(nowMs: Long, announceLocked: Boolean) {
        multiTracker.finishReadyLobby(nowMs)
        ambientOverlay.readyLobbyActive = false
        ambientOverlay.playerMissingPaused = false
        isMissingPaused = false
        btnSkipReady.visibility = View.GONE
        btnSwitchPlayer.requestFocus()

        val myGen = ++sessionGen
        val startGreenOnce = java.util.concurrent.atomic.AtomicBoolean(false)
        val launchGreen: () -> Unit = {
            if (startGreenOnce.compareAndSet(false, true)) {
                runOnUiThread {
                    if (!isFinishing && !isDestroyed && myGen == sessionGen && phase == Phase.READY_LOBBY) {
                        enterGreenPhase()
                    }
                }
            }
        }
        launchGreenRunnable?.let { handler.removeCallbacks(it) }
        launchGreenRunnable = Runnable { launchGreen() }.also { handler.postDelayed(it, 3500L) }

        if (announceLocked) {
            app.voicePlayer.playCelebrate()
            miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 1.8f, heartsCount = 3)
            app.voiceOrchestrator.speak(R.raw.v_player_locked, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
                launchGreen()
            }
        } else {
            app.voiceOrchestrator.speak(R.raw.v_redlight_intro, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
                launchGreen()
            }
        }
    }

    private fun enterGreenPhase() {
        cancelAllPhaseTimers()
        sessionGen++
        phase = Phase.GREEN_DANCE
        danceFrames = 0
        phaseStartMs = SystemClock.uptimeMillis()
        stillAccumMs = 0L
        ambientOverlay.glowColor = DesignTokens.BRAND_GREEN
        ambientOverlay.showFreezeBar = false
        ambientOverlay.freezeProgress = 0f
        tvTrafficLight.text = "● 绿灯亮啦！快跟着团团蹦蹦跳！"
        tvTrafficLight.background = DesignTokens.makePill(this, Color.parseColor("#E65C9E78"), Color.WHITE, 2f)
        tvFreezePetals.text = "跳起来，挥挥手，转个圈！"
        miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 5.2f)
        app.voiceOrchestrator.speak(
            resId = R.raw.v_redlight_green,
            priority = VoicePriority.GAME_CUE,
            cooldownKey = "redlight_green",
            cooldownMs = 1500L
        )
        handler.postDelayed(danceBeatRunnable, 700L)
        handler.postDelayed(greenToYellowRunnable, 5000L)
    }

    /** V3.0 新增黄灯预警拍：1.3 秒让 3 岁圆圆做好“马上定住”的心理准备！ */
    private fun enterYellowPhase() {
        cancelAllPhaseTimers()
        val myGen = ++sessionGen
        phase = Phase.YELLOW_PREPARE
        phaseStartMs = SystemClock.uptimeMillis()
        ambientOverlay.glowColor = DesignTokens.WARM_YELLOW
        ambientOverlay.showFreezeBar = false
        tvTrafficLight.text = "● 预备——一、二、三！"
        tvTrafficLight.background = DesignTokens.makePill(this, Color.parseColor("#F0EFA94A"), DesignTokens.INK_COCOA, 2.2f)
        tvFreezePetals.text = "听口令，马上变成小雕像哦~"
        miniAvatar.poseAction = TuantuanAvatarView.PoseAction.LISTEN_EARS
        handler.postDelayed(yellowToRedRunnable, 2800L)
        app.voiceOrchestrator.speak(
            resId = R.raw.v_redlight_ready,
            priority = VoicePriority.INTERACTIVE,
            alwaysInvokeOnDone = true
        ) {
            runOnUiThread {
                if (!isFinishing && !isDestroyed && myGen == sessionGen && phase == Phase.YELLOW_PREPARE && !isMissingPaused) {
                    enterRedPhase()
                }
            }
        }
    }

    private fun enterRedPhase() {
        cancelAllPhaseTimers()
        sessionGen++
        phase = Phase.RED_FREEZE
        phaseStartMs = SystemClock.uptimeMillis()
        stillAccumMs = 0L
        lastFrameMs = phaseStartMs
        ambientOverlay.glowColor = DesignTokens.CORAL_PEACH
        ambientOverlay.showFreezeBar = true
        ambientOverlay.freezeProgress = 0f
        tvTrafficLight.text = "● 红灯停！木头人，冻住不动！"
        tvTrafficLight.background = DesignTokens.makePill(this, Color.parseColor("#EBE37D6F"), Color.WHITE, 2.5f)
        tvFreezePetals.text = "保持不动：☆  ☆  ☆"
        miniAvatar.poseAction = TuantuanAvatarView.PoseAction.IDLE
        app.voicePlayer.playEyeCareChime()
        app.voiceOrchestrator.speak(
            resId = R.raw.v_redlight_red,
            priority = VoicePriority.INTERACTIVE
        )
        // V34.0 11 秒逃生保底，防止 3 岁宝宝一直乱动或光影抖动被死锁在红灯阶段
        handler.postDelayed(redTimeoutRunnable, 11_000L)
    }

    private fun onFreezeSuccess() {
        cancelAllPhaseTimers()
        phase = Phase.ROUND_WIN
        starsWon++
        ambientOverlay.glowColor = DesignTokens.WARM_YELLOW
        ambientOverlay.freezeProgress = 1f
        tvStars.text = "★ $starsWon/$goalStars"
        tvFreezePetals.text = "太稳啦！像小雕像一样棒！★ ★ ★"
        miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.5f, heartsCount = 4)
        app.voicePlayer.playCelebrate()

        val myGen = ++sessionGen
        val winRes = if (starsWon == 3 && goalStars >= 5) R.raw.v_game_halfway else R.raw.v_redlight_win
        val nextOnce = java.util.concurrent.atomic.AtomicBoolean(false)
        val proceedAfterWin: () -> Unit = {
            if (nextOnce.compareAndSet(false, true)) {
                runOnUiThread {
                    if (isFinishing || isDestroyed || myGen != sessionGen) return@runOnUiThread
                    if (starsWon >= goalStars) {
                        app.store.recordGameCompleted("red_light", starsWon)
                        val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                            AiLessonType.MOTION_SPORT,
                            app.store.state.childName
                        )
                        if (guidedHandoff != null) {
                            LessonCompleteBridgeDialog.show(this, app, guidedHandoff) {
                                if (!isFinishing && !isDestroyed) finish()
                            }
                            return@runOnUiThread
                        }
                        app.voiceOrchestrator.speak(R.raw.v_praise_5, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
                            runOnUiThread { if (!isFinishing && !isDestroyed) finish() }
                        }
                    } else {
                        enterGreenPhase()
                    }
                }
            }
        }
        proceedAfterWinRunnable?.let { handler.removeCallbacks(it) }
        proceedAfterWinRunnable = Runnable { proceedAfterWin() }.also { handler.postDelayed(it, 4500L) }
        app.voiceOrchestrator.speak(resId = winRes, priority = VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
            proceedAfterWin()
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
        // V33.0 切回前台恢复绿灯/黄灯阶段定时器，避免从弹窗/后台返回后永远停住
        if (!multiTracker.readyLobbyActive && !isMissingPaused) {
            when (phase) {
                Phase.GREEN_DANCE -> {
                    cancelAllPhaseTimers()
                    handler.postDelayed(danceBeatRunnable, 700L)
                    handler.postDelayed(greenToYellowRunnable, 3500L)
                }
                Phase.YELLOW_PREPARE -> {
                    cancelAllPhaseTimers()
                    handler.postDelayed(yellowToRedRunnable, 1300L)
                }
                Phase.RED_FREEZE -> {
                    cancelAllPhaseTimers()
                    handler.postDelayed(redTimeoutRunnable, 11_000L)
                }
                Phase.ROUND_WIN -> enterGreenPhase()
                else -> Unit
            }
        }
    }

    override fun onPause() {
        super.onPause()
        sessionGen++
        cancelAllPhaseTimers()
        handler.removeCallbacksAndMessages(null)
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
        val dt = if (lastFrameMs > 0L) (now - lastFrameMs).coerceIn(10L, 250L) else 60L
        lastFrameMs = now

        val persons = multiTracker.update(frame.poses, now)
        ambientOverlay.persons = persons
        ambientOverlay.imgW = frame.inputWidth
        ambientOverlay.imgH = frame.inputHeight

        // 1. Ready-Gate 报到阶段
        if (multiTracker.readyLobbyActive) {
            ambientOverlay.readyJoinedCount = multiTracker.joinedReadyCount()
            ambientOverlay.readyRequiredCount = multiTracker.requiredReadyCount()
            if (multiTracker.isReadyLobbyComplete()) {
                runOnUiThread {
                    if (multiTracker.readyLobbyActive) {
                        completeReadyLobbyAndStart(now, announceLocked = true)
                    }
                }
            }
            return
        }

        val activePlayers = persons.filter { it.isActive }
        // V32.0 移除 BOTH_HANDS_EXIT：绿灯跳舞举起双手时绝不能误踢出游戏！

        // 3. 主角离场 > 3.5 秒温柔暂停与呼唤归队
        val missingMs = multiTracker.activePlayerMissingMs(now)
        if (missingMs >= 3500L && !isMissingPaused && phase != Phase.ROUND_WIN) {
            isMissingPaused = true
            ambientOverlay.playerMissingPaused = true
            runOnUiThread {
                cancelAllPhaseTimers()
                tvFreezePetals.text = "团团找不到圆圆啦，快回到画面中间哦！"
                app.voiceOrchestrator.speak(
                    resId = R.raw.v_player_lost,
                    priority = VoicePriority.GAME_CUE,
                    cooldownKey = "player_lost",
                    cooldownMs = 7000L
                )
            }
            return
        } else if (missingMs < 1000L && isMissingPaused) {
            isMissingPaused = false
            ambientOverlay.playerMissingPaused = false
            runOnUiThread {
                if (phase == Phase.GREEN_DANCE || phase == Phase.YELLOW_PREPARE) {
                    enterGreenPhase()
                } else if (phase == Phase.RED_FREEZE) {
                    tvFreezePetals.text = "欢迎回来！继续稳稳站住哦~"
                }
            }
        }
        if (isMissingPaused) return

        // 4. V34.0 绿灯蹦跳正反馈 + 红灯定格归一化判定（1100ms 宽限 + 温柔衰减 0.35x）
        if (phase == Phase.GREEN_DANCE && activePlayers.isNotEmpty()) {
            val moving = activePlayers.any { it.motionEnergy >= 0.018f }
            if (moving) {
                danceFrames++
                if (danceFrames % 6 == 1) {
                    runOnUiThread {
                        tvFreezePetals.text = "跳得真欢快！继续摇摆起来！"
                    }
                }
            }
        }
        if (phase == Phase.RED_FREEZE && activePlayers.isNotEmpty()) {
            if (now - phaseStartMs < 1100L) return
            val allStill = activePlayers.all { it.motionEnergy < 0.032f }
            if (allStill) {
                stillAccumMs += dt
            } else {
                val hadProgress = stillAccumMs > 380L
                // 温柔衰减：仅按 0.35x 缓降，不挫败 3 岁宝宝
                stillAccumMs = (stillAccumMs - (dt * 0.35f).toLong()).coerceAtLeast(0L)
                if (hadProgress) {
                    runOnUiThread {
                        tvFreezePetals.text = "哎呀晃了一下，再稳稳站住试试~"
                        app.voiceOrchestrator.speak(
                            resId = R.raw.v_redlight_wiggle,
                            priority = VoicePriority.GAME_CUE,
                            cooldownKey = "redlight_wiggle",
                            cooldownMs = 4500L
                        )
                    }
                }
            }
            val ratio = (stillAccumMs.toFloat() / 2400f).coerceIn(0f, 1f)
            val petals = (ratio * 3f).toInt().coerceIn(0, 3)
            runOnUiThread {
                ambientOverlay.freezeProgress = ratio
                if (allStill) {
                    val filled = "★ ".repeat(petals)
                    val empty = "☆ ".repeat(3 - petals)
                    tvFreezePetals.text = "保持不动：$filled$empty"
                }
                if (stillAccumMs >= 2400L && phase == Phase.RED_FREEZE) onFreezeSuccess()
            }
        }
    }

    override fun onVisionStatus(available: Boolean, message: String) {
        if (!available) runOnUiThread { tvFreezePetals.text = message }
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
        if (text.contains("直接开始") || text.contains("开始玩")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                if (multiTracker.readyLobbyActive) {
                    completeReadyLobbyAndStart(SystemClock.uptimeMillis(), announceLocked = false)
                } else {
                    enterGreenPhase()
                }
            }
            return
        }
        if (text.contains("暂停")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                cancelAllPhaseTimers()
                tvFreezePetals.text = "已暂停木头人，说「开始玩」就继续哦~"
            }
            return
        }
        if (text.contains("换人") || text.contains("换玩家") || text.contains("选人")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                enterReadyLobby(announce = true)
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
                AppAction.SwitchBatch -> enterGreenPhase()
                AppAction.StartPoseMimicGame -> {
                    startActivity(Intent(this, PoseMimicGameActivity::class.java))
                    finish()
                }
                AppAction.GoSleepDiary -> {
                    startActivity(Intent(this, BedtimeDiaryActivity::class.java))
                    finish()
                }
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
