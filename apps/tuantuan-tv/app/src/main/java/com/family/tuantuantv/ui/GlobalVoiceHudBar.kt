package com.family.tuantuantv.ui

import android.content.Context
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.appcompat.widget.AppCompatTextView
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.voice.DoubaoCloudAsrClient
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState

/**
 * V21.0 全应用统一「语境语音状态 + 实时轻引导」悬浮胶囊（Z=22dp，位于内容之上、猫爪之下）：
 * - 待机时收起为 16dp 极简胶囊，零遮挡轮播展示「当前页顺口语音提示」与「在线豆包 / 无人休眠省额度」状态；
 * - 听到语音或连续对话时平滑展开实时字幕 + 推荐回答示例；
 * - 未听懂某句话时调用 flashSuggestHelp()，温柔提示当前页最顺口的 2 个指令与「怎么玩」，告别沉默黑盒！
 */
class GlobalVoiceHudBar(
    context: Context,
    private val screenKey: String = context.javaClass.simpleName
) : AppCompatTextView(context) {

    private val handler = Handler(Looper.getMainLooper())
    private val spec: ScreenGuideSpec = InteractionGuideCatalog.forScreen(screenKey)
    private var lastWakeFree = true
    private var lastMode: VoiceUiMode = VoiceUiMode.STANDBY
    private var hintTick = 0

    private val collapseRunnable = Runnable { showCompactStandby() }
    private val rotateHintRunnable = object : Runnable {
        override fun run() {
            if (lastMode == VoiceUiMode.STANDBY) {
                hintTick++
                showCompactStandby()
            }
            handler.postDelayed(this, 10_000L)
        }
    }

    init {
        textSize = 15f
        paint.isFakeBoldText = true
        setTextColor(DesignTokens.INK_COCOA)
        elevation = DesignTokens.dpF(context, 22f)
        translationZ = DesignTokens.dpF(context, 22f)
        maxWidth = DesignTokens.dp(context, 460f)
        maxLines = 1
        ellipsize = android.text.TextUtils.TruncateAt.END
        isFocusable = false
        isClickable = false
        showCompactStandby()
        handler.postDelayed(rotateHintRunnable, 10_000L)
    }

    override fun onDetachedFromWindow() {
        super.onDetachedFromWindow()
        handler.removeCallbacksAndMessages(null)
    }

    fun renderState(state: VoiceUiState) {
        handler.removeCallbacks(collapseRunnable)
        lastWakeFree = state.wakeFreeActive
        lastMode = state.mode
        val spk = if (state.speakerName.isNotBlank()) "[${state.speakerName}] " else ""
        val firstHint = spec.quickVoiceChips.firstOrNull() ?: "开始上课"
        when (state.mode) {
            VoiceUiMode.LISTENING -> {
                alpha = 0.98f
                textSize = 15.5f
                background = DesignTokens.makePill(context, Color.parseColor("#F8FFF5DA"), DesignTokens.WARM_YELLOW, 2.0f, 22f)
                setTextColor(DesignTokens.INK_COCOA)
                setPadding(dp(20f), dp(6f), dp(20f), dp(6f))
                animate().translationY(dp(2f).toFloat()).setDuration(140).start()
                text = when {
                    state.partialText.isNotBlank() -> "🎙 ${spk}听到了：「${state.partialText}」"
                    state.inContinuousChat -> "💬 ${spk}团团在听 · 说「$firstHint」或提问"
                    else -> "🎙 ${spk}团团在听 · 说「$firstHint」"
                }
            }
            VoiceUiMode.STANDBY -> {
                showCompactStandby()
            }
            else -> {
                alpha = 0.62f
                textSize = 10.5f
                background = DesignTokens.makePill(context, Color.parseColor("#B8FAF6EE"), DesignTokens.WOOD_BORDER, 0.8f, 14f)
                setTextColor(DesignTokens.MUTED_COCOA)
                setPadding(dp(10f), dp(1.5f), dp(10f), dp(1.5f))
                animate().translationY(0f).setDuration(140).start()
                text = "○ 语音待机 · 说「怎么玩」看指南"
            }
        }
    }

    fun flashHeard(textHeard: String) {
        if (textHeard.isBlank()) return
        handler.removeCallbacks(collapseRunnable)
        alpha = 0.98f
        textSize = 15.5f
        background = DesignTokens.makePill(context, Color.parseColor("#F45C9E78"), Color.WHITE, 1.6f, 22f)
        setTextColor(Color.WHITE)
        setPadding(dp(20f), dp(6f), dp(20f), dp(6f))
        animate().translationY(dp(2f).toFloat()).setDuration(140).start()
        text = "✓ 已听懂：「$textHeard」"
        handler.postDelayed(collapseRunnable, 2200L)
    }

    /** V21.0 当语音未命中指令时，温柔展开当前页面最顺口的 2 个示例词 + 「怎么玩」引导 */
    fun flashSuggestHelp(heard: String = "") {
        handler.removeCallbacks(collapseRunnable)
        val c1 = spec.quickVoiceChips.getOrNull(0) ?: "开始上课"
        val c2 = spec.quickVoiceChips.getOrNull(1) ?: "磨耳朵"
        alpha = 0.98f
        textSize = 14.5f
        background = DesignTokens.makePill(context, Color.parseColor("#F8FFF4D8"), DesignTokens.CORAL_PEACH, 1.8f, 22f)
        setTextColor(DesignTokens.INK_COCOA)
        setPadding(dp(18f), dp(6f), dp(18f), dp(6f))
        animate().translationY(dp(2f).toFloat()).setDuration(140).start()
        val prefix = if (heard.isNotBlank()) "听到「${heard.take(8)}」· " else ""
        text = "💡 ${prefix}试试说「$c1」「$c2」或「怎么玩」"
        handler.postDelayed(collapseRunnable, 3400L)
    }

    private fun showCompactStandby() {
        val app = try { TuantuanApp.instance } catch (_: Exception) { null }
        val cfg = app?.config
        val cloudReady = cfg != null && DoubaoCloudAsrClient.isConfigured(cfg)
        val inMotionGame = app?.voiceAssistant?.isMotionGameMode() == true
        val sleeping = cfg != null && cfg.cloudAsrPresenceGateEnabled && app.voiceAssistant.isVisualPresenceRecent().not()
        val chips = spec.quickVoiceChips
        val sampleChip = if (chips.isNotEmpty()) chips[hintTick % chips.size] else "开始上课"

        alpha = 0.92f
        textSize = 11.5f
        background = DesignTokens.makePill(context, Color.parseColor("#EBFFF8EB"), Color.parseColor("#FFB88B63"), 1.2f, 16f)
        setTextColor(if (sleeping && !inMotionGame) DesignTokens.MUTED_COCOA else Color.parseColor("#2A7A58"))
        setPadding(dp(12f), dp(2f), dp(12f), dp(2f))
        animate().translationY(0f).setDuration(160).start()

        text = when {
            inMotionGame -> "🎮 运动中 · 喊「你好团团」或说「$sampleChip」"
            sleeping -> "😴 无人休眠省额度 · 走近或喊「你好团团」"
            hintTick % 2 == 1 -> "💡 试试说「$sampleChip」· 说「怎么玩」看指南"
            cloudReady -> "☁️ 豆包在线 · 试试说「$sampleChip」"
            lastWakeFree -> "● 语音在线 · 试试说「$sampleChip」"
            else -> "● 喊「你好团团」· 说「怎么玩」"
        }
    }

    private fun dp(v: Float): Int = DesignTokens.dp(context, v)

    companion object {
        fun attachTo(root: ViewGroup, screenKey: String? = null): GlobalVoiceHudBar {
            val resolved = screenKey?.takeIf { it.isNotBlank() } ?: root.context.javaClass.simpleName
            val bar = GlobalVoiceHudBar(root.context, resolved)
            val lp = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.TOP or Gravity.CENTER_HORIZONTAL
            ).apply {
                topMargin = DesignTokens.dp(root.context, 6f)
            }
            root.addView(bar, lp)
            return bar
        }
    }
}
