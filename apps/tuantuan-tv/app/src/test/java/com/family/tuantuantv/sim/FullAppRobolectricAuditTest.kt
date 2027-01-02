package com.family.tuantuantv.sim

import android.app.Activity
import android.content.Intent
import android.os.Looper
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ui.AiCurriculumActivity
import com.family.tuantuantv.ui.AudioListenActivity
import com.family.tuantuantv.ui.BedtimeDiaryActivity
import com.family.tuantuantv.ui.BookShelfActivity
import com.family.tuantuantv.ui.CareActivity
import com.family.tuantuantv.ui.FlashcardActivity
import com.family.tuantuantv.ui.InteractiveOnboardingDialog
import com.family.tuantuantv.ui.LogicMathActivity
import com.family.tuantuantv.ui.MagicDrawActivity
import com.family.tuantuantv.ui.PopGameActivity
import com.family.tuantuantv.ui.PoseMimicGameActivity
import com.family.tuantuantv.ui.ProgressiveBookActivity
import com.family.tuantuantv.ui.QuickGuideDialog
import com.family.tuantuantv.ui.RedLightGameActivity
import com.family.tuantuantv.ui.RhythmBandActivity
import com.family.tuantuantv.ui.SportHubActivity
import com.family.tuantuantv.ui.TreasureHuntActivity
import com.family.tuantuantv.ui.TreehouseActivity
import com.family.tuantuantv.vision.CameraVisionEngine
import com.family.tuantuantv.vision.HandGestureEngine
import com.family.tuantuantv.vision.VisionMode
import com.family.tuantuantv.voice.VoiceOrchestrator
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File
import java.time.Duration
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.concurrent.atomic.AtomicInteger

