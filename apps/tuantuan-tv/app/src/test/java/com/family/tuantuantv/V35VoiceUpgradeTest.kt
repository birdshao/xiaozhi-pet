package com.family.tuantuantv

import com.family.tuantuantv.ai.GeminiInteractionsClient
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.voice.DoubaoCloudAsrClient
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

class V35VoiceUpgradeTest {

    @Test
    fun doubaoResolveStreamingUrlUpgradesDefaultAndPreservesCustom() {
        val defCfg = AppConfig(cloudAsrUrl = DoubaoCloudAsrClient.DEFAULT_URL)
        assertEquals(DoubaoCloudAsrClient.STREAMING_URL, DoubaoCloudAsrClient.resolveStreamingUrl(defCfg))

        val emptyCfg = AppConfig(cloudAsrUrl = "   ")
        assertEquals(DoubaoCloudAsrClient.STREAMING_URL, DoubaoCloudAsrClient.resolveStreamingUrl(emptyCfg))

        val custom = "wss://example.com/custom/asr"
        val customCfg = AppConfig(cloudAsrUrl = custom)
        assertEquals(custom, DoubaoCloudAsrClient.resolveStreamingUrl(customCfg))
    }

    @Test
    fun doubaoStreamingPacketSetsDisableItnAndHotwords() {
        val pkt = DoubaoCloudAsrClient.buildFullClientRequestPacket(
            uid = "tv-v35",
            sampleRate = 16000,
            enableItn = false,
            hotwords = listOf("戳泡泡", "回树屋", "玩寻宝", "戳泡泡"),
            streamingMode = true
        )
        val bb = ByteBuffer.wrap(pkt).order(ByteOrder.BIG_ENDIAN)
        val payloadSize = bb.getInt(4)
        val gzPayload = pkt.copyOfRange(8, 8 + payloadSize)
        val json = String(DoubaoCloudAsrClient.gzipDecompress(gzPayload), Charsets.UTF_8)
        val root = JsonParser.parseString(json).asJsonObject
        val req = root.getAsJsonObject("request")
        assertFalse("command mode must disable ITN", req.get("enable_itn").asBoolean)
        assertTrue("streaming mode must enable utterances", req.get("show_utterances").asBoolean)
        assertEquals("full", req.get("result_type").asString)
        val ctxStr = req.getAsJsonObject("corpus").get("context").asString
        assertTrue(ctxStr.contains("戳泡泡"))
        assertTrue(ctxStr.contains("回树屋"))
        assertTrue(ctxStr.contains("玩寻宝"))
    }

    @Test
    fun keywordsTxtPhonemesAllValidAndNewMotionSafetyWordsRoutable() {
        val kwsFile = listOf(File("src/main/assets/kws/keywords.txt"), File("app/src/main/assets/kws/keywords.txt")).first { it.exists() }
        val tokFile = listOf(File("src/main/assets/kws/tokens.txt"), File("app/src/main/assets/kws/tokens.txt")).first { it.exists() }
        val validTokens = tokFile.readLines(Charsets.UTF_8)
            .mapNotNull { it.trim().split(" ").firstOrNull()?.takeIf(String::isNotBlank) }
            .toSet()

        val phrases = mutableSetOf<String>()
        for (line in kwsFile.readLines(Charsets.UTF_8).map { it.trim() }.filter { it.isNotEmpty() }) {
            val parts = line.split("@")
            assertEquals("invalid KWS line: $line", 2, parts.size)
            val phones = parts[0].trim().split(Regex("\\s+"))
            val missing = phones.filter { it !in validTokens }
            assertEquals("keyword '${parts[1]}' has invalid tokens: $missing", emptyList<String>(), missing)
            phrases.add(parts[1].trim())
        }

        val requiredNew = listOf("不要了", "不玩了", "换水果", "下一个", "直接开始")
        for (kw in requiredNew) {
            assertTrue("missing motion safe KWS word: $kw", kw in phrases)
            assertNotNull("KWS word '$kw' must parse to valid AppAction", VoiceIntentParser.parse(kw, emptyList(), false))
            assertTrue("isMotionGameSafeKeyword must accept '$kw'", VoiceAssistantEngine.isMotionGameSafeKeyword(kw))
        }
    }

    @Test
    fun fuzzyIntentSupportsTreasureReplyAndRejectsParentDinnerChat() {
        assertTrue(GeminiInteractionsClient.shouldTryFuzzyIntent("我有点无聊，想听个好听的歌", activeSession = false, personPresent = true))
        assertFalse(GeminiInteractionsClient.shouldTryFuzzyIntent("今天晚饭吃什么好呢", activeSession = false, personPresent = true))

        val treasure = GeminiInteractionsClient.parseFuzzyIntentResult(
            """{"action":"treasure","channel":"","query":"","reply":"太好玩啦，一起去寻宝！"}"""
        )
        assertNotNull(treasure)
        assertEquals(AppAction.OpenTreasureHunt, treasure!!.action)
        assertEquals("太好玩啦，一起去寻宝！", treasure.spokenReply)
    }

