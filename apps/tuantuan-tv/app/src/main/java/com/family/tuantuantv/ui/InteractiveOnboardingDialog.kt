package com.family.tuantuantv.ui

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.pet.TuantuanAvatarView

/**
 * V21.0「首次 3 步沉浸式交互入门向导」（支持现场试说互动 + 全语音翻步）：
 * - Step 1：认识全语音零遥控交互（内置真实试说体验——对着电视说任意一句，团团立刻欢呼打勾并自动进下一步！）
 * - Step 2：每日 25 分钟三明治互动课表 + 护眼磨耳朵熏听台
 * - Step 3：无人自动休眠省额度护栏 + 手机浏览器伴侣遥控台
 */
object InteractiveOnboardingDialog {

    private const val PREFS_NAME = "tuantuan_onboarding_v21"
    private const val KEY_COMPLETED = "completed_v21"

    fun hasCompleted(context: Context): Boolean =
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).getBoolean(KEY_COMPLETED, false)

    fun markCompleted(context: Context) {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_COMPLETED, true).apply()
    }

    fun showIfFirstTime(activity: Activity, app: TuantuanApp, onDismissed: (() -> Unit)? = null): Boolean {
        if (hasCompleted(activity)) return false
        show(activity, app, onDismissed)
        return true
    }

    private fun dp(activity: Activity, v: Float): Int = DesignTokens.dp(activity, v)

    fun show(activity: Activity, app: TuantuanApp, onDismissed: (() -> Unit)? = null) {
        if (activity.isFinishing || activity.isDestroyed) return

        val handler = Handler(Looper.getMainLooper())
        val childName = app.store.state.childName.ifBlank { "圆圆" }
        val lanIp = ParentLockDialog.getLanIpAddress()
        var step = 0
        var closed = false

        val root = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(activity, 32f), dp(activity, 24f), dp(activity, 32f), dp(activity, 22f))
            background = DesignTokens.makeParchmentCard(activity, true, DesignTokens.BRAND_GREEN, 30f)
        }

        // 顶部步骤进度条
        val stepIndicatorRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val stepPills = (0..2).map { idx ->
            TextView(activity).apply {
                text = when (idx) {
                    0 -> "① 全语音试说"
                    1 -> "② 课表与熏听"
                    else -> "③ 省额度与手机"
                }
                textSize = 14f
                paint.isFakeBoldText = true
                setPadding(dp(activity, 14f), dp(activity, 5f), dp(activity, 14f), dp(activity, 5f))
            }
        }
        stepPills.forEachIndexed { idx, tv ->
            stepIndicatorRow.addView(tv, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { if (idx < 2) marginEnd = dp(activity, 10f) })
        }
        root.addView(stepIndicatorRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 14f) })

        // 主体左右双栏（左：活体小猫团团，右：图文卡片）
        val bodyRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val miniCat = TuantuanAvatarView(activity).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            poseAction = TuantuanAvatarView.PoseAction.WAVE_GREET
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.92f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        bodyRow.addView(miniCat, LinearLayout.LayoutParams(dp(activity, 128f), dp(activity, 128f)).apply {
            marginEnd = dp(activity, 16f)
        })

        val rightCol = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
        }
        val tvTitle = TextView(activity).apply {
            textSize = 23f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
        }
        val tvDesc = TextView(activity).apply {
            textSize = 15.5f
            setTextColor(DesignTokens.INK_COCOA)
            setLineSpacing(4f, 1.15f)
            setPadding(0, dp(activity, 6f), 0, dp(activity, 10f))
        }
        val chipsRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.START
        }
        val tvLiveFeedback = TextView(activity).apply {
            textSize = 14.5f
            setTextColor(DesignTokens.BRAND_GREEN)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.SAGE_SOFT, DesignTokens.BRAND_GREEN, 1.4f, 16f)
            setPadding(dp(activity, 14f), dp(activity, 8f), dp(activity, 14f), dp(activity, 8f))
        }
        rightCol.addView(tvTitle)
        rightCol.addView(tvDesc)
        rightCol.addView(chipsRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 10f) })
        rightCol.addView(tvLiveFeedback, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ))
        bodyRow.addView(rightCol, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(bodyRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 16f) })

        val dialog = AlertDialog.Builder(activity).setView(root).setCancelable(true).create()
        dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)

        fun finishWizard() {
            if (closed) return
            closed = true
            markCompleted(activity)
            app.voiceAssistant.dialogVoiceInterceptor = null
            handler.removeCallbacksAndMessages(null)
            try {
                dialog.dismiss()
            } catch (_: Exception) {
            }
            onDismissed?.invoke()
        }

        val btnRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val btnPrimary = TextView(activity).apply {
            text = "下一步 ▶"
            textSize = 18.5f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.BRAND_GREEN)
            setPadding(dp(activity, 30f), dp(activity, 11f), dp(activity, 30f), dp(activity, 11f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
        }
        val btnSkip = TextView(activity).apply {
            text = "跳过直接玩"
            textSize = 15.5f
            setTextColor(DesignTokens.MUTED_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.HONEY_SOFT, DesignTokens.WOOD_BORDER, 1.4f)
            setPadding(dp(activity, 20f), dp(activity, 11f), dp(activity, 20f), dp(activity, 11f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { finishWizard() }
        }
        btnRow.addView(btnPrimary, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(activity, 16f) })
        btnRow.addView(btnSkip)
        root.addView(btnRow)

        fun renderStep(idx: Int) {
            step = idx
            stepPills.forEachIndexed { i, tv ->
                val active = i == idx
                val done = i < idx
                tv.setTextColor(when {
                    active -> Color.WHITE
                    done -> DesignTokens.BRAND_GREEN
                    else -> DesignTokens.MUTED_COCOA
                })
                tv.background = DesignTokens.makePill(
                    activity,
                    when {
                        active -> DesignTokens.BRAND_GREEN
                        done -> DesignTokens.SAGE_SOFT
                        else -> DesignTokens.HONEY_SOFT
                    },
                    if (done) DesignTokens.BRAND_GREEN else DesignTokens.WOOD_BORDER,
                    1.2f
                )
            }
            chipsRow.removeAllViews()
            fun addChip(txt: String, bg: Int, fg: Int) {
                chipsRow.addView(TextView(activity).apply {
                    text = txt
                    textSize = 14.5f
                    setTextColor(fg)
                    paint.isFakeBoldText = true
                    background = DesignTokens.makePill(activity, bg, fg, 1.2f, 16f)
                    setPadding(dp(activity, 12f), dp(activity, 5f), dp(activity, 12f), dp(activity, 5f))
                }, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(activity, 8f) })
            }

            when (idx) {
                0 -> {
                    miniCat.poseAction = TuantuanAvatarView.PoseAction.LISTEN_EARS
                    tvTitle.text = "欢迎${childName}！不用遥控器，开口就能指挥团团"
                    tvDesc.text = "站在电视前直接说出想做的事，团团就会马上帮你打开！任何页面忘记怎么操作时，只要说一句「怎么玩」就能弹出当前页提示。"
                    addChip("「你好团团」", Color.parseColor("#E6F6EC"), DesignTokens.BRAND_GREEN)
                    addChip("「开始上课」", Color.parseColor("#FFF4D8"), DesignTokens.CORAL_PEACH)
                    addChip("「磨耳朵」", Color.parseColor("#F1EAFC"), Color.parseColor("#6B4E9B"))
                    tvLiveFeedback.text = "🎤 现场试试看：现在大声说一句「你好团团」或「下一步」吧！"
                    btnPrimary.text = "下一步 ▶"
                    app.voicePlayer.speakDynamicText(
                        text = "哈喽${childName}！我是小猫团团，以后不用找遥控器，直接对着电视说话就行啦！现在试试喊一声你好团团，或者说下一步吧！",
                        allowTts = app.config.aiTtsEnabled,
                        speakerId = app.config.aiTtsSpeakerId,
                        speed = app.config.aiTtsSpeed,
                        onDone = {
                            handler.post {
                                if (!closed && step == 0) {
                                    app.voiceAssistant.openPromptReplyWindow(10_000L, "试着说「你好团团」或「下一步」")
                                }
                            }
                        }
                    )
                }
                1 -> {
                    miniCat.poseAction = TuantuanAvatarView.PoseAction.CHEER_JUMP
                    tvTitle.text = "每天 25 分钟三明治课表 + 护眼磨耳朵熏听台"
                    tvDesc.text = "说「开始上课」团团自动带${childName}连上 4 节课（绘本主课 → 闪卡 → 体感 → 儿歌），每看完绘本还会温柔提问摘智慧果；吃饭和睡前说「磨耳朵」即可熄屏纯听不伤眼！"
                    addChip("📖 3岁精选库", Color.parseColor("#E6F6EC"), DesignTokens.BRAND_GREEN)
                    addChip("🍓 课后15秒互动", Color.parseColor("#FFF4D8"), DesignTokens.CORAL_PEACH)
                    addChip("🎧 熄屏纯听", Color.parseColor("#F1EAFC"), Color.parseColor("#6B4E9B"))
                    tvLiveFeedback.text = "👴👵 爷爷奶奶陪读零门槛：每张课卡与绘本下方都有大字陪读小锦囊！"
                    btnPrimary.text = "下一步 ▶"
                    app.voicePlayer.speakDynamicText(
                        text = "每天说开始上课，团团带你轻松学25分钟！吃饭睡前说磨耳朵，还能熄屏听儿歌和声律启蒙，超护眼！",
                        allowTts = app.config.aiTtsEnabled,
                        speakerId = app.config.aiTtsSpeakerId,
                        speed = app.config.aiTtsSpeed
                    )
                }
                else -> {
                    miniCat.poseAction = TuantuanAvatarView.PoseAction.WAVE_GREET
                    tvTitle.text = "人来即醒省额度 · 手机还能当专属遥控台"
                    tvDesc.text = "电视前没人超过 18 秒时，云端语音自动休眠不耗一分额度；${childName}走近或喊「你好团团」立刻唤醒。爸爸妈妈用手机打开下方网址，随时选书、看成长周报、遥控切课！"
                    addChip("👁️ 无人自动休眠", Color.parseColor("#E6F6EC"), DesignTokens.BRAND_GREEN)
                    addChip("📱 http://$lanIp:8080", Color.parseColor("#E9F4FC"), DesignTokens.SKY_BLUE)
                    tvLiveFeedback.text = "✨ 准备好了吗？说「开始玩」或按确认键，马上回到团团树屋！"
                    btnPrimary.text = "🚀 开始和团团一起玩！"
                    app.voicePlayer.speakDynamicText(
                        text = "一切都准备好啦！说开始玩，我们马上出发吧！",
                        allowTts = app.config.aiTtsEnabled,
                        speakerId = app.config.aiTtsSpeakerId,
                        speed = app.config.aiTtsSpeed,
                        onDone = {
                            handler.post {
                                if (!closed && step == 2) {
                                    app.voiceAssistant.openPromptReplyWindow(9_000L, "说「开始玩」或「好呀」进入树屋")
                                }
                            }
                        }
                    )
                }
            }
        }

        btnPrimary.setOnClickListener {
            app.voicePlayer.playConfirm()
            if (step < 2) renderStep(step + 1) else finishWizard()
        }

        // 全语音互动拦截器：第 1 步说任何话即触发“试说成功”欢呼；全程支持说「下一步 / 好呀 / 跳过 / 开始玩」
        val myInterceptor: (String) -> Boolean = { heard ->
            val t = heard.trim()
            if (t.isEmpty()) {
                false
            } else if (t.contains("跳过") || t.contains("关闭") || t.contains("退出") || t.contains("开始玩")) {
                handler.post { finishWizard() }
                true
            } else if (step == 0) {
                handler.post {
                    if (closed || step != 0) return@post
                    miniCat.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.0f, heartsCount = 6)
                    app.voicePlayer.playCelebrate()
                    tvLiveFeedback.text = "🌟 试说成功！团团清清楚楚听见啦：「${t.take(12)}」→ 自动进入第 2 步！"
                    handler.postDelayed({ if (!closed && step == 0) renderStep(1) }, 1400L)
                }
                true
            } else if (t.contains("下一") || t == "好" || t.contains("好呀") || t.contains("可以") || t.contains("继续")) {
                handler.post {
                    if (step < 2) renderStep(step + 1) else finishWizard()
                }
                true
            } else {
                false
            }
        }
        app.voiceAssistant.dialogVoiceInterceptor = myInterceptor

        dialog.setOnDismissListener {
            if (app.voiceAssistant.dialogVoiceInterceptor === myInterceptor) {
                app.voiceAssistant.dialogVoiceInterceptor = null
            }
            handler.removeCallbacksAndMessages(null)
            if (!closed) {
                closed = true
                markCompleted(activity)
                onDismissed?.invoke()
            }
        }

        dialog.show()
        dialog.window?.setLayout(dp(activity, 780f), ViewGroup.LayoutParams.WRAP_CONTENT)
        btnPrimary.requestFocus()
        renderStep(0)
    }
}
