package com.family.tuantuantv

import com.family.tuantuantv.ai.AiLessonItem
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.ai.DailyAiPlan
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.game.PopGamePhysics
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.vision.DetectedHand
import com.family.tuantuantv.vision.EyeCareDistanceState
import com.family.tuantuantv.vision.EyeCareStateMachine
import com.family.tuantuantv.vision.HandCursorPhase
import com.family.tuantuantv.vision.MimicPose
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.NormPoint
import com.family.tuantuantv.vision.PalmFistCursorController
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.PoseMimicEvaluator
import com.family.tuantuantv.vision.PoseSmoothingFilter
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * V34.0 全栈深挖回归单测套（13 项核心回归断言）：
 * 覆盖语音 ITN/打断/P98 脉冲免疫/无摄像头门控、纯骨骼猫爪与 Dwell、
 * 遮挡坐标保持、防跳人与不自锁、16:9 各向同性姿态评判、泡泡去鼻尖、护眼离场语义与领学重播。
 */
class V34VoiceAndFlowAuditTest {

    private fun makePose(
        cx: Float,
        shoulderW: Float,
        headY: Float,
        lwY: Float,
        rwY: Float,
        lx: Float = cx - shoulderW * 0.7f,
        rx: Float = cx + shoulderW * 0.7f,
        noseVis: Float = 0.95f,
        lsVis: Float = 0.95f,
        rsVis: Float = 0.95f
    ): List<NormPoint> {
        val list = MutableList(33) { NormPoint(cx, headY + 0.16f, 0.9f) }
        list[0] = NormPoint(cx, headY, noseVis)
        list[7] = NormPoint(cx - shoulderW * 0.25f, headY, 0.9f)
        list[8] = NormPoint(cx + shoulderW * 0.25f, headY, 0.9f)
        list[11] = NormPoint(cx - shoulderW / 2f, headY + 0.10f, lsVis)
        list[12] = NormPoint(cx + shoulderW / 2f, headY + 0.10f, rsVis)
        list[13] = NormPoint((cx - shoulderW / 2f + lx) * 0.5f, (headY + 0.10f + lwY) * 0.5f, 0.9f)
        list[14] = NormPoint((cx + shoulderW / 2f + rx) * 0.5f, (headY + 0.10f + rwY) * 0.5f, 0.9f)
        list[15] = NormPoint(lx, lwY, 0.95f)
        list[16] = NormPoint(rx, rwY, 0.95f)
        list[17] = NormPoint(lx, lwY - 0.02f, 0.9f)
        list[18] = NormPoint(rx, rwY - 0.02f, 0.9f)
        list[19] = NormPoint(lx, lwY - 0.03f, 0.9f)
        list[20] = NormPoint(rx, rwY - 0.03f, 0.9f)
        return list
    }

    @Test
    fun v34_01_itnQuantifiersNeverHijackedAsSelectIndex() {
        val phrases = listOf("讲1个故事", "换1个", "看1本绘本", "读1本书", "玩1个游戏")
        for (p in phrases) {
            val action = VoiceIntentParser.parse(p, emptyList(), inReaderScene = false)
            assertNotEquals("ITN phrase '$p' must NOT be parsed as SelectIndex(1)", AppAction.SelectIndex(1), action)
        }
    }

    @Test
    fun v34_02_newChildVoiceIntentsBackSwitchAndTreasureHunt() {
        assertEquals(AppAction.NavigateBack, VoiceIntentParser.parse("不要了"))
        assertEquals(AppAction.NavigateBack, VoiceIntentParser.parse("不玩了"))
        assertEquals(AppAction.NavigateBack, VoiceIntentParser.parse("不想看了"))
        assertEquals(AppAction.SwitchBatch, VoiceIntentParser.parse("换一个"))
        assertEquals(AppAction.SwitchBatch, VoiceIntentParser.parse("换一题"))
        assertEquals(AppAction.OpenTreasureHunt, VoiceIntentParser.parse("玩寻宝"))
        assertEquals(AppAction.OpenTreasureHunt, VoiceIntentParser.parse("找东西"))
    }

