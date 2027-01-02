package com.family.tuantuantv.ui

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.SystemClock
import android.view.Gravity
import android.view.View
import android.widget.FrameLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.vision.HandCursorPhase
import com.family.tuantuantv.vision.HandFrameResult
import com.family.tuantuantv.vision.HandGestureEngine
import com.family.tuantuantv.vision.PalmFistCursorController

data class MagicMirrorUi(
    val container: FrameLayout,
    val preview: PreviewView,
    val statusBadge: TextView
)

/**
 * V10.0 全场景统一 2D 隔空猫爪会话引擎：
 * - 统一构造 Mali-G52 零黑屏魔法小镜子（严禁对 PreviewView 设置 clipToOutline=true）与 Z=24dp 猫爪层；
 * - 统一管理 HandGestureEngine 生命周期、手势舒适度预设、32dp 柔和磁吸牵引、焦点跟随与握拳涟漪点击！
 */
class Hand2DCursorSession(
    private val activity: AppCompatActivity,
    private val app: TuantuanApp,
    private val mirrorUi: MagicMirrorUi,
    private val overlay: HomeHandOverlayView,
    private val targetsProvider: () -> List<MagneticTarget>,
    private val magnetPadDp: Float = 54f,
    private val idleAimHint: String = "稳停自动选 · 握拳秒选",
    private val onEdgeFlip: ((delta: Int) -> Unit)? = null,
    private val onRawFrame: ((frame: HandFrameResult, nowMs: Long) -> Unit)? = null,
    private val onAfterFrame: ((visible: Boolean, phase: HandCursorPhase, normX: Float, normY: Float, hit: MagneticHit?, nowMs: Long) -> Unit)? = null
) : HandGestureEngine.Listener {

    private val handEngine = HandGestureEngine(activity).apply { setListener(this@Hand2DCursorSession) }
    private val palmFist2D = PalmFistCursorController(free2DMode = true)
    private var lastHoveredView: View? = null
    @Volatile
    private var lastHoveredKey: String? = null
    private var edgeHoverDir: Int = 0
    private var edgeHoverStartMs: Long = 0L
    private var lastEdgeFlipMs: Long = 0L

    fun onResume() {
        val poseOnly = com.family.tuantuantv.vision.MediaPipeModelPool.gestureImageModel == null
        palmFist2D.applyRemoteFreeSettings(
            app.config.gesturePreset,
            app.config.dwellClickEnabled,
            app.config.dwellConfirmMs,
            poseOnly = poseOnly
        )
        palmFist2D.reset(SystemClock.uptimeMillis())
        overlay.minimalMode = true
        overlay.engageProgress = 0f
        overlay.updateCursor(false, 0.5f, 0.5f, false, 0f, null, null)
        lastHoveredView = null
        lastHoveredKey = null
        edgeHoverDir = 0
        edgeHoverStartMs = 0L
        val camOk = ContextCompat.checkSelfPermission(activity, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        if (camOk && app.config.gestureControlEnabled) {
            mirrorUi.container.visibility = View.VISIBLE
            handEngine.start(activity, mirrorUi.preview, presenceOnly = false)
        } else if (camOk && app.config.cloudAsrPresenceGateEnabled) {
            mirrorUi.container.visibility = View.GONE
            handEngine.start(activity, null, presenceOnly = true)
        } else {
            mirrorUi.container.visibility = View.GONE
            handEngine.stop()
        }
    }

    fun onPause() {
        handEngine.stop()
    }

    fun onDestroy() {
        handEngine.release()
    }

    fun clearHoverState() {
        lastHoveredView = null
    }

    override fun onHandFrame(frame: HandFrameResult) {
        val now = SystemClock.uptimeMillis()
        val st = palmFist2D.update(frame.hands, app.config.mirrorCamera, now, lastHoveredKey)
        val topH = frame.hands.firstOrNull()
        val scrName = activity.javaClass.simpleName
        app.monitor.recordVisionFrame(
            screen = scrName,
            inferMs = frame.inferenceMs,
            validPoseCount = frame.poseCount,
            rawPoseCount = frame.rawPoseCount,
            handVerified = topH?.handVerified == true,
            pawVisible = st.visible
        )
        if (st.justEngaged) {
            app.monitor.recordGestureEvent(
                "PAW_ENGAGED",
                scrName,
                mapOf(
                    "handVerified" to (topH?.handVerified ?: false),
                    "gesture" to (topH?.cannedGesture ?: "none"),
                    "childMode" to (topH?.isChildProfile ?: false)
                )
            )
        }
        if (st.ghostDismissed) {
            app.monitor.recordGestureEvent("PAW_GHOST_DISMISS", scrName)
        }
        // V15.1~V16.0 全页面实时同步视觉在场门控，确保进入绘本馆/闪卡/运动馆/思维屋后免唤醒对话依然丝滑生效！
        app.voiceAssistant.updateVisualPresence(
            personVisible = frame.poseCount > 0 || frame.hands.isNotEmpty(),
            childVisible = topH?.isChildProfile == true
        )
        app.lastHandDiag = mapOf(
            "screen" to activity.javaClass.simpleName,
            "delegate" to frame.delegateName,
            "inferMs" to frame.inferenceMs,
            "poseCount" to frame.poseCount,
            "roiRan" to frame.roiRan,
            "handCount" to frame.hands.size,
            "topGesture" to (topH?.cannedGesture ?: "none"),
            "handVerified" to (topH?.handVerified ?: false),
            "curledFingers" to (topH?.curledFingerCount ?: 0),
            "childMode" to (topH?.isChildProfile ?: false),
            "reachY" to if (topH != null) "%.2f..%.2f".format(topH.reachTopY, topH.reachBottomY) else "-",
            "phase" to st.phase.name,
            "dwell" to "%.2f".format(st.dwellProgress),
            "visible" to st.visible
        )
        activity.runOnUiThread {
            if (activity.isFinishing) return@runOnUiThread
            onRawFrame?.invoke(frame, now)
            // V34.0 弹出弹窗/对话框失去窗口焦点时暂停猫爪与点击，杜绝隔空点穿弹窗背后的按钮
            if (!app.config.gestureControlEnabled || !activity.hasWindowFocus()) {
                overlay.engageProgress = 0f
                overlay.updateCursor(false, 0.5f, 0.5f, false, 0f, null, null)
                lastHoveredKey = null
                onAfterFrame?.invoke(false, HandCursorPhase.IDLE, 0.5f, 0.5f, null, now)
                return@runOnUiThread
            }

            overlay.engageProgress = if (!st.visible) st.engageProgress else 0f

            val poseModelReady = com.family.tuantuantv.vision.MediaPipeModelPool.poseImageModel != null
            val gestureModelReady = com.family.tuantuantv.vision.MediaPipeModelPool.gestureImageModel != null
            mirrorUi.statusBadge.text = when {
                !poseModelReady && !gestureModelReady -> "已切语音/遥控"
                st.phase == HandCursorPhase.IDLE && st.engageProgress > 0.15f -> "猫爪现身中…"
                st.phase == HandCursorPhase.IDLE && st.handSeen -> "稳举出猫爪"
                st.phase == HandCursorPhase.IDLE -> "举手出猫爪"
                st.dwellProgress > 0.15f -> "稳住打开…"
                st.phase == HandCursorPhase.GRABBING_FIST -> "✊ 确认中"
                st.phase == HandCursorPhase.AIMING_PALM -> if (!gestureModelReady) "移好稳停" else "移好稳停"
                else -> "已打开！"
            }

            if (st.justEngaged) app.voicePlayer.playMarimba()
            if (!st.visible) {
                overlay.updateCursor(false, st.normX, st.normY, false, 0f, null, null)
                lastHoveredView = null
                lastHoveredKey = null
                edgeHoverDir = 0
                onAfterFrame?.invoke(false, st.phase, st.normX, st.normY, null, now)
                return@runOnUiThread
            }

            val hit = MagneticTargetFinder.findNearestWithPull(
                targetsProvider(),
                overlay.width,
                overlay.height,
                st.normX,
                st.normY,
                DesignTokens.dpF(activity, magnetPadDp),
                overlayView = overlay
            )
            // V34.0 使用 View 唯一身份键防止同名按钮串用 Dwell 进度
            lastHoveredKey = hit?.target?.view?.let { System.identityHashCode(it).toString() }

            // 左右屏幕边缘悬停 0.65s 自动翻页（仅当未命中任何按钮/卡片时触发，防止误翻页！）
            if (onEdgeFlip != null && hit == null && now - lastEdgeFlipMs >= 1200L) {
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
                        onEdgeFlip.invoke(dir)
                    }
                } else {
                    edgeHoverDir = 0
                }
            } else {
                edgeHoverDir = 0
            }

            val drawX = hit?.pullNormX ?: st.normX
            val drawY = hit?.pullNormY ?: st.normY
            val isFist = st.phase == HandCursorPhase.GRABBING_FIST || st.phase == HandCursorPhase.GRAB_TRIGGERED
            val ringProgress = maxOf(st.fistProgress, st.dwellProgress)
            overlay.updateCursor(true, drawX, drawY, isFist, ringProgress, null, null)

            if (st.phase == HandCursorPhase.AIMING_PALM && hit != null && hit.target.view != lastHoveredView) {
                lastHoveredView = hit.target.view
                hit.target.view.requestFocus()
                app.voicePlayer.playMarimba()
            } else if (hit == null) {
                lastHoveredView = null
            }
            if (st.grabTriggered && hit != null) {
                val lockedView = hit.target.view
                app.monitor.recordGestureEvent(
                    "PAW_CONFIRMED",
                    activity.javaClass.simpleName,
                    mapOf("mode" to if (st.dwellProgress >= 0.99f) "dwell" else "fist", "target" to hit.target.label)
                )
                overlay.triggerGrabBurst(drawX, drawY)
                lockedView.performClick()
            }
            onAfterFrame?.invoke(true, st.phase, drawX, drawY, hit, now)
        }
    }

    override fun onHandStatus(available: Boolean, message: String) {
        if (!available) activity.runOnUiThread { mirrorUi.container.visibility = View.GONE }
    }

    companion object {
        /** 构造防黑屏水彩魔法小镜子组件（严禁对 PreviewView 设置 clipToOutline=true） */
        fun createMagicMirror(context: Context, mirrorCamera: Boolean, idleText: String = "挥手唤猫爪"): MagicMirrorUi {
            val container = FrameLayout(context).apply {
                background = DesignTokens.makeParchmentCard(context, true, DesignTokens.WOOD_BORDER, 14f)
                val pad = DesignTokens.dp(context, 3f)
                setPadding(pad, pad, pad, pad)
                elevation = 6f
            }
            val preview = PreviewView(context).apply {
                implementationMode = PreviewView.ImplementationMode.COMPATIBLE
                scaleType = PreviewView.ScaleType.FILL_CENTER
                scaleX = if (mirrorCamera) -1f else 1f
            }
            container.addView(preview, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
            ))
            val badge = TextView(context).apply {
                text = idleText
                textSize = 10f
                setTextColor(Color.WHITE)
                paint.isFakeBoldText = true
                background = DesignTokens.makePill(context, Color.parseColor("#B0423125"))
                setPadding(DesignTokens.dp(context, 6f), DesignTokens.dp(context, 1f), DesignTokens.dp(context, 6f), DesignTokens.dp(context, 1f))
            }
            container.addView(badge, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
            ).apply { bottomMargin = DesignTokens.dp(context, 2f) })
            return MagicMirrorUi(container, preview, badge)
        }

        /** 构造高 Z 轴统一猫爪光标叠加层（永不被卡片遮挡） */
        fun createOverlay(context: Context): HomeHandOverlayView = HomeHandOverlayView(context).apply {
            isFocusable = false
            isClickable = false
            val z = DesignTokens.dp(context, 24f).toFloat()
            elevation = z
            translationZ = z
        }
    }
}
