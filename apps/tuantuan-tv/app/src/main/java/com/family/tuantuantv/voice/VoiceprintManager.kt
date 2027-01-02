package com.family.tuantuantv.voice

import android.content.Context
import android.util.Log
import com.google.gson.Gson
import com.google.gson.GsonBuilder
import com.k2fsa.sherpa.onnx.SpeakerEmbeddingExtractor
import com.k2fsa.sherpa.onnx.SpeakerEmbeddingExtractorConfig
import java.io.File
import kotlin.math.sqrt

data class SpeakerProfile(
    val id: String,
    val name: String,
    val role: String = "child", // "child" | "parent" | "elder"
    val embeddings: MutableList<List<Float>> = mutableListOf(),
    val updatedAtMs: Long = System.currentTimeMillis()
)

data class SpeakerMatch(
    val profileId: String,
    val name: String,
    val role: String,
    val score: Float
)

data class EnrollmentState(
    val active: Boolean = false,
    val targetId: String = "",
    val targetName: String = "",
    val targetRole: String = "child",
    val collectedSamples: Int = 0,
    val requiredSamples: Int = 3,
    val message: String = "未在录入声纹"
)

private data class VoiceprintStoreFile(
    val version: Int = 2,
    val modelId: String = VoiceprintManager.MODEL_ID,
    val profiles: List<SpeakerProfile> = emptyList()
)

/**
 * V14.0 端侧离线声纹识别引擎（Sherpa-ONNX 3D-Speaker CAM++ 中文 16k）：
 * - 100% 本地提取 192/512 维声纹向量，隐私不上云；
 * - 针对 3 岁童声采用「质心 0.6 + 最优样本 0.4」混合余弦评分并单独放宽儿童阈值，兼顾召回率与客厅防误触；
 * - 支持手机端/电视端 3 句极简声纹建档（圆圆 / 爸爸 / 妈妈 / 爷爷 / 奶奶），自动区分说话人身份与 AI 语气。
 */
