package com.family.tuantuantv.ui

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Outline
import android.media.AudioManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewOutlineProvider
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiCurriculumEngine
import com.family.tuantuantv.ai.AiPetBrain
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.DayPhase
import com.family.tuantuantv.core.NeedKind
import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.vision.HandCursorPhase
import com.family.tuantuantv.vision.HandFrameResult
import com.family.tuantuantv.vision.HandGestureEngine
import com.family.tuantuantv.vision.PalmFistCursorController
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.EnrollmentState
import com.family.tuantuantv.voice.SpeakerMatch
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoiceOrchestrator
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState
import java.time.LocalDate
import java.time.LocalTime
import kotlin.concurrent.thread

/**
 * V2.2 温暖手绘水彩绘本首页（小猫团团的森林树屋）：
 * - 全屏 60 FPS 水彩树屋与原版小虎斑猫咪团团
 * - 非盲操隔空手势交互：右上角精致圆角「魔法小镜子」实时看见自己 + 全屏跟手金色星光猫爪光标，
 *   手掌移到任意绘本卡片停顿 0.9 秒即亮起绿色进度环自动打开！
 * - 内置 MultiPlayerTracker 单人锁定防沙发旁人干扰（点一下魔法小镜子即可切换锁定人物）
 */
class TreehouseActivity : AppCompatActivity(),
    HandGestureEngine.Listener,
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var avatarView: TuantuanAvatarView
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var mirrorContainer: FrameLayout
    private lateinit var mirrorPreview: PreviewView
    private lateinit var tvMirrorBadge: TextView
    private lateinit var tvSpeechBubble: TextView
    private lateinit var tvGuidedMissionPill: TextView
    private lateinit var tvStarPill: TextView
    private lateinit var tvVoiceDot: TextView

    private val dockCards = mutableListOf<LinearLayout>()
    private val dockNeedBadges = mutableMapOf<Int, TextView>()
    private val dockLabels = listOf("听绘本", "动一动", "陪团团", "AI 今日课")
    private var selectedIndex = 0
    private var lastBackPressMs = 0L
    private var hasGreetedThisVisit = false
    private var hasIdleGuidedPrompted = false
    private var awaitingGuidedConfirmUntilMs = 0L
    private var hasNotedMultiPerson = false
    private val homeHandler = Handler(Looper.getMainLooper())
    @Volatile private var isActivityResumed = false
    private var idleGuideRunnable: Runnable? = null
    private var lastRoomActivityMs = SystemClock.uptimeMillis()
    private var isInEcoNap = false
    private val ecoNapChecker = object : Runnable {
        override fun run() {
            if (isFinishing || isDestroyed) return
            val now = SystemClock.uptimeMillis()
            val shouldNap = app.config.cloudAsrPresenceGateEnabled &&
                !app.voiceAssistant.isVisualPresenceRecent(now) &&
                (now - lastRoomActivityMs >= 180_000L)
            if (shouldNap && !isInEcoNap) {
                isInEcoNap = true
                avatarView.ecoNapMode = true
                avatarView.poseAction = TuantuanAvatarView.PoseAction.SLEEP_BLANKET
                tvSpeechBubble.text = "💤 电视前没人，团团先打个盹省电省额度～走近或喊「你好团团」就醒来！"
            }
            homeHandler.postDelayed(this, 20_000L)
        }
    }
    private var magicGestureName = ""
    private var magicGestureStartMs = 0L
    private var lastMagicGestureTriggerMs = 0L
    private val aiTurnGen = java.util.concurrent.atomic.AtomicLong(0L)

    private lateinit var handEngine: HandGestureEngine
    private val palmFistController = PalmFistCursorController(cardCount = 4)

    private val permLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { _ -> startSensorsIfPermitted() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O_MR1) {
            setTurnScreenOn(true)
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        handEngine = HandGestureEngine(this).apply { setListener(this@TreehouseActivity) }

        buildLayout()
        requestNeededPermissions()
    }

    private fun buildLayout() {
        val root = FrameLayout(this)

        // 1. 全屏水彩绘本主舞台（小猫团团）
        avatarView = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TREEHOUSE
            petCenterXRatio = 0.50f
            petCenterYRatio = 0.445f
            petScaleRatio = 0.35f
            isClickable = true
            isFocusable = false
            isFocusableInTouchMode = false
            setOnClickListener {
                val st = app.store.state
                val quotes = listOf(
                    "喵呜～${st.childName}摸摸团团好舒服呀！",
                    "嘻嘻，${st.childName}已经攒了 ${st.totalStars} 颗成长小星星啦！",
                    "团团最喜欢听${st.childName}一起看绘本、做动物体操啦！",
                    "喵～悄悄告诉你，点「听绘本」还能玩双语闪卡找一找哦！"
                )
                triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.2f, heartsCount = 4)
                app.voicePlayer.playPop()
                app.voiceOrchestrator.speak(R.raw.v_tickle_done, VoicePriority.INTERACTIVE, cooldownKey = "home_pet", cooldownMs = 3500L)
                tvSpeechBubble.text = quotes[(SystemClock.uptimeMillis() / 1000L % quotes.size).toInt()]
            }
        }
        root.addView(avatarView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        // 2. 极简安静顶栏
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(36f), dp(20f), dp(36f), dp(8f))
        }

        val leftCluster = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        tvStarPill = TextView(this).apply {
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@TreehouseActivity, DesignTokens.GLASS_LIGHT, DesignTokens.WOOD_BORDER, 1.2f)
            setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
        }
        leftCluster.addView(tvStarPill)

        // V24.0 顶部中央已由 GlobalVoiceHudBar 统一承接语音提示，隐藏重复 tvVoiceDot 彻底消除顶栏重叠！
        tvVoiceDot = TextView(this).apply {
            visibility = View.GONE
        }
        leftCluster.addView(tvVoiceDot)

        topBar.addView(leftCluster, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))

        val btnListen = TextView(this).apply {
            text = "🎧 磨耳朵"
            textSize = 14.5f
            setTextColor(Color.parseColor("#6B4E9B"))
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@TreehouseActivity, Color.parseColor("#D8F4ECFF"), Color.parseColor("#BFA4E8"), 1.2f)
            setPadding(dp(14f), dp(7f), dp(14f), dp(7f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                dispatchAction(AppAction.OpenAudioListen())
            }
        }
        topBar.addView(btnListen, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(10f) })

        val btnGuide = TextView(this).apply {
            text = "玩法"
            textSize = 15f
            setTextColor(DesignTokens.SKY_BLUE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@TreehouseActivity, Color.parseColor("#C8FFFBF2"), DesignTokens.WOOD_BORDER, 1f)
            setPadding(dp(16f), dp(8f), dp(16f), dp(8f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                QuickGuideDialog.show(this@TreehouseActivity)
            }
        }
        topBar.addView(btnGuide, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(10f) })

        val btnParent = TextView(this).apply {
            text = "家长"
            textSize = 15f
            setTextColor(DesignTokens.MUTED_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@TreehouseActivity, Color.parseColor("#B8FFFBF2"), DesignTokens.WOOD_BORDER, 1f)
            setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f ->
                DesignTokens.animateSquishyFocus(v, f)
                v.background = DesignTokens.makePill(
                    this@TreehouseActivity,
                    if (f) DesignTokens.HONEY_SOFT else Color.parseColor("#B8FFFBF2"),
                    if (f) DesignTokens.WARM_YELLOW else DesignTokens.WOOD_BORDER,
                    if (f) 2f else 1f
                )
            }
            setOnClickListener { ParentLockDialog.show(this@TreehouseActivity) { refreshPetState() } }
        }
        topBar.addView(btnParent)

        root.addView(topBar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP
        ))

        // 3. 右上角「水彩魔法小镜子」：实时看见自己的张掌与握拳手势
        mirrorContainer = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@TreehouseActivity, true, DesignTokens.WOOD_BORDER, 20f)
            setPadding(dp(4f), dp(4f), dp(4f), dp(4f))
            elevation = 8f
            isClickable = false
            isFocusable = false
        }
        mirrorPreview = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            scaleX = if (app.config.mirrorCamera) -1f else 1f
            alpha = 0f
        }
        // V34.2 未真实出流前保持透明露出暖羊皮纸卡片底色，出流后再淡入避免死黑小窗
        mirrorPreview.previewStreamState.observe(this) { state ->
            if (state == PreviewView.StreamState.STREAMING) {
                mirrorPreview.animate().alpha(1f).setDuration(220L).start()
                tvMirrorBadge.text = "挥挥手唤猫爪 👋"
            } else {
                mirrorPreview.animate().cancel()
                mirrorPreview.alpha = 0f
                if (state == PreviewView.StreamState.IDLE) {
                    tvMirrorBadge.text = "摄像头准备中…"
                }
            }
        }
        mirrorContainer.addView(mirrorPreview, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        tvMirrorBadge = TextView(this).apply {
            text = "摄像头准备中…"
            textSize = 11f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@TreehouseActivity, Color.parseColor("#B0423125"))
            setPadding(dp(8f), dp(2f), dp(8f), dp(2f))
        }
        mirrorContainer.addView(tvMirrorBadge, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(4f) })

        root.addView(mirrorContainer, FrameLayout.LayoutParams(dp(128f), dp(90f), Gravity.TOP or Gravity.END).apply {
            setMargins(0, dp(66f), dp(36f), 0)
        })

        // 4. 团团头顶轻盈绘本对话气泡（严格留足右上魔法镜净空）
        tvSpeechBubble = TextView(this).apply {
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@TreehouseActivity, Color.parseColor("#EEFFFDF7"), DesignTokens.WOOD_BORDER, 1.5f, 22f)
            setPadding(dp(22f), dp(8f), dp(22f), dp(8f))
            elevation = 6f
            maxLines = 2
            maxWidth = dp(570f)
            ellipsize = android.text.TextUtils.TruncateAt.END
        }
        root.addView(tvSpeechBubble, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP or Gravity.CENTER_HORIZONTAL
        ).apply { topMargin = dp(70f) })

        // 4.5 V17.0 今日领学任务一键胶囊（黄金三分位：居于团团小脚下方、底部四卡正上方，零重叠！）
        tvGuidedMissionPill = TextView(this).apply {
            textSize = 15f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@TreehouseActivity, Color.parseColor("#F5FFF4D6"), DesignTokens.WARM_YELLOW, 2f, 22f)
            setPadding(dp(22f), dp(7f), dp(22f), dp(7f))
            elevation = 8f
            maxWidth = dp(780f)
            isSingleLine = true
            ellipsize = android.text.TextUtils.TruncateAt.END
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f ->
                DesignTokens.animateSquishyFocus(v, f)
                v.background = DesignTokens.makePill(
                    this@TreehouseActivity,
                    if (f) DesignTokens.WARM_YELLOW else Color.parseColor("#F5FFF4D6"),
                    if (f) Color.WHITE else DesignTokens.WARM_YELLOW,
                    2f, 22f
                )
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                GuidedLearningCoordinator.startGuidedPlanFrom(this@TreehouseActivity, app)
            }
        }
        root.addView(tvGuidedMissionPill, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(184f) })

        // 5. 底部一字排开 4 枚手绘水彩大图标卡片（188×154dp 精致比例，给树屋猫咪留足呼吸感）
        val dockRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
            clipToPadding = false
            setPadding(dp(40f), dp(8f), dp(40f), dp(18f))
        }

        val c0 = createStoryDockCard(0, "books", dockLabels[0], DesignTokens.BRAND_GREEN) {
            dispatchAction(AppAction.OpenBookShelf)
        }
        val c1 = createStoryDockCard(1, "sport", dockLabels[1], DesignTokens.CORAL_PEACH) {
            dispatchAction(AppAction.OpenSportHub)
        }
        val c2 = createStoryDockCard(2, "care", dockLabels[2], DesignTokens.SKY_BLUE) {
            dispatchAction(AppAction.OpenCare(0))
        }
        val c3 = createStoryDockCard(3, "journey", dockLabels[3], DesignTokens.WARM_YELLOW) {
            dispatchAction(AppAction.OpenAiCurriculum)
        }

        dockCards.clear()
        dockCards.addAll(listOf(c0, c1, c2, c3))

        val cardLp = LinearLayout.LayoutParams(dp(188f), dp(154f)).apply {
            setMargins(dp(12f), 0, dp(12f), 0)
        }
        for (card in dockCards) {
            dockRow.addView(card, LinearLayout.LayoutParams(cardLp))
        }

        root.clipChildren = false
        root.addView(dockRow, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM
        ))

        // 6. 最顶层：非盲操实时跟手金色星光猫爪光标叠加层（抬高 Z 轴确保始终浮于所有卡片与魔法镜之上）
        handOverlay = HomeHandOverlayView(this).apply {
            isFocusable = false
            isClickable = false
            elevation = dp(24f).toFloat()
            translationZ = dp(24f).toFloat()
        }
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root, "TreehouseActivity")

        setContentView(root)
        highlightCard(0, speak = false)
        c0.requestFocus()
    }

    private fun createStoryDockCard(
        index: Int,
        iconKey: String,
        title: String,
        accentColor: Int,
        onClick: () -> Unit
    ): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(10f), dp(8f), dp(10f), dp(8f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@TreehouseActivity, false, accentColor, 26f)
            elevation = 8f

            val iv = ImageView(this@TreehouseActivity).apply {
                scaleType = ImageView.ScaleType.FIT_CENTER
                ArtAssets.loadNavIcon(this@TreehouseActivity, iconKey)?.let { setImageBitmap(it) }
                if (iconKey == "sport") {
                    background = DesignTokens.makePill(
                        this@TreehouseActivity,
                        Color.parseColor("#38F08A6C"),
                        Color.parseColor("#88E07356"),
                        1.4f,
                        36f
                    )
                    setPadding(dp(7f), dp(7f), dp(7f), dp(7f))
                }
            }
            addView(iv, LinearLayout.LayoutParams(dp(72f), dp(72f)))

            addView(TextView(this@TreehouseActivity).apply {
                val circ = listOf("①", "②", "③", "④").getOrElse(index) { "" }
                text = "$circ $title"
                textSize = 17.5f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                setPadding(0, dp(3f), 0, 0)
            })

            val needBadge = TextView(this@TreehouseActivity).apply {
                textSize = 11f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                minHeight = dp(20f)
                background = DesignTokens.makePill(this@TreehouseActivity, accentColor)
                setPadding(dp(10f), dp(2f), dp(10f), dp(2f))
                visibility = View.GONE
            }
            dockNeedBadges[index] = needBadge
            addView(needBadge, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(3f) })

            setOnFocusChangeListener { _, hasFocus ->
                if (hasFocus) highlightCard(index, speak = true)
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun highlightCard(index: Int, speak: Boolean) {
        val idx = index.coerceIn(0, dockCards.lastIndex)
        val changed = idx != selectedIndex
        selectedIndex = idx
        val accents = intArrayOf(
            DesignTokens.BRAND_GREEN,
            DesignTokens.CORAL_PEACH,
            DesignTokens.SKY_BLUE,
            DesignTokens.WARM_YELLOW
        )
        for (i in dockCards.indices) {
            val focused = i == idx
            val card = dockCards[i]
            card.background = DesignTokens.makeParchmentCard(this, focused, accents[i], 26f)
            DesignTokens.animateSquishyFocus(card, focused)
        }
        if (speak && changed) {
            app.voicePlayer.playMarimba()
            // 焦点切换仅用轻柔短音效，不再每次切卡念长句打扰；仅在静默状态下偶尔轻提示
        }
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    private fun requestNeededPermissions() {
        val needed = mutableListOf<String>()
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.CAMERA)
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.RECORD_AUDIO)
        }
        if (needed.isNotEmpty()) permLauncher.launch(needed.toTypedArray()) else startSensorsIfPermitted()
    }

    private fun startSensorsIfPermitted() {
        val camOk = ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        if (camOk && app.config.gestureControlEnabled) {
            mirrorContainer.visibility = View.VISIBLE
            handEngine.start(this, mirrorPreview, presenceOnly = false)
        } else if (camOk && app.config.cloudAsrPresenceGateEnabled) {
            // V20.2 无人省额度守门员：无魔法镜、无猫爪、仅 1.5 FPS 超低功耗判断电视前是否有人
            mirrorContainer.visibility = View.GONE
            handEngine.start(this, null, presenceOnly = true)
        } else {
            handEngine.stop()
            mirrorContainer.visibility = View.GONE
        }
        if (app.config.voiceAssistantEnabled &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        ) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.setMediaPlayingLoud(false)
            app.voiceAssistant.start()
        }
    }

    override fun onResume() {
        super.onResume()
        isActivityResumed = true
        val poseOnly = com.family.tuantuantv.vision.MediaPipeModelPool.gestureImageModel == null
        palmFistController.applyRemoteFreeSettings(
            preset = app.config.gesturePreset,
            dwellEnabled = app.config.dwellClickEnabled,
            dwellMs = app.config.dwellConfirmMs,
            poseOnly = poseOnly
        )
        palmFistController.reset(SystemClock.uptimeMillis())
        lastRoomActivityMs = SystemClock.uptimeMillis()
        wakeFromEcoNapIfNeeded(announce = false)
        homeHandler.removeCallbacks(ecoNapChecker)
        homeHandler.postDelayed(ecoNapChecker, 20_000L)
        handOverlay.minimalMode = true
        handOverlay.engageProgress = 0f
        handOverlay.updateCursor(false, 0.5f, 0.72f, false, 0f, null, null)
        refreshPetState()
        app.onWakeForRemote = { wakeFromEcoNapIfNeeded(announce = false) }
        app.onStateMerged = { kind, _ ->
            refreshPetState()
            val tip = when (kind) {
                "BOOK_FINISH" -> "✨ 墨水屏刚读完绘本，星星增加啦！"
                "FEED" -> "✨ 墨水屏刚刚喂饱团团啦！"
                "GAME_DONE" -> "✨ 墨水屏刚刚完成小游戏啦！"
                "OUTFIT_SET" -> "✨ 墨水屏给团团换好新装扮啦！"
                else -> "✨ 墨水屏成长进度已同步！"
            }
            tvSpeechBubble.text = tip
        }
        startSensorsIfPermitted()

        if (app.inDailyJourney && !app.guidedCoordinator.isActive && app.dailyJourneyStep >= 3) {
            app.inDailyJourney = false
            app.dailyJourneyStep = 0
            app.store.recordDailyJourneyFinished()
            startActivity(Intent(this, BedtimeDiaryActivity::class.java))
            return
        }

        if (app.isSessionTimeUp()) {
            startActivity(Intent(this, BedtimeDiaryActivity::class.java))
            return
        }

        if (!hasGreetedThisVisit) {
            hasGreetedThisVisit = true
            avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.5f)
            app.voiceOrchestrator.speak(
                R.raw.v_welcome, VoicePriority.AMBIENT_HINT,
                cooldownKey = "home_welcome", cooldownMs = 60_000L
            )
        }
        if (!handlePendingGuideIntent(intent)) {
            if (!InteractiveOnboardingDialog.hasCompleted(this)) {
                homeHandler.postDelayed({
                    if (isActivityResumed && !isFinishing && !isDestroyed) {
                        InteractiveOnboardingDialog.showIfFirstTime(this, app) {
                            if (isActivityResumed) scheduleGentleIdleGuidance()
                        }
                    }
                }, 1800L)
            } else {
                scheduleGentleIdleGuidance()
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handlePendingGuideIntent(intent)
    }

    private fun handlePendingGuideIntent(inIntent: Intent?): Boolean {
        val i = inIntent ?: return false
        if (i.getBooleanExtra("showOnboarding", false)) {
            i.removeExtra("showOnboarding")
            homeHandler.post { if (!isFinishing && !isDestroyed) InteractiveOnboardingDialog.show(this, app) }
            return true
        }
        if (i.getBooleanExtra("showGuide", false)) {
            i.removeExtra("showGuide")
            homeHandler.post { if (!isFinishing && !isDestroyed) QuickGuideDialog.show(this, "TreehouseActivity") }
            return true
        }
        return false
    }

    private fun scheduleGentleIdleGuidance() {
        idleGuideRunnable?.let { homeHandler.removeCallbacks(it) }
        if (hasIdleGuidedPrompted) return
        val r = Runnable {
            if (!isActivityResumed || isFinishing || hasIdleGuidedPrompted) return@Runnable
            val visibleBooks = app.libraryManager.getVisibleBooks(
                app.config.hiddenCategories,
                app.config.hideParentGuides,
                app.config.hideFutureLibrary
            )
            val plan = AiCurriculumEngine.buildDailyPlan(app.store.state, app.config, visibleBooks, app.lastReadThemeHint)
            if (plan.nextLessonIndex in plan.lessons.indices) {
                hasIdleGuidedPrompted = true
                val nextLesson = plan.lessons[plan.nextLessonIndex]
                val shortTitle = nextLesson.title.substringBefore(" ·").take(10)
                val msg = "${plan.themeIcon} 今天是「${plan.themeTitle}」哦～先跟团团学「$shortTitle」好不好？说「好呀」或「开始上课」就出发！"
                tvSpeechBubble.text = msg
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.5f, heartsCount = 3)
                awaitingGuidedConfirmUntilMs = SystemClock.uptimeMillis() + 14_000L
                app.voicePlayer.speakDynamicText(
                    text = "${app.store.state.childName}，今天是${plan.themeTitle}，先跟团团学${shortTitle}好不好？说好呀就出发！",
                    allowTts = app.config.aiTtsEnabled,
                    speakerId = app.config.aiTtsSpeakerId,
                    speed = app.config.aiTtsSpeed,
                    onDone = {
                        if (isActivityResumed && !isFinishing && !isDestroyed) {
                            awaitingGuidedConfirmUntilMs = SystemClock.uptimeMillis() + 10_000L
                            app.voiceAssistant.openPromptReplyWindow(10_000L, "说「好呀」开始上课")
                        }
                    }
                )
            }
        }
        idleGuideRunnable = r
        homeHandler.postDelayed(r, 8_500L)
    }

    override fun onPause() {
        super.onPause()
        isActivityResumed = false
        // V34.0 切走/息屏立刻作废在途 AI 回合与在播语音，防止后台幽灵发声或抢焦
        aiTurnGen.incrementAndGet()
        awaitingGuidedConfirmUntilMs = 0L
        app.voicePlayer.stopVoiceForBargeIn()
        app.onWakeForRemote = null
        app.onStateMerged = null
        homeHandler.removeCallbacksAndMessages(null)
        handEngine.stop()
        app.voiceAssistant.setListener(null)
    }

    private fun wakeFromEcoNapIfNeeded(announce: Boolean) {
        lastRoomActivityMs = SystemClock.uptimeMillis()
        if (!isInEcoNap) return
        isInEcoNap = false
        avatarView.ecoNapMode = false
        avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.0f, heartsCount = 3)
        if (announce) {
            tvSpeechBubble.text = AiPetBrain.buildDynamicGreeting(app.store.state, multiPersonPresent = hasNotedMultiPerson)
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        handEngine.release()
    }

    private fun refreshPetState() {
        val st = app.store.state
        val phase = RhythmEngine.dayPhaseOf(LocalTime.now())
        val stage = app.store.growthStage()

        avatarView.dayPhase = phase
        avatarView.growthStage = stage
        avatarView.wornOutfit = st.worn
        avatarView.activeNeed = app.store.highestNeed()
        avatarView.festivalName = RhythmEngine.festivalNameOn(LocalDate.now(), st.birthdayMonth, st.birthdayDay)

        val isNight = phase == DayPhase.NIGHT
        tvSpeechBubble.setTextColor(if (isNight) Color.parseColor("#FFF8E7") else DesignTokens.INK_COCOA)
        tvSpeechBubble.background = DesignTokens.makePill(
            this,
            if (isNight) DesignTokens.GLASS_DARK else Color.parseColor("#E8FFFDF7"),
            if (isNight) Color.parseColor("#66FFE484") else DesignTokens.WOOD_BORDER,
            1.5f, 24f
        )

        val newBooksNotice = app.libraryManager.pendingNewBooksNotice
        if (!newBooksNotice.isNullOrBlank()) {
            app.libraryManager.pendingNewBooksNotice = null
            tvSpeechBubble.text = newBooksNotice
            avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.4f, heartsCount = 5)
            app.voicePlayer.speakDynamicText(
                text = newBooksNotice.replace("🎉", "").replace("！", "，"),
                allowTts = app.config.aiTtsEnabled,
                speakerId = app.config.aiTtsSpeakerId,
                speed = app.config.aiTtsSpeed
            )
        } else {
            tvSpeechBubble.text = AiPetBrain.buildDynamicGreeting(st, multiPersonPresent = hasNotedMultiPerson)
        }
        tvStarPill.text = "${st.childName}与团团 · ★ ${st.totalStars} · 亲密 ${st.petAffection}"

        // V6.0 活体猫咪情绪需求小徽章 + V17.0 今日领学任务条与课表进度徽章
        val visibleBooks = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val plan = AiCurriculumEngine.buildDailyPlan(st, app.config, visibleBooks, app.lastReadThemeHint)
        val need = app.store.highestNeed().kind
        dockNeedBadges.values.forEach { it.visibility = View.GONE }
        when (need) {
            NeedKind.HUNGRY -> dockNeedBadges[2]?.apply { text = "团团饿啦"; visibility = View.VISIBLE }
            NeedKind.DIRTY -> dockNeedBadges[2]?.apply { text = "想洗泡泡澡"; visibility = View.VISIBLE }
            NeedKind.BORED -> dockNeedBadges[1]?.apply { text = "一起动一动"; visibility = View.VISIBLE }
            else -> Unit
        }
        val remaining = (plan.lessons.size - plan.completedCount).coerceAtLeast(0)
        if (remaining > 0 && plan.nextLessonIndex in plan.lessons.indices) {
            val next = plan.lessons[plan.nextLessonIndex]
            tvGuidedMissionPill.text = "${plan.themeIcon} ${plan.themeTitle}（${plan.completedCount}/${plan.lessons.size}）· 下一课：${next.title.substringBefore(" ·")}   ▶ 开始上课"
            dockNeedBadges[3]?.apply { text = "待学 $remaining 课"; visibility = View.VISIBLE }
        } else {
            val streakTxt = if (plan.streakDays >= 2) " · 🔥连续 ${plan.streakDays} 天" else ""
            tvGuidedMissionPill.text = "🏆 今日 ${plan.lessons.size}/${plan.lessons.size} 成长课大通关$streakTxt   [ ↻ 再跟团团玩 ]"
            dockNeedBadges[3]?.apply { text = "✓ 已通关"; visibility = View.VISIBLE }
        }
    }

    override fun onHandFrame(frame: HandFrameResult) {
        val now = SystemClock.uptimeMillis()
        val mirror = app.config.mirrorCamera
        val st = palmFistController.update(frame.hands, mirror, now)
        val topH = frame.hands.firstOrNull()
        app.monitor.recordVisionFrame(
            screen = "TreehouseActivity",
            inferMs = frame.inferenceMs,
            validPoseCount = frame.poseCount,
            rawPoseCount = frame.rawPoseCount,
            handVerified = topH?.handVerified == true,
            pawVisible = st.visible
        )
        if (st.justEngaged) {
            app.monitor.recordGestureEvent(
                "PAW_ENGAGED",
                "TreehouseActivity",
                mapOf(
                    "handVerified" to (topH?.handVerified ?: false),
                    "gesture" to (topH?.cannedGesture ?: "none"),
                    "childMode" to (topH?.isChildProfile ?: false)
                )
            )
        }
        if (st.ghostDismissed) {
            app.monitor.recordGestureEvent("PAW_GHOST_DISMISS", "TreehouseActivity")
        }
        app.lastHandDiag = mapOf(
            "screen" to "TreehouseActivity",
            "delegate" to frame.delegateName,
            "inferMs" to frame.inferenceMs,
            "poseCount" to frame.poseCount,
            "roiRan" to frame.roiRan,
            "handCount" to frame.hands.size,
            "topGesture" to (topH?.cannedGesture ?: "none"),
            "handVerified" to (topH?.handVerified ?: false),
            "topScore" to "%.2f".format(topH?.cannedScore ?: 0f),
            "extRatio" to "%.2f".format(topH?.extensionRatio ?: 0f),
            "curledFingers" to (topH?.curledFingerCount ?: 0),
            "childMode" to (topH?.isChildProfile ?: false),
            "reachY" to if (topH != null) "%.2f..%.2f".format(topH.reachTopY, topH.reachBottomY) else "-",
            "handSize" to "%.4f".format(topH?.handSize ?: 0f),
            "palmX" to "%.3f".format(topH?.palmCenterX ?: -1f),
            "palmY" to "%.3f".format(topH?.palmCenterY ?: -1f),
            "raisedInZone" to (topH?.isRaisedInZone ?: false),
            "phase" to st.phase.name,
            "waveProgress" to st.waveProgress,
            "visible" to st.visible
        )

        // V14.0~V20.2 无论是否开启手势猫爪，均实时同步视觉在场状态（供云端豆包 ASR 无人自动休眠省额度）
        val hasPerson = frame.poseCount > 0 || frame.hands.isNotEmpty()
        app.voiceAssistant.updateVisualPresence(
            personVisible = hasPerson,
            childVisible = topH?.isChildProfile == true
        )

        runOnUiThread {
            if (!isActivityResumed || isFinishing || isDestroyed) return@runOnUiThread
            if (hasPerson) {
                wakeFromEcoNapIfNeeded(announce = true)
            }
            if (!app.config.gestureControlEnabled || !hasWindowFocus()) {
                handOverlay.handVisible = false
                handOverlay.engageProgress = 0f
                return@runOnUiThread
            }

            if (st.visible) {
                avatarView.playerPresent = true
                avatarView.gazeTargetX = st.normX
                avatarView.gazeTargetY = st.normY
            } else {
                avatarView.playerPresent = false
            }

            val isFist = st.phase == HandCursorPhase.GRABBING_FIST || st.phase == HandCursorPhase.GRAB_TRIGGERED
            val confirmProg = maxOf(st.fistProgress, st.dwellProgress)
            val cardTitle = dockLabels.getOrNull(st.hoveredCardIndex)
            handOverlay.minimalMode = true
            handOverlay.engageProgress = st.engageProgress
            handOverlay.updateCursor(st.visible, st.normX, st.normY, isFist, confirmProg, cardTitle, null)

            tvMirrorBadge.text = when {
                st.phase == HandCursorPhase.IDLE && st.engageProgress >= 0.25f -> "马上出猫爪…"
                st.phase == HandCursorPhase.IDLE && st.handSeen && topH?.isChildProfile == true -> "宝宝抬掌即显 👋"
                st.phase == HandCursorPhase.IDLE && st.handSeen -> "抬掌稳举即显 👋"
                st.phase == HandCursorPhase.IDLE -> "抬掌/挥手唤猫爪"
                st.phase == HandCursorPhase.AIMING_PALM && st.dwellProgress > 0.15f -> "悬停确认中…"
                st.phase == HandCursorPhase.AIMING_PALM -> "停住选卡 · 握拳秒选"
                st.phase == HandCursorPhase.GRABBING_FIST -> "✊ 握拳确认中…"
                else -> "已选中！"
            }

            if (st.justEngaged) {
                app.voicePlayer.playMarimba()
                app.voiceOrchestrator.speak(
                    R.raw.v_hand_teach,
                    VoicePriority.AMBIENT_HINT,
                    cooldownKey = "hand_teach",
                    oncePerSession = true
                )
            }

            // 张掌移动到新卡片时仅高亮和轻脆木琴音，绝不自动点击！
            if (st.phase == HandCursorPhase.AIMING_PALM &&
                st.hoveredCardIndex in dockCards.indices &&
                st.hoveredCardIndex != selectedIndex
            ) {
                highlightCard(st.hoveredCardIndex, speak = false)
                app.voicePlayer.playMarimba()
            }

            // V8.0 视觉情境感知 1：检测到多位家人同框陪宝宝时，团团主动开启亲子暖场对话
            if (frame.poseCount >= 2 && !hasNotedMultiPerson) {
                hasNotedMultiPerson = true
                tvSpeechBubble.text = AiPetBrain.buildDynamicGreeting(app.store.state, multiPersonPresent = true)
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.0f, heartsCount = 2)
            }

            // V8.0 视觉情境感知 2：快捷魔法手势（猫爪待机时比「点赞 👍」或「比耶 ✌️」保持 0.45 秒 -> 团团互动撒爱心涨亲密度！）
            val topGesture = topH?.cannedGesture.orEmpty()
            val topScore = topH?.cannedScore ?: 0f
            if (st.phase == HandCursorPhase.IDLE &&
                (topGesture == "Thumb_Up" || topGesture == "Victory") &&
                topScore >= 0.58f
            ) {
                if (magicGestureName != topGesture) {
                    magicGestureName = topGesture
                    magicGestureStartMs = now
                } else if (now - magicGestureStartMs >= 450L && now - lastMagicGestureTriggerMs >= 5000L) {
                    lastMagicGestureTriggerMs = now
                    magicGestureStartMs = now + 5000L
                    val gotStar = app.store.recordGesturePraise()
                    val starTxt = if (gotStar) "，还收获了 1 颗互动小星星！" else "！"
                    val child = app.store.state.childName
                    tvSpeechBubble.text = if (topGesture == "Thumb_Up") {
                        "👍 喵呜～谢谢${child}给团团点赞！团团超开心，亲密度 +2$starTxt"
                    } else {
                        "✌️ 耶！团团和${child}比耶合影成功啦，亲密度 +2$starTxt"
                    }
                    tvStarPill.text = "${child}与团团 · ★ ${app.store.state.totalStars} · 亲密 ${app.store.state.petAffection}"
                    avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.4f, heartsCount = 5)
                    app.voicePlayer.playCelebrate()
                    val praiseClip = if (topGesture == "Thumb_Up") R.raw.v_magic_thumb else R.raw.v_magic_victory
                    app.voiceOrchestrator.speak(praiseClip, VoicePriority.INTERACTIVE, cooldownKey = "magic_praise", cooldownMs = 4500L)
                }
            } else if (magicGestureName.isNotEmpty() && topGesture != magicGestureName) {
                magicGestureName = ""
                magicGestureStartMs = 0L
            }

            // 只有明确握拳或悬停确认时，才真正打开卡片！
            if (st.confirmedCardIndex in dockCards.indices) {
                app.monitor.recordGestureEvent(
                    "PAW_CONFIRMED",
                    "TreehouseActivity",
                    mapOf(
                        "mode" to if (st.dwellProgress >= 0.99f) "dwell" else "fist",
                        "target" to (dockLabels.getOrNull(st.confirmedCardIndex) ?: "#${st.confirmedCardIndex}")
                    )
                )
                handOverlay.triggerGrabBurst(st.normX, st.normY)
                dockCards[st.confirmedCardIndex].performClick()
            }
        }
    }

    override fun onHandStatus(available: Boolean, message: String) {
        if (!available) runOnUiThread { mirrorContainer.visibility = View.GONE }
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread {
            val spkBadge = if (state.speakerName.isNotBlank()) " [${state.speakerName}]" else ""
            when (state.mode) {
                VoiceUiMode.LISTENING -> {
                    tvVoiceDot.text = when {
                        state.partialText.isNotBlank() -> "●$spkBadge 听到了：「${state.partialText}」"
                        state.inContinuousChat -> "●$spkBadge 连续对话中，请接着说…"
                        else -> "●$spkBadge 团团听见啦，请说吧…"
                    }
                    tvVoiceDot.setTextColor(DesignTokens.WARM_YELLOW)
                    avatarView.poseAction = TuantuanAvatarView.PoseAction.LISTEN_EARS
                }
                VoiceUiMode.STANDBY -> {
                    tvVoiceDot.text = if (state.wakeFreeActive) {
                        "●$spkBadge 全语音免唤醒 · 喊「你好团团」或直接说指令"
                    } else {
                        "● 全语音在线 · 喊「你好团团」· 点我直说"
                    }
                    tvVoiceDot.setTextColor(DesignTokens.BRAND_GREEN)
                    if (avatarView.poseAction == TuantuanAvatarView.PoseAction.LISTEN_EARS) {
                        avatarView.poseAction = TuantuanAvatarView.PoseAction.IDLE
                    }
                }
                else -> {
                    tvVoiceDot.text = "○ 静音待机"
                    tvVoiceDot.setTextColor(DesignTokens.MUTED_COCOA)
                }
            }
            avatarView.voiceAudioLevel = state.audioLevel
            if (::voiceHudBar.isInitialized) voiceHudBar.renderState(state)
        }
    }

    override fun onBargeInDetected(reason: String) {
        aiTurnGen.incrementAndGet()
        runOnUiThread {
            tvSpeechBubble.text = "✋ 团团停下啦，宝宝请说～"
            avatarView.triggerAction(TuantuanAvatarView.PoseAction.LISTEN_EARS, 2.0f, heartsCount = 1)
        }
    }

    override fun onSpeakerIdentified(match: SpeakerMatch) {
        runOnUiThread {
            val roleIcon = if (match.role == "child") "👧" else "👤"
            tvVoiceDot.text = "● $roleIcon 听出是${match.name}啦 · 团团在听…"
            tvVoiceDot.setTextColor(DesignTokens.WARM_YELLOW)
        }
    }

    override fun onEmotionDetected(emotion: String, event: String) {
        runOnUiThread {
            if (emotion == "HAPPY" || event == "Laughter") {
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.0f, heartsCount = 4)
            } else if (emotion == "SAD") {
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.2f, heartsCount = 3)
            }
        }
    }

    override fun onEnrollmentUpdated(state: EnrollmentState) {
        runOnUiThread {
            tvSpeechBubble.text = "🎤 声纹录入：${state.message}"
            if (!state.active && state.collectedSamples >= state.requiredSamples) {
                app.voicePlayer.playCelebrate()
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.2f, heartsCount = 4)
            } else {
                app.voicePlayer.playMarimba()
            }
        }
    }

    override fun onConversationEnded(reason: String) {
        app.aiBrainClient.clearHistory()
        runOnUiThread {
            if (!isFinishing) {
                tvSpeechBubble.text = "喵～聊天真开心呀，随时开口或者喊「你好团团」找我玩哦！"
            }
        }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            wakeFromEcoNapIfNeeded(announce = false)
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app) {
                tvSpeechBubble.text = "喵～我在呢！${app.store.state.childName}想听绘本、动一动、还是喂团团呀？"
            }
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        runOnUiThread { wakeFromEcoNapIfNeeded(announce = false) }
        if (text.contains("画廊") || text.contains("作品墙") || text.contains("看照片")) {
            runOnUiThread { GalleryWallDialog.show(this, app) }
            return
        }
        if (text.contains("寻宝") || text.contains("找东西")) {
            runOnUiThread { dispatchAction(AppAction.OpenTreasureHunt) }
            return
        }
        val visible = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val series = app.libraryManager.getSeriesSummaries(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val matchedSeries = series.firstOrNull { s ->
            text.contains(s.displayName, ignoreCase = true) ||
                (s.displayName.length >= 2 && text.contains(s.displayName.take(3), ignoreCase = true))
        }
        if (matchedSeries != null && !text.contains("回") && !text.contains("关")) {
            runOnUiThread {
                startActivity(Intent(this, BookShelfActivity::class.java).apply {
                    putExtra("initialSeries", matchedSeries.name)
                })
            }
            return
        }
        val titles = visible.map { it.title }
        // V16.3 客厅闲聊防打扰：仅在主动唤醒/连续对话或明确叫到「团团」时开放自由聊天兜底；免唤醒直说时全部控制指令/提问/讲故事仍 100% 放行！
        val allowFreeChat = !fromKeywordOnly && (app.voiceAssistant.lastUtteranceWasActiveSession || text.contains("团团"))
        val action = VoiceIntentParser.parse(
            text,
            titles,
            inReaderScene = false,
            allowConversationalFallback = allowFreeChat
        )
        if (action == null) {
            val activeSess = app.voiceAssistant.lastUtteranceWasActiveSession
            val personHere = app.voiceAssistant.isVisualPresenceRecent()
            if (!fromKeywordOnly &&
                app.config.geminiFuzzyIntentEnabled &&
                com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTry(app.config) &&
                com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTryFuzzyIntent(text, activeSess, personHere)
            ) {
                val myGen = aiTurnGen.incrementAndGet()
                val filler = Runnable {
                    if (!isFinishing && myGen == aiTurnGen.get()) {
                        tvSpeechBubble.text = "🤔 嗯…团团想一想你要做什么～"
                        app.voicePlayer.playMarimba()
                    }
                }
                homeHandler.postDelayed(filler, 1000L)
                val seriesNames = series.map { it.displayName }
                thread(name = "GeminiFuzzyIntent") {
                    val resolved = com.family.tuantuantv.ai.GeminiInteractionsClient.resolveFuzzyIntentWithReply(
                        app.config,
                        text,
                        seriesNames
                    )
                    runOnUiThread {
                        homeHandler.removeCallbacks(filler)
                        if (!isActivityResumed || isFinishing || isDestroyed || myGen != aiTurnGen.get()) return@runOnUiThread
                        if (resolved != null) {
                            if (::voiceHudBar.isInitialized) voiceHudBar.flashHeard("✨ $text")
                            if (resolved.spokenReply.isNotBlank()) {
                                tvSpeechBubble.text = "✨ ${resolved.spokenReply}"
                                app.voicePlayer.speakDynamicText(
                                    text = resolved.spokenReply,
                                    allowTts = app.config.aiTtsEnabled,
                                    speakerId = app.config.aiTtsSpeakerId,
                                    speed = app.config.aiTtsSpeed
                                )
                            }
                            dispatchAction(resolved.action)
                        } else {
                            app.monitor.recordUnmatchedUtterance(text, "TreehouseActivity")
                            if (::voiceHudBar.isInitialized) voiceHudBar.flashSuggestHelp(text)
                        }
                    }
                }
                return
            }
            app.monitor.recordUnmatchedUtterance(text, "TreehouseActivity")
            runOnUiThread {
                if (::voiceHudBar.isInitialized) voiceHudBar.flashSuggestHelp(text)
            }
            return
        }
        runOnUiThread {
            if (::voiceHudBar.isInitialized) voiceHudBar.flashHeard(text)
            dispatchAction(action)
        }
    }

    private fun dispatchAction(action: AppAction) {
        if (AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = false)) {
            return
        }
        when (action) {
            AppAction.StartDailyJourney -> {
                GuidedLearningCoordinator.startGuidedPlanFrom(this, app)
            }
            is AppAction.OpenBookByQuery -> {
                val found = app.libraryManager.findBookByTitle(action.query)
                if (found != null) openBook(found.id)
                else startActivity(Intent(this, BookShelfActivity::class.java))
            }
            AppAction.SelectHighlighted -> {
                if (SystemClock.uptimeMillis() < awaitingGuidedConfirmUntilMs) {
                    awaitingGuidedConfirmUntilMs = 0L
                    GuidedLearningCoordinator.startGuidedPlanFrom(this, app)
                } else {
                    dockCards.getOrNull(selectedIndex)?.performClick()
                }
            }
            is AppAction.SelectIndex -> {
                val idx = if (action.index1Based == -1) dockCards.lastIndex else action.index1Based - 1
                dockCards.getOrNull(idx)?.performClick()
            }
            is AppAction.OpenQuestion -> {
                val myGen = aiTurnGen.incrementAndGet()
                val spkName = app.voiceAssistant.activeSpeakerName.ifBlank { app.store.state.childName }
                val spkRole = app.voiceAssistant.activeSpeakerRole
                val emo = app.voiceAssistant.lastDetectedEmotion
                app.store.recordVoiceChat(action.question)

                // V31 UX: Reuse fresh native-audio reply for pure chitchat (0ms, avoids double LLM wait).
                val q = action.question.trim()
                val needsAgentTool = listOf("墨水屏", "推", "打开", "寻宝", "画板", "绘本", "喂", "洗澡", "睡", "记住", "运动", "数学", "故事", "找东西").any { q.contains(it) }
                val cachedNative = app.voiceAssistant.lastNativeAudioReply.trim()
                val nativeFresh = System.currentTimeMillis() - app.voiceAssistant.lastNativeAudioTsMs <= 8_000L
                val nativeMatch = app.voiceAssistant.lastNativeAudioTranscript.trim() == q
                if (!needsAgentTool && nativeFresh && nativeMatch && cachedNative.isNotBlank()) {
                    tvSpeechBubble.text = "✨ $cachedNative"
                    avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.5f, heartsCount = 3)
                    app.voicePlayer.speakDynamicText(
                        text = cachedNative,
                        allowTts = app.config.aiTtsEnabled,
                        speakerId = app.config.aiTtsSpeakerId,
                        speed = app.config.aiTtsSpeed,
                        onDone = {
                            if (!isFinishing && myGen == aiTurnGen.get() && app.config.continuousChatEnabled) {
                                app.voiceAssistant.openFollowUpListenWindow("接着聊")
                            }
                        }
                    )
                    return
                }

                tvSpeechBubble.text = "喵～团团眨眨眼想一想：「${action.question}」…"
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.LISTEN_EARS, 2.2f, heartsCount = 1)
                val thinkingFiller = Runnable {
                    if (!isFinishing && myGen == aiTurnGen.get()) {
                        tvSpeechBubble.text = "🤔 嗯…团团正在认真想一想～"
                        app.voicePlayer.playMarimba()
                    }
                }
                homeHandler.postDelayed(thinkingFiller, 1100L)
                thread(name = "AiBrainAskThread") {
                    val res = app.aiBrainClient.ask(
                        config = app.config,
                        state = app.store.state,
                        question = action.question,
                        speakerName = spkName,
                        speakerRole = spkRole,
                        emotion = emo
                    )
                    runOnUiThread {
                        homeHandler.removeCallbacks(thinkingFiller)
                        if (!isActivityResumed || isFinishing || isDestroyed || myGen != aiTurnGen.get()) return@runOnUiThread
                        val tag = if (res.source in setOf("gemini", "llm", "ct108_agent", "ct108_gemini", "gemini_native_audio")) "✨ " else "🐱 "
                        tvSpeechBubble.text = "$tag${res.reply}"
                        avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 2.5f, heartsCount = 3)
                        app.voicePlayer.speakDynamicText(
                            text = res.reply,
                            allowTts = app.config.aiTtsEnabled,
                            fallbackRawResId = if (action.question.contains("故事")) R.raw.v_story_intro else null,
                            speakerId = app.config.aiTtsSpeakerId,
                            speed = app.config.aiTtsSpeed,
                            onDone = {
                                if (!isFinishing && myGen == aiTurnGen.get() && app.config.continuousChatEnabled) {
                                    app.voiceAssistant.openFollowUpListenWindow("接着聊")
                                }
                            }
                        )
                    }
                }
            }
            else -> Unit
        }
    }

    private fun openBook(bookId: String) {
        startActivity(Intent(this, BookReaderActivity::class.java).apply {
            putExtra("bookId", bookId)
        })
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        wakeFromEcoNapIfNeeded(announce = false)
        if (keyCode == KeyEvent.KEYCODE_MENU || keyCode == KeyEvent.KEYCODE_SEARCH || keyCode == KeyEvent.KEYCODE_VOICE_ASSIST) {
            app.voicePlayer.playWake()
            app.voiceAssistant.triggerListenWindow("遥控语音键")
            tvSpeechBubble.text = "喵～团团在听呢，请说想看绘本还是做运动吧！"
            return true
        }
        if (keyCode == KeyEvent.KEYCODE_BACK) {
            val now = SystemClock.uptimeMillis()
            if (now - lastBackPressMs < 2000L) {
                finish()
            } else {
                lastBackPressMs = now
                Toast.makeText(this, "再按一次返回键退出团团小屋", Toast.LENGTH_SHORT).show()
            }
            return true
        }
        return super.onKeyDown(keyCode, event)
    }
}
