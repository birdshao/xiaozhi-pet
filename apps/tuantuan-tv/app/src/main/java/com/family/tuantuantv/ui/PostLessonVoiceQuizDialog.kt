package com.family.tuantuantv.ui

import android.app.Activity
import android.app.AlertDialog
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.TextView
import com.family.tuantuantv.TuantuanApp
import com.family.tuantuantv.ai.AiPetBrain
import com.family.tuantuantv.library.BookItem
import com.family.tuantuantv.pet.TuantuanAvatarView

data class PostLessonPrompt(
    val badge: String,
    val title: String,
    val questionSpeech: String,
    val subtitleHint: String,
    val targetHintChip: String,
    val rewardSpeech: String,
    val parentTip: String
)

/**
 * V19.0「三明治互动课堂」课后 15 秒零挫败语音微问答卡片：
 * - 在领学模式下看完一本绘本或一节启蒙视频后弹出；
 * - 团团提出 1 个适合 3 岁宝宝的极简开口小问题（跟读 1 个词 / 数 1-2-3 / 说出最喜欢谁）；
 * - 宝宝只要开口发出任何声音或回答，立刻欢呼奖励智慧果与小星星，彻底建立“敢开口、爱表达”的正反馈；
 * - 若宝宝害羞未开口，12 秒后温柔自动放行进入下一课，绝不卡死也不扣分！
 */
object PostLessonVoiceQuizDialog {

    private val ENGLISH_KEYWORD_HINTS = listOf(
        "market" to "Market（市场）",
        "apple" to "Apple（苹果）",
        "banana" to "Banana（香蕉）",
        "bear" to "Bear（小熊）",
        "cat" to "Cat（小猫）",
        "dog" to "Dog（小狗）",
        "duck" to "Duck（小鸭）",
        "monkey" to "Monkey（小猴）",
        "fish" to "Fish（小鱼）",
        "bus" to "Bus（小巴士）",
        "car" to "Car（小汽车）",
        "train" to "Train（小火车）",
        "color" to "Color（颜色）",
        "colour" to "Colour（颜色）",
        "rainbow" to "Rainbow（彩虹）",
        "jump" to "Jump（跳一跳）",
        "happy" to "Happy（开心）",
        "weather" to "Sunny（晴天）",
        "biscuit" to "Puppy（小狗）"
    )

