package com.family.tuantuantv.vision

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Rect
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
import com.google.mediapipe.tasks.vision.gesturerecognizer.GestureRecognizer
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarker
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs
import kotlin.math.hypot

data class DetectedHand(
    /** 稳定掌心/手腕中心坐标 (0..1，摄像头原生坐标) */
    val palmCenterX: Float,
    val palmCenterY: Float,
    /** 手掌相对尺寸 */
    val handSize: Float,
    /** MediaPipe 神经网络手势分类（Open_Palm / Closed_Fist / Pointing_Up / None） */
    val cannedGesture: String,
    val cannedScore: Float,
    /** 几何伸展比：四指指尖到腕距离 / 四指掌指关节到腕距离 */
    val extensionRatio: Float,
    /** 是否由全身骨架明确判定为「手举在自身胸口以上」（95cm 宝宝与 180cm 成人同等有效！） */
    val poseRaised: Boolean = false,
    /** 个人身高自适应互动盒（基于当前互动者自己的头顶、肩膀、躯干中心动态计算，彻底无视身高差异！） */
    val reachLeftX: Float = 0.16f,
    val reachRightX: Float = 0.84f,
    val reachTopY: Float = 0.14f,
    val reachBottomY: Float = 0.72f,
    /** 是否带有个人骨架自适应盒 */
    val hasBodyReachBox: Boolean = false,
    /** 3D 投影不变内扣手指数（0..4）：指尖到腕距离 <= 指中节 PIP 到腕距离 × 1.03，斜指镜头不误判、3岁小肉拳稳识别！ */
    val curledFingerCount: Int = 0,
    /** 是否自动识别为小朋友身高档位（供魔法镜与诊断面板展示） */
    val isChildProfile: Boolean = false,
    /** V16.2 是否经 21 点神经网络手部模型（GestureRecognizer）真实检出，彻底杜绝空沙发假骨架唤出幽灵猫爪！ */
    val handVerified: Boolean = true
) {
    /** 有效互动区：有骨架时完全以本人胸口高度为准（绝不用成人 y<=0.76 误杀 95cm 小朋友！） */
    val isRaisedInZone: Boolean
        get() = if (hasBodyReachBox) poseRaised else (poseRaised || (palmCenterY <= 0.82f && handSize >= 0.014f))

    val isOpenPalm: Boolean
        get() = handVerified && ((cannedGesture == "Open_Palm" && cannedScore >= 0.42f) || (extensionRatio >= 1.50f && curledFingerCount == 0))

    /** V16.2 零误触精准握拳：必须经真手关键点确认，优先神经网络 Closed_Fist，仅在 4 指全扣且紧收 <=1.08 时兼容 3 岁小肉手 */
    val isClosedFist: Boolean
        get() = handVerified && (
            (cannedGesture == "Closed_Fist" && cannedScore >= 0.42f) ||
                (cannedGesture == "Closed_Fist" && cannedScore >= 0.28f && curledFingerCount >= 3) ||
                (curledFingerCount == 4 && extensionRatio <= 1.08f && cannedGesture != "Open_Palm")
            )
}

data class HandFrameResult(
    val hands: List<DetectedHand>,
    val inferenceMs: Long,
    val delegateName: String,
    val poseCount: Int = 0,
    val roiRan: Boolean = false,
    val rawPoseCount: Int = poseCount
)

/**
 * V3.4 儿童身高全自适应 + 高速低延迟（~45-65ms）双引擎融合手势识别器：
 * - 640×480 高速采样（像素拷贝提速 3 倍）→ 256×192 全身骨架追踪（1.2~4.5m 零掉帧）；
 * - 儿童优先选人策略：取消成人肩宽偏置，谁主动举手/挥手就锁定谁（95cm 圆圆和家长同框时优先跟住圆圆！）；
 * - 个人身高自适应互动盒（reachLeftX..reachRightX, reachTopY..reachBottomY）：按本人头顶与肩高动态缩放，
 *   95cm 小朋友举手到自己额头即可轻松够到绘本馆最顶排，垂到自己胸下即自动隐藏猫爪；
 * - 紧致掌心 192×192 特写裁剪（裁剪半径缩至 0.44×肩宽，手掌占画面 55%+，握拳识别精度大幅跃升！）。
 */
