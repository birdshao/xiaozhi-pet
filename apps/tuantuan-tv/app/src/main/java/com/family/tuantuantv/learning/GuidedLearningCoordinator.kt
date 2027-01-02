package com.family.tuantuantv.learning

import android.app.Activity
import android.content.Intent
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiLessonItem
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.ai.DailyAiPlan
import com.family.tuantuantv.ui.AiCurriculumActivity
import com.family.tuantuantv.ui.BedtimeDiaryActivity
import com.family.tuantuantv.ui.BookReaderActivity
import com.family.tuantuantv.ui.BookShelfActivity
import com.family.tuantuantv.ui.CareActivity
import com.family.tuantuantv.ui.FlashcardActivity
import com.family.tuantuantv.ui.LogicMathActivity
import com.family.tuantuantv.ui.MagicDrawActivity
import com.family.tuantuantv.ui.PopGameActivity
import com.family.tuantuantv.ui.PoseMimicGameActivity
import com.family.tuantuantv.ui.RedLightGameActivity
import com.family.tuantuantv.ui.RhythmBandActivity

data class GuidedHandoff(
    val completedLesson: AiLessonItem,
    val nextLesson: AiLessonItem?,
    val completedIndex: Int,
    val completedCount: Int,
    val totalCount: Int,
    val allFinished: Boolean,
    val celebrationSpeech: String,
    val nextParentTip: String
)

/**
 * V17.0 团团全流程领学协调器（「跟着团团一步步玩」）：
 * - 统一管理今日学习计划的激活态、当前课下标、已完成课集合与平滑跨课衔接；
 * - 任意课程（绘本/闪卡/数感/体感/音乐/画画/照护）达成目标后，调用 markLessonCompleted()
 *   即可生成温暖语音赞美 + 下一课预告与陪读锦囊，彻底告别“学完一课退回空白页、老人孩子不知道下一步干嘛”的断点体验！
 */
class GuidedLearningCoordinator {

    @Volatile
    var isActive: Boolean = false
        private set

    @Volatile
    var activePlan: DailyAiPlan? = null
        private set

    @Volatile
    var currentIndex: Int = 0
        private set

    private val completedIds = linkedSetOf<String>()
    private val sessionCompletedIds = linkedSetOf<String>()

    @Synchronized
    fun startSession(plan: DailyAiPlan, startIndex: Int = -1): AiLessonItem? {
        if (plan.lessons.isEmpty()) {
            stopSession()
            return null
        }
        activePlan = plan
        completedIds.clear()
        sessionCompletedIds.clear()
        val allDoneToday = plan.lessons.all { it.completedToday }
        // V34.0 重播模式（今日已全部完成再点重学）不预填 completedIds，保证 1→2→3→4 顺序完整走完！
        if (!allDoneToday) {
            plan.lessons.filter { it.completedToday }.forEach { completedIds.add(it.id) }
        }
        val resolvedIdx = when {
            startIndex in plan.lessons.indices -> startIndex
            allDoneToday -> 0
            plan.nextLessonIndex in plan.lessons.indices -> plan.nextLessonIndex
            else -> 0
        }
        currentIndex = resolvedIdx
        isActive = true
        return plan.lessons[currentIndex]
    }

    @Synchronized
    fun stopSession() {
        isActive = false
    }

    @Synchronized
    fun currentLesson(): AiLessonItem? {
        if (!isActive) return null
        return activePlan?.lessons?.getOrNull(currentIndex)
    }

    @Synchronized
    fun nextPendingLesson(): AiLessonItem? {
        val plan = activePlan ?: return null
        if (!isActive) return null
        for (i in (currentIndex + 1) until plan.lessons.size) {
            if (plan.lessons[i].id !in completedIds) return plan.lessons[i]
        }
        return plan.lessons.firstOrNull { it.id !in completedIds && it.id != currentLesson()?.id }
    }

    @Synchronized
    fun isWaitingForType(type: AiLessonType): Boolean {
        val cur = currentLesson() ?: return false
        return cur.type == type
    }

