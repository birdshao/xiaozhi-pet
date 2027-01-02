package com.family.tuantuantv.vision

import kotlin.math.abs
import kotlin.math.hypot

enum class HandCursorPhase {
    IDLE,          // 未挥手唤醒，屏幕无光标，0% 误触发
    AIMING_PALM,   // 已挥手唤出猫爪，丝滑跟手移动，绝不自动点击！
    GRABBING_FIST, // 正在明确握拳确认中（漏桶抗闪烁防抖 + 坐标冻结）
    GRAB_TRIGGERED // 已明确握拳选中！
}

data class PalmFistCursorOutput(
    val phase: HandCursorPhase = HandCursorPhase.IDLE,
    val visible: Boolean = false,
    val normX: Float = 0.5f,
    val normY: Float = 0.72f,
    val hoveredCardIndex: Int = -1,
    val fistProgress: Float = 0f,
    /** V16.0 悬停自动确认进度 (0..1) */
    val dwellProgress: Float = 0f,
    /** V16.0 稳举张掌唤醒进度 (0..1) */
    val engageProgress: Float = 0f,
    val confirmedCardIndex: Int = -1,
    /** 2D 自由光标模式下，握拳或悬停确认瞬间触发一次 true */
    val grabTriggered: Boolean = false,
    /** 是否在本次刚从 IDLE 唤醒 */
    val justEngaged: Boolean = false,
    /** 挥手打招呼唤醒进度：0=未挥手，0.5=已检测到第一下挥动，1.0=已唤醒 */
    val waveProgress: Float = 0f,
    /** 当前帧是否在有效区内看到了手掌 */
    val handSeen: Boolean = false,
    /** V16.2 是否因静止超过 1.8s 且未检出真手关键点而触发幽灵自动熄灭（供自我监控统计） */
    val ghostDismissed: Boolean = false
)

/**
 * V3.4 身高自适应 + 精准防抖抗闪烁「挥手唤醒 (👋) → 移动猫爪 → 握拳确认 (✊) → 放手即隐」状态机：
 * 1. 身高全自适应映射：使用 DetectedHand 提供的个人骨架互动盒（reachLeftX..reachRightX, reachTopY..reachBottomY），
 *    95cm 3 岁小朋友与 180cm 家长都能不踮脚轻松够到绘本馆最顶排与底栏全部 4 卡，垂手低于本人胸口即隐藏；
 * 2. 速度自适应防抖滤波 + 卡片边缘磁吸滞回（3.5%）：悬停时稳如磐石不抖动，快速移动时秒速跟手；
 * 3. 漏桶抗闪烁握拳累积器：单帧识别掉帧不粗暴清零，同时只有明确神经网络握拳才累积，彻底告别误触与连点！
 */
