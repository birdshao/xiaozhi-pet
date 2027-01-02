package com.family.tuantuantv.voice

import android.os.SystemClock
import java.util.concurrent.atomic.AtomicBoolean

enum class VoicePriority(val level: Int) {
    /** 最高优：护眼太近/退后安全、晚安退场，立即打断一切低优语音 */
    URGENT(4),
    /** 高优：唤醒回应、明确拍中双语词汇、喂食反馈、点名指令 */
    INTERACTIVE(3),
    /** 中优：游戏报到、黄灯数拍、主角离场呼唤、轻微晃动温柔纠偏、半程夸奖 */
    GAME_CUE(2),
    /** 低优：首次手势教学、书房欢迎、长时间空闲轻引导（严禁打断高优语音） */
    AMBIENT_HINT(1)
}

/**
 * V33.0 统一分级语音编排引擎（新增 alwaysInvokeOnDone 防死锁保证）：
 * - 4 级优先级调度：低优绝不打断正在播放的高优语音；高优可平滑接管低优提示；
 * - 按 key 冷却防刷屏 & 会话限次教学锁（oncePerSession）；
 * - 当 alwaysInvokeOnDone=true 时，即使语音因冷却/低优/打断/clearActive 而未能播完，
 *   仍保证恰好回调一次 onDone，彻底消除游戏与绘本状态机永久卡死！
 */
class VoiceOrchestrator(
    private val speakAction: (resId: Int, onDone: () -> Unit) -> Unit,
    private val clockMs: () -> Long = { SystemClock.uptimeMillis() }
) {
    private var currentPriority: VoicePriority? = null
    private var speakingUntilEstimateMs: Long = 0L
    private var pendingMandatoryDone: (() -> Unit)? = null
    private val lastSpokenByKey = mutableMapOf<String, Long>()
    private val spokenOnceKeys = mutableSetOf<String>()

    @Synchronized
    fun speak(
        resId: Int,
        priority: VoicePriority,
        cooldownKey: String? = null,
        cooldownMs: Long = 0L,
        oncePerSession: Boolean = false,
        alwaysInvokeOnDone: Boolean = false,
        onDone: (() -> Unit)? = null
    ): Boolean {
        val now = clockMs()

        // 1. 会话限次教学检查（教过一次后不再反复唠叨）
        if (oncePerSession && cooldownKey != null && cooldownKey in spokenOnceKeys) {
            if (alwaysInvokeOnDone) onDone?.invoke()
            return false
        }

        // 2. 同类提示冷却检查（防刷屏复读）
        if (cooldownKey != null && cooldownMs > 0L) {
            val prev = lastSpokenByKey[cooldownKey]
            if (prev != null && now - prev < cooldownMs) {
                if (alwaysInvokeOnDone) onDone?.invoke()
                return false
            }
        }

        // 3. 优先级抢占规则：正在播高优语音时，低优语音静默让位，绝不把正在说的话掐断！
        val activePrio = if (now < speakingUntilEstimateMs) currentPriority else null
        if (activePrio != null && priority.level < activePrio.level) {
            if (alwaysInvokeOnDone) onDone?.invoke()
            return false
        }
        // 同为 GAME_CUE 或 AMBIENT_HINT 时，不粗暴打断刚开口的同级句子
        if (activePrio != null && priority == activePrio && priority.level <= VoicePriority.GAME_CUE.level) {
            if (alwaysInvokeOnDone) onDone?.invoke()
            return false
        }

        // 抢占前释放上一个强制收尾回调，防止旧回合永久卡死
        val preemptedDone = pendingMandatoryDone
        pendingMandatoryDone = null

        if (cooldownKey != null) {
            lastSpokenByKey[cooldownKey] = now
            if (oncePerSession) spokenOnceKeys.add(cooldownKey)
        }

        val doneOnce = AtomicBoolean(false)
        val wrappedDone: () -> Unit = {
            if (doneOnce.compareAndSet(false, true)) {
                onDone?.invoke()
            }
        }

        currentPriority = priority
        // 兜底估计 6 秒上限，正常情况下 onDone 会立即释放占用状态
        speakingUntilEstimateMs = now + 6000L
        if (alwaysInvokeOnDone && onDone != null) {
            pendingMandatoryDone = wrappedDone
        }

        // 先回调被抢占的旧任务，避免锁重入顺序问题
        preemptedDone?.invoke()

        speakAction(resId) {
            synchronized(this@VoiceOrchestrator) {
                if (currentPriority == priority) {
                    currentPriority = null
                    speakingUntilEstimateMs = 0L
                }
                if (pendingMandatoryDone === wrappedDone) {
                    pendingMandatoryDone = null
                }
            }
            wrappedDone()
        }
        return true
    }

    @Synchronized
    fun clearActive() {
        currentPriority = null
        speakingUntilEstimateMs = 0L
        val old = pendingMandatoryDone
        pendingMandatoryDone = null
        old?.invoke()
    }

    @Synchronized
    fun resetSessionHints() {
        spokenOnceKeys.clear()
        lastSpokenByKey.clear()
        clearActive()
    }
}