    @Test
    fun adaptiveBargeInAndChildUtteranceStitchingWork() {
        assertTrue(
            VoiceAssistantEngine.shouldAllowKwsBargeIn(
                rawRms = 0.025f, noiseFloorRms = 0.002f, speakingEchoAvgRms = 0.012f, recentSpeechPeak = 100, aecActive = false
            )
        )
        assertFalse(
            VoiceAssistantEngine.shouldAllowKwsBargeIn(
                rawRms = 0.005f, noiseFloorRms = 0.002f, speakingEchoAvgRms = 0.012f, recentSpeechPeak = 120, aecActive = false
            )
        )
        assertTrue(
            VoiceAssistantEngine.shouldTriggerAdaptiveBargeIn(
                vadSpeech = true, aecActive = false, hasVoiceprints = false,
                rawRms = 0.045f, noiseFloorRms = 0.002f, speakingEchoAvgRms = 0.015f, speakingEchoPeakRms = 0.022f
            )
        )
        assertFalse(
            VoiceAssistantEngine.shouldTriggerAdaptiveBargeIn(
                vadSpeech = true, aecActive = false, hasVoiceprints = false,
                rawRms = 0.025f, noiseFloorRms = 0.002f, speakingEchoAvgRms = 0.015f, speakingEchoPeakRms = 0.022f
            )
        )

        assertTrue(VoiceAssistantEngine.isIncompleteChildFragment("我想看"))
        assertTrue(VoiceAssistantEngine.isIncompleteChildFragment("我要玩嗯"))
        assertFalse(VoiceAssistantEngine.isIncompleteChildFragment("我要玩戳泡泡"))

        val (stitched, ok) = VoiceAssistantEngine.stitchChildUtterance("我想看嗯", 1000L, "恐龙绘本", 2100L)
        assertTrue(ok)
        assertEquals("我想看恐龙绘本", stitched)

        val (notStitched, expired) = VoiceAssistantEngine.stitchChildUtterance("我想看", 1000L, "恐龙绘本", 3000L)
        assertFalse(expired)
        assertEquals("恐龙绘本", notStitched)
    }

    @Test
    fun v35p3_streamingTtsPcmWavHeaderAndMicWakeWire() {
        val cfg = AppConfig(cloudTtsSpeaker = "zh_female_vv_uranus_bigtts")
        val reqJson = com.family.tuantuantv.voice.DoubaoCloudTtsClient.buildRequestJson("你好呀", cfg, 1.0f, format = "pcm")
        assertTrue(reqJson.contains("\"format\":\"pcm\""))
        assertTrue(reqJson.contains("\"sample_rate\":24000"))

        val fakePcm = ByteArray(4800) { (it % 127).toByte() }
        val wav = com.family.tuantuantv.voice.DoubaoCloudTtsClient.wrapPcm16ToWav(fakePcm, 24000, 1)
        assertEquals(44 + fakePcm.size, wav.size)
        assertEquals("RIFF", String(wav.copyOfRange(0, 4), Charsets.US_ASCII))
        assertEquals("WAVE", String(wav.copyOfRange(8, 12), Charsets.US_ASCII))
        val bb = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals(36 + fakePcm.size, bb.getInt(4))
        assertEquals(24000, bb.getInt(24))
        assertEquals(fakePcm.size, bb.getInt(40))

        val phrases = com.family.tuantuantv.voice.DoubaoCloudTtsClient.HIGH_FREQ_PHRASES
        assertTrue(phrases.size >= 10)
        assertEquals(phrases.size, phrases.distinct().size)

        val appFile = listOf(
            File("src/main/java/com/family/tuantuantv/TuantuanApp.kt"),
            File("app/src/main/java/com/family/tuantuantv/TuantuanApp.kt")
        ).first { it.exists() }
        val appSrc = appFile.readText(Charsets.UTF_8)
        assertTrue("TuantuanApp must subscribe to mic.wake SSE", appSrc.contains("msg.event == \"mic.wake\""))
    }

    @Test
    fun v351_streamingGainColorNoHijackCareBubbleAndLoudMediaSafe() {
        val farGain = DoubaoCloudAsrClient.computeStreamingLinearGain(listOf(FloatArray(64) { 0.02f }))
        assertEquals(12.0f, farGain, 0.01f)
        val nearGain = DoubaoCloudAsrClient.computeStreamingLinearGain(listOf(FloatArray(64) { 0.55f }))
        assertEquals(1.0f, nearGain, 0.01f)

        assertEquals(null, VoiceIntentParser.parse("换颜色", emptyList(), false))
        assertEquals(null, VoiceIntentParser.parse("换个颜色", emptyList(), false))
        assertEquals(AppAction.StartPopGame(theme = "fruits"), VoiceIntentParser.parse("换水果", emptyList(), false))

        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("回树屋"))
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("再读一遍"))

        val careFile = listOf(
            File("src/main/java/com/family/tuantuantv/ui/CareActivity.kt"),
            File("app/src/main/java/com/family/tuantuantv/ui/CareActivity.kt")
        ).first { it.exists() }
        val careSrc = careFile.readText(Charsets.UTF_8)
        assertTrue("CareActivity must protect homophone 戳泡泡", careSrc.contains("text.contains(\"戳泡泡\") && !text.contains(\"玩\")"))
    }
}
