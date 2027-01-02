package com.family.tuantuantv.core

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.family.tuantuantv.data.AppConfigStore
import com.family.tuantuantv.ui.TreehouseActivity

sealed class AppAction {
    data object GoTreehouse : AppAction()
    data object NavigateBack : AppAction()
    data class SelectIndex(val index1Based: Int) : AppAction()
    data object StartDailyJourney : AppAction()
    data object StartGuidedPlan : AppAction()
    data object NextGuidedLesson : AppAction()
    data object OpenAiCurriculum : AppAction()
    data object OpenBookShelf : AppAction()
    data object OpenSportHub : AppAction()
    data object OpenMagicDraw : AppAction()
    data object OpenTreasureHunt : AppAction()
    data object OpenRhythmBand : AppAction()
    data object OpenLogicMath : AppAction()
    data class OpenAudioListen(val channel: String? = null) : AppAction()
    data class OpenFlashcards(val theme: String? = null, val quizMode: Boolean = false) : AppAction()
    data class OpenBookByQuery(val query: String) : AppAction()
    data class StartPopGame(val theme: String? = null, val twoPlayer: Boolean? = null) : AppAction()
    data object StartRedLightGame : AppAction()
    data object StartPoseMimicGame : AppAction()
    data class OpenCare(val tab: Int = 0, val feedFood: FoodItem? = null) : AppAction()
    data object GoSleepDiary : AppAction()
    data object SelectHighlighted : AppAction()
    data object NextPage : AppAction()
    data object PrevPage : AppAction()
    data class GotoPage(val pageNumber1Based: Int) : AppAction()
    data object TogglePause : AppAction()
    data object ReplayAudio : AppAction()
    data object SwitchBatch : AppAction()
    data class VolumeDelta(val deltaSteps: Int) : AppAction()
    data class ShowHelpGuide(val replayOnboarding: Boolean = false) : AppAction()
    data class OpenQuestion(val question: String) : AppAction()
}

class BootLaunchReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        val cfg = AppConfigStore(context).load()
        if (cfg.autoLaunchOnBoot) {
            val launch = Intent(context, TreehouseActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(launch)
        }
    }
}
