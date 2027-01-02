package com.family.tuantuantv.data

import android.content.Context
import com.google.gson.Gson

data class AppConfig(
    // NAS SMB 共享配置
    var smbHost: String = "",
    var smbPort: Int = 445,
    var smbShare: String = "",
    var smbRootPath: String = "",
    var smbUsername: String = "",
    var smbPassword: String = "",
    var smbDomain: String = "",
    // 现有团团服务端（默认指向局域网 pet-server）
    var petServerUrl: String = "http://192.168.1.110:8780",
    var petDeviceId: String = "tv-aris780d",
    var petDeviceToken: String = "",
    var enableOpenQa: Boolean = false,
    // 护眼与防沉迷
    var eyeCareEnabled: Boolean = true,
    var tooCloseShoulderThreshold: Float = 0.39f,
    var tooCloseEarThreshold: Float = 0.21f,
    var darkLumaThreshold: Int = 36,
    var sessionLimitMinutes: Int = 30,
    // 交互开关（V18.0 全语音优先：默认关闭易误触的菜单手势，仅在体感运动游戏与护眼时启用摄像头；管理台保留开关）
    var voiceAssistantEnabled: Boolean = true,
    var gestureControlEnabled: Boolean = false,
    var swipePageEnabled: Boolean = true,
    var showParentSubtitle: Boolean = true,
    var mirrorCamera: Boolean = true,
    var twoPlayerSport: Boolean = false,
    var autoLaunchOnBoot: Boolean = false,
    // V2.0 新增：首页默认关闭“路过就乱跳焦点”，保留眼神跟随+挥手+语音+遥控
    var homeZoneAutoJump: Boolean = false,
    // V2.0 家长书单精选置顶 & 隐藏杂项目录
    var pinnedBookIds: MutableList<String> = mutableListOf(),
    var hiddenCategories: MutableList<String> = mutableListOf(),
    // V4.0 智能过滤家长手册/目录，V19.0 自动收纳 5~12 岁超龄/打印版到「未来成长库」，以及视频/有声故事 3 秒自动连播下一集
    var hideParentGuides: Boolean = true,
    var hideFutureLibrary: Boolean = true,
    var autoPlayNextEpisode: Boolean = true,
    // V6.0 手势舒适度预设：child_easy(宝宝轻松档) / standard(标准档) / strict(防误触档)
    var gesturePreset: String = "standard",
    // V8.0 全维 AI 智慧成长引擎配置（离线满血 + 可选接入 Ollama / DeepSeek / 通义千问等 OpenAI 兼容大模型）
    var aiFocusMode: String = "balanced", // balanced | english | sport | habit | math
    // V19.0 每日学习节奏档位：light(轻松3课·15分) | standard(标准4课·25分) | deep(畅学5课·35分)
    var dailyPlanPace: String = "standard",
    var aiLlmEnabled: Boolean = false,
    var aiLlmBaseUrl: String = "",
    var aiLlmApiKey: String = "",
    var aiLlmModel: String = "qwen2.5:7b",
    var aiTtsEnabled: Boolean = true,
    // V14.0 全双工语音大脑：连续多轮对话 + 实时打断 + 声纹/视觉免唤醒 + 离线中文女声 TTS
    var continuousChatEnabled: Boolean = true,
    var bargeInEnabled: Boolean = true,
    var wakeFreeMode: String = "voiceprint_visual", // off | voiceprint_visual | voiceprint_only | visual_vad
    var voiceprintChildThreshold: Float = 0.45f,
    var voiceprintAdultThreshold: Float = 0.54f,
    var aiTtsSpeakerId: Int = 0,
    var aiTtsSpeed: Float = 0.96f,
    // V16.0 免遥控器交互：悬停自动确认开关（默认关：纯握拳选中防误触，需要时可在手机管理台开启）
    var dwellClickEnabled: Boolean = false,
    var dwellConfirmMs: Int = 850,
    // V20.0 在线豆包 Seed-ASR 2.0 大模型语音识别（与墨水屏宠物 xiaozhi-pet 同款，断网自动回落端侧离线模型）
    var cloudAsrEnabled: Boolean = true,
    var cloudAsrAuthMode: String = "api_key", // api_key | token
    var cloudAsrApiKey: String = "",
    var cloudAsrAppId: String = "",
    var cloudAsrAccessToken: String = "",
    var cloudAsrResourceId: String = "volc.seedasr.sauc.duration",
    var cloudAsrUrl: String = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_nostream",
    // V20.2 无人自动休眠省额度护栏：没人站在电视前时不激活免唤醒云端识别（0 成本本地「你好团团」仍随时可唤醒）
    var cloudAsrPresenceGateEnabled: Boolean = true,
    // V22.0 火山引擎豆包在线自然音色 TTS（Seed-TTS 2.0，留空 Key 自动复用豆包 ASR 密钥，断网自动回落端侧 Matcha-TTS）
    var cloudTtsEnabled: Boolean = true,
    var cloudTtsAuthMode: String = "api_key", // api_key | token
    var cloudTtsApiKey: String = "",
    var cloudTtsAppId: String = "",
    var cloudTtsAccessToken: String = "",
    var cloudTtsResourceId: String = "seed-tts-2.0",
    var cloudTtsSpeaker: String = "zh_female_vv_uranus_bigtts",
    var cloudTtsUrl: String = "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
    // V23.0 Google Gemini Interactions API（gemini-4-hydrogen，支持自定义反代 Base URL + 多模态识图 + 严控额度模糊意图兜底）
    var geminiEnabled: Boolean = false,
    var geminiApiKey: String = "",
    var geminiBaseUrl: String = "",
    var geminiModel: String = "gemini-4-hydrogen",
    var geminiVisionEnabled: Boolean = true,
    var geminiFuzzyIntentEnabled: Boolean = true
)

