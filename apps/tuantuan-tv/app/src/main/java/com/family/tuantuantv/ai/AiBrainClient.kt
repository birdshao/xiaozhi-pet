package com.family.tuantuantv.ai

import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.sync.PetServerClient
import com.family.tuantuantv.sync.TuantuanHubClient
import com.google.gson.Gson
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

data class AiReplyResult(
    val reply: String,
    val source: String // "llm" | "pet_server" | "offline_brain"
)

data class ChatTurn(
    val userText: String,
    val assistantText: String,
    val speakerName: String,
    val speakerRole: String,
    val timestampMs: Long
)

/**
 * V8.0 混合 AI 对话引擎：
 * 1) 若家长配置了 OpenAI 兼容大模型（局域网 Ollama / DeepSeek / 通义千问 / 豆包等），
 *    自动注入圆圆的成长记忆 + 3 岁童言安全护栏 System Prompt 实时生成温暖回复；
 * 2) 否则尝试已配置的局域网 pet-server；
 * 3) 任何超时/离线均 0ms 毫秒级无感降级到端侧 AiPetBrain 离线知识大脑，绝不卡顿或报错！
 */
class AiBrainClient(
    private val petServerClient: PetServerClient,
    private val hubClient: TuantuanHubClient? = null
) {
    private val http = OkHttpClient.Builder()
        .connectTimeout(3, TimeUnit.SECONDS)
        .readTimeout(7, TimeUnit.SECONDS)
        .writeTimeout(4, TimeUnit.SECONDS)
        .build()
    private val gson = Gson()
    private val jsonMedia = "application/json; charset=utf-8".toMediaType()
    private val replyCache = object : LinkedHashMap<String, Pair<Long, AiReplyResult>>(24, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Pair<Long, AiReplyResult>>?): Boolean = size > 24
    }
    private val conversationHistory = mutableListOf<ChatTurn>()

    fun clearHistory() {
        synchronized(conversationHistory) {
            conversationHistory.clear()
        }
        GeminiInteractionsClient.clearSession()
    }

    fun recentHistorySnapshot(nowMs: Long = System.currentTimeMillis()): List<ChatTurn> {
        synchronized(conversationHistory) {
            pruneExpiredLocked(nowMs)
            return conversationHistory.toList()
        }
    }

    private fun pruneExpiredLocked(nowMs: Long) {
        val lastTs = conversationHistory.lastOrNull()?.timestampMs ?: return
        if (nowMs - lastTs > HISTORY_TTL_MS) {
            conversationHistory.clear()
        }
    }

    private fun recordTurn(userText: String, assistantText: String, speakerName: String, speakerRole: String, nowMs: Long) {
        synchronized(conversationHistory) {
            pruneExpiredLocked(nowMs)
            conversationHistory.add(ChatTurn(userText, assistantText, speakerName, speakerRole, nowMs))
            while (conversationHistory.size > MAX_HISTORY_TURNS) {
                conversationHistory.removeAt(0)
            }
        }
    }

    fun ask(
        config: AppConfig,
        state: TuantuanState,
        question: String,
        nowMs: Long = System.currentTimeMillis(),
        speakerName: String = state.childName,
        speakerRole: String = "child",
        emotion: String = ""
    ): AiReplyResult {
        val cleanQ = question.trim()
        if (cleanQ.isBlank()) {
            return AiReplyResult("喵～团团竖起耳朵在听啦，想问什么好玩的事呀？", "offline_brain")
        }

        val history = recentHistorySnapshot(nowMs)
        val prevHint = if (isContextDependentFollowUp(cleanQ)) history.lastOrNull()?.userText.orEmpty().take(18) else ""

        // V10.0~V23.0 5 分钟内相同语境问题命中短时 LRU 缓存，0ms 秒回且不重复消耗大模型 Token
        val cacheKey = "${config.geminiEnabled}|${config.geminiModel}|${config.aiLlmEnabled}|${config.aiLlmModel}|${state.childName}|$speakerRole|$emotion|$prevHint|$cleanQ"
        synchronized(replyCache) {
            val cached = replyCache[cacheKey]
            if (cached != null && nowMs - cached.first <= 5 * 60_000L) {
                recordTurn(cleanQ, cached.second.reply, speakerName, speakerRole, nowMs)
                return cached.second
            }
        }

        // V33.1 总时间预算保护（<= 9.5s），避免多级远端串联超时挂死 /api/test-ai 与语音对话
        val deadlineMs = System.currentTimeMillis() + 9_500L

        // -1. V31 首选 CT 108 原生工具 Agent（跨屏推绘本、开寻宝、喂团团、记事实），失败回落 /v1/brain/chat
        if (hubClient != null && hubClient.isConfigured(config)) {
            val agentReply = hubClient.askAgentOrNull(config, cleanQ, speakerName, emotion)
                ?: if (deadlineMs - System.currentTimeMillis() >= 2_500L) {
                    hubClient.askBrainOrNull(config, cleanQ, speakerName, speakerRole, emotion)
                } else null
            if (agentReply != null && agentReply.reply.isNotBlank()) {
                val res = AiReplyResult(cleanLlmOutput(agentReply.reply), agentReply.source.ifBlank { "ct108_gemini" })
                synchronized(replyCache) { replyCache[cacheKey] = nowMs to res }
                recordTurn(cleanQ, res.reply, speakerName, speakerRole, nowMs)
                return res
            }
        }

        // 0. V23.0 次选直连 Google Gemini Interactions API（原生 previous_interaction_id 多轮记忆 + 自定义反代 Base URL）
        if (deadlineMs - System.currentTimeMillis() >= 2_500L && GeminiInteractionsClient.shouldTry(config, nowMs)) {
            val sysPrompt = buildChildSafeSystemPrompt(state, speakerName, speakerRole, emotion)
            val geminiReply = GeminiInteractionsClient.chatTurn(config, sysPrompt, cleanQ, nowMs)
            if (!geminiReply.isNullOrBlank()) {
                val res = AiReplyResult(geminiReply, "gemini")
                synchronized(replyCache) { replyCache[cacheKey] = nowMs to res }
                recordTurn(cleanQ, res.reply, speakerName, speakerRole, nowMs)
                return res
            }
        }

        // 1. 次选 OpenAI 兼容大模型（注入多轮上下文 + 说话人身份 + SenseVoice 情绪感知）
        if (deadlineMs - System.currentTimeMillis() >= 2_500L && config.aiLlmEnabled && config.aiLlmBaseUrl.isNotBlank()) {
            val llmReply = callOpenAiCompatible(config, state, cleanQ, history, speakerName, speakerRole, emotion)
            if (!llmReply.isNullOrBlank()) {
                val res = AiReplyResult(llmReply, "llm")
                synchronized(replyCache) { replyCache[cacheKey] = nowMs to res }
                recordTurn(cleanQ, res.reply, speakerName, speakerRole, nowMs)
                return res
            }
        }

        // 2. 次选局域网 pet-server 开放问答
        if (deadlineMs - System.currentTimeMillis() >= 2_500L && config.enableOpenQa && config.petDeviceToken.isNotBlank()) {
            val serverReply = petServerClient.askOpenQuestionOrNull(config, cleanQ)
            if (!serverReply.isNullOrBlank()) {
                val res = AiReplyResult(cleanLlmOutput(serverReply), "pet_server")
                synchronized(replyCache) { replyCache[cacheKey] = nowMs to res }
                recordTurn(cleanQ, res.reply, speakerName, speakerRole, nowMs)
                return res
            }
        }

        // 3. 100% 离线端侧儿童大脑秒回（支持多轮追问 + SenseVoice 情绪共情）
        val offlineReply = answerOfflineWithContext(cleanQ, state, history, speakerName, speakerRole, emotion)
        recordTurn(cleanQ, offlineReply, speakerName, speakerRole, nowMs)
        return AiReplyResult(offlineReply, "offline_brain")
    }

    private fun isContextDependentFollowUp(question: String): Boolean {
        return question.contains("然后呢") || question.contains("还有呢") ||
            (question.contains("为什么") && question.length <= 5) ||
            question.contains("再讲一个") || question.contains("再来一个") || question.contains("它吃什么") ||
            question.contains("接着说") || (question.length <= 4 && (question.contains("呢") || question.contains("吗")))
    }

    private fun answerOfflineWithContext(
        question: String,
        state: TuantuanState,
        history: List<ChatTurn>,
        speakerName: String,
        speakerRole: String,
        emotion: String = ""
    ): String {
        val lastTurn = history.lastOrNull()
        val isFollowUp = lastTurn != null && isContextDependentFollowUp(question)
        if (isFollowUp && lastTurn != null) {
            return when {
                question.contains("再讲一个") || question.contains("再来一个") ->
                    AiPetBrain.answerOffline("讲个太空小故事", state)
                question.contains("然后呢") || question.contains("接着说") || question.contains("还有呢") ->
                    "喵～接着刚刚聊的，小主角开心地摇摇尾巴，又交到了一个新朋友，一起唱起快乐的歌啦！"
                question.contains("吃什么") ->
                    "喵～它最喜欢吃香喷喷的新鲜果子和脆脆的小叶子啦，就像${state.childName}乖乖吃饭一样！"
                else ->
                    "喵～因为大自然里藏着好多奇妙的小秘密呀，${state.childName}真爱动脑筋，我们还可以一起翻绘本找答案哦！"
            }
        }
        val base = AiPetBrain.answerOffline(question, state)
        val emoPrefix = when {
            emotion == "SAD" -> "抱抱${state.childName}不难过哦，团团一直陪着你！"
            emotion == "HAPPY" || emotion == "Laughter" -> "哈哈听出${state.childName}超开心！"
            else -> ""
        }
        return if (speakerRole != "child" && speakerName.isNotBlank() && speakerName != state.childName) {
            "收到啦${speakerName}！$base"
        } else {
            "$emoPrefix$base"
        }
    }

    fun buildChildSafeSystemPrompt(
        state: TuantuanState,
        speakerName: String = state.childName,
        speakerRole: String = "child",
        emotion: String = ""
    ): String {
        val ageTier = RhythmEngine.ageTierOf(state.birthYear, state.birthMonth)
        val todayBooks = state.dailyLogs.values.lastOrNull()?.booksRead?.joinToString("、").orEmpty()
        val bookContext = if (todayBooks.isNotBlank()) "最近一起读过：《$todayBooks》。" else ""
        val speakerHint = if (speakerRole != "child" && speakerName.isNotBlank()) {
            "当前正在和你对话的是家人「$speakerName」，请用亲切简洁的口吻回应并贴心照顾${state.childName}。"
        } else {
            "当前正在和你对话的是宝宝「${state.childName}」，请用哄 3 岁小朋友的温柔可爱语气接住连续追问。"
        }
        val emoHint = when (emotion) {
            "HAPPY", "Laughter" -> "刚才听出对方声音特别开心在笑，请用欢快俏皮的语气一起开心！"
            "SAD" -> "刚才听出对方声音有点委屈或低落，请先温柔抱抱安抚再回答。"
            else -> ""
        }
        return buildString {
            append("你是住在家庭电视里的小橘猫「团团」，陪伴${state.childName}（${ageTier.displayName}）成长。")
            append("目前亲密度 ${state.petAffection}/100，已一起攒了 ${state.totalStars} 颗星星。$bookContext$speakerHint$emoHint")
            append("严格遵守：1) 用温暖、可爱、口语化的短句回复，控制在 45 个汉字以内，适合直接朗读；")
            append("2) 绝不出现恐怖、说教、否定或网络梗；3) 记住上文连续对话内容，适当以「喵～」或启发式反问结尾。")
        }
    }

    private fun callOpenAiCompatible(
        config: AppConfig,
        state: TuantuanState,
        question: String,
        history: List<ChatTurn>,
        speakerName: String,
        speakerRole: String,
        emotion: String = ""
    ): String? {
        val base = config.aiLlmBaseUrl.trim().trimEnd('/')
        val url = if (base.endsWith("/chat/completions")) base else "$base/chat/completions"
        val model = config.aiLlmModel.trim().ifBlank { "qwen2.5:7b" }

        val messages = mutableListOf<Map<String, String>>()
        messages.add(mapOf("role" to "system", "content" to buildChildSafeSystemPrompt(state, speakerName, speakerRole, emotion)))
        for (turn in history.takeLast(MAX_HISTORY_TURNS)) {
            messages.add(mapOf("role" to "user", "content" to turn.userText))
            messages.add(mapOf("role" to "assistant", "content" to turn.assistantText))
        }
        messages.add(mapOf("role" to "user", "content" to question))

        val payload = mapOf(
            "model" to model,
            "temperature" to 0.7,
            "max_tokens" to 120,
            "messages" to messages
        )
        return try {
            val reqBuilder = Request.Builder()
                .url(url)
                .post(gson.toJson(payload).toRequestBody(jsonMedia))
            val key = config.aiLlmApiKey.trim()
            if (key.isNotBlank()) {
                reqBuilder.header("Authorization", "Bearer $key")
            }
            http.newCall(reqBuilder.build()).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val raw = resp.body?.string().orEmpty()
                val root = gson.fromJson(raw, Map::class.java) ?: return null
                val choices = root["choices"] as? List<*> ?: return null
                val first = choices.firstOrNull() as? Map<*, *> ?: return null
                val msg = first["message"] as? Map<*, *> ?: return null
                val content = (msg["content"] as? String).orEmpty()
                cleanLlmOutput(content).ifBlank { null }
            }
        } catch (_: Exception) {
            null
        }
    }

    companion object {
        private const val MAX_HISTORY_TURNS = 6
        private const val HISTORY_TTL_MS = 3 * 60_000L

        /** V10.0 清洗外部大模型可能吐出的 Markdown 符号（星号、井号、反引号、引用符），让电视气泡与 TTS 朗读干净自然 */
        fun cleanLlmOutput(raw: String, maxChars: Int = 90): String {
            return raw
                .replace(Regex("```[\\s\\S]*?```"), " ")
                .replace(Regex("[*#`_~>]+"), "")
                .replace(Regex("[\r\n]+"), " ")
                .replace(Regex("\\s+"), " ")
                .trim()
                .take(maxChars)
        }
    }
}

