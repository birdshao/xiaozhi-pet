package com.family.tuantuantv.ui

import android.Manifest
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
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.ai.RhythmBeatEngine
import com.family.tuantuantv.ai.RhythmMode
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.vision.CameraVisionEngine
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.VisionFrameResult
import com.family.tuantuantv.vision.VisionMode
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V9.0 客厅隔空「团团音乐节拍屋」（五声音阶治愈打击乐 + AI 记忆跟拍挑战）：
 * - 4 枚发光大号水彩乐器垫（Do/Re/Mi/Sol），左右手隔空挥拍或遥控器/指针点击即响，
 *   五声音阶怎么敲都动听，彻底解放 3 岁宝宝的音乐节奏天赋！
 * - 支持「自由敲敲乐」与「AI 节拍跟拍」双模式，跟拍难度由 AiAdaptiveDifficulty 自动调节。
 */
class RhythmBandActivity : AppCompatActivity(),
    CameraVisionEngine.Listener,
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var btnMode: TextView
    private lateinit var btnReplaySeq: TextView
    private lateinit var tvScore: TextView
    private lateinit var tvBanner: TextView
    private lateinit var avatarView: TuantuanAvatarView
    private lateinit var mirrorContainer: FrameLayout
    private lateinit var mirrorPreview: PreviewView
    private lateinit var voiceHudBar: GlobalVoiceHudBar

    private val padViews = mutableListOf<LinearLayout>()
    private val padColors = listOf(
        Color.parseColor("#E37D6F"),
        Color.parseColor("#EFA94A"),
        Color.parseColor("#5699C9"),
        Color.parseColor("#5C9E78")
    )
    private val padTitles = listOf("🍓 草莓鼓", "🌻 太阳木琴", "☁️ 云朵风铃", "⭐ 星星钹")
    private val padNotes = listOf("Do · 1", "Re · 2", "Mi · 3", "Sol · 5")

    private var mode = RhythmMode.FREESTYLE
    private var freestyleHits = 0
    @Volatile private var isDemonstrating = false
    private val beatEngine = RhythmBeatEngine(padCount = 4)
    private val handler = Handler(Looper.getMainLooper())

    private lateinit var visionEngine: CameraVisionEngine
    private val multiTracker = MultiPlayerTracker().apply { setMode(PlayerSelectMode.LOCK_ONE) }
    private val padCooldownMs = LongArray(4)
    private var prevLeftZone = -1
    private var prevRightZone = -1
    private var prevLeftY = 1f
    private var prevRightY = 1f

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        visionEngine = CameraVisionEngine(this).apply { setListener(this@RhythmBandActivity) }

        buildUi()
        app.voiceOrchestrator.speak(R.raw.v_music_intro, VoicePriority.AMBIENT_HINT, cooldownKey = "music_intro", oncePerSession = true)
    }

    private fun buildUi() {
        val root = FrameLayout(this)

        val bgImg = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            ArtAssets.loadBitmap(this@RhythmBandActivity, "art/bg_treehouse_day.jpg", 1920)?.let { setImageBitmap(it) }
        }
        root.addView(bgImg, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(View(this).apply { setBackgroundColor(Color.parseColor("#C8FAF3E6")) }, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(26f), dp(40f), dp(26f), dp(14f))
            clipChildren = false
        }

        // 顶栏
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        topBar.addView(makePill("◀ 返回", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() })

        btnMode = makePill("切换：AI 节拍跟拍", DesignTokens.SKY_BLUE, Color.WHITE) {
            mode = if (mode == RhythmMode.FREESTYLE) RhythmMode.FOLLOW_BEAT else RhythmMode.FREESTYLE
            if (mode == RhythmMode.FOLLOW_BEAT) {
                btnMode.text = "切回：自由敲敲乐"
                btnReplaySeq.visibility = View.VISIBLE
                beatEngine.reset()
                startNextPatternDemo()
            } else {
                handler.removeCallbacksAndMessages(null)
                isDemonstrating = false
                btnMode.text = "切换：AI 节拍跟拍"
                btnReplaySeq.visibility = View.GONE
                tvBanner.text = "自由敲敲乐模式：举起左右手挥拍 4 枚发光乐器，怎么拍都是好听的小曲！"
            }
        }
        topBar.addView(btnMode)

        btnReplaySeq = makePill("🔊 再看一遍示范", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            playDemoSequence(beatEngine.currentPattern)
        }.apply { visibility = View.GONE }
        topBar.addView(btnReplaySeq)

        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        tvScore = TextView(this).apply {
            text = "🎵 0 拍"
            textSize = 18f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@RhythmBandActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1.5f)
            setPadding(dp(16f), dp(7f), dp(16f), dp(7f))
        }
        topBar.addView(tvScore, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(10f) })

        mirrorContainer = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@RhythmBandActivity, true, DesignTokens.WOOD_BORDER, 14f)
            setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
            elevation = 6f
            visibility = View.GONE
        }
        mirrorPreview = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            scaleX = if (app.config.mirrorCamera) -1f else 1f
        }
        // V34.1 仅在摄像头真实出帧后才显示右上角小窗，消除未出帧/占用时的纯黑矩形！
        mirrorPreview.previewStreamState.observe(this) { state ->
            mirrorContainer.visibility = if (state == PreviewView.StreamState.STREAMING) View.VISIBLE else View.GONE
        }
        mirrorContainer.addView(mirrorPreview, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        topBar.addView(mirrorContainer, LinearLayout.LayoutParams(dp(92f), dp(58f)))

        shell.addView(topBar)

        // 中央舞蹈团团 + 节奏提示气泡
        val centerBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
        }
        avatarView = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.54f
            petScaleRatio = 0.85f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        centerBox.addView(avatarView, LinearLayout.LayoutParams(dp(168f), dp(160f)))

        tvBanner = TextView(this).apply {
            text = "叮咚！举起左右手挥拍下方 4 枚发光乐器，或按遥控器方向键，跟团团一起开音乐会吧！"
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@RhythmBandActivity, Color.parseColor("#F0FFFDF7"), DesignTokens.WOOD_BORDER, 1.4f, 22f)
            setPadding(dp(22f), dp(7f), dp(22f), dp(7f))
            maxWidth = dp(800f)
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
            elevation = 6f
        }
        centerBox.addView(tvBanner, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(6f) })

        shell.addView(centerBox, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ))

        // 底部 4 枚发光水彩乐器垫
        val padsRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
            clipToPadding = false
        }
        padViews.clear()
        for (i in 0 until 4) {
            val pad = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER
                background = DesignTokens.makeParchmentCard(this@RhythmBandActivity, false, padColors[i], 30f)
                setPadding(dp(12f), dp(20f), dp(12f), dp(20f))
                elevation = 10f
                isFocusable = true
                isClickable = true

                addView(TextView(this@RhythmBandActivity).apply {
                    text = padTitles[i]
                    textSize = 23f
                    setTextColor(DesignTokens.INK_COCOA)
                    paint.isFakeBoldText = true
                    gravity = Gravity.CENTER
                })
                addView(TextView(this@RhythmBandActivity).apply {
                    text = padNotes[i]
                    textSize = 16f
                    setTextColor(Color.WHITE)
                    paint.isFakeBoldText = true
                    background = DesignTokens.makePill(this@RhythmBandActivity, padColors[i])
                    setPadding(dp(16f), dp(5f), dp(16f), dp(5f))
                }, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { topMargin = dp(10f) })

                setOnFocusChangeListener { v, f ->
                    v.background = DesignTokens.makeParchmentCard(this@RhythmBandActivity, f, padColors[i], 28f)
                    DesignTokens.animateSquishyFocus(v, f)
                }
                setOnClickListener { triggerPadHit(i) }
            }
            padViews.add(pad)
            padsRow.addView(pad, LinearLayout.LayoutParams(0, dp(126f), 1f).apply {
                setMargins(dp(9f), dp(4f), dp(9f), dp(10f))
            })
        }
        shell.addView(padsRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(8f) })

        root.addView(shell, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)
        setContentView(root)
        padViews.firstOrNull()?.requestFocus()
    }

    private fun startNextPatternDemo() {
        val seq = beatEngine.nextPattern()
        playDemoSequence(seq)
    }

    private fun playDemoSequence(seq: List<Int>) {
        if (seq.isEmpty()) return
        isDemonstrating = true
        tvBanner.text = "✨ 看团团先示范 ${seq.size} 拍，记住哪几枚乐器亮起来哦！"
        val stepDelay = (580f / beatEngine.difficulty.speedMultiplier).toLong().coerceIn(420L, 760L)
        seq.forEachIndexed { idx, padIdx ->
            handler.postDelayed({
                if (isFinishing) return@postDelayed
                flashPad(padIdx, demo = true)
                app.voicePlayer.playPentatonicNote(padIdx)
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.WAVE_GREET, 0.9f, heartsCount = 1)
            }, 450L + idx * stepDelay)
        }
        handler.postDelayed({
            if (isFinishing) return@postDelayed
            isDemonstrating = false
            tvBanner.text = "轮到${app.store.state.childName}拍啦！按刚才的顺序拍亮乐器吧！"
            if (beatEngine.difficulty.shouldShowGentleHint) {
                seq.firstOrNull()?.let { flashPad(it, demo = true) }
            }
        }, 550L + seq.size * stepDelay)
    }

    private fun triggerPadHit(padIndex: Int) {
        if (isDemonstrating) return
        val now = SystemClock.uptimeMillis()
        if (now - padCooldownMs[padIndex] < 240L) return
        padCooldownMs[padIndex] = now

        flashPad(padIndex, demo = false)
        app.voicePlayer.playPentatonicNote(padIndex)
        avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 1.1f, heartsCount = 2)

        if (mode == RhythmMode.FREESTYLE) {
            freestyleHits++
            tvScore.text = "🎵 $freestyleHits 拍"
            if (freestyleHits % 12 == 0) {
                app.store.recordMusicSession(1)
                app.voicePlayer.playPentatonicNote(4)
                tvBanner.text = "🎶 哇！${app.store.state.childName}已经自由奏出 $freestyleHits 个美妙音符，收获 3 颗音乐星！"
                val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                    AiLessonType.MOTION_SPORT,
                    app.store.state.childName
                )
                if (guidedHandoff != null) {
                    handler.postDelayed({
                        if (!isFinishing) LessonCompleteBridgeDialog.show(this, app, guidedHandoff)
                    }, 900L)
                    return
                }
                app.voiceOrchestrator.speak(R.raw.v_music_cheer, VoicePriority.GAME_CUE, cooldownKey = "music_free", cooldownMs = 6000L)
            }
            return
        }

        // AI 跟拍挑战模式
        val outcome = beatEngine.submitHit(padIndex)
        if (outcome.melodyCompleted) {
            tvScore.text = "🎵 ${outcome.completedMelodies} 曲"
            app.voicePlayer.playPentatonicNote(4)
            app.voicePlayer.playCelebrate()
            tvBanner.text = "🌟 太准啦！完成第 ${outcome.completedMelodies} 首小旋律，团团为你欢呼！"
            avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.2f, heartsCount = 5)
            if (outcome.completedMelodies % 2 == 0) {
                app.store.recordMusicSession(outcome.completedMelodies)
                val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                    AiLessonType.MOTION_SPORT,
                    app.store.state.childName
                )
                if (guidedHandoff != null) {
                    handler.postDelayed({
                        if (!isFinishing) LessonCompleteBridgeDialog.show(this, app, guidedHandoff)
                    }, 900L)
                    return
                }
            }
            val nextOnce = java.util.concurrent.atomic.AtomicBoolean(false)
            val goNext: () -> Unit = {
                if (nextOnce.compareAndSet(false, true)) {
                    handler.postDelayed({ if (!isFinishing && !isDestroyed && mode == RhythmMode.FOLLOW_BEAT) startNextPatternDemo() }, 700L)
                }
            }
            handler.postDelayed({ goNext() }, 4500L)
            app.voiceOrchestrator.speak(R.raw.v_music_cheer, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
                goNext()
            }
        } else if (outcome.matched) {
            tvBanner.text = "拍对啦！下一拍是哪枚乐器呢？"
        } else {
            val exp = outcome.nextExpectedPad ?: 0
            tvBanner.text = "差一点点哦，再试试亮起来的「${padTitles[exp]}」吧！"
            flashPad(exp, demo = true)
        }
    }

    private fun flashPad(padIndex: Int, demo: Boolean) {
        val v = padViews.getOrNull(padIndex) ?: return
        val col = padColors[padIndex]
        v.background = DesignTokens.makeParchmentCard(this, true, col, 30f)
        v.animate().cancel()
        v.animate().scaleX(if (demo) 1.09f else 1.12f).scaleY(if (demo) 1.09f else 1.12f).setDuration(110)
            .withEndAction {
                v.animate().scaleX(1f).scaleY(1f).setDuration(190).withEndAction {
                    v.background = DesignTokens.makeParchmentCard(this, v.isFocused, col, 30f)
                }.start()
            }.start()
    }

    private fun makePill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        textSize = 15f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(this@RhythmBandActivity, bg)
        setPadding(dp(15f), dp(8f), dp(15f), dp(8f))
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

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    override fun onResume() {
        super.onResume()
        val camOk = ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        if (camOk) {
            visionEngine.start(this, VisionMode.SPORT_SINGLE, mirrorPreview)
        } else {
            mirrorContainer.visibility = View.GONE
        }
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.setMotionGameMode(true)
            app.voiceAssistant.start()
        }
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacksAndMessages(null)
        isDemonstrating = false
        prevLeftZone = -1
        prevRightZone = -1
        prevLeftY = 1f
        prevRightY = 1f
        visionEngine.stop()
        app.voiceAssistant.setMotionGameMode(false)
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        visionEngine.release()
    }

    /** V34.0 迁移至 MultiPlayerTracker + 躯干相对 4 扇区 + 滞回防抖 + 支持同垫连拍 + 示范期隔离 */
    override fun onVisionFrame(frame: VisionFrameResult) {
        if (isDemonstrating) return
        val persons = multiTracker.update(frame.poses, SystemClock.uptimeMillis())
        val player = persons.firstOrNull { it.isPrimary } ?: persons.firstOrNull { it.isActive } ?: return
        if (player.landmarks.size < 17) return
        val mirror = app.config.mirrorCamera
        val centerX = if (mirror) 1f - player.centerX else player.centerX
        val halfSpan = maxOf(player.shoulderWidth * 1.45f, 0.22f)
        val activeTopLimit = player.shoulderY + maxOf(player.shoulderWidth * 0.35f, 0.05f)

        fun evalHand(rawX: Float, rawY: Float, vis: Float, prevZone: Int, prevY: Float): Pair<Int, Float> {
            if (vis < 0.30f || rawY > activeTopLimit) return -1 to rawY
            val x = if (mirror) 1f - rawX else rawX
            val rel = ((x - centerX) / (halfSpan * 2f) + 0.5f).coerceIn(0f, 0.999f)
            val floatZone = rel * 4f
            val rawZone = floatZone.toInt().coerceIn(0, 3)
            // ±0.06 边界滞回，杜绝手停在分界线上鬼畜乱响
            val zone = if (prevZone in 0..3 && rawZone != prevZone) {
                val center = prevZone + 0.5f
                if (kotlin.math.abs(floatZone - center) <= 0.56f) prevZone else rawZone
            } else rawZone
            val swung = kotlin.math.abs(rawY - prevY) >= 0.045f && prevY <= activeTopLimit + 0.08f
            if (zone != prevZone || swung) {
                runOnUiThread { triggerPadHit(zone) }
            }
            return zone to rawY
        }

        val lw = player.landmarks[15]
        val rw = player.landmarks[16]
        val (lz, ly) = evalHand(lw.x, lw.y, lw.visibility, prevLeftZone, prevLeftY)
        val (rz, ry) = evalHand(rw.x, rw.y, rw.visibility, prevRightZone, prevRightY)
        prevLeftZone = lz; prevLeftY = ly
        prevRightZone = rz; prevRightY = ry
    }

    override fun onVisionStatus(available: Boolean, message: String) {
        if (!available) runOnUiThread { mirrorContainer.visibility = View.GONE }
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
            voiceHudBar.flashHeard(text)
            when {
                text.contains("跟拍") || text.contains("挑战") -> if (mode != RhythmMode.FOLLOW_BEAT) btnMode.performClick()
                text.contains("自由") -> if (mode != RhythmMode.FREESTYLE) btnMode.performClick()
                text.contains("再听") || text.contains("示范") -> playDemoSequence(beatEngine.currentPattern)
                text.contains("返回") || text.contains("回家") || text.contains("退出") -> finish()
                else -> {
                    com.family.tuantuantv.voice.VoiceIntentParser.parse(text, emptyList(), false)?.let {
                        AppActionNavigator.dispatchCommon(this, app, it, finishSelfOnNavigate = true)
                    }
                }
            }
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        return when (keyCode) {
            KeyEvent.KEYCODE_1 -> { triggerPadHit(0); true }
            KeyEvent.KEYCODE_2 -> { triggerPadHit(1); true }
            KeyEvent.KEYCODE_3 -> { triggerPadHit(2); true }
            KeyEvent.KEYCODE_4 -> { triggerPadHit(3); true }
            // V34.0 移除 DPAD_LEFT/RIGHT 硬编码抢键，让遥控器自然遍历 0→1→2→3 全部 4 枚乐器垫！
            else -> super.onKeyDown(keyCode, event)
        }
    }
}