    fun buildPrompt(book: BookItem, childNameRaw: String): PostLessonPrompt {
        val childName = childNameRaw.ifBlank { "圆圆" }
        val joined = "${book.category} ${book.subCategory} ${book.displayTitle} ${book.remotePath}".lowercase()

        val isClassic = listOf("声律启蒙", "三字经", "国学", "弟子规", "千字文").any { joined.contains(it) }
        val isMath = listOf("斑马思维", "摩比", "数学", "数感", "逻辑", "number", "count").any { joined.contains(it) }
        val isEnglish = listOf(
            "海尼曼", "wow english", "super simple", "jojo", "超级宝贝", "raz", "牛津",
            "brown bear", "biscuit", "美国儿童启蒙", "english", "01.儿歌"
        ).any { joined.contains(it) }

        return when {
            isClassic -> PostLessonPrompt(
                badge = "🏮 课后 15 秒 · 国学韵律小互动",
                title = "跟团团拍拍手，大声念一句！",
                questionSpeech = "${childName}听得真认真！跟团团一起拍拍手念一句「云对雨，雪对风」，或者说说你最喜欢刚才哪一句呀？",
                subtitleHint = "开口念出任意一句词，立刻帮团团摘一颗智慧果～",
                targetHintChip = "🗣️ 试试说：「云对雨」或「好好听」",
                rewardSpeech = "念得真有韵律感！团团给${childName}鼓大掌，奖励一颗智慧果！",
                parentTip = "👴👵 爷爷奶奶可以一起打拍子带念，只要${childName}张嘴跟读一个字就夸夸她！"
            )
            isMath -> PostLessonPrompt(
                badge = "🔢 课后 15 秒 · 思维表达小互动",
                title = "伸出小手，跟团团大声数一数！",
                questionSpeech = "${childName}太专心啦！伸出小手跟团团一起大声数「1、2、3」，就能帮团团摘一颗智慧果哟！",
                subtitleHint = "大声数出「1、2、3」或说出喜欢的数字，立刻拿奖励！",
                targetHintChip = "🗣️ 试试说：「一、二、三」",
                rewardSpeech = "哇塞！${childName}数得清清楚楚，是个小小数学家！奖励一颗智慧果！",
                parentTip = "👴👵 伸出三根手指和${childName}一起边点边数，把刚才视频里的数感变成真实手感！"
            )
            isEnglish -> {
                val matchedWord = ENGLISH_KEYWORD_HINTS.firstOrNull { (k, _) -> joined.contains(k) }?.second
                    ?: when (book.themeHint) {
                        "animals" -> "Cat / 小动物"
                        "fruits" -> "Apple（大苹果）"
                        "vehicles" -> "Bus（小巴士）"
                        "colors" -> "Rainbow（彩虹）"
                        "numbers" -> "One Two Three"
                        else -> "Hello / 真棒"
                    }
                val speakWord = matchedWord.substringBefore("（")
                PostLessonPrompt(
                    badge = "🎤 课后 15 秒 · 英文张嘴小魔法",
                    title = "大声说出「$matchedWord」帮团团摘果子！",
                    questionSpeech = "太棒啦${childName}！刚才这节课好好看呀！跟团团一起大声说一句「$speakWord」，就能帮团团摘一颗智慧果哟！",
                    subtitleHint = "大胆张嘴念出来，发不标准也超棒，团团立刻鼓掌！",
                    targetHintChip = "🗣️ 试试说：「$matchedWord」",
                    rewardSpeech = "哇！${childName}说得真响亮！奖励小猫团团一颗香甜智慧果！",
                    parentTip = "👴👵 3 岁启蒙重在敢张嘴，哪怕${childName}只说出中文意思或模仿一个音节，都立刻大声夸她！"
                )
            }
            else -> {
                val reflect = AiPetBrain.bookReflectionPrompt(book, childName)
                PostLessonPrompt(
                    badge = "💬 课后 15 秒 · 故事分享小舞台",
                    title = "快告诉团团，刚才最喜欢谁呀？",
                    questionSpeech = "故事看完啦！${childName}快告诉团团，你最喜欢刚才里面的谁呀？随便说一句话团团就送你智慧果哦！",
                    subtitleHint = reflect,
                    targetHintChip = "🗣️ 随便说一句话分享给团团听吧～",
                    rewardSpeech = "哇！${childName}讲得真好听！团团最爱听你分享故事啦，奖励一颗大智慧果！",
                    parentTip = "👴👵 引导${childName}用自己的话讲讲刚才看到的画面，哪怕只说一个词也是超棒的语言输出！"
                )
            }
        }
    }

    private val ANIMAL_WORDS = listOf(
        "霸王龙", "恐龙", "长颈鹿", "小熊猫", "大熊猫", "熊猫", "小熊", "大熊", "小猫", "猫咪", "团团",
        "小狗", "狗狗", "小鸭", "鸭子", "小猴", "猴子", "小鱼", "小兔", "兔子", "大象", "狮子",
        "老虎", "斑马", "小猪", "青蛙", "小鸟", "企鹅", "蝴蝶", "蜜蜂", "海豚"
    )
    private val FRUIT_WORDS = listOf("大苹果", "苹果", "香蕉", "草莓", "西瓜", "葡萄", "橘子", "橙子", "桃子", "梨子", "芒果", "蓝莓")
    private val VEHICLE_WORDS = listOf("挖掘机", "消防车", "救护车", "大巴士", "小巴士", "巴士", "公交车", "小火车", "火车", "小汽车", "汽车", "飞机", "轮船", "警车", "自行车")
    private val COLOR_WORDS = listOf("彩虹", "红色", "黄色", "蓝色", "绿色", "紫色", "粉色", "白色", "黑色", "橙色", "金黄色")