/**
 * V8.0 AI 心流动态难度调节器（用于拍拍乐 / 闪卡听音找一找 / 模仿秀）：
 * - 连续答对 >= 3 次：温和提升节奏（speedMul 最高 1.25x），让熟练宝宝更有成就感；
 * - 连续答偏 >= 2 次：自动放慢节奏（speedMul 最低 0.78x）并触发「视觉柔光提示」，彻底消除挫败感！
 */
class AiAdaptiveDifficulty {
    var consecutiveHits: Int = 0
        private set
    var consecutiveMisses: Int = 0
        private set
    var speedMultiplier: Float = 1.0f
        private set

    val shouldShowGentleHint: Boolean
        get() = consecutiveMisses >= 2

    fun recordHit() {
        consecutiveHits++
        consecutiveMisses = 0
        if (consecutiveHits >= 3) {
            speedMultiplier = (speedMultiplier + 0.08f).coerceAtMost(1.25f)
        } else if (speedMultiplier < 1.0f) {
            speedMultiplier = (speedMultiplier + 0.06f).coerceAtMost(1.0f)
        }
    }

    fun recordMiss() {
        consecutiveMisses++
        consecutiveHits = 0
        speedMultiplier = (speedMultiplier - 0.10f).coerceAtLeast(0.78f)
    }

    fun reset() {
        consecutiveHits = 0
        consecutiveMisses = 0
        speedMultiplier = 1.0f
    }
}
