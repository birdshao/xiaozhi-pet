package com.family.tuantuantv.ui

import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.media.AudioManager
import android.os.Bundle
import android.os.SystemClock
import android.view.Gravity
import android.view.KeyEvent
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
import com.family.tuantuantv.library.EncyclopediaCard
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.vision.CameraVisionEngine
import com.family.tuantuantv.vision.GestureAndPositionDetector
import com.family.tuantuantv.vision.GestureTrigger
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.VisionFrameResult
import com.family.tuantuantv.vision.VisionMode
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V3.0 水彩绘本风「百科拍拍乐」：
 * - Ready-Gate 开局报到仪式：站进画面中央举起小手 0.7s（或灵犀点人 / 点右下角「直接开始」）才锁定开玩，彻底杜绝客厅沙发误锁；
 * - 3.5 秒离场温柔暂停：主角离开镜头自动暂停泡泡并轻声呼唤圆圆归队，回来立刻无缝续玩；
 * - 全链路 VoiceOrchestrator 分级语音编排：拍中双语词汇、半程里程碑夸奖、点名歪拍零惩罚温柔引导，互不打架。
 */
class PopGameActivity : AppCompatActivity(),
    CameraVisionEngine.Listener,
    VoiceAssistantEngine.Listener,
    PopGameView.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var previewView: PreviewView
    private lateinit var gameView: PopGameView
    private lateinit var tvGuideBanner: TextView
    private lateinit var tvScoreBadge: TextView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var btnModeToggle: TextView
    private lateinit var btnSwitchPlayer: TextView
    private lateinit var btnSkipReady: TextView
    private lateinit var cheerAvatar: TuantuanAvatarView
    private val themeBtns = mutableMapOf<String, TextView>()

    private var currentTheme = "animals"
    // V24.0 3 岁启蒙期每局 6 个泡泡即拿大星星奖章，成就感拉满不挫败！
    private val goalPops: Int
        get() = if (app.store.ageTier() == com.family.tuantuantv.core.AgeTier.SPROUT) 6 else 10
    @Volatile private var finishedRound = false
    @Volatile private var isMissingPaused = false
    @Volatile private var roundGeneration = 0
    private var praiseCycle = 0
    private val mainHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var nextRoundFallbackRunnable: Runnable? = null

    private lateinit var visionEngine: CameraVisionEngine
    private val multiTracker = MultiPlayerTracker()
    private val gesture = GestureAndPositionDetector(zoneCount = 3)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        currentTheme = intent.getStringExtra("theme") ?: app.lastReadThemeHint ?: "animals"
        val startDuo = intent.getBooleanExtra("twoPlayer", app.config.twoPlayerSport)
        multiTracker.setMode(if (startDuo) PlayerSelectMode.LOCK_TWO else PlayerSelectMode.LOCK_ONE)

        visionEngine = CameraVisionEngine(this).apply { setListener(this@PopGameActivity) }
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
        // V34.3 未真实出流前保持透明露出温暖奶油底色，彻底消除纯黑底屏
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

        gameView = PopGameView(this).apply {
            mirrorX = app.config.mirrorCamera
            listener = this@PopGameActivity
        }
        root.addView(gameView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(20f), dp(40f), dp(20f), dp(6f))
        }
        topBar.addView(makePillBtn("◀ 返回", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() })

        themeBtns.clear()
        for ((key, title) in app.encyclopedia.availableThemes()) {
            val clean = when (key) {
                "animals" -> "动物"
                "fruits" -> "水果"
                "vehicles" -> "交通"
                "colors" -> "颜色"
                "numbers" -> "数字"
                else -> title.take(2)
            }
            val b = makePillBtn(clean, DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
                if (multiTracker.readyLobbyActive) {
                    currentTheme = key
                    highlightThemeButtons()
                } else {
                    startRound(key, speakIntro = true)
                }
            }
            themeBtns[key] = b
            topBar.addView(b)
        }

        btnModeToggle = makePillBtn(multiTracker.mode.label, DesignTokens.SKY_BLUE, Color.WHITE) {
            val next = multiTracker.mode.next()
            multiTracker.setMode(next)
            btnModeToggle.text = next.label
            if (next == PlayerSelectMode.ALL_PLAYERS) {
                completeReadyLobbyAndStart(SystemClock.uptimeMillis(), announceLocked = false)
                tvGuideBanner.text = "全员同玩开启！最多 3 人各自独立追踪一起拍泡泡！"
            } else {
                enterReadyLobby(announce = true)
            }
        }
        topBar.addView(btnModeToggle)

        btnSwitchPlayer = makePillBtn("重新选人", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            enterReadyLobby(announce = true)
        }
        topBar.addView(btnSwitchPlayer)

        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        tvScoreBadge = TextView(this).apply {
            text = "★ 0/$goalPops"
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@PopGameActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1.5f)
            setPadding(dp(14f), dp(7f), dp(14f), dp(7f))
        }
        topBar.addView(tvScoreBadge)

        root.addView(topBar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP
        ))

        // 底部水彩鼓励气泡（严格限宽 540dp，左右留足空间绝不撞左下小猫与右下按钮！）
        tvGuideBanner = TextView(this).apply {
            text = "请站到中间，举起小手报到吧！"
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@PopGameActivity, Color.parseColor("#F0FFFDF7"), DesignTokens.WOOD_BORDER, 1.4f, 22f)
            setPadding(dp(22f), dp(8f), dp(22f), dp(8f))
            maxWidth = dp(540f)
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
            elevation = 6f
        }
        root.addView(tvGuideBanner, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(18f) })

        // 右下角「直接开始 ▶」免等待通道（方便老人或灵犀一键跳过举手报到）
        btnSkipReady = makePillBtn("直接开始 ▶", DesignTokens.BRAND_GREEN, Color.WHITE) {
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

        // 左下角透明水彩小猫团团啦啦队（精致 104×104dp，绝不遮挡底部气泡）
        val cheerFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@PopGameActivity, true, DesignTokens.WOOD_BORDER, 22f)
            elevation = 8f
            setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
        }
        cheerAvatar = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.86f
            wornOutfit = app.store.state.worn
            isFocusable = false
            isFocusableInTouchMode = false
        }
        cheerFrame.addView(cheerAvatar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(cheerFrame, FrameLayout.LayoutParams(dp(104f), dp(104f), Gravity.BOTTOM or Gravity.START).apply {
            setMargins(dp(20f), 0, 0, dp(16f))
        })
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
    }

    private fun makePillBtn(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView {
        return TextView(this).apply {
            text = label
            textSize = 15f
            setTextColor(fg)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@PopGameActivity, bg)
            setPadding(dp(12f), dp(7f), dp(12f), dp(7f))
            isFocusable = true
            isClickable = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(6f) }
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun highlightThemeButtons() {
        for ((k, btn) in themeBtns) {
            val active = k == currentTheme
            btn.background = DesignTokens.makePill(this, if (active) DesignTokens.BRAND_GREEN else DesignTokens.GLASS_LIGHT)
            btn.setTextColor(if (active) Color.WHITE else DesignTokens.INK_COCOA)
        }
    }

    private fun enterReadyLobby(announce: Boolean) {
        roundGeneration++
        nextRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        nextRoundFallbackRunnable = null
        val now = SystemClock.uptimeMillis()
        isMissingPaused = false
        finishedRound = false
        multiTracker.beginReadyLobby(now)
        highlightThemeButtons()

        gameView.readyLobbyActive = true
        gameView.readyJoinedCount = 0
        gameView.readyRequiredCount = multiTracker.requiredReadyCount()
        gameView.playerMissingPaused = false
        gameView.configure(app.encyclopedia, app.encyclopedia.cardsByTheme(currentTheme), app.store.ageTier(), spawnNow = false)

        btnSkipReady.visibility = View.VISIBLE
        btnSkipReady.requestFocus()
        tvScoreBadge.text = "★ 0/$goalPops"
        tvGuideBanner.text = if (multiTracker.mode == PlayerSelectMode.LOCK_TWO) {
            "双人报到：请两位小伙伴举手半秒或挥挥手！"
        } else {
            "举起小手半秒或挥挥手，立刻开始！"
        }

        if (announce) {
            val readyRes = if (multiTracker.mode == PlayerSelectMode.LOCK_TWO) R.raw.v_game_ready_duo else R.raw.v_game_ready_one
            app.voiceOrchestrator.speak(
                resId = readyRes,
                priority = VoicePriority.GAME_CUE,
                cooldownKey = "pop_ready_lobby",
                cooldownMs = 2500L
            )
        }
    }

    private fun completeReadyLobbyAndStart(nowMs: Long, announceLocked: Boolean) {
        multiTracker.finishReadyLobby(nowMs)
        gameView.readyLobbyActive = false
        gameView.playerMissingPaused = false
        isMissingPaused = false
        btnSkipReady.visibility = View.GONE
        btnSwitchPlayer.requestFocus()
        startRound(currentTheme, speakIntro = !announceLocked)
        if (announceLocked) {
            app.voicePlayer.playCelebrate()
            cheerAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 1.8f, heartsCount = 3)
            app.voiceOrchestrator.speak(
                resId = R.raw.v_player_locked,
                priority = VoicePriority.INTERACTIVE
            )
        }
    }

    private fun startRound(theme: String, speakIntro: Boolean) {
        roundGeneration++
        nextRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        nextRoundFallbackRunnable = null
        currentTheme = theme
        finishedRound = false
        isMissingPaused = false
        gameView.roundCelebratingPaused = false
        gameView.playerMissingPaused = false
        tvScoreBadge.text = "★ 0/$goalPops"
        tvGuideBanner.text = "伸出小手，拍破飘着的魔法泡泡吧！"
        highlightThemeButtons()
        val cards = app.encyclopedia.cardsByTheme(theme)
        gameView.configure(app.encyclopedia, cards, app.store.ageTier(), spawnNow = true)
        if (speakIntro) {
            app.voiceOrchestrator.speak(
                resId = R.raw.v_pop_intro,
                priority = VoicePriority.GAME_CUE,
                cooldownKey = "pop_intro",
                cooldownMs = 4000L
            )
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
            app.voiceAssistant.setMediaPlayingLoud(false)
            app.voiceAssistant.setMotionGameMode(true)
            app.voiceAssistant.start()
        }
        // V34.0 若切到后台时正处于通关庆祝态，回来自动恢复新一局防卡死
        if (finishedRound && !multiTracker.readyLobbyActive) {
            startRound(currentTheme, speakIntro = false)
        }
    }

    override fun onPause() {
        super.onPause()
        roundGeneration++
        nextRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
        nextRoundFallbackRunnable = null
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
        val persons = multiTracker.update(frame.poses, now)
        gameView.updatePersons(persons, frame.inputWidth, frame.inputHeight)

        if (multiTracker.readyLobbyActive) {
            val joined = multiTracker.joinedReadyCount()
            val req = multiTracker.requiredReadyCount()
            gameView.readyJoinedCount = joined
            gameView.readyRequiredCount = req
            if (multiTracker.isReadyLobbyComplete()) {
                runOnUiThread {
                    if (multiTracker.readyLobbyActive) {
                        completeReadyLobbyAndStart(now, announceLocked = true)
                    }
                }
            }
            return
        }

        // 活跃游戏中：检测 3.5 秒主角离场温柔暂停（移除 BOTH_HANDS_EXIT，避免宝宝举双手拍高泡被误踢出游戏！）
        val missingMs = multiTracker.activePlayerMissingMs(now)
        if (missingMs >= 3500L && !isMissingPaused && !finishedRound) {
            isMissingPaused = true
            gameView.playerMissingPaused = true
            runOnUiThread {
                tvGuideBanner.text = "团团找不到圆圆啦，快回到画面中间哦！"
                app.voiceOrchestrator.speak(
                    resId = R.raw.v_player_lost,
                    priority = VoicePriority.GAME_CUE,
                    cooldownKey = "player_lost",
                    cooldownMs = 7000L
                )
            }
        } else if (missingMs < 1000L && isMissingPaused) {
            isMissingPaused = false
            gameView.playerMissingPaused = false
            runOnUiThread {
                tvGuideBanner.text = "欢迎回来！继续伸出小手拍泡泡吧！"
            }
        }
    }

    override fun onVisionStatus(available: Boolean, message: String) {
        if (!available) runOnUiThread { tvGuideBanner.text = message }
    }

    override fun onTapScreenNormalized(normX: Float, normY: Float) {
        val picked = multiTracker.selectAtScreenNorm(normX, normY, app.config.mirrorCamera)
        if (picked != null) {
            app.voicePlayer.playConfirm()
            cheerAvatar.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 1.8f, heartsCount = 2)
            if (multiTracker.readyLobbyActive && multiTracker.isReadyLobbyComplete()) {
                completeReadyLobbyAndStart(SystemClock.uptimeMillis(), announceLocked = true)
            } else {
                tvGuideBanner.text = "已锁定新主角！旁边路人不会干扰拍泡泡"
            }
        }
    }

    override fun onCardPopped(card: EncyclopediaCard, totalPops: Int, targetHit: Boolean) {
        app.voicePlayer.playPop()
        val wordRes = resources.getIdentifier("v_word_${card.id}", "raw", packageName)
        val praisePool = intArrayOf(R.raw.v_praise_1, R.raw.v_praise_2, R.raw.v_praise_3, R.raw.v_praise_4)
        val fallbackPraise = praisePool[(praiseCycle++) % praisePool.size]
        val popSpeechRes = if (wordRes != 0) wordRes else fallbackPraise

        runOnUiThread {
            tvScoreBadge.text = "★ $totalPops/$goalPops"
            tvGuideBanner.text = if (targetHit) {
                "拍中啦！${card.zh} · ${card.en}"
            } else {
                "这是「${card.zh} ${card.en}」哦，咱们也找找发光的金色泡泡吧！"
            }
            cheerAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 1.5f, heartsCount = 2)

            if (totalPops >= goalPops && !finishedRound) {
                finishedRound = true
                gameView.roundCelebratingPaused = true
                app.store.recordGameCompleted(currentTheme, totalPops)
                tvGuideBanner.text = "🌟 哇！${app.store.state.childName}通关啦，奖励 3 颗闪亮大星星！"
                tvScoreBadge.text = "🌟 通关 +3★"
                cheerAvatar.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.8f, heartsCount = 8)
                app.voicePlayer.playCelebrate()
                val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                    AiLessonType.MOTION_SPORT,
                    app.store.state.childName
                )
                if (guidedHandoff != null) {
                    LessonCompleteBridgeDialog.show(this, app, guidedHandoff) {
                        if (!isFinishing && !isDestroyed) startRound(currentTheme, speakIntro = false)
                    }
                    return@runOnUiThread
                }
                val myRoundGen = roundGeneration
                val advanceOnce = java.util.concurrent.atomic.AtomicBoolean(false)
                val advanceNext: () -> Unit = {
                    if (advanceOnce.compareAndSet(false, true)) {
                        runOnUiThread ui@{
                            if (isFinishing || isDestroyed || myRoundGen != roundGeneration) return@ui
                            if (app.inDailyJourney && app.dailyJourneyStep == 2) {
                                app.dailyJourneyStep = 3
                                startActivity(Intent(this, CareActivity::class.java).apply { putExtra("tab", 0) })
                                finish()
                            } else {
                                startRound(currentTheme, speakIntro = false)
                            }
                        }
                    }
                }
                nextRoundFallbackRunnable?.let { mainHandler.removeCallbacks(it) }
                nextRoundFallbackRunnable = Runnable { advanceNext() }.also {
                    mainHandler.postDelayed(it, 4500L)
                }
                app.voiceOrchestrator.speak(
                    resId = R.raw.v_praise_5,
                    priority = VoicePriority.INTERACTIVE,
                    alwaysInvokeOnDone = true
                ) {
                    advanceNext()
                }
            } else if (finishedRound) {
                return@runOnUiThread
            } else if (totalPops == goalPops / 2) {
                app.voiceOrchestrator.speak(resId = popSpeechRes, priority = VoicePriority.INTERACTIVE) {
                    app.voiceOrchestrator.speak(
                        resId = R.raw.v_game_halfway,
                        priority = VoicePriority.GAME_CUE,
                        cooldownKey = "game_halfway",
                        cooldownMs = 10000L
                    )
                }
            } else if (!targetHit) {
                // 零惩罚温柔引导：先念出刚拍到的是什么，再轻声引导找发光目标
                app.voiceOrchestrator.speak(resId = popSpeechRes, priority = VoicePriority.INTERACTIVE) {
                    app.voiceOrchestrator.speak(
                        resId = R.raw.v_pop_try_target,
                        priority = VoicePriority.GAME_CUE,
                        cooldownKey = "pop_try_target",
                        cooldownMs = 4500L
                    )
                }
            } else {
                app.voiceOrchestrator.speak(resId = popSpeechRes, priority = VoicePriority.INTERACTIVE)
            }
        }
    }

    override fun onNewDirective(card: EncyclopediaCard) {
        runOnUiThread {
            tvGuideBanner.text = "团团点名：请拍一拍发光的「${card.zh} ${card.en}」"
        }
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
                    gameView.roundCelebratingPaused = false
                    tvGuideBanner.text = "继续伸出小手拍泡泡吧！"
                }
            }
            return
        }
        if (text.contains("暂停")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                gameView.roundCelebratingPaused = true
                tvGuideBanner.text = "已暂停拍泡泡，说「开始玩」就继续哦~"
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
        if (text.contains("下一个") || text.contains("换一个") || text.contains("再玩一局")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                if (!multiTracker.readyLobbyActive) startRound(currentTheme, speakIntro = false)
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
                AppAction.SwitchBatch -> if (!multiTracker.readyLobbyActive) startRound(currentTheme, speakIntro = false)
                AppAction.GoSleepDiary -> {
                    startActivity(Intent(this, BedtimeDiaryActivity::class.java))
                    finish()
                }
                is AppAction.VolumeDelta -> {
                    val am = getSystemService(Context.AUDIO_SERVICE) as? AudioManager
                    val dir = if (action.deltaSteps >= 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER
                    am?.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, AudioManager.FLAG_SHOW_UI)
                }
                AppAction.StartRedLightGame -> {
                    startActivity(Intent(this, RedLightGameActivity::class.java))
                    finish()
                }
                AppAction.StartPoseMimicGame -> {
                    startActivity(Intent(this, PoseMimicGameActivity::class.java))
                    finish()
                }
                is AppAction.StartPopGame -> {
                    action.twoPlayer?.let {
                        multiTracker.setMode(if (it) PlayerSelectMode.LOCK_TWO else PlayerSelectMode.LOCK_ONE)
                        btnModeToggle.text = multiTracker.mode.label
                    }
                    if (multiTracker.readyLobbyActive) {
                        currentTheme = action.theme ?: currentTheme
                        highlightThemeButtons()
                    } else {
                        startRound(action.theme ?: currentTheme, speakIntro = true)
                    }
                }
                else -> AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)
            }
        }
    }
}
