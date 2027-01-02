package com.family.tuantuantv.ui

import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.util.Size
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.GeminiInteractionsClient
import com.family.tuantuantv.sync.TreasureChallenge
import com.family.tuantuantv.vision.TvCameraSelector
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceUiState
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/**
 * V31 Phase 2: 摄像头「实物寻宝 & 双语实物闪卡」（严格按需开摄像头）。
 * - 仅在本页面处于前台时绑定 CameraX 预览与单帧抓取，离开立即 unbindAll()
 * - 支持语音口令（「拍好了/团团看/换一题/返回」）与 3 秒倒计时自拍，双手端玩具也能轻松玩
 */
class TreasureHuntActivity : AppCompatActivity(), VoiceAssistantEngine.Listener {

    private val mainHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var countdownActive = false

    private lateinit var app: TuantuanApp
    private val analysisExecutor = Executors.newSingleThreadExecutor()
    private val frameLock = Any()
    private var latestBitmap: Bitmap? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var challenge: TreasureChallenge? = null
    private val verifying = AtomicBoolean(false)
    @Volatile private var challengeGen = 0
    private val cameraSessionGen = java.util.concurrent.atomic.AtomicInteger(0)
    @Volatile private var cameraActive = false
    private var reusableFrameBmp: Bitmap? = null
    private var packedRgbaBuf: ByteArray? = null

