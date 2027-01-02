package com.family.tuantuantv.sync

import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.data.AppConfig
import com.google.gson.Gson
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

data class ServerHealthResult(
    val reachable: Boolean,
    val statusCode: Int,
    val message: String
)

/**
 * 与现有局域网 pet-server (http://192.168.1.110:8780) 对接客户端：
 * - Phase 1 只读探测与兼容 schema 2.0 / ledger 5 状态快照导出，不干扰墨水屏主设备
 * - 断网完全静默降级，绝不阻塞电视本地离线体验
 */
class PetServerClient {
    private val client = OkHttpClient.Builder()
        .connectTimeout(3, TimeUnit.SECONDS)
        .readTimeout(5, TimeUnit.SECONDS)
        .writeTimeout(4, TimeUnit.SECONDS)
        .build()
    private val gson = Gson()
    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    fun checkHealth(serverUrl: String): ServerHealthResult {
        val base = serverUrl.trim().trimEnd('/')
        if (base.isBlank()) return ServerHealthResult(false, 0, "未配置服务端地址")
        return try {
            val req = Request.Builder().url("$base/healthz").get().build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty().take(120)
                ServerHealthResult(resp.isSuccessful, resp.code, if (resp.isSuccessful) "在线 ($body)" else "HTTP ${resp.code}")
            }
        } catch (e: Exception) {
            ServerHealthResult(false, 0, "未连通: ${e.message}")
        }
    }

    /**
     * 生成与 xiaozhi-pet/services/pet_learning/sync.py schema 2.0 / ledger 5 同构的只读摘要 JSON
     */
    fun buildCompatibleSnapshotJson(state: TuantuanState, deviceId: String): String {
        val payload = mapOf(
            "schema_version" to "2.0",
            "ledger_schema" to 5,
            "device_id" to deviceId,
            "generation" to state.generation,
            "pet" to mapOf(
                "name" to "团团",
                "trait" to state.temperament,
                "books_finished" to state.booksFinished,
                "games_completed" to state.gamesCompleted,
                "total_feeds" to state.totalFeeds,
                "total_stars" to state.totalStars,
                "active_days" to state.activeDays
            ),
            "stickers" to state.unlockedStickerIds()
        )
        return gson.toJson(payload)
    }

    /**
     * 可选：当家长开启开放问答且已配置设备令牌时，尝试安全转发儿童问题，失败则返回 null 触发本地温和兜底
     */
    fun askOpenQuestionOrNull(config: AppConfig, question: String): String? {
        if (!config.enableOpenQa || config.petServerUrl.isBlank() || config.petDeviceToken.isBlank()) {
            return null
        }
        val base = config.petServerUrl.trim().trimEnd('/')
        return try {
            val bodyJson = gson.toJson(mapOf("device_id" to config.petDeviceId, "text" to question))
            val req = Request.Builder()
                .url("$base/v1/voice/turn")
                .header("Authorization", "Bearer ${config.petDeviceToken}")
                .post(bodyJson.toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val text = resp.body?.string().orEmpty()
                val parsed = gson.fromJson(text, Map::class.java)
                (parsed["reply"] as? String)?.takeIf { it.isNotBlank() }
            }
        } catch (_: Exception) {
            null
        }
    }

    /**
     * V22.0 可选静默成长里程碑同步（仅在用户主动配置 petServerUrl + petDeviceToken 时异步触发，
     * 绝不阻塞电视体验，且严格只调标准 HTTP 接口，不改动墨水屏服务端任何逻辑）
     */
    fun pushTvMilestoneAsync(config: AppConfig, state: TuantuanState, eventType: String, detail: String) {
        val base = config.petServerUrl.trim().trimEnd('/')
        val token = config.petDeviceToken.trim()
        if (base.isBlank() || token.isBlank()) return
        Thread {
            try {
                val payload = mapOf(
                    "schema_version" to "2.0",
                    "device_id" to config.petDeviceId.ifBlank { "tv-aris780d" },
                    "event_type" to eventType,
                    "detail" to detail.take(80),
                    "books_finished" to state.booksFinished,
                    "games_completed" to state.gamesCompleted,
                    "total_stars" to state.totalStars,
                    "pet_affection" to state.petAffection
                )
                val req = Request.Builder()
                    .url("$base/v1/tv/milestone")
                    .header("Authorization", "Bearer $token")
                    .post(gson.toJson(payload).toRequestBody(jsonMedia))
                    .build()
                client.newCall(req).execute().use { /* fire-and-forget */ }
            } catch (_: Exception) {
            }
        }.apply {
            name = "PetMilestonePush"
            isDaemon = true
            start()
        }
    }
}
