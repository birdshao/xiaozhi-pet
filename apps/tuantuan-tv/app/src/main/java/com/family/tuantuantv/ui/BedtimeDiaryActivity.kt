package com.family.tuantuantv.ui

import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.DayPhase
import com.family.tuantuantv.core.PetEmotion
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V4.0~V16.0 梦幻星空水彩「团团晚安日记页」：
 * - 呈现今日累计星星、读完绘本、运动过关、永久贴纸 4 枚金星勋章 + 暖心手写体小日记；
 * - V16.0 接入统一手势猫爪与语音返回，彻底消除无遥控器死胡同！
 */
class BedtimeDiaryActivity : AppCompatActivity(), VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private var cursorSession: Hand2DCursorSession? = null
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private var btnUnlockRef: TextView? = null
    private val gestureTargets = mutableListOf<MagneticTarget>()
    private var btnHandoff: TextView? = null
    private var lastHandoffSentMs = 0L
    private val handoffResetHandler = android.os.Handler(android.os.Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O_MR1) {
            setTurnScreenOn(true)
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        app.store.recordLull()
        val st = app.store.state

        val root = FrameLayout(this)

        val avatar = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TREEHOUSE
            dayPhase = DayPhase.NIGHT
            emotion = PetEmotion.SLEEPY
            poseAction = TuantuanAvatarView.PoseAction.SLEEP_BLANKET
            petCenterXRatio = 0.50f
            petCenterYRatio = 0.74f
            petScaleRatio = 0.39f
            wornOutfit = st.worn
            growthStage = app.store.growthStage()
            isFocusable = false
            isFocusableInTouchMode = false
        }
        root.addView(avatar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val overlay = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(56f), dp(52f), dp(56f), dp(16f))
        }

        overlay.addView(TextView(this).apply {
            text = "${st.childName}与团团的今日小日记"
            textSize = 25f
            setTextColor(Color.parseColor("#FFE484"))
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(
                this@BedtimeDiaryActivity,
                Color.parseColor("#991A2542"),
                Color.parseColor("#80FFE484"),
                1.2f
            )
            setPadding(dp(22f), dp(6f), dp(22f), dp(6f))
        })

        // 精选最多 5 枚暖金成长勋章（严控单行宽度绝不溢出 960dp 屏幕边界！）
        val badgeRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setPadding(0, dp(10f), 0, dp(4f))
        }
        val badges = mutableListOf(
            "★ 成长星 ${st.totalStars}",
            "读绘本 ${st.booksFinished} 本",
            "贴纸 ${st.unlockedStickerIds().size}/25",
            "亲密 ${st.petAffection}"
        )
        if (st.totalMathSolved > 0) badges.add("🔢 数感 ${st.totalMathSolved} 关")
        else if (st.totalSpeakAlouds > 0) badges.add("🎤 开口 ${st.totalSpeakAlouds} 次")
        else if (st.totalDrawings > 0) badges.add("🎨 画作 ${st.totalDrawings} 幅")
        else badges.add("运动 ${st.gamesCompleted} 次")
        for (label in badges.take(5)) {
            badgeRow.addView(TextView(this).apply {
                text = label
                textSize = 14f
                setTextColor(Color.parseColor("#FFF8E7"))
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(
                    this@BedtimeDiaryActivity,
                    Color.parseColor("#99243154"),
                    Color.parseColor("#80FFE484"),
                    1.2f
                )
                setPadding(dp(14f), dp(5f), dp(14f), dp(5f))
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { setMargins(dp(5f), 0, dp(5f), 0) }
            })
        }
        overlay.addView(badgeRow)

        val tvDiary = TextView(this).apply {
            text = app.store.composeDailyDiary()
            textSize = 18.5f
            setTextColor(Color.parseColor("#FFF8EB"))
            gravity = Gravity.CENTER
            setLineSpacing(6f, 1.15f)
            maxLines = 4
            ellipsize = android.text.TextUtils.TruncateAt.END
            background = DesignTokens.makePill(
                this@BedtimeDiaryActivity,
                DesignTokens.GLASS_DARK,
                Color.parseColor("#70FFE484"),
                1.5f,
                24f
            )
            setPadding(dp(26f), dp(14f), dp(26f), dp(14f))
        }
        overlay.addView(tvDiary, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(10f) })
        if (com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTry(app.config)) {
            kotlin.concurrent.thread(name = "GeminiBedtimeDiary") {
                val aiDiary = com.family.tuantuantv.ai.GeminiInteractionsClient.composeBedtimeDiary(app.config, app.store.state)
                if (!aiDiary.isNullOrBlank()) {
                    runOnUiThread {
                        if (!isFinishing && !isDestroyed) {
                            tvDiary.text = "✨ $aiDiary"
                        }
                    }
                }
            }
        }

        root.addView(overlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP
        ))

        if (!app.isSessionTimeUp()) {
            val btnHome = TextView(this).apply {
                text = "◀ 明天见 · 回树屋"
                textSize = 16f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(
                    this@BedtimeDiaryActivity,
                    Color.parseColor("#AA5C9E78"),
                    Color.parseColor("#88FFFFFF"),
                    1.2f
                )
                setPadding(dp(22f), dp(10f), dp(22f), dp(10f))
                isFocusable = true
                isClickable = true
                setOnFocusChangeListener { v, f ->
                    DesignTokens.applyFocusPillStyle(
                        v, f,
                        fillColor = Color.parseColor("#AA5C9E78"),
                        normalStrokeColor = Color.parseColor("#88FFFFFF"),
                        normalStrokeDp = 1.2f,
                        focusStrokeColor = Color.parseColor("#FFE484"),
                        focusStrokeDp = 3.5f
                    )
                }
                setOnClickListener {
                    app.voicePlayer.playConfirm()
                    app.voiceOrchestrator.speak(R.raw.v_night_lullaby_hint, VoicePriority.AMBIENT_HINT)
                    finish()
                }
            }
            root.addView(btnHome, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM or Gravity.START
            ).apply { setMargins(dp(34f), 0, 0, dp(26f)) })
            btnHome.requestFocus()
            DesignTokens.applyFocusPillStyle(
                btnHome, true,
                fillColor = Color.parseColor("#AA5C9E78"),
                normalStrokeColor = Color.parseColor("#88FFFFFF"),
                normalStrokeDp = 1.2f,
                focusStrokeColor = Color.parseColor("#FFE484"),
                focusStrokeDp = 3.5f
            )
            gestureTargets.add(MagneticTarget(btnHome, "明天见回树屋"))
        }

        val handoffBtn = TextView(this).apply {
            text = "📖 交给墨水屏床头继续听"
            textSize = 16f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(
                this@BedtimeDiaryActivity,
                Color.parseColor("#B34F7CAC"),
                Color.parseColor("#99FFE484"),
                1.3f
            )
            setPadding(dp(22f), dp(10f), dp(22f), dp(10f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f ->
                DesignTokens.applyFocusPillStyle(
                    v, f,
                    fillColor = Color.parseColor("#B34F7CAC"),
                    normalStrokeColor = Color.parseColor("#99FFE484"),
                    normalStrokeDp = 1.3f,
                    focusStrokeColor = Color.WHITE,
                    focusStrokeDp = 3.5f
                )
            }
            setOnClickListener {
                val nowUptime = android.os.SystemClock.uptimeMillis()
                if (lastHandoffSentMs > 0L && nowUptime - lastHandoffSentMs < 15_000L) {
                    text = "✓ 已交棒给床头墨水屏（请稍候）"
                    return@setOnClickListener
                }
                lastHandoffSentMs = nowUptime
                app.voicePlayer.playConfirm()
                app.hubClient.postHandoffAsync(
                    app.config,
                    toTerminal = "board_565",
                    kind = "bedtime",
                    payload = mapOf(
                        "title" to app.lastReadBookTitle.ifBlank { "晚安故事时间" },
                        "book_id" to app.lastReadBookId,
                        "page" to app.lastReadPage,
                        "child_name" to st.childName,
                        "reason" to if (app.isSessionTimeUp()) "eye_care_limit" else "bedtime"
                    )
                )
                text = "✓ 已交棒给床头墨水屏"
                alpha = 0.78f
                handoffResetHandler.removeCallbacksAndMessages(null)
                handoffResetHandler.postDelayed({
                    if (!isFinishing && !isDestroyed) {
                        alpha = 1.0f
                        text = "📖 交给墨水屏床头继续听"
                    }
                }, 15_000L)
                app.voiceOrchestrator.speak(R.raw.v_night_lullaby_hint, VoicePriority.AMBIENT_HINT)
            }
        }
        btnHandoff = handoffBtn
        root.addView(handoffBtn, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { setMargins(0, 0, 0, dp(26f)) })
        gestureTargets.add(MagneticTarget(handoffBtn, "交给墨水屏床头继续听"))

        val btnUnlock = TextView(this).apply {
            text = "家长延长游玩时间"
            textSize = 16f
            setTextColor(Color.parseColor("#FFE484"))
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(
                this@BedtimeDiaryActivity,
                Color.parseColor("#88212C4A"),
                Color.parseColor("#66FFE484"),
                1.2f
            )
            setPadding(dp(22f), dp(10f), dp(22f), dp(10f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f ->
                DesignTokens.applyFocusPillStyle(
                    v, f,
                    fillColor = Color.parseColor("#88212C4A"),
                    normalStrokeColor = Color.parseColor("#66FFE484"),
                    normalStrokeDp = 1.2f,
                    focusStrokeColor = Color.parseColor("#FFE484"),
                    focusStrokeDp = 3.5f
                )
            }
            setOnClickListener {
                ParentLockDialog.show(this@BedtimeDiaryActivity) {
                    if (!app.isSessionTimeUp()) finish()
                }
            }
        }
        root.addView(btnUnlock, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.END
        ).apply { setMargins(0, 0, dp(34f), dp(26f)) })
        gestureTargets.add(MagneticTarget(btnUnlock, "家长延长游玩时间"))
        if (app.isSessionTimeUp()) {
            btnUnlock.requestFocus()
            DesignTokens.applyFocusPillStyle(
                btnUnlock, true,
                fillColor = Color.parseColor("#88212C4A"),
                normalStrokeColor = Color.parseColor("#66FFE484"),
                normalStrokeDp = 1.2f,
                focusStrokeColor = Color.parseColor("#FFE484"),
                focusStrokeDp = 3.5f
            )
        }
        this.btnUnlockRef = btnUnlock

        val mirrorUi = Hand2DCursorSession.createMagicMirror(this, app.config.mirrorCamera, "举手出猫爪")
        root.addView(mirrorUi.container, FrameLayout.LayoutParams(dp(92f), dp(58f), Gravity.TOP or Gravity.END).apply {
            setMargins(0, dp(16f), dp(24f), 0)
        })
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)
        val handOverlay = Hand2DCursorSession.createOverlay(this)
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        cursorSession = Hand2DCursorSession(
            activity = this,
            app = app,
            mirrorUi = mirrorUi,
            overlay = handOverlay,
            targetsProvider = { gestureTargets }
        )

        setContentView(root)
        app.voiceOrchestrator.speak(R.raw.v_bedtime, VoicePriority.URGENT)
    }

    override fun onResume() {
        super.onResume()
        cursorSession?.onResume()
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.setMediaPlayingLoud(false)
            app.voiceAssistant.start()
        }
    }

    override fun onPause() {
        super.onPause()
        cursorSession?.onPause()
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        handoffResetHandler.removeCallbacksAndMessages(null)
        cursorSession?.onDestroy()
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
        if (text.contains("墨水屏") || text.contains("床头")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                btnHandoff?.performClick()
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
            if (!app.isSessionTimeUp() &&
                (action == AppAction.GoTreehouse || action == AppAction.NavigateBack || action == AppAction.SelectHighlighted)
            ) {
                finish()
            } else if (!app.isSessionTimeUp()) {
                AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)
            }
        }
    }

        override fun onKeyDown(keyCode: Int, event: android.view.KeyEvent?): Boolean {
        // V33.0 超时锁定期间拦截返回键，避免跳回 Treehouse 后死循环重弹晚安日记
        if (keyCode == android.view.KeyEvent.KEYCODE_BACK && app.isSessionTimeUp()) {
            btnUnlockRef?.requestFocus()
            return true
        }
        return super.onKeyDown(keyCode, event)
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)
}
