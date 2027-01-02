package com.family.tuantuantv.voice

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.media.MediaPlayer
import android.media.SoundPool
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import com.family.tuantuantv.R
import com.family.tuantuantv.data.AppConfig
import java.io.File
import java.util.Locale
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong

/**
 * 离线温暖中文女声 & 物理木琴/水滴/泡泡音效统一播报器：
 * - 彻底解决华为智慧屏无默认 Android TTS 的问题
 * - 播报期间自动回调 onSpeakingStateChanged(true) 防麦克风自唤醒
 */
class VoiceGuidePlayer(private val context: Context) {

    var onSpeakingStateChanged: ((Boolean) -> Unit)? = null
    var configProvider: (() -> AppConfig)? = null

    private val mainHandler = Handler(Looper.getMainLooper())
    private var mediaPlayer: MediaPlayer? = null
    @Volatile
    private var streamingTrack: AudioTrack? = null
    private val soundPool: SoundPool
    private val sfxMap = mutableMapOf<String, Int>()
    private var praiseIndex = 0
    private var tts: TextToSpeech? = null
    private val neuralTts = OfflineNeuralTtsEngine(context)
    private val cloudTtsExecutor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "DoubaoCloudTts").apply { isDaemon = true }
    }
    private val cloudTtsCacheDir = File(context.filesDir, "doubao_tts_cache")
    private val playbackGen = AtomicLong(0L)
    @Volatile
    private var ttsAvailable = false
    @Volatile
    private var pendingTtsCallback: (() -> Unit)? = null
    @Volatile
    var isSpeakingNow: Boolean = false
        private set

    fun isNeuralTtsReady(): Boolean = neuralTts.isReady

    fun isCloudTtsReady(): Boolean =
        configProvider?.invoke()?.let { DoubaoCloudTtsClient.shouldTryCloudTts(it) } == true

    fun prewarmNeuralTtsAsync() = neuralTts.prewarmAsync()

    fun prewarmHighFreqTtsAsync() {
        val cfg = configProvider?.invoke() ?: return
        DoubaoCloudTtsClient.prewarmHighFreqCacheAsync(cfg, cloudTtsCacheDir, cfg.aiTtsSpeed)
    }

    private fun stopStreamingTrack() {
        val tr = streamingTrack
        streamingTrack = null
        if (tr != null) {
            try { tr.pause() } catch (_: Exception) {}
            try { tr.flush() } catch (_: Exception) {}
            try { tr.stop() } catch (_: Exception) {}
            try { tr.release() } catch (_: Exception) {}
        }
    }

    private fun createStreamingAudioTrack(sampleRate: Int = 24000): AudioTrack? {
        return try {
            val minBuf = AudioTrack.getMinBufferSize(
                sampleRate,
                AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            ).coerceAtLeast(sampleRate / 5 * 2)
            AudioTrack.Builder()
                .setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                .setAudioFormat(
                    AudioFormat.Builder()
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setSampleRate(sampleRate)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .build()
                )
                .setBufferSizeInBytes(minBuf * 2)
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
        } catch (e: Exception) {
            Log.w(TAG, "createStreamingAudioTrack failed: ${e.message}")
            null
        }
    }

    init {
        val attrs = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build()
        soundPool = SoundPool.Builder().setMaxStreams(4).setAudioAttributes(attrs).build()
        loadSfx("marimba", R.raw.sfx_marimba)
        loadSfx("pop", R.raw.sfx_pop)
        loadSfx("wake", R.raw.sfx_wake)
        loadSfx("confirm", R.raw.sfx_confirm)
        loadSfx("celebrate", R.raw.sfx_celebrate)
        loadSfx("eyecare", R.raw.sfx_eyecare)
        loadSfx("note_0", R.raw.sfx_note_do)
        loadSfx("note_1", R.raw.sfx_note_re)
        loadSfx("note_2", R.raw.sfx_note_mi)
        loadSfx("note_3", R.raw.sfx_note_sol)
        loadSfx("note_4", R.raw.sfx_note_la)
        initOptionalTts()
    }

    private fun initOptionalTts() {
        try {
            tts = TextToSpeech(context) { status ->
                if (status == TextToSpeech.SUCCESS) {
                    val res = tts?.setLanguage(Locale.SIMPLIFIED_CHINESE)
                    ttsAvailable = (res != TextToSpeech.LANG_MISSING_DATA && res != TextToSpeech.LANG_NOT_SUPPORTED)
                    if (ttsAvailable) {
                        tts?.setPitch(1.12f)
                        tts?.setSpeechRate(0.94f)
                        tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                            override fun onStart(utteranceId: String?) {
                                mainHandler.post { onSpeakingStateChanged?.invoke(true) }
                            }
                            override fun onDone(utteranceId: String?) {
                                val doneGen = playbackGen.get()
                                mainHandler.postDelayed({
                                    if (doneGen == playbackGen.get()) {
                                        isSpeakingNow = false
                                        onSpeakingStateChanged?.invoke(false)
                                        val cb = pendingTtsCallback
                                        pendingTtsCallback = null
                                        cb?.invoke()
                                    }
                                }, 100L)
                            }
                            @Deprecated("Deprecated in Java")
                            override fun onError(utteranceId: String?) {
                                val errGen = playbackGen.get()
                                mainHandler.post {
                                    if (errGen == playbackGen.get()) {
                                        isSpeakingNow = false
                                        onSpeakingStateChanged?.invoke(false)
                                        val cb = pendingTtsCallback
                                        pendingTtsCallback = null
                                        cb?.invoke()
                                    }
                                }
                            }
                        })
                    }
                    Log.i(TAG, "System Chinese TTS available=$ttsAvailable")
                } else {
                    ttsAvailable = false
                }
            }
        } catch (e: Exception) {
            ttsAvailable = false
            Log.w(TAG, "Optional TTS init skipped: ${e.message}")
        }
    }

    /**
     * V22.0 动态 AI 回复朗读（四级无缝回退 + 本地磁盘缓存 + 毫秒级打断）：
     * 1) 首选火山引擎豆包在线自然音色 TTS（Seed-TTS 2.0 + SHA-256 本地缓存 + 熔断保护）；
     * 2) 次选内置端侧神经网络中文女声 TTS（Sherpa-ONNX Matcha-TTS，100% 离线真开口说话）；
     * 3) 再次选系统中文 TTS；
     * 4) 兜底预录语音或清脆木琴音。
     */
    fun speakDynamicText(
        text: String,
        allowTts: Boolean = true,
        fallbackRawResId: Int? = null,
        speakerId: Int = OfflineNeuralTtsEngine.DEFAULT_SPEAKER_ID,
        speed: Float = 0.96f,
        onDone: (() -> Unit)? = null
    ) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            onDone?.invoke()
            return
        }
        mainHandler.post {
            val myGen = stopVoiceInternal()
            val cfg = configProvider?.invoke()
            val hub = runCatching { com.family.tuantuantv.TuantuanApp.instance.hubClient }.getOrNull()
            // V35 Phase 3: 优先命中本地缓存或豆包真流式 PCM（首音 <400ms）；失败自动回退 CT 108 → 离线 Matcha → 系统 TTS
            if (allowTts && cfg != null && DoubaoCloudTtsClient.shouldTryCloudTts(cfg)) {
                val cached = DoubaoCloudTtsClient.findCachedFile(clean, cfg, cloudTtsCacheDir, speed)
                if (cached != null) {
                    playAudioFileWithGen(cached, myGen, onDone) {
                        speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
                    }
                    return@post
                }
                cloudTtsExecutor.execute {
                    if (myGen != playbackGen.get()) return@execute
                    var track: AudioTrack? = null
                    var startedAny = false
                    val res = DoubaoCloudTtsClient.synthesizeStreamPcm(
                        text = clean,
                        config = cfg,
                        cacheDir = cloudTtsCacheDir,
                        speed = speed,
                        isCancelled = { myGen != playbackGen.get() },
                        onFirstChunk = {
                            if (myGen == playbackGen.get()) {
                                track = createStreamingAudioTrack(24000)
                                streamingTrack = track
                                track?.play()
                                startedAny = true
                                isSpeakingNow = true
                                mainHandler.post {
                                    if (myGen == playbackGen.get()) onSpeakingStateChanged?.invoke(true)
                                }
                            }
                        },
                        onPcmChunk = { chunk ->
                            if (myGen == playbackGen.get()) {
                                try {
                                    track?.write(chunk, 0, chunk.size)
                                } catch (_: Exception) {
                                }
                            }
                        }
                    )
                    if (startedAny) {
                        stopStreamingTrack()
                        mainHandler.postDelayed({
                            if (myGen == playbackGen.get()) {
                                isSpeakingNow = false
                                onSpeakingStateChanged?.invoke(false)
                                onDone?.invoke()
                            }
                        }, 120L)
                        return@execute
                    }
                    if (myGen != playbackGen.get()) return@execute
                    if (res.ok && res.mp3File != null && res.mp3File.exists()) {
                        mainHandler.post dCachePost@{
                            if (myGen != playbackGen.get()) return@dCachePost
                            playAudioFileWithGen(res.mp3File, myGen, onDone) {
                                speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
                            }
                        }
                        return@execute
                    }
                    // 豆包流式不可用时无缝回退 CT 108 表达性 TTS，再兜底本地离线女声
                    if (hub != null && hub.isConfigured(cfg)) {
                        val emoStyle = runCatching {
                            com.family.tuantuantv.TuantuanApp.instance.voiceAssistant.lastNativeAudioTtsStyle
                        }.getOrDefault("warm").ifBlank { "warm" }
                        val gFile = hub.synthesizeExpressiveTtsToFile(cfg, clean, cloudTtsCacheDir, style = emoStyle)
                        mainHandler.post gFallbackPost@{
                            if (myGen != playbackGen.get()) return@gFallbackPost
                            if (gFile != null && gFile.exists()) {
                                playAudioFileWithGen(gFile, myGen, onDone) {
                                    speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
                                }
                            } else {
                                speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
                            }
                        }
                    } else {
                        mainHandler.post {
                            speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
                        }
                    }
                }
                return@post
            }
            if (allowTts && cfg != null && hub != null && hub.isConfigured(cfg)) {
                cloudTtsExecutor.execute {
                    if (myGen != playbackGen.get()) return@execute
                    val emoStyle = runCatching {
                        com.family.tuantuantv.TuantuanApp.instance.voiceAssistant.lastNativeAudioTtsStyle
                    }.getOrDefault("warm").ifBlank { "warm" }
                    val gFile = hub.synthesizeExpressiveTtsToFile(cfg, clean, cloudTtsCacheDir, style = emoStyle)
                    mainHandler.post gPost@{
                        if (myGen != playbackGen.get()) return@gPost
                        if (gFile != null && gFile.exists()) {
                            playAudioFileWithGen(
                                file = gFile,
                                myGen = myGen,
                                onDone = onDone,
                                onErrorFallback = {
                                    speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
                                }
                            )
                        } else {
                            speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
                        }
                    }
                }
                return@post
            }
            speakOfflineFallback(clean, myGen, allowTts, fallbackRawResId, speakerId, speed, onDone)
        }
    }

    private fun speakOfflineFallback(
        clean: String,
        myGen: Long,
        allowTts: Boolean,
        fallbackRawResId: Int?,
        speakerId: Int,
        speed: Float,
        onDone: (() -> Unit)?
    ) {
        if (myGen != playbackGen.get()) return
        if (allowTts) {
            val started = neuralTts.speak(
                text = clean,
                speakerId = speakerId,
                speed = speed,
                onStart = {
                    if (myGen == playbackGen.get()) {
                        isSpeakingNow = true
                        onSpeakingStateChanged?.invoke(true)
                    }
                },
                onDone = { completedNaturally ->
                    if (myGen != playbackGen.get()) return@speak
                    isSpeakingNow = false
                    if (completedNaturally) {
                        mainHandler.postDelayed({
                            if (myGen == playbackGen.get()) {
                                onSpeakingStateChanged?.invoke(false)
                                onDone?.invoke()
                            }
                        }, 100L)
                    } else if (ttsAvailable && tts != null) {
                        speakWithSystemTts(clean, myGen, fallbackRawResId, onDone)
                    } else if (fallbackRawResId != null) {
                        speakRaw(fallbackRawResId, onDone)
                    } else {
                        onSpeakingStateChanged?.invoke(false)
                        playMarimba()
                        onDone?.invoke()
                    }
                }
            )
            if (started) return
        }
        if (allowTts && ttsAvailable && tts != null) {
            speakWithSystemTts(clean, myGen, fallbackRawResId, onDone)
        } else if (fallbackRawResId != null) {
            speakRaw(fallbackRawResId, onDone)
        } else {
            isSpeakingNow = false
            onSpeakingStateChanged?.invoke(false)
            playMarimba()
            onDone?.invoke()
        }
    }

    fun playLocalAudioFile(file: File, onDone: (() -> Unit)? = null) {
        mainHandler.post {
            val myGen = stopVoiceInternal()
            playAudioFileWithGen(file, myGen, onDone, onErrorFallback = { onDone?.invoke() })
        }
    }

    private fun playAudioFileWithGen(
        file: File,
        myGen: Long,
        onDone: (() -> Unit)?,
        onErrorFallback: () -> Unit
    ) {
        if (myGen != playbackGen.get()) return
        try {
            val mp = MediaPlayer().apply {
                setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                setDataSource(file.absolutePath)
                setOnCompletionListener {
                    if (myGen != playbackGen.get()) return@setOnCompletionListener
                    stopVoiceInternal()
                    mainHandler.postDelayed({
                        if (myGen + 1L == playbackGen.get()) {
                            onSpeakingStateChanged?.invoke(false)
                            onDone?.invoke()
                        }
                    }, 100L)
                }
                setOnErrorListener { _, _, _ ->
                    if (myGen != playbackGen.get()) return@setOnErrorListener true
                    stopVoiceInternal()
                    onSpeakingStateChanged?.invoke(false)
                    onErrorFallback()
                    true
                }
                prepare()
            }
            mediaPlayer = mp
            isSpeakingNow = true
            onSpeakingStateChanged?.invoke(true)
            mp.start()
            // V35 Phase 0: MediaPlayer 安全看门狗，防漏回调导致 selfSpeaking 滞留锁死麦克风
            val guardMs = try { mp.duration.coerceIn(1000, 12_000) + 1200L } catch (_: Exception) { 9000L }
            mainHandler.postDelayed({
                if (myGen == playbackGen.get() && isSpeakingNow) {
                    Log.w(TAG, "playAudioFileWithGen watchdog forced release after ${guardMs}ms")
                    stopVoiceInternal()
                    onSpeakingStateChanged?.invoke(false)
                    onDone?.invoke()
                }
            }, guardMs)
        } catch (e: Exception) {
            Log.w(TAG, "playAudioFileWithGen failed: ${e.message}")
            isSpeakingNow = false
            onSpeakingStateChanged?.invoke(false)
            onErrorFallback()
        }
    }

    private fun speakWithSystemTts(
        clean: String,
        myGen: Long,
        fallbackRawResId: Int?,
        onDone: (() -> Unit)?
    ) {
        pendingTtsCallback = {
            if (myGen == playbackGen.get()) onDone?.invoke()
        }
        isSpeakingNow = true
        onSpeakingStateChanged?.invoke(true)
        val uid = "tt_${UUID.randomUUID()}"
        val rc = tts?.speak(clean, TextToSpeech.QUEUE_FLUSH, null, uid)
        if (rc != TextToSpeech.SUCCESS) {
            pendingTtsCallback = null
            isSpeakingNow = false
            onSpeakingStateChanged?.invoke(false)
            if (fallbackRawResId != null) speakRaw(fallbackRawResId, onDone) else {
                playMarimba()
                onDone?.invoke()
            }
        }
    }

    private fun loadSfx(key: String, resId: Int) {
        try {
            sfxMap[key] = soundPool.load(context, resId, 1)
        } catch (_: Exception) {
        }
    }

    fun playMarimba() = playSfx("marimba", 0.55f)
    fun playPop() = playSfx("pop", 0.78f)
    fun playWake() = playSfx("wake", 0.75f)
    fun playConfirm() = playSfx("confirm", 0.75f)
    fun playCelebrate() = playSfx("celebrate", 0.85f)
    fun playEyeCareChime() = playSfx("eyecare", 0.65f)
    fun playPentatonicNote(index: Int) = playSfx("note_${index.coerceIn(0, 4)}", 0.88f)

    private fun playSfx(key: String, volume: Float) {
        val id = sfxMap[key] ?: return
        try {
            soundPool.play(id, volume, volume, 1, 0, 1.0f)
        } catch (_: Exception) {
        }
    }

    fun playRandomPraise() {
        val pool = intArrayOf(R.raw.v_praise_1, R.raw.v_praise_2, R.raw.v_praise_3, R.raw.v_praise_4)
        val res = pool[praiseIndex % pool.size]
        praiseIndex++
        speakRaw(res)
    }

    fun speakWordById(cardId: String): Boolean {
        val resId = context.resources.getIdentifier("v_word_$cardId", "raw", context.packageName)
        if (resId != 0) {
            speakRaw(resId)
            return true
        }
        return false
    }

    fun speakRaw(resId: Int, onDone: (() -> Unit)? = null) {
        mainHandler.post {
            val myGen = stopVoiceInternal()
            try {
                isSpeakingNow = true
                onSpeakingStateChanged?.invoke(true)
                val mp = MediaPlayer.create(context, resId)
                if (mp == null) {
                    isSpeakingNow = false
                    onSpeakingStateChanged?.invoke(false)
                    onDone?.invoke()
                    return@post
                }
                mediaPlayer = mp
                mp.setOnCompletionListener {
                    if (myGen != playbackGen.get()) return@setOnCompletionListener
                    stopVoiceInternal()
                    mainHandler.postDelayed({
                        if (myGen + 1L == playbackGen.get()) {
                            onSpeakingStateChanged?.invoke(false)
                            onDone?.invoke()
                        }
                    }, 100L)
                }
                mp.setOnErrorListener { _, _, _ ->
                    if (myGen != playbackGen.get()) return@setOnErrorListener true
                    stopVoiceInternal()
                    onSpeakingStateChanged?.invoke(false)
                    onDone?.invoke()
                    true
                }
                mp.start()
                // V35 Phase 0: speakRaw 安全看门狗，防漏回调导致 selfSpeaking 滞留锁死麦克风
                val guardMs = try { mp.duration.coerceIn(1000, 12_000) + 1200L } catch (_: Exception) { 9000L }
                mainHandler.postDelayed({
                    if (myGen == playbackGen.get() && isSpeakingNow) {
                        Log.w(TAG, "speakRaw watchdog forced release after ${guardMs}ms")
                        stopVoiceInternal()
                        onSpeakingStateChanged?.invoke(false)
                        onDone?.invoke()
                    }
                }, guardMs)
            } catch (e: Exception) {
                Log.w(TAG, "speakRaw failed: ${e.message}")
                isSpeakingNow = false
                onSpeakingStateChanged?.invoke(false)
                onDone?.invoke()
            }
        }
    }

    /** V35 Phase 2: 播报中疑似孩子插话时临时鸭声（Ducking），900ms 内未确认打断则平滑恢复音量 */
    fun duckTemporarily(volume: Float = 0.22f, restoreAfterMs: Long = 900L) {
        mainHandler.post {
            val gen = playbackGen.get()
            val vol = volume.coerceIn(0.05f, 1.0f)
            try {
                mediaPlayer?.setVolume(vol, vol)
            } catch (_: Exception) {
            }
            try {
                streamingTrack?.setVolume(vol)
            } catch (_: Exception) {
            }
            mainHandler.postDelayed({
                if (gen == playbackGen.get() && isSpeakingNow) {
                    try {
                        mediaPlayer?.setVolume(1.0f, 1.0f)
                    } catch (_: Exception) {
                    }
                    try {
                        streamingTrack?.setVolume(1.0f)
                    } catch (_: Exception) {
                    }
                }
            }, restoreAfterMs.coerceIn(250L, 3000L))
        }
    }

    /** V14.0 实时打断（Barge-In）：同步立停 AudioTrack / MediaPlayer / 系统 TTS，不触发旧句的续听回调 */
    fun stopVoiceForBargeIn() {
        playbackGen.incrementAndGet()
        isSpeakingNow = false
        stopStreamingTrack()
        neuralTts.stop()
        mainHandler.post {
            stopVoiceInternal()
            onSpeakingStateChanged?.invoke(false)
        }
    }

    fun stopVoice() {
        playbackGen.incrementAndGet()
        isSpeakingNow = false
        stopStreamingTrack()
        neuralTts.stop()
        mainHandler.post {
            stopVoiceInternal()
            onSpeakingStateChanged?.invoke(false)
        }
    }

    private fun stopVoiceInternal(): Long {
        val wasSpeaking = isSpeakingNow
        val gen = playbackGen.incrementAndGet()
        isSpeakingNow = false
        stopStreamingTrack()
        neuralTts.stop()
        try {
            tts?.stop()
        } catch (_: Exception) {
        }
        pendingTtsCallback = null
        try {
            mediaPlayer?.stop()
        } catch (_: Exception) {
        }
        try {
            mediaPlayer?.release()
        } catch (_: Exception) {
        }
        mediaPlayer = null
        if (wasSpeaking) {
            onSpeakingStateChanged?.invoke(false)
        }
        return gen
    }

    fun release() {
        stopVoiceInternal()
        try {
            cloudTtsExecutor.shutdownNow()
        } catch (_: Exception) {
        }
        neuralTts.release()
        try {
            tts?.shutdown()
        } catch (_: Exception) {
        }
        tts = null
        try {
            soundPool.release()
        } catch (_: Exception) {
        }
    }

    companion object {
        private const val TAG = "VoiceGuidePlayer"
    }
}
