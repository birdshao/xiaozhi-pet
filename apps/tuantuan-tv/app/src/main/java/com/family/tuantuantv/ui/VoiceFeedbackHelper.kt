package com.family.tuantuantv.ui

import android.app.Activity
import android.os.Handler
import android.os.Looper
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.GeminiInteractionsClient
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.voice.VoicePriority
import kotlin.concurrent.thread

/**
 * V34.0 全站统一语音反馈助手：
 * 1. onWakeWithDeferredReply：唤醒瞬间仅播短促无回声叮咚声（绝不置 selfSpeaking 吞掉连贯指令），
 *    仅在 650ms 内未检测到孩子紧接着开口说话时才补播「我在呢」；
 * 2. notifyHandled / notifyUnmatched：杜绝「假绿标已听懂 + 静默装死」。
 */
object VoiceFeedbackHelper {
    private val mainHandler = Handler(Looper.getMainLooper())

    fun onWakeWithDeferredReply(
        activity: Activity,
        app: TuantuanApp,
        replyResId: Int = R.raw.v_wake_reply,
        onUiTip: (() -> Unit)? = null
    ) {
        val wakeStamp = System.currentTimeMillis()
        app.voicePlayer.playWake()
        onUiTip?.invoke()
        mainHandler.postDelayed({
            if (activity.isFinishing || activity.isDestroyed) return@postDelayed
            if (!app.voiceAssistant.isSpeechStartedInActiveWindow(wakeStamp)) {
                app.voiceOrchestrator.speak(replyResId, VoicePriority.INTERACTIVE)
            }
        }, 650L)
    }

    fun dispatchOrSuggest(
        activity: Activity,
        app: TuantuanApp,
        hudBar: GlobalVoiceHudBar?,
        rawText: String,
        action: AppAction?,
        finishSelfOnNavigate: Boolean = true,
        fromKeywordOnly: Boolean = false,
        allowFuzzyL2: Boolean = true
    ): Boolean {
        if (action == null) {
            val activeSess = app.voiceAssistant.lastUtteranceWasActiveSession
            val personHere = app.voiceAssistant.isVisualPresenceRecent()
            if (allowFuzzyL2 && !fromKeywordOnly &&
                app.config.geminiFuzzyIntentEnabled &&
                GeminiInteractionsClient.shouldTry(app.config) &&
                GeminiInteractionsClient.shouldTryFuzzyIntent(rawText, activeSess, personHere)
            ) {
                thread(name = "L2FuzzyIntent", isDaemon = true) {
                    val resolved = GeminiInteractionsClient.resolveFuzzyIntentWithReply(
                        app.config,
                        rawText,
                        emptyList()
                    )
                    mainHandler.post {
                        if (activity.isFinishing || activity.isDestroyed) return@post
                        if (resolved != null) {
                            hudBar?.flashHeard("✨ $rawText")
                            if (resolved.spokenReply.isNotBlank()) {
                                app.voicePlayer.speakDynamicText(
                                    text = resolved.spokenReply,
                                    allowTts = app.config.aiTtsEnabled,
                                    speakerId = app.config.aiTtsSpeakerId,
                                    speed = app.config.aiTtsSpeed
                                )
                            }
                            AppActionNavigator.dispatchCommon(activity, app, resolved.action, finishSelfOnNavigate)
                        } else {
                            hudBar?.flashSuggestHelp(rawText)
                            app.monitor.recordUnmatchedUtterance(rawText, activity.javaClass.simpleName)
                        }
                    }
                }
                return true
            }
            hudBar?.flashSuggestHelp(rawText)
            app.monitor.recordUnmatchedUtterance(rawText, activity.javaClass.simpleName)
            return false
        }
        val handled = AppActionNavigator.dispatchCommon(activity, app, action, finishSelfOnNavigate)
        if (handled) {
            hudBar?.flashHeard(rawText)
        } else {
            hudBar?.flashSuggestHelp(rawText)
            app.monitor.recordUnmatchedUtterance(rawText, activity.javaClass.simpleName)
        }
        return handled
    }
}
