package com.family.tuantuantv.sim

import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.game.PopGamePhysics
import com.family.tuantuantv.ui.MagneticRect
import com.family.tuantuantv.ui.MagneticTargetFinder
import com.family.tuantuantv.vision.DetectedHand
import com.family.tuantuantv.vision.EyeCareDistanceState
import com.family.tuantuantv.vision.EyeCareStateMachine
import com.family.tuantuantv.vision.MimicPose
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.NormPoint
import com.family.tuantuantv.vision.PalmFistCursorController
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.PoseMimicEvaluator
import com.family.tuantuantv.vision.PoseSmoothingFilter
import com.family.tuantuantv.vision.PrimaryPlayerTracker
import com.family.tuantuantv.voice.VoiceIntentParser
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.random.Random

/**
 * V32.0 团团 TV 零真机交互模拟自查套（8 大端到端仿真场景）：
 * 运行完自动生成量化自查报告：app/build/reports/interaction_sim_audit.md
 */
class InteractionSimulationSuiteTest {

    data class AuditRow(
        val id: String,
        val scenario: String,
        val passed: Boolean,
        val metrics: String
    )

    companion object {
        private val auditRows = mutableListOf<AuditRow>()

        @AfterClass
        @JvmStatic
        fun writeReport() {
            val reportFile = File("build/reports/interaction_sim_audit.md")
            reportFile.parentFile?.mkdirs()
            val ts = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"))
            val total = auditRows.size
            val passedCount = auditRows.count { it.passed }
            val sb = StringBuilder()
            sb.appendLine("# 团团 TV 交互模拟自查报告 (V32.0)")
            sb.appendLine()
            sb.appendLine("- 生成时间：$ts")
            sb.appendLine("- 通过率：**$passedCount / $total**")
            sb.appendLine("- 运行模式：零真机确定性 JVM 仿真（固定 seed，复现 7 FPS / 95cm 3岁宝宝 / 175cm 成人干扰）")
            sb.appendLine()
            sb.appendLine("| 场景 | 状态 | 核心量化指标 |")
            sb.appendLine("| :--- | :---: | :--- |")
            for (r in auditRows.sortedBy { it.id }) {
                sb.appendLine("| ${r.id} ${r.scenario} | ${if (r.passed) "PASS" else "FAIL"} | ${r.metrics} |")
            }
            reportFile.writeText(sb.toString(), Charsets.UTF_8)
        }
    }

    private fun record(id: String, scenario: String, passed: Boolean, metrics: String) {
        auditRows.add(AuditRow(id, scenario, passed, metrics))
    }

    @Test
    fun sim01_toddlerSoloPopGame30sWith7FpsNoiseAndDropouts() {
        val rng = Random(20261225)
        val tracker = MultiPlayerTracker()
        tracker.setMode(PlayerSelectMode.LOCK_ONE)
        val collider = PopGamePhysics.SweptCollisionTracker()
        val widthPx = 1920f
        val heightPx = 1080f
        val bubbleR = 64f * 2.0f * 1.12f

        var lockedFrames = 0
        var totalFrames = 0
        var swipesAttempted = 0
        var swipesHit = 0
        var tunnelingMisses = 0

        var nowMs = 0L
        // 模拟 20 次跨泡泡挥手，每次 4 帧 @ 140ms (~7 FPS)，穿插 18% 随机手部掉帧
        for (attempt in 0 until 20) {
            val bubbleLeft = (attempt % 2 == 0)
            val bubNormX = if (bubbleLeft) 0.30f else 0.70f
            val bubNormY = if (attempt % 3 == 0) 0.44f else 0.56f
            val bubCx = bubNormX * widthPx
            val bubCy = bubNormY * heightPx
            val startX = if (bubbleLeft) 0.14f else 0.86f
            val endX = if (bubbleLeft) 0.46f else 0.54f
            var hitThisSwipe = false
            swipesAttempted++

            for (step in 0 until 4) {
                nowMs += 140L
                totalFrames++
                val frac = step / 3f
                val rx = if (bubbleLeft) 0.56f else (startX + (endX - startX) * frac)
                val ry = if (bubbleLeft) 0.74f else bubNormY
                val lx = if (bubbleLeft) (startX + (endX - startX) * frac) else 0.44f
                val ly = if (bubbleLeft) bubNormY else 0.74f

                val pose = SyntheticSceneActors.childPose(
                    cx = 0.50f,
                    headY = 0.58f,
                    shoulderW = 0.13f,
                    lx = lx,
                    ly = ly,
                    rx = rx,
                    ry = ry,
                    baseVis = 0.46f,
                    handVis = 0.42f,
                    rng = rng,
                    wristDropProb = 0.18f,
                    posNoiseStd = 0.012f
                )
                val persons = tracker.update(listOf(pose), nowMs)
                if (persons.any { it.isActive }) lockedFrames++

                val pts = PopGamePhysics.extractHandTouchPoints(
                    persons,
                    toScreenX = { it * widthPx },
                    toScreenY = { it * heightPx }
                )
                if (collider.checkBubbleHit(bubCx, bubCy, bubbleR, pts, nowMs)) {
                    hitThisSwipe = true
                }
                collider.commitFrame(pts, nowMs)
            }
            if (hitThisSwipe) swipesHit++ else tunnelingMisses++
        }

        val lockRate = lockedFrames.toFloat() / totalFrames
        val hitRate = swipesHit.toFloat() / swipesAttempted
        val ok = lockRate >= 0.95f && hitRate >= 0.95f && tunnelingMisses == 0
        record(
            "S1",
            "3岁宝宝单人畅玩泡泡(7FPS+18%丢帧)",
            ok,
            "锁定率=${"%.1f".format(lockRate * 100)}%, 挥手命中率=${"%.1f".format(hitRate * 100)}% ($swipesHit/$swipesAttempted), 漏判=$tunnelingMisses"
        )
        assertTrue("Child lock rate too low: $lockRate", lockRate >= 0.95f)
        assertTrue("Swipe hit rate too low: $hitRate", hitRate >= 0.95f)
        assertEquals("Tunneling misses must be 0", 0, tunnelingMisses)
    }

