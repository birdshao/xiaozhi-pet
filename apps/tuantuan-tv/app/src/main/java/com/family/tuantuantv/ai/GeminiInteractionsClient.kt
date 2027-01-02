package com.family.tuantuantv.ai

import android.graphics.Bitmap
import android.util.Log
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.library.BookItem
import com.google.gson.Gson
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.ByteArrayOutputStream
import java.time.LocalDate
import java.util.Base64
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

data class GeminiInteractionResult(
    val ok: Boolean,
    val text: String = "",
    val interactionId: String = "",
    val elapsedMs: Long = 0L,
    val error: String = ""
)

/**
 * V23.0 Google Gemini Interactions API 原生客户端（`POST /v1beta/interactions` + `x-goog-api-key`）：
 * - 支持后台自定义反代 Base URL（留空走官方默认地址 `https://generativelanguage.googleapis.com`）；
 * - 原生 `previous_interaction_id` 多轮记忆（3 分钟无对话自动重置）；
 * - 覆盖 6 大场景：活体陪伴对话/编故事、多模态看画夸夸、多模态绘本看图答疑、课后语义接话、严控额度模糊意图兜底、按日缓存晚安日记与家长周报；
 * - 连续失败 3 次自动触发 3 分钟熔断保护，毫秒级无感回落端侧离线大脑，绝不卡顿或报错。
 */
object GeminiInteractionsClient {

    private const val TAG = "GeminiInteractions"
    const val DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com"
    const val DEFAULT_MODEL = "gemini-4-hydrogen"
    private const val SESSION_TTL_MS = 3L * 60_000L
    private const val CIRCUIT_COOLDOWN_MS = 3L * 60_000L

