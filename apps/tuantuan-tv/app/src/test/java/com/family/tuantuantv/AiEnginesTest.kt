package com.family.tuantuantv

import com.family.tuantuantv.ai.AiAdaptiveDifficulty
import com.family.tuantuantv.ai.AiBrainClient
import com.family.tuantuantv.ai.AiCurriculumEngine
import com.family.tuantuantv.ai.AiLearningProfiler
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.ai.AiPetBrain
import com.family.tuantuantv.ai.DrawingStats
import com.family.tuantuantv.ai.MagicDrawEngine
import com.family.tuantuantv.ai.RhythmBeatEngine
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.TuantuanStore
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.library.BookAudioMode
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.library.BookSourceType
import com.family.tuantuantv.library.EncyclopediaCard
import com.family.tuantuantv.sync.PetServerClient
import com.family.tuantuantv.voice.VoiceIntentParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalTime

class AiEnginesTest {

    @Test
    fun spacedRepetitionAndSkillRadarUpdateCorrectly() {
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        store.updateProfile(childName = "圆圆")

        val radarBefore = AiLearningProfiler.computeSkillRadar(store.state)
        store.recordFlashcardExposure("cat", "animals", today = day)
        store.recordFlashcardQuiz("cat", "animals", hit = true, today = day)
        store.recordFlashcardQuiz("cat", "animals", hit = true, today = day)
        store.recordFlashcardQuiz("dog", "animals", hit = false, today = day)
        store.recordGesturePraise(today = day)
        store.recordVoiceChat("为什么下雨呀", today = day)

        val radarAfter = AiLearningProfiler.computeSkillRadar(store.state)
        assertTrue(radarAfter.language > radarBefore.language)
        assertTrue(radarAfter.curiosity > radarBefore.curiosity)
        assertTrue(radarAfter.empathy > radarBefore.empathy)

        // 错题 dog 应排在已熟练 cat 之前（艾宾浩斯遗忘优先）
        val pool = listOf(
            EncyclopediaCard("cat", "animals", "小猫", "Cat"),
            EncyclopediaCard("dog", "animals", "小狗", "Dog"),
            EncyclopediaCard("duck", "animals", "小鸭", "Duck")
        )
        val ordered = AiLearningProfiler.prioritizeCards(pool, store.state, today = day)
        assertEquals("dog", ordered.first().id)
        assertEquals("cat", ordered.last().id)

        val insight = AiLearningProfiler.composeParentInsight(store.state, radarAfter, today = day)
        assertTrue(insight.contains("圆圆"))
    }

    @Test
    fun curriculumPlannerAdaptsToFocusModeAndSportRotation() {
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        store.updateProfile(childName = "圆圆")
        store.recordGameCompleted("animals", 8, today = day, gameKind = "pop")

        val books = listOf(
            BookItem(
                id = "zh_1", title = "小熊刷牙", category = "中文绘本",
                sourceType = BookSourceType.BUILTIN_DEMO, mediaType = BookMediaType.IMAGE_FOLDER,
                audioMode = BookAudioMode.PER_PAGE, remotePath = "zh_1"
            ),
            BookItem(
                id = "en_1", title = "1. At The Market", category = "海尼曼全版本",
                subCategory = "GK", sourceType = BookSourceType.SMB, mediaType = BookMediaType.PDF,
                audioMode = BookAudioMode.SINGLE_TRACK, remotePath = "gk/01.pdf", singleAudioPath = "gk/01.mp3"
            )
        )
        val cfg = AppConfig(aiFocusMode = "english")
        val plan = AiCurriculumEngine.buildDailyPlan(store.state, cfg, books, today = day)

        assertEquals(4, plan.lessons.size)
        assertEquals("en_1", plan.lessons[0].targetBookId) // 英语优先选海尼曼
        assertEquals(AiLessonType.FLASHCARD_DRILL, plan.lessons[1].type)
        assertEquals("mimic", plan.lessons[2].sportKind) // 上次玩了 pop，本次智能轮换 mimic
    }

