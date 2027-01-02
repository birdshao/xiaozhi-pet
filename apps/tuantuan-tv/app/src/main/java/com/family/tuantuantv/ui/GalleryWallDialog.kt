package com.family.tuantuantv.ui

import android.app.Activity
import android.app.Dialog
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.view.Gravity
import android.view.KeyEvent
import android.view.ViewGroup
import android.view.Window
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import com.family.tuantuantv.TuantuanApp
import java.io.File
import kotlin.concurrent.thread

private data class GalleryEntryView(
    val itemId: String?,
    val sourceLabel: String,
    val title: String,
    val comment: String,
    val imageUrl: String?,
    val localFile: File?
)

/**
 * V30.2 「双端统一作品墙」弹窗：
 * - 优先拉取 CT 108 统一画廊（电视魔法画作 + 墨水屏 OV2640 随身拍）
 * - 离线时自动回落至本机 savedDrawings
 * - 支持遥控器左右键/按钮切换作品，返回键关闭
 */
object GalleryWallDialog {

    fun show(activity: Activity, app: TuantuanApp) {
        if (activity.isFinishing || activity.isDestroyed) return
        val dialog = Dialog(activity)
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE)
        dialog.window?.setBackgroundDrawable(ColorDrawable(Color.parseColor("#CC141B2D")))
        dialog.window?.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)

        val dp = { v: Float -> DesignTokens.dp(activity, v) }
        val entries = mutableListOf<GalleryEntryView>()
        var idx = 0

        val root = FrameLayout(activity).apply {
            setPadding(dp(44f), dp(24f), dp(44f), dp(24f))
        }
        val card = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            background = DesignTokens.makePill(
                activity,
                Color.parseColor("#F21F2A44"),
                Color.parseColor("#99FFE484"),
                1.5f,
                22f
            )
            setPadding(dp(26f), dp(20f), dp(26f), dp(20f))
        }

        val tvHeader = TextView(activity).apply {
            text = "🖼️ 团团双端作品墙（加载中…）"
            textSize = 21f
            setTextColor(Color.parseColor("#FFE484"))
            paint.isFakeBoldText = true
        }
        card.addView(tvHeader)

        val tvBadge = TextView(activity).apply {
            text = ""
            textSize = 13f
            setTextColor(Color.WHITE)
            background = DesignTokens.makePill(activity, Color.parseColor("#665699C9"))
            setPadding(dp(12f), dp(4f), dp(12f), dp(4f))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(8f) }
        }
        card.addView(tvBadge)

        val ivPhoto = ImageView(activity).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            background = DesignTokens.makePill(activity, Color.parseColor("#FF111827"), radiusDp = 14f)
            layoutParams = LinearLayout.LayoutParams(
                dp(520f), dp(270f)
            ).apply { topMargin = dp(10f) }
        }
        card.addView(ivPhoto)

        val tvTitle = TextView(activity).apply {
            text = "还没有作品哦，去魔法画板画一幅或用墨水屏拍一张吧！"
            textSize = 18f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(10f) }
        }
        card.addView(tvTitle)

        val tvComment = TextView(activity).apply {
            text = ""
            textSize = 15f
            setTextColor(Color.parseColor("#E6EAF2"))
            gravity = Gravity.CENTER
            maxLines = 2
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(4f) }
        }
        card.addView(tvComment)

        val btnRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(12f) }
        }

        fun renderCurrent() {
            if (entries.isEmpty()) {
                tvHeader.text = "🖼️ 团团双端作品墙（0 件）"
                tvBadge.text = "等待第一幅作品"
                tvTitle.text = "去魔法画板画一幅，或按墨水屏 KEY3 拍一张吧！"
                tvComment.text = ""
                ivPhoto.setImageDrawable(null)
                return
            }
            idx = ((idx % entries.size) + entries.size) % entries.size
            val cur = entries[idx]
            tvHeader.text = "🖼️ 团团双端作品墙（${idx + 1} / ${entries.size}）"
            tvBadge.text = cur.sourceLabel
            tvTitle.text = cur.title
            tvComment.text = cur.comment
            if (cur.localFile != null && cur.localFile.exists()) {
                ivPhoto.setImageBitmap(BitmapFactory.decodeFile(cur.localFile.absolutePath))
            } else if (!cur.imageUrl.isNullOrBlank()) {
                ivPhoto.setImageDrawable(null)
                val expectIdx = idx
                thread(name = "GalleryImgFetch", isDaemon = true) {
                    val bmp = app.hubClient.downloadGalleryImageBitmap(app.config, cur.imageUrl)
                    if (bmp != null) {
                        activity.runOnUiThread {
                            if (dialog.isShowing && idx == expectIdx) {
                                ivPhoto.setImageBitmap(bmp)
                            } else {
                                bmp.recycle()
                            }
                        }
                    }
                }
            } else {
                ivPhoto.setImageDrawable(null)
            }
        }

        fun makeBtn(label: String, bg: Int, onClick: () -> Unit): TextView = TextView(activity).apply {
            text = label
            textSize = 15f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, bg)
            setPadding(dp(18f), dp(8f), dp(18f), dp(8f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { onClick() }
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(dp(8f), 0, dp(8f), 0) }
        }

        val btnPrev = makeBtn("◀ 上一张", Color.parseColor("#664F7CAC")) {
            if (entries.isNotEmpty()) { idx--; renderCurrent() }
        }
        val btnNext = makeBtn("下一张 ▶", Color.parseColor("#665C9E78")) {
            if (entries.isNotEmpty()) { idx++; renderCurrent() }
        }
        val toBookRunning = java.util.concurrent.atomic.AtomicBoolean(false)
        val btnToBook = makeBtn("📖 变成绘本", Color.parseColor("#D98236")) {
            if (entries.isEmpty() || !app.hubClient.isConfigured(app.config)) return@makeBtn
            if (!toBookRunning.compareAndSet(false, true)) return@makeBtn
            val cur = entries[idx]
            tvComment.text = "正在把《${cur.title}》变成有声绘本…"
            thread(name = "GalleryToBook", isDaemon = true) {
                try {
                    val refB64 = cur.localFile?.takeIf { it.exists() }?.let { f ->
                        BitmapFactory.decodeFile(f.absolutePath)?.let { bmp ->
                            val s = com.family.tuantuantv.ai.GeminiInteractionsClient.encodeBitmapToSmallJpegBase64(bmp)
                            bmp.recycle()
                            s
                        }
                    }
                    val man = app.hubClient.createProgressiveBook(
                        app.config,
                        topic = cur.title,
                        refImageB64 = refB64,
                        galleryId = cur.itemId,
                        pageCount = 6,
                        autoPushBoard = true
                    )
                    activity.runOnUiThread {
                        if (activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                        if (man != null) {
                            dialog.dismiss()
                            activity.startActivity(android.content.Intent(activity, ProgressiveBookActivity::class.java).apply {
                                putExtra("book_id", man.bookId)
                                putExtra("manifest_json", man.rawJson)
                            })
                        } else {
                            tvComment.text = "绘本生成暂不可用，请稍后再试。"
                        }
                    }
                } finally {
                    toBookRunning.set(false)
                }
            }
        }
        val btnClose = makeBtn("关闭", Color.parseColor("#88A84B4B")) {
            dialog.dismiss()
        }
        btnRow.addView(btnPrev)
        btnRow.addView(btnNext)
        btnRow.addView(btnToBook)
        btnRow.addView(btnClose)
        card.addView(btnRow)
        root.addView(card, FrameLayout.LayoutParams(
            dp(700f), FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER
        ))

        dialog.setContentView(root)
        dialog.show()
        btnNext.requestFocus()

        thread(name = "GalleryWallLoad", isDaemon = true) {
            val loaded = mutableListOf<GalleryEntryView>()
            if (app.hubClient.isConfigured(app.config)) {
                val remote = app.hubClient.fetchGallery(app.config, 24)
                for (r in remote) {
                    val src = (r["source_terminal"] as? String).orEmpty()
                    val isTv = src.contains("draw", true) || src.startsWith("tv", true)
                    loaded.add(
                        GalleryEntryView(
                            itemId = r["item_id"] as? String,
                            sourceLabel = if (isTv) "📺 电视画作" else "📷 墨水屏随身拍",
                            title = (r["title"] as? String).orEmpty().ifBlank { "团团的小发现" },
                            comment = (r["ai_comment"] as? String).orEmpty(),
                            imageUrl = r["image_url"] as? String,
                            localFile = null
                        )
                    )
                }
            }
            if (loaded.isEmpty()) {
                for (d in app.store.state.savedDrawings) {
                    val f = File(app.drawingsDir, d.fileName)
                    if (f.exists()) {
                        loaded.add(GalleryEntryView(null, "📺 本机画作", d.title, d.aiComment, null, f))
                    }
                }
            }
            activity.runOnUiThread {
                if (dialog.isShowing) {
                    entries.clear()
                    entries.addAll(loaded)
                    renderCurrent()
                }
            }
        }
    }
}
