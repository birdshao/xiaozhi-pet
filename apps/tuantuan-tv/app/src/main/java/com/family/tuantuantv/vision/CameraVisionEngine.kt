package com.family.tuantuantv.vision

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Matrix
import android.os.SystemClock
import android.util.Log
import android.util.Size
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarker
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

enum class VisionMode(val minIntervalMs: Long, val numPoses: Int) {
    TREEHOUSE_INTERACTIVE(90L, 3), // ~10 FPS，支持客厅多人识别并锁定前景主角
    READER_EYECARE(220L, 2),       // ~4.5 FPS，低功耗护眼 + 暗光 + 挥手翻页
    SPORT_SINGLE(0L, 3),           // V2.2 始终检出最多 3 人，由 MultiPlayerTracker 严格锁定主角，杜绝路人抢帧
    SPORT_DUO(0L, 3)               // 双人/多人同玩（各自独立持久化 ID 与平滑器）
}

data class VisionFrameResult(
    val poses: List<List<NormPoint>>,
    val avgLuma: Int,
    val inferenceMs: Long,
    val inputWidth: Int,
    val inputHeight: Int,
    val delegateName: String
)

/**
 * 华为 Vision 智慧屏 4 Pro 顶部摄像头（Camera ID 0）+ MediaPipe GPU 统一视觉引擎：
 * - 显式绑定真实 Camera ID，避免 DEFAULT_FRONT_CAMERA 兼容性问题
 * - 零 GC 复用 Bitmap + 快速帧亮度采样（<0.2ms）
 * - 硬件被其他系统应用占用时优雅降级不崩溃
 */