    @Synchronized
    fun currentProgressBadge(): String {
        val plan = activePlan ?: return ""
        if (!isActive || plan.lessons.isEmpty()) return ""
        return "✨ 团团领学 · 第 ${currentIndex + 1}/${plan.lessons.size} 课"
    }

    @Synchronized
    fun currentParentTip(): String {
        return currentLesson()?.parentTip.orEmpty()
    }

    /**
     * 当孩子在某个学习 Activity 内完成本课目标后调用：
     * - 仅在当前确实处于领学模式且课程类型匹配（或当前课就是该课）时返回 GuidedHandoff；
     * - 保证同一节课不会重复弹窗打扰。
     */
    @Synchronized
    fun markCurrentLessonCompleted(
        completedType: AiLessonType,
        childName: String = "圆圆"
    ): GuidedHandoff? {
        val plan = activePlan ?: return null
        if (!isActive) return null
        val cur = plan.lessons.getOrNull(currentIndex) ?: return null
        if (cur.type != completedType) return null
        if (cur.id in sessionCompletedIds) {
            // 已经在本轮触发过该课转场，避免重复弹窗
            return null
        }
        sessionCompletedIds.add(cur.id)
        completedIds.add(cur.id)

        val nextIdx = findNextIndex(plan)
        val nextLesson = if (nextIdx >= 0) plan.lessons[nextIdx] else null
        val doneCount = plan.lessons.count { it.id in completedIds }
        val total = plan.lessons.size
        val allFinished = (nextLesson == null)

        val speech = if (allFinished) {
            "哇！太棒啦$childName！今天全部${total}节成长课大通关啦，团团带你去领今日成长勋章吧！"
        } else {
            val cleanNext = nextLesson!!.title.substringBefore(" ·").take(12)
            "太棒啦$childName！${cur.stepLabel.substringBefore(" ·")}完成，奖励小星星！接下来团团带你去${nextLesson.stepLabel.substringBefore(" ·")}「$cleanNext」好不好？"
        }

        val tip = if (allFinished) {
            "陪读锦囊：今天全部课程完成啦！给${childName}一个大大的拥抱，夸夸她刚才最认真的那个瞬间吧！"
        } else {
            nextLesson!!.parentTip.ifBlank { "陪读锦囊：顺着团团的节奏，和${childName}一起开心地玩下一课吧！" }
        }

        return GuidedHandoff(
            completedLesson = cur,
            nextLesson = nextLesson,
            completedIndex = currentIndex,
            completedCount = doneCount,
            totalCount = total,
            allFinished = allFinished,
            celebrationSpeech = speech,
            nextParentTip = tip
        )
    }

    /** 推进指针到下一课（返回将要启动的课程，若全部通关则返回 null） */
    @Synchronized
    fun advanceToNextLesson(): AiLessonItem? {
        val plan = activePlan ?: return null
        if (!isActive) return null
        val nextIdx = findNextIndex(plan)
        if (nextIdx < 0) {
            isActive = false
            return null
        }
        currentIndex = nextIdx
        return plan.lessons[currentIndex]
    }

    private fun findNextIndex(plan: DailyAiPlan): Int {
        for (i in (currentIndex + 1) until plan.lessons.size) {
            if (plan.lessons[i].id !in completedIds) return i
        }
        return plan.lessons.indexOfFirst { it.id !in completedIds }
    }

    @Synchronized
    fun statusMap(): Map<String, Any?> {
        val cur = currentLesson()
        val plan = activePlan
        return mapOf(
            "active" to isActive,
            "currentIndex" to currentIndex,
            "totalLessons" to (plan?.lessons?.size ?: 0),
            "completedCount" to completedIds.size,
            "currentTitle" to (cur?.title ?: ""),
            "currentStep" to (cur?.stepLabel ?: "")
        )
    }