    private lateinit var previewView: PreviewView
    private lateinit var tvPrompt: TextView
    private lateinit var tvHint: TextView
    private lateinit var tvFeedback: TextView
    private lateinit var btnSnap: TextView
    private lateinit var voiceHudBar: GlobalVoiceHudBar

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        buildUi()
        startNewChallenge()
    }

    override fun onResume() {
        super.onResume()
        val camOk = androidx.core.content.ContextCompat.checkSelfPermission(
            this, android.Manifest.permission.CAMERA
        ) == android.content.pm.PackageManager.PERMISSION_GRANTED
        if (camOk) {
            bindCameraOnDemand()
        } else {
            tvFeedback.text = "需要先允许摄像头权限才能帮团团看宝贝哦～"
        }
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.start()
        }
    }

    override fun onPause() {
        super.onPause()
        challengeGen++
        countdownActive = false
        mainHandler.removeCallbacksAndMessages(null)
        app.voicePlayer.stopVoiceForBargeIn()
        app.voiceAssistant.setListener(null)
        unbindCamera()
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread { if (::voiceHudBar.isInitialized) voiceHudBar.renderState(state) }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            if (!isFinishing && !isDestroyed) {
                VoiceFeedbackHelper.onWakeWithDeferredReply(this, app) {
                    tvFeedback.text = "喵～说「拍好了」或「换一题」就行哦！"
                }
            }
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        runOnUiThread {
            if (isFinishing || isDestroyed) return@runOnUiThread
            when {
                text.contains("拍") || text.contains("团团看") || text.contains("找到了") || text.contains("看这个") -> {
                    voiceHudBar.flashHeard(text); captureAndVerify()
                }
                text.contains("换") || text.contains("下一") -> {
                    voiceHudBar.flashHeard(text); startNewChallenge()
                }
                text.contains("返回") || text.contains("回树屋") || text.contains("不玩") -> {
                    voiceHudBar.flashHeard(text); finish()
                }
                else -> {
                    val action = com.family.tuantuantv.voice.VoiceIntentParser.parse(text, emptyList(), false)
                    VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, action)
                }
            }
        }
    }

    private fun startCountdownSnap() {
        if (countdownActive || verifying.get()) return
        countdownActive = true
        var left = 3
        fun tick() {
            if (!countdownActive || isFinishing || isDestroyed) return
            if (left > 0) {
                tvFeedback.text = "📸 把宝贝拿稳哦，倒计时 $left …"
                app.voicePlayer.playPop()
                left--
                mainHandler.postDelayed({ tick() }, 1_000L)
            } else {
                countdownActive = false
                captureAndVerify()
            }
        }
        tick()
    }

    override fun onDestroy() {
        unbindCamera()
        analysisExecutor.shutdownNow()
        synchronized(frameLock) {
            latestBitmap = null
            reusableFrameBmp?.recycle()
            reusableFrameBmp = null
        }
        super.onDestroy()
    }

    private fun buildUi() {
        val dp = { v: Float -> DesignTokens.dp(this, v) }
        val root = FrameLayout(this).apply {
            setBackgroundColor(Color.parseColor("#1D2A44"))
            setPadding(dp(32f), dp(40f), dp(32f), dp(22f))
        }
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
            )
        }

        // Left: Live camera preview (on-demand only)
        val camFrame = FrameLayout(this).apply {
            background = DesignTokens.makePill(this@TreasureHuntActivity, Color.BLACK, Color.parseColor("#FFE484"), 2.0f, 20f)
            setPadding(dp(4f), dp(4f), dp(4f), dp(4f))
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1.15f).apply {
                marginEnd = dp(20f)
            }
        }
        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleX = if (app.config.mirrorCamera) -1f else 1f
        }
        camFrame.addView(previewView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        row.addView(camFrame)

        // Right: Challenge prompt & feedback panel
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            background = DesignTokens.makePill(this@TreasureHuntActivity, Color.parseColor("#F2FFFDF5"), DesignTokens.WOOD_BORDER, 1.5f, 22f)
            setPadding(dp(24f), dp(20f), dp(24f), dp(20f))
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 0.95f)
        }

        val tvHeader = TextView(this).apply {
            text = "🔍 团团实物寻宝"
            textSize = 26f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
        }
        panel.addView(tvHeader)

        tvPrompt = TextView(this).apply {
            text = "正在想一道好玩的寻宝题目…"
            textSize = 22f
            setTextColor(Color.parseColor("#B45309"))
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(18f) }
        }
        panel.addView(tvPrompt)

        tvHint = TextView(this).apply {
            text = "小提示：拿到镜头前清晰展示就好哦"
            textSize = 16f
            setTextColor(Color.parseColor("#6B7280"))
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(8f) }
        }
        panel.addView(tvHint)

        tvFeedback = TextView(this).apply {
            text = "按「📸 给团团看」让团团认一认吧！"
            textSize = 19f
            setTextColor(DesignTokens.INK_COCOA)
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@TreasureHuntActivity, Color.parseColor("#FFF4DB"), DesignTokens.WOOD_BORDER, 1f, 16f)
            setPadding(dp(16f), dp(14f), dp(16f), dp(14f))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ).apply { topMargin = dp(16f); bottomMargin = dp(16f) }
        }
        panel.addView(tvFeedback)

        fun makeBtn(label: String, bg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
            text = label
            textSize = 18f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@TreasureHuntActivity, bg)
            setPadding(dp(18f), dp(12f), dp(18f), dp(12f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { onClick() }
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(8f) }
        }

        btnSnap = makeBtn("📸 给团团看！", DesignTokens.BRAND_GREEN) { captureAndVerify() }
        val btnTimer = makeBtn("⏱ 3秒倒计时自拍", Color.parseColor("#E08B3E")) { startCountdownSnap() }
        val btnSkip = makeBtn("🔄 换一题", Color.parseColor("#5C7FA8")) { startNewChallenge() }
        val btnBack = makeBtn("返回树屋", Color.parseColor("#A85B5B")) { finish() }

        panel.addView(btnSnap)
        panel.addView(btnTimer)
        panel.addView(btnSkip)
        panel.addView(btnBack)
        row.addView(panel)

        root.addView(row)
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)
        setContentView(root)
        btnSnap.requestFocus()
    }

    @SuppressLint("UnsafeOptInUsageError")
    private fun bindCameraOnDemand() {
        val camId = TvCameraSelector.findFirstCameraId(this)
        if (camId == null) {
            tvFeedback.text = "未检测到摄像头，请检查顶部镜头连接哦～"
            return
        }
        cameraActive = true
        val myGen = cameraSessionGen.incrementAndGet()
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            if (!cameraActive || myGen != cameraSessionGen.get() ||
                !lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.STARTED)
            ) {
                return@addListener
            }
            try {
                val provider = future.get()
                cameraProvider = provider
                val selector = TvCameraSelector.buildSelector(camId)
                val preview = Preview.Builder().build().also {
                    it.setSurfaceProvider(previewView.surfaceProvider)
                }
                val analysis = ImageAnalysis.Builder()
                    .setTargetResolution(Size(640, 480))
                    .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                analysis.setAnalyzer(analysisExecutor) { proxy ->
                    try {
                        val w = proxy.width
                        val h = proxy.height
                        val plane = proxy.planes[0]
                        val buf = plane.buffer
                        val rowStride = plane.rowStride
                        val rowBytes = w * plane.pixelStride
                        buf.rewind()
                        var bmp = reusableFrameBmp
                        if (bmp == null || bmp.isRecycled || bmp.width != w || bmp.height != h) {
                            bmp?.recycle()
                            bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                            reusableFrameBmp = bmp
                        }
                        if (rowStride == rowBytes) {
                            bmp.copyPixelsFromBuffer(buf)
                        } else {
                            val needed = w * h * 4
                            val packed = packedRgbaBuf?.takeIf { it.size == needed }
                                ?: ByteArray(needed).also { packedRgbaBuf = it }
                            for (row in 0 until h) {
                                buf.position(row * rowStride)
                                buf.get(packed, row * rowBytes, rowBytes)
                            }
                            bmp.copyPixelsFromBuffer(java.nio.ByteBuffer.wrap(packed))
                        }
                        synchronized(frameLock) {
                            latestBitmap = bmp
                        }
                        app.voiceAssistant.updateVisualPresence(personVisible = true)
                    } catch (_: Exception) {
                    } finally {
                        proxy.close()
                    }
                }
                provider.unbindAll()
                provider.bindToLifecycle(this, selector, preview, analysis)
            } catch (_: Exception) {
                tvFeedback.text = "摄像头暂被占用，稍后再试一次吧～"
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun unbindCamera() {
        cameraActive = false
        cameraSessionGen.incrementAndGet()
        try {
            cameraProvider?.unbindAll()
        } catch (_: Exception) {
        }
    }

    private fun startNewChallenge() {
        val myGen = ++challengeGen
        val exclude = challenge?.targetEn.orEmpty()
        tvFeedback.text = "正在出新题目…"
        thread(name = "TreasureStart", isDaemon = true) {
            val ch = app.hubClient.startTreasureHunt(
                app.config,
                excludeEn = exclude,
                childName = app.store.state.childName
            )
            runOnUiThread {
                if (myGen != challengeGen || isFinishing || isDestroyed) return@runOnUiThread
                if (ch == null) {
                    tvPrompt.text = "暂时连不上团团大脑，请检查网络或配置哦～"
                    return@runOnUiThread
                }
                challenge = ch
                tvPrompt.text = "快去找：${ch.targetCn}（${ch.targetEn}）"
                tvHint.text = "小提示：${ch.hint}"
                tvFeedback.text = ch.promptSpoken
                app.voicePlayer.speakDynamicText(
                    text = ch.promptSpoken,
                    allowTts = app.config.aiTtsEnabled,
                    speakerId = app.config.aiTtsSpeakerId
                )
            }
        }
    }

    private fun captureAndVerify() {
        val ch = challenge ?: run { startNewChallenge(); return }
        if (!verifying.compareAndSet(false, true)) return
        val myGen = challengeGen
        val copy: Bitmap? = synchronized(frameLock) {
            latestBitmap?.takeIf { !it.isRecycled }?.let { it.copy(Bitmap.Config.ARGB_8888, false) }
        }
        if (copy == null) {
            verifying.set(false)
            tvFeedback.text = "画面还没准备好，再等一秒点「给团团看」吧！"
            return
        }
        btnSnap.text = "🔍 团团正在仔细看…"
        tvFeedback.text = "哇，让团团睁大眼睛认一认～"
        app.voicePlayer.playPop()

        thread(name = "TreasureVerify", isDaemon = true) {
            try {
                val b64 = GeminiInteractionsClient.encodeBitmapToSmallJpegBase64(copy, maxSide = 512, quality = 80)
                copy.recycle()
                if (b64.isNullOrBlank()) {
                    runOnUiThread { tvFeedback.text = "拍照有点模糊，我们再试一次吧！" }
                    return@thread
                }
                val res = app.hubClient.verifyTreasurePhoto(app.config, ch.challengeId, b64)
                runOnUiThread {
                    if (myGen != challengeGen || isFinishing || isDestroyed) return@runOnUiThread
                    if (res == null) {
                        tvFeedback.text = "团团刚刚眨眼啦，再点一次让我看清哦！"
                        return@runOnUiThread
                    }
                    if (res.matched) {
                        app.voicePlayer.playCelebrate()
                        val msg = "🎉 ${res.praiseSpoken}\n${res.englishTip}\n💡 ${res.bonusFact}"
                        tvFeedback.text = msg
                        app.voicePlayer.speakDynamicText(
                            text = "${res.praiseSpoken} ${res.englishTip}",
                            allowTts = app.config.aiTtsEnabled,
                            speakerId = app.config.aiTtsSpeakerId
                        )
                    } else {
                        tvFeedback.text = "${res.praiseSpoken}\n小提示：${ch.hint}"
                        app.voicePlayer.speakDynamicText(
                            text = res.praiseSpoken,
                            allowTts = app.config.aiTtsEnabled,
                            speakerId = app.config.aiTtsSpeakerId
                        )
                    }
                }
            } finally {
                verifying.set(false)
                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        btnSnap.text = "📸 给团团看！"
                    }
                }
            }
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        val focused = currentFocus ?: window.decorView.findFocus()
        return when (keyCode) {
            KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER -> {
                if (focused == null || focused === btnSnap) {
                    captureAndVerify()
                    true
                } else {
                    super.onKeyDown(keyCode, event)
                }
            }
            KeyEvent.KEYCODE_BACK -> { finish(); true }
            else -> super.onKeyDown(keyCode, event)
        }
    }
}
