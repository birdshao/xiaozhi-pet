package com.family.tuantuantv

import android.app.Activity
import android.app.Application
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import com.family.tuantuantv.ai.AiBrainClient
import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.SelfMonitorLogger
import com.family.tuantuantv.core.TuantuanStore
import com.family.tuantuantv.data.AppConfig
import com.family.tuantuantv.data.AppConfigStore
import com.family.tuantuantv.learning.GuidedLearningCoordinator
import com.family.tuantuantv.library.BookLibraryManager
import com.family.tuantuantv.library.EncyclopediaCatalog
import com.family.tuantuantv.server.LanAdminServer
import com.family.tuantuantv.sync.HubEventMessage
import com.family.tuantuantv.sync.PetServerClient
import com.family.tuantuantv.sync.TuantuanHubClient
import com.family.tuantuantv.ui.AppActionNavigator
import com.family.tuantuantv.ui.ArtAssets
import com.family.tuantuantv.vision.MediaPipeModelPool
import com.family.tuantuantv.voice.VoiceAssistantEngine
import com.family.tuantuantv.voice.VoiceGuidePlayer
import com.family.tuantuantv.voice.VoiceOrchestrator
import com.family.tuantuantv.voice.VoiceprintManager
import com.google.gson.Gson
import java.io.File
import java.lang.ref.WeakReference
import kotlin.concurrent.thread

class TuantuanApp : Application() {

    lateinit var configStore: AppConfigStore
        private set
    @Volatile
    lateinit var config: AppConfig
        private set
    lateinit var store: TuantuanStore
        private set
    lateinit var voicePlayer: VoiceGuidePlayer
        private set
    lateinit var voiceOrchestrator: VoiceOrchestrator
        private set
    lateinit var voiceAssistant: VoiceAssistantEngine
        private set
    lateinit var voiceprintManager: VoiceprintManager
        private set
    lateinit var libraryManager: BookLibraryManager
        private set
    lateinit var encyclopedia: EncyclopediaCatalog
        private set
    lateinit var petServerClient: PetServerClient
        private set
    lateinit var hubClient: TuantuanHubClient
        private set
    lateinit var aiBrainClient: AiBrainClient
        private set
    lateinit var monitor: SelfMonitorLogger
        private set
    private var adminServer: LanAdminServer? = null

    /** 单次观看会话开始时间（用于 15 分钟温柔退场晚安日记） */
    var sessionStartMs: Long = System.currentTimeMillis()
    /** V9.0 家长手机端远程加时（分钟） */
    @Volatile
    var sessionBonusMinutes: Int = 0
    /** V33.1 记录最近一次本地加时/重置时间戳，避免 Hub 策略轮询在 2 分钟内把刚加时间覆盖回 0 */
    @Volatile
    private var localSessionExtendedAtMs: Long = 0L
    lateinit var drawingsDir: File
        private set

    /** 是否处于「★ 一起玩（今日小旅程）」自动串联模式 */
    var inDailyJourney: Boolean = false
    var dailyJourneyStep: Int = 0 // 0=问候, 1=绘本, 2=运动, 3=喂食与晚安
    /** V17.0 团团全流程智能领学协调器 */
    val guidedCoordinator: GuidedLearningCoordinator = GuidedLearningCoordinator()
    var lastReadThemeHint: String? = null
    @Volatile
    var lastReadBookId: String = ""
    @Volatile
    var lastReadBookTitle: String = ""
    @Volatile
    var lastReadPage: Int = 1
    val pushedHubBookIds: MutableSet<String> = java.util.Collections.synchronizedSet(mutableSetOf())
    @Volatile
    var lastHandDiag: Map<String, Any> = mapOf("status" to "idle")
    private val mainHandler = Handler(Looper.getMainLooper())
    private val hubGson = Gson()
    @Volatile
    private var currentActivityRef: WeakReference<Activity>? = null
    @Volatile
    private var currentScreenName: String = "Background"
    @Volatile
    private var appInForeground: Boolean = false
    @Volatile
    private var tvSpeakingNow: Boolean = false
    @Volatile
    private var presenceRunning: Boolean = false
    /** Optional hook for active Activity (e.g. BookReaderActivity) to handle NextPage/PrevPage/SelectHighlighted. */
    @Volatile
    var onRemotePageAction: ((AppAction) -> Boolean)? = null
    @Volatile
    var onStateMerged: ((kind: String, byTerminal: String) -> Unit)? = null
    @Volatile
    var onWakeForRemote: (() -> Unit)? = null