    companion object {
        const val EXTRA_GUIDED_MODE = "guided_mode"
        const val EXTRA_PARENT_TIP = "guided_parent_tip"
        const val EXTRA_STEP_BADGE = "guided_step_badge"

        /** 构建启动任意课程的标准 Intent（供 Activity 与手机端远程启动复用） */
        fun buildLessonIntent(app: TuantuanApp, lesson: AiLessonItem, guided: Boolean): Intent {
            val intent = when (lesson.type) {
                AiLessonType.BOOK_READ -> {
                    if (lesson.targetBookId != null) {
                        Intent(app, BookReaderActivity::class.java).putExtra("bookId", lesson.targetBookId)
                    } else {
                        Intent(app, BookShelfActivity::class.java)
                    }
                }
                AiLessonType.FLASHCARD_DRILL -> {
                    Intent(app, FlashcardActivity::class.java).apply {
                        lesson.targetTheme?.let { putExtra("theme", it) }
                        putExtra("quizMode", lesson.quizMode)
                    }
                }
                AiLessonType.MOTION_SPORT -> {
                    when (lesson.sportKind) {
                        "mimic" -> Intent(app, PoseMimicGameActivity::class.java)
                        "redlight" -> Intent(app, RedLightGameActivity::class.java)
                        "music" -> Intent(app, RhythmBandActivity::class.java)
                        else -> Intent(app, PopGameActivity::class.java).apply {
                            lesson.targetTheme?.let { putExtra("theme", it) }
                        }
                    }
                }
                AiLessonType.PET_HABIT -> {
                    Intent(app, CareActivity::class.java).putExtra("tab", 1)
                }
                AiLessonType.LOGIC_MATH -> {
                    Intent(app, LogicMathActivity::class.java)
                }
                AiLessonType.MAGIC_DRAW -> {
                    Intent(app, MagicDrawActivity::class.java)
                }
            }
            if (guided) {
                intent.putExtra(EXTRA_GUIDED_MODE, true)
                intent.putExtra(EXTRA_PARENT_TIP, lesson.parentTip)
                intent.putExtra(EXTRA_STEP_BADGE, lesson.stepLabel)
            }
            return intent
        }

        /** 一键从任意 Activity 启动（或恢复）今日领学 */
        fun startGuidedPlanFrom(activity: Activity, app: TuantuanApp, startIndex: Int = -1, finishSelf: Boolean = false) {
            val visibleBooks = app.libraryManager.getVisibleBooks(
                app.config.hiddenCategories,
                app.config.hideParentGuides,
                app.config.hideFutureLibrary
            )
            val plan = com.family.tuantuantv.ai.AiCurriculumEngine.buildDailyPlan(
                state = app.store.state,
                config = app.config,
                visibleBooks = visibleBooks,
                lastReadThemeHint = app.lastReadThemeHint
            )
            val first = app.guidedCoordinator.startSession(plan, startIndex)
            if (first == null) {
                activity.startActivity(Intent(activity, AiCurriculumActivity::class.java))
                if (finishSelf) activity.finish()
                return
            }
            app.inDailyJourney = true
            app.dailyJourneyStep = app.guidedCoordinator.currentIndex + 1
            if (first.voicePrompt.isNotBlank()) {
                app.voicePlayer.speakDynamicText(
                    text = first.voicePrompt,
                    allowTts = app.config.aiTtsEnabled,
                    speakerId = app.config.aiTtsSpeakerId,
                    speed = app.config.aiTtsSpeed
                )
            }
            activity.startActivity(buildLessonIntent(app, first, guided = true))
            if (finishSelf) activity.finish()
        }

        /** 推进到下一课或今日通关勋章页 */
        fun advanceAndLaunchNext(activity: Activity, app: TuantuanApp) {
            val next = app.guidedCoordinator.advanceToNextLesson()
            if (next == null) {
                app.inDailyJourney = false
                app.dailyJourneyStep = 0
                app.store.recordDailyJourneyFinished()
                activity.startActivity(Intent(activity, BedtimeDiaryActivity::class.java))
                activity.finish()
                return
            }
            app.inDailyJourney = true
            app.dailyJourneyStep = app.guidedCoordinator.currentIndex + 1
            if (next.voicePrompt.isNotBlank()) {
                app.voicePlayer.speakDynamicText(
                    text = next.voicePrompt,
                    allowTts = app.config.aiTtsEnabled,
                    speakerId = app.config.aiTtsSpeakerId,
                    speed = app.config.aiTtsSpeed
                )
            }
            activity.startActivity(buildLessonIntent(app, next, guided = true))
            activity.finish()
        }
    }
}
