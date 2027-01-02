package com.family.tuantuantv

import com.family.tuantuantv.ai.AiCurriculumEngine
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.DailySummary
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.library.BookAudioMode
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.library.BookSourceType
import com.family.tuantuantv.voice.VoiceIntentParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalTime

class LearningPlanGuidanceTest {

    private fun sampleBooks(): List<BookItem> = listOf(
        BookItem(
            id = "b_animal",
            title = "小猫去探险",
            category = "海尼曼全套",
            sourceType = BookSourceType.LOCAL,
            mediaType = BookMediaType.IMAGE_FOLDER,
            audioMode = BookAudioMode.SINGLE_TRACK,
            subCategory = "GK",
            themeHint = "animals"
        ),
        BookItem(
            id = "b_fruit",
            title = "甜甜大苹果",
            category = "RAZ",
            sourceType = BookSourceType.LOCAL,
            mediaType = BookMediaType.IMAGE_FOLDER,
            audioMode = BookAudioMode.SINGLE_TRACK,
            subCategory = "AA",
            themeHint = "fruits"
        ),
        BookItem(
            id = "b_sleep",
            title = "小熊晚安刷牙",
            category = "中文绘本",
            sourceType = BookSourceType.LOCAL,
            mediaType = BookMediaType.IMAGE_FOLDER,
            audioMode = BookAudioMode.SINGLE_TRACK,
            subCategory = "习惯",
            themeHint = "animals"
        )
    )

    @Test
    fun dailyPaceModesProduceExpectedLessonCountsAndParentTips() {
        val state = TuantuanState(childName = "圆圆")
        val books = sampleBooks()
        val monday = LocalDate.of(2026, 12, 14) // Monday
        val morning = LocalTime.of(9, 30)

        val light = AiCurriculumEngine.buildDailyPlan(
            state, AppConfig(dailyPlanPace = "light"), books, today = monday, nowTime = morning
        )
        val standard = AiCurriculumEngine.buildDailyPlan(
            state, AppConfig(dailyPlanPace = "standard"), books, today = monday, nowTime = morning
        )
        val deep = AiCurriculumEngine.buildDailyPlan(
            state, AppConfig(dailyPlanPace = "deep"), books, today = monday, nowTime = morning
        )

        assertEquals(3, light.lessons.size)
        assertEquals(15, light.totalMinutes)
        assertEquals(4, standard.lessons.size)
        assertEquals(25, standard.totalMinutes)
        assertEquals(5, deep.lessons.size)
        assertEquals(35, deep.totalMinutes)
        assertEquals("动物探险日", standard.themeTitle)
        assertEquals("上午活力档", standard.timePhaseLabel)
        assertTrue(deep.lessons.all { it.parentTip.isNotBlank() && it.voicePrompt.isNotBlank() && it.durationMinutes > 0 })
    }

    @Test
    fun eveningPhaseSwapsHighEnergySportForCalmLesson() {
        val state = TuantuanState(childName = "圆圆")
        val books = sampleBooks()
        val monday = LocalDate.of(2026, 12, 14)
        val evening = LocalTime.of(19, 40)

        val plan = AiCurriculumEngine.buildDailyPlan(
            state, AppConfig(aiFocusMode = "balanced", dailyPlanPace = "standard"),
            books, today = monday, nowTime = evening
        )

        assertEquals("傍晚温柔档", plan.timePhaseLabel)
        val third = plan.lessons[2]
        assertEquals(AiLessonType.PET_HABIT, third.type)
        assertEquals("睡前舒缓", third.badgeTag)
    }

    @Test
    fun balancedModeRemediatesWeakestRadarDimension() {
        // High language/motor/empathy/curiosity but very low focus -> should recommend LOGIC_MATH
        val lowFocusState = TuantuanState(
            childName = "圆圆",
            booksFinished = 10,
            gamesCompleted = 12,
            totalFeeds = 10,
            totalBaths = 10,
            totalVoiceChats = 15,
            themesPlayed = mutableSetOf("animals", "fruits", "vehicles", "colors", "numbers"),
            activeDays = 1,
            habitStreak = 0,
            eyeCareStars = 0,
            totalMathSolved = 0
        )
        val monday = LocalDate.of(2026, 12, 14)
        val plan = AiCurriculumEngine.buildDailyPlan(
            lowFocusState, AppConfig(aiFocusMode = "balanced"), sampleBooks(),
            today = monday, nowTime = LocalTime.of(10, 0)
        )
        assertEquals(AiLessonType.LOGIC_MATH, plan.lessons[2].type)
        assertTrue(plan.lessons[2].badgeTag.contains("专注"))
    }