    /** V22.0 语义化课后回声夸奖：根据豆包 Seed-ASR 2.0 听到的真实内容定制团团专属回应 */
    fun composeSemanticRewardSpeech(
        heardText: String?,
        book: BookItem,
        childNameRaw: String,
        defaultReward: String
    ): String {
        val raw = heardText?.trim().orEmpty()
        if (raw.isEmpty()) return defaultReward
        val childName = childNameRaw.ifBlank { "圆圆" }
        val clean = raw.replace(Regex("[，。！？,.!?\\s]+"), "")
        if (clean.isEmpty()) return defaultReward

        val englishWord = Regex("[A-Za-z]{2,16}").find(raw)?.value
        if (englishWord != null) {
            return "哇！${childName}刚才的英文「$englishWord」发音真清楚，小猫团团给你鼓大掌，奖励一颗智慧果！"
        }
        ANIMAL_WORDS.firstOrNull { clean.contains(it) }?.let { animal ->
            return "哇！${childName}最喜欢${animal}呀，刚才故事里的${animal}太可爱啦！团团送你一颗大智慧果！"
        }
        FRUIT_WORDS.firstOrNull { clean.contains(it) }?.let { fruit ->
            return "哈哈！${childName}一眼就认出香甜的${fruit}啦，团团都要流口水咯！奖励一颗智慧果！"
        }
        VEHICLE_WORDS.firstOrNull { clean.contains(it) }?.let { vehicle ->
            return "嘀嘀！${childName}认出了超酷的${vehicle}，观察力真棒！团团奖励一颗智慧果！"
        }
        COLOR_WORDS.firstOrNull { clean.contains(it) }?.let { color ->
            return "哇！${childName}说出了漂亮的${color}，真是个小小色彩大师！奖励一颗智慧果！"
        }
        if (Regex("[一二三四五六七八九十1234567890]").containsMatchIn(clean) &&
            (book.category.contains("思维") || book.category.contains("数学") || clean.length <= 6)
        ) {
            return "哇塞！${childName}大声数出「${clean.take(8)}」啦，数感越来越厉害咯！奖励一颗大智慧果！"
        }
        if (clean.length in 2..12) {
            return "团团听见${childName}说「$clean」啦，讲得真清楚真勇敢！奖励小猫团团一颗大智慧果！"
        }
        return defaultReward
    }

    private fun dp(activity: Activity, v: Float): Int = DesignTokens.dp(activity, v)

