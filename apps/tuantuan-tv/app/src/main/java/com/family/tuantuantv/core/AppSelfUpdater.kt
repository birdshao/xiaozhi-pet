package com.family.tuantuantv.core

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import com.family.tuantuantv.ui.TreehouseActivity
import java.io.File
import java.io.FileInputStream
import java.util.concurrent.atomic.AtomicReference

/**
 * V13.2 官方 PackageInstaller 局域网自更新器：
 * - 声明 REQUEST_INSTALL_PACKAGES，使「团团成长屏」出现在电视「安装未知来源应用」列表中供家长授权
 * - 在 Android 12+ (API 31+, 含华为智慧屏 HarmonyOS 4.3) 上申请 USER_ACTION_NOT_REQUIRED
 * - 当系统仍需确认时（如首次由本应用接管 installer 身份），拉起系统官方确认页，不绕过任何系统安全校验
 */
object AppSelfUpdater {
    private const val TAG = "AppSelfUpdater"
    const val ACTION_INSTALL_RESULT = "com.family.tuantuantv.ACTION_OTA_INSTALL_RESULT"

    data class OtaStatus(
        val state: String,
        val message: String,
        val updatedAtMs: Long = System.currentTimeMillis()
    )

    private val statusRef = AtomicReference(OtaStatus("IDLE", "尚未触发自更新"))

    fun currentStatus(): OtaStatus = statusRef.get()

    internal fun updateStatus(state: String, message: String) {
        statusRef.set(OtaStatus(state, message))
        Log.i(TAG, "OTA state=$state msg=$message")
    }

    fun canRequestPackageInstalls(context: Context): Boolean {
        return try {
            context.packageManager.canRequestPackageInstalls()
        } catch (e: Exception) {
            Log.w(TAG, "canRequestPackageInstalls failed: ${e.message}")
            false
        }
    }

    @Suppress("DEPRECATION")
    fun installerPackageName(context: Context): String? {
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                context.packageManager.getInstallSourceInfo(context.packageName).installingPackageName
            } else {
                context.packageManager.getInstallerPackageName(context.packageName)
            }
        } catch (e: Exception) {
            null
        }
    }

    fun openUnknownSourcesSettings(context: Context): Boolean {
        return try {
            val intent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${context.packageName}")
            ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            Handler(Looper.getMainLooper()).post {
                try {
                    context.startActivity(intent)
                } catch (e: Exception) {
                    Log.w(TAG, "openUnknownSourcesSettings startActivity failed: ${e.message}")
                }
            }
            true
        } catch (e: Exception) {
            Log.w(TAG, "openUnknownSourcesSettings failed: ${e.message}")
            false
        }
    }

    fun installApk(context: Context, apkFile: File): OtaStatus {
        if (!apkFile.exists() || apkFile.length() < 100_000L) {
            val s = OtaStatus("ERROR", "APK 文件无效或体积异常")
            statusRef.set(s)
            return s
        }
        if (!canRequestPackageInstalls(context)) {
            openUnknownSourcesSettings(context)
            val s = OtaStatus("PERMISSION_REQUIRED", "尚未开启「安装未知来源应用」权限，已尝试为您打开电视设置页")
            statusRef.set(s)
            return s
        }

        return try {
            updateStatus("INSTALLING", "正在写入系统安装会话 (${apkFile.length() / 1024 / 1024} MB)...")
            val installer = context.packageManager.packageInstaller
            val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
            params.setAppPackageName(context.packageName)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
            }
            val sessionId = installer.createSession(params)
            installer.openSession(sessionId).use { session ->
                session.openWrite("base.apk", 0L, apkFile.length()).use { out ->
                    FileInputStream(apkFile).use { input ->
                        val buf = ByteArray(64 * 1024)
                        while (true) {
                            val n = input.read(buf)
                            if (n <= 0) break
                            out.write(buf, 0, n)
                        }
                    }
                    session.fsync(out)
                }
                val callbackIntent = Intent(context, OtaInstallReceiver::class.java).apply {
                    action = ACTION_INSTALL_RESULT
                }
                val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
                } else {
                    PendingIntent.FLAG_UPDATE_CURRENT
                }
                val pending = PendingIntent.getBroadcast(context, sessionId, callbackIntent, flags)
                session.commit(pending.intentSender)
            }
            updateStatus("COMMITTED", "已提交系统安装会话 #$sessionId，等待结果...")
            currentStatus()
        } catch (e: Exception) {
            Log.e(TAG, "installApk failed", e)
            updateStatus("ERROR", "提交安装失败：${e.message}")
            currentStatus()
        }
    }
}

class OtaInstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        val msg = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()
        when (status) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                AppSelfUpdater.updateStatus("PENDING_USER_ACTION", "系统请求一次安装确认，正在拉起官方确认窗...")
                @Suppress("DEPRECATION")
                val confirmIntent = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
                if (confirmIntent != null) {
                    confirmIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    try {
                        context.startActivity(confirmIntent)
                    } catch (e: Exception) {
                        AppSelfUpdater.updateStatus("ERROR", "无法拉起系统确认窗：${e.message}")
                    }
                }
            }
            PackageInstaller.STATUS_SUCCESS -> {
                AppSelfUpdater.updateStatus("SUCCESS", "自更新安装成功！")
            }
            else -> {
                AppSelfUpdater.updateStatus("FAILED_$status", "安装未完成 (code=$status): $msg")
            }
        }
    }
}

class PackageReplacedReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        Log.i("PackageReplacedReceiver", "MY_PACKAGE_REPLACED received; relaunching TreehouseActivity")
        try {
            File(context.cacheDir, "ota_pending.apk").delete()
        } catch (_: Exception) {
        }
        val launch = Intent(context, TreehouseActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        }
        try {
            context.startActivity(launch)
        } catch (e: Exception) {
            Log.w("PackageReplacedReceiver", "Relaunch failed: ${e.message}")
        }
    }
}
