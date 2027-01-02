package com.family.tuantuantv.ui

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Outline
import android.media.AudioManager
import android.os.Bundle
import android.os.SystemClock
import android.text.TextUtils
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.ViewOutlineProvider
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.library.BookSeriesSummary
import com.family.tuantuantv.vision.HandCursorPhase
import com.family.tuantuantv.vision.HandFrameResult
import com.family.tuantuantv.vision.HandGestureEngine
import com.family.tuantuantv.vision.PalmFistCursorController
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoicePriority
import com.family.tuantuantv.voice.VoiceUiMode
import com.family.tuantuantv.voice.VoiceUiState
import kotlin.concurrent.thread

/**
 * V3.0 温暖水彩分级绘本馆（全屏 2D「张掌移动猫爪 + 握拳精准打开」+ 语音直达 + 遥控器）：
 * - 第一层「书房总览」：顶部「继续阅读 · 爸爸推荐」+ 6 套统一全彩水彩系列大封面墙
 * - 第二层「系列分册」：分级子目录页签 + 2x4 真实异步封面网格
 * - 与首页完全统一的手势语法：张开手掌浮现 2D 自由猫爪光标，指到任意系列/绘本/翻页/返回键并握拳立刻打开，绝不自动误点！
 */
class BookShelfActivity : AppCompatActivity(),
    HandGestureEngine.Listener,
    VoiceAssistantEngine.Listener {

    private data class GestureTarget(val view: View, val label: String)

    private lateinit var app: TuantuanApp
    private lateinit var btnBack: TextView
    private lateinit var btnAiBooks: TextView
    private lateinit var btnFlashcard: TextView
    private lateinit var btnMath: TextView
    private lateinit var btnVoiceSearch: TextView
    private lateinit var btnRefresh: TextView
    private lateinit var btnPrev: TextView
    private lateinit var btnNext: TextView
    private lateinit var tvHeaderTitle: TextView
    private lateinit var subTabScroll: HorizontalScrollView
    private lateinit var subTabBar: LinearLayout
    private lateinit var contentContainer: LinearLayout
    private lateinit var tvPageIndicator: TextView
    private lateinit var bottomPagerRow: LinearLayout

    // V3.0 统一 2D 隔空猫爪光标与小镜子
    private lateinit var handOverlay: HomeHandOverlayView
    private lateinit var mirrorContainer: FrameLayout
    private lateinit var mirrorPreview: PreviewView
    private lateinit var tvMirrorStatus: TextView

    private var selectedSeries: BookSeriesSummary? = null
    private var selectedSubCategory: String = "全部"
    private var mediaFilterMode: Int = 0 // 0=全部, 1=只看有声, 2=只看动画
    private var pageIndex: Int = 0
    private var currentVisibleBooks: List<BookItem> = emptyList()
    private val activeCardViews = mutableListOf<View>()
    private val gestureTargets = mutableListOf<GestureTarget>()
    private var focusedCardIdx = 0
    private var lastHandHoveredView: View? = null
    @Volatile
    private var lastHoveredKey: String? = null
    private var edgeHoverDir: Int = 0
    private var edgeHoverStartMs: Long = 0L
    private var lastEdgeFlipMs: Long = 0L
    @Volatile private var isRefreshingLibrary = false
    @Volatile private var isOpeningAiBooks = false
    private lateinit var voiceHudBar: GlobalVoiceHudBar

    private lateinit var handEngine: HandGestureEngine
    private val palmFist2D = PalmFistCursorController(cardCount = 8, free2DMode = true)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O_MR1) {
            setTurnScreenOn(true)
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        app = TuantuanApp.instance
        handEngine = HandGestureEngine(this).apply { setListener(this@BookShelfActivity) }

        buildUi()
        val initSeriesName = intent.getStringExtra("initialSeries")
        if (!initSeriesName.isNullOrBlank()) {
            selectedSeries = app.libraryManager.getSeriesSummaries(
                app.config.hiddenCategories,
                app.config.hideParentGuides,
                app.config.hideFutureLibrary
            ).firstOrNull { it.name == initSeriesName }
        }
        renderScreen()
        app.voiceOrchestrator.speak(
            R.raw.v_shelf_welcome,
            VoicePriority.AMBIENT_HINT,
            cooldownKey = "shelf_welcome",
            cooldownMs = 45_000L
        )
    }

    private fun buildUi() {
        val root = FrameLayout(this)

        val bgView = ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            ArtAssets.loadBitmap(this@BookShelfActivity, "art/bg_bookshelf.jpg", 1920)?.let {
                setImageBitmap(it)
            } ?: setBackgroundColor(DesignTokens.BG_CREAM)
        }
        root.addView(bgView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        val shell = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(28f), dp(40f), dp(28f), dp(14f))
            clipChildren = false
            clipToPadding = false
        }

        // 顶栏：返回 + 书房标题 + 闪卡 + 数感 + 语音 + 刷新 + 迷你手势镜
        val topRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        btnBack = makePillBtn("◀ 回树屋", DesignTokens.CORAL_PEACH, Color.WHITE) { navigateBack() }
        topRow.addView(btnBack)

        tvHeaderTitle = TextView(this).apply {
            text = "${app.store.state.childName}的绘本馆"
            textSize = 21f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            isSingleLine = true
            ellipsize = android.text.TextUtils.TruncateAt.END
            setPadding(dp(12f), 0, dp(10f), 0)
        }
        topRow.addView(tvHeaderTitle, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))

        btnAiBooks = makePillBtn("✨ AI 绘本", Color.parseColor("#E88B4D"), Color.WHITE) {
            openAiBooksDialog()
        }
        topRow.addView(btnAiBooks, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(7f) })

        btnFlashcard = makePillBtn("双语闪卡", DesignTokens.SKY_BLUE, Color.WHITE) {
            startActivity(Intent(this, FlashcardActivity::class.java))
        }
        topRow.addView(btnFlashcard, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(7f) })

        btnMath = makePillBtn("🔢 数感", Color.parseColor("#9A72C9"), Color.WHITE) {
            startActivity(Intent(this, LogicMathActivity::class.java))
        }
        topRow.addView(btnMath, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(7f) })

        btnVoiceSearch = makePillBtn("🎙 找书", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            app.voicePlayer.playWake()
            app.voiceAssistant.triggerListenWindow("语音找书")
        }
        topRow.addView(btnVoiceSearch, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(7f) })

        btnRefresh = makePillBtn("刷新", DesignTokens.BRAND_GREEN, Color.WHITE) {
            if (isRefreshingLibrary) return@makePillBtn
            isRefreshingLibrary = true
            Toast.makeText(this, "正在后台整理 NAS 全系列绘本...", Toast.LENGTH_SHORT).show()
            thread {
                val r = try { app.libraryManager.refreshAll(app.config) } finally { isRefreshingLibrary = false }
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    Toast.makeText(this, r.message, Toast.LENGTH_LONG).show()
                    selectedSeries = null
                    pageIndex = 0
                    renderScreen()
                }
            }
        }
        topRow.addView(btnRefresh)

        // 右上角精致手势小镜子（仅开启手势时显示）
        mirrorContainer = FrameLayout(this).apply {
            background = DesignTokens.makeParchmentCard(this@BookShelfActivity, true, DesignTokens.WOOD_BORDER, 14f)
            setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
            elevation = 6f
        }
        mirrorPreview = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
            scaleX = if (app.config.mirrorCamera) -1f else 1f
        }
        mirrorContainer.addView(mirrorPreview, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        tvMirrorStatus = TextView(this).apply {
            text = "挥手唤猫爪"
            textSize = 10f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(this@BookShelfActivity, Color.parseColor("#B0423125"))
            setPadding(dp(6f), dp(1f), dp(6f), dp(1f))
        }
        mirrorContainer.addView(tvMirrorStatus, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        ).apply { bottomMargin = dp(2f) })

        topRow.addView(mirrorContainer, LinearLayout.LayoutParams(dp(92f), dp(58f)).apply {
            marginStart = dp(12f)
        })
        shell.addView(topRow)

        // 二级目录分级标签栏
        subTabScroll = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            visibility = View.GONE
            setPadding(0, dp(8f), 0, dp(4f))
        }
        subTabBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        subTabScroll.addView(subTabBar)
        shell.addView(subTabScroll, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ))

        // 主内容区
        contentContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            clipChildren = false
            clipToPadding = false
            setPadding(0, dp(8f), 0, dp(6f))
        }
        shell.addView(contentContainer, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ))

        // 底部翻页栏
        bottomPagerRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setPadding(0, dp(4f), 0, 0)
        }
        btnPrev = makePillBtn("◀ 上一页", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA, DesignTokens.WOOD_BORDER) {
            shiftPage(-1)
        }
        tvPageIndicator = TextView(this).apply {
            textSize = 16.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(this@BookShelfActivity, DesignTokens.GLASS_LIGHT, DesignTokens.WOOD_BORDER, 1f)
            setPadding(dp(20f), dp(6f), dp(20f), dp(6f))
        }
        btnNext = makePillBtn("下一页 ▶", DesignTokens.GLASS_LIGHT, DesignTokens.INK_COCOA, DesignTokens.WOOD_BORDER) {
            shiftPage(+1)
        }
        bottomPagerRow.addView(btnPrev)
        bottomPagerRow.addView(tvPageIndicator, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { setMargins(dp(14f), 0, dp(14f), 0) })
        bottomPagerRow.addView(btnNext)
        shell.addView(bottomPagerRow)

        root.addView(shell, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))

        // 最顶层：统一 2D 挥手猫爪 + 握拳抓握光标（抬高 Z 轴确保始终浮于书架卡片之上）
        handOverlay = HomeHandOverlayView(this).apply {
            isFocusable = false
            isClickable = false
            elevation = dp(24f).toFloat()
            translationZ = dp(24f).toFloat()
        }
        root.addView(handOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        voiceHudBar = GlobalVoiceHudBar.attachTo(root)

        setContentView(root)
    }

    private fun resetGestureTargets() {
        gestureTargets.clear()
        lastHandHoveredView = null
        gestureTargets.add(GestureTarget(btnBack, btnBack.text.toString().replace("◀ ", "")))
        gestureTargets.add(GestureTarget(btnAiBooks, "AI绘本"))
        gestureTargets.add(GestureTarget(btnFlashcard, "双语闪卡"))
        gestureTargets.add(GestureTarget(btnMath, "数感逻辑"))
        gestureTargets.add(GestureTarget(btnVoiceSearch, "语音找书"))
        gestureTargets.add(GestureTarget(btnRefresh, "刷新书库"))
    }

    private fun finalizePagerGestureTargets(hasPager: Boolean) {
        if (hasPager) {
            gestureTargets.add(GestureTarget(btnPrev, "上一页"))
            gestureTargets.add(GestureTarget(btnNext, "下一页"))
        }
    }

    private fun renderScreen() {
        val series = selectedSeries
        if (series == null) renderSeriesOverview() else renderSeriesDetail(series)
    }

    private fun renderSeriesOverview() {
        btnBack.text = "◀ 回树屋"
        tvHeaderTitle.text = "${app.store.state.childName}的绘本馆"
        subTabScroll.visibility = View.GONE
        contentContainer.removeAllViews()
        activeCardViews.clear()
        resetGestureTargets()
        focusedCardIdx = 0

        val allVisible = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val seriesList = app.libraryManager.getSeriesSummaries(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val futureCount = if (app.config.hideFutureLibrary) {
            app.libraryManager.getFutureLibraryCount(app.config.hiddenCategories, app.config.hideParentGuides)
        } else 0
        tvHeaderTitle.text = if (futureCount > 0) {
            "${app.store.state.childName}绘本馆 · 精选 ${allVisible.size} 本"
        } else {
            "${app.store.state.childName}绘本馆 · 共 ${allVisible.size} 本"
        }
        currentVisibleBooks = allVisible

        val pinnedSet = app.config.pinnedBookIds.toSet()
        val featuredIds = (app.config.pinnedBookIds + app.store.state.recentBookIds).distinct()
        val featuredBooks = featuredIds
            .mapNotNull { id -> allVisible.firstOrNull { it.id == id } }
            .filter { b -> b.id in pinnedSet || !b.isParentGuide }
            .take(4)
        if (featuredBooks.isNotEmpty() && pageIndex == 0) {
            contentContainer.addView(makeSectionLabel("继续阅读 · 爸爸推荐"))
            val featRow = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                clipChildren = false
                setPadding(0, dp(4f), 0, dp(10f))
            }
            for (b in featuredBooks) {
                val card = createCompactFeaturedCard(b)
                activeCardViews.add(card)
                gestureTargets.add(GestureTarget(card, b.displayTitle.take(10)))
                featRow.addView(card, LinearLayout.LayoutParams(0, dp(94f), 1f).apply {
                    setMargins(dp(7f), 0, dp(7f), 0)
                })
            }
            repeat(4 - featuredBooks.size) {
                featRow.addView(View(this), LinearLayout.LayoutParams(0, dp(1f), 1f).apply {
                    setMargins(dp(7f), 0, dp(7f), 0)
                })
            }
            contentContainer.addView(featRow)
        }

        // V34.0 修复 pageIndex >= 1 时跳过第 4..7 套系列的偏移 bug！
        val hasFeatured = featuredBooks.isNotEmpty()
        val totalPages = if (hasFeatured) {
            1 + ((maxOf(0, seriesList.size - 4) + 7) / 8)
        } else {
            ((seriesList.size + 7) / 8).coerceAtLeast(1)
        }
        pageIndex = pageIndex.coerceIn(0, totalPages - 1)
        val perPage = if (hasFeatured && pageIndex == 0) 4 else 8
        val start = if (hasFeatured && pageIndex >= 1) 4 + (pageIndex - 1) * 8 else pageIndex * perPage
        val slice = seriesList.subList(start, minOf(start + perPage, seriesList.size))

        contentContainer.addView(makeSectionLabel("全部绘本系列（共 ${seriesList.size} 套 · ${allVisible.size} 本）"))

        if (slice.isEmpty()) {
            contentContainer.addView(TextView(this).apply {
                text = "书房还没有绘本哦，点击右上角「刷新书库」或到家长后台绑定 NAS 吧"
                textSize = 22f
                setTextColor(DesignTokens.MUTED_COCOA)
                gravity = Gravity.CENTER
                setPadding(0, dp(40f), 0, 0)
            })
            bottomPagerRow.visibility = View.GONE
            app.voiceOrchestrator.speak(R.raw.v_book_empty, VoicePriority.GAME_CUE)
            return
        }

        val rows = slice.chunked(4)
        for ((rIdx, rowItems) in rows.withIndex()) {
            val rowLayout = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                clipChildren = false
                clipToPadding = false
            }
            for ((cIdx, item) in rowItems.withIndex()) {
                val globalSeriesIdx = start + rIdx * 4 + cIdx
                val card = createSeriesCard(item, globalSeriesIdx)
                activeCardViews.add(card)
                gestureTargets.add(GestureTarget(card, item.displayName.take(10)))
                rowLayout.addView(card, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
                    setMargins(dp(9f), dp(6f), dp(9f), dp(6f))
                })
            }
            repeat(4 - rowItems.size) {
                rowLayout.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f).apply {
                    setMargins(dp(9f), 0, dp(9f), 0)
                })
            }
            contentContainer.addView(rowLayout, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ))
        }

        val hasPager = totalPages > 1
        bottomPagerRow.visibility = if (hasPager) View.VISIBLE else View.GONE
        tvPageIndicator.text = "第 ${pageIndex + 1} / $totalPages 页"
        finalizePagerGestureTargets(hasPager)
        activeCardViews.firstOrNull()?.requestFocus()
    }

    private fun renderSeriesDetail(series: BookSeriesSummary) {
        btnBack.text = "◀ 全部系列"
        tvHeaderTitle.text = "${series.displayName}（${series.bookCount} 本）"
        contentContainer.removeAllViews()
        activeCardViews.clear()
        resetGestureTargets()
        focusedCardIdx = 0

        val allSeriesBooks = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
            .filter { it.category == series.name }
        val hasAudioAndVideo = allSeriesBooks.any { it.hasAudio } && allSeriesBooks.any { it.mediaType == BookMediaType.VIDEO }

        if (series.subCategories.size > 1 || hasAudioAndVideo) {
            subTabScroll.visibility = View.VISIBLE
            subTabBar.removeAllViews()
            // V7.0 有声/动画一键筛选胶囊
            val filterLabel = when (mediaFilterMode) {
                1 -> "筛选：有声 ★"
                2 -> "筛选：动画 ★"
                else -> "筛选：全部"
            }
            val filterChip = makePillBtn(
                filterLabel,
                if (mediaFilterMode == 0) DesignTokens.HONEY_SOFT else DesignTokens.SKY_BLUE,
                if (mediaFilterMode == 0) DesignTokens.INK_COCOA else Color.WHITE,
                if (mediaFilterMode == 0) DesignTokens.WARM_YELLOW else Color.TRANSPARENT
            ) {
                mediaFilterMode = (mediaFilterMode + 1) % 3
                pageIndex = 0
                renderSeriesDetail(series)
            }
            gestureTargets.add(GestureTarget(filterChip, "切换筛选"))
            subTabBar.addView(filterChip, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { marginEnd = dp(12f) })

            val tabs = listOf("全部") + series.subCategories
            for (tab in tabs) {
                val active = tab == selectedSubCategory
                val chip = makePillBtn(
                    tab,
                    if (active) DesignTokens.BRAND_GREEN else DesignTokens.GLASS_LIGHT,
                    if (active) Color.WHITE else DesignTokens.INK_COCOA,
                    if (active) Color.TRANSPARENT else DesignTokens.WOOD_BORDER
                ) {
                    selectedSubCategory = tab
                    pageIndex = 0
                    renderSeriesDetail(series)
                }
                gestureTargets.add(GestureTarget(chip, tab.take(8)))
                subTabBar.addView(chip, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(10f) })
            }
        } else {
            subTabScroll.visibility = View.GONE
        }

        val booksInSeries = allSeriesBooks
            .filter { selectedSubCategory == "全部" || it.subCategory == selectedSubCategory }
            .filter {
                when (mediaFilterMode) {
                    1 -> it.hasAudio
                    2 -> it.mediaType == BookMediaType.VIDEO
                    else -> true
                }
            }
        currentVisibleBooks = booksInSeries

        val perPage = 8
        val totalPages = ((booksInSeries.size + perPage - 1) / perPage).coerceAtLeast(1)
        pageIndex = pageIndex.coerceIn(0, totalPages - 1)
        val start = pageIndex * perPage
        val slice = booksInSeries.subList(start, minOf(start + perPage, booksInSeries.size))

        val rows = slice.chunked(4)
        for ((rIdx, rowItems) in rows.withIndex()) {
            val rowLayout = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                clipChildren = false
                clipToPadding = false
            }
            for ((cIdx, book) in rowItems.withIndex()) {
                val card = createBookGridCard(book, start + rIdx * 4 + cIdx)
                activeCardViews.add(card)
                gestureTargets.add(GestureTarget(card, book.displayTitle.take(10)))
                rowLayout.addView(card, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).apply {
                    setMargins(dp(9f), dp(6f), dp(9f), dp(6f))
                })
            }
            repeat(4 - rowItems.size) {
                rowLayout.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f).apply {
                    setMargins(dp(9f), 0, dp(9f), 0)
                })
            }
            contentContainer.addView(rowLayout, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            ))
        }

        val hasPager = totalPages > 1
        bottomPagerRow.visibility = if (hasPager) View.VISIBLE else View.GONE
        tvPageIndicator.text = "第 ${pageIndex + 1} / $totalPages 页 · 共 ${booksInSeries.size} 本"
        finalizePagerGestureTargets(hasPager)
        activeCardViews.firstOrNull()?.requestFocus()
    }

    private fun createCompactFeaturedCard(book: BookItem): LinearLayout {
        val prog = app.store.state.bookProgress[book.id]
        val isPinned = book.id in app.config.pinnedBookIds
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(10f), dp(8f), dp(12f), dp(8f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@BookShelfActivity, false, DesignTokens.WARM_YELLOW, 18f)
            elevation = 6f

            val iv = makeRoundedImageView(12f)
            bindCoverWithAsyncFallback(iv, book, fallbackCoverIdx = book.id.hashCode())
            addView(iv, LinearLayout.LayoutParams(dp(72f), dp(72f)))

            val col = LinearLayout(this@BookShelfActivity).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(10f), 0, 0, 0)
            }
            col.addView(TextView(this@BookShelfActivity).apply {
                text = book.displayTitle
                textSize = 16f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                maxLines = 2
                ellipsize = TextUtils.TruncateAt.END
            })
            val sub = when {
                prog != null && prog.lastPage > 0 -> "续读 · 第 ${prog.lastPage + 1} 页"
                isPinned -> "爸爸推荐"
                else -> "最近读过"
            }
            col.addView(TextView(this@BookShelfActivity).apply {
                text = sub
                textSize = 13f
                setTextColor(DesignTokens.BRAND_GREEN)
                paint.isFakeBoldText = true
                setPadding(0, dp(3f), 0, 0)
            })
            addView(col, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@BookShelfActivity, f, DesignTokens.WARM_YELLOW, 18f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) {
                    focusedCardIdx = activeCardViews.indexOf(v).coerceAtLeast(0)
                    app.voicePlayer.playMarimba()
                }
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                openBook(book)
            }
        }
    }

    private fun createSeriesCard(series: BookSeriesSummary, seriesIdx: Int): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(10f), dp(10f), dp(10f), dp(10f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@BookShelfActivity, false, DesignTokens.BRAND_GREEN, 20f)
            elevation = 8f

            val coverWrap = FrameLayout(this@BookShelfActivity)
            val iv = makeRoundedImageView(14f)
            ArtAssets.loadSeriesCover(this@BookShelfActivity, seriesIdx)?.let { iv.setImageBitmap(it) }
            coverWrap.addView(iv, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
            ))

            coverWrap.addView(TextView(this@BookShelfActivity).apply {
                val numIcon = listOf("①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧").getOrElse(seriesIdx % 8) { "${seriesIdx + 1}" }
                text = numIcon
                textSize = 15f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(this@BookShelfActivity, Color.parseColor("#E6F4C059"), Color.WHITE, 1.2f)
                setPadding(dp(8f), dp(2f), dp(8f), dp(2f))
            }, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.TOP or Gravity.START
            ).apply { setMargins(dp(8f), dp(8f), 0, 0) })

            coverWrap.addView(TextView(this@BookShelfActivity).apply {
                text = "${series.bookCount} 本"
                textSize = 13f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(this@BookShelfActivity, Color.parseColor("#CC5C9E78"))
                setPadding(dp(10f), dp(3f), dp(10f), dp(3f))
            }, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.TOP or Gravity.END
            ).apply { setMargins(0, dp(8f), dp(8f), 0) })

            addView(coverWrap, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))

            addView(TextView(this@BookShelfActivity).apply {
                text = series.displayName
                textSize = 19f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                setPadding(dp(4f), dp(8f), dp(4f), dp(2f))
            })

            val metaText = buildString {
                if (series.subCategories.size > 1) append("${series.subCategories.size} 个分级")
                if (series.audioCount > 0) {
                    if (isNotEmpty()) append(" · ")
                    append("${series.audioCount} 有声")
                }
                if (isEmpty()) append("绘本合集")
            }
            addView(TextView(this@BookShelfActivity).apply {
                text = metaText
                textSize = 13f
                setTextColor(DesignTokens.MUTED_COCOA)
                gravity = Gravity.CENTER
                maxLines = 1
            })

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@BookShelfActivity, f, DesignTokens.BRAND_GREEN, 20f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) {
                    focusedCardIdx = activeCardViews.indexOf(v).coerceAtLeast(0)
                    app.voicePlayer.playMarimba()
                }
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                selectedSeries = series
                selectedSubCategory = "全部"
                mediaFilterMode = 0
                pageIndex = 0
                renderScreen()
            }
        }
    }

    private fun createBookGridCard(book: BookItem, idx: Int): LinearLayout {
        val prog = app.store.state.bookProgress[book.id]
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(9f), dp(9f), dp(9f), dp(9f))
            isFocusable = true
            isClickable = true
            background = DesignTokens.makeParchmentCard(this@BookShelfActivity, false, DesignTokens.WARM_YELLOW, 20f)
            elevation = 7f

            val coverWrap = FrameLayout(this@BookShelfActivity)
            val iv = makeRoundedImageView(14f)
            bindCoverWithAsyncFallback(iv, book, fallbackCoverIdx = idx)
            coverWrap.addView(iv, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
            ))

            val tagText = when {
                prog != null && prog.readCount > 0 -> "✓ 已读完"
                prog != null && prog.lastPage > 0 -> "第 ${prog.lastPage + 1} 页"
                book.mediaType == BookMediaType.VIDEO -> "动画"
                book.hasAudio -> "有声"
                else -> null
            }
            if (tagText != null) {
                val tagColor = when {
                    prog != null && prog.readCount > 0 -> Color.parseColor("#E65C9E78")
                    prog != null && prog.lastPage > 0 -> Color.parseColor("#E6EFA94A")
                    book.mediaType == BookMediaType.VIDEO -> Color.parseColor("#DDE37D6F")
                    else -> Color.parseColor("#DD5C9E78")
                }
                coverWrap.addView(TextView(this@BookShelfActivity).apply {
                    text = tagText
                    textSize = 12f
                    setTextColor(Color.WHITE)
                    paint.isFakeBoldText = true
                    background = DesignTokens.makePill(this@BookShelfActivity, tagColor)
                    setPadding(dp(10f), dp(3f), dp(10f), dp(3f))
                }, FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                    Gravity.TOP or Gravity.END
                ).apply { setMargins(0, dp(7f), dp(7f), 0) })
            }

            // V5.0 封面底部轻柔阅读进度条（已翻页且总页数 > 1 时呈现）
            if (prog != null && prog.lastPage > 0 && prog.totalPages > 1) {
                val pct = ((prog.lastPage + 1).toFloat() / prog.totalPages.toFloat()).coerceIn(0.08f, 1f)
                val barWrap = LinearLayout(this@BookShelfActivity).apply {
                    orientation = LinearLayout.HORIZONTAL
                    setBackgroundColor(Color.parseColor("#99FAF3E6"))
                }
                barWrap.addView(View(this@BookShelfActivity).apply {
                    setBackgroundColor(DesignTokens.BRAND_GREEN)
                }, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, pct))
                if (pct < 1f) {
                    barWrap.addView(View(this@BookShelfActivity), LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f - pct))
                }
                coverWrap.addView(barWrap, FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT, dp(5f), Gravity.BOTTOM
                ))
            }

            addView(coverWrap, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))

            addView(TextView(this@BookShelfActivity).apply {
                text = book.displayTitle
                textSize = 16f
                setTextColor(DesignTokens.INK_COCOA)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                maxLines = 2
                ellipsize = TextUtils.TruncateAt.END
                setPadding(dp(4f), dp(7f), dp(4f), dp(2f))
            })

            setOnFocusChangeListener { v, f ->
                v.background = DesignTokens.makeParchmentCard(this@BookShelfActivity, f, DesignTokens.WARM_YELLOW, 20f)
                DesignTokens.animateSquishyFocus(v, f)
                if (f) {
                    focusedCardIdx = activeCardViews.indexOf(v).coerceAtLeast(0)
                    app.voicePlayer.playMarimba()
                }
            }
            setOnClickListener {
                app.voicePlayer.playConfirm()
                openBook(book)
            }
        }
    }

    private fun makeRoundedImageView(radiusDp: Float): ImageView {
        val r = DesignTokens.dpF(this, radiusDp)
        return ImageView(this).apply {
            scaleType = ImageView.ScaleType.CENTER_CROP
            clipToOutline = true
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(view: View, outline: Outline) {
                    outline.setRoundRect(0, 0, view.width, view.height, r)
                }
            }
        }
    }

    private fun bindCoverWithAsyncFallback(iv: ImageView, book: BookItem, fallbackCoverIdx: Int) {
        ArtAssets.loadSeriesCover(this, fallbackCoverIdx)?.let { iv.setImageBitmap(it) }
        iv.tag = book.id
        app.libraryManager.loadCoverAsync(app.config, book) { bmp: Bitmap? ->
            if (bmp != null && !bmp.isRecycled) {
                runOnUiThread {
                    if (iv.tag == book.id) iv.setImageBitmap(bmp)
                }
            }
        }
    }

    private fun makeSectionLabel(title: String): TextView = TextView(this).apply {
        text = title
        textSize = 16f
        setTextColor(DesignTokens.MUTED_COCOA)
        paint.isFakeBoldText = true
        setPadding(dp(10f), dp(2f), dp(10f), dp(4f))
    }

    private fun makePillBtn(
        label: String,
        bg: Int,
        fg: Int,
        border: Int = Color.TRANSPARENT,
        onClick: () -> Unit
    ): TextView = TextView(this).apply {
        text = label
        textSize = 17f
        setTextColor(fg)
        paint.isFakeBoldText = true
        background = DesignTokens.makePill(
            this@BookShelfActivity, bg, border, if (border == Color.TRANSPARENT) 0f else 1.2f
        )
        setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
        isFocusable = true
        isClickable = true
        setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
        setOnClickListener {
            app.voicePlayer.playConfirm()
            onClick()
        }
    }

    private fun findGestureTargetAt(normX: Float, normY: Float): MagneticHit? {
        return MagneticTargetFinder.findNearestWithPull(
            gestureTargets.map { MagneticTarget(it.view, it.label) },
            handOverlay.width, handOverlay.height,
            normX, normY, dp(54f).toFloat(),
            overlayView = handOverlay
        )
    }

    private fun shiftPage(delta: Int) {
        pageIndex = (pageIndex + delta).coerceAtLeast(0)
        renderScreen()
    }

    private fun navigateBack() {
        if (selectedSeries != null) {
            selectedSeries = null
            selectedSubCategory = "全部"
            pageIndex = 0
            renderScreen()
        } else {
            finish()
        }
    }

    private fun openBook(book: BookItem) {
        startActivity(Intent(this, BookReaderActivity::class.java).apply {
            putExtra("bookId", book.id)
        })
    }

    private fun openAiBooksDialog() {
        if (isOpeningAiBooks) return
        isOpeningAiBooks = true
        Toast.makeText(this, "正在打开 AI 绘本馆…", Toast.LENGTH_SHORT).show()
        thread(name = "FetchAiBooks", isDaemon = true) {
            val items = try { app.hubClient.fetchProgressiveBookList(app.config, limit = 16) } finally { isOpeningAiBooks = false }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                val container = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(dp(22f), dp(14f), dp(22f), dp(14f))
                    setBackgroundColor(Color.parseColor("#FFF8EB"))
                }
                if (items.isEmpty()) {
                    container.addView(TextView(this).apply {
                        text = "还没有 AI 绘本哦，去魔法画板画一幅画或让爸爸妈妈在手机里创作吧！"
                        textSize = 18f
                        setTextColor(DesignTokens.INK_COCOA)
                        setPadding(dp(8f), dp(18f), dp(8f), dp(18f))
                    })
                }
                val dialogRef = arrayOfNulls<android.app.AlertDialog>(1)
                val scroll = android.widget.ScrollView(this)
                val listCol = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
                for (b in items) {
                    val row = LinearLayout(this).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.CENTER_VERTICAL
                        background = DesignTokens.makeParchmentCard(
                            this@BookShelfActivity, true, DesignTokens.WOOD_BORDER, 14f
                        )
                        setPadding(dp(14f), dp(10f), dp(14f), dp(10f))
                        layoutParams = LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT,
                            LinearLayout.LayoutParams.WRAP_CONTENT
                        ).apply { bottomMargin = dp(10f) }
                    }
                    val infoCol = LinearLayout(this).apply {
                        orientation = LinearLayout.VERTICAL
                        layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    }
                    val statusText = when {
                        b.kpb2Ready -> "✨ 已就绪"
                        b.status == "error" -> "生成遇到波动"
                        else -> "🎨 绘制中 ${b.readyPages}/${b.pageCount}"
                    }
                    infoCol.addView(TextView(this).apply {
                        text = b.title
                        textSize = 18f
                        setTextColor(DesignTokens.INK_COCOA)
                        paint.isFakeBoldText = true
                        maxLines = 1
                        ellipsize = TextUtils.TruncateAt.END
                    })
                    infoCol.addView(TextView(this).apply {
                        text = "${b.pageCount} 页 · $statusText"
                        textSize = 14f
                        setTextColor(DesignTokens.MUTED_COCOA)
                    })
                    row.addView(infoCol)

                    val openBtn = makePillBtn("📖 打开看", DesignTokens.BRAND_GREEN, Color.WHITE) {
                        dialogRef[0]?.dismiss()
                        startActivity(Intent(this, ProgressiveBookActivity::class.java).apply {
                            putExtra("book_id", b.bookId)
                            putExtra("manifest_json", b.rawJson)
                        })
                    }
                    row.addView(openBtn, LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { marginStart = dp(8f) })

                    if (b.kpb2Ready) {
                        val pushBtn = makePillBtn("📲 推墨水屏", Color.parseColor("#6B4E9B"), Color.WHITE) {
                            app.hubClient.postHandoffAsync(
                                app.config,
                                toTerminal = "board_565",
                                kind = "book",
                                payload = mapOf("book_id" to b.bookId, "title" to b.title, "page" to 1)
                            )
                            Toast.makeText(this, "已送到床头墨水屏！", Toast.LENGTH_SHORT).show()
                            app.voicePlayer.playCelebrate()
                        }
                        row.addView(pushBtn, LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
                        ).apply { marginStart = dp(8f) })
                    }
                    listCol.addView(row)
                }
                scroll.addView(listCol)
                container.addView(scroll, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, dp(380f)
                ))

                val dlg = android.app.AlertDialog.Builder(this)
                    .setTitle("✨ AI 有声绘本馆")
                    .setView(container)
                    .setNegativeButton("关闭", null)
                    .create()
                dialogRef[0] = dlg
                dlg.show()
            }
        }
    }

    private fun dp(v: Float): Int = DesignTokens.dp(this, v)

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {
        if (keyCode == KeyEvent.KEYCODE_BACK) {
            navigateBack()
            return true
        }
        return super.onKeyDown(keyCode, event)
    }

    override fun onResume() {
        super.onResume()
        // V34.0 从阅读页返回后刷新书架进度徽章，确保「已读完/第 N 页」实时同步
        renderScreen()
        val poseOnly = com.family.tuantuantv.vision.MediaPipeModelPool.gestureImageModel == null
        palmFist2D.applyRemoteFreeSettings(
            app.config.gesturePreset,
            app.config.dwellClickEnabled,
            app.config.dwellConfirmMs,
            poseOnly = poseOnly
        )
        palmFist2D.reset(SystemClock.uptimeMillis())
        handOverlay.minimalMode = true
        handOverlay.engageProgress = 0f
        handOverlay.updateCursor(false, 0.5f, 0.5f, false, 0f, null, null)
        lastHoveredKey = null
        edgeHoverDir = 0

        val camOk = ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        if (camOk && app.config.gestureControlEnabled) {
            mirrorContainer.visibility = View.VISIBLE
            handEngine.start(this, mirrorPreview, presenceOnly = false)
        } else if (camOk && app.config.cloudAsrPresenceGateEnabled) {
            mirrorContainer.visibility = View.GONE
            handEngine.start(this, null, presenceOnly = true)
        } else {
            mirrorContainer.visibility = View.GONE
            handEngine.stop()
        }

        if (app.config.voiceAssistantEnabled) {
            app.voiceAssistant.setListener(this)
            app.voiceAssistant.setMediaPlayingLoud(false)
            app.voiceAssistant.start()
        }
    }

    override fun onPause() {
        super.onPause()
        handEngine.stop()
        app.voiceAssistant.setListener(null)
    }

    override fun onDestroy() {
        super.onDestroy()
        handEngine.release()
    }

    override fun onHandFrame(frame: HandFrameResult) {
        val now = SystemClock.uptimeMillis()
        val st = palmFist2D.update(frame.hands, app.config.mirrorCamera, now, lastHoveredKey)
        val topH = frame.hands.firstOrNull()
        // V16.0 同步刷新视觉在场门控，彻底修复绘本馆内免唤醒语音被 skip_no_visual 误拦！
        app.voiceAssistant.updateVisualPresence(
            personVisible = frame.poseCount > 0 || frame.hands.isNotEmpty(),
            childVisible = topH?.isChildProfile == true
        )
        app.lastHandDiag = mapOf(
            "screen" to "BookShelfActivity",
            "delegate" to frame.delegateName,
            "inferMs" to frame.inferenceMs,
            "poseCount" to frame.poseCount,
            "roiRan" to frame.roiRan,
            "handCount" to frame.hands.size,
            "topGesture" to (topH?.cannedGesture ?: "none"),
            "curledFingers" to (topH?.curledFingerCount ?: 0),
            "childMode" to (topH?.isChildProfile ?: false),
            "reachY" to if (topH != null) "%.2f..%.2f".format(topH.reachTopY, topH.reachBottomY) else "-",
            "handSize" to "%.4f".format(topH?.handSize ?: 0f),
            "palmY" to "%.3f".format(topH?.palmCenterY ?: -1f),
            "phase" to st.phase.name,
            "dwell" to "%.2f".format(st.dwellProgress),
            "waveProgress" to st.waveProgress,
            "visible" to st.visible
        )

        runOnUiThread {
            if (!app.config.gestureControlEnabled || !hasWindowFocus()) {
                handOverlay.handVisible = false
                handOverlay.engageProgress = 0f
                lastHoveredKey = null
                return@runOnUiThread
            }
            val isFist = st.phase == HandCursorPhase.GRABBING_FIST || st.phase == HandCursorPhase.GRAB_TRIGGERED
            handOverlay.engageProgress = if (!st.visible) st.engageProgress else 0f
            tvMirrorStatus.text = when {
                st.phase == HandCursorPhase.IDLE && st.engageProgress > 0.15f -> "猫爪现身中…"
                st.phase == HandCursorPhase.IDLE && st.handSeen -> "稳举出猫爪"
                st.phase == HandCursorPhase.IDLE -> "举手出猫爪"
                st.dwellProgress > 0.15f -> "稳住打开…"
                st.phase == HandCursorPhase.AIMING_PALM -> "移好稳停"
                st.phase == HandCursorPhase.GRABBING_FIST -> "✊ 确认中…"
                else -> "已打开！"
            }

            if (st.justEngaged) {
                app.voicePlayer.playMarimba()
            }

            if (!st.visible) {
                handOverlay.updateCursor(false, st.normX, st.normY, false, 0f, null, null)
                lastHandHoveredView = null
                lastHoveredKey = null
                edgeHoverDir = 0
                return@runOnUiThread
            }

            val hit = findGestureTargetAt(st.normX, st.normY)
            lastHoveredKey = hit?.target?.view?.let { System.identityHashCode(it).toString() }
            // V34.0 仅未命中任何按钮/卡片时才允许边缘悬停翻页，防止误翻
            if (hit == null && now - lastEdgeFlipMs >= 1200L) {
                val dir = when {
                    st.normX <= 0.068f -> -1
                    st.normX >= 0.932f -> +1
                    else -> 0
                }
                if (dir != 0) {
                    if (edgeHoverDir != dir) {
                        edgeHoverDir = dir
                        edgeHoverStartMs = now
                    } else if (now - edgeHoverStartMs >= 650L) {
                        lastEdgeFlipMs = now
                        edgeHoverDir = 0
                        app.voicePlayer.playMarimba()
                        shiftPage(dir)
                    }
                } else {
                    edgeHoverDir = 0
                }
            } else {
                edgeHoverDir = 0
            }
            val drawX = hit?.pullNormX ?: st.normX
            val drawY = hit?.pullNormY ?: st.normY
            val ringProgress = maxOf(st.fistProgress, st.dwellProgress)
            handOverlay.updateCursor(true, drawX, drawY, isFist, ringProgress, null, null)

            if (st.phase == HandCursorPhase.AIMING_PALM && hit != null && hit.target.view != lastHandHoveredView) {
                lastHandHoveredView = hit.target.view
                hit.target.view.requestFocus()
            } else if (hit == null) {
                lastHandHoveredView = null
            }

            if (st.grabTriggered && hit != null) {
                handOverlay.triggerGrabBurst(drawX, drawY)
                hit.target.view.performClick()
            }
        }
    }

    override fun onHandStatus(available: Boolean, message: String) {
        if (!available) runOnUiThread { mirrorContainer.visibility = View.GONE }
    }

    override fun onVoiceState(state: VoiceUiState) {
        runOnUiThread {
            if (::voiceHudBar.isInitialized) voiceHudBar.renderState(state)
            btnVoiceSearch.text = when (state.mode) {
                VoiceUiMode.LISTENING -> if (state.partialText.isNotBlank()) "● 「${state.partialText}」" else "● 请说书名…"
                else -> "🎙 语音找书"
            }
        }
    }

    override fun onWakeDetected(keyword: String) {
        runOnUiThread {
            VoiceFeedbackHelper.onWakeWithDeferredReply(this, app)
        }
    }

    override fun onCommandText(text: String, fromKeywordOnly: Boolean) {
        val matchedSeries = app.libraryManager.getSeriesSummaries(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        ).firstOrNull { s ->
            text.contains(s.displayName, ignoreCase = true) ||
                (s.displayName.length >= 2 && text.contains(s.displayName.take(3), ignoreCase = true))
        }
        if (matchedSeries != null && !text.contains("回")) {
            runOnUiThread {
                voiceHudBar.flashHeard(text)
                selectedSeries = matchedSeries
                selectedSubCategory = "全部"
                pageIndex = 0
                renderScreen()
            }
            return
        }
        val action = VoiceIntentParser.parse(text, currentVisibleBooks.map { it.title }, inReaderScene = false)
        runOnUiThread {
            if (action == null) {
                VoiceFeedbackHelper.dispatchOrSuggest(this, app, voiceHudBar, text, null)
                return@runOnUiThread
            }
            voiceHudBar.flashHeard(text)
            when (action) {
                AppAction.NavigateBack -> navigateBack()
                is AppAction.SelectIndex -> {
                    val idx = if (action.index1Based < 0) activeCardViews.lastIndex else (action.index1Based - 1)
                    activeCardViews.getOrNull(idx)?.performClick()
                }
                AppAction.SwitchBatch, AppAction.NextPage -> shiftPage(+1)
                AppAction.PrevPage -> shiftPage(-1)
                AppAction.SelectHighlighted -> activeCardViews.getOrNull(focusedCardIdx)?.performClick()
                is AppAction.OpenBookByQuery -> app.libraryManager.findBookByTitle(action.query)?.let { openBook(it) }
                else -> AppActionNavigator.dispatchCommon(this, app, action, finishSelfOnNavigate = false)
            }
        }
    }
}
