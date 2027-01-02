package com.family.tuantuantv.ui

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.AudioManager
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import kotlin.math.abs

/**
 * V10.0 全应用统一语音与快捷动作路由器：
 * 消除各 Activity 重复编写 `when (action)` 导航样板，确保在任意页面说出任何语音指令
 * （如画画、敲鼓、双语闪卡、AI 今日课、调音量、温柔晚安）都能 100% 一致直达！
 */
object AppActionNavigator {

    fun dispatchCommon(
        activity: Activity,
        app: TuantuanApp,
        action: AppAction,
        finishSelfOnNavigate: Boolean = false
    ): Boolean {
        when (action) {
            AppAction.GoTreehouse -> {
                if (activity !is TreehouseActivity) {
                    val home = Intent(activity, TreehouseActivity::class.java).apply {
                        addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    }
                    activity.startActivity(home)
                    activity.finish()
                }
                return true
            }
            AppAction.NavigateBack -> {
                if (activity !is TreehouseActivity) activity.finish()
                return true
            }
            AppAction.StartGuidedPlan -> {
                GuidedLearningCoordinator.startGuidedPlanFrom(
                    activity = activity,
                    app = app,
                    startIndex = -1,
                    finishSelf = finishSelfOnNavigate && activity !is TreehouseActivity
                )
                return true
            }
            AppAction.NextGuidedLesson -> {
                if (app.guidedCoordinator.isActive) {
                    GuidedLearningCoordinator.advanceAndLaunchNext(activity, app)
                } else {
                    GuidedLearningCoordinator.startGuidedPlanFrom(
                        activity = activity,
                        app = app,
                        startIndex = -1,
                        finishSelf = finishSelfOnNavigate && activity !is TreehouseActivity
                    )
                }
                return true
            }
            AppAction.OpenAiCurriculum -> {
                app.inDailyJourney = false
                app.guidedCoordinator.stopSession()
                if (activity !is AiCurriculumActivity) {
                    activity.startActivity(Intent(activity, AiCurriculumActivity::class.java))
                    if (finishSelfOnNavigate) activity.finish()
                }
                return true
            }
            AppAction.OpenBookShelf -> {
                app.inDailyJourney = false
                app.guidedCoordinator.stopSession()
                if (activity !is BookShelfActivity) {
                    activity.startActivity(Intent(activity, BookShelfActivity::class.java))
                    if (finishSelfOnNavigate) activity.finish()
                }
                return true
            }
            AppAction.OpenSportHub -> {
                app.inDailyJourney = false
                app.guidedCoordinator.stopSession()
                if (activity !is SportHubActivity) {
                    activity.startActivity(Intent(activity, SportHubActivity::class.java))
                    if (finishSelfOnNavigate) activity.finish()
                }
                return true
            }
            is AppAction.OpenFlashcards -> {
                app.inDailyJourney = false
                activity.startActivity(Intent(activity, FlashcardActivity::class.java).apply {
                    action.theme?.let { putExtra("theme", it) }
                    putExtra("quizMode", action.quizMode)
                })
                if (finishSelfOnNavigate && activity !is TreehouseActivity) activity.finish()
                return true
            }
            AppAction.OpenMagicDraw -> {
                app.inDailyJourney = false
                if (activity !is MagicDrawActivity) {
                    activity.startActivity(Intent(activity, MagicDrawActivity::class.java))
                    if (finishSelfOnNavigate) activity.finish()
                }
                return true
            }
            AppAction.OpenRhythmBand -> {
                app.inDailyJourney = false
                if (activity !is RhythmBandActivity) {
                    activity.startActivity(Intent(activity, RhythmBandActivity::class.java))
                    if (finishSelfOnNavigate) activity.finish()
                }
                return true
            }
            AppAction.OpenLogicMath -> {
                app.inDailyJourney = false
                if (activity !is LogicMathActivity) {
                    activity.startActivity(Intent(activity, LogicMathActivity::class.java))
                    if (finishSelfOnNavigate) activity.finish()
                }
                return true
            }
            is AppAction.OpenAudioListen -> {
                app.inDailyJourney = false
                app.guidedCoordinator.stopSession()
                if (activity !is AudioListenActivity) {
                    activity.startActivity(Intent(activity, AudioListenActivity::class.java).apply {
                        action.channel?.let { putExtra("channel", it) }
                    })
                    if (finishSelfOnNavigate) activity.finish()
                }
                return true
            }
            is AppAction.StartPopGame -> {
                app.inDailyJourney = false
                activity.startActivity(Intent(activity, PopGameActivity::class.java).apply {
                    action.theme?.let { putExtra("theme", it) }
                    action.twoPlayer?.let { putExtra("twoPlayer", it) }
                })
                if (finishSelfOnNavigate) activity.finish()
                return true
            }
            AppAction.StartPoseMimicGame -> {
                app.inDailyJourney = false
                activity.startActivity(Intent(activity, PoseMimicGameActivity::class.java))
                if (finishSelfOnNavigate) activity.finish()
                return true
            }
            AppAction.StartRedLightGame -> {
                app.inDailyJourney = false
                activity.startActivity(Intent(activity, RedLightGameActivity::class.java))
                if (finishSelfOnNavigate) activity.finish()
                return true
            }
            is AppAction.OpenCare -> {
                app.inDailyJourney = false
                activity.startActivity(Intent(activity, CareActivity::class.java).apply {
                    putExtra("tab", action.tab)
                    action.feedFood?.let { putExtra("feedFoodId", it.id) }
                })
                if (finishSelfOnNavigate) activity.finish()
                return true
            }
            AppAction.GoSleepDiary -> {
                activity.startActivity(Intent(activity, BedtimeDiaryActivity::class.java))
                if (finishSelfOnNavigate && activity !is TreehouseActivity) activity.finish()
                return true
            }
            AppAction.OpenTreasureHunt -> {
                app.inDailyJourney = false
                activity.startActivity(Intent(activity, TreasureHuntActivity::class.java))
                if (finishSelfOnNavigate && activity !is TreehouseActivity) activity.finish()
                return true
            }
            is AppAction.VolumeDelta -> {
                val am = activity.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
                val dir = if (action.deltaSteps >= 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER
                repeat(abs(action.deltaSteps).coerceIn(1, 3)) {
                    am?.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, AudioManager.FLAG_SHOW_UI)
                }
                return true
            }
            is AppAction.ShowHelpGuide -> {
                if (action.replayOnboarding) {
                    InteractiveOnboardingDialog.show(activity, app)
                } else {
                    QuickGuideDialog.show(activity, activity.javaClass.simpleName)
                }
                return true
            }
            else -> return false
        }
    }
}