    override fun onCreate() {
        super.onCreate()
        instance = this

        configStore = AppConfigStore(this)
        config = configStore.load()
        monitor = SelfMonitorLogger(File(filesDir, "diag_logs"), appVersion = "25.0.0")
        installSelfMonitoringHooks()
        store = TuantuanStore(File(filesDir, "tuantuan_memory_v5.json"))
        drawingsDir = File(filesDir, "yuanyuan_drawings").apply { mkdirs() }
        voicePlayer = VoiceGuidePlayer(this).apply {
            configProvider = { this@TuantuanApp.config }
        }
        voiceOrchestrator = VoiceOrchestrator(
            speakAction = { resId, done -> voicePlayer.speakRaw(resId, done) }
        )
        voiceprintManager = VoiceprintManager(this, File(filesDir, "voiceprints_v14.json"))
        voiceAssistant = VoiceAssistantEngine(this).apply {
            voiceprintManager = this@TuantuanApp.voiceprintManager
            configProvider = { this@TuantuanApp.config }
            onRequestStopPlayback = {
                voicePlayer.stopVoiceForBargeIn()
                voiceOrchestrator.clearActive()
            }
            onRequestDuckPlayback = {
                voicePlayer.duckTemporarily(0.22f, 900L)
            }
            onTelemetryEvent = { ev, data ->
                monitor.recordVoiceEvent(ev, data)
            }
        }
        voicePlayer.onSpeakingStateChanged = { speaking ->
            voiceAssistant.setSelfSpeaking(speaking)
            tvSpeakingNow = speaking
            hubClient.postPresenceAsync(config, currentScreenName, appInForeground, speaking)
        }

        encyclopedia = EncyclopediaCatalog(this)
        petServerClient = PetServerClient()
        hubClient = TuantuanHubClient()
        aiBrainClient = AiBrainClient(petServerClient, hubClient)
        store.onMasteryChanged = { m -> hubClient.pushMasteryAsync(config, listOf(m)) }
        store.onPetEvent = { kind, payload -> hubClient.postEventAsync(config, kind, payload) }
        libraryManager = BookLibraryManager(this)
        val isRobolectric = android.os.Build.FINGERPRINT.equals("robolectric", ignoreCase = true)
        if (!isRobolectric) {
            // V22.0 极简预热：仅预热水彩背景、全身骨架模型与离线 TTS 兜底
            ArtAssets.prewarmAsync(this)
            MediaPipeModelPool.prewarmAsync(this)
            voicePlayer.prewarmNeuralTtsAsync()
            voicePlayer.prewarmHighFreqTtsAsync()
            libraryManager.scheduleSilentRefreshIfConfigured { config }

            try {
                adminServer = LanAdminServer(this, 8080).also { it.start() }
                Log.i(TAG, "LanAdminServer started on :8080")
            } catch (e: Exception) {
                Log.w(TAG, "Failed to start LanAdminServer: ${e.message}")
            }
            startHubSync()
        }
        monitor.log(
            "APP",
            "APP_START",
            "AppInit",
            mapOf("version" to "25.0.0", "booksCached" to libraryManager.getBooks().size)
        )
    }