    @Test
    fun sim02_antiJumpStressWithSofaAdultAnd1800msOcclusion() {
        val tracker = MultiPlayerTracker()
        tracker.setMode(PlayerSelectMode.LOCK_ONE)
        val collider = PopGamePhysics.SweptCollisionTracker()

        val childBase = SyntheticSceneActors.childPose(cx = 0.48f, headY = 0.58f, shoulderW = 0.13f, lx = 0.36f, ly = 0.56f, rx = 0.58f, ry = 0.72f)
        val sofaAdult = SyntheticSceneActors.adultPose(cx = 0.80f, headY = 0.28f, shoulderW = 0.27f, lx = 0.65f, ly = 0.62f, rx = 0.94f, ry = 0.62f)

        // 先让宝宝稳定锁定
        var t = 0L
        val first = tracker.update(listOf(childBase, sofaAdult), t)
        val childTrackId = first.first { it.isActive }.trackId
        assertTrue("Initial lock must pick child, not sofa adult", first.first { it.isActive }.shoulderWidth < 0.20f)

        var adultJumps = 0
        var bystanderPops = 0
        val adultBubbleCx = 0.78f * 1920f
        val adultBubbleCy = 0.34f * 1080f

        // 1. 家长挥手干扰 1.2s
        for (i in 0 until 8) {
            t += 150L
            val wavingAdult = SyntheticSceneActors.adultPose(
                cx = 0.80f, headY = 0.28f, shoulderW = 0.27f,
                lx = 0.66f, ly = if (i % 2 == 0) 0.26f else 0.42f,
                rx = 0.92f, ry = 0.24f
            )
            val res = tracker.update(listOf(wavingAdult, childBase), t)
            val active = res.firstOrNull { it.isActive }
            if (active != null && active.shoulderWidth > 0.22f) adultJumps++
            val pts = PopGamePhysics.extractHandTouchPoints(res, { it * 1920f }, { it * 1080f })
            if (collider.checkBubbleHit(adultBubbleCx, adultBubbleCy, 120f, pts, t)) bystanderPops++
            collider.commitFrame(pts, t)
        }

        // 2. 家长横穿挡住宝宝 1.8s（画面里只有家长）
        for (i in 0 until 12) {
            t += 150L
            val crossingAdult = SyntheticSceneActors.adultPose(
                cx = 0.25f + i * 0.045f, headY = 0.27f, shoulderW = 0.28f,
                lx = 0.18f + i * 0.045f, ly = 0.40f, rx = 0.32f + i * 0.045f, ry = 0.40f
            )
            val res = tracker.update(listOf(crossingAdult), t)
            if (res.any { it.isActive && it.shoulderWidth > 0.22f }) adultJumps++
        }

        // 3. 遮挡结束，宝宝回到画面（旁边仍有沙发大人）-> 必须 1~2 帧内自动重锁回原 childTrackId！
        t += 150L
        val back1 = tracker.update(listOf(sofaAdult, childBase), t)
        val reLocked = back1.firstOrNull { it.isActive }
        val reacquireOk = reLocked != null && reLocked.trackId == childTrackId && reLocked.shoulderWidth < 0.20f

        val ok = adultJumps == 0 && bystanderPops == 0 && reacquireOk
        record(
            "S2",
            "防跳人压力测试(沙发大人+横穿遮挡1.8s+大人挥手)",
            ok,
            "跳大人次数=$adultJumps, 旁观误爆=$bystanderPops, 回归重锁同ID=$reacquireOk"
        )
        assertEquals("Must NEVER jump to adult during waving or 1.8s occlusion", 0, adultJumps)
        assertEquals("Bystander waving must NEVER pop bubbles", 0, bystanderPops)
        assertTrue("Child must be re-acquired with original trackId", reacquireOk)
    }

