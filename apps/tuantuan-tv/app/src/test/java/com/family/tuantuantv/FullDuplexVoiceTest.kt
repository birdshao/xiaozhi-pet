package com.family.tuantuantv

import com.family.tuantuantv.ai.AiBrainClient
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.sync.PetServerClient
import com.family.tuantuantv.voice.OfflineNeuralTtsEngine
import com.family.tuantuantv.voice.SpeakerProfile
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceprintManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class FullDuplexVoiceTest {

    @Test
    fun voiceprintHybridMatchingIdentifiesChildAndRejectsStranger() {
        val childVec1 = VoiceprintManager.l2Normalize(floatArrayOf(0.90f, 0.20f, 0.10f, 0.05f)).toList()
        val childVec2 = VoiceprintManager.l2Normalize(floatArrayOf(0.84f, 0.35f, 0.12f, 0.04f)).toList()
        val dadVec = VoiceprintManager.l2Normalize(floatArrayOf(0.05f, 0.15f, 0.92f, 0.25f)).toList()

        val profiles = listOf(
            SpeakerProfile("yuanyuan", "圆圆", "child", mutableListOf(childVec1, childVec2)),
            SpeakerProfile("dad", "爸爸", "parent", mutableListOf(dadVec))
        )

        val childQuery = floatArrayOf(0.87f, 0.28f, 0.11f, 0.05f)
        val (childMatch, childScore) = VoiceprintManager.matchEmbedding(childQuery, profiles)
        assertNotNull(childMatch)
        assertEquals("yuanyuan", childMatch!!.profileId)
        assertEquals("child", childMatch.role)
        assertTrue(childScore > 0.9f)

        val dadQuery = floatArrayOf(0.04f, 0.18f, 0.90f, 0.22f)
        val (dadMatch, _) = VoiceprintManager.matchEmbedding(dadQuery, profiles)
        assertNotNull(dadMatch)
        assertEquals("dad", dadMatch!!.profileId)

        val strangerQuery = floatArrayOf(-0.8f, 0.1f, -0.5f, 0.3f)
        val (strangerMatch, _) = VoiceprintManager.matchEmbedding(strangerQuery, profiles)
        assertNull(strangerMatch)
    }

    @Test
    fun voiceprintStorePersistsAndDeletesCleanly() {
        val tmp = File.createTempFile("vp_test_", ".json")
        tmp.delete()
        try {
            val mgr = VoiceprintManager(null, tmp)
            mgr.upsertProfileEmbedding("yuanyuan", "圆圆", "child", floatArrayOf(1f, 0f, 0f, 0f))
            assertEquals(1, mgr.getProfiles().size)

            val reloaded = VoiceprintManager(null, tmp)
            assertEquals(1, reloaded.getProfiles().size)
            assertEquals("圆圆", reloaded.getProfiles().first().name)

            assertTrue(reloaded.deleteProfile("yuanyuan"))
            assertFalse(reloaded.hasProfiles())
        } finally {
            tmp.delete()
        }
    }

    @Test
    fun offlineNeuralTtsSanitizerCleansEmojiAndPunctuation() {
        val cleaned = OfflineNeuralTtsEngine.sanitizeForChineseVits("✨ 喵～圆圆真棒！Apple 是苹果，我们看 3 本绘本吧……")
        assertFalse(cleaned.contains("✨"))
        assertTrue(cleaned.contains("圆圆真棒"))
        assertTrue(cleaned.contains("apple"))
        assertFalse(cleaned.contains("Apple"))
        assertTrue(cleaned.contains("3"))
    }

    @Test
    fun multiTurnConversationRemembersContextAndAdaptsSpeakerRole() {
        val client = AiBrainClient(PetServerClient())
        val cfg = AppConfig(aiLlmEnabled = false, enableOpenQa = false)
        val st = TuantuanState(childName = "圆圆")

        val t1 = client.ask(cfg, st, "讲个小恐龙的故事", nowMs = 10_000L, speakerName = "圆圆", speakerRole = "child")
        assertTrue(t1.reply.isNotBlank())
        assertEquals(1, client.recentHistorySnapshot(10_500L).size)

        val t2 = client.ask(cfg, st, "然后呢", nowMs = 15_000L, speakerName = "圆圆", speakerRole = "child")
        assertTrue(t2.reply.contains("刚刚") || t2.reply.contains("新朋友"))
        assertEquals(2, client.recentHistorySnapshot(15_500L).size)

        val parentPrompt = client.buildChildSafeSystemPrompt(st, speakerName = "爸爸", speakerRole = "parent")
        assertTrue(parentPrompt.contains("爸爸"))

        client.clearHistory()
        assertTrue(client.recentHistorySnapshot(16_000L).isEmpty())
    }

    @Test
    fun bargeInAndEndConversationDetectorsWorkAccurately() {
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("你好团团"))
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("停一下"))
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("别说了"))
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("换一个"))
        assertFalse(VoiceAssistantEngine.isBargeInKeyword("看绘本"))

        assertTrue(VoiceAssistantEngine.isEndConversationPhrase("拜拜"))
        assertTrue(VoiceAssistantEngine.isEndConversationPhrase("先不聊了"))
        assertTrue(VoiceAssistantEngine.isEndConversationPhrase("好了"))
        assertFalse(VoiceAssistantEngine.isEndConversationPhrase("为什么天是蓝色的"))
    }

    @Test
    fun senseVoiceTagCleanerAndEmotionAdaptiveAiWork() {
        assertEquals("HAPPY", VoiceAssistantEngine.normalizeSenseVoiceTag("<|HAPPY|>"))
        assertEquals("Apple 是苹果", VoiceAssistantEngine.cleanSenseVoiceText("<|zh|><|HAPPY|><|Speech|> Apple 是苹果"))

        val client = AiBrainClient(PetServerClient())
        val cfg = AppConfig(aiLlmEnabled = false, enableOpenQa = false)
        val st = TuantuanState(childName = "圆圆")
        val sadReply = client.ask(cfg, st, "我不开心", nowMs = 50_000L, emotion = "SAD")
        assertTrue(sadReply.reply.contains("抱抱"))
    }

    @Test
    fun directBargeInGuardBlocksNormalTvEchoAndAllowsStrongVoiceOrAec() {
        // 华为智慧屏无硬件 AEC 且未录声纹：电视自身播报音（0.025）及停顿后正常音节绝不触发自打断！
        assertFalse(
            VoiceAssistantEngine.shouldTriggerDirectBargeIn(
                vadSpeech = true,
                aecActive = false,
                hasVoiceprints = false,
                rawRms = 0.025f,
                noiseFloorRms = 0.002f,
                speakingEchoPeakRms = 0.022f
            )
        )
        // 近场明显高于播报峰值 2.2x 且 >=0.055 才允许无声纹直接插话打断
        assertTrue(
            VoiceAssistantEngine.shouldTriggerDirectBargeIn(
                vadSpeech = true,
                aecActive = false,
                hasVoiceprints = false,
                rawRms = 0.068f,
                noiseFloorRms = 0.002f,
                speakingEchoPeakRms = 0.022f
            )
        )
        // 开启硬件 AEC 时，普通说话音量即可丝滑打断
        assertTrue(
            VoiceAssistantEngine.shouldTriggerDirectBargeIn(
                vadSpeech = true,
                aecActive = true,
                hasVoiceprints = false,
                rawRms = 0.009f,
                noiseFloorRms = 0.002f,
                speakingEchoPeakRms = 0.022f
            )
        )
    }

    @Test
    fun voiceprintStoreResetsIncompatibleLegacyModelEmbeddings() {
        val tmp = File.createTempFile("vp_legacy_", ".json")
        try {
            tmp.writeText(
                """{"version":1,"modelId":"campplus_zh","profiles":[{"id":"yuanyuan","name":"圆圆","role":"child","embeddings":[[1.0,0.0,0.0,0.0]],"updatedAtMs":1000}]}""",
                Charsets.UTF_8
            )
            val mgr = VoiceprintManager(null, tmp)
            assertFalse(mgr.hasProfiles())
            assertTrue(mgr.legacyMigratedNotice.contains("ERes2Net-200k"))
        } finally {
            tmp.delete()
        }
    }

    @Test
    fun v16FarFieldAgcLiftsWeakTvMicAndLoudMediaFilterProtectsPlayback() {
        // 1. 华为智慧屏远场弱电平（rawRms=0.0016, peak=0.007）应平稳抬升至黄金区且绝不削波
        var g = 10f
        repeat(8) {
            g = VoiceAssistantEngine.computeFarFieldAgcGain(
                rawRms = 0.0016f,
                noiseFloorRms = 0.0004f,
                prevGain = g,
                rawPeak = 0.007f
            )
        }
        assertTrue("Far-field AGC gain should lift weak 0.0016 RMS signal, got $g", g >= 35f)
        assertTrue("Boosted RMS should reach VAD comfort zone", 0.0016f * g >= 0.06f)

        // 中强人声波峰（如客厅小爱 peak=0.047, rawRms=0.0072）必须压在峰值天花板内绝不硬削波！
        var midG = 42f
        repeat(3) {
            midG = VoiceAssistantEngine.computeFarFieldAgcGain(
                rawRms = 0.0072f,
                noiseFloorRms = 0.0010f,
                prevGain = midG,
                rawPeak = 0.047f
            )
        }
        assertTrue("Peak-safe AGC must prevent 0.047 peak clipping, got peak=${0.047f * midG}", 0.047f * midG <= 0.78f)

        // 强近场人声（rawRms=0.22, peak=0.55）应迅速收敛不削波爆音
        var loudG = 45f
        repeat(4) {
            loudG = VoiceAssistantEngine.computeFarFieldAgcGain(
                rawRms = 0.22f,
                noiseFloorRms = 0.0004f,
                prevGain = loudG,
                rawPeak = 0.55f
            )
        }
        assertTrue("AGC should quickly attenuate loud close speech, got $loudG", loudG < 3.0f)

        // 2. 媒体大声播放期间的 KWS 抗误触白名单（V24.0 收紧：2 字「返回」易被视频声误触踢出，仅放行 3+ 字高置信口令）
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("你好团团"))
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("暂停"))
        assertFalse(VoiceAssistantEngine.isLoudMediaSafeKeyword("返回"))
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("回首页"))
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("下一页"))
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("大点声"))
        assertFalse(VoiceAssistantEngine.isLoudMediaSafeKeyword("第一个"))
        assertFalse(VoiceAssistantEngine.isLoudMediaSafeKeyword("看绘本"))
    }
}
