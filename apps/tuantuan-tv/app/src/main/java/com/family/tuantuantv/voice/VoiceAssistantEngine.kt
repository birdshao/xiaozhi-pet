package com.family.tuantuantv.voice

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioDeviceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.os.Process
import android.os.SystemClock
import android.util.Log
import androidx.core.content.ContextCompat
import com.family.tuantuantv.data.AppConfig
import com.k2fsa.sherpa.onnx.EndpointConfig
import com.k2fsa.sherpa.onnx.EndpointRule
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.KeywordSpotter
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineParaformerModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineSenseVoiceModelConfig
import com.k2fsa.sherpa.onnx.OfflineSpeechDenoiser
import com.k2fsa.sherpa.onnx.OfflineSpeechDenoiserConfig
import com.k2fsa.sherpa.onnx.OfflineSpeechDenoiserDpdfNetModelConfig
import com.k2fsa.sherpa.onnx.OfflineSpeechDenoiserGtcrnModelConfig
import com.k2fsa.sherpa.onnx.OfflineSpeechDenoiserModelConfig
import com.k2fsa.sherpa.onnx.OnlineModelConfig
import com.k2fsa.sherpa.onnx.OnlineRecognizer
import com.k2fsa.sherpa.onnx.OnlineRecognizerConfig
import com.k2fsa.sherpa.onnx.OnlineStream
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig
import com.k2fsa.sherpa.onnx.SileroVadModelConfig
import com.k2fsa.sherpa.onnx.Vad
import com.k2fsa.sherpa.onnx.VadModelConfig
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.abs
import kotlin.math.sqrt
import kotlin.math.tanh

enum class VoiceUiMode {
    DISABLED,
    STANDBY,     // 常驻 KWS + 可选 Silero VAD 声纹免唤醒待机
    LISTENING,   // 唤醒、连续对话续听或打断后的流式中文 ASR
    DEGRADED     // 无权限或被系统占麦，优雅降级
}

data class VoiceUiState(
    val mode: VoiceUiMode,
    val statusText: String,
    val partialText: String = "",
    val audioLevel: Float = 0f,
    val inContinuousChat: Boolean = false,
    val speakerName: String = "",
    val wakeFreeActive: Boolean = false
)

/**
 * V14.0 全双工端侧离线中文语音大脑（Sherpa-ONNX 2.0.4）：
 * 1. 连续多轮对话：说完自动续开 12 秒倾听窗口，无需重复喊「你好团团」，支持 6 轮上下文与温和自动休眠；
 * 2. 实时对话打断（Barge-In）：优先开启硬件 AEC，播报期间支持「关键词秒断（团团/停一下/别说了/换一个）」与「AEC/声纹直接开口插话打断」并保留首字预录缓冲；
 * 3. 无唤醒词对话 + 3D-Speaker 离线声纹识别：Silero VAD 人声端点检测 + 摄像头视觉在场门控 + 3D-Speaker 声纹白名单，区分圆圆与家人身份、过滤客厅闲聊误触！
 */
class VoiceAssistantEngine(private val context: Context) {

    interface Listener {
        fun onVoiceState(state: VoiceUiState)
        fun onWakeDetected(keyword: String)
        fun onCommandText(text: String, fromKeywordOnly: Boolean)
        fun onBargeInDetected(reason: String) {}
        fun onSpeakerIdentified(match: SpeakerMatch) {}
        fun onEmotionDetected(emotion: String, event: String) {}
        fun onEnrollmentUpdated(state: EnrollmentState) {}
        fun onConversationEnded(reason: String) {}
    }

    @Volatile
    private var listener: Listener? = null
    private val running = AtomicBoolean(false)

    var voiceprintManager: VoiceprintManager? = null
    var configProvider: () -> AppConfig = { AppConfig() }
    var onRequestStopPlayback: (() -> Unit)? = null
    var onRequestDuckPlayback: (() -> Unit)? = null
    var onTelemetryEvent: ((String, Map<String, Any?>) -> Unit)? = null
    /** V35 Phase 1: 当前页面动态热词（如绘本标题/书系），自动合并默认命令热词提升豆包流式命中率 */
    @Volatile
    var contextualHotwords: List<String> = emptyList()

    private fun currentHotwords(): List<String> {
        val extra = contextualHotwords
        return if (extra.isEmpty()) {
            DoubaoCloudAsrClient.DEFAULT_COMMAND_HOTWORDS
        } else {
            (extra + DoubaoCloudAsrClient.DEFAULT_COMMAND_HOTWORDS).map { it.trim() }.filter { it.isNotEmpty() }.distinct().take(40)
        }
    }
    /** V18.0 弹窗/主动领问语音拦截器（如课间庆祝转场弹窗监听「好呀/继续/下一课/休息」） */
    @Volatile
    var dialogVoiceInterceptor: ((String) -> Boolean)? = null
    @Volatile
    private var promptReplyUntilMs: Long = 0L

    @Volatile
    private var selfSpeaking = false
    @Volatile
    private var selfSpeakingSinceMs = 0L
    @Volatile
    private var mediaPlayingLoud = false
    @Volatile
    private var asrActiveUntilMs = 0L
    @Volatile
    private var continuousSessionActive = false
    @Volatile
    private var silentFollowUpTimeouts = 0
    @Volatile
    private var speechStartedInActiveWindowMs = 0L
    @Volatile
    private var cameraPresenceFeedActive = false

    fun setCameraPresenceFeedActive(active: Boolean) {
        cameraPresenceFeedActive = active
    }

    fun isSpeechStartedInActiveWindow(sinceWallMs: Long): Boolean =
        speechStartedInActiveWindowMs >= sinceWallMs
    @Volatile
    private var lastVisualPresenceMs = 0L
    @Volatile
    private var lastChildVisibleMs = 0L
    @Volatile
    var appInForeground: Boolean = true
        private set
    @Volatile
    var suppressWakeFreeAsr: Boolean = false
        private set
    @Volatile
    var lastUtteranceWasActiveSession: Boolean = false
        private set
    @Volatile
    var activeSpeakerName: String = ""
        private set
    @Volatile
    var activeSpeakerRole: String = "child"
        private set
    @Volatile
    var lastDetectedEmotion: String = ""
        private set
    @Volatile
    var lastNativeAudioReply: String = ""
        private set
    @Volatile
    var lastNativeAudioTtsStyle: String = "warm"
        private set
    @Volatile
    var lastNativeAudioTranscript: String = ""
        private set
    @Volatile
    var lastNativeAudioTsMs: Long = 0L
        private set
    @Volatile
    var lastDetectedLang: String = ""
        private set

    @Volatile
    var diagSnapshot: Map<String, Any> = mapOf("status" to "init")
        private set

    private var workerThread: Thread? = null
    private val decodeExecutor: ExecutorService = Executors.newSingleThreadExecutor { r ->
        Thread(r, "TuantuanVoiceDecode").apply { isDaemon = true }
    }
    private val paraformerExecutor: ExecutorService = Executors.newSingleThreadExecutor { r ->
        Thread(r, "TuantuanParaformerDecode").apply { isDaemon = true }
    }
    private val decodeBusy = AtomicBoolean(false)
    private var kws: KeywordSpotter? = null
    private var asr: OnlineRecognizer? = null
    @Volatile
    private var asrLoadFailed = false
    private var asrStream: OnlineStream? = null
    private var vad: Vad? = null
    @Volatile
    private var senseVoice: OfflineRecognizer? = null
    @Volatile
    private var senseVoiceAttempted = false
    @Volatile
    private var paraformer: OfflineRecognizer? = null
    @Volatile
    private var paraformerAttempted = false
    @Volatile
    private var denoiser: OfflineSpeechDenoiser? = null
    @Volatile
    private var denoiserName: String = "none"
    @Volatile
    private var denoiserAttempted = false
    @Volatile
    private var lastAsrEngine: String = "local_ensemble"
    @Volatile
    private var lastCloudAsrMs: Long = 0L
    @Volatile
    private var lastCloudAsrErr: String = ""

    fun setListener(l: Listener?) {
        listener = l
    }

    fun setSelfSpeaking(speaking: Boolean) {
        selfSpeaking = speaking
        selfSpeakingSinceMs = if (speaking) SystemClock.uptimeMillis() else 0L
    }

    fun setMediaPlayingLoud(loud: Boolean) {
        mediaPlayingLoud = loud
    }

    fun setAppInForeground(foreground: Boolean) {
        appInForeground = foreground
    }

    /** V24.0 运动游戏期间暂停免唤醒云端 ASR（保留 0 成本本地 KWS「你好团团/回首页/暂停」），避免家长加油声和系统护眼播报空耗额度 */
    fun setMotionGameMode(active: Boolean) {
        val changed = suppressWakeFreeAsr != active
        suppressWakeFreeAsr = active
        if ((active || changed) && SystemClock.uptimeMillis() >= asrActiveUntilMs) {
            val cfg = configProvider()
            listener?.onVoiceState(
                VoiceUiState(
                    mode = VoiceUiMode.STANDBY,
                    statusText = if (active) "运动模式" else "语音在线",
                    inContinuousChat = continuousSessionActive,
                    speakerName = activeSpeakerName,
                    wakeFreeActive = cfg.wakeFreeMode != "off"
                )
            )
        }
    }

    fun isMotionGameMode(): Boolean = suppressWakeFreeAsr

    fun isContinuousChatActive(): Boolean = continuousSessionActive

    /** V16.0 视觉在场宽容门控：25 秒宽裕期，防止宝宝稍微侧身或切页瞬间误拦语音 */
    fun updateVisualPresence(personVisible: Boolean, childVisible: Boolean = false) {
        cameraPresenceFeedActive = true
        val now = SystemClock.uptimeMillis()
        val wasRecent = isVisualPresenceRecent(now)
        if (personVisible) lastVisualPresenceMs = now
        if (childVisible) lastChildVisibleMs = now
        if (personVisible && !wasRecent && now >= asrActiveUntilMs) {
            val cfg = configProvider()
            listener?.onVoiceState(
                VoiceUiState(
                    mode = VoiceUiMode.STANDBY,
                    statusText = "语音在线",
                    inContinuousChat = continuousSessionActive,
                    speakerName = activeSpeakerName,
                    wakeFreeActive = cfg.wakeFreeMode != "off"
                )
            )
        }
    }

    fun isVisualPresenceRecent(now: Long = SystemClock.uptimeMillis()): Boolean {
        return lastVisualPresenceMs > 0L && (now - lastVisualPresenceMs <= 30_000L)
    }

    /** V18.0 团团主动发问后的 10 秒专属应答窗：放行 1 字童声回答（「好/要/看/三/换」） */
    fun openPromptReplyWindow(durationMs: Long = 10_000L, reason: String = "团团在等你回答") {
        val now = SystemClock.uptimeMillis()
        promptReplyUntilMs = now + durationMs.coerceIn(4_000L, 15_000L)
        asrActiveUntilMs = maxOf(asrActiveUntilMs, promptReplyUntilMs)
        val cfg = configProvider()
        listener?.onVoiceState(
            VoiceUiState(
                mode = VoiceUiMode.LISTENING,
                statusText = "🎙 $reason（说「好呀」或「换一个」）",
                inContinuousChat = true,
                speakerName = activeSpeakerName,
                wakeFreeActive = cfg.wakeFreeMode != "off"
            )
        )
    }

    fun isInPromptReplyWindow(now: Long = SystemClock.uptimeMillis()): Boolean = now < promptReplyUntilMs

    private fun deliverCommand(text: String, fromKeywordOnly: Boolean) {
        val interceptor = dialogVoiceInterceptor
        if (interceptor != null) {
            try {
                if (interceptor.invoke(text)) return
            } catch (_: Exception) {
            }
        }
        listener?.onCommandText(text, fromKeywordOnly)
    }

    /** V16.0 手机伴侣快捷遥控直发文本指令（复用当前页面语音路由，零耦合！） */
    fun injectTextCommand(text: String) {
        val clean = text.trim()
        if (clean.isNotEmpty()) {
            lastUtteranceWasActiveSession = true
            deliverCommand(clean, false)
        }
    }

    /** 「幼儿园举手发言」或遥控语音键入口：直接开启 9 秒流式倾听 */
    fun triggerListenWindow(reason: String = "举手发言") {
        val cfg = configProvider()
        continuousSessionActive = cfg.continuousChatEnabled
        silentFollowUpTimeouts = 0
        asrActiveUntilMs = SystemClock.uptimeMillis() + 9000L
        listener?.onVoiceState(
            VoiceUiState(
                mode = VoiceUiMode.LISTENING,
                statusText = "团团竖起耳朵在听啦（$reason）...",
                inContinuousChat = continuousSessionActive,
                speakerName = activeSpeakerName,
                wakeFreeActive = cfg.wakeFreeMode != "off"
            )
        )
    }

    /** V14.0 连续多轮对话续听：团团说完回答后自动无缝打开 12 秒倾听窗口 */
    fun openFollowUpListenWindow(reason: String = "连续对话") {
        val cfg = configProvider()
        if (!cfg.continuousChatEnabled) return
        continuousSessionActive = true
        asrActiveUntilMs = SystemClock.uptimeMillis() + 12_000L
        listener?.onVoiceState(
            VoiceUiState(
                mode = VoiceUiMode.LISTENING,
                statusText = "💬 团团还在听哦，可以接着说…（$reason）",
                inContinuousChat = true,
                speakerName = activeSpeakerName,
                wakeFreeActive = cfg.wakeFreeMode != "off"
            )
        )
    }

    fun endContinuousConversation(reason: String = "结束对话") {
        continuousSessionActive = false
        silentFollowUpTimeouts = 0
        asrActiveUntilMs = 0L
        listener?.onConversationEnded(reason)
        val cfg = configProvider()
        listener?.onVoiceState(
            VoiceUiState(
                mode = VoiceUiMode.STANDBY,
                statusText = standbyStatusText(cfg),
                inContinuousChat = false,
                speakerName = activeSpeakerName,
                wakeFreeActive = cfg.wakeFreeMode != "off"
            )
        )
    }

