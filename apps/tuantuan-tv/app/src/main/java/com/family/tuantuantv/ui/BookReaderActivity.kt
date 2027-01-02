package com.family.tuantuantv.ui

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.media.AudioManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiLessonType
import com.family.tuantuantv.ai.AiPetBrain
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.library.BookAudioMode
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.library.BookSourceType
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.vision.CameraVisionEngine
import com.family.tuantuantv.vision.EyeCareDistanceState
import com.family.tuantuantv.vision.EyeCareStateMachine
import com.family.tuantuantv.vision.GestureAndPositionDetector
import com.family.tuantuantv.vision.GestureTrigger
import com.family.tuantuantv.vision.MultiPlayerTracker
import com.family.tuantuantv.vision.PlayerSelectMode
import com.family.tuantuantv.vision.VisionFrameResult
import com.family.tuantuantv.vision.VisionMode
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState
import java.io.File
import kotlin.concurrent.thread

/**
 * V2.1 沉浸式水彩绘本剧场阅读页：
 * - 95% 暖纸沉浸画幅，顶栏与视频进度条 4.2 秒后自动淡出
 * - 新增：同系列「上一本 / 下一本」连播切换、视频播放进度条与 10 秒快进/快退、水彩加载等待卡
 * - PDF 下一页后台预渲染平滑淡入 + 逐页/单轨音频同步 + 水彩团团捂眼温柔护眼
 */
