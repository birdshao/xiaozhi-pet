package com.family.tuantuantv.server

import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.family.tuantuantv.R
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiCurriculumEngine
import com.family.tuantuantv.ai.AiLearningProfiler
import com.family.tuantuantv.ai.AiPetBrain
import com.family.tuantuantv.ai.GeminiInteractionsClient
import com.family.tuantuantv.core.AppSelfUpdater
import com.family.tuantuantv.core.Temperament
import com.family.tuantuantv.learning.GradedReadingLadder
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.learning.SpacedRepetitionEngine
import com.family.tuantuantv.library.ScanReport
import com.family.tuantuantv.sync.TuantuanHubClient
import com.family.tuantuantv.ui.AiCurriculumActivity
import com.family.tuantuantv.ui.AudioListenActivity
import com.family.tuantuantv.ui.BedtimeDiaryActivity
import com.family.tuantuantv.ui.BookReaderActivity
import com.family.tuantuantv.ui.BookShelfActivity
import com.family.tuantuantv.ui.CareActivity
import com.family.tuantuantv.ui.FlashcardActivity
import com.family.tuantuantv.ui.LogicMathActivity
import com.family.tuantuantv.ui.MagicDrawActivity
import com.family.tuantuantv.ui.PopGameActivity
import com.family.tuantuantv.ui.PoseMimicGameActivity
import com.family.tuantuantv.ui.ProgressiveBookActivity
import com.family.tuantuantv.ui.RedLightGameActivity
import com.family.tuantuantv.ui.RhythmBandActivity
import com.family.tuantuantv.ui.SportHubActivity
import com.family.tuantuantv.ui.TreasureHuntActivity
import com.family.tuantuantv.ui.TreehouseActivity
import com.family.tuantuantv.voice.DoubaoCloudAsrClient
import com.family.tuantuantv.voice.DoubaoCloudTtsClient
import com.family.tuantuantv.voice.VoicePriority
import com.google.gson.Gson
import fi.iki.elonen.NanoHTTPD
import java.io.File
import kotlin.concurrent.thread

/**
 * V2.0 家长局域网管理台后端（http://192.168.1.152:8080）：
 * - 新增：全系列总览（一键隐藏/显示杂项目录）、全库即时搜书、一键置顶「圆圆今日推荐书单」、首页走位防误触开关
 */
