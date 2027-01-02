package com.family.tuantuantv.sync

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Base64
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.CardMastery
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.library.BookLibraryManager
import com.family.tuantuantv.library.BookMediaType
import com.google.gson.Gson
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.BufferedReader
import java.io.ByteArrayOutputStream
import java.io.InputStreamReader
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

data class HubEventMessage(
    val id: String,
    val event: String,
    val dataJson: String
)

data class HubBrainReply(
    val ok: Boolean,
    val reply: String,
    val source: String,
    val revision: Long
)

data class HubPolicyUpdate(
    val sessionLimitMinutes: Int?,
    val extraGrantedMinutes: Int?,
    val eyeCareEnabled: Boolean?
)

data class HubAgentAction(
    val action: String,
    val spoken: String,
    val bookId: String,
    val reason: String
)

data class ProgressivePageState(
    val page: Int,
    val text: String,
    val imageReady: Boolean,
    val audioReady: Boolean,
    val imageUrl: String,
    val audioUrl: String
)

data class ProgressiveBookManifest(
    val bookId: String,
    val title: String,
    val status: String,
    val pageCount: Int,
    val readyPages: Int,
    val kpb2Ready: Boolean,
    val pages: List<ProgressivePageState>,
    val rawJson: String = ""
)

data class TreasureChallenge(
    val challengeId: String,
    val targetCn: String,
    val targetEn: String,
    val promptSpoken: String,
    val hint: String
)

data class TreasureVerifyResult(
    val matched: Boolean,
    val detectedItem: String,
    val praiseSpoken: String,
    val englishTip: String,
    val bonusFact: String,
    val starsAwarded: Int
)

data class HubAudioTurnResult(
    val ok: Boolean,
    val transcript: String,
    val emotion: String,
    val pronunciationScore: Int,
    val pronunciationTip: String,
    val reply: String,
    val source: String,
    val ttsStyle: String = "warm"
)

data class HubDailyStep(
    val slot: String,
    val title: String,
    val detail: String,
    val minutes: Int,
    val tvAction: String,
    val targetEn: String,
    val voiceCmd: String
)

data class HubDailyPlan(
    val date: String,
    val headline: String,
    val voiceSummary: String,
    val parentTip: String,
    val boardHandoffHint: String,
    val totalMinutes: Int,
    val steps: List<HubDailyStep>,
    val source: String
)

data class HubCanonicalState(
    val revision: Long,
    val childName: String,
    val totalStars: Int,
    val booksFinished: Int,
    val gamesCompleted: Int,
    val totalFeeds: Int,
    val totalBaths: Int,
    val totalBrushes: Int,
    val totalTickles: Int,
    val totalLulls: Int,
    val eyeCareStars: Int,
    val stickersMask: Long,
    val head: Int,
    val neck: Int,
    val face: Int,
    val bed: Int,
    val lamp: Int,
    val updatedByTerminal: String
)

data class HubGalleryUploadResult(
    val itemId: String,
    val title: String,
    val aiComment: String,
    val imageUrl: String
)

data class HubBrainTaskResult(
    val ok: Boolean,
    val taskKind: String,
    val reply: String,
    val jsonMap: Map<String, Any?>?,
    val source: String
)

/**
 * V30.1 「一体两端」CT 108 强主库 + 唯一 AI 大脑 + SSE 实时总线客户端。
 * - 零 WebSocket 依赖，复用 OkHttp SSE (`GET /v1/hub/stream`) + HTTP Keep-Alive POST
 * - 所有方法在断网/未配令牌时静默降级，绝不阻塞电视本地体验
 */
