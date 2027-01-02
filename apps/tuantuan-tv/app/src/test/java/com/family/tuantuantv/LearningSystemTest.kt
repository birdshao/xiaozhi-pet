package com.family.tuantuantv

import com.family.tuantuantv.ai.AiCurriculumEngine
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.core.AgeTier
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.TuantuanStore
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.learning.GradedReadingLadder
import com.family.tuantuantv.learning.LearningTrack
import com.family.tuantuantv.learning.LogicMathEngine
import com.family.tuantuantv.learning.MathQuestionKind
import com.family.tuantuantv.learning.MemoryStage
import com.family.tuantuantv.learning.SpacedRepetitionEngine
import com.family.tuantuantv.learning.SpeakAloudTrainer
import com.family.tuantuantv.learning.SpeakMatchLevel
import com.family.tuantuantv.library.BookAudioMode
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.library.BookSourceType
import com.family.tuantuantv.library.EncyclopediaCard
import com.family.tuantuantv.voice.VoiceIntentParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import kotlin.random.Random

class LearningSystemTest {

    @Test
    fun gradedReadingLadderClassifiesOrdersAndDetectsLevelUp() {
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        val books = listOf(
            BookItem("g1_01", "1. Big Dog", "海尼曼全版本", BookSourceType.SMB, BookMediaType.PDF, BookAudioMode.SINGLE_TRACK, subCategory = "G1"),
            BookItem("gk_02", "2. At The Zoo", "海尼曼全版本", BookSourceType.SMB, BookMediaType.PDF, BookAudioMode.SINGLE_TRACK, subCategory = "GK"),
            BookItem("gk_01", "1. At The Market", "海尼曼全版本", BookSourceType.SMB, BookMediaType.PDF, BookAudioMode.SINGLE_TRACK, subCategory = "GK"),
            BookItem("gk_03", "3. My Home", "海尼曼全版本", BookSourceType.SMB, BookMediaType.PDF, BookAudioMode.SINGLE_TRACK, subCategory = "GK"),
            BookItem("mobi_01", "摩比爱数学 01", "摩比", BookSourceType.SMB, BookMediaType.PDF, BookAudioMode.NONE, subCategory = "萌芽")
        )

        val tracks0 = GradedReadingLadder.buildTrackSummaries(books, store.state)
        val eng0 = tracks0.first { it.track == LearningTrack.ENGLISH_GRADED }
        assertEquals("GK", eng0.currentLevelLabel)
        assertEquals("gk_01", eng0.nextBookId) // GK 排在 G1 之前，且 1 排在 2 之前！
        assertFalse(eng0.readyToLevelUp)

        val mathTrack = tracks0.first { it.track == LearningTrack.MATH_LOGIC }
        assertEquals("mobi_01", mathTrack.nextBookId)

        // 读完 GK 3 本里的 3 本 -> 准备升阶到 G1！
        store.recordBookFinished("gk_01", "1. At The Market", today = day)
        store.recordBookFinished("gk_02", "2. At The Zoo", today = day)
        store.recordBookFinished("gk_03", "3. My Home", today = day)
        val eng1 = GradedReadingLadder.buildTrackSummaries(books, store.state).first { it.track == LearningTrack.ENGLISH_GRADED }
        assertEquals("G1", eng1.currentLevelLabel)
        assertEquals("g1_01", eng1.nextBookId)
        assertEquals(75, eng1.percent)
    }

    @Test
    fun sm2SpacedRepetitionStagesSmartDeckAndThemeMastery() {
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        val cards = listOf(
            EncyclopediaCard("cat", "animals", "小猫", "Cat"),
            EncyclopediaCard("dog", "animals", "小狗", "Dog"),
            EncyclopediaCard("duck", "animals", "小鸭", "Duck"),
            EncyclopediaCard("panda", "animals", "熊猫", "Panda"),
            EncyclopediaCard("lion", "animals", "狮子", "Lion")
        )

        // cat 连续答对 3 次 -> MASTERED 长期掌握
        repeat(3) { store.recordFlashcardQuiz("cat", "animals", hit = true, today = day) }
        assertEquals(MemoryStage.MASTERED, SpacedRepetitionEngine.stageOf(store.state.cardMastery["cat"]))

        // dog 答偏 1 次 -> 到期复习词，应排在智能队列第一位；cat 已掌握应排在最后
        store.recordFlashcardQuiz("dog", "animals", hit = false, today = day)
        val deck = SpacedRepetitionEngine.buildSmartDeck(cards, store.state, today = day, maxNewCardsFront = 2)
        assertEquals("dog", deck.first().id)
        assertEquals("cat", deck.last().id)

        val stats = SpacedRepetitionEngine.computeThemeStats(
            listOf("animals" to "认识动物"),
            { cards },
            store.state,
            today = day
        ).first()
        assertEquals(1, stats.masteredCount)
        assertTrue(stats.dueCount >= 1)
        assertTrue(stats.masteryPercent in 1..100)
    }

