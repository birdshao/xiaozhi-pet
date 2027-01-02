package com.family.tuantuantv.ui

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.widget.LinearLayout
import android.widget.TextView
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.learning.GuidedHandoff
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.pet.TuantuanAvatarView

/**
 * V17.0 课间庆祝与领学无缝衔接卡片：
 * - 当宝宝在领学模式中完成 1 节课后弹出，播放团团动态表扬语音 + 展示下一课预告与「👴👵 陪读小锦囊」；
 * - 自带 7 秒温柔倒计时自动进入下一课，也支持立即点击/遥控器确认或先休息回课表，零操作门槛！
 */
object LessonCompleteBridgeDialog {

    private fun dp(activity: Activity, v: Float): Int = DesignTokens.dp(activity, v)

    fun show(
        activity: Activity,
        app: TuantuanApp,
        handoff: GuidedHandoff,
        onStayOrDismiss: (() -> Unit)? = null
    ) {
        if (activity.isFinishing || activity.isDestroyed) return

        val handler = Handler(Looper.getMainLooper())
        var countdownSec = 7
        var dismissed = false

        val root = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(activity, 32f), dp(activity, 24f), dp(activity, 32f), dp(activity, 24f))
            background = DesignTokens.makeParchmentCard(activity, true, DesignTokens.WARM_YELLOW, 30f)
        }

        // 顶部星光徽章 + 迷你欢呼团团
        val topRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val miniCat = TuantuanAvatarView(activity).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            poseAction = TuantuanAvatarView.PoseAction.CHEER_JUMP
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.92f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        topRow.addView(miniCat, LinearLayout.LayoutParams(dp(activity, 88f), dp(activity, 88f)))

        val titleCol = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(activity, 14f), 0, 0, 0)
        }
        titleCol.addView(TextView(activity).apply {
            text = if (handoff.allFinished) {
                "🏆 今日 ${handoff.totalCount}/${handoff.totalCount} 成长课大通关！"
            } else {
                "🌟 ${handoff.completedLesson.stepLabel.substringBefore(" ·")}完成啦！（${handoff.completedCount}/${handoff.totalCount}）"
            }
            textSize = 24f
            setTextColor(DesignTokens.BRAND_GREEN)
            paint.isFakeBoldText = true
        })
        titleCol.addView(TextView(activity).apply {
            text = handoff.celebrationSpeech
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            setPadding(0, dp(activity, 6f), 0, 0)
            maxLines = 3
        })
        topRow.addView(titleCol, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(topRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 14f) })

        // 下一课预告卡片
        if (handoff.nextLesson != null) {
            val nextBox = LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = DesignTokens.makePill(activity, Color.parseColor("#F5FFFDF8"), DesignTokens.SKY_BLUE, 1.8f, 20f)
                setPadding(dp(activity, 20f), dp(activity, 12f), dp(activity, 20f), dp(activity, 12f))
            }
            nextBox.addView(TextView(activity).apply {
                text = "▶ 下一课预告 · ${handoff.nextLesson.stepLabel}（约 ${handoff.nextLesson.durationMinutes} 分钟）"
                textSize = 15f
                setTextColor(DesignTokens.SKY_BLUE)
                paint.isFakeBoldText = true
            })
            nextBox.addView(TextView(activity).apply {
                text = handoff.nextLesson.title
                textSize = 21f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                setPadding(0, dp(activity, 4f), 0, dp(activity, 4f))
            })
            nextBox.addView(TextView(activity).apply {
                text = "👴👵 ${handoff.nextParentTip}"
                textSize = 14.5f
                setTextColor(DesignTokens.BRAND_GREEN)
                paint.isFakeBoldText = true
                maxLines = 3
            })
            root.addView(nextBox, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(activity, 16f) })
        } else {
            val doneBox = TextView(activity).apply {
                text = "👴👵 ${handoff.nextParentTip}"
                textSize = 15.5f
                setTextColor(DesignTokens.BRAND_GREEN)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(activity, DesignTokens.SAGE_SOFT, DesignTokens.BRAND_GREEN, 1.5f, 18f)
                setPadding(dp(activity, 18f), dp(activity, 12f), dp(activity, 18f), dp(activity, 12f))
            }
            root.addView(doneBox, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(activity, 16f) })
        }

        val btnRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }

        val dialog = AlertDialog.Builder(activity).setView(root).setCancelable(true).create()
        dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)
        var userClickedAction = false

        fun goNextNow() {
            if (dismissed) return
            dismissed = true
            userClickedAction = true
            app.voiceAssistant.dialogVoiceInterceptor = null
            handler.removeCallbacksAndMessages(null)
            try {
                dialog.dismiss()
            } catch (_: Exception) {
            }
            GuidedLearningCoordinator.advanceAndLaunchNext(activity, app)
        }

        fun returnToPlanNow() {
            if (dismissed) return
            dismissed = true
            userClickedAction = true
            app.voiceAssistant.dialogVoiceInterceptor = null
            handler.removeCallbacksAndMessages(null)
            app.guidedCoordinator.stopSession()
            app.inDailyJourney = false
            try {
                dialog.dismiss()
            } catch (_: Exception) {
            }
            activity.startActivity(Intent(activity, AiCurriculumActivity::class.java))
            activity.finish()
        }

        val primaryLabelBase = if (handoff.allFinished) "🏆 领取今日成长勋章" else "▶ 马上进下一课"
        val btnNext = TextView(activity).apply {
            text = "$primaryLabelBase (${countdownSec}s)"
            textSize = 19f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.BRAND_GREEN)
            setPadding(dp(activity, 28f), dp(activity, 12f), dp(activity, 28f), dp(activity, 12f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                goNextNow()
            }
        }
        val btnRest = TextView(activity).apply {
            text = "先回今日课表"
            textSize = 16.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.HONEY_SOFT, DesignTokens.WOOD_BORDER, 1.5f)
            setPadding(dp(activity, 22f), dp(activity, 12f), dp(activity, 22f), dp(activity, 12f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { returnToPlanNow() }
        }

        btnRow.addView(btnNext, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(activity, 16f) })
        btnRow.addView(btnRest)
        root.addView(btnRow)

        root.addView(TextView(activity).apply {
            text = "💬 直接说「好呀 / 继续 / 下一课」马上出发 · 说「休息 / 回课表」先暂停"
            textSize = 13.5f
            setTextColor(DesignTokens.MUTED_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            setPadding(0, dp(activity, 10f), 0, 0)
        })

        // V18.0 全语音应答弹窗拦截器：说「好呀/继续/下一课」秒出发，说「休息/回课表」秒退
        val myInterceptor: (String) -> Boolean = { heard ->
            val t = heard.trim()
            val wantNext = t == "好" || t == "要" || t.contains("好呀") || t.contains("好啊") || t.contains("好啦") ||
                t.contains("可以") || t.contains("继续") || t.contains("下一课") || t.contains("出发") || t.contains("开始")
            val wantRest = t.contains("休息") || t.contains("回课表") || t.contains("返回") || t.contains("不要") || t.contains("回首页")
            when {
                wantNext -> {
                    handler.post { goNextNow() }
                    true
                }
                wantRest -> {
                    handler.post { returnToPlanNow() }
                    true
                }
                else -> false
            }
        }
        app.voiceAssistant.dialogVoiceInterceptor = myInterceptor

        val tickRunnable = object : Runnable {
            override fun run() {
                if (dismissed || activity.isFinishing || activity.isDestroyed) return
                countdownSec--
                if (countdownSec <= 0) {
                    goNextNow()
                } else {
                    btnNext.text = "$primaryLabelBase (${countdownSec}s)"
                    handler.postDelayed(this, 1000L)
                }
            }
        }

        dialog.setOnDismissListener {
            if (app.voiceAssistant.dialogVoiceInterceptor === myInterceptor) {
                app.voiceAssistant.dialogVoiceInterceptor = null
            }
            handler.removeCallbacksAndMessages(null)
            if (!dismissed) {
                dismissed = true
                // V34.0 按返回键取消领学桥接弹窗时同步关闭领学会话，避免状态残留
                if (!userClickedAction) {
                    app.guidedCoordinator.stopSession()
                    app.inDailyJourney = false
                }
                onStayOrDismiss?.invoke()
            }
        }

        dialog.show()
        dialog.window?.setLayout(dp(activity, 740f), android.view.ViewGroup.LayoutParams.WRAP_CONTENT)
        btnNext.requestFocus()
        miniCat.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.8f, heartsCount = 6)
        app.voicePlayer.playCelebrate()
        var countdownStarted = false
        val startCountdownOnce: () -> Unit = {
            if (!countdownStarted && !dismissed && !activity.isFinishing) {
                countdownStarted = true
                handler.postDelayed(tickRunnable, 1000L)
                app.voiceAssistant.openPromptReplyWindow(8_000L, "去下一课好不好")
            }
        }
        // V34.0 表扬语播完后再启动 7s 倒计时（附 12s 安全保底防 TTS 无回调卡死）
        handler.postDelayed({ startCountdownOnce() }, 12_000L)
        app.voicePlayer.speakDynamicText(
            text = handoff.celebrationSpeech,
            allowTts = app.config.aiTtsEnabled,
            speakerId = app.config.aiTtsSpeakerId,
            speed = app.config.aiTtsSpeed,
            onDone = {
                handler.post { startCountdownOnce() }
            }
        )
    }
}