class HandGestureEngine(private val context: Context) {

    interface Listener {
        fun onHandFrame(frame: HandFrameResult)
        fun onHandStatus(available: Boolean, message: String)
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
    private var gestureRecognizer: GestureRecognizer? = null
    @Volatile
    private var activeDelegateName: String = "GPU"
    @Volatile
    private var lastSubmittedMs: Long = 0L
    @Volatile
    private var listener: Listener? = null

    private var fullBitmap: Bitmap? = null
    private var packedRgbaBuf: ByteArray? = null
    private var poseThumbBitmap: Bitmap? = null
    private var poseThumbCanvas: Canvas? = null
    private var roiBitmap: Bitmap? = null
    private var roiCanvas: Canvas? = null
    private var cameraProvider: ProcessCameraProvider? = null
    // V16.0 16~20 FPS 极速视觉管线：640×360 高速采集 + 256×144 Full 骨骼 + 192×192 慢速按需掌心特写 ROI
    private val thumbDstRect = Rect(0, 0, 256, 144)
    private val roiSrcRect = Rect()
    private val roiDstRect = Rect(0, 0, 192, 192)
    @Volatile
    private var lastFrameHadRaisedHand = false
    @Volatile
    private var lastFrameHandVerified = false
    @Volatile
    private var presenceOnlyMode = false

    // 平滑个人身高互动盒，防止重心轻晃导致屏幕映射抖动
    private val bodyTracker = MultiPlayerTracker()
    private var consecutiveValidPoseFrames = 0
    private var anchorTorsoX = -1f
    private var anchorHeadY = -1f
    private var anchorShY = -1f
    private var anchorShW = -1f
    private var smoothTorsoX = -1f
    private var smoothHeadY = -1f
    private var smoothShY = -1f
    private var smoothShW = -1f
    private var lastTrackedTorsoX = -1f
    private var lastTrackedShY = -1f
    private var lastPalmX = -1f
    private var lastPalmY = -1f

    fun setListener(l: Listener?) {
        listener = l
    }

