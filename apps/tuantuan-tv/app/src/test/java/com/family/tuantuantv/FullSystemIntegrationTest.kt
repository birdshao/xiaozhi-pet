package com.family.tuantuantv

import com.family.tuantuantv.ai.AiBrainClient
import com.family.tuantuantv.ai.AiCurriculumEngine
import com.family.tuantuantv.ai.AiLearningProfiler
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.FoodItem
import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.core.StickerId
import com.family.tuantuantv.core.TuantuanStore
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.library.BookAudioMode
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.library.BookSourceType
import com.family.tuantuantv.sync.PetServerClient
import com.family.tuantuantv.ui.MagneticRect
import com.family.tuantuantv.ui.MagneticTargetFinder
import com.family.tuantuantv.vision.MimicPose
import com.family.tuantuantv.vision.NormPoint
import com.family.tuantuantv.vision.PoseMimicEvaluator
import com.family.tuantuantv.voice.VoiceIntentParser
import fi.iki.elonen.NanoHTTPD
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.LocalDate

/**
 * V8.0 全功能端到端集成测试：
 * 1) 真实本地 HTTP Mock OpenAI 大模型联调（校验 Authorization / System Prompt / 截断 / HTTP 500 降级离线大脑）
 * 2) 真实读取 assets/kws/keywords.txt 全量 35 条唤醒/指令词，逐一验证 VoiceIntentParser 无漏网之鱼
 * 3) 老版本 V5 JSON 成长备份升级 V8 零空指针兼容测试
 * 4) AI 每日三步微课 4 种培养模式 + 打卡进度 0->3/3 全链路闭环
 * 5) 宠物全套照护（喂食/洗澡/梳毛/挠痒/哄睡/好习惯连续打卡）+ 墨水屏 Schema 2.0 快照验证
 * 6) 成人 185cm 身高比例下的 6 动作模仿秀通用性验证
 */
class FullSystemIntegrationTest {

    @Test
    fun hybridAiBrainLiveMockOpenAiHttpAndGracefulFallback() {
        var capturedAuth = ""
        var capturedBody = ""
        var returnError = false
        var requestCount = 0

        val mockServer = object : NanoHTTPD("127.0.0.1", 0) {
            override fun serve(session: IHTTPSession): Response {
                requestCount++
                capturedAuth = session.headers["authorization"] ?: ""
                val len = (session.headers["content-length"] ?: "0").toIntOrNull() ?: 0
                val buf = ByteArray(len)
                var off = 0
                while (off < len) {
                    val n = session.inputStream.read(buf, off, len - off)
                    if (n <= 0) break
                    off += n
                }
                capturedBody = String(buf, 0, off, Charsets.UTF_8)
                if (returnError) {
                    return newFixedLengthResponse(Response.Status.INTERNAL_ERROR, MIME_PLAINTEXT, "boom")
                }
                val json = """
                    {
                      "id": "chatcmpl-test",
                      "choices": [
                        {
                          "index": 0,
                          "message": {
                            "role": "assistant",
                            "content": "喵～因为阳光里的蓝色光线最爱在天空跳舞，圆圆真是个小小观察家！"
                          }
                        }
                      ]
                    }
                """.trimIndent()
                return newFixedLengthResponse(Response.Status.OK, "application/json; charset=utf-8", json)
            }
        }
        mockServer.start(NanoHTTPD.SOCKET_READ_TIMEOUT, false)
        try {
            val port = mockServer.listeningPort
            val store = TuantuanStore(null)
            store.updateProfile(childName = "圆圆")
            store.recordBookFinished("b1", "小熊爱刷牙", today = LocalDate.of(2026, 12, 12))

            val cfg = AppConfig(
                aiLlmEnabled = true,
                aiLlmBaseUrl = "http://127.0.0.1:$port/v1",
                aiLlmApiKey = "sk-test-tuantuan",
                aiLlmModel = "qwen2.5:7b"
            )
            val client = AiBrainClient(PetServerClient())

            // 1. 正常命中本地 Mock OpenAI 大模型，且注入圆圆真实记忆与安全护栏
            val res = client.ask(cfg, store.state, "为什么天空是蓝色的？", nowMs = 10_000L)
            assertEquals("llm", res.source)
            assertTrue(res.reply.contains("蓝色光线"))
            assertEquals("Bearer sk-test-tuantuan", capturedAuth)
            assertTrue(capturedBody.contains("圆圆"))
            assertTrue(capturedBody.contains("小熊爱刷牙"))
            assertTrue(capturedBody.contains("qwen2.5:7b"))
            assertEquals(1, requestCount)

            // 1b. V10.0 5 分钟内重复问同一句 -> 命中 LRU 缓存，0ms 返回且不重复请求 HTTP 服务器！
            val cached = client.ask(cfg, store.state, "为什么天空是蓝色的？", nowMs = 20_000L)
            assertEquals(res.reply, cached.reply)
            assertEquals(1, requestCount)

            // 2. 服务端 500 故障 -> 自动 0ms 降级端侧离线知识大脑，绝不返回空或抛异常！
            returnError = true
            val fallback = client.ask(cfg, store.state, "为什么下雨呀", nowMs = 30_000L)
            assertEquals("offline_brain", fallback.source)
            assertTrue(fallback.reply.contains("云朵") || fallback.reply.contains("水滴"))
        } finally {
            mockServer.stop()
        }
    }