    fun show(
        activity: Activity,
        app: TuantuanApp,
        book: BookItem,
        onFinished: () -> Unit
    ) {
        if (activity.isFinishing || activity.isDestroyed) {
            onFinished()
            return
        }

        val prompt = buildPrompt(book, app.store.state.childName)
        val handler = Handler(Looper.getMainLooper())
        var countdownSec = 12
        var countdownStarted = false
        var settled = false
        var callbackFired = false

        val root = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(activity, 32f), dp(activity, 24f), dp(activity, 32f), dp(activity, 24f))
            background = DesignTokens.makeParchmentCard(activity, true, DesignTokens.CORAL_PEACH, 30f)
        }

        root.addView(TextView(activity).apply {
            text = prompt.badge
            textSize = 15.5f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.CORAL_PEACH)
            setPadding(dp(activity, 18f), dp(activity, 6f), dp(activity, 18f), dp(activity, 6f))
        }, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 12f) })

        val topRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val miniCat = TuantuanAvatarView(activity).apply {
            stageStyle = TuantuanAvatarView.StageStyle.TRANSPARENT
            poseAction = TuantuanAvatarView.PoseAction.LISTEN_EARS
            petCenterXRatio = 0.5f
            petCenterYRatio = 0.56f
            petScaleRatio = 0.92f
            wornOutfit = app.store.state.worn
            isFocusable = false
        }
        topRow.addView(miniCat, LinearLayout.LayoutParams(dp(activity, 94f), dp(activity, 94f)))

        val textCol = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(activity, 14f), 0, 0, 0)
        }
        val tvTitle = TextView(activity).apply {
            text = prompt.title
            textSize = 24f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
        }
        val tvSub = TextView(activity).apply {
            text = prompt.subtitleHint
            textSize = 16.5f
            setTextColor(DesignTokens.MUTED_COCOA)
            setPadding(0, dp(activity, 6f), 0, 0)
            maxLines = 2
        }
        textCol.addView(tvTitle)
        textCol.addView(tvSub)
        topRow.addView(textCol, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(topRow, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 14f) })

        val tvTargetChip = TextView(activity).apply {
            text = prompt.targetHintChip
            textSize = 20f
            setTextColor(DesignTokens.BRAND_GREEN)
            paint.isFakeBoldText = true
            gravity = Gravity.CENTER
            background = DesignTokens.makePill(activity, DesignTokens.SAGE_SOFT, DesignTokens.BRAND_GREEN, 1.8f, 22f)
            setPadding(dp(activity, 24f), dp(activity, 12f), dp(activity, 24f), dp(activity, 12f))
        }
        root.addView(tvTargetChip, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 12f) })

        root.addView(TextView(activity).apply {
            text = prompt.parentTip
            textSize = 14.5f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.HONEY_SOFT, DesignTokens.WOOD_BORDER, 1.2f, 16f)
            setPadding(dp(activity, 16f), dp(activity, 9f), dp(activity, 16f), dp(activity, 9f))
        }, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { bottomMargin = dp(activity, 16f) })

        val dialog = AlertDialog.Builder(activity).setView(root).setCancelable(true).create()
        dialog.window?.setBackgroundDrawableResource(android.R.color.transparent)

        fun completeAndContinue() {
            if (settled) return
            settled = true
            app.voiceAssistant.dialogVoiceInterceptor = null
            handler.removeCallbacksAndMessages(null)
            try {
                dialog.dismiss()
            } catch (_: Exception) {
            }
            if (!callbackFired) {
                callbackFired = true
                onFinished()
            }
        }

        fun celebrateAndFinish(heardText: String?) {
            if (settled) return
            settled = true
            app.voiceAssistant.dialogVoiceInterceptor = null
            handler.removeCallbacksAndMessages(null)
            app.store.recordSpeakAloud(
                cardId = book.id,
                theme = book.themeHint ?: "animals",
                clearMatch = true
            )
            miniCat.triggerAction(TuantuanAvatarView.PoseAction.CHEER_JUMP, 2.5f, heartsCount = 8)
            tvTitle.text = "🌟 哇！太棒啦！奖励智慧果 +1"
            tvTitle.setTextColor(DesignTokens.BRAND_GREEN)
            tvTargetChip.text = if (!heardText.isNullOrBlank()) {
                "🎤 团团听见啦：「${heardText.take(14)}」真响亮！"
            } else {
                "🎤 开口表达超勇敢！团团给你鼓大掌！"
            }
            val localReward = composeSemanticRewardSpeech(
                heardText = heardText,
                book = book,
                childNameRaw = app.store.state.childName,
                defaultReward = prompt.rewardSpeech
            )
            app.voicePlayer.playCelebrate()
            fun finishDialogWithSpeech(replyText: String) {
                if (activity.isFinishing || activity.isDestroyed) return
                var doneOnce = false
                val closeNow: () -> Unit = {
                    if (!doneOnce) {
                        doneOnce = true
                        handler.post {
                            try {
                                dialog.dismiss()
                            } catch (_: Exception) {
                            }
                            if (!callbackFired && !activity.isFinishing && !activity.isDestroyed) {
                                callbackFired = true
                                onFinished()
                            }
                        }
                    }
                }
                // V34.0 等表扬语音播完再关弹窗（附 4.8s 保底防 TTS 无回调卡死），不再 2.4s 硬切！
                handler.postDelayed({ closeNow() }, 4800L)
                app.voicePlayer.speakDynamicText(
                    text = replyText,
                    allowTts = app.config.aiTtsEnabled,
                    speakerId = app.config.aiTtsSpeakerId,
                    speed = app.config.aiTtsSpeed,
                    onDone = {
                        handler.postDelayed({ closeNow() }, 350L)
                    }
                )
            }
            if (!heardText.isNullOrBlank() && com.family.tuantuantv.ai.GeminiInteractionsClient.shouldTry(app.config)) {
                kotlin.concurrent.thread(name = "GeminiPostLessonReply") {
                    val gemReply = com.family.tuantuantv.ai.GeminiInteractionsClient.composePostLessonReply(
                        app.config,
                        app.store.state,
                        book,
                        heardText
                    )
                    handler.post {
                        val finalSpeech = gemReply?.takeIf { it.isNotBlank() } ?: localReward
                        if (!gemReply.isNullOrBlank()) {
                            tvTargetChip.text = "✨ ${gemReply.take(28)}"
                        }
                        finishDialogWithSpeech(finalSpeech)
                    }
                }
            } else {
                finishDialogWithSpeech(localReward)
            }
        }

        val btnRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val btnSpoke = TextView(activity).apply {
            text = "🌟 宝宝说完啦 · 领智慧果"
            textSize = 18.5f
            setTextColor(Color.WHITE)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.BRAND_GREEN)
            setPadding(dp(activity, 26f), dp(activity, 12f), dp(activity, 26f), dp(activity, 12f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { celebrateAndFinish(null) }
        }
        val btnSkip = TextView(activity).apply {
            text = "跳过进下一课 (${countdownSec}s)"
            textSize = 16f
            setTextColor(DesignTokens.INK_COCOA)
            paint.isFakeBoldText = true
            background = DesignTokens.makePill(activity, DesignTokens.HONEY_SOFT, DesignTokens.WOOD_BORDER, 1.5f)
            setPadding(dp(activity, 20f), dp(activity, 12f), dp(activity, 20f), dp(activity, 12f))
            isFocusable = true
            isClickable = true
            setOnFocusChangeListener { v, f -> DesignTokens.animateSquishyFocus(v, f) }
            setOnClickListener { completeAndContinue() }
        }
        btnRow.addView(btnSpoke, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { marginEnd = dp(activity, 16f) })
        btnRow.addView(btnSkip)
        root.addView(btnRow)

        // 零挫败全语音拦截器：只要宝宝开口说话（任意非空语音），立即欢呼奖励！
        val myInterceptor: (String) -> Boolean = { heard ->
            val cleaned = heard.trim()
            if (cleaned.isEmpty()) {
                false
            } else if (cleaned.contains("跳过") || cleaned.contains("下一课") || cleaned.contains("不要")) {
                handler.post { completeAndContinue() }
                true
            } else {
                handler.post { celebrateAndFinish(cleaned) }
                true
            }
        }
        app.voiceAssistant.dialogVoiceInterceptor = myInterceptor

        val tickRunnable = object : Runnable {
            override fun run() {
                if (settled || activity.isFinishing || activity.isDestroyed) return
                countdownSec--
                if (countdownSec <= 0) {
                    completeAndContinue()
                } else {
                    btnSkip.text = "跳过进下一课 (${countdownSec}s)"
                    handler.postDelayed(this, 1000L)
                }
            }
        }

        fun startCountdownOnce() {
            if (settled || countdownStarted || activity.isFinishing || activity.isDestroyed) return
            countdownStarted = true
            app.voiceAssistant.openPromptReplyWindow(11_000L)
            handler.postDelayed(tickRunnable, 1000L)
        }

        dialog.setOnDismissListener {
            if (app.voiceAssistant.dialogVoiceInterceptor === myInterceptor) {
                app.voiceAssistant.dialogVoiceInterceptor = null
            }
            handler.removeCallbacksAndMessages(null)
            if (!callbackFired) {
                callbackFired = true
                settled = true
                if (!activity.isFinishing && !activity.isDestroyed) {
                    onFinished()
                }
            }
        }

        dialog.show()
        dialog.window?.setLayout(dp(activity, 740f), ViewGroup.LayoutParams.WRAP_CONTENT)
        btnSpoke.requestFocus()
        app.voicePlayer.speakDynamicText(
            text = prompt.questionSpeech,
            allowTts = app.config.aiTtsEnabled,
            speakerId = app.config.aiTtsSpeakerId,
            speed = app.config.aiTtsSpeed,
            onDone = {
                handler.post { startCountdownOnce() }
            }
        )
        // 兜底：若 TTS 未启用或回调异常，6 秒后仅启动一次倒计时，杜绝双倍跳秒竞态
        handler.postDelayed({ startCountdownOnce() }, 6000L)
    }
}
