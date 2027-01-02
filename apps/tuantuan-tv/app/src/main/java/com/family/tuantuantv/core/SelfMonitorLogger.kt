package com.family.tuantuantv.core

import com.google.gson.Gson
import java.io.File
import java.io.FileOutputStream
import java.io.OutputStreamWriter
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.roundToInt

data class MonitorEvent(
    val ts: String,
    val ms: Long,
    val cat: String,
    val ev: String,
    val scr: String,
    val data: Map<String, Any?> = emptyMap()
)

/**
 * V16.2 端侧持久化自我监控与异常自诊引擎（100% 本地闭环，零云端上传）：
 * - 异步单线程落盘旋转 NDJSON 日志（filesDir/diag_logs/events_YYYYMMDD.jsonl，最多保留 7 天 / 8 MB）；
 * - 自动统计视觉 P50/P95 延迟、空沙发幽灵骨架过滤量、21 点真手验证率、语音 KWS/VAD/ASR 命中与未识别童声原话；
 * - 捕获未处理崩溃堆栈（同步落盘不丢失），并在 /api/telemetry-summary 中自动生成可操作异常体检报告！
 */
class SelfMonitorLogger(
    private val logDir: File?,
    private val appVersion: String = "16.2.0"
) {
    private val gson = Gson()
    private val queue = LinkedBlockingQueue<MonitorEvent>(512)
    private val memRing = ArrayDeque<MonitorEvent>(420)
    private val ringLock = Any()
    private val running = AtomicBoolean(false)
    private val startMs = System.currentTimeMillis()

    @Volatile
    var currentScreen: String = "AppInit"

    private val totalEventsLogged = AtomicLong(0L)
    private val kwsHits = AtomicInteger(0)
    private val wakeFreePasses = AtomicInteger(0)
    private val wakeFreeSkips = AtomicInteger(0)
    private val asrFinals = AtomicInteger(0)
    private val bargeIns = AtomicInteger(0)
    private val pawEngages = AtomicInteger(0)
    private val pawConfirms = AtomicInteger(0)
    private val dwellConfirms = AtomicInteger(0)
    private val fistConfirms = AtomicInteger(0)
    private val ghostDismisses = AtomicInteger(0)
    private val ghostPosesFiltered = AtomicLong(0L)

    // 滚动视觉性能窗口（最多保留近 120 帧耗时计算 P50/P95）
    private val inferRing = LongArray(120)
    private var inferCount = 0
    private var inferWriteIdx = 0
    private var visionFramesTotal = 0L
    private var visionHandVerifiedFrames = 0L
    private var lastHeartbeatMs = 0L
    private var lastPruneDay = ""

    private val unmatchedUtterances = ArrayDeque<Map<String, Any>>(25)
    private val recentCrashes = ArrayDeque<Map<String, Any>>(8)
    private var writerThread: Thread? = null

    init {
        if (logDir != null) {
            try {
                logDir.mkdirs()
                loadRecentCrashesFromDisk()
                pruneOldLogsIfNeeded()
                startWriterThread()
            } catch (_: Exception) {
            }
        }
    }

    private fun startWriterThread() {
        if (!running.compareAndSet(false, true)) return
        writerThread = Thread({
            val batch = ArrayList<MonitorEvent>(32)
            while (running.get() || queue.isNotEmpty()) {
                try {
                    val first = queue.poll(2, TimeUnit.SECONDS) ?: continue
                    batch.clear()
                    batch.add(first)
                    queue.drainTo(batch, 31)
                    appendBatchToDisk(batch)
                } catch (_: InterruptedException) {
                    break
                } catch (_: Exception) {
                }
            }
        }, "TuantuanSelfMonitorIO").apply {
            isDaemon = true
            priority = Thread.MIN_PRIORITY
            start()
        }
    }

    fun log(
        category: String,
        event: String,
        screen: String = currentScreen,
        data: Map<String, Any?> = emptyMap()
    ) {
        val now = System.currentTimeMillis()
        val item = MonitorEvent(
            ts = formatIso(now),
            ms = now,
            cat = category,
            ev = event,
            scr = screen,
            data = data
        )
        totalEventsLogged.incrementAndGet()
        synchronized(ringLock) {
            if (memRing.size >= 400) memRing.removeFirst()
            memRing.addLast(item)
        }
        if (logDir != null) {
            if (!queue.offer(item)) {
                queue.poll()
                queue.offer(item)
            }
        }
    }

    fun recordScreenTransition(screen: String, action: String, dwellMs: Long? = null) {
        if (action == "RESUME") currentScreen = screen
        val d = linkedMapOf<String, Any?>("action" to action)
        if (dwellMs != null) d["dwellMs"] = dwellMs
        log("APP", "SCREEN_$action", screen, d)
    }

    fun recordVoiceEvent(event: String, data: Map<String, Any?> = emptyMap()) {
        when (event) {
            "KWS_HIT" -> kwsHits.incrementAndGet()
            "WAKE_FREE_PASS" -> wakeFreePasses.incrementAndGet()
            "WAKE_FREE_SKIP" -> wakeFreeSkips.incrementAndGet()
            "ASR_FINAL" -> asrFinals.incrementAndGet()
            "BARGE_IN" -> bargeIns.incrementAndGet()
        }
        log("VOICE", event, currentScreen, data)
    }

    fun recordUnmatchedUtterance(text: String, screen: String = currentScreen) {
        val clean = text.trim()
        if (clean.length < 2) return
        val entry = mapOf("ts" to formatIso(System.currentTimeMillis()), "screen" to screen, "text" to clean)
        synchronized(ringLock) {
            if (unmatchedUtterances.size >= 24) unmatchedUtterances.removeFirst()
            unmatchedUtterances.addLast(entry)
        }
        log("VOICE", "ASR_UNMATCHED", screen, mapOf("text" to clean))
    }

    fun recordGestureEvent(event: String, screen: String = currentScreen, data: Map<String, Any?> = emptyMap()) {
        when (event) {
            "PAW_ENGAGED" -> pawEngages.incrementAndGet()
            "PAW_CONFIRMED" -> {
                pawConfirms.incrementAndGet()
                val mode = data["mode"]?.toString().orEmpty()
                if (mode == "dwell") dwellConfirms.incrementAndGet()
                else if (mode == "fist") fistConfirms.incrementAndGet()
            }
            "PAW_GHOST_DISMISS" -> ghostDismisses.incrementAndGet()
        }
        log("GESTURE", event, screen, data)
    }

    /** 高频视觉帧轻量统计（0 分配、每 30 秒自动落盘一条 HEALTH_SAMPLE 心跳） */
    fun recordVisionFrame(
        screen: String,
        inferMs: Long,
        validPoseCount: Int,
        rawPoseCount: Int,
        handVerified: Boolean,
        pawVisible: Boolean
    ) {
        val rejected = (rawPoseCount - validPoseCount).coerceAtLeast(0)
        if (rejected > 0) ghostPosesFiltered.addAndGet(rejected.toLong())

        var emitHeartbeat = false
        var avgMs = 0
        var p95Ms = 0
        var verRate = 0
        val now = System.currentTimeMillis()
        synchronized(ringLock) {
            visionFramesTotal++
            if (handVerified) visionHandVerifiedFrames++
            inferRing[inferWriteIdx] = inferMs.coerceAtLeast(0L)
            inferWriteIdx = (inferWriteIdx + 1) % inferRing.size
            if (inferCount < inferRing.size) inferCount++

            if (now - lastHeartbeatMs >= 30_000L) {
                lastHeartbeatMs = now
                emitHeartbeat = true
                val (a, p95) = computeInferStatsLocked()
                avgMs = a
                p95Ms = p95
                verRate = if (visionFramesTotal > 0L) {
                    ((visionHandVerifiedFrames * 100.0) / visionFramesTotal).roundToInt()
                } else 0
            }
        }
        if (emitHeartbeat) {
            val rt = Runtime.getRuntime()
            val heapMb = ((rt.totalMemory() - rt.freeMemory()) / (1024L * 1024L)).toInt()
            log(
                "HEALTH",
                "HEARTBEAT_30S",
                screen,
                mapOf(
                    "avgInferMs" to avgMs,
                    "p95InferMs" to p95Ms,
                    "validPoses" to validPoseCount,
                    "ghostFilteredTotal" to ghostPosesFiltered.get(),
                    "handVerifiedPct" to verRate,
                    "pawVisible" to pawVisible,
                    "javaHeapMb" to heapMb
                )
            )
        }
    }

    /** 崩溃同步落盘（在进程退出前强制写入磁盘，永不丢现场堆栈） */
    fun recordCrashSync(threadName: String, throwable: Throwable) {
        val now = System.currentTimeMillis()
        val stack = throwable.stackTraceToString().take(1800)
        val data = mapOf(
            "thread" to threadName,
            "type" to throwable.javaClass.name,
            "message" to (throwable.message ?: ""),
            "stack" to stack
        )
        val ev = MonitorEvent(formatIso(now), now, "CRASH", "UNCAUGHT_EXCEPTION", currentScreen, data)
        synchronized(ringLock) {
            if (recentCrashes.size >= 8) recentCrashes.removeFirst()
            recentCrashes.addLast(mapOf("ts" to ev.ts, "screen" to ev.scr, "type" to throwable.javaClass.simpleName, "message" to (throwable.message ?: "")))
            if (memRing.size >= 400) memRing.removeFirst()
            memRing.addLast(ev)
        }
        try {
            appendBatchToDisk(listOf(ev))
        } catch (_: Exception) {
        }
    }

    fun readRecentEvents(limit: Int = 120, category: String? = null): List<MonitorEvent> {
        val lim = limit.coerceIn(1, 500)
        val catFilter = category?.trim()?.uppercase()?.takeIf { it.isNotEmpty() }
        val memCopy = synchronized(ringLock) { memRing.toList() }
        val filteredMem = if (catFilter == null) memCopy else memCopy.filter { it.cat == catFilter }
        if (filteredMem.size >= lim || logDir == null) {
            return filteredMem.takeLast(lim)
        }
        // 内存环不足时自动从磁盘最新日志补齐（跨重启也能看到重启前的历史记录！）
        val diskEvents = readTailFromDisk(lim * 2, catFilter)
        if (diskEvents.isEmpty()) return filteredMem.takeLast(lim)
        if (filteredMem.isEmpty()) return diskEvents.takeLast(lim)
        val merged = LinkedHashMap<String, MonitorEvent>()
        // V34.2 使用稳定主键去重（磁盘 Gson 数值为 Double，内存为 Int/Long，不再用 data.hashCode() 防止双写）
        for (e in diskEvents) merged["${e.ms}_${e.cat}_${e.ev}_${e.scr}"] = e
        for (e in filteredMem) merged["${e.ms}_${e.cat}_${e.ev}_${e.scr}"] = e
        return merged.values.sortedBy { it.ms }.takeLast(lim)
    }

    fun buildTelemetrySummary(
        voiceDiag: Map<String, Any> = emptyMap(),
        handDiag: Map<String, Any> = emptyMap()
    ): Map<String, Any> {
        val avgInfer: Int
        val p95Infer: Int
        val framesTotal: Long
        val verPct: Int
        val unmatchedSnap: List<Map<String, Any>>
        val crashSnap: List<Map<String, Any>>

        synchronized(ringLock) {
            val (a, p95) = computeInferStatsLocked()
            avgInfer = a
            p95Infer = p95
            framesTotal = visionFramesTotal
            verPct = if (visionFramesTotal > 0L) ((visionHandVerifiedFrames * 100.0) / visionFramesTotal).roundToInt() else 0
            unmatchedSnap = unmatchedUtterances.toList()
            crashSnap = recentCrashes.toList()
        }

        val rt = Runtime.getRuntime()
        val heapUsedMb = ((rt.totalMemory() - rt.freeMemory()) / (1024L * 1024L)).toInt()
        val heapMaxMb = (rt.maxMemory() / (1024L * 1024L)).toInt()

        // 自动异常体检引擎
        val anomalies = mutableListOf<Map<String, Any>>()
        if (crashSnap.isNotEmpty()) {
            anomalies.add(mapOf("code" to "RECENT_CRASH", "severity" to "high", "detail" to "检测到 ${crashSnap.size} 次崩溃记录，请查看 recentCrashes"))
        }
        if (p95Infer > 180 && framesTotal >= 20) {
            anomalies.add(mapOf("code" to "HIGH_VISION_LATENCY", "severity" to "medium", "detail" to "视觉推理 P95 耗时 ${p95Infer}ms 偏高"))
        }
        if (ghostDismisses.get() >= 2) {
            anomalies.add(mapOf("code" to "GHOST_PAW_DISMISSED", "severity" to "medium", "detail" to "触发 ${ghostDismisses.get()} 次静止幽灵猫爪自动熄灭，可进一步检查房间固定误检物"))
        }
        if (unmatchedSnap.size >= 3) {
            anomalies.add(mapOf("code" to "UNMATCHED_VOICE_PHRASES", "severity" to "low", "detail" to "有 ${unmatchedSnap.size} 句语音未匹配控制指令，可用于扩充童声词表"))
        }
        val skips = wakeFreeSkips.get()
        val passes = wakeFreePasses.get()
        if (skips >= 15 && passes == 0) {
            anomalies.add(mapOf("code" to "EXCESSIVE_WAKE_FREE_SKIPS", "severity" to "medium", "detail" to "免唤醒门控连续拦截 $skips 次且 0 放行，请检查摄像头视野或门控阈值"))
        }

        val logFilesInfo = logDir?.listFiles { f -> f.name.endsWith(".jsonl") }
            ?.sortedByDescending { it.name }
            ?.map { mapOf("name" to it.name, "kb" to ((it.length() + 1023L) / 1024L)) }
            ?: emptyList()

        return mapOf(
            "ok" to true,
            "version" to appVersion,
            "uptimeSec" to ((System.currentTimeMillis() - startMs) / 1000L),
            "currentScreen" to currentScreen,
            "totalEventsLogged" to totalEventsLogged.get(),
            "vision" to mapOf(
                "framesSampled" to framesTotal,
                "avgInferMs" to avgInfer,
                "p95InferMs" to p95Infer,
                "ghostPosesFiltered" to ghostPosesFiltered.get(),
                "handVerifiedPct" to verPct,
                "live" to handDiag
            ),
            "voice" to mapOf(
                "kwsHits" to kwsHits.get(),
                "wakeFreePasses" to passes,
                "wakeFreeSkips" to skips,
                "asrFinals" to asrFinals.get(),
                "bargeIns" to bargeIns.get(),
                "unmatchedUtterances" to unmatchedSnap,
                "live" to voiceDiag
            ),
            "gesture" to mapOf(
                "pawEngages" to pawEngages.get(),
                "pawConfirms" to pawConfirms.get(),
                "dwellConfirms" to dwellConfirms.get(),
                "fistConfirms" to fistConfirms.get(),
                "ghostDismisses" to ghostDismisses.get()
            ),
            "memory" to mapOf(
                "javaHeapUsedMb" to heapUsedMb,
                "javaHeapMaxMb" to heapMaxMb
            ),
            "recentCrashes" to crashSnap,
            "anomalies" to anomalies,
            "logFiles" to logFilesInfo
        )
    }

    fun exportLatestLogText(maxBytes: Int = 512 * 1024): String {
        val dir = logDir ?: return ""
        val files = dir.listFiles { f -> f.name.endsWith(".jsonl") }?.sortedByDescending { it.name } ?: return ""
        if (files.isEmpty()) return ""
        val sb = StringBuilder()
        var remain = maxBytes
        for (f in files) {
            if (remain <= 0) break
            val bytes = try {
                val len = f.length()
                if (len <= remain) f.readBytes()
                else {
                    val buf = ByteArray(remain)
                    f.inputStream().use { ins ->
                        ins.skip(len - remain)
                        var off = 0
                        while (off < remain) {
                            val n = ins.read(buf, off, remain - off)
                            if (n <= 0) break
                            off += n
                        }
                        buf.copyOf(off)
                    }
                }
            } catch (_: Exception) {
                continue
            }
            val txt = String(bytes, Charsets.UTF_8)
            sb.insert(0, txt)
            remain -= bytes.size
        }
        return sb.toString()
    }

    fun flushSync() {
        val batch = ArrayList<MonitorEvent>()
        queue.drainTo(batch)
        if (batch.isNotEmpty()) {
            try {
                appendBatchToDisk(batch)
            } catch (_: Exception) {
            }
        }
    }

    fun release() {
        running.set(false)
        writerThread?.interrupt()
        flushSync()
    }

    private fun computeInferStatsLocked(): Pair<Int, Int> {
        if (inferCount == 0) return 0 to 0
        val arr = LongArray(inferCount) { inferRing[it] }
        arr.sort()
        val avg = (arr.sum().toDouble() / inferCount).roundToInt()
        val p95 = arr[((inferCount - 1) * 0.95).toInt().coerceIn(0, inferCount - 1)].toInt()
        return avg to p95
    }

    private fun appendBatchToDisk(batch: List<MonitorEvent>) {
        val dir = logDir ?: return
        pruneOldLogsIfNeeded()
        val day = LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE)
        val file = File(dir, "events_$day.jsonl")
        OutputStreamWriter(FileOutputStream(file, true), Charsets.UTF_8).use { w ->
            for (ev in batch) {
                w.write(gson.toJson(ev))
                w.write('\n'.code)
            }
            w.flush()
        }
    }

    private fun readTailFromDisk(maxLines: Int, catFilter: String?): List<MonitorEvent> {
        val dir = logDir ?: return emptyList()
        val files = dir.listFiles { f -> f.name.endsWith(".jsonl") }?.sortedByDescending { it.name } ?: return emptyList()
        val out = ArrayList<MonitorEvent>()
        for (f in files) {
            if (out.size >= maxLines) break
            val lines = try {
                f.readLines(Charsets.UTF_8)
            } catch (_: Exception) {
                continue
            }
            for (i in lines.indices.reversed()) {
                if (out.size >= maxLines) break
                val raw = lines[i].trim()
                if (raw.isEmpty()) continue
                val ev = try {
                    gson.fromJson(raw, MonitorEvent::class.java)
                } catch (_: Exception) {
                    null
                } ?: continue
                if (catFilter == null || ev.cat == catFilter) {
                    out.add(ev)
                }
            }
        }
        out.reverse()
        return out
    }

    private fun loadRecentCrashesFromDisk() {
        val crashes = readTailFromDisk(8, "CRASH")
        synchronized(ringLock) {
            for (c in crashes) {
                recentCrashes.addLast(
                    mapOf(
                        "ts" to c.ts,
                        "screen" to c.scr,
                        "type" to (c.data["type"] ?: "Exception"),
                        "message" to (c.data["message"] ?: "")
                    )
                )
            }
        }
    }

    private fun pruneOldLogsIfNeeded() {
        val dir = logDir ?: return
        val today = LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE)
        if (today == lastPruneDay) return
        lastPruneDay = today
        val files = dir.listFiles { f -> f.name.startsWith("events_") && f.name.endsWith(".jsonl") }
            ?.sortedByDescending { it.name } ?: return
        var totalBytes = 0L
        for ((idx, f) in files.withIndex()) {
            totalBytes += f.length()
            if (idx >= MAX_DAYS_KEEP || totalBytes > MAX_TOTAL_BYTES) {
                try {
                    f.delete()
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun formatIso(ms: Long): String {
        return Instant.ofEpochMilli(ms)
            .atZone(ZoneId.systemDefault())
            .format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss.SSS"))
    }

    companion object {
        private const val MAX_DAYS_KEEP = 7
        private const val MAX_TOTAL_BYTES = 8L * 1024L * 1024L
    }
}
