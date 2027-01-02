package com.family.tuantuantv.sync

import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.CardMastery
import com.family.tuantuantv.core.TuantuanStore
import com.family.tuantuantv.data.AppConfig
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TuantuanHubClientTest {

    @Test
    fun parseBrainReplyHandlesValidJson() {
        val parsed = TuantuanHubClient.parseBrainReply(
            """{"ok":true,"reply":"喵～我记得你刚才喂了我小鱼！","source":"ct108_gemini","revision":12}"""
        )
        assertNotNull(parsed)
        assertTrue(parsed!!.ok)
        assertEquals("ct108_gemini", parsed.source)
        assertEquals(12L, parsed.revision)
        assertTrue(parsed.reply.contains("小鱼"))
    }

    @Test
    fun parseSseBlockParsesIdEventAndData() {
        val msg = TuantuanHubClient.parseSseBlock(
            ": comment\nid: 42\nevent: remote.key\ndata: {\"key\":\"NEXT\"}"
        )
        assertNotNull(msg)
        assertEquals("42", msg!!.id)
        assertEquals("remote.key", msg.event)
        assertEquals("""{"key":"NEXT"}""", msg.dataJson)
    }

    @Test
    fun maskAndResolveSecretsPreserveValues() {
        val cfg = AppConfig(
            smbPassword = "smb-secret",
            petDeviceToken = "t".repeat(40),
            aiLlmApiKey = "llm-secret",
            cloudAsrApiKey = "asr-secret",
            cloudAsrAccessToken = "asr-tok",
            cloudTtsApiKey = "tts-secret",
            cloudTtsAccessToken = "tts-tok",
            geminiApiKey = "gem-secret"
        )
        val masked = TuantuanHubClient.maskConfigSecrets(cfg)
        assertEquals("***", masked.smbPassword)
        assertEquals("***", masked.petDeviceToken)
        assertEquals("***", masked.aiLlmApiKey)
        assertEquals("***", masked.cloudAsrApiKey)
        assertEquals("***", masked.cloudAsrAccessToken)
        assertEquals("***", masked.cloudTtsApiKey)
        assertEquals("***", masked.cloudTtsAccessToken)
        assertEquals("***", masked.geminiApiKey)

        // Saving back "***" keeps existing secrets untouched
        assertEquals("gem-secret", TuantuanHubClient.resolveSecretUpdate("***", "gem-secret"))
        assertEquals("new-key", TuantuanHubClient.resolveSecretUpdate(" new-key ", "gem-secret"))
        assertEquals("gem-secret", TuantuanHubClient.resolveSecretUpdate(null, "gem-secret"))
        assertEquals("", TuantuanHubClient.resolveSecretUpdate("", "gem-secret"))
    }

    @Test
    fun mapRemoteAndLaunchActions() {
        assertEquals(AppAction.NextPage, TuantuanHubClient.mapRemoteKeyToAction("next"))
        assertEquals(AppAction.NavigateBack, TuantuanHubClient.mapRemoteKeyToAction("BACK"))
        assertEquals(AppAction.TogglePause, TuantuanHubClient.mapRemoteKeyToAction("PAUSE"))
        assertEquals(AppAction.SelectHighlighted, TuantuanHubClient.mapRemoteKeyToAction("CONFIRM"))
        assertEquals(null, TuantuanHubClient.mapRemoteKeyToAction("UNKNOWN"))

        assertEquals(AppAction.OpenMagicDraw, TuantuanHubClient.mapTvLaunchAction("OpenMagicDraw"))
        assertEquals(AppAction.OpenSportHub, TuantuanHubClient.mapTvLaunchAction("OpenSportHub"))
        assertEquals(AppAction.OpenBookShelf, TuantuanHubClient.mapTvLaunchAction("OpenBookShelf"))
        assertEquals(null, TuantuanHubClient.mapTvLaunchAction("InvalidAction"))
    }

    @Test
    fun parsePolicyUpdateHandlesValidPartialAndInvalidJson() {
        val full = TuantuanHubClient.parsePolicyUpdate(
            """{"session_limit_min":25,"extra_granted_min":10,"eye_care_enabled":false}"""
        )
        assertNotNull(full)
        assertEquals(25, full!!.sessionLimitMinutes)
        assertEquals(10, full.extraGrantedMinutes)
        assertEquals(false, full.eyeCareEnabled)

        val partial = TuantuanHubClient.parsePolicyUpdate("""{"extra_granted_min":15}""")
        assertNotNull(partial)
        assertEquals(null, partial!!.sessionLimitMinutes)
        assertEquals(15, partial.extraGrantedMinutes)
        assertEquals(null, partial.eyeCareEnabled)

        assertEquals(null, TuantuanHubClient.parsePolicyUpdate(""))
        assertEquals(null, TuantuanHubClient.parsePolicyUpdate("not-json"))
        assertEquals(null, TuantuanHubClient.parsePolicyUpdate("""{"unrelated":1}"""))
    }

    @Test
    fun sanitizeBookIdAndMergeMastery() {
        assertEquals("moon_book_1", TuantuanHubClient.sanitizeBookId("Moon Book 1!"))
        val cnId = TuantuanHubClient.sanitizeBookId("月亮晚安")
        assertTrue(cnId.startsWith("b_") && cnId.length == 12)
        assertEquals(cnId, TuantuanHubClient.sanitizeBookId("月亮晚安"))

        val local = mapOf(
            "en_apple" to CardMastery("en_apple", "fruit", seenCount = 2, quizHits = 1, quizMisses = 0, masteryScore = 40, lastSeenDate = "2026-12-20", nextReviewDate = "2026-12-22")
        )
        val remote = listOf(
            mapOf(
                "card_id" to "en_apple",
                "theme" to "fruit",
                "seen_count" to 5,
                "quiz_hits" to 3,
                "quiz_misses" to 1,
                "mastery_score" to 85,
                "last_seen_date" to "2026-12-23",
                "next_review_date" to "2026-12-30"
            ),
            mapOf(
                "card_id" to "en_cat",
                "theme" to "animal",
                "seen_count" to 1,
                "mastery_score" to 20,
                "last_seen_date" to "2026-12-23",
                "next_review_date" to "2026-12-24"
            )
        )
        val merged = TuantuanHubClient.mergeMasteryFromHub(local, remote)
        assertEquals(2, merged.size)
        val apple = merged.first { it.cardId == "en_apple" }
        assertEquals(5, apple.seenCount)
        assertEquals(3, apple.quizHits)
        assertEquals(85, apple.masteryScore)
        assertEquals("2026-12-30", apple.nextReviewDate)
    }

    @Test
    fun parseAndMergeCanonicalStateMonotonicAndGalleryResult() {
        val parsed = TuantuanHubClient.parseCanonicalState(
            """{"state":{"revision":9,"child_name":"圆圆","total_stars":120,"books_finished":8,"games_completed":6,"total_feeds":11,"stickers_mask":12,"outfit":{"head":2,"neck":1,"face":0,"bed":0,"lamp":0},"updated_by_terminal":"board_565"}}"""
        )
        assertNotNull(parsed)
        assertEquals(9L, parsed!!.revision)
        assertEquals(120, parsed.totalStars)
        assertEquals(2, parsed.head)

        val tmp = File.createTempFile("tuantuan_merge_test", ".json")
        tmp.deleteOnExit()
        val store = TuantuanStore(tmp)
        store.state.totalStars = 150
        store.state.stickerBits = 1L
        assertTrue(store.needsBootstrapSeed(parsed))
        assertTrue(store.mergeCanonicalState(parsed))
        // Monotonic max: stars stays 150 (never regresses to 120), books rises to 8, stickers union = 13
        assertEquals(150, store.state.totalStars)
        assertEquals(8, store.state.booksFinished)
        assertEquals(13L, store.state.stickerBits)
        assertEquals(2, store.state.worn.head)

        val gal = TuantuanHubClient.parseGalleryUploadResult(
            """{"ok":true,"item_id":"g_123_abcd","title":"彩虹猫","ai_comment":"真漂亮呀！","image_url":"/v1/gallery/g_123_abcd/image"}"""
        )
        assertNotNull(gal)
        assertEquals("g_123_abcd", gal!!.itemId)
        assertEquals("真漂亮呀！", gal.aiComment)

        val taskRes = TuantuanHubClient.parseBrainTaskResult(
            """{"ok":true,"task_kind":"fuzzy_intent","json":{"action":"draw","channel":"","query":""},"source":"ct108_gemini"}"""
        )
        assertNotNull(taskRes)
        assertTrue(taskRes!!.ok)
        assertEquals("draw", taskRes.jsonMap?.get("action"))

        val fired = mutableListOf<String>()
        store.onPetEvent = { kind, _ -> fired.add(kind) }
        store.recordMathSolved()
        store.recordMusicSession(1)
        store.recordBookPage("b1", "月亮", 2, 5)
        assertTrue(fired.contains("GAME_DONE"))
        assertTrue(fired.contains("BOOK_PAGE"))

        val agAudio = TuantuanHubClient.parseAgentAction(
            """{"action":"enter_audio_only","spoken":"闭眼听故事吧","reason":"护眼"}"""
        )
        assertNotNull(agAudio)
        assertEquals("enter_audio_only", agAudio!!.action)
        assertEquals("闭眼听故事吧", agAudio.spoken)
        val agSleep = TuantuanHubClient.parseAgentAction(
            """{"action":"bedtime_sleep","spoken":"晚安啦","book_id":"demo_tts_moon"}"""
        )
        assertNotNull(agSleep)
        assertEquals("bedtime_sleep", agSleep!!.action)
        assertEquals("demo_tts_moon", agSleep.bookId)
        assertEquals(AppAction.OpenAudioListen(), TuantuanHubClient.mapTvLaunchAction("OpenAudioListen"))
        assertEquals(AppAction.GoSleepDiary, TuantuanHubClient.mapTvLaunchAction("OpenBedtimeDiary"))
        assertEquals(AppAction.OpenTreasureHunt, TuantuanHubClient.mapTvLaunchAction("OpenTreasureHunt"))

        val pbook = TuantuanHubClient.parseProgressiveBook(
            """{"book_id":"ai_1_abc","title":"小猫找月亮","status":"generating","page_count":4,"ready_pages":2,"kpb2_ready":false,"pages":[{"page":1,"text":"你好","image_ready":true,"audio_ready":true,"image_url":"/v1/books/progressive/ai_1_abc/page/1/image","audio_url":"/v1/books/progressive/ai_1_abc/page/1/audio"}]}"""
        )
        assertNotNull(pbook)
        assertEquals("ai_1_abc", pbook!!.bookId)
        assertEquals(2, pbook.readyPages)
        assertTrue(pbook.pages[0].audioReady)

        val pbookList = TuantuanHubClient.parseProgressiveBookList(
            """{"items":[{"book_id":"ai_1_abc","title":"小猫找月亮","status":"ready","page_count":4,"ready_pages":4,"kpb2_ready":true,"pages":[]},{"book_id":"ai_2_def","title":"发光恐龙蛋","status":"generating","page_count":6,"ready_pages":2,"kpb2_ready":false,"pages":[]}]}"""
        )
        assertEquals(2, pbookList.size)
        assertEquals("ai_1_abc", pbookList[0].bookId)
        assertTrue(pbookList[0].kpb2Ready)
        assertEquals("ai_2_def", pbookList[1].bookId)
        assertEquals(2, pbookList[1].readyPages)

        val tc = TuantuanHubClient.parseTreasureChallenge(
            """{"challenge_id":"th_1","target_cn":"水杯","target_en":"cup","prompt_spoken":"找一个水杯","hint":"喝水杯"}"""
        )
        assertNotNull(tc)
        assertEquals("cup", tc!!.targetEn)

        val tv = TuantuanHubClient.parseTreasureVerify(
            """{"matched":true,"detected_item":"蓝水杯","praise_spoken":"真棒","english_tip":"Cup!","bonus_fact":"多喝水","stars_awarded":3}"""
        )
        assertNotNull(tv)
        assertTrue(tv!!.matched)
        assertEquals(3, tv.starsAwarded)

        val wav = TuantuanHubClient.encodeFloatPcmToWavBytes(floatArrayOf(0f, 0.25f, -0.25f, 0.5f), 16000)
        assertEquals(44 + 8, wav.size)
        assertEquals("RIFF", String(wav.copyOfRange(0, 4), Charsets.US_ASCII))
        assertEquals("WAVE", String(wav.copyOfRange(8, 12), Charsets.US_ASCII))

        val at = TuantuanHubClient.parseAudioTurnResult(
            """{"ok":true,"transcript":"我想看月亮绘本","emotion":"happy","pronunciation_score":88,"pronunciation_tip":"读得真清晰","reply":"好呀！","source":"gemini_native_audio"}"""
        )
        assertNotNull(at)
        assertEquals("happy", at!!.emotion)
        assertEquals(88, at.pronunciationScore)

        val dp = TuantuanHubClient.parseDailyPlan(
            """{"date":"2026-12-23","headline":"今日探索","voice_summary":"一起玩","parent_tip":"多鼓励","board_handoff_hint":"睡前听","total_minutes":10,"source":"neon","steps":[{"slot":"第1步","title":"读绘本","detail":"2页","minutes":4,"tv_action":"OpenBookShelf","target_en":"","voice_cmd":"打开绘本"}]}"""
        )
        assertNotNull(dp)
        assertEquals(1, dp!!.steps.size)
        assertEquals("OpenBookShelf", dp.steps[0].tvAction)
    }
}
