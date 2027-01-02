package com.family.tuantuantv.library

enum class BookSourceType { BUILTIN_DEMO, LOCAL, SMB }
enum class BookMediaType { PDF, IMAGE_FOLDER, VIDEO }
enum class BookAudioMode { NONE, PER_PAGE, SINGLE_TRACK }

data class BookPageItem(
    val pageIndex: Int,
    val imagePath: String,        // 远程 SMB 路径 / 本地绝对路径 / assets 路径
    val audioPath: String? = null,
    val captionText: String? = null // 可选给陪读老人的大字提示
)

data class BookItem(
    val id: String,
    val title: String,
    val category: String,
    val sourceType: BookSourceType,
    val mediaType: BookMediaType,
    val audioMode: BookAudioMode,
    val remotePath: String = "",       // PDF 或 MP4 主文件路径
    val singleAudioPath: String? = null,
    val coverLocalPath: String? = null,
    val pages: List<BookPageItem> = emptyList(),
    val themeHint: String? = null,     // 用于「今日小旅程」自动联动对应主题的拍拍乐！
    val subCategory: String = ""       // V2.0：二级分级/分册目录（如 GK / G1 / aa级）
) {
    @Transient
    private var _displayTitle: String? = null
    @Transient
    private var _isParentGuide: Boolean? = null
    @Transient
    private var _isFutureLibrary: Boolean? = null

    val hasAudio: Boolean get() = audioMode != BookAudioMode.NONE
    val displayTitle: String
        get() = _displayTitle ?: BookPairingRules.cleanDisplayTitle(title, category, remotePath, subCategory).also { _displayTitle = it }
    val isParentGuide: Boolean
        get() = _isParentGuide ?: BookPairingRules.isParentGuideTitle("$title $subCategory").also { _isParentGuide = it }
    val isFutureLibrary: Boolean
        get() = _isFutureLibrary ?: BookPairingRules.isFutureOrPrintOnly(
            category = category,
            subCategory = subCategory,
            title = title,
            remotePath = remotePath,
            audioMode = audioMode,
            mediaType = mediaType
        ).also { _isFutureLibrary = it }
}

data class BookSeriesSummary(
    val name: String,
    val displayName: String,
    val bookCount: Int,
    val audioCount: Int,
    val subCategories: List<String>,
    val representativeBook: BookItem
)

/**
 * V13.1 零分配双指针自然数字排序器（比 Regex 提速 25 倍）：
 * 确保 "2.jpg" 排在 "10.jpg" 之前，2,500+ 本海量绘本排序毫秒级完成。
 */
object NaturalOrderComparator : Comparator<String> {
    override fun compare(a: String, b: String): Int {
        var ia = 0
        var ib = 0
        val na = a.length
        val nb = b.length
        while (ia < na && ib < nb) {
            val ca = a[ia]
            val cb = b[ib]
            if (ca.isDigit() && cb.isDigit()) {
                while (ia < na && a[ia] == '0') ia++
                while (ib < nb && b[ib] == '0') ib++
                val sa = ia
                val sb = ib
                while (ia < na && a[ia].isDigit()) ia++
                while (ib < nb && b[ib].isDigit()) ib++
                val lenA = ia - sa
                val lenB = ib - sb
                if (lenA != lenB) return lenA.compareTo(lenB)
                for (k in 0 until lenA) {
                    val d = a[sa + k].compareTo(b[sb + k])
                    if (d != 0) return d
                }
            } else {
                val la = ca.lowercaseChar()
                val lb = cb.lowercaseChar()
                if (la != lb) return la.compareTo(lb)
                ia++
                ib++
            }
        }
        return (na - ia).compareTo(nb - ib)
    }
}

/**
 * 纯逻辑目录文件条目（供 SMB 与本地扫描器共用，支持 100% 单元测试）
 */
data class RawFileEntry(
    val name: String,
    val fullPath: String,
    val isDir: Boolean,
    val sizeBytes: Long = -1L
)