class BookReaderActivity : AppCompatActivity(),
    CameraVisionEngine.Listener,
    VoiceAssistantEngine.Listener {

    private lateinit var app: TuantuanApp
    private lateinit var book: BookItem
    private var prevBook: BookItem? = null
    private var nextBook: BookItem? = null

    private lateinit var ivPage: ImageView
    private lateinit var playerView: PlayerView
    private lateinit var loadingCard: LinearLayout
    private lateinit var tvLoadingHint: TextView
    private lateinit var topHudBar: LinearLayout
    private lateinit var tvPageCounter: TextView
    private lateinit var btnPlayPause: TextView
    private lateinit var btnVoiceReader: TextView
    private lateinit var btnEdgePrev: TextView
    private lateinit var btnEdgeNext: TextView
    private lateinit var videoProgressBarBox: LinearLayout
    private lateinit var videoProgress: ProgressBar
    private lateinit var tvVideoTime: TextView
    private lateinit var tvParentCaption: TextView
    private lateinit var tvDarkToast: TextView
    private lateinit var tvGestureFeedback: TextView
    private lateinit var eyeCareOverlay: FrameLayout
    private lateinit var eyeCareAvatar: TuantuanAvatarView
    private lateinit var voiceHudBar: GlobalVoiceHudBar

    private var currentPage = 0
    private var totalPages = 1
    private var localPdfFile: File? = null
    @Volatile private var prefetchedPageIdx = -1
    @Volatile private var prefetchedBitmap: Bitmap? = null
    private val pageAudioReqGen = java.util.concurrent.atomic.AtomicInteger(0)

    private var pageAudioPlayer: MediaPlayer? = null
    private var exoPlayer: ExoPlayer? = null
    private var isPausedByUser = false
    private var isPausedByEyeCare = false
    private var isDuckingForVoice = false
    @Volatile private var isWaitingAiQa = false
    private var hasRecordedFinish = false
    @Volatile private var pageRenderGen = 0
    @Volatile private var singleTrackErrorCount = 0

    private val mainHandler = Handler(Looper.getMainLooper())
    private lateinit var visionEngine: CameraVisionEngine
    private val multiTracker = MultiPlayerTracker().apply { setMode(PlayerSelectMode.LOCK_ONE) }
    private val gesture = GestureAndPositionDetector(zoneCount = 3)
    private lateinit var eyeCare: EyeCareStateMachine

    private val hideHudRunnable = Runnable {
        topHudBar.animate().alpha(0f).setDuration(420).start()
        btnEdgePrev.animate().alpha(0f).setDuration(420).start()
        btnEdgeNext.animate().alpha(0f).setDuration(420).start()
        if (videoProgressBarBox.visibility == View.VISIBLE) {
            videoProgressBarBox.animate().alpha(0f).setDuration(420).start()
        }
    }

    private val syncTimestampTicker = object : Runnable {
        override fun run() {
            checkSingleTrackAutoTurn()
            updateVideoProgressUi()
            mainHandler.postDelayed(this, 450L)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance

        val bookId = intent.getStringExtra("bookId")
        val found = bookId?.let { app.libraryManager.findBookById(it) } ?: app.libraryManager.getBooks().firstOrNull()
        if (found == null) {
            finish()
            return
        }
        book = found
        prevBook = app.libraryManager.findAdjacentBook(book, -1, app.config.hiddenCategories)
        nextBook = app.libraryManager.findAdjacentBook(book, +1, app.config.hiddenCategories)
            ?.takeIf { (!app.config.hideParentGuides || !it.isParentGuide) && (!app.config.hideFutureLibrary || !it.isFutureLibrary) }
        app.lastReadThemeHint = book.themeHint
        val safeHubBookId = com.family.tuantuantv.sync.TuantuanHubClient.sanitizeBookId(book.id)
        app.lastReadBookId = safeHubBookId
        app.lastReadBookTitle = book.displayTitle
        val savedProg = app.store.state.bookProgress[book.id]
        currentPage = savedProg?.lastPage ?: 0
        app.lastReadPage = currentPage + 1
        totalPages = book.pages.size.coerceAtLeast(1)
        if ((book.mediaType == BookMediaType.PDF || book.mediaType == BookMediaType.IMAGE_FOLDER) &&
            app.pushedHubBookIds.add(safeHubBookId)
        ) {
            app.hubClient.renderAndPushBookToHubAsync(
                app.config, book, app.libraryManager, savedProg?.pageTimestampsMs.orEmpty()
            )
        }

        eyeCare = EyeCareStateMachine(
            shoulderThreshold = app.config.tooCloseShoulderThreshold,
            earThreshold = app.config.tooCloseEarThreshold,
            darkLumaThreshold = app.config.darkLumaThreshold
        )
        visionEngine = CameraVisionEngine(this).apply { setListener(this@BookReaderActivity) }

        buildUi()
        loadBookContent()
        showHudTemporarily()
        // V19.0「三明治互动课堂」课前 5 秒团团好奇心引子与陪读锦囊（仅领学模式非阻塞展示）
        if (intent.getBooleanExtra(com.family.tuantuantv.learning.GuidedLearningCoordinator.EXTRA_GUIDED_MODE, false)) {
            val stepBadge = intent.getStringExtra(com.family.tuantuantv.learning.GuidedLearningCoordinator.EXTRA_STEP_BADGE)
                .orEmpty().ifBlank { "团团小课堂" }
            val guidedTip = intent.getStringExtra(com.family.tuantuantv.learning.GuidedLearningCoordinator.EXTRA_PARENT_TIP).orEmpty()
            val hook = AiPetBrain.bookOpeningHook(book, app.store.state.childName)
            mainHandler.postDelayed({
                if (!isFinishing && !isDestroyed) {
                    flashGestureFeedback("🐱 $stepBadge · $hook", Color.parseColor("#E65C9E78"), holdMs = 4600L)
                    if (app.config.showParentSubtitle && guidedTip.isNotBlank()) {
                        tvParentCaption.visibility = View.VISIBLE
                        tvParentCaption.text = "👴👵 $guidedTip"
                    }
                }
            }, 500L)
        }
    }

    private fun buildUi() {
        val root = FrameLayout(this).apply { setBackgroundColor(DesignTokens.BG_CREAM) }

        // 95% 暖纸绘本主画面
        ivPage = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            cropToPadding = true
            setPadding(dp(76f), dp(96f), dp(76f), dp(96f))
            isClickable = true
            setOnClickListener {
                showHudTemporarily()
                turnPage(+1, manual = true)
            }
        }
        root.addView(ivPage, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        playerView = PlayerView(this).apply {
            visibility = View.GONE
            useController = false
            setOnClickListener { showHudTemporarily() }
        }
        root.addView(playerView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        // 温暖水彩加载等待卡（缓冲 NAS PDF/MP4 时呈现，彻底告别黑屏白屏干等）
        loadingCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            background = DesignTokens.makeParchmentCard(this@BookReaderActivity, true, DesignTokens.WOOD_BORDER, 28f)
            setPadding(dp(36f), dp(24f), dp(36f), dp(24f))
            elevation = 10f
            visibility = View.GONE

            val miniPet = TuantuanAvatarView(this@BookReaderActivity).apply {
                stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
                poseAction = TuantuanAvatarView.PoseAction.WAVE_GREET
                petCenterYRatio = 0.56f
                petScaleRatio = 0.88f
                isFocusable = false
            }
            addView(miniPet, LinearLayout.LayoutParams(dp(120f), dp(120f)))
            tvLoadingHint = TextView(this@BookReaderActivity).apply {
                text = "团团正在帮${app.store.state.childName}翻开绘本…"
                textSize = 20f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                setPadding(0, dp(8f), 0, 0)
            }
            addView(tvLoadingHint)
        }
        root.addView(loadingCard, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER
        ))

        // 顶部柔和浮层控制条（避让 16dp 顶部语音微章，4.2s 自动淡出）
        topHudBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(24f), dp(40f), dp(24f), dp(8f))
        }
        topHudBar.addView(makeGlassPill("◀ 回书架", DesignTokens.CORAL_PEACH, Color.WHITE) { finish() })

        prevBook?.let {
            topHudBar.addView(makeGlassPill("◀ 上一本", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
                prevBook?.let { p -> switchToBook(p) }
            }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                marginStart = dp(10f)
            })
        }

        topHudBar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))

        tvPageCounter = TextView(this).apply {
            textSize = 15.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@BookReaderActivity, DesignTokens.GLASS_LIGHT, DesignTokens.WOOD_BORDER, 1.2f)
            setPadding(dp(16f), dp(7f), dp(16f), dp(7f))
            maxWidth = dp(330f)
            isSingleLine = true
            ellipsize = android.text.TextUtils.TruncateAt.END
        }
        topHudBar.addView(tvPageCounter)

        btnPlayPause = makeGlassPill("暂停", DesignTokens.BRAND_GREEN, Color.WHITE) { togglePause() }
        topHudBar.addView(btnPlayPause, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginStart = dp(10f) })

        val btnReplay = makeGlassPill("🔊 重读", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA) {
            if (book.mediaType == BookMediaType.VIDEO) {
                exoPlayer?.seekTo(0)
                exoPlayer?.play()
            } else {
                renderCurrentPage()
            }
        }
        topHudBar.addView(btnReplay, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginStart = dp(10f) })

        btnVoiceReader = makeGlassPill("🎙 语音点书", DesignTokens.SKY_BLUE, Color.WHITE) {
            isDuckingForVoice = true
            applyPlaybackPauseState()
            app.voicePlayer.playWake()
            app.voiceAssistant.triggerListenWindow("阅读点书")
        }
        topHudBar.addView(btnVoiceReader, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginStart = dp(10f) })

        nextBook?.let {
            topHudBar.addView(makeGlassPill("下一本 ▶", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
                nextBook?.let { n -> switchToBook(n) }
            }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                marginStart = dp(10f)
            })
        }

        root.addView(topHudBar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP
        ))

        // V6.0 左右边缘半透明大号翻页/切集箭头（随顶栏 4.2s 自动淡出，灵犀指针一指即翻！）
        btnEdgePrev = TextView(this).apply {
            text = "◀"
            textSize = 30f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@BookReaderActivity, Color.parseColor("#B8FFFDF7"), DesignTokens.WOOD_BORDER, 1.5f, 34f)
            isFocusable = false
            isClickable = true
            setOnClickListener {
                showHudTemporarily()
                if (book.mediaType == BookMediaType.VIDEO && prevBook != null) switchToBook(prevBook!!)
                else turnPage(-1, manual = true)
            }
        }
        root.addView(btnEdgePrev, FrameLayout.LayoutParams(dp(58f), dp(96f), Gravity.START or Gravity.CENTER_VERTICAL).apply {
            marginStart = dp(18f)
        })

        btnEdgeNext = TextView(this).apply {
            text = "▶"
            textSize = 30f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@BookReaderActivity, Color.parseColor("#B8FFFDF7"), DesignTokens.WOOD_BORDER, 1.5f, 34f)
            isFocusable = false
            isClickable = true
            setOnClickListener {
                showHudTemporarily()
                if (book.mediaType == BookMediaType.VIDEO && nextBook != null) switchToBook(nextBook!!)
                else turnPage(+1, manual = true)
            }
        }
        root.addView(btnEdgeNext, FrameLayout.LayoutParams(dp(58f), dp(96f), Gravity.END or Gravity.CENTER_VERTICAL).apply {
            marginEnd = dp(18f)
        })

        // 暗光温和开灯提醒
        tvDarkToast = TextView(this).apply {
            text = "房间有点暗，开盏暖灯保护${app.store.state.childName}的小眼睛吧"
            textSize = 18f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@BookReaderActivity, DesignTokens.HONEY_SOFT, DesignTokens.WARM_YELLOW, 1.5f)
            setPadding(dp(24f), dp(10f), dp(24f), dp(10f))
            visibility = View.GONE
        }
        root.addView(tvDarkToast, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP or Gravity.CENTER_HORIZONTAL
        ).apply { topMargin = dp(68f) })

        // V3.0 手势/语音即时反馈胶囊（挥手翻页方向箭头、举手倾听状态，绝不盲挥！）
        tvGestureFeedback = TextView(this).apply {
            textSize = 22f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@BookReaderActivity, Color.parseColor("#D95C9E78"), Color.WHITE, 1.8f, 26f)
            setPadding(dp(28f), dp(12f), dp(28f), dp(12f))
            elevation = 10f
            visibility = View.GONE
        }
        root.addView(tvGestureFeedback, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.CENTER_HORIZONTAL or Gravity.TOP
        ).apply { topMargin = dp(116f) })

        // 底部视频播放进度条（仅 VIDEO 模式在唤出 HUD 时温柔显现）
        videoProgressBarBox = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = DesignTokens.makePill(this@BookReaderActivity, Color.parseColor("#DDFFFDF7"), DesignTokens.WOOD_BORDER, 1.3f, 22f)
            setPadding(dp(20f), dp(10f), dp(20f), dp(10f))
            visibility = View.GONE
        }
        videoProgress = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 1000
            progressDrawable.setTint(DesignTokens.BRAND_GREEN)
        }
        tvVideoTime = TextView(this).apply {
            text = "00:00 / 00:00"
            textSize = 15f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            setPadding(dp(14f), 0, 0, 0)
        }
        videoProgressBarBox.addView(videoProgress, LinearLayout.LayoutParams(dp(420f), dp(8f)))
        videoProgressBarBox.addView(tvVideoTime)
        root.addView(videoProgressBarBox, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(24f) })

        // 底部老人陪读大字栏（避让底部视频进度条，清晰两行不遮图）
        tvParentCaption = TextView(this).apply {
            textSize = 19f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@BookReaderActivity, Color.parseColor("#F0FFFDF8"), DesignTokens.WOOD_BORDER, 1.5f, 22f)
            setPadding(dp(24f), dp(9f), dp(24f), dp(9f))
            maxWidth = dp(820f)
            maxLines = 2
            ellipsize = android.text.TextUtils.TruncateAt.END
            visibility = View.GONE
        }
        val guidedTip = intent.getStringExtra(GuidedLearningCoordinator.EXTRA_PARENT_TIP).orEmpty()
        if (guidedTip.isNotBlank() && app.config.showParentSubtitle) {
            tvParentCaption.text = "👴👵 $guidedTip"
            tvParentCaption.visibility = View.VISIBLE
            mainHandler.postDelayed({
                if (!isFinishing && tvParentCaption.text.toString().startsWith("👴👵")) {
                    tvParentCaption.visibility = View.GONE
                }
            }, 9000L)
        }
        root.addView(tvParentCaption, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { setMargins(dp(40f), 0, dp(40f), dp(62f)) })

        // 水彩团团捂眼护眼浮层
        eyeCareOverlay = FrameLayout(this).apply {
            visibility = View.GONE
            alpha = 0f
        }
        eyeCareAvatar = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TREEHOUSE
            poseAction = TuantuanAvatarView.PoseAction.COVER_EYES
            petCenterYRatio = 0.44f
            petScaleRatio = 0.46f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        eyeCareOverlay.addView(eyeCareAvatar, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        eyeCareOverlay.addView(TextView(this).apply {
            text = "哎呀，离得太近啦！退后两步，团团就能看清${app.store.state.childName}啦～"
            textSize = 26f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@BookReaderActivity, Color.parseColor("#F0FFFDF7"), DesignTokens.WARM_YELLOW, 2f, 26f)
            setPadding(dp(34f), dp(14f), dp(34f), dp(14f))
        }, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(52f) })

        root.addView(eyeCareOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
    }

    private fun switchToBook(target: BookItem) {
        // V24.0/V34.0 连续视频剧集原位无缝切集，并同步更新全局阅读记录与主题提示
        if (book.mediaType == BookMediaType.VIDEO && target.mediaType == BookMediaType.VIDEO) {
            book = target
            currentPage = 0
            totalPages = 1
            hasRecordedFinish = false
            app.lastReadThemeHint = book.themeHint
            app.lastReadBookId = com.family.tuantuantv.sync.TuantuanHubClient.sanitizeBookId(book.id)
            app.lastReadBookTitle = book.displayTitle
            app.lastReadPage = 1
            val sameSeries = app.libraryManager.getBooks()
                .filter { it.category == book.category && it.subCategory == book.subCategory }
            val idx = sameSeries.indexOfFirst { it.id == book.id }
            prevBook = if (idx > 0) sameSeries[idx - 1] else null
            nextBook = if (idx >= 0 && idx + 1 < sameSeries.size) sameSeries[idx + 1] else null
            btnEdgePrev.visibility = if (prevBook != null) View.VISIBLE else View.INVISIBLE
            btnEdgeNext.visibility = if (nextBook != null) View.VISIBLE else View.INVISIBLE
            tvPageCounter.text = book.displayTitle
            val nextUri = if (book.sourceType == BookSourceType.SMB && book.remotePath.isNotBlank()) {
                Uri.parse(app.libraryManager.buildLoopbackStreamUrl(book.id, "video"))
            } else {
                null
            }
            val player = exoPlayer
            if (nextUri != null && player != null) {
                player.setMediaItem(MediaItem.fromUri(nextUri))
                player.prepare()
                if (!isPausedByUser && !isPausedByEyeCare && !isDuckingForVoice) {
                    player.play()
                    app.voiceAssistant.setMediaPlayingLoud(true)
                }
                showHudTemporarily()
                return
            }
        }
        startActivity(Intent(this, BookReaderActivity::class.java).apply {
            putExtra("bookId", target.id)
        })
        finish()
    }

    private fun makeGlassPill(label: String, bg: Int, fg: Int, onClick: () -> Unit): TextView {
        return TextView(this).apply {
            text = label
            textSize = 16f
            setTextColor(fg)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@BookReaderActivity, bg)
            setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f ->
                DesignTokens.animateSquishyFocus(v, f)
                v.background = DesignTokens.makePill(
                    this@BookReaderActivity,
                    bg,
                    if (f) Color.WHITE else Color.TRANSPARENT,
                    if (f) 3.5f else 0f
                )
                v.elevation = if (f) dp(10f).toFloat() else 0f
                if (f) showHudTemporarily()
            }
            setOnClickListener {
                showHudTemporarily()
                app.voicePlayer.playConfirm()
                onClick()
            }
        }
    }

    private fun showHudTemporarily(holdMs: Long = if (isFocusInTopHud()) 8000L else 4200L) {
        mainHandler.removeCallbacks(hideHudRunnable)
        topHudBar.animate().cancel()
        topHudBar.alpha = 1f
        btnEdgePrev.animate().cancel()
        btnEdgePrev.alpha = 0.92f
        btnEdgeNext.animate().cancel()
        btnEdgeNext.alpha = 0.92f
        if (book.mediaType == BookMediaType.VIDEO && exoPlayer != null) {
            videoProgressBarBox.visibility = View.VISIBLE
            videoProgressBarBox.animate().cancel()
            videoProgressBarBox.alpha = 1f
        }
        mainHandler.postDelayed(hideHudRunnable, holdMs)
    }

    private fun loadBookContent() {
        // V8.0 AI 绘本伴读开场悬念导语，激发 3 岁宝宝好奇心
        flashGestureFeedback("✨ ${AiPetBrain.bookOpeningHook(book, app.store.state.childName)}", Color.parseColor("#DD5C9E78"))
        when (book.mediaType) {
            BookMediaType.VIDEO -> startVideoBook()
            BookMediaType.PDF -> {
                loadingCard.visibility = View.VISIBLE
                tvLoadingHint.text = "正在翻开《${book.displayTitle}》…"
                thread {
                    val file = app.libraryManager.ensureLocalFile(app.config, book.sourceType, book.remotePath)
                    localPdfFile = file
                    runOnUiThread {
                        loadingCard.visibility = View.GONE
                        if (file == null) {
                            Toast.makeText(this, "加载 PDF 失败，请检查 NAS 连接", Toast.LENGTH_LONG).show()
                            finish()
                        } else {
                            renderCurrentPage()
                            if (book.audioMode == BookAudioMode.SINGLE_TRACK) startSingleTrackAudio()
                        }
                    }
                }
            }
            BookMediaType.IMAGE_FOLDER -> {
                renderCurrentPage()
                if (book.audioMode == BookAudioMode.SINGLE_TRACK) startSingleTrackAudio()
            }
        }
        prefetchNextBook()
    }

    /** V7.0 后台静默预缓存下一本/下一集（< 45MB），让自动连播零转圈秒开 */
    private fun prefetchNextBook() {
        val target = nextBook ?: return
        if (target.sourceType != BookSourceType.SMB) return
        thread(isDaemon = true, name = "NextBookPrefetch") {
            try {
                Thread.sleep(2500L)
                if (isFinishing || isDestroyed) return@thread
                when (target.mediaType) {
                    BookMediaType.PDF -> {
                        app.libraryManager.ensureLocalFile(
                            app.config, target.sourceType, target.remotePath, maxBytes = 45L * 1024 * 1024
                        )
                    }
                    BookMediaType.VIDEO -> {
                        // V24.0 SMB 视频已走 62ms HTTP Range 秒播，不再后台整集下载占带宽与内存！
                    }
                    BookMediaType.IMAGE_FOLDER -> {
                        target.pages.firstOrNull()?.imagePath?.let { p ->
                            app.libraryManager.ensureLocalFile(app.config, target.sourceType, p, maxBytes = 15L * 1024 * 1024)
                        }
                        target.pages.firstOrNull()?.audioPath?.let { a ->
                            app.libraryManager.ensureLocalFile(app.config, target.sourceType, a, maxBytes = 15L * 1024 * 1024)
                        }
                    }
                }
                target.singleAudioPath?.let { audio ->
                    if (!isFinishing && !isDestroyed) {
                        app.libraryManager.ensureLocalFile(app.config, target.sourceType, audio, maxBytes = 25L * 1024 * 1024)
                    }
                }
            } catch (_: Exception) {
            }
        }
    }

    private fun startVideoBook() {
        ivPage.visibility = View.GONE
        playerView.visibility = View.VISIBLE
        tvPageCounter.text = book.displayTitle
        // V22.0 SMB 边下边播流式秒开：不再傻等 100MB MP4 整文件下载，350ms 内直出首帧！
        if (book.sourceType == BookSourceType.SMB && book.remotePath.isNotBlank()) {
            loadingCard.visibility = View.GONE
            val streamUri = Uri.parse(app.libraryManager.buildLoopbackStreamUrl(book.id, "video"))
            startExoVideoWithUri(streamUri)
            return
        }
        loadingCard.visibility = View.VISIBLE
        tvLoadingHint.text = "正在准备动画《${book.displayTitle}》…"
        thread {
            val file = app.libraryManager.ensureLocalFile(app.config, book.sourceType, book.remotePath)
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                loadingCard.visibility = View.GONE
                if (file == null) {
                    Toast.makeText(this, "加载视频失败，请检查 NAS 连接", Toast.LENGTH_LONG).show()
                    finish()
                    return@runOnUiThread
                }
                startExoVideoWithUri(Uri.fromFile(file))
            }
        }
    }

    private fun startExoVideoWithUri(mediaUri: Uri) {
        val player = ExoPlayer.Builder(this).build()
        exoPlayer = player
        playerView.player = player
        player.setMediaItem(MediaItem.fromUri(mediaUri))
        var triedLocalFallback = !mediaUri.toString().startsWith("http://127.0.0.1")
        player.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_ENDED) onBookCompleted()
            }

            override fun onPlayerError(error: androidx.media3.common.PlaybackException) {
                if (!triedLocalFallback && book.sourceType == BookSourceType.SMB && book.remotePath.isNotBlank()) {
                    triedLocalFallback = true
                    flashGestureFeedback("切换稳定缓冲播放中…", Color.parseColor("#DDEFA94A"), 1800L)
                    thread(isDaemon = true, name = "VideoErrorFallback") {
                        val file = app.libraryManager.ensureLocalFile(app.config, book.sourceType, book.remotePath)
                        runOnUiThread {
                            if (isFinishing || isDestroyed) return@runOnUiThread
                            if (file != null && exoPlayer === player) {
                                player.setMediaItem(MediaItem.fromUri(Uri.fromFile(file)))
                                player.prepare()
                                player.play()
                            } else {
                                Toast.makeText(this@BookReaderActivity, "这集视频格式暂不支持，已自动切下一集", Toast.LENGTH_SHORT).show()
                                nextBook?.let { switchToBook(it) } ?: finish()
                            }
                        }
                    }
                } else {
                    Toast.makeText(this@BookReaderActivity, "这集视频暂无法解码，已自动切下一集", Toast.LENGTH_SHORT).show()
                    nextBook?.let { switchToBook(it) } ?: finish()
                }
            }
        })
        player.prepare()
        val isGuidedIntro = intent.getBooleanExtra(
            com.family.tuantuantv.learning.GuidedLearningCoordinator.EXTRA_GUIDED_MODE,
            false
        ) && !hasRecordedFinish
        if (isGuidedIntro) {
            // 领学模式下温柔等 2.2 秒让团团开课导语自然说完再启播动画，杜绝双声道撞车！
            mainHandler.postDelayed({
                if (!isFinishing && !isDestroyed && exoPlayer === player && !isPausedByUser && !isPausedByEyeCare && !isDuckingForVoice) {
                    player.play()
                    app.voiceAssistant.setMediaPlayingLoud(true)
                }
            }, 2200L)
        } else {
            player.play()
            app.voiceAssistant.setMediaPlayingLoud(true)
        }
        mainHandler.postDelayed(syncTimestampTicker, 500L)
        showHudTemporarily()
    }

    private fun startSingleTrackAudio() {
        val path = book.singleAudioPath ?: return
        singleTrackErrorCount = 0
        fun attachAudioListener(player: ExoPlayer) {
            player.addListener(object : Player.Listener {
                override fun onPlayerError(error: androidx.media3.common.PlaybackException) {
                    singleTrackErrorCount++
                    if (singleTrackErrorCount >= 3) {
                        runOnUiThread {
                            if (!isFinishing && !isDestroyed) {
                                flashGestureFeedback("音频加载波动，请稍后重试", Color.parseColor("#DDE37D6F"), 2200L)
                            }
                        }
                        app.voiceAssistant.setMediaPlayingLoud(false)
                    } else {
                        mainHandler.postDelayed({
                            if (!isFinishing && !isDestroyed && exoPlayer === player) {
                                player.prepare()
                                player.play()
                            }
                        }, 1200L)
                    }
                }
            })
        }
        if (book.sourceType == BookSourceType.SMB) {
            val streamUri = Uri.parse(app.libraryManager.buildLoopbackStreamUrl(book.id, "audio"))
            val player = ExoPlayer.Builder(this).build()
            exoPlayer = player
            attachAudioListener(player)
            player.setMediaItem(MediaItem.fromUri(streamUri))
            player.prepare()
            player.play()
            app.voiceAssistant.setMediaPlayingLoud(true)
            mainHandler.postDelayed(syncTimestampTicker, 600L)
            return
        }
        thread {
            val file = app.libraryManager.ensureLocalFile(app.config, book.sourceType, path) ?: return@thread
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                val player = ExoPlayer.Builder(this).build()
                exoPlayer = player
                attachAudioListener(player)
                player.setMediaItem(MediaItem.fromUri(Uri.fromFile(file)))
                player.prepare()
                player.play()
                app.voiceAssistant.setMediaPlayingLoud(true)
                mainHandler.postDelayed(syncTimestampTicker, 600L)
            }
        }
    }

    private fun updateVideoProgressUi() {
        val p = exoPlayer ?: return
        if (book.mediaType != BookMediaType.VIDEO) return
        val dur = p.duration.coerceAtLeast(1L)
        val pos = p.currentPosition.coerceIn(0L, dur)
        videoProgress.progress = ((pos * 1000L) / dur).toInt()
        tvVideoTime.text = "${formatMs(pos)} / ${formatMs(dur)}"
    }

    private fun formatMs(ms: Long): String {
        val sec = (ms / 1000L).coerceAtLeast(0L)
        return "%02d:%02d".format(sec / 60, sec % 60)
    }

    private fun checkSingleTrackAutoTurn() {
        val player = exoPlayer ?: return
        if (book.mediaType == BookMediaType.VIDEO || !player.isPlaying) return
        val stamps = app.store.state.bookProgress[book.id]?.pageTimestampsMs ?: return
        if (stamps.isEmpty()) return
        val pos = player.currentPosition
        val nextStamp = stamps[currentPage + 1]
        if (nextStamp != null && pos >= nextStamp && currentPage + 1 < totalPages) {
            turnPage(+1, manual = false)
        }
    }

    @Volatile
    private var currentPageBitmap: Bitmap? = null

    private fun setPageBitmapSmoothly(bmp: Bitmap) {
        currentPageBitmap = bmp
        ivPage.animate().cancel()
        ivPage.alpha = 0.25f
        ivPage.setImageBitmap(bmp)
        ivPage.animate().alpha(1f).setDuration(240).start()
    }

    private fun renderCurrentPage() {
        val myRenderGen = ++pageRenderGen
        val pdf = localPdfFile
        if (book.mediaType == BookMediaType.PDF && pdf != null) {
            val cached = if (prefetchedPageIdx == currentPage) prefetchedBitmap else null
            if (cached != null && !cached.isRecycled) {
                prefetchedBitmap = null
                prefetchedPageIdx = -1
                setPageBitmapSmoothly(cached)
                updatePageHudAndAudio()
                prefetchNextPdfPage(pdf, currentPage + 1)
                return
            }
            thread {
                val (bmp, count) = app.libraryManager.renderPdfPageBitmap(pdf, currentPage)
                runOnUiThread {
                    if (myRenderGen != pageRenderGen || isFinishing || isDestroyed) return@runOnUiThread
                    if (count > 0) totalPages = count
                    if (bmp != null) setPageBitmapSmoothly(bmp)
                    updatePageHudAndAudio()
                    if (currentPage + 1 < totalPages) prefetchNextPdfPage(pdf, currentPage + 1)
                }
            }
            return
        }

        val page = book.pages.getOrNull(currentPage) ?: return
        totalPages = book.pages.size.coerceAtLeast(1)
        when {
            page.imagePath.startsWith("asset://") -> {
                val rel = page.imagePath.removePrefix("asset://")
                try {
                    assets.open(rel).use {
                        BitmapFactory.decodeStream(it)?.let { raw ->
                            setPageBitmapSmoothly(softenDemoCardBitmap(rel, raw))
                        }
                    }
                } catch (e: Exception) {
                    android.util.Log.w("BookReader", "Missing asset: $rel", e)
                }
                updatePageHudAndAudio()
            }
            else -> {
                if (prefetchedPageIdx == currentPage && prefetchedBitmap != null) {
                    val bmp = prefetchedBitmap!!
                    prefetchedBitmap = null
                    prefetchedPageIdx = -1
                    setPageBitmapSmoothly(bmp)
                    updatePageHudAndAudio()
                    prefetchNextImagePage(currentPage + 1)
                } else {
                    thread(isDaemon = true, name = "LoadImgPage") {
                        val file = app.libraryManager.ensureLocalFile(app.config, book.sourceType, page.imagePath)
                        val bmp = file?.let { decodeBookImageFast(it) }
                        runOnUiThread {
                            if (myRenderGen != pageRenderGen || isFinishing || isDestroyed) return@runOnUiThread
                            if (bmp != null) setPageBitmapSmoothly(bmp)
                            updatePageHudAndAudio()
                        }
                        prefetchNextImagePage(currentPage + 1)
                    }
                }
            }
        }
    }

    private fun decodeBookImageFast(file: File): Bitmap? {
        // V24.0 强制两阶段降采样至 <=1920px，彻底消除 4K/6K 高分扫描绘本导致的 OOM 闪退重启！
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        var sample = 1
        val maxSide = maxOf(bounds.outWidth, bounds.outHeight)
        while (maxSide / (sample * 2) >= 1920) {
            sample *= 2
        }
        val isJpg = file.name.endsWith(".jpg", true) || file.name.endsWith(".jpeg", true)
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sample
            inPreferredConfig = if (isJpg) Bitmap.Config.RGB_565 else Bitmap.Config.ARGB_8888
        }
        return try {
            BitmapFactory.decodeFile(file.absolutePath, opts)
        } catch (_: OutOfMemoryError) {
            opts.inSampleSize = sample * 2
            opts.inPreferredConfig = Bitmap.Config.RGB_565
            try { BitmapFactory.decodeFile(file.absolutePath, opts) } catch (_: Throwable) { null }
        }
    }

    /** V11.0 图片绘本下一页图音并行预缓存（复用 SMB 长连接，翻页 0ms 瞬出） */
    private fun prefetchNextImagePage(nextIdx: Int) {
        val nextPage = book.pages.getOrNull(nextIdx) ?: return
        if (nextPage.imagePath.startsWith("asset://")) return
        thread(isDaemon = true, name = "PrefetchImgPage") {
            try {
                val imgFile = app.libraryManager.ensureLocalFile(app.config, book.sourceType, nextPage.imagePath)
                val bmp = imgFile?.let { decodeBookImageFast(it) }
                if (bmp != null && !isFinishing && !isDestroyed) {
                    prefetchedPageIdx = nextIdx
                    prefetchedBitmap = bmp
                }
                nextPage.audioPath?.takeIf { !it.startsWith("raw://") }?.let { audioP ->
                    app.libraryManager.ensureLocalFile(app.config, book.sourceType, audioP)
                }
            } catch (_: Exception) {
            }
        }
    }

    private fun prefetchNextPdfPage(pdf: File, nextIdx: Int) {
        if (nextIdx >= totalPages) return
        thread {
            val (bmp, _) = app.libraryManager.renderPdfPageBitmap(pdf, nextIdx)
            if (bmp != null) {
                prefetchedPageIdx = nextIdx
                prefetchedBitmap = bmp
            }
        }
    }

    private fun updatePageHudAndAudio() {
        app.lastReadPage = currentPage + 1
        tvPageCounter.text = "${book.displayTitle} · ${currentPage + 1} / $totalPages"
        val caption = book.pages.getOrNull(currentPage)?.captionText
        if (!caption.isNullOrBlank() && app.config.showParentSubtitle) {
            tvParentCaption.visibility = View.VISIBLE
            tvParentCaption.text = caption
        } else {
            tvParentCaption.visibility = View.GONE
        }

        if (book.audioMode == BookAudioMode.PER_PAGE) {
            playPerPageAudio(currentPage)
        }
    }

    private fun playPerPageAudio(pageIdx: Int) {
        val myReq = pageAudioReqGen.incrementAndGet()
        stopPerPageAudio()
        val audioPath = book.pages.getOrNull(pageIdx)?.audioPath ?: return
        if (audioPath.startsWith("raw://")) {
            val resName = audioPath.removePrefix("raw://")
            val resId = resources.getIdentifier(resName, "raw", packageName)
            if (resId != 0) {
                app.voiceAssistant.setMediaPlayingLoud(true)
                app.voicePlayer.speakRaw(resId) {
                    app.voiceAssistant.setMediaPlayingLoud(false)
                    if (myReq == pageAudioReqGen.get() && !isPausedByUser && !isPausedByEyeCare && !isFinishing && !isDestroyed) {
                        mainHandler.postDelayed({
                            if (myReq == pageAudioReqGen.get() && !isPausedByUser && !isPausedByEyeCare && currentPage == pageIdx) {
                                if (currentPage + 1 < totalPages) turnPage(+1, manual = false)
                                else onBookCompleted()
                            }
                        }, 3800L)
                    }
                }
            }
            return
        }

        thread {
            val file = app.libraryManager.ensureLocalFile(app.config, book.sourceType, audioPath) ?: return@thread
            runOnUiThread {
                if (myReq != pageAudioReqGen.get() || currentPage != pageIdx || isFinishing || isDestroyed) return@runOnUiThread
                stopPerPageAudio()
                try {
                    val mp = MediaPlayer().apply {
                        setDataSource(file.absolutePath)
                        setOnCompletionListener {
                            app.voiceAssistant.setMediaPlayingLoud(false)
                            if (myReq == pageAudioReqGen.get() && !isPausedByUser && !isPausedByEyeCare) {
                                mainHandler.postDelayed({
                                    if (myReq == pageAudioReqGen.get() && currentPage == pageIdx) {
                                        if (currentPage + 1 < totalPages) turnPage(+1, manual = false)
                                        else onBookCompleted()
                                    }
                                }, 1400L)
                            }
                        }
                        prepare()
                        start()
                    }
                    pageAudioPlayer = mp
                    app.voiceAssistant.setMediaPlayingLoud(true)
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun stopPerPageAudio() {
        try {
            pageAudioPlayer?.stop()
            pageAudioPlayer?.release()
        } catch (_: Exception) {
        }
        pageAudioPlayer = null
    }

    private fun turnPage(delta: Int, manual: Boolean) {
        if (book.mediaType == BookMediaType.VIDEO) return
        val next = currentPage + delta
        if (next >= totalPages) {
            onBookCompleted()
            return
        }
        if (next < 0) return
        currentPage = next
        val audioPos = if (manual && book.audioMode == BookAudioMode.SINGLE_TRACK) exoPlayer?.currentPosition else null
        app.store.recordBookPage(book.id, book.title, currentPage, totalPages, audioPosMs = audioPos)
        app.voicePlayer.playMarimba()
        renderCurrentPage()
    }

    private fun onBookCompleted() {
        if (hasRecordedFinish) return
        hasRecordedFinish = true
        app.store.recordBookFinished(book.id, book.title)
        app.petServerClient.pushTvMilestoneAsync(app.config, app.store.state, "book_finished", book.displayTitle)
        app.voicePlayer.playCelebrate()
        val guidedHandoff = app.guidedCoordinator.markCurrentLessonCompleted(
            AiLessonType.BOOK_READ,
            app.store.state.childName
        )
        if (guidedHandoff != null) {
            exoPlayer?.pause()
            app.voiceAssistant.setMediaPlayingLoud(false)
            // V19.0「三明治互动课堂」：课后 15 秒零挫败开口微问答 → 无缝衔接下一课庆祝卡
            PostLessonVoiceQuizDialog.show(this, app, book) {
                if (!isFinishing && !isDestroyed) {
                    LessonCompleteBridgeDialog.show(this, app, guidedHandoff) {
                        if (!isFinishing) finish()
                    }
                }
            }
            return
        }
        val canAutoNext = app.config.autoPlayNextEpisode && nextBook != null && !app.isSessionTimeUp() && !app.inDailyJourney
        // V8.0 AI 亲子延伸小提问：教爷爷奶奶顺势跟宝宝聊故事，提升语言输出
        val reflection = AiPetBrain.bookReflectionPrompt(book, app.store.state.childName)
        if (app.config.showParentSubtitle) {
            tvParentCaption.visibility = View.VISIBLE
            tvParentCaption.text = "✨ $reflection"
        }
        if (canAutoNext) {
            flashGestureFeedback("马上连播下一本：《${nextBook!!.displayTitle.take(14)}》▶", Color.parseColor("#DDEFA94A"))
        } else {
            flashGestureFeedback("✨ $reflection", Color.parseColor("#DD5C9E78"))
        }
        val finishRes = if (canAutoNext) R.raw.v_book_next_ep else R.raw.v_book_finish
        val doneOnce = java.util.concurrent.atomic.AtomicBoolean(false)
        val proceedFinish: () -> Unit = {
            if (doneOnce.compareAndSet(false, true)) {
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    if (app.inDailyJourney && app.dailyJourneyStep == 1) {
                        app.dailyJourneyStep = 2
                        val intent = Intent(this, PopGameActivity::class.java).apply {
                            book.themeHint?.let { putExtra("theme", it) }
                        }
                        startActivity(intent)
                        finish()
                    } else if (canAutoNext && nextBook != null) {
                        switchToBook(nextBook!!)
                    } else {
                        finish()
                    }
                }
            }
        }
        mainHandler.postDelayed({ proceedFinish() }, 5000L)
        app.voiceOrchestrator.speak(finishRes, VoicePriority.GAME_CUE, alwaysInvokeOnDone = true) {
            proceedFinish()
        }
    }

    private fun flashGestureFeedback(
        text: String,
        bgColor: Int = Color.parseColor("#DD5C9E78"),
        holdMs: Long = 1050L
    ) {
        tvGestureFeedback.animate().cancel()
        tvGestureFeedback.text = text
        tvGestureFeedback.background = DesignTokens.makePill(this, bgColor, Color.WHITE, 1.8f, 26f)
        tvGestureFeedback.alpha = 0f
        tvGestureFeedback.scaleX = 0.88f
        tvGestureFeedback.scaleY = 0.88f
        tvGestureFeedback.visibility = View.VISIBLE
        tvGestureFeedback.animate()
            .alpha(1f).scaleX(1f).scaleY(1f).setDuration(180)
            .withEndAction {
                tvGestureFeedback.animate().alpha(0f).setStartDelay(holdMs).setDuration(320)
                    .withEndAction { tvGestureFeedback.visibility = View.GONE }.start()
            }.start()
    }

    private fun softenDemoCardBitmap(rel: String, raw: Bitmap): Bitmap {
        if (!rel.startsWith("cards/")) return raw
        return try {
            val w = raw.width
            val h = raw.height
            if (w <= 0 || h <= 0 || w * h > 1_000_000) return raw
            val px = IntArray(w * h)
            raw.getPixels(px, 0, w, 0, 0, w, h)
            var hasTransparent = false
            for (i in px.indices) {
                if ((px[i] ushr 24) < 200) {
                    hasTransparent = true
                    break
                }
            }
            if (hasTransparent) return raw
            for (i in px.indices) {
                val c = px[i]
                val r = (c shr 16) and 0xFF
                val g = (c shr 8) and 0xFF
                val b = c and 0xFF
                if (r > 242 && g > 242 && b > 242) {
                    px[i] = Color.TRANSPARENT
                }
            }
            Bitmap.createBitmap(px, w, h, Bitmap.Config.ARGB_8888)
        } catch (_: Exception) {
            raw
        }
    }

    private fun togglePause() {
        isPausedByUser = !isPausedByUser
        applyPlaybackPauseState()
        btnPlayPause.text = if (isPausedByUser) "继续" else "暂停"
        btnPlayPause.background = DesignTokens.makePill(
            this,
            DesignTokens.BRAND_GREEN,
            if (btnPlayPause.isFocused) Color.WHITE else Color.TRANSPARENT,
            if (btnPlayPause.isFocused) 3.5f else 0f
        )
    }

    private fun applyPlaybackPauseState() {
        val shouldPause = isPausedByUser || isPausedByEyeCare || isDuckingForVoice
        if (shouldPause) {
            app.voicePlayer.stopVoiceForBargeIn()
        }
        exoPlayer?.let { p -> if (shouldPause) p.pause() else p.play() }
        pageAudioPlayer?.let { mp ->
            try {
                if (shouldPause && mp.isPlaying) mp.pause()
                else if (!shouldPause && !mp.isPlaying) mp.start()
            } catch (_: Exception) {
            }
        }
        app.voiceAssistant.setMediaPlayingLoud(!shouldPause && (exoPlayer != null || pageAudioPlayer != null))
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    override fun onResume() {
        super.onResume()
        visionEngine.start(this, VisionMode.READER_EYECARE)
        app.onRemotePageAction = { act ->
            when (act) {
                AppAction.NextPage -> { turnPage(+1, manual = true); true }
                AppAction.PrevPage -> { turnPage(-1, manual = true); true }
                AppAction.TogglePause -> { togglePause(); true }
                AppAction.NavigateBack -> { finish(); true }
                else -> false
            }
        }
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.start()
        }
        // V33.0 返回前台恢复播放状态与进度条定时器
        applyPlaybackPauseState()
        if (exoPlayer != null) {
            mainHandler.removeCallbacks(syncTimestampTicker)
            mainHandler.postDelayed(syncTimestampTicker, 500L)
        }
    }

    override fun onPause() {
        super.onPause()
        pageRenderGen++
        app.onRemotePageAction = null
        mainHandler.removeCallbacksAndMessages(null)
        isDuckingForVoice = false
        isWaitingAiQa = false
        isPausedByEyeCare = false
        eyeCare.reset()
        gesture.reset()
        eyeCareOverlay.visibility = View.GONE
        visionEngine.stop()
        app.voiceAssistant.setListener(null)
        app.voiceAssistant.setMediaPlayingLoud(false)
        app.voicePlayer.stopVoiceForBargeIn()
        exoPlayer?.pause()
        try { pageAudioPlayer?.pause() } catch (_: Exception) {}
    }

    override fun onDestroy() {
        super.onDestroy()
        stopPerPageAudio()
        exoPlayer?.release()
        exoPlayer = null
        visionEngine.release()
    }

    override fun onVisionFrame(frame: VisionFrameResult) {
        val now = SystemClock.uptimeMillis()
        val tracked = multiTracker.update(frame.poses, now)
        val player = (tracked.firstOrNull { it.isPrimary } ?: tracked.firstOrNull { it.isActive })?.toTrackedPlayer()

        if (app.config.eyeCareEnabled) {
            val snap = eyeCare.update(
                hasPerson = player != null,
                shoulderRatio = player?.shoulderWidth ?: 0f,
                earRatio = player?.earWidth ?: 0f,
                avgLuma = frame.avgLuma,
                nowMs = now
            )
            runOnUiThread {
                if (snap.shouldRemindDarkRoom) {
                    tvDarkToast.visibility = View.VISIBLE
                    mainHandler.postDelayed({ tvDarkToast.visibility = View.GONE }, 8000L)
                }
                if (snap.justEnteredTooClose) {
                    isPausedByEyeCare = true
                    applyPlaybackPauseState()
                    eyeCareOverlay.visibility = View.VISIBLE
                    eyeCareOverlay.animate().alpha(1f).setDuration(280).start()
                    app.voicePlayer.playEyeCareChime()
                    app.voiceOrchestrator.speak(R.raw.v_eyecare_close, VoicePriority.URGENT, cooldownKey = "eyecare_close", cooldownMs = 5000L)
                } else if (snap.justReturnedSafe) {
                    isPausedByEyeCare = false
                    eyeCareOverlay.animate().alpha(0f).setDuration(280).withEndAction {
                        eyeCareOverlay.visibility = View.GONE
                    }.start()
                    app.store.recordEyeCareSafeReturn()
                    val resumedOnce = java.util.concurrent.atomic.AtomicBoolean(false)
                    val resumeNow: () -> Unit = {
                        if (resumedOnce.compareAndSet(false, true)) runOnUiThread { applyPlaybackPauseState() }
                    }
                    mainHandler.postDelayed({ resumeNow() }, 2500L)
                    app.voiceOrchestrator.speak(R.raw.v_eyecare_safe, VoicePriority.URGENT, alwaysInvokeOnDone = true) { resumeNow() }
                } else if (snap.justPersonLeftFromClose) {
                    // V34.0 孩子暂时离开画面时仅收起遮罩并恢复状态，不误发亮眼星
                    isPausedByEyeCare = false
                    eyeCareOverlay.visibility = View.GONE
                    applyPlaybackPauseState()
                } else if (snap.distanceState == EyeCareDistanceState.SAFE && eyeCareOverlay.visibility == View.VISIBLE) {
                    isPausedByEyeCare = false
                    eyeCareOverlay.visibility = View.GONE
                    applyPlaybackPauseState()
                }
            }
        }

        if (isPausedByEyeCare) return
        val g = gesture.update(
            player = player,
            mirrorX = app.config.mirrorCamera,
            nowMs = now,
            enableRaiseHandListen = app.config.voiceAssistantEnabled,
            enableHoldConfirm = false,
            enableSwipe = app.config.swipePageEnabled
        )
        runOnUiThread {
            when (g.trigger) {
                GestureTrigger.SWIPE_NEXT -> {
                    if (book.mediaType == BookMediaType.VIDEO && nextBook != null) {
                        flashGestureFeedback("挥手切下一集 ▶")
                        switchToBook(nextBook!!)
                    } else {
                        flashGestureFeedback("下一页 ▶")
                        turnPage(+1, manual = true)
                    }
                }
                GestureTrigger.SWIPE_PREV -> {
                    if (book.mediaType == BookMediaType.VIDEO && prevBook != null) {
                        flashGestureFeedback("◀ 挥手切上一集")
                        switchToBook(prevBook!!)
                    } else {
                        flashGestureFeedback("◀ 上一页")
                        turnPage(-1, manual = true)
                    }
                }
                GestureTrigger.RAISE_HAND_LISTEN -> {
                    showHudTemporarily()
                    isDuckingForVoice = true
                    applyPlaybackPauseState()
                    flashGestureFeedback("● 团团竖起耳朵在听啦…", Color.parseColor("#DDEFA94A"))
                    app.voicePlayer.playWake()
                    app.voiceAssistant.triggerListenWindow("举手发言")
                }
                // V33.0 移除 BOTH_HANDS_EXIT，避免宝宝兴奋举双手看绘本/视频时被误踢出！
                else -> Unit
            }
        }
    }

    override fun onVisionStatus(available: Boolean, message: String) {}

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread {
            if (::voiceHudBar.isInitialized) voiceHudBar.renderState(state)
            if (state.mode == VoiceUiMode.LISTENING) {
                val msg = if (state.partialText.isNotBlank()) "● 听到了：「${state.partialText}」" else "● 团团竖起耳朵在听啦…"
                tvGestureFeedback.animate().cancel()
                tvGestureFeedback.text = msg
                tvGestureFeedback.background = DesignTokens.makePill(this, Color.parseColor("#DDEFA94A"), Color.WHITE, 1.8f, 26f)
                tvGestureFeedback.alpha = 1f
                tvGestureFeedback.visibility = View.VISIBLE
            } else if (isDuckingForVoice && !isWaitingAiQa) {
                isDuckingForVoice = false
                tvGestureFeedback.visibility = View.GONE
                applyPlaybackPauseState()
            }
        }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            isDuckingForVoice = true
            applyPlaybackPauseState()
            app.voicePlayer.playWake()
            flashGestureFeedback("● 团团听见啦，请说吧…", Color.parseColor("#DDEFA94A"))
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        val visibleTitles = app.libraryManager
            .getVisibleBooks(app.config.hiddenCategories, app.config.hideParentGuides, app.config.hideFutureLibrary)
            .map { it.title }
        val action = VoiceIntentParser.parse(text, visibleTitles, inReaderScene = true)
        if (action == null || action is AppAction.OpenQuestion) {
            val cleanQ = text.trim()
            val looksLikePageQ = action is AppAction.OpenQuestion ||
                app.voiceAssistant.lastUtteranceWasActiveSession ||
                listOf("什么", "为什么", "是谁", "哪", "怎么", "干嘛", "讲讲", "团团").any { cleanQ.contains(it) }
            if (!fromKeywordOnly && cleanQ.length >= 2 && looksLikePageQ &&
                com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTry(app.config)
            ) {
                runOnUiThread {
                    isDuckingForVoice = true
                    isWaitingAiQa = true
                    applyPlaybackPauseState()
                    flashGestureFeedback("🤔 团团看看这一页想一想…", Color.parseColor("#DDEFA94A"), 6000L)
                }
                val snapBmp = currentPageBitmap
                thread(name = "GeminiBookQaThread") {
                    val pageB64 = if (book.mediaType != BookMediaType.VIDEO) {
                        com.family.tuantuantv.ai.GeminiInteractionsClient.encodeBitmapToSmallJpegBase64(snapBmp)
                    } else null
                    val ans = com.family.tuantuantv.ai.GeminiInteractionsClient.answerBookPageQuestion(
                        config = app.config,
                        state = app.store.state,
                        book = book,
                        pageIndex1Based = currentPage + 1,
                        totalPages = totalPages,
                        question = cleanQ,
                        pageImageBase64 = pageB64
                    )
                    runOnUiThread {
                        isWaitingAiQa = false
                        if (isFinishing || isDestroyed) return@runOnUiThread
                        if (!ans.isNullOrBlank()) {
                            flashGestureFeedback("✨ $ans", Color.parseColor("#EE3D7B59"), 5000L)
                            val qaDone = java.util.concurrent.atomic.AtomicBoolean(false)
                            val resumeAfterQa: () -> Unit = {
                                if (qaDone.compareAndSet(false, true)) {
                                    runOnUiThread {
                                        isDuckingForVoice = false
                                        applyPlaybackPauseState()
                                    }
                                }
                            }
                            mainHandler.postDelayed({ resumeAfterQa() }, 7000L)
                            app.voicePlayer.speakDynamicText(
                                text = ans,
                                allowTts = app.config.aiTtsEnabled,
                                speakerId = app.config.aiTtsSpeakerId,
                                speed = app.config.aiTtsSpeed,
                                onDone = { resumeAfterQa() }
                            )
                        } else {
                            isDuckingForVoice = false
                            applyPlaybackPauseState()
                        }
                    }
                }
                return
            }
            runOnUiThread {
                isDuckingForVoice = false
                if (!fromKeywordOnly && cleanQ.length >= 2) {
                    app.monitor.recordUnmatchedUtterance(cleanQ, "BookReaderActivity")
                    flashGestureFeedback("可以说「下一页」「暂停」或「回书架」哦~", Color.parseColor("#DDEFA94A"), 2400L)
                }
                applyPlaybackPauseState()
            }
            return
        }
        runOnUiThread {
            isDuckingForVoice = false
            tvGestureFeedback.visibility = View.GONE
            when (action) {
                AppAction.NextPage -> {
                    if (book.mediaType == BookMediaType.VIDEO && nextBook != null) switchToBook(nextBook!!)
                    else turnPage(+1, manual = true)
                }
                AppAction.PrevPage -> {
                    if (book.mediaType == BookMediaType.VIDEO && prevBook != null) switchToBook(prevBook!!)
                    else turnPage(-1, manual = true)
                }
                AppAction.SwitchBatch -> nextBook?.let { switchToBook(it) }
                AppAction.OpenBookShelf -> finish()
                is AppAction.OpenBookByQuery -> {
                    val found = app.libraryManager.findBookByTitle(action.query)
                    if (found != null) switchToBook(found) else applyPlaybackPauseState()
                }
                AppAction.ReplayAudio -> {
                    if (book.mediaType == BookMediaType.VIDEO) {
                        exoPlayer?.seekTo(0)
                        exoPlayer?.play()
                    } else renderCurrentPage()
                }
                is AppAction.GotoPage -> {
                    currentPage = (action.pageNumber1Based - 1).coerceIn(0, (totalPages - 1).coerceAtLeast(0))
                    renderCurrentPage()
                }
                AppAction.TogglePause -> togglePause()
                AppAction.NavigateBack -> finish()
                AppAction.GoTreehouse -> AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)
                is AppAction.OpenFlashcards -> {
                    startActivity(Intent(this, FlashcardActivity::class.java).apply {
                        putExtra("theme", action.theme)
                        putExtra("quizMode", action.quizMode)
                    })
                    finish()
                }
                AppAction.GoSleepDiary -> {
                    startActivity(Intent(this, BedtimeDiaryActivity::class.java))
                    finish()
                }
                is AppAction.VolumeDelta -> {
                    val am = getSystemService(Context.AUDIO_SERVICE) as? AudioManager
                    val dir = if (action.deltaSteps >= 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER
                    am?.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, AudioManager.FLAG_SHOW_UI)
                    applyPlaybackPauseState()
                }
                else -> {
                    if (!AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)) {
                        applyPlaybackPauseState()
                    }
                }
            }
        }
    }

    private fun isFocusInTopHud(): Boolean {
        var cur: android.view.ViewParent? = (currentFocus ?: window.decorView.findFocus())?.parent
        while (cur != null) {
            if (cur === topHudBar) return true
            cur = cur.parent
        }
        return false
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        showHudTemporarily()
        // V34.0 焦点位于可见顶栏时，DPAD_DOWN 顺滑退回画面区，彻底解决焦点被顶栏锁死！
        if (topHudBar.alpha > 0.2f && isFocusInTopHud()) {
            if (keyCode == KeyEvent.KEYCODE_DPAD_DOWN) {
                ivPage.requestFocus()
                window.decorView.clearFocus()
                return true
            }
            if (keyCode in intArrayOf(
                    KeyEvent.KEYCODE_DPAD_LEFT,
                    KeyEvent.KEYCODE_DPAD_RIGHT,
                    KeyEvent.KEYCODE_DPAD_CENTER,
                    KeyEvent.KEYCODE_ENTER
                )
            ) {
                return super.onKeyDown(keyCode, event)
            }
        }
        return when (keyCode) {
            KeyEvent.KEYCODE_DPAD_UP -> {
                btnPlayPause.requestFocus()
                showHudTemporarily(holdMs = 8000L)
                true
            }
            KeyEvent.KEYCODE_DPAD_RIGHT -> {
                if (book.mediaType == BookMediaType.VIDEO) {
                    exoPlayer?.let { it.seekTo((it.currentPosition + 10_000L).coerceAtMost(it.duration.coerceAtLeast(0L))) }
                } else {
                    turnPage(+1, manual = true)
                }
                true
            }
            KeyEvent.KEYCODE_DPAD_LEFT -> {
                if (book.mediaType == BookMediaType.VIDEO) {
                    exoPlayer?.let { it.seekTo((it.currentPosition - 10_000L).coerceAtLeast(0L)) }
                } else {
                    turnPage(-1, manual = true)
                }
                true
            }
            KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE -> {
                togglePause()
                true
            }
            else -> super.onKeyDown(keyCode, event)
        }
    }
}
