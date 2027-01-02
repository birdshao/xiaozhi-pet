package com.family.tuantuantv.ui

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.FoodItem
import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.core.StickerId
import com.family.tuantuantv.core.WardrobeCatalog
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState
import kotlin.math.hypot

/**
 * V6.0 全统一隔空猫爪水彩儿童房 · 陪团团互动页：
 * - 与首页 / 绘本馆 / 运动乐园 100% 统一「挥手唤猫爪 → 移动磁吸 → 握拳喂食/换装 → 放手即隐」交互语法；
 * - 洗澡标签页同时支持免握拳自由挥手搓泡泡（0/8 -> 8/8）+ 满屏虹彩泡泡粒子；
 * - 水彩贴纸解锁庆祝彩带 + 一键语音直说，零割裂感！
 */
class CareActivity : AppCompatActivity(),
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var avatarView: TuantuanAvatarView
    private lateinit var tvReaction: TextView
    private lateinit var tvStickerRibbon: TextView
    private lateinit var contentPanel: LinearLayout
    private lateinit var btnBack: TextView
    private lateinit var btnVoiceMic: TextView
    private lateinit var mirrorUi: MagicMirrorUi
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var cursorSession: Hand2DCursorSession

    private val tabButtons = mutableListOf<TextView>()
    private val gestureTargets = mutableListOf<MagneticTarget>()
    private var currentTab = 0
    private var pendingWardrobeFocusId: Int? = null
    private var bathWaveProgress = 0
    private var tvBathProgressTitle: TextView? = null
    private var lastBathWaveMs = 0L
    private var prevBathHandX = -1f
    private var prevBathHandY = -1f

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        currentTab = intent.getIntExtra("tab", 0)

        buildUi()
        cursorSession = Hand2DCursorSession(
            activity = this,
            app = app,
            mirrorUi = mirrorUi,
            overlay = handOverlay,
            targetsProvider = { gestureTargets },
            magnetPadDp = 32f,
            idleAimHint = "移动猫爪挑美食或装扮",
            onRawFrame = { frame, now ->
                val topH = frame.hands.firstOrNull()
                if (topH != null) {
                    avatarView.gazeTargetX = if (app.config.mirrorCamera) 1f - topH.palmCenterX else topH.palmCenterX
                    avatarView.gazeTargetY = topH.palmCenterY
                }
                // 泡泡澡标签页保留“免握拳直接挥手搓泡泡”超低门槛乐趣！
                if (app.config.gestureControlEnabled && currentTab == 1 && topH != null && topH.isRaisedInZone) {
                    if (prevBathHandX >= 0f) {
                        val d = hypot(topH.palmCenterX - prevBathHandX, topH.palmCenterY - prevBathHandY)
                        if (d >= 0.055f && now - lastBathWaveMs >= 460L) {
                            lastBathWaveMs = now
                            advanceBathBubble(byWave = true)
                        }
                    }
                    prevBathHandX = topH.palmCenterX
                    prevBathHandY = topH.palmCenterY
                }
            }
        )
        switchTab(currentTab)

        val autoFoodId = intent.getIntExtra("feedFoodId", -1)
        if (autoFoodId >= 0) {
            doFeed(FoodItem.fromId(autoFoodId))
        }
    }

    private fun buildUi() {
        val root = FrameLayout(this)

        avatarView = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.NURSERY
            petCenterXRatio = 0.25f
            petCenterYRatio = 0.58f
            petScaleRatio = 0.52f
            wornOutfit = app.store.state.worn
            growthStage = app.store.growthStage()
            isClickable = true
            isFocusable = false
            isFocusableInTouchMode = false
            setOnClickListener {
                app.store.recordTickle()
                tvReaction.text = "嘻嘻，${app.store.state.childName}挠得团团咯咯笑不停啦！"
                triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.4f, heartsCount = 3)
                app.voiceOrchestrator.speak(R.raw.v_tickle_done, VoicePriority.INTERACTIVE)
            }
        }
        root.addView(avatarView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(30f), dp(40f), dp(30f), dp(14f))
            clipChildren = false
        }

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        btnBack = makeTabBtn("◀ 回树屋", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() }
        topBar.addView(btnBack)

        val t0 = makeTabBtn("喂美食", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) { switchTab(0) }
        val t1 = makeTabBtn("泡泡澡与打卡", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) { switchTab(1) }
        val t2 = makeTabBtn("贴纸与换装", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) { switchTab(2) }
        tabButtons.clear()
        tabButtons.addAll(listOf(t0, t1, t2))
        tabButtons.forEach { topBar.addView(it) }

        topBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        btnVoiceMic = makeTabBtn("🎙 点我直说", DesignTokens.BRAND_GREEN, Color.WHITE) {
            app.voicePlayer.playWake()
            app.voiceAssistant.triggerListenWindow("照护直说")
        }
        topBar.addView(btnVoiceMic)

        mirrorUi = Hand2DCursorSession.createMagicMirror(this, app.config.mirrorCamera)
        topBar.addView(mirrorUi.container, LinearLayout.LayoutParams(dp(92f), dp(58f)))

        shell.addView(topBar)

        val body = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, dp(12f), 0, 0)
            clipChildren = false
        }

        val leftOverlay = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            setPadding(dp(8f), dp(14f), dp(16f), 0)
        }
        tvReaction = TextView(this).apply {
            text = "今天想给团团吃什么好吃的呀？"
            textSize = 19f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@CareActivity, Color.parseColor("#ECFFFDF7"), DesignTokens.WOOD_BORDER, 1.4f, 22f)
            setPadding(dp(22f), dp(12f), dp(22f), dp(12f))
            elevation = 6f
        }
        leftOverlay.addView(tvReaction, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ))
        body.addView(leftOverlay, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 0.44f))

        val scroll = ScrollView(this).apply {
            isVerticalScrollBarEnabled = false
            setPadding(dp(18f), 0, dp(4f), 0)
            clipToPadding = false
        }
        contentPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            clipChildren = false
            clipToPadding = false
        }
        scroll.addView(contentPanel)
        body.addView(scroll, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 0.56f))

        shell.addView(body, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ))
        root.addView(shell, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        tvStickerRibbon = TextView(this).apply {
            textSize = 20f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@CareActivity, Color.parseColor("#ECEFA94A"), Color.WHITE, 2f, 26f)
            setPadding(dp(28f), dp(12f), dp(28f), dp(12f))
            elevation = 18f
            visibility = View.GONE
        }
        root.addView(tvStickerRibbon, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP or Gravity.CENTER_HORIZONTAL
        ).apply { topMargin = dp(76f) })

        handOverlay = Hand2DCursorSession.createOverlay(this)
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
    }

    private fun resetTargets() {
        gestureTargets.clear()
        cursorSession.clearHoverState()
        gestureTargets.add(MagneticTarget(btnBack, "回树屋"))
        gestureTargets.add(MagneticTarget(btnVoiceMic, "点我直说"))
        val labels = listOf("喂美食", "泡泡澡与打卡", "贴纸与换装")
        tabButtons.forEachIndexed { idx, v ->
            gestureTargets.add(MagneticTarget(v, labels.getOrElse(idx) { "标签" }))
        }
    }

    private fun showStickerRibbon(stickerTitle: String) {
        tvStickerRibbon.animate().cancel()
        tvStickerRibbon.text = "★ 解锁永久成长贴纸：「$stickerTitle」！"
        tvStickerRibbon.alpha = 0f
        tvStickerRibbon.scaleX = 0.85f
        tvStickerRibbon.scaleY = 0.85f
        tvStickerRibbon.visibility = View.VISIBLE
        tvStickerRibbon.animate()
            .alpha(1f).scaleX(1f).scaleY(1f).setDuration(240)
            .withEndAction {
                tvStickerRibbon.animate().alpha(0f).setStartDelay(2600L).setDuration(380)
                    .withEndAction { tvStickerRibbon.visibility = View.GONE }.start()
            }.start()
    }

    private fun makeTabBtn(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView {
        return TextView(this).apply {
            text = label
            textSize = 16.5f
            setTextColor(fg)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@CareActivity, bg, DesignTokens.WOOD_BORDER, 1.2f)
            setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
            isFocusable = true
            isClickable = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(10f) }
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun updateTabVisuals() {
        val activeColors = intArrayOf(DesignTokens.WARM_YELLOW, DesignTokens.SKY_BLUE, DesignTokens.BRAND_GREEN)
        for (i in tabButtons.indices) {
            val active = i == currentTab
            tabButtons[i].background = DesignTokens.makePill(
                this,
                if (active) activeColors[i] else DesignTokens.GLASS_LIGHT,
                if (active) Color.TRANSPARENT else DesignTokens.WOOD_BORDER,
                if (active) 0f else 1.2f
            )
            tabButtons[i].setTextColor(if (active) Color.WHITE else DesignTokens.INK_COCOA)
        }
    }

    private fun switchTab(tab: Int) {
        currentTab = tab
        updateTabVisuals()
        contentPanel.removeAllViews()
        resetTargets()
        when (tab) {
            0 -> renderFeedTab()
            1 -> renderBathAndHabitTab()
            else -> renderStickersAndWardrobeTab()
        }
    }

    private fun renderFeedTab() {
        val grid = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            clipChildren = false
        }
        var firstCard: View? = null
        for (triple in FoodItem.entries.chunked(3)) {
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                clipChildren = false
            }
            for (food in triple) {
                val hearts = app.store.tasteHearts(food)
                val card = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    gravity = Gravity.CENTER
                    setPadding(dp(10f), dp(14f), dp(10f), dp(12f))
                    isFocusable = true
                    isClickable = true
                    background = DesignTokens.makeParchmentCard(this@CareActivity, false, DesignTokens.WARM_YELLOW, 22f)
                    elevation = 7f

                    val iv = ImageView(this@CareActivity).apply {
                        scaleType = ImageView.ScaleType.FIT_CENTER
                        ArtAssets.loadFoodIcon(this@CareActivity, food.id)?.let { setImageBitmap(it) }
                    }
                    addView(iv, LinearLayout.LayoutParams(dp(80f), dp(80f)))

                    addView(TextView(this@CareActivity).apply {
                        text = food.label
                        textSize = 18.5f
                        setTextColor(DesignTokens.INK_COCOA)
                        paint.isFakeBoldText = true
                        gravity = Gravity.CENTER
                        setPadding(0, dp(4f), 0, dp(2f))
                    })

                    addView(TextView(this@CareActivity).apply {
                        text = "★".repeat(hearts)
                        textSize = 14f
                        setTextColor(DesignTokens.WARM_YELLOW)
                        gravity = Gravity.CENTER
                    })

                    setOnFocusChangeListener { v, f ->
                        v.background = DesignTokens.makeParchmentCard(this@CareActivity, f, DesignTokens.WARM_YELLOW, 22f)
                        DesignTokens.animateSquishyFocus(v, f)
                        if (f) app.voicePlayer.playMarimba()
                    }
                    setOnClickListener { doFeed(food) }
                }
                if (firstCard == null) firstCard = card
                gestureTargets.add(MagneticTarget(card, "喂${food.label}"))
                row.addView(card, LinearLayout.LayoutParams(0, dp(164f), 1f).apply {
                    setMargins(dp(7f), dp(6f), dp(7f), dp(6f))
                })
            }
            grid.addView(row)
        }
        contentPanel.addView(grid)
        firstCard?.requestFocus()
    }

    private fun doFeed(food: FoodItem) {
        val out = app.store.feed(food)
        tvReaction.text = out.reactionText
        avatarView.wornOutfit = app.store.state.worn
        avatarView.growthStage = app.store.growthStage()
        avatarView.triggerFeedAnimation(food.id, heartsCount = out.hearts)
        app.voicePlayer.playPop()
        val voiceRes = when (out.hearts) {
            3 -> R.raw.v_feed_best
            2 -> R.raw.v_feed_good
            else -> R.raw.v_feed_nice
        }
        val myDoneOnce = java.util.concurrent.atomic.AtomicBoolean(false)
        val afterFeed: () -> Unit = {
            if (myDoneOnce.compareAndSet(false, true)) {
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    if (out.newlyUnlockedStickers.isNotEmpty()) {
                        showStickerRibbon(out.newlyUnlockedStickers.first().title)
                        app.voicePlayer.playCelebrate()
                        app.voiceOrchestrator.speak(R.raw.v_sticker_new, VoicePriority.GAME_CUE)
                    }
                    val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                        AiLessonType.PET_HABIT,
                        app.store.state.childName
                    )
                    if (guidedHandoff != null) {
                        LessonCompleteBridgeDialog.show(this, app, guidedHandoff)
                    } else if (app.inDailyJourney && app.dailyJourneyStep == 3) {
                        app.inDailyJourney = false
                        app.dailyJourneyStep = 0
                        app.store.recordDailyJourneyFinished()
                        startActivity(Intent(this, BedtimeDiaryActivity::class.java))
                        finish()
                    }
                }
            }
        }
        avatarView.postDelayed({ afterFeed() }, 4000L)
        app.voiceOrchestrator.speak(voiceRes, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) {
            afterFeed()
        }
    }

    private fun renderBathAndHabitTab() {
        bathWaveProgress = 0
        tvBathProgressTitle = null
        prevBathHandX = -1f
        prevBathHandY = -1f

        val bathCard = makeCareActionCard(
            title = "洗个香香泡泡澡（泡泡进度：0 / 8）",
            subtitle = "对着电视挥挥小手，或者点这里帮团团搓出 8 颗大泡泡！",
            accent = DesignTokens.SKY_BLUE
        ) {
            advanceBathBubble(byWave = false)
        }
        tvBathProgressTitle = bathCard.getChildAt(0) as? TextView
        gestureTargets.add(MagneticTarget(bathCard, "搓泡泡澡"))
        contentPanel.addView(bathCard)

        val tickleCard = makeCareActionCard(
            title = "给团团挠挠痒",
            subtitle = "逗逗小团团开心大笑，收获满满爱心",
            accent = DesignTokens.CORAL_PEACH
        ) {
            app.store.recordTickle()
            tvReaction.text = "喵哈哈好痒呀，团团笑得停不下来啦！"
            avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.4f, heartsCount = 3)
            app.voiceOrchestrator.speak(R.raw.v_tickle_done, VoicePriority.INTERACTIVE)
        }
        gestureTargets.add(MagneticTarget(tickleCard, "挠挠痒"))
        contentPanel.addView(tickleCard)

        val habitName = RhythmEngine.HABIT_NAMES.getOrElse(app.store.state.activeHabitIndex) { "刷牙" }
        val habitCard = makeCareActionCard(
            title = "今日好习惯 · $habitName",
            subtitle = "已经坚持连续 ${app.store.state.habitStreak} 天啦，点此盖个奖励章",
            accent = DesignTokens.BRAND_GREEN
        ) {
            val (ok, unlocked) = app.store.checkHabit()
            if (ok) {
                tvReaction.text = "太棒啦！$habitName 打卡成功，已连续 ${app.store.state.habitStreak} 天！"
                avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.6f, heartsCount = 4)
                app.voicePlayer.playCelebrate()
                app.voicePlayer.playRandomPraise()
                if (unlocked.isNotEmpty()) {
                    showStickerRibbon(unlocked.first().title)
                    app.voiceOrchestrator.speak(R.raw.v_sticker_new, VoicePriority.GAME_CUE)
                }
                val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                    AiLessonType.PET_HABIT,
                    app.store.state.childName
                )
                if (guidedHandoff != null) {
                    LessonCompleteBridgeDialog.show(this, app, guidedHandoff)
                } else {
                    switchTab(1)
                }
            } else {
                tvReaction.text = "今天已经完成「$habitName」打卡啦，明天继续加油哦！"
            }
        }
        gestureTargets.add(MagneticTarget(habitCard, "$habitName 打卡"))
        contentPanel.addView(habitCard)
        bathCard.requestFocus()
    }

    private fun advanceBathBubble(byWave: Boolean) {
        bathWaveProgress = (bathWaveProgress + 1).coerceAtMost(8)
        tvBathProgressTitle?.text = "洗个香香泡泡澡（泡泡进度：$bathWaveProgress / 8）"
        avatarView.triggerBathBurst()
        app.voicePlayer.playPop()
        if (bathWaveProgress >= 8) {
            val unlocked = app.store.recordBath()
            tvReaction.text = if (byWave) "哇！挥挥小手搓出满屋子香香泡泡啦！" else "洗得香喷喷的，团团好舒服呀！"
            app.voicePlayer.playCelebrate()
            app.voiceOrchestrator.speak(R.raw.v_bath_done, VoicePriority.INTERACTIVE)
            if (unlocked.isNotEmpty()) showStickerRibbon(unlocked.first().title)
            bathWaveProgress = 0
            tvBathProgressTitle?.text = "洗个香香泡泡澡（再来一轮：0 / 8）"
            // V34.0 搓完 8 颗泡泡澡同步完成 PET_HABIT 领学课
            val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                AiLessonType.PET_HABIT,
                app.store.state.childName
            )
            if (guidedHandoff != null && !isFinishing && !isDestroyed) {
                LessonCompleteBridgeDialog.show(this, app, guidedHandoff)
            }
        } else {
            tvReaction.text = "啵～搓出第 $bathWaveProgress 颗香香泡泡啦，继续加油！"
        }
    }

    private fun makeCareActionCard(title: String, subtitle: String, accent: Int, onClick: () -> Unit): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24f), dp(20f), dp(24f), dp(20f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@CareActivity, false, accent, 22f)
            elevation = 7f
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(dp(8f), dp(10f), dp(8f), dp(10f)) }

            addView(TextView(this@CareActivity).apply {
                text = title
                textSize = 23f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
            })
            addView(TextView(this@CareActivity).apply {
                text = subtitle
                textSize = 16f
                setTextColor(DesignTokens.MUTED_COCOA)
                setPadding(0, dp(6f), 0, 0)
            })

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@CareActivity, f, accent, 22f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) app.voicePlayer.playMarimba()
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun renderStickersAndWardrobeTab() {
        val st = app.store.state
        contentPanel.addView(TextView(this).apply {
            text = "团团的换装衣橱（收集贴纸即可解锁穿戴）"
            textSize = 18f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            setPadding(dp(8f), dp(4f), dp(8f), dp(8f))
        })

        val wardrobeViews = mutableMapOf<Int, View>()
        for (rowItems in WardrobeCatalog.items.chunked(3)) {
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            for (item in rowItems) {
                val unlocked = st.hasSticker(item.unlockSticker)
                val worn = when (item.slot) {
                    com.family.tuantuantv.core.WardrobeSlot.HEAD -> st.worn.head == item.itemId
                    com.family.tuantuantv.core.WardrobeSlot.NECK -> st.worn.neck == item.itemId
                    com.family.tuantuantv.core.WardrobeSlot.FACE -> st.worn.face == item.itemId
                    com.family.tuantuantv.core.WardrobeSlot.BED -> st.worn.bed == item.itemId
                    com.family.tuantuantv.core.WardrobeSlot.LAMP -> st.worn.lamp == item.itemId
                }
                val card = TextView(this).apply {
                    text = when {
                        worn -> "★ ${item.title}\n穿戴中"
                        unlocked -> "${item.title}\n点此穿戴"
                        else -> "${item.title}\n${item.unlockSticker.title}解锁"
                    }
                    textSize = 15f
                    setTextColor(if (unlocked) DesignTokens.INK_COCOA else DesignTokens.MUTED_COCOA)
                    paint.isFakeBoldText = unlocked
                    gravity = Gravity.CENTER
                    background = DesignTokens.makeParchmentCard(
                        this@CareActivity, worn,
                        if (worn) DesignTokens.WARM_YELLOW else DesignTokens.BRAND_GREEN, 16f
                    )
                    alpha = if (unlocked) 1f else 0.72f
                    setPadding(dp(10f), dp(12f), dp(10f), dp(12f))
                    isFocusable = true
                    isClickable = true
                    setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
                    setOnClickListener {
                        if (app.store.toggleWear(item.slot, item.itemId)) {
                            pendingWardrobeFocusId = item.itemId
                            avatarView.wornOutfit = app.store.state.worn
                            avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 1.8f, heartsCount = 2)
                            app.voicePlayer.playConfirm()
                            tvReaction.text = "换上「${item.title}」啦，好不好看呀？"
                            switchTab(2)
                        } else {
                            tvReaction.text = "完成「${item.unlockSticker.desc}」就能解锁「${item.title}」哦！"
                        }
                    }
                }
                wardrobeViews[item.itemId] = card
                gestureTargets.add(MagneticTarget(card, item.title))
                row.addView(card, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                    setMargins(dp(5f), dp(5f), dp(5f), dp(5f))
                })
            }
            contentPanel.addView(row)
        }
        pendingWardrobeFocusId?.let { id ->
            pendingWardrobeFocusId = null
            wardrobeViews[id]?.requestFocus()
        }

        contentPanel.addView(TextView(this).apply {
            text = "永久成长贴纸馆（已点亮 ${st.unlockedStickerIds().size} / 25）"
            textSize = 18f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            setPadding(dp(8f), dp(16f), dp(8f), dp(8f))
        })

        for (rowStickers in StickerId.entries.chunked(5)) {
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            for (sk in rowStickers) {
                val ok = st.hasSticker(sk)
                val pill = TextView(this).apply {
                    text = if (ok) "★ ${sk.title}" else sk.title
                    textSize = 13f
                    setTextColor(if (ok) DesignTokens.INK_COCOA else DesignTokens.MUTED_COCOA)
                    paint.isFakeBoldText = ok
                    gravity = Gravity.CENTER
                    background = DesignTokens.makePill(
                        this@CareActivity,
                        if (ok) DesignTokens.HONEY_SOFT else Color.parseColor("#B5EFE5D6"),
                        if (ok) DesignTokens.WARM_YELLOW else DesignTokens.WOOD_BORDER,
                        1.2f, 14f
                    )
                    setPadding(dp(6f), dp(9f), dp(6f), dp(9f))
                }
                row.addView(pill, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                    setMargins(dp(4f), dp(4f), dp(4f), dp(4f))
                })
            }
            contentPanel.addView(row)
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
        app.voicePlayer.stopVoiceForBargeIn()
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        cursorSession.onDestroy()
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread {
            voiceHudBar.renderState(state)
            if (state.mode == VoiceUiMode.LISTENING) {
                btnVoiceMic.text = if (state.partialText.isNotBlank()) "● 「${state.partialText}」" else "● 正在听…"
                tvReaction.text = if (state.partialText.isNotBlank()) "● 听到了：「${state.partialText}」" else "● 团团竖起耳朵在听啦…"
                avatarView.poseAction = TuantuanAvatarView.PoseAction.LISTEN_EARS
            } else {
                btnVoiceMic.text = "🎙 点我直说"
                if (avatarView.poseAction == TuantuanAvatarView.PoseAction.LISTEN_EARS) {
                    avatarView.poseAction = TuantuanAvatarView.PoseAction.IDLE
                }
            }
        }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app) {
                tvReaction.text = "喵～我在呢！想喂小鱼、洗泡泡澡，还是玩游戏呀？"
            }
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        runOnUiThread { voiceHudBar.flashHeard(text) }
        // V18.0 照护页 100% 纯语音直达（洗泡泡澡 / 挠挠痒 / 刷牙打卡无需挥手点按）
        runOnUiThread {
            when {
                text.contains("洗泡泡澡") || text.contains("洗澡") || text.contains("搓泡泡") ||
                    (text.contains("戳泡泡") && !text.contains("玩") && !text.contains("游戏") && !text.contains("运动")) -> {
                    switchTab(1)
                    bathWaveProgress = 7
                    advanceBathBubble(byWave = false)
                    return@runOnUiThread
                }
                text.contains("挠挠痒") || text.contains("挠痒") -> {
                    app.store.recordTickle()
                    tvReaction.text = "喵哈哈好痒呀，团团笑得停不下来啦！"
                    avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.4f, heartsCount = 3)
                    app.voiceOrchestrator.speak(R.raw.v_tickle_done, VoicePriority.INTERACTIVE)
                    return@runOnUiThread
                }
                text.contains("打卡") || text.contains("刷牙") || text.contains("好习惯") -> {
                    switchTab(1)
                    val habitName = RhythmEngine.HABIT_NAMES.getOrElse(app.store.state.activeHabitIndex) { "刷牙" }
                    val (ok, unlocked) = app.store.checkHabit()
                    if (ok) {
                        tvReaction.text = "太棒啦！$habitName 打卡成功，已连续 ${app.store.state.habitStreak} 天！"
                        avatarView.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.6f, heartsCount = 4)
                        app.voicePlayer.playCelebrate()
                        app.voicePlayer.playRandomPraise()
                        if (unlocked.isNotEmpty()) showStickerRibbon(unlocked.first().title)
                        val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
                            AiLessonType.PET_HABIT,
                            app.store.state.childName
                        )
                        if (guidedHandoff != null) LessonCompleteBridgeDialog.show(this, app, guidedHandoff)
                    } else {
                        tvReaction.text = "今天已经完成「$habitName」打卡啦，明天继续加油哦！"
                    }
                    return@runOnUiThread
                }
            }
            val action = VoiceIntentParser.parse(text, emptyList(), inReaderScene = false)
            if (action == null) {
                VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, null)
                return@runOnUiThread
            }
            when (action) {
                is AppAction.OpenCare -> {
                    switchTab(action.tab)
                    action.feedFood?.let { doFeed(it) }
                }
                else -> AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)
            }
        }
    }
}