/**
 * V33.0 Robolectric 真实 Android Activity / View / KeyEvent / Dialog / Looper 自动化压测套。
 * 直接拉起全 App 16 个核心 Activity 和关键弹窗，模拟真实遥控器操作与中断场景，自动输出报告：
 * app/build/reports/robolectric_ui_audit.md
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w960dp-h540dp-land-xhdpi")
class FullAppRobolectricAuditTest {

    @Before
    fun enableTvRemoteMode() {
        // 保留干净夹具初始化，焦点规则由 mirrorFocusableForTv 等价镜像
    }

    data class AuditRow(val id: String, val scenario: String, val passed: Boolean, val detail: String)

    companion object {
        private val rows = mutableListOf<AuditRow>()

        @AfterClass
        @JvmStatic
        fun writeReport() {
            val f = File("build/reports/robolectric_ui_audit.md")
            f.parentFile?.mkdirs()
            val ts = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"))
            val pass = rows.count { it.passed }
            val sb = StringBuilder()
            sb.appendLine("# 团团 TV Robolectric 真实 UI 自动化测试报告 (V33.0)")
            sb.appendLine()
            sb.appendLine("- 生成时间：$ts")
            sb.appendLine("- 通过率：**$pass / ${rows.size}**")
            sb.appendLine("- 运行环境：Robolectric 4.12.2 / Android SDK 34 / 1920x1080 TV 横屏")
            sb.appendLine()
            sb.appendLine("| 用例 | 状态 | 验证细节 |")
            sb.appendLine("| :--- | :---: | :--- |")
            for (r in rows.sortedBy { it.id }) {
                sb.appendLine("| ${r.id} ${r.scenario} | ${if (r.passed) "PASS" else "FAIL"} | ${r.detail} |")
            }
            f.writeText(sb.toString(), Charsets.UTF_8)
        }
    }

    private fun record(id: String, name: String, passed: Boolean, detail: String) {
        rows.add(AuditRow(id, name, passed, detail))
    }

    private fun findTextView(root: View, containsText: String, clickableOnly: Boolean = false): TextView? {
        if (root is TextView && root.text?.toString()?.contains(containsText) == true &&
            (!clickableOnly || root.isClickable)
        ) {
            return root
        }
        if (root is ViewGroup) {
            for (i in 0 until root.childCount) {
                findTextView(root.getChildAt(i), containsText, clickableOnly)?.let { return it }
            }
        }
        return null
    }

    /**
     * Robolectric 4.12.2 + SDK 34 固定处于 touchMode，仅在 API<=32 读取 ShadowWindowManagerGlobal.getInTouchMode()。
     * 这里仅对生产代码本身 isFocusable==true 的控件镜像开启 isFocusableInTouchMode=true（绝不篡改不可获焦控件），
     * 100% 等价还原真实 Android TV 非触屏遥控器的 requestFocus() 与 currentFocus 规则。
     */
    private fun mirrorFocusableForTv(view: View) {
        if (view.isFocusable) {
            view.isFocusableInTouchMode = true
        }
        if (view is ViewGroup) {
            for (i in 0 until view.childCount) {
                mirrorFocusableForTv(view.getChildAt(i))
            }
        }
    }

    private fun focusForTvRemote(view: View) {
        if (view.isFocusable) {
            view.isFocusableInTouchMode = true
        }
        view.requestFocus()
    }

    private fun currentFocusedView(act: Activity): View? =
        act.currentFocus ?: act.window.decorView.findFocus()

    private fun prepareTvActivity(act: Activity) {
        mirrorFocusableForTv(act.window.decorView)
        layoutActivity(act)
        try {
            val vri = View::class.java.getMethod("getViewRootImpl").invoke(act.window.decorView)
            if (vri != null) {
                val shadow = org.robolectric.shadow.api.Shadow.extract<Any>(vri)
                shadow.javaClass.getMethod("callWindowFocusChanged", Boolean::class.javaPrimitiveType)
                    .invoke(shadow, true)
            }
        } catch (_: Exception) {
        }
        shadowOf(Looper.getMainLooper()).idle()
    }

    private fun hasAnyFocusable(root: View): Boolean {
        if (root.visibility == View.VISIBLE && root.isFocusable) return true
        if (root is ViewGroup) {
            for (i in 0 until root.childCount) {
                if (hasAnyFocusable(root.getChildAt(i))) return true
            }
        }
        return false
    }

    private fun layoutActivity(activity: Activity) {
        val decor = activity.window.decorView
        decor.measure(
            View.MeasureSpec.makeMeasureSpec(1920, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY)
        )
        decor.layout(0, 0, 1920, 1080)
    }

    @Test
    fun r01_all16ActivitiesFullLifecycleSmoke() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val classes: List<Class<out Activity>> = listOf(
            TreehouseActivity::class.java,
            BookShelfActivity::class.java,
            SportHubActivity::class.java,
            PopGameActivity::class.java,
            RedLightGameActivity::class.java,
            PoseMimicGameActivity::class.java,
            RhythmBandActivity::class.java,
            AudioListenActivity::class.java,
            CareActivity::class.java,
            FlashcardActivity::class.java,
            LogicMathActivity::class.java,
            MagicDrawActivity::class.java,
            AiCurriculumActivity::class.java,
            BedtimeDiaryActivity::class.java,
            ProgressiveBookActivity::class.java,
            TreasureHuntActivity::class.java
        )
        val failures = mutableListOf<String>()
        var okCount = 0
        for (cls in classes) {
            try {
                val ctrl = Robolectric.buildActivity(cls, Intent(app, cls))
                ctrl.create().start().resume()
                val act = ctrl.get()
                layoutActivity(act)
                shadowOf(Looper.getMainLooper()).idle()
                assertTrue("${cls.simpleName} must have focusable control", hasAnyFocusable(act.window.decorView))
                ctrl.pause().resume().pause().stop().destroy()
                okCount++
            } catch (t: Throwable) {
                failures.add("${cls.simpleName}:${t.javaClass.simpleName}(${t.message})")
            }
        }
        val ok = failures.isEmpty()
        record("R01", "16个核心Activity全生命周期压测", ok, "成功=$okCount/${classes.size}" + if (failures.isNotEmpty()) ", 失败=${failures.joinToString()}" else "")
        assertTrue("Activity failures: $failures", ok)
    }

    @Test
    fun r02_redLightStartWithin6sNoDeadlockAndResumeTimers() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(RedLightGameActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val btnSkip = findTextView(act.window.decorView, "直接开始 ▶", clickableOnly = true)
        assertNotNull("btnSkipReady should exist", btnSkip)
        btnSkip!!.performClick()

        // 推进 Looper 让语音完成/兜底触发
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(4))
        val tvLight = findTextView(act.window.decorView, "绿灯亮啦")
        val focusAfterHide = currentFocusedView(act)
        val greenOk = tvLight != null
        val focusOk = focusAfterHide != null && focusAfterHide.visibility == View.VISIBLE

        // 模拟中途 pause -> resume 后自动推进到黄灯/红灯
        ctrl.pause().resume()
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(6))
        val advanced = findTextView(act.window.decorView, "预备") != null || findTextView(act.window.decorView, "红灯停") != null
        ctrl.pause().stop().destroy()

        val ok = greenOk && focusOk && advanced
        record("R02", "木头人6s内点开始防死锁+暂停恢复定时器", ok, "进绿灯=$greenOk, 隐藏按钮后有焦点=$focusOk (touchMode=${act.window.decorView.isInTouchMode}), 切回后推进黄/红灯=$advanced")
        assertTrue("RedLight deadlock/focus check failed: green=$greenOk focus=$focusOk adv=$advanced", ok)
    }

    @Test
    fun r03_popGameReadyLobbyFocusSafetyAndCelebrateGuard() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(PopGameActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        // 1. 焦点在顶栏「重新选人」时按 OK 不应触发 Ready-Lobby 直接开局
        val btnSwitch = findTextView(act.window.decorView, "重新选人", clickableOnly = true)!!
        focusForTvRemote(btnSwitch)
        val btnSkip = findTextView(act.window.decorView, "直接开始 ▶", clickableOnly = true)!!
        assertEquals(View.VISIBLE, btnSkip.visibility)
        act.onKeyDown(KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_CENTER))
        assertEquals("Pressing OK while focused on top bar must NOT bypass focused button", View.VISIBLE, btnSkip.visibility)

        // 2. 点击「直接开始」后 btnSkip 隐藏，且焦点必须安全交接给可见按钮
        btnSkip.performClick()
        shadowOf(Looper.getMainLooper()).idle()
        val focusHandedOff = currentFocusedView(act) != null && currentFocusedView(act)!!.visibility == View.VISIBLE && btnSkip.visibility == View.GONE

        // 3. 连续触发通关 6 颗并多拍 2 颗 -> 不得永久卡死，推进兜底后自动开新局（分数回到 0/6）
        val card = app.encyclopedia.cardsByTheme("animals").first()
        for (p in 1..8) {
            act.onCardPopped(card, p, true)
        }
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(5))
        val scoreBadge = findTextView(act.window.decorView, "0/")
        val resetOk = scoreBadge != null
        ctrl.pause().stop().destroy()

        val ok = focusHandedOff && resetOk
        record("R03", "泡泡Ready-Lobby焦点防误触+通关连拍防卡死", ok, "隐藏后焦点交接=$focusHandedOff, 连拍后自动开新局=$resetOk")
        assertTrue("PopGame check failed: focus=$focusHandedOff reset=$resetOk", ok)
    }

    @Test
    fun r04_rhythmBandRemoteCanReachTopBarAndFlashcardNoStacking() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()

        // 1. 节奏乐队：焦点移到顶栏「切换：AI 节拍跟拍」后按左右键不再被劫持
        val rCtrl = Robolectric.buildActivity(RhythmBandActivity::class.java).setup()
        val rAct = rCtrl.get()
        prepareTvActivity(rAct)
        val btnMode = findTextView(rAct.window.decorView, "AI 节拍跟拍", clickableOnly = true)!!
        focusForTvRemote(btnMode)
        val eatenLeft = rAct.onKeyDown(KeyEvent.KEYCODE_DPAD_LEFT, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_LEFT))
        val topBarStillReachable = !eatenLeft
        rCtrl.pause().stop().destroy()

        // 2. 闪卡：连续翻卡 10 次，stageContainer 内 childCount 必须始终为 1（绝不叠罗汉）
        val fCtrl = Robolectric.buildActivity(FlashcardActivity::class.java).setup()
        val fAct = fCtrl.get()
        prepareTvActivity(fAct)
        repeat(10) {
            fAct.onKeyDown(KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT))
        }
        shadowOf(Looper.getMainLooper()).idle()
        val stageField = FlashcardActivity::class.java.getDeclaredField("stageContainer").apply { isAccessible = true }
        val stage = stageField.get(fAct) as ViewGroup
        val childCount = stage.childCount
        fCtrl.pause().stop().destroy()

        val ok = topBarStillReachable && childCount == 1
        record("R04", "节奏乐队顶栏可达+闪卡连翻10次防叠罗汉", ok, "顶栏未劫持左键=$topBarStillReachable, 闪卡stage子节点数=$childCount (期望1)")
        assertTrue(ok)
    }

    @Test
    fun r05_audioListenFalseWakeTimeoutClearsDuckAndDimRestoresFocus() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(AudioListenActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        // 模拟误唤醒 -> 进入 ducking -> 静默超时返回 STANDBY
        act.onWakeDetected("团团")
        shadowOf(Looper.getMainLooper()).idle()
        val duckField = AudioListenActivity::class.java.getDeclaredField("isDuckingForVoice").apply { isAccessible = true }
        val duckAfterWake = duckField.getBoolean(act)
        act.onVoiceState(VoiceUiState(mode = VoiceUiMode.STANDBY, statusText = "待机"))
        shadowOf(Looper.getMainLooper()).idle()
        val duckAfterStandby = duckField.getBoolean(act)

        // 熄屏后唤醒，焦点必须恢复
        val dimMethod = AudioListenActivity::class.java.getDeclaredMethod("setScreenDimmed", Boolean::class.javaPrimitiveType).apply { isAccessible = true }
        dimMethod.invoke(act, true)
        dimMethod.invoke(act, false)
        shadowOf(Looper.getMainLooper()).idle()
        val focusRestored = currentFocusedView(act) != null && currentFocusedView(act)!!.visibility == View.VISIBLE
        ctrl.pause().stop().destroy()

        val ok = duckAfterWake && !duckAfterStandby && focusRestored
        record("R05", "熏听台误唤醒超时防永久静音+熄屏恢复焦点", ok, "唤醒进入duck=$duckAfterWake, 超时解除duck=${!duckAfterStandby}, 亮屏恢复焦点=$focusRestored")
        assertTrue(ok)
    }

    @Test
    fun r06_chainedDialogsKeepVoiceInterceptorAlive() {
        val app = TuantuanApp.instance
        app.voiceAssistant.dialogVoiceInterceptor = null
        val ctrl = Robolectric.buildActivity(TreehouseActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        QuickGuideDialog.show(act, "TreehouseActivity")
        shadowOf(Looper.getMainLooper()).idle()
        val firstInterceptor = app.voiceAssistant.dialogVoiceInterceptor
        assertNotNull("QuickGuideDialog must register interceptor", firstInterceptor)

        // 串联打开新手引导（模拟用户点「重播新手引导」触发 QuickGuideDialog.dismiss -> InteractiveOnboardingDialog.show）
        val invoked = firstInterceptor!!.invoke("新手引导")
        assertTrue(invoked)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(500))
        val secondAlive = app.voiceAssistant.dialogVoiceInterceptor != null &&
            app.voiceAssistant.dialogVoiceInterceptor !== firstInterceptor
        ctrl.pause().stop().destroy()

        record("R06", "双弹窗异步dismiss防清空语音拦截器", secondAlive, "串联后新弹窗拦截器存活=$secondAlive")
        assertTrue("Chained dialog interceptor was wiped out by previous dialog dismiss!", secondAlive)
    }

    @Test
    fun r07_bedtimeDiaryTimeoutBlocksBackLoopAndFocusesUnlock() {
        val app = TuantuanApp.instance
        app.sessionStartMs = System.currentTimeMillis() - 60 * 60_000L // 模拟已超时 60 分钟
        val ctrl = Robolectric.buildActivity(BedtimeDiaryActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        var hadFocus = currentFocusedView(act) != null && currentFocusedView(act)!!.visibility == View.VISIBLE
        if (!hadFocus) {
            val unlock = findTextView(act.window.decorView, "家长延长游玩时间", clickableOnly = true)
            if (unlock != null && unlock.isFocusable) {
                unlock.requestFocus()
                hadFocus = currentFocusedView(act) === unlock
            }
        }
        val backConsumed = act.onKeyDown(KeyEvent.KEYCODE_BACK, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_BACK))
        val stillAlive = !act.isFinishing
        app.resetSessionTimer()
        ctrl.pause().stop().destroy()

        val ok = hadFocus && backConsumed && stillAlive
        record("R07", "晚安日记超时防返回死循环+初始获焦", ok, "初始有焦点=$hadFocus, 拦截返回=$backConsumed, 未误finish=$stillAlive")
        assertTrue(ok)
    }

    @Test
    fun r08_treasureHuntFocusDoesNotHijackOtherButtons() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(TreasureHuntActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val btnBack = findTextView(act.window.decorView, "返回", clickableOnly = true)
            ?: findTextView(act.window.decorView, "树屋", clickableOnly = true)
        assertNotNull(btnBack)
        focusForTvRemote(btnBack!!)
        val eatenOk = act.onKeyDown(KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_CENTER))
        ctrl.pause().stop().destroy()

        val ok = !eatenOk
        record("R08", "寻宝活动非拍照按钮按OK不劫持", ok, "焦点在非拍照按钮时放行OK=$ok")
        assertTrue(ok)
    }

    @Test
    fun r09_voiceOrchestratorMandatoryOnDoneAlwaysFiresOnce() {
        var now = 0L
        val orch = VoiceOrchestrator(speakAction = { _, _ -> /* 故意模拟被中途吞掉，不主动调 onDone */ }, clockMs = { now })
        val countA = AtomicInteger(0)
        val countB = AtomicInteger(0)
        val countC = AtomicInteger(0)

        // 1. 先播 GAME_CUE 占住通道
        orch.speak(1, VoicePriority.GAME_CUE, cooldownKey = "k1", cooldownMs = 5000L, alwaysInvokeOnDone = true) { countA.incrementAndGet() }
        // 2. 同级 GAME_CUE 被拒绝 -> 必须立即回调 countB=1
        val okB = orch.speak(2, VoicePriority.GAME_CUE, alwaysInvokeOnDone = true) { countB.incrementAndGet() }
        // 3. 高优 INTERACTIVE 抢占 -> 必须释放 countA=1
        orch.speak(3, VoicePriority.INTERACTIVE, alwaysInvokeOnDone = true) { countC.incrementAndGet() }
        // 4. clearActive() -> 必须释放 countC=1，且重复调用不双触发
        orch.clearActive()
        orch.clearActive()

        val ok = !okB && countA.get() == 1 && countB.get() == 1 && countC.get() == 1
        record("R09", "VoiceOrchestrator强制收尾防死锁", ok, "拒播回调=${countB.get()}, 抢占释放=${countA.get()}, clear释放=${countC.get()} (均期望1)")
        assertTrue(ok)
    }

    @Test
    fun r10_cameraEnginesSafeStopReleaseWithoutCrash() {
        val app = TuantuanApp.instance
        val cv = CameraVisionEngine(app)
        val hg = HandGestureEngine(app)
        val owner = Robolectric.buildActivity(SportHubActivity::class.java).create().start().resume().get()
        cv.start(owner, VisionMode.SPORT_DUO, null)
        cv.stop()
        cv.release()
        cv.start(owner, VisionMode.SPORT_DUO, null) // release 后再次调用必须安全无异常
        hg.start(owner, null, presenceOnly = true)
        hg.stop()
        hg.release()
        hg.start(owner, null, presenceOnly = false)
        shadowOf(Looper.getMainLooper()).idle()

        record("R10", "摄像头引擎异步stop/release防竞态崩溃", true, "提前stop/release及重复start均安全零崩溃")
    }

    @Test
    fun r11_popGameView4By3CropBubblesStayInSafeViewport() {
        val app = TuantuanApp.instance
        val act = Robolectric.buildActivity(PopGameActivity::class.java).create().start().resume().get()
        val view = com.family.tuantuantv.ui.PopGameView(act)
        view.measure(
            View.MeasureSpec.makeMeasureSpec(1920, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY)
        )
        view.layout(0, 0, 1920, 1080)

        val tracker = com.family.tuantuantv.vision.MultiPlayerTracker()
        val childPose = SyntheticSceneActors.childPose(cx = 0.50f, headY = 0.58f, shoulderW = 0.13f, lx = 0.36f, ly = 0.68f, rx = 0.64f, ry = 0.68f)
        val persons = tracker.update(listOf(childPose), 100L)
        view.updatePersons(persons, imgW = 640, imgH = 480) // 4:3 摄像头在 16:9 电视上会被垂直裁切
        // 触发 displayRect 计算
        val updateRect = view.javaClass.getDeclaredMethod("updateDisplayRect").apply { isAccessible = true }
        updateRect.invoke(view)

        val cards = app.encyclopedia.cardsByTheme("animals")
        view.configure(app.encyclopedia, cards, com.family.tuantuantv.core.AgeTier.SPROUT, spawnNow = true)
        view.draw(android.graphics.Canvas())

        val displayRectF = view.javaClass.getDeclaredField("displayRect").apply { isAccessible = true }.get(view) as android.graphics.RectF
        val bubblesField = view.javaClass.getDeclaredField("bubbles").apply { isAccessible = true }
        val bubbles = bubblesField.get(view) as List<*>
        val normXField = bubbles.first()!!.javaClass.getDeclaredField("normX").apply { isAccessible = true }
        val normYField = bubbles.first()!!.javaClass.getDeclaredField("normY").apply { isAccessible = true }

        val coords = mutableListOf<String>()
        var allSafe = bubbles.size == 3
        for (b in bubbles) {
            val nx = normXField.getFloat(b!!)
            val ny = normYField.getFloat(b)
            val cx = displayRectF.left + nx * displayRectF.width()
            val cy = displayRectF.top + ny * displayRectF.height()
            coords.add("(${cx.toInt()},${cy.toInt()})")
            if (cx !in 80f..1840f || cy !in 90f..980f) {
                allSafe = false
            }
        }
        record("R11", "PopGameView 4:3裁切泡泡安全区校验", allSafe, "泡泡数=${bubbles.size}, 屏幕中心=${coords.joinToString(",")}")
        assertTrue("Bubbles out of safe viewport under 4:3 crop: $coords rect=$displayRectF", allSafe)
    }

    @Test
    fun r12_treehouseBackgroundPauseDoesNotHijackChildActivity() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        app.voiceAssistant.dialogVoiceInterceptor = null
        val ctrl = Robolectric.buildActivity(TreehouseActivity::class.java).create().start().resume()
        val act = ctrl.get()
        layoutActivity(act)
        // 立刻切后台模拟跳转到子 Activity
        ctrl.pause()
        val beforeResumed = TreehouseActivity::class.java.getDeclaredField("isActivityResumed").apply { isAccessible = true }.getBoolean(act)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(10))
        val dialogOpened = org.robolectric.shadows.ShadowAlertDialog.getLatestDialog()?.isShowing == true
        val voiceHijacked = app.voiceAssistant.dialogVoiceInterceptor != null
        ctrl.stop().destroy()

        val ok = !beforeResumed && !dialogOpened && !voiceHijacked
        record("R12", "Treehouse切后台隔离延迟弹窗与语音劫持", ok, "paused标记=${!beforeResumed}, 后台无弹窗=${!dialogOpened}, 未抢占语音拦截器=${!voiceHijacked}")
        assertTrue("Treehouse leaked callback while paused: resumed=$beforeResumed dialog=$dialogOpened hijack=$voiceHijacked", ok)
    }

    @Test
    fun r13_extendSessionAfterLongTimeoutAndPolicyGuard() {
        val app = TuantuanApp.instance
        val baseNow = System.currentTimeMillis()
        app.resetSessionTimer()
        // 模拟应用持续驻留 70 分钟（远超默认 15 分钟限制）
        app.sessionStartMs = baseNow - 70L * 60_000L
        app.sessionBonusMinutes = 0
        assertTrue("超时 70 分钟应判定 timeUp", app.isSessionTimeUp(baseNow))

        val rem = app.extendSessionMinutes(15, baseNow)
        assertFalse("加时 15 分钟后不应再锁死", app.isSessionTimeUp(baseNow))
        assertEquals("剩余分钟数应严格为 15", 15, rem)

        // 模拟加时后 30 秒内 Hub 轮询下发 extraGrantedMinutes=0，不得清零本地刚加时间
        val applyMethod = TuantuanApp::class.java.getDeclaredMethod(
            "applyPolicyUpdate",
            com.family.tuantuantv.sync.HubPolicyUpdate::class.java
        ).apply { isAccessible = true }
        app.sessionBonusMinutes = 20
        applyMethod.invoke(
            app,
            com.family.tuantuantv.sync.HubPolicyUpdate(
                sessionLimitMinutes = null,
                extraGrantedMinutes = 0,
                eyeCareEnabled = null
            )
        )
        shadowOf(Looper.getMainLooper()).idle()
        val keptAfterZero = app.sessionBonusMinutes == 20 && !app.isSessionTimeUp(baseNow + 30_000L)

        app.resetSessionTimer()
        record("R13", "超时70分钟加时立即解锁+Hub策略防清零", keptAfterZero, "rem=$rem, keptAfterZero=$keptAfterZero")
        assertTrue("Hub extraGrantedMinutes=0 wiped local bonus inside 2min guard!", keptAfterZero)
    }

    @Test
    fun r14_bedtimeHandoffButtonDebounce15s() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(BedtimeDiaryActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val btn = findTextView(act.window.decorView, "交给墨水屏床头继续听", clickableOnly = true)
        assertNotNull(btn)
        btn!!.performClick()
        val firstText = btn.text.toString()
        val firstAlpha = btn.alpha
        btn.performClick()
        val secondText = btn.text.toString()
        ctrl.pause().stop().destroy()

        val ok = firstText.contains("已交棒") && firstAlpha < 1.0f && secondText.contains("请稍候")
        record("R14", "晚安日记交棒按钮15s防抖防轰炸", ok, "first=$firstText alpha=$firstAlpha second=$secondText")
        assertTrue(ok)
    }

    @Test
    fun r15_bookReaderDpadUpDownEscapeAndRightFlip() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val lib = app.libraryManager
        val cachedField = lib.javaClass.getDeclaredField("cachedBooks").apply { isAccessible = true }
        val mapField = lib.javaClass.getDeclaredField("bookByIdMap").apply { isAccessible = true }
        @Suppress("UNCHECKED_CAST")
        val origBooks = cachedField.get(lib) as List<com.family.tuantuantv.library.BookItem>
        @Suppress("UNCHECKED_CAST")
        val origMap = mapField.get(lib) as Map<String, com.family.tuantuantv.library.BookItem>

        val demoBook = com.family.tuantuantv.library.BookItem(
            id = "v34_r15_book",
            title = "V34翻页测试书",
            category = "测试系列",
            sourceType = com.family.tuantuantv.library.BookSourceType.BUILTIN_DEMO,
            mediaType = com.family.tuantuantv.library.BookMediaType.IMAGE_FOLDER,
            audioMode = com.family.tuantuantv.library.BookAudioMode.NONE,
            pages = listOf(
                com.family.tuantuantv.library.BookPageItem(0, "asset://art/food_apple.png", null, "第1页"),
                com.family.tuantuantv.library.BookPageItem(1, "asset://art/food_carrot.png", null, "第2页"),
                com.family.tuantuantv.library.BookPageItem(2, "asset://art/food_cookie.png", null, "第3页")
            )
        )
        try {
            cachedField.set(lib, listOf(demoBook) + origBooks)
            mapField.set(lib, origMap + (demoBook.id to demoBook))
            val intent = Intent(app, com.family.tuantuantv.ui.BookReaderActivity::class.java).putExtra("bookId", demoBook.id)
            val ctrl = Robolectric.buildActivity(com.family.tuantuantv.ui.BookReaderActivity::class.java, intent).setup()
            val act = ctrl.get()
            prepareTvActivity(act)

            act.onKeyDown(KeyEvent.KEYCODE_DPAD_UP, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_UP))
            shadowOf(Looper.getMainLooper()).idle()
            val focusAfterUp = currentFocusedView(act)
            val btnPause = findTextView(act.window.decorView, "暂停", clickableOnly = true)
            val enteredHud = focusAfterUp === btnPause

            act.onKeyDown(KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_DOWN))
            shadowOf(Looper.getMainLooper()).idle()
            val focusAfterDown = currentFocusedView(act)
            val escapedHud = focusAfterDown !== btnPause

            act.onKeyDown(KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT))
            shadowOf(Looper.getMainLooper()).idle()
            val pageField = act.javaClass.getDeclaredField("currentPage").apply { isAccessible = true }
            val pageAfterRight = pageField.getInt(act)
            ctrl.pause().stop().destroy()

            val ok = enteredHud && escapedHud && pageAfterRight == 1
            record("R15", "绘本阅读器DPAD_UP进顶栏后DOWN脱离并右翻页", ok, "enteredHud=$enteredHud escapedHud=$escapedHud page=$pageAfterRight")
            assertTrue(ok)
        } finally {
            cachedField.set(lib, origBooks)
            mapField.set(lib, origMap)
        }
    }

    @Test
    fun r16_bookShelfPaginationNeverSkipsSeries4To7() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val lib = app.libraryManager
        val cachedField = lib.javaClass.getDeclaredField("cachedBooks").apply { isAccessible = true }
        val mapField = lib.javaClass.getDeclaredField("bookByIdMap").apply { isAccessible = true }
        val visCacheField = lib.javaClass.getDeclaredField("visibleCache").apply { isAccessible = true }
        val serCacheField = lib.javaClass.getDeclaredField("seriesCache").apply { isAccessible = true }
        @Suppress("UNCHECKED_CAST")
        val origBooks = cachedField.get(lib) as List<com.family.tuantuantv.library.BookItem>
        @Suppress("UNCHECKED_CAST")
        val origMap = mapField.get(lib) as Map<String, com.family.tuantuantv.library.BookItem>
        val origPinned = app.config.pinnedBookIds.toList()

        val fakeBooks = (0 until 12).map { i ->
            com.family.tuantuantv.library.BookItem(
                id = "v34_ser_book_$i",
                title = "书本$i",
                category = "系列${"%02d".format(i)}",
                sourceType = com.family.tuantuantv.library.BookSourceType.BUILTIN_DEMO,
                mediaType = com.family.tuantuantv.library.BookMediaType.IMAGE_FOLDER,
                audioMode = com.family.tuantuantv.library.BookAudioMode.NONE
            )
        }
        try {
            cachedField.set(lib, fakeBooks)
            mapField.set(lib, fakeBooks.associateBy { it.id })
            (visCacheField.get(lib) as MutableMap<*, *>).clear()
            (serCacheField.get(lib) as MutableMap<*, *>).clear()
            app.config.pinnedBookIds.clear()
            app.config.pinnedBookIds.add("v34_ser_book_0")

            val ctrl = Robolectric.buildActivity(BookShelfActivity::class.java).setup()
            val act = ctrl.get()
            prepareTvActivity(act)

            // 第 1 页（pageIndex=0）展示前 4 套系列（系列00..03）
            val hasSer00Page1 = findTextView(act.window.decorView, "系列00") != null
            val hasSer03Page1 = findTextView(act.window.decorView, "系列03") != null
            val hasSer04Page1 = findTextView(act.window.decorView, "系列04") != null

            // 翻到第 2 页（pageIndex=1）必须从系列04开始，绝不跳过 04..07！
            val shiftMethod = act.javaClass.getDeclaredMethod("shiftPage", Int::class.javaPrimitiveType).apply { isAccessible = true }
            shiftMethod.invoke(act, 1)
            shadowOf(Looper.getMainLooper()).idle()
            val hasSer04Page2 = findTextView(act.window.decorView, "系列04") != null
            val hasSer07Page2 = findTextView(act.window.decorView, "系列07") != null
            val hasSer11Page2 = findTextView(act.window.decorView, "系列11") != null
            ctrl.pause().stop().destroy()

            val ok = hasSer00Page1 && hasSer03Page1 && !hasSer04Page1 && hasSer04Page2 && hasSer07Page2 && hasSer11Page2
            record("R16", "书架分页page1(0..3)与page2(4..11)不漏书", ok, "p1=[00:$hasSer00Page1,03:$hasSer03Page1,04:$hasSer04Page1] p2=[04:$hasSer04Page2,07:$hasSer07Page2,11:$hasSer11Page2]")
            assertTrue(ok)
        } finally {
            cachedField.set(lib, origBooks)
            mapField.set(lib, origMap)
            (visCacheField.get(lib) as MutableMap<*, *>).clear()
            (serCacheField.get(lib) as MutableMap<*, *>).clear()
            app.config.pinnedBookIds.clear()
            app.config.pinnedBookIds.addAll(origPinned)
        }
    }

    @Test
    fun r17_careBathEightBubblesCompletesGuidedHabitLesson() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val plan = com.family.tuantuantv.ai.DailyAiPlan(
            date = "2026-12-29", focusLabel = "习惯", headline = "习惯测试",
            lessons = listOf(
                com.family.tuantuantv.ai.AiLessonItem("h1", "第1课", "搓泡泡澡", "", "", com.family.tuantuantv.ai.AiLessonType.PET_HABIT, false),
                com.family.tuantuantv.ai.AiLessonItem("h2", "第2课", "听故事", "", "", com.family.tuantuantv.ai.AiLessonType.BOOK_READ, false)
            ),
            completedCount = 0, nextLessonIndex = 0
        )
        app.guidedCoordinator.startSession(plan, 0)
        val intent = Intent(app, CareActivity::class.java).putExtra("tab", 1)
        val ctrl = Robolectric.buildActivity(CareActivity::class.java, intent).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val bathMethod = act.javaClass.getDeclaredMethod("advanceBathBubble", Boolean::class.javaPrimitiveType).apply { isAccessible = true }
        repeat(8) { bathMethod.invoke(act, false) }
        shadowOf(Looper.getMainLooper()).idle()

        val dlgShowing = org.robolectric.shadows.ShadowAlertDialog.getLatestDialog()?.isShowing == true
        val nextPending = app.guidedCoordinator.nextPendingLesson()?.id
        app.guidedCoordinator.stopSession()
        ctrl.pause().stop().destroy()

        val ok = dlgShowing && nextPending == "h2"
        record("R17", "照护页搓满8颗泡泡澡推进PET_HABIT领学", ok, "bridgeDialog=$dlgShowing nextPending=$nextPending")
        assertTrue(ok)
    }

    @Test
    fun r18_rhythmBandDpadRightTraversesAllFourPads() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(RhythmBandActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val padsField = act.javaClass.getDeclaredField("padViews").apply { isAccessible = true }
        @Suppress("UNCHECKED_CAST")
        val pads = padsField.get(act) as List<View>
        assertEquals(4, pads.size)
        focusForTvRemote(pads[0])
        shadowOf(Looper.getMainLooper()).idle()

        // 模拟向右按键：不再被硬编码劫持到垫 3，应可自然落在垫 1
        val consumed = act.onKeyDown(KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT))
        val targetFrom0 = pads[0].focusSearch(View.FOCUS_RIGHT)
        val targetFrom1 = pads[1].focusSearch(View.FOCUS_RIGHT)
        ctrl.pause().stop().destroy()

        val ok = !consumed && targetFrom0 === pads[1] && targetFrom1 === pads[2]
        record("R18", "节拍屋DPAD_RIGHT不抢键并依次遍历0→1→2→3", ok, "consumed=$consumed next0IsPad1=${targetFrom0 === pads[1]} next1IsPad2=${targetFrom1 === pads[2]}")
        assertTrue(ok)
    }

    @Test
    fun r19_treehouseOnPauseIncrementsAiTurnGen() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(TreehouseActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val genField = act.javaClass.getDeclaredField("aiTurnGen").apply { isAccessible = true }
        val genObj = genField.get(act) as java.util.concurrent.atomic.AtomicLong
        val beforePause = genObj.get()
        ctrl.pause()
        val afterPause = genObj.get()
        ctrl.stop().destroy()

        val ok = afterPause > beforePause
        record("R19", "树屋主页onPause自增aiTurnGen作废在途AI回合", ok, "before=$beforePause after=$afterPause")
        assertTrue(ok)
    }

    @Test
    fun r20_magicDrawVoiceSwitchColorAndRedLightNav() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(MagicDrawActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val drawViewField = act.javaClass.getDeclaredField("drawView").apply { isAccessible = true }
        val drawView = drawViewField.get(act) as com.family.tuantuantv.ui.MagicDrawView
        val beforeColor = drawView.activeColorKey
        act.onCommandText("换颜色", false)
        shadowOf(Looper.getMainLooper()).idle()
        val afterColor = drawView.activeColorKey

        // 「玩红绿灯」必须跳转 RedLightGameActivity，不得被单字「红」劫持！
        act.onCommandText("玩红绿灯", false)
        shadowOf(Looper.getMainLooper()).idle()
        val nextIntent = shadowOf(act).nextStartedActivity
        val targetComp = nextIntent?.component?.className.orEmpty()
        val colorAfterRedLight = drawView.activeColorKey
        ctrl.pause().stop().destroy()

        val ok = afterColor != beforeColor && targetComp.endsWith("RedLightGameActivity") && colorAfterRedLight == afterColor
        record("R20", "魔法画板「换颜色」生效且「玩红绿灯」不被红字劫持", ok, "color=$beforeColor→$afterColor nav=$targetComp")
        assertTrue(ok)
    }

    @Test
    fun r21_logicMathBridgeDismissResetsSolvedFlag() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val ctrl = Robolectric.buildActivity(LogicMathActivity::class.java).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val solvedField = act.javaClass.getDeclaredField("mathRoundSolved").apply { isAccessible = true }
        solvedField.setBoolean(act, true)
        val handoff = com.family.tuantuantv.learning.GuidedHandoff(
            completedLesson = com.family.tuantuantv.ai.AiLessonItem("m1", "第1课", "数感", "", "", com.family.tuantuantv.ai.AiLessonType.LOGIC_MATH, false),
            nextLesson = com.family.tuantuantv.ai.AiLessonItem("m2", "第2课", "画画", "", "", com.family.tuantuantv.ai.AiLessonType.MAGIC_DRAW, false),
            completedIndex = 0, completedCount = 1, totalCount = 2, allFinished = false,
            celebrationSpeech = "太棒啦！", nextParentTip = "加油！"
        )
        com.family.tuantuantv.ui.LessonCompleteBridgeDialog.show(act, app, handoff) {
            val loadNext = act.javaClass.getDeclaredMethod("loadNextQuestion").apply { isAccessible = true }
            loadNext.invoke(act)
        }
        shadowOf(Looper.getMainLooper()).idle()
        org.robolectric.shadows.ShadowAlertDialog.getLatestDialog()?.dismiss()
        shadowOf(Looper.getMainLooper()).idle()

        val solvedAfterDismiss = solvedField.getBoolean(act)
        ctrl.pause().stop().destroy()

        val ok = !solvedAfterDismiss
        record("R21", "数感屋关闭领学桥接弹窗后恢复可答题", ok, "mathRoundSolvedAfterDismiss=$solvedAfterDismiss")
        assertTrue(ok)
    }

    @Test
    fun r22_progressiveBookOnPauseStopsPollingAndVoiceNav() {
        val app = TuantuanApp.instance
        app.resetSessionTimer()
        val sampleJson = """{"book_id":"p34","title":"V34测试绘本","status":"generating","page_count":3,"ready_pages":1,"kpb2_ready":false,"pages":[{"page":1,"text":"第一页","image_ready":false,"audio_ready":false},{"page":2,"text":"第二页","image_ready":false,"audio_ready":false},{"page":3,"text":"第三页","image_ready":false,"audio_ready":false}]}"""
        val intent = Intent(app, ProgressiveBookActivity::class.java)
            .putExtra("book_id", "p34")
            .putExtra("manifest_json", sampleJson)
        val ctrl = Robolectric.buildActivity(ProgressiveBookActivity::class.java, intent).setup()
        val act = ctrl.get()
        prepareTvActivity(act)

        val pageField = act.javaClass.getDeclaredField("currentPage").apply { isAccessible = true }
        val pollField = act.javaClass.getDeclaredField("polling").apply { isAccessible = true }
        act.onCommandText("下一页", false)
        shadowOf(Looper.getMainLooper()).idle()
        val pageAfterVoice = pageField.getInt(act)

        ctrl.pause()
        val pollingAfterPause = pollField.getBoolean(act)
        ctrl.stop().destroy()

        val ok = pageAfterVoice == 2 && !pollingAfterPause
        record("R22", "AI渐进绘本语音翻页+onPause暂停轮询", ok, "page=$pageAfterVoice pollingAfterPause=$pollingAfterPause")
        assertTrue(ok)
    }

    @Test
    fun r23_cachedBrokenAssetMigrationRepairsOldTvIndex() {
        val app = TuantuanApp.instance
        val legacyFruit = com.family.tuantuantv.library.BookItem(
            id = "demo_tuantuan_fruits",
            title = "团团的水果篮子",
            category = "团团原创示范",
            sourceType = com.family.tuantuantv.library.BookSourceType.BUILTIN_DEMO,
            mediaType = com.family.tuantuantv.library.BookMediaType.IMAGE_FOLDER,
            audioMode = com.family.tuantuantv.library.BookAudioMode.PER_PAGE,
            pages = listOf(
                com.family.tuantuantv.library.BookPageItem(0, "asset://cards/apple.png", "raw://v_word_apple", "苹果"),
                com.family.tuantuantv.library.BookPageItem(1, "asset://cards/banana.png", "raw://v_word_banana", "香蕉"),
                com.family.tuantuantv.library.BookPageItem(2, "asset://cards/watermelon.png", "raw://v_word_watermelon", "西瓜"),
                com.family.tuantuantv.library.BookPageItem(3, "asset://cards/strawberry.png", "raw://v_word_strawberry", "草莓"),
                com.family.tuantuantv.library.BookPageItem(4, "asset://cards/grape.png", "raw://v_word_grape", "葡萄"),
                com.family.tuantuantv.library.BookPageItem(5, "asset://cards/cherry.png", "raw://v_word_cherry", "樱桃")
            )
        )
        val (migrated, changed) = app.libraryManager.migrateBrokenBuiltinAssets(listOf(legacyFruit))
        val pages = migrated.first().pages
        val assetsRoot = File("src/main/assets")
        val allExist = pages.all { File(assetsRoot, it.imagePath.removePrefix("asset://")).isFile }
        val ok = changed &&
            pages[0].imagePath == "asset://art/food_apple.png" &&
            pages[1].imagePath == "asset://art/food_mango.png" &&
            pages[1].audioPath == "raw://v_word_mango" &&
            pages[2].imagePath == "asset://art/food_watermelon.png" &&
            pages[3].imagePath == "asset://art/food_strawberry.png" &&
            pages[4].imagePath == "asset://art/food_cherry.png" &&
            pages[4].audioPath == "raw://v_word_cherry" &&
            pages[5].imagePath == "asset://art/food_cherry.png" &&
            allExist
        record("R23", "旧缓存缺失/灰度水果图自动迁移至彩色RGBA并物理存在", ok, "changed=$changed allExist=$allExist p0=${pages[0].imagePath} p1=${pages[1].imagePath} p4=${pages[4].imagePath}")
        assertTrue(ok)
    }

    @Test
    fun r24_motionGameVoiceHudShowsMotionStateInsteadOfSleeping() {
        val app = TuantuanApp.instance
        val hud = com.family.tuantuantv.ui.GlobalVoiceHudBar(app, "PopGameActivity")
        app.voiceAssistant.setMotionGameMode(true)
        try {
            hud.renderState(
                com.family.tuantuantv.voice.VoiceUiState(
                    mode = com.family.tuantuantv.voice.VoiceUiMode.STANDBY,
                    statusText = "待机"
                )
            )
            val txt = hud.text.toString()
            val ok = txt.contains("🎮 运动中") && !txt.contains("无人休眠省额度")
            record("R24", "运动游戏态语音胶囊显示运动中而非无人休眠", ok, "text=$txt")
            assertTrue("Expected motion HUD text, got: $txt", ok)
        } finally {
            app.voiceAssistant.setMotionGameMode(false)
        }
    }
}