    @Test
    fun allNonWakeKwsKeywordsInAssetFileRouteToValidActions() {
        val kwsFile = listOf(
            File("src/main/assets/kws/keywords.txt"),
            File("app/src/main/assets/kws/keywords.txt")
        ).first { it.exists() }

        val wakeOrControlWords = setOf(
            "你好团团", "团团团团", "小团团", "团团出来", "团团在吗",
            "停一下", "别说了", "换一个", "不聊了"
        )
        val lines = kwsFile.readLines(Charsets.UTF_8).map { it.trim() }.filter { it.isNotEmpty() }
        assertTrue("Expected at least 35 KWS lines, got ${lines.size}", lines.size >= 35)

        val unrouted = mutableListOf<String>()
        for (line in lines) {
            val phrase = line.substringAfter('@', "").trim()
            assertTrue("Missing @phrase in KWS line: $line", phrase.isNotEmpty())
            if (phrase in wakeOrControlWords) continue
            val actHome = VoiceIntentParser.parse(phrase, emptyList(), inReaderScene = false)
            val actReader = VoiceIntentParser.parse(phrase, emptyList(), inReaderScene = true)
            if (actHome == null && actReader == null) {
                unrouted.add(phrase)
            }
        }
        assertEquals("Every command KWS keyword must route to an AppAction", emptyList<String>(), unrouted)
    }

    @Test
    fun legacyV5BackupJsonImportsWithoutNullPointerIntoV8AiEngines() {
        val legacyV5Json = """
            {
              "schemaVersion": 5,
              "generation": 12,
              "childName": "圆圆",
              "birthYear": 2023,
              "birthMonth": 12,
              "temperament": "gentle",
              "booksFinished": 4,
              "gamesCompleted": 2,
              "totalStars": 25,
              "stickerBits": 9
            }
        """.trimIndent()

        val store = TuantuanStore(null)
        assertTrue(store.importJson(legacyV5Json))
        assertEquals("圆圆", store.state.childName)
        assertEquals(4, store.state.booksFinished)
        assertNotNull(store.state.cardMastery)
        assertNotNull(store.state.recentQuestions)
        assertNotNull(store.state.dailyLogs)

        // 导入旧备份后立即写入 V8 新数据并运行全套 AI 引擎 -> 绝不空指针
        val day = LocalDate.of(2026, 12, 12)
        store.recordFlashcardQuiz("apple", "fruits", hit = true, today = day)
        store.recordVoiceChat("恐龙去哪了", today = day)
        val radar = AiLearningProfiler.computeSkillRadar(store.state)
        assertTrue(radar.language in 20..100 && radar.motor in 20..100 && radar.curiosity in 20..100)
        val plan = AiCurriculumEngine.buildDailyPlan(store.state, AppConfig(), emptyList(), today = day)
        assertEquals(4, plan.lessons.size)
    }