    @Test
    fun sim03_toddlerShortArmReadyLobbyWithDropouts() {
        val tracker = MultiPlayerTracker()
        tracker.setMode(PlayerSelectMode.LOCK_ONE)
        tracker.beginReadyLobby(0L)

        // 先测沙发静坐大人 3s：必须 0 误锁定
        val sofaAdult = SyntheticSceneActors.adultPose(cx = 0.78f, headY = 0.28f, shoulderW = 0.27f, lx = 0.65f, ly = 0.64f, rx = 0.90f, ry = 0.64f)
        for (t in 0L..3000L step 150L) {
            val res = tracker.update(listOf(sofaAdult), t)
            assertTrue(res.none { it.isActive })
        }
        assertFalse(tracker.isReadyLobbyComplete())

        // 宝宝仅举短臂到刚过肩（ry = shY - 0.03 = 0.667 < shY - 0.02），且每 4 帧掉 1 帧手腕
        val shY = 0.58f + 0.13f * 0.90f
        var joinTimeMs = -1L
        val startMs = 3150L
        for (i in 0 until 8) {
            val t = startMs + i * 140L
            val dropped = (i == 2)
            val child = SyntheticSceneActors.childPose(
                cx = 0.50f, headY = 0.58f, shoulderW = 0.13f,
                lx = 0.41f, ly = 0.74f,
                rx = 0.58f, ry = if (dropped) 0.75f else shY - 0.035f,
                baseVis = 0.46f, handVis = if (dropped) 0.15f else 0.40f
            )
            tracker.update(listOf(sofaAdult, child), t)
            if (tracker.isReadyLobbyComplete() && joinTimeMs < 0L) {
                joinTimeMs = t - startMs
                break
            }
        }
        val ok = joinTimeMs in 0L..900L && tracker.joinedReadyCount() == 1
        record(
            "S3",
            "3岁短臂抖帧Ready-Lobby报到",
            ok,
            "静坐大人误锁=0, 宝宝报到耗时=${joinTimeMs}ms (阈值<=900ms)"
        )
        assertTrue("Child should join lobby within 900ms even with frame dropout, got ${joinTimeMs}ms", ok)
    }

    @Test
    fun sim04_sweptSegmentAntiTunnelingAndSpikeReject() {
        val collider = PopGamePhysics.SweptCollisionTracker()
        val bubCx = 960f
        val bubCy = 540f
        val bubR = 110f

        // 7 FPS 下一帧内手掌从泡泡左侧 (640, 540) 直接挥到右侧 (1280, 540)，两端点均在泡泡命中圈外！
        val p1 = listOf(com.family.tuantuantv.game.HandTouchPoint("1_R_PALM", 640f, 540f, true, 0))
        val p2 = listOf(com.family.tuantuantv.game.HandTouchPoint("1_R_PALM", 1280f, 540f, true, 0))
        assertFalse(collider.checkBubbleHit(bubCx, bubCy, bubR, p1, 0L))
        collider.commitFrame(p1, 0L)
        val sweptHit = collider.checkBubbleHit(bubCx, bubCy, bubR, p2, 140L)

        // 跨屏异常瞬移野点 (> 8 * bubR = 880px) 绝不应误爆泡泡
        val colliderSpike = PopGamePhysics.SweptCollisionTracker()
        val s1 = listOf(com.family.tuantuantv.game.HandTouchPoint("1_R_PALM", 50f, 540f, true, 0))
        val s2 = listOf(com.family.tuantuantv.game.HandTouchPoint("1_R_PALM", 1850f, 540f, true, 0))
        colliderSpike.commitFrame(s1, 0L)
        val spikeRejected = !colliderSpike.checkBubbleHit(bubCx, bubCy, bubR, s2, 140L)

        val ok = sweptHit && spikeRejected
        record(
            "S4",
            "极速一帧穿泡反穿模+野点瞬移防护",
            ok,
            "640px横扫命中=$sweptHit, 1800px野点拦截=$spikeRejected"
        )
        assertTrue("Swept segment must catch fast swipe tunneling", sweptHit)
        assertTrue("Extreme teleport spike must not pop bubble", spikeRejected)
    }