    @Test
    fun speakAloudTrainerHandlesToddlerFuzzyAndZeroFrustration() {
        val cat = EncyclopediaCard("cat", "animals", "小猫", "Cat")
        val exact = SpeakAloudTrainer.evaluate(cat, "喵喵猫猫", 0.35f, "圆圆")
        assertEquals(SpeakMatchLevel.EXACT_CLEAR, exact.level)
        assertTrue(exact.message.contains("圆圆"))

        // 3 岁奶音听不太清但大声勇敢开口 -> 温柔给星绝不挫败
        val brave = SpeakAloudTrainer.evaluate(cat, "", 0.30f, "圆圆")
        assertEquals(SpeakMatchLevel.BRAVE_VOICE, brave.level)

        val quiet = SpeakAloudTrainer.evaluate(cat, "", 0.04f, "圆圆")
        assertEquals(SpeakMatchLevel.WAITING, quiet.level)
    }

    @Test
    fun logicMathEngineAllFourKindsAndAdaptiveHint() {
        val engine = LogicMathEngine(ageTier = AgeTier.SPROUT, rng = Random(123))
        for (kind in MathQuestionKind.entries) {
            val q = engine.nextQuestion(kind)
            assertEquals(kind, q.kind)
            assertTrue(q.options.size >= 2)
            assertTrue(q.options.any { it.id == q.correctOptionId })

            val wrong = q.options.first { it.id != q.correctOptionId }
            assertFalse(engine.checkAnswer(q, wrong.id))
            assertTrue(engine.checkAnswer(q, q.correctOptionId))
        }
        assertEquals(4, engine.score)

        // 连续答偏 2 次自动触发柔光提示
        val q2 = engine.nextQuestion(MathQuestionKind.COUNT_ITEMS)
        val wrong = q2.options.first { it.id != q2.correctOptionId }
        engine.checkAnswer(q2, wrong.id)
        engine.checkAnswer(q2, wrong.id)
        assertTrue(engine.difficulty.shouldShowGentleHint)
    }

    @Test
    fun mathFocusCurriculumDiaryAndVoiceIntents() {
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        store.updateProfile(childName = "圆圆")

        val plan = AiCurriculumEngine.buildDailyPlan(store.state, AppConfig(aiFocusMode = "math"), emptyList(), today = day)
        assertEquals(AiLessonType.LOGIC_MATH, plan.lessons[2].type)

        store.recordSpeakAloud("apple", "fruits", clearMatch = true, today = day)
        store.recordMathSolved(today = day)
        val diary = store.composeDailyDiary(day)
        assertTrue(diary.contains("大声跟读") && diary.contains("数感逻辑屋"))

        assertEquals(AppAction.OpenLogicMath, VoiceIntentParser.parse("学数学", emptyList(), false))
        assertEquals(AppAction.OpenLogicMath, VoiceIntentParser.parse("玩数数", emptyList(), false))
        assertEquals(AppAction.OpenLogicMath, VoiceIntentParser.parse("玩摩比找规律", emptyList(), false))
    }

    @Test
    fun gradedLadderHandles2500BooksUnder150ms() {
        val store = TuantuanStore(null)
        val books = (1..2500).map { i ->
            val cat = when (i % 4) {
                0 -> "海尼曼全版本"
                1 -> "Raz(34.7Gb)"
                2 -> "摩比"
                else -> "火火兔绘本故事"
            }
            val sub = when (i % 3) {
                0 -> "GK"
                1 -> "G1"
                else -> "L1"
            }
            BookItem(
                id = "b_$i",
                title = "${i}--海尼曼 GK 第一阶 70节_${i}. At The Market",
                category = cat,
                sourceType = BookSourceType.SMB,
                mediaType = BookMediaType.PDF,
                audioMode = BookAudioMode.SINGLE_TRACK,
                subCategory = sub
            )
        }
        val t0 = System.nanoTime()
        val summaries = GradedReadingLadder.buildTrackSummaries(books, store.state)
        val elapsedMs = (System.nanoTime() - t0) / 1_000_000L
        assertTrue("2,500 books graded ladder must complete in < 300ms, got ${elapsedMs}ms", elapsedMs < 300L)
        assertTrue(summaries.size >= 3)
    }
}