    @Test
    fun weeklyRoadmapHasSevenDaysAndComputesStreak() {
        val wednesday = LocalDate.of(2026, 12, 16)
        val state = TuantuanState(childName = "圆圆").apply {
            dailyLogs["2026-12-14"] = DailySummary("2026-12-14", booksRead = mutableListOf("A", "A2"), flashcardsPracticed = 4, gamesCompleted = 1)
            dailyLogs["2026-12-15"] = DailySummary("2026-12-15", booksRead = mutableListOf("B", "B2"), flashcardsPracticed = 3, gamesCompleted = 1)
            dailyLogs["2026-12-16"] = DailySummary("2026-12-16", booksRead = mutableListOf("C"))
        }
        val plan = AiCurriculumEngine.buildDailyPlan(
            state, AppConfig(dailyPlanPace = "standard"), sampleBooks(),
            today = wednesday, nowTime = LocalTime.of(10, 0)
        )
        assertEquals(7, plan.weeklyPlan.size)
        assertEquals("done", plan.weeklyPlan[0].status)
        assertEquals("done", plan.weeklyPlan[1].status)
        assertEquals("today", plan.weeklyPlan[2].status)
        assertEquals("upcoming", plan.weeklyPlan[3].status)
        assertEquals(3, plan.streakDays)
        assertEquals(1, plan.nextLessonIndex) // Lesson 0 (book) done today, next is index 1
    }

    @Test
    fun guidedLearningCoordinatorProgressesThroughAllLessonsSafely() {
        val state = TuantuanState(childName = "圆圆")
        val plan = AiCurriculumEngine.buildDailyPlan(
            state, AppConfig(dailyPlanPace = "standard"), sampleBooks(),
            today = LocalDate.of(2026, 12, 14), nowTime = LocalTime.of(10, 0)
        )
        val coord = GuidedLearningCoordinator()

        val first = coord.startSession(plan)
        assertNotNull(first)
        assertTrue(coord.isActive)
        assertEquals(AiLessonType.BOOK_READ, first?.type)

        // Wrong lesson type does not trigger handoff
        assertNull(coord.markCurrentLessonCompleted(AiLessonType.FLASHCARD_DRILL, "圆圆"))

        // Completing Lesson 1 produces handoff to Lesson 2
        val h1 = coord.markCurrentLessonCompleted(AiLessonType.BOOK_READ, "圆圆")
        assertNotNull(h1)
        assertFalse(h1!!.allFinished)
        assertEquals(AiLessonType.FLASHCARD_DRILL, h1.nextLesson?.type)
        assertTrue(h1.celebrationSpeech.contains("圆圆"))

        // Duplicate completion of Lesson 1 is ignored
        assertNull(coord.markCurrentLessonCompleted(AiLessonType.BOOK_READ, "圆圆"))

        // Advance to Lesson 2 & complete
        val second = coord.advanceToNextLesson()
        assertEquals(AiLessonType.FLASHCARD_DRILL, second?.type)
        val h2 = coord.markCurrentLessonCompleted(AiLessonType.FLASHCARD_DRILL, "圆圆")
        assertNotNull(h2)
        assertFalse(h2!!.allFinished)

        // Advance to Lesson 3 & complete -> leads to Lesson 4
        val third = coord.advanceToNextLesson()
        assertNotNull(third)
        val h3 = coord.markCurrentLessonCompleted(third!!.type, "圆圆")
        assertNotNull(h3)
        assertFalse(h3!!.allFinished)
        assertNotNull(h3.nextLesson)

        // Advance to Lesson 4 & complete -> allFinished!
        val fourth = coord.advanceToNextLesson()
        assertNotNull(fourth)
        val h4 = coord.markCurrentLessonCompleted(fourth!!.type, "圆圆")
        assertNotNull(h4)
        assertTrue(h4!!.allFinished)
        assertNull(h4.nextLesson)

        // Final advance ends session cleanly
        assertNull(coord.advanceToNextLesson())
        assertFalse(coord.isActive)
    }

    @Test
    fun voiceIntentsRecognizeGuidedLearningCommands() {
        assertEquals(AppAction.StartGuidedPlan, VoiceIntentParser.parse("开始上课"))
        assertEquals(AppAction.StartGuidedPlan, VoiceIntentParser.parse("跟着团团学"))
        assertEquals(AppAction.NextGuidedLesson, VoiceIntentParser.parse("下一课"))
        assertEquals(AppAction.NextGuidedLesson, VoiceIntentParser.parse("继续上课"))
        assertEquals(AppAction.OpenAiCurriculum, VoiceIntentParser.parse("学习计划"))
        assertEquals(AppAction.OpenAiCurriculum, VoiceIntentParser.parse("看看本周计划"))
    }