class TuantuanHubClient(
    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(3, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(5, TimeUnit.SECONDS)
        .build()
) {
    private val sseClient = http.newBuilder()
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()
    private val gson = Gson()
    private val jsonMedia = "application/json; charset=utf-8".toMediaType()
    private val sseRunning = AtomicBoolean(false)
    @Volatile
    private var sseCall: okhttp3.Call? = null
    @Volatile
    private var lastEventId: String = "0"

    fun isConfigured(config: AppConfig): Boolean =
        config.petServerUrl.trim().isNotBlank() && config.petDeviceToken.trim().length >= 32

    private fun baseUrl(config: AppConfig): String = config.petServerUrl.trim().trimEnd('/')

    private fun deviceId(config: AppConfig): String = config.petDeviceId.trim().ifBlank { "tv-aris780d" }

    private fun authRequestBuilder(config: AppConfig, path: String): Request.Builder =
        Request.Builder()
            .url("${baseUrl(config)}$path")
            .header("Authorization", "Bearer ${config.petDeviceToken.trim()}")
            .header("X-Pet-Device-Id", deviceId(config))

    fun fetchCanonicalState(config: AppConfig): Map<String, Any?>? {
        if (!isConfigured(config)) return null
        return try {
            val req = authRequestBuilder(config, "/v1/pet/state").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                @Suppress("UNCHECKED_CAST")
                gson.fromJson(resp.body?.string().orEmpty(), Map::class.java) as? Map<String, Any?>
            }
        } catch (_: Exception) {
            null
        }
    }

    fun postEventAsync(
        config: AppConfig,
        kind: String,
        payload: Map<String, Any?> = emptyMap(),
        eventId: String = "tv-${UUID.randomUUID().toString().replace("-", "").take(16)}"
    ) {
        if (!isConfigured(config)) return
        thread(name = "HubEventPost", isDaemon = true) {
            try {
                val body = gson.toJson(
                    mapOf(
                        "terminal_id" to deviceId(config),
                        "event_id" to eventId,
                        "kind" to kind,
                        "payload" to payload
                    )
                )
                val req = authRequestBuilder(config, "/v1/pet/events")
                    .post(body.toRequestBody(jsonMedia))
                    .build()
                http.newCall(req).execute().use { /* fire-and-forget */ }
            } catch (_: Exception) {
            }
        }
    }

    fun askAgentOrNull(
        config: AppConfig,
        question: String,
        speakerName: String = "",
        emotion: String = ""
    ): HubBrainReply? {
        if (!isConfigured(config) || question.isBlank()) return null
        return try {
            val body = gson.toJson(
                mapOf(
                    "question" to question,
                    "terminal_id" to deviceId(config),
                    "speaker_name" to speakerName,
                    "emotion" to emotion
                )
            )
            val client = http.newBuilder().readTimeout(6, TimeUnit.SECONDS).build()
            val req = authRequestBuilder(config, "/v1/brain/agent")
                .post(body.toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val raw = resp.body?.string().orEmpty()
                val map = gson.fromJson(raw, Map::class.java) ?: return null
                if (map["ok"] != true) return null
                val reply = (map["reply"] as? String)?.trim().orEmpty()
                if (reply.isBlank()) return null
                HubBrainReply(
                    ok = true,
                    reply = reply,
                    source = (map["source"] as? String).orEmpty().ifBlank { "ct108_agent" },
                    revision = 0L
                )
            }
        } catch (_: Exception) {
            null
        }
    }

    fun askBrainOrNull(
        config: AppConfig,
        question: String,
        speakerName: String = "",
        speakerRole: String = "child",
        emotion: String = ""
    ): HubBrainReply? {
        if (!isConfigured(config) || question.isBlank()) return null
        return try {
            val body = gson.toJson(
                mapOf(
                    "terminal_id" to deviceId(config),
                    "question" to question.take(240),
                    "speaker_name" to speakerName,
                    "speaker_role" to speakerRole,
                    "emotion" to emotion
                )
            )
            val client = http.newBuilder().readTimeout(5, TimeUnit.SECONDS).build()
            val req = authRequestBuilder(config, "/v1/brain/chat")
                .post(body.toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val raw = resp.body?.string().orEmpty()
                val parsed = parseBrainReply(raw)
                if (parsed?.ok == true && parsed.reply.isNotBlank()) parsed else null
            }
        } catch (_: Exception) {
            null
        }
    }

    fun postPresenceAsync(
        config: AppConfig,
        scene: String,
        foreground: Boolean,
        speaking: Boolean,
        bookId: String = "",
        page: Int = 0,
        sessionMinutes: Int = 0
    ) {
        if (!isConfigured(config)) return
        thread(name = "HubPresencePost", isDaemon = true) {
            try {
                val body = gson.toJson(
                    mapOf(
                        "terminal_id" to deviceId(config),
                        "scene" to scene,
                        "foreground" to foreground,
                        "speaking" to speaking,
                        "book_id" to bookId,
                        "page" to page,
                        "session_minutes" to sessionMinutes.coerceIn(0, 600),
                        "remote_ready" to foreground
                    )
                )
                val req = authRequestBuilder(config, "/v1/hub/presence")
                    .post(body.toRequestBody(jsonMedia))
                    .build()
                http.newCall(req).execute().use { /* fire-and-forget */ }
            } catch (_: Exception) {
            }
        }
    }

    fun postHandoffAsync(
        config: AppConfig,
        toTerminal: String = "board_565",
        kind: String = "book",
        payload: Map<String, Any?> = emptyMap()
    ) {
        if (!isConfigured(config)) return
        thread(name = "HubHandoffPost", isDaemon = true) {
            try {
                val body = gson.toJson(
                    mapOf(
                        "from_terminal" to deviceId(config),
                        "to_terminal" to toTerminal,
                        "kind" to kind,
                        "payload" to payload
                    )
                )
                val req = authRequestBuilder(config, "/v1/hub/handoff")
                    .post(body.toRequestBody(jsonMedia))
                    .build()
                http.newCall(req).execute().use { /* fire-and-forget */ }
            } catch (_: Exception) {
            }
        }
    }

    fun fetchGallery(config: AppConfig, limit: Int = 30): List<Map<String, Any?>> {
        if (!isConfigured(config)) return emptyList()
        return try {
            val req = authRequestBuilder(config, "/v1/gallery?limit=$limit").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return emptyList()
                @Suppress("UNCHECKED_CAST")
                val parsed = gson.fromJson(resp.body?.string().orEmpty(), Map::class.java) as? Map<String, Any?>
                @Suppress("UNCHECKED_CAST")
                (parsed?.get("items") as? List<Map<String, Any?>>).orEmpty()
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun fetchState(config: AppConfig): HubCanonicalState? {
        if (!isConfigured(config)) return null
        return try {
            val req = authRequestBuilder(config, "/v1/pet/state").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseCanonicalState(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun fetchPolicy(config: AppConfig): HubPolicyUpdate? {
        if (!isConfigured(config)) return null
        return try {
            val req = authRequestBuilder(config, "/v1/hub/policy").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parsePolicyUpdate(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun uploadGalleryAndPraise(
        config: AppConfig,
        title: String,
        imageJpegB64: String,
        fallbackComment: String
    ): HubGalleryUploadResult? {
        if (!isConfigured(config) || imageJpegB64.isBlank()) return null
        return try {
            val body = gson.toJson(
                mapOf(
                    "source_terminal" to "tv_draw",
                    "title" to title,
                    "image_b64" to imageJpegB64,
                    "mime_type" to "image/jpeg",
                    "ai_comment" to fallbackComment,
                    "request_ai_praise" to true
                )
            )
            val uploadHttp = http.newBuilder().readTimeout(22, TimeUnit.SECONDS).build()
            val req = authRequestBuilder(config, "/v1/gallery")
                .post(body.toRequestBody(jsonMedia))
                .build()
            uploadHttp.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseGalleryUploadResult(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun downloadGalleryImageBitmap(config: AppConfig, imageUrl: String): Bitmap? {
        if (!isConfigured(config) || imageUrl.isBlank()) return null
        return try {
            val path = if (imageUrl.startsWith("/")) imageUrl else "/$imageUrl"
            val req = authRequestBuilder(config, path).get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val bytes = resp.body?.bytes() ?: return null
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            }
        } catch (_: Exception) {
            null
        }
    }

    fun pushMasteryAsync(config: AppConfig, items: List<CardMastery>) {
        if (!isConfigured(config) || items.isEmpty()) return
        thread(name = "HubMasteryPush", isDaemon = true) {
            try {
                val payload = mapOf(
                    "items" to items.take(100).map { m ->
                        mapOf(
                            "card_id" to m.cardId,
                            "domain" to "english",
                            "theme" to m.theme,
                            "seen_count" to m.seenCount,
                            "quiz_hits" to m.quizHits,
                            "quiz_misses" to m.quizMisses,
                            "mastery_score" to m.masteryScore,
                            "last_seen_date" to m.lastSeenDate,
                            "next_review_date" to m.nextReviewDate
                        )
                    }
                )
                val req = authRequestBuilder(config, "/v1/learning/mastery")
                    .post(gson.toJson(payload).toRequestBody(jsonMedia))
                    .build()
                http.newCall(req).execute().use { /* fire-and-forget */ }
            } catch (_: Exception) {
            }
        }
    }

    fun fetchMastery(config: AppConfig): List<Map<String, Any?>> {
        if (!isConfigured(config)) return emptyList()
        return try {
            val req = authRequestBuilder(config, "/v1/learning/mastery?domain=english").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return emptyList()
                @Suppress("UNCHECKED_CAST")
                val parsed = gson.fromJson(resp.body?.string().orEmpty(), Map::class.java) as? Map<String, Any?>
                @Suppress("UNCHECKED_CAST")
                (parsed?.get("items") as? List<Map<String, Any?>>).orEmpty()
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun renderAndPushBookToHubAsync(
        config: AppConfig,
        book: BookItem,
        libraryManager: BookLibraryManager,
        pageTimestampsMs: Map<Int, Long> = emptyMap(),
        maxPages: Int = 16
    ) {
        if (!isConfigured(config)) return
        if (book.mediaType != BookMediaType.PDF && book.mediaType != BookMediaType.IMAGE_FOLDER) return
        val safeId = sanitizeBookId(book.id)
        thread(name = "HubBookBuild", isDaemon = true) {
            try {
                val pagesPayload = mutableListOf<Map<String, String>>()
                if (book.mediaType == BookMediaType.PDF) {
                    val pdfFile = libraryManager.ensureLocalFile(config, book.sourceType, book.remotePath) ?: return@thread
                    var total = 1
                    var idx = 0
                    while (idx < maxPages && idx < total) {
                        val (bmp, count) = libraryManager.renderPdfPageBitmap(pdfFile, idx, targetWidth = 800)
                        if (count > 0) total = count
                        if (bmp != null) {
                            val b64 = bitmapToJpegBase64(bmp)
                            bmp.recycle()
                            val tsSec = pageTimestampsMs[idx]?.let { " [t=${it / 1000}s]" }.orEmpty()
                            pagesPayload.add(mapOf("image_b64" to b64, "text" to "${book.displayTitle} 第${idx + 1}页$tsSec"))
                        }
                        idx++
                    }
                } else {
                    for ((idx, p) in book.pages.take(maxPages).withIndex()) {
                        if (p.imagePath.startsWith("asset://")) continue
                        val file = libraryManager.ensureLocalFile(config, book.sourceType, p.imagePath) ?: continue
                        val rawBmp = BitmapFactory.decodeFile(file.absolutePath) ?: continue
                        val b64 = bitmapToJpegBase64(rawBmp)
                        rawBmp.recycle()
                        val tsSec = pageTimestampsMs[idx]?.let { " [t=${it / 1000}s]" }.orEmpty()
                        val cap = p.captionText?.ifBlank { "${book.displayTitle} 第${idx + 1}页" } ?: "${book.displayTitle} 第${idx + 1}页"
                        pagesPayload.add(mapOf("image_b64" to b64, "text" to "$cap$tsSec"))
                    }
                }
                if (pagesPayload.isEmpty()) return@thread
                val body = mapOf(
                    "book_id" to safeId,
                    "title" to book.displayTitle,
                    "category" to book.category,
                    "sub_category" to book.subCategory,
                    "media_type" to book.mediaType.name,
                    "audio_mode" to book.audioMode.name,
                    "page_timestamps" to pageTimestampsMs.mapKeys { it.key.toString() },
                    "pages" to pagesPayload,
                    "terminal_id" to deviceId(config)
                )
                val uploadClient = http.newBuilder().writeTimeout(30, TimeUnit.SECONDS).readTimeout(45, TimeUnit.SECONDS).build()
                val req = authRequestBuilder(config, "/v1/books/build")
                    .post(gson.toJson(body).toRequestBody(jsonMedia))
                    .build()
                uploadClient.newCall(req).execute().use { /* fire-and-forget */ }
            } catch (_: Exception) {
            }
        }
    }

    private fun bitmapToJpegBase64(src: Bitmap): String {
        val maxW = 800
        val bmp = if (src.width > maxW) {
            val h = (src.height.toFloat() * maxW / src.width.coerceAtLeast(1)).toInt().coerceAtLeast(1)
            Bitmap.createScaledBitmap(src, maxW, h, true)
        } else src
        val out = ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.JPEG, 78, out)
        if (bmp !== src) bmp.recycle()
        return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }

    fun startSseStream(configProvider: () -> AppConfig, onEvent: (HubEventMessage) -> Unit) {
        if (!sseRunning.compareAndSet(false, true)) return
        thread(name = "TuantuanHubSse", isDaemon = true) {
            var backoffMs = 1000L
            while (sseRunning.get()) {
                val cfg = configProvider()
                if (!isConfigured(cfg)) {
                    sleepQuietly(5000L)
                    continue
                }
                try {
                    val reqBuilder = authRequestBuilder(cfg, "/v1/hub/stream")
                        .header("Accept", "text/event-stream")
                        .get()
                    if (lastEventId != "0") {
                        reqBuilder.header("Last-Event-ID", lastEventId)
                    }
                    val call = sseClient.newCall(reqBuilder.build())
                    sseCall = call
                    call.execute().use { resp ->
                        if (resp.isSuccessful) {
                            backoffMs = 1000L
                            val reader = BufferedReader(InputStreamReader(resp.body!!.byteStream(), Charsets.UTF_8))
                            var id = lastEventId
                            var eventName = "message"
                            val dataBuf = StringBuilder()
                            while (sseRunning.get()) {
                                val line = reader.readLine() ?: break
                                when {
                                    line.startsWith(":") -> Unit
                                    line.startsWith("id:") -> id = line.substring(3).trim()
                                    line.startsWith("event:") -> eventName = line.substring(6).trim()
                                    line.startsWith("data:") -> {
                                        if (dataBuf.isNotEmpty()) dataBuf.append('\n')
                                        dataBuf.append(line.substring(5).trim())
                                    }
                                    line.isEmpty() && dataBuf.isNotEmpty() -> {
                                        lastEventId = id
                                        onEvent(HubEventMessage(id, eventName, dataBuf.toString()))
                                        eventName = "message"
                                        dataBuf.setLength(0)
                                    }
                                }
                            }
                        }
                    }
                } catch (_: Exception) {
                } finally {
                    sseCall = null
                }
                if (sseRunning.get()) {
                    sleepQuietly(backoffMs)
                    backoffMs = (backoffMs * 2L).coerceAtMost(15_000L)
                }
            }
        }
    }

    fun stopSseStream() {
        sseRunning.set(false)
        sseCall?.cancel()
        sseCall = null
    }

    fun restartSseStream(configProvider: () -> AppConfig, onEvent: (HubEventMessage) -> Unit) {
        stopSseStream()
        // Allow previous loop a moment to exit before opening a fresh SSE call
        thread(name = "HubSseRestart", isDaemon = true) {
            sleepQuietly(250L)
            startSseStream(configProvider, onEvent)
        }
    }

    fun runBrainTask(
        config: AppConfig,
        taskKind: String,
        question: String = "",
        imageBase64: String? = null,
        context: Map<String, Any?> = emptyMap(),
        timeoutSec: Long = 12L
    ): HubBrainTaskResult? {
        if (!isConfigured(config)) return null
        return try {
            val bodyMap = mutableMapOf<String, Any?>(
                "task_kind" to taskKind,
                "context" to context
            )
            if (question.isNotBlank()) bodyMap["question"] = question
            if (!imageBase64.isNullOrBlank()) {
                bodyMap["image_b64"] = imageBase64
                bodyMap["mime_type"] = "image/jpeg"
            }
            val client = http.newBuilder()
                .readTimeout(timeoutSec.coerceIn(3L, 20L), TimeUnit.SECONDS)
                .build()
            val req = authRequestBuilder(config, "/v1/brain/task")
                .post(gson.toJson(bodyMap).toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseBrainTaskResult(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun sleepQuietly(ms: Long) {
        try {
            Thread.sleep(ms)
        } catch (_: InterruptedException) {
        }
    }

    companion object {
        const val SECRET_MASK = "***"

        fun parseBrainReply(rawJson: String): HubBrainReply? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                val ok = (map["ok"] as? Boolean) ?: false
                val reply = (map["reply"] as? String).orEmpty()
                val source = (map["source"] as? String).orEmpty()
                val rev = (map["revision"] as? Number)?.toLong() ?: 0L
                HubBrainReply(ok, reply, source, rev)
            } catch (_: Exception) {
                null
            }
        }

        fun parseSseBlock(block: String): HubEventMessage? {
            var id = "0"
            var event = "message"
            val data = StringBuilder()
            block.lineSequence().forEach { line ->
                when {
                    line.startsWith(":") -> Unit
                    line.startsWith("id:") -> id = line.substring(3).trim()
                    line.startsWith("event:") -> event = line.substring(6).trim()
                    line.startsWith("data:") -> {
                        if (data.isNotEmpty()) data.append('\n')
                        data.append(line.substring(5).trim())
                    }
                }
            }
            return if (data.isNotEmpty()) HubEventMessage(id, event, data.toString()) else null
        }

        fun maskConfigSecrets(config: AppConfig): AppConfig = config.copy(
            smbPassword = if (config.smbPassword.isNotBlank()) SECRET_MASK else "",
            petDeviceToken = if (config.petDeviceToken.isNotBlank()) SECRET_MASK else "",
            aiLlmApiKey = if (config.aiLlmApiKey.isNotBlank()) SECRET_MASK else "",
            cloudAsrApiKey = if (config.cloudAsrApiKey.isNotBlank()) SECRET_MASK else "",
            cloudAsrAccessToken = if (config.cloudAsrAccessToken.isNotBlank()) SECRET_MASK else "",
            cloudTtsApiKey = if (config.cloudTtsApiKey.isNotBlank()) SECRET_MASK else "",
            cloudTtsAccessToken = if (config.cloudTtsAccessToken.isNotBlank()) SECRET_MASK else "",
            geminiApiKey = if (config.geminiApiKey.isNotBlank()) SECRET_MASK else ""
        )

        fun resolveSecretUpdate(incoming: Any?, current: String): String {
            val s = (incoming as? String)?.trim() ?: return current
            return if (s == SECRET_MASK) current else s
        }

        fun mapRemoteKeyToAction(key: String): AppAction? = when (key.trim().uppercase()) {
            "NEXT" -> AppAction.NextPage
            "PREV" -> AppAction.PrevPage
            "CONFIRM" -> AppAction.SelectHighlighted
            "BACK" -> AppAction.NavigateBack
            "PAUSE" -> AppAction.TogglePause
            "REPLAY" -> AppAction.ReplayAudio
            "HOME" -> AppAction.GoTreehouse
            "VOL_UP" -> AppAction.VolumeDelta(1)
            "VOL_DOWN" -> AppAction.VolumeDelta(-1)
            "CHOICE_1" -> AppAction.SelectIndex(1)
            "CHOICE_2" -> AppAction.SelectIndex(2)
            "CHOICE_3" -> AppAction.SelectIndex(3)
            else -> null
        }

        fun mapTvLaunchAction(actionName: String): AppAction? = when (actionName.trim()) {
            "OpenMagicDraw" -> AppAction.OpenMagicDraw
            "OpenSportHub" -> AppAction.OpenSportHub
            "OpenBookShelf" -> AppAction.OpenBookShelf
            "OpenRhythmBand" -> AppAction.OpenRhythmBand
            "OpenLogicMath" -> AppAction.OpenLogicMath
            "OpenFlashcards" -> AppAction.OpenFlashcards()
            "OpenCare" -> AppAction.OpenCare()
            "OpenBedtimeDiary" -> AppAction.GoSleepDiary
            "OpenAudioListen" -> AppAction.OpenAudioListen()
            "OpenTreasureHunt" -> AppAction.OpenTreasureHunt
            "GoTreehouse" -> AppAction.GoTreehouse
            else -> null
        }

        fun parseAgentAction(dataJson: String): HubAgentAction? {
            if (dataJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(dataJson, Map::class.java) ?: return null
                val act = (map["action"] as? String)?.trim().orEmpty()
                if (act.isBlank()) return null
                HubAgentAction(
                    action = act,
                    spoken = (map["spoken"] as? String)?.trim().orEmpty(),
                    bookId = (map["book_id"] as? String)?.trim().orEmpty(),
                    reason = (map["reason"] as? String)?.trim().orEmpty()
                )
            } catch (_: Exception) {
                null
            }
        }

        fun parsePolicyUpdate(dataJson: String): HubPolicyUpdate? {
            if (dataJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(dataJson, Map::class.java) ?: return null
                val limit = (map["session_limit_min"] as? Number)?.toInt()?.coerceIn(5, 120)
                val extra = (map["extra_granted_min"] as? Number)?.toInt()?.coerceIn(0, 120)
                val eyeCare = map["eye_care_enabled"] as? Boolean
                if (limit == null && extra == null && eyeCare == null) null
                else HubPolicyUpdate(limit, extra, eyeCare)
            } catch (_: Exception) {
                null
            }
        }

        fun parseCanonicalState(rawJson: String): HubCanonicalState? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                @Suppress("UNCHECKED_CAST")
                val stateMap = (map["state"] as? Map<String, Any?>) ?: (map as Map<String, Any?>)
                @Suppress("UNCHECKED_CAST")
                val outfit = (stateMap["outfit"] as? Map<String, Any?>).orEmpty()
                val rev = (stateMap["revision"] as? Number)?.toLong() ?: return null
                HubCanonicalState(
                    revision = rev,
                    childName = (stateMap["child_name"] as? String).orEmpty(),
                    totalStars = (stateMap["total_stars"] as? Number)?.toInt() ?: 0,
                    booksFinished = (stateMap["books_finished"] as? Number)?.toInt() ?: 0,
                    gamesCompleted = (stateMap["games_completed"] as? Number)?.toInt() ?: 0,
                    totalFeeds = (stateMap["total_feeds"] as? Number)?.toInt() ?: 0,
                    totalBaths = (stateMap["total_baths"] as? Number)?.toInt() ?: 0,
                    totalBrushes = (stateMap["total_brushes"] as? Number)?.toInt() ?: 0,
                    totalTickles = (stateMap["total_tickles"] as? Number)?.toInt() ?: 0,
                    totalLulls = (stateMap["total_lulls"] as? Number)?.toInt() ?: 0,
                    eyeCareStars = (stateMap["eye_care_stars"] as? Number)?.toInt() ?: 0,
                    stickersMask = (stateMap["stickers_mask"] as? Number)?.toLong() ?: 0L,
                    head = (outfit["head"] as? Number)?.toInt() ?: 0,
                    neck = (outfit["neck"] as? Number)?.toInt() ?: 0,
                    face = (outfit["face"] as? Number)?.toInt() ?: 0,
                    bed = (outfit["bed"] as? Number)?.toInt() ?: 0,
                    lamp = (outfit["lamp"] as? Number)?.toInt() ?: 0,
                    updatedByTerminal = (stateMap["updated_by_terminal"] as? String).orEmpty()
                )
            } catch (_: Exception) {
                null
            }
        }

        fun parseGalleryUploadResult(rawJson: String): HubGalleryUploadResult? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                val itemId = (map["item_id"] as? String).orEmpty()
                if (itemId.isBlank()) return null
                HubGalleryUploadResult(
                    itemId = itemId,
                    title = (map["title"] as? String).orEmpty(),
                    aiComment = (map["ai_comment"] as? String).orEmpty(),
                    imageUrl = (map["image_url"] as? String).orEmpty()
                )
            } catch (_: Exception) {
                null
            }
        }

        fun parseBrainTaskResult(rawJson: String): HubBrainTaskResult? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                val ok = (map["ok"] as? Boolean) ?: false
                @Suppress("UNCHECKED_CAST")
                val jmap = map["json"] as? Map<String, Any?>
                HubBrainTaskResult(
                    ok = ok,
                    taskKind = (map["task_kind"] as? String).orEmpty(),
                    reply = (map["reply"] as? String).orEmpty(),
                    jsonMap = jmap,
                    source = (map["source"] as? String).orEmpty()
                )
            } catch (_: Exception) {
                null
            }
        }

        fun sanitizeBookId(rawId: String): String {
            val cleaned = rawId.trim().lowercase().replace(Regex("[^a-z0-9_-]+"), "_").trim('_', '-')
            return if (cleaned.length >= 3 && cleaned[0].isLetterOrDigit()) {
                cleaned.take(63)
            } else {
                val md = MessageDigest.getInstance("SHA-256").digest(rawId.toByteArray(Charsets.UTF_8))
                "b_" + md.take(5).joinToString("") { "%02x".format(it) }
            }
        }

        fun mergeMasteryFromHub(
            local: Map<String, CardMastery>,
            remote: List<Map<String, Any?>>
        ): List<CardMastery> {
            val out = mutableListOf<CardMastery>()
            for (raw in remote) {
                val cardId = (raw["card_id"] as? String)?.trim().orEmpty()
                if (cardId.isBlank()) continue
                val cur = local[cardId]
                val theme = (raw["theme"] as? String)?.takeIf { it.isNotBlank() } ?: cur?.theme.orEmpty()
                val seen = maxOf(cur?.seenCount ?: 0, (raw["seen_count"] as? Number)?.toInt() ?: 0)
                val hits = maxOf(cur?.quizHits ?: 0, (raw["quiz_hits"] as? Number)?.toInt() ?: 0)
                val misses = maxOf(cur?.quizMisses ?: 0, (raw["quiz_misses"] as? Number)?.toInt() ?: 0)
                val remoteDate = (raw["last_seen_date"] as? String).orEmpty()
                val localDate = cur?.lastSeenDate.orEmpty()
                val useRemote = cur == null || remoteDate > localDate ||
                    (remoteDate == localDate && ((raw["mastery_score"] as? Number)?.toInt() ?: 0) > cur.masteryScore)
                val score = if (useRemote) ((raw["mastery_score"] as? Number)?.toInt() ?: 0).coerceIn(0, 100) else cur!!.masteryScore
                val nextRev = if (useRemote) (raw["next_review_date"] as? String).orEmpty() else cur!!.nextReviewDate
                val lastSeen = if (useRemote) remoteDate else localDate
                out.add(CardMastery(cardId, theme, seen, hits, misses, score, lastSeen, nextRev))
            }
            return out
        }

        fun parseProgressiveBook(rawJson: String): ProgressiveBookManifest? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                val bookId = (map["book_id"] as? String).orEmpty()
                if (bookId.isBlank()) return null
                val rawPages = map["pages"] as? List<*> ?: emptyList<Any>()
                val pages = rawPages.mapNotNull { el ->
                    val pm = el as? Map<*, *> ?: return@mapNotNull null
                    ProgressivePageState(
                        page = (pm["page"] as? Number)?.toInt() ?: 1,
                        text = (pm["text"] as? String).orEmpty(),
                        imageReady = (pm["image_ready"] as? Boolean) ?: false,
                        audioReady = (pm["audio_ready"] as? Boolean) ?: false,
                        imageUrl = (pm["image_url"] as? String).orEmpty(),
                        audioUrl = (pm["audio_url"] as? String).orEmpty()
                    )
                }
                ProgressiveBookManifest(
                    bookId = bookId,
                    title = (map["title"] as? String).orEmpty().ifBlank { "AI绘本" },
                    status = (map["status"] as? String).orEmpty().ifBlank { "generating" },
                    pageCount = (map["page_count"] as? Number)?.toInt() ?: pages.size,
                    readyPages = (map["ready_pages"] as? Number)?.toInt() ?: 0,
                    kpb2Ready = (map["kpb2_ready"] as? Boolean) ?: false,
                    pages = pages,
                    rawJson = rawJson
                )
            } catch (_: Exception) {
                null
            }
        }

        fun parseProgressiveBookList(rawJson: String): List<ProgressiveBookManifest> {
            if (rawJson.isBlank()) return emptyList()
            return try {
                val root = Gson().fromJson(rawJson, Map::class.java) ?: return emptyList()
                val items = root["items"] as? List<*> ?: return emptyList()
                val out = mutableListOf<ProgressiveBookManifest>()
                val gsonLocal = Gson()
                for (el in items) {
                    val m = el as? Map<*, *> ?: continue
                    val parsed = parseProgressiveBook(gsonLocal.toJson(m))
                    if (parsed != null) out.add(parsed)
                }
                out
            } catch (_: Exception) {
                emptyList()
            }
        }

        fun parseTreasureChallenge(rawJson: String): TreasureChallenge? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                val cid = (map["challenge_id"] as? String).orEmpty()
                if (cid.isBlank()) return null
                TreasureChallenge(
                    challengeId = cid,
                    targetCn = (map["target_cn"] as? String).orEmpty(),
                    targetEn = (map["target_en"] as? String).orEmpty(),
                    promptSpoken = (map["prompt_spoken"] as? String).orEmpty(),
                    hint = (map["hint"] as? String).orEmpty()
                )
            } catch (_: Exception) {
                null
            }
        }

        fun parseTreasureVerify(rawJson: String): TreasureVerifyResult? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                TreasureVerifyResult(
                    matched = (map["matched"] as? Boolean) ?: false,
                    detectedItem = (map["detected_item"] as? String).orEmpty(),
                    praiseSpoken = (map["praise_spoken"] as? String).orEmpty(),
                    englishTip = (map["english_tip"] as? String).orEmpty(),
                    bonusFact = (map["bonus_fact"] as? String).orEmpty(),
                    starsAwarded = (map["stars_awarded"] as? Number)?.toInt() ?: 0
                )
            } catch (_: Exception) {
                null
            }
        }

        fun encodeFloatPcmToWavBytes(samples: FloatArray, sampleRate: Int): ByteArray {
            val sr = sampleRate.coerceIn(8000, 48000)
            val dataBytes = samples.size * 2
            val out = java.io.ByteArrayOutputStream(44 + dataBytes)
            fun writeLe32(v: Int) {
                out.write(v and 0xFF)
                out.write((v ushr 8) and 0xFF)
                out.write((v ushr 16) and 0xFF)
                out.write((v ushr 24) and 0xFF)
            }
            fun writeLe16(v: Int) {
                out.write(v and 0xFF)
                out.write((v ushr 8) and 0xFF)
            }
            out.write("RIFF".toByteArray(Charsets.US_ASCII))
            writeLe32(36 + dataBytes)
            out.write("WAVE".toByteArray(Charsets.US_ASCII))
            out.write("fmt ".toByteArray(Charsets.US_ASCII))
            writeLe32(16)
            writeLe16(1)
            writeLe16(1)
            writeLe32(sr)
            writeLe32(sr * 2)
            writeLe16(2)
            writeLe16(16)
            out.write("data".toByteArray(Charsets.US_ASCII))
            writeLe32(dataBytes)
            for (s in samples) {
                val pcm = (s.coerceIn(-1f, 1f) * 32767f).toInt().coerceIn(-32768, 32767)
                writeLe16(pcm)
            }
            return out.toByteArray()
        }

        fun parseAudioTurnResult(rawJson: String): HubAudioTurnResult? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                HubAudioTurnResult(
                    ok = (map["ok"] as? Boolean) ?: false,
                    transcript = (map["transcript"] as? String).orEmpty(),
                    emotion = (map["emotion"] as? String).orEmpty().ifBlank { "calm" },
                    pronunciationScore = (map["pronunciation_score"] as? Number)?.toInt() ?: 0,
                    pronunciationTip = (map["pronunciation_tip"] as? String).orEmpty(),
                    reply = (map["reply"] as? String).orEmpty(),
                    source = (map["source"] as? String).orEmpty(),
                    ttsStyle = (map["tts_style"] as? String).orEmpty().ifBlank { "warm" }
                )
            } catch (_: Exception) {
                null
            }
        }

        fun parseDailyPlan(rawJson: String): HubDailyPlan? {
            if (rawJson.isBlank()) return null
            return try {
                val map = Gson().fromJson(rawJson, Map::class.java) ?: return null
                val rawSteps = map["steps"] as? List<*> ?: return null
                val steps = rawSteps.mapNotNull { el ->
                    val sm = el as? Map<*, *> ?: return@mapNotNull null
                    HubDailyStep(
                        slot = (sm["slot"] as? String).orEmpty(),
                        title = (sm["title"] as? String).orEmpty(),
                        detail = (sm["detail"] as? String).orEmpty(),
                        minutes = (sm["minutes"] as? Number)?.toInt() ?: 3,
                        tvAction = (sm["tv_action"] as? String).orEmpty(),
                        targetEn = (sm["target_en"] as? String).orEmpty(),
                        voiceCmd = (sm["voice_cmd"] as? String).orEmpty()
                    )
                }
                if (steps.isEmpty()) return null
                HubDailyPlan(
                    date = (map["date"] as? String).orEmpty(),
                    headline = (map["headline"] as? String).orEmpty(),
                    voiceSummary = (map["voice_summary"] as? String).orEmpty(),
                    parentTip = (map["parent_tip"] as? String).orEmpty(),
                    boardHandoffHint = (map["board_handoff_hint"] as? String).orEmpty(),
                    totalMinutes = (map["total_minutes"] as? Number)?.toInt() ?: 10,
                    steps = steps,
                    source = (map["source"] as? String).orEmpty()
                )
            } catch (_: Exception) {
                null
            }
        }
    }

    fun runNativeAudioTurn(
        config: AppConfig,
        samples: FloatArray,
        sampleRate: Int,
        scene: String = "Home",
        expectedEnglish: String = ""
    ): HubAudioTurnResult? {
        if (!isConfigured(config) || samples.isEmpty()) return null
        return try {
            val wav = encodeFloatPcmToWavBytes(samples, sampleRate)
            val b64 = android.util.Base64.encodeToString(wav, android.util.Base64.NO_WRAP)
            val payload = mapOf(
                "audio_b64" to b64,
                "mime_type" to "audio/wav",
                "terminal_id" to deviceId(config),
                "scene" to scene,
                "expected_english" to expectedEnglish,
                "run_agent" to true
            )
            val client = http.newBuilder().readTimeout(7000, TimeUnit.MILLISECONDS).build()
            val req = authRequestBuilder(config, "/v1/brain/audio/turn")
                .post(gson.toJson(payload).toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseAudioTurnResult(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun synthesizeExpressiveTtsToFile(
        config: AppConfig,
        text: String,
        cacheDir: java.io.File,
        voiceName: String = "Aoede",
        style: String = "warm"
    ): java.io.File? {
        val clean = text.trim()
        if (!isConfigured(config) || clean.isEmpty()) return null
        return try {
            cacheDir.mkdirs()
            val digest = MessageDigest.getInstance("SHA-256")
                .digest("gtts|$voiceName|$style|$clean".toByteArray(Charsets.UTF_8))
                .take(12)
                .joinToString("") { "%02x".format(it) }
            val outFile = java.io.File(cacheDir, "gtts_$digest.wav")
            if (outFile.exists() && outFile.length() > 44L) {
                return outFile
            }
            val payload = mapOf(
                "text" to clean.take(180),
                "voice_name" to voiceName,
                "style" to style
            )
            val client = http.newBuilder().readTimeout(6000, TimeUnit.MILLISECONDS).build()
            val req = authRequestBuilder(config, "/v1/brain/tts")
                .post(gson.toJson(payload).toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val bytes = resp.body?.bytes() ?: return null
                if (bytes.size <= 44) return null
                val tmp = java.io.File(cacheDir, "gtts_$digest.wav.tmp")
                tmp.writeBytes(bytes)
                tmp.renameTo(outFile)
                outFile
            }
        } catch (_: Exception) {
            null
        }
    }

    fun fetchAdaptiveDailyPlan(config: AppConfig): HubDailyPlan? {
        if (!isConfigured(config)) return null
        return try {
            val req = authRequestBuilder(config, "/v1/learning/daily-plan").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseDailyPlan(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun createProgressiveBook(
        config: AppConfig,
        topic: String,
        refImageB64: String? = null,
        galleryId: String? = null,
        pageCount: Int = 6,
        autoPushBoard: Boolean = true
    ): ProgressiveBookManifest? {
        if (!isConfigured(config)) return null
        return try {
            val payload = mutableMapOf<String, Any>(
                "topic" to topic,
                "protagonist" to "团团",
                "page_count" to pageCount.coerceIn(2, 6),
                "auto_push_board" to autoPushBoard,
                "terminal_id" to deviceId(config)
            )
            if (!refImageB64.isNullOrBlank()) payload["ref_image_b64"] = refImageB64
            if (!galleryId.isNullOrBlank()) payload["gallery_id"] = galleryId
            val client = http.newBuilder().readTimeout(28, TimeUnit.SECONDS).build()
            val req = authRequestBuilder(config, "/v1/books/progressive/create")
                .post(gson.toJson(payload).toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseProgressiveBook(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun fetchProgressiveBook(config: AppConfig, bookId: String): ProgressiveBookManifest? {
        if (!isConfigured(config) || bookId.isBlank()) return null
        return try {
            val req = authRequestBuilder(config, "/v1/books/progressive/$bookId").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseProgressiveBook(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun fetchProgressiveBookList(config: AppConfig, limit: Int = 16): List<ProgressiveBookManifest> {
        if (!isConfigured(config)) return emptyList()
        return try {
            val clamped = limit.coerceIn(1, 50)
            val req = authRequestBuilder(config, "/v1/books/progressive?limit=$clamped").get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return emptyList()
                parseProgressiveBookList(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun downloadPathBytes(config: AppConfig, relPath: String): ByteArray? {
        if (!isConfigured(config) || !relPath.startsWith("/")) return null
        return try {
            val req = authRequestBuilder(config, relPath).get().build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                resp.body?.bytes()
            }
        } catch (_: Exception) {
            null
        }
    }

    fun startTreasureHunt(
        config: AppConfig,
        excludeEn: String = "",
        childName: String = ""
    ): TreasureChallenge? {
        if (!isConfigured(config)) return null
        return try {
            val payload = mapOf(
                "terminal_id" to deviceId(config),
                "mode" to "mixed",
                "exclude_en" to excludeEn,
                "child_name" to childName
            )
            val req = authRequestBuilder(config, "/v1/brain/treasure/start")
                .post(gson.toJson(payload).toRequestBody(jsonMedia))
                .build()
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseTreasureChallenge(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }

    fun verifyTreasurePhoto(
        config: AppConfig,
        challengeId: String,
        imageB64: String
    ): TreasureVerifyResult? {
        if (!isConfigured(config) || challengeId.isBlank() || imageB64.isBlank()) return null
        return try {
            val payload = mapOf(
                "challenge_id" to challengeId,
                "image_b64" to imageB64,
                "mime_type" to "image/jpeg",
                "terminal_id" to deviceId(config)
            )
            val client = http.newBuilder().readTimeout(24, TimeUnit.SECONDS).build()
            val req = authRequestBuilder(config, "/v1/brain/treasure/verify")
                .post(gson.toJson(payload).toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                parseTreasureVerify(resp.body?.string().orEmpty())
            }
        } catch (_: Exception) {
            null
        }
    }
}