    @Test
    fun petBrainOfflineQaBookCompanionAndAdaptiveDifficulty() {
        val store = TuantuanStore(null)
        store.updateProfile(childName = "圆圆")

        val greetingMulti = AiPetBrain.buildDynamicGreeting(
            store.state,
            multiPersonPresent = true,
            time = LocalTime.of(10, 0),
            today = LocalDate.of(2026, 12, 12)
        )
        assertTrue(greetingMulti.contains("大人") && greetingMulti.contains("圆圆"))

        val client = AiBrainClient(PetServerClient())
        val rainReply = client.ask(AppConfig(aiLlmEnabled = false), store.state, "为什么下雨呀")
        assertEquals("offline_brain", rainReply.source)
        assertTrue(rainReply.reply.contains("云朵") || rainReply.reply.contains("水滴"))

        val storyReply = client.ask(AppConfig(aiLlmEnabled = false), store.state, "讲个故事")
        assertTrue(storyReply.reply.contains("圆圆") && storyReply.reply.contains("团团"))

        val sampleBook = BookItem(
            id = "b_mkt", title = "1. At The Market", category = "海尼曼",
            sourceType = BookSourceType.SMB, mediaType = BookMediaType.PDF, audioMode = BookAudioMode.SINGLE_TRACK,
            remotePath = "mkt.pdf"
        )
        assertTrue(AiPetBrain.bookOpeningHook(sampleBook, "圆圆").contains("市场"))
        assertTrue(AiPetBrain.bookReflectionPrompt(sampleBook, "圆圆").contains("圆圆"))

        // 心流动态难度测试：连续答错 2 次触发柔和提示且降速，连对 3 次提速
        val diff = AiAdaptiveDifficulty()
        diff.recordMiss()
        assertFalse(diff.shouldShowGentleHint)
        diff.recordMiss()
        assertTrue(diff.shouldShowGentleHint)
        assertTrue(diff.speedMultiplier < 1.0f)

        repeat(4) { diff.recordHit() }
        assertFalse(diff.shouldShowGentleHint)
        assertTrue(diff.speedMultiplier >= 1.0f)

        // 新增 V8.0 语音意图路由
        assertEquals(AppAction.OpenAiCurriculum, VoiceIntentParser.parse("今天学什么", emptyList(), false))
        assertTrue(VoiceIntentParser.parse("团团讲个故事", emptyList(), false) is AppAction.OpenQuestion)
    }

    @Test
    fun v9MagicDrawEngineRhythmBeatEngineAndDiaryIntegration() {
        // 1. AI 涂鸦色彩与构图分析
        val rainbowStats = DrawingStats(
            strokePoints = 96,
            colorCounts = mapOf("rainbow" to 50, "blue" to 20, "coral" to 15, "yellow" to 11),
            stickerCounts = mapOf("star" to 3),
            spanXRatio = 0.65f,
            spanYRatio = 0.55f
        )
        val praise = MagicDrawEngine.analyzeAndPraise(rainbowStats, "圆圆")
        assertTrue(praise.title.contains("彩虹"))
        assertTrue(praise.comment.contains("圆圆") && praise.comment.contains("小星星"))

        // 2. 五声音阶 AI 节奏跟拍引擎（答偏零惩罚，答对平滑进阶）
        val beat = RhythmBeatEngine(padCount = 4, rng = kotlin.random.Random(7))
        val seq = beat.nextPattern()
        assertEquals(2, seq.size)
        val wrongPad = (seq[0] + 1) % 4
        val miss = beat.submitHit(wrongPad)
        assertFalse(miss.matched)
        assertEquals(seq[0], miss.nextExpectedPad)

        val h1 = beat.submitHit(seq[0])
        assertTrue(h1.matched && !h1.melodyCompleted)
        val h2 = beat.submitHit(seq[1])
        assertTrue(h2.matched && h2.melodyCompleted)
        assertEquals(1, h2.completedMelodies)

        // 3. 写入画作与音乐记录 -> 融入五维雷达与睡前日记 + 触发音乐课轮换
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        store.updateProfile(childName = "圆圆")
        val radar0 = AiLearningProfiler.computeSkillRadar(store.state)
        store.recordDrawingSaved("draw_1.png", praise.title, praise.comment, today = day)
        store.recordMusicSession(3, today = day)
        val radar1 = AiLearningProfiler.computeSkillRadar(store.state)
        assertTrue(radar1.curiosity > radar0.curiosity)
        assertTrue(radar1.motor > radar0.motor)
        val diary = store.composeDailyDiary(day)
        assertTrue(diary.contains(praise.title) && diary.contains("音乐节拍屋"))

        // 4. V9.0 语音意图路由
        assertEquals(AppAction.OpenMagicDraw, VoiceIntentParser.parse("画画", emptyList(), false))
        assertEquals(AppAction.OpenRhythmBand, VoiceIntentParser.parse("敲鼓", emptyList(), false))
        assertEquals(AppAction.OpenRhythmBand, VoiceIntentParser.parse("去音乐节拍屋", emptyList(), false))
    }

    @Test
    fun v331SanitizeDisplayBookTitleRemovesRawPrefixes() {
        assertEquals(
            "海尼曼 GK 第一阶 Funny Things",
            AiPetBrain.sanitizeDisplayBookTitle("3--海尼曼 GK 第一阶 70节_3. Funny Things")
        )
        assertEquals(
            "At The Market",
            AiPetBrain.sanitizeDisplayBookTitle("01_At_The_Market")
        )
        assertEquals("", AiPetBrain.sanitizeDisplayBookTitle("   "))
    }
}