class CameraVisionEngine(
    private val context: Context
) {
    interface Listener {
        fun onVisionFrame(frame: VisionFrameResult)
        fun onVisionStatus(available: Boolean, message: String)
    }

    private val executor: ExecutorService = Executors.newSingleThreadExecutor()
    private val isBusy = AtomicBoolean(false)
    private val startSessionGen = java.util.concurrent.atomic.AtomicInteger(0)
    private val mainHandler = android.os.Handler(android.os.Looper.getMainLooper())
    @Volatile
    private var isStarted = false
    @Volatile
    private var isReleased = false

    @Volatile
    private var poseLandmarker: PoseLandmarker? = null
    @Volatile
    private var currentMode: VisionMode = VisionMode.TREEHOUSE_INTERACTIVE
    @Volatile
    private var activeDelegateName: String = "GPU"
    @Volatile
    private var lastSubmittedMs: Long = 0L
    @Volatile
    private var lastFrameStartMs: Long = 0L
    @Volatile
    private var lastAvgLuma: Int = 128
    @Volatile
    private var listener: Listener? = null

    private var reusableBitmap: Bitmap? = null
    private var rotatedBitmap: Bitmap? = null
    private var packedRgbaBuf: ByteArray? = null
    private var cameraProvider: ProcessCameraProvider? = null

    fun setListener(l: Listener?) {
        listener = l
    }

    @SuppressLint("UnsafeOptInUsageError")
    fun start(
        owner: LifecycleOwner,
        mode: VisionMode,
        previewView: PreviewView? = null
    ) {
        if (isReleased) return
        currentMode = mode
        isStarted = true
        val myGen = startSessionGen.incrementAndGet()
        executor.execute {
            if (!isReleased) ensureLandmarker(mode.numPoses)
        }

        val cameraId = TvCameraSelector.findFirstCameraId(context)
        if (cameraId == null) {
            listener?.onVisionStatus(false, "未检测到摄像头（已切换为语音/遥控器模式）")
            return
        }

        bindCameraWithRetry(owner, cameraId, previewView, myGen, attempt = 0)
    }

    @SuppressLint("UnsafeOptInUsageError")
    private fun bindCameraWithRetry(
        owner: LifecycleOwner,
        cameraId: String,
        previewView: PreviewView?,
        myGen: Int,
        attempt: Int
    ) {
        val providerFuture = ProcessCameraProvider.getInstance(context)
        providerFuture.addListener({
            if (!isStarted || isReleased || myGen != startSessionGen.get() ||
                !owner.lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.STARTED)
            ) {
                return@addListener
            }
            try {
                val provider = providerFuture.get()
                cameraProvider = provider
                provider.unbindAll()

                val selector = TvCameraSelector.buildSelector(cameraId)

                val analysisSelector = ResolutionSelector.Builder()
                    .setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY)
                    .setResolutionStrategy(
                        ResolutionStrategy(Size(640, 360), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER)
                    )
                    .build()
                val previewSelector = ResolutionSelector.Builder()
                    .setAspectRatioStrategy(AspectRatioStrategy.RATIO_16_9_FALLBACK_AUTO_STRATEGY)
                    .build()

                val analysis = ImageAnalysis.Builder()
                    .setResolutionSelector(analysisSelector)
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                    .build()
                    .also { useCase ->
                        useCase.setAnalyzer(executor) { proxy ->
                            processImageProxy(proxy)
                        }
                    }

                if (previewView != null) {
                    val preview = Preview.Builder()
                        .setResolutionSelector(previewSelector)
                        .build()
                        .also {
                            it.setSurfaceProvider(previewView.surfaceProvider)
                        }
                    provider.bindToLifecycle(owner, selector, preview, analysis)
                } else {
                    provider.bindToLifecycle(owner, selector, analysis)
                }
                listener?.onVisionStatus(true, "顶部摄像头就绪 ($activeDelegateName)")
            } catch (e: Exception) {
                Log.w(TAG, "Camera bind failed (attempt=$attempt): ${e.message}")
                if (attempt < 2 && isStarted && !isReleased && myGen == startSessionGen.get()) {
                    val delayMs = if (attempt == 0) 600L else 1200L
                    mainHandler.postDelayed({
                        bindCameraWithRetry(owner, cameraId, previewView, myGen, attempt + 1)
                    }, delayMs)
                } else {
                    listener?.onVisionStatus(false, "摄像头暂被占用，已自动保持语音与遥控器可用")
                }
            }
        }, ContextCompat.getMainExecutor(context))
    }

    fun stop() {
        isStarted = false
        startSessionGen.incrementAndGet()
        mainHandler.removeCallbacksAndMessages(null)
        try {
            cameraProvider?.unbindAll()
        } catch (_: Exception) {
        }
    }

    fun release() {
        isReleased = true
        stop()
        try {
            executor.execute {
                try {
                    poseLandmarker?.close()
                } catch (_: Exception) {
                }
                poseLandmarker = null
                reusableBitmap?.recycle()
                reusableBitmap = null
                rotatedBitmap?.recycle()
                rotatedBitmap = null
                packedRgbaBuf = null
            }
        } catch (_: Exception) {
        }
        executor.shutdown()
    }

    private var loadedNumPoses = -1

    private fun ensureLandmarker(numPoses: Int) {
        if (poseLandmarker != null && loadedNumPoses == numPoses) return
        try {
            poseLandmarker?.close()
        } catch (_: Exception) {
        }
        poseLandmarker = null
        loadedNumPoses = numPoses

        if (initLandmarker(Delegate.GPU, numPoses)) {
            activeDelegateName = "GPU"
        } else if (initLandmarker(Delegate.CPU, numPoses)) {
            activeDelegateName = "CPU"
        } else {
            activeDelegateName = "NONE"
            listener?.onVisionStatus(false, "骨骼模型初始化失败")
        }
    }

    private fun initLandmarker(delegate: Delegate, numPoses: Int): Boolean {
        return try {
            val baseOptions = BaseOptions.builder()
                .setDelegate(delegate)
                .setModelAssetPath("pose_landmarker_full.task")
                .build()
            val options = PoseLandmarker.PoseLandmarkerOptions.builder()
                .setBaseOptions(baseOptions)
                .setMinPoseDetectionConfidence(0.30f)
                .setMinTrackingConfidence(0.30f)
                .setMinPosePresenceConfidence(0.32f)
                .setNumPoses(numPoses)
                .setRunningMode(RunningMode.LIVE_STREAM)
                .setResultListener { result, input ->
                    val inferMs = (SystemClock.uptimeMillis() - lastFrameStartMs).coerceAtLeast(0L)
                    isBusy.set(false)
                    val poses = result.landmarks().map { list ->
                        list.map { pt -> NormPoint(pt.x(), pt.y(), pt.visibility().orElse(1f)) }
                    }
                    // V15.1 体感运动页面同步刷新视觉在场门控，避免运动中免唤醒失灵
                    try {
                        com.family.tuantuantv.TuantuanApp.instance.voiceAssistant.updateVisualPresence(
                            personVisible = poses.isNotEmpty()
                        )
                    } catch (_: Exception) {
                    }
                    listener?.onVisionFrame(
                        VisionFrameResult(
                            poses = poses,
                            avgLuma = lastAvgLuma,
                            inferenceMs = inferMs,
                            inputWidth = input.width,
                            inputHeight = input.height,
                            delegateName = activeDelegateName
                        )
                    )
                }
                .setErrorListener { e ->
                    isBusy.set(false)
                    Log.w(TAG, "MediaPipe error ($delegate): ${e.message}")
                }
                .build()
            poseLandmarker = PoseLandmarker.createFromOptions(context, options)
            Log.i(TAG, "PoseLandmarker ready: delegate=$delegate numPoses=$numPoses")
            true
        } catch (e: Exception) {
            Log.w(TAG, "Init PoseLandmarker ($delegate) failed: ${e.message}")
            false
        }
    }

    private fun processImageProxy(imageProxy: androidx.camera.core.ImageProxy) {
        val landmarker = poseLandmarker
        val now = SystemClock.uptimeMillis()
        if (landmarker == null || now - lastSubmittedMs < currentMode.minIntervalMs) {
            imageProxy.close()
            return
        }
        if (!isBusy.compareAndSet(false, true)) {
            imageProxy.close()
            return
        }

        try {
            val w = imageProxy.width
            val h = imageProxy.height
            var bmp = reusableBitmap
            if (bmp == null || bmp.width != w || bmp.height != h) {
                bmp?.recycle()
                bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                reusableBitmap = bmp
            }
            val rotationDeg = imageProxy.imageInfo.rotationDegrees
            val luma = imageProxy.use { proxy ->
                val plane = proxy.planes[0]
                val buf = plane.buffer
                val rowStride = plane.rowStride
                val pixelStride = plane.pixelStride
                val rowBytes = w * pixelStride
                buf.rewind()
                val est = estimateAvgLuma(buf)
                buf.rewind()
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
                est
            }
            val inferBmp = if (rotationDeg != 0) {
                val m = Matrix().apply { postRotate(rotationDeg.toFloat()) }
                val rot = Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, false)
                if (rot !== bmp) {
                    rotatedBitmap?.recycle()
                    rotatedBitmap = rot
                }
                rot
            } else {
                bmp
            }
            lastAvgLuma = luma
            lastSubmittedMs = now
            lastFrameStartMs = SystemClock.uptimeMillis()
            landmarker.detectAsync(BitmapImageBuilder(inferBmp).build(), lastFrameStartMs)
        } catch (e: Exception) {
            isBusy.set(false)
            try {
                imageProxy.close()
            } catch (_: Exception) {
            }
            Log.w(TAG, "Frame analysis error: ${e.message}")
        }
    }

    /** 极速采样 RGBA 缓冲区估算客厅环境平均亮度 (0..255)，耗时 < 0.2ms */
    private fun estimateAvgLuma(buf: java.nio.ByteBuffer): Int {
        val total = buf.remaining()
        if (total < 64) return 128
        var sum = 0L
        var count = 0
        var i = 0
        val step = 64 * 4 // 每 64 像素采样一次
        while (i + 3 < total) {
            val r = buf.get(i).toInt() and 0xFF
            val g = buf.get(i + 1).toInt() and 0xFF
            val b = buf.get(i + 2).toInt() and 0xFF
            sum += (r * 77 + g * 150 + b * 29) shr 8
            count++
            i += step
        }
        return if (count > 0) (sum / count).toInt().coerceIn(0, 255) else 128
    }

    companion object {
        private const val TAG = "CameraVisionEngine"
    }
}
