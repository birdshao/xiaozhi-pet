package com.family.tuantuantv.ui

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
import com.family.tuantuantv.ai.AiCurriculumEngine
import com.family.tuantuantv.ai.AiLearningProfiler
import com.family.tuantuantv.ai.AiLessonItem
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.ai.AiPetBrain
import com.family.tuantuantv.ai.DailyAiPlan
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V17.0 「AI 学习计划 · 7 天周路线图 & 一键团团领学」：
 * - 每日主题日 + 时段动静自适应 + 五维弱项自动补齐 + 轻松/标准/充实三档一键切换；
 * - 顶部超大「▶ 一键跟着团团学」自动串联今日剩余微课，课间弹出庆祝卡片与下一课陪读锦囊；
 * - 7 天周一~周日学习打卡路线条 + 分级绘本升级喜报横幅 + 每课「👴👵 陪读小锦囊」；
 * - 100% 兼容语音序号直选（第一个/第二个/第三个/开始上课/下一课）、挥手猫爪与遥控器！
 */
class AiCurriculumActivity : AppCompatActivity(),
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var btnBack: TextView
    private lateinit var btnPaceCycle: TextView
    private lateinit var btnVoice: TextView
    private lateinit var btnStartGuided: TextView
    private lateinit var tvFocusBadge: TextView
    private lateinit var tvHeadline: TextView
    private lateinit var tvLevelUpBanner: TextView
    private lateinit var radarStrip: LinearLayout
    private lateinit var weeklyStrip: LinearLayout
    private lateinit var lessonsRow: LinearLayout
    private lateinit var miniAvatar: TuantuanAvatarView
    private lateinit var mirrorUi: MagicMirrorUi
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var cursorSession: Hand2DCursorSession

    private val gestureTargets = mutableListOf<MagneticTarget>()
    private val numberedCards = mutableListOf<View>()
    private var currentPlan: DailyAiPlan? = null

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
            magnetPadDp = 34f,
            idleAimHint = "握拳开始上课 · 或直说「开始上课」「第一个」"
        )
        refreshCurriculum()
        app.voiceOrchestrator.speak(
            R.raw.v_ai_curriculum_intro,
            VoicePriority.AMBIENT_HINT,
            cooldownKey = "ai_curr_intro",
            oncePerSession = true
        )
    }

    private fun buildUi() {
        val root = FrameLayout(this)

        val bgImg = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            ArtAssets.loadBitmap(this@AiCurriculumActivity, "art/bg_treehouse_day.jpg", 1920)?.let { setImageBitmap(it) }
        }
        root.addView(bgImg, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(View(this).apply { setBackgroundColor(Color.parseColor("#D8FAF3E6")) }, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(26f), dp(40f), dp(26f), dp(14f))
            clipChildren = false
        }

        // 1. 顶栏：返回 + 今日主题与时段标题 + 节奏档位切换 + 语音点课 + 魔法镜
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        btnBack = makePill("◀ 回树屋", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() }
        topBar.addView(btnBack)

        tvFocusBadge = TextView(this).apply {
            textSize = 18.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            setPadding(dp(14f), 0, dp(10f), 0)
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.END
        }
        topBar.addView(tvFocusBadge, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))

        btnPaceCycle = makePill("⏱ 标准 15分", DesignTokens.HONEY_SOFT, DesignTokens.INK_COCOA) {
            cycleDailyPace()
        }
        topBar.addView(btnPaceCycle, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(8f) })

        btnVoice = makePill("🎙 语音点课", DesignTokens.SKY_BLUE, Color.WHITE) {
            app.voicePlayer.playWake()
            app.voiceAssistant.triggerListenWindow("AI课表点课")
            tvHeadline.text = "喵～团团听见啦，说「开始上课」「第一个」「看闪卡」或「学数学」就能出发哦！"
        }
        topBar.addView(btnVoice, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(8f) })

        mirrorUi = Hand2DCursorSession.createMagicMirror(this, app.config.mirrorCamera)
        topBar.addView(mirrorUi.container, LinearLayout.LayoutParams(dp(86f), dp(54f)))
        shell.addView(topBar)

        // 2. 团团领学官导语 + 一键跟着团团学主按钮 + 五维雷达与弱项补齐
        val headerCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = DesignTokens.makeParchmentCard(this@AiCurriculumActivity, true, DesignTokens.WOOD_BORDER, 22f)
            setPadding(dp(14f), dp(9f), dp(16f), dp(9f))
            elevation = 6f
        }
        miniAvatar = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            poseAction = TuantuanAvatarView.PoseAction.WAVE_GREET
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.90f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        headerCard.addView(miniAvatar, LinearLayout.LayoutParams(dp(64f), dp(64f)))

        val headerMid = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(10f), 0, dp(10f), 0)
        }
        tvHeadline = TextView(this).apply {
            textSize = 15f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
        }
        headerMid.addView(tvHeadline)

        radarStrip = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(4f), 0, 0)
        }
        headerMid.addView(radarStrip)
        headerCard.addView(headerMid, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))

        btnStartGuided = makePill("▶ 一键跟着团团学", DesignTokens.BRAND_GREEN, Color.WHITE) {
            GuidedLearningCoordinator.startGuidedPlanFrom(this, app, startIndex = -1, finishSelf = false)
        }.apply {
            textSize = 16.5f
            setPadding(dp(18f), dp(10f), dp(18f), dp(10f))
        }
        headerCard.addView(btnStartGuided)

        shell.addView(headerCard, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(6f); bottomMargin = dp(6f) })

        // 3. 分级升级喜报横幅（有升级可进阶时才显示）
        tvLevelUpBanner = TextView(this).apply {
            textSize = 14f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@AiCurriculumActivity, Color.parseColor("#FFF4CC"), DesignTokens.WARM_YELLOW, 1.5f, 16f)
            setPadding(dp(14f), dp(5f), dp(14f), dp(5f))
            visibility = View.GONE
        }
        shell.addView(tvLevelUpBanner, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(7f) })

        // 4. 本周 7 天学习路线打卡条（周一 ~ 周日）
        weeklyStrip = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        shell.addView(weeklyStrip, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(10f) })

        // 5. 今日课程大卡区（自动适配 2/3/4 课）
        lessonsRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            clipChildren = false
            clipToPadding = false
        }
        shell.addView(lessonsRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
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
    }

    private fun cycleDailyPace() {
        val nextPace = when (app.config.dailyPlanPace) {
            "light" -> "standard"
            "standard" -> "deep"
            else -> "light"
        }
        val newCfg = app.config.copy(
            dailyPlanPace = nextPace,
            pinnedBookIds = app.config.pinnedBookIds.toMutableList(),
            hiddenCategories = app.config.hiddenCategories.toMutableList()
        )
        app.updateConfig(newCfg)
        refreshCurriculum()
        app.voicePlayer.speakDynamicText(
            text = "已切换为${AiCurriculumEngine.paceDisplayName(nextPace)}，团团立刻重新排好课啦！",
            allowTts = app.config.aiTtsEnabled,
            speakerId = app.config.aiTtsSpeakerId,
            speed = app.config.aiTtsSpeed
        )
    }

    private fun refreshCurriculum() {
        val visibleBooks = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val plan = AiCurriculumEngine.buildDailyPlan(
            state = app.store.state,
            config = app.config,
            visibleBooks = visibleBooks,
            lastReadThemeHint = app.lastReadThemeHint
        )
        currentPlan = plan
        val radar = AiLearningProfiler.computeSkillRadar(app.store.state)

        val streakTxt = if (plan.streakDays > 0) " · 🔥${plan.streakDays}天" else ""
        tvFocusBadge.text = "${plan.themeIcon} ${plan.themeTitle} · ${plan.timePhaseLabel}（${plan.completedCount}/${plan.lessons.size}）$streakTxt · 亲密${app.store.state.petAffection}"
        btnPaceCycle.text = when (plan.paceMode) {
            "light" -> "⏱ 轻松 15分"
            "deep" -> "⏱ 畅学 35分"
            else -> "⏱ 标准 25分"
        }
        tvHeadline.text = plan.headline

        if (app.hubClient.isConfigured(app.config)) {
            kotlin.concurrent.thread(name = "AdaptivePlanFetch", isDaemon = true) {
                val aiPlan = app.hubClient.fetchAdaptiveDailyPlan(app.config) ?: return@thread
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    if (aiPlan.headline.isNotBlank()) {
                        tvHeadline.text = "✨ ${aiPlan.headline}（${aiPlan.totalMinutes}分钟）"
                    }
                    if (aiPlan.parentTip.isNotBlank()) {
                        tvLevelUpBanner.text = "💡 ${aiPlan.parentTip} | 🌙 ${aiPlan.boardHandoffHint}"
                        tvLevelUpBanner.visibility = View.VISIBLE
                    }
                }
            }
        }

        val remaining = (plan.lessons.size - plan.completedCount).coerceAtLeast(0)
        btnStartGuided.text = if (remaining > 0) {
            "▶ 一键跟着团团学（剩 $remaining 课）"
        } else {
            "↻ 再跟团团重温一遍"
        }

        if (!plan.levelUpTip.isNullOrBlank()) {
            tvLevelUpBanner.text = plan.levelUpTip
            tvLevelUpBanner.visibility = View.VISIBLE
        } else {
            tvLevelUpBanner.visibility = View.GONE
        }

        radarStrip.removeAllViews()
        val chips = listOf(
            "语${radar.language}" to "#E8F5EC",
            "动${radar.motor}" to "#FFF1DC",
            "专${radar.focus}" to "#EAF3FB",
            "情${radar.empathy}" to "#FCECE9",
            "探${radar.curiosity}" to "#F3ECFA",
            "🎯 ${plan.weakDimensionHint}" to "#FFF7DF"
        )
        for ((txt, hex) in chips) {
            radarStrip.addView(TextView(this).apply {
                text = txt
                textSize = 11f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(this@AiCurriculumActivity, Color.parseColor(hex), DesignTokens.WOOD_BORDER, 1f)
                setPadding(dp(7f), dp(2f), dp(7f), dp(2f))
                isSingleLine = true
                ellipsize = android.text.TextUtils.TruncateAt.END
            }, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(5f) })
        }

        // 本周 7 天路线图徽章
        weeklyStrip.removeAllViews()
        for (day in plan.weeklyPlan) {
            val bg = when {
                day.status == "done" -> Color.parseColor("#E3F5E9")
                day.isToday -> Color.parseColor("#FFF4D2")
                day.status == "partial" -> Color.parseColor("#EAF3FB")
                else -> Color.parseColor("#CCF8F3E8")
            }
            val border = when {
                day.isToday -> DesignTokens.WARM_YELLOW
                day.status == "done" -> DesignTokens.BRAND_GREEN
                else -> DesignTokens.WOOD_BORDER
            }
            val badge = when (day.status) {
                "done" -> "✓ 已打卡"
                "today" -> "今天 ${day.completedSteps}/${day.targetSteps}"
                "partial" -> "${day.completedSteps}/${day.targetSteps}"
                "rest" -> "休息日"
                else -> "待探索"
            }
            val dayBox = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER
                background = DesignTokens.makePill(this@AiCurriculumActivity, bg, border, if (day.isToday) 2f else 1f, 14f)
                setPadding(dp(6f), dp(4f), dp(6f), dp(4f))
            }
            dayBox.addView(TextView(this).apply {
                text = "${day.dayLabel} ${day.themeIcon}"
                textSize = 12f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                maxLines = 1
            })
            dayBox.addView(TextView(this).apply {
                text = "${day.themeTitle.take(4)} · $badge"
                textSize = 10.5f
                setTextColor(if (day.status == "done") DesignTokens.BRAND_GREEN else DesignTokens.MUTED_COCOA)
                paint.isFakeBoldText = day.isToday || day.status == "done"
                gravity = Gravity.CENTER
                maxLines = 1
            })
            weeklyStrip.addView(dayBox, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                setMargins(dp(3f), 0, dp(3f), 0)
            })
        }

        lessonsRow.removeAllViews()
        gestureTargets.clear()
        numberedCards.clear()
        cursorSession.clearHoverState()
        gestureTargets.add(MagneticTarget(btnBack, "回树屋"))
        gestureTargets.add(MagneticTarget(btnPaceCycle, "切换时长档"))
        gestureTargets.add(MagneticTarget(btnVoice, "语音点课"))
        gestureTargets.add(MagneticTarget(btnStartGuided, "一键跟着团团学"))

        val accentColors = listOf(
            DesignTokens.BRAND_GREEN,
            DesignTokens.SKY_BLUE,
            DesignTokens.WARM_YELLOW,
            DesignTokens.CORAL_PEACH,
            Color.parseColor("#8A63C7")
        )
        val circleNums = listOf("①", "②", "③", "④", "⑤")
        val ultraCompact = plan.lessons.size >= 5

        plan.lessons.forEachIndexed { idx, lesson ->
            val accent = accentColors[idx % accentColors.size]
            val iconAsset = when (lesson.type) {
                AiLessonType.BOOK_READ -> "art/icon_books.png"
                AiLessonType.FLASHCARD_DRILL -> "art/icon_journey.png"
                AiLessonType.PET_HABIT -> "art/icon_care.png"
                AiLessonType.MOTION_SPORT -> "art/icon_sport.png"
                AiLessonType.LOGIC_MATH -> "cards/corn.png"
                AiLessonType.MAGIC_DRAW -> "cards/butterfly.png"
            }
            val isNextHighlight = (idx == plan.nextLessonIndex)
            val card = buildLessonCard(
                lesson = lesson,
                index = idx,
                circleNum = circleNums.getOrElse(idx) { "${idx + 1}" },
                accent = accent,
                iconAsset = iconAsset,
                isNextUp = isNextHighlight
            )
            lessonsRow.addView(card, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
                val hMargin = dp(if (ultraCompact) 4f else 7f)
                setMargins(hMargin, dp(2f), hMargin, dp(2f))
            })
            numberedCards.add(card)
            gestureTargets.add(MagneticTarget(card, "${circleNums.getOrElse(idx) { "" }} ${lesson.stepLabel}"))
        }
        btnStartGuided.requestFocus()
    }

    private fun buildLessonCard(
        lesson: AiLessonItem,
        index: Int,
        circleNum: String,
        accent: Int,
        iconAsset: String,
        isNextUp: Boolean
    ): LinearLayout {
        val lessonCount = currentPlan?.lessons?.size ?: 3
        val compact = lessonCount >= 4
        val ultraCompact = lessonCount >= 5
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            background = DesignTokens.makeParchmentCard(
                this@AiCurriculumActivity,
                true,
                when {
                    lesson.completedToday -> DesignTokens.BRAND_GREEN
                    isNextUp -> DesignTokens.WARM_YELLOW
                    else -> DesignTokens.WOOD_BORDER
                },
                if (ultraCompact) 20f else 24f
            )
            val hPad = dp(if (ultraCompact) 7f else if (compact) 10f else 14f)
            setPadding(hPad, dp(if (ultraCompact) 8f else 10f), hPad, dp(if (ultraCompact) 8f else 10f))
            elevation = if (isNextUp) 10f else 6f
            isFocusable = true
            isClickable = true

            // 顶部序号 + 步骤 + 时长/完成徽章（单行紧凑防溢高）
            val headRow = LinearLayout(this@AiCurriculumActivity).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            headRow.addView(TextView(this@AiCurriculumActivity).apply {
                text = "$circleNum ${lesson.stepLabel.substringBefore(" ·")}"
                textSize = if (ultraCompact) 10.5f else if (compact) 11.5f else 12.5f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(this@AiCurriculumActivity, accent)
                setPadding(dp(if (ultraCompact) 6f else 9f), dp(2f), dp(if (ultraCompact) 6f else 9f), dp(2f))
            })
            headRow.addView(View(this@AiCurriculumActivity), LinearLayout.LayoutParams(0, 1, 1f))
            headRow.addView(TextView(this@AiCurriculumActivity).apply {
                text = when {
                    lesson.completedToday -> "✓"
                    isNextUp -> "▶ ${lesson.durationMinutes}分"
                    else -> "${lesson.durationMinutes}分"
                }
                textSize = if (ultraCompact) 10f else if (compact) 11f else 11.5f
                setTextColor(if (lesson.completedToday) DesignTokens.BRAND_GREEN else DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(
                    this@AiCurriculumActivity,
                    if (lesson.completedToday) DesignTokens.SAGE_SOFT else DesignTokens.HONEY_SOFT,
                    if (lesson.completedToday) DesignTokens.BRAND_GREEN else DesignTokens.WARM_YELLOW,
                    1f
                )
                setPadding(dp(if (ultraCompact) 5f else 7f), dp(2f), dp(if (ultraCompact) 5f else 7f), dp(2f))
            })
            addView(headRow, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ))

            val icon = ImageView(this@AiCurriculumActivity).apply {
                scaleType = ImageView.ScaleType.FIT_CENTER
                ArtAssets.loadBitmap(this@AiCurriculumActivity, iconAsset, 160)?.let { setImageBitmap(it) }
            }
            val iconSize = dp(if (ultraCompact) 34f else if (compact) 40f else 48f)
            addView(icon, LinearLayout.LayoutParams(iconSize, iconSize).apply {
                topMargin = dp(if (ultraCompact) 3f else 4f)
                bottomMargin = dp(2f)
            })

            addView(TextView(this@AiCurriculumActivity).apply {
                text = lesson.title
                textSize = if (ultraCompact) 13.5f else if (compact) 15f else 17f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                maxLines = 2
                ellipsize = android.text.TextUtils.TruncateAt.END
            })

            // AI 推荐理由 + 标签胶囊
            val tagPrefix = if (lesson.badgeTag.isNotBlank()) "【${lesson.badgeTag}】" else "✨ "
            addView(TextView(this@AiCurriculumActivity).apply {
                text = "$tagPrefix${lesson.aiReason}"
                textSize = if (ultraCompact) 10f else if (compact) 11f else 12f
                setTextColor(DesignTokens.INK_COCOA)
                gravity = Gravity.CENTER
                background = DesignTokens.makePill(this@AiCurriculumActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1f, 12f)
                setPadding(dp(if (ultraCompact) 5f else 8f), dp(3f), dp(if (ultraCompact) 5f else 8f), dp(3f))
                maxLines = 3
                ellipsize = android.text.TextUtils.TruncateAt.END
            }, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(3f) })

            // V17.0 爷爷奶奶陪读小锦囊
            if (lesson.parentTip.isNotBlank()) {
                addView(TextView(this@AiCurriculumActivity).apply {
                    text = "👴👵 ${lesson.parentTip}"
                    textSize = if (ultraCompact) 9.5f else if (compact) 10.5f else 11.5f
                    setTextColor(DesignTokens.BRAND_GREEN)
                    paint.isFakeBoldText = true
                    gravity = Gravity.CENTER
                    background = DesignTokens.makePill(this@AiCurriculumActivity, DesignTokens.SAGE_SOFT, DesignTokens.BRAND_GREEN, 1f, 12f)
                    setPadding(dp(if (ultraCompact) 5f else 8f), dp(3f), dp(if (ultraCompact) 5f else 8f), dp(3f))
                    maxLines = 3
                    ellipsize = android.text.TextUtils.TruncateAt.END
                }, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { topMargin = dp(3f) })
            }

            addView(View(this@AiCurriculumActivity), LinearLayout.LayoutParams(1, 0, 1f))

            addView(TextView(this@AiCurriculumActivity).apply {
                text = if (lesson.completedToday) "再玩一次 ↻" else "开始本课 ▶"
                textSize = if (ultraCompact) 12.5f else if (compact) 14f else 15.5f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(this@AiCurriculumActivity, accent)
                setPadding(dp(if (ultraCompact) 12f else 18f), dp(5f), dp(if (ultraCompact) 12f else 18f), dp(5f))
            }, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(5f) })

            setOnFocusChangeListener { v, focused ->
                DesignTokens.animateSquishyFocus(v, focused)
                v.background = DesignTokens.makeParchmentCard(
                    this@AiCurriculumActivity, true,
                    if (focused) DesignTokens.WARM_YELLOW else if (lesson.completedToday) DesignTokens.BRAND_GREEN else DesignTokens.WOOD_BORDER,
                    24f
                )
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                GuidedLearningCoordinator.startGuidedPlanFrom(this@AiCurriculumActivity, app, startIndex = index, finishSelf = false)
            }
        }
    }

    private fun makePill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        textSize = 14.5f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(this@AiCurriculumActivity, bg)
        setPadding(dp(14f), dp(7f), dp(14f), dp(7f))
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
        refreshCurriculum()
        cursorSession.onResume()
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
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
        runOnUiThread { voiceHudBar.renderState(state) }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app)
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        val action = VoiceIntentParser.parse(text, emptyList(), false)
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
