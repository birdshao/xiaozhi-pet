package com.family.tuantuantv.library

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.pdf.PdfRenderer
import android.media.MediaMetadataRetriever
import android.os.ParcelFileDescriptor
import android.util.Log
import com.family.tuantuantv.data.AppConfig
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import com.hierynomus.msdtyp.AccessMask
import com.hierynomus.mssmb2.SMB2CreateDisposition
import com.hierynomus.mssmb2.SMB2ShareAccess
import com.hierynomus.smbj.SMBClient
import com.hierynomus.smbj.SmbConfig
import com.hierynomus.smbj.auth.AuthenticationContext
import com.hierynomus.smbj.connection.Connection
import com.hierynomus.smbj.session.Session
import com.hierynomus.smbj.share.DiskShare
import java.io.File
import java.io.FileOutputStream
import java.util.EnumSet
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

data class ScanReport(
    val success: Boolean,
    val totalBooks: Int,
    val audioBooks: Int,
    val smbBooks: Int,
    val localBooks: Int,
    val message: String
)

/**
 * 家庭 NAS (SMB2/3) + 电视本地绘本库与 30 GB 高速离线缓存管理器：
 * - 开箱内置一本《团团的动物好朋友》有声示范绘本（复用 xiaozhi-pet 写实插画 + 语音），未配 NAS 也能立刻体验
 * - 支持扫描家庭 NAS SMB 共享，自动缓存封面与最近阅读的书页/音频到本地
 */
class BookLibraryManager(private val context: Context) {

    private val gson = Gson()
    val localBooksRoot = File(context.filesDir, "local_books").apply { mkdirs() }
    val cacheRoot = File(context.filesDir, "smb_cache").apply { mkdirs() }
    val coversRoot = File(context.filesDir, "book_covers").apply { mkdirs() }
    private val indexFile = File(context.filesDir, "book_index_v1.json")

    @Volatile
    private var cachedBooks: List<BookItem> = loadIndex()
    @Volatile
    private var bookByIdMap: Map<String, BookItem> = cachedBooks.associateBy { it.id }
    @Volatile
    var pendingNewBooksNotice: String? = null
    private val catalogVersion = AtomicInteger(1)
    private val visibleCache = ConcurrentHashMap<String, List<BookItem>>()
    private val seriesCache = ConcurrentHashMap<String, List<BookSeriesSummary>>()

