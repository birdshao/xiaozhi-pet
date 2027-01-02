package com.family.tuantuantv.ui

import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.TextUtils
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.common.TrackSelectionParameters
import androidx.media3.exoplayer.ExoPlayer
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.library.BookAudioMode
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.pet.TuantuanAvatarView
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoiceUiState
import kotlin.concurrent.thread
import kotlin.random.Random

/**
 * V19.0「🎧 护眼磨耳朵熏听台」（零伤眼纯音频模式 · 不受屏幕观看时长限制）：
 * - 专为 3 岁宝宝吃饭、玩积木、画画、午睡/晚安前设计，自动调低屏幕亮度并禁用视频解码轨；
 * - 直接复用家庭 NAS 里的 Super Simple Songs、超级宝贝 JOJO、凯叔声律启蒙、三字经、海尼曼、Wow English、火火兔等真实音频/视频音轨；
 * - 全程支持远场语音切台、切歌、暂停/继续与定时哄睡。
 */
class AudioListenActivity : AppCompatActivity(), VoiceAssistantEngine.Listener {

    private data class ListenChannel(
        val id: String,
        val badge: String,
        val title: String,
        val desc: String,
        val accentColor: Int
    )

    private val channels = listOf(
        ListenChannel("songs", "① 英文儿歌", "英文律动儿歌", "SS / JOJO", Color.parseColor("#E89B4C")),
        ListenChannel("classics", "② 声律国学", "国学声律启蒙", "凯叔 / 三字经", Color.parseColor("#6BAF8D")),
        ListenChannel("english_books", "③ 绘本磨耳朵", "分级英语熏听", "海尼曼 / 牛津", Color.parseColor("#6AA2D4")),
        ListenChannel("stories", "④ 睡前故事", "温暖故事童话", "火火兔 / 音频故事", Color.parseColor("#9E82C9")),
        ListenChannel("favorites", "⑤ ❤️ 最爱", "圆圆最爱收藏", "宝宝专属心选", Color.parseColor("#E06C88"))
    )

    private lateinit var app: TuantuanApp
    private lateinit var avatarView: TuantuanAvatarView
    private lateinit var voiceHudBar: GlobalVoiceHudBar
    private lateinit var tvChannelBadge: TextView
    private lateinit var tvTrackTitle: TextView
    private lateinit var tvTrackSub: TextView
    private lateinit var tvTimeInfo: TextView
    private lateinit var pbProgress: ProgressBar
    private lateinit var btnPlayPause: TextView
    private lateinit var btnFavorite: TextView
    private lateinit var btnSleepTimer: TextView
    private lateinit var btnDimScreen: TextView
    private lateinit var dimOverlay: LinearLayout
    private lateinit var tvDimTrack: TextView
    private val channelCards = mutableListOf<LinearLayout>()
    private val channelCounts = mutableListOf<TextView>()

    private var exoPlayer: ExoPlayer? = null
    private var currentChannelId: String = "songs"
    private var playlist: List<BookItem> = emptyList()
    private var currentTrackIndex: Int = 0
    private var isPausedByUser: Boolean = false
    private var isDuckingForVoice: Boolean = false
    private var isScreenDimmed: Boolean = false
    private var consecutiveFailCount: Int = 0
    private var loadGeneration: Int = 0
    private val listenPrefs by lazy { getSharedPreferences("tuantuan_listen_pos_v19", MODE_PRIVATE) }

    // 定时哄睡关闭（分钟，0 = 不限）
    private val sleepTimerPresets = listOf(30, 45, 15, 0)
    private var sleepTimerIdx: Int = 0
    private var sleepEndAtMs: Long = 0L

    private val handler = Handler(Looper.getMainLooper())
    private val progressTicker = object : Runnable {
        override fun run() {
            updateProgressAndSleepTimer()
            handler.postDelayed(this, 600L)
        }
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O_MR1) {
            setTurnScreenOn(true)
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        // 护眼低亮度温柔模式，避免客厅长时间磨耳朵刺眼
        window.attributes = window.attributes.apply { screenBrightness = 0.28f }
        app = TuantuanApp.instance

        val initChannel = intent.getStringExtra("channel")?.takeIf { id -> channels.any { it.id == id } }
        currentChannelId = initChannel ?: "songs"
        resetSleepTimer()

        buildUi()
        refreshChannelCounts()
        selectChannel(currentChannelId, announce = false)
    }

