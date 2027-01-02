package com.family.tuantuantv.voice

import android.util.Log
import com.family.tuantuantv.data.AppConfig
import com.google.gson.Gson
import com.google.gson.JsonParser
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.BufferedReader
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.InputStreamReader
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.Base64
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

data class CloudTtsResult(
    val ok: Boolean,
    val mp3File: File? = null,
    val fromCache: Boolean = false,
    val elapsedMs: Long = 0L,
    val error: String = ""
)

/**
 * V22.0 火山引擎豆包在线自然音色 TTS 客户端（Seed-TTS 2.0 HTTP v3 单向流式协议 + 本地磁盘 LRU 缓存 + 熔断自动回落）：
 * - 默认对接 `https://openspeech.bytedance.com/api/v3/tts/unidirectional` + `seed-tts-2.0` + `zh_female_vv_uranus_bigtts`；
 * - 若未单独填 TTS Key，自动复用同一火山控制台的豆包 ASR `x-api-key`；也支持独立 AppID + Access Token；
 * - 本地按 `(speaker + speed + text)` SHA-256 持久化缓存 MP3，高频鼓励语/开课词二次播报 <5ms 且 0 额度；
 * - 连续失败 2 次自动触发 5 分钟熔断保护，瞬间回落端侧 Matcha-TTS，绝不拖慢播报！
 */
object DoubaoCloudTtsClient {

    private const val TAG = "DoubaoCloudTts"
    const val DEFAULT_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
    const val DEFAULT_RESOURCE_ID = "seed-tts-2.0"
    const val DEFAULT_SPEAKER = "zh_female_vv_uranus_bigtts"

    /** V35 Phase 3: 高频童趣过渡语预缓存清单（二次播报 <5ms 且 0 额度） */
    val HIGH_FREQ_PHRASES: List<String> = listOf(
        "我在呢，宝宝想玩什么呀？",
        "好呀，团团放首好听的歌！",
        "团团放温柔的故事陪你睡。",
        "走，咱们去挑个新游戏玩！",
        "太好玩啦，一起去寻宝！",
        "打开魔法画板画彩虹吧！",
        "团团肚子咕噜叫啦，去喂我吧！",
        "马上打开这本绘本！",
        "圆圆真棒！",
        "哇，你好厉害呀！",
        "团团停下啦，宝宝请说～",
        "没听清呀，宝宝再说一遍吧～",
        "好的，咱们回树屋啦！",
        "咱们再听一遍吧！",
        "晚安啦，做个香香的好梦！"
    )