class LanAdminServer(
    private val app: TuantuanApp,
    port: Int = 8080
) : NanoHTTPD(port) {

    private val gson = Gson()
    private val serverStartMs = System.currentTimeMillis()
    @Volatile
    private var cachedAdminHtml: String? = null
    @Volatile
    private var nasScanning = false
    @Volatile
    private var lastScanReport: ScanReport? = null

    override fun serve(session: IHTTPSession): Response {
        val uri = session.uri ?: "/"
        val method = session.method

        return try {
            when {
                uri == "/" || uri == "/index.html" -> serveAssetHtml("admin.html")
                uri == "/api/health" && method == Method.GET -> handleHealth()
                uri == "/api/status" && method == Method.GET -> handleStatus()
                uri == "/api/ai-insights" && method == Method.GET -> handleAiInsights()
                uri == "/api/learning-progress" && method == Method.GET -> handleLearningProgress()
                uri == "/api/test-ai" && method == Method.POST -> handleTestAi(session)
                uri == "/api/diag" && method == Method.GET -> handleDiag()
                uri == "/api/logs" && method == Method.GET -> handleLogs(session)
                uri == "/api/telemetry-summary" && method == Method.GET -> handleTelemetrySummary()
                uri == "/api/logs-download" && method == Method.GET -> handleLogsDownload()
                uri == "/api/scan-status" && method == Method.GET -> handleScanStatus()
                uri == "/api/books" && method == Method.GET -> handleSearchBooks(session)
                uri == "/api/config" && method == Method.POST -> handleSaveConfig(session)
                uri == "/api/toggle-pin" && method == Method.POST -> handleTogglePin(session)
                uri == "/api/toggle-category" && method == Method.POST -> handleToggleCategory(session)
                uri == "/api/scan-nas" && method == Method.POST -> handleScanNas()
                uri == "/api/remote-launch" && method == Method.POST -> handleRemoteLaunch(session)
                uri == "/api/remote-command" && method == Method.POST -> handleRemoteCommand(session)
                uri == "/api/test-pet-server" && method == Method.POST -> handleTestPetServer()
                uri == "/api/upload" && method == Method.POST -> handleUpload(session)
                uri == "/api/export-memory" && method == Method.GET -> handleExportMemory()
                uri == "/api/import-memory" && method == Method.POST -> handleImportMemory(session)
                uri == "/api/drawings" && method == Method.GET -> handleListDrawings()
                uri == "/api/drawing" && method == Method.GET -> handleServeDrawing(session)
                uri == "/api/extend-session" && method == Method.POST -> handleExtendSession(session)
                uri == "/api/ota-status" && method == Method.GET -> handleOtaStatus()
                uri == "/api/ota-update" && method == Method.POST -> handleOtaUpdate(session)
                uri == "/api/open-install-settings" && method == Method.POST -> handleOpenInstallSettings()
                uri == "/api/voiceprints" && method == Method.GET -> handleListVoiceprints()
                uri == "/api/voiceprint-enroll" && method == Method.POST -> handleStartVoiceprintEnroll(session)
                uri == "/api/voiceprint-cancel" && method == Method.POST -> handleCancelVoiceprintEnroll()
                uri == "/api/voiceprint-delete" && method == Method.POST -> handleDeleteVoiceprint(session)
                uri == "/api/test-cloud-asr" && method == Method.POST -> handleTestCloudAsr()
                uri == "/api/test-cloud-tts" && method == Method.POST -> handleTestCloudTts()
                uri == "/api/test-gemini" && method == Method.POST -> handleTestGemini()
                uri == "/api/smb-stream" && method == Method.GET -> handleSmbStream(session)
                else -> newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "Not Found")
            }
        } catch (e: Exception) {
            Log.e(TAG, "HTTP error on $uri", e)
            jsonResponse(mapOf("ok" to false, "error" to (e.message ?: "unknown")), Response.Status.INTERNAL_ERROR)
        }
    }

    private fun serveAssetHtml(name: String): Response {
        val html = if (name == "admin.html") {
            cachedAdminHtml ?: app.assets.open(name).bufferedReader(Charsets.UTF_8).use { it.readText() }
                .also { cachedAdminHtml = it }
        } else {
            app.assets.open(name).bufferedReader(Charsets.UTF_8).use { it.readText() }
        }
        return newFixedLengthResponse(Response.Status.OK, "text/html; charset=utf-8", html)
    }

    private fun handleHealth(): Response {
        return jsonResponse(
            mapOf(
                "ok" to true,
                "version" to "24.0.0",
                "booksCount" to app.libraryManager.getBooks().size,
                "drawingsCount" to app.store.state.savedDrawings.size,
                "voiceprintCount" to app.voiceprintManager.getProfiles().size,
                "neuralTtsReady" to app.voicePlayer.isNeuralTtsReady(),
                "cloudAsrReady" to DoubaoCloudAsrClient.isConfigured(app.config),
                "cloudTtsReady" to DoubaoCloudTtsClient.isConfigured(app.config),
                "geminiReady" to GeminiInteractionsClient.isConfigured(app.config),
                "aiTier" to "V23_0_GEMINI_INTERACTIONS_DOUBAO_PRO",
                "remainingMinutes" to app.remainingSessionMinutes(),
                "uptimeSec" to ((System.currentTimeMillis() - serverStartMs) / 1000L)
            )
        )
    }

    private fun handleDiag(): Response {
        val data = mapOf(
            "ok" to true,
            "voice" to app.voiceAssistant.diagSnapshot,
            "hand" to app.lastHandDiag
        )
        return jsonResponse(data)
    }

    /** V16.2 查询持久化结构化自我监控日志（支持 ?limit=120&category=VOICE|GESTURE|APP|HEALTH|CRASH） */
    private fun handleLogs(session: IHTTPSession): Response {
        val limit = session.parameters["limit"]?.firstOrNull()?.toIntOrNull()?.coerceIn(1, 500) ?: 120
        val category = session.parameters["category"]?.firstOrNull()
        val events = app.monitor.readRecentEvents(limit, category)
        return jsonResponse(mapOf("ok" to true, "count" to events.size, "events" to events))
    }

    /** V16.2 自我监控聚合体检报告（视觉 P95 / 幽灵拦截 / 语音命中与未匹配童声 / 崩溃与自动异常列表） */
    private fun handleTelemetrySummary(): Response {
        return jsonResponse(
            app.monitor.buildTelemetrySummary(
                voiceDiag = app.voiceAssistant.diagSnapshot,
                handDiag = app.lastHandDiag
            )
        )
    }

    /** V16.2 一键导出最新 NDJSON 诊断日志包供离线复盘优化 */
    private fun handleLogsDownload(): Response {
        app.monitor.flushSync()
        val text = app.monitor.exportLatestLogText()
        val resp = newFixedLengthResponse(Response.Status.OK, "application/x-ndjson; charset=utf-8", text)
        resp.addHeader("Content-Disposition", "attachment; filename=\"tuantuan_diag_logs.jsonl\"")
        return resp
    }

    /** V8.0 家长手机端 AI 五维雷达、艾宾浩斯掌握度与每日三步微课洞察 */
    private fun handleAiInsights(): Response {
        val st = app.store.state
        val radar = AiLearningProfiler.computeSkillRadar(st)
        val mastery = AiLearningProfiler.summarizeMastery(st)
        val visibleBooks = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val plan = AiCurriculumEngine.buildDailyPlan(st, app.config, visibleBooks, app.lastReadThemeHint)
        val offlineInsight = AiLearningProfiler.composeParentInsight(st, radar)
        val insight = GeminiInteractionsClient.getCachedParentWeeklyInsightOrRefreshAsync(app.config, st, radar, offlineInsight)
        return jsonResponse(
            mapOf(
                "ok" to true,
                "radar" to radar.toMap(),
                "affection" to st.petAffection,
                "affectionTitle" to AiPetBrain.affectionTitle(st.petAffection),
                "mastery" to mastery,
                "insight" to insight,
                "plan" to plan,
                "guidedState" to app.guidedCoordinator.statusMap(),
                "recentQuestions" to st.recentQuestions
            )
        )
    }

    /** V12.0 家长手机端「分级学习看板」：四大学科分级进度 + 5 大主题 SM-2 词卡掌握率 + 开口跟读与数感统计 */
    private fun handleLearningProgress(): Response {
        val st = app.store.state
        val visibleBooks = app.libraryManager.getVisibleBooks(
            app.config.hiddenCategories,
            app.config.hideParentGuides,
            app.config.hideFutureLibrary
        )
        val tracks = GradedReadingLadder.buildTrackSummaries(visibleBooks, st).map { t ->
            mapOf(
                "trackCode" to t.track.code,
                "trackName" to t.track.displayName,
                "currentLevelLabel" to t.currentLevelLabel,
                "completedCount" to t.completedCount,
                "totalCount" to t.totalCount,
                "percent" to t.percent,
                "readyToLevelUp" to t.readyToLevelUp,
                "nextBookId" to t.nextBookId,
                "nextBookTitle" to t.nextBookTitle
            )
        }
        val themes = SpacedRepetitionEngine.computeThemeStats(
            app.encyclopedia.availableThemes(),
            { app.encyclopedia.cardsByTheme(it) },
            st
        )
        return jsonResponse(
            mapOf(
                "ok" to true,
                "tracks" to tracks,
                "themes" to themes,
                "totalMathSolved" to st.totalMathSolved,
                "totalSpeakAlouds" to st.totalSpeakAlouds
            )
        )
    }

    /** V22.0 局域网回环 SMB 边下边播 HTTP Range 流式代理（供 ExoPlayer 350ms 秒播 100MB+ NAS 视频/音频） */
    private fun handleSmbStream(session: IHTTPSession): Response {
        val bookId = session.parameters["bookId"]?.firstOrNull().orEmpty()
        val mode = session.parameters["mode"]?.firstOrNull().orEmpty().ifBlank { "video" }
        val book = app.libraryManager.findBookById(bookId)
            ?: return newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "Book not found")
        val targetPath = if (mode == "audio" && !book.singleAudioPath.isNullOrBlank()) {
            book.singleAudioPath
        } else {
            book.remotePath
        }
        val mime = when (targetPath.substringAfterLast('.', "").lowercase()) {
            "mp4", "m4v" -> "video/mp4"
            "mkv" -> "video/x-matroska"
            "mov" -> "video/quicktime"
            "mp3" -> "audio/mpeg"
            "m4a", "aac" -> "audio/mp4"
            "wav" -> "audio/wav"
            "ogg" -> "audio/ogg"
            else -> "application/octet-stream"
        }
        val rangeHeader = session.headers["range"]
        // 首次试探长度或按 Range 精准定点打开
        val parsedStart = parseHttpRangeStart(rangeHeader)
        val probe = app.libraryManager.openStreamAt(app.config, book.sourceType, targetPath, parsedStart)
            ?: return newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "SMB file unavailable")
        val total = probe.totalLength
        val (start, end) = parseHttpRange(rangeHeader, total)
        if (start != parsedStart) {
            try { probe.stream.close() } catch (_: Exception) {}
            val reopened = app.libraryManager.openStreamAt(app.config, book.sourceType, targetPath, start, (end - start + 1).coerceAtLeast(0L))
                ?: return newFixedLengthResponse(Response.Status.INTERNAL_ERROR, MIME_PLAINTEXT, "Range open failed")
            val contentLen = (end - start + 1).coerceAtLeast(0L)
            return newFixedLengthResponse(Response.Status.PARTIAL_CONTENT, mime, reopened.stream, contentLen).apply {
                addHeader("Accept-Ranges", "bytes")
                addHeader("Content-Range", "bytes $start-$end/$total")
            }
        }
        val contentLen = (end - start + 1).coerceAtLeast(0L)
        val status = if (rangeHeader != null && rangeHeader.startsWith("bytes=")) {
            Response.Status.PARTIAL_CONTENT
        } else {
            Response.Status.OK
        }
        return newFixedLengthResponse(status, mime, probe.stream, contentLen).apply {
            addHeader("Accept-Ranges", "bytes")
            if (status == Response.Status.PARTIAL_CONTENT) {
                addHeader("Content-Range", "bytes $start-$end/$total")
            }
        }
    }

    /** V8.0 现场测试团团混合 AI 大脑（OpenAI 兼容大模型 / pet-server / 端侧离线大脑） */
    private fun handleTestAi(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val question = (map["question"] as? String)?.trim().orEmpty().ifBlank { "为什么天空是蓝色的？" }
        val res = app.aiBrainClient.ask(app.config, app.store.state, question)
        return jsonResponse(
            mapOf(
                "ok" to true,
                "source" to res.source,
                "reply" to res.reply
            )
        )
    }

    /** V20.0 现场测试火山引擎豆包 Seed-ASR 2.0 在线语音识别握手与鉴权 */
    private fun handleTestCloudAsr(): Response {
        if (!DoubaoCloudAsrClient.isConfigured(app.config)) {
            return jsonResponse(mapOf("ok" to false, "message" to "请先填写豆包 API Key（或 AppID + Access Token）并勾选启用"))
        }
        val res = DoubaoCloudAsrClient.testConnection(app.config)
        return jsonResponse(
            mapOf(
                "ok" to res.ok,
                "elapsedMs" to res.elapsedMs,
                "message" to if (res.ok) {
                    "✅ 豆包 Seed-ASR 2.0 握手成功！（耗时 ${res.elapsedMs}ms，后续远场语音将自动走在线大模型识别）"
                } else {
                    "❌ 豆包在线识别测试失败：${res.error}"
                }
            )
        )
    }

    /** V22.0 现场测试火山引擎豆包 Seed-TTS 2.0 在线自然音色合成并在电视音箱播报试听 */
    private fun handleTestCloudTts(): Response {
        if (!DoubaoCloudTtsClient.isConfigured(app.config)) {
            return jsonResponse(mapOf("ok" to false, "message" to "请先开启豆包在线音色，并填写 TTS 或 ASR API Key"))
        }
        val child = app.store.state.childName.ifBlank { "圆圆" }
        val cacheDir = File(app.filesDir, "doubao_tts_cache")
        val res = DoubaoCloudTtsClient.synthesizeToFile(
            text = "你好$child，我是小猫团团，豆包在线自然音色已经接通啦！",
            config = app.config,
            cacheDir = cacheDir,
            speed = app.config.aiTtsSpeed,
            bypassCircuitBreaker = true
        )
        if (res.ok && res.mp3File != null) {
            app.voicePlayer.playLocalAudioFile(res.mp3File)
        }
        val cacheTag = if (res.fromCache) "·命中缓存" else ""
        return jsonResponse(
            mapOf(
                "ok" to res.ok,
                "elapsedMs" to res.elapsedMs,
                "fromCache" to res.fromCache,
                "message" to if (res.ok) {
                    "✅ 豆包在线自然音色试听成功！（耗时 ${res.elapsedMs}ms$cacheTag，正在电视音箱播报）"
                } else {
                    "❌ 豆包在线音色测试失败：${res.error}"
                }
            )
        )
    }

    /** V23.0 现场测试 Google Gemini Interactions API（支持自定义反代 Base URL） */
    private fun handleTestGemini(): Response {
        val res = GeminiInteractionsClient.testConnection(app.config)
        return jsonResponse(
            mapOf(
                "ok" to res.ok,
                "elapsedMs" to res.elapsedMs,
                "endpoint" to GeminiInteractionsClient.resolveEndpointUrl(app.config.geminiBaseUrl),
                "reply" to res.text,
                "message" to if (res.ok) {
                    "✅ Gemini (${app.config.geminiModel}) 连通成功！（耗时 ${res.elapsedMs}ms）团团说：${res.text}"
                } else {
                    "❌ Gemini 连接失败：${res.error}"
                }
            )
        )
    }

    private fun handleStatus(): Response {
        val st = app.store.state
        val books = app.libraryManager.getBooks()
        val series = app.libraryManager.getSeriesSummaries(emptyList())
        val hiddenSet = app.config.hiddenCategories.toSet()
        val pinnedSet = app.config.pinnedBookIds.toSet()

        val data = mapOf(
            "ok" to true,
            "config" to TuantuanHubClient.maskConfigSecrets(app.config),
            "profile" to mapOf(
                "childName" to st.childName,
                "birthYear" to st.birthYear,
                "birthMonth" to st.birthMonth,
                "temperament" to st.temperament,
                "activeHabitIndex" to st.activeHabitIndex,
                "growthStage" to app.store.growthStage(),
                "growthScore" to app.store.growthScore(),
                "ageTier" to app.store.ageTier().displayName
            ),
            "stats" to mapOf(
                "booksCount" to books.size,
                "audioBooksCount" to books.count { it.hasAudio },
                "futureLibraryCount" to app.libraryManager.getFutureLibraryCount(app.config.hiddenCategories, app.config.hideParentGuides),
                "booksFinished" to st.booksFinished,
                "gamesCompleted" to st.gamesCompleted,
                "totalFeeds" to st.totalFeeds,
                "totalStars" to st.totalStars,
                "eyeCareStars" to st.eyeCareStars,
                "unlockedStickers" to st.unlockedStickerIds(),
                "todayDiary" to app.store.composeDailyDiary(),
                "remainingMinutes" to app.remainingSessionMinutes()
            ),
            "series" to series.map { s ->
                mapOf(
                    "name" to s.name,
                    "displayName" to s.displayName,
                    "bookCount" to s.bookCount,
                    "audioCount" to s.audioCount,
                    "subCount" to s.subCategories.size,
                    "hidden" to (s.name in hiddenSet)
                )
            },
            "pinnedBooks" to app.config.pinnedBookIds.mapNotNull { id ->
                books.firstOrNull { it.id == id }?.let {
                    mapOf("id" to it.id, "title" to it.displayTitle, "category" to it.category)
                }
            },
            "books" to books.take(50).map {
                mapOf(
                    "id" to it.id, "title" to it.displayTitle, "category" to it.category,
                    "subCategory" to it.subCategory, "source" to it.sourceType.name,
                    "media" to it.mediaType.name, "audio" to it.audioMode.name,
                    "pinned" to (it.id in pinnedSet)
                )
            }
        )
        return jsonResponse(data)
    }

    private fun handleSearchBooks(session: IHTTPSession): Response {
        val q = session.parameters["q"]?.firstOrNull()?.trim().orEmpty()
        val cat = session.parameters["category"]?.firstOrNull()?.trim().orEmpty()
        val audioOnly = session.parameters["audioOnly"]?.firstOrNull() == "1"
        val pinnedSet = app.config.pinnedBookIds.toSet()
        val matched = app.libraryManager.getBooks()
            .asSequence()
            .filter { cat.isBlank() || it.category == cat }
            .filter { !audioOnly || it.hasAudio }
            .filter { q.isBlank() || it.title.contains(q, true) || it.displayTitle.contains(q, true) || it.subCategory.contains(q, true) }
            .take(80)
            .map {
                mapOf(
                    "id" to it.id, "title" to it.displayTitle, "category" to it.category,
                    "subCategory" to it.subCategory, "media" to it.mediaType.name,
                    "audio" to it.audioMode.name, "pinned" to (it.id in pinnedSet)
                )
            }
            .toList()
        return jsonResponse(mapOf("ok" to true, "books" to matched))
    }

    private fun readUtf8Body(session: IHTTPSession): String {
        val lenHeader = session.headers["content-length"] ?: session.headers["Content-Length"]
        val contentLength = lenHeader?.toIntOrNull() ?: 0
        if (contentLength <= 0) return "{}"
        val buf = ByteArray(contentLength.coerceAtMost(2 * 1024 * 1024))
        var offset = 0
        val input = session.inputStream
        while (offset < buf.size) {
            val n = input.read(buf, offset, buf.size - offset)
            if (n <= 0) break
            offset += n
        }
        return String(buf, 0, offset, Charsets.UTF_8)
    }

    private fun handleTogglePin(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val bookId = (map["bookId"] as? String)?.trim().orEmpty()
        if (bookId.isBlank()) return jsonResponse(mapOf("ok" to false, "message" to "缺少 bookId"))
        val cfg = app.config.copy(pinnedBookIds = app.config.pinnedBookIds.toMutableList())
        val pinned = if (bookId in cfg.pinnedBookIds) {
            cfg.pinnedBookIds.remove(bookId)
            false
        } else {
            cfg.pinnedBookIds.add(0, bookId)
            if (cfg.pinnedBookIds.size > 12) cfg.pinnedBookIds.removeLast()
            true
        }
        app.updateConfig(cfg)
        return jsonResponse(mapOf("ok" to true, "pinned" to pinned, "message" to if (pinned) "已加入圆圆置顶推荐书单" else "已取消置顶"))
    }

    private fun handleToggleCategory(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val cat = (map["category"] as? String)?.trim().orEmpty()
        if (cat.isBlank()) return jsonResponse(mapOf("ok" to false, "message" to "缺少目录名"))
        val cfg = app.config.copy(hiddenCategories = app.config.hiddenCategories.toMutableList())
        val hidden = if (cat in cfg.hiddenCategories) {
            cfg.hiddenCategories.remove(cat)
            false
        } else {
            cfg.hiddenCategories.add(cat)
            true
        }
        app.updateConfig(cfg)
        return jsonResponse(mapOf("ok" to true, "hidden" to hidden, "message" to if (hidden) "已在电视书架隐藏「$cat」" else "已重新展示「$cat」"))
    }

    private fun handleSaveConfig(session: IHTTPSession): Response {
        val raw = readUtf8Body(session)
        val map = gson.fromJson<Map<String, Any?>>(raw, Map::class.java) ?: emptyMap()

        val cfg = app.config.copy(
            pinnedBookIds = app.config.pinnedBookIds.toMutableList(),
            hiddenCategories = app.config.hiddenCategories.toMutableList()
        )
        (map["smbHost"] as? String)?.let { cfg.smbHost = it.trim() }
        (map["smbPort"] as? Number)?.let { cfg.smbPort = it.toInt() }
        (map["smbShare"] as? String)?.let { cfg.smbShare = it.trim() }
        (map["smbRootPath"] as? String)?.let { cfg.smbRootPath = it.trim() }
        (map["smbUsername"] as? String)?.let { cfg.smbUsername = it.trim() }
        cfg.smbPassword = TuantuanHubClient.resolveSecretUpdate(map["smbPassword"], cfg.smbPassword)
        (map["smbDomain"] as? String)?.let { cfg.smbDomain = it.trim() }
        (map["petServerUrl"] as? String)?.let { cfg.petServerUrl = it.trim() }
        (map["petDeviceId"] as? String)?.let { cfg.petDeviceId = it.trim() }
        cfg.petDeviceToken = TuantuanHubClient.resolveSecretUpdate(map["petDeviceToken"], cfg.petDeviceToken)
        (map["enableOpenQa"] as? Boolean)?.let { cfg.enableOpenQa = it }
        (map["eyeCareEnabled"] as? Boolean)?.let { cfg.eyeCareEnabled = it }
        (map["tooCloseShoulderThreshold"] as? Number)?.let { cfg.tooCloseShoulderThreshold = it.toFloat().coerceIn(0.22f, 0.65f) }
        (map["darkLumaThreshold"] as? Number)?.let { cfg.darkLumaThreshold = it.toInt().coerceIn(10, 90) }
        (map["sessionLimitMinutes"] as? Number)?.let { cfg.sessionLimitMinutes = it.toInt().coerceIn(5, 60) }
        (map["voiceAssistantEnabled"] as? Boolean)?.let { cfg.voiceAssistantEnabled = it }
        (map["gestureControlEnabled"] as? Boolean)?.let { cfg.gestureControlEnabled = it }
        (map["homeZoneAutoJump"] as? Boolean)?.let { cfg.homeZoneAutoJump = it }
        (map["swipePageEnabled"] as? Boolean)?.let { cfg.swipePageEnabled = it }
        (map["showParentSubtitle"] as? Boolean)?.let { cfg.showParentSubtitle = it }
        (map["twoPlayerSport"] as? Boolean)?.let { cfg.twoPlayerSport = it }
        (map["autoLaunchOnBoot"] as? Boolean)?.let { cfg.autoLaunchOnBoot = it }
        (map["hideParentGuides"] as? Boolean)?.let { cfg.hideParentGuides = it }
        (map["hideFutureLibrary"] as? Boolean)?.let { cfg.hideFutureLibrary = it }
        (map["autoPlayNextEpisode"] as? Boolean)?.let { cfg.autoPlayNextEpisode = it }
        (map["gesturePreset"] as? String)?.takeIf { it in listOf("child_easy", "standard", "strict") }?.let {
            cfg.gesturePreset = it
        }
        (map["dwellClickEnabled"] as? Boolean)?.let { cfg.dwellClickEnabled = it }
        (map["dwellConfirmMs"] as? Number)?.let { cfg.dwellConfirmMs = it.toInt().coerceIn(550, 1800) }
        (map["aiFocusMode"] as? String)?.takeIf { it in listOf("balanced", "english", "sport", "habit", "math") }?.let {
            cfg.aiFocusMode = it
        }
        (map["dailyPlanPace"] as? String)?.takeIf { it in listOf("light", "standard", "deep") }?.let {
            cfg.dailyPlanPace = it
        }
        (map["aiLlmEnabled"] as? Boolean)?.let { cfg.aiLlmEnabled = it }
        (map["aiLlmBaseUrl"] as? String)?.let { cfg.aiLlmBaseUrl = it.trim() }
        cfg.aiLlmApiKey = TuantuanHubClient.resolveSecretUpdate(map["aiLlmApiKey"], cfg.aiLlmApiKey)
        (map["aiLlmModel"] as? String)?.let { cfg.aiLlmModel = it.trim() }
        (map["aiTtsEnabled"] as? Boolean)?.let { cfg.aiTtsEnabled = it }
        (map["continuousChatEnabled"] as? Boolean)?.let { cfg.continuousChatEnabled = it }
        (map["bargeInEnabled"] as? Boolean)?.let { cfg.bargeInEnabled = it }
        (map["wakeFreeMode"] as? String)?.takeIf {
            it in listOf("off", "voiceprint_visual", "voiceprint_only", "visual_vad")
        }?.let { cfg.wakeFreeMode = it }
        (map["voiceprintChildThreshold"] as? Number)?.let { cfg.voiceprintChildThreshold = it.toFloat().coerceIn(0.32f, 0.68f) }
        (map["voiceprintAdultThreshold"] as? Number)?.let { cfg.voiceprintAdultThreshold = it.toFloat().coerceIn(0.40f, 0.75f) }
        (map["aiTtsSpeakerId"] as? Number)?.let { cfg.aiTtsSpeakerId = it.toInt().coerceIn(0, 173) }
        (map["aiTtsSpeed"] as? Number)?.let { cfg.aiTtsSpeed = it.toFloat().coerceIn(0.80f, 1.20f) }
        (map["cloudAsrEnabled"] as? Boolean)?.let { cfg.cloudAsrEnabled = it }
        (map["cloudAsrAuthMode"] as? String)?.takeIf { it in listOf("api_key", "token") }?.let { cfg.cloudAsrAuthMode = it }
        cfg.cloudAsrApiKey = TuantuanHubClient.resolveSecretUpdate(map["cloudAsrApiKey"], cfg.cloudAsrApiKey)
        (map["cloudAsrAppId"] as? String)?.let { cfg.cloudAsrAppId = it.trim() }
        cfg.cloudAsrAccessToken = TuantuanHubClient.resolveSecretUpdate(map["cloudAsrAccessToken"], cfg.cloudAsrAccessToken)
        (map["cloudAsrResourceId"] as? String)?.let { cfg.cloudAsrResourceId = it.trim().ifBlank { DoubaoCloudAsrClient.DEFAULT_RESOURCE_ID } }
        (map["cloudAsrUrl"] as? String)?.let { cfg.cloudAsrUrl = it.trim().ifBlank { DoubaoCloudAsrClient.DEFAULT_URL } }
        (map["cloudAsrPresenceGateEnabled"] as? Boolean)?.let { cfg.cloudAsrPresenceGateEnabled = it }
        (map["cloudTtsEnabled"] as? Boolean)?.let { cfg.cloudTtsEnabled = it }
        (map["cloudTtsAuthMode"] as? String)?.takeIf { it in listOf("api_key", "token") }?.let { cfg.cloudTtsAuthMode = it }
        cfg.cloudTtsApiKey = TuantuanHubClient.resolveSecretUpdate(map["cloudTtsApiKey"], cfg.cloudTtsApiKey)
        (map["cloudTtsAppId"] as? String)?.let { cfg.cloudTtsAppId = it.trim() }
        cfg.cloudTtsAccessToken = TuantuanHubClient.resolveSecretUpdate(map["cloudTtsAccessToken"], cfg.cloudTtsAccessToken)
        (map["cloudTtsResourceId"] as? String)?.let { cfg.cloudTtsResourceId = it.trim().ifBlank { DoubaoCloudTtsClient.DEFAULT_RESOURCE_ID } }
        (map["cloudTtsSpeaker"] as? String)?.let { cfg.cloudTtsSpeaker = it.trim().ifBlank { DoubaoCloudTtsClient.DEFAULT_SPEAKER } }
        (map["cloudTtsUrl"] as? String)?.let { cfg.cloudTtsUrl = it.trim().ifBlank { DoubaoCloudTtsClient.DEFAULT_URL } }
        DoubaoCloudTtsClient.resetCircuitBreaker()
        (map["geminiEnabled"] as? Boolean)?.let { cfg.geminiEnabled = it }
        cfg.geminiApiKey = TuantuanHubClient.resolveSecretUpdate(map["geminiApiKey"], cfg.geminiApiKey)
        (map["geminiBaseUrl"] as? String)?.let { cfg.geminiBaseUrl = it.trim() }
        (map["geminiModel"] as? String)?.let { cfg.geminiModel = it.trim().ifBlank { GeminiInteractionsClient.DEFAULT_MODEL } }
        (map["geminiVisionEnabled"] as? Boolean)?.let { cfg.geminiVisionEnabled = it }
        (map["geminiFuzzyIntentEnabled"] as? Boolean)?.let { cfg.geminiFuzzyIntentEnabled = it }
        GeminiInteractionsClient.resetCircuitBreaker()
        app.updateConfig(cfg)

        app.store.updateProfile(
            childName = map["childName"] as? String,
            birthYear = (map["birthYear"] as? Number)?.toInt(),
            birthMonth = (map["birthMonth"] as? Number)?.toInt(),
            temperament = (map["temperament"] as? String)?.let { Temperament.fromCode(it) },
            activeHabitIndex = (map["activeHabitIndex"] as? Number)?.toInt()
        )
        return jsonResponse(mapOf("ok" to true, "message" to "配置已保存生效！"))
    }

    private fun handleScanNas(): Response {
        if (!nasScanning) {
            nasScanning = true
            lastScanReport = null
            thread(name = "LanNasScanThread") {
                try {
                    lastScanReport = app.libraryManager.refreshAll(app.config)
                } catch (e: Exception) {
                    lastScanReport = ScanReport(false, app.libraryManager.getBooks().size, 0, 0, 0, "扫描异常：${e.message}")
                } finally {
                    nasScanning = false
                }
            }
        }
        return jsonResponse(mapOf("ok" to true, "scanning" to true, "message" to "已在后台高速扫描 NAS 绘本，请稍候..."))
    }

    private fun handleScanStatus(): Response {
        return jsonResponse(mapOf("ok" to true, "scanning" to nasScanning, "report" to lastScanReport))
    }

    /** V5.0~V7.0 家长手机端局域网直推电视播放绘本 / 切换游戏 / 双语闪卡 / 远程打招呼 / 温柔晚安退场 */
    private fun handleRemoteLaunch(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val action = (map["action"] as? String)?.trim().orEmpty()
        val bookId = (map["bookId"] as? String)?.trim().orEmpty()
        when (action) {
            "greet" -> {
                Handler(Looper.getMainLooper()).post {
                    app.voicePlayer.playWake()
                    app.voiceOrchestrator.speak(R.raw.v_welcome, VoicePriority.INTERACTIVE)
                }
                return jsonResponse(mapOf("ok" to true, "message" to "团团已经在电视上跟${app.store.state.childName}打招呼啦！"))
            }
            "guided" -> {
                val visibleBooks = app.libraryManager.getVisibleBooks(
                    app.config.hiddenCategories,
                    app.config.hideParentGuides,
                    app.config.hideFutureLibrary
                )
                val plan = AiCurriculumEngine.buildDailyPlan(app.store.state, app.config, visibleBooks, app.lastReadThemeHint)
                val first = app.guidedCoordinator.startSession(plan, startIndex = -1)
                val targetIntent = if (first != null) {
                    app.inDailyJourney = true
                    app.dailyJourneyStep = app.guidedCoordinator.currentIndex + 1
                    GuidedLearningCoordinator.buildLessonIntent(app, first, guided = true)
                } else {
                    Intent(app, AiCurriculumActivity::class.java)
                }
                targetIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                Handler(Looper.getMainLooper()).post {
                    try {
                        if (first != null && first.voicePrompt.isNotBlank()) {
                            app.voicePlayer.speakDynamicText(
                                text = first.voicePrompt,
                                allowTts = app.config.aiTtsEnabled,
                                speakerId = app.config.aiTtsSpeakerId,
                                speed = app.config.aiTtsSpeed
                            )
                        }
                        app.startActivity(targetIntent)
                    } catch (e: Exception) {
                        Log.w(TAG, "remote guided launch failed: ${e.message}")
                    }
                }
                val title = first?.title ?: "AI 今日课表"
                return jsonResponse(mapOf("ok" to true, "message" to "已在电视启动今日领学：「$title」"))
            }
        }
        val intent: Intent? = when (action) {
            "home" -> Intent(app, TreehouseActivity::class.java)
            "curriculum" -> Intent(app, AiCurriculumActivity::class.java)
            "listen" -> Intent(app, AudioListenActivity::class.java)
            "bookshelf" -> Intent(app, BookShelfActivity::class.java)
            "flashcards" -> Intent(app, FlashcardActivity::class.java)
            "sporthub" -> Intent(app, SportHubActivity::class.java)
            "pop" -> Intent(app, PopGameActivity::class.java)
            "mimic" -> Intent(app, PoseMimicGameActivity::class.java)
            "redlight" -> Intent(app, RedLightGameActivity::class.java)
            "music" -> Intent(app, RhythmBandActivity::class.java)
            "draw" -> Intent(app, MagicDrawActivity::class.java)
            "math" -> Intent(app, LogicMathActivity::class.java)
            "care" -> Intent(app, CareActivity::class.java)
            "bedtime" -> Intent(app, BedtimeDiaryActivity::class.java)
            "treasure" -> Intent(app, TreasureHuntActivity::class.java)
            "pbook" -> Intent(app, ProgressiveBookActivity::class.java).apply {
                if (bookId.isNotBlank()) putExtra("book_id", bookId)
            }
            "guide" -> Intent(app, TreehouseActivity::class.java).putExtra("showGuide", true)
            "onboarding" -> Intent(app, TreehouseActivity::class.java).putExtra("showOnboarding", true)
            "book" -> {
                val found = if (bookId.isNotBlank()) {
                    app.libraryManager.findBookById(bookId)
                } else {
                    app.libraryManager.getVisibleBooks(
                        app.config.hiddenCategories,
                        app.config.hideParentGuides,
                        app.config.hideFutureLibrary
                    ).firstOrNull()
                }
                if (found != null) Intent(app, BookReaderActivity::class.java).putExtra("bookId", found.id) else null
            }
            else -> null
        }
        if (intent == null) {
            return jsonResponse(mapOf("ok" to false, "message" to "未找到对应的页面或绘本"))
        }
        intent.addFlags(
            Intent.FLAG_ACTIVITY_NEW_TASK or
                Intent.FLAG_ACTIVITY_SINGLE_TOP or
                Intent.FLAG_ACTIVITY_CLEAR_TOP
        )
        val targetCls = intent.component?.className?.let { runCatching { Class.forName(it) }.getOrNull() }
        Handler(Looper.getMainLooper()).post {
            try {
                app.finishCurrentSubActivityIfDifferent(targetCls)
                app.startActivity(intent)
            } catch (e: Exception) {
                Log.w(TAG, "remote launch failed: ${e.message}")
            }
        }
        val label = when (action) {
            "home" -> "树屋首页"
            "curriculum" -> "AI 今日课表"
            "listen" -> "护眼磨耳朵熏听台"
            "bookshelf" -> "圆圆绘本馆"
            "flashcards" -> "双语闪卡乐园"
            "sporthub" -> "运动乐园"
            "pop" -> "百科拍拍乐"
            "mimic" -> "动物模仿秀"
            "redlight" -> "123 木头人"
            "music" -> "团团音乐节拍屋"
            "draw" -> "隔空彩虹魔法画板"
            "math" -> "蒙氏数感逻辑屋"
            "care" -> "陪团团照护"
            "bedtime" -> "温柔晚安日记"
            "treasure" -> "AI 客厅寻宝"
            "pbook" -> "渐进式双语绘本"
            "guide" -> "全场景交互玩法指南"
            "onboarding" -> "3 步互动新手引导"
            "book" -> "绘本阅读器"
            else -> action
        }
        return jsonResponse(mapOf("ok" to true, "message" to "已在电视上打开「$label」"))
    }

    /** V16.0 手机伴侣零门槛遥控指令：支持返回/翻页/暂停/音量调节与任意语音文本直发电视 */
    private fun handleRemoteCommand(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val cmd = (map["cmd"] as? String)?.trim().orEmpty()
        val text = (map["text"] as? String)?.trim().orEmpty()
        val am = app.getSystemService(Context.AUDIO_SERVICE) as? AudioManager

        return when (cmd) {
            "vol_up" -> {
                am?.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI)
                jsonResponse(mapOf("ok" to true, "message" to "🔊 电视音量已调大"))
            }
            "vol_down" -> {
                am?.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI)
                jsonResponse(mapOf("ok" to true, "message" to "🔉 电视音量已调小"))
            }
            "listen" -> {
                Handler(Looper.getMainLooper()).post {
                    app.voicePlayer.playWake()
                    app.voiceAssistant.triggerListenWindow("手机一键唤醒")
                }
                jsonResponse(mapOf("ok" to true, "message" to "🎙 已唤醒电视聆听，宝宝可以直接说话啦"))
            }
            "home" -> {
                val intent = Intent(app, TreehouseActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                }
                Handler(Looper.getMainLooper()).post { app.startActivity(intent) }
                jsonResponse(mapOf("ok" to true, "message" to "🏠 已返回团团树屋首页"))
            }
            "back" -> {
                app.voiceAssistant.injectTextCommand("返回")
                jsonResponse(mapOf("ok" to true, "message" to "◀ 已发送「返回上一级」"))
            }
            "prev" -> {
                app.voiceAssistant.injectTextCommand("上一页")
                jsonResponse(mapOf("ok" to true, "message" to "⏮ 已发送「上一页」"))
            }
            "next" -> {
                app.voiceAssistant.injectTextCommand("下一页")
                jsonResponse(mapOf("ok" to true, "message" to "⏭ 已发送「下一页」"))
            }
            "pause" -> {
                app.voiceAssistant.injectTextCommand("暂停")
                jsonResponse(mapOf("ok" to true, "message" to "⏸ 已发送「暂停」"))
            }
            "resume" -> {
                app.voiceAssistant.injectTextCommand("继续")
                jsonResponse(mapOf("ok" to true, "message" to "▶ 已发送「继续」"))
            }
            else -> {
                val spoken = text.ifBlank { cmd }
                if (spoken.isBlank()) {
                    return jsonResponse(mapOf("ok" to false, "message" to "请输入要发送给团团的指令"))
                }
                app.voiceAssistant.injectTextCommand(spoken)
                jsonResponse(mapOf("ok" to true, "message" to "💬 已替宝宝对团团说：「$spoken」"))
            }
        }
    }

    private fun handleTestPetServer(): Response {
        val res = app.petServerClient.checkHealth(app.config.petServerUrl)
        return jsonResponse(
            mapOf(
                "ok" to res.reachable,
                "statusCode" to res.statusCode,
                "message" to res.message,
                "compatibleSnapshotPreview" to app.petServerClient.buildCompatibleSnapshotJson(
                    app.store.state,
                    app.config.petDeviceId
                )
            )
        )
    }

    private fun handleUpload(session: IHTTPSession): Response {
        val files = HashMap<String, String>()
        session.parseBody(files)
        val tmpPath = files["file"] ?: return jsonResponse(mapOf("ok" to false, "message" to "未收到文件"))
        val origName = session.parameters["file"]?.firstOrNull() ?: "uploaded_book.pdf"
        val tmpFile = File(tmpPath)
        val saved = app.libraryManager.saveUploadedLocalFile(origName, tmpFile.readBytes())
        return jsonResponse(mapOf("ok" to true, "message" to "已上传到电视本地书库：${saved.name}"))
    }

    private fun handleExportMemory(): Response {
        val json = app.store.exportJson()
        val resp = newFixedLengthResponse(Response.Status.OK, "application/json; charset=utf-8", json)
        resp.addHeader("Content-Disposition", "attachment; filename=\"tuantuan_growth_backup.json\"")
        return resp
    }

    private fun handleImportMemory(session: IHTTPSession): Response {
        val raw = readUtf8Body(session)
        val ok = app.store.importJson(raw)
        return jsonResponse(
            mapOf(
                "ok" to ok,
                "message" to if (ok) "已成功恢复「${app.store.state.childName}」的成长记忆与贴纸！" else "备份文件格式无效，未改动当前记忆"
            )
        )
    }

    /** V9.0 家长手机端「圆圆魔法画廊」作品列表与高清原图服务 */
    private fun handleListDrawings(): Response {
        val list = app.store.state.savedDrawings.filter { File(app.drawingsDir, it.fileName).exists() }
        return jsonResponse(mapOf("ok" to true, "drawings" to list))
    }

    private fun handleServeDrawing(session: IHTTPSession): Response {
        val rawName = session.parameters["name"]?.firstOrNull().orEmpty()
        val safeName = File(rawName).name
        if (!safeName.endsWith(".png") || safeName.contains("..")) {
            return newFixedLengthResponse(Response.Status.BAD_REQUEST, MIME_PLAINTEXT, "Invalid file")
        }
        val f = File(app.drawingsDir, safeName)
        if (!f.exists()) {
            return newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "Not Found")
        }
        val bytes = f.readBytes()
        val resp = newFixedLengthResponse(Response.Status.OK, "image/png", bytes.inputStream(), bytes.size.toLong())
        resp.addHeader("Cache-Control", "max-age=3600")
        return resp
    }

    /** V9.0 家长手机端远程延长本次陪伴时长（默认 +5 分钟） */
    private fun handleExtendSession(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val mins = ((map["minutes"] as? Number)?.toInt() ?: 5).coerceIn(1, 30)
        val rem = app.extendSessionMinutes(mins)
        return jsonResponse(mapOf("ok" to true, "remainingMinutes" to rem, "message" to "已远程加时 +${mins} 分钟，本次剩余 ${rem} 分钟！"))
    }

    /** V13.2 查询本应用未知来源安装权限状态与 OTA 进度 */
    private fun handleOtaStatus(): Response {
        val st = AppSelfUpdater.currentStatus()
        return jsonResponse(
            mapOf(
                "ok" to true,
                "version" to "24.0.0",
                "canRequestPackageInstalls" to AppSelfUpdater.canRequestPackageInstalls(app),
                "installerPackageName" to AppSelfUpdater.installerPackageName(app),
                "otaState" to st.state,
                "otaMessage" to st.message
            )
        )
    }

    /** V13.2 一键打开电视「安装未知来源应用 → 团团成长屏」权限页 */
    private fun handleOpenInstallSettings(): Response {
        val opened = AppSelfUpdater.openUnknownSourcesSettings(app)
        return jsonResponse(
            mapOf(
                "ok" to opened,
                "canRequestPackageInstalls" to AppSelfUpdater.canRequestPackageInstalls(app),
                "message" to if (opened) "已在电视打开「安装未知来源应用」授权页" else "无法打开设置页"
            )
        )
    }

    /** V13.2 局域网流式接收 APK（零 OOM）并通过官方 PackageInstaller 触发自更新 */
    private fun handleOtaUpdate(session: IHTTPSession): Response {
        val contentLength = session.headers["content-length"]?.toLongOrNull() ?: -1L
        if (contentLength !in 100_000L..900_000_000L) {
            return jsonResponse(
                mapOf("ok" to false, "message" to "请以原始字节流 POST APK 并携带有效 Content-Length (收到 $contentLength)"),
                Response.Status.BAD_REQUEST
            )
        }
        val apkFile = File(app.cacheDir, "ota_pending.apk")
        val input = session.inputStream
        var total = 0L
        val buf = ByteArray(64 * 1024)
        apkFile.outputStream().use { out ->
            while (total < contentLength) {
                val toRead = minOf(buf.size.toLong(), contentLength - total).toInt()
                val n = input.read(buf, 0, toRead)
                if (n <= 0) break
                out.write(buf, 0, n)
                total += n
            }
            out.flush()
        }
        if (total != contentLength) {
            apkFile.delete()
            return jsonResponse(
                mapOf("ok" to false, "message" to "APK 传输不完整 ($total / $contentLength)"),
                Response.Status.BAD_REQUEST
            )
        }
        val header = ByteArray(4)
        apkFile.inputStream().use { it.read(header) }
        val isZip = header[0] == 0x50.toByte() && header[1] == 0x4B.toByte() &&
            header[2] == 0x03.toByte() && header[3] == 0x04.toByte()
        if (!isZip) {
            apkFile.delete()
            return jsonResponse(
                mapOf("ok" to false, "message" to "上传文件不是有效的 APK/ZIP 包"),
                Response.Status.BAD_REQUEST
            )
        }
        thread(name = "tuantuan-ota-install", isDaemon = true) {
            AppSelfUpdater.installApk(app, apkFile)
        }
        return jsonResponse(
            mapOf(
                "ok" to true,
                "bytes" to total,
                "canRequestPackageInstalls" to AppSelfUpdater.canRequestPackageInstalls(app),
                "installerPackageName" to AppSelfUpdater.installerPackageName(app),
                "message" to "已接收 ${total / 1024 / 1024} MB APK，正在调用系统 PackageInstaller 安装"
            )
        )
    }

    /** V14.0 声纹库查询与 3 句极简录入控制接口 */
    private fun handleListVoiceprints(): Response {
        val vp = app.voiceprintManager
        val list = vp.getProfiles().map { p ->
            mapOf(
                "id" to p.id,
                "name" to p.name,
                "role" to p.role,
                "sampleCount" to p.embeddings.size,
                "updatedAtMs" to p.updatedAtMs
            )
        }
        return jsonResponse(
            mapOf(
                "ok" to true,
                "modelLoaded" to vp.isModelLoaded(),
                "modelId" to com.family.tuantuantv.voice.VoiceprintManager.MODEL_ID,
                "migrationNotice" to vp.legacyMigratedNotice,
                "enrollment" to vp.enrollmentState,
                "profiles" to list
            )
        )
    }

    private fun handleStartVoiceprintEnroll(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val id = (map["id"] as? String)?.trim().orEmpty().ifBlank { "spk_${System.currentTimeMillis()}" }
        val name = (map["name"] as? String)?.trim().orEmpty().ifBlank { app.store.state.childName }
        val role = (map["role"] as? String)?.trim().orEmpty().ifBlank { "child" }
        val samples = ((map["samples"] as? Number)?.toInt() ?: 3).coerceIn(1, 5)
        val st = app.voiceprintManager.startEnrollment(id, name, role, samples)
        app.voicePlayer.speakDynamicText(
            text = "请让${name}自然对着电视说三句话，团团来记住你的声音哦！",
            allowTts = app.config.aiTtsEnabled,
            speakerId = app.config.aiTtsSpeakerId,
            speed = app.config.aiTtsSpeed
        )
        return jsonResponse(mapOf("ok" to true, "enrollment" to st, "message" to st.message))
    }

    private fun handleCancelVoiceprintEnroll(): Response {
        val st = app.voiceprintManager.cancelEnrollment()
        return jsonResponse(mapOf("ok" to true, "enrollment" to st, "message" to st.message))
    }

    private fun handleDeleteVoiceprint(session: IHTTPSession): Response {
        val map = gson.fromJson<Map<String, Any?>>(readUtf8Body(session), Map::class.java) ?: emptyMap()
        val id = (map["id"] as? String)?.trim().orEmpty()
        val removed = app.voiceprintManager.deleteProfile(id)
        return jsonResponse(
            mapOf(
                "ok" to removed,
                "message" to if (removed) "已删除声纹档案" else "未找到该声纹档案"
            )
        )
    }

    private fun jsonResponse(obj: Any, status: Response.Status = Response.Status.OK): Response {
        val resp = newFixedLengthResponse(status, "application/json; charset=utf-8", gson.toJson(obj))
        resp.addHeader("X-Content-Type-Options", "nosniff")
        resp.addHeader("Cache-Control", "no-store")
        return resp
    }

    companion object {
        private const val TAG = "LanAdminServer"

        fun parseHttpRangeStart(rangeHeader: String?): Long {
            if (rangeHeader.isNullOrBlank() || !rangeHeader.startsWith("bytes=")) return 0L
            val part = rangeHeader.removePrefix("bytes=").substringBefore(',').trim()
            val dash = part.indexOf('-')
            if (dash <= 0) return 0L
            return part.substring(0, dash).toLongOrNull()?.coerceAtLeast(0L) ?: 0L
        }

        fun parseHttpRange(rangeHeader: String?, totalLength: Long): Pair<Long, Long> {
            val last = (totalLength - 1L).coerceAtLeast(0L)
            if (rangeHeader.isNullOrBlank() || !rangeHeader.startsWith("bytes=") || totalLength <= 0L) {
                return 0L to last
            }
            val part = rangeHeader.removePrefix("bytes=").substringBefore(',').trim()
            val dash = part.indexOf('-')
            if (dash < 0) return 0L to last
            val sStr = part.substring(0, dash).trim()
            val eStr = part.substring(dash + 1).trim()
            if (sStr.isEmpty()) {
                val suffix = eStr.toLongOrNull()?.coerceIn(1L, totalLength) ?: totalLength
                return (totalLength - suffix).coerceAtLeast(0L) to last
            }
            val start = sStr.toLongOrNull()?.coerceIn(0L, last) ?: 0L
            val end = eStr.toLongOrNull()?.coerceIn(start, last) ?: last
            return start to end
        }
    }
}