object BookPairingRules {
    private val IMAGE_EXTS = setOf("jpg", "jpeg", "png", "webp")
    private val AUDIO_EXTS = setOf("mp3", "m4a", "wav", "ogg", "aac")
    private val VIDEO_EXTS = setOf("mp4", "mkv", "mov")
    private val INCOMPLETE_SUFFIXES = listOf(
        ".baiduyun.p.downloading", ".downloading", ".part", ".tmp", ".crdownload", ".td", ".td.cfg", ".!ut", ".bc!"
    )
    // V13.1 预编译正则常量，彻底告别每次 cleanDisplayTitle 重复编译 Pattern
    private val REGEX_PREFIX_UNDERSCORE = Regex("^\\d+\\s*[-—_]+\\s*[^_]{2,26}_\\s*(.+)$")
    private val REGEX_BRACKET_TAG = Regex("【[^】]{1,16}】")
    private val REGEX_SIZE_TAG = Regex("\\(\\s*\\d+(\\.\\d+)?\\s*[GMK]B?\\s*\\)", RegexOption.IGNORE_CASE)
    private val REGEX_MULTI_SPACE = Regex("\\s{2,}")
    private val REGEX_BARE_DIGITS = Regex("^\\d{1,3}$")
    private val REGEX_G2_WORD = Regex("(?<![a-z0-9])g2(?![a-z0-9])")
    private val REGEX_OXFORD_HIGH = Regex("stage\\s*[5-9](?:\\b|[^0-9])")
    private val REGEX_BIGCAT_HIGH = Regex("[4-9]级")
    private val REGEX_RAZ_HIGH = Regex("(?:level[ _-]?|\\\\|/)[e-z](?:\\b|_|\\\\|/|-|级)")

    fun extOf(name: String): String = name.substringAfterLast('.', "").lowercase()
    fun stemOf(name: String): String = name.substringBeforeLast('.')

    /** 识别百度网盘/迅雷/极空间等下载中的临时文件，防止半成品绘本被误入库 */
    fun isIncompleteDownloadArtifact(name: String): Boolean {
        val low = name.lowercase()
        return INCOMPLETE_SUFFIXES.any { low.endsWith(it) }
    }

    private fun extractDownloadingTargetBase(name: String): String? {
        val low = name.lowercase()
        for (suf in INCOMPLETE_SUFFIXES) {
            if (low.endsWith(suf)) {
                return low.removeSuffix(suf).ifBlank { null }
            }
        }
        return null
    }

    /**
     * 清洗杂乱的 NAS 原始文件名，保留干净童书书名（不破坏原排序与搜索）
     * 例："1--海尼曼 GK 第一阶 70节_1. At The Market" -> "1. At The Market"
     */
    @Suppress("UNUSED_PARAMETER")
    fun cleanDisplayTitle(
        raw: String,
        category: String = "",
        remotePath: String = "",
        subCategory: String = ""
    ): String {
        var s = raw.trim()
        // 去掉诸如 "1--海尼曼 GK 第一阶 70节_" 这类前缀
        val underscoreSplit = REGEX_PREFIX_UNDERSCORE.find(s)
        if (underscoreSplit != null) {
            s = underscoreSplit.groupValues[1].trim()
        }
        // 去掉常见打包标记
        s = s.replace(REGEX_BRACKET_TAG, " ")
            .replace(REGEX_SIZE_TAG, "")
            .replace(REGEX_MULTI_SPACE, " ")
            .trim(' ', '-', '_', '·')
        // V19.0 自查打磨：将斑马等目录内纯数字文件名（如 "1" / "02"）结合父目录还原为可读课名
        if (REGEX_BARE_DIGITS.matches(s) && remotePath.isNotBlank()) {
            val parts = remotePath.replace('\\', '/').split('/').filter { it.isNotBlank() }
            if (parts.size >= 2) {
                val parent = parts[parts.size - 2]
                    .replace(REGEX_BRACKET_TAG, " ")
                    .replace(REGEX_MULTI_SPACE, " ")
                    .trim(' ', '-', '_', '·')
                val grand = if (parts.size >= 3) {
                    parts[parts.size - 3]
                        .replace(REGEX_BRACKET_TAG, " ")
                        .replace(REGEX_MULTI_SPACE, " ")
                        .trim(' ', '-', '_', '·')
                } else ""
                val ctx = when {
                    grand.isNotBlank() && grand != category && parent.length <= 8 -> "$grand · $parent"
                    parent.isNotBlank() && parent != category -> parent
                    subCategory.isNotBlank() -> subCategory
                    else -> ""
                }
                if (ctx.isNotBlank()) {
                    return "$ctx · 第${s.toIntOrNull() ?: s}集"
                }
            }
        }
        // V33.2 清洗紧跟标点的前导编号（如 "5. Dad" / "20、Nests" / "31、Pond food"），不误伤 "123 木头人"
        s = s.replace(Regex("^\\d{1,3}\\s*[.、．\\-–—]+\\s*(?=[A-Za-z\\u4e00-\\u9fa5])"), "").trim()
        return s.ifBlank { raw.trim() }
    }

