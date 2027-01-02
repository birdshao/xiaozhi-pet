package com.family.tuantuantv

import com.family.tuantuantv.vision.DetectedHand
import com.family.tuantuantv.vision.EyeCareDistanceState
import com.family.tuantuantv.vision.EyeCareStateMachine
import com.family.tuantuantv.vision.GestureAndPositionDetector
import com.family.tuantuantv.vision.GestureTrigger
import com.family.tuantuantv.vision.HandCursorPhase
import com.family.tuantuantv.vision.HomeHandCursorController
import com.family.tuantuantv.vision.MimicPose
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.NormPoint
import com.family.tuantuantv.vision.PalmFistCursorController
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.PoseMimicEvaluator
import com.family.tuantuantv.vision.PoseSmoothingFilter
import com.family.tuantuantv.vision.PrimaryPlayerTracker
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class VisionAlgorithmsTest {

    private fun makePose(cx: Float, shoulderW: Float, headY: Float, lwY: Float, rwY: Float, rwX: Float = cx + 0.1f): List<NormPoint> {
        val list = MutableList(33) { NormPoint(cx, headY + 0.2f, 0.9f) }
        list[0] = NormPoint(cx, headY, 0.95f)
        list[7] = NormPoint(cx - shoulderW * 0.25f, headY, 0.9f)
        list[8] = NormPoint(cx + shoulderW * 0.25f, headY, 0.9f)
        list[11] = NormPoint(cx - shoulderW / 2f, headY + 0.12f, 0.95f)
        list[12] = NormPoint(cx + shoulderW / 2f, headY + 0.12f, 0.95f)
        list[15] = NormPoint(cx - 0.1f, lwY, 0.95f)
        list[16] = NormPoint(rwX, rwY, 0.95f)
        return list
    }

    @Test
    fun primaryTrackerLocksForegroundChildOverSofaGrandparent() {
        val tracker = PrimaryPlayerTracker()
        // 索引 0：3.5 米外沙发上静坐的老人（肩宽小，手垂放）
        val sofaElder = makePose(cx = 0.80f, shoulderW = 0.11f, headY = 0.30f, lwY = 0.65f, rwY = 0.65f)
        // 索引 1：电视前 2 米挥手的小宝宝（肩宽较大、靠画面中间、举起右手）
        val activeChild = makePose(cx = 0.48f, shoulderW = 0.24f, headY = 0.45f, lwY = 0.68f, rwY = 0.35f)

        val chosen = tracker.selectPrimary(listOf(sofaElder, activeChild))
        assertNotNull(chosen)
        assertEquals(1, chosen!!.poseIndex)
        assertTrue(chosen.reachTopY < chosen.headY)
        assertTrue(chosen.reachBottomY > chosen.shoulderY)
    }

    @Test
    fun eyeCareStateMachineDebounceAndDarkRoom() {
        val sm = EyeCareStateMachine(shoulderThreshold = 0.40f, darkLumaThreshold = 35)
        // 短暂靠近 1.5s 不应误暂停
        assertFalse(sm.update(true, 0.46f, 0.15f, 120, 0L).justEnteredTooClose)
        assertFalse(sm.update(true, 0.46f, 0.15f, 120, 1500L).justEnteredTooClose)
        // 持续满 2.0s 触发温柔暂停
        val hit = sm.update(true, 0.46f, 0.15f, 120, 2100L)
        assertTrue(hit.justEnteredTooClose)
        assertEquals(EyeCareDistanceState.TOO_CLOSE, hit.distanceState)

        // 退后连续 1.8s 自动恢复
        assertFalse(sm.update(true, 0.25f, 0.10f, 120, 2500L).justReturnedSafe)
        val back = sm.update(true, 0.25f, 0.10f, 120, 4400L)
        assertTrue(back.justReturnedSafe)
        assertEquals(EyeCareDistanceState.SAFE, back.distanceState)

        // 客厅暗光持续 5s 提醒开灯
        assertFalse(sm.update(true, 0.25f, 0.10f, 20, 5000L).shouldRemindDarkRoom)
        assertTrue(sm.update(true, 0.25f, 0.10f, 20, 10200L).shouldRemindDarkRoom)
        // 冷却期内不刷屏
        assertFalse(sm.update(true, 0.25f, 0.10f, 20, 20000L).shouldRemindDarkRoom)
    }

    @Test
    fun gestureDetectorHoldConfirmRaiseHandListenAndSwipe() {
        val tracker = PrimaryPlayerTracker()
        val det = GestureAndPositionDetector(zoneCount = 3)
        // 举起右手连续帧累积满 1.2s -> HOLD_CONFIRM（V34.0 单帧 dt 钳制 <=400ms 防跳变）
        val poseHandUp = makePose(cx = 0.5f, shoulderW = 0.24f, headY = 0.42f, lwY = 0.72f, rwY = 0.32f)
        val player = tracker.selectPrimary(listOf(poseHandUp))
        assertEquals(GestureTrigger.NONE, det.update(player, true, 0L, enableHoldConfirm = true).trigger)
        det.update(player, true, 300L, enableHoldConfirm = true)
        det.update(player, true, 600L, enableHoldConfirm = true)
        det.update(player, true, 900L, enableHoldConfirm = true)
        val confirmed = det.update(player, true, 1250L, enableHoldConfirm = true)
        assertEquals(GestureTrigger.HOLD_CONFIRM, confirmed.trigger)

        // 阅读页开启 0.8s 举手发言
        det.reset()
        assertEquals(GestureTrigger.NONE, det.update(player, true, 2000L, enableRaiseHandListen = true, enableHoldConfirm = false).trigger)
        det.update(player, true, 2300L, enableRaiseHandListen = true, enableHoldConfirm = false)
        det.update(player, true, 2600L, enableRaiseHandListen = true, enableHoldConfirm = false)
        val listen = det.update(player, true, 2850L, enableRaiseHandListen = true, enableHoldConfirm = false)
        assertEquals(GestureTrigger.RAISE_HAND_LISTEN, listen.trigger)
    }

    @Test
    fun poseSmoothingSuppressesSingleFrameSpike() {
        val filter = PoseSmoothingFilter(alpha = 0.4f, maxJumpDelta = 0.25f)
        val p0 = listOf(NormPoint(0.50f, 0.50f, 1f))
        assertEquals(0.50f, filter.filter(p0)[0].x, 0.001f)
        val spike = listOf(NormPoint(0.95f, 0.50f, 1f))
        val out = filter.filter(spike)[0]
        // 单帧野点被显著抑制，不会直接跳到 0.95
        assertTrue(out.x < 0.62f)
    }

    @Test
    fun multiPlayerTrackerPreventsIdSwapAndIsolatesBystanderMotion() {
        val tracker = MultiPlayerTracker()
        tracker.setMode(PlayerSelectMode.LOCK_ONE)

        val childLeft = makePose(cx = 0.30f, shoulderW = 0.22f, headY = 0.46f, lwY = 0.66f, rwY = 0.30f) // 举手宝宝
        val adultRight = makePose(cx = 0.75f, shoulderW = 0.26f, headY = 0.28f, lwY = 0.68f, rwY = 0.68f)

        val f1 = tracker.update(listOf(childLeft, adultRight), nowMs = 0L)
        assertEquals(2, f1.size)
        val locked1 = f1.first { it.isActive }
        assertTrue(locked1.centerX < 0.4f) // 初始锁定举手宝宝

        // 下一帧 MediaPipe 故意互换数组顺序，且右侧大人大幅挥手移动 -> 必须不串台，且锁定仍死死跟住左侧宝宝！
        val adultMoved = makePose(cx = 0.72f, shoulderW = 0.26f, headY = 0.28f, lwY = 0.20f, rwY = 0.20f)
        val f2 = tracker.update(listOf(adultMoved, childLeft), nowMs = 80L)
        val locked2 = f2.first { it.isActive }
        val bystander2 = f2.first { !it.isActive }
        assertEquals(locked1.trackId, locked2.trackId)
        assertTrue(locked2.motionEnergy < 0.005f)  // 宝宝站着不动，运动能量不受大人大幅挥手污染！
        assertTrue(bystander2.motionEnergy > 0.02f) // 大人的运动能量只算在旁观者自己头上

        // 遥控器一键换玩家 -> 切换到右侧大人
        val switched = tracker.cycleNextPlayer(mirrorX = false)
        assertNotNull(switched)
        assertEquals(bystander2.trackId, switched!!.trackId)
        val f3 = tracker.update(listOf(adultMoved, childLeft), nowMs = 160L)
        assertEquals(bystander2.trackId, f3.first { it.isActive }.trackId)
    }

    @Test
    fun homeHandCursorNeverMisfiresWhenStandingIdle() {
        val tracker = MultiPlayerTracker()
        val ctrl = HomeHandCursorController(cardCount = 4)

        // 场景1：人只是站着不动（双手自然垂放或在胸口拿遥控器：y=0.52 > shoulderY 0.42）持续 5 秒 -> 绝不激活、绝不误选！
        val standing = makePose(cx = 0.50f, shoulderW = 0.24f, headY = 0.30f, lwY = 0.56f, rwY = 0.50f)
        for (t in 0L..5000L step 100L) {
            val p = tracker.update(listOf(standing), t).first()
            val st = ctrl.update(p, mirrorX = true, nowMs = t)
            assertFalse("Standing still must never show cursor", st.visible)
            assertEquals(-1, st.confirmedCardIndex)
        }

        // 场景2：明确高举右手过肩（rwY=0.22 < shoulderY-0.05=0.37）连续举过 0.6s 才稳定唤醒光标
        val raised = makePose(cx = 0.50f, shoulderW = 0.24f, headY = 0.30f, lwY = 0.60f, rwY = 0.22f, rwX = 0.72f)
        val pEarly = tracker.update(listOf(raised), 5100L).first()
        assertFalse(ctrl.update(pEarly, mirrorX = true, nowMs = 5100L).visible)
        var stEngaged = ctrl.update(pEarly, mirrorX = true, nowMs = 5150L)
        for (t in 5200L..6000L step 100L) {
            val pt = tracker.update(listOf(raised), t).first()
            stEngaged = ctrl.update(pt, mirrorX = true, nowMs = t)
        }
        assertTrue(stEngaged.visible)
        assertEquals(-1, stEngaged.confirmedCardIndex)

        // 场景3：手一放下（回到胸腹），连续 3 帧内光标立即熄灭且清零，绝不残留触发
        val dropped = makePose(cx = 0.50f, shoulderW = 0.24f, headY = 0.30f, lwY = 0.60f, rwY = 0.58f)
        var stDrop = stEngaged
        for (t in 6100L..6400L step 100L) {
            val pd = tracker.update(listOf(dropped), t).first()
            stDrop = ctrl.update(pd, mirrorX = true, nowMs = t)
        }
        assertFalse(stDrop.visible)
        assertEquals(0f, stDrop.dwellProgress, 0.001f)
    }

    @Test
    fun palmToFistCursorRequiresWaveToWakeNeverMisfiresAndHidesOnDrop() {
        val ctrl = PalmFistCursorController(cardCount = 4)
        val staticOpenPalm = DetectedHand(0.55f, 0.42f, 0.10f, "Open_Palm", 0.92f, 1.85f)
        val lowWaveL = DetectedHand(0.42f, 0.88f, 0.10f, "Open_Palm", 0.92f, 1.85f)
        val lowWaveR = DetectedHand(0.62f, 0.88f, 0.10f, "Open_Palm", 0.92f, 1.85f)
        val sofaTinyWaveL = DetectedHand(0.42f, 0.42f, 0.010f, "Open_Palm", 0.92f, 1.85f)
        val sofaTinyWaveR = DetectedHand(0.62f, 0.42f, 0.010f, "Open_Palm", 0.92f, 1.85f)

        // 1. 静止张掌 5 秒、低位挥手、极远噪点小手挥手 -> 0% 误唤醒！
        for (t in 0L..5000L step 200L) {
            assertFalse(ctrl.update(listOf(staticOpenPalm), mirrorX = true, nowMs = t).visible)
        }
        assertFalse(ctrl.update(listOf(lowWaveL), mirrorX = true, nowMs = 5100L).visible)
        assertFalse(ctrl.update(listOf(lowWaveR), mirrorX = true, nowMs = 5250L).visible)
        assertFalse(ctrl.update(listOf(lowWaveL), mirrorX = true, nowMs = 5400L).visible)
        assertFalse(ctrl.update(listOf(sofaTinyWaveL), mirrorX = true, nowMs = 5500L).visible)
        assertFalse(ctrl.update(listOf(sofaTinyWaveR), mirrorX = true, nowMs = 5650L).visible)
        assertFalse(ctrl.update(listOf(sofaTinyWaveL), mirrorX = true, nowMs = 5800L).visible)

        // 2. 3 岁宝宝在 2.5m 处小手（handSize=0.022）左右轻挥，中间穿插 2 帧模糊掉帧 -> 依然稳健唤出猫爪！
        val waveA = DetectedHand(0.52f, 0.42f, 0.022f, "Open_Palm", 0.80f, 1.70f)
        val waveB = DetectedHand(0.43f, 0.42f, 0.022f, "Open_Palm", 0.80f, 1.70f)
        val waveC = DetectedHand(0.54f, 0.42f, 0.022f, "Open_Palm", 0.80f, 1.70f)
        assertFalse(ctrl.update(listOf(waveA), mirrorX = true, nowMs = 6000L).visible)
        val midWave = ctrl.update(listOf(waveB), mirrorX = true, nowMs = 6180L)
        assertFalse(midWave.visible)
        assertEquals(0.5f, midWave.waveProgress, 0.01f)
        // 模拟挥手最快瞬间 2 帧运动模糊漏检（emptyList）-> 绝不把 waveReversals 清零！
        assertEquals(0.5f, ctrl.update(emptyList(), mirrorX = true, nowMs = 6240L).waveProgress, 0.01f)
        assertEquals(0.5f, ctrl.update(emptyList(), mirrorX = true, nowMs = 6300L).waveProgress, 0.01f)
        val awake = ctrl.update(listOf(waveC), mirrorX = true, nowMs = 6380L)
        assertTrue(awake.visible)
        assertTrue(awake.justEngaged)
        assertEquals(HandCursorPhase.AIMING_PALM, awake.phase)

        // 3. 唤醒后横移即使手掌略侧（extensionRatio=1.12, gesture=None）也不误判握拳、丝滑移动且永不自动点击！
        val tiltedMove = DetectedHand(0.32f, 0.44f, 0.10f, "None", 0.0f, 1.12f)
        for (t in 6500L..8500L step 200L) {
            val st = ctrl.update(listOf(tiltedMove), mirrorX = true, nowMs = t)
            assertTrue(st.visible)
            assertEquals(HandCursorPhase.AIMING_PALM, st.phase)
            assertEquals(-1, st.confirmedCardIndex)
        }

        // 4. 停稳并明确握拳保持 280ms -> 立刻精准确认当前卡片，持续握拳不重复连点！
        val closedFist = DetectedHand(0.32f, 0.44f, 0.10f, "Closed_Fist", 0.88f, 0.90f)
        val g1 = ctrl.update(listOf(closedFist), mirrorX = true, nowMs = 8700L)
        assertEquals(HandCursorPhase.GRABBING_FIST, g1.phase)
        assertEquals(-1, g1.confirmedCardIndex)

        val g2 = ctrl.update(listOf(closedFist), mirrorX = true, nowMs = 8990L)
        assertEquals(HandCursorPhase.GRAB_TRIGGERED, g2.phase)
        assertTrue(g2.confirmedCardIndex in 0..3)

        val g3 = ctrl.update(listOf(closedFist), mirrorX = true, nowMs = 9250L)
        assertEquals(-1, g3.confirmedCardIndex)

        // 5. 手自然放下（y=0.86）>= 260ms -> 猫爪立刻自动隐藏！
        val dropped = DetectedHand(0.32f, 0.86f, 0.10f, "None", 0.0f, 1.30f)
        ctrl.update(listOf(dropped), mirrorX = true, nowMs = 9350L)
        val hidden = ctrl.update(listOf(dropped), mirrorX = true, nowMs = 9660L)
        assertFalse(hidden.visible)
        assertEquals(HandCursorPhase.IDLE, hidden.phase)
    }

    @Test
    fun childHeightAdaptiveReachBoxReachesTopOfBookshelfAndSurvivesFistFlicker() {
        val ctrl = PalmFistCursorController(free2DMode = true)
        // 模拟 95cm 3 岁小朋友站在 2.5m 处：头在 y=0.60，肩在 y=0.70，互动盒 Y=[0.55, 0.83]，X=[0.30, 0.70]
        fun childHand(x: Float, y: Float, gesture: String = "Open_Palm", score: Float = 0.85f, raised: Boolean = true) =
            DetectedHand(
                palmCenterX = x, palmCenterY = y, handSize = 0.045f,
                cannedGesture = gesture, cannedScore = score,
                extensionRatio = if (gesture == "Closed_Fist") 0.92f else 1.75f,
                poseRaised = raised,
                reachLeftX = 0.30f, reachRightX = 0.70f,
                reachTopY = 0.55f, reachBottomY = 0.83f,
                hasBodyReachBox = true
            )

        // 1. 宝宝在画面下半区（y=0.74，原本会被成人阈值误判放下！）轻挥 1 下 -> 顺利唤醒！
        ctrl.update(listOf(childHand(0.50f, 0.74f)), mirrorX = true, nowMs = 0L)
        ctrl.update(listOf(childHand(0.42f, 0.74f)), mirrorX = true, nowMs = 150L)
        val awake = ctrl.update(listOf(childHand(0.52f, 0.74f)), mirrorX = true, nowMs = 300L)
        assertTrue(awake.visible)

        // 2. 宝宝举手到自己额头高度（y=0.56）-> 绘本馆 2D 光标轻松到达屏幕最顶端（normY < 0.18）！
        var topSt = awake
        for (t in 360L..760L step 80L) {
            topSt = ctrl.update(listOf(childHand(0.52f, 0.56f)), mirrorX = true, nowMs = t)
        }
        assertTrue("Child raising hand to own forehead must reach top of bookshelf, got ${topSt.normY}", topSt.normY < 0.18f)

        // 3. 即使单帧 cannedGesture="None" 且因斜指镜头导致 extensionRatio 偏小（curledFingerCount=0）也绝不误触发握拳！
        val fakeNone = DetectedHand(
            palmCenterX = 0.52f, palmCenterY = 0.56f, handSize = 0.045f,
            cannedGesture = "None", cannedScore = 0f, extensionRatio = 0.88f,
            poseRaised = true, reachLeftX = 0.30f, reachRightX = 0.70f,
            reachTopY = 0.55f, reachBottomY = 0.83f, hasBodyReachBox = true,
            curledFingerCount = 0
        )
        assertFalse(fakeNone.isClosedFist)

        // 3b. 3 岁小肉手真正握拳（4 指指尖全部内扣过中节 PIP，即使神经网络输出 None 也能稳健识别！）
        val toddlerCurledFist = DetectedHand(
            palmCenterX = 0.52f, palmCenterY = 0.56f, handSize = 0.045f,
            cannedGesture = "None", cannedScore = 0f, extensionRatio = 1.02f,
            poseRaised = true, reachLeftX = 0.30f, reachRightX = 0.70f,
            reachTopY = 0.55f, reachBottomY = 0.83f, hasBodyReachBox = true,
            curledFingerCount = 4
        )
        assertTrue(toddlerCurledFist.isClosedFist)

        // 4. 真正握拳途中穿插 1 帧 None 闪烁 -> 漏桶抗闪烁不断链，继续握住 1 帧后稳稳触发 grabTriggered！
        ctrl.update(listOf(childHand(0.52f, 0.56f, "Closed_Fist", 0.82f)), mirrorX = true, nowMs = 840L)
        ctrl.update(listOf(childHand(0.52f, 0.56f, "Closed_Fist", 0.82f)), mirrorX = true, nowMs = 940L)
        // 闪烁 1 帧 None（60ms）不归零
        val flick = ctrl.update(listOf(fakeNone), mirrorX = true, nowMs = 1000L)
        assertEquals(HandCursorPhase.GRABBING_FIST, flick.phase)
        ctrl.update(listOf(childHand(0.52f, 0.56f, "Closed_Fist", 0.82f)), mirrorX = true, nowMs = 1100L)
        val done = ctrl.update(listOf(childHand(0.52f, 0.56f, "Closed_Fist", 0.82f)), mirrorX = true, nowMs = 1220L)
        assertTrue(done.grabTriggered)

        // 5. 宝宝放下小手（poseRaised=false）>= 260ms -> 猫爪立刻自动消失！
        ctrl.update(listOf(childHand(0.52f, 0.88f, "None", 0f, raised = false)), mirrorX = true, nowMs = 1300L)
        val gone = ctrl.update(listOf(childHand(0.52f, 0.88f, "None", 0f, raised = false)), mirrorX = true, nowMs = 1600L)
        assertFalse(gone.visible)
    }

    @Test
    fun poseMimicEvaluatorRecognizesAllSixPosesFor95cmToddlerAndRejectsStandingIdle() {
        // 95cm 小朋友骨架基线：头 y=0.60，肩宽 0.14，肩 y=0.68
        val idleToddler = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.60f, lwY = 0.84f, rwY = 0.84f)
        for (pose in MimicPose.entries) {
            assertTrue("Idle standing should not trigger ${pose.name}", PoseMimicEvaluator.evaluate(pose, idleToddler) < 0.5f)
        }

        // 1. 长颈鹿摘叶子：双手举过头顶
        val giraffe = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.60f, lwY = 0.50f, rwY = 0.50f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.GIRAFFE_REACH, giraffe) >= 0.9f)

        // 2. 小飞机展翅飞：双臂左右平展 >= 2 倍肩宽
        val airplane = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.60f, lwY = 0.68f, rwY = 0.68f, rwX = 0.72f).toMutableList()
        airplane[15] = NormPoint(0.28f, 0.68f, 0.95f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.AIRPLANE_T, airplane) >= 0.9f)

        // 3. 摘星星举高高：单手举过头
        val oneHand = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.60f, lwY = 0.82f, rwY = 0.50f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.ONE_HAND_STAR, oneHand) >= 0.9f)

        // 4. 小企鹅摇摇摆：肩膀明显倾斜
        val penguin = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.60f, lwY = 0.82f, rwY = 0.82f).toMutableList()
        penguin[11] = NormPoint(0.43f, 0.65f, 0.95f)
        penguin[12] = NormPoint(0.57f, 0.72f, 0.95f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.PENGUIN_TILT, penguin) >= 0.8f)

        // 5. 大象拍拍头：双手贴近小脑袋
        val elephant = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.60f, lwY = 0.60f, rwY = 0.60f, rwX = 0.55f).toMutableList()
        elephant[15] = NormPoint(0.45f, 0.60f, 0.95f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.ELEPHANT_HEAD, elephant) >= 0.9f)

        // 6. 超人大风车：双臂举高张开 V 字
        val cheerV = makePose(cx = 0.50f, shoulderW = 0.14f, headY = 0.60f, lwY = 0.54f, rwY = 0.54f, rwX = 0.66f).toMutableList()
        cheerV[15] = NormPoint(0.34f, 0.54f, 0.95f)
        assertTrue(PoseMimicEvaluator.evaluate(MimicPose.SUPER_CHEER_V, cheerV) >= 0.9f)
    }

    @Test
    fun gestureComfortPresetsTuneFistHoldAndWaveSpan() {
        val easy = PalmFistCursorController(cardCount = 4).apply { applyPreset("child_easy") }
        val strict = PalmFistCursorController(cardCount = 4).apply { applyPreset("strict") }

        val w1 = DetectedHand(0.50f, 0.45f, 0.10f, "Open_Palm", 0.9f, 1.8f)
        val w2 = DetectedHand(0.46f, 0.45f, 0.10f, "Open_Palm", 0.9f, 1.8f) // 仅 0.04 小幅挥手
        val w3 = DetectedHand(0.505f, 0.45f, 0.10f, "Open_Palm", 0.9f, 1.8f)

        easy.update(listOf(w1), true, 0L)
        easy.update(listOf(w2), true, 120L)
        assertTrue("child_easy should wake on gentle 0.04 wave", easy.update(listOf(w3), true, 240L).visible)

        strict.update(listOf(w1), true, 0L)
        strict.update(listOf(w2), true, 120L)
        assertFalse("strict should ignore tiny 0.04 wave", strict.update(listOf(w3), true, 240L).visible)

        // child_easy 握拳 210ms 即可秒选
        val fist = DetectedHand(0.505f, 0.45f, 0.10f, "Closed_Fist", 0.9f, 0.9f, curledFingerCount = 4)
        easy.update(listOf(w3), true, 300L)
        easy.update(listOf(fist), true, 360L)
        easy.update(listOf(fist), true, 460L)
        val grab = easy.update(listOf(fist), true, 570L)
        assertEquals(HandCursorPhase.GRAB_TRIGGERED, grab.phase)
    }

    @Test
    fun multiPlayerReadyGateIgnoresSofaBystanderAndTracksAbsence() {
        val tracker = MultiPlayerTracker()
        tracker.setMode(PlayerSelectMode.LOCK_ONE)
        tracker.beginReadyLobby(nowMs = 0L)

        // 旁观老人双手垂放看电视 2 秒 -> 报到阶段严禁自动乱锁！
        val sofaAdult = makePose(cx = 0.72f, shoulderW = 0.24f, headY = 0.30f, lwY = 0.65f, rwY = 0.65f)
        val childStill = makePose(cx = 0.48f, shoulderW = 0.20f, headY = 0.45f, lwY = 0.68f, rwY = 0.68f)
        for (t in 0L..2000L step 200L) {
            val res = tracker.update(listOf(sofaAdult, childStill), nowMs = t)
            assertTrue(res.none { it.isActive })
            assertFalse(tracker.isReadyLobbyComplete())
        }

        // 宝宝举起小手满 0.75s -> 立刻完成单人报到锁定，旁观老人仍保持旁观！
        val childRaise = makePose(cx = 0.48f, shoulderW = 0.20f, headY = 0.45f, lwY = 0.68f, rwY = 0.30f)
        tracker.update(listOf(sofaAdult, childRaise), nowMs = 2100L)
        val joinedRes = tracker.update(listOf(sofaAdult, childRaise), nowMs = 2900L)
        assertTrue(tracker.isReadyLobbyComplete())
        assertEquals(1, tracker.joinedReadyCount())
        val active = joinedRes.first { it.isActive }
        assertTrue(active.centerX < 0.55f)

        tracker.finishReadyLobby(nowMs = 2900L)
        // 主角跑出画面 4 秒（空帧） -> activePlayerMissingMs >= 3500ms 触发温柔呼唤
        tracker.update(emptyList(), nowMs = 7000L)
        assertTrue(tracker.activePlayerMissingMs(7000L) >= 3500L)
    }

    @Test
    fun palmFist2DModeMapsScreenCoordinatesAndFreezesOnGrab() {
        val ctrl = PalmFistCursorController(free2DMode = true)
        val w1 = DetectedHand(0.70f, 0.30f, 0.11f, "Open_Palm", 0.90f, 1.80f)
        val w2 = DetectedHand(0.58f, 0.30f, 0.11f, "Open_Palm", 0.90f, 1.80f)
        val w3 = DetectedHand(0.70f, 0.30f, 0.11f, "Open_Palm", 0.90f, 1.80f)
        ctrl.update(listOf(w1), mirrorX = true, nowMs = 0L)
        ctrl.update(listOf(w2), mirrorX = true, nowMs = 150L)
        val engaged = ctrl.update(listOf(w3), mirrorX = true, nowMs = 300L)
        assertTrue(engaged.visible)
        assertTrue(engaged.justEngaged)
        assertEquals(HandCursorPhase.AIMING_PALM, engaged.phase)
        assertFalse(engaged.grabTriggered)

        // 先稳停一帧，再握拳确认
        val steady = ctrl.update(listOf(w3), mirrorX = true, nowMs = 380L)
        val lockedX = steady.normX
        val lockedY = steady.normY

        val fistDrift1 = DetectedHand(0.68f, 0.31f, 0.11f, "Closed_Fist", 0.90f, 0.92f)
        val grab1 = ctrl.update(listOf(fistDrift1), mirrorX = true, nowMs = 460L)
        assertEquals(HandCursorPhase.GRABBING_FIST, grab1.phase)
        assertEquals(lockedX, grab1.normX, 0.02f)
        assertEquals(lockedY, grab1.normY, 0.02f)

        val grab2 = ctrl.update(listOf(fistDrift1), mirrorX = true, nowMs = 720L)
        assertTrue(grab2.grabTriggered)
        assertEquals(HandCursorPhase.GRAB_TRIGGERED, grab2.phase)

        // 不松手不重复触发
        val grab3 = ctrl.update(listOf(fistDrift1), mirrorX = true, nowMs = 950L)
        assertFalse(grab3.grabTriggered)
    }

    @Test
    fun v16SteadyPalmEngageDwellClickAndCrossPageContinuity() {
        val ctrl = PalmFistCursorController(free2DMode = true)
        ctrl.applyRemoteFreeSettings(preset = "standard", dwellEnabled = true, dwellMs = 850)

        // 1. V16.0 稳举张掌 0.42s 即唤醒猫爪（无需大幅度左右挥手）
        val openPalm = DetectedHand(0.55f, 0.42f, 0.08f, "Open_Palm", 0.86f, 1.80f)
        val e1 = ctrl.update(listOf(openPalm), mirrorX = true, nowMs = 10_000L, hoveredTargetId = null)
        assertFalse(e1.visible)
        assertTrue(e1.engageProgress > 0f)
        ctrl.update(listOf(openPalm), mirrorX = true, nowMs = 10_220L, hoveredTargetId = null)
        val e3 = ctrl.update(listOf(openPalm), mirrorX = true, nowMs = 10_450L, hoveredTargetId = null)
        assertTrue("Steady open palm should engage cursor smoothly", e3.visible)
        assertTrue(e3.justEngaged)

        // 2. 纯 4 指弯曲但无神经网络握拳标签（如侧手移动）绝不误触发握拳
        val sideHand = DetectedHand(0.55f, 0.42f, 0.08f, "None", 0.0f, 1.25f, curledFingerCount = 4)
        assertFalse(sideHand.isClosedFist)

        // 3. 悬停在目标卡片 0.85s 自动触发确认（Dwell-to-Click），且不离开目标不连点
        val hoverPalm = DetectedHand(0.55f, 0.42f, 0.08f, "Open_Palm", 0.86f, 1.80f)
        var dwellHit = false
        for (t in 11_000L..12_100L step 120L) {
            val out = ctrl.update(listOf(hoverPalm), mirrorX = true, nowMs = t, hoveredTargetId = "book_1")
            if (out.grabTriggered) {
                dwellHit = true
                assertEquals(1f, out.dwellProgress, 0.01f)
                break
            }
        }
        assertTrue("Dwell-to-click must trigger after ~850ms steady hover", dwellHit)

        // 停留同一目标不再重复触发
        val repeatOut = ctrl.update(listOf(hoverPalm), mirrorX = true, nowMs = 13_500L, hoveredTargetId = "book_1")
        assertFalse("Must require leaving target before second dwell click", repeatOut.grabTriggered)

        // 4. 跨页面 6 秒接力：跳入新页面后第一帧举掌立即显示猫爪，无需重新挥手
        val page2Ctrl = PalmFistCursorController(free2DMode = true)
        page2Ctrl.applyRemoteFreeSettings(preset = "standard", dwellEnabled = true, dwellMs = 850)
        val instant = page2Ctrl.update(listOf(openPalm), mirrorX = true, nowMs = 14_200L, hoveredTargetId = null)
        assertTrue("Cross-page continuity should instantly engage within 6s", instant.visible)
    }

    @Test
    fun v16_2GhostPoseWithoutVerifiedHandNeverWakesOrDwellClicks() {
        val ctrl = PalmFistCursorController(free2DMode = true)
        ctrl.applyRemoteFreeSettings(preset = "standard", dwellEnabled = true, dwellMs = 850)

        // 模拟空沙发靠垫被骨架误检出静止假手（handVerified = false, extRatio = 0f）连续 3 秒 -> 绝对 0 唤醒、0 误点！
        val sofaGhost = DetectedHand(
            palmCenterX = 0.52f, palmCenterY = 0.72f, handSize = 0.04f,
            cannedGesture = "None", cannedScore = 0f, extensionRatio = 0f,
            poseRaised = true, hasBodyReachBox = true,
            reachTopY = 0.62f, reachBottomY = 0.94f, handVerified = false
        )
        for (t in 20_000L..23_000L step 120L) {
            val out = ctrl.update(listOf(sofaGhost), mirrorX = true, nowMs = t, hoveredTargetId = "care_food_1")
            assertFalse("Unverified ghost pose must never show cat paw", out.visible)
            assertFalse("Unverified ghost pose must never dwell click", out.grabTriggered)
            assertEquals(0f, out.engageProgress, 0.001f)
        }

        // V16.3 即使未验证的假骨架左右剧烈抖动（模拟路过人影），挥手路径也绝不能误唤猫爪！
        val ghostWaveL = sofaGhost.copy(palmCenterX = 0.40f)
        val ghostWaveR = sofaGhost.copy(palmCenterX = 0.62f)
        ctrl.update(listOf(ghostWaveL), mirrorX = true, nowMs = 23_200L)
        ctrl.update(listOf(ghostWaveR), mirrorX = true, nowMs = 23_360L)
        val ghostWaveOut = ctrl.update(listOf(ghostWaveL), mirrorX = true, nowMs = 23_520L)
        assertFalse("Unverified waving ghost pose must never engage via wave path", ghostWaveOut.visible)

        // 真人举起经 21 点神经手部确认的张开手掌（handVerified = true, Open_Palm）-> 0.45s 丝滑唤醒！
        val realPalm = DetectedHand(
            palmCenterX = 0.52f, palmCenterY = 0.42f, handSize = 0.07f,
            cannedGesture = "Open_Palm", cannedScore = 0.88f, extensionRatio = 1.80f,
            poseRaised = true, hasBodyReachBox = true, handVerified = true
        )
        ctrl.update(listOf(realPalm), mirrorX = true, nowMs = 24_000L, hoveredTargetId = "book_1")
        ctrl.update(listOf(realPalm), mirrorX = true, nowMs = 24_240L, hoveredTargetId = "book_1")
        val awake = ctrl.update(listOf(realPalm), mirrorX = true, nowMs = 24_500L, hoveredTargetId = "book_1")
        assertTrue("Verified real open palm should wake cursor smoothly", awake.visible)

        // 若人离开画面留下静止假骨架（handVerified = false）> 1.8s -> 猫爪自动熄灭且绝不悬停乱点！
        var dismissed = false
        for (t in 25_000L..27_500L step 200L) {
            val out = ctrl.update(listOf(sofaGhost), mirrorX = true, nowMs = t, hoveredTargetId = "book_1")
            assertFalse("Unverified stationary ghost must never dwell click", out.grabTriggered)
            if (!out.visible) {
                dismissed = true
                break
            }
        }
        assertTrue("Stationary unverified ghost paw must auto-dismiss within 2s", dismissed)
    }
}