    private fun buildUi() {
        val root = FrameLayout(this).apply {
            background = GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                intArrayOf(Color.parseColor("#241F35"), Color.parseColor("#181626"))
            )
        }

        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(36f), dp(40f), dp(36f), dp(18f))
        }

        // 1. 顶部护眼栏（预留 24dp 给 GlobalVoiceHudBar，零遮挡）
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val btnBack = makeDarkPill("◀ 回树屋", Color.parseColor("#3B3352"), Color.parseColor("#F5EAD6")) {
            finish()
        }
        topBar.addView(btnBack, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(14f) })

        val tvHeader = TextView(this).apply {
            text = "🎧 护眼磨耳朵熏听台 · 纯音频零伤眼"
            textSize = 20f
            setTextColor(Color.parseColor("#F9EFD7"))
            paint.isFakeBoldText = true
            isSingleLine = true
            ellipsize = TextUtils.TruncateAt.END
        }
        topBar.addView(tvHeader, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))

        btnDimScreen = makeDarkPill("🌙 熄屏纯听", Color.parseColor("#2B2742"), Color.parseColor("#E6D9FF")) {
            setScreenDimmed(true)
        }
        topBar.addView(btnDimScreen, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(10f) })

        btnSleepTimer = makeDarkPill("⏱ 定时 30 分", Color.parseColor("#35485E"), Color.parseColor("#D8EEFF")) {
            sleepTimerIdx = (sleepTimerIdx + 1) % sleepTimerPresets.size
            resetSleepTimer()
            updateSleepTimerLabel()
            app.voicePlayer.playConfirm()
        }
        topBar.addView(btnSleepTimer)
        page.addView(topBar, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(14f) })

        // 2. 中部温柔播放主舞台（左：听歌团团，右：曲目信息与操控按钮）
        val stageCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = DesignTokens.makePill(
                this@AudioListenActivity,
                Color.parseColor("#CC2C2640"),
                Color.parseColor("#55FFE0A3"),
                1.5f,
                28f
            )
            setPadding(dp(24f), dp(16f), dp(26f), dp(16f))
        }

        avatarView = TuantuanAvatarView(this).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            poseAction = TuantuanAvatarView.PoseAction.LISTEN_EARS
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.55f
            petScaleRatio = 0.90f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        stageCard.addView(avatarView, LinearLayout.LayoutParams(dp(190f), dp(190f)).apply {
            marginEnd = dp(20f)
        })

        val infoCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }

        tvChannelBadge = TextView(this).apply {
            text = "① 英文儿歌 · 护眼纯听"
            textSize = 14.5f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@AudioListenActivity, Color.parseColor("#E89B4C"))
            setPadding(dp(14f), dp(4f), dp(14f), dp(4f))
        }
        infoCol.addView(tvChannelBadge, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(8f) })

        tvTrackTitle = TextView(this).apply {
            text = "正在准备曲目…"
            textSize = 24f
            setTextColor(Color.parseColor("#FFF8E7"))
            paint.isFakeBoldText = true
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
        }
        infoCol.addView(tvTrackTitle, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(6f) })

        tvTrackSub = TextView(this).apply {
            text = "已自动关闭视频画面，只播原声陪伴宝宝磨耳朵"
            textSize = 15f
            setTextColor(Color.parseColor("#C9BFA8"))
            isSingleLine = true
            ellipsize = TextUtils.TruncateAt.END
        }
        infoCol.addView(tvTrackSub, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(10f) })

        pbProgress = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 1000
            progress = 0
        }
        infoCol.addView(pbProgress, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(8f)
        ).apply { bottomMargin = dp(6f) })

        tvTimeInfo = TextView(this).apply {
            text = "00:00 / 00:00"
            textSize = 13.5f
            setTextColor(Color.parseColor("#B5AC9C"))
        }
        infoCol.addView(tvTimeInfo, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(12f) })

        val ctrlRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.START or Gravity.CENTER_VERTICAL
        }
        val btnPrev = makeDarkPill("⏮ 上一首", Color.parseColor("#3E3656"), Color.parseColor("#FFF8E7")) {
            playAdjacent(-1)
        }
        btnPlayPause = makeDarkPill("⏸ 暂停", DesignTokens.BRAND_GREEN, Color.WHITE) {
            togglePause()
        }
        val btnNext = makeDarkPill("⏭ 下一首", Color.parseColor("#3E3656"), Color.parseColor("#FFF8E7")) {
            playAdjacent(+1)
        }
        val btnShuffle = makeDarkPill("🔀 随机换一首", Color.parseColor("#54436E"), Color.parseColor("#FFEBB8")) {
            playRandomTrack()
        }
        btnFavorite = makeDarkPill("🤍 收藏", Color.parseColor("#5C354A"), Color.parseColor("#FFD6E2")) {
            toggleCurrentFavorite(announce = false)
        }
        listOf(btnPrev, btnPlayPause, btnNext, btnShuffle, btnFavorite).forEachIndexed { idx, btn ->
            ctrlRow.addView(btn, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { if (idx < 4) marginEnd = dp(10f) })
        }
        infoCol.addView(ctrlRow)

        stageCard.addView(infoCol, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        page.addView(stageCard, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ).apply { bottomMargin = dp(14f) })

        // 3. 底部 5 大护眼频道卡（含 ⑤ ❤️ 圆圆最爱收藏，全语音可喊「第一个 / 听儿歌 / 听声律启蒙 / 听故事 / 最爱频道」）
        val chRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        channelCards.clear()
        channelCounts.clear()
        channels.forEachIndexed { idx, ch ->
            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(12f), dp(11f), dp(12f), dp(11f))
                background = makeChannelCardBg(ch, active = false)
                isFocusable = true
                isClickable = true
                setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
                setOnClickListener {
                    app.voicePlayer.playConfirm()
                    selectChannel(ch.id, announce = true)
                }
            }
            card.addView(TextView(this).apply {
                text = ch.badge
                textSize = 13.5f
                setTextColor(ch.accentColor)
                paint.isFakeBoldText = true
            })
            card.addView(TextView(this).apply {
                text = ch.title
                textSize = 17f
                setTextColor(Color.parseColor("#FFF8E7"))
                paint.isFakeBoldText = true
                isSingleLine = true
                setPadding(0, dp(2f), 0, dp(2f))
            })
            val tvCount = TextView(this).apply {
                text = ch.desc
                textSize = 12.5f
                setTextColor(Color.parseColor("#C5BAA8"))
                isSingleLine = true
                ellipsize = TextUtils.TruncateAt.END
            }
            card.addView(tvCount)
            channelCards.add(card)
            channelCounts.add(tvCount)
            chRow.addView(card, LinearLayout.LayoutParams(0, dp(94f), 1f).apply {
                if (idx < channels.lastIndex) marginEnd = dp(9f)
            })
        }
        page.addView(chRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(8f) })

        page.addView(TextView(this).apply {
            text = "💬 全语音直控：说「下一首 / 随机换一首 / 收藏这首 / 暂停 / 熄屏纯听 / 听儿歌 / 听声律启蒙 / 睡前故事 / 最爱频道 / 回首页」"
            textSize = 13.5f
            setTextColor(Color.parseColor("#A79F95"))
            gravity = Gravity.CENTER
        })

        root.addView(page, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        // 真像素级「🌙 熄屏纯听」护眼幕布（降低约 85% 面板发光，午睡/睡前真正零刺眼）
        dimOverlay = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#EC07060D"))
            visibility = View.GONE
            isClickable = true
            isFocusable = true
            setOnClickListener { setScreenDimmed(false) }
            addView(TextView(this@AudioListenActivity).apply {
                text = "🌙"
                textSize = 42f
                gravity = Gravity.CENTER
            })
            tvDimTrack = TextView(this@AudioListenActivity).apply {
                text = "熄屏护眼磨耳朵中…"
                textSize = 18f
                setTextColor(Color.parseColor("#66F5EAD6"))
                gravity = Gravity.CENTER
                setPadding(dp(40f), dp(10f), dp(40f), dp(6f))
            }
            addView(tvDimTrack)
            addView(TextView(this@AudioListenActivity).apply {
                text = "按任意键、轻点或说「亮一点 / 下一首 / 回首页」唤醒"
                textSize = 13f
                setTextColor(Color.parseColor("#44C9BFA8"))
                gravity = Gravity.CENTER
            })
        }
        root.addView(dimOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        voiceHudBar = GlobalVoiceHudBar.attachTo(root)
        setContentView(root)
        updateSleepTimerLabel()
        btnPlayPause.requestFocus()
    }

    private fun setScreenDimmed(dim: Boolean) {
        isScreenDimmed = dim
        dimOverlay.visibility = if (dim) View.VISIBLE else View.GONE
        window.attributes = window.attributes.apply {
            screenBrightness = if (dim) 0.05f else 0.28f
        }
        if (dim) {
            tvDimTrack.text = "🎧 正在熄屏护眼播放：${tvTrackTitle.text}"
            dimOverlay.requestFocus()
        } else {
            btnPlayPause.requestFocus()
        }
    }

    private fun makeDarkPill(text: String, bg: Int, fg: Int, onClick: () -> Unit): TextView {
        return TextView(this).apply {
            this.text = text
            textSize = 15.5f
            setTextColor(fg)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@AudioListenActivity, bg, Color.parseColor("#44FFFFFF"), 1.2f, 22f)
            setPadding(dp(18f), dp(9f), dp(18f), dp(9f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { onClick() }
        }
    }

    private fun makeChannelCardBg(ch: ListenChannel, active: Boolean) = DesignTokens.makePill(
        this,
        if (active) Color.parseColor("#E63B3258") else Color.parseColor("#B029233B"),
        if (active) ch.accentColor else Color.parseColor("#44FFFFFF"),
        if (active) 2.6f else 1.2f,
        22f
    )

    private fun loadFavoriteIds(): MutableSet<String> =
        listenPrefs.getStringSet("fav_book_ids", emptySet())?.toMutableSet() ?: mutableSetOf()

    private fun getFavoriteTracks(): List<BookItem> {
        val favIds = loadFavoriteIds()
        if (favIds.isEmpty()) return emptyList()
        val allVisible = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        return allVisible.filter { it.id in favIds }
    }

    private fun updateFavoriteButton(track: BookItem?) {
        if (!::btnFavorite.isInitialized) return
        val isFav = track != null && loadFavoriteIds().contains(track.id)
        btnFavorite.text = if (isFav) "❤️ 已收藏" else "🤍 收藏"
        btnFavorite.background = DesignTokens.makePill(
            this,
            if (isFav) Color.parseColor("#A83B5E") else Color.parseColor("#5C354A"),
            if (isFav) Color.parseColor("#FFFFB8CF") else Color.parseColor("#44FFFFFF"),
            1.2f,
            22f
        )
    }

    private fun toggleCurrentFavorite(announce: Boolean) {
        val track = playlist.getOrNull(currentTrackIndex) ?: return
        val favs = loadFavoriteIds()
        val added = if (favs.contains(track.id)) {
            favs.remove(track.id)
            false
        } else {
            favs.add(track.id)
            true
        }
        listenPrefs.edit().putStringSet("fav_book_ids", favs).apply()
        if (!added && currentChannelId == "favorites") {
            playlist = getFavoriteTracks()
            if (playlist.isEmpty()) {
                selectChannel("favorites", announce = false)
                return
            }
            currentTrackIndex = currentTrackIndex.coerceIn(0, playlist.lastIndex)
            playTrackAt(currentTrackIndex)
        } else {
            updateFavoriteButton(track)
        }
        refreshChannelCounts()
        app.voicePlayer.playConfirm()
        if (announce) {
            app.voicePlayer.speakDynamicText(
                text = if (added) "好嘞，已经把这首放进圆圆最爱啦！" else "已经从最爱里移出啦。",
                allowTts = app.config.aiTtsEnabled,
                speakerId = app.config.aiTtsSpeakerId,
                speed = app.config.aiTtsSpeed
            )
        }
    }

    private fun refreshChannelCounts() {
        channels.forEachIndexed { idx, ch ->
            val cnt = if (ch.id == "favorites") {
                getFavoriteTracks().size
            } else {
                app.libraryManager.getListeningTracks(ch.id, app.config).size
            }
            channelCounts.getOrNull(idx)?.text = "${cnt}首 · ${ch.desc}"
        }
    }

    private fun selectChannel(channelId: String, announce: Boolean) {
        currentChannelId = channelId
        val ch = channels.firstOrNull { it.id == channelId } ?: channels.first()
        channels.forEachIndexed { idx, item ->
            channelCards.getOrNull(idx)?.background = makeChannelCardBg(item, active = item.id == ch.id)
        }
        tvChannelBadge.text = "${ch.badge} · ${ch.title}"
        tvChannelBadge.background = DesignTokens.makePill(this, ch.accentColor)
        avatarView.poseAction = if (ch.id == "stories" || ch.id == "classics") {
            TuantuanAvatarView.PoseAction.SLEEP_BLANKET
        } else {
            TuantuanAvatarView.PoseAction.LISTEN_EARS
        }

        playlist = if (ch.id == "favorites") {
            getFavoriteTracks()
        } else {
            app.libraryManager.getListeningTracks(ch.id, app.config)
        }
        if (playlist.isEmpty()) {
            tvTrackTitle.text = if (ch.id == "favorites") "还没有收藏的最爱曲目哟" else "当前频道暂无音频曲目"
            tvTrackSub.text = if (ch.id == "favorites") {
                "听歌时点「🤍 收藏」或说「收藏这首」，就会加入圆圆专属最爱频道！"
            } else {
                "请先在手机管理台扫描 NAS 绘本与儿歌目录"
            }
            updateFavoriteButton(null)
            stopPlayer()
            return
        }
        // 记忆续播：每次打开或切台自动接续上次下一首，绝不天天从第 1 首循环
        val savedIdx = listenPrefs.getInt("idx_${ch.id}", -1)
        currentTrackIndex = if (savedIdx in playlist.indices) (savedIdx + 1) % playlist.size else 0
        consecutiveFailCount = 0
        if (announce) {
            val startOnce = java.util.concurrent.atomic.AtomicBoolean(false)
            val beginPlay: () -> Unit = {
                if (startOnce.compareAndSet(false, true)) {
                    runOnUiThread {
                        if (!isFinishing && !isDestroyed && currentChannelId == ch.id) {
                            playTrackAt(currentTrackIndex)
                        }
                    }
                }
            }
            // V34.0 等报台语播完再起歌，避免两股声音撞车（附 3.5s 保底防无回调）
            handler.postDelayed({ beginPlay() }, 3500L)
            app.voicePlayer.speakDynamicText(
                text = "切换到${ch.title}啦，闭上眼睛轻松磨耳朵吧！",
                allowTts = app.config.aiTtsEnabled,
                speakerId = app.config.aiTtsSpeakerId,
                speed = app.config.aiTtsSpeed,
                onDone = { beginPlay() }
            )
        } else {
            playTrackAt(currentTrackIndex)
        }
    }

    private fun playAdjacent(delta: Int) {
        if (playlist.isEmpty()) return
        currentTrackIndex = ((currentTrackIndex + delta) % playlist.size + playlist.size) % playlist.size
        playTrackAt(currentTrackIndex)
    }

    private fun playRandomTrack() {
        if (playlist.size <= 1) {
            playTrackAt(0)
            return
        }
        var next = Random.nextInt(playlist.size)
        if (next == currentTrackIndex) next = (next + 1) % playlist.size
        currentTrackIndex = next
        playTrackAt(currentTrackIndex)
    }

    private fun playTrackAt(index: Int) {
        val track = playlist.getOrNull(index) ?: return
        val gen = ++loadGeneration
        listenPrefs.edit().putInt("idx_$currentChannelId", index).apply()
        isPausedByUser = false
        btnPlayPause.text = "⏸ 暂停"
        tvTrackTitle.text = track.displayTitle
        updateFavoriteButton(track)
        if (::tvDimTrack.isInitialized) tvDimTrack.text = "🎧 正在熄屏护眼播放：${track.displayTitle}"
        tvTrackSub.text = "正在加载护眼音轨…（第 ${index + 1}/${playlist.size} 首 · ${track.category}）"
        pbProgress.progress = 0
        tvTimeInfo.text = "正在缓冲…"
        stopPlayer()

        thread(name = "AudioListenLoader") {
            val uris = resolveTrackAudioUris(track)
            runOnUiThread {
                if (gen != loadGeneration || isFinishing || isDestroyed) return@runOnUiThread
                if (uris.isEmpty()) {
                    consecutiveFailCount++
                    if (consecutiveFailCount >= 3 || playlist.size <= 1) {
                        tvTrackSub.text = "暂时连不上 NAS 音频，请检查家庭网络或切换其它频道"
                    } else {
                        tvTrackSub.text = "这首暂时无法加载，自动跳到下一首…"
                        handler.postDelayed({
                            if (gen == loadGeneration && !isFinishing && playlist.size > 1) {
                                playAdjacent(+1)
                            }
                        }, 1200L)
                    }
                    return@runOnUiThread
                }
                consecutiveFailCount = 0
                startExoAudioOnly(track, uris, index)
            }
        }
    }

    private fun resolveTrackAudioUris(track: BookItem): List<Uri> {
        // V22.0 SMB 边下边播纯音轨流式秒开：无需等整个 MP4/MP3 下载，毫秒级直出声音！
        if (track.sourceType == com.family.tuantuantv.library.BookSourceType.SMB) {
            if (track.audioMode == BookAudioMode.SINGLE_TRACK && !track.singleAudioPath.isNullOrBlank()) {
                return listOf(Uri.parse(app.libraryManager.buildLoopbackStreamUrl(track.id, "audio")))
            }
            if (track.mediaType == BookMediaType.VIDEO && track.remotePath.isNotBlank()) {
                return listOf(Uri.parse(app.libraryManager.buildLoopbackStreamUrl(track.id, "video")))
            }
        }
        // 1. 优先单轨音频（本地/缓存）
        if (track.audioMode == BookAudioMode.SINGLE_TRACK && !track.singleAudioPath.isNullOrBlank()) {
            val f = app.libraryManager.ensureLocalFile(app.config, track.sourceType, track.singleAudioPath)
            if (f != null) return listOf(Uri.fromFile(f))
        }
        // 2. 视频文件纯音轨播放（如 Super Simple Songs / JOJO / Wow English / 凯叔声律启蒙 MP4）
        if (track.mediaType == BookMediaType.VIDEO && track.remotePath.isNotBlank()) {
            val f = app.libraryManager.ensureLocalFile(app.config, track.sourceType, track.remotePath)
            if (f != null) return listOf(Uri.fromFile(f))
        }
        // 3. 逐页有声绘本（如凯叔声律启蒙图文版 / 团团原创示范）
        if (track.audioMode == BookAudioMode.PER_PAGE && track.pages.isNotEmpty()) {
            val result = mutableListOf<Uri>()
            for (p in track.pages.take(24)) {
                val ap = p.audioPath ?: continue
                if (ap.startsWith("raw://")) {
                    val name = ap.removePrefix("raw://")
                    val resId = resources.getIdentifier(name, "raw", packageName)
                    if (resId != 0) {
                        result.add(Uri.parse("android.resource://$packageName/$resId"))
                    }
                } else {
                    val f = app.libraryManager.ensureLocalFile(app.config, track.sourceType, ap)
                    if (f != null) result.add(Uri.fromFile(f))
                }
            }
            return result
        }
        return emptyList()
    }

    private fun startExoAudioOnly(track: BookItem, uris: List<Uri>, index: Int) {
        val player = ExoPlayer.Builder(this).build()
        // 关键：彻底关闭视频轨解码，只保留纯音轨，超低功耗零发热零亮屏刺眼！
        player.trackSelectionParameters = TrackSelectionParameters.Builder(this)
            .setTrackTypeDisabled(C.TRACK_TYPE_VIDEO, true)
            .build()
        uris.forEach { uri -> player.addMediaItem(MediaItem.fromUri(uri)) }
        player.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_ENDED && !isFinishing) {
                    consecutiveFailCount = 0
                    playAdjacent(+1)
                }
            }

            // V34.0 SMB 音频流播放出错熔断：连续失败 3 次优雅提示并停止空转，绝不永久静音卡死！
            override fun onPlayerError(error: androidx.media3.common.PlaybackException) {
                consecutiveFailCount++
                if (consecutiveFailCount >= 3 || playlist.size <= 1) {
                    stopPlayer()
                    tvTrackSub.text = "暂时连不上这首音频，请检查家庭网络或换个频道"
                } else {
                    tvTrackSub.text = "这首暂时无法播放，自动切到下一首…"
                    handler.postDelayed({
                        if (!isFinishing && !isDestroyed && playlist.size > 1) {
                            playAdjacent(+1)
                        }
                    }, 1200L)
                }
            }
        })
        exoPlayer = player
        player.volume = 1.0f
        player.prepare()
        if (!isPausedByUser && !isDuckingForVoice) {
            player.play()
            app.voiceAssistant.setMediaPlayingLoud(true)
        }
        val chTitle = channels.firstOrNull { it.id == currentChannelId }?.title ?: "护眼熏听"
        val tags = listOf(friendlyAudioTag(track.category), friendlyAudioTag(track.subCategory))
            .filter { it.isNotBlank() }
            .distinct()
        val tagLabel = if (tags.isNotEmpty()) tags.joinToString(" · ") else chTitle
        tvTrackSub.text = "第 ${index + 1}/${playlist.size} 首 · $tagLabel · 纯音轨护眼中"
        handler.removeCallbacks(progressTicker)
        handler.postDelayed(progressTicker, 400L)
    }

    private fun friendlyAudioTag(raw: String): String {
        var s = raw.trim()
        if (s.isBlank()) return ""
        s = s.replace(Regex("(咸鱼点读包|点读包|动画资源|音频资源|音频合集|mp3|MP3|flac|FLAC)"), "")
            .replace(Regex("^\\d{1,2}[._、\\s-]+"), "")
            .replace(Regex("[._]+"), " ")
            .trim()
        return s
    }

    private fun stopPlayer() {
        handler.removeCallbacks(progressTicker)
        app.voiceAssistant.setMediaPlayingLoud(false)
        try {
            exoPlayer?.stop()
            exoPlayer?.release()
        } catch (_: Exception) {
        }
        exoPlayer = null
    }

    private fun togglePause() {
        isPausedByUser = !isPausedByUser
        applyPauseState()
        btnPlayPause.text = if (isPausedByUser) "▶ 继续" else "⏸ 暂停"
    }

    private fun applyPauseState() {
        val shouldPause = isPausedByUser || isDuckingForVoice
        exoPlayer?.let { p ->
            if (shouldPause) p.pause() else p.play()
        }
        app.voiceAssistant.setMediaPlayingLoud(!shouldPause && exoPlayer != null)
    }

    private fun resetSleepTimer() {
        val mins = sleepTimerPresets[sleepTimerIdx]
        sleepEndAtMs = if (mins > 0) System.currentTimeMillis() + mins * 60_000L else 0L
        exoPlayer?.volume = 1.0f
    }

    private fun updateSleepTimerLabel() {
        val mins = sleepTimerPresets[sleepTimerIdx]
        if (mins <= 0) {
            btnSleepTimer.text = "⏱ 定时：不限"
            return
        }
        val leftMin = (((sleepEndAtMs - System.currentTimeMillis()).coerceAtLeast(0L)) + 59_999L) / 60_000L
        btnSleepTimer.text = "⏱ 定时 ${leftMin} 分"
    }

    private fun updateProgressAndSleepTimer() {
        val p = exoPlayer
        if (p != null) {
            val dur = p.duration.coerceAtLeast(1L)
            val pos = p.currentPosition.coerceIn(0L, dur)
            pbProgress.progress = ((pos * 1000L) / dur).toInt()
            tvTimeInfo.text = when {
                p.duration > 0 -> "${fmtMs(pos)} / ${fmtMs(p.duration)}"
                pos > 0 -> "${fmtMs(pos)} · 播放中"
                else -> "正在缓冲…"
            }
        }
        if (sleepEndAtMs > 0L) {
            val left = sleepEndAtMs - System.currentTimeMillis()
            if (left <= 0L) {
                // V22.0 哄睡静音退场：定时结束直接静默停播并退回，绝不突然播报语音吵醒已入睡的宝宝！
                stopPlayer()
                if (!isFinishing) finish()
                return
            }
            if (left <= 15_000L) {
                // V22.0 最后 15 秒线性音量渐弱哄睡
                p?.volume = (left / 15_000f).coerceIn(0.02f, 1.0f)
                btnSleepTimer.text = "🌙 渐弱哄睡中…"
                return
            }
            updateSleepTimerLabel()
        }
    }

    private fun fmtMs(ms: Long): String {
        val totalSec = (ms / 1000L).coerceAtLeast(0L)
        val m = totalSec / 60L
        val s = totalSec % 60L
        return "%02d:%02d".format(m, s)
    }

    override fun onResume() {
        super.onResume()
        app.voiceAssistant.setListener(this)
        app.onRemotePageAction = { act ->
            when (act) {
                AppAction.NextPage -> { playAdjacent(+1); true }
                AppAction.PrevPage -> { playAdjacent(-1); true }
                AppAction.TogglePause -> { togglePause(); true }
                AppAction.NavigateBack -> { finish(); true }
                else -> false
            }
        }
        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.start()
        }
        handler.removeCallbacks(progressTicker)
        handler.postDelayed(progressTicker, 400L)
        applyPauseState()
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacks(progressTicker)
        isDuckingForVoice = false
        app.voicePlayer.stopVoiceForBargeIn()
        app.onRemotePageAction = null
        app.voiceAssistant.setListener(null)
        app.voiceAssistant.setMediaPlayingLoud(false)
        exoPlayer?.pause()
    }

    override fun onDestroy() {
        super.onDestroy()
        stopPlayer()
        handler.removeCallbacksAndMessages(null)
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (isScreenDimmed && keyCode != KeyEvent.KEYCODE_VOLUME_UP && keyCode != KeyEvent.KEYCODE_VOLUME_DOWN) {
            setScreenDimmed(false)
            return true
        }
        return when (keyCode) {
            KeyEvent.KEYCODE_MEDIA_NEXT -> {
                playAdjacent(+1); true
            }
            KeyEvent.KEYCODE_MEDIA_PREVIOUS -> {
                playAdjacent(-1); true
            }
            KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE -> {
                togglePause(); true
            }
            KeyEvent.KEYCODE_BACK -> {
                finish(); true
            }
            else -> super.onKeyDown(keyCode, event)
        }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            isDuckingForVoice = true
            applyPauseState()
            app.voicePlayer.playWake()
            voiceHudBar.flashHeard("团团听见啦，请说～")
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        runOnUiThread {
            isDuckingForVoice = false
            voiceHudBar.flashHeard(text)
            val norm = text.trim()
            // 页内专属护眼熄屏/随机/4频道语音直切，绝不误跳离熏听台
            when {
                norm.contains("熄屏") || norm.contains("关屏") || norm.contains("暗一点") || norm.contains("黑屏") -> {
                    setScreenDimmed(true)
                    applyPauseState()
                    return@runOnUiThread
                }
                norm.contains("亮一点") || norm.contains("开屏") || norm.contains("唤醒屏幕") -> {
                    setScreenDimmed(false)
                    applyPauseState()
                    return@runOnUiThread
                }
                norm.contains("随机") -> {
                    playRandomTrack()
                    return@runOnUiThread
                }
                norm.contains("听绘本") || norm.contains("绘本磨耳朵") -> {
                    selectChannel("english_books", announce = true)
                    return@runOnUiThread
                }
                norm.contains("收藏这首") || norm.contains("加入最爱") || norm.contains("喜欢这首") || norm == "收藏" -> {
                    toggleCurrentFavorite(announce = true)
                    applyPauseState()
                    return@runOnUiThread
                }
                norm.contains("最爱频道") || norm.contains("圆圆最爱") || norm.contains("收藏频道") || norm.contains("听最爱") -> {
                    selectChannel("favorites", announce = true)
                    return@runOnUiThread
                }
                norm.contains("睡前故事") || norm.contains("听故事") -> {
                    selectChannel("stories", announce = true)
                    return@runOnUiThread
                }
            }
            val action = VoiceIntentParser.parse(text, emptyList(), inReaderScene = false)
            if (action == null) {
                val triedL2 = VoiceFeedbackHelper.dispatchOrSuggest(
                    activity = this,
                    app = app,
                    hudBar = voiceHudBar,
                    rawText = text,
                    action = null,
                    finishSelfOnNavigate = true,
                    fromKeywordOnly = fromKeywordOnly
                )
                if (!triedL2) applyPauseState()
                return@runOnUiThread
            }
            when (action) {
                AppAction.NextPage, AppAction.SwitchBatch -> playAdjacent(+1)
                AppAction.PrevPage -> playAdjacent(-1)
                AppAction.TogglePause -> togglePause()
                AppAction.ReplayAudio -> playTrackAt(currentTrackIndex)
                is AppAction.SelectIndex -> {
                    val idx = if (action.index1Based < 0) channels.lastIndex else (action.index1Based - 1)
                    channels.getOrNull(idx)?.let { selectChannel(it.id, announce = true) } ?: applyPauseState()
                }
                is AppAction.OpenAudioListen -> {
                    val target = action.channel
                    if (target != null && target != currentChannelId) {
                        selectChannel(target, announce = true)
                    } else {
                        applyPauseState()
                    }
                }
                else -> {
                    if (!AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = true)) {
                        applyPauseState()
                    }
                }
            }
        }
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread {
            if (::voiceHudBar.isInitialized) voiceHudBar.renderState(state)
            // V33.0 误唤醒或静默超时回到 STANDBY 时自动解除 ducking，绝不永久静音卡住！
            if (state.mode != com.family.tuantuantv.voice.VoiceUiMode.LISTENING && isDuckingForVoice) {
                isDuckingForVoice = false
                applyPauseState()
            }
        }
    }
}