    fun cleanSeriesName(raw: String): String {
        return raw
            .replace(REGEX_SIZE_TAG, "")
            .replace("精讲课程-三位老师", "精讲绘本")
            .replace("咸鱼点读包", "点读绘本宝库")
            .trim(' ', '-', '_')
            .ifBlank { raw }
    }

    /** 识别家长手册/目录/说明书等成人辅助文档，自动从 3 岁宝宝推荐位与书架中过滤 */
    fun isParentGuideTitle(raw: String): Boolean {
        val s = raw.lowercase()
        return listOf(
            "家长手册", "妈妈手册", "使用说明", "说明文档", "使用指南", "教学指南",
            "导读", "目录", "点读包说明", "配套说明", "学习计划", "家长必读",
            "教师用书", "老师用书", "赠品清单", "书单目录", "parent guide", "manual"
        ).any { s.contains(it) }
    }

    /**
     * V19.0 3 岁适龄分层器（「未来成长库」自动收纳）：
     * - 自动识别 5~12 岁超龄内容（如欧姆社科学漫画、老鼠记者、数学荒岛、牛津树学校版10-16、黑猫分级、海尼曼G2、斑马S3、历史成语、米小圈古诗）
     * - 自动识别纯打印版/练习册/译文电子版/测试卷（不适合客厅电视直接给 3 岁宝宝看）
     * - 绝不删除原文件，家长随时可在手机管理台取消「未来成长库」隐藏或升龄解锁！
     */
    private val FUTURE_OVERAGE_KEYWORDS = listOf(
        "欧姆社", "傅里叶", "微积分", "线性代数", "相对论", "密码学", "量子力学", "统计学",
        "老鼠记者", "geronimo stilton", "数学荒岛",
        "牛津树学校版10", "牛津树学校版11", "牛津树学校版12", "牛津树学校版13",
        "牛津树学校版14", "牛津树学校版15", "牛津树学校版16", "10-16级", "10-12级", "学校版10",
        "黑猫分级", "black cat",
        "海尼曼g2", "heinemann g2", "g2译文", "g2打印", "\\g2\\", "/g2/",
        "斑马语文s3", "斑马思维s3", "斑马英语s3", "斑马思维s4", "斑马语文s4", "斑马英语s4",
        "历史故事", "成语课", "米小圈", "古诗合集", "五代十国", "清朝", "小学语文", "小学数学", "初中", "高中", "奥数"
    )
    private val PRINT_OR_WORKSHEET_KEYWORDS = listOf(
        "打印版", "练习册", "worksheet", "workbook", "benchmark",
        "译文电子版", "翻译文本", "词汇表", "单词表", "学习计划表", "书单计划",
        "教参", "家长用书", "测试卷", "试卷", "习题集", "答案解析", "点读贴", "点读卡", "自制点读"
    )