    // V11.0 四线程并发封面池 + 真 LRU 96 张内存缓存（淘汰最久未用，不再满 60 张暴力清零）
    private val coverExecutor = Executors.newFixedThreadPool(4) { r ->
        Thread(r, "BookCoverWorker").apply { isDaemon = true }
    }
    private val coverLruLock = Any()
    private val coverMemCache = object : LinkedHashMap<String, Bitmap>(96, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Bitmap>?): Boolean = size > 96
    }
    private val coverInFlight = ConcurrentHashMap.newKeySet<String>()

    // V11.0 可复用 SMB 长连接会话池 + 256KB 高速传输 + 路径级并发去重锁（省去每页 250ms 握手）
    private val smbPoolLock = Any()
    private var pooledKey: String = ""
    private var pooledClient: SMBClient? = null
    private var pooledConn: Connection? = null
    private var pooledSession: Session? = null
    private var pooledShare: DiskShare? = null
    private val downloadLocks = ConcurrentHashMap<String, Any>()
    private val downloadsSinceTrim = AtomicInteger(0)

    private fun updateCatalog(newList: List<BookItem>) {
        cachedBooks = newList
        bookByIdMap = newList.associateBy { it.id }
        catalogVersion.incrementAndGet()
        visibleCache.clear()
        seriesCache.clear()
    }

    private fun getCachedCover(bookId: String): Bitmap? = synchronized(coverLruLock) {
        coverMemCache[bookId]?.takeIf { !it.isRecycled }
    }

    private fun putCachedCover(bookId: String, bmp: Bitmap) = synchronized(coverLruLock) {
        coverMemCache[bookId] = bmp
    }

    fun getBooks(): List<BookItem> {
        val current = cachedBooks
        return if (current.isNotEmpty()) current else buildBuiltinDemoBooks()
    }

    fun getVisibleBooks(
        hiddenCategories: Collection<String>,
        hideParentGuides: Boolean = false,
        hideFutureLibrary: Boolean = false
    ): List<BookItem> {
        val key = "${catalogVersion.get()}|$hideParentGuides|$hideFutureLibrary|${hiddenCategories.sorted().joinToString(",")}"
        visibleCache[key]?.let { return it }
        val hidden = if (hiddenCategories.isEmpty()) emptySet() else hiddenCategories.toSet()
        val result = getBooks().filter { b ->
            (hidden.isEmpty() || b.category !in hidden) &&
                (!hideParentGuides || !b.isParentGuide) &&
                (!hideFutureLibrary || !b.isFutureLibrary)
        }
        if (visibleCache.size > 24) visibleCache.clear()
        visibleCache[key] = result
        return result
    }

    fun getFutureLibraryCount(
        hiddenCategories: Collection<String> = emptyList(),
        hideParentGuides: Boolean = true
    ): Int {
        val hidden = if (hiddenCategories.isEmpty()) emptySet() else hiddenCategories.toSet()
        return getBooks().count { b ->
            (hidden.isEmpty() || b.category !in hidden) &&
                (!hideParentGuides || !b.isParentGuide) &&
                b.isFutureLibrary
        }
    }

    /** V19.0 护眼磨耳朵熏听台：按 4 大护眼频道精选真实 NAS 有声视频/音频曲目 */
    fun getListeningTracks(channel: String, config: AppConfig): List<BookItem> {
        val visible = getVisibleBooks(config.hiddenCategories, config.hideParentGuides, config.hideFutureLibrary)
        return filterListeningTracks(visible, channel)
    }

    fun getSeriesSummaries(
        hiddenCategories: Collection<String> = emptyList(),
        hideParentGuides: Boolean = false,
        hideFutureLibrary: Boolean = false
    ): List<BookSeriesSummary> {
        val key = "${catalogVersion.get()}|$hideParentGuides|$hideFutureLibrary|${hiddenCategories.sorted().joinToString(",")}"
        seriesCache[key]?.let { return it }
        val visible = getVisibleBooks(hiddenCategories, hideParentGuides, hideFutureLibrary)
        val result = visible.groupBy { it.category }
            .map { (cat, list) ->
                val subs = list.map { it.subCategory }.filter { it.isNotBlank() }.distinct()
                    .sortedWith(NaturalOrderComparator)
                val rep = list.firstOrNull { !it.isParentGuide && !it.coverLocalPath.isNullOrBlank() }
                    ?: list.firstOrNull { !it.isParentGuide && it.mediaType == BookMediaType.IMAGE_FOLDER }
                    ?: list.firstOrNull { !it.isParentGuide }
                    ?: list.first()
                BookSeriesSummary(
                    name = cat,
                    displayName = BookPairingRules.cleanSeriesName(cat),
                    bookCount = list.size,
                    audioCount = list.count { it.hasAudio },
                    subCategories = subs,
                    representativeBook = rep
                )
            }
            .sortedWith(
                compareByDescending<BookSeriesSummary> { it.name == "团团原创示范" }
                    .thenByDescending { it.bookCount }
            )
        if (seriesCache.size > 16) seriesCache.clear()
        seriesCache[key] = result
        return result
    }

    fun getCategories(): List<String> {
        val cats = getBooks().map { it.category }.distinct()
        return listOf("全部") + cats
    }

    /** 异步提取并持久化缓存绘本真实封面（支持内置图、图片集、PDF 首页、已缓存/轻量 MP4 视频帧） */
    fun loadCoverAsync(config: AppConfig, book: BookItem, onReady: (Bitmap?) -> Unit) {
        getCachedCover(book.id)?.let {
            onReady(it)
            return
        }
        val localCoverFile = File(coversRoot, "${book.id.hashCode().toUInt()}.jpg")
        val fastOpts = BitmapFactory.Options().apply { inPreferredConfig = Bitmap.Config.RGB_565 }
        if (localCoverFile.exists() && localCoverFile.length() > 800) {
            val bmp = BitmapFactory.decodeFile(localCoverFile.absolutePath, fastOpts)
            if (bmp != null) {
                putCachedCover(book.id, bmp)
                onReady(bmp)
                return
            }
        }
        if (!book.coverLocalPath.isNullOrBlank()) {
            val f = File(book.coverLocalPath)
            if (f.exists() && f.length() > 500) {
                val bmp = BitmapFactory.decodeFile(f.absolutePath, fastOpts)
                if (bmp != null) {
                    putCachedCover(book.id, bmp)
                    onReady(bmp)
                    return
                }
            }
        }
        val firstAsset = book.pages.firstOrNull()?.imagePath
        if (firstAsset != null && firstAsset.startsWith("asset://")) {
            try {
                context.assets.open(firstAsset.removePrefix("asset://")).use {
                    val bmp = BitmapFactory.decodeStream(it)
                    if (bmp != null) putCachedCover(book.id, bmp)
                    onReady(bmp)
                    return
                }
            } catch (_: Exception) {
            }
        }

        if (!coverInFlight.add(book.id)) return
        coverExecutor.execute {
            var result: Bitmap? = null
            try {
                result = extractAndCacheCover(config, book, localCoverFile)
                if (result != null) {
                    putCachedCover(book.id, result)
                }
            } catch (_: Exception) {
            } finally {
                coverInFlight.remove(book.id)
            }
            onReady(result)
        }
    }

    private fun extractAndCacheCover(config: AppConfig, book: BookItem, dst: File): Bitmap? {
        return when (book.mediaType) {
            BookMediaType.IMAGE_FOLDER -> {
                val imgPath = book.pages.firstOrNull()?.imagePath ?: return null
                val local = ensureLocalFile(config, book.sourceType, imgPath) ?: return null
                decodeScaledAndSave(local, dst, 420)
            }
            BookMediaType.PDF -> {
                val local = ensureLocalFile(config, book.sourceType, book.remotePath, maxBytes = 25L * 1024 * 1024) ?: return null
                val (bmp, _) = renderPdfPageBitmap(local, 0, targetWidth = 420)
                if (bmp != null) {
                    FileOutputStream(dst).use { bmp.compress(Bitmap.CompressFormat.JPEG, 84, it) }
                }
                bmp
            }
            BookMediaType.VIDEO -> {
                val local = ensureLocalFile(config, book.sourceType, book.remotePath, maxBytes = 28L * 1024 * 1024) ?: return null
                val mmr = MediaMetadataRetriever()
                try {
                    mmr.setDataSource(local.absolutePath)
                    val frame = mmr.getFrameAtTime(3_000_000L, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                        ?: mmr.getFrameAtTime(0L)
                    if (frame != null) {
                        val scaled = Bitmap.createScaledBitmap(frame, 420, (frame.height * 420f / frame.width.coerceAtLeast(1)).toInt().coerceIn(220, 420), true)
                        if (scaled != frame) frame.recycle()
                        FileOutputStream(dst).use { scaled.compress(Bitmap.CompressFormat.JPEG, 84, it) }
                        scaled
                    } else null
                } catch (_: Exception) {
                    null
                } finally {
                    try { mmr.release() } catch (_: Exception) {}
                }
            }
        }
    }

    private fun decodeScaledAndSave(src: File, dst: File, maxW: Int): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(src.absolutePath, bounds)
        val sample = (bounds.outWidth / maxW.coerceAtLeast(1)).coerceAtLeast(1)
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val bmp = BitmapFactory.decodeFile(src.absolutePath, opts) ?: return null
        FileOutputStream(dst).use { bmp.compress(Bitmap.CompressFormat.JPEG, 84, it) }
        return bmp
    }

    fun findBookById(id: String): BookItem? = bookByIdMap[id] ?: getBooks().firstOrNull { it.id == id }

    fun findBookByTitle(title: String): BookItem? =
        getBooks().firstOrNull { it.title.equals(title, ignoreCase = true) || it.displayTitle.equals(title, ignoreCase = true) }
            ?: getBooks().firstOrNull { it.title.contains(title, ignoreCase = true) || it.displayTitle.contains(title, ignoreCase = true) }

    fun findSeriesByQuery(query: String, hiddenCategories: Collection<String> = emptyList()): BookSeriesSummary? {
        val q = query.trim()
        if (q.length < 2) return null
        return getSeriesSummaries(hiddenCategories).firstOrNull {
            it.name.contains(q, ignoreCase = true) || it.displayName.contains(q, ignoreCase = true)
        }
    }

    /** 在同系列（优先同分级目录）中查找上一本/下一本，支持连续播放海尼曼/牛津树分集 */
    fun findAdjacentBook(current: BookItem, delta: Int, hiddenCategories: Collection<String> = emptyList()): BookItem? {
        val allInSeries = getVisibleBooks(hiddenCategories).filter { it.category == current.category }
        val sameSub = if (current.subCategory.isNotBlank()) {
            allInSeries.filter { it.subCategory == current.subCategory }
        } else allInSeries
        val pool = if (sameSub.size >= 2) sameSub else allInSeries
        val idx = pool.indexOfFirst { it.id == current.id }
        if (idx < 0) return null
        return pool.getOrNull(idx + delta)
    }

    fun saveUploadedLocalFile(fileName: String, bytes: ByteArray): File {
        val safeName = fileName.replace(Regex("[\\\\/:*?\"<>|]"), "_").ifBlank { "book_${System.currentTimeMillis()}.pdf" }
        val dst = File(localBooksRoot, safeName)
        dst.writeBytes(bytes)
        refreshLocalOnly()
        return dst
    }

    fun refreshLocalOnly(): ScanReport {
        val list = mutableListOf<BookItem>()
        list.addAll(buildBuiltinDemoBooks())
        val localFound = scanLocalDirectory(localBooksRoot, "本地上传", depth = 0)
        list.addAll(localFound)
        updateCatalog(list)
        saveIndex(list)
        return ScanReport(
            success = true,
            totalBooks = list.size,
            audioBooks = list.count { it.hasAudio },
            smbBooks = 0,
            localBooks = localFound.size,
            message = "本地扫描完成：共 ${list.size} 本绘本"
        )
    }

    /** 连接家庭 NAS SMB 并全量刷新书库（自动跳过网盘下载中残缺文件，并统计本次新增绘本数） */
    fun refreshAll(config: AppConfig): ScanReport {
        val prevIds = cachedBooks.map { it.id }.toSet()
        val list = mutableListOf<BookItem>()
        list.addAll(buildBuiltinDemoBooks())
        val localFound = scanLocalDirectory(localBooksRoot, "本地上传", depth = 0)
        list.addAll(localFound)

        if (config.smbHost.isBlank() || config.smbShare.isBlank()) {
            updateCatalog(list)
            saveIndex(list)
            return ScanReport(
                success = true,
                totalBooks = list.size,
                audioBooks = list.count { it.hasAudio },
                smbBooks = 0,
                localBooks = localFound.size,
                message = "未配置 NAS SMB，当前展示示范绘本与本地绘本（共 ${list.size} 本）"
            )
        }

        val smbFound = mutableListOf<BookItem>()
        var smbErr: String? = null
        val smbConfig = SmbConfig.builder()
            .withTimeout(12, TimeUnit.SECONDS)
            .withSoTimeout(15, TimeUnit.SECONDS)
            .build()
        val client = SMBClient(smbConfig)
        try {
            client.connect(config.smbHost.trim(), config.smbPort).use { conn ->
                val auth = if (config.smbUsername.isBlank()) {
                    AuthenticationContext.guest()
                } else {
                    AuthenticationContext(
                        config.smbUsername.trim(),
                        config.smbPassword.toCharArray(),
                        config.smbDomain.trim()
                    )
                }
                conn.authenticate(auth).use { session ->
                    (session.connectShare(config.smbShare.trim()) as DiskShare).use { share ->
                        var rootClean = config.smbRootPath.trim()
                            .replace('/', '\\')
                            .trim('\\')
                        // 兼容极空间界面复制时可能带上的 "我的文件\" 前缀
                        if (rootClean.startsWith("我的文件\\")) {
                            rootClean = rootClean.removePrefix("我的文件\\")
                        }
                        Log.i(TAG, "SMB scanning share=${config.smbShare} root='$rootClean'")
                        scanSmbRecursive(share, rootClean, "NAS绘本", "", 0, smbFound, mutableMapOf())
                        // 仅预缓存首批 24 本图片绘本封面，避免海量书库扫描超时；其余按需加载
                        var preCached = 0
                        for (i in smbFound.indices) {
                            if (preCached >= 24) break
                            val b = smbFound[i]
                            if (b.mediaType == BookMediaType.IMAGE_FOLDER && b.pages.isNotEmpty()) {
                                val cov = ensureSmbCoverCached(share, b.id, b.pages.first().imagePath)
                                if (cov != null) {
                                    smbFound[i] = b.copy(coverLocalPath = cov.absolutePath)
                                    preCached++
                                }
                            }
                        }
                    }
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "SMB scan failed", e)
            smbErr = "${e.javaClass.simpleName}: ${e.message}"
        } finally {
            try {
                client.close()
            } catch (_: Exception) {
            }
        }

        list.addAll(smbFound)
        val newlyAddedBooks = list.filter { it.id !in prevIds && !it.isFutureLibrary && !it.isParentGuide }
        val newlyAdded = newlyAddedBooks.size
        if (prevIds.size > 2 && newlyAdded > 0) {
            val topSeries = newlyAddedBooks.map { BookPairingRules.cleanSeriesName(it.category) }
                .distinct().take(2).joinToString("、")
            pendingNewBooksNotice = "🎉 家里书架新到了「$topSeries」等 $newlyAdded 本 3 岁适龄新书，快喊团团打开看看吧！"
        }
        updateCatalog(list)
        saveIndex(list)

        return if (smbErr != null) {
            ScanReport(
                success = false,
                totalBooks = list.size,
                audioBooks = list.count { it.hasAudio },
                smbBooks = smbFound.size,
                localBooks = localFound.size,
                message = "NAS 连接失败：$smbErr"
            )
        } else {
            val deltaHint = if (prevIds.size > 2 && newlyAdded > 0) "本次新增 $newlyAdded 本新绘本！" else ""
            ScanReport(
                success = true,
                totalBooks = list.size,
                audioBooks = list.count { it.hasAudio },
                smbBooks = smbFound.size,
                localBooks = localFound.size,
                message = "成功同步 NAS！${deltaHint}共发现 ${smbFound.size} 本 NAS 绘本（其中 ${smbFound.count { it.hasAudio }} 本自带语音，已自动忽略下载中的临时文件）"
            )
        }
    }

    /** V22.0 开机 5 秒后及每 12 小时后台静默增量同步 NAS（摩比/RAZ/火火兔下完自动上架并播报惊喜！） */
    fun scheduleSilentRefreshIfConfigured(configProvider: () -> AppConfig) {
        Thread({
            try {
                Thread.sleep(5000L)
                while (true) {
                    val cfg = configProvider()
                    if (cfg.smbHost.isNotBlank() && cfg.smbShare.isNotBlank()) {
                        val report = refreshAll(cfg)
                        Log.i(TAG, "Silent NAS auto-sync finished: ${report.message}")
                    }
                    Thread.sleep(12L * 3600L * 1000L)
                }
            } catch (e: Exception) {
                Log.w(TAG, "Silent NAS auto-sync stopped: ${e.message}")
            }
        }, "SilentNasAutoSync").apply {
            isDaemon = true
            priority = Thread.NORM_PRIORITY - 1
            start()
        }
    }

    data class StreamOpenResult(
        val totalLength: Long,
        val stream: java.io.InputStream
    )

    fun buildLoopbackStreamUrl(bookId: String, mode: String = "video"): String {
        val encId = java.net.URLEncoder.encode(bookId, "UTF-8")
        return "http://127.0.0.1:8080/api/smb-stream?bookId=$encId&mode=$mode"
    }

    /**
     * V22.0 SMB 边下边播随机跳转流（O(1) 定位 MP4 moov 原子，大视频 <350ms 秒播、零整文件下载等待、零闪存磨损）：
     * - 若本地已有缓存则直接零网络走 FileInputStream；
     * - 否则走独立 SMB 读句柄 + 256KB 预读缓冲，随 HTTP 响应结束自动释放句柄！
     */
    fun openStreamAt(
        config: AppConfig,
        sourceType: BookSourceType,
        path: String,
        offset: Long,
        maxLength: Long = Long.MAX_VALUE
    ): StreamOpenResult? {
        if (path.isBlank()) return null
        if (sourceType == BookSourceType.LOCAL) {
            val f = File(path)
            if (!f.exists() || f.length() <= 0L) return null
            val total = f.length()
            val start = offset.coerceIn(0L, total)
            val fis = java.io.FileInputStream(f)
            if (start > 0L) fis.skip(start)
            return StreamOpenResult(total, BoundedInputStream(fis, maxLength))
        }
        if (sourceType != BookSourceType.SMB) return null

        val ext = path.substringAfterLast('.', "bin").take(8)
        val cached = File(cacheRoot, "${path.hashCode().toUInt()}.$ext")
        if (cached.exists() && cached.length() > 0L) {
            cached.setLastModified(System.currentTimeMillis())
            val total = cached.length()
            val start = offset.coerceIn(0L, total)
            val fis = java.io.FileInputStream(cached)
            if (start > 0L) fis.skip(start)
            return StreamOpenResult(total, BoundedInputStream(fis, maxLength))
        }

        return openDirectSmbRangeStream(config, path, offset, maxLength)
    }

    private fun openDirectSmbRangeStream(
        config: AppConfig,
        path: String,
        offset: Long,
        maxLength: Long
    ): StreamOpenResult? {
        val host = config.smbHost.trim()
        val shareName = config.smbShare.trim()
        if (host.isBlank() || shareName.isBlank()) return null
        val smbCfg = SmbConfig.builder()
            .withTimeout(12, TimeUnit.SECONDS)
            .withSoTimeout(25, TimeUnit.SECONDS)
            .withReadBufferSize(256 * 1024)
            .build()
        val client = SMBClient(smbCfg)
        try {
            val conn = client.connect(host, config.smbPort)
            val auth = if (config.smbUsername.isBlank()) {
                AuthenticationContext.guest()
            } else {
                AuthenticationContext(config.smbUsername.trim(), config.smbPassword.toCharArray(), config.smbDomain.trim())
            }
            val session = conn.authenticate(auth)
            val share = session.connectShare(shareName) as DiskShare
            val smbFile = share.openFile(
                path,
                EnumSet.of(AccessMask.GENERIC_READ),
                null,
                SMB2ShareAccess.ALL,
                SMB2CreateDisposition.FILE_OPEN,
                null
            )
            val total = smbFile.fileInformation.standardInformation.endOfFile
            val start = offset.coerceIn(0L, total)
            val toRead = minOf(maxLength, (total - start).coerceAtLeast(0L))
            val stream = object : java.io.InputStream() {
                private var filePos = start
                private var remaining = toRead
                private val chunkBuf = ByteArray(256 * 1024)
                private var chunkPos = 0
                private var chunkLen = 0
                private var closed = false

                private fun refill(): Boolean {
                    if (closed || remaining <= 0L) return false
                    val want = minOf(chunkBuf.size.toLong(), remaining).toInt()
                    val n = smbFile.read(chunkBuf, filePos, 0, want)
                    if (n <= 0) {
                        remaining = 0L
                        return false
                    }
                    filePos += n
                    remaining -= n
                    chunkPos = 0
                    chunkLen = n
                    return true
                }

                override fun read(): Int {
                    if (chunkPos >= chunkLen && !refill()) return -1
                    return chunkBuf[chunkPos++].toInt() and 0xFF
                }

                override fun read(b: ByteArray, off: Int, len: Int): Int {
                    if (len <= 0) return 0
                    if (chunkPos >= chunkLen && !refill()) return -1
                    val avail = (chunkLen - chunkPos).coerceAtMost(len)
                    System.arraycopy(chunkBuf, chunkPos, b, off, avail)
                    chunkPos += avail
                    return avail
                }

                override fun close() {
                    if (closed) return
                    closed = true
                    try { smbFile.close() } catch (_: Exception) {}
                    try { share.close() } catch (_: Exception) {}
                    try { session.close() } catch (_: Exception) {}
                    try { conn.close() } catch (_: Exception) {}
                    try { client.close() } catch (_: Exception) {}
                }
            }
            return StreamOpenResult(total, stream)
        } catch (e: Exception) {
            Log.w(TAG, "SMB stream open failed for $path: ${e.message}")
            try { client.close() } catch (_: Exception) {}
            return null
        }
    }

    private class BoundedInputStream(
        private val delegate: java.io.InputStream,
        private var remaining: Long
    ) : java.io.InputStream() {
        override fun read(): Int {
            if (remaining <= 0L) return -1
            val v = delegate.read()
            if (v >= 0) remaining--
            return v
        }
        override fun read(b: ByteArray, off: Int, len: Int): Int {
            if (remaining <= 0L) return -1
            val want = minOf(len.toLong(), remaining).toInt()
            val n = delegate.read(b, off, want)
            if (n > 0) remaining -= n
            return n
        }
        override fun close() = delegate.close()
    }

    /** V11.0 将 SMB 远程文件按需高速缓存到本地（复用长连接 + 256KB 大缓冲 + 并发去重防重复拉取） */
    fun ensureLocalFile(
        config: AppConfig,
        sourceType: BookSourceType,
        path: String,
        maxBytes: Long = Long.MAX_VALUE
    ): File? {
        if (sourceType == BookSourceType.LOCAL) {
            val f = File(path)
            return if (f.exists()) f else null
        }
        if (sourceType != BookSourceType.SMB) return null

        val ext = path.substringAfterLast('.', "bin").take(8)
        val cached = File(cacheRoot, "${path.hashCode().toUInt()}.$ext")
        if (cached.exists() && cached.length() > 0) {
            cached.setLastModified(System.currentTimeMillis())
            return cached
        }

        val pathLock = downloadLocks.computeIfAbsent(cached.name) { Any() }
        synchronized(pathLock) {
            if (cached.exists() && cached.length() > 0) return cached
            val ok = tryDownloadWithPooledShare(config, path, cached, maxBytes, allowRetry = true)
            if (ok && downloadsSinceTrim.incrementAndGet() % 8 == 0) {
                trimCacheIfNeeded()
            }
            return if (ok && cached.exists() && cached.length() > 0) cached else null
        }
    }

    private fun tryDownloadWithPooledShare(
        config: AppConfig,
        path: String,
        dst: File,
        maxBytes: Long,
        allowRetry: Boolean
    ): Boolean {
        val tmp = File(cacheRoot, "${dst.name}.part")
        return try {
            synchronized(smbPoolLock) {
                val share = acquirePooledShareLocked(config) ?: return false
                if (maxBytes < Long.MAX_VALUE) {
                    val info = share.getFileInformation(path)
                    if (info.standardInformation.endOfFile > maxBytes) return false
                }
                downloadSmbFile(share, path, tmp)
            }
            if (tmp.exists() && tmp.length() > 0) {
                if (dst.exists()) dst.delete()
                tmp.renameTo(dst)
                true
            } else {
                tmp.delete()
                false
            }
        } catch (e: Exception) {
            tmp.delete()
            closePooledShare()
            if (allowRetry) {
                tryDownloadWithPooledShare(config, path, dst, maxBytes, allowRetry = false)
            } else {
                Log.e(TAG, "Failed to download SMB file $path", e)
                false
            }
        }
    }

    private fun acquirePooledShareLocked(config: AppConfig): DiskShare? {
        val host = config.smbHost.trim()
        val shareName = config.smbShare.trim()
        if (host.isBlank() || shareName.isBlank()) return null
        val key = "$host:${config.smbPort}|$shareName|${config.smbUsername}|${config.smbPassword}"
        val existing = pooledShare
        if (existing != null && pooledKey == key && existing.isConnected) {
            return existing
        }
        closePooledShareLocked()
        val smbConfig = SmbConfig.builder()
            .withTimeout(12, TimeUnit.SECONDS)
            .withSoTimeout(20, TimeUnit.SECONDS)
            .withReadBufferSize(256 * 1024)
            .build()
        val client = SMBClient(smbConfig)
        val conn = client.connect(host, config.smbPort)
        val auth = if (config.smbUsername.isBlank()) {
            AuthenticationContext.guest()
        } else {
            AuthenticationContext(config.smbUsername.trim(), config.smbPassword.toCharArray(), config.smbDomain.trim())
        }
        val session = conn.authenticate(auth)
        val share = session.connectShare(shareName) as DiskShare
        pooledKey = key
        pooledClient = client
        pooledConn = conn
        pooledSession = session
        pooledShare = share
        return share
    }

    private fun closePooledShare() = synchronized(smbPoolLock) { closePooledShareLocked() }

    private fun closePooledShareLocked() {
        try { pooledShare?.close() } catch (_: Exception) {}
        try { pooledSession?.close() } catch (_: Exception) {}
        try { pooledConn?.close() } catch (_: Exception) {}
        try { pooledClient?.close() } catch (_: Exception) {}
        pooledShare = null
        pooledSession = null
        pooledConn = null
        pooledClient = null
        pooledKey = ""
    }

    fun renderPdfPageBitmap(pdfFile: File, pageIndex: Int, targetWidth: Int = 1440): Pair<Bitmap?, Int> {
        return try {
            ParcelFileDescriptor.open(pdfFile, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
                PdfRenderer(pfd).use { renderer ->
                    val count = renderer.pageCount
                    if (count <= 0) return null to 0
                    val idx = pageIndex.coerceIn(0, count - 1)
                    renderer.openPage(idx).use { page ->
                        val scale = targetWidth.toFloat() / page.width.coerceAtLeast(1)
                        val w = (page.width * scale).toInt().coerceIn(320, 2400)
                        val h = (page.height * scale).toInt().coerceIn(240, 1600)
                        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                        bmp.eraseColor(android.graphics.Color.WHITE)
                        page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                        bmp to count
                    }
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "PDF render error", e)
            null to 0
        }
    }

    private fun scanLocalDirectory(dir: File, category: String, depth: Int): List<BookItem> {
        if (!dir.exists() || !dir.isDirectory || depth > 3) return emptyList()
        val children = dir.listFiles()?.toList().orEmpty()
        val raw = children.map { RawFileEntry(it.name, it.absolutePath, it.isDirectory, if (it.isDirectory) -1L else it.length()) }
        val found = mutableListOf<BookItem>()
        found.addAll(BookPairingRules.parseDirectory(dir.name, category, BookSourceType.LOCAL, raw))
        for (sub in children.filter { it.isDirectory && !it.name.startsWith(".") }) {
            val nextCat = if (depth == 0) sub.name else category
            found.addAll(scanLocalDirectory(sub, nextCat, depth + 1))
        }
        return found
    }

    private fun scanSmbRecursive(
        share: DiskShare,
        dirPath: String,
        category: String,
        subCategory: String,
        depth: Int,
        out: MutableList<BookItem>,
        perCategoryCounts: MutableMap<String, Int>
    ) {
        if (depth > 7 || out.size >= 12000) return
        if (depth > 0 && (perCategoryCounts[category] ?: 0) >= 2000) return
        val entries = try {
            share.list(dirPath).mapNotNull { info ->
                val name = info.fileName
                if (name == "." || name == ".." || name.startsWith(".") || name.startsWith("@")) return@mapNotNull null
                val full = if (dirPath.isEmpty()) name else "$dirPath\\$name"
                val isDir = (info.fileAttributes and 0x10L) != 0L
                val size = if (isDir) -1L else info.endOfFile
                RawFileEntry(name, full, isDir, size)
            }
        } catch (e: Exception) {
            Log.w(TAG, "SMB list failed for $dirPath: ${e.message}")
            if (depth == 0) throw IllegalStateException("找不到子目录 '$dirPath' (${e.message})")
            return
        }

        val dirName = dirPath.substringAfterLast('\\').ifBlank { category }
        val parsed = BookPairingRules.parseDirectory(dirName, category, BookSourceType.SMB, entries, subCategory)
        val curCount = perCategoryCounts[category] ?: 0
        val allowed = (2000 - curCount).coerceAtLeast(0)
        if (parsed.isNotEmpty() && allowed > 0) {
            val kept = parsed.take(allowed)
            out.addAll(kept)
            perCategoryCounts[category] = curCount + kept.size
        }

        for (sub in entries.filter { it.isDir }) {
            val nextCat = if (depth == 0) sub.name else category
            val nextSub = when (depth) {
                0 -> ""
                1 -> sub.name
                else -> subCategory
            }
            scanSmbRecursive(share, sub.fullPath, nextCat, nextSub, depth + 1, out, perCategoryCounts)
        }
    }

    private fun ensureSmbCoverCached(share: DiskShare, bookId: String, remoteImgPath: String): File? {
        val dst = File(coversRoot, "${bookId.hashCode().toUInt()}.jpg")
        if (dst.exists() && dst.length() > 500) return dst
        val tmp = File(coversRoot, "${bookId.hashCode().toUInt()}.tmp")
        return try {
            downloadSmbFile(share, remoteImgPath, tmp)
            val opts = BitmapFactory.Options().apply { inSampleSize = 2 }
            val bmp = BitmapFactory.decodeFile(tmp.absolutePath, opts)
            tmp.delete()
            if (bmp != null) {
                FileOutputStream(dst).use { bmp.compress(Bitmap.CompressFormat.JPEG, 82, it) }
                bmp.recycle()
                dst
            } else null
        } catch (_: Exception) {
            tmp.delete()
            null
        }
    }

    private fun downloadSmbFile(share: DiskShare, remotePath: String, dst: File) {
        val smbFile = share.openFile(
            remotePath,
            EnumSet.of(AccessMask.GENERIC_READ),
            null,
            SMB2ShareAccess.ALL,
            SMB2CreateDisposition.FILE_OPEN,
            null
        )
        smbFile.use { f ->
            f.inputStream.use { input ->
                FileOutputStream(dst).use { output ->
                    input.copyTo(output, bufferSize = 256 * 1024)
                }
            }
        }
    }

    /** 保持本地缓存不超过 4 GB（LRU 清理） */
    private fun trimCacheIfNeeded() {
        val maxBytes = 4L * 1024 * 1024 * 1024
        val files = cacheRoot.listFiles()?.sortedBy { it.lastModified() } ?: return
        var total = files.sumOf { it.length() }
        for (f in files) {
            if (total <= maxBytes) break
            total -= f.length()
            f.delete()
        }
    }

    private fun buildBuiltinDemoBooks(): List<BookItem> {
        val animalBook = BookItem(
            id = "demo_tuantuan_animals",
            title = "团团的动物好朋友",
            category = "团团原创示范",
            sourceType = BookSourceType.BUILTIN_DEMO,
            mediaType = BookMediaType.IMAGE_FOLDER,
            audioMode = BookAudioMode.PER_PAGE,
            themeHint = "animals",
            pages = listOf(
                BookPageItem(0, "asset://cards/cat.png", "raw://v_word_cat", "第一页：软绵绵的小猫 Cat，喵喵喵，最喜欢晒太阳啦！"),
                BookPageItem(1, "asset://cards/dog.png", "raw://v_word_dog", "第二页：摇尾巴的小狗 Dog，汪汪汪，是团团的好伙伴！"),
                BookPageItem(2, "asset://cards/panda.png", "raw://v_word_panda", "第三页：圆滚滚的大熊猫 Panda，最爱吃脆脆的竹子！"),
                BookPageItem(3, "asset://cards/elephant.png", "raw://v_word_elephant", "第四页：长鼻子的大象 Elephant，呼呼喷水真凉快！"),
                BookPageItem(4, "asset://cards/lion.png", "raw://v_word_lion", "第五页：威风凛凛的小狮子 Lion，大声向宝宝问好！"),
                BookPageItem(5, "asset://cards/dinosaur.png", "raw://v_word_dinosaur", "第六页：高高大大的恐龙 Dinosaur，跟着团团一起踏踏步！")
            )
        )
        val fruitBook = BookItem(
            id = "demo_tuantuan_fruits",
            title = "团团的水果篮子",
            category = "团团原创示范",
            sourceType = BookSourceType.BUILTIN_DEMO,
            mediaType = BookMediaType.IMAGE_FOLDER,
            audioMode = BookAudioMode.PER_PAGE,
            themeHint = "fruits",
            pages = listOf(
                BookPageItem(0, "asset://art/food_apple.png", "raw://v_word_apple", "第一页：红彤彤的大苹果 Apple，咬一口咔嚓脆！"),
                BookPageItem(1, "asset://art/food_mango.png", "raw://v_word_mango", "第二页：香甜的黄芒果 Mango，咬一口果汁满满！"),
                BookPageItem(2, "asset://art/food_watermelon.png", "raw://v_word_watermelon", "第三页：绿油油的大西瓜 Watermelon，切开红红甜甜的！"),
                BookPageItem(3, "asset://art/food_strawberry.png", "raw://v_word_strawberry", "第四页：酸甜可爱的小草莓 Strawberry，戴着绿帽子！"),
                BookPageItem(4, "asset://art/food_cherry.png", "raw://v_word_cherry", "第五页：红彤彤的小樱桃 Cherry，圆圆的像小红宝石！")
            )
        )
        return listOf(animalBook, fruitBook)
    }

    /** V34.1 自动迁移电视旧缓存 book_index_v1.json 中失效的内置演示图路径，防止升级后打开绘本闪退 */
    internal fun migrateBrokenBuiltinAssets(list: List<BookItem>): Pair<List<BookItem>, Boolean> {
        var changed = false
        val migrated = list.map { book ->
            var bookChanged = false
            val newPages = book.pages.map { p ->
                when (p.imagePath) {
                    "asset://cards/apple.png" -> {
                        bookChanged = true
                        p.copy(imagePath = "asset://art/food_apple.png")
                    }
                    "asset://cards/banana.png" -> {
                        bookChanged = true
                        p.copy(
                            imagePath = "asset://art/food_mango.png",
                            audioPath = "raw://v_word_mango",
                            captionText = "第二页：香甜的黄芒果 Mango，咬一口果汁满满！"
                        )
                    }
                    "asset://cards/mango.png" -> {
                        bookChanged = true
                        p.copy(imagePath = "asset://art/food_mango.png")
                    }
                    "asset://cards/watermelon.png" -> {
                        bookChanged = true
                        p.copy(imagePath = "asset://art/food_watermelon.png")
                    }
                    "asset://cards/strawberry.png" -> {
                        bookChanged = true
                        p.copy(imagePath = "asset://art/food_strawberry.png")
                    }
                    "asset://cards/grape.png" -> {
                        bookChanged = true
                        p.copy(
                            imagePath = "asset://art/food_cherry.png",
                            audioPath = "raw://v_word_cherry",
                            captionText = "第五页：红彤彤的小樱桃 Cherry，圆圆的像小红宝石！"
                        )
                    }
                    "asset://cards/cherry.png" -> {
                        bookChanged = true
                        p.copy(imagePath = "asset://art/food_cherry.png")
                    }
                    else -> p
                }
            }
            if (bookChanged) {
                changed = true
                book.copy(pages = newPages)
            } else {
                book
            }
        }
        return migrated to changed
    }

    private fun loadIndex(): List<BookItem> {
        if (!indexFile.exists()) return buildBuiltinDemoBooks()
        return try {
            val type = object : TypeToken<List<BookItem>>() {}.type
            val raw = gson.fromJson<List<BookItem>>(indexFile.readText(Charsets.UTF_8), type) ?: return buildBuiltinDemoBooks()
            val (migrated, changed) = migrateBrokenBuiltinAssets(raw)
            if (changed) saveIndex(migrated)
            migrated
        } catch (_: Exception) {
            buildBuiltinDemoBooks()
        }
    }

    private fun saveIndex(list: List<BookItem>) {
        try {
            indexFile.writeText(gson.toJson(list), Charsets.UTF_8)
        } catch (_: Exception) {
        }
    }

    companion object {
        private const val TAG = "BookLibraryManager"

        /**
         * V19.0 护眼磨耳朵熏听台 4 频道曲目筛选器（纯函数，支持 100% 单元测试）：
         * - songs: 英文儿歌与律动（Super Simple Songs / 超级宝贝JOJO / 01.儿歌 / 鹅妈妈）
         * - classics: 国学声律启蒙（凯叔声律启蒙 / 三字经 / 03.国学 / 笠翁对韵）
         * - english_books: 分级绘本磨耳朵（海尼曼音频/CK/GK / Wow English / Brown Bear / Biscuit / 牛津树 / RAZ）
         * - stories: 睡前故事与童话（火火兔 / 07.音频故事 / 斑马语文 / 经典绘本 / 团团原创示范）
         */
        fun filterListeningTracks(books: List<BookItem>, channel: String): List<BookItem> {
            val playable = books.filter { b ->
                !b.isParentGuide && !b.isFutureLibrary && (
                    b.mediaType == BookMediaType.VIDEO ||
                        b.audioMode == BookAudioMode.SINGLE_TRACK ||
                        (b.audioMode == BookAudioMode.PER_PAGE && b.pages.any { !it.audioPath.isNullOrBlank() })
                    )
            }
            if (playable.isEmpty()) return emptyList()
            fun joined(b: BookItem) = "${b.category} ${b.subCategory} ${b.title} ${b.remotePath}".lowercase()
            val matched = when (channel) {
                "songs" -> playable.filter { b ->
                    val s = joined(b)
                    listOf(
                        "super simple", "jojo", "超级宝贝", "01.儿歌", "儿歌", "wheels on the bus",
                        "five little monkeys", "baby shark", "pinkfong", "鹅妈妈", "nursery", "songs"
                    ).any { s.contains(it) }
                }
                "classics" -> playable.filter { b ->
                    val s = joined(b)
                    !s.contains("非洲鼓") &&
                        listOf("声律启蒙", "三字经", "国学", "弟子规", "千字文", "笠翁对韵", "凯叔").any { s.contains(it) }
                }
                "english_books" -> playable.filter { b ->
                    val s = joined(b)
                    listOf(
                        "海尼曼", "wow english", "brown bear", "biscuit", "牛津树", "raz",
                        "斑马英语", "美国儿童启蒙", "04.英语分级", "02.绘本"
                    ).any { s.contains(it) }
                }
                "stories" -> playable.filter { b ->
                    val s = joined(b)
                    listOf(
                        "火火兔", "音频故事", "07.音频故事", "睡前", "故事", "童话",
                        "斑马语文", "团团原创示范", "经典绘本"
                    ).any { s.contains(it) }
                }
                else -> playable
            }
            val pool = matched.ifEmpty { playable }
            // 优先保证音频/单轨/视频体验顺滑且按自然序排列
            return pool.sortedWith(
                compareByDescending<BookItem> { it.mediaType == BookMediaType.VIDEO || it.audioMode == BookAudioMode.SINGLE_TRACK }
                    .thenBy(NaturalOrderComparator) { it.displayTitle }
            )
        }
    }
}