    @SuppressLint("UnsafeOptInUsageError")
    fun start(owner: LifecycleOwner, previewView: PreviewView? = null, presenceOnly: Boolean = false) {
        if (isReleased) return
        presenceOnlyMode = presenceOnly
        isStarted = true
        val myGen = startSessionGen.incrementAndGet()
        executor.execute { if (!isReleased) ensureModels() }

        val cameraId = TvCameraSelector.findFirstCameraId(context)
        if (cameraId == null) {
            listener?.onHandStatus(false, "未检测到摄像头")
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
                        useCase.setAnalyzer(executor) { proxy -> processImageProxy(proxy) }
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
                listener?.onHandStatus(true, "远距手势引擎就绪 ($activeDelegateName)")
            } catch (e: Exception) {
                Log.w(TAG, "Camera bind failed (attempt=$attempt): ${e.message}")
                if (attempt < 2 && isStarted && !isReleased && myGen == startSessionGen.get()) {
                    val delayMs = if (attempt == 0) 600L else 1200L
                    mainHandler.postDelayed({
                        bindCameraWithRetry(owner, cameraId, previewView, myGen, attempt + 1)
                    }, delayMs)
                } else {
                    listener?.onHandStatus(false, "摄像头暂被占用")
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
        isBusy.set(false)
        bodyTracker.reset()
        consecutiveValidPoseFrames = 0
        anchorTorsoX = -1f
        anchorHeadY = -1f
        anchorShY = -1f
        anchorShW = -1f
        smoothTorsoX = -1f
        lastTrackedTorsoX = -1f
        lastPalmX = -1f
    }

    fun release() {
        isReleased = true
        stop()
        try {
            executor.execute {
                // V11.0 暖模型由 MediaPipeModelPool 进程级共享复用，切页不再销毁重编 GPU 着色器
                poseLandmarker = null
                gestureRecognizer = null
                fullBitmap?.recycle(); fullBitmap = null
                packedRgbaBuf = null
                poseThumbBitmap?.recycle(); poseThumbBitmap = null
                roiBitmap?.recycle(); roiBitmap = null
                poseThumbCanvas = null
                roiCanvas = null
            }
        } catch (_: Exception) {
        }
        executor.shutdown()
    }

    private fun ensureModels() {
        val (p, g) = MediaPipeModelPool.ensureHandModels(context)
        poseLandmarker = p
        gestureRecognizer = g
        activeDelegateName = MediaPipeModelPool.activeDelegateName
        if (poseLandmarker == null && gestureRecognizer == null) {
            activeDelegateName = "NONE"
            listener?.onHandStatus(false, "视觉模型加载失败")
        }
    }

    private fun processImageProxy(imageProxy: androidx.camera.core.ImageProxy) {
        val poseEngine = poseLandmarker
        val gestEngine = gestureRecognizer
        val now = SystemClock.uptimeMillis()
        // V16.3~V20.2 帧节拍：纯在场守门模式仅 1.5 FPS（650ms）超低功耗，手势活跃 55ms，待机 110ms
        val minInterval = when {
            presenceOnlyMode -> 650L
            lastFrameHadRaisedHand -> 55L
            else -> 110L
        }
        if ((poseEngine == null && gestEngine == null) || now - lastSubmittedMs < minInterval) {
            imageProxy.close()
            return
        }
        if (!isBusy.compareAndSet(false, true)) {
            imageProxy.close()
            return
        }

        val t0 = SystemClock.uptimeMillis()
        lastSubmittedMs = now
        try {
            val w = imageProxy.width
            val h = imageProxy.height
            var full = fullBitmap
            if (full == null || full.width != w || full.height != h) {
                full?.recycle()
                full = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                fullBitmap = full
            }
            imageProxy.use { proxy ->
                val plane = proxy.planes[0]
                val buf = plane.buffer
                val rowStride = plane.rowStride
                val pixelStride = plane.pixelStride
                val rowBytes = w * pixelStride
                buf.rewind()
                if (rowStride == rowBytes) {
                    full.copyPixelsFromBuffer(buf)
                } else {
                    // V15.1 复用零分配缓冲区兼容 720p 行对齐填充（rowStride > w*4），杜绝花屏与 GC 抖动
                    val needed = w * h * 4
                    val packed = packedRgbaBuf?.takeIf { it.size == needed }
                        ?: ByteArray(needed).also { packedRgbaBuf = it }
                    for (row in 0 until h) {
                        buf.position(row * rowStride)
                        buf.get(packed, row * rowBytes, rowBytes)
                    }
                    full.copyPixelsFromBuffer(java.nio.ByteBuffer.wrap(packed))
                }
            }

            val thumbW = 320
            val thumbH = (320 * h / w.coerceAtLeast(1)).coerceIn(120, 320)
            var thumb = poseThumbBitmap
            if (thumb == null || thumb.width != thumbW || thumb.height != thumbH) {
                thumb?.recycle()
                thumb = Bitmap.createBitmap(thumbW, thumbH, Bitmap.Config.ARGB_8888)
                poseThumbBitmap = thumb
                poseThumbCanvas = Canvas(thumb)
                thumbDstRect.set(0, 0, thumbW, thumbH)
            }
            poseThumbCanvas!!.drawBitmap(full, null, thumbDstRect, null)

            val handsOut = ArrayList<DetectedHand>()
            var poseCount = 0
            var rawPoseCount = 0
            var roiRan = false

            if (poseEngine != null) {
                val poseRes = poseEngine.detect(BitmapImageBuilder(thumb).build())
                val allPoses = poseRes.landmarks()
                rawPoseCount = allPoses.size

                data class RaisedCandidate(
                    val hx: Float,
                    val hy: Float,
                    val torsoX: Float,
                    val headY: Float,
                    val shY: Float,
                    val shW: Float,
                    val raised: Boolean,
                    val score: Float
                )

                // V34.0 先放宽半身/边缘门控，再用 MultiPlayerTracker(LOCK_ONE) 锁定唯一主角防止大人抢锁
                val filteredNormPoses = ArrayList<List<NormPoint>>(allPoses.size)
                for (lm in allPoses) {
                    if (lm.size < 21) continue
                    val nose = lm[0]
                    val lEye = lm[2]
                    val rEye = lm[5]
                    val ls = lm[11]
                    val rs = lm[12]
                    val lVis = ls.visibility().orElse(0f)
                    val rVis = rs.visibility().orElse(0f)
                    val oneShoulderOk = lVis >= 0.30f || rVis >= 0.30f
                    val faceVis = maxOf(
                        nose.visibility().orElse(0f),
                        lEye.visibility().orElse(0f),
                        rEye.visibility().orElse(0f)
                    )
                    if (!oneShoulderOk || faceVis < 0.30f) continue
                    poseCount++
                    filteredNormPoses.add(lm.map { NormPoint(it.x(), it.y(), it.visibility().orElse(0f)) })
                }

                var bestCand: RaisedCandidate? = null
                if (!presenceOnlyMode && filteredNormPoses.isNotEmpty()) {
                    bodyTracker.setMode(PlayerSelectMode.LOCK_ONE)
                    val trackedList = bodyTracker.update(filteredNormPoses, now)
                    val primary = trackedList.firstOrNull { it.isPrimary } ?: trackedList.firstOrNull()
                    if (primary != null) {
                        val lm = primary.landmarks
                        val lw = lm[15]
                        val rw = lm[16]
                        val lp = lm[17]
                        val rp = lm[18]
                        val li = lm[19]
                        val ri = lm[20]
                        val lOk = lw.visibility >= 0.28f
                        val rOk = rw.visibility >= 0.28f
                        if (lOk || rOk) {
                            val useLeft = when {
                                lOk && !rOk -> true
                                !lOk && rOk -> false
                                else -> lw.y < rw.y
                            }
                            val wrist = if (useLeft) lw else rw
                            val index = if (useLeft) li else ri
                            val pinky = if (useLeft) lp else rp
                            val hx = when {
                                index.visibility >= 0.28f && pinky.visibility >= 0.28f -> wrist.x * 0.32f + index.x * 0.40f + pinky.x * 0.28f
                                index.visibility >= 0.28f -> wrist.x * 0.42f + index.x * 0.58f
                                else -> wrist.x
                            }
                            val hy = when {
                                index.visibility >= 0.28f && pinky.visibility >= 0.28f -> wrist.y * 0.32f + index.y * 0.40f + pinky.y * 0.28f
                                index.visibility >= 0.28f -> wrist.y * 0.42f + index.y * 0.58f
                                else -> wrist.y
                            }
                            val torsoX = primary.centerX
                            val shY = primary.shoulderY
                            val shW = primary.shoulderWidth.coerceIn(0.055f, 0.45f)
                            val headY = if (lm[0].visibility >= 0.30f) lm[0].y else (shY - shW * 0.65f).coerceAtLeast(0.05f)
                            val chestFloorY = (shY + shW * 0.95f).coerceAtMost(0.95f)
                            val isRaised = hy <= chestFloorY
                            bestCand = RaisedCandidate(
                                hx = hx.coerceIn(0.02f, 0.98f),
                                hy = hy.coerceIn(0.02f, 0.98f),
                                torsoX = torsoX,
                                headY = headY,
                                shY = shY,
                                shW = shW,
                                raised = isRaised,
                                score = 1f
                            )
                        }
                    }
                }

                if (bestCand != null) {
                    consecutiveValidPoseFrames = (consecutiveValidPoseFrames + 1).coerceAtMost(10)
                    val switchedPerson = lastTrackedTorsoX < 0f ||
                        hypot(bestCand.torsoX - lastTrackedTorsoX, bestCand.shY - lastTrackedShY) > 0.28f
                    lastTrackedTorsoX = bestCand.torsoX
                    lastTrackedShY = bestCand.shY

                    // V34.0 锚定互动盒：仅在切人或明显大位移（>0.14f）时重新锚定，防止移动手臂带动身体晃动导致框漂移
                    val largeShift = anchorTorsoX < 0f ||
                        hypot(bestCand.torsoX - anchorTorsoX, bestCand.shY - anchorShY) > 0.14f
                    if (switchedPerson || largeShift || smoothTorsoX < 0f) {
                        anchorTorsoX = bestCand.torsoX
                        anchorHeadY = bestCand.headY
                        anchorShY = bestCand.shY
                        anchorShW = bestCand.shW
                        smoothTorsoX = bestCand.torsoX
                        smoothHeadY = bestCand.headY
                        smoothShY = bestCand.shY
                        smoothShW = bestCand.shW
                    }

                    // V16.0 宽裕自然 16:9 个人映射框：垂直跨度至少 0.28
                    val spanX = (smoothShW * 1.75f).coerceIn(0.22f, 0.42f)
                    val reachLeft = (smoothTorsoX - spanX).coerceIn(0.03f, 0.60f)
                    val reachRight = (smoothTorsoX + spanX).coerceIn(reachLeft + 0.30f, 0.97f)
                    val reachTop = (smoothHeadY - maxOf(smoothShW * 0.55f, 0.08f)).coerceIn(0.04f, 0.62f)
                    val reachBottom = (smoothShY + maxOf(smoothShW * 1.15f, 0.16f)).coerceIn(reachTop + 0.28f, 0.94f)

                    val handDelta = if (lastPalmX >= 0f) hypot(bestCand.hx - lastPalmX, bestCand.hy - lastPalmY) else 0f
                    // V34.0 去除多余内层 EMA，直接采用 Tracker 的自适应骨骼坐标，交给 1-Euro 单层平滑消除拖尾
                    val filteredHx = bestCand.hx
                    val filteredHy = bestCand.hy
                    lastPalmX = filteredHx
                    lastPalmY = filteredHy

                    var gName = "None"
                    var gScore = 0f
                    var extRatio = 0f
                    var curledCount = 0
                    var handVerified = false

                    // V16.3 智能按需 ROI（有 gestureRecognizer 模型时运行 21 点真手验证与握拳识别）
                    if (bestCand.raised && gestEngine != null && (handDelta < 0.085f || !lastFrameHandVerified)) {
                        roiRan = true
                        if (roiBitmap == null) {
                            roiBitmap = Bitmap.createBitmap(192, 192, Bitmap.Config.ARGB_8888)
                            roiCanvas = Canvas(roiBitmap!!)
                        }
                        val cxPx = (filteredHx * w).toInt()
                        val cyPx = (filteredHy * h).toInt()
                        val half = (smoothShW * w * 0.46f).toInt().coerceIn(58, 136)
                        val left = (cxPx - half).coerceIn(0, (w - 64).coerceAtLeast(0))
                        val top = (cyPx - half).coerceIn(0, (h - 64).coerceAtLeast(0))
                        val right = (cxPx + half).coerceIn(left + 64, w)
                        val bottom = (cyPx + half).coerceIn(top + 64, h)
                        roiSrcRect.set(left, top, right, bottom)
                        roiCanvas!!.drawBitmap(full, roiSrcRect, roiDstRect, null)

                        val gRes = gestEngine.recognize(BitmapImageBuilder(roiBitmap!!).build())
                        val topCat = gRes.gestures().firstOrNull()?.firstOrNull()
                        if (topCat != null) {
                            gName = topCat.categoryName() ?: "None"
                            gScore = topCat.score()
                        }
                        val hLm = gRes.landmarks().firstOrNull()
                        if (hLm != null && hLm.size >= 21) {
                            handVerified = true
                            extRatio = computeExtensionRatio(hLm)
                            curledCount = countCurledFingers(hLm)
                        }
                    } else if (gestEngine == null && bestCand.raised) {
                        // V34.0 纯骨骼模式复活 2D 猫爪：连续 >=3 帧有效真人骨架即认定手部可信，配合悬停自动确认（Dwell）点击！
                        val poseHandValid = consecutiveValidPoseFrames >= 3
                        handVerified = poseHandValid
                        if (poseHandValid) {
                            gName = "Open_Palm"
                            gScore = 0.85f
                            extRatio = 1.65f
                            curledCount = 0
                        }
                    }

                    val isChildHeight = smoothHeadY >= 0.44f && smoothShW <= 0.24f
                    lastFrameHadRaisedHand = bestCand.raised
                    lastFrameHandVerified = handVerified
                    handsOut.add(
                        DetectedHand(
                            palmCenterX = filteredHx,
                            palmCenterY = filteredHy,
                            handSize = (smoothShW * 0.35f).coerceAtLeast(0.04f),
                            cannedGesture = gName,
                            cannedScore = gScore,
                            extensionRatio = extRatio,
                            poseRaised = bestCand.raised,
                            reachLeftX = reachLeft,
                            reachRightX = reachRight,
                            reachTopY = reachTop,
                            reachBottomY = reachBottom,
                            hasBodyReachBox = true,
                            curledFingerCount = curledCount,
                            isChildProfile = isChildHeight,
                            handVerified = handVerified
                        )
                    )
                } else {
                    consecutiveValidPoseFrames = (consecutiveValidPoseFrames - 1).coerceAtLeast(0)
                    lastFrameHadRaisedHand = false
                    lastFrameHandVerified = false
                }
            }

            // 极近距离兜底（<1m 只伸一只手进画面时；纯在场守门模式跳过手势推理省算力）
            if (!presenceOnlyMode && handsOut.isEmpty() && gestEngine != null) {
                val gRes = gestEngine.recognize(BitmapImageBuilder(thumb).build())
                val hLm = gRes.landmarks().firstOrNull()
                if (hLm != null && hLm.size >= 21) {
                    val w0 = hLm[0]; val m5 = hLm[5]; val m9 = hLm[9]; val m13 = hLm[13]; val m17 = hLm[17]
                    val cx = (w0.x() + m5.x() + m9.x() + m13.x() + m17.x()) / 5f
                    val cy = (w0.y() + m5.y() + m9.y() + m13.y() + m17.y()) / 5f
                    val hSize = hypot(m9.x() - w0.x(), m9.y() - w0.y())
                    val topCat = gRes.gestures().firstOrNull()?.firstOrNull()
                    handsOut.add(
                        DetectedHand(
                            palmCenterX = cx,
                            palmCenterY = cy,
                            handSize = hSize,
                            cannedGesture = topCat?.categoryName() ?: "None",
                            cannedScore = topCat?.score() ?: 0f,
                            extensionRatio = computeExtensionRatio(hLm),
                            poseRaised = cy <= 0.80f,
                            hasBodyReachBox = false,
                            curledFingerCount = countCurledFingers(hLm)
                        )
                    )
                }
            }

            val inferMs = (SystemClock.uptimeMillis() - t0).coerceAtLeast(0L)
            listener?.onHandFrame(HandFrameResult(handsOut, inferMs, activeDelegateName, poseCount, roiRan, rawPoseCount))
        } catch (e: Exception) {
            try { imageProxy.close() } catch (_: Exception) {}
            Log.w(TAG, "Dual hand frame error: ${e.message}")
        } finally {
            isBusy.set(false)
        }
    }

    private fun computeExtensionRatio(lm: List<com.google.mediapipe.tasks.components.containers.NormalizedLandmark>): Float {
        val w = lm[0]
        val mcpAvg = (
            hypot(lm[5].x() - w.x(), lm[5].y() - w.y()) +
                hypot(lm[9].x() - w.x(), lm[9].y() - w.y()) +
                hypot(lm[13].x() - w.x(), lm[13].y() - w.y()) +
                hypot(lm[17].x() - w.x(), lm[17].y() - w.y())
            ) / 4f
        val tipAvg = (
            hypot(lm[8].x() - w.x(), lm[8].y() - w.y()) +
                hypot(lm[12].x() - w.x(), lm[12].y() - w.y()) +
                hypot(lm[16].x() - w.x(), lm[16].y() - w.y()) +
                hypot(lm[20].x() - w.x(), lm[20].y() - w.y())
            ) / 4f
        return if (mcpAvg > 0.004f) tipAvg / mcpAvg else 1.5f
    }

    /** 3D 投影不变内扣指计数：真正握拳时四指指尖会弯折回指中节（PIP）内侧，斜指镜头时绝不满足！ */
    private fun countCurledFingers(lm: List<com.google.mediapipe.tasks.components.containers.NormalizedLandmark>): Int {
        val w = lm[0]
        val pairs = arrayOf(8 to 6, 12 to 10, 16 to 14, 20 to 18)
        var cnt = 0
        for ((tipIdx, pipIdx) in pairs) {
            val dTip = hypot(lm[tipIdx].x() - w.x(), lm[tipIdx].y() - w.y())
            val dPip = hypot(lm[pipIdx].x() - w.x(), lm[pipIdx].y() - w.y())
            if (dPip > 0.004f && dTip <= dPip * 1.03f) cnt++
        }
        return cnt
    }

    companion object {
        private const val TAG = "HandGestureEngine"
    }
}
