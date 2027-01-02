package com.family.tuantuantv.ui

import android.app.AlertDialog
import android.content.Context
import android.graphics.Color
import android.view.Gravity
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.core.Temperament
import java.net.Inet4Address
import java.net.NetworkInterface
import kotlin.concurrent.thread
import kotlin.random.Random

/**
 * V2.0 温润水彩算术家长锁 + 家长快捷控制面板（将 IP 地址与开关优雅收进此处，不再污染宝宝首页）
 */
object ParentLockDialog {

    private fun dp(context: Context, v: Float): Int = DesignTokens.dp(context, v)

    fun show(context: Context, onSettingsChanged: () -> Unit) {
        val a = Random.nextInt(4, 10)
        val b = Random.nextInt(3, 9)
        val ans = a + b
        val options = listOf(ans, ans + 2, (ans - 1).coerceAtLeast(1)).shuffled()

        val root = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(context, 32f), dp(context, 28f), dp(context, 32f), dp(context, 28f))
            background = DesignTokens.makeParchmentCard(context, true, DesignTokens.WOOD_BORDER, 24f)
            gravity = Gravity.CENTER_HORIZONTAL
        }

        root.addView(TextView(context).apply {
            text = "家长安全验证"
            textSize = 24f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
        })

        root.addView(TextView(context).apply {
            text = "请选择正确答案：$a + $b = ?"
            textSize = 22f
            setTextColor(DesignTokens.MUTED_COCOA)
            setPadding(0, dp(context, 14f), 0, dp(context, 20f))
        })

        val row = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }

        val dialog = AlertDialog.Builder(context).setView(root).create()
        dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)

        for (opt in options) {
            val btn = TextView(context).apply {
                text = opt.toString()
                textSize = 24f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                background = DesignTokens.makePill(context, DesignTokens.BRAND_GREEN, Color.TRANSPARENT, 0f, 18f)
                setPadding(dp(context, 34f), dp(context, 14f), dp(context, 34f), dp(context, 14f))
                isFocusable = true
                isClickable = true
                setOnFocusChangeListener { v, f ->
                    DesignTokens.applyFocusPillStyle(
                        v, f,
                        fillColor = DesignTokens.BRAND_GREEN,
                        normalStrokeColor = Color.parseColor("#55FFFFFF"),
                        normalStrokeDp = 1.2f,
                        focusStrokeColor = DesignTokens.WARM_YELLOW,
                        focusStrokeDp = 4.0f,
                        radiusDp = 18f
                    )
                }
                setOnClickListener {
                    dialog.dismiss()
                    if (opt == ans) showParentPanel(context, onSettingsChanged)
                    else Toast.makeText(context, "答案不对哦，请家长帮忙操作", Toast.LENGTH_SHORT).show()
                }
            }
            row.addView(btn, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(dp(context, 12f), 0, dp(context, 12f), 0) })
        }
        root.addView(row)
        dialog.show()
        row.getChildAt(0)?.let { first ->
            first.requestFocus()
            DesignTokens.applyFocusPillStyle(
                first, true,
                fillColor = DesignTokens.BRAND_GREEN,
                normalStrokeColor = Color.parseColor("#55FFFFFF"),
                normalStrokeDp = 1.2f,
                focusStrokeColor = DesignTokens.WARM_YELLOW,
                focusStrokeDp = 4.0f,
                radiusDp = 18f
            )
        }
    }

    private fun showParentPanel(context: Context, onSettingsChanged: () -> Unit) {
        val app = TuantuanApp.instance
        val cfg = app.config.copy()
        val ip = getLanIpAddress()

        val root = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(context, 30f), dp(context, 26f), dp(context, 30f), dp(context, 26f))
            background = DesignTokens.makeParchmentCard(context, true, DesignTokens.WOOD_BORDER, 24f)
        }

        root.addView(TextView(context).apply {
            text = "团团家长管理面板"
            textSize = 24f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
        })

        root.addView(TextView(context).apply {
            text = "手机浏览器管理书单与 NAS：http://$ip:8080\n当前团团性格：${app.store.temperament().displayName} · 护眼阈值 ${(cfg.tooCloseShoulderThreshold * 100).toInt()}%"
            textSize = 16f
            setTextColor(DesignTokens.MUTED_COCOA)
            setLineSpacing(6f, 1.15f)
            setPadding(0, dp(context, 10f), 0, dp(context, 18f))
        })

        val dialog = AlertDialog.Builder(context).setView(root).create()
        dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)

        fun addBtn(title: String, bg: Int, fg: Int = Color.WHITE, action: () -> Unit) {
            val isLightBg = bg == DesignTokens.WARM_YELLOW || bg == DesignTokens.WOOD_BORDER
            val focusStroke = if (isLightBg) DesignTokens.INK_COCOA else DesignTokens.WARM_YELLOW
            val btn = TextView(context).apply {
                text = title
                textSize = 18f
                setTextColor(fg)
                paint.isFakeBoldText = true
                gravity = Gravity.CENTER
                background = DesignTokens.makePill(context, bg, Color.parseColor("#44FFFFFF"), 1.0f, 16f)
                setPadding(dp(context, 20f), dp(context, 13f), dp(context, 20f), dp(context, 13f))
                isFocusable = true
                isClickable = true
                setOnFocusChangeListener { v, f ->
                    DesignTokens.applyFocusPillStyle(
                        v, f,
                        fillColor = bg,
                        normalStrokeColor = Color.parseColor("#44FFFFFF"),
                        normalStrokeDp = 1.0f,
                        focusStrokeColor = focusStroke,
                        focusStrokeDp = 4.0f,
                        radiusDp = 16f
                    )
                }
                setOnClickListener { action() }
            }
            root.addView(btn, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(0, dp(context, 6f), 0, dp(context, 6f)) })
        }

        addBtn(if (cfg.eyeCareEnabled) "护眼自动暂停：已开启" else "护眼自动暂停：已关闭", DesignTokens.BRAND_GREEN) {
            cfg.eyeCareEnabled = !cfg.eyeCareEnabled
            app.updateConfig(cfg)
            onSettingsChanged()
            dialog.dismiss()
        }

        addBtn("切换团团性格（${app.store.temperament().displayName}）", DesignTokens.SKY_BLUE) {
            val next = when (app.store.temperament()) {
                Temperament.GENTLE -> Temperament.CURIOUS
                Temperament.CURIOUS -> Temperament.LIVELY
                Temperament.LIVELY -> Temperament.GENTLE
            }
            app.store.updateProfile(temperament = next)
            Toast.makeText(context, "团团已切换为：${next.displayName}", Toast.LENGTH_SHORT).show()
            onSettingsChanged()
            dialog.dismiss()
        }

        addBtn("立即刷新 NAS 分级绘本库", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA) {
            Toast.makeText(context, "正在后台扫描 NAS 绘本...", Toast.LENGTH_SHORT).show()
            thread {
                val report = app.libraryManager.refreshAll(app.config)
                (context as? android.app.Activity)?.runOnUiThread {
                    Toast.makeText(context, report.message, Toast.LENGTH_LONG).show()
                    onSettingsChanged()
                }
            }
            dialog.dismiss()
        }

        addBtn("延长本次游玩时间（重置 15 分钟）", DesignTokens.CORAL_PEACH) {
            app.resetSessionTimer()
            Toast.makeText(context, "已重置本次游玩计时", Toast.LENGTH_SHORT).show()
            onSettingsChanged()
            dialog.dismiss()
        }

        addBtn("返回小屋", DesignTokens.WOOD_BORDER, DesignTokens.INK_COCOA) { dialog.dismiss() }
        dialog.show()
        (0 until root.childCount).map { root.getChildAt(it) }.firstOrNull { it.isFocusable }?.let { first ->
            first.requestFocus()
            DesignTokens.applyFocusPillStyle(
                first, true,
                fillColor = DesignTokens.BRAND_GREEN,
                normalStrokeColor = Color.parseColor("#44FFFFFF"),
                normalStrokeDp = 1.0f,
                focusStrokeColor = DesignTokens.WARM_YELLOW,
                focusStrokeDp = 4.0f,
                radiusDp = 16f
            )
        }
    }

    fun getLanIpAddress(): String {
        return try {
            val ifaces = NetworkInterface.getNetworkInterfaces()
            while (ifaces.hasMoreElements()) {
                val nif = ifaces.nextElement()
                if (!nif.isUp || nif.isLoopback) continue
                val addrs = nif.inetAddresses
                while (addrs.hasMoreElements()) {
                    val addr = addrs.nextElement()
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        val ip = addr.hostAddress ?: continue
                        if (ip.startsWith("192.") || ip.startsWith("10.") || ip.startsWith("172.")) return ip
                    }
                }
            }
            "192.168.1.152"
        } catch (_: Exception) {
            "192.168.1.152"
        }
    }
}