    private fun installSelfMonitoringHooks() {
        val prevHandler = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { t, e ->
            try {
                monitor.recordCrashSync(t.name, e)
            } catch (_: Throwable) {
            }
            prevHandler?.uncaughtException(t, e)
        }
        val screenResumeMs = HashMap<String, Long>()
        var startedActivities = 0
        registerActivityLifecycleCallbacks(object : ActivityLifecycleCallbacks {
            override fun onActivityStarted(a: Activity) {
                startedActivities++
                if (startedActivities == 1) {
                    appInForeground = true
                    voiceAssistant.setAppInForeground(true)
                    hubClient.postPresenceAsync(config, currentScreenName, true, tvSpeakingNow)
                }
            }
            override fun onActivityResumed(activity: Activity) {
                val name = activity.javaClass.simpleName
                currentActivityRef = WeakReference(activity)
                currentScreenName = name
                // V34.0 跨页重置媒体大音量与运动屏蔽状态，彻底杜绝某页泄漏导致全站永久聋掉
                voiceAssistant.setMediaPlayingLoud(false)
                voiceAssistant.setMotionGameMode(false)
                voiceAssistant.setCameraPresenceFeedActive(false)
                screenResumeMs[name] = SystemClock.uptimeMillis()
                monitor.recordScreenTransition(name, "RESUME")
                hubClient.postPresenceAsync(config, name, appInForeground, tvSpeakingNow)
            }
            override fun onActivityPaused(activity: Activity) {
                val name = activity.javaClass.simpleName
                val start = screenResumeMs.remove(name)
                val dwell = if (start != null) (SystemClock.uptimeMillis() - start).coerceAtLeast(0L) else null
                monitor.recordScreenTransition(name, "PAUSE", dwell)
            }
            override fun onActivityStopped(a: Activity) {
                startedActivities = (startedActivities - 1).coerceAtLeast(0)
                if (startedActivities == 0) {
                    appInForeground = false
                    currentScreenName = "Background"
                    voiceAssistant.setAppInForeground(false)
                    monitor.currentScreen = "Background"
                    hubClient.postPresenceAsync(config, "Background", false, false)
                }
            }
            override fun onActivityCreated(a: Activity, b: Bundle?) {}
            override fun onActivitySaveInstanceState(a: Activity, b: Bundle) {}
            override fun onActivityDestroyed(a: Activity) {}
        })
    }

    fun updateConfig(newCfg: AppConfig) {
        val hubChanged = newCfg.petServerUrl != config.petServerUrl ||
            newCfg.petDeviceToken != config.petDeviceToken ||
            newCfg.petDeviceId != config.petDeviceId
        config = newCfg
        configStore.save(newCfg)
        if (hubChanged && hubClient.isConfigured(newCfg)) {
            kickHubSyncNow()
        }
    }

    fun kickHubSyncNow() {
        hubClient.postPresenceAsync(config, currentScreenName, appInForeground, tvSpeakingNow)
        hubClient.restartSseStream({ config }) { msg -> handleHubEvent(msg) }
        runBootstrapSyncAsync()
    }

    fun resetSessionTimer() {
        val now = System.currentTimeMillis()
        sessionStartMs = now
        sessionBonusMinutes = 0
        localSessionExtendedAtMs = now
    }

    fun extendSessionMinutes(extraMinutes: Int, nowMs: Long = System.currentTimeMillis()): Int {
        val add = extraMinutes.coerceIn(1, 60)
        val baseLimit = config.sessionLimitMinutes.coerceAtLeast(3)
        val limitMs = (baseLimit + sessionBonusMinutes) * 60_000L
        val elapsed = (nowMs - sessionStartMs).coerceAtLeast(0L)
        if (elapsed >= limitMs) {
            // 已超时：确保从此刻起剩余时长严格等于 add 分钟，彻底避免“加时后仍锁死”
            sessionStartMs = nowMs - (baseLimit - add).coerceAtLeast(0) * 60_000L
            sessionBonusMinutes = (add - baseLimit).coerceAtLeast(0)
        } else {
            sessionBonusMinutes = (sessionBonusMinutes + add).coerceIn(0, 120)
        }
        localSessionExtendedAtMs = nowMs
        return remainingSessionMinutes(nowMs)
    }

    fun isSessionTimeUp(nowMs: Long = System.currentTimeMillis()): Boolean {
        val limitMs = (config.sessionLimitMinutes.coerceAtLeast(3) + sessionBonusMinutes) * 60_000L
        return nowMs - sessionStartMs >= limitMs
    }

    fun remainingSessionMinutes(nowMs: Long = System.currentTimeMillis()): Int {
        val limitMs = (config.sessionLimitMinutes.coerceAtLeast(3) + sessionBonusMinutes) * 60_000L
        val left = (limitMs - (nowMs - sessionStartMs)).coerceAtLeast(0L)
        return ((left + 59_999L) / 60_000L).toInt()
    }