class VoiceprintManager(
    private val context: Context?,
    private val storeFile: File
) {
    private val gson: Gson = GsonBuilder().create()
    private val profiles = mutableListOf<SpeakerProfile>()
    @Volatile
    private var snapshot: List<SpeakerProfile> = emptyList()
    @Volatile
    private var extractor: SpeakerEmbeddingExtractor? = null
    @Volatile
    private var modelLoadAttempted = false

    @Volatile
    var enrollmentState: EnrollmentState = EnrollmentState()
        private set

    private val pendingEnrollEmbeddings = mutableListOf<List<Float>>()
    @Volatile
    var lastMatchedSpeaker: SpeakerMatch? = null
        private set
    @Volatile
    var lastCheckedScore: Float = 0f
        private set
    @Volatile
    var legacyMigratedNotice: String = ""
        private set

    init {
        loadFromDisk()
    }

    fun prewarmAsync() {
        if (context == null || extractor != null || modelLoadAttempted) return
        Thread({
            try {
                Thread.sleep(2200L)
                ensureExtractorLoaded()
            } catch (_: Exception) {
            }
        }, "TuantuanSpeakerPrewarm").apply {
            isDaemon = true
            priority = Thread.NORM_PRIORITY - 1
            start()
        }
    }

    @Synchronized
    fun ensureExtractorLoaded(): Boolean {
        if (extractor != null) return true
        val ctx = context ?: return false
        if (modelLoadAttempted) return false
        modelLoadAttempted = true
        return try {
            val cfg = SpeakerEmbeddingExtractorConfig(
                model = "speaker/eres2net_200k_zh.onnx",
                numThreads = 4,
                debug = false,
                provider = "cpu"
            )
            extractor = SpeakerEmbeddingExtractor(ctx.assets, cfg)
            Log.i(TAG, "3D-Speaker ERes2Net-Base-200k voiceprint model loaded (4 threads), dim=${extractor?.dim()}")
            true
        } catch (e: Exception) {
            Log.e(TAG, "Failed to load 3D-Speaker ERes2Net-200k voiceprint model", e)
            false
        }
    }

    fun isModelLoaded(): Boolean = extractor != null

    fun getProfiles(): List<SpeakerProfile> = snapshot

    fun hasProfiles(): Boolean = snapshot.isNotEmpty()

    @Synchronized
    fun startEnrollment(id: String, name: String, role: String = "child", requiredSamples: Int = 3): EnrollmentState {
        pendingEnrollEmbeddings.clear()
        val safeId = id.trim().ifBlank { "spk_${System.currentTimeMillis()}" }
        val safeName = name.trim().ifBlank { "圆圆" }
        val safeRole = when (role.trim().lowercase()) {
            "parent", "elder", "child" -> role.trim().lowercase()
            else -> "child"
        }
        enrollmentState = EnrollmentState(
            active = true,
            targetId = safeId,
            targetName = safeName,
            targetRole = safeRole,
            collectedSamples = 0,
            requiredSamples = requiredSamples.coerceIn(1, 5),
            message = "请让「$safeName」自然对着电视说第 1/${requiredSamples.coerceIn(1, 5)} 句话（例如：你好团团，我想看绘本）"
        )
        return enrollmentState
    }

    @Synchronized
    fun cancelEnrollment(): EnrollmentState {
        pendingEnrollEmbeddings.clear()
        enrollmentState = EnrollmentState(active = false, message = "已取消声纹录入")
        return enrollmentState
    }

    @Synchronized
    fun deleteProfile(id: String): Boolean {
        val removed = profiles.removeAll { it.id == id }
        if (removed) {
            refreshSnapshotAndSave()
        }
        return removed
    }

    @Synchronized
    fun upsertProfileEmbedding(id: String, name: String, role: String, embedding: FloatArray): SpeakerProfile {
        val norm = l2Normalize(embedding).toList()
        val existingIdx = profiles.indexOfFirst { it.id == id }
        val updated = if (existingIdx >= 0) {
            val prev = profiles[existingIdx]
            val merged = (prev.embeddings + listOf(norm)).takeLast(6).toMutableList()
            prev.copy(name = name, role = role, embeddings = merged, updatedAtMs = System.currentTimeMillis()).also {
                profiles[existingIdx] = it
            }
        } else {
            SpeakerProfile(
                id = id,
                name = name,
                role = role,
                embeddings = mutableListOf(norm),
                updatedAtMs = System.currentTimeMillis()
            ).also { profiles.add(it) }
        }
        refreshSnapshotAndSave()
        return updated
    }

    /**
     * 在语音线程中调用：从一段 16kHz PCM 人声片段提取声纹向量（至少 0.55 秒人声）。
     */
    fun extractEmbedding(samples: FloatArray, sampleRate: Int = 16000): FloatArray? {
        if (samples.size < (sampleRate * 0.55f).toInt()) return null
        if (!ensureExtractorLoaded()) return null
        val ext = extractor ?: return null
        var stream = ext.createStream()
        return try {
            stream.acceptWaveform(samples, sampleRate)
            stream.inputFinished()
            if (!ext.isReady(stream)) return null
            val raw = ext.compute(stream)
            if (raw.isEmpty()) null else l2Normalize(raw)
        } catch (e: Exception) {
            Log.w(TAG, "extractEmbedding error: ${e.message}")
            null
        } finally {
            try {
                stream.release()
            } catch (_: Exception) {
            }
        }
    }

    /**
     * 录入模式中收到一段清晰人声时调用；满 3 句自动保存成声纹档案。
     */
    @Synchronized
    fun feedEnrollmentSegment(samples: FloatArray, sampleRate: Int = 16000): EnrollmentState {
        val cur = enrollmentState
        if (!cur.active) return cur
        val emb = extractEmbedding(samples, sampleRate)
        if (emb == null) {
            enrollmentState = cur.copy(message = "这句话太短或太轻啦，请再自然说一句（至少 1 秒）")
            return enrollmentState
        }
        pendingEnrollEmbeddings.add(emb.toList())
        val collected = pendingEnrollEmbeddings.size
        if (collected >= cur.requiredSamples) {
            val existingIdx = profiles.indexOfFirst { it.id == cur.targetId }
            val profile = SpeakerProfile(
                id = cur.targetId,
                name = cur.targetName,
                role = cur.targetRole,
                embeddings = pendingEnrollEmbeddings.toMutableList(),
                updatedAtMs = System.currentTimeMillis()
            )
            if (existingIdx >= 0) profiles[existingIdx] = profile else profiles.add(profile)
            pendingEnrollEmbeddings.clear()
            refreshSnapshotAndSave()
            enrollmentState = EnrollmentState(
                active = false,
                targetId = cur.targetId,
                targetName = cur.targetName,
                targetRole = cur.targetRole,
                collectedSamples = collected,
                requiredSamples = cur.requiredSamples,
                message = "太棒啦！「${cur.targetName}」的声纹录入完成（共 $collected 句样本），现在可以直接免唤醒对话啦！"
            )
        } else {
            enrollmentState = cur.copy(
                collectedSamples = collected,
                message = "已录入第 $collected/${cur.requiredSamples} 句！请让「${cur.targetName}」再自然说一句吧～"
            )
        }
        return enrollmentState
    }

    /**
     * 识别一段人声是否匹配已录入的圆圆/家人声纹。
     */
    fun identify(
        samples: FloatArray,
        sampleRate: Int = 16000,
        childThreshold: Float = DEFAULT_CHILD_THRESHOLD,
        adultThreshold: Float = DEFAULT_ADULT_THRESHOLD
    ): SpeakerMatch? {
        val currentProfiles = snapshot
        if (currentProfiles.isEmpty()) return null
        val emb = extractEmbedding(samples, sampleRate) ?: return null
        val (bestMatch, bestRawScore) = matchEmbedding(emb, currentProfiles, childThreshold, adultThreshold)
        lastCheckedScore = bestRawScore
        if (bestMatch != null) {
            lastMatchedSpeaker = bestMatch
        }
        return bestMatch
    }

    fun release() {
        try {
            extractor?.release()
        } catch (_: Exception) {
        }
        extractor = null
    }

    @Synchronized
    private fun loadFromDisk() {
        if (!storeFile.exists()) return
        try {
            val parsed = gson.fromJson(storeFile.readText(Charsets.UTF_8), VoiceprintStoreFile::class.java)
            profiles.clear()
            // V15.1 模型隔离护栏：不同声纹模型（如旧 CAM++ vs 新 ERes2Net-200k）向量空间不互通，自动重置旧库防误拒！
            if (parsed != null && parsed.modelId != MODEL_ID && parsed.profiles.isNotEmpty()) {
                legacyMigratedNotice = "声纹引擎已升级至 ERes2Net-200k 旗舰版，已自动清理旧版声纹，请重新 3 句建档"
                try {
                    Log.i(TAG, "Voiceprint model changed (${parsed.modelId} -> $MODEL_ID); resetting incompatible profiles")
                } catch (_: Throwable) {
                }
                refreshSnapshotAndSave()
                return
            }
            if (parsed?.profiles != null) {
                profiles.addAll(parsed.profiles.filter { it.embeddings.isNotEmpty() })
            }
            snapshot = profiles.map { it.copy(embeddings = it.embeddings.toMutableList()) }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to load voiceprints: ${e.message}")
        }
    }

    @Synchronized
    private fun refreshSnapshotAndSave() {
        snapshot = profiles.map { it.copy(embeddings = it.embeddings.toMutableList()) }
        try {
            storeFile.parentFile?.mkdirs()
            val tmp = File(storeFile.parentFile, "${storeFile.name}.tmp")
            tmp.writeText(gson.toJson(VoiceprintStoreFile(2, MODEL_ID, snapshot)), Charsets.UTF_8)
            if (storeFile.exists()) storeFile.delete()
            tmp.renameTo(storeFile)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to save voiceprints: ${e.message}")
        }
    }

    companion object {
        private const val TAG = "VoiceprintManager"
        const val MODEL_ID = "eres2net_200k_zh"
        const val DEFAULT_CHILD_THRESHOLD = 0.45f
        const val DEFAULT_ADULT_THRESHOLD = 0.54f

        fun l2Normalize(vec: FloatArray): FloatArray {
            var sum = 0.0
            for (v in vec) sum += (v * v).toDouble()
            val norm = sqrt(sum).toFloat()
            if (norm <= 1e-6f) return vec.copyOf()
            return FloatArray(vec.size) { i -> vec[i] / norm }
        }

        fun cosineSimilarity(a: FloatArray, b: FloatArray): Float {
            if (a.isEmpty() || a.size != b.size) return -1f
            var dot = 0.0
            var na = 0.0
            var nb = 0.0
            for (i in a.indices) {
                val va = a[i].toDouble()
                val vb = b[i].toDouble()
                dot += va * vb
                na += va * va
                nb += vb * vb
            }
            val denom = sqrt(na) * sqrt(nb)
            return if (denom <= 1e-9) -1f else (dot / denom).toFloat()
        }

        /**
         * 纯 Kotlin 混合声纹匹配（JVM 单元测试友好）：
         * 结合「质心余弦相似度 0.6 + 单句最高相似度 0.4」，显著提升 3 岁童声在不同兴奋度/音调下的召回率。
         */
        fun matchEmbedding(
            queryRaw: FloatArray,
            profiles: List<SpeakerProfile>,
            childThreshold: Float = DEFAULT_CHILD_THRESHOLD,
            adultThreshold: Float = DEFAULT_ADULT_THRESHOLD
        ): Pair<SpeakerMatch?, Float> {
            if (queryRaw.isEmpty() || profiles.isEmpty()) return null to 0f
            val q = l2Normalize(queryRaw)
            var bestMatch: SpeakerMatch? = null
            var bestOverallScore = -1f

            for (p in profiles) {
                if (p.embeddings.isEmpty()) continue
                val dim = q.size
                val centroid = FloatArray(dim)
                var maxSampleSim = -1f
                var validSamples = 0
                for (sampleList in p.embeddings) {
                    if (sampleList.size != dim) continue
                    val arr = FloatArray(dim) { i -> sampleList[i] }
                    val sim = cosineSimilarity(q, arr)
                    if (sim > maxSampleSim) maxSampleSim = sim
                    for (i in 0 until dim) centroid[i] += arr[i]
                    validSamples++
                }
                if (validSamples == 0) continue
                val normCentroid = l2Normalize(centroid)
                val centroidSim = cosineSimilarity(q, normCentroid)
                val blended = 0.60f * centroidSim + 0.40f * maxSampleSim
                if (blended > bestOverallScore) bestOverallScore = blended

                val thr = if (p.role == "child") childThreshold else adultThreshold
                if (blended >= thr && (bestMatch == null || blended > bestMatch.score)) {
                    bestMatch = SpeakerMatch(p.id, p.name, p.role, blended)
                }
            }
            return bestMatch to bestOverallScore.coerceAtLeast(0f)
        }
    }
}