class PalmFistCursorController(
    private val cardCount: Int = 4,
    private val free2DMode: Boolean = false,
    private var waveSpanX: Float = 0.042f,
    private val waveWindowMs: Long = 1400L,
    private var fistConfirmMs: Long = 250L,
    private val dropDismissMs: Long = 260L,
    private val lostHandGraceMs: Long = 520L,
    private val postGrabCooldownMs: Long = 1000L,
    var steadyPalmEngageEnabled: Boolean = false,
    var steadyPalmEngageMs: Long = 400L,
    var dwellClickEnabled: Boolean = false,
    var dwellConfirmMs: Long = 850L,
    var crossPageContinuityEnabled: Boolean = false,
    var poseOnlyMode: Boolean = false
) {
    private var activePreset: String = "standard"

    /** V6.0 动态切换客厅手势舒适度预设（宝宝轻松档 / 标准档 / 防误触严苛档） */
    fun applyPreset(preset: String) {
        activePreset = preset
        when (preset) {
            "child_easy" -> {
                waveSpanX = 0.030f
                fistConfirmMs = 150L
            }
            "strict" -> {
                waveSpanX = 0.056f
                fistConfirmMs = 300L
            }
            else -> {
                waveSpanX = 0.038f
                fistConfirmMs = 175L
            }
        }
    }

    /** V16.0/V34.0 一键应用免遥控器丝滑交互配置（纯骨骼模式自动开启悬停点击 950ms） */
    fun applyRemoteFreeSettings(preset: String, dwellEnabled: Boolean, dwellMs: Int, poseOnly: Boolean = false) {
        applyPreset(preset)
        poseOnlyMode = poseOnly
        steadyPalmEngageEnabled = (preset != "strict")
        steadyPalmEngageMs = if (preset == "child_easy") 340L else 420L
        dwellClickEnabled = if (poseOnly) true else dwellEnabled
        dwellConfirmMs = if (poseOnly && !dwellEnabled) 950L else dwellMs.toLong().coerceIn(550L, 1800L)
        crossPageContinuityEnabled = true
    }

    private var engaged = false
    private var waveAnchorX = -1f
    private var waveDirection = 0
    private var waveReversals = 0
    private var lastWaveStepMs = -1L
    private var steadyPalmAccumMs = 0L

    private var fistAccumMs = 0L
    private var dwellAccumMs = 0L
    private var dwellTargetKey: String? = null
    private var requireLeaveAfterDwellKey: String? = null
    private var lastUpdateMs = -1L
    private var lowHandSinceMs = -1L
    private var lastHandSeenMs = -1L
    private var lastHandVerifiedMs = -1L
    private var cooldownUntilMs = 0L
    private var requireReopenAfterGrab = false

    private var lockedPalmX = 0.5f
    private var lockedPalmY = 0.5f
    private var prevPalmX = -1f
    private var prevPalmY = -1f
    private var smoothCursorX = 0.5f
    private var smoothCursorY = 0.72f
    private var smoothVelX = 0f
    private var smoothVelY = 0f
    private var currentHoveredCard = -1
    private var frozenCardOnFist = -1

    fun reset(nowMs: Long = 0L) {
        engaged = false
        resetWaveState()
        steadyPalmAccumMs = 0L
        fistAccumMs = 0L
        dwellAccumMs = 0L
        dwellTargetKey = null
        requireLeaveAfterDwellKey = null
        lastUpdateMs = -1L
        lowHandSinceMs = -1L
        lastHandSeenMs = -1L
        lastHandVerifiedMs = -1L
        prevPalmX = -1f
        prevPalmY = -1f
        smoothVelX = 0f
        smoothVelY = 0f
        cooldownUntilMs = nowMs + 450L
        requireReopenAfterGrab = false
        currentHoveredCard = -1
        frozenCardOnFist = -1
    }

    private fun resetWaveState() {
        waveAnchorX = -1f
        waveDirection = 0
        waveReversals = 0
        lastWaveStepMs = -1L
    }

    fun update(
        hands: List<DetectedHand>,
        mirrorX: Boolean,
        nowMs: Long,
        hoveredTargetId: String? = null
    ): PalmFistCursorOutput {
        val dt = if (lastUpdateMs >= 0L) (nowMs - lastUpdateMs).coerceIn(16L, 250L) else 50L
        lastUpdateMs = nowMs

        val chosen = selectPrimaryHand(hands)

        if (chosen == null) {
            if (lastWaveStepMs >= 0L && nowMs - lastWaveStepMs > waveWindowMs) {
                resetWaveState()
            }
            steadyPalmAccumMs = 0L
            fistAccumMs = (fistAccumMs - dt).coerceAtLeast(0L)
            dwellAccumMs = (dwellAccumMs - dt * 2).coerceAtLeast(0L)
            lowHandSinceMs = -1L
            prevPalmX = -1f
            prevPalmY = -1f
            if (engaged && lastHandSeenMs >= 0L && nowMs - lastHandSeenMs <= lostHandGraceMs) {
                return PalmFistCursorOutput(
                    phase = HandCursorPhase.AIMING_PALM,
                    visible = true,
                    normX = smoothCursorX,
                    normY = smoothCursorY,
                    hoveredCardIndex = if (free2DMode) -1 else currentHoveredCard.coerceIn(0, cardCount - 1),
                    waveProgress = 1f,
                    handSeen = false
                )
            }
            engaged = false
            requireReopenAfterGrab = false
            frozenCardOnFist = -1
            val wp = if (waveReversals >= 1) 0.5f else 0f
            return PalmFistCursorOutput(phase = HandCursorPhase.IDLE, visible = false, waveProgress = wp, handSeen = false)
        }

        val handSpeed = if (prevPalmX >= 0f) {
            hypot(chosen.palmCenterX - prevPalmX, chosen.palmCenterY - prevPalmY)
        } else 0f
        prevPalmX = chosen.palmCenterX
        prevPalmY = chosen.palmCenterY
        lastHandSeenMs = nowMs
        if (chosen.handVerified) lastHandVerifiedMs = nowMs
        lockedPalmX = chosen.palmCenterX
        lockedPalmY = chosen.palmCenterY

        val rawScreenX = if (mirrorX) 1f - chosen.palmCenterX else chosen.palmCenterX
        val presetWaveFactor = when (activePreset) {
            "child_easy" -> 0.72f
            "strict" -> 1.25f
            else -> 1.0f
        }
        val personalWaveSpan = if (chosen.hasBodyReachBox) {
            ((chosen.reachRightX - chosen.reachLeftX) * 0.10f * presetWaveFactor).coerceIn(0.022f, 0.060f)
        } else waveSpanX

        var justEngagedNow = false

        // 1. 未唤醒：跨页 6s 接力 OR 轻挥 OR 张掌稳举 0.40s 自然唤出猫爪！
        if (!engaged) {
            if (!chosen.isRaisedInZone || chosen.isClosedFist) {
                steadyPalmAccumMs = 0L
                if (lastWaveStepMs >= 0L && nowMs - lastWaveStepMs > waveWindowMs) {
                    resetWaveState()
                }
                return PalmFistCursorOutput(phase = HandCursorPhase.IDLE, visible = false, waveProgress = 0f, handSeen = false)
            }
            // V16.2 跨页面 6 秒手势热度接力：切页后必须真手关键点确认才无缝接力，杜绝空沙发继承幽灵猫爪！
            val continuityHot = crossPageContinuityEnabled &&
                chosen.handVerified &&
                lastGlobalEngagedMs > 0L &&
                nowMs >= lastGlobalEngagedMs &&
                (nowMs - lastGlobalEngagedMs <= CROSS_PAGE_CONTINUITY_MS)
            if (continuityHot) {
                engaged = true
                justEngagedNow = true
                lastGlobalEngagedMs = nowMs
                requireReopenAfterGrab = false
                fistAccumMs = 0L
                dwellAccumMs = 0L
                steadyPalmAccumMs = 0L
                lowHandSinceMs = -1L
                resetWaveState()
                smoothCursorX = mapHorizontal(chosen, mirrorX)
                smoothCursorY = mapVertical(chosen)
                currentHoveredCard = cardIndexWithHysteresis(smoothCursorX, -1)
            } else {
                if (lastWaveStepMs >= 0L && nowMs - lastWaveStepMs > waveWindowMs) {
                    resetWaveState()
                }
                // 路径 A：经确认（真手 21 点或纯骨骼连续 >=3 帧有效）为「张开手掌」且稳举 0.34~0.42s 唤醒
                if (steadyPalmEngageEnabled && chosen.handVerified && chosen.isOpenPalm && handSpeed < 0.045f && chosen.handSize >= 0.018f) {
                    steadyPalmAccumMs += dt
                } else {
                    steadyPalmAccumMs = (steadyPalmAccumMs - (dt * 0.5f).toLong()).coerceAtLeast(0L)
                }

                // 路径 B：轻挥唤醒
                if (waveAnchorX < 0f) {
                    waveAnchorX = rawScreenX
                    lastWaveStepMs = nowMs
                } else {
                    val dx = rawScreenX - waveAnchorX
                    if (abs(dx) >= personalWaveSpan) {
                        val dir = if (dx > 0f) 1 else -1
                        if (waveDirection == 0) {
                            waveDirection = dir
                            waveReversals = 1
                            waveAnchorX = rawScreenX
                            lastWaveStepMs = nowMs
                        } else if (dir != waveDirection) {
                            waveDirection = dir
                            waveReversals++
                            waveAnchorX = rawScreenX
                            lastWaveStepMs = nowMs
                        } else {
                            waveAnchorX = rawScreenX
                            lastWaveStepMs = nowMs
                        }
                    } else if (waveDirection != 0) {
                        if ((waveDirection > 0 && rawScreenX > waveAnchorX) || (waveDirection < 0 && rawScreenX < waveAnchorX)) {
                            waveAnchorX = rawScreenX
                        }
                    }
                }

                val steadyReady = steadyPalmEngageEnabled && steadyPalmAccumMs >= steadyPalmEngageMs
                // V16.3 路径 B（挥手唤醒）同样要求近期经 21 点真手神经网络确认，彻底杜绝走动/假骨架晃动误唤幽灵猫爪！
                val waveHandVerified = chosen.handVerified || (lastHandVerifiedMs >= 0L && nowMs - lastHandVerifiedMs <= 500L)
                if ((waveReversals >= 2 && waveHandVerified) || steadyReady) {
                    engaged = true
                    justEngagedNow = true
                    lastGlobalEngagedMs = nowMs
                    requireReopenAfterGrab = false
                    fistAccumMs = 0L
                    dwellAccumMs = 0L
                    steadyPalmAccumMs = 0L
                    lowHandSinceMs = -1L
                    resetWaveState()
                    smoothCursorX = mapHorizontal(chosen, mirrorX)
                    smoothCursorY = mapVertical(chosen)
                    currentHoveredCard = cardIndexWithHysteresis(smoothCursorX, -1)
                } else {
                    val wp = if (waveReversals >= 1) 0.5f else 0f
                    val ep = if (steadyPalmEngageEnabled) (steadyPalmAccumMs.toFloat() / steadyPalmEngageMs).coerceIn(0f, 1f) else 0f
                    return PalmFistCursorOutput(
                        phase = HandCursorPhase.IDLE,
                        visible = false,
                        engageProgress = ep,
                        waveProgress = wp,
                        handSeen = true
                    )
                }
            }
        } else {
            lastGlobalEngagedMs = nowMs
        }

        // 2. 已唤醒但手自然放下（纯骨骼模式下稳举悬停不因静止误判幽灵）
        val ghostStationary = !poseOnlyMode && handSpeed < 0.032f && (lastHandVerifiedMs < 0L || nowMs - lastHandVerifiedMs > 1800L)
        val dropped = if (chosen.hasBodyReachBox) !chosen.poseRaised else (chosen.palmCenterY > 0.82f)
        if (dropped || ghostStationary) {
            if (lowHandSinceMs < 0L) lowHandSinceMs = nowMs
            if (ghostStationary || nowMs - lowHandSinceMs >= dropDismissMs) {
                engaged = false
                requireReopenAfterGrab = false
                fistAccumMs = 0L
                dwellAccumMs = 0L
                frozenCardOnFist = -1
                currentHoveredCard = -1
                resetWaveState()
                return PalmFistCursorOutput(
                    phase = HandCursorPhase.IDLE,
                    visible = false,
                    waveProgress = 0f,
                    handSeen = false,
                    ghostDismissed = ghostStationary
                )
            }
        } else {
            lowHandSinceMs = -1L
        }

        // 3. 防连点锁：刚握拳确认完，需松开拳头且过了冷却期才允许再次点击
        if (requireReopenAfterGrab) {
            if (!chosen.isClosedFist && nowMs >= cooldownUntilMs) {
                requireReopenAfterGrab = false
                fistAccumMs = 0L
            } else {
                return PalmFistCursorOutput(
                    phase = HandCursorPhase.GRAB_TRIGGERED,
                    visible = true,
                    normX = smoothCursorX,
                    normY = smoothCursorY,
                    hoveredCardIndex = if (free2DMode) -1 else frozenCardOnFist.coerceIn(0, cardCount - 1),
                    fistProgress = 1f,
                    waveProgress = 1f,
                    handSeen = true
                )
            }
        }

        // 4. 漏桶抗闪烁握拳确认（✊）：单帧漏检不归零，握拳瞬间冻结光标坐标防止收指滑偏！
        val isFistNow = chosen.isClosedFist && nowMs >= cooldownUntilMs && (fistAccumMs > 0L || handSpeed < 0.055f)
        if (isFistNow) {
            if (fistAccumMs == 0L) {
                frozenCardOnFist = if (free2DMode) -1 else currentHoveredCard.coerceIn(0, cardCount - 1)
            }
            fistAccumMs += dt
        } else if (chosen.isOpenPalm) {
            fistAccumMs = 0L
            frozenCardOnFist = -1
        } else {
            // 非明确张掌（例如识别器单帧抖动成 None）：缓降不瞬清
            fistAccumMs = (fistAccumMs - (dt * 0.55f).toLong()).coerceAtLeast(0L)
            if (fistAccumMs == 0L) frozenCardOnFist = -1
        }

        if (fistAccumMs >= fistConfirmMs) {
            val confirmed = if (free2DMode) -1 else frozenCardOnFist.coerceIn(0, cardCount - 1)
            fistAccumMs = 0L
            cooldownUntilMs = nowMs + postGrabCooldownMs
            requireReopenAfterGrab = true
            return PalmFistCursorOutput(
                phase = HandCursorPhase.GRAB_TRIGGERED,
                visible = true,
                normX = smoothCursorX,
                normY = smoothCursorY,
                hoveredCardIndex = confirmed,
                fistProgress = 1f,
                confirmedCardIndex = confirmed,
                grabTriggered = true,
                waveProgress = 1f,
                handSeen = true
            )
        }

        if (fistAccumMs >= 45L) {
            dwellAccumMs = 0L
            dwellTargetKey = null
            val prog = (fistAccumMs.toFloat() / fistConfirmMs).coerceIn(0f, 1f)
            return PalmFistCursorOutput(
                phase = HandCursorPhase.GRABBING_FIST,
                visible = true,
                normX = smoothCursorX,
                normY = smoothCursorY,
                hoveredCardIndex = if (free2DMode) -1 else frozenCardOnFist.coerceIn(0, cardCount - 1),
                fistProgress = prog,
                waveProgress = 1f,
                handSeen = true
            )
        }

        // 5. V16.0 1-Euro 自适应速度低通滤波（慢速对准稳如磐石、快速跨屏零拖尾！）
        val targetX = mapHorizontal(chosen, mirrorX)
        val targetY = mapVertical(chosen)
        val dtSec = (dt / 1000f).coerceIn(0.016f, 0.25f)
        val rawVelX = (targetX - smoothCursorX) / dtSec
        val rawVelY = (targetY - smoothCursorY) / dtSec
        smoothVelX += (rawVelX - smoothVelX) * 0.35f
        smoothVelY += (rawVelY - smoothVelY) * 0.35f
        val speedNorm = hypot(smoothVelX, smoothVelY)
        val dist = hypot(targetX - smoothCursorX, targetY - smoothCursorY)
        if (dist > 0.004f) {
            // V34.0 更跟手的 1-Euro 响应（移除三层 EMA 叠加拖尾）
            val adaptiveAlpha = (0.22f + speedNorm * 0.55f).coerceIn(0.22f, 0.82f)
            smoothCursorX += (targetX - smoothCursorX) * adaptiveAlpha
            smoothCursorY += (targetY - smoothCursorY) * adaptiveAlpha
        }
        if (!free2DMode) {
            currentHoveredCard = cardIndexWithHysteresis(smoothCursorX, currentHoveredCard)
        }

        // 6. V16.0 悬停自动确认（Dwell-to-Click）：稳停在同一目标 0.85s 自动点击，3岁宝宝和老人零握拳门槛！
        val effectiveTargetKey = if (free2DMode) hoveredTargetId else {
            if (currentHoveredCard in 0 until cardCount) "card_$currentHoveredCard" else null
        }
        if (requireLeaveAfterDwellKey != null && effectiveTargetKey != requireLeaveAfterDwellKey) {
            requireLeaveAfterDwellKey = null
        }
        val dwellProg: Float
        val recentRealHand = chosen.handVerified || (lastHandVerifiedMs >= 0L && nowMs - lastHandVerifiedMs <= 650L)
        if (dwellClickEnabled &&
            recentRealHand &&
            effectiveTargetKey != null &&
            effectiveTargetKey != requireLeaveAfterDwellKey &&
            nowMs >= cooldownUntilMs &&
            handSpeed < 0.042f
        ) {
            if (dwellTargetKey == effectiveTargetKey) {
                dwellAccumMs += dt
            } else {
                dwellTargetKey = effectiveTargetKey
                dwellAccumMs = dt
            }
            dwellProg = (dwellAccumMs.toFloat() / dwellConfirmMs).coerceIn(0f, 1f)
            if (dwellAccumMs >= dwellConfirmMs) {
                val confirmed = if (free2DMode) -1 else currentHoveredCard.coerceIn(0, cardCount - 1)
                dwellAccumMs = 0L
                requireLeaveAfterDwellKey = effectiveTargetKey
                cooldownUntilMs = nowMs + postGrabCooldownMs
                return PalmFistCursorOutput(
                    phase = HandCursorPhase.GRAB_TRIGGERED,
                    visible = true,
                    normX = smoothCursorX,
                    normY = smoothCursorY,
                    hoveredCardIndex = confirmed,
                    fistProgress = 1f,
                    dwellProgress = 1f,
                    confirmedCardIndex = confirmed,
                    grabTriggered = true,
                    waveProgress = 1f,
                    handSeen = true
                )
            }
        } else {
            dwellAccumMs = (dwellAccumMs - dt * 2).coerceAtLeast(0L)
            if (dwellAccumMs == 0L) dwellTargetKey = null
            dwellProg = if (dwellConfirmMs > 0L) (dwellAccumMs.toFloat() / dwellConfirmMs).coerceIn(0f, 1f) else 0f
        }

        return PalmFistCursorOutput(
            phase = HandCursorPhase.AIMING_PALM,
            visible = true,
            normX = smoothCursorX,
            normY = smoothCursorY,
            hoveredCardIndex = if (free2DMode) -1 else currentHoveredCard.coerceIn(0, cardCount - 1),
            fistProgress = 0f,
            dwellProgress = dwellProg,
            confirmedCardIndex = -1,
            justEngaged = justEngagedNow,
            waveProgress = 1f,
            handSeen = true
        )
    }

    private fun selectPrimaryHand(hands: List<DetectedHand>): DetectedHand? {
        if (hands.isEmpty()) return null
        if (hands.size == 1) return hands.first()
        if (engaged) {
            val nearest = hands.minByOrNull { hypot(it.palmCenterX - lockedPalmX, it.palmCenterY - lockedPalmY) }
            if (nearest != null && hypot(nearest.palmCenterX - lockedPalmX, nearest.palmCenterY - lockedPalmY) < 0.30f) {
                return nearest
            }
        }
        return hands.maxByOrNull { (if (it.isRaisedInZone) 2.0f else 0f) + (if (it.poseRaised) 1.0f else 0f) }
    }

    /** 个人臂展自适应水平映射：无论站在客厅左中右，或 95cm 小朋友臂展偏窄，均可轻松扫遍全屏 4 卡！ */
    private fun mapHorizontal(hand: DetectedHand, mirrorX: Boolean): Float {
        val rawScreenX = if (mirrorX) 1f - hand.palmCenterX else hand.palmCenterX
        if (hand.hasBodyReachBox) {
            val left = if (mirrorX) 1f - hand.reachRightX else hand.reachLeftX
            val right = if (mirrorX) 1f - hand.reachLeftX else hand.reachRightX
            val span = (right - left).coerceAtLeast(0.18f)
            return ((rawScreenX - left) / span).coerceIn(0.04f, 0.96f)
        }
        return ((rawScreenX - 0.16f) / 0.68f).coerceIn(0.04f, 0.96f)
    }

    /** 个人身高自适应垂直映射：95cm 小朋友举到自己额头即到屏幕最顶端，放低到自己胸前即到底端！ */
    private fun mapVertical(hand: DetectedHand): Float {
        if (hand.hasBodyReachBox) {
            val spanY = (hand.reachBottomY - hand.reachTopY).coerceAtLeast(0.14f)
            val relY = ((hand.palmCenterY - hand.reachTopY) / spanY).coerceIn(0f, 1f)
            return if (free2DMode) {
                (0.05f + relY * 0.90f).coerceIn(0.05f, 0.95f)
            } else {
                (0.60f + relY * 0.26f).coerceIn(0.58f, 0.86f)
            }
        }
        return if (free2DMode) {
            ((hand.palmCenterY - 0.14f) / 0.56f).coerceIn(0.05f, 0.95f)
        } else {
            (0.66f + (hand.palmCenterY - 0.25f) * 0.38f).coerceIn(0.58f, 0.86f)
        }
    }

    /** 卡片边缘 3.5% 磁吸滞回，彻底杜绝光标停在两张卡交界处来回乱跳 */
    private fun cardIndexWithHysteresis(cursorX: Float, prevIdx: Int): Int {
        val raw = (cursorX * cardCount).toInt().coerceIn(0, cardCount - 1)
        if (prevIdx !in 0 until cardCount || raw == prevIdx) return raw
        val cardW = 1f / cardCount
        val hysteresis = 0.035f
        val leftBound = prevIdx * cardW - hysteresis
        val rightBound = (prevIdx + 1) * cardW + hysteresis
        return if (cursorX in leftBound..rightBound) prevIdx else raw
    }

    companion object {
        private const val CROSS_PAGE_CONTINUITY_MS = 6000L
        @Volatile
        internal var lastGlobalEngagedMs: Long = 0L

        fun resetGlobalContinuity() {
            lastGlobalEngagedMs = 0L
        }
    }
}