    private val gson = Gson()
    private val jsonMedia = "application/json; charset=utf-8".toMediaType()
    private val httpClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(4, TimeUnit.SECONDS)
            .readTimeout(8, TimeUnit.SECONDS)
            .writeTimeout(5, TimeUnit.SECONDS)
            .build()
    }
    private val consecutiveFailures = AtomicInteger(0)
    private val circuitOpenUntilMs = AtomicLong(0L)

    fun effectiveApiKey(config: AppConfig): String =
        config.cloudTtsApiKey.trim().ifBlank { config.cloudAsrApiKey.trim() }

    fun isConfigured(config: AppConfig): Boolean {
        if (!config.cloudTtsEnabled) return false
        return if (config.cloudTtsAuthMode == "token") {
            config.cloudTtsAppId.isNotBlank() && config.cloudTtsAccessToken.isNotBlank()
        } else {
            effectiveApiKey(config).isNotBlank() ||
                (config.cloudTtsAppId.isNotBlank() && config.cloudTtsAccessToken.isNotBlank())
        }
    }

    fun shouldTryCloudTts(config: AppConfig): Boolean {
        if (!isConfigured(config)) return false
        return System.currentTimeMillis() >= circuitOpenUntilMs.get()
    }

    fun resetCircuitBreaker() {
        consecutiveFailures.set(0)
        circuitOpenUntilMs.set(0L)
    }

    fun buildAuthHeaders(config: AppConfig): Map<String, String> {
        val resourceId = config.cloudTtsResourceId.trim().ifBlank { DEFAULT_RESOURCE_ID }
        val apiKey = effectiveApiKey(config)
        val useApiKey = config.cloudTtsAuthMode == "api_key" ||
            (apiKey.isNotBlank() && config.cloudTtsAccessToken.isBlank())
        return if (useApiKey) {
            mapOf(
                "x-api-key" to apiKey,
                "X-Api-Resource-Id" to resourceId
            )
        } else {
            mapOf(
                "X-Api-App-Id" to config.cloudTtsAppId.trim(),
                "X-Api-Access-Key" to config.cloudTtsAccessToken.trim(),
                "X-Api-Resource-Id" to resourceId
            )
        }
    }

    fun buildRequestJson(
        text: String,
        config: AppConfig,
        speed: Float,
        format: String = "mp3"
    ): String {
        val speaker = config.cloudTtsSpeaker.trim().ifBlank { DEFAULT_SPEAKER }
        val speechRate = ((speed.coerceIn(0.75f, 1.35f) - 1.0f) * 100f).toInt().coerceIn(-50, 50)
        val payload = mapOf(
            "user" to mapOf("uid" to config.petDeviceId.ifBlank { "tuantuan-tv" }),
            "req_params" to mapOf(
                "text" to text,
                "speaker" to speaker,
                "audio_params" to mapOf(
                    "format" to format,
                    "sample_rate" to 24000,
                    "speech_rate" to speechRate
                )
            )
        )
        return gson.toJson(payload)
    }

    /** V35 Phase 3: 将 24kHz 单声道 PCM16 封装为标准 44 字节 RIFF/WAVE（便于本地缓存与单测） */
    fun wrapPcm16ToWav(pcmBytes: ByteArray, sampleRate: Int = 24000, channels: Int = 1): ByteArray {
        val byteRate = sampleRate * channels * 2
        val blockAlign = channels * 2
        val out = ByteBuffer.allocate(44 + pcmBytes.size).order(ByteOrder.LITTLE_ENDIAN)
        out.put("RIFF".toByteArray(Charsets.US_ASCII))
        out.putInt(36 + pcmBytes.size)
        out.put("WAVE".toByteArray(Charsets.US_ASCII))
        out.put("fmt ".toByteArray(Charsets.US_ASCII))
        out.putInt(16)
        out.putShort(1.toShort()) // PCM
        out.putShort(channels.toShort())
        out.putInt(sampleRate)
        out.putInt(byteRate)
        out.putShort(blockAlign.toShort())
        out.putShort(16.toShort())
        out.put("data".toByteArray(Charsets.US_ASCII))
        out.putInt(pcmBytes.size)
        out.put(pcmBytes)
        return out.array()
    }

    fun findCachedFile(text: String, config: AppConfig, cacheDir: File, speed: Float = 0.96f): File? {
        val key = cacheKeyOf(text, config, speed)
        val wav = File(cacheDir, "$key.wav")
        if (wav.exists() && wav.length() > 512L) {
            wav.setLastModified(System.currentTimeMillis())
            return wav
        }
        val mp3 = File(cacheDir, "$key.mp3")
        if (mp3.exists() && mp3.length() > 512L) {
            mp3.setLastModified(System.currentTimeMillis())
            return mp3
        }
        return null
    }

    /**
     * V35 Phase 3: 真流式 PCM TTS —— 首包到达即通过 onPcmChunk 喂给 AudioTrack 开播（体感首音 <400ms），
     * 同时在内存汇聚后落盘 `.wav` 缓存，二次播报 <5ms 零额度。
     */
    fun synthesizeStreamPcm(
        text: String,
        config: AppConfig,
        cacheDir: File,
        speed: Float = 0.96f,
        isCancelled: () -> Boolean = { false },
        onFirstChunk: () -> Unit = {},
        onPcmChunk: (ByteArray) -> Unit = {},
        bypassCircuitBreaker: Boolean = false
    ): CloudTtsResult {
        if (!isConfigured(config)) {
            return CloudTtsResult(ok = false, error = "未配置豆包在线 TTS 密钥")
        }
        if (!bypassCircuitBreaker && System.currentTimeMillis() < circuitOpenUntilMs.get()) {
            return CloudTtsResult(ok = false, error = "豆包TTS熔断保护中")
        }
        cacheDir.mkdirs()
        findCachedFile(text, config, cacheDir, speed)?.let { cached ->
            return CloudTtsResult(ok = true, mp3File = cached, fromCache = true, elapsedMs = 0L)
        }

        val t0 = System.currentTimeMillis()
        val key = cacheKeyOf(text, config, speed)
        val wavFile = File(cacheDir, "$key.wav")
        val url = config.cloudTtsUrl.trim().ifBlank { DEFAULT_URL }
        val reqBody = buildRequestJson(text, config, speed, format = "pcm").toRequestBody(jsonMedia)
        val reqBuilder = Request.Builder().url(url).post(reqBody)
        buildAuthHeaders(config).forEach { (k, v) -> reqBuilder.addHeader(k, v) }

        return try {
            httpClient.newCall(reqBuilder.build()).execute().use { resp ->
                if (!resp.isSuccessful) {
                    val bodyStr = resp.body?.string().orEmpty()
                    if (resp.code == 403 && bodyStr.contains("45000030") &&
                        config.cloudTtsResourceId.trim().ifBlank { DEFAULT_RESOURCE_ID } == DEFAULT_RESOURCE_ID
                    ) {
                        val fallbackCfg = config.copy(cloudTtsResourceId = "volc.service_type.10029")
                        val retry = synthesizeStreamPcm(text, fallbackCfg, cacheDir, speed, isCancelled, onFirstChunk, onPcmChunk, bypassCircuitBreaker = true)
                        if (retry.ok) return retry
                    }
                    onFailureRecorded()
                    return CloudTtsResult(ok = false, elapsedMs = System.currentTimeMillis() - t0, error = "HTTP ${resp.code}: ${bodyStr.take(120)}")
                }
                val stream = resp.body?.byteStream()
                    ?: return CloudTtsResult(ok = false, elapsedMs = System.currentTimeMillis() - t0, error = "响应流为空")
                val allPcm = ByteArrayOutputStream()
                var firstSent = false
                var lastError = ""
                BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { reader ->
                    while (true) {
                        if (isCancelled()) break
                        val rawLine = reader.readLine() ?: break
                        val line = rawLine.trim()
                        if (line.isEmpty() || !line.startsWith("{")) continue
                        try {
                            val obj = JsonParser.parseString(line).asJsonObject
                            val code = obj.get("code")?.takeIf { !it.isJsonNull }?.asInt ?: 0
                            if (code == 20000000) break
                            if (code != 0) {
                                lastError = "豆包TTS错误[$code]: ${obj.get("message")?.takeIf { !it.isJsonNull }?.asString.orEmpty()}"
                                continue
                            }
                            val b64 = obj.get("data")?.takeIf { !it.isJsonNull }?.asString.orEmpty()
                            if (b64.isNotEmpty()) {
                                val pcmChunk = Base64.getDecoder().decode(b64)
                                if (pcmChunk.isNotEmpty()) {
                                    if (!firstSent) {
                                        firstSent = true
                                        Log.i(TAG, "DOUBAO_STREAM_TTS_FIRST_CHUNK ms=${System.currentTimeMillis() - t0} bytes=${pcmChunk.size}")
                                        onFirstChunk()
                                    }
                                    allPcm.write(pcmChunk)
                                    onPcmChunk(pcmChunk)
                                }
                            }
                        } catch (_: Exception) {
                        }
                    }
                }
                val pcmAll = allPcm.toByteArray()
                val elapsed = System.currentTimeMillis() - t0
                if (isCancelled()) {
                    return CloudTtsResult(ok = true, elapsedMs = elapsed)
                }
                if (pcmAll.isEmpty()) {
                    onFailureRecorded()
                    return CloudTtsResult(ok = false, elapsedMs = elapsed, error = lastError.ifBlank { "未收到流式音频数据" })
                }
                consecutiveFailures.set(0)
                circuitOpenUntilMs.set(0L)
                val tmp = File(cacheDir, "$key.wav.tmp")
                tmp.writeBytes(wrapPcm16ToWav(pcmAll, sampleRate = 24000, channels = 1))
                if (wavFile.exists()) wavFile.delete()
                tmp.renameTo(wavFile)
                trimCacheIfNeeded(cacheDir)
                Log.i(TAG, "DOUBAO_STREAM_TTS ok=true ms=$elapsed pcmBytes=${pcmAll.size}")
                CloudTtsResult(ok = true, mp3File = wavFile, fromCache = false, elapsedMs = elapsed)
            }
        } catch (e: Exception) {
            onFailureRecorded()
            CloudTtsResult(ok = false, elapsedMs = System.currentTimeMillis() - t0, error = "流式请求失败: ${e.message}")
        }
    }

    /** V35 Phase 3: 低优先级后台预缓存高频短语，遇熔断立即终止 */
    fun prewarmHighFreqCacheAsync(config: AppConfig, cacheDir: File, speed: Float = 0.96f) {
        if (!shouldTryCloudTts(config)) return
        Thread({
            try {
                Thread.sleep(5000L)
                for (phrase in HIGH_FREQ_PHRASES.distinct()) {
                    if (!shouldTryCloudTts(config)) break
                    if (findCachedFile(phrase, config, cacheDir, speed) != null) continue
                    val res = synthesizeStreamPcm(phrase, config, cacheDir, speed)
                    if (!res.ok) break
                    Thread.sleep(300L)
                }
            } catch (_: Exception) {
            }
        }, "DoubaoTtsPrewarm").apply {
            isDaemon = true
            priority = Thread.MIN_PRIORITY
            start()
        }
    }

    /** 解析火山引擎 v3 单向流式 JSONL 响应，提取拼接后的完整 MP3 字节流（纯函数，JVM 直接单测） */
    fun parseNdjsonAudioChunks(rawBody: String): Pair<ByteArray?, String> {
        val out = ByteArrayOutputStream()
        var lastError = ""
        for (rawLine in rawBody.lineSequence()) {
            val line = rawLine.trim()
            if (line.isEmpty() || !line.startsWith("{")) continue
            try {
                val obj = JsonParser.parseString(line).asJsonObject
                val code = obj.get("code")?.takeIf { !it.isJsonNull }?.asInt ?: 0
                if (code == 20000000) {
                    break
                }
                if (code != 0) {
                    val msg = obj.get("message")?.takeIf { !it.isJsonNull }?.asString.orEmpty()
                    lastError = "豆包TTS错误[$code]: $msg"
                    continue
                }
                val b64 = obj.get("data")?.takeIf { !it.isJsonNull }?.asString.orEmpty()
                if (b64.isNotEmpty()) {
                    out.write(Base64.getDecoder().decode(b64))
                }
            } catch (_: Exception) {
            }
        }
        val bytes = out.toByteArray()
        return if (bytes.isNotEmpty()) {
            bytes to ""
        } else {
            null to lastError.ifBlank { "未收到音频数据" }
        }
    }

    private fun cacheKeyOf(text: String, config: AppConfig, speed: Float): String {
        val raw = "${config.cloudTtsSpeaker}|${config.cloudTtsResourceId}|${"%.2f".format(speed)}|$text"
        val digest = MessageDigest.getInstance("SHA-256").digest(raw.toByteArray(Charsets.UTF_8))
        return digest.take(16).joinToString("") { "%02x".format(it) }
    }

    fun synthesizeToFile(
        text: String,
        config: AppConfig,
        cacheDir: File,
        speed: Float = 0.96f,
        bypassCircuitBreaker: Boolean = false
    ): CloudTtsResult {
        if (!isConfigured(config)) {
            return CloudTtsResult(ok = false, error = "未配置豆包在线 TTS 密钥")
        }
        if (!bypassCircuitBreaker && System.currentTimeMillis() < circuitOpenUntilMs.get()) {
            return CloudTtsResult(ok = false, error = "豆包TTS熔断保护中，已回落本地离线女声")
        }
        cacheDir.mkdirs()
        val key = cacheKeyOf(text, config, speed)
        val cached = File(cacheDir, "$key.mp3")
        if (cached.exists() && cached.length() > 512L) {
            cached.setLastModified(System.currentTimeMillis())
            return CloudTtsResult(ok = true, mp3File = cached, fromCache = true, elapsedMs = 0L)
        }

        val t0 = System.currentTimeMillis()
        val url = config.cloudTtsUrl.trim().ifBlank { DEFAULT_URL }
        val reqBody = buildRequestJson(text, config, speed).toRequestBody(jsonMedia)
        val reqBuilder = Request.Builder().url(url).post(reqBody)
        buildAuthHeaders(config).forEach { (k, v) -> reqBuilder.addHeader(k, v) }

        return try {
            httpClient.newCall(reqBuilder.build()).execute().use { resp ->
                val bodyStr = resp.body?.string().orEmpty()
                val elapsed = System.currentTimeMillis() - t0
                if (!resp.isSuccessful) {
                    // V24.0 若 seed-tts-2.0 返回 403/45000030（当前 Key 未开通 2.0 音色），自动试探 1.0 资源一次并给出清晰提示
                    if (resp.code == 403 && bodyStr.contains("45000030") &&
                        config.cloudTtsResourceId.trim().ifBlank { DEFAULT_RESOURCE_ID } == DEFAULT_RESOURCE_ID
                    ) {
                        val fallbackCfg = config.copy(cloudTtsResourceId = "volc.service_type.10029")
                        val retry = synthesizeToFile(text, fallbackCfg, cacheDir, speed, bypassCircuitBreaker = true)
                        if (retry.ok) return retry
                        onFailureRecorded()
                        return CloudTtsResult(
                            ok = false,
                            elapsedMs = System.currentTimeMillis() - t0,
                            error = "当前豆包 API Key 尚未开通语音合成(TTS)资源(45000030)，已自动无缝回落离线中文女声；如需在线音色请在火山控制台开通豆包语音合成 2.0"
                        )
                    }
                    onFailureRecorded()
                    val msg = "HTTP ${resp.code}: ${bodyStr.take(120)}"
                    Log.w(TAG, "Cloud TTS HTTP error: $msg")
                    return CloudTtsResult(ok = false, elapsedMs = elapsed, error = msg)
                }
                val (mp3Bytes, err) = parseNdjsonAudioChunks(bodyStr)
                if (mp3Bytes == null) {
                    onFailureRecorded()
                    Log.w(TAG, "Cloud TTS parse error: $err")
                    return CloudTtsResult(ok = false, elapsedMs = elapsed, error = err)
                }
                consecutiveFailures.set(0)
                circuitOpenUntilMs.set(0L)
                val tmp = File(cacheDir, "$key.tmp")
                tmp.writeBytes(mp3Bytes)
                if (cached.exists()) cached.delete()
                tmp.renameTo(cached)
                trimCacheIfNeeded(cacheDir)
                Log.i(TAG, "DOUBAO_CLOUD_TTS ok=true ms=$elapsed bytes=${mp3Bytes.size}")
                CloudTtsResult(ok = true, mp3File = cached, fromCache = false, elapsedMs = elapsed)
            }
        } catch (e: Exception) {
            onFailureRecorded()
            val elapsed = System.currentTimeMillis() - t0
            Log.w(TAG, "Cloud TTS exception: ${e.message}")
            CloudTtsResult(ok = false, elapsedMs = elapsed, error = "请求失败: ${e.message}")
        }
    }

    private fun onFailureRecorded() {
        if (consecutiveFailures.incrementAndGet() >= 2) {
            circuitOpenUntilMs.set(System.currentTimeMillis() + 5L * 60_000L)
        }
    }

    private fun trimCacheIfNeeded(cacheDir: File) {
        val files = cacheDir.listFiles { f -> f.isFile && (f.name.endsWith(".mp3") || f.name.endsWith(".wav")) } ?: return
        if (files.size <= 140) return
        files.sortedBy { it.lastModified() }.take(files.size - 100).forEach { it.delete() }
    }
}