    @Test
    fun v18FullVoiceDualEnsembleAndHomophoneCorrection() {
        // Default config is Full-Voice-First (menu gestures off)
        assertFalse(AppConfig().gestureControlEnabled)

        // 0.25s silence padding protects short-command edges
        val raw = FloatArray(1600) { 0.5f }
        val padded = com.family.tuantuantv.voice.VoiceAssistantEngine.padSpeechWithSilence(raw, 16000, 0.25f)
        assertEquals(1600 + 8000, padded.size)
        assertEquals(0f, padded[0], 1e-6f)
        assertEquals(0.5f, padded[4000], 1e-6f)
        assertEquals(0f, padded.last(), 1e-6f)

        // Dual model ensemble picks whichever transcript hits a real command intent, preserves bilingual English
        assertEquals(
            "打开海尼曼绘本馆",
            com.family.tuantuantv.voice.VoiceAssistantEngine.chooseBestDualTranscript("嗯嗯啊啊", "打开海尼曼绘本馆")
        )
        assertEquals(
            "开始上课",
            com.family.tuantuantv.voice.VoiceAssistantEngine.chooseBestDualTranscript("开始上课", "嗯你是啊")
        )
        assertEquals(
            "Apple 是红红的苹果",
            com.family.tuantuantv.voice.VoiceAssistantEngine.chooseBestDualTranscript("Apple 是红红的苹果", "爱头是红红的苹果")
        )

        // Homophone normalizer handles real far-field Mandarin variants + 1-char toddler replies
        assertEquals(AppAction.NextGuidedLesson, VoiceIntentParser.parse("下一刻"))
        assertEquals(AppAction.StartGuidedPlan, VoiceIntentParser.parse("开始上色"))
        assertEquals(AppAction.OpenLogicMath, VoiceIntentParser.parse("魔比思维"))
        assertEquals(AppAction.OpenBookShelf, VoiceIntentParser.parse("打开汇本馆"))
        assertEquals(AppAction.SelectIndex(2), VoiceIntentParser.parse("地二个"))
        assertEquals(AppAction.SelectHighlighted, VoiceIntentParser.parse("好"))
        assertEquals(AppAction.SelectHighlighted, VoiceIntentParser.parse("好啦"))
        assertTrue(com.family.tuantuantv.voice.VoiceAssistantEngine.isLoudMediaSafeKeyword("下一课"))
        assertTrue(com.family.tuantuantv.voice.VoiceAssistantEngine.isLoudMediaSafeKeyword("开始上课"))
    }