    private val gson = Gson()
    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    private val fastHttp: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(4, TimeUnit.SECONDS)
            .readTimeout(12, TimeUnit.SECONDS)
            .writeTimeout(5, TimeUnit.SECONDS)
            .build()
    }
    private val quickHttp: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(3, TimeUnit.SECONDS)
            .readTimeout(7, TimeUnit.SECONDS)
            .writeTimeout(4, TimeUnit.SECONDS)
            .build()
    }
    private val visionHttp: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(16, TimeUnit.SECONDS)
            .writeTimeout(8, TimeUnit.SECONDS)
            .build()
    }

    private val consecutiveFailures = AtomicInteger(0)
    private val circuitOpenUntilMs = AtomicLong(0L)

    @Volatile
    private var lastChatInteractionId: String? = null
    @Volatile
    private var lastChatTsMs: Long = 0L

    // 按日缓存（避免重复刷新管理台或重进晚安页空耗额度）
    @Volatile
    private var cachedDiaryKey: String = ""
    @Volatile
    private var cachedDiaryText: String = ""
    @Volatile
    private var cachedInsightKey: String = ""
    @Volatile
    private var cachedInsightText: String = ""
    @Volatile
    private var insightRefreshingKey: String = ""

    fun isConfigured(config: AppConfig): Boolean =
        config.geminiEnabled && config.geminiApiKey.trim().isNotBlank()

    private fun hubClientIfReady(config: AppConfig): com.family.tuantuantv.sync.TuantuanHubClient? {
        val hub = runCatching { com.family.tuantuantv.TuantuanApp.instance.hubClient }.getOrNull() ?: return null
        return if (hub.isConfigured(config)) hub else null
    }

    fun shouldTry(config: AppConfig, nowMs: Long = System.currentTimeMillis()): Boolean {
        if (hubClientIfReady(config) != null) return true
        return isConfigured(config) && nowMs >= circuitOpenUntilMs.get()
    }

    fun isVisionReady(config: AppConfig): Boolean =
        shouldTry(config) && config.geminiVisionEnabled

    fun resetCircuitBreaker() {
        consecutiveFailures.set(0)
        circuitOpenUntilMs.set(0L)
    }

    fun clearSession() {
        lastChatInteractionId = null
        lastChatTsMs = 0L
    }

    /** 将官方默认地址或任意自定义反代 Base URL 规整为 `/v1beta/interactions` */
    fun resolveEndpointUrl(baseUrlRaw: String?): String {
        val raw = baseUrlRaw?.trim().orEmpty().trimEnd('/')
        if (raw.isBlank()) return "$DEFAULT_BASE_URL/v1beta/interactions"
        return when {
            raw.endsWith("/v1beta/interactions") || raw.endsWith("/interactions") -> raw
            raw.endsWith("/v1beta") -> "$raw/interactions"
            else -> "$raw/v1beta/interactions"
        }
    }

    /** 构造 Gemini Interactions API 请求 JSON（纯函数，JVM 直接单测） */
    fun buildRequestJson(
        modelRaw: String,
        inputText: String,
        systemInstruction: String = "",
        previousInteractionId: String? = null,
        imageBase64: String? = null,
        imageMimeType: String = "image/jpeg"
    ): String {
        val model = modelRaw.trim().ifBlank { DEFAULT_MODEL }
        val payload = LinkedHashMap<String, Any>()
        payload["model"] = model
        payload["generation_config"] = mapOf("thinking_level" to "low")
        if (!imageBase64.isNullOrBlank()) {
            payload["input"] = listOf(
                mapOf("type" to "text", "text" to inputText),
                mapOf("type" to "image", "data" to imageBase64, "mime_type" to imageMimeType)
            )
        } else {
            payload["input"] = inputText
        }
        if (systemInstruction.isNotBlank()) {
            payload["system_instruction"] = systemInstruction
        }
        if (!previousInteractionId.isNullOrBlank()) {
            payload["previous_interaction_id"] = previousInteractionId
        }
        return gson.toJson(payload)
    }

    /** 解析 Interactions API 响应（兼容 outputs[] / output / candidates 多种反代返回形态） */
    fun parseInteractionResponse(rawBody: String, elapsedMs: Long = 0L): GeminiInteractionResult {
        if (rawBody.isBlank()) {
            return GeminiInteractionResult(ok = false, elapsedMs = elapsedMs, error = "响应为空")
        }
        return try {
            val root = JsonParser.parseString(rawBody).asJsonObject
            if (root.has("error") && !root.get("error").isJsonNull) {
                val errObj = root.get("error")
                val errMsg = if (errObj.isJsonObject) {
                    errObj.asJsonObject.get("message")?.asString ?: errObj.toString()
                } else {
                    errObj.asString
                }
                return GeminiInteractionResult(ok = false, elapsedMs = elapsedMs, error = errMsg.take(160))
            }
            val id = root.get("id")?.takeIf { !it.isJsonNull }?.asString.orEmpty()
            val text = extractTextFromRoot(root)
            if (text.isBlank()) {
                GeminiInteractionResult(ok = false, interactionId = id, elapsedMs = elapsedMs, error = "未解析到回复文本")
            } else {
                GeminiInteractionResult(ok = true, text = text, interactionId = id, elapsedMs = elapsedMs)
            }
        } catch (e: Exception) {
            GeminiInteractionResult(ok = false, elapsedMs = elapsedMs, error = "JSON解析失败: ${e.message}")
        }
    }

    private fun extractTextFromRoot(root: JsonObject): String {
        val sb = StringBuilder()
        // 0. 实测 gemini-4-hydrogen Interactions API 标准格式:
        //    steps: [{type: "thought", ...}, {type: "model_output", content: [{type: "text", text: "..."}]}]
        root.get("steps")?.takeIf { it.isJsonArray }?.asJsonArray?.forEach { stepEl ->
            if (stepEl.isJsonObject) {
                val stepObj = stepEl.asJsonObject
                val stType = stepObj.get("type")?.takeIf { !it.isJsonNull }?.asString.orEmpty()
                if (stType != "thought") {
                    appendTextFromElement(stepObj, sb)
                }
            }
        }
        if (sb.isNotEmpty()) return sb.toString().trim()

        // 1. 兼容早期 Interactions API: outputs: [{type: "text", text: "..."}]
        root.get("outputs")?.takeIf { it.isJsonArray }?.asJsonArray?.forEach { el ->
            appendTextFromElement(el, sb)
        }
        if (sb.isNotEmpty()) return sb.toString().trim()

        // 2. 兼容单对象 output
        root.get("output")?.let { out ->
            if (out.isJsonPrimitive) sb.append(out.asString)
            else appendTextFromElement(out, sb)
        }
        if (sb.isNotEmpty()) return sb.toString().trim()

        // 3. 兼容 generateContent / OpenAI 风格反代
        root.get("candidates")?.takeIf { it.isJsonArray }?.asJsonArray?.firstOrNull()?.let { cand ->
            val parts = cand.takeIf { it.isJsonObject }?.asJsonObject
                ?.getAsJsonObject("content")?.getAsJsonArray("parts")
            parts?.forEach { p ->
                val t = p.takeIf { it.isJsonObject }?.asJsonObject?.get("text")
                    ?.takeIf { !it.isJsonNull }?.asString
                if (!t.isNullOrBlank()) sb.append(t)
            }
        }
        return sb.toString().trim()
    }

    private fun appendTextFromElement(el: JsonElement, sb: StringBuilder) {
        if (!el.isJsonObject) return
        val obj = el.asJsonObject
        val type = obj.get("type")?.takeIf { !it.isJsonNull }?.asString.orEmpty()
        if (type == "thought") return
        val t = obj.get("text")?.takeIf { !it.isJsonNull }?.asString
        if (!t.isNullOrBlank() && (type.isEmpty() || type == "text" || type == "output_text" || type == "model_output")) {
            if (sb.isNotEmpty()) sb.append(' ')
            sb.append(t.trim())
            return
        }
        obj.get("content")?.takeIf { it.isJsonArray }?.asJsonArray?.forEach { child ->
            appendTextFromElement(child, sb)
        }
    }

    fun execute(
        config: AppConfig,
        inputText: String,
        systemInstruction: String = "",
        previousInteractionId: String? = null,
        imageBase64: String? = null,
        client: OkHttpClient = fastHttp,
        bypassCircuitBreaker: Boolean = false
    ): GeminiInteractionResult {
        val key = config.geminiApiKey.trim()
        if (!config.geminiEnabled && !bypassCircuitBreaker) {
            return GeminiInteractionResult(ok = false, error = "未启用 Gemini")
        }
        if (key.isBlank()) {
            return GeminiInteractionResult(ok = false, error = "请先填写 Gemini API Key")
        }
        val now = System.currentTimeMillis()
        if (!bypassCircuitBreaker && now < circuitOpenUntilMs.get()) {
            return GeminiInteractionResult(ok = false, error = "Gemini 熔断保护中，已回落离线大脑")
        }

        val url = resolveEndpointUrl(config.geminiBaseUrl)
        val reqJson = buildRequestJson(
            modelRaw = config.geminiModel,
            inputText = inputText,
            systemInstruction = systemInstruction,
            previousInteractionId = previousInteractionId,
            imageBase64 = imageBase64
        )
        val req = Request.Builder()
            .url(url)
            .header("x-goog-api-key", key)
            .header("Content-Type", "application/json")
            .post(reqJson.toRequestBody(jsonMedia))
            .build()

        val t0 = System.currentTimeMillis()
        return try {
            client.newCall(req).execute().use { resp ->
                val raw = resp.body?.string().orEmpty()
                val elapsed = System.currentTimeMillis() - t0
                if (!resp.isSuccessful) {
                    onFailureRecorded()
                    val msg = "HTTP ${resp.code}: ${raw.take(140)}"
                    Log.w(TAG, "Gemini HTTP error: $msg")
                    return GeminiInteractionResult(ok = false, elapsedMs = elapsed, error = msg)
                }
                val parsed = parseInteractionResponse(raw, elapsed)
                if (parsed.ok) {
                    consecutiveFailures.set(0)
                    circuitOpenUntilMs.set(0L)
                    Log.i(TAG, "GEMINI_OK ms=$elapsed id=${parsed.interactionId.take(12)} chars=${parsed.text.length}")
                } else {
                    onFailureRecorded()
                    Log.w(TAG, "Gemini parse fail: ${parsed.error}")
                }
                parsed
            }
        } catch (e: Exception) {
            onFailureRecorded()
            val elapsed = System.currentTimeMillis() - t0
            Log.w(TAG, "Gemini request error: ${e.message}")
            GeminiInteractionResult(ok = false, elapsedMs = elapsed, error = "连接失败: ${e.message}")
        }
    }

    /** 后台一键连通性测试 */
    fun testConnection(config: AppConfig): GeminiInteractionResult {
        return execute(
            config = config,
            inputText = "用一句话（20字以内）以小橘猫团团的口吻向3岁的圆圆打招呼。",
            bypassCircuitBreaker = true
        )
    }

    /** 场景 1：带原生 previous_interaction_id 多轮记忆的活体陪伴对话 / 定制睡前故事 */
    fun chatTurn(
        config: AppConfig,
        systemInstruction: String,
        question: String,
        nowMs: Long = System.currentTimeMillis()
    ): String? {
        if (!shouldTry(config, nowMs)) return null
        val prevId = if (nowMs - lastChatTsMs <= SESSION_TTL_MS) lastChatInteractionId else null
        val isStory = question.contains("故事")
        val maxChars = if (isStory) 160 else 90
        val res = execute(
            config = config,
            inputText = question,
            systemInstruction = if (prevId.isNullOrBlank()) systemInstruction else "",
            previousInteractionId = prevId,
            client = fastHttp
        )
        if (!res.ok && !prevId.isNullOrBlank()) {
            // 若旧 interaction_id 过期，自动无状态重试一次
            clearSession()
            val retry = execute(config, question, systemInstruction = systemInstruction, previousInteractionId = null, client = fastHttp)
            if (!retry.ok) return null
            if (retry.interactionId.isNotBlank()) {
                lastChatInteractionId = retry.interactionId
                lastChatTsMs = nowMs
            }
            return AiBrainClient.cleanLlmOutput(retry.text, maxChars).ifBlank { null }
        }
        if (!res.ok) return null
        if (res.interactionId.isNotBlank()) {
            lastChatInteractionId = res.interactionId
            lastChatTsMs = nowMs
        }
        return AiBrainClient.cleanLlmOutput(res.text, maxChars).ifBlank { null }
    }

    /** 将电视页面或画板 Bitmap 安全缩放为 <=512px 的轻量 JPEG Base64（~35-60KB） */
    fun encodeBitmapToSmallJpegBase64(bitmap: Bitmap?, maxSide: Int = 512, quality: Int = 76): String? {
        if (bitmap == null || bitmap.isRecycled || bitmap.width <= 0 || bitmap.height <= 0) return null
        return try {
            val w = bitmap.width
            val h = bitmap.height
            val scale = minOf(1f, maxSide.toFloat() / maxOf(w, h).toFloat())
            val targetW = (w * scale).toInt().coerceAtLeast(32)
            val targetH = (h * scale).toInt().coerceAtLeast(32)
            val scaled = if (scale < 0.99f) Bitmap.createScaledBitmap(bitmap, targetW, targetH, true) else bitmap
            val out = ByteArrayOutputStream()
            scaled.compress(Bitmap.CompressFormat.JPEG, quality, out)
            if (scaled !== bitmap) scaled.recycle()
            Base64.getEncoder().encodeToString(out.toByteArray())
        } catch (_: Exception) {
            null
        }
    }

    /** 场景 2：多模态「看画夸夸」（真正看懂圆圆在魔法画板画的色彩与形状） */
    fun praiseDrawing(
        config: AppConfig,
        state: TuantuanState,
        imageBase64: String?
    ): String? {
        if (!isVisionReady(config) || imageBase64.isNullOrBlank()) return null
        val child = state.childName.ifBlank { "圆圆" }
        val prompt = "这是3岁宝宝「$child」刚刚在电视魔法画板上用双手隔空画的作品。请以温柔可爱的小橘猫「团团」口吻，先具体夸一夸你在这幅画里看到的真实颜色或线条/形状想象，再送一句温暖鼓励。纯中文口语，严格控制在42字以内，不要任何符号列表或Markdown。"
        val res = execute(config, inputText = prompt, imageBase64 = imageBase64, client = visionHttp)
        return if (res.ok) AiBrainClient.cleanLlmOutput(res.text, 68).ifBlank { null } else null
    }

    /** 场景 3A：多模态「绘本看图答疑」（PDF/图片绘本带当前页画面，视频带剧集信息） */
    fun answerBookPageQuestion(
        config: AppConfig,
        state: TuantuanState,
        book: BookItem,
        pageIndex1Based: Int,
        totalPages: Int,
        question: String,
        pageImageBase64: String? = null
    ): String? {
        if (!shouldTry(config)) return null
        val child = state.childName.ifBlank { "圆圆" }
        val useImg = if (config.geminiVisionEnabled) pageImageBase64 else null
        hubClientIfReady(config)?.let { hub ->
            val res = hub.runBrainTask(
                config = config,
                taskKind = "book_qa",
                question = question,
                imageBase64 = useImg,
                context = mapOf(
                    "child_name" to child,
                    "book_title" to book.displayTitle,
                    "page" to pageIndex1Based,
                    "total_pages" to totalPages
                ),
                timeoutSec = 14L
            )
            if (res != null && res.ok && res.reply.isNotBlank()) {
                return AiBrainClient.cleanLlmOutput(res.reply, 85).ifBlank { null }
            }
        }
        if (!isConfigured(config)) return null
        val pageDesc = if (totalPages > 0) "（第${pageIndex1Based}/${totalPages}页）" else ""
        val sys = "你是住在电视里陪3岁宝宝「$child」看绘本的小橘猫「团团」。正在一起看《${book.displayTitle}》（系列：${book.category}）$pageDesc。用温柔俏皮的短句回答宝宝问题，45字以内，适合直接语音朗读，绝不出现Markdown符号。"
        val res = execute(
            config = config,
            inputText = question,
            systemInstruction = sys,
            imageBase64 = useImg,
            client = if (useImg != null) visionHttp else fastHttp
        )
        return if (res.ok) AiBrainClient.cleanLlmOutput(res.text, 85).ifBlank { null } else null
    }

    /** 场景 3B：课后 15 秒微问答动态语义夸奖（2.8s 极速超时，保证领学节奏丝滑） */
    fun composePostLessonReply(
        config: AppConfig,
        state: TuantuanState,
        book: BookItem,
        heardText: String
    ): String? {
        if (!shouldTry(config) || heardText.isBlank()) return null
        val child = state.childName.ifBlank { "圆圆" }
        hubClientIfReady(config)?.let { hub ->
            val res = hub.runBrainTask(
                config = config,
                taskKind = "post_lesson",
                question = heardText.take(60),
                context = mapOf("child_name" to child, "book_title" to book.displayTitle),
                timeoutSec = 8L
            )
            if (res != null && res.ok && res.reply.isNotBlank()) {
                return AiBrainClient.cleanLlmOutput(res.reply, 65).ifBlank { null }
            }
        }
        if (!isConfigured(config)) return null
        val prompt = "3岁宝宝「$child」刚看完《${book.displayTitle}》（${book.category}），课后小问答里宝宝大声说：「${heardText.take(24)}」。请以小橘猫团团口吻顺着宝宝的话真诚夸奖并奖励一颗智慧果，严格36字以内，不要Markdown。"
        val res = execute(config, inputText = prompt, client = quickHttp)
        return if (res.ok) AiBrainClient.cleanLlmOutput(res.text, 58).ifBlank { null } else null
    }

    /** 场景 4：严格省额度门控 — 仅在有人在场且主动唤醒或像控制/点播请求时才走 Gemini 模糊意图兜底 */
    fun shouldTryFuzzyIntent(
        utterance: String,
        activeSession: Boolean,
        personPresent: Boolean
    ): Boolean {
        val text = utterance.trim()
        if (text.length < 3 || text.length > 36) return false
        if (!personPresent && !activeSession) return false
        if (activeSession) return true
        val intentCues = listOf(
            "打开", "播放", "放", "听", "看", "想", "找", "帮我", "换", "回",
            "睡觉", "哄睡", "晚安", "音乐", "故事", "绘本", "动画", "运动", "游戏",
            "画画", "数学", "英语", "闪卡", "上课", "学习", "课程", "喂", "洗澡",
            "怎么玩", "帮助", "最爱", "收藏", "团团",
            "无聊", "别的", "唱", "歌", "画", "玩", "饿", "困", "寻宝", "换个"
        )
        return intentCues.any { text.contains(it) }
    }

    /** V35 Phase 1: L2 语义意图结果（动作 + 可选简短自然过渡语） */
    data class FuzzyIntentResult(val action: AppAction, val spokenReply: String = "")

    /** 场景 4：结构化 JSON 模糊口语意图解析器（支持 action=treasure 与可选 reply） */
    fun parseFuzzyIntentResult(rawText: String): FuzzyIntentResult? {
        val cleaned = rawText.trim()
            .removePrefix("```json")
            .removePrefix("```")
            .removeSuffix("```")
            .trim()
        val start = cleaned.indexOf('{')
        val end = cleaned.lastIndexOf('}')
        if (start < 0 || end <= start) return null
        return try {
            val obj = JsonParser.parseString(cleaned.substring(start, end + 1)).asJsonObject
            val action = obj.get("action")?.takeIf { !it.isJsonNull }?.asString?.trim()?.lowercase().orEmpty()
            val channel = obj.get("channel")?.takeIf { !it.isJsonNull }?.asString?.trim()?.lowercase()
                ?.takeIf { it in listOf("songs", "classics", "english_books", "stories", "favorites") }
            val query = obj.get("query")?.takeIf { !it.isJsonNull }?.asString?.trim().orEmpty()
            val reply = obj.get("reply")?.takeIf { !it.isJsonNull }?.asString?.trim().orEmpty().take(24)
            val parsedAction = when (action) {
                "guided" -> AppAction.StartGuidedPlan
                "curriculum" -> AppAction.OpenAiCurriculum
                "listen" -> AppAction.OpenAudioListen(channel = channel)
                "bookshelf" -> AppAction.OpenBookShelf
                "flashcards" -> AppAction.OpenFlashcards()
                "math" -> AppAction.OpenLogicMath
                "sporthub" -> AppAction.OpenSportHub
                "pop" -> AppAction.StartPopGame()
                "mimic" -> AppAction.StartPoseMimicGame
                "redlight" -> AppAction.StartRedLightGame
                "music" -> AppAction.OpenRhythmBand
                "draw" -> AppAction.OpenMagicDraw
                "care" -> AppAction.OpenCare(0)
                "bedtime" -> AppAction.GoSleepDiary
                "treasure" -> AppAction.OpenTreasureHunt
                "guide" -> AppAction.ShowHelpGuide(false)
                "home" -> AppAction.GoTreehouse
                "book" -> if (query.isNotBlank()) AppAction.OpenBookByQuery(query) else AppAction.OpenBookShelf
                else -> null
            } ?: return null
            FuzzyIntentResult(parsedAction, reply)
        } catch (_: Exception) {
            null
        }
    }

    /** 场景 4：结构化 JSON 模糊口语意图解析器（纯解析函数可 JVM 单测） */
    fun parseFuzzyIntentJson(rawText: String): AppAction? = parseFuzzyIntentResult(rawText)?.action

    fun resolveFuzzyIntentWithReply(
        config: AppConfig,
        utterance: String,
        seriesSample: List<String>
    ): FuzzyIntentResult? {
        if (!shouldTry(config) || !config.geminiFuzzyIntentEnabled) return null
        hubClientIfReady(config)?.let { hub ->
            val res = hub.runBrainTask(
                config = config,
                taskKind = "fuzzy_intent",
                question = utterance,
                context = mapOf("series" to seriesSample.take(12)),
                timeoutSec = 3L
            )
            if (res != null && res.ok && res.jsonMap != null) {
                parseFuzzyIntentResult(gson.toJson(res.jsonMap))?.let { return it }
            }
        }
        if (!isConfigured(config)) return null
        val seriesHint = seriesSample.take(12).joinToString("、")
        val prompt = """你是电视儿童早教软件意图路由器。用户输入：「$utterance」。家里书库有：$seriesHint。
只输出严格 JSON（不要任何解释）：{"action":"guided|curriculum|listen|bookshelf|flashcards|math|sporthub|pop|mimic|redlight|music|draw|care|bedtime|treasure|guide|home|book|none","channel":"songs|classics|english_books|stories|favorites|","query":"书名关键词","reply":"14字以内童趣过渡语，无动作留空"}
说明：哄睡/听歌/纯音频选 listen；想看某本绘本或动画选 book 并填 query；寻宝/找东西选 treasure；普通闲聊或无法确定返回 action=none。"""
        val res = execute(config, inputText = prompt, client = quickHttp)
        return if (res.ok) parseFuzzyIntentResult(res.text) else null
    }

    fun resolveFuzzyIntent(
        config: AppConfig,
        utterance: String,
        seriesSample: List<String>
    ): AppAction? = resolveFuzzyIntentWithReply(config, utterance, seriesSample)?.action

    /** 场景 5：按日缓存的专属晚安成长日记 */
    fun composeBedtimeDiary(
        config: AppConfig,
        state: TuantuanState,
        today: LocalDate = LocalDate.now()
    ): String? {
        if (!shouldTry(config)) return null
        val todayLog = state.dailyLogs[today.toString()]
        val key = "${today}|${state.booksFinished}|${state.gamesCompleted}|${state.totalDrawings}|${state.totalMathSolved}|${state.totalStars}"
        if (cachedDiaryKey == key && cachedDiaryText.isNotBlank()) return cachedDiaryText

        val child = state.childName.ifBlank { "圆圆" }
        val booksToday = todayLog?.booksRead?.takeLast(4)?.joinToString("、").orEmpty().ifBlank { "和团团开心陪伴" }
        val latestDrawing = state.savedDrawings.firstOrNull()?.title.orEmpty()
        hubClientIfReady(config)?.let { hub ->
            val res = hub.runBrainTask(
                config = config,
                taskKind = "bedtime_diary",
                context = mapOf(
                    "child_name" to child,
                    "books_today" to booksToday,
                    "latest_drawing" to latestDrawing,
                    "math_solved" to state.totalMathSolved
                ),
                timeoutSec = 14L
            )
            if (res != null && res.ok && res.reply.isNotBlank()) {
                val clean = AiBrainClient.cleanLlmOutput(res.reply, 110)
                if (clean.isNotBlank()) {
                    cachedDiaryKey = key
                    cachedDiaryText = clean
                    return clean
                }
            }
        }
        if (!isConfigured(config)) return null
        val drawPart = if (latestDrawing.isNotBlank()) "，还创作了画作《$latestDrawing》" else ""
        val prompt = "请为3岁宝宝「$child」写一段今晚睡前的团团小日记（60字以内，温柔哄睡语气，不要Markdown）。今天的数据：读了「$booksToday」（累计${state.booksFinished}本），完成运动${state.gamesCompleted}次，数感闯关${state.totalMathSolved}关$drawPart，累计${state.totalStars}颗星星。"
        val res = execute(config, inputText = prompt, client = fastHttp)
        if (!res.ok) return null
        val clean = AiBrainClient.cleanLlmOutput(res.text, 110)
        if (clean.isNotBlank()) {
            cachedDiaryKey = key
            cachedDiaryText = clean
            return clean
        }
        return null
    }

    /** V24.0 非阻塞家长周报缓存读取：命中缓存 0ms 秒返；未命中立刻返回兜底文案并后台静默刷新 Gemini，彻底消除管理台 10 秒卡顿！ */
    fun getCachedParentWeeklyInsightOrRefreshAsync(
        config: AppConfig,
        state: TuantuanState,
        radar: SkillRadar,
        fallback: String,
        today: LocalDate = LocalDate.now()
    ): String {
        if (!shouldTry(config)) return fallback
        val key = "${today}|${state.booksFinished}|${state.gamesCompleted}|${state.totalStars}|${radar.language}|${radar.motor}|${radar.focus}"
        if (cachedInsightKey == key && cachedInsightText.isNotBlank()) return cachedInsightText
        if (insightRefreshingKey != key) {
            insightRefreshingKey = key
            Thread {
                try {
                    composeParentWeeklyInsight(config, state, radar, today)
                } finally {
                    if (insightRefreshingKey == key) insightRefreshingKey = ""
                }
            }.apply {
                name = "GeminiParentInsight"
                isDaemon = true
                start()
            }
        }
        return cachedInsightText.ifBlank { fallback }
    }

    /** 场景 6：按日缓存的家长端 AI 成长周报洞察与下周客厅陪读策略 */
    fun composeParentWeeklyInsight(
        config: AppConfig,
        state: TuantuanState,
        radar: SkillRadar,
        today: LocalDate = LocalDate.now()
    ): String? {
        if (!shouldTry(config)) return null
        val key = "${today}|${state.booksFinished}|${state.gamesCompleted}|${state.totalStars}|${radar.language}|${radar.motor}|${radar.focus}"
        if (cachedInsightKey == key && cachedInsightText.isNotBlank()) return cachedInsightText

        val child = state.childName.ifBlank { "圆圆" }
        val ageTier = RhythmEngine.ageTierOf(state.birthYear, state.birthMonth).displayName
        val recentBooks = state.dailyLogs.values.flatMap { it.booksRead }.takeLast(5).joinToString("、").ifBlank { "起步探索中" }
        hubClientIfReady(config)?.let { hub ->
            val res = hub.runBrainTask(
                config = config,
                taskKind = "weekly_insight",
                context = mapOf(
                    "child_name" to child,
                    "age_tier" to ageTier,
                    "language" to radar.language,
                    "motor" to radar.motor,
                    "focus" to radar.focus,
                    "empathy" to radar.empathy,
                    "curiosity" to radar.curiosity,
                    "recent_books" to recentBooks
                ),
                timeoutSec = 14L
            )
            if (res != null && res.ok && res.reply.isNotBlank()) {
                val clean = AiBrainClient.cleanLlmOutput(res.reply, 150)
                if (clean.isNotBlank()) {
                    cachedInsightKey = key
                    cachedInsightText = clean
                    return clean
                }
            }
        }
        if (!isConfigured(config)) return null
        val prompt = "你是专业3岁幼儿早教顾问。请给「$child」（$ageTier）的爸爸妈妈和爷爷奶奶写一段简短本周成长点评与下周客厅陪读建议（95字以内，温暖务实，不要Markdown）。五维得分：语言${radar.language}、运动${radar.motor}、专注${radar.focus}、共情${radar.empathy}、探索${radar.curiosity}；累计读完${state.booksFinished}本（近期：$recentBooks），运动${state.gamesCompleted}次，开口跟读${state.totalSpeakAlouds}次，数感${state.totalMathSolved}关。"
        val res = execute(config, inputText = prompt, client = fastHttp)
        if (!res.ok) return null
        val clean = AiBrainClient.cleanLlmOutput(res.text, 150)
        if (clean.isNotBlank()) {
            cachedInsightKey = key
            cachedInsightText = clean
            return clean
        }
        return null
    }

    private fun onFailureRecorded() {
        if (consecutiveFailures.incrementAndGet() >= 3) {
            circuitOpenUntilMs.set(System.currentTimeMillis() + CIRCUIT_COOLDOWN_MS)
        }
    }
}
