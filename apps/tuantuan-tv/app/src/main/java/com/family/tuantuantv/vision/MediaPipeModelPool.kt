package com.family.tuantuantv.vision

import android.content.Context
import android.util.Log
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.gesturerecognizer.GestureRecognizer
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarker
import kotlin.concurrent.thread

/**
 * V11.0 进程级 MediaPipe 暖模型单例池：
 * - 消除每次切换页面（树屋/书架/运动馆/AI课表/闪卡/画板）重复加载 .task 模型与重编 Mali-G52 GPU 着色器的 600~1400ms 卡顿；
 * - App 启动时后台低优先级静默预热，切页进入摄像头交互近乎瞬开（< 50ms）！
 */
object MediaPipeModelPool {

    private const val TAG = "MediaPipeModelPool"
    private val lock = Any()

    @Volatile
    var poseImageModel: PoseLandmarker? = null
        private set

    @Volatile
    var gestureImageModel: GestureRecognizer? = null
        private set

    @Volatile
    var activeDelegateName: String = "GPU"
        private set

    @Volatile
    private var prewarmStarted = false

    fun prewarmAsync(context: Context) {
        if (prewarmStarted) return
        prewarmStarted = true
        val appCtx = context.applicationContext
        thread(isDaemon = true, name = "MediaPipePrewarm", priority = Thread.NORM_PRIORITY - 1) {
            try {
                Thread.sleep(600L) // 让首帧 UI 先渲染完成，再静默预热 GPU 模型
                ensureHandModels(appCtx)
            } catch (_: Exception) {
            }
        }
    }

    fun ensureHandModels(context: Context): Pair<PoseLandmarker?, GestureRecognizer?> {
        val p = poseImageModel
        if (p != null) return p to null

        synchronized(lock) {
            val appCtx = context.applicationContext
            if (poseImageModel == null) {
                if (initPose(appCtx, Delegate.GPU)) {
                    activeDelegateName = "GPU"
                } else if (initPose(appCtx, Delegate.CPU)) {
                    activeDelegateName = "CPU"
                }
            }
            // V22.0 减法瘦身：已移除废弃菜单猫爪模型 gesture_recognizer.task，保留全身骨骼模型用于运动游戏/护眼/无人守门
            return poseImageModel to null
        }
    }

    private fun initPose(context: Context, delegate: Delegate): Boolean {
        return try {
            val base = BaseOptions.builder()
                .setDelegate(delegate)
                .setModelAssetPath("pose_landmarker_full.task")
                .build()
            val opts = PoseLandmarker.PoseLandmarkerOptions.builder()
                .setBaseOptions(base)
                .setRunningMode(RunningMode.IMAGE)
                .setNumPoses(3)
                .setMinPoseDetectionConfidence(0.30f)
                .setMinPosePresenceConfidence(0.32f)
                .setMinTrackingConfidence(0.30f)
                .build()
            poseImageModel = PoseLandmarker.createFromOptions(context, opts)
            Log.i(TAG, "Warm PoseLandmarker(IMAGE) ready: $delegate")
            true
        } catch (e: Exception) {
            Log.w(TAG, "Warm PoseLandmarker($delegate) failed: ${e.message}")
            false
        }
    }

    private fun initGesture(context: Context, delegate: Delegate): Boolean {
        return try {
            val base = BaseOptions.builder()
                .setDelegate(delegate)
                .setModelAssetPath("gesture_recognizer.task")
                .build()
            val opts = GestureRecognizer.GestureRecognizerOptions.builder()
                .setBaseOptions(base)
                .setRunningMode(RunningMode.IMAGE)
                .setNumHands(1)
                .setMinHandDetectionConfidence(0.26f)
                .setMinHandPresenceConfidence(0.26f)
                .setMinTrackingConfidence(0.25f)
                .build()
            gestureImageModel = GestureRecognizer.createFromOptions(context, opts)
            Log.i(TAG, "Warm GestureRecognizer(IMAGE-ROI) ready: $delegate")
            true
        } catch (e: Exception) {
            Log.w(TAG, "Warm GestureRecognizer($delegate) failed: ${e.message}")
            false
        }
    }
}
