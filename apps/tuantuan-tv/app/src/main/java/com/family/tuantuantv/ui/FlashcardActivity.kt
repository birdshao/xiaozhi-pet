package com.family.tuantuantv.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiAdaptiveDifficulty
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.learning.SpacedRepetitionEngine
import com.family.tuantuantv.learning.SpeakAloudTrainer
import com.family.tuantuantv.learning.SpeakMatchLevel
import com.family.tuantuantv.library.EncyclopediaCard
import com.family.tuantuantv.library.FlashcardQuizEngine
import com.family.tuantuantv.library.FlashcardQuizRound
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.vision.HandCursorPhase
import com.family.tuantuantv.vision.HandFrameResult
import com.family.tuantuantv.vision.HandGestureEngine
import com.family.tuantuantv.vision.PalmFistCursorController
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V7.0 安静亲子早教「双语闪卡点读与听音找一找」：
 * - 盘活全量 66 张手绘水彩百科卡片 + 66 条离线中英双语发音，零网络零准备即点即学；
 * - 「看图点读」大图双语翻卡朗读 + 「听音找一找」三选一零惩罚趣味听辨；
 * - 100% 统一挥手猫爪 + 32dp 磁吸命中 + 遥控器左右键 + 灵犀指针 + 语音控制！
 */