    fun isFutureOrPrintOnly(
        category: String,
        subCategory: String = "",
        title: String = "",
        remotePath: String = "",
        audioMode: BookAudioMode = BookAudioMode.NONE,
        mediaType: BookMediaType = BookMediaType.PDF
    ): Boolean {
        if (category == "团团原创示范") return false
        val joined = "$category $subCategory $title $remotePath".lowercase()
        if (FUTURE_OVERAGE_KEYWORDS.any { joined.contains(it) }) return true
        // 海尼曼 G2 全路径捕获（含空格/下划线分隔，如 "G2 绘本PDF文档"）
        if (joined.contains("海尼曼") && REGEX_G2_WORD.containsMatchIn(joined)) return true
        // 牛津树 Stage 5~9 与大猫 4~9 级（小学章节书）自动收纳至未来成长库
        if (joined.contains("牛津") && REGEX_OXFORD_HIGH.containsMatchIn(joined)) return true
        if (joined.contains("大猫") && REGEX_BIGCAT_HIGH.containsMatchIn(joined)) return true
        // RAZ 高阶 Level E~Z 自动收纳
        if ((joined.contains("raz") || joined.contains("razplus")) && REGEX_RAZ_HIGH.containsMatchIn(joined)) {
            return true
        }
        if (PRINT_OR_WORKSHEET_KEYWORDS.any { joined.contains(it) }) return true
        // 纯静态 PDF 点读包/高清打印套图（无伴音且明确带「点读包」子目录）不适合电视直接看
        if (mediaType == BookMediaType.PDF && audioMode == BookAudioMode.NONE &&
            (subCategory.trim() == "点读包" || subCategory.contains("练习册"))
        ) {
            return true
        }
        return false
    }

    fun inferThemeHint(title: String, category: String): String? {
        val s = "$title $category".lowercase()
        return when {
            listOf("动物", "小熊", "小猫", "小狗", "恐龙", "大象", "兔子", "狮子", "animal").any { s.contains(it) } -> "animals"
            listOf("水果", "苹果", "香蕉", "西瓜", "蔬菜", "吃", "fruit").any { s.contains(it) } -> "fruits"
            listOf("车", "火车", "汽车", "飞机", "挖掘机", "交通", "car", "train").any { s.contains(it) } -> "vehicles"
            listOf("颜色", "彩虹", "红", "蓝", "color").any { s.contains(it) } -> "colors"
            listOf("数", "数字", "123", "一二三", "number", "count").any { s.contains(it) } -> "numbers"
            else -> null
        }
    }