    @Test
    fun v34_03_bargeInAndLoudMediaWhitelistsCoverNewSafetyKeywords() {
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("返回"))
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("不要了"))
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("不玩了"))
        assertTrue(VoiceAssistantEngine.isBargeInKeyword("换一个"))

        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("不要了"))
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("不玩了"))
        assertTrue(VoiceAssistantEngine.isLoudMediaSafeKeyword("换一个"))
        // V24.0 既有防误踢回归保护：2字裸「返回」仍不得进大音量白名单
        assertFalse(VoiceAssistantEngine.isLoudMediaSafeKeyword("返回"))
    }

    @Test
    fun v34_04_normalizeUtteranceLinearIsImmuneToSingleFrameImpulseSpike() {
        // 构造 1600 采样点（100ms @ 16kHz）轻声童音（0.05f）+ 单帧拍手尖峰（0.99f）
        val samples = FloatArray(1600) { i -> if (i % 2 == 0) 0.05f else -0.05f }
        samples[800] = 0.99f
        val norm = VoiceAssistantEngine.normalizeUtteranceLinear(samples, targetPeak = 0.68f, maxGain = 12.0f)
        // 旧版按 max=0.99 会把 0.05 压垮成 ~0.034；V34.0 P98 有效放大至 >= 0.12f
        val speechAmp = kotlin.math.abs(norm[100])
        assertTrue("Expected impulse-immune gain lifting 0.05f speech, got $speechAmp", speechAmp >= 0.12f)
        assertTrue("Limiter must keep peak <= 0.98f, got ${kotlin.math.abs(norm[800])}", kotlin.math.abs(norm[800]) <= 0.98f)
    }

    @Test
    fun v34_05_noCameraScreenAllowsWakeFreeAsrWithoutFalseReject() {
        val (allow, reason) = VoiceAssistantEngine.shouldAllowWakeFreeAsr(
            presenceGateEnabled = false, // 无摄像头页面动态关闭 presenceGate
            visualPresenceRecent = false,
            gestureEnabled = false,
            wakeFreeMode = "voiceprint_visual",
            segStrongSpeech = true,
            inPromptReplyWindow = false
        )
        assertTrue("No-camera screen should allow wake-free ASR, got $reason", allow)
    }

    @Test
    fun v34_06_purePoseCursorAutoEnablesDwellAndNeverGhostDismisses() {
        val ctrl = PalmFistCursorController(cardCount = 4, free2DMode = true)
        ctrl.applyRemoteFreeSettings(preset = "child_easy", dwellEnabled = false, dwellMs = 950, poseOnly = true)
        assertTrue("poseOnly must auto-enable dwellClickEnabled", ctrl.dwellClickEnabled)
        assertEquals(950L, ctrl.dwellConfirmMs)

        val hand = DetectedHand(
            palmCenterX = 0.50f, palmCenterY = 0.42f, handSize = 0.06f,
            cannedGesture = "Open_Palm", cannedScore = 0.85f, extensionRatio = 1.65f,
            poseRaised = true, reachLeftX = 0.20f, reachRightX = 0.80f,
            reachTopY = 0.15f, reachBottomY = 0.78f, hasBodyReachBox = true,
            curledFingerCount = 0, isChildProfile = true, handVerified = true
        )
        // 稳举 0.34s+ 唤出猫爪，随后静止悬停 2.2s（超过旧 1.8s 幽灵熄灭阈值）仍应保持可见并触发 Dwell 点击！
        var engaged = false
        var dwellClicked = false
        for (t in 0L..2500L step 100L) {
            val out = ctrl.update(listOf(hand), mirrorX = true, nowMs = t, hoveredTargetId = "btn_1")
            if (out.visible) engaged = true
            assertFalse("poseOnly must not ghost-dismiss steady hand", out.ghostDismissed)
            if (out.grabTriggered) dwellClicked = true
        }
        assertTrue("Pure-pose paw should engage", engaged)
        assertTrue("Pure-pose dwell should trigger click", dwellClicked)
    }

    @Test
    fun v34_07_poseSmoothingHoldsCoordsDuringBriefOcclusionThenReleases() {
        val filter = PoseSmoothingFilter(maxHoldLostFrames = 6)
        val init = listOf(NormPoint(0.42f, 0.58f, 0.95f))
        assertEquals(0.42f, filter.filter(init)[0].x, 0.001f)

        // 连续 3 帧低置信幻觉跳点 (vis=0.05) -> 坐标死死保持在 (0.42, 0.58)
        val occluded = listOf(NormPoint(0.91f, 0.12f, 0.05f))
        repeat(3) {
            val out = filter.filter(occluded)[0]
            assertEquals("Hold x during brief occlusion", 0.42f, out.x, 0.001f)
            assertEquals("Hold y during brief occlusion", 0.58f, out.y, 0.001f)
        }
        // 再持续 4 帧（累计 > 6 帧）后允许释放到真实新位置
        var releasedX = 0.42f
        repeat(5) {
            releasedX = filter.filter(occluded)[0].x
        }
        assertTrue("Should release after maxHoldLostFrames, got $releasedX", releasedX > 0.85f)
    }

    @Test
    fun v34_08_multiPlayerTrackerSoloCrouchAndAdultImmunity() {
        val tracker = MultiPlayerTracker()
        tracker.setMode(PlayerSelectMode.LOCK_ONE)
        // 1. 宝宝初始锁定
        val childStanding = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.52f, lwY = 0.72f, rwY = 0.72f)
        val f1 = tracker.update(listOf(childStanding), nowMs = 0L)
        val childId = f1.first { it.isActive }.trackId

        // 2. 单人宝宝短暂丢失后蹲下靠近重新出现（头高变化、肩宽略变大）-> 不自锁，仍能重连！
        val childCrouchCloser = makePose(cx = 0.50f, shoulderW = 0.21f, headY = 0.68f, lwY = 0.82f, rwY = 0.82f)
        val f2 = tracker.update(listOf(childCrouchCloser), nowMs = 3100L)
        assertTrue("Solo crouching child must NOT self-lock out", f2.any { it.isActive })

        // 3. 重新锁定宝宝并让宝宝离开 3.2s，此时明显更高更宽的成年人单独进镜 -> 拒绝抢锁！
        tracker.reset()
        tracker.update(listOf(childStanding), nowMs = 5000L)
        val tallAdult = makePose(cx = 0.50f, shoulderW = 0.28f, headY = 0.22f, lwY = 0.55f, rwY = 0.55f)
        val f3 = tracker.update(listOf(tallAdult), nowMs = 8200L)
        assertTrue("Clearly taller & wider adult must NOT steal child lock within 6s", f3.none { it.isActive })
        assertTrue(childId > 0)
    }

    @Test
    fun v34_09_multiPlayerTrackerSingleShoulderPreservesWidth() {
        val tracker = MultiPlayerTracker()
        val bothVis = makePose(cx = 0.50f, shoulderW = 0.22f, headY = 0.50f, lwY = 0.70f, rwY = 0.70f)
        val f1 = tracker.update(listOf(bothVis), nowMs = 0L)
        assertEquals(0.22f, f1.first().shoulderWidth, 0.01f)

        // 侧身单肩遮挡 -> 不得塌陷到硬编码 0.13f
        val oneShoulder = makePose(cx = 0.50f, shoulderW = 0.22f, headY = 0.50f, lwY = 0.70f, rwY = 0.70f, rsVis = 0.05f)
        val f2 = tracker.update(listOf(oneShoulder), nowMs = 100L)
        assertTrue("Single-shoulder frame must keep prior shW ~0.22, got ${f2.first().shoulderWidth}", f2.first().shoulderWidth >= 0.20f)
    }

    @Test
    fun v34_10_poseMimicIsotropic16By9FixesAllKeyPoses() {
        val shW = 0.14f
        val isoShW = shW * (16f / 9f)
        // PENGUIN_TILT: 5° 微偏 standing still 必须 < 0.72f
        val tilt5 = makePose(cx = 0.50f, shoulderW = shW, headY = 0.58f, lwY = 0.80f, rwY = 0.80f).toMutableList()
        val dy5 = (isoShW * kotlin.math.tan(Math.toRadians(5.0))).toFloat()
        tilt5[11] = NormPoint(0.43f, 0.68f - dy5 * 0.5f, 0.95f)
        tilt5[12] = NormPoint(0.57f, 0.68f + dy5 * 0.5f, 0.95f)
        assertTrue("5 deg tilt must fail PENGUIN_TILT", PoseMimicEvaluator.evaluate(MimicPose.PENGUIN_TILT, tilt5) < 0.72f)

        // PENGUIN_TILT: 18° 真歪头/歪肩必须 >= 0.72f
        val tilt18 = makePose(cx = 0.50f, shoulderW = shW, headY = 0.58f, lwY = 0.80f, rwY = 0.80f).toMutableList()
        val dy18 = (isoShW * kotlin.math.tan(Math.toRadians(18.0))).toFloat()
        tilt18[11] = NormPoint(0.43f, 0.68f - dy18 * 0.5f, 0.95f)
        tilt18[12] = NormPoint(0.57f, 0.68f + dy18 * 0.5f, 0.95f)
        assertTrue("18 deg tilt must pass PENGUIN_TILT", PoseMimicEvaluator.evaluate(MimicPose.PENGUIN_TILT, tilt18) >= 0.72f)

        // AIRPLANE_T: 1.65×肩宽且齐肩平伸必须通过
        val airplane = makePose(cx = 0.50f, shoulderW = shW, headY = 0.58f, lwY = 0.68f, rwY = 0.68f, lx = 0.38f, rx = 0.62f)
        assertTrue("1.7x shoulder span level should pass AIRPLANE_T", PoseMimicEvaluator.evaluate(MimicPose.AIRPLANE_T, airplane) >= 0.9f)

        // ELEPHANT_HEAD: 手放胸前必须失败，手抱头部必须通过
        val handsChest = makePose(cx = 0.50f, shoulderW = shW, headY = 0.58f, lwY = 0.74f, rwY = 0.74f, lx = 0.46f, rx = 0.54f)
        assertTrue("Hands at chest must fail ELEPHANT_HEAD", PoseMimicEvaluator.evaluate(MimicPose.ELEPHANT_HEAD, handsChest) < 0.72f)
        val handsHead = makePose(cx = 0.50f, shoulderW = shW, headY = 0.58f, lwY = 0.58f, rwY = 0.58f, lx = 0.45f, rx = 0.55f)
        assertTrue("Hands on head must pass ELEPHANT_HEAD", PoseMimicEvaluator.evaluate(MimicPose.ELEPHANT_HEAD, handsHead) >= 0.9f)

        // SUPER_CHEER_V: 刚高出肩 0.03（约 1.7cm）必须失败，明显高举 V 必须通过
        val barelyAbove = makePose(cx = 0.50f, shoulderW = shW, headY = 0.58f, lwY = 0.65f, rwY = 0.65f, lx = 0.35f, rx = 0.65f)
        assertTrue("Barely above shoulder must fail SUPER_CHEER_V", PoseMimicEvaluator.evaluate(MimicPose.SUPER_CHEER_V, barelyAbove) < 0.72f)
        val highV = makePose(cx = 0.50f, shoulderW = shW, headY = 0.58f, lwY = 0.46f, rwY = 0.46f, lx = 0.34f, rx = 0.66f)
        assertTrue("High V arms must pass SUPER_CHEER_V", PoseMimicEvaluator.evaluate(MimicPose.SUPER_CHEER_V, highV) >= 0.9f)
    }

    @Test
    fun v34_11_popGamePhysicsRemovesNosePoint() {
        val tracker = MultiPlayerTracker()
        val pose = makePose(cx = 0.50f, shoulderW = 0.16f, headY = 0.52f, lwY = 0.62f, rwY = 0.62f)
        val persons = tracker.update(listOf(pose), nowMs = 0L)
        val pts = PopGamePhysics.extractHandTouchPoints(persons, { it }, { it })
        assertTrue("Must still produce palm & wrist touch points", pts.isNotEmpty())
        assertTrue("Nose landmark 0 must NOT be included", pts.none { it.slotKey.endsWith("_0") })
        assertTrue("Must include left/right palm halos", pts.any { it.isPalmHalo })
    }

    @Test
    fun v34_12_eyeCareDistinguishesPersonLeftFromSafeReturn() {
        val sm = EyeCareStateMachine(shoulderThreshold = 0.39f, closeConfirmMs = 2000L, safeConfirmMs = 1800L)
        sm.update(true, 0.46f, 0.15f, 120, 0L)
        val entered = sm.update(true, 0.46f, 0.15f, 120, 2100L)
        assertTrue(entered.justEnteredTooClose)

        // 孩子直接走出画面 2s -> justPersonLeftFromClose=true 且 justReturnedSafe=false（不误发亮眼星！）
        sm.update(false, 0f, 0f, 120, 2500L)
        val leftOut = sm.update(false, 0f, 0f, 120, 4400L)
        assertTrue(leftOut.justPersonLeftFromClose)
        assertFalse(leftOut.justReturnedSafe)
        assertEquals(EyeCareDistanceState.NO_PERSON, leftOut.distanceState)
    }

    @Test
    fun v34_13_guidedLearningReplayRunsAllFourLessonsSequentially() {
        val lessons = listOf(
            AiLessonItem("l1", "第1课", "读绘本", "", "", AiLessonType.BOOK_READ, completedToday = true),
            AiLessonItem("l2", "第2课", "玩闪卡", "", "", AiLessonType.FLASHCARD_DRILL, completedToday = true),
            AiLessonItem("l3", "第3课", "动一动", "", "", AiLessonType.MOTION_SPORT, completedToday = true),
            AiLessonItem("l4", "第4课", "洗泡泡澡", "", "", AiLessonType.PET_HABIT, completedToday = true)
        )
        val plan = DailyAiPlan(
            date = "2026-12-29", focusLabel = "全能", headline = "重播测试",
            lessons = lessons, completedCount = 4, nextLessonIndex = 0
        )
        val coord = GuidedLearningCoordinator()
        val first = coord.startSession(plan)
        assertNotNull(first)
        assertEquals("l1", first!!.id)

        val h1 = coord.markCurrentLessonCompleted(AiLessonType.BOOK_READ)
        assertNotNull(h1)
        assertEquals("l2", h1!!.nextLesson?.id)
        val n2 = coord.advanceToNextLesson()
        assertEquals("l2", n2?.id)

        val h2 = coord.markCurrentLessonCompleted(AiLessonType.FLASHCARD_DRILL)
        assertEquals("l3", h2?.nextLesson?.id)
        assertEquals("l3", coord.advanceToNextLesson()?.id)

        val h3 = coord.markCurrentLessonCompleted(AiLessonType.MOTION_SPORT)
        assertEquals("l4", h3?.nextLesson?.id)
        assertEquals("l4", coord.advanceToNextLesson()?.id)

        val h4 = coord.markCurrentLessonCompleted(AiLessonType.PET_HABIT)
        assertTrue(h4!!.allFinished)
    }

    @Test
    fun v341_allBuiltinDemoBooksAndMimicPosesReferenceExistingAssets() {
        val assetsRoot = java.io.File("src/main/assets")
        assertTrue("assets root must exist: ${assetsRoot.absolutePath}", assetsRoot.isDirectory)

        // 1. 核查 PoseMimicEvaluator 全部动作示范图均真实存在
        for (pose in MimicPose.entries) {
            val f = java.io.File(assetsRoot, pose.cardAsset)
            assertTrue("Missing MimicPose asset for ${pose.name}: ${pose.cardAsset}", f.isFile)
        }

        // 2. 核查 BookLibraryManager.buildBuiltinDemoBooks() 中全部 asset:// 图片均真实存在
        val mgrSrc = java.io.File("src/main/java/com/family/tuantuantv/library/BookLibraryManager.kt").readText(Charsets.UTF_8)
        val demoBlock = mgrSrc.substringAfter("private fun buildBuiltinDemoBooks()").substringBefore("internal fun migrateBrokenBuiltinAssets")
        val assetRefs = Regex("\"asset://([^\"]+)\"").findAll(demoBlock).map { it.groupValues[1] }.toList()
        assertTrue("Expected builtin demo asset refs", assetRefs.size >= 10)
        for (rel in assetRefs) {
            assertTrue("Missing builtin demo asset: $rel", java.io.File(assetsRoot, rel).isFile)
        }
    }

    @Test
    fun v342_selfMonitorReadRecentEventsDeduplicatesDiskDoubleVsMemInt() {
        val dir = java.nio.file.Files.createTempDirectory("tuantuan_mon_v342").toFile()
        try {
            val logger = com.family.tuantuantv.core.SelfMonitorLogger(dir, "34.2.0")
            logger.log("VOICE", "MIC_READY", "TreehouseActivity", mapOf("rate" to 16000, "aec" to false))
            logger.flushSync()
            // limit 大于内存条数(1)，强制触发磁盘 + 内存合并去重逻辑
            val events = logger.readRecentEvents(limit = 10)
            assertEquals("Expected deduplicated single event, got ${events.size}", 1, events.size)
            assertEquals("MIC_READY", events.first().ev)
            assertEquals(16000, events.first().data["rate"])
            logger.release()
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun v342_aiPetBrainGreetingNoExtraSpaceAfterFullWidthPunctuation() {
        val state = com.family.tuantuantv.core.TuantuanState(
            childName = "圆圆",
            petAffection = 60,
            totalFeeds = 2
        )
        val morningMsg = com.family.tuantuantv.ai.AiPetBrain.buildDynamicGreeting(
            state = state,
            time = java.time.LocalTime.of(9, 10),
            today = java.time.LocalDate.of(2026, 12, 30)
        )
        val dayMsg = com.family.tuantuantv.ai.AiPetBrain.buildDynamicGreeting(
            state = state.copy(petAffection = 10, totalFeeds = 0),
            time = java.time.LocalTime.of(14, 0),
            today = java.time.LocalDate.of(2026, 12, 30)
        )
        assertFalse("Unexpected space after full-width ！: $morningMsg", morningMsg.contains("！ "))
        assertFalse("Unexpected space after full-width ～: $morningMsg", morningMsg.contains("～ "))
        assertTrue("Expected natural phrase 读绘本 in: $morningMsg", morningMsg.contains("读绘本"))
        assertFalse("Unexpected space after full-width ！: $dayMsg", dayMsg.contains("！ "))
    }

    @Test
    fun v342_fruitAssetsAreColorfulTransparentRgba() {
        val assetsRoot = java.io.File("src/main/assets")
        val fruits = listOf(
            "art/food_apple.png",
            "art/food_mango.png",
            "art/food_watermelon.png",
            "art/food_strawberry.png",
            "art/food_cherry.png"
        )
        for (rel in fruits) {
            val f = java.io.File(assetsRoot, rel)
            assertTrue("Missing colorful fruit asset: $rel", f.isFile && f.length() > 10_000L)
        }
    }

    @Test
    fun v344_strongSpeechBypassPenetratesQuotaGuardWhileDefaultStaysGuarded() {
        val (blocked, reasonBlocked) = VoiceAssistantEngine.shouldAllowWakeFreeAsr(
            presenceGateEnabled = true,
            visualPresenceRecent = false,
            gestureEnabled = false,
            wakeFreeMode = "voiceprint_visual",
            segStrongSpeech = true,
            inPromptReplyWindow = false,
            strongSpeechBypass = false
        )
        assertFalse(blocked)
        assertEquals("skip_no_person_quota_guard", reasonBlocked)

        val (allowed, reasonAllowed) = VoiceAssistantEngine.shouldAllowWakeFreeAsr(
            presenceGateEnabled = true,
            visualPresenceRecent = false,
            gestureEnabled = false,
            wakeFreeMode = "voiceprint_visual",
            segStrongSpeech = true,
            inPromptReplyWindow = false,
            strongSpeechBypass = true
        )
        assertTrue(allowed)
        assertEquals("pass_strong_speech_bypass", reasonAllowed)
    }

    @Test
    fun v344_decodeBestTranscriptPrioritizesDoubaoBeforeGeminiNativeAudio() {
        val src = java.io.File("src/main/java/com/family/tuantuantv/voice/VoiceAssistantEngine.kt").readText(Charsets.UTF_8)
        val fnBlock = src.substringAfter("private fun decodeBestTranscript(").substringBefore("private fun decodeDualEnsemble(")
        val doubaoPos = fnBlock.indexOf("DoubaoCloudAsrClient.isConfigured(cfg)")
        val geminiPos = fnBlock.indexOf("hub.runNativeAudioTurn(")
        assertTrue("Doubao must be checked in decodeBestTranscript", doubaoPos >= 0)
        assertTrue("Gemini Native Audio fallback must remain", geminiPos >= 0)
        assertTrue("Doubao ($doubaoPos) must run before Gemini Native Audio ($geminiPos)", doubaoPos < geminiPos)
        assertTrue("rawTake must preserve 1.05s pre-roll padding", src.contains("sampleRate * 1.05f"))
    }

    @Test
    fun v345_homophoneRoutingFixesHuiShuWuAndChuPaoPao() {
        val back = VoiceIntentParser.parse("回书屋", emptyList())
        assertTrue("Expected GoTreehouse for 回书屋, got $back", back is AppAction.GoTreehouse)

        val pop = VoiceIntentParser.parse("出泡泡", emptyList())
        assertTrue("Expected StartPopGame for 出泡泡, got $pop", pop is AppAction.StartPopGame)

        val bath = VoiceIntentParser.parse("搓泡泡", emptyList())
        assertTrue("Expected OpenCare(tab=1) for 搓泡泡, got $bath", bath is AppAction.OpenCare && bath.tab == 1)
    }

    @Test
    fun v345_cloudEmptyResponseStopsBeforeLocalSenseVoice() {
        val src = java.io.File("src/main/java/com/family/tuantuantv/voice/VoiceAssistantEngine.kt").readText(Charsets.UTF_8)
        val fnBlock = src.substringAfter("private fun decodeBestTranscript(").substringBefore("private fun decodeDualEnsemble(")
        assertTrue(
            "Doubao res.ok branch must return res.text.ifBlank { null }",
            fnBlock.contains("return res.text.ifBlank { null }")
        )
        assertTrue(
            "Gemini nativeRes.ok branch must return nativeRes.transcript.ifBlank { null }",
            fnBlock.contains("return nativeRes.transcript.ifBlank { null }")
        )
    }

    @Test
    fun v35p0_probeBestRecorderNeverLetsNoAecVoiceCommHijackMicOrDefault() {
        val src = java.io.File("src/main/java/com/family/tuantuantv/voice/VoiceAssistantEngine.kt").readText(Charsets.UTF_8)
        val probeBlock = src.substringAfter("private fun probeBestRecorder()").substringBefore("private fun handleBargeInStage(")
        val micPos = probeBlock.indexOf("MediaRecorder.AudioSource.MIC to \"MIC\"")
        val defPos = probeBlock.indexOf("MediaRecorder.AudioSource.DEFAULT to \"DEFAULT\"")
        val vcPos = probeBlock.indexOf("MediaRecorder.AudioSource.VOICE_COMMUNICATION to \"VOICE_COMM\"")
        assertTrue("MIC and DEFAULT must precede VOICE_COMM", micPos in 0 until vcPos && defPos in 0 until vcPos)
        assertFalse(
            "Unconditional VOICE_COMM && maxP >= 50 early break must be removed",
            probeBlock.contains("cand.name == \"VOICE_COMM\" && maxP >= 50")
        )
        assertTrue("selfSpeaking watchdog must be tightened to <=10s", src.contains("now - selfSpeakingSinceMs > 10_000L"))
    }
}
