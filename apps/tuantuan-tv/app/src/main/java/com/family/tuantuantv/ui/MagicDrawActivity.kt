package com.family.tuantuantv.ui

import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.os.SystemClock
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.ai.MagicDrawEngine
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.vision.HandCursorPhase
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState
import java.io.File
import java.io.FileOutputStream
import kotlin.concurrent.thread

/**
 * V10.0 4K 客厅「隔空彩虹魔法画板」（接入 Hand2DCursorSession + AppActionNavigator）：
 * - 挥手唤出小猫爪，张掌在画纸区移动直接涂鸦，移动到顶部工具栏自动柔和磁吸握拳换颜色/贴纸/保存；
 * - 点击「✨ 画好了」后由 MagicDrawEngine 自动分析色彩与构图生成专属 AI 艺术夸奖，
 *   并把高清 PNG 作品存进家长手机后台「圆圆画廊」！
 */
class MagicDrawActivity : AppCompatActivity(),
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var drawView: MagicDrawView
    private lateinit var tvPraiseBanner: TextView
    private lateinit var miniAvatar: TuantuanAvatarView
    private lateinit var mirrorUi: MagicMirrorUi
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var cursorSession: Hand2DCursorSession

    private val colorButtons = mutableMapOf<String, TextView>()
    private lateinit var btnStickerMode: TextView
    private val gestureTargets = mutableListOf<MagneticTarget>()
    private var stickerCycleIdx = 0
    private val stickerKeys = listOf("star", "heart", "flower", "sun", "cat")
    private val stickerLabels = listOf("⭐ 星星贴", "❤️ 爱心贴", "🌸 花朵贴", "☀️ 太阳贴", "🐱 团团贴")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance

        buildUi()
        cursorSession = Hand2DCursorSession(
            activity = this,
            app = app,
            mirrorUi = mirrorUi,
            overlay = handOverlay,
            targetsProvider = { gestureTargets },
            magnetPadDp = 30f,
            idleAimHint = "移动猫爪画彩虹 🎨",
            onAfterFrame = { visible, phase, nx, ny, hit, nowMs ->
                val shouldPaint = visible && hit == null && phase == HandCursorPhase.AIMING_PALM
                drawView.updateHandStroke(nx, ny, shouldPaint, nowMs)
            }
        )
        app.voiceOrchestrator.speak(R.raw.v_draw_intro, VoicePriority.AMBIENT_HINT, cooldownKey = "draw_intro", oncePerSession = true)
    }

    private fun buildUi() {
        val root = FrameLayout(this).apply { setBackgroundColor(DesignTokens.BG_CREAM) }

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18f), dp(40f), dp(18f), dp(12f))
            clipChildren = false
        }

        // 顶栏工具条
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val btnBack = makeToolPill("◀ 返回", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() }
        topBar.addView(btnBack)
        gestureTargets.add(MagneticTarget(btnBack, "返回"))

        val palette = listOf(
            Triple("rainbow", "🌈 彩虹", Color.parseColor("#EFA94A")),
            Triple("coral", "🍓 红", Color.parseColor("#E37D6F")),
            Triple("yellow", "🌻 黄", Color.parseColor("#E5A93B")),
            Triple("blue", "☁️ 蓝", Color.parseColor("#5699C9")),
            Triple("green", "🌿 绿", Color.parseColor("#5C9E78")),
            Triple("purple", "🔮 紫", Color.parseColor("#9A72C9"))
        )
        for ((key, label, col) in palette) {
            val b = makeToolPill(label, col, Color.WHITE) { selectBrushColor(key) }
            colorButtons[key] = b
            topBar.addView(b)
            gestureTargets.add(MagneticTarget(b, label))
        }

        btnStickerMode = makeToolPill("⭐ 贴纸", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
            if (!drawView.stickerMode) {
                drawView.stickerMode = true
            } else {
                stickerCycleIdx = (stickerCycleIdx + 1) % stickerKeys.size
            }
            drawView.activeStickerKey = stickerKeys[stickerCycleIdx]
            updateToolHighlights()
            tvPraiseBanner.text = "贴纸模式：点画纸或悬停即可盖上「${stickerLabels[stickerCycleIdx]}」！（点颜色切回画笔）"
        }
        topBar.addView(btnStickerMode)
        gestureTargets.add(MagneticTarget(btnStickerMode, "切换贴纸"))

        val btnClear = makeToolPill("🧹 清空", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
            drawView.clearCanvas()
            tvPraiseBanner.text = "画纸擦得白白净净啦，重新画一幅吧！"
        }
        topBar.addView(btnClear)
        gestureTargets.add(MagneticTarget(btnClear, "清空画纸"))

        val btnSave = makeToolPill("✨ 画好了", DesignTokens.BRAND_GREEN, Color.WHITE) {
            saveAndAiPraise()
        }
        topBar.addView(btnSave)
        gestureTargets.add(MagneticTarget(btnSave, "画好了保存"))

        val btnWall = makeToolPill("🖼️ 作品墙", Color.parseColor("#6B4E9B"), Color.WHITE) {
            GalleryWallDialog.show(this, app)
        }
        topBar.addView(btnWall)
        gestureTargets.add(MagneticTarget(btnWall, "打开作品墙"))

        val btnToBook = makeToolPill("📖 变成绘本", Color.parseColor("#E08B3E"), Color.WHITE) {
            turnDrawingIntoBook()
        }
        topBar.addView(btnToBook)
        gestureTargets.add(MagneticTarget(btnToBook, "把画变成绘本"))

        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        mirrorUi = Hand2DCursorSession.createMagicMirror(this, app.config.mirrorCamera, "挥手开画")
        topBar.addView(mirrorUi.container, LinearLayout.LayoutParams(dp(88f), dp(54f)))

        shell.addView(topBar)

        // 中央 4K 画纸画框
        val canvasFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@MagicDrawActivity, true, DesignTokens.WOOD_BORDER, 24f)
            setPadding(dp(6f), dp(6f), dp(6f), dp(6f))
            elevation = 6f
            outlineProvider = android.view.ViewOutlineProvider.BACKGROUND
            clipToOutline = true
        }
        drawView = MagicDrawView(this).apply {
            onStrokeFeedback = { app.voicePlayer.playPentatonicNote((SystemClock.uptimeMillis() / 120L % 5).toInt()) }
        }
        canvasFrame.addView(drawView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        shell.addView(canvasFrame, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ).apply { topMargin = dp(10f); bottomMargin = dp(10f) })

        // 底部 AI 夸夸条（左侧让出 96dp 给伴画团团，绝不重叠！）
        tvPraiseBanner = TextView(this).apply {
            text = "挥挥手唤出小猫爪，在画纸上轻轻移动就能画出彩虹画！画完点「✨ 画好了」团团给你点评哦～"
            textSize = 15.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@MagicDrawActivity, Color.parseColor("#F2FFFDF7"), DesignTokens.WOOD_BORDER, 1.3f, 20f)
            setPadding(dp(18f), dp(7f), dp(18f), dp(7f))
            isSingleLine = true
            ellipsize = android.text.TextUtils.TruncateAt.END
            elevation = 6f
        }
        shell.addView(tvPraiseBanner, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply {
            gravity = Gravity.CENTER_HORIZONTAL
            marginStart = dp(96f)
            marginEnd = dp(18f)
        })

        root.addView(shell, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        // 左下角伴画团团（82×82dp 精致画框）
        val petFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@MagicDrawActivity, true, DesignTokens.WOOD_BORDER, 18f)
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
        }
        petFrame.addView(miniAvatar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(petFrame, FrameLayout.LayoutParams(dp(82f), dp(82f), Gravity.BOTTOM or Gravity.START).apply {
            setMargins(dp(14f), 0, 0, dp(10f))
        })

        handOverlay = Hand2DCursorSession.createOverlay(this)
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
        updateToolHighlights()
    }

    private fun selectBrushColor(key: String) {
        drawView.stickerMode = false
        drawView.activeColorKey = key
        updateToolHighlights()
    }

    private fun updateToolHighlights() {
        for ((k, btn) in colorButtons) {
            val active = !drawView.stickerMode && drawView.activeColorKey == k
            btn.alpha = if (active) 1f else 0.72f
            btn.scaleX = if (active) 1.08f else 1f
            btn.scaleY = if (active) 1.08f else 1f
        }
        btnStickerMode.text = if (drawView.stickerMode) stickerLabels[stickerCycleIdx] else "⭐ 贴纸"
        btnStickerMode.background = DesignTokens.makePill(
            this,
            if (drawView.stickerMode) DesignTokens.WARM_YELLOW else DesignTokens.GLASS_LIGHT
        )
    }

    private val creatingBook = java.util.concurrent.atomic.AtomicBoolean(false)
    private val savingDrawing = java.util.concurrent.atomic.AtomicBoolean(false)
    @Volatile private var bridgeDialogShown = false

    private fun turnDrawingIntoBook() {
        if (!drawView.hasContent()) {
            tvPraiseBanner.text = "先画一点彩虹或小动物，团团再把它变成有声绘本哦！"
            app.voicePlayer.playPop()
            return
        }
        if (!app.hubClient.isConfigured(app.config)) {
            tvPraiseBanner.text = "还没有连上 CT 108 统一大脑，请先完成局域网配置哦～"
            return
        }
        if (!creatingBook.compareAndSet(false, true)) {
            tvPraiseBanner.text = "📖 团团正在努力编故事中，马上就好哦～"
            return
        }
        val stats = drawView.collectStats()
        val praise = MagicDrawEngine.analyzeAndPraise(stats, app.store.state.childName)
        val bmp = drawView.exportBitmap()
        tvPraiseBanner.text = "📖 团团正在把你的画编成有声插画绘本，马上就好…"
        app.voicePlayer.playPop()
        thread(name = "DrawToBook", isDaemon = true) {
            try {
                val imgB64 = com.family.tuantuantv.ai.GeminiInteractionsClient.encodeBitmapToSmallJpegBase64(bmp)
                bmp.recycle()
                val man = app.hubClient.createProgressiveBook(
                    app.config,
                    topic = praise.title,
                    refImageB64 = imgB64,
                    pageCount = 6,
                    autoPushBoard = true
                )
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    if (man != null) {
                        startActivity(android.content.Intent(this, ProgressiveBookActivity::class.java).apply {
                            putExtra("book_id", man.bookId)
                            putExtra("manifest_json", man.rawJson)
                        })
                    } else {
                        tvPraiseBanner.text = "生成绘本遇到一点波动，稍后再点「变成绘本」试试吧！"
                    }
                }
            } finally {
                creatingBook.set(false)
            }
        }
    }

    private fun saveAndAiPraise() {
        if (!drawView.hasContent()) {
            tvPraiseBanner.text = "先在画纸上画几笔彩虹或盖颗小星星，团团再帮你珍藏哦！"
            app.voicePlayer.playPop()
            return
        }
        if (!savingDrawing.compareAndSet(false, true)) return
        val stats = drawView.collectStats()
        val praise = MagicDrawEngine.analyzeAndPraise(stats, app.store.state.childName)
        val bmp = drawView.exportBitmap()
        val fileName = "draw_${System.currentTimeMillis()}.png"
        // V34.0 先同步落盘保证「画好了」立刻可见，再异步触发 AI 夸夸
        try {
            val outFile = File(app.drawingsDir, fileName)
            FileOutputStream(outFile).use { bmp.compress(Bitmap.CompressFormat.PNG, 90, it) }
            app.store.recordDrawingSaved(fileName, praise.title, praise.comment)
        } catch (_: Exception) {
        }

        tvPraiseBanner.text = "🎨 ${praise.comment}"
        miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.8f, heartsCount = 5)
        app.voicePlayer.playCelebrate()
        app.voiceOrchestrator.speak(R.raw.v_draw_praise, VoicePriority.INTERACTIVE)

        val willShowBridge = app.guidedCoordinator.isWaitingForType(AiLessonType.MAGIC_DRAW)
        bridgeDialogShown = willShowBridge
        thread(name = "SaveDrawingThread") {
            try {
                val imgB64 = com.family.tuantuantv.ai.GeminiInteractionsClient.encodeBitmapToSmallJpegBase64(bmp)
                bmp.recycle()

                var finalComment: String? = null
                if (!imgB64.isNullOrBlank() && app.hubClient.isConfigured(app.config)) {
                    val hubRes = app.hubClient.uploadGalleryAndPraise(
                        app.config,
                        praise.title,
                        imgB64,
                        praise.comment
                    )
                    if (hubRes != null && hubRes.aiComment.isNotBlank()) {
                        finalComment = hubRes.aiComment
                    }
                }
                if (finalComment == null && !imgB64.isNullOrBlank() &&
                    com.family.tuantuantv.ai.GeminiInteractionsClient.isVisionReady(app.config)
                ) {
                    finalComment = com.family.tuantuantv.ai.GeminiInteractionsClient.praiseDrawing(
                        app.config,
                        app.store.state,
                        imgB64
                    )
                }
                if (!finalComment.isNullOrBlank()) {
                    val gemComment = finalComment
                    app.store.updateDrawingComment(fileName, gemComment)
                    runOnUiThread {
                        if (!isFinishing && !isDestroyed && !bridgeDialogShown) {
                            tvPraiseBanner.text = "✨ $gemComment"
                            miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.5f, heartsCount = 6)
                            app.voicePlayer.speakDynamicText(
                                text = gemComment,
                                allowTts = app.config.aiTtsEnabled,
                                speakerId = app.config.aiTtsSpeakerId,
                                speed = app.config.aiTtsSpeed
                            )
                        }
                    }
                }
            } catch (_: Exception) {
            } finally {
                savingDrawing.set(false)
            }
        }
        if (willShowBridge) {
            val handoff = app.guidedCoordinator.markCurrentLessonCompleted(
                AiLessonType.MAGIC_DRAW,
                app.store.state.childName
            )
            if (handoff != null) {
                tvPraiseBanner.postDelayed({
                    if (!isFinishing && !isDestroyed) LessonCompleteBridgeDialog.show(this, app, handoff)
                }, 1700L)
            }
        }
    }

    private fun makeToolPill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        textSize = 13f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(this@MagicDrawActivity, bg)
        setPadding(dp(9f), dp(5f), dp(9f), dp(5f))
        isFocusable = true
        isClickable = true
        layoutParams = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(5f) }
        setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
        setOnClickListener {
            app.voicePlayer.playConfirm()
            onClick()
        }
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    override fun onResume() {
        super.onResume()
        cursorSession.onResume()
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.start()
        }
    }

    override fun onPause() {
        super.onPause()
        cursorSession.onPause()
        app.voicePlayer.stopVoiceForBargeIn()
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        cursorSession.onDestroy()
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
        runOnUiThread {
            // V34.0 「换颜色」优先处理；导航/游戏词（如「玩红绿灯」）绝不被单字颜色劫持！
            if (text.contains("换颜色") || text.contains("换个颜色") || text.contains("换画笔")) {
                val keys = listOf("coral", "yellow", "blue", "green", "purple", "rainbow")
                val nextIdx = (keys.indexOf(drawView.activeColorKey) + 1) % keys.size
                selectBrushColor(keys[nextIdx])
                voiceHudBar.flashHeard(text)
                return@runOnUiThread
            }
            val isNavOrGame = listOf("红绿灯", "木头人", "绿灯", "黄灯", "蓝天", "打开", "去", "玩", "回", "返回", "退出", "看", "听").any { text.contains(it) }
            if (!isNavOrGame) {
                when {
                    text.contains("红") -> { selectBrushColor("coral"); voiceHudBar.flashHeard(text); return@runOnUiThread }
                    text.contains("黄") -> { selectBrushColor("yellow"); voiceHudBar.flashHeard(text); return@runOnUiThread }
                    text.contains("蓝") -> { selectBrushColor("blue"); voiceHudBar.flashHeard(text); return@runOnUiThread }
                    text.contains("绿") -> { selectBrushColor("green"); voiceHudBar.flashHeard(text); return@runOnUiThread }
                    text.contains("紫") -> { selectBrushColor("purple"); voiceHudBar.flashHeard(text); return@runOnUiThread }
                    text.contains("彩虹") -> { selectBrushColor("rainbow"); voiceHudBar.flashHeard(text); return@runOnUiThread }
                }
            }
            when {
                text.contains("贴纸") || text.contains("星星") -> { btnStickerMode.performClick(); voiceHudBar.flashHeard(text) }
                text.contains("清空") || text.contains("重写") || text.contains("擦掉") -> { drawView.clearCanvas(); voiceHudBar.flashHeard(text) }
                text.contains("画好了") || text.contains("保存") || text.contains("画完") -> { saveAndAiPraise(); voiceHudBar.flashHeard(text) }
                text.contains("画廊") || text.contains("作品墙") || text.contains("看照片") -> { GalleryWallDialog.show(this, app); voiceHudBar.flashHeard(text) }
                else -> {
                    val action = VoiceIntentParser.parse(text, emptyList(), false)
                    VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, action)
                }
            }
        }
    }
}