    private fun startHubSync() {
        presenceRunning = true
        thread(name = "HubPresenceBeat", isDaemon = true) {
            while (presenceRunning) {
                try {
                    if (appInForeground && hubClient.isConfigured(config)) {
                        val elapsedMin = ((System.currentTimeMillis() - sessionStartMs).coerceAtLeast(0L) / 60_000L).toInt()
                        hubClient.postPresenceAsync(
                            config,
                            currentScreenName,
                            true,
                            tvSpeakingNow,
                            sessionMinutes = elapsedMin
                        )
                    }
                    Thread.sleep(10_000L)
                } catch (_: InterruptedException) {
                    break
                }
            }
        }
        hubClient.startSseStream({ config }) { msg -> handleHubEvent(msg) }
        runBootstrapSyncAsync()
    }

    private fun runBootstrapSyncAsync() {
        thread(name = "HubBootstrapSync", isDaemon = true) {
            if (hubClient.isConfigured(config)) {
                hubClient.fetchPolicy(config)?.let { applyPolicyUpdate(it) }
                hubClient.fetchState(config)?.let { remote ->
                    store.mergeCanonicalState(remote)
                    if (store.needsBootstrapSeed(remote)) {
                        hubClient.postEventAsync(config, "SYNC_BOOTSTRAP", store.buildBootstrapPayload())
                    }
                }
                val remoteMastery = hubClient.fetchMastery(config)
                if (remoteMastery.isNotEmpty()) {
                    val merged = TuantuanHubClient.mergeMasteryFromHub(store.state.cardMastery, remoteMastery)
                    store.mergeRemoteMastery(merged)
                }
                val localAll = store.state.cardMastery.values.toList()
                if (localAll.isNotEmpty()) {
                    hubClient.pushMasteryAsync(config, localAll)
                }
            }
        }
    }

    private fun applyPolicyUpdate(update: com.family.tuantuantv.sync.HubPolicyUpdate) {
        mainHandler.post {
            val nextLimit = update.sessionLimitMinutes ?: config.sessionLimitMinutes
            val nextEye = update.eyeCareEnabled ?: config.eyeCareEnabled
            if (nextLimit != config.sessionLimitMinutes || nextEye != config.eyeCareEnabled) {
                config = config.copy(
                    sessionLimitMinutes = nextLimit,
                    eyeCareEnabled = nextEye
                )
                configStore.save(config)
            }
            if (update.extraGrantedMinutes != null) {
                val remoteExtra = update.extraGrantedMinutes.coerceIn(0, 120)
                val now = System.currentTimeMillis()
                if (remoteExtra > 0) {
                    sessionBonusMinutes = maxOf(sessionBonusMinutes, remoteExtra)
                } else if (now - localSessionExtendedAtMs > 120_000L) {
                    sessionBonusMinutes = 0
                }
            }
            Log.i(TAG, "Policy updated from hub: limit=$nextLimit extra=$sessionBonusMinutes eye=$nextEye")
        }
    }

