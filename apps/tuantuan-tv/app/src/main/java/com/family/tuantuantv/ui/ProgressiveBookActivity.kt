package com.family.tuantuantv.ui

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.media.MediaPlayer
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.sync.ProgressiveBookManifest
import com.family.tuantuantv.sync.TuantuanHubClient
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoiceUiState
import java.io.File
import java.io.FileOutputStream
import kotlin.concurrent.thread

/**
 * V31 Phase 2 / V34.0: 渐进式彩色插画有声绘本阅读器（已补齐语音监听、暂停轮询与停播止声）。
 */
class ProgressiveBookActivity : AppCompatActivity(), VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private val mainHandler = Handler(Looper.getMainLooper())
    private var bookId: String = ""
    private var manifest: ProgressiveBookManifest? = null
    private var currentPage = 1
    @Volatile private var polling = false
    private var pollErrorCount = 0
    private var mediaPlayer: MediaPlayer? = null
    private val audioReqGen = java.util.concurrent.atomic.AtomicInteger(0)
    private val imageCache = mutableMapOf<Int, Bitmap>()
    private var lastRealAudioPlayedPage = -1

    private lateinit var tvTitle: TextView
    private lateinit var tvStatusBadge: TextView
    private lateinit var ivArt: ImageView
    private lateinit var tvArtPending: TextView
    private lateinit var tvCaption: TextView
    private lateinit var tvPageInfo: TextView
    private lateinit var voiceHudBar: GlobalVoiceHudBar

    private val pollRunnable = object : Runnable {
        override fun run() {
            if (!polling || isFinishing || isDestroyed || bookId.isBlank()) return
            thread(name = "PBookPoll", isDaemon = true) {
                val updated = app.hubClient.fetchProgressiveBook(app.config, bookId)
                if (updated != null) {
                    pollErrorCount = 0
                    runOnUiThread {
                        if (isFinishing || isDestroyed || !polling) return@runOnUiThread
                        manifest = updated
                        renderCurrentPage(autoPlayIfNew = true)
                        if (updated.status == "ready" || updated.status == "error") {
                            polling = false
                        } else {
                            mainHandler.postDelayed(this, 2_500L)
                        }
                    }
                } else {
                    pollErrorCount++
                    if (pollErrorCount < 5) {
                        mainHandler.postDelayed(this, 3_000L)
                    } else {
                        polling = false
                        runOnUiThread {
                            if (!isFinishing && !isDestroyed) tvStatusBadge.text = "网络波动，稍后重开再试"
                        }
                    }
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O_MR1) {
            setTurnScreenOn(true)
        }
        app = TuantuanApp.instance
        bookId = intent.getStringExtra("book_id").orEmpty()
        intent.getStringExtra("manifest_json")?.let {
            manifest = TuantuanHubClient.parseProgressiveBook(it)
        }
        buildUi()
        renderCurrentPage(autoPlayIfNew = true)
        if (bookId.isNotBlank() && manifest == null) {
            polling = true
            mainHandler.post(pollRunnable)
        } else if (bookId.isNotBlank() && manifest?.status != "ready") {
            polling = true
            mainHandler.postDelayed(pollRunnable, 1_500L)
        }
    }

    override fun onResume() {
        super.onResume()
        app.onRemotePageAction = { action ->
            when (action) {
                AppAction.NextPage -> { turnPage(+1); true }
                AppAction.PrevPage -> { turnPage(-1); true }
                AppAction.ReplayAudio -> { playCurrentAudio(); true }
                AppAction.NavigateBack -> { finish(); true }
                else -> false
            }
        }
        if (bookId.isNotBlank() && manifest?.status != "ready" && manifest?.status != "error" && !polling) {
            pollErrorCount = 0
            polling = true
            mainHandler.postDelayed(pollRunnable, 1_500L)
        }
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.start()
        }
    }

    override fun onPause() {
        super.onPause()
        polling = false
        mainHandler.removeCallbacks(pollRunnable)
        app.onRemotePageAction = null
        app.voiceAssistant.setListener(null)
        stopAudio()
    }

    override fun onDestroy() {
        polling = false
        mainHandler.removeCallbacksAndMessages(null)
        stopAudio()
        imageCache.values.forEach { if (!it.isRecycled) it.recycle() }
        imageCache.clear()
        super.onDestroy()
    }

    private fun buildUi() {
        val dp = { v: Float -> DesignTokens.dp(this, v) }
        val root = FrameLayout(this).apply {
            setBackgroundColor(Color.parseColor("#FFF4DF"))
            setPadding(dp(34f), dp(22f), dp(34f), dp(22f))
        }
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
        }

        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        tvTitle = TextView(this).apply {
            text = manifest?.title ?: "📖 团团 AI 有声绘本"
            textSize = 24f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        tvStatusBadge = TextView(this).apply {
            text = "准备绘制中…"
            textSize = 14f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@ProgressiveBookActivity, Color.parseColor("#E89B4C"))
            setPadding(dp(14f), dp(6f), dp(14f), dp(6f))
        }
        header.addView(tvTitle)
        header.addView(tvStatusBadge)
        col.addView(header)

        val artFrame = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@ProgressiveBookActivity, true, DesignTokens.WOOD_BORDER, 22f)
            setPadding(dp(8f), dp(8f), dp(8f), dp(8f))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ).apply { topMargin = dp(12f); bottomMargin = dp(12f) }
        }
        ivArt = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
        }
        tvArtPending = TextView(this).apply {
            text = "🎨 团团正在为这一页画彩色插画，马上就好…"
            textSize = 20f
            setTextColor(DesignTokens.INK_COCOA)
            gravity = Gravity.CENTER
            visibility = View.GONE
        }
        artFrame.addView(ivArt, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        artFrame.addView(tvArtPending, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER
        ))
        col.addView(artFrame)

        tvCaption = TextView(this).apply {
            text = "团团正在为你编织好玩的故事呀…"
            textSize = 21f
            setTextColor(DesignTokens.INK_COCOA)
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@ProgressiveBookActivity, Color.parseColor("#F5FFFFFF"), DesignTokens.WOOD_BORDER, 1.2f, 18f)
            setPadding(dp(22f), dp(12f), dp(22f), dp(12f))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        col.addView(tvCaption)

        val btnRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(12f) }
        }
        fun makeBtn(label: String, bg: Int, onClick: () -> Unit): TextView = TextView(this).apply {
            text = label
            textSize = 16f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@ProgressiveBookActivity, bg)
            setPadding(dp(18f), dp(9f), dp(18f), dp(9f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { onClick() }
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(dp(8f), 0, dp(8f), 0) }
        }

        val btnPrev = makeBtn("◀ 上一页", Color.parseColor("#5C7FA8")) { turnPage(-1) }
        tvPageInfo = TextView(this).apply {
            text = "1 / 1"
            textSize = 17f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            setPadding(dp(14f), 0, dp(14f), 0)
        }
        val btnNext = makeBtn("下一页 ▶", DesignTokens.BRAND_GREEN) { turnPage(+1) }
        val btnReplay = makeBtn("🔊 重读本页", Color.parseColor("#E89B4C")) { playCurrentAudio() }
        val btnPush = makeBtn("📲 推给墨水屏", Color.parseColor("#6B4E9B")) { pushToBoard() }
        val btnBack = makeBtn("返回", Color.parseColor("#A85B5B")) { finish() }

        btnRow.addView(btnPrev)
        btnRow.addView(tvPageInfo)
        btnRow.addView(btnNext)
        btnRow.addView(btnReplay)
        btnRow.addView(btnPush)
        btnRow.addView(btnBack)
        col.addView(btnRow)

        root.addView(col, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)
        setContentView(root)
        btnNext.requestFocus()
    }

    private fun turnPage(delta: Int) {
        val total = manifest?.pageCount ?: 1
        val next = (currentPage + delta).coerceIn(1, total)
        if (next != currentPage) {
            currentPage = next
            renderCurrentPage(autoPlayIfNew = true)
        }
    }

    private fun renderCurrentPage(autoPlayIfNew: Boolean) {
        val m = manifest ?: return
        tvTitle.text = "📖 ${m.title}"
        tvStatusBadge.text = when {
            m.kpb2Ready -> "✨ 已同步至墨水屏"
            m.status == "error" -> "生成遇到波动"
            else -> "正在绘制 ${m.readyPages}/${m.pageCount} 页…"
        }
        tvStatusBadge.background = DesignTokens.makePill(
            this,
            if (m.kpb2Ready) DesignTokens.BRAND_GREEN else Color.parseColor("#E89B4C")
        )
        currentPage = currentPage.coerceIn(1, m.pageCount.coerceAtLeast(1))
        tvPageInfo.text = "$currentPage / ${m.pageCount}"
        val pg = m.pages.firstOrNull { it.page == currentPage } ?: return
        tvCaption.text = pg.text

        val cached = imageCache[currentPage]
        if (cached != null && !cached.isRecycled) {
            ivArt.setImageBitmap(cached)
            tvArtPending.visibility = View.GONE
        } else if (pg.imageReady && pg.imageUrl.isNotBlank()) {
            ivArt.setImageDrawable(null)
            tvArtPending.text = "✨ 正在加载第 $currentPage 页高清插画…"
            tvArtPending.visibility = View.VISIBLE
            val targetPage = currentPage
            val url = pg.imageUrl
            thread(name = "PBookImgLoad", isDaemon = true) {
                val bytes = app.hubClient.downloadPathBytes(app.config, url)
                val bmp = bytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
                if (bmp == null) {
                    runOnUiThread {
                        if (!isFinishing && !isDestroyed && currentPage == targetPage) {
                            tvArtPending.text = "图片加载有点慢，翻页或重进再试试吧~"
                        }
                    }
                    return@thread
                }
                runOnUiThread {
                    if (isFinishing || isDestroyed) {
                        bmp.recycle()
                        return@runOnUiThread
                    }
                    imageCache[targetPage]?.recycle()
                    imageCache[targetPage] = bmp
                    if (currentPage == targetPage) {
                        ivArt.setImageBitmap(bmp)
                        tvArtPending.visibility = View.GONE
                    }
                }
            }
        } else {
            ivArt.setImageDrawable(null)
            tvArtPending.text = "🎨 团团正在为第 $currentPage 页画彩色插画，马上就好…"
            tvArtPending.visibility = View.VISIBLE
        }

        if (autoPlayIfNew && pg.audioReady && lastRealAudioPlayedPage != currentPage) {
            lastRealAudioPlayedPage = currentPage
            playCurrentAudio()
        }
    }

    private fun playCurrentAudio() {
        val m = manifest ?: return
        val pg = m.pages.firstOrNull { it.page == currentPage } ?: return
        val myGen = audioReqGen.incrementAndGet()
        stopAudio()
        if (pg.audioReady && pg.audioUrl.isNotBlank()) {
            val targetPage = currentPage
            val url = pg.audioUrl
            thread(name = "PBookAudio", isDaemon = true) {
                val wav = app.hubClient.downloadPathBytes(app.config, url)
                if (wav == null || wav.size < 44) {
                    runOnUiThread {
                        if (myGen == audioReqGen.get() && !isFinishing && !isDestroyed && currentPage == targetPage) {
                            speakFallback(pg.text)
                        }
                    }
                    return@thread
                }
                val tmp = File(cacheDir, "pbook_${bookId}_p${targetPage}.wav")
                FileOutputStream(tmp).use { it.write(wav) }
                runOnUiThread {
                    if (myGen != audioReqGen.get() || isFinishing || isDestroyed || currentPage != targetPage) return@runOnUiThread
                    stopAudio()
                    try {
                        mediaPlayer = MediaPlayer().apply {
                            setDataSource(tmp.absolutePath)
                            setOnCompletionListener { stopAudio() }
                            setOnErrorListener { _, _, _ -> stopAudio(); speakFallback(pg.text); true }
                            prepare()
                            start()
                        }
                    } catch (_: Exception) {
                        stopAudio()
                        speakFallback(pg.text)
                    }
                }
            }
        } else {
            speakFallback(pg.text)
        }
    }

    private fun speakFallback(text: String) {
        if (text.isNotBlank()) {
            app.voicePlayer.speakDynamicText(
                text = text,
                allowTts = app.config.aiTtsEnabled,
                speakerId = app.config.aiTtsSpeakerId
            )
        }
    }

    private fun stopAudio() {
        app.voicePlayer.stopVoiceForBargeIn()
        try {
            mediaPlayer?.stop()
        } catch (_: Exception) {
        }
        try {
            mediaPlayer?.release()
        } catch (_: Exception) {
        }
        mediaPlayer = null
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread { if (::voiceHudBar.isInitialized) voiceHudBar.renderState(state) }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app)
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        runOnUiThread {
            when {
                text.contains("下一页") || text.contains("下一张") -> { voiceHudBar.flashHeard(text); turnPage(+1) }
                text.contains("上一页") || text.contains("上一张") -> { voiceHudBar.flashHeard(text); turnPage(-1) }
                text.contains("重读") || text.contains("再读") -> { voiceHudBar.flashHeard(text); playCurrentAudio() }
                text.contains("推") && text.contains("墨水") -> { voiceHudBar.flashHeard(text); pushToBoard() }
                else -> {
                    val action = VoiceIntentParser.parse(text, emptyList(), inReaderScene = true)
                    when (action) {
                        AppAction.NextPage -> { voiceHudBar.flashHeard(text); turnPage(+1) }
                        AppAction.PrevPage -> { voiceHudBar.flashHeard(text); turnPage(-1) }
                        AppAction.ReplayAudio -> { voiceHudBar.flashHeard(text); playCurrentAudio() }
                        else -> VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, action)
                    }
                }
            }
        }
    }

    private fun pushToBoard() {
        val m = manifest ?: return
        if (!m.kpb2Ready) {
            tvStatusBadge.text = "还在绘制中，稍等几秒再推哦"
            return
        }
        app.hubClient.postHandoffAsync(
            app.config,
            toTerminal = "board_565",
            kind = "book",
            payload = mapOf("book_id" to m.bookId, "title" to m.title, "page" to currentPage)
        )
        tvStatusBadge.text = "📲 已送到床头墨水屏！"
        app.voicePlayer.playCelebrate()
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        val focused = currentFocus ?: window.decorView.findFocus()
        // 仅在无焦点时提供快捷翻页；按钮已获焦时让遥控器正常在上一页/下一页/重读/推送/返回之间移动！
        if (focused == null) {
            return when (keyCode) {
                KeyEvent.KEYCODE_DPAD_RIGHT -> { turnPage(+1); true }
                KeyEvent.KEYCODE_DPAD_LEFT -> { turnPage(-1); true }
                KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE -> { playCurrentAudio(); true }
                KeyEvent.KEYCODE_BACK -> { finish(); true }
                else -> super.onKeyDown(keyCode, event)
            }
        }
        return when (keyCode) {
            KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE -> { playCurrentAudio(); true }
            KeyEvent.KEYCODE_BACK -> { finish(); true }
            else -> super.onKeyDown(keyCode, event)
        }
    }
}