class AppConfigStore(context: Context) {
    private val prefs = context.getSharedPreferences("tuantuan_tv_config", Context.MODE_PRIVATE)
    private val gson = Gson()

    private fun safeStr(v: String?, fallback: String = ""): String =
        if (v.isNullOrBlank()) fallback else v

    fun load(): AppConfig {
        val raw = prefs.getString(KEY_JSON, null) ?: return AppConfig()
        return try {
            val loaded = gson.fromJson(raw, AppConfig::class.java) ?: AppConfig()
            val needsV19Migration = !raw.contains("\"hideFutureLibrary\"")
            val needsV20Migration = !raw.contains("\"cloudAsrEnabled\"")
            val needsV202Migration = !raw.contains("\"cloudAsrPresenceGateEnabled\"")
            val needsV22Migration = !raw.contains("\"cloudTtsEnabled\"")
            val needsV23Migration = !raw.contains("\"geminiModel\"")
            val migrated = loaded.copy(
                pinnedBookIds = (loaded.pinnedBookIds as MutableList<String>?) ?: mutableListOf(),
                hiddenCategories = (loaded.hiddenCategories as MutableList<String>?) ?: mutableListOf(),
                hideFutureLibrary = if (needsV19Migration) true else loaded.hideFutureLibrary,
                sessionLimitMinutes = if (needsV19Migration && loaded.sessionLimitMinutes == 15) 30 else loaded.sessionLimitMinutes,
                cloudAsrEnabled = if (needsV20Migration) true else loaded.cloudAsrEnabled,
                cloudAsrPresenceGateEnabled = if (needsV202Migration) true else loaded.cloudAsrPresenceGateEnabled,
                cloudAsrAuthMode = safeStr(loaded.cloudAsrAuthMode, "api_key"),
                cloudAsrApiKey = safeStr(loaded.cloudAsrApiKey, ""),
                cloudAsrAppId = safeStr(loaded.cloudAsrAppId, ""),
                cloudAsrAccessToken = safeStr(loaded.cloudAsrAccessToken, ""),
                cloudAsrResourceId = safeStr(loaded.cloudAsrResourceId, "volc.seedasr.sauc.duration"),
                cloudAsrUrl = safeStr(loaded.cloudAsrUrl, "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_nostream"),
                cloudTtsEnabled = if (needsV22Migration) true else loaded.cloudTtsEnabled,
                cloudTtsAuthMode = safeStr(loaded.cloudTtsAuthMode, "api_key"),
                cloudTtsApiKey = safeStr(loaded.cloudTtsApiKey, ""),
                cloudTtsAppId = safeStr(loaded.cloudTtsAppId, ""),
                cloudTtsAccessToken = safeStr(loaded.cloudTtsAccessToken, ""),
                cloudTtsResourceId = safeStr(loaded.cloudTtsResourceId, "seed-tts-2.0"),
                cloudTtsSpeaker = safeStr(loaded.cloudTtsSpeaker, "zh_female_vv_uranus_bigtts"),
                cloudTtsUrl = safeStr(loaded.cloudTtsUrl, "https://openspeech.bytedance.com/api/v3/tts/unidirectional"),
                geminiEnabled = if (needsV23Migration) false else loaded.geminiEnabled,
                geminiApiKey = safeStr(loaded.geminiApiKey, ""),
                geminiBaseUrl = safeStr(loaded.geminiBaseUrl, ""),
                geminiModel = safeStr(loaded.geminiModel, "gemini-4-hydrogen"),
                geminiVisionEnabled = if (needsV23Migration) true else loaded.geminiVisionEnabled,
                geminiFuzzyIntentEnabled = if (needsV23Migration) true else loaded.geminiFuzzyIntentEnabled
            )
            if (needsV19Migration || needsV20Migration || needsV202Migration || needsV22Migration || needsV23Migration) {
                save(migrated)
            }
            migrated
        } catch (_: Exception) {
            AppConfig()
        }
    }

    fun save(config: AppConfig) {
        prefs.edit().putString(KEY_JSON, gson.toJson(config)).apply()
    }

    companion object {
        private const val KEY_JSON = "config_json"
    }
}