    private fun showIncomingPhotoCard(
        itemId: String,
        sourceTerminal: String,
        title: String,
        comment: String,
        imageUrl: String
    ) {
        if (imageUrl.isBlank()) return
        thread(name = "IncomingPhotoCard", isDaemon = true) {
            val bmp = hubClient.downloadGalleryImageBitmap(config, imageUrl) ?: return@thread
            mainHandler.post {
                val act = currentActivityRef?.get()
                if (act == null || act.isFinishing || act.isDestroyed) {
                    bmp.recycle()
                    return@post
                }
                val root = act.window.decorView as? android.widget.FrameLayout ?: run {
                    bmp.recycle()
                    return@post
                }
                val dp = { v: Float -> com.family.tuantuantv.ui.DesignTokens.dp(act, v) }
                val badgeHeader = when {
                    sourceTerminal == "board_inkpad" -> "🎨 墨水屏刚画完：《$title》"
                    sourceTerminal == "board_treasure" -> "🔎 墨水屏寻宝成功：《$title》"
                    else -> "📷 墨水屏刚拍回：《$title》"
                }
                val card = android.widget.LinearLayout(act).apply {
                    orientation = android.widget.LinearLayout.VERTICAL
                    background = com.family.tuantuantv.ui.DesignTokens.makePill(
                        act,
                        android.graphics.Color.parseColor("#EC1F2A44"),
                        android.graphics.Color.parseColor("#EEFFE484"),
                        1.8f,
                        20f
                    )
                    setPadding(dp(14f), dp(12f), dp(14f), dp(12f))
                    elevation = 18f
                }
                card.addView(android.widget.TextView(act).apply {
                    text = badgeHeader
                    textSize = 14f
                    setTextColor(android.graphics.Color.parseColor("#FFE484"))
                    paint.isFakeBoldText = true
                })
                card.addView(android.widget.ImageView(act).apply {
                    setImageBitmap(bmp)
                    scaleType = android.widget.ImageView.ScaleType.CENTER_CROP
                    layoutParams = android.widget.LinearLayout.LayoutParams(dp(248f), dp(156f)).apply {
                        topMargin = dp(6f)
                    }
                })
                if (comment.isNotBlank()) {
                    card.addView(android.widget.TextView(act).apply {
                        text = comment
                        textSize = 12.5f
                        setTextColor(android.graphics.Color.WHITE)
                        maxLines = 2
                        layoutParams = android.widget.LinearLayout.LayoutParams(dp(248f), android.widget.LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                            topMargin = dp(6f)
                        }
                    })
                }
                if (itemId.isNotBlank()) {
                    card.addView(android.widget.TextView(act).apply {
                        text = "✨ 点我把这幅作品变成 AI 有声绘本"
                        textSize = 11.5f
                        setTextColor(android.graphics.Color.parseColor("#1F2A44"))
                        paint.isFakeBoldText = true
                        gravity = android.view.Gravity.CENTER
                        background = com.family.tuantuantv.ui.DesignTokens.makePill(
                            act,
                            android.graphics.Color.parseColor("#FFE484"),
                            android.graphics.Color.parseColor("#FFF5C3"),
                            1f,
                            12f
                        )
                        setPadding(dp(10f), dp(6f), dp(10f), dp(6f))
                        layoutParams = android.widget.LinearLayout.LayoutParams(
                            dp(248f),
                            android.widget.LinearLayout.LayoutParams.WRAP_CONTENT
                        ).apply { topMargin = dp(8f) }
                        setOnClickListener {
                            thread(name = "GalleryCardToBook", isDaemon = true) {
                                hubClient.createProgressiveBook(
                                    config = config,
                                    topic = title,
                                    galleryId = itemId,
                                    pageCount = 4,
                                    autoPushBoard = true
                                )
                            }
                            voicePlayer.speakDynamicText(
                                text = "好呀，团团正在把这幅作品画成专属有声绘本哦！",
                                allowTts = config.aiTtsEnabled,
                                speakerId = config.aiTtsSpeakerId,
                                speed = config.aiTtsSpeed
                            )
                            runCatching { root.removeView(card) }
                        }
                    })
                }
                val lp = android.widget.FrameLayout.LayoutParams(
                    android.widget.FrameLayout.LayoutParams.WRAP_CONTENT,
                    android.widget.FrameLayout.LayoutParams.WRAP_CONTENT,
                    android.view.Gravity.TOP or android.view.Gravity.END
                ).apply { setMargins(0, dp(34f), dp(22f), 0) }
                root.addView(card, lp)
                if (comment.isNotBlank()) {
                    voicePlayer.speakDynamicText(
                        text = comment,
                        allowTts = config.aiTtsEnabled,
                        speakerId = config.aiTtsSpeakerId,
                        speed = config.aiTtsSpeed
                    )
                }
                mainHandler.postDelayed({
                    runCatching { root.removeView(card) }
                    if (!bmp.isRecycled) bmp.recycle()
                }, 8500L)
            }
        }
    }

