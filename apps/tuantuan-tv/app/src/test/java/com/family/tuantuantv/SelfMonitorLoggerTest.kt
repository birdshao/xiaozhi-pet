package com.family.tuantuantv

import com.family.tuantuantv.core.SelfMonitorLogger
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class SelfMonitorLoggerTest {

    @Test
    fun persistsEventsAcrossRestartsComputesP95AndDetectsAnomalies() {
        val dir = File.createTempFile("tuantuan_mon_", "").apply { delete(); mkdirs() }
        try {
            val mon = SelfMonitorLogger(dir, appVersion = "16.2.0")
            mon.recordScreenTransition("TreehouseActivity", "RESUME")
            mon.recordVoiceEvent("KWS_HIT", mapOf("keyword" to "你好团团"))
            mon.recordVoiceEvent("WAKE_FREE_PASS", mapOf("text" to "为什么下雨"))
            mon.recordUnmatchedUtterance("我要吃冰淇淋")
            mon.recordUnmatchedUtterance("帮我找佩奇")
            mon.recordUnmatchedUtterance("小猫快睡觉")
            mon.recordGestureEvent("PAW_ENGAGED", "TreehouseActivity", mapOf("handVerified" to true))
            mon.recordGestureEvent("PAW_CONFIRMED", "TreehouseActivity", mapOf("mode" to "dwell", "target" to "看绘本"))
            mon.recordGestureEvent("PAW_GHOST_DISMISS", "CareActivity")
            mon.recordGestureEvent("PAW_GHOST_DISMISS", "CareActivity")

            repeat(20) { idx ->
                mon.recordVisionFrame(
                    screen = "TreehouseActivity",
                    inferMs = if (idx == 19) 240L else 70L,
                    validPoseCount = 1,
                    rawPoseCount = 2,
                    handVerified = idx % 2 == 0,
                    pawVisible = true
                )
            }
            mon.recordCrashSync("TestThread", IllegalStateException("simulated_test_crash"))
            mon.flushSync()

            val summary = mon.buildTelemetrySummary()
            @Suppress("UNCHECKED_CAST")
            val vision = summary["vision"] as Map<String, Any>
            assertEquals(20L, vision["framesSampled"])
            assertEquals(20L, vision["ghostPosesFiltered"])
            assertTrue((vision["p95InferMs"] as Int) >= 70)

            @Suppress("UNCHECKED_CAST")
            val anomalies = summary["anomalies"] as List<Map<String, Any>>
            val codes = anomalies.map { it["code"] }.toSet()
            assertTrue("Should detect RECENT_CRASH", "RECENT_CRASH" in codes)
            assertTrue("Should detect GHOST_PAW_DISMISSED", "GHOST_PAW_DISMISSED" in codes)
            assertTrue("Should detect UNMATCHED_VOICE_PHRASES", "UNMATCHED_VOICE_PHRASES" in codes)

            // 模拟电视重启后新建实例：应能跨重启直接从磁盘恢复历史日志与崩溃记录！
            mon.release()
            val reloaded = SelfMonitorLogger(dir, appVersion = "16.2.0")
            val diskEvents = reloaded.readRecentEvents(limit = 50)
            assertTrue("Reloaded logger must read persisted events from disk", diskEvents.size >= 8)
            val voiceOnly = reloaded.readRecentEvents(limit = 50, category = "VOICE")
            assertTrue(voiceOnly.all { it.cat == "VOICE" })
            @Suppress("UNCHECKED_CAST")
            val crashesAfterRestart = reloaded.buildTelemetrySummary()["recentCrashes"] as List<Map<String, Any>>
            assertEquals(1, crashesAfterRestart.size)
            assertTrue(reloaded.exportLatestLogText().contains("simulated_test_crash"))
            reloaded.release()
        } finally {
            dir.deleteRecursively()
        }
    }
}