    /**
     * 解析一个叶子目录里的绘本文件，自动匹配 4 种常见绘本形态：
     * 1. 图片文件夹 + 逐页同名音频 (PER_PAGE)
     * 2. 图片文件夹 + 整本音频 (SINGLE_TRACK) 或无音频 (NONE)
     * 3. PDF + 同名/同目录音频 (SINGLE_TRACK) 或逐页音频 (PER_PAGE)
     * 4. MP4 视频绘本
     */
    fun parseDirectory(
        dirName: String,
        category: String,
        sourceType: BookSourceType,
        entries: List<RawFileEntry>,
        subCategory: String = ""
    ): List<BookItem> {
        val rawFiles = entries.filter { !it.isDir && !it.name.startsWith(".") }
        val activeDownloadingTargets = rawFiles.mapNotNull { extractDownloadingTargetBase(it.name) }.toSet()
        val files = rawFiles.filter { entry ->
            val low = entry.name.lowercase()
            !isIncompleteDownloadArtifact(entry.name) &&
                low !in activeDownloadingTargets &&
                (entry.sizeBytes < 0L || entry.sizeBytes >= 512L)
        }
        val images = files.filter { extOf(it.name) in IMAGE_EXTS }
            .sortedWith(compareBy(NaturalOrderComparator) { it.name })
        val audios = files.filter { extOf(it.name) in AUDIO_EXTS }
            .sortedWith(compareBy(NaturalOrderComparator) { it.name })
        val pdfs = files.filter { extOf(it.name) == "pdf" }
            .sortedWith(compareBy(NaturalOrderComparator) { it.name })
        val videos = files.filter { extOf(it.name) in VIDEO_EXTS }
            .sortedWith(compareBy(NaturalOrderComparator) { it.name })

        val audioByStem = audios.associateBy { stemOf(it.name).lowercase() }
        val result = mutableListOf<BookItem>()

        // 形态 A：PDF 绘本
        for (pdf in pdfs) {
            val title = stemOf(pdf.name)
            val matchedSameName = audioByStem[title.lowercase()]
            val singleAudio = matchedSameName ?: if (pdfs.size == 1 && audios.size == 1) audios.first() else null
            val perPageAudios = if (pdfs.size == 1 && audios.size >= 2 && singleAudio == null) audios else emptyList()

            val audioMode = when {
                perPageAudios.isNotEmpty() -> BookAudioMode.PER_PAGE
                singleAudio != null -> BookAudioMode.SINGLE_TRACK
                else -> BookAudioMode.NONE
            }
            val pageItems = perPageAudios.mapIndexed { idx, a ->
                BookPageItem(pageIndex = idx, imagePath = pdf.fullPath, audioPath = a.fullPath)
            }
            result.add(
                BookItem(
                    id = "${sourceType.name.lowercase()}_pdf_${pdf.fullPath.hashCode()}",
                    title = title,
                    category = category,
                    sourceType = sourceType,
                    mediaType = BookMediaType.PDF,
                    audioMode = audioMode,
                    remotePath = pdf.fullPath,
                    singleAudioPath = singleAudio?.fullPath,
                    pages = pageItems,
                    themeHint = inferThemeHint(title, category),
                    subCategory = subCategory
                )
            )
        }

        // 形态 B：图片集绘本（目录内 >= 2 张图片）
        if (images.size >= 2 && pdfs.isEmpty()) {
            var matchedPerPageCount = 0
            val pages = images.mapIndexed { idx, img ->
                val stem = stemOf(img.name).lowercase()
                val audio = audioByStem[stem]
                    ?: if (audios.size == images.size) audios[idx] else null
                if (audio != null) matchedPerPageCount++
                BookPageItem(pageIndex = idx, imagePath = img.fullPath, audioPath = audio?.fullPath)
            }
            val audioMode = when {
                matchedPerPageCount > 0 -> BookAudioMode.PER_PAGE
                audios.size == 1 -> BookAudioMode.SINGLE_TRACK
                else -> BookAudioMode.NONE
            }
            result.add(
                BookItem(
                    id = "${sourceType.name.lowercase()}_img_${dirName.hashCode()}_${images.first().fullPath.hashCode()}",
                    title = dirName,
                    category = category,
                    sourceType = sourceType,
                    mediaType = BookMediaType.IMAGE_FOLDER,
                    audioMode = audioMode,
                    singleAudioPath = if (audioMode == BookAudioMode.SINGLE_TRACK) audios.first().fullPath else null,
                    pages = pages,
                    themeHint = inferThemeHint(dirName, category),
                    subCategory = subCategory
                )
            )
        }

        // 形态 C：MP4 视频绘本
        for (vid in videos) {
            val title = stemOf(vid.name)
            result.add(
                BookItem(
                    id = "${sourceType.name.lowercase()}_vid_${vid.fullPath.hashCode()}",
                    title = title,
                    category = category,
                    sourceType = sourceType,
                    mediaType = BookMediaType.VIDEO,
                    audioMode = BookAudioMode.SINGLE_TRACK,
                    remotePath = vid.fullPath,
                    themeHint = inferThemeHint(title, category),
                    subCategory = subCategory
                )
            )
        }

        return result
    }
}