    @Test
    fun sim05_adaptiveSmoothingResponsivenessAndSpikeSuppression() {
        val filter = PoseSmoothingFilter(alpha = 0.42f, maxJumpDelta = 0.28f)
        val base = MutableList(33) { NormPoint(0.50f, 0.50f, 0.9f) }
        filter.filter(base)

        // 1. 静止微抖 (0.008) 应该强滤波
        val jitter = base.toMutableList().apply { this[16] = NormPoint(0.508f, 0.50f, 0.9f) }
        val jitterDelta = abs(filter.filter(jitter)[16].x - 0.50f)

        // 2. 高速挥手 (delta=0.20) 单帧应该快速跟进 >= 70%
        val swipe = base.toMutableList().apply { this[16] = NormPoint(0.708f, 0.50f, 0.9f) }
        val swipeOut = filter.filter(swipe)[16].x
        val followRatio = (swipeOut - 0.50f) / 0.208f

        // 3. 单点极大野点 (0.50 -> 0.95) 仍被强力抑制
        val singleFilter = PoseSmoothingFilter(alpha = 0.40f, maxJumpDelta = 0.25f)
        singleFilter.filter(listOf(NormPoint(0.50f, 0.50f, 1f)))
        val spikeOut = singleFilter.filter(listOf(NormPoint(0.95f, 0.50f, 1f)))[0].x

        val ok = jitterDelta < 0.004f && followRatio >= 0.70f && spikeOut < 0.62f
        record(
            "S5",
            "速度自适应滤波(防抖+低延迟+野点抑制)",
            ok,
            "微抖输出=${"%.4f".format(jitterDelta)}, 快挥单帧跟进=${"%.1f".format(followRatio * 100)}%, 野点抑制后=${"%.3f".format(spikeOut)}"
        )
        assertTrue("Small jitter should stay tightly damped", jitterDelta < 0.004f)
        assertTrue("Fast hand swipe should follow >= 70% in 1 frame, got $followRatio", followRatio >= 0.70f)
        assertTrue("Single spike must remain suppressed, got $spikeOut", spikeOut < 0.62f)
    }

    @Test
    fun sim06_poseMimicAndRedLightHandsUpNoFalseExit() {
        val giraffe = SyntheticSceneActors.childPose(cx = 0.50f, headY = 0.60f, shoulderW = 0.14f, lx = 0.42f, ly = 0.48f, rx = 0.58f, ry = 0.48f, baseVis = 0.9f, handVis = 0.9f)
        val cheerV = SyntheticSceneActors.childPose(cx = 0.50f, headY = 0.60f, shoulderW = 0.14f, lx = 0.34f, ly = 0.53f, rx = 0.66f, ry = 0.53f, baseVis = 0.9f, handVis = 0.9f)

        val giraffeScore = PoseMimicEvaluator.evaluate(MimicPose.GIRAFFE_REACH, giraffe)
        val cheerScore = PoseMimicEvaluator.evaluate(MimicPose.SUPER_CHEER_V, cheerV)

        // 同时确认代码契约：PopGameActivity / PoseMimicGameActivity / RedLightGameActivity 不再触发 BOTH_HANDS_EXIT -> finish()
        val uiDir = File("src/main/java/com/family/tuantuantv/ui")
        val popSrc = File(uiDir, "PopGameActivity.kt").readText(Charsets.UTF_8)
        val mimicSrc = File(uiDir, "PoseMimicGameActivity.kt").readText(Charsets.UTF_8)
        val redSrc = File(uiDir, "RedLightGameActivity.kt").readText(Charsets.UTF_8)
        val noFalseExit = !popSrc.contains("GestureTrigger.BOTH_HANDS_EXIT ->") &&
            !mimicSrc.contains("GestureTrigger.BOTH_HANDS_EXIT ->") &&
            !redSrc.contains("GestureTrigger.BOTH_HANDS_EXIT ->")

        val ok = giraffeScore >= 0.9f && cheerScore >= 0.9f && noFalseExit
        record(
            "S6",
            "模仿秀/木头人/泡泡双手高举防误退契约",
            ok,
            "长颈鹿分=${"%.2f".format(giraffeScore)}, 超人V分=${"%.2f".format(cheerScore)}, 三大游戏禁用误退=$noFalseExit"
        )
        assertTrue(ok)
    }

