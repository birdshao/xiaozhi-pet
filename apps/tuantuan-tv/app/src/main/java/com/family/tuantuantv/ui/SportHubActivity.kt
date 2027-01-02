package com.family.tuantuantv.ui

import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.os.Bundle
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
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V13.0 水彩绘本风「团团运动与创意乐园」（已统一接入 Hand2DCursorSession + AppActionNavigator）：
 * - 三大体感运动（百科拍拍乐 / 动物模仿秀 / 123 木头人）+ 两大创意空间（音乐节拍屋 / 魔法画板）；
 * - 柔和 22% 视觉磁吸猫爪 + 自动 /api/diag 遥测 + 遥控器 + 灵犀指针 + 全指令语音！
 */
class SportHubActivity : AppCompatActivity(),
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var btnBack: TextView
    private lateinit var btnDuoToggle: TextView
    private lateinit var btnVoiceMic: TextView
    private lateinit var mirrorUi: MagicMirrorUi
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var cursorSession: Hand2DCursorSession

    private val gestureTargets = mutableListOf<MagneticTarget>()
    private val numberedCards = mutableListOf<View>()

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
            magnetPadDp = 32f,
            idleAimHint = "移动猫爪挑一个游戏吧"
        )
        app.voiceOrchestrator.speak(
            R.raw.v_game_ready_one,
            VoicePriority.AMBIENT_HINT,
            cooldownKey = "sporthub_welcome",
            oncePerSession = true
        )
    }

    private fun buildUi() {
        val root = FrameLayout(this)

        // 全屏柔和树屋水彩背景 + 轻透奶白柔纱
        val bgImg = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            ArtAssets.loadBitmap(this@SportHubActivity, "art/bg_treehouse_day.jpg", 1920)?.let { setImageBitmap(it) }
        }
        root.addView(bgImg, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(View(this).apply { setBackgroundColor(Color.parseColor("#B5FAF3E6")) }, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(30f), dp(22f), dp(30f), dp(14f))
            clipChildren = false
            clipToPadding = false
        }

        // 顶部栏
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        btnBack = makePill("◀ 回树屋", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() }
        topBar.addView(btnBack)

        topBar.addView(TextView(this).apply {
            text = "${app.store.state.childName}的运动乐园"
            textSize = 23f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            isSingleLine = true
            setPadding(dp(14f), 0, dp(12f), 0)
        })

        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        btnDuoToggle = makePill(
            if (app.config.twoPlayerSport) "模式：双人同玩" else "模式：单人主角",
            DesignTokens.SKY_BLUE, Color.WHITE
        ) {
            val cfg = app.config.copy(
                twoPlayerSport = !app.config.twoPlayerSport,
                pinnedBookIds = app.config.pinnedBookIds.toMutableList(),
                hiddenCategories = app.config.hiddenCategories.toMutableList()
            )
            app.updateConfig(cfg)
            btnDuoToggle.text = if (cfg.twoPlayerSport) "模式：双人同玩" else "模式：单人主角"
        }
        topBar.addView(btnDuoToggle, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(10f) })

        btnVoiceMic = makePill("🎙 语音选游戏", DesignTokens.BRAND_GREEN, Color.WHITE) {
            app.voicePlayer.playWake()
            app.voiceAssistant.triggerListenWindow("语音选游戏")
        }
        topBar.addView(btnVoiceMic, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(12f) })

        mirrorUi = Hand2DCursorSession.createMagicMirror(this, app.config.mirrorCamera)
        topBar.addView(mirrorUi.container, LinearLayout.LayoutParams(dp(96f), dp(60f)))

        shell.addView(topBar)

        // 中央 3 张超大水彩运动游戏卡片
        val cardRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
            clipToPadding = false
            setPadding(0, dp(12f), 0, dp(10f))
        }

        val cPop = createGameCard(
            title = "① 百科拍拍乐",
            badge = "拍泡泡 · 双语启蒙",
            desc = "伸出小手拍破魔法泡泡，边玩边认识动物水果！",
            assetPath = "cards/bear.png",
            accent = DesignTokens.CORAL_PEACH
        ) {
            startActivity(Intent(this, PopGameActivity::class.java).apply {
                putExtra("twoPlayer", app.config.twoPlayerSport)
            })
        }

        val cMimic = createGameCard(
            title = "② 动物模仿秀",
            badge = "学体操 · 全身伸展",
            desc = "学长颈鹿摘叶、小飞机飞、小企鹅摇摆，95cm 宝宝轻松玩！",
            assetPath = "cards/giraffe.png",
            accent = DesignTokens.WARM_YELLOW
        ) {
            startActivity(Intent(this, PoseMimicGameActivity::class.java))
        }

        val cRedLight = createGameCard(
            title = "③ 123 木头人",
            badge = "节奏律动 · 专注定格",
            desc = "绿灯跟着团团蹦蹦跳，黄灯一二三预备，红灯一秒变身小雕像！",
            assetPath = "cards/penguin.png",
            accent = DesignTokens.BRAND_GREEN
        ) {
            startActivity(Intent(this, RedLightGameActivity::class.java))
        }

        val lp = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
            setMargins(dp(14f), 0, dp(14f), 0)
        }
        cardRow.addView(cPop, LinearLayout.LayoutParams(lp))
        cardRow.addView(cMimic, LinearLayout.LayoutParams(lp))
        cardRow.addView(cRedLight, LinearLayout.LayoutParams(lp))

        shell.addView(cardRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ))

        // V9.0 创意艺术与音乐律动双卡条（音乐节拍屋 + 隔空魔法画板）
        val creativeRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
            clipToPadding = false
            setPadding(0, dp(4f), 0, dp(6f))
        }
        val cMusic = createWideCreativeCard(
            title = "④ 🎵 团团音乐节拍屋",
            subtitle = "五声音阶隔空打鼓 · 自由即兴 & AI 记忆跟拍挑战",
            accent = DesignTokens.SKY_BLUE
        ) {
            startActivity(Intent(this, RhythmBandActivity::class.java))
        }
        val cDraw = createWideCreativeCard(
            title = "⑤ 🎨 隔空彩虹魔法画板",
            subtitle = "空中涂鸦彩虹/贴纸 · AI 夸夸存画廊",
            accent = Color.parseColor("#9A72C9")
        ) {
            startActivity(Intent(this, MagicDrawActivity::class.java))
        }
        val wideLp = LinearLayout.LayoutParams(0, dp(84f), 1f).apply {
            setMargins(dp(14f), 0, dp(14f), 0)
        }
        creativeRow.addView(cMusic, LinearLayout.LayoutParams(wideLp))
        creativeRow.addView(cDraw, LinearLayout.LayoutParams(wideLp))
        shell.addView(creativeRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ))

        shell.addView(TextView(this).apply {
            text = "提示：挥挥手唤猫爪握拳打开 · 也可直接喊「拍泡泡 / 模仿秀 / 木头人 / 敲鼓 / 画画」"
            textSize = 14.5f
            setTextColor(DesignTokens.MUTED_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            setPadding(0, dp(2f), 0, 0)
        })

        root.addView(shell, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        handOverlay = Hand2DCursorSession.createOverlay(this)
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        numberedCards.clear()
        numberedCards.addAll(listOf(cPop, cMimic, cRedLight, cMusic, cDraw))

        gestureTargets.clear()
        gestureTargets.add(MagneticTarget(cPop, "百科拍拍乐"))
        gestureTargets.add(MagneticTarget(cMimic, "动物模仿秀"))
        gestureTargets.add(MagneticTarget(cRedLight, "123 木头人"))
        gestureTargets.add(MagneticTarget(cMusic, "音乐节拍屋"))
        gestureTargets.add(MagneticTarget(cDraw, "魔法画板"))
        gestureTargets.add(MagneticTarget(btnBack, "回树屋"))
        gestureTargets.add(MagneticTarget(btnDuoToggle, "切换单双人"))
        gestureTargets.add(MagneticTarget(btnVoiceMic, "语音选游戏"))

        setContentView(root)
        cPop.requestFocus()
    }

    private fun createWideCreativeCard(title: String, subtitle: String, accent: Int, onClick: () -> Unit): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(20f), dp(10f), dp(20f), dp(10f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@SportHubActivity, false, accent, 24f)
            elevation = 8f

            val textCol = LinearLayout(this@SportHubActivity).apply { orientation = LinearLayout.VERTICAL }
            textCol.addView(TextView(this@SportHubActivity).apply {
                text = title
                textSize = 20f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
            })
            textCol.addView(TextView(this@SportHubActivity).apply {
                text = subtitle
                textSize = 13.5f
                setTextColor(DesignTokens.MUTED_COCOA)
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
                setPadding(0, dp(3f), 0, 0)
            })
            addView(textCol, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(10f)
            })

            addView(TextView(this@SportHubActivity).apply {
                text = "去玩 ▶"
                textSize = 15f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(this@SportHubActivity, accent)
                setPadding(dp(16f), dp(7f), dp(16f), dp(7f))
            })

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@SportHubActivity, f, accent, 24f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) app.voicePlayer.playMarimba()
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun createGameCard(
        title: String,
        badge: String,
        desc: String,
        assetPath: String,
        accent: Int,
        onClick: () -> Unit
    ): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(16f), dp(14f), dp(16f), dp(12f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@SportHubActivity, false, accent, 28f)
            elevation = 9f

            addView(TextView(this@SportHubActivity).apply {
                text = badge
                textSize = 14f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(this@SportHubActivity, accent)
                setPadding(dp(14f), dp(4f), dp(14f), dp(4f))
            })

            val iv = ImageView(this@SportHubActivity).apply {
                scaleType = ImageView.ScaleType.FIT_CENTER
                try {
                    assets.open(assetPath).use { setImageBitmap(BitmapFactory.decodeStream(it)) }
                } catch (_: Exception) {}
            }
            addView(iv, LinearLayout.LayoutParams(dp(112f), dp(112f)).apply {
                topMargin = dp(8f)
                bottomMargin = dp(6f)
            })

            addView(TextView(this@SportHubActivity).apply {
                text = title
                textSize = 23f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
            })

            addView(TextView(this@SportHubActivity).apply {
                text = desc
                textSize = 13.5f
                setTextColor(DesignTokens.MUTED_COCOA)
                gravity = Gravity.CENTER
                maxLines = 3
                ellipsize = android.text.TextUtils.TruncateAt.END
                setLineSpacing(3f, 1.12f)
                setPadding(dp(4f), dp(6f), dp(4f), 0)
            })

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@SportHubActivity, f, accent, 28f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) app.voicePlayer.playMarimba()
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun makePill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        textSize = 16f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(this@SportHubActivity, bg)
        setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
        isFocusable = true
        isClickable = true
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
            app.voiceAssistant.setMediaPlayingLoud(false)
            app.voiceAssistant.start()
        }
    }

    override fun onPause() {
        super.onPause()
        cursorSession.onPause()
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        cursorSession.onDestroy()
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread {
            voiceHudBar.renderState(state)
            btnVoiceMic.text = when (state.mode) {
                VoiceUiMode.LISTENING -> if (state.partialText.isNotBlank()) "● 「${state.partialText}」" else "● 请说游戏名…"
                else -> "🎙 语音选游戏"
            }
        }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app)
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        val action = VoiceIntentParser.parse(text, emptyList(), inReaderScene = false)
        runOnUiThread {
            if (action == null) {
                VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, null)
                return@runOnUiThread
            }
            voiceHudBar.flashHeard(text)
            if (action is AppAction.SelectIndex) {
                val idx = if (action.index1Based == -1) numberedCards.lastIndex else action.index1Based - 1
                numberedCards.getOrNull(idx)?.performClick()
                return@runOnUiThread
            }
            AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = false)
        }
    }
}
