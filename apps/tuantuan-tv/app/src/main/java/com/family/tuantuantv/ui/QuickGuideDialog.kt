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
import com.family.tuantuantv.voice.VoiceIntentParser

/**
 * V21.0 全场景交互式玩法指南弹窗（随时喊「怎么玩 / 帮助 / 提示」或点顶栏「玩法」呼出）：
 * - Tab 1「当前页怎么玩」：精准展示当前页面的 4 个可点击/可直说语音气泡 + 宝宝指引 + 爷爷奶奶陪读锦囊；
 * - Tab 2「全屏语音口令速查表」：4 大场景高频口令一图速查；
 * - 支持一键点击口令气泡直接触发对应功能，或重播「3 步互动新手引导」，并全程支持语音切换/关闭！
 */
object QuickGuideDialog {

    private fun dp(ctx: Context, v: Float): Int = DesignTokens.dp(ctx, v)

    fun show(context: Context, screenKey: String? = null) {
        val act = context as? Activity
        if (act != null && (act.isFinishing || act.isDestroyed)) return
        val app = TuantuanApp.instance
        val resolvedKey = screenKey?.takeIf { it.isNotBlank() } ?: context.javaClass.simpleName
        val spec = InteractionGuideCatalog.forScreen(resolvedKey)
        val ip = ParentLockDialog.getLanIpAddress()
        val handler = Handler(Looper.getMainLooper())
        var dismissed = false

        val root = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(context, 30f), dp(context, 22f), dp(context, 30f), dp(context, 20f))
            background = DesignTokens.makeParchmentCard(context, true, DesignTokens.WOOD_BORDER, 28f)
        }

        // 顶部标题 + 双标签切换栏
        val headerRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val miniCat = TuantuanAvatarView(context).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            poseAction = TuantuanAvatarView.PoseAction.WAVE_GREET
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.92f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        headerRow.addView(miniCat, LinearLayout.LayoutParams(dp(context, 62f), dp(context, 62f)).apply {
            marginEnd = dp(context, 12f)
        })

        val titleCol = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        titleCol.addView(TextView(context).apply {
            text = "团团交互指南 · ${spec.screenTitle}"
            textSize = 22f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
        })
        titleCol.addView(TextView(context).apply {
            text = "💬 任何页面说「怎么玩」或「新手引导」随时呼出 · 手机遥控台 http://$ip:8080"
            textSize = 13f
            setTextColor(DesignTokens.MUTED_COCOA)
        })
        headerRow.addView(titleCol, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(headerRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(context, 12f) })

        val tabRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val tabCur = TextView(context).apply {
            text = "✨ 当前页怎么玩"
            textSize = 15.5f
            paint.isFakeBoldText = true
            setPadding(dp(context, 22f), dp(context, 7f), dp(context, 22f), dp(context, 7f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
        }
        val tabAll = TextView(context).apply {
            text = "🎙 全屏语音口令速查表"
            textSize = 15.5f
            paint.isFakeBoldText = true
            setPadding(dp(context, 22f), dp(context, 7f), dp(context, 22f), dp(context, 7f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
        }
        tabRow.addView(tabCur, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(context, 12f) })
        tabRow.addView(tabAll)
        root.addView(tabRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(context, 12f) })

        val bodyBox = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
        }
        root.addView(bodyBox, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(context, 14f) })

        val dialog = AlertDialog.Builder(context).setView(root).setCancelable(true).create()
        dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)

        fun dismissCleanly() {
            if (dismissed) return
            dismissed = true
            app.voiceAssistant.dialogVoiceInterceptor = null
            handler.removeCallbacksAndMessages(null)
            try {
                dialog.dismiss()
            } catch (_: Exception) {
            }
        }

        fun renderTab(tab: Int) {
            tabCur.setTextColor(if (tab == 0) Color.WHITE else DesignTokens.INK_COCOA)
            tabCur.background = DesignTokens.makePill(
                context,
                if (tab == 0) DesignTokens.BRAND_GREEN else DesignTokens.HONEY_SOFT,
                if (tab == 0) Color.TRANSPARENT else DesignTokens.WOOD_BORDER,
                1.2f
            )
            tabAll.setTextColor(if (tab == 1) Color.WHITE else DesignTokens.INK_COCOA)
            tabAll.background = DesignTokens.makePill(
                context,
                if (tab == 1) DesignTokens.SKY_BLUE else DesignTokens.HONEY_SOFT,
                if (tab == 1) Color.TRANSPARENT else DesignTokens.WOOD_BORDER,
                1.2f
            )
            bodyBox.removeAllViews()

            if (tab == 0) {
                // 可直接点击/照着念的 4 枚当前页快捷语音气泡
                val chipsLabel = TextView(context).apply {
                    text = "🗣️ 此刻可直接说（或点击立即执行）："
                    textSize = 14.5f
                    setTextColor(DesignTokens.BRAND_GREEN)
                    paint.isFakeBoldText = true
                }
                bodyBox.addView(chipsLabel, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(context, 6f) })

                val chipRow = LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.START
                }
                spec.quickVoiceChips.forEachIndexed { idx, phrase ->
                    val chip = TextView(context).apply {
                        text = "「$phrase」"
                        textSize = 16.5f
                        setTextColor(DesignTokens.INK_COCOA)
                        paint.isFakeBoldText = true
                        gravity = Gravity.CENTER
                        background = DesignTokens.makePill(context, Color.parseColor("#FFF8E3"), DesignTokens.WARM_YELLOW, 1.8f, 20f)
                        setPadding(dp(context, 14f), dp(context, 8f), dp(context, 14f), dp(context, 8f))
                        isFocusable = true
                        isClickable = true
                        setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
                        setOnClickListener {
                            app.voicePlayer.playConfirm()
                            dismissCleanly()
                            if (act != null) {
                                val parsed = VoiceIntentParser.parse(phrase, emptyList(), inReaderScene = resolvedKey == "BookReaderActivity")
                                if (parsed != null) {
                                    AppActionNavigator.dispatchCommon(act, app, parsed, finishSelfOnNavigate = act !is TreehouseActivity)
                                }
                            }
                        }
                    }
                    chipRow.addView(chip, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                        if (idx < spec.quickVoiceChips.lastIndex) marginEnd = dp(context, 8f)
                    })
                }
                bodyBox.addView(chipRow, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(context, 10f) })

                fun addInfoBox(badge: String, content: String, bg: Int, border: Int, fg: Int) {
                    bodyBox.addView(TextView(context).apply {
                        text = "$badge  $content"
                        textSize = 15f
                        setTextColor(fg)
                        setLineSpacing(3f, 1.15f)
                        background = DesignTokens.makePill(context, bg, border, 1.4f, 18f)
                        setPadding(dp(context, 16f), dp(context, 9f), dp(context, 16f), dp(context, 9f))
                    }, LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { bottomMargin = dp(context, 8f) })
                }

                addInfoBox("👶 宝宝指引", spec.toddlerCue, Color.parseColor("#F3FBF6"), DesignTokens.BRAND_GREEN, DesignTokens.INK_COCOA)
                addInfoBox("👴👵 陪读贴士", spec.elderTip, Color.parseColor("#FFFDF5"), DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA)
                addInfoBox("🎮 遥控兜底", spec.remoteKeysHint, Color.parseColor("#F1F7FC"), DesignTokens.SKY_BLUE, DesignTokens.MUTED_COCOA)
            } else {
                // 2×2 全屏语音口令速查表
                val sections = InteractionGuideCatalog.allGlobalVoiceSections()
                for (rowIdx in 0 until 2) {
                    val row = LinearLayout(context).apply {
                        orientation = LinearLayout.HORIZONTAL
                    }
                    for (colIdx in 0 until 2) {
                        val (secTitle, cmds) = sections[rowIdx * 2 + colIdx]
                        val card = LinearLayout(context).apply {
                            orientation = LinearLayout.VERTICAL
                            background = DesignTokens.makePill(context, Color.parseColor("#F8FFFDF8"), DesignTokens.WOOD_BORDER, 1.4f, 18f)
                            setPadding(dp(context, 16f), dp(context, 10f), dp(context, 16f), dp(context, 10f))
                        }
                        card.addView(TextView(context).apply {
                            text = secTitle
                            textSize = 16f
                            setTextColor(DesignTokens.BRAND_GREEN)
                            paint.isFakeBoldText = true
                        })
                        card.addView(TextView(context).apply {
                            text = cmds.joinToString("  ·  ") { "「$it」" }
                            textSize = 14.5f
                            setTextColor(DesignTokens.INK_COCOA)
                            setLineSpacing(4f, 1.2f)
                            setPadding(0, dp(context, 5f), 0, 0)
                        })
                        row.addView(card, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                            if (colIdx == 0) marginEnd = dp(context, 10f)
                        })
                    }
                    bodyBox.addView(row, LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { bottomMargin = dp(context, 10f) })
                }
            }
        }

        tabCur.setOnClickListener { app.voicePlayer.playConfirm(); renderTab(0) }
        tabAll.setOnClickListener { app.voicePlayer.playConfirm(); renderTab(1) }

        val btnRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val btnOk = TextView(context).apply {
            text = "我知道啦，开始玩 ▶"
            textSize = 18f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(context, DesignTokens.BRAND_GREEN)
            setPadding(dp(context, 30f), dp(context, 11f), dp(context, 30f), dp(context, 11f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { dismissCleanly() }
        }
        btnRow.addView(btnOk, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(context, 14f) })

        if (act != null) {
            val btnReplay = TextView(context).apply {
                text = "🎬 重播 3 步新手引导"
                textSize = 15.5f
                setTextColor(DesignTokens.SKY_BLUE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(context, Color.parseColor("#EDF6FD"), DesignTokens.SKY_BLUE, 1.4f)
                setPadding(dp(context, 20f), dp(context, 11f), dp(context, 20f), dp(context, 11f))
                isFocusable = true
                isClickable = true
                setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
                setOnClickListener {
                    dismissCleanly()
                    InteractiveOnboardingDialog.show(act, app)
                }
            }
            btnRow.addView(btnReplay)
        }
        root.addView(btnRow)

        val myInterceptor: (String) -> Boolean = { heard ->
            val t = heard.trim()
            when {
                t.contains("口令") || t.contains("全部") -> {
                    handler.post { renderTab(1) }
                    true
                }
                t.contains("当前") -> {
                    handler.post { renderTab(0) }
                    true
                }
                t.contains("新手引导") || t.contains("入门") -> {
                    handler.post {
                        dismissCleanly()
                        if (act != null) InteractiveOnboardingDialog.show(act, app)
                    }
                    true
                }
                t.contains("关闭") || t.contains("知道") || t.contains("开始玩") || t.contains("返回") || t == "好" || t.contains("好呀") -> {
                    handler.post { dismissCleanly() }
                    true
                }
                else -> false
            }
        }
        app.voiceAssistant.dialogVoiceInterceptor = myInterceptor

        dialog.setOnDismissListener {
            if (app.voiceAssistant.dialogVoiceInterceptor === myInterceptor) {
                app.voiceAssistant.dialogVoiceInterceptor = null
            }
            handler.removeCallbacksAndMessages(null)
            dismissed = true
        }

        dialog.show()
        dialog.window?.setLayout(dp(context, 780f), ViewGroup.LayoutParams.WRAP_CONTENT)
        renderTab(0)
        btnOk.requestFocus()
        app.voicePlayer.speakDynamicText(
            text = spec.toddlerCue,
            allowTts = app.config.aiTtsEnabled,
            speakerId = app.config.aiTtsSpeakerId,
            speed = app.config.aiTtsSpeed
        )
    }
}