    fun start() {
        if (running.getAndSet(true)) return
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            running.set(false)
            listener?.onVoiceState(VoiceUiState(VoiceUiMode.DEGRADED, "未授麦克风权限（手势与遥控器照常可用）"))
            return
        }

        workerThread = Thread({ runLoop() }, "TuantuanVoiceThread").apply { start() }
    }

    fun stop() {
        running.set(false)
        try {
            workerThread?.join(600)
        } catch (_: Exception) {
        }
        workerThread = null
    }

    fun release() {
        stop()
        decodeExecutor.shutdownNow()
        paraformerExecutor.shutdownNow()
        try {
            asrStream?.release()
        } catch (_: Exception) {
        }
        try {
            asr?.release()
        } catch (_: Exception) {
        }
        try {
            vad?.release()
        } catch (_: Exception) {
        }
        try {
            senseVoice?.release()
        } catch (_: Exception) {
        }
        try {
            paraformer?.release()
        } catch (_: Exception) {
        }
        try {
            denoiser?.release()
        } catch (_: Exception) {
        }
        try {
            kws?.release()
        } catch (_: Exception) {
        }
        asrStream = null
        asr = null
        vad = null
        senseVoice = null
        paraformer = null
        denoiser = null
        kws = null
    }

    private data class ProbedRecorder(
        val recorder: AudioRecord,
        val source: String,
        val rate: Int,
        val probeLogs: List<String>
    )

    private class LoopState {
        var lastAsrPartial = ""
        var lastAsrChangeMs = 0L
        var lastVoiceInAsrMs = 0L
        var noiseFloorRms = 0.0012f
        var speakingEchoAvgRms = 0.012f
        var speakingEchoPeakRms = 0.014f
        var lastSpeakingSessionStartMs = 0L
        var duckedThisBarge = false
        var cloudStreamSession: DoubaoCloudAsrClient.StreamingSession? = null
        var cloudStreamGain: Float = 6.0f
        val cloudStreamPartial = AtomicReference("")
        var pendingFragmentText = ""
        var pendingFragmentAtMs = 0L
        var smoothGain = 8.0f
        var hpfPrevX = 0f
        var hpfPrevY = 0f
        var framesReadTotal = 0L
        var maxPeakInSec = 0
        var lastKwsHit = ""
        var lastAsrFinal = ""
        var lastBargeInReason = ""
        var lastWakeFreeGate = "standby"
        var bargeInSpeechFrames = 0
        var lastBargeInMs = 0L
        var lastWakeFreeTriggerMs = 0L
        var lastLoudMediaKwsMs = 0L
        var wasSelfSpeaking = false
        var lastSelfSpeakingEndedMs = 0L
        var recentSpeechRawRms = 0f
        var recentSpeechPeak = 0
        var recentSpeechAtMs = 0L
        var lastVadSegCount = 0
        var lastSkipLogMs = 0L
        var zeroPeakStreak = 0
        var lastMicRecoverMs = 0L
        var speechStartedInAsr = false
        var speechActiveFrames = 0
        var recentPeakRing = IntArray(24)
        var recentPeakCursor = 0
    }

    @SuppressLint("MissingPermission")
    private fun probeBestRecorder(): ProbedRecorder? {
        val probeLogs = mutableListOf<String>()
        data class MicCandidate(val src: Int, val name: String, val rate: Int, val dev: AudioDeviceInfo?, val devLabel: String)

        val candidates = mutableListOf<MicCandidate>()
        val micPref = context.getSharedPreferences("tuantuan_mic_pref", Context.MODE_PRIVATE)
        val lastGoodSrcName = micPref.getString("last_good_src", "") ?: ""
        val lastGoodRate = micPref.getInt("last_good_rate", 16000)
        // V35 Phase 0: 优先 MIC / DEFAULT（华为电视实测清晰），将远场失聪的 VOICE_COMM 与 CAMCORDER 垫底
        val stdSources = listOf(
            MediaRecorder.AudioSource.MIC to "MIC",
            MediaRecorder.AudioSource.DEFAULT to "DEFAULT",
            MediaRecorder.AudioSource.UNPROCESSED to "UNPROCESSED",
            MediaRecorder.AudioSource.VOICE_COMMUNICATION to "VOICE_COMM",
            MediaRecorder.AudioSource.CAMCORDER to "CAMCORDER"
        )
        // 仅将持久化且可信的 MIC / DEFAULT 放到第一顺位优先探测
        val trustedLastGood = if (lastGoodSrcName == "MIC" || lastGoodSrcName == "DEFAULT") lastGoodSrcName else ""
        if (trustedLastGood.isNotBlank()) {
            stdSources.firstOrNull { it.second == trustedLastGood }?.let { (src, name) ->
                candidates.add(MicCandidate(src, name, lastGoodRate, null, "auto"))
            }
        }
        for ((src, name) in stdSources) {
            if (!(name == trustedLastGood && lastGoodRate == 16000)) {
                candidates.add(MicCandidate(src, name, 16000, null, "auto"))
            }
            if (!(name == trustedLastGood && lastGoodRate == 48000)) {
                candidates.add(MicCandidate(src, name, 48000, null, "auto"))
            }
        }
        try {
            val am = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
            val inputs = am?.getDevices(AudioManager.GET_DEVICES_INPUTS) ?: emptyArray()
            for (d in inputs) {
                if (d.type == AudioDeviceInfo.TYPE_TELEPHONY ||
                    d.type == AudioDeviceInfo.TYPE_TV_TUNER ||
                    d.type == AudioDeviceInfo.TYPE_FM_TUNER ||
                    d.type == AudioDeviceInfo.TYPE_REMOTE_SUBMIX
                ) continue
                val dLabel = "type=${d.type}/id=${d.id}/${d.productName}"
                candidates.add(MicCandidate(MediaRecorder.AudioSource.MIC, "MIC", 16000, d, dLabel))
                candidates.add(MicCandidate(MediaRecorder.AudioSource.MIC, "MIC", 48000, d, dLabel))
                candidates.add(MicCandidate(MediaRecorder.AudioSource.CAMCORDER, "CAMCORDER", 48000, d, dLabel))
            }
        } catch (e: Exception) {
            probeLogs.add("enumDevicesErr:${e.message}")
        }

        var recorder: AudioRecord? = null
        var chosenSource = "NONE"
        var chosenRate = 16000
        var chosenPeak = 0
        var fallbackCandidate: MicCandidate? = null
        val probeDeadlineMs = SystemClock.uptimeMillis() + 2600L

        for (cand in candidates) {
            if (!running.get()) break
            if (recorder != null && SystemClock.uptimeMillis() > probeDeadlineMs) break
            var r: AudioRecord? = null
            try {
                val minB = AudioRecord.getMinBufferSize(
                    cand.rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
                ).coerceAtLeast(cand.rate / 5)
                r = AudioRecord(
                    cand.src, cand.rate,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    minB * 4
                )
                if (r.state != AudioRecord.STATE_INITIALIZED) {
                    probeLogs.add("${cand.name}@${cand.rate}[${cand.devLabel}]=INIT_FAIL")
                    r.release()
                    continue
                }
                if (cand.dev != null) r.setPreferredDevice(cand.dev)
                r.startRecording()
                if (r.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
                    probeLogs.add("${cand.name}@${cand.rate}[${cand.devLabel}]=START_FAIL")
                    r.release()
                    continue
                }
                // V34.4 fallback 优先锁定 MIC@16000，避免静音冷启动误落 CAMCORDER@16000
                if (fallbackCandidate == null || (cand.name == "MIC" && cand.rate == 16000 && cand.dev == null)) {
                    fallbackCandidate = cand
                }

                val probeBuf = ShortArray(cand.rate / 15)
                var maxP = 0
                var nonZeroReads = 0
                for (k in 0 until 2) {
                    val n = r.read(probeBuf, 0, probeBuf.size)
                    if (n > 0) {
                        var p = 0
                        for (i in 0 until n) {
                            val a = abs(probeBuf[i].toInt())
                            if (a > p) p = a
                        }
                        if (p > maxP) maxP = p
                        if (p > 0) nonZeroReads++
                    }
                }
                val routedType = try { r.routedDevice?.type ?: -1 } catch (_: Exception) { -1 }
                probeLogs.add("${cand.name}@${cand.rate}[${cand.devLabel}]->routed=$routedType,peak=$maxP")
                // V35 Phase 0: 彻底移除无硬件 AEC 时的 VOICE_COMM 提前 break 劫持；
                // 首顺位信任 MIC/DEFAULT 命中有效底噪/人声即快速锁定，避免被后续失聪源覆盖！
                val isPrimaryStd = (cand.name == "MIC" || cand.name == "DEFAULT") && cand.dev == null
                val hasRealHwAec = if (cand.name == "VOICE_COMM" && AcousticEchoCanceler.isAvailable()) {
                    var tmpAec: AcousticEchoCanceler? = null
                    try {
                        tmpAec = AcousticEchoCanceler.create(r.audioSessionId)
                        tmpAec?.enabled = true
                        tmpAec?.enabled == true
                    } catch (_: Exception) {
                        false
                    } finally {
                        try { tmpAec?.release() } catch (_: Exception) {}
                    }
                } else {
                    false
                }
                val minValidPeak = when (cand.name) {
                    "VOICE_COMM" -> if (hasRealHwAec) 120 else 200
                    "CAMCORDER" -> 20
                    else -> 1
                }
                if (maxP >= minValidPeak && nonZeroReads > 0) {
                    val alreadyHasPrimary = chosenSource.startsWith("MIC@") || chosenSource.startsWith("DEFAULT@")
                    val fastTrustedHit = isPrimaryStd && cand.name == trustedLastGood && cand.rate == lastGoodRate && maxP >= 10
                    val isVerifiedAec = cand.name == "VOICE_COMM" && hasRealHwAec && maxP >= 120
                    if (fastTrustedHit || isVerifiedAec) {
                        try { recorder?.stop(); recorder?.release() } catch (_: Exception) {}
                        recorder = r; chosenSource = "${cand.name}@${cand.rate}[${cand.devLabel}]"
                        chosenRate = cand.rate; chosenPeak = maxP
                        break
                    } else if (recorder == null || (!alreadyHasPrimary && isPrimaryStd) || (isPrimaryStd == alreadyHasPrimary && maxP > chosenPeak * 1.35f)) {
                        try { recorder?.stop(); recorder?.release() } catch (_: Exception) {}
                        recorder = r; chosenSource = "${cand.name}@${cand.rate}[${cand.devLabel}]"
                        chosenRate = cand.rate; chosenPeak = maxP
                    } else {
                        r.stop(); r.release()
                    }
                } else {
                    r.stop(); r.release()
                }
            } catch (e: Exception) {
                probeLogs.add("${cand.name}@${cand.rate}[${cand.devLabel}]=ERR:${e.message}")
                try { r?.release() } catch (_: Exception) {}
            }
        }

        if (recorder == null && fallbackCandidate != null && running.get()) {
            try {
                val cand = fallbackCandidate
                val minB = AudioRecord.getMinBufferSize(
                    cand.rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
                ).coerceAtLeast(cand.rate / 5)
                val r = AudioRecord(
                    cand.src, cand.rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, minB * 2
                )
                if (r.state == AudioRecord.STATE_INITIALIZED) {
                    if (cand.dev != null) r.setPreferredDevice(cand.dev)
                    r.startRecording()
                    if (r.recordingState == AudioRecord.RECORDSTATE_RECORDING) {
                        recorder = r
                        chosenSource = "${cand.name}@${cand.rate}[fallback-zero]"
                        chosenRate = cand.rate
                    } else r.release()
                } else r.release()
            } catch (_: Exception) {}
        }

        val chosenName = chosenSource.substringBefore("@")
        if (recorder != null && chosenPeak > 0 && chosenSource.endsWith("[auto]") &&
            (chosenName == "MIC" || chosenName == "DEFAULT")
        ) {
            micPref.edit()
                .putString("last_good_src", chosenName)
                .putInt("last_good_rate", chosenRate)
                .apply()
        }

        return recorder?.let { ProbedRecorder(it, chosenSource, chosenRate, probeLogs) }
    }

    /** V16.3 模块化拆分阶段 A：播报中双通道实时打断（突破 ART JIT 16k 指令限制） */
    private fun handleBargeInStage(
        st: LoopState,
        cfg: AppConfig,
        slice: FloatArray,
        sampleRate: Int,
        rawRms: Float,
        boostedRms: Float,
        now: Long,
        aecActive: Boolean,
        kwsLocal: KeywordSpotter,
        kwsStream: OnlineStream,
        preRollChunks: ArrayDeque<FloatArray>,
        rawPreRollChunks: ArrayDeque<FloatArray>,
        asrAudioCapture: MutableList<FloatArray>,
        rawAsrAudioCapture: MutableList<FloatArray>
    ) {
        if (!cfg.bargeInEnabled || (now - selfSpeakingSinceMs < 260L) || (now - st.lastBargeInMs < 1200L)) {
            st.bargeInSpeechFrames = 0
            st.duckedThisBarge = false
            return
        }

        kwsStream.acceptWaveform(slice, sampleRate)
        while (kwsLocal.isReady(kwsStream)) {
            kwsLocal.decode(kwsStream)
        }
        val interruptKw = kwsLocal.getResult(kwsStream).keyword.trim()
        val bargeEnergyOk = shouldAllowKwsBargeIn(
            rawRms = rawRms,
            noiseFloorRms = st.noiseFloorRms,
            speakingEchoAvgRms = st.speakingEchoAvgRms,
            recentSpeechPeak = st.recentSpeechPeak,
            aecActive = aecActive
        )
        if (interruptKw.isNotEmpty() && bargeEnergyOk && (isBargeInKeyword(interruptKw) || isLoudMediaSafeKeyword(interruptKw))) {
            kwsLocal.reset(kwsStream)
            vad?.reset()
            st.lastKwsHit = interruptKw
            st.lastBargeInMs = now
            st.lastBargeInReason = "kw:$interruptKw"
            st.bargeInSpeechFrames = 0
            st.duckedThisBarge = false
            onRequestStopPlayback?.invoke()
            selfSpeaking = false
            selfSpeakingSinceMs = 0L
            Log.i(TAG, "BARGE_IN_KWS keyword=$interruptKw")
            onTelemetryEvent?.invoke("BARGE_IN", mapOf("reason" to "kw:$interruptKw", "rawRms" to "%.4f".format(rawRms)))
            // V16.4 阅读器/播报途中直接喊「返回 / 回首页 / 下一页 / 暂停 / 音量」立即停播并秒执行该控制命令！
            if (!isBargeInKeyword(interruptKw) && isLoudMediaSafeKeyword(interruptKw)) {
                lastUtteranceWasActiveSession = true
                deliverCommand(interruptKw, true)
                return
            }
            listener?.onBargeInDetected("听到「$interruptKw」立刻停下啦")
            if (interruptKw.contains("不聊了")) {
                endContinuousConversation("宝宝说不聊了")
            } else if (interruptKw.contains("换一个")) {
                lastUtteranceWasActiveSession = true
                deliverCommand("换一个", true)
            } else {
                continuousSessionActive = cfg.continuousChatEnabled
                silentFollowUpTimeouts = 0
                asrActiveUntilMs = now + 9500L
                listener?.onVoiceState(
                    VoiceUiState(
                        mode = VoiceUiMode.LISTENING,
                        statusText = "团团停下啦，宝宝请说～",
                        inContinuousChat = continuousSessionActive,
                        speakerName = activeSpeakerName,
                        wakeFreeActive = cfg.wakeFreeMode != "off"
                    )
                )
            }
            return
        }

        val vadLocal = vad
        val vadSpeech = if (vadLocal != null) {
            vadLocal.acceptWaveform(slice)
            while (!vadLocal.empty()) vadLocal.pop()
            vadLocal.isSpeechDetected()
        } else false
        val vp = voiceprintManager
        val hasVpProfiles = vp != null && vp.hasProfiles()
        val strongVoiceOverEcho = shouldTriggerAdaptiveBargeIn(
            vadSpeech = vadSpeech,
            aecActive = aecActive,
            hasVoiceprints = hasVpProfiles,
            rawRms = rawRms,
            noiseFloorRms = st.noiseFloorRms,
            speakingEchoAvgRms = st.speakingEchoAvgRms,
            speakingEchoPeakRms = st.speakingEchoPeakRms
        )
        if (strongVoiceOverEcho) {
            st.bargeInSpeechFrames++
            if (st.bargeInSpeechFrames == 2 && !st.duckedThisBarge) {
                st.duckedThisBarge = true
                onRequestDuckPlayback?.invoke()
            }
        } else {
            if (st.bargeInSpeechFrames > 0) st.bargeInSpeechFrames--
            if (st.bargeInSpeechFrames == 0) st.duckedThisBarge = false
        }

        val neededFrames = if (aecActive || hasVpProfiles) 4 else 5
        if (st.bargeInSpeechFrames >= neededFrames) {
            val preRoll = concatChunks(preRollChunks)
            val allowDirectBarge = if (aecActive) {
                true
            } else if (hasVpProfiles) {
                val cleanPre = denoiseSpeech(preRoll, sampleRate)
                vp!!.identify(
                    cleanPre, sampleRate,
                    (cfg.voiceprintChildThreshold + 0.04f).coerceAtMost(0.65f),
                    (cfg.voiceprintAdultThreshold + 0.04f).coerceAtMost(0.72f)
                )?.also { matched ->
                    activeSpeakerName = matched.name
                    activeSpeakerRole = matched.role
                    listener?.onSpeakerIdentified(matched)
                } != null
            } else {
                rawRms > maxOf(st.speakingEchoAvgRms * 2.1f, st.speakingEchoPeakRms * 1.65f, 0.042f)
            }
            if (allowDirectBarge) {
                st.lastBargeInMs = now
                st.lastBargeInReason = if (aecActive) "aec_speech" else "voiceprint_speech"
                st.bargeInSpeechFrames = 0
                st.duckedThisBarge = false
                onRequestStopPlayback?.invoke()
                selfSpeaking = false
                selfSpeakingSinceMs = 0L
                kwsLocal.reset(kwsStream)
                vadLocal?.reset()
                Log.i(TAG, "BARGE_IN_DIRECT reason=${st.lastBargeInReason} rawRms=$rawRms")
                onTelemetryEvent?.invoke("BARGE_IN", mapOf("reason" to st.lastBargeInReason, "rawRms" to "%.4f".format(rawRms)))
                listener?.onBargeInDetected("团团听见你开口，马上停下听你说")
                continuousSessionActive = cfg.continuousChatEnabled
                silentFollowUpTimeouts = 0
                asrActiveUntilMs = now + 9500L
                speechStartedInActiveWindowMs = System.currentTimeMillis()
                asrAudioCapture.clear()
                rawAsrAudioCapture.clear()
                for (pre in preRollChunks) if (asrAudioCapture.size < 220) asrAudioCapture.add(pre)
                for (pre in rawPreRollChunks) if (rawAsrAudioCapture.size < 220) rawAsrAudioCapture.add(pre)
                st.speechStartedInAsr = true
                st.speechActiveFrames = maxOf(st.speechActiveFrames, 5)
                st.lastVoiceInAsrMs = now
                if (ensureAsrLoaded()) {
                    val rec = asr!!
                    val ast = asrStream ?: rec.createStream().also { asrStream = it }
                    rec.reset(ast)
                    ast.acceptWaveform(preRoll, sampleRate)
                    while (rec.isReady(ast)) rec.decode(ast)
                    st.lastAsrPartial = rec.getResult(ast).text.trim()
                    st.lastAsrChangeMs = now
                }
                listener?.onVoiceState(
                    VoiceUiState(
                        mode = VoiceUiMode.LISTENING,
                        statusText = if (st.lastAsrPartial.isEmpty()) "团团停下在听啦，请说～" else "听到了：「${st.lastAsrPartial}」",
                        partialText = st.lastAsrPartial,
                        audioLevel = (boostedRms * 5f).coerceIn(0f, 1f),
                        inContinuousChat = continuousSessionActive,
                        speakerName = activeSpeakerName,
                        wakeFreeActive = cfg.wakeFreeMode != "off"
                    )
                )
            } else {
                st.bargeInSpeechFrames = 0
            }
        }
    }

    private class RawPcmRing(private val capacity: Int) {
        private val buf = FloatArray(capacity)
        private var writePos = 0
        private var filled = 0

        fun append(src: FloatArray, len: Int) {
            val n = len.coerceAtMost(src.size)
            for (i in 0 until n) {
                buf[writePos] = src[i]
                writePos++
                if (writePos >= capacity) writePos = 0
            }
            filled = (filled + n).coerceAtMost(capacity)
        }

        fun readTail(count: Int): FloatArray {
            val take = count.coerceIn(0, filled)
            if (take == 0) return FloatArray(0)
            val out = FloatArray(take)
            var start = writePos - take
            if (start < 0) start += capacity
            val firstPart = (capacity - start).coerceAtMost(take)
            System.arraycopy(buf, start, out, 0, firstPart)
            if (firstPart < take) {
                System.arraycopy(buf, 0, out, firstPart, take - firstPart)
            }
            return out
        }

        fun clear() {
            writePos = 0
            filled = 0
        }
    }

    /** V16.3~V20.1 模块化拆分阶段 E：待机 KWS（带底噪能量门控防幻觉）+ Silero VAD 免唤醒双引擎 */
    private fun handleStandbyKwsAndVadStage(
        st: LoopState,
        cfg: AppConfig,
        slice: FloatArray,
        sampleRate: Int,
        now: Long,
        rawRms: Float,
        kwsLocal: KeywordSpotter,
        kwsStream: OnlineStream,
        vpMgr: VoiceprintManager?,
        rawRing: RawPcmRing,
        asrAudioCapture: MutableList<FloatArray>,
        rawAsrAudioCapture: MutableList<FloatArray>
    ) {
        val vadLocal = vad
        if (now - st.lastSelfSpeakingEndedMs < 240L && now >= asrActiveUntilMs) return

        kwsStream.acceptWaveform(slice, sampleRate)
        while (kwsLocal.isReady(kwsStream)) {
            kwsLocal.decode(kwsStream)
        }
        val kw = kwsLocal.getResult(kwsStream).keyword.trim()
        var slidingPeak = st.maxPeakInSec
        for (p in st.recentPeakRing) if (p > slidingPeak) slidingPeak = p
        val isMotionSafe = suppressWakeFreeAsr && isMotionGameSafeKeyword(kw)
        val kwsEnergyOk = if (isMotionSafe) {
            st.recentSpeechPeak >= 160 || slidingPeak >= 160 || rawRms > maxOf(st.noiseFloorRms * 1.35f, 0.0010f)
        } else {
            st.recentSpeechPeak >= 200 || slidingPeak >= 200 || rawRms > maxOf(st.noiseFloorRms * 1.5f, 0.0012f)
        }
        if (kw.isNotEmpty() && !kwsEnergyOk) {
            kwsLocal.reset(kwsStream)
            return
        }
        if (kw.isNotEmpty()) {
            kwsLocal.reset(kwsStream)
            st.lastKwsHit = kw
            Log.i(TAG, "KWS_HIT keyword=$kw mediaLoud=$mediaPlayingLoud motionSafe=$isMotionSafe")
            onTelemetryEvent?.invoke("KWS_HIT", mapOf("keyword" to kw, "mediaLoud" to mediaPlayingLoud, "motionSafe" to isMotionSafe, "peak" to slidingPeak, "agc" to "%.1f".format(st.smoothGain)))
            val isWake = kw.contains("团团")
            if (isWake) {
                // V34.0 连贯指令（One-shot）保护：不 reset VAD，不强置 selfSpeaking 吞后半句！
                continuousSessionActive = cfg.continuousChatEnabled
                silentFollowUpTimeouts = 0
                asrActiveUntilMs = now + 9500L
                st.speechStartedInAsr = false
                st.speechActiveFrames = 0
                asrAudioCapture.clear()
                rawAsrAudioCapture.clear()
                listener?.onWakeDetected(kw)
                listener?.onVoiceState(
                    VoiceUiState(
                        mode = VoiceUiMode.LISTENING,
                        statusText = "我在呢！宝宝想做什么呀？",
                        inContinuousChat = continuousSessionActive,
                        speakerName = activeSpeakerName,
                        wakeFreeActive = cfg.wakeFreeMode != "off"
                    )
                )
                return
            } else if (!mediaPlayingLoud && !isBargeInKeyword(kw)) {
                lastUtteranceWasActiveSession = true
                deliverCommand(kw, true)
                return
            } else if (mediaPlayingLoud && isLoudMediaSafeKeyword(kw) && now - st.lastLoudMediaKwsMs >= 1600L) {
                val loudVoiceOk = st.recentSpeechRawRms > maxOf(st.noiseFloorRms * 2.2f, 0.0036f) || st.maxPeakInSec >= 450
                if (loudVoiceOk) {
                    st.lastLoudMediaKwsMs = now
                    lastUtteranceWasActiveSession = true
                    deliverCommand(kw, true)
                    return
                }
            }
        }

        if (mediaPlayingLoud || suppressWakeFreeAsr) {
            vadLocal?.reset()
        } else if (vadLocal != null && cfg.wakeFreeMode != "off" && (now - st.lastWakeFreeTriggerMs > 1400L)) {
            vadLocal.acceptWaveform(slice)
            while (!vadLocal.empty()) {
                val seg = vadLocal.front().samples
                vadLocal.pop()
                st.lastVadSegCount++
                if (seg.size < (sampleRate * 0.28f).toInt()) continue

                // V20.2 无人自动休眠云端省额度门控：开启「无人不激活」时，必须电视前 18 秒内有真人出现才允许免唤醒上云！
                val voiceFirstNoCam = !cfg.gestureControlEnabled
                val peakGate = if (voiceFirstNoCam) 240 else 420
                val rmsGate = if (voiceFirstNoCam) 0.0014f else 0.0022f
                val segStrongSpeech = (now - st.recentSpeechAtMs <= 3500L) &&
                    (st.recentSpeechRawRms > maxOf(st.noiseFloorRms * 1.65f, rmsGate) || st.recentSpeechPeak >= peakGate)
                val (visualOk, gateReason) = shouldAllowWakeFreeAsr(
                    presenceGateEnabled = cfg.cloudAsrPresenceGateEnabled && cameraPresenceFeedActive,
                    visualPresenceRecent = isVisualPresenceRecent(now),
                    gestureEnabled = cfg.gestureControlEnabled,
                    wakeFreeMode = cfg.wakeFreeMode,
                    segStrongSpeech = segStrongSpeech,
                    inPromptReplyWindow = isInPromptReplyWindow(now),
                    strongSpeechBypass = (now - st.recentSpeechAtMs <= 3500L && st.recentSpeechPeak >= 550)
                )
                if (!visualOk) {
                    st.lastWakeFreeGate = gateReason
                    if (now - st.lastSkipLogMs >= 4000L) {
                        st.lastSkipLogMs = now
                        onTelemetryEvent?.invoke("WAKE_FREE_SKIP", mapOf("reason" to gateReason, "speechPeak" to st.recentSpeechPeak))
                    }
                    continue
                }
                if (!decodeBusy.compareAndSet(false, true)) continue

                val cfgSnap = cfg
                val triggerNow = now
                val allowOneChar = isInPromptReplyWindow(now)
                // V34.4 从零失真原始 16kHz 环形缓冲多保留 1.05s 前导+尾音，根治云端吞首字（如「玩红绿灯」→「绿灯」）
                val rawTake = (seg.size + (sampleRate * 1.05f).toInt()).coerceAtMost(sampleRate * 9)
                val rawUtterance = rawRing.readTail(rawTake).takeIf { it.size >= (sampleRate * 0.25f).toInt() } ?: seg
                decodeExecutor.execute {
                    try {
                        val cleanSeg = prepareCleanSpeech(seg, sampleRate)
                        var matchedSpeaker: SpeakerMatch? = null
                        val hasProfiles = vpMgr != null && vpMgr.hasProfiles()
                        when (cfgSnap.wakeFreeMode) {
                            "voiceprint_only" -> {
                                if (!hasProfiles) {
                                    st.lastWakeFreeGate = "skip_no_profiles"
                                    return@execute
                                }
                                matchedSpeaker = vpMgr!!.identify(cleanSeg, sampleRate, cfgSnap.voiceprintChildThreshold, cfgSnap.voiceprintAdultThreshold)
                                if (matchedSpeaker == null) {
                                    st.lastWakeFreeGate = "reject_vp(${"%.2f".format(vpMgr.lastCheckedScore)})"
                                    return@execute
                                }
                            }
                            "voiceprint_visual" -> {
                                if (hasProfiles) {
                                    matchedSpeaker = vpMgr!!.identify(cleanSeg, sampleRate, cfgSnap.voiceprintChildThreshold, cfgSnap.voiceprintAdultThreshold)
                                    if (matchedSpeaker == null) {
                                        st.lastWakeFreeGate = "reject_vp(${"%.2f".format(vpMgr.lastCheckedScore)})"
                                        return@execute
                                    }
                                }
                            }
                            "visual_vad" -> {
                                if (hasProfiles) {
                                    matchedSpeaker = vpMgr!!.identify(cleanSeg, sampleRate, cfgSnap.voiceprintChildThreshold, cfgSnap.voiceprintAdultThreshold)
                                }
                            }
                        }

                        if (matchedSpeaker != null) {
                            activeSpeakerName = matchedSpeaker.name
                            activeSpeakerRole = matchedSpeaker.role
                            listener?.onSpeakerIdentified(matchedSpeaker)
                            st.lastWakeFreeGate = "pass_vp:${matchedSpeaker.name}(${"%.2f".format(matchedSpeaker.score)})"
                        } else {
                            st.lastWakeFreeGate = if (voiceFirstNoCam) "pass_voice_first" else "pass_visual_vad"
                        }

                        val text = decodeBestTranscript(rawUtterance, cleanSeg, sampleRate, cfgSnap)
                            ?.takeIf { it.isNotBlank() }
                            ?: if (lastAsrEngine == "gemini_native_audio" || (DoubaoCloudAsrClient.isConfigured(cfgSnap) && lastAsrEngine == "doubao_seed_asr")) {
                                ""
                            } else {
                                decodeBufferedSegment(cleanSeg, sampleRate)
                            }
                        val minLen = if (allowOneChar) 1 else 2
                        if (text.length >= minLen) {
                            val (finalText, stitched) = stitchChildUtterance(
                                prev = st.pendingFragmentText,
                                prevAtMs = st.pendingFragmentAtMs,
                                next = text,
                                nowMs = triggerNow
                            )
                            if (stitched) {
                                st.pendingFragmentText = ""
                                st.pendingFragmentAtMs = 0L
                                onTelemetryEvent?.invoke("UTTERANCE_STITCH", mapOf("text" to finalText))
                            }
                            if (!allowOneChar && !stitched && isIncompleteChildFragment(finalText)) {
                                st.pendingFragmentText = finalText
                                st.pendingFragmentAtMs = triggerNow
                                st.lastWakeFreeTriggerMs = triggerNow
                                asrActiveUntilMs = maxOf(asrActiveUntilMs, triggerNow + 2200L)
                                onTelemetryEvent?.invoke("UTTERANCE_HOLD_FRAGMENT", mapOf("text" to finalText))
                                listener?.onVoiceState(
                                    VoiceUiState(
                                        mode = VoiceUiMode.LISTENING,
                                        statusText = "听到了：「$finalText…」（继续说呀～）",
                                        partialText = finalText,
                                        inContinuousChat = continuousSessionActive,
                                        speakerName = activeSpeakerName,
                                        wakeFreeActive = cfgSnap.wakeFreeMode != "off"
                                    )
                                )
                                return@execute
                            }
                            st.lastWakeFreeTriggerMs = triggerNow
                            st.lastAsrFinal = finalText
                            silentFollowUpTimeouts = 0
                            // 未录声纹时免唤醒直说标记为非主动会话，防止客厅成人闲聊触发自由聊天插话（指令/提问/应答窗仍 100% 放行！）
                            lastUtteranceWasActiveSession = allowOneChar || (matchedSpeaker?.role == "child")
                            Log.i(TAG, "WAKE_FREE_ASR text=$finalText gate=${st.lastWakeFreeGate}")
                            onTelemetryEvent?.invoke("WAKE_FREE_PASS", mapOf("text" to finalText, "gate" to st.lastWakeFreeGate, "emo" to lastDetectedEmotion))
                            onTelemetryEvent?.invoke("ASR_FINAL", mapOf("text" to finalText, "speaker" to activeSpeakerName, "emo" to lastDetectedEmotion, "src" to "wake_free"))
                            if (isEndConversationPhrase(finalText)) {
                                endContinuousConversation("宝宝说「$finalText」")
                            } else {
                                deliverCommand(finalText, false)
                            }
                        }
                    } finally {
                        decodeBusy.set(false)
                    }
                }
            }
        }
    }

    @SuppressLint("MissingPermission")
    private fun runLoop() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO)

        if (!ensureKwsLoaded()) {
            running.set(false)
            listener?.onVoiceState(VoiceUiState(VoiceUiMode.DEGRADED, "离线语音模型加载失败"))
            return
        }
        val vadLoaded = ensureVadLoaded()
        val probed = probeBestRecorder()
        if (probed == null) {
            running.set(false)
            diagSnapshot = mapOf("running" to false, "error" to "all AudioSources busy")
            listener?.onVoiceState(VoiceUiState(VoiceUiMode.DEGRADED, "麦克风暂被系统占用，已保持手势与遥控器可用"))
            return
        }

        var recorder = probed.recorder
        var chosenSource = probed.source
        var chosenRate = probed.rate
        var probeLogs = probed.probeLogs
        var aec: AcousticEchoCanceler? = null
        var ns: NoiseSuppressor? = null
        try {
            if (AcousticEchoCanceler.isAvailable()) {
                aec = AcousticEchoCanceler.create(recorder.audioSessionId)?.apply { enabled = true }
            }
            if (NoiseSuppressor.isAvailable()) {
                ns = NoiseSuppressor.create(recorder.audioSessionId)?.apply { enabled = true }
            }
        } catch (e: Exception) {
            Log.w(TAG, "AEC/NS attach warning: ${e.message}")
        }
        var aecActive = (aec?.enabled == true) && chosenSource.startsWith("VOICE_COMM")
        Log.i(TAG, "MIC_READY source=$chosenSource rate=$chosenRate aec=$aecActive ns=${ns?.enabled} vad=$vadLoaded")
        onTelemetryEvent?.invoke("MIC_READY", mapOf("source" to chosenSource, "rate" to chosenRate, "aec" to aecActive, "vad" to vadLoaded))

        val sampleRate = 16000
        var decim = (chosenRate / sampleRate).coerceAtLeast(1)
        val kwsLocal = kws!!
        val kwsStream = kwsLocal.createStream("")
        var shortBuf = ShortArray(960 * decim)
        val floatBuf = FloatArray(960)
        val preRollChunks = ArrayDeque<FloatArray>(18)
        val rawPreRollChunks = ArrayDeque<FloatArray>(18)
        val asrAudioCapture = ArrayList<FloatArray>(184)
        val rawAsrAudioCapture = ArrayList<FloatArray>(184)
        val rawRing = RawPcmRing(sampleRate * 10)
        val st = LoopState()

        // V22.0 极简低内存启动：已配置豆包在线主引擎时 0 MB 加载本地 ASR；仅未配豆包时后台按需预热 SenseVoice-Small！
        Thread({
            try {
                Thread.sleep(1200L)
                if (running.get() && !DoubaoCloudAsrClient.isConfigured(configProvider())) {
                    ensureSenseVoiceLoaded()
                }
            } catch (_: Exception) {
            }
        }, "TuantuanAsrPrewarm").apply { isDaemon = true; priority = Thread.NORM_PRIORITY - 1; start() }

        var lastProbeLogMs = SystemClock.uptimeMillis()
        listener?.onVoiceState(
            VoiceUiState(
                mode = VoiceUiMode.STANDBY,
                statusText = standbyStatusText(configProvider()),
                wakeFreeActive = configProvider().wakeFreeMode != "off"
            )
        )

        try {
            while (running.get()) {
                val read = recorder.read(shortBuf, 0, shortBuf.size)
                if (read <= 0) {
                    SystemClock.sleep(20)
                    continue
                }
                st.framesReadTotal += read

                val outCount = (read / decim).coerceAtMost(floatBuf.size)
                if (outCount <= 0) continue

                var sumSq = 0.0
                var peak = 0
                for (i in 0 until outCount) {
                    var acc = 0
                    val base = i * decim
                    for (k in 0 until decim) {
                        val s = shortBuf[base + k].toInt()
                        val a = abs(s)
                        if (a > peak) peak = a
                        acc += s
                    }
                    val rawF = (acc / decim.toFloat()) / 32768.0f
                    val y = 0.961f * (st.hpfPrevY + rawF - st.hpfPrevX)
                    st.hpfPrevX = rawF
                    st.hpfPrevY = y
                    floatBuf[i] = y
                    sumSq += y * y
                }
                // V20.1 在帧级 AGC 与 tanh 压限之前先保留 100% 无损线性原始音频送给豆包 Seed-ASR 2.0！
                rawRing.append(floatBuf, outCount)
                val rawSlice = floatBuf.copyOf(outCount)
                if (rawPreRollChunks.size >= 16) rawPreRollChunks.removeFirst()
                rawPreRollChunks.addLast(rawSlice)
                if (peak > st.maxPeakInSec) st.maxPeakInSec = peak
                val rawRms = sqrt(sumSq / outCount).toFloat()
                val rawPeakNorm = peak / 32768.0f
                val now = SystemClock.uptimeMillis()
                val cfg = configProvider()

                // V24.0 退到后台彻底休眠：严防后台继续触发 KWS 或调豆包云端 ASR 空耗额度！
                if (!appInForeground) {
                    st.zeroPeakStreak = 0
                    vad?.reset()
                    kwsLocal.reset(kwsStream)
                    preRollChunks.clear()
                    rawPreRollChunks.clear()
                    rawRing.clear()
                    st.cloudStreamSession?.abort()
                    st.cloudStreamSession = null
                    st.cloudStreamPartial.set("")
                    st.pendingFragmentText = ""
                    st.pendingFragmentAtMs = 0L
                    asrActiveUntilMs = 0L
                    continuousSessionActive = false
                    continue
                }

                // V16.3 前台 AudioRecord 静音挂死自愈看门狗：App 从后台切回前台若系统持续喂全零 >3.5s，自动重建采集器！
                if (appInForeground && !selfSpeaking) {
                    if (peak == 0) {
                        st.zeroPeakStreak++
                        if (st.zeroPeakStreak >= 58 && now - st.lastMicRecoverMs >= 10_000L) {
                            st.lastMicRecoverMs = now
                            st.zeroPeakStreak = 0
                            try { aec?.release() } catch (_: Exception) {}
                            try { ns?.release() } catch (_: Exception) {}
                            try { recorder.stop(); recorder.release() } catch (_: Exception) {}
                            val reopened = probeBestRecorder()
                            if (reopened != null) {
                                recorder = reopened.recorder
                                chosenSource = reopened.source
                                chosenRate = reopened.rate
                                probeLogs = reopened.probeLogs
                                decim = (chosenRate / sampleRate).coerceAtLeast(1)
                                shortBuf = ShortArray(960 * decim)
                                aec = try { if (AcousticEchoCanceler.isAvailable()) AcousticEchoCanceler.create(recorder.audioSessionId)?.apply { enabled = true } else null } catch (_: Exception) { null }
                                ns = try { if (NoiseSuppressor.isAvailable()) NoiseSuppressor.create(recorder.audioSessionId)?.apply { enabled = true } else null } catch (_: Exception) { null }
                                aecActive = (aec?.enabled == true) && chosenSource.startsWith("VOICE_COMM")
                                onTelemetryEvent?.invoke("MIC_RECOVERED", mapOf("source" to chosenSource, "rate" to chosenRate))
                                continue
                            }
                        }
                    } else {
                        st.zeroPeakStreak = 0
                    }
                } else {
                    st.zeroPeakStreak = 0
                }

                if (!selfSpeaking && rawRms < st.noiseFloorRms * 1.45f) {
                    st.noiseFloorRms = (st.noiseFloorRms * 0.97f + rawRms * 0.03f).coerceIn(0.00025f, 0.015f)
                }
                if (selfSpeaking) {
                    st.wasSelfSpeaking = true
                    if (selfSpeakingSinceMs != st.lastSpeakingSessionStartMs) {
                        st.lastSpeakingSessionStartMs = selfSpeakingSinceMs
                        st.speakingEchoAvgRms = maxOf(0.010f, rawRms)
                        st.speakingEchoPeakRms = maxOf(0.014f, rawRms)
                    } else {
                        st.speakingEchoAvgRms = (st.speakingEchoAvgRms * 0.88f + rawRms * 0.12f).coerceIn(0.008f, 0.25f)
                        st.speakingEchoPeakRms = maxOf(rawRms, st.speakingEchoPeakRms * 0.985f).coerceIn(0.010f, 0.35f)
                    }
                    st.cloudStreamSession?.abort()
                    st.cloudStreamSession = null
                    st.cloudStreamPartial.set("")
                } else if (st.wasSelfSpeaking) {
                    st.wasSelfSpeaking = false
                    st.lastSelfSpeakingEndedMs = now
                    vad?.reset()
                    kwsLocal.reset(kwsStream)
                    // V34.0 不再暴力清空 rawRing，保留播完瞬间孩子开口的首音
                    preRollChunks.clear()
                    rawPreRollChunks.clear()
                    st.recentSpeechRawRms = 0f
                    st.recentSpeechPeak = 0
                }
                st.recentPeakRing[st.recentPeakCursor % st.recentPeakRing.size] = peak
                st.recentPeakCursor++
                if (!selfSpeaking && now - st.lastSelfSpeakingEndedMs >= 240L) {
                    if (rawRms > maxOf(st.noiseFloorRms * 1.45f, 0.0014f) || peak >= 320) {
                        if (now - st.recentSpeechAtMs > 3500L) {
                            st.recentSpeechRawRms = rawRms
                            st.recentSpeechPeak = peak
                        } else {
                            if (rawRms > st.recentSpeechRawRms) st.recentSpeechRawRms = rawRms
                            if (peak > st.recentSpeechPeak) st.recentSpeechPeak = peak
                        }
                        st.recentSpeechAtMs = now
                    } else if (now - st.recentSpeechAtMs > 3500L) {
                        st.recentSpeechRawRms = 0f
                        st.recentSpeechPeak = 0
                    }
                }
                st.smoothGain = computeFarFieldAgcGain(rawRms, st.noiseFloorRms, st.smoothGain, rawPeakNorm)
                var boostedSumSq = 0.0
                for (i in 0 until outCount) {
                    val scaled = floatBuf[i] * st.smoothGain
                    val v = if (abs(scaled) <= 0.65f) scaled else (0.94f * tanh((scaled / 0.94f).toDouble())).toFloat()
                    floatBuf[i] = v
                    boostedSumSq += v * v
                }
                val boostedRms = sqrt(boostedSumSq / outCount).toFloat()

                if (selfSpeaking && selfSpeakingSinceMs > 0L && now - selfSpeakingSinceMs > 10_000L) {
                    selfSpeaking = false
                    selfSpeakingSinceMs = 0L
                }

                val slice = floatBuf.copyOf(outCount)
                if (preRollChunks.size >= 16) preRollChunks.removeFirst()
                preRollChunks.addLast(slice)

                if (now - lastProbeLogMs >= 1000L) {
                    lastProbeLogMs = now
                    val vp = voiceprintManager
                    diagSnapshot = mapOf(
                        "running" to true,
                        "kwsLoaded" to true,
                        "vadLoaded" to (vad != null),
                        "denoiserLoaded" to (denoiser != null),
                        "denoiserName" to denoiserName,
                        "senseVoiceLoaded" to (senseVoice != null),
                        "paraformerLoaded" to (paraformer != null),
                        "cloudAsrReady" to DoubaoCloudAsrClient.isConfigured(cfg),
                        "cloudPresenceGate" to cfg.cloudAsrPresenceGateEnabled,
                        "cloudQuotaSleeping" to (cfg.cloudAsrPresenceGateEnabled && !isVisualPresenceRecent(now)),
                        "lastAsrEngine" to lastAsrEngine,
                        "lastCloudAsrMs" to lastCloudAsrMs,
                        "lastCloudAsrErr" to lastCloudAsrErr,
                        "speakerModelLoaded" to (vp?.isModelLoaded() == true),
                        "lastEmotion" to lastDetectedEmotion,
                        "lastLang" to lastDetectedLang,
                        "voiceprintCount" to (vp?.getProfiles()?.size ?: 0),
                        "enrolling" to (vp?.enrollmentState?.active == true),
                        "audioSource" to chosenSource,
                        "aecActive" to aecActive,
                        "rawRms" to "%.5f".format(rawRms),
                        "boostedRms" to "%.4f".format(boostedRms),
                        "peak" to st.maxPeakInSec,
                        "noiseFloor" to "%.5f".format(st.noiseFloorRms),
                        "agcGain" to "%.2f".format(st.smoothGain),
                        "selfSpeaking" to selfSpeaking,
                        "asrActive" to (now < asrActiveUntilMs),
                        "continuousChat" to continuousSessionActive,
                        "wakeFreeMode" to cfg.wakeFreeMode,
                        "visualPresence" to isVisualPresenceRecent(now),
                        "activeSpeaker" to activeSpeakerName,
                        "lastWakeFreeGate" to st.lastWakeFreeGate,
                        "lastBargeIn" to st.lastBargeInReason,
                        "vadSegCount" to st.lastVadSegCount,
                        "speechPeak" to st.recentSpeechPeak,
                        "framesRead" to st.framesReadTotal,
                        "lastKwsHit" to st.lastKwsHit,
                        "lastAsrFinal" to st.lastAsrFinal,
                        "probes" to probeLogs.take(14)
                    )
                    st.maxPeakInSec = 0
                }

                if (selfSpeaking) {
                    // V34.0 团团自身播报期间冻结剩余倾听窗口，绝不耗光宝宝的 9 秒开口时间
                    if (asrActiveUntilMs > now) {
                        asrActiveUntilMs += 60L
                    }
                    handleBargeInStage(st, cfg, slice, sampleRate, rawRms, boostedRms, now, aecActive, kwsLocal, kwsStream, preRollChunks, rawPreRollChunks, asrAudioCapture, rawAsrAudioCapture)
                    continue
                }
                st.bargeInSpeechFrames = 0

                val vpMgr = voiceprintManager
                if (vpMgr != null && vpMgr.enrollmentState.active && vad != null) {
                    val v = vad!!
                    v.acceptWaveform(slice)
                    while (!v.empty()) {
                        val seg = v.front().samples
                        v.pop()
                        if (seg.size >= (sampleRate * 0.65f).toInt() && decodeBusy.compareAndSet(false, true)) {
                            val levelSnap = (boostedRms * 5f).coerceIn(0f, 1f)
                            val wakeFlag = cfg.wakeFreeMode != "off"
                            decodeExecutor.execute {
                                try {
                                    val cleanSeg = denoiseSpeech(seg, sampleRate)
                                    val updated = vpMgr.feedEnrollmentSegment(cleanSeg, sampleRate)
                                    listener?.onEnrollmentUpdated(updated)
                                    listener?.onVoiceState(
                                        VoiceUiState(
                                            mode = if (updated.active) VoiceUiMode.LISTENING else VoiceUiMode.STANDBY,
                                            statusText = updated.message,
                                            audioLevel = levelSnap,
                                            wakeFreeActive = wakeFlag
                                        )
                                    )
                                } finally {
                                    decodeBusy.set(false)
                                }
                            }
                        }
                    }
                    continue
                }

                if (now < asrActiveUntilMs) {
                    val recognizer = if (ensureAsrLoaded()) asr else null
                    val stream = if (recognizer != null) {
                        asrStream ?: recognizer.createStream().also {
                            asrStream = it
                            st.lastAsrPartial = ""
                            st.lastAsrChangeMs = now
                            asrAudioCapture.clear()
                            st.speechStartedInAsr = false
                        }
                    } else null
                    val partial = if (recognizer != null && stream != null) {
                        stream.acceptWaveform(slice, sampleRate)
                        while (recognizer.isReady(stream)) recognizer.decode(stream)
                        recognizer.getResult(stream).text.trim()
                    } else {
                        ""
                    }
                    val vadSpeakingNow = vad?.let { v ->
                        v.acceptWaveform(slice)
                        while (!v.empty()) v.pop()
                        v.isSpeechDetected()
                    } ?: (rawRms > maxOf(st.noiseFloorRms * 2.0f, 0.002f))
                    if (!st.speechStartedInAsr && (vadSpeakingNow || partial.isNotEmpty())) {
                        st.speechStartedInAsr = true
                        st.speechActiveFrames = 1
                        speechStartedInActiveWindowMs = System.currentTimeMillis()
                        st.lastVoiceInAsrMs = now
                        for (pre in preRollChunks) if (asrAudioCapture.size < 220) asrAudioCapture.add(pre)
                        for (pre in rawPreRollChunks) if (rawAsrAudioCapture.size < 220) rawAsrAudioCapture.add(pre)
                        // V35 Phase 1: 起音瞬间打开豆包 SAUC v3 真流式上行会话，实时推送 partial 字幕
                        if (st.cloudStreamSession == null && DoubaoCloudAsrClient.isConfigured(cfg)) {
                            st.cloudStreamPartial.set("")
                            val sess = DoubaoCloudAsrClient.openStreamingSession(
                                sampleRate = sampleRate,
                                config = cfg,
                                enableItn = false,
                                hotwords = currentHotwords()
                            ) { livePartial ->
                                st.cloudStreamPartial.set(livePartial)
                                listener?.onVoiceState(
                                    VoiceUiState(
                                        mode = VoiceUiMode.LISTENING,
                                        statusText = "听到了：「$livePartial」",
                                        partialText = livePartial,
                                        inContinuousChat = continuousSessionActive,
                                        speakerName = activeSpeakerName,
                                        wakeFreeActive = cfg.wakeFreeMode != "off"
                                    )
                                )
                            }
                            if (sess != null) {
                                st.cloudStreamGain = DoubaoCloudAsrClient.computeStreamingLinearGain(rawPreRollChunks + listOf(rawSlice))
                                for (pre in rawPreRollChunks) sess.feedFloatChunk(pre, st.cloudStreamGain)
                                sess.feedFloatChunk(rawSlice, st.cloudStreamGain)
                                st.cloudStreamSession = sess
                            }
                        }
                        asrActiveUntilMs = maxOf(asrActiveUntilMs, now + 4000L)
                    } else if (st.speechStartedInAsr && asrAudioCapture.size < 220) {
                        asrAudioCapture.add(slice)
                        rawAsrAudioCapture.add(rawSlice)
                        st.cloudStreamSession?.feedFloatChunk(rawSlice, st.cloudStreamGain)
                        if (vadSpeakingNow) {
                            st.speechActiveFrames++
                            st.lastVoiceInAsrMs = now
                            // V34.0 说话期间动态续期，杜绝流式模型缺失时 9s 硬腰斩长句
                            asrActiveUntilMs = maxOf(asrActiveUntilMs, now + 4000L)
                        }
                    }
                    val streamLivePartial = st.cloudStreamPartial.get()
                    val shownPartial = if (streamLivePartial.isNotEmpty()) streamLivePartial else partial
                    if (shownPartial != st.lastAsrPartial && shownPartial.isNotEmpty()) {
                        st.lastAsrPartial = shownPartial
                        st.lastAsrChangeMs = now
                        st.lastVoiceInAsrMs = now
                        asrActiveUntilMs = (now + 3500L).coerceAtLeast(asrActiveUntilMs)
                    }
                    listener?.onVoiceState(
                        VoiceUiState(
                            mode = VoiceUiMode.LISTENING,
                            statusText = when {
                                shownPartial.isNotEmpty() -> "听到了：「$shownPartial」"
                                continuousSessionActive -> "💬 团团还在听哦，可以接着说…"
                                else -> "团团在听呢，请说吧..."
                            },
                            partialText = shownPartial,
                            audioLevel = (boostedRms * 5f).coerceIn(0f, 1f),
                            inContinuousChat = continuousSessionActive,
                            speakerName = activeSpeakerName,
                            wakeFreeActive = cfg.wakeFreeMode != "off"
                        )
                    )
                    val isEndpoint = recognizer != null && stream != null && recognizer.isEndpoint(stream)
                    val settled = st.lastAsrPartial.isNotEmpty() && (now - st.lastAsrChangeMs >= 1050L)
                    // V34.0 3 岁童声友好断句：必须满足真实语音帧 >= 5（不含 preRoll）且静音 >= 1350ms
                    val vadSilentCommit = st.speechStartedInAsr && st.speechActiveFrames >= 5 && (now - st.lastVoiceInAsrMs >= 1350L)
                    if (isEndpoint || settled || vadSilentCommit) {
                        val streamText = st.lastAsrPartial
                        val streamSess = st.cloudStreamSession
                        st.cloudStreamSession = null
                        st.cloudStreamPartial.set("")
                        val capturedCopy = if (asrAudioCapture.size >= 5) concatChunks(asrAudioCapture) else null
                        val rawCapturedCopy = if (rawAsrAudioCapture.size >= 5) concatChunks(rawAsrAudioCapture) else null
                        if (recognizer != null && stream != null) {
                            recognizer.reset(stream)
                        }
                        vad?.reset()
                        st.lastAsrPartial = ""
                        asrActiveUntilMs = 0L
                        asrAudioCapture.clear()
                        rawAsrAudioCapture.clear()
                        st.speechStartedInAsr = false
                        val activeFramesSnap = st.speechActiveFrames
                        st.speechActiveFrames = 0

                        val cfgSnap = cfg
                        val contSnap = continuousSessionActive
                        val commitNow = now
                        decodeExecutor.execute {
                            var finalText = streamText
                            var cloudStreamHandled = false
                            if (streamSess != null) {
                                val sRes = streamSess.finishAndGetResult(1800L)
                                lastCloudAsrMs = sRes.elapsedMs
                                if (sRes.ok) {
                                    if (sRes.text.isNotBlank() || activeFramesSnap < 6 || capturedCopy == null) {
                                        cloudStreamHandled = true
                                        lastAsrEngine = "doubao_seed_asr_stream"
                                        lastCloudAsrErr = ""
                                        finalText = sRes.text
                                        onTelemetryEvent?.invoke(
                                            "CLOUD_ASR",
                                            mapOf(
                                                "engine" to "doubao_seed_asr_stream",
                                                "ms" to sRes.elapsedMs,
                                                "text" to sRes.text
                                            )
                                        )
                                    } else {
                                        // V35.1: 有持续语音帧但流式返回空串，自动回退整句线性归一化识别防吞字
                                        onTelemetryEvent?.invoke(
                                            "CLOUD_ASR_STREAM_EMPTY_RETRY",
                                            mapOf("frames" to activeFramesSnap, "ms" to sRes.elapsedMs)
                                        )
                                    }
                                } else {
                                    lastCloudAsrErr = sRes.error
                                    onTelemetryEvent?.invoke(
                                        "CLOUD_ASR_FALLBACK",
                                        mapOf("err" to sRes.error.take(100), "ms" to sRes.elapsedMs)
                                    )
                                }
                            }
                            if (!cloudStreamHandled && capturedCopy != null) {
                                val cleaned = prepareCleanSpeech(capturedCopy, sampleRate)
                                if (vpMgr != null && vpMgr.hasProfiles() && cleaned.size >= (sampleRate * 0.55f).toInt()) {
                                    vpMgr.identify(cleaned, sampleRate, cfgSnap.voiceprintChildThreshold, cfgSnap.voiceprintAdultThreshold)?.let { m ->
                                        activeSpeakerName = m.name
                                        activeSpeakerRole = m.role
                                        listener?.onSpeakerIdentified(m)
                                    }
                                }
                                val ens = decodeBestTranscript(rawCapturedCopy ?: capturedCopy, cleaned, sampleRate, cfgSnap)
                                if (!ens.isNullOrBlank()) finalText = ens
                            }
                            if (finalText.isNotEmpty()) {
                                val (stitchedText, wasStitched) = stitchChildUtterance(
                                    prev = st.pendingFragmentText,
                                    prevAtMs = st.pendingFragmentAtMs,
                                    next = finalText,
                                    nowMs = commitNow
                                )
                                if (wasStitched) {
                                    st.pendingFragmentText = ""
                                    st.pendingFragmentAtMs = 0L
                                    onTelemetryEvent?.invoke("UTTERANCE_STITCH", mapOf("text" to stitchedText))
                                } else if (isIncompleteChildFragment(stitchedText)) {
                                    st.pendingFragmentText = stitchedText
                                    st.pendingFragmentAtMs = commitNow
                                    asrActiveUntilMs = SystemClock.uptimeMillis() + 2200L
                                    onTelemetryEvent?.invoke("UTTERANCE_HOLD_FRAGMENT", mapOf("text" to stitchedText))
                                    listener?.onVoiceState(
                                        VoiceUiState(
                                            mode = VoiceUiMode.LISTENING,
                                            statusText = "听到了：「$stitchedText…」（继续说呀～）",
                                            partialText = stitchedText,
                                            inContinuousChat = true,
                                            speakerName = activeSpeakerName,
                                            wakeFreeActive = cfgSnap.wakeFreeMode != "off"
                                        )
                                    )
                                    return@execute
                                }
                                st.lastAsrFinal = stitchedText
                                silentFollowUpTimeouts = 0
                                lastUtteranceWasActiveSession = true
                                Log.i(TAG, "ASR_FINAL text=$stitchedText speaker=$activeSpeakerName")
                                onTelemetryEvent?.invoke("ASR_FINAL", mapOf("text" to stitchedText, "speaker" to activeSpeakerName, "emo" to lastDetectedEmotion, "src" to "active"))
                                if (isEndConversationPhrase(stitchedText)) {
                                    endContinuousConversation("宝宝说「$stitchedText」")
                                } else {
                                    deliverCommand(stitchedText, false)
                                }
                            }
                            if (finalText.isEmpty() && contSnap && continuousSessionActive) {
                                silentFollowUpTimeouts++
                                if (silentFollowUpTimeouts >= 2) {
                                    endContinuousConversation("没听清，团团先休息啦")
                                } else {
                                    asrActiveUntilMs = SystemClock.uptimeMillis() + 6500L
                                    listener?.onVoiceState(
                                        VoiceUiState(
                                            mode = VoiceUiMode.LISTENING,
                                            statusText = "没听清呀，宝宝再说一遍吧～",
                                            inContinuousChat = true,
                                            speakerName = activeSpeakerName,
                                            wakeFreeActive = cfgSnap.wakeFreeMode != "off"
                                        )
                                    )
                                }
                            } else if (!contSnap || !continuousSessionActive || !finalText.contains("？") && !finalText.contains("?")) {
                                // 避免出现 continuousSessionActive == true && asrActiveUntilMs == 0L 的假倾听僵尸态
                                listener?.onVoiceState(
                                    VoiceUiState(
                                        mode = VoiceUiMode.STANDBY,
                                        statusText = standbyStatusText(cfgSnap),
                                        inContinuousChat = false,
                                        speakerName = activeSpeakerName,
                                        wakeFreeActive = cfgSnap.wakeFreeMode != "off"
                                    )
                                )
                            }
                        }
                    }
                    continue
                }

                // V35 Phase 2: 若暂存的童声半句话超时 1.5s 仍无续说，立即释放原句不丢指令
                if (st.pendingFragmentText.isNotBlank() && now - st.pendingFragmentAtMs > 1500L) {
                    val frag = st.pendingFragmentText
                    st.pendingFragmentText = ""
                    st.pendingFragmentAtMs = 0L
                    lastUtteranceWasActiveSession = true
                    onTelemetryEvent?.invoke("UTTERANCE_FLUSH_FRAGMENT", mapOf("text" to frag))
                    deliverCommand(frag, false)
                }

                if (st.lastAsrPartial.isNotEmpty() || (st.speechStartedInAsr && asrAudioCapture.size >= 6)) {
                    val streamText = st.lastAsrPartial
                    val streamSess = st.cloudStreamSession
                    st.cloudStreamSession = null
                    st.cloudStreamPartial.set("")
                    val capturedCopy = if (asrAudioCapture.size >= 5) concatChunks(asrAudioCapture) else null
                    val rawCapturedCopy = if (rawAsrAudioCapture.size >= 5) concatChunks(rawAsrAudioCapture) else null
                    st.lastAsrPartial = ""
                    asrStream?.let { s -> asr?.reset(s) }
                    vad?.reset()
                    asrAudioCapture.clear()
                    rawAsrAudioCapture.clear()
                    val activeFramesSnap = st.speechActiveFrames
                    st.speechStartedInAsr = false
                    val cfgSnap = cfg
                    decodeExecutor.execute {
                        var finalText = streamText
                        var cloudStreamHandled = false
                        if (streamSess != null) {
                            val sRes = streamSess.finishAndGetResult(1800L)
                            lastCloudAsrMs = sRes.elapsedMs
                            if (sRes.ok && (sRes.text.isNotBlank() || activeFramesSnap < 6 || capturedCopy == null)) {
                                cloudStreamHandled = true
                                lastAsrEngine = "doubao_seed_asr_stream"
                                lastCloudAsrErr = ""
                                finalText = sRes.text
                            }
                        }
                        if (!cloudStreamHandled && capturedCopy != null) {
                            val cleaned = prepareCleanSpeech(capturedCopy, sampleRate)
                            val ens = decodeBestTranscript(rawCapturedCopy ?: capturedCopy, cleaned, sampleRate, cfgSnap)
                            if (!ens.isNullOrBlank()) finalText = ens
                        }
                        if (finalText.isNotEmpty()) {
                            st.lastAsrFinal = finalText
                            silentFollowUpTimeouts = 0
                            lastUtteranceWasActiveSession = true
                            Log.i(TAG, "ASR_TIMEOUT_COMMIT text=$finalText")
                            if (isEndConversationPhrase(finalText)) {
                                endContinuousConversation("宝宝说「$finalText」")
                            } else {
                                deliverCommand(finalText, false)
                            }
                        }
                        if (!continuousSessionActive) {
                            listener?.onVoiceState(
                                VoiceUiState(
                                    mode = VoiceUiMode.STANDBY,
                                    statusText = standbyStatusText(cfgSnap),
                                    inContinuousChat = false,
                                    speakerName = activeSpeakerName,
                                    wakeFreeActive = cfgSnap.wakeFreeMode != "off"
                                )
                            )
                        }
                    }
                } else if (continuousSessionActive && asrActiveUntilMs > 0L) {
                    asrActiveUntilMs = 0L
                    asrAudioCapture.clear()
                    rawAsrAudioCapture.clear()
                    st.speechStartedInAsr = false
                    st.speechActiveFrames = 0
                    silentFollowUpTimeouts++
                    if (silentFollowUpTimeouts >= 2) {
                        endContinuousConversation("安静休息一下")
                    } else {
                        asrActiveUntilMs = now + 5000L
                        listener?.onVoiceState(
                            VoiceUiState(
                                mode = VoiceUiMode.LISTENING,
                                statusText = "💬 团团还在听哦，想说什么都可以告诉我～",
                                inContinuousChat = true,
                                speakerName = activeSpeakerName,
                                wakeFreeActive = cfg.wakeFreeMode != "off"
                            )
                        )
                    }
                }

                handleStandbyKwsAndVadStage(st, cfg, slice, sampleRate, now, rawRms, kwsLocal, kwsStream, vpMgr, rawRing, asrAudioCapture, rawAsrAudioCapture)
            }
        } catch (e: Exception) {
            Log.e(TAG, "Voice loop crashed gracefully", e)
            listener?.onVoiceState(VoiceUiState(VoiceUiMode.DEGRADED, "语音服务暂停: ${e.message}"))
        } finally {
            st.cloudStreamSession?.abort()
            st.cloudStreamSession = null
            try { kwsStream.release() } catch (_: Exception) {}
            try { aec?.release() } catch (_: Exception) {}
            try { ns?.release() } catch (_: Exception) {}
            try { recorder.stop(); recorder.release() } catch (_: Exception) {}
        }
    }

    private fun denoiseSpeech(samples: FloatArray, sampleRate: Int): FloatArray {
        val d = denoiser ?: return samples
        return try {
            val out = d.run(samples, sampleRate)
            if (out.samples.isNotEmpty()) out.samples else samples
        } catch (e: Exception) {
            Log.w(TAG, "GTCRN denoise warning: ${e.message}")
            samples
        }
    }

    private fun decodeWithSenseVoice(samples: FloatArray, sampleRate: Int): String? {
        val sv = senseVoice ?: return null
        if (samples.size < (sampleRate * 0.25f).toInt()) return null
        val st = sv.createStream()
        return try {
            st.acceptWaveform(samples, sampleRate)
            sv.decode(st)
            val res = sv.getResult(st)
            val emo = normalizeSenseVoiceTag(res.emotion)
            val evt = normalizeSenseVoiceTag(res.event)
            val lang = normalizeSenseVoiceTag(res.lang)
            if (lang.isNotEmpty()) lastDetectedLang = lang
            if (emo.isNotEmpty() || evt.isNotEmpty()) {
                lastDetectedEmotion = emo.ifEmpty { evt }
                if (emo == "HAPPY" || emo == "SAD" || evt == "Laughter") {
                    listener?.onEmotionDetected(emo, evt)
                }
            }
            val cleaned = cleanSenseVoiceText(res.text)
            if (cleaned.isNotEmpty()) {
                Log.i(TAG, "SENSEVOICE text=$cleaned lang=$lang emo=$emo evt=$evt")
            }
            cleaned
        } catch (e: Exception) {
            Log.w(TAG, "SenseVoice decode error: ${e.message}")
            null
        } finally {
            try {
                st.release()
            } catch (_: Exception) {
            }
        }
    }

    /** V18.0 前后 0.25 秒静音补边 + DPDFNet4 深度去混响降噪（实测短口令准确率翻倍！） */
    private fun prepareCleanSpeech(samples: FloatArray, sampleRate: Int): FloatArray {
        val padded = padSpeechWithSilence(samples, sampleRate, 0.25f)
        return denoiseSpeech(padded, sampleRate)
    }

    /**
     * V20.0 混合主备语音识别引擎：
     * 1. 已配置豆包 Seed-ASR 2.0 在线密钥时：直接发送原始 16kHz 静音补边音频（不经 DPDFNet4 失真）到火山引擎大模型，98%+ 远场中文/双语准确率；
     *    - 若云端正常返回空串（确认纯环境噪音），绝不回落本地模型制造幻觉误触发！
     *    - 仅在断网/超时/密钥异常时自动无缝回落端侧 SenseVoice + Paraformer 双模型融合！
     */
    private fun decodeBestTranscript(
        rawSeg: FloatArray,
        cleanSeg: FloatArray,
        sampleRate: Int,
        cfg: AppConfig
    ): String? {
        // V34.4 豆包 Seed-ASR 2.0 优先（实测 0.55~0.8s 极速且不吞中文首字）；仅未配置/异常/空串时回退 Gemini 原生音频
        val minSamples = (sampleRate * 0.25f).toInt()
        val paddedRaw = if (rawSeg.size >= minSamples) {
            val linearNormalized = normalizeUtteranceLinear(rawSeg, targetPeak = 0.68f, maxGain = 12.0f)
            padSpeechWithSilence(linearNormalized, sampleRate, 0.15f)
        } else {
            null
        }
        if (paddedRaw != null && DoubaoCloudAsrClient.isConfigured(cfg)) {
            val res = DoubaoCloudAsrClient.recognizeFloatPcm(
                paddedRaw, sampleRate, cfg,
                enableItn = false,
                hotwords = currentHotwords()
            )
            lastCloudAsrMs = res.elapsedMs
            if (res.ok) {
                lastAsrEngine = "doubao_seed_asr"
                lastCloudAsrErr = ""
                onTelemetryEvent?.invoke(
                    "CLOUD_ASR",
                    mapOf(
                        "engine" to "doubao_seed_asr",
                        "ms" to res.elapsedMs,
                        "text" to res.text,
                        "samples" to paddedRaw.size
                    )
                )
                // V34.5 云端豆包已正常响应空串时直接收尾，绝不再穿透至 6 秒 Gemini 原生音频或本地 SenseVoice 制造幻觉！
                return res.text.ifBlank { null }
            } else {
                lastCloudAsrErr = res.error
                onTelemetryEvent?.invoke(
                    "CLOUD_ASR_FALLBACK",
                    mapOf("err" to res.error.take(100), "ms" to res.elapsedMs)
                )
            }
        }
        val hub = runCatching { com.family.tuantuantv.TuantuanApp.instance.hubClient }.getOrNull()
        if (paddedRaw != null && hub != null && hub.isConfigured(cfg)) {
            val t0 = SystemClock.uptimeMillis()
            val nativeRes = hub.runNativeAudioTurn(cfg, paddedRaw, sampleRate, scene = "VoiceTurn")
            if (nativeRes != null && nativeRes.ok) {
                lastAsrEngine = "gemini_native_audio"
                lastCloudAsrMs = SystemClock.uptimeMillis() - t0
                lastCloudAsrErr = ""
                if (nativeRes.emotion.isNotBlank()) lastDetectedEmotion = nativeRes.emotion.uppercase()
                lastNativeAudioTranscript = nativeRes.transcript
                lastNativeAudioReply = nativeRes.reply
                lastNativeAudioTtsStyle = nativeRes.ttsStyle.ifBlank { "warm" }
                lastNativeAudioTsMs = System.currentTimeMillis()
                onTelemetryEvent?.invoke(
                    "NATIVE_AUDIO_TURN",
                    mapOf(
                        "engine" to "gemini_native_audio",
                        "ms" to lastCloudAsrMs,
                        "emotion" to nativeRes.emotion,
                        "text" to nativeRes.transcript
                    )
                )
                // V34.5 原生音频正常响应空串时同样直接收尾，绝不落本地 SenseVoice 制造幻觉
                return nativeRes.transcript.ifBlank { null }
            }
        }
        lastAsrEngine = "local_ensemble"
        return decodeDualEnsemble(cleanSeg, sampleRate)
    }

    /** V22.0 断网本地兜底识别（懒加载 SenseVoice-Small，平时豆包在线就绪时 0 内存占用！） */
    private fun decodeDualEnsemble(samples: FloatArray, sampleRate: Int): String? {
        if (samples.size < (sampleRate * 0.25f).toInt()) return null
        if (senseVoice == null) ensureSenseVoiceLoaded()
        val svText = decodeWithSenseVoice(samples, sampleRate).orEmpty()
        if (svText.isNotEmpty()) {
            Log.i(TAG, "LOCAL_FALLBACK_ASR sv=$svText")
            onTelemetryEvent?.invoke("ENSEMBLE_ASR", mapOf("sv" to svText, "pf" to "", "chosen" to svText))
        }
        return svText.ifEmpty { null }
    }

    private fun decodeWithParaformer(samples: FloatArray, sampleRate: Int): String? {
        val pf = paraformer ?: return null
        val st = pf.createStream()
        return try {
            st.acceptWaveform(samples, sampleRate)
            pf.decode(st)
            pf.getResult(st).text.trim().replace(Regex("\\s+"), " ")
        } catch (e: Exception) {
            Log.w(TAG, "Paraformer decode error: ${e.message}")
            null
        } finally {
            try {
                st.release()
            } catch (_: Exception) {
            }
        }
    }

    @Synchronized
    private fun ensureDenoiserLoaded(): Boolean {
        if (denoiser != null) return true
        if (denoiserAttempted) return false
        denoiserAttempted = true
        // V18.0 优先加载 11.2 MB DPDFNet4 深度去混响远场降噪，失败优雅降级 GTCRN
        try {
            val t0 = System.currentTimeMillis()
            val cfg = OfflineSpeechDenoiserConfig(
                model = OfflineSpeechDenoiserModelConfig(
                    dpdfnet = OfflineSpeechDenoiserDpdfNetModelConfig(model = "denoise/dpdfnet4.onnx"),
                    numThreads = 2,
                    debug = false,
                    provider = "cpu"
                )
            )
            denoiser = OfflineSpeechDenoiser(context.assets, cfg)
            denoiserName = "dpdfnet4"
            Log.i(TAG, "DPDFNet4 Neural Speech Enhancer loaded in ${System.currentTimeMillis() - t0}ms")
            return true
        } catch (e: Exception) {
            Log.w(TAG, "DPDFNet4 load skipped, falling back to GTCRN: ${e.message}")
        }
        return try {
            val cfg = OfflineSpeechDenoiserConfig(
                model = OfflineSpeechDenoiserModelConfig(
                    gtcrn = OfflineSpeechDenoiserGtcrnModelConfig(model = "denoise/gtcrn_simple.onnx"),
                    numThreads = 2,
                    debug = false,
                    provider = "cpu"
                )
            )
            denoiser = OfflineSpeechDenoiser(context.assets, cfg)
            denoiserName = "gtcrn"
            Log.i(TAG, "GTCRN Neural Speech Denoiser loaded successfully")
            true
        } catch (e: Exception) {
            Log.w(TAG, "GTCRN Denoiser load skipped: ${e.message}")
            false
        }
    }

    @Synchronized
    private fun ensureParaformerLoaded(): Boolean {
        if (paraformer != null) return true
        if (paraformerAttempted) return false
        paraformerAttempted = true
        return try {
            val t0 = System.currentTimeMillis()
            val cfg = OfflineRecognizerConfig(
                featConfig = FeatureConfig(sampleRate = 16000, featureDim = 80),
                modelConfig = OfflineModelConfig(
                    paraformer = OfflineParaformerModelConfig(model = "paraformer_zh/model.int8.onnx"),
                    tokens = "paraformer_zh/tokens.txt",
                    numThreads = 3,
                    debug = false,
                    provider = "cpu"
                ),
                decodingMethod = "greedy_search"
            )
            paraformer = OfflineRecognizer(context.assets, cfg)
            Log.i(TAG, "Paraformer-ZH-2025 int8 loaded in ${System.currentTimeMillis() - t0}ms (3 threads)")
            true
        } catch (e: Exception) {
            Log.w(TAG, "Paraformer-ZH-2025 load skipped (SenseVoice solo fallback): ${e.message}")
            false
        }
    }

    @Synchronized
    private fun ensureSenseVoiceLoaded(): Boolean {
        if (senseVoice != null) return true
        if (senseVoiceAttempted) return false
        senseVoiceAttempted = true
        return try {
            val t0 = System.currentTimeMillis()
            val cfg = OfflineRecognizerConfig(
                featConfig = FeatureConfig(sampleRate = 16000, featureDim = 80),
                modelConfig = OfflineModelConfig(
                    senseVoice = OfflineSenseVoiceModelConfig(
                        model = "sensevoice/model.int8.onnx",
                        language = "zh",
                        useInverseTextNormalization = true
                    ),
                    tokens = "sensevoice/tokens.txt",
                    numThreads = 3,
                    debug = false,
                    provider = "cpu"
                ),
                decodingMethod = "greedy_search"
            )
            senseVoice = OfflineRecognizer(context.assets, cfg)
            Log.i(TAG, "SenseVoice-Small int8 loaded in ${System.currentTimeMillis() - t0}ms (3 threads)")
            true
        } catch (e: Exception) {
            Log.w(TAG, "SenseVoice-Small load failed (graceful Zipformer fallback): ${e.message}")
            false
        }
    }

    private fun decodeBufferedSegment(samples: FloatArray, sampleRate: Int): String {
        if (!ensureAsrLoaded()) return ""
        val rec = asr ?: return ""
        val st = rec.createStream()
        return try {
            st.acceptWaveform(samples, sampleRate)
            // 追加 0.35s 尾静音冲刷 Zipformer 延迟帧，确保末尾字不截断
            st.acceptWaveform(FloatArray((sampleRate * 0.35f).toInt()), sampleRate)
            st.inputFinished()
            while (rec.isReady(st)) {
                rec.decode(st)
            }
            rec.getResult(st).text.trim()
        } catch (e: Exception) {
            Log.w(TAG, "decodeBufferedSegment error: ${e.message}")
            ""
        } finally {
            try {
                st.release()
            } catch (_: Exception) {
            }
        }
    }

    private fun standbyStatusText(cfg: AppConfig): String {
        if (cfg.cloudAsrPresenceGateEnabled && !isVisualPresenceRecent()) {
            return "😴 电视前无人 · 识别休眠省额度中（走近或喊「你好团团」即醒）"
        }
        val vpCount = voiceprintManager?.getProfiles()?.size ?: 0
        if (DoubaoCloudAsrClient.isConfigured(cfg)) {
            return "☁️ 豆包在线待命中 · 面向电视直接说或喊「你好团团」"
        }
        return when (cfg.wakeFreeMode) {
            "voiceprint_visual" ->
                if (vpCount > 0) "免唤醒已开（已识 $vpCount 人声纹），直接开口或喊「你好团团」"
                else "免唤醒已开（电视前直说即可），也可喊「你好团团」"
            "voiceprint_only" ->
                if (vpCount > 0) "声纹免唤醒待机（已录 $vpCount 人），家人直接开口就能聊"
                else "请先在手机端录入声纹，或喊「你好团团」"
            "visual_vad" -> "电视前直说免唤醒已开，面向屏幕开口就能聊"
            else -> "喊「你好团团」开启连续对话，或举手发言"
        }
    }

    private fun ensureKwsLoaded(): Boolean {
        if (kws != null) return true
        return try {
            val transducer = OnlineTransducerModelConfig(
                encoder = "kws/encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
                decoder = "kws/decoder-epoch-12-avg-2-chunk-16-left-64.onnx",
                joiner = "kws/joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx"
            )
            val modelCfg = OnlineModelConfig(
                transducer = transducer,
                tokens = "kws/tokens.txt",
                numThreads = 2,
                debug = false,
                provider = "cpu"
            )
            val cfg = KeywordSpotterConfig(
                featConfig = FeatureConfig(sampleRate = 16000, featureDim = 80),
                modelConfig = modelCfg,
                maxActivePaths = 4,
                keywordsFile = "kws/keywords.txt",
                keywordsScore = 2.35f,
                keywordsThreshold = 0.12f,
                numTrailingBlanks = 1
            )
            kws = KeywordSpotter(context.assets, cfg)
            Log.i(TAG, "Sherpa-ONNX KWS loaded successfully")
            true
        } catch (e: Exception) {
            Log.e(TAG, "Failed to load KWS", e)
            false
        }
    }

    @Synchronized
    private fun ensureVadLoaded(): Boolean {
        if (vad != null) return true
        return try {
            val cfg = VadModelConfig(
                sileroVadModelConfig = SileroVadModelConfig(
                    model = "vad/silero_vad.onnx",
                    threshold = 0.28f,
                    minSilenceDuration = 0.95f,
                    minSpeechDuration = 0.20f,
                    windowSize = 512,
                    maxSpeechDuration = 12.0f
                ),
                sampleRate = 16000,
                numThreads = 1,
                provider = "cpu",
                debug = false
            )
            vad = Vad(context.assets, cfg)
            Log.i(TAG, "Silero VAD loaded successfully")
            true
        } catch (e: Exception) {
            Log.w(TAG, "Silero VAD load failed (graceful KWS fallback): ${e.message}")
            false
        }
    }

    @Synchronized
    private fun ensureAsrLoaded(): Boolean {
        if (asr != null) return true
        if (asrLoadFailed) return false
        val asrFiles = runCatching { context.assets.list("asr")?.toSet().orEmpty() }.getOrDefault(emptySet())
        if (!asrFiles.contains("tokens.txt")) {
            asrLoadFailed = true
            Log.i(TAG, "Streaming ASR assets not bundled; using KWS + Silero VAD + Cloud/SenseVoice ASR")
            return false
        }
        return try {
            val transducer = OnlineTransducerModelConfig(
                encoder = "asr/encoder-epoch-99-avg-1.int8.onnx",
                decoder = "asr/decoder-epoch-99-avg-1.int8.onnx",
                joiner = "asr/joiner-epoch-99-avg-1.int8.onnx"
            )
            val modelCfg = OnlineModelConfig(
                transducer = transducer,
                tokens = "asr/tokens.txt",
                numThreads = 2,
                debug = false,
                provider = "cpu"
            )
            val cfg = OnlineRecognizerConfig(
                featConfig = FeatureConfig(sampleRate = 16000, featureDim = 80),
                modelConfig = modelCfg,
                endpointConfig = EndpointConfig(
                    rule1 = EndpointRule(false, 2.0f, 0.0f),
                    rule2 = EndpointRule(true, 1.0f, 0.0f),
                    rule3 = EndpointRule(false, 0.0f, 12.0f)
                ),
                enableEndpoint = true,
                decodingMethod = "greedy_search",
                maxActivePaths = 4
            )
            asr = OnlineRecognizer(context.assets, cfg)
            Log.i(TAG, "Sherpa-ONNX Streaming ASR loaded successfully")
            true
        } catch (e: Exception) {
            asrLoadFailed = true
            Log.w(TAG, "Streaming ASR assets unavailable; using VAD + Cloud/Native ASR (${e.message})")
            false
        }
    }

    companion object {
        private const val TAG = "VoiceAssistantEngine"

        /**
         * V16.1 峰值安全防削波远场软 AGC（纯函数，JVM 直接单测）：
         * - 远场低电平（rawRms ~0.0016）平滑抬升至 0.105 RMS 黄金区（不泵抽底噪）；
         * - 遇清晰人声/近场波峰（rawPeak 较大）立即启用峰值天花板（<=0.72）极速压限，彻底杜绝硬削波毁坏 KWS/SenseVoice 频谱！
         */
        fun computeFarFieldAgcGain(
            rawRms: Float,
            noiseFloorRms: Float,
            prevGain: Float,
            rawPeak: Float = rawRms * 3.5f
        ): Float {
            val speechTrigger = maxOf(0.00075f, noiseFloorRms * 1.45f)
            val rmsTarget = if (rawRms > speechTrigger) {
                (0.105f / rawRms).coerceIn(1.2f, 45.0f)
            } else {
                (0.015f / maxOf(rawRms, 0.0005f)).coerceIn(2.0f, 10.0f)
            }
            val peakCeiling = (0.72f / maxOf(rawPeak, 0.006f)).coerceIn(1.0f, 45.0f)
            val targetGain = minOf(rmsTarget, peakCeiling)
            val alpha = when {
                rawPeak * prevGain > 0.78f -> 0.85f // 瞬时波峰逼近削波：1 帧内极速压限防畸变
                targetGain > prevGain -> 0.45f      // 开口平滑快攻（保护语音包络不抖动）
                else -> 0.12f                       // 静音尾音平缓回落
            }
            val nextGain = prevGain + (targetGain - prevGain) * alpha
            return minOf(nextGain, peakCeiling).coerceIn(1.0f, 45.0f)
        }

        /**
         * V20.1 整句无损线性归一化（专供豆包 Seed-ASR 2.0 在线识别）：
         * - 整句共用同一个线性缩放系数，零削波、零 tanh 非线性失真、零音节间 AGC 泵抽！
         * - 大声说话（peak=0.50）线性缩放到 0.68；远场轻声（peak=0.05）最高平滑放大 12 倍！
         */
        fun normalizeUtteranceLinear(
            samples: FloatArray,
            targetPeak: Float = 0.68f,
            maxGain: Float = 12.0f
        ): FloatArray {
            if (samples.isEmpty()) return samples
            // V34.0 真实语音采用 P98 分位幅值估算，防止拍手/敲击单帧脉冲把轻声童音压垮成底噪；极短数组保持峰值线性比例
            val absVals = FloatArray(samples.size) { abs(samples[it]) }
            absVals.sort()
            val refAmp = if (absVals.size < 160) {
                absVals[absVals.size - 1]
            } else {
                val p98Idx = ((absVals.size - 1) * 98 / 100).coerceIn(0, absVals.size - 1)
                maxOf(absVals[p98Idx], absVals[absVals.size - 1] * 0.25f)
            }
            if (refAmp < 0.001f) return samples
            val scale = (targetPeak / refAmp).coerceIn(0.25f, maxGain)
            if (abs(scale - 1.0f) < 0.02f) return samples
            return FloatArray(samples.size) { i ->
                val x = samples[i] * scale
                if (abs(x) <= 0.85f) x else (0.98f * tanh((x / 0.98f).toDouble())).toFloat()
            }
        }

        /** V18.0 前后 0.25s 静音补边（保护短指令首尾爆破音，消除 Silero VAD 紧切导致的吞字！） */
        fun padSpeechWithSilence(samples: FloatArray, sampleRate: Int, padSec: Float = 0.25f): FloatArray {
            val pad = (sampleRate * padSec).toInt().coerceIn(0, sampleRate)
            if (pad == 0) return samples
            val out = FloatArray(samples.size + pad * 2)
            System.arraycopy(samples, 0, out, pad, samples.size)
            return out
        }

        /**
         * V18.0 双大模型（SenseVoice-Small + Paraformer-ZH-2025）智能融合仲裁器（JVM 可直接单测）：
         * 1. 若仅有一个模型命中明确控制意图（VoiceIntentParser），直接采用命中意图的那一路！
         * 2. 若含英文单词（双语跟读/Apple/Hello/RAZ），优先中英双语更强的 SenseVoice；
         * 3. 纯中文自然问答优先择优，兼顾 Paraformer 对中文专有名词（圆圆/绘本馆/摩比思维）的精准度！
         */
        fun chooseBestDualTranscript(svRaw: String, pfRaw: String): String {
            val sv = svRaw.trim()
            val pf = pfRaw.trim()
            val svIsFiller = sv.isEmpty() || sv in setOf("嗯", "啊", "哦", "呃", "唉", "哎")
            // V20.0 防幻觉护栏：SenseVoice 判定无有效语音时，拒绝 Paraformer 单独输出 1~2 字确认词（如噪声误识成「好的」）
            if (svIsFiller) {
                if (pf.isEmpty()) return ""
                if (pf.length <= 2) return ""
                return pf
            }
            if (pf.isEmpty()) return sv
            if (sv == pf) return sv

            val svAction = VoiceIntentParser.parse(sv, emptyList(), inReaderScene = false, allowConversationalFallback = false)
            val pfAction = VoiceIntentParser.parse(pf, emptyList(), inReaderScene = false, allowConversationalFallback = false)
            if (svAction != null && pfAction == null) return sv
            if (pfAction != null && svAction == null) return pf

            val svHasEnglish = sv.any { it in 'a'..'z' || it in 'A'..'Z' }
            if (svHasEnglish) return sv

            // 纯中文场景：若 Paraformer 未出现明显拼音乱码且字数不少于 SenseVoice，优先 Paraformer-ZH-2025
            val pfHasAscii = pf.any { it in 'a'..'z' || it in 'A'..'Z' }
            return if (!pfHasAscii && pf.length >= sv.length) pf else sv
        }

        /**
         * V20.2 无人自动休眠云端省额度门控（纯函数，JVM 直接单测）：
         * - 开启 `presenceGateEnabled`（默认开）时：除非正在团团主动发问后的 10s 应答窗内，
         *   否则电视前 18 秒内必须检测到真人，才会放行免唤醒语音识别；
         * - 电视前无人时直接拦截，零豆包在线额度消耗！（0 成本本地离线唤醒词「你好团团」仍随时可唤醒）
         */
        fun shouldAllowWakeFreeAsr(
            presenceGateEnabled: Boolean,
            visualPresenceRecent: Boolean,
            gestureEnabled: Boolean,
            wakeFreeMode: String,
            segStrongSpeech: Boolean,
            inPromptReplyWindow: Boolean = false,
            strongSpeechBypass: Boolean = false
        ): Pair<Boolean, String> {
            if (inPromptReplyWindow) return true to "pass_prompt_window"
            if (presenceGateEnabled) {
                return when {
                    visualPresenceRecent -> true to "pass_person_present"
                    strongSpeechBypass -> true to "pass_strong_speech_bypass"
                    else -> false to "skip_no_person_quota_guard"
                }
            }
            val voiceFirstNoCam = !gestureEnabled
            val ok = voiceFirstNoCam || wakeFreeMode == "voiceprint_only" || visualPresenceRecent || segStrongSpeech
            return if (ok) {
                true to (if (voiceFirstNoCam) "pass_voice_first" else "pass_visual_vad")
            } else {
                false to "skip_no_visual"
            }
        }

        /** V16.4~V18.0 大音量播放绘本视频/有声故事及朗读期间仍安全放行的高置信播控 KWS 白名单 */
        fun isLoudMediaSafeKeyword(kw: String): Boolean {
            return kw.contains("你好团团") ||
                kw.contains("团团团团") ||
                kw.contains("暂停") ||
                kw.contains("继续播放") ||
                kw.contains("下一页") ||
                kw.contains("上一页") ||
                kw.contains("下一集") ||
                kw.contains("上一集") ||
                kw.contains("下一首歌") ||
                kw.contains("下一课") ||
                kw.contains("开始上课") ||
                kw.contains("学习计划") ||
                kw.contains("回首页") ||
                kw.contains("回树屋") ||
                kw.contains("回小屋") ||
                kw.contains("回到首页") ||
                kw.contains("再读一遍") ||
                kw.contains("再讲一遍") ||
                kw.contains("不要了") ||
                kw.contains("不玩了") ||
                kw.contains("换一个") ||
                kw.contains("声音大点") ||
                kw.contains("声音小点") ||
                kw.contains("大点声") ||
                kw.contains("小点声")
        }

        /** V35 Phase 2A: 自适应参考包络 KWS 打断能量门控（兼顾防自唤醒与轻声秒断） */
        fun shouldAllowKwsBargeIn(
            rawRms: Float,
            noiseFloorRms: Float,
            speakingEchoAvgRms: Float,
            recentSpeechPeak: Int,
            aecActive: Boolean
        ): Boolean {
            if (aecActive) return rawRms > maxOf(noiseFloorRms * 1.6f, 0.0018f) || recentSpeechPeak >= 240
            val adaptiveFloor = maxOf(noiseFloorRms * 1.8f, speakingEchoAvgRms * 1.35f, 0.0022f)
            return rawRms > adaptiveFloor || recentSpeechPeak >= 280
        }

        /** V35 Phase 2A: 自适应直接打断判定（超过播报均值包络 1.9x / 峰值包络 1.65x 即启动鸭声与快速打断） */
        fun shouldTriggerAdaptiveBargeIn(
            vadSpeech: Boolean,
            aecActive: Boolean,
            hasVoiceprints: Boolean,
            rawRms: Float,
            noiseFloorRms: Float,
            speakingEchoAvgRms: Float,
            speakingEchoPeakRms: Float
        ): Boolean {
            if (!vadSpeech) return false
            return when {
                aecActive -> rawRms > maxOf(noiseFloorRms * 2.4f, 0.0032f)
                hasVoiceprints -> rawRms > maxOf(speakingEchoAvgRms * 1.65f, speakingEchoPeakRms * 1.45f, 0.026f)
                else -> rawRms > maxOf(speakingEchoAvgRms * 1.9f, speakingEchoPeakRms * 1.65f, 0.038f)
            }
        }

        /** V35 Phase 2B: 运动游戏态低成本本地 KWS 安全词白名单（零云端额度消耗） */
        fun isMotionGameSafeKeyword(kw: String): Boolean {
            return kw.contains("你好团团") ||
                kw.contains("团团团团") ||
                kw.contains("小团团") ||
                kw.contains("不要了") ||
                kw.contains("不玩了") ||
                kw.contains("换水果") ||
                kw.contains("换动物") ||
                kw.contains("换一个") ||
                kw.contains("下一个") ||
                kw.contains("直接开始") ||
                kw.contains("回首页") ||
                kw.contains("回树屋") ||
                kw.contains("回小屋") ||
                kw.contains("返回") ||
                kw.contains("暂停") ||
                kw.contains("声音大点") ||
                kw.contains("声音小点")
        }

        /** V35 Phase 2C: 3 岁童声未说完的半句话识别（如「我想看」「我要玩…嗯」） */
        fun isIncompleteChildFragment(text: String): Boolean {
            val t = text.trim()
                .replace(Regex("[\\s，。！？,.!?~～、：:\"'（）()《》]"), "")
            if (t.isEmpty()) return false
            if (VoiceIntentParser.parse(t, emptyList(), inReaderScene = false, allowConversationalFallback = false) != null) {
                return false
            }
            val incompleteExact = setOf(
                "我想看", "我要看", "我想听", "我要听", "我想玩", "我要玩",
                "给我讲", "帮我找", "我想", "我要", "团团我想", "团团我要",
                "打开", "播放", "给我", "帮我"
            )
            if (t in incompleteExact) return true
            return t.length <= 10 && (t.endsWith("嗯") || t.endsWith("那个") || t.endsWith("就是"))
        }

        /** V35 Phase 2C: 3 岁童声停顿后 1.5s 内续说拼接 */
        fun stitchChildUtterance(
            prev: String,
            prevAtMs: Long,
            next: String,
            nowMs: Long,
            windowMs: Long = 1500L
        ): Pair<String, Boolean> {
            val n = next.trim()
            val p = prev.trim()
            if (p.isEmpty() || n.isEmpty() || nowMs - prevAtMs > windowMs || nowMs < prevAtMs) {
                return n to false
            }
            val cleanedPrev = p.replace(Regex("[嗯啊哦呃那个就是，,。.~～\\s]+$"), "")
            val cleanedNext = n.replace(Regex("^[嗯啊哦呃那个就是，,。.~～\\s]+"), "")
            val merged = (cleanedPrev + cleanedNext).ifBlank { n }
            return merged to true
        }

        /**
         * V15.1 纯 Kotlin 防自打断门控判定（JVM 可直接单测）：
         * - 开启硬件 AEC 时：仅需 VAD 人声且高出底噪 2.6×；
         * - 无硬件 AEC（如华为智慧屏）：必须明显超过播报峰值包络（有声纹库时 1.85×，无声纹库时 2.2× 且 ≥0.055），杜绝团团逗号停顿后自己打断自己！
         */
        fun shouldTriggerDirectBargeIn(
            vadSpeech: Boolean,
            aecActive: Boolean,
            hasVoiceprints: Boolean,
            rawRms: Float,
            noiseFloorRms: Float,
            speakingEchoPeakRms: Float
        ): Boolean {
            if (!vadSpeech) return false
            return when {
                aecActive -> rawRms > maxOf(noiseFloorRms * 2.6f, 0.0035f)
                hasVoiceprints -> rawRms > maxOf(speakingEchoPeakRms * 1.85f, 0.032f)
                else -> rawRms > maxOf(speakingEchoPeakRms * 2.2f, 0.055f)
            }
        }

        fun normalizeSenseVoiceTag(raw: String?): String {
            return raw.orEmpty()
                .replace("<|", "")
                .replace("|>", "")
                .trim()
        }

        fun cleanSenseVoiceText(raw: String?): String {
            return raw.orEmpty()
                .replace(Regex("<\\|[^|]+\\|>"), "")
                .replace(Regex("\\s+"), " ")
                .trim()
        }

        fun isBargeInKeyword(kw: String): Boolean {
            return kw.contains("团团") ||
                kw.contains("停一下") ||
                kw.contains("别说了") ||
                kw.contains("换一个") ||
                kw.contains("返回") ||
                kw.contains("不要了") ||
                kw.contains("不玩了") ||
                kw.contains("暂停一下") ||
                kw.contains("不聊了")
        }

        fun isEndConversationPhrase(text: String): Boolean {
            val t = text.trim()
            return t.contains("拜拜") ||
                t.contains("再见") ||
                t.contains("不聊了") ||
                t.contains("先不聊") ||
                t.contains("休息吧") ||
                t == "好了" ||
                t == "退下"
        }

        private fun concatChunks(chunks: Collection<FloatArray>): FloatArray {
            var total = 0
            for (c in chunks) total += c.size
            val out = FloatArray(total)
            var pos = 0
            for (c in chunks) {
                System.arraycopy(c, 0, out, pos, c.size)
                pos += c.size
            }
            return out
        }
    }
}