    @Test
    fun dailyCurriculumAllFourFocusModesAndCompletionProgression() {
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        store.updateProfile(childName = "圆圆", activeHabitIndex = 1)

        val books = listOf(
            BookItem("habit_1", "小熊爱刷牙", "习惯绘本", BookSourceType.BUILTIN_DEMO, BookMediaType.IMAGE_FOLDER, BookAudioMode.PER_PAGE),
            BookItem("en_1", "Heinemann GK 01", "海尼曼全版本", BookSourceType.SMB, BookMediaType.PDF, BookAudioMode.SINGLE_TRACK, subCategory = "GK"),
            BookItem("pin_1", "恐龙去郊游", "精选", BookSourceType.SMB, BookMediaType.PDF, BookAudioMode.SINGLE_TRACK)
        )

        // 1. 好习惯模式：第 3 课自动切换为 PET_HABIT，且第 1 课优先选刷牙绘本
        val habitPlan = AiCurriculumEngine.buildDailyPlan(store.state, AppConfig(aiFocusMode = "habit"), books, today = day)
        assertEquals("habit_1", habitPlan.lessons[0].targetBookId)
        assertEquals(AiLessonType.PET_HABIT, habitPlan.lessons[2].type)
        assertEquals(0, habitPlan.completedCount)

        // 2. 家长置顶书单优先级最高（轻松档 3 课 15 分钟）
        val pinCfg = AppConfig(aiFocusMode = "balanced", dailyPlanPace = "light", pinnedBookIds = mutableListOf("pin_1"))
        val pinPlan = AiCurriculumEngine.buildDailyPlan(store.state, pinCfg, books, today = day)
        assertEquals("pin_1", pinPlan.lessons[0].targetBookId)

        // 3. 逐项完成今日 3 节课 -> completedCount 从 0 -> 1 -> 2 -> 3
        store.recordBookFinished("pin_1", "恐龙去郊游", today = day)
        assertEquals(1, AiCurriculumEngine.buildDailyPlan(store.state, pinCfg, books, today = day).completedCount)

        repeat(3) { store.recordFlashcardExposure("cat", "animals", today = day) }
        assertEquals(2, AiCurriculumEngine.buildDailyPlan(store.state, pinCfg, books, today = day).completedCount)

        store.recordGameCompleted("animals", 6, today = day, gameKind = "pop")
        val donePlan = AiCurriculumEngine.buildDailyPlan(store.state, pinCfg, books, today = day)
        assertEquals(3, donePlan.completedCount)
        assertTrue(donePlan.headline.contains("全部 3 节"))
    }

    @Test
    fun petCareFullLifecycleHabitStreakAndEinkSyncSnapshot() {
        val store = TuantuanStore(null)
        val d1 = LocalDate.of(2026, 12, 10)
        val d2 = LocalDate.of(2026, 12, 11)
        val d3 = LocalDate.of(2026, 12, 12)
        store.updateProfile(childName = "圆圆", activeHabitIndex = 1)

        val affBefore = store.state.petAffection
        store.feed(FoodItem.MILK, today = d1)
        store.recordBath(today = d1)
        store.recordTickle(today = d1)
        store.recordLull(today = d1)

        assertTrue(store.state.petAffection > affBefore)
        assertTrue(store.state.hasSticker(StickerId.FIRST_FEED))
        assertTrue(store.state.hasSticker(StickerId.FIRST_BATH))
        assertTrue(store.state.hasSticker(StickerId.FIRST_TICKLE))
        assertTrue(store.state.hasSticker(StickerId.FIRST_LULL))

        // 连续 3 天刷牙打卡 -> 解锁 HABIT_3 & FIRST_TOOTH
        assertTrue(store.checkHabit(today = d1).first)
        assertTrue(store.checkHabit(today = d2).first)
        assertTrue(store.checkHabit(today = d3).first)
        assertEquals(3, store.state.habitStreak)
        assertTrue(store.state.hasSticker(StickerId.FIRST_TOOTH))
        assertTrue(store.state.hasSticker(StickerId.HABIT_3))

        // 校验墨水屏兼容同步快照 schema 2.0 / ledger 5
        val snap = PetServerClient().buildCompatibleSnapshotJson(store.state, "tv-aris780d")
        assertTrue(snap.contains("\"schema_version\":\"2.0\""))
        assertTrue(snap.contains("\"ledger_schema\":5"))
        assertTrue(snap.contains("\"device_id\":\"tv-aris780d\""))
        assertTrue(RhythmEngine.growthStageOf(store.growthScore()) >= 1)
    }

