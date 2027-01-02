package com.family.tuantuantv.vision

import android.annotation.SuppressLint
import android.content.Context
import android.hardware.camera2.CameraManager
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.core.CameraSelector

/**
 * V10.0 华为智慧屏 4 Pro 顶部摄像头 Camera2 统一选择器：
 * 由 CameraVisionEngine 与 HandGestureEngine 共享，消除重复的摄像头探测与过滤代码，
 * 避免部分智慧屏固件上 DEFAULT_FRONT_CAMERA 解析失败的问题。
 */
object TvCameraSelector {

    fun findFirstCameraId(context: Context): String? {
        return try {
            val mgr = context.getSystemService(Context.CAMERA_SERVICE) as CameraManager
            mgr.cameraIdList.firstOrNull()
        } catch (_: Exception) {
            null
        }
    }

    @SuppressLint("UnsafeOptInUsageError")
    fun buildSelector(cameraId: String): CameraSelector {
        return CameraSelector.Builder()
            .addCameraFilter { infos ->
                val matched = infos.filter { info ->
                    try {
                        Camera2CameraInfo.from(info).cameraId == cameraId
                    } catch (_: Exception) {
                        false
                    }
                }
                if (matched.isNotEmpty()) matched else infos.take(1)
            }
            .build()
    }
}