class FlashcardActivity : AppCompatActivity(),
    HandGestureEngine.Listener,
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var btnBack: TextView
    private lateinit var btnModeToggle: TextView
    private lateinit var tvStatusBanner: TextView
    private lateinit var tvScoreBadge: TextView
    private lateinit var stageContainer: FrameLayout
    private lateinit var miniAvatar: TuantuanAvatarView
    private lateinit var mirrorContainer: FrameLayout
    private lateinit var mirrorPreview: PreviewView
    private lateinit var tvMirrorStatus: TextView
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var voiceHudBar: GlobalVoiceHudBar

    private val themeBtns = mutableMapOf<String, TextView>()
    private val gestureTargets = mutableListOf<MagneticTarget>()
    private var lastHoveredView: View? = null

    private var currentTheme = "animals"
    private var studyMode = 0 // 0=看图点读, 1=听音找一找, 2=🎤跟着团团大声读
    private var cards: List<EncyclopediaCard> = emptyList()
    private var cardIdx = 0
    private var quizEngine: FlashcardQuizEngine? = null
    private var currentRound: FlashcardQuizRound? = null
    private val quizOptionViews = mutableMapOf<String, LinearLayout>()
    private val adaptiveDiff = AiAdaptiveDifficulty()
    private var speakListeningActive = false
    private var speakPeakAudio = 0f
    private var speakAwardedForCard = false
    private var quizRoundSolved = false
    private var guidedSessionCards = 0
    private var guidedHandoffShown = false
    private val handler = Handler(Looper.getMainLooper())

    private lateinit var handEngine: HandGestureEngine
    private val palmFist2D = PalmFistCursorController(free2DMode = true)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        currentTheme = intent.getStringExtra("theme") ?: "animals"
        studyMode = if (intent.getBooleanExtra("quizMode", false)) 1 else 0
        handEngine = HandGestureEngine(this).apply { setListener(this@FlashcardActivity) }

        buildUi()
        loadTheme(currentTheme)
        app.voiceOrchestrator.speak(R.raw.v_flashcard_intro, VoicePriority.AMBIENT_HINT, cooldownKey = "fc_intro", oncePerSession = true)
    }

    private fun buildUi() {
        val root = FrameLayout(this)

        val bgImg = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            ArtAssets.loadBitmap(this@FlashcardActivity, "art/bg_bookshelf.jpg", 1920)?.let { setImageBitmap(it) }
        }
        root.addView(bgImg, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(View(this).apply { setBackgroundColor(Color.parseColor("#CCFAF3E6")) }, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24f), dp(40f), dp(24f), dp(14f))
            clipChildren = false
        }

        // 顶栏
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        btnBack = makePill("◀ 返回", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() }
        topBar.addView(btnBack)

        val shortLabels = mapOf("animals" to "动物", "fruits" to "水果", "vehicles" to "交通", "colors" to "颜色", "numbers" to "数字")
        themeBtns.clear()
        for ((k, _) in app.encyclopedia.availableThemes()) {
            val b = makePill(shortLabels[k] ?: k, DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) { loadTheme(k) }
            themeBtns[k] = b
            topBar.addView(b)
        }

        btnModeToggle = makePill(modeToggleLabel(), DesignTokens.SKY_BLUE, Color.WHITE) {
            studyMode = (studyMode + 1) % 3
            btnModeToggle.text = modeToggleLabel()
            renderStage()
        }
        topBar.addView(btnModeToggle)

        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        tvScoreBadge = TextView(this).apply {
            text = "★ 0"
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@FlashcardActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1.5f)
            setPadding(dp(14f), dp(6f), dp(14f), dp(6f))
        }
        topBar.addView(tvScoreBadge, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(10f) })

        mirrorContainer = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@FlashcardActivity, true, DesignTokens.WOOD_BORDER, 14f)
            setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
            elevation = 6f
        }
        mirrorPreview = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            scaleX = if (app.config.mirrorCamera) -1f else 1f
        }
        mirrorContainer.addView(mirrorPreview, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        tvMirrorStatus = TextView(this).apply {
            text = "挥手唤猫爪"
            textSize = 10f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@FlashcardActivity, Color.parseColor("#B0423125"))
            setPadding(dp(6f), dp(1f), dp(6f), dp(1f))
        }
        mirrorContainer.addView(tvMirrorStatus, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(2f) })
        topBar.addView(mirrorContainer, LinearLayout.LayoutParams(dp(84f), dp(52f)))

        shell.addView(topBar)

        // 中央主舞台
        stageContainer = FrameLayout(this).apply {
            clipChildren = false
            clipToPadding = false
            setPadding(0, dp(10f), 0, dp(8f))
        }
        shell.addView(stageContainer, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ))

        // 底部鼓励语（左右留足 106dp 净空，彻底避免压盖左下角伴读小猫！）
        tvStatusBanner = TextView(this).apply {
            text = "点卡片或按左右键，跟着团团读中英文吧！"
            textSize = 16.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@FlashcardActivity, Color.parseColor("#F0FFFDF7"), DesignTokens.WOOD_BORDER, 1.4f, 22f)
            setPadding(dp(22f), dp(7f), dp(22f), dp(7f))
            elevation = 6f
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
        }
        shell.addView(tvStatusBanner, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply {
            gravity = Gravity.CENTER_HORIZONTAL
            marginStart = dp(106f)
            marginEnd = dp(106f)
        })

        root.addView(shell, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        // 左下角水彩团团伴读小猫（精致 92×92dp，与居中横幅互不干扰）
        val petFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@FlashcardActivity, true, DesignTokens.WOOD_BORDER, 20f)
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
        petFrame.addView(miniAvatar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(petFrame, FrameLayout.LayoutParams(dp(92f), dp(92f), Gravity.BOTTOM or Gravity.START).apply {
            setMargins(dp(18f), 0, 0, dp(12f))
        })

        handOverlay = HomeHandOverlayView(this).apply {
            isFocusable = false
            isClickable = false
            elevation = dp(24f).toFloat()
            translationZ = dp(24f).toFloat()
        }
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
    }

    private fun makePill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        textSize = 13.5f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(this@FlashcardActivity, bg)
        setPadding(dp(11f), dp(6f), dp(11f), dp(6f))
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

    private fun modeToggleLabel(): String = when (studyMode) {
        0 -> "切换：听音找一找"
        1 -> "切换：🎤 开口跟读"
        else -> "切回：看图点读"
    }

    private fun themeMasteryLabel(): String {
        val stats = SpacedRepetitionEngine.computeThemeStats(
            listOf(currentTheme to currentTheme),
            { app.encyclopedia.cardsByTheme(it) },
            app.store.state
        ).firstOrNull()
        val pct = stats?.masteryPercent ?: 0
        return "熟练 ${pct}%"
    }

    private fun loadTheme(theme: String) {
        currentTheme = theme
        // V12.0 采用 SM-2 科学混排队列：到期复习词优先 + 少量新词 + 末尾巩固词
        cards = SpacedRepetitionEngine.buildSmartDeck(app.encyclopedia.cardsByTheme(theme), app.store.state)
        cardIdx = 0
        adaptiveDiff.reset()
        quizEngine = FlashcardQuizEngine(cards)
        for ((k, b) in themeBtns) {
            val active = k == theme
            b.background = DesignTokens.makePill(this, if (active) DesignTokens.BRAND_GREEN else DesignTokens.GLASS_LIGHT)
            b.setTextColor(if (active) Color.WHITE else DesignTokens.INK_COCOA)
        }
        renderStage()
    }

    private fun resetTargets() {
        gestureTargets.clear()
        lastHoveredView = null
        gestureTargets.add(MagneticTarget(btnBack, "返回"))
        gestureTargets.add(MagneticTarget(btnModeToggle, btnModeToggle.text.toString()))
        themeBtns.forEach { (_, btn) -> gestureTargets.add(MagneticTarget(btn, btn.text.toString())) }
    }

    private fun renderStage() {
        stageContainer.removeAllViews()
        resetTargets()
        speakListeningActive = false
        if (cards.isEmpty()) return
        when (studyMode) {
            1 -> renderQuizStage()
            2 -> renderSpeakAloudStage()
            else -> renderReadStage()
        }
    }

    private fun renderReadStage() {
        stageContainer.removeAllViews()
        resetTargets()
        val card = cards[cardIdx.coerceIn(0, cards.lastIndex)]
        tvScoreBadge.text = "${themeMasteryLabel()} · ${cardIdx + 1}/${cards.size}"

        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
        }

        val btnPrev = makePill("◀ 上一张", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
            cardIdx = (cardIdx - 1 + cards.size) % cards.size
            renderReadStage()
        }.apply { textSize = 20f; setPadding(dp(24f), dp(16f), dp(24f), dp(16f)) }

        val bigCard = buildVisualCard(card, big = true) { speakCardWord(card) }

        val btnNext = makePill("下一张 ▶", DesignTokens.BRAND_GREEN, Color.WHITE) {
            cardIdx = (cardIdx + 1) % cards.size
            renderReadStage()
        }.apply { textSize = 20f; setPadding(dp(24f), dp(16f), dp(24f), dp(16f)) }

        row.addView(btnPrev, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            marginEnd = dp(24f)
        })
        row.addView(bigCard, LinearLayout.LayoutParams(dp(310f), dp(296f)))
        row.addView(btnNext, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            marginStart = dp(24f)
        })

        gestureTargets.add(MagneticTarget(btnPrev, "上一张"))
        gestureTargets.add(MagneticTarget(bigCard, "再读一遍"))
        gestureTargets.add(MagneticTarget(btnNext, "下一张"))

        stageContainer.addView(row, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        val guidedTip = intent.getStringExtra(GuidedLearningCoordinator.EXTRA_PARENT_TIP).orEmpty()
        tvStatusBanner.text = if (app.guidedCoordinator.isWaitingForType(AiLessonType.FLASHCARD_DRILL)) {
            val doneNow = (guidedSessionCards + 1).coerceAtMost(3)
            "✨ 领学进度 $doneNow/3 · ${card.zh} · ${card.en}${if (guidedTip.isNotBlank() && app.config.showParentSubtitle) "（$guidedTip）" else ""}"
        } else {
            "${card.zh} · ${card.en}（点击卡片重读，或按左右键翻卡）"
        }
        bigCard.requestFocus()
        app.store.recordFlashcardExposure(card.id, currentTheme)
        speakCardWord(card)
        maybeAdvanceGuidedFlashcard()
    }

    private fun maybeAdvanceGuidedFlashcard() {
        if (guidedHandoffShown || !app.guidedCoordinator.isWaitingForType(AiLessonType.FLASHCARD_DRILL)) return
        guidedSessionCards++
        if (guidedSessionCards >= 3) {
            guidedHandoffShown = true
            val handoff = app.guidedCoordinator.markCurrentLessonCompleted(
                AiLessonType.FLASHCARD_DRILL,
                app.store.state.childName
            ) ?: return
            handler.postDelayed({
                if (!isFinishing) {
                    LessonCompleteBridgeDialog.show(this, app, handoff)
                }
            }, 1200L)
        }
    }

    /** V12.0 第 3 学习模式：「🎤 跟着团团大声读」口语输出训练（3 岁童声友好零挫败判定） */
    private fun renderSpeakAloudStage() {
        stageContainer.removeAllViews()
        resetTargets()
        val card = cards[cardIdx.coerceIn(0, cards.lastIndex)]
        tvScoreBadge.text = "🎤 ${themeMasteryLabel()} · ${cardIdx + 1}/${cards.size}"
        speakPeakAudio = 0f
        speakAwardedForCard = false
        speakListeningActive = false

        val wrap = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
        }

        val bigCard = buildVisualCard(card, big = true) { startSpeakPromptForCard(card) }
        val sideCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(28f), 0, 0, 0)
        }
        val btnMic = makePill("🎤 跟着团团大声读", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            startSpeakPromptForCard(card)
        }.apply {
            textSize = 22f
            setPadding(dp(26f), dp(16f), dp(26f), dp(16f))
        }
        val btnNext = makePill("下一张词卡 ▶", DesignTokens.BRAND_GREEN, Color.WHITE) {
            cardIdx = (cardIdx + 1) % cards.size
            renderSpeakAloudStage()
        }.apply {
            textSize = 18f
            setPadding(dp(22f), dp(12f), dp(22f), dp(12f))
        }
        sideCol.addView(btnMic, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = dp(18f)
        })
        sideCol.addView(btnNext)

        wrap.addView(bigCard, LinearLayout.LayoutParams(dp(296f), dp(292f)))
        wrap.addView(sideCol)
        stageContainer.addView(wrap, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        gestureTargets.add(MagneticTarget(bigCard, "重听示范"))
        gestureTargets.add(MagneticTarget(btnMic, "大声跟读"))
        gestureTargets.add(MagneticTarget(btnNext, "下一张"))
        btnMic.requestFocus()
        startSpeakPromptForCard(card)
    }

    private fun startSpeakPromptForCard(card: EncyclopediaCard) {
        speakPeakAudio = 0f
        speakAwardedForCard = false
        speakListeningActive = false
        tvStatusBanner.text = "先听团团读一遍：「${card.zh} · ${card.en}」…"
        val resId = resources.getIdentifier("v_word_${card.id}", "raw", packageName)
        val openedOnce = java.util.concurrent.atomic.AtomicBoolean(false)
        val openMic = {
            if (openedOnce.compareAndSet(false, true) && !isFinishing && !isDestroyed && studyMode == 2) {
                speakListeningActive = true
                tvStatusBanner.text = "🎤 轮到${app.store.state.childName}大声读出来：「${card.zh} · ${card.en}」！"
                app.voicePlayer.playWake()
                app.voiceAssistant.triggerListenWindow("开口跟读")
            }
        }
        if (resId != 0) {
            handler.postDelayed({ openMic() }, 4000L)
            app.voiceOrchestrator.speak(resId, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) { runOnUiThread(openMic) }
        } else {
            openMic()
        }
    }

    private fun finishSpeakAloud(card: EncyclopediaCard, recognizedText: String) {
        if (speakAwardedForCard || studyMode != 2) return
        val outcome = SpeakAloudTrainer.evaluate(card, recognizedText, speakPeakAudio, app.store.state.childName)
        if (outcome.level == SpeakMatchLevel.WAITING) return

        speakAwardedForCard = true
        speakListeningActive = false
        val clear = outcome.level == SpeakMatchLevel.EXACT_CLEAR
        app.store.recordSpeakAloud(card.id, currentTheme, clearMatch = clear)
        maybeAdvanceGuidedFlashcard()
        tvStatusBanner.text = "🌟 ${outcome.message}"
        tvScoreBadge.text = "🎤 ${themeMasteryLabel()} · ${cardIdx + 1}/${cards.size}"
        miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.2f, heartsCount = 5)
        app.voicePlayer.playCelebrate()
        val advanceOnce = java.util.concurrent.atomic.AtomicBoolean(false)
        val goNextCard: () -> Unit = {
            if (advanceOnce.compareAndSet(false, true)) {
                handler.postDelayed({
                    if (!isFinishing && !isDestroyed && studyMode == 2) {
                        cardIdx = (cardIdx + 1) % cards.size
                        renderSpeakAloudStage()
                    }
                }, 900L)
            }
        }
        handler.postDelayed({ goNextCard() }, 4000L)
        app.voiceOrchestrator.speak(R.raw.v_speak_encourage, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
            goNextCard()
        }
    }

    private fun renderQuizStage() {
        val eng = quizEngine ?: return
        val round = eng.nextRound() ?: return
        currentRound = round
        quizRoundSolved = false
        stageContainer.removeAllViews()
        resetTargets()
        tvScoreBadge.text = "★ ${eng.score}"

        val wrap = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            clipChildren = false
        }

        val btnReplay = makePill("🔊 再听一遍团团读", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            speakCardWord(round.target)
        }.apply { textSize = 18f; setPadding(dp(22f), dp(9f), dp(22f), dp(9f)) }
        wrap.addView(btnReplay, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(16f) })
        gestureTargets.add(MagneticTarget(btnReplay, "再听一遍"))

        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
        }
        var firstOpt: View? = null
        quizOptionViews.clear()
        val circles = listOf("①", "②", "③", "④")
        round.options.forEachIndexed { idx, opt ->
            val c = buildVisualCard(opt, big = false, indexBadge = circles.getOrElse(idx) { "${idx + 1}" }) {
                onQuizOptionPicked(round, opt)
            }
            quizOptionViews[opt.id] = c
            if (firstOpt == null) firstOpt = c
            gestureTargets.add(MagneticTarget(c, opt.zh))
            row.addView(c, LinearLayout.LayoutParams(dp(236f), dp(242f)).apply {
                setMargins(dp(10f), 0, dp(10f), 0)
            })
        }
        wrap.addView(row)
        stageContainer.addView(wrap, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        tvStatusBanner.text = "听音找一找：哪一张是「${round.target.zh} · ${round.target.en}」呀？"
        firstOpt?.requestFocus()
        speakCardWord(round.target)
    }

    private fun onQuizOptionPicked(round: FlashcardQuizRound, picked: EncyclopediaCard) {
        if (quizRoundSolved) return
        val eng = quizEngine ?: return
        val hit = eng.checkAnswer(round, picked)
        app.store.recordFlashcardQuiz(round.target.id, currentTheme, hit)
        if (hit) {
            quizRoundSolved = true
            adaptiveDiff.recordHit()
            maybeAdvanceGuidedFlashcard()
            tvScoreBadge.text = "★ ${eng.score}"
            tvStatusBanner.text = if (adaptiveDiff.consecutiveHits >= 3) {
                "连对 ${adaptiveDiff.consecutiveHits} 题太厉害啦！这就是「${picked.zh} · ${picked.en}」！★"
            } else {
                "找对啦！这就是「${picked.zh} · ${picked.en}」！★"
            }
            miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.0f, heartsCount = 4)
            app.voicePlayer.playCelebrate()
            if (eng.score % 5 == 0) {
                app.store.recordGameCompleted("flashcard_$currentTheme", 5, gameKind = "pop")
            }
            val resId = resources.getIdentifier("v_word_${picked.id}", "raw", packageName)
            val speech = if (resId != 0) resId else R.raw.v_praise_1
            app.voiceOrchestrator.speak(speech, VoicePriority.INTERACTIVE) {
                handler.postDelayed({ if (!isFinishing && studyMode == 1) renderQuizStage() }, 650L)
            }
        } else {
            adaptiveDiff.recordMiss()
            // 零惩罚温柔纠偏 + 连续答偏 2 次自动点亮正确卡片柔光提示！
            if (adaptiveDiff.shouldShowGentleHint) {
                quizOptionViews[round.target.id]?.let { targetCard ->
                    targetCard.background = DesignTokens.makeParchmentCard(this, true, DesignTokens.BRAND_GREEN, 28f)
                    DesignTokens.animateSquishyFocus(targetCard, true)
                }
                tvStatusBanner.text = "💡 团团偷偷提示：亮绿框的那一张就是「${round.target.zh} · ${round.target.en}」哦！"
            } else {
                tvStatusBanner.text = "这是「${picked.zh} · ${picked.en}」哦，咱们再找找「${round.target.zh}」吧！"
            }
            miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 1.4f, heartsCount = 1)
            app.voicePlayer.playPop()
            val pickedRes = resources.getIdentifier("v_word_${picked.id}", "raw", packageName)
            if (pickedRes != 0) {
                app.voiceOrchestrator.speak(pickedRes, VoicePriority.INTERACTIVE) {
                    app.voiceOrchestrator.speak(R.raw.v_pop_try_target, VoicePriority.GAME_CUE, cooldownKey = "fc_try", cooldownMs = 3500L)
                }
            } else {
                app.voiceOrchestrator.speak(R.raw.v_pop_try_target, VoicePriority.GAME_CUE, cooldownKey = "fc_try", cooldownMs = 3500L)
            }
        }
    }

    private fun buildVisualCard(
        card: EncyclopediaCard,
        big: Boolean,
        indexBadge: String? = null,
        onClick: () -> Unit
    ): LinearLayout {
        val accent = card.colorHex?.let {
            try { Color.parseColor(it) } catch (_: Exception) { DesignTokens.WARM_YELLOW }
        } ?: DesignTokens.WARM_YELLOW
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(14f), dp(10f), dp(14f), dp(10f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@FlashcardActivity, false, accent, 28f)
            elevation = 9f

            if (!indexBadge.isNullOrBlank()) {
                addView(TextView(this@FlashcardActivity).apply {
                    text = indexBadge
                    textSize = 15f
                    setTextColor(accent)
                    paint.isFakeBoldText = true
                    gravity = Gravity.CENTER
                })
            }

            val bmp = app.encyclopedia.loadBitmap(card)
            if (bmp != null) {
                addView(ImageView(this@FlashcardActivity).apply {
                    scaleType = ImageView.ScaleType.FIT_CENTER
                    setImageBitmap(bmp)
                }, LinearLayout.LayoutParams(dp(if (big) 196f else 136f), dp(if (big) 196f else 136f)))
            } else {
                addView(TextView(this@FlashcardActivity).apply {
                    text = card.badgeText ?: card.zh
                    textSize = if (big) 76f else 54f
                    setTextColor(Color.WHITE)
                    paint.isFakeBoldText = true
                    gravity = Gravity.CENTER
                    background = DesignTokens.makePill(this@FlashcardActivity, accent, Color.WHITE, 3f, 999f)
                }, LinearLayout.LayoutParams(dp(if (big) 170f else 132f), dp(if (big) 170f else 132f)))
            }

            addView(TextView(this@FlashcardActivity).apply {
                text = card.zh
                textSize = if (big) 32f else 24f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                setPadding(0, dp(10f), 0, 0)
            })
            if (card.en.isNotBlank()) {
                addView(TextView(this@FlashcardActivity).apply {
                    text = card.en
                    textSize = if (big) 21f else 16f
                    setTextColor(DesignTokens.BRAND_GREEN)
                    paint.isFakeBoldText = true
                    gravity = Gravity.CENTER
                })
            }

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@FlashcardActivity, f, accent, 28f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) app.voicePlayer.playMarimba()
            }
            setOnClickListener { onClick() }
        }
    }

    private fun speakCardWord(card: EncyclopediaCard) {
        miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 1.5f, heartsCount = 1)
        val resId = resources.getIdentifier("v_word_${card.id}", "raw", packageName)
        if (resId != 0) {
            app.voiceOrchestrator.speak(resId, VoicePriority.INTERACTIVE)
        }
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        val focused = currentFocus ?: window.decorView.findFocus()
        val focusInStage = focused == null || run {
            var p: android.view.ViewParent? = focused.parent
            var inside = false
            while (p != null) {
                if (p === stageContainer) { inside = true; break }
                p = p.parent
            }
            inside
        }
        if (studyMode != 1 && cards.isNotEmpty() && focusInStage) {
            if (keyCode == KeyEvent.KEYCODE_DPAD_RIGHT) {
                cardIdx = (cardIdx + 1) % cards.size
                if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                return true
            }
            if (keyCode == KeyEvent.KEYCODE_DPAD_LEFT) {
                cardIdx = (cardIdx - 1 + cards.size) % cards.size
                if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                return true
            }
        }
        return super.onKeyDown(keyCode, event)
    }

    override fun onResume() {
        super.onResume()
        val poseOnly = com.family.tuantuantv.vision.MediaPipeModelPool.gestureImageModel == null
        palmFist2D.applyRemoteFreeSettings(
            app.config.gesturePreset,
            app.config.dwellClickEnabled,
            app.config.dwellConfirmMs,
            poseOnly = poseOnly
        )
        palmFist2D.reset(SystemClock.uptimeMillis())
        handOverlay.minimalMode = true
        handOverlay.engageProgress = 0f
        handOverlay.updateCursor(false, 0.5f, 0.5f, false, 0f, null, null)
        val camOk = ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        if (camOk && app.config.gestureControlEnabled) {
            mirrorContainer.visibility = View.VISIBLE
            handEngine.start(this, mirrorPreview, presenceOnly = false)
        } else if (camOk && app.config.cloudAsrPresenceGateEnabled) {
            mirrorContainer.visibility = View.GONE
            handEngine.start(this, null, presenceOnly = true)
        } else {
            mirrorContainer.visibility = View.GONE
            handEngine.stop()
        }
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.setMediaPlayingLoud(false)
            app.voiceAssistant.start()
        }
        app.onRemotePageAction = { act ->
            when (act) {
                AppAction.NextPage -> {
                    if (studyMode != 1 && cards.isNotEmpty()) {
                        cardIdx = (cardIdx + 1) % cards.size
                        if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                        true
                    } else false
                }
                AppAction.PrevPage -> {
                    if (studyMode != 1 && cards.isNotEmpty()) {
                        cardIdx = (cardIdx - 1 + cards.size) % cards.size
                        if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                        true
                    } else false
                }
                AppAction.SelectHighlighted -> {
                    cards.getOrNull(cardIdx)?.let { speakCardWord(it) }
                    true
                }
                AppAction.NavigateBack -> { finish(); true }
                else -> false
            }
        }
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacksAndMessages(null)
        app.onRemotePageAction = null
        app.voicePlayer.stopVoiceForBargeIn()
        handEngine.stop()
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        handEngine.release()
    }

    @Volatile
    private var lastHoveredKey: String? = null

    override fun onHandFrame(frame: HandFrameResult) {
        val now = SystemClock.uptimeMillis()
        val st = palmFist2D.update(frame.hands, app.config.mirrorCamera, now, lastHoveredKey)
        val topH = frame.hands.firstOrNull()
        app.voiceAssistant.updateVisualPresence(
            personVisible = frame.poseCount > 0 || frame.hands.isNotEmpty(),
            childVisible = topH?.isChildProfile == true
        )
        runOnUiThread {
            if (!app.config.gestureControlEnabled || !hasWindowFocus()) {
                handOverlay.updateCursor(false, 0.5f, 0.5f, false, 0f, null, null)
                lastHoveredKey = null
                return@runOnUiThread
            }
            val isFist = st.phase == HandCursorPhase.GRABBING_FIST || st.phase == HandCursorPhase.GRAB_TRIGGERED
            handOverlay.engageProgress = if (!st.visible) st.engageProgress else 0f
            tvMirrorStatus.text = when {
                st.phase == HandCursorPhase.IDLE && st.engageProgress > 0.15f -> "猫爪现身中…"
                st.phase == HandCursorPhase.IDLE && st.handSeen -> "稳举出猫爪"
                st.phase == HandCursorPhase.IDLE -> "举手出猫爪"
                st.dwellProgress > 0.15f -> "稳住选择…"
                st.phase == HandCursorPhase.AIMING_PALM -> "移好稳停"
                st.phase == HandCursorPhase.GRABBING_FIST -> "✊ 确认中…"
                else -> "已选中！"
            }
            if (st.justEngaged) app.voicePlayer.playMarimba()
            if (!st.visible) {
                handOverlay.updateCursor(false, st.normX, st.normY, false, 0f, null, null)
                lastHoveredView = null
                lastHoveredKey = null
                return@runOnUiThread
            }
            val hit = MagneticTargetFinder.findNearestWithPull(
                gestureTargets, handOverlay.width, handOverlay.height,
                st.normX, st.normY, dp(54f).toFloat(),
                overlayView = handOverlay
            )
            lastHoveredKey = hit?.target?.view?.let { System.identityHashCode(it).toString() }
            val drawX = hit?.pullNormX ?: st.normX
            val drawY = hit?.pullNormY ?: st.normY
            val ringProgress = maxOf(st.fistProgress, st.dwellProgress)
            handOverlay.updateCursor(true, drawX, drawY, isFist, ringProgress, null, null)
            if (st.phase == HandCursorPhase.AIMING_PALM && hit != null && hit.target.view != lastHoveredView) {
                lastHoveredView = hit.target.view
                hit.target.view.requestFocus()
            } else if (hit == null) {
                lastHoveredView = null
            }
            if (st.grabTriggered && hit != null) {
                handOverlay.triggerGrabBurst(drawX, drawY)
                hit.target.view.performClick()
            }
        }
    }

    override fun onHandStatus(available: Boolean, message: String) {
        if (!available) runOnUiThread { mirrorContainer.visibility = View.GONE }
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread { voiceHudBar.renderState(state) }
        if (studyMode != 2 || !speakListeningActive || speakAwardedForCard) return
        val card = cards.getOrNull(cardIdx) ?: return
        if (state.audioLevel > speakPeakAudio) speakPeakAudio = state.audioLevel
        runOnUiThread {
            if (state.mode == VoiceUiMode.LISTENING) {
                if (state.partialText.isNotBlank()) {
                    val outcome = SpeakAloudTrainer.evaluate(card, state.partialText, speakPeakAudio, app.store.state.childName)
                    if (outcome.level == SpeakMatchLevel.EXACT_CLEAR) {
                        finishSpeakAloud(card, state.partialText)
                    } else {
                        tvStatusBanner.text = "🎤 听到啦：「${state.partialText}」，继续大声读「${card.zh}」！"
                    }
                }
            } else if (state.mode == VoiceUiMode.STANDBY && speakPeakAudio >= 0.22f) {
                finishSpeakAloud(card, "")
            }
        }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app)
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        runOnUiThread { voiceHudBar.flashHeard(text) }
        if (studyMode == 2 && speakListeningActive && !speakAwardedForCard) {
            val card = cards.getOrNull(cardIdx)
            if (card != null && !text.contains("返回") && !text.contains("回家")) {
                runOnUiThread { finishSpeakAloud(card, text) }
                return
            }
        }
        // V18.0 全语音闪卡翻卡与听音找一找纯语音作答！
        if (text.contains("下一张") || text.contains("下一个")) {
            runOnUiThread {
                if (studyMode != 1 && cards.isNotEmpty()) {
                    cardIdx = (cardIdx + 1) % cards.size
                    if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                }
            }
            return
        }
        if (text.contains("上一张") || text.contains("上一个")) {
            runOnUiThread {
                if (studyMode != 1 && cards.isNotEmpty()) {
                    cardIdx = (cardIdx - 1 + cards.size) % cards.size
                    if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                }
            }
            return
        }
        if (text.contains("开口跟读") || text.contains("大声读")) {
            runOnUiThread {
                studyMode = 2
                btnModeToggle.text = modeToggleLabel()
                renderStage()
            }
            return
        }
        val action = VoiceIntentParser.parse(text, emptyList(), inReaderScene = false)
        runOnUiThread {
            if (studyMode == 1) {
                val round = currentRound
                if (round != null) {
                    if (action is AppAction.SelectIndex) {
                        val idx = if (action.index1Based == -1) round.options.lastIndex else action.index1Based - 1
                        round.options.getOrNull(idx)?.let { onQuizOptionPicked(round, it); return@runOnUiThread }
                    }
                    val spokenOpt = round.options.firstOrNull { opt ->
                        text.contains(opt.zh, ignoreCase = true) ||
                            (opt.en.length >= 2 && text.contains(opt.en, ignoreCase = true))
                    }
                    if (spokenOpt != null) {
                        onQuizOptionPicked(round, spokenOpt)
                        return@runOnUiThread
                    }
                }
            }
            if (action == null) {
                VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, null)
                return@runOnUiThread
            }
            when (action) {
                AppAction.NextPage -> if (studyMode != 1 && cards.isNotEmpty()) {
                    cardIdx = (cardIdx + 1) % cards.size
                    if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                }
                AppAction.PrevPage -> if (studyMode != 1 && cards.isNotEmpty()) {
                    cardIdx = (cardIdx - 1 + cards.size) % cards.size
                    if (studyMode == 2) renderSpeakAloudStage() else renderReadStage()
                }
                AppAction.ReplayAudio -> {
                    val target = if (studyMode == 1) currentRound?.target else cards.getOrNull(cardIdx)
                    if (target != null) speakCardWord(target)
                }
                is AppAction.OpenFlashcards -> {
                    studyMode = if (action.quizMode) 1 else 0
                    btnModeToggle.text = modeToggleLabel()
                    loadTheme(action.theme ?: currentTheme)
                }
                else -> AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)
            }
        }
    }
}