    @Test
    fun sim07_rhythmBandLowVisGuardAndPrimaryTrackerChildBias() {
        val rhythmSrc = File("src/main/java/com/family/tuantuantv/ui/RhythmBandActivity.kt").readText(Charsets.UTF_8)
        val hasLowVisGuard = rhythmSrc.contains("vis < 0.30f")

        // PrimaryPlayerTracker：先跟住举手宝宝，下一帧大人从旁路过 -> 不抢焦点
        val pt = PrimaryPlayerTracker()
        val child = SyntheticSceneActors.childPose(cx = 0.48f, headY = 0.56f, shoulderW = 0.14f, lx = 0.38f, ly = 0.72f, rx = 0.56f, ry = 0.44f, baseVis = 0.85f, handVis = 0.85f)
        val adult = SyntheticSceneActors.adultPose(cx = 0.74f, headY = 0.28f, shoulderW = 0.27f, lx = 0.62f, ly = 0.62f, rx = 0.86f, ry = 0.62f)
        val p1 = pt.selectPrimary(listOf(adult, child))
        val p2 = pt.selectPrimary(listOf(adult.toMutableList(), child))
        val stayedOnChild = p1 != null && p2 != null && p1.shoulderWidth < 0.20f && p2.shoulderWidth < 0.20f

        val ok = hasLowVisGuard && stayedOnChild
        record(
            "S7",
            "节奏乐队低可见度防护+前景追踪防大人抢镜",
            ok,
            "低可见度门控=$hasLowVisGuard, 大人路过保持锁宝宝=$stayedOnChild"
        )
        assertTrue(ok)
    }

    @Test
    fun sim08_voiceIntentsMagnetAndEyeCareRegression() {
        val checks = listOf(
            "拍泡泡" to AppAction.StartPopGame("animal"),
            "一二三木头人" to AppAction.StartRedLightGame,
            "动物模仿秀" to AppAction.StartPoseMimicGame,
            "回树屋" to AppAction.GoTreehouse,
            "回主页" to AppAction.GoTreehouse,
            "大声一点" to AppAction.VolumeDelta(+2)
        )
        var voiceOk = 0
        for ((phrase, expected) in checks) {
            val got = VoiceIntentParser.parse(phrase, emptyList(), inReaderScene = false)
            val match = when (expected) {
                is AppAction.StartPopGame -> got is AppAction.StartPopGame
                is AppAction.VolumeDelta -> got is AppAction.VolumeDelta && got.deltaSteps > 0
                else -> got == expected
            }
            if (match) voiceOk++
        }

        // 磁吸与护眼回归
        val hit = MagneticTargetFinder.findNearestRect(
            rects = listOf(MagneticRect("play", 200f, 300f, 500f, 500f)),
            overlayWidth = 1920,
            overlayHeight = 1080,
            normX = 520f / 1920f,
            normY = 400f / 1080f,
            magnetPadPx = 64f
        )
        assertNotNull(hit)

        val eye = EyeCareStateMachine(shoulderThreshold = 0.40f, darkLumaThreshold = 35)
        eye.update(true, 0.46f, 0.15f, 120, 0L)
        val tooClose = eye.update(true, 0.46f, 0.15f, 120, 2200L)

        // 2D 幽灵手防误触发回归
        val cursor = PalmFistCursorController(free2DMode = true)
        cursor.applyRemoteFreeSettings("standard", dwellEnabled = true, dwellMs = 850)
        val ghost = DetectedHand(0.5f, 0.5f, 0.05f, "None", 0f, 0f, poseRaised = true, handVerified = false)
        val ghostOut = cursor.update(listOf(ghost), true, 1000L, "card_0")

        val ok = voiceOk == checks.size && hit?.id == "play" && tooClose.distanceState == EyeCareDistanceState.TOO_CLOSE && !ghostOut.visible
        record(
            "S8",
            "语音意图+磁吸+护眼+防幽灵回归检查",
            ok,
            "语音命中=$voiceOk/${checks.size}, 磁吸=${hit?.id}, 护眼暂停=${tooClose.justEnteredTooClose}, 幽灵拦截=${!ghostOut.visible}"
        )
        assertTrue(ok)
    }
}