    private fun handleHubEvent(msg: HubEventMessage) {
        if (msg.event == "state.updated") {
            val map = runCatching { hubGson.fromJson(msg.dataJson, Map::class.java) }.getOrNull()
            val kind = (map?.get("kind") as? String).orEmpty()
            val by = (map?.get("by") as? String).orEmpty()
            TuantuanHubClient.parseCanonicalState(msg.dataJson)?.let { remote ->
                val changed = store.mergeCanonicalState(remote)
                if (changed && by.isNotBlank() && !by.startsWith("tv")) {
                    mainHandler.post { onStateMerged?.invoke(kind, by) }
                }
            }
            return
        }
        if (msg.event == "gallery.added") {
            val map = runCatching { hubGson.fromJson(msg.dataJson, Map::class.java) }.getOrNull()
            val src = (map?.get("source_terminal") as? String).orEmpty()
            if (!src.startsWith("tv") && !src.contains("draw")) {
                val itemId = (map?.get("item_id") as? String).orEmpty()
                val title = (map?.get("title") as? String).orEmpty().ifBlank { "小发现" }
                val comment = (map?.get("ai_comment") as? String).orEmpty()
                val imgUrl = (map?.get("image_url") as? String).orEmpty()
                showIncomingPhotoCard(itemId, src, title, comment, imgUrl)
            }
            return
        }
        if (msg.event == "mastery.updated") {
            thread(name = "HubMasteryPull", isDaemon = true) {
                val remote = hubClient.fetchMastery(config)
                if (remote.isNotEmpty()) {
                    val merged = TuantuanHubClient.mergeMasteryFromHub(store.state.cardMastery, remote)
                    store.mergeRemoteMastery(merged)
                }
            }
            return
        }
        if (msg.event == "policy.updated") {
            TuantuanHubClient.parsePolicyUpdate(msg.dataJson)?.let { applyPolicyUpdate(it) }
            return
        }
        if (msg.event == "mic.wake") {
            val map = runCatching { hubGson.fromJson(msg.dataJson, Map::class.java) }.getOrNull()
            val from = (map?.get("from") as? String).orEmpty()
            val wakeWord = (map?.get("wake_word") as? String).orEmpty()
            val text = (map?.get("text") as? String).orEmpty().trim()
            val snrDb = (map?.get("snr_db") as? Number)?.toDouble() ?: 0.0
            monitor.recordVoiceEvent("BOARD_COPROC_WAKE", mapOf("from" to from, "kw" to wakeWord, "snr" to snrDb, "text" to text))
            mainHandler.post {
                wakeScreenFromDream()
                onWakeForRemote?.invoke()
                voicePlayer.stopVoiceForBargeIn()
                voiceOrchestrator.clearActive()
                if (text.isNotBlank()) {
                    voiceAssistant.injectTextCommand(text)
                } else {
                    voicePlayer.playWake()
                    voiceAssistant.triggerListenWindow("墨水屏近场协同")
                }
            }
            return
        }
        if (msg.event == "agent.action") {
            val ag = TuantuanHubClient.parseAgentAction(msg.dataJson) ?: return
            mainHandler.post {
                wakeScreenFromDream()
                onWakeForRemote?.invoke()
                if (ag.spoken.isNotBlank()) {
                    voicePlayer.speakDynamicText(
                        text = ag.spoken,
                        allowTts = config.aiTtsEnabled,
                        speakerId = config.aiTtsSpeakerId
                    )
                }
                val targetAction = when (ag.action) {
                    "enter_audio_only" -> AppAction.OpenAudioListen()
                    "bedtime_sleep" -> AppAction.GoSleepDiary
                    else -> null
                }
                if (targetAction != null) {
                    dispatchRemoteActionEvenIfDreaming(targetAction)
                }
            }
            return
        }
        val action: AppAction? = when (msg.event) {
            "remote.key" -> {
                val map = runCatching { hubGson.fromJson(msg.dataJson, Map::class.java) }.getOrNull()
                val key = (map?.get("key") as? String).orEmpty()
                TuantuanHubClient.mapRemoteKeyToAction(key)
            }
            "handoff.deliver" -> {
                val map = runCatching { hubGson.fromJson(msg.dataJson, Map::class.java) }.getOrNull()
                val kind = (map?.get("kind") as? String).orEmpty()
                val to = (map?.get("to") as? String).orEmpty()
                val forTv = to.startsWith("tv") || to.isBlank()
                if (kind == "tv_launch" && forTv) {
                    val payload = map?.get("payload") as? Map<*, *>
                    val name = (payload?.get("action") as? String).orEmpty()
                    TuantuanHubClient.mapTvLaunchAction(name)
                } else if (kind == "board_to_tv" && forTv) {
                    val payload = map?.get("payload") as? Map<*, *>
                    val target = (payload?.get("target") as? String).orEmpty().lowercase()
                    val title = (payload?.get("title") as? String).orEmpty()
                    mainHandler.post {
                        wakeScreenFromDream()
                        onWakeForRemote?.invoke()
                        val spoken = when (target) {
                            "book" -> if (title.isNotBlank()) "收到小板子投屏啦，大电视接着讲《$title》！" else "收到小板子投屏啦，大电视打开绘本馆继续看！"
                            "gallery" -> "收到小板子投屏啦，我们一起看作品墙吧！"
                            "daily_plan" -> "收到小板子投屏啦，来看看今天的成长计划吧！"
                            else -> "团团回到大电视啦，一起玩吧！"
                        }
                        voicePlayer.speakDynamicText(
                            text = spoken,
                            allowTts = config.aiTtsEnabled,
                            speakerId = config.aiTtsSpeakerId,
                            speed = config.aiTtsSpeed
                        )
                        if (target == "gallery") {
                            val act = currentActivityRef?.get()
                            if (act != null && !act.isFinishing && !act.isDestroyed) {
                                com.family.tuantuantv.ui.GalleryWallDialog.show(act, this)
                            }
                        }
                    }
                    when (target) {
                        "book" -> AppAction.OpenBookShelf
                        "daily_plan" -> AppAction.OpenAiCurriculum
                        "gallery" -> null
                        else -> AppAction.GoTreehouse
                    }
                } else null
            }
            else -> null
        }
        if (action == null) return
        mainHandler.post {
            wakeScreenFromDream()
            onWakeForRemote?.invoke()
            val handledLocally = onRemotePageAction?.invoke(action) == true
            if (!handledLocally) {
                dispatchRemoteActionEvenIfDreaming(action)
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun wakeScreenFromDream() {
        runCatching {
            val pm = getSystemService(android.os.PowerManager::class.java) ?: return
            val wl = pm.newWakeLock(
                android.os.PowerManager.FULL_WAKE_LOCK or
                    android.os.PowerManager.ACQUIRE_CAUSES_WAKEUP or
                    android.os.PowerManager.ON_AFTER_RELEASE,
                "tuantuan:remote_wake"
            )
            wl.setReferenceCounted(false)
            wl.acquire(3_000L)
            mainHandler.postDelayed({ runCatching { if (wl.isHeld) wl.release() } }, 3_200L)
        }
    }

    /** V33.2 远程跳转保持子页面单栈深度 <= 2，避免连续切换重型页面堆积导致过渡白屏 */
    fun finishCurrentSubActivityIfDifferent(targetClass: Class<*>?) {
        if (targetClass == null || targetClass == com.family.tuantuantv.ui.TreehouseActivity::class.java) return
        val act = currentActivityRef?.get() ?: return
        if (act.isFinishing || act.isDestroyed) return
        if (act.javaClass != com.family.tuantuantv.ui.TreehouseActivity::class.java && act.javaClass != targetClass) {
            runCatching { act.finish() }
        }
    }

    private fun dispatchRemoteActionEvenIfDreaming(action: AppAction) {
        val act = currentActivityRef?.get()
        if (act != null && !act.isFinishing && !act.isDestroyed) {
            AppActionNavigator.dispatchCommon(act, this, action)
            return
        }
        val cls: Class<*> = when (action) {
            is AppAction.OpenAudioListen -> com.family.tuantuantv.ui.AudioListenActivity::class.java
            AppAction.GoSleepDiary -> com.family.tuantuantv.ui.BedtimeDiaryActivity::class.java
            AppAction.OpenBookShelf -> com.family.tuantuantv.ui.BookShelfActivity::class.java
            AppAction.OpenTreasureHunt -> com.family.tuantuantv.ui.TreasureHuntActivity::class.java
            else -> com.family.tuantuantv.ui.TreehouseActivity::class.java
        }
        runCatching {
            startActivity(android.content.Intent(this, cls).apply {
                addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK or android.content.Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
            })
        }
    }

    override fun onTerminate() {
        super.onTerminate()
        presenceRunning = false
        hubClient.stopSseStream()
        store.flushSync()
        monitor.release()
        adminServer?.stop()
        voiceAssistant.release()
        voiceprintManager.release()
        voicePlayer.release()
    }

    companion object {
        private const val TAG = "TuantuanApp"
        lateinit var instance: TuantuanApp
            private set
    }
}