    @Test
    fun v19FutureLibraryFilterAndAudioListenAndSandwichPrompt() {
        val defaultCfg = AppConfig()
        assertTrue(defaultCfg.hideFutureLibrary)
        assertEquals(30, defaultCfg.sessionLimitMinutes)

        // 5-12yo over-age & print-only worksheets archived to Future Library
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("欧姆社学习漫画（科学版）PDF 42册", "", "漫画傅里叶解析"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("经典英语启蒙《老鼠记者 Geronimo Stilton》", "", "Book 01"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("少儿数学启蒙动画《数学荒岛历险记 (1-3季) 》", "", "第1集"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("海尼曼全版本", "海尼曼各种打印版（清晰度高）+ 音频", "01"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("海尼曼全版本", "海尼曼G2", "01"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("牛津树精讲课程-三位老师", "04. 牛津树1-9练习册", "L1"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("斑马AI课", "02 斑马语文", "斑马语文S3第1课"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("Raz(34.7Gb)", "RazPlus A-Z的PDF资料包", "Level_M_Book"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("海尼曼全版本", "海尼曼外教版+点读版+有声PDF", "001 The Little Red Hen", "海尼曼全版本\\G2 绘本PDF文档\\001.pdf"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("咸鱼点读包", "04.英语分级", "01大猫教参 预备级1"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("牛津树精讲课程-三位老师", "01. 牛津树绘本及1-9级PDF", "7-01 Red Planet", "Stage 7\\7-01.pdf"))
        assertTrue(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("咸鱼点读包", "04.英语分级", "A Visit to the Farm", "大猫\\7级 turquoise 22本\\a.pdf"))

        // Bare numeric NAS filenames (like Zebra S1 "1.mp4") enrich into readable titles
        val enriched = com.family.tuantuantv.library.BookPairingRules.cleanDisplayTitle(
            raw = "1",
            category = "斑马AI课",
            remotePath = "圆圆\\斑马AI课\\01.斑马思维\\【完结】斑马思维S1\\第02周\\1.mp4",
            subCategory = "01.斑马思维"
        )
        assertTrue(enriched.contains("斑马思维S1") && enriched.contains("第02周") && enriched.contains("第1集"))

        // 3yo core goldmine preserved
        assertFalse(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("Super Simple Songs 227首 MP3+MP4", "01 - 视频", "Bath Song", "", BookAudioMode.SINGLE_TRACK, BookMediaType.VIDEO))
        assertFalse(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("海尼曼全版本", "海尼曼CK唱读版动画120集", "01 At The Market", "", BookAudioMode.SINGLE_TRACK, BookMediaType.VIDEO))
        assertFalse(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("斑马AI课", "01.斑马思维", "斑马思维S1 认识数字", "", BookAudioMode.SINGLE_TRACK, BookMediaType.VIDEO))
        assertFalse(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("咸鱼点读包", "06.声律启蒙", "一东", "", BookAudioMode.PER_PAGE, BookMediaType.IMAGE_FOLDER))
        assertFalse(com.family.tuantuantv.library.BookPairingRules.isFutureOrPrintOnly("儿童绘本电子版9900套", "11、国内国外经典绘本", "你看起来好像很好吃"))

        // Audio-listen 4 channel filter + NAS song lesson in standard 4-lesson plan
        val nasSample = listOf(
            BookItem("s1", "Bath Song", "Super Simple Songs 227首 MP3+MP4", BookSourceType.SMB, BookMediaType.VIDEO, BookAudioMode.SINGLE_TRACK, remotePath = "sss/01.mp4"),
            BookItem("c1", "一东", "咸鱼点读包", BookSourceType.SMB, BookMediaType.VIDEO, BookAudioMode.SINGLE_TRACK, subCategory = "06.声律启蒙", remotePath = "sl/01.mp4"),
            BookItem("e1", "1. At The Market", "海尼曼全版本", BookSourceType.SMB, BookMediaType.VIDEO, BookAudioMode.SINGLE_TRACK, subCategory = "海尼曼CK唱读版动画120集", remotePath = "gk/01.mp4"),
            BookItem("m1", "斑马思维S1点数", "斑马AI课", BookSourceType.SMB, BookMediaType.VIDEO, BookAudioMode.SINGLE_TRACK, subCategory = "01.斑马思维", remotePath = "zb/s1.mp4"),
            BookItem("st1", "晚安小兔", "咸鱼点读包", BookSourceType.SMB, BookMediaType.VIDEO, BookAudioMode.SINGLE_TRACK, subCategory = "07.音频故事", remotePath = "st/01.mp4")
        )
        assertEquals("s1", com.family.tuantuantv.library.BookLibraryManager.filterListeningTracks(nasSample, "songs").first().id)
        assertEquals("c1", com.family.tuantuantv.library.BookLibraryManager.filterListeningTracks(nasSample, "classics").first().id)
        assertEquals("e1", com.family.tuantuantv.library.BookLibraryManager.filterListeningTracks(nasSample, "english_books").first().id)
        assertEquals("st1", com.family.tuantuantv.library.BookLibraryManager.filterListeningTracks(nasSample, "stories").first().id)

        // Voice intents for audio-listen
        assertEquals(AppAction.OpenAudioListen(null), VoiceIntentParser.parse("打开熏听台"))
        assertEquals(AppAction.OpenAudioListen("songs"), VoiceIntentParser.parse("我要听儿歌"))
        assertEquals(AppAction.OpenAudioListen("songs"), VoiceIntentParser.parse("英文儿歌"))
        assertEquals(AppAction.OpenAudioListen("classics"), VoiceIntentParser.parse("听声律启蒙"))
        assertEquals(AppAction.OpenAudioListen("classics"), VoiceIntentParser.parse("声律国学"))
        assertEquals(AppAction.OpenAudioListen("stories"), VoiceIntentParser.parse("睡前故事"))
        assertEquals(AppAction.OpenAudioListen("english_books"), VoiceIntentParser.parse("绘本磨耳朵"))
        assertEquals(AppAction.OpenAudioListen("songs"), VoiceIntentParser.parse("磨耳朵听歌"))
        assertEquals(AppAction.OpenAudioListen(null), VoiceIntentParser.parse("魔耳朵"))
        assertEquals(AppAction.NextPage, VoiceIntentParser.parse("下一首歌"))
        assertTrue(com.family.tuantuantv.voice.VoiceAssistantEngine.isLoudMediaSafeKeyword("下一首歌"))

        // Sandwich post-lesson prompt builder
        val pEn = com.family.tuantuantv.ui.PostLessonVoiceQuizDialog.buildPrompt(nasSample[2], "圆圆")
        assertTrue(pEn.title.contains("Market"))
        val pMath = com.family.tuantuantv.ui.PostLessonVoiceQuizDialog.buildPrompt(nasSample[3], "圆圆")
        assertTrue(pMath.badge.contains("思维"))
        val pClassic = com.family.tuantuantv.ui.PostLessonVoiceQuizDialog.buildPrompt(nasSample[1], "圆圆")
        assertTrue(pClassic.badge.contains("国学"))
    }

    @Test
    fun v20DoubaoSeedAsrProtocolAndHallucinationGuard() {
        val uncfg = AppConfig()
        assertFalse(com.family.tuantuantv.voice.DoubaoCloudAsrClient.isConfigured(uncfg))

        val keyCfg = AppConfig(cloudAsrEnabled = true, cloudAsrAuthMode = "api_key", cloudAsrApiKey = "test-doubao-key")
        assertTrue(com.family.tuantuantv.voice.DoubaoCloudAsrClient.isConfigured(keyCfg))
        val keyHdrs = com.family.tuantuantv.voice.DoubaoCloudAsrClient.buildAuthHeaders(keyCfg, "cid-1")
        assertEquals("test-doubao-key", keyHdrs["x-api-key"])
        assertEquals("volc.seedasr.sauc.duration", keyHdrs["X-Api-Resource-Id"])
        assertEquals("cid-1", keyHdrs["X-Api-Connect-Id"])

        val tokCfg = AppConfig(cloudAsrEnabled = true, cloudAsrAuthMode = "token", cloudAsrAppId = "app1", cloudAsrAccessToken = "tok1")
        assertTrue(com.family.tuantuantv.voice.DoubaoCloudAsrClient.isConfigured(tokCfg))
        val tokHdrs = com.family.tuantuantv.voice.DoubaoCloudAsrClient.buildAuthHeaders(tokCfg, "cid-2")
        assertEquals("app1", tokHdrs["X-Api-App-Key"])
        assertEquals("tok1", tokHdrs["X-Api-Access-Key"])

        // Binary SAUC v3 frame pack & server response unpack (gzip + negative sequence final frame)
        val reqPkt = com.family.tuantuantv.voice.DoubaoCloudAsrClient.buildFullClientRequestPacket("tv-1", 16000)
        assertTrue(reqPkt.size > 16)
        assertEquals(0x11.toByte(), reqPkt[0])

        val sampleJson = """{"result":{"text":"打开熏听台"}}""".toByteArray(Charsets.UTF_8)
        val gz = com.family.tuantuantv.voice.DoubaoCloudAsrClient.gzipCompress(sampleJson)
        val respBuf = java.nio.ByteBuffer.allocate(12 + gz.size).order(java.nio.ByteOrder.BIG_ENDIAN)
            .put(0x11.toByte())
            .put(0x93.toByte()) // FULL_SERVER_RESPONSE (0x9) | NEG_WITH_SEQUENCE (0x3)
            .put(0x11.toByte()) // JSON (0x1) | GZIP (0x1)
            .put(0x00.toByte())
            .putInt(-1)
            .putInt(gz.size)
            .put(gz)
            .array()
        val parsed = com.family.tuantuantv.voice.DoubaoCloudAsrClient.parseServerFrame(respBuf)
        assertNotNull(parsed)
        assertTrue(parsed!!.isLast)
        assertEquals("打开熏听台", com.family.tuantuantv.voice.DoubaoCloudAsrClient.extractTranscriptFromJson(parsed.payloadText))

        // Paraformer-only 2-char hallucination blocked when SenseVoice returns empty or filler
        assertEquals("", com.family.tuantuantv.voice.VoiceAssistantEngine.chooseBestDualTranscript("", "好的"))
        assertEquals("", com.family.tuantuantv.voice.VoiceAssistantEngine.chooseBestDualTranscript("嗯", "好的"))
        assertEquals("打开熏听台", com.family.tuantuantv.voice.VoiceAssistantEngine.chooseBestDualTranscript("", "打开熏听台"))

        // Homophones for 熏听台 & V20.1 pristine linear utterance normalization
        assertEquals(AppAction.OpenAudioListen(null), VoiceIntentParser.parse("打开新听台"))
        assertEquals(AppAction.OpenAudioListen(null), VoiceIntentParser.parse("打开星星台"))

        val loudRaw = floatArrayOf(0.50f, -0.25f, 0.10f)
        val normLoud = com.family.tuantuantv.voice.VoiceAssistantEngine.normalizeUtteranceLinear(loudRaw, targetPeak = 0.68f, maxGain = 12.0f)
        assertEquals(0.68f, normLoud[0], 0.01f)
        assertEquals(-0.34f, normLoud[1], 0.01f) // preserves exact linear waveform ratio (no tanh distortion!)

        // First-frame loud speech peak ceiling clamps immediately
        val clamped = com.family.tuantuantv.voice.VoiceAssistantEngine.computeFarFieldAgcGain(
            rawRms = 0.15f, noiseFloorRms = 0.0003f, prevGain = 18.0f, rawPeak = 0.50f
        )
        assertTrue("First-frame loud speech gain must stay under peak ceiling, got $clamped", clamped * 0.50f <= 0.74f)

        // V20.2 Cloud quota guard: nobody in front of TV -> block wake-free cloud ASR even with strong background speech!
        assertTrue(AppConfig().cloudAsrPresenceGateEnabled)
        val (allowNobody, reasonNobody) = com.family.tuantuantv.voice.VoiceAssistantEngine.shouldAllowWakeFreeAsr(
            presenceGateEnabled = true,
            visualPresenceRecent = false,
            gestureEnabled = false,
            wakeFreeMode = "voiceprint_visual",
            segStrongSpeech = true,
            inPromptReplyWindow = false
        )
        assertFalse(allowNobody)
        assertEquals("skip_no_person_quota_guard", reasonNobody)

        val (allowPresent, reasonPresent) = com.family.tuantuantv.voice.VoiceAssistantEngine.shouldAllowWakeFreeAsr(
            presenceGateEnabled = true,
            visualPresenceRecent = true,
            gestureEnabled = false,
            wakeFreeMode = "voiceprint_visual",
            segStrongSpeech = true,
            inPromptReplyWindow = false
        )
        assertTrue(allowPresent)
        assertEquals("pass_person_present", reasonPresent)
    }

    @Test
    fun v21InteractiveGuideCatalogAndVoiceIntentsCoverAll15Screens() {
        val allScreens = listOf(
            "TreehouseActivity", "AiCurriculumActivity", "BookShelfActivity", "BookReaderActivity",
            "AudioListenActivity", "FlashcardActivity", "LogicMathActivity", "SportHubActivity",
            "PopGameActivity", "PoseMimicGameActivity", "RedLightGameActivity", "RhythmBandActivity",
            "MagicDrawActivity", "CareActivity", "BedtimeDiaryActivity"
        )
        for (scr in allScreens) {
            val spec = com.family.tuantuantv.ui.InteractionGuideCatalog.forScreen(scr)
            assertEquals(scr, spec.screenKey)
            assertTrue("$scr should have >=3 voice chips", spec.quickVoiceChips.size >= 3)
            assertTrue("$scr should have toddlerCue", spec.toddlerCue.isNotBlank())
            assertTrue("$scr should have elderTip", spec.elderTip.isNotBlank())
            assertTrue("$scr should have remoteKeysHint", spec.remoteKeysHint.isNotBlank())
        }
        assertEquals(4, com.family.tuantuantv.ui.InteractionGuideCatalog.allGlobalVoiceSections().size)

        // Voice intents for guide, onboarding replay, and live-caught 熏香台 homophone
        assertEquals(AppAction.ShowHelpGuide(false), VoiceIntentParser.parse("打开玩法"))
        assertEquals(AppAction.ShowHelpGuide(false), VoiceIntentParser.parse("这个怎么玩"))
        assertEquals(AppAction.ShowHelpGuide(false), VoiceIntentParser.parse("我能说什么"))
        assertEquals(AppAction.ShowHelpGuide(true), VoiceIntentParser.parse("新手引导"))
        assertEquals(AppAction.ShowHelpGuide(true), VoiceIntentParser.parse("教我怎么玩"))
        assertEquals(AppAction.OpenAudioListen(null), VoiceIntentParser.parse("打开熏香台"))
    }

    @Test
    fun v22SmbStreamRangeDoubaoTtsAndSemanticReward() {
        // 1. SMB HTTP Range parser
        assertEquals(0L, com.family.tuantuantv.server.LanAdminServer.parseHttpRangeStart(null))
        assertEquals(1024L, com.family.tuantuantv.server.LanAdminServer.parseHttpRangeStart("bytes=1024-"))
        assertEquals(0L to 999L, com.family.tuantuantv.server.LanAdminServer.parseHttpRange(null, 1000L))
        assertEquals(100L to 199L, com.family.tuantuantv.server.LanAdminServer.parseHttpRange("bytes=100-199", 1000L))
        assertEquals(100L to 999L, com.family.tuantuantv.server.LanAdminServer.parseHttpRange("bytes=100-", 1000L))
        assertEquals(800L to 999L, com.family.tuantuantv.server.LanAdminServer.parseHttpRange("bytes=-200", 1000L))

        // 2. Doubao Online TTS key auto-reuse, auth headers, request JSON, NDJSON MP3 parser
        val reuseCfg = AppConfig(cloudAsrApiKey = "shared-volc-key", cloudTtsEnabled = true, cloudTtsApiKey = "")
        assertEquals("shared-volc-key", com.family.tuantuantv.voice.DoubaoCloudTtsClient.effectiveApiKey(reuseCfg))
        assertTrue(com.family.tuantuantv.voice.DoubaoCloudTtsClient.isConfigured(reuseCfg))
        val ttsHdrs = com.family.tuantuantv.voice.DoubaoCloudTtsClient.buildAuthHeaders(reuseCfg)
        assertEquals("shared-volc-key", ttsHdrs["x-api-key"])
        assertEquals("seed-tts-2.0", ttsHdrs["X-Api-Resource-Id"])

        val tokTtsCfg = AppConfig(
            cloudTtsEnabled = true,
            cloudTtsAuthMode = "token",
            cloudTtsAppId = "tts-app",
            cloudTtsAccessToken = "tts-tok",
            cloudTtsSpeaker = "zh_female_xiaohe_uranus_bigtts"
        )
        val tokHdrs = com.family.tuantuantv.voice.DoubaoCloudTtsClient.buildAuthHeaders(tokTtsCfg)
        assertEquals("tts-app", tokHdrs["X-Api-App-Id"])
        assertEquals("tts-tok", tokHdrs["X-Api-Access-Key"])
        val reqJson = com.family.tuantuantv.voice.DoubaoCloudTtsClient.buildRequestJson("你好圆圆", tokTtsCfg, 0.96f)
        assertTrue(reqJson.contains("zh_female_xiaohe_uranus_bigtts") && reqJson.contains("\"format\":\"mp3\""))

        val chunk1 = java.util.Base64.getEncoder().encodeToString("ID3test".toByteArray())
        val chunk2 = java.util.Base64.getEncoder().encodeToString("MP3DATA".toByteArray())
        val ndjson = """
            {"code":0,"message":"","data":"$chunk1"}
            {"code":0,"message":"","data":"$chunk2"}
            {"code":20000000,"message":"OK","data":null}
        """.trimIndent()
        val (bytes, err) = com.family.tuantuantv.voice.DoubaoCloudTtsClient.parseNdjsonAudioChunks(ndjson)
        assertEquals("", err)
        assertNotNull(bytes)
        assertEquals("ID3testMP3DATA", String(bytes!!, Charsets.UTF_8))

        val (errBytes, errMsg) = com.family.tuantuantv.voice.DoubaoCloudTtsClient.parseNdjsonAudioChunks(
            """{"code":40100001,"message":"invalid key","data":null}"""
        )
        assertNull(errBytes)
        assertTrue(errMsg.contains("40100001"))

        // 3. Semantic post-lesson reward speech & Favorites audio channel intent
        val sampleBook = BookItem("b1", "你看起来好像很好吃", "经典绘本", BookSourceType.SMB, BookMediaType.VIDEO, BookAudioMode.SINGLE_TRACK)
        val rDino = com.family.tuantuantv.ui.PostLessonVoiceQuizDialog.composeSemanticRewardSpeech("我最喜欢霸王龙", sampleBook, "圆圆", "默认")
        assertTrue(rDino.contains("霸王龙"))
        val rEn = com.family.tuantuantv.ui.PostLessonVoiceQuizDialog.composeSemanticRewardSpeech("Apple", sampleBook, "圆圆", "默认")
        assertTrue(rEn.contains("Apple"))
        val rCustom = com.family.tuantuantv.ui.PostLessonVoiceQuizDialog.composeSemanticRewardSpeech("云对雨雪对风", sampleBook, "圆圆", "默认")
        assertTrue(rCustom.contains("云对雨雪对风"))
        assertEquals(AppAction.OpenAudioListen("favorites"), VoiceIntentParser.parse("打开圆圆最爱"))
        assertEquals(AppAction.OpenAudioListen("favorites"), VoiceIntentParser.parse("最爱频道"))
    }

    @Test
    fun v23GeminiInteractionsProtocolProxyAndFuzzyIntentGuard() {
        // 1. Custom reverse-proxy Base URL normalization
        assertEquals(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            com.family.tuantuantv.ai.GeminiInteractionsClient.resolveEndpointUrl("")
        )
        assertEquals(
            "http://192.168.1.189:8848/v1beta/interactions",
            com.family.tuantuantv.ai.GeminiInteractionsClient.resolveEndpointUrl("http://192.168.1.189:8848/")
        )
        assertEquals(
            "https://proxy.example.com/v1beta/interactions",
            com.family.tuantuantv.ai.GeminiInteractionsClient.resolveEndpointUrl("https://proxy.example.com/v1beta")
        )
        assertEquals(
            "https://proxy.example.com/v1beta/interactions",
            com.family.tuantuantv.ai.GeminiInteractionsClient.resolveEndpointUrl("https://proxy.example.com/v1beta/interactions")
        )

        // 2. Text + previous_interaction_id & multimodal image request payloads
        val textReq = com.family.tuantuantv.ai.GeminiInteractionsClient.buildRequestJson(
            modelRaw = "gemini-4-hydrogen",
            inputText = "为什么天空是蓝色的？",
            systemInstruction = "你是小猫团团",
            previousInteractionId = "int_prev_123"
        )
        assertTrue(textReq.contains("\"model\":\"gemini-4-hydrogen\""))
        assertTrue(textReq.contains("\"previous_interaction_id\":\"int_prev_123\""))
        assertTrue(textReq.contains("\"system_instruction\":\"你是小猫团团\""))

        val visionReq = com.family.tuantuantv.ai.GeminiInteractionsClient.buildRequestJson(
            modelRaw = "gemini-4-hydrogen",
            inputText = "夸夸这幅画",
            imageBase64 = "AAAA"
        )
        assertTrue(visionReq.contains("\"type\":\"image\"") && visionReq.contains("\"mime_type\":\"image/jpeg\""))

        // 3. Parse REAL live gemini-4-hydrogen steps[] (skip thought, extract model_output.content[].text) + outputs[] fallback
        val liveStepsJson = """{"id":"v1_live_1","steps":[{"type":"thought","signature":"abc"},{"type":"model_output","content":[{"type":"text","text":"喵呜，图里有一只大熊熊！"}]}]}"""
        val parsedLive = com.family.tuantuantv.ai.GeminiInteractionsClient.parseInteractionResponse(liveStepsJson, 4489L)
        assertTrue(parsedLive.ok)
        assertEquals("v1_live_1", parsedLive.interactionId)
        assertEquals("喵呜，图里有一只大熊熊！", parsedLive.text)

        val respJson = """{"id":"int_999","outputs":[{"type":"text","text":"喵呜～天空蓝蓝的真漂亮！"}]}"""
        val parsed = com.family.tuantuantv.ai.GeminiInteractionsClient.parseInteractionResponse(respJson, 320L)
        assertTrue(parsed.ok)
        assertEquals("int_999", parsed.interactionId)
        assertEquals("喵呜～天空蓝蓝的真漂亮！", parsed.text)

        // 4. Strict quota guard for fuzzy intent fallback (blocks empty-room chatter)
        assertFalse(com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTryFuzzyIntent("今天晚饭吃什么好呢", activeSession = false, personPresent = false))
        assertFalse(com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTryFuzzyIntent("今天晚饭吃什么好呢", activeSession = false, personPresent = true))
        assertTrue(com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTryFuzzyIntent("放点轻音乐哄圆圆睡觉", activeSession = false, personPresent = true))
        assertTrue(com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTryFuzzyIntent("刚才那本小熊在哪", activeSession = true, personPresent = false))

        // 5. Structured JSON fuzzy intent parser
        assertEquals(
            AppAction.OpenAudioListen("stories"),
            com.family.tuantuantv.ai.GeminiInteractionsClient.parseFuzzyIntentJson("""{"action":"listen","channel":"stories","query":""}""")
        )
        assertEquals(
            AppAction.OpenBookByQuery("小熊逛超市"),
            com.family.tuantuantv.ai.GeminiInteractionsClient.parseFuzzyIntentJson("""```json
{"action":"book","channel":"","query":"小熊逛超市"}
```""")
        )
        assertNull(com.family.tuantuantv.ai.GeminiInteractionsClient.parseFuzzyIntentJson("""{"action":"none"}"""))
    }

    @Test
    fun v24LiveBugRegressionsHomophonesLoudMediaAndCleanNames() {
        // 1. Live-caught homophone "打开轩听台" -> OpenAudioListen
        assertEquals(AppAction.OpenAudioListen(null), VoiceIntentParser.parse("打开轩听台"))
        assertEquals(AppAction.OpenAudioListen(null), VoiceIntentParser.parse("宣听台"))

        // 2. Bare 2-char "返回" removed from loud-media KWS whitelist (prevents video audio kicking user out!), while "回首页" remains safe
        assertFalse(com.family.tuantuantv.voice.VoiceAssistantEngine.isLoudMediaSafeKeyword("返回"))
        assertTrue(com.family.tuantuantv.voice.VoiceAssistantEngine.isLoudMediaSafeKeyword("回首页"))
        assertTrue(com.family.tuantuantv.voice.VoiceAssistantEngine.isLoudMediaSafeKeyword("你好团团"))
        assertTrue(com.family.tuantuantv.voice.VoiceAssistantEngine.isLoudMediaSafeKeyword("下一集"))

        // 3. Raw folder name cleaned for TV bookshelf display
        assertEquals("点读绘本宝库", com.family.tuantuantv.library.BookPairingRules.cleanSeriesName("咸鱼点读包"))
    }
}