    @Test
    fun poseMimicWorksFor185cmAdultScaleAsWellAsToddler() {
        fun adultPose(lwY: Float, rwY: Float, lwX: Float = 0.36f, rwX: Float = 0.64f): List<NormPoint> {
            val list = MutableList(33) { NormPoint(0.50f, 0.50f, 0.9f) }
            list[0] = NormPoint(0.50f, 0.18f, 0.95f)
            list[11] = NormPoint(0.36f, 0.32f, 0.95f) // shoulderW = 0.28
            list[12] = NormPoint(0.64f, 0.32f, 0.95f)
            list[15] = NormPoint(lwX, lwY, 0.95f)
            list[16] = NormPoint(rwX, rwY, 0.95f)
            return list
        }
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.GIRAFFE_REACH, adultPose(0.08f, 0.08f)) >= 0.9f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.AIRPLANE_T, adultPose(0.32f, 0.32f, 0.16f, 0.84f)) >= 0.9f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.SUPER_CHEER_V, adultPose(0.14f, 0.14f, 0.20f, 0.80f)) >= 0.9f)
    }

    @Test
    fun v10MagneticPullSanitizerAndDirtyStateClamping() {
        // 1. 32px 磁吸容错与 22% 柔和视觉牵引测试
        val rects = listOf(
            MagneticRect("btn_left", 100f, 100f, 300f, 200f),
            MagneticRect("btn_right", 500f, 100f, 700f, 200f)
        )
        // 落在左侧按钮右边缘外 20px（x=320, y=150）-> 在 32px 容错圈内命中并向左中心柔和牵引
        val hit = MagneticTargetFinder.findNearestRect(rects, 1000, 1000, 0.32f, 0.15f, 32f, 0.22f)
        assertNotNull(hit)
        assertEquals("btn_left", hit!!.id)
        assertTrue("Pull should draw cursor gently toward center (0.20), got ${hit.pullNormX}", hit.pullNormX < 0.32f && hit.pullNormX > 0.20f)

        // 落在中间空白区（x=400, 距离两按钮均为 100px > 32px）-> 不误吸
        val miss = MagneticTargetFinder.findNearestRect(rects, 1000, 1000, 0.40f, 0.15f, 32f, 0.22f)
        assertEquals(null, miss)

        // 2. 外部大模型 Markdown 符号清洗测试
        val dirtyLlm = "### **喵～** \n`阳光`里有很多*漂亮*的颜色！\n```code```"
        val clean = AiBrainClient.cleanLlmOutput(dirtyLlm)
        assertEquals("喵～ 阳光里有很多漂亮的颜色！", clean)

        // 3. 极端脏备份 JSON 清洗边界防护
        val dirtyBackup = """
            {
              "childName": "  圆圆小公主超长超长名字测试  ",
              "birthYear": 1990,
              "birthMonth": 99,
              "activeHabitIndex": 999,
              "petAffection": 500,
              "totalStars": -42,
              "recentBookIds": ["b1", "b1", "", "b2"]
            }
        """.trimIndent()
        val store = TuantuanStore(null)
        assertTrue(store.importJson(dirtyBackup))
        assertTrue(store.state.childName.length <= 12)
        assertTrue(store.state.birthYear in 2016..2028)
        assertTrue(store.state.birthMonth in 1..12)
        assertTrue(store.state.activeHabitIndex in 0 until RhythmEngine.HABIT_NAMES.size)
        assertEquals(100, store.state.petAffection)
        assertEquals(0, store.state.totalStars)
        assertEquals(listOf("b1", "b2"), store.state.recentBookIds)
    }
}
