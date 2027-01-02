package com.family.tuantuantv.ui

import android.graphics.Color
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.learning.LogicMathEngine
import com.family.tuantuantv.learning.LogicMathQuestion
import com.family.tuantuantv.learning.MathOption
import com.family.tuantuantv.learning.MathQuestionKind
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V12.0 蒙氏具象化「团团数感与逻辑启蒙屋」：
 * - 四大思维题型轮转/自选：数一数、比多少、找不同、排排队找规律；
 * - 接入统一 Hand2DCursorSession（柔和视觉磁吸猫爪）+ 遥控器 + 全指令语音；
 * - 零惩罚温柔引导，连续答偏 2 次自动点亮正确卡片柔和绿光提示，保护 3 岁宝宝自信心！
 */
class LogicMathActivity : AppCompatActivity(), VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var engine: LogicMathEngine
    private lateinit var btnBack: TextView
    private lateinit var tvScore: TextView
    private lateinit var tvPrompt: TextView
    private lateinit var stageBox: LinearLayout
    private lateinit var optionsRow: LinearLayout
    private lateinit var miniAvatar: TuantuanAvatarView
    private lateinit var mirrorUi: MagicMirrorUi
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var cursorSession: Hand2DCursorSession

    private val kindButtons = mutableMapOf<MathQuestionKind?, TextView>()
    private val optionCards = mutableMapOf<String, LinearLayout>()
    private val gestureTargets = mutableListOf<MagneticTarget>()
    private var filterKind: MathQuestionKind? = null
    private var currentQuestion: LogicMathQuestion? = null
    private var guidedSolvedCount = 0
    private var guidedHandoffShown = false
    private val handler = Handler(Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        engine = LogicMathEngine(ageTier = app.store.ageTier())

        buildUi()
        cursorSession = Hand2DCursorSession(
            activity = this,
            app = app,
            mirrorUi = mirrorUi,
            overlay = handOverlay,
            targetsProvider = { gestureTargets },
            magnetPadDp = 34f,
            idleAimHint = "移动猫爪选答案 · 握拳确认"
        )
        app.voiceOrchestrator.speak(R.raw.v_math_intro, VoicePriority.AMBIENT_HINT, cooldownKey = "math_intro", oncePerSession = true)
        loadNextQuestion()
    }

    private fun buildUi() {
        val root = FrameLayout(this)
        val bgImg = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            ArtAssets.loadBitmap(this@LogicMathActivity, "art/bg_bookshelf.jpg", 1920)?.let { setImageBitmap(it) }
        }
        root.addView(bgImg, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(View(this).apply { setBackgroundColor(Color.parseColor("#D4FAF3E6")) }, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(26f), dp(40f), dp(26f), dp(16f))
            clipChildren = false
        }

        // 顶栏：返回 + 题型切换 + 星星计分 + 魔法镜
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        btnBack = makePill("◀ 返回", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() }
        topBar.addView(btnBack)

        val tabs = listOf(
            null to "综合轮转",
            MathQuestionKind.COUNT_ITEMS to "数一数",
            MathQuestionKind.COMPARE_MORE to "比多少",
            MathQuestionKind.ODD_ONE_OUT to "找不同",
            MathQuestionKind.PATTERN_NEXT to "找规律"
        )
        for ((k, label) in tabs) {
            val btn = makePill(label, DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
                filterKind = k
                updateTabHighlights()
                loadNextQuestion()
            }
            kindButtons[k] = btn
            topBar.addView(btn)
        }

        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        tvScore = TextView(this).apply {
            text = "★ 0 关"
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@LogicMathActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1.5f)
            setPadding(dp(15f), dp(6f), dp(15f), dp(6f))
        }
        topBar.addView(tvScore, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(10f) })

        mirrorUi = Hand2DCursorSession.createMagicMirror(this, app.config.mirrorCamera)
        topBar.addView(mirrorUi.container, LinearLayout.LayoutParams(dp(90f), dp(56f)))
        shell.addView(topBar)

        // 团团出题官一体引导行（小猫置于题干左侧同行，彻底解放底部答案卡零遮挡！）
        val promptRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val petFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@LogicMathActivity, true, DesignTokens.WOOD_BORDER, 18f)
            elevation = 6f
            setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
        }
        miniAvatar = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.88f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        petFrame.addView(miniAvatar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        promptRow.addView(petFrame, LinearLayout.LayoutParams(dp(64f), dp(64f)).apply { marginEnd = dp(12f) })

        tvPrompt = TextView(this).apply {
            textSize = 21f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@LogicMathActivity, Color.parseColor("#F4FFFDF7"), DesignTokens.WOOD_BORDER, 1.5f, 22f)
            setPadding(dp(24f), dp(9f), dp(24f), dp(9f))
            elevation = 6f
            maxLines = 2
        }
        promptRow.addView(tvPrompt, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ))
        shell.addView(promptRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply {
            topMargin = dp(8f)
            bottomMargin = dp(10f)
        })

        // 具象实物展示舞台（点数区 / 左右篮子 / ABAB 规律序列）
        stageBox = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            background = DesignTokens.makeParchmentCard(this@LogicMathActivity, true, DesignTokens.WOOD_BORDER, 24f)
            setPadding(dp(22f), dp(12f), dp(22f), dp(12f))
            elevation = 6f
        }
        shell.addView(stageBox, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ).apply { bottomMargin = dp(12f) })

        // 大号答案卡片行（底部无任何浮层遮挡）
        optionsRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
            clipToPadding = false
        }
        shell.addView(optionsRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(176f)
        ))

        root.addView(shell, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        handOverlay = Hand2DCursorSession.createOverlay(this)
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
        updateTabHighlights()
    }

    private fun updateTabHighlights() {
        for ((k, btn) in kindButtons) {
            val active = k == filterKind
            btn.background = DesignTokens.makePill(this, if (active) DesignTokens.BRAND_GREEN else DesignTokens.GLASS_LIGHT)
            btn.setTextColor(if (active) Color.WHITE else DesignTokens.INK_COCOA)
        }
    }

    private var mathRoundSolved = false

    private fun loadNextQuestion() {
        mathRoundSolved = false
        val q = engine.nextQuestion(filterKind)
        currentQuestion = q
        tvPrompt.text = "✨ ${q.prompt}"
        tvScore.text = "★ ${engine.score} 关"

        // 渲染具象化舞台
        stageBox.removeAllViews()
        if (q.stageSlots.isEmpty()) {
            stageBox.visibility = View.GONE
            (optionsRow.layoutParams as? LinearLayout.LayoutParams)?.height = dp(248f)
            optionsRow.requestLayout()
        } else {
            stageBox.visibility = View.VISIBLE
            (optionsRow.layoutParams as? LinearLayout.LayoutParams)?.height = dp(176f)
            optionsRow.requestLayout()
            when (q.kind) {
                MathQuestionKind.COUNT_ITEMS -> {
                    val slot = q.stageSlots.first()
                    val icons = (1..slot.count).joinToString("  ") { slot.emoji }
                    stageBox.addView(TextView(this).apply {
                        text = icons
                        textSize = if (slot.count <= 5) 56f else 44f
                        gravity = Gravity.CENTER
                    })
                }
                MathQuestionKind.COMPARE_MORE -> {
                    q.stageSlots.forEach { slot ->
                        val basket = LinearLayout(this).apply {
                            orientation = LinearLayout.VERTICAL
                            gravity = Gravity.CENTER
                            background = DesignTokens.makeParchmentCard(this@LogicMathActivity, false, Color.parseColor(slot.colorHex), 22f)
                            setPadding(dp(20f), dp(12f), dp(20f), dp(12f))
                            addView(TextView(this@LogicMathActivity).apply {
                                text = slot.label
                                textSize = 16f
                                setTextColor(DesignTokens.MUTED_COCOA)
                                paint.isFakeBoldText = true
                            })
                            addView(TextView(this@LogicMathActivity).apply {
                                text = (1..slot.count).joinToString(" ") { slot.emoji }
                                textSize = if (slot.count <= 5) 42f else 32f
                                gravity = Gravity.CENTER
                                setPadding(0, dp(6f), 0, 0)
                            })
                        }
                        stageBox.addView(basket, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
                            setMargins(dp(12f), 0, dp(12f), 0)
                        })
                    }
                }
                MathQuestionKind.PATTERN_NEXT -> {
                    q.stageSlots.forEach { slot ->
                        stageBox.addView(TextView(this).apply {
                            text = slot.emoji
                            textSize = 50f
                            gravity = Gravity.CENTER
                            background = DesignTokens.makePill(this@LogicMathActivity, DesignTokens.HONEY_SOFT, Color.parseColor(slot.colorHex), 1.8f, 22f)
                            setPadding(dp(20f), dp(10f), dp(20f), dp(10f))
                        }, LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
                        ).apply { setMargins(dp(8f), 0, dp(8f), 0) })
                    }
                }
                else -> Unit
            }
        }

        // 渲染大号选项卡片
        optionsRow.removeAllViews()
        optionCards.clear()
        gestureTargets.clear()
        cursorSession.clearHoverState()
        gestureTargets.add(MagneticTarget(btnBack, "返回"))
        kindButtons.forEach { (_, btn) -> gestureTargets.add(MagneticTarget(btn, btn.text.toString())) }

        var firstOpt: View? = null
        val circles = listOf("①", "②", "③", "④")
        q.options.forEachIndexed { idx, opt ->
            val card = buildOptionCard(q, opt, circles.getOrElse(idx) { "${idx + 1}" })
            optionCards[opt.id] = card
            if (firstOpt == null) firstOpt = card
            gestureTargets.add(MagneticTarget(card, opt.title))
            optionsRow.addView(card, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
                setMargins(dp(14f), 0, dp(14f), 0)
            })
        }
        firstOpt?.requestFocus()

        val cueRes = when (q.kind) {
            MathQuestionKind.COUNT_ITEMS -> R.raw.v_math_count
            MathQuestionKind.COMPARE_MORE -> R.raw.v_math_more
            MathQuestionKind.ODD_ONE_OUT -> R.raw.v_math_odd
            MathQuestionKind.PATTERN_NEXT -> R.raw.v_math_pattern
        }
        app.voiceOrchestrator.speak(cueRes, VoicePriority.GAME_CUE, cooldownKey = "math_${q.kind.name}", cooldownMs = 5000L)
    }

    private fun buildOptionCard(q: LogicMathQuestion, opt: MathOption, badge: String): LinearLayout {
        val accent = try { Color.parseColor(opt.colorHex) } catch (_: Exception) { DesignTokens.BRAND_GREEN }
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            background = DesignTokens.makeParchmentCard(this@LogicMathActivity, false, accent, 28f)
            setPadding(dp(14f), dp(10f), dp(14f), dp(10f))
            elevation = 9f
            isFocusable = true
            isClickable = true

            addView(TextView(this@LogicMathActivity).apply {
                text = badge
                textSize = 15f
                setTextColor(accent)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
            })

            if (opt.emoji.isNotBlank()) {
                addView(TextView(this@LogicMathActivity).apply {
                    text = opt.emoji
                    textSize = 48f
                    gravity = Gravity.CENTER
                })
            }
            addView(TextView(this@LogicMathActivity).apply {
                text = opt.title
                textSize = if (opt.emoji.isBlank()) 52f else 26f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
            })
            if (opt.subtitle.isNotBlank()) {
                addView(TextView(this@LogicMathActivity).apply {
                    text = opt.subtitle
                    textSize = 15f
                    setTextColor(DesignTokens.MUTED_COCOA)
                    paint.isFakeBoldText = true
                    gravity = Gravity.CENTER
                    setPadding(0, dp(3f), 0, 0)
                })
            }

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@LogicMathActivity, f, accent, 28f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) app.voicePlayer.playMarimba()
            }
            setOnClickListener { onOptionPicked(q, opt) }
        }
    }

    private fun onOptionPicked(q: LogicMathQuestion, opt: MathOption) {
        if (mathRoundSolved) return
        val hit = engine.checkAnswer(q, opt.id)
        if (hit) {
            mathRoundSolved = true
            app.store.recordMathSolved()
            guidedSolvedCount++
            tvScore.text = "★ ${engine.score} 关"
            tvPrompt.text = "🎉 ${q.praiseText}"
            miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.2f, heartsCount = 5)
            app.voicePlayer.playCelebrate()
            if (!guidedHandoffShown && guidedSolvedCount >= 2 && app.guidedCoordinator.isWaitingForType(AiLessonType.LOGIC_MATH)) {
                val handoff = app.guidedCoordinator.markCurrentLessonCompleted(
                    AiLessonType.LOGIC_MATH,
                    app.store.state.childName
                )
                if (handoff != null) {
                    guidedHandoffShown = true
                    handler.postDelayed({
                        if (!isFinishing && !isDestroyed) {
                            LessonCompleteBridgeDialog.show(this, app, handoff) {
                                if (!isFinishing && !isDestroyed) loadNextQuestion()
                            }
                        }
                    }, 900L)
                    return
                }
            }
            val nextOnce = java.util.concurrent.atomic.AtomicBoolean(false)
            val goNext: () -> Unit = {
                if (nextOnce.compareAndSet(false, true)) {
                    handler.postDelayed({ if (!isFinishing && !isDestroyed) loadNextQuestion() }, 700L)
                }
            }
            handler.postDelayed({ goNext() }, 3500L)
            app.voiceOrchestrator.speak(R.raw.v_praise_1, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
                goNext()
            }
        } else {
            app.voicePlayer.playPop()
            miniAvatar.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 1.4f, heartsCount = 1)
            if (engine.difficulty.shouldShowGentleHint) {
                optionCards[q.correctOptionId]?.let { target ->
                    target.background = DesignTokens.makeParchmentCard(this, true, DesignTokens.BRAND_GREEN, 28f)
                    DesignTokens.animateSquishyFocus(target, true)
                }
                tvPrompt.text = "💡 团团偷偷提示：亮绿框的那一张就是正确答案哦，再试试吧！"
            } else {
                tvPrompt.text = "差一点点啦，再仔细数一数、看一看，${app.store.state.childName}一定能找到！"
            }
        }
    }

    private fun makePill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        textSize = 14.5f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(this@LogicMathActivity, bg)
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
        handler.removeCallbacksAndMessages(null)
        app.voicePlayer.stopVoiceForBargeIn()
        cursorSession.onPause()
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
        runOnUiThread { voiceHudBar.flashHeard(text) }
        val q = currentQuestion
        val action = VoiceIntentParser.parse(text, emptyList(), false)
        runOnUiThread {
            if (q != null) {
                // V18.0 全语音直接作答：支持喊「第一个/第二个/第三个」、直接报数字（「3/三个」）或说选项名（「左边/右边/苹果」）！
                if (action is AppAction.SelectIndex) {
                    val idx = if (action.index1Based == -1) q.options.lastIndex else action.index1Based - 1
                    q.options.getOrNull(idx)?.let { onOptionPicked(q, it); return@runOnUiThread }
                }
                val clean = text.trim()
                val cnDigit = mapOf("一" to "1", "二" to "2", "两" to "2", "三" to "3", "四" to "4", "五" to "5", "六" to "6", "七" to "7", "八" to "8", "九" to "9")
                val spokenNum = Regex("([1-9])").find(clean)?.groupValues?.get(1)
                    ?: cnDigit.entries.firstOrNull { (k, _) -> clean == k || clean == "${k}个" || clean.contains("是$k") || clean.contains("有$k") }?.value
                val matchedOpt = q.options.firstOrNull { opt ->
                    (spokenNum != null && (opt.title == spokenNum || opt.subtitle.contains(spokenNum))) ||
                        (opt.title.length >= 2 && clean.contains(opt.title, ignoreCase = true)) ||
                        (clean.contains("左") && opt.title.contains("左")) ||
                        (clean.contains("右") && opt.title.contains("右"))
                }
                if (matchedOpt != null) {
                    onOptionPicked(q, matchedOpt)
                    return@runOnUiThread
                }
            }
            if (action != null) {
                AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)
            } else {
                VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, null)
            }
        }
    }
}
