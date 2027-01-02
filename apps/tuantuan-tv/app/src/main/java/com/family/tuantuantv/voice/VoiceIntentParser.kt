package com.family.tuantuantv.voice

import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.FoodItem

/**
 * 专为 3 岁童声与老人日常口语设计的离线意图解析器（纯 Kotlin，完整单测）：
 * - 支持童声近音容错（如 团团/圆圆、绘本/会本、拍泡泡/拍拍了、下一页/下一夜）
 * - 支持基于当前 NAS 绘本列表做子串/字符重叠加权模糊点书
 * - 未命中控制命令且像提问时路由为 OpenQuestion（可选走局域网儿童守卫）
 */
object VoiceIntentParser {

    fun parse(
        rawText: String,
        availableBookTitles: List<String> = emptyList(),
        inReaderScene: Boolean = false,
        allowConversationalFallback: Boolean = false
    ): AppAction? {
        val text = normalize(rawText)
        if (text.isBlank()) return null

        // 0. 语音按序号直达（"第一个" / "打开第2本" / "看第3个" / "选最后一个"）
        val selIdx = extractSelectIndex(text)
        if (selIdx != null && !inReaderScene) {
            return AppAction.SelectIndex(selIdx)
        }

        // 0.5 V17.0 团团领学直达指令（必须在通用「继续」暂停键之前，避免「继续上课」被截胡！）
        if (containsAny(text, "下一课", "继续上课", "下一节", "下一节课")) {
            return AppAction.NextGuidedLesson
        }
        if (containsAny(text, "开始上课", "跟着团团学", "跟着学", "启动学习计划", "一键上课", "开始学习", "去上课", "上课吧")) {
            return AppAction.StartGuidedPlan
        }

        // 1. 优先处理翻页 / 切集 / 翻卡 / 切歌 / 播放控制
        if (containsAny(text, "下一页", "下一夜", "翻页", "往后翻", "下页", "翻下一页", "下一集", "下集", "换一集", "下一张", "下一首", "下一首歌", "换一首")) {
            return AppAction.NextPage
        }
        if (containsAny(text, "上一页", "上一夜", "往前翻", "上页", "回上一页", "上一集", "上集", "上一张", "上一首", "上一首歌")) {
            return AppAction.PrevPage
        }
        if (containsAny(text, "再讲一遍", "重读", "再读一遍", "重新听", "再听一遍")) {
            return AppAction.ReplayAudio
        }
        if (containsAny(text, "暂停", "停一下", "先停", "继续", "接着放", "接着看")) {
            return AppAction.TogglePause
        }

        // 跳页（例如 "翻到第5页" / "第三页"）
        val pageNum = extractPageNumber(text)
        if (pageNum != null && inReaderScene) {
            return AppAction.GotoPage(pageNum)
        }

        // 2. 音量控制
        if (containsAny(text, "大声一点", "声音大点", "声音大一点", "听不清", "大点声", "大声", "响一点", "声音大")) {
            return AppAction.VolumeDelta(+2)
        }
        if (containsAny(text, "小声一点", "声音小点", "声音小一点", "太吵", "小点声", "小声", "轻一点", "声音小")) {
            return AppAction.VolumeDelta(-2)
        }

        // 3. 回小屋 / 回书架 / 返回上一级 / 晚安
        if (containsAny(text, "回书架", "去书架", "看别的书")) {
            return AppAction.OpenBookShelf
        }
        if (containsAny(text, "回主页", "回到首页", "回首页", "回小屋", "回树屋", "树屋", "回家", "回家吧")) {
            return AppAction.GoTreehouse
        }
        if (containsAny(text, "不要了", "不玩了", "不想看了", "返回", "上一级", "上一步", "退出来", "退出", "关掉", "关了")) {
            return AppAction.NavigateBack
        }
        if (containsAny(text, "晚安", "睡觉", "哄睡", "关电视", "休息吧", "去睡觉")) {
            return AppAction.GoSleepDiary
        }

        // 4. 确认当前站位高亮 / 换一批（短确认词必须精确匹配，严防“天气真好呀”或“确认打开”误点卡片！）
        if (containsAny(text, "打开这个", "看这本", "选这个", "就选它", "要这个", "直接开始") ||
            text in setOf("好", "好呀", "好啊", "好啦", "好的", "可以", "可以呀", "要", "看", "打开")
        ) {
            return AppAction.SelectHighlighted
        }
        if (containsAny(text, "换一批", "换一本", "换一个", "换一题", "下一个", "换一张", "下一批", "别的书", "看看别的")) {
            return AppAction.SwitchBatch
        }

        // 5. 喂食与照顾团团
        val food = detectFood(text)
        if (food != null && containsAny(text, "喂", "吃", "给团团", "来个", "来条")) {
            return AppAction.OpenCare(tab = 0, feedFood = food)
        }
        if (containsAny(text, "洗澡", "洗泡泡澡", "搓泡泡", "挠痒", "挠挠痒", "梳毛", "刷牙打卡", "打卡", "好习惯")) {
            return AppAction.OpenCare(tab = 1)
        }
        if (containsAny(text, "贴纸", "换装", "穿衣服", "戴帽子", "皇冠", "照顾团团")) {
            return AppAction.OpenCare(tab = 2)
        }

        // 6. 体感运动、双语闪卡、数感逻辑、魔法画板与音乐节拍屋
        if (containsAny(text, "学数学", "数感", "逻辑", "玩数数", "摩比", "找规律", "找不同")) {
            return AppAction.OpenLogicMath
        }
        if (containsAny(text, "画画", "画板", "魔法画板", "涂鸦", "彩虹画", "画一幅")) {
            return AppAction.OpenMagicDraw
        }
        if (containsAny(text, "寻宝", "找东西", "玩寻宝", "客厅寻宝", "实物寻宝")) {
            return AppAction.OpenTreasureHunt
        }
        if (containsAny(text, "音乐", "敲鼓", "打鼓", "节拍屋", "弹琴", "音乐会")) {
            return AppAction.OpenRhythmBand
        }
        if (containsAny(text, "闪卡", "认卡片", "学单词", "双语卡", "听音找", "点读卡")) {
            val theme = detectSportTheme(text)
            val quiz = containsAny(text, "找一找", "听音找", "考一考", "猜一猜")
            return AppAction.OpenFlashcards(theme = theme, quizMode = quiz)
        }
        if (containsAny(text, "模仿秀", "模仿", "做体操", "动物体操", "学动物", "小体操", "长颈鹿")) {
            return AppAction.StartPoseMimicGame
        }
        if (containsAny(text, "木头人", "红绿灯", "冻住")) {
            return AppAction.StartRedLightGame
        }
        if (containsAny(text, "双人玩", "一起拍", "爷爷奶奶一起", "爸爸一起")) {
            return AppAction.StartPopGame(twoPlayer = true)
        }
        if (containsAny(text, "拍泡泡", "戳泡泡", "拍拍乐", "拍拍了", "玩泡泡", "玩气球", "动一动", "做运动", "玩游戏")) {
            val theme = detectSportTheme(text)
            return AppAction.StartPopGame(theme = theme)
        }
        val themeOnly = detectSportTheme(text)
        val isDrawColorSwitch = themeOnly == "colors" && containsAny(text, "换颜色", "换个颜色", "换一种颜色", "换画笔", "换笔")
        if (themeOnly != null && !isDrawColorSwitch && containsAny(text, "换", "玩", "认", "看")) {
            return AppAction.StartPopGame(theme = themeOnly)
        }

        // 6.5 V19.0/V22.0 护眼磨耳朵熏听台（纯音频零伤眼，支持 5 频道含「圆圆最爱」全语音直达）
        if (containsAny(
                text,
                "磨耳朵", "熏听", "熏听台", "听儿歌", "放儿歌", "英文儿歌",
                "声律启蒙", "声律国学", "三字经", "纯听", "纯音频", "听音频",
                "睡前熏听", "睡前故事", "睡前听", "护眼听", "绘本磨耳朵",
                "最爱频道", "圆圆最爱", "打开最爱", "我的最爱", "收藏频道", "听最爱", "我的收藏"
            )
        ) {
            val ch = when {
                containsAny(text, "最爱", "收藏") -> "favorites"
                containsAny(text, "声律", "三字经", "国学", "凯叔") -> "classics"
                containsAny(text, "儿歌", "听歌", "律动", "jojo") -> "songs"
                containsAny(text, "英文", "海尼曼", "牛津", "绘本") -> "english_books"
                containsAny(text, "睡前", "故事", "火火兔") -> "stories"
                else -> null
            }
            return AppAction.OpenAudioListen(channel = ch)
        }

        // 6.6 V21.0 交互引导与全场景帮助指南（任意页面随时说「怎么玩 / 帮助 / 新手引导」）
        if (containsAny(text, "新手引导", "入门引导", "教我怎么玩", "重新引导", "重播引导")) {
            return AppAction.ShowHelpGuide(replayOnboarding = true)
        }
        if (containsAny(text, "怎么玩", "玩法", "使用指南", "语音指南", "帮助", "提示一下", "有什么指令", "我能说什么", "不会用")) {
            return AppAction.ShowHelpGuide(replayOnboarding = false)
        }

        // 7. V17.0 AI 今日课表 & 专属编故事
        if (containsAny(text, "今天学什么", "今日课表", "课表", "学什么", "ai课表", "AI课表", "今日课程", "学习计划", "本周计划", "周计划", "学习路线")) {
            return AppAction.OpenAiCurriculum
        }
        if (containsAny(text, "讲个故事", "编个故事", "小故事") ||
            (containsAny(text, "讲个", "编个", "讲一个", "编一个") && text.contains("故事"))
        ) {
            return AppAction.OpenQuestion(rawText.trim())
        }
        if (containsAny(text, "一起玩", "今日陪伴", "今日旅程", "小旅程", "开始玩")) {
            return AppAction.StartDailyJourney
        }

        // 8. 优先匹配通用书架与热门系列直呼（「打开绘本馆 / 打开海尼曼 / 打开牛津树」）
        if (containsAny(text, "听故事", "看绘本", "会本", "看书", "绘本馆", "副本馆", "故事书", "讲故事")) {
            return AppAction.OpenBookShelf
        }
        if (containsAny(text, "海尼曼", "牛津树", "raz", "wowenglish")) {
            val seriesKey = when {
                text.contains("海尼曼") -> "海尼曼"
                text.contains("牛津树") -> "牛津树"
                text.contains("raz") -> "raz"
                else -> "wow"
            }
            val matched = if (availableBookTitles.isNotEmpty()) bestMatchBookTitle(seriesKey, availableBookTitles) else null
            return AppAction.OpenBookByQuery(matched ?: seriesKey)
        }

        // 9. 精准模糊点书（直接喊 NAS 里的书名，如 "我要看小熊刷牙" / "看恐龙"）
        val cleanedQuery = text
            .replace(Regex("^(我要看|我想看|给我看|打开|听|看|讲|读|换一本)"), "")
            .replace(Regex("(的故事|绘本|这本书|书)$"), "")
            .trim()
        if (cleanedQuery.length >= 2 && availableBookTitles.isNotEmpty()) {
            val matched = bestMatchBookTitle(cleanedQuery, availableBookTitles)
            if (matched != null) {
                return AppAction.OpenBookByQuery(matched)
            }
        }

        // 10. 开放式儿童提问（及 V16.0 自然口语全兜底：激活倾听/连续对话时不静默丢弃正常说话！）
        if (text.length >= 4 && containsAny(text, "为什么", "是什么", "怎么", "哪里", "多少", "吃什么", "是谁", "会吗")) {
            return AppAction.OpenQuestion(rawText.trim())
        }
        if (allowConversationalFallback && text.length >= 2) {
            return AppAction.OpenQuestion(rawText.trim())
        }

        return null
    }

    fun bestMatchBookTitle(query: String, titles: List<String>): String? {
        val q = normalize(query)
        if (q.length < 2) return null
        var bestTitle: String? = null
        var bestScore = 0f
        for (title in titles) {
            val normTitle = normalize(title)
            if (normTitle.contains(q)) {
                val score = 1.0f + (q.length.toFloat() / normTitle.length.coerceAtLeast(1))
                if (score > bestScore) {
                    bestScore = score
                    bestTitle = title
                }
                continue
            }
            val commonChars = q.count { ch -> normTitle.contains(ch) }
            val ratio = commonChars.toFloat() / q.length
            if (ratio >= 0.65f && commonChars >= 2 && ratio > bestScore) {
                bestScore = ratio
                bestTitle = title
            }
        }
        return bestTitle
    }

    private fun detectFood(text: String): FoodItem? = when {
        containsAny(text, "小鱼", "鱼") -> FoodItem.FISH
        containsAny(text, "牛奶", "喝奶", "奶") -> FoodItem.MILK
        containsAny(text, "苹果") -> FoodItem.APPLE
        containsAny(text, "胡萝卜", "萝卜") -> FoodItem.CARROT
        containsAny(text, "饼干", "小饼干") -> FoodItem.COOKIE
        containsAny(text, "饭团", "米饭") -> FoodItem.ONIGIRI
        else -> null
    }

    private fun detectSportTheme(text: String): String? = when {
        containsAny(text, "动物", "小动物", "恐龙", "大象", "小猫") -> "animals"
        containsAny(text, "水果", "蔬菜", "苹果", "香蕉", "西瓜") -> "fruits"
        containsAny(text, "车", "交通", "飞机", "火车", "挖掘机") -> "vehicles"
        containsAny(text, "颜色", "气球", "红色", "蓝色") -> "colors"
        containsAny(text, "数字", "数数", "一二三") -> "numbers"
        else -> null
    }

    private fun extractSelectIndex(text: String): Int? {
        if (containsAny(text, "最后一个", "最后一本")) return -1
        // V34.0 严防豆包/SenseVoice ITN 把「讲1个故事 / 换1个 / 看1本绘本」劫持为 SelectIndex(1)！
        val explicitOrdinal = Regex("第([1-9])(?:个|本|张|项|排|集)?").find(text)
        if (explicitOrdinal != null) return explicitOrdinal.groupValues[1].toIntOrNull()
        val bareSelect = Regex("^(?:选|点|打开)?([1-9])(?:个|本|张|项)?$").find(text)
        if (bareSelect != null) return bareSelect.groupValues[1].toIntOrNull()
        val cnMap = mapOf(
            "一" to 1, "二" to 2, "两" to 2, "三" to 3, "四" to 4,
            "五" to 5, "六" to 6, "七" to 7, "八" to 8, "九" to 9
        )
        val cnMatch = Regex("第([一二两三四五六七八九])(?:个|本|张|项)?").find(text)
        if (cnMatch != null) return cnMap[cnMatch.groupValues[1]]
        val shortCn = Regex("^(?:选|点|打开)?([一二两三四五六七八九])(?:个|本|张)$").find(text)
        if (shortCn != null) return cnMap[shortCn.groupValues[1]]
        return null
    }

    private fun extractPageNumber(text: String): Int? {
        val digitMatch = Regex("第?(\\d{1,2})页").find(text)
        if (digitMatch != null) return digitMatch.groupValues[1].toIntOrNull()
        val cnMap = mapOf(
            "一" to 1, "二" to 2, "两" to 2, "三" to 3, "四" to 4, "五" to 5,
            "六" to 6, "七" to 7, "八" to 8, "九" to 9, "十" to 10
        )
        val cnMatch = Regex("第([一二两三四五六七八九十])页").find(text)
        if (cnMatch != null) return cnMap[cnMatch.groupValues[1]]
        return null
    }

    private fun normalize(raw: String): String {
        return raw.lowercase()
            .replace(Regex("[\\s，。！？,.!?~～、：:\"'（）()《》]"), "")
            .replace("你好团团", "")
            .replace("团团出来", "")
            .replace("团团在吗", "")
            .replace("小团团", "")
            .replace("团团团团", "")
            .replace("团团", "")
            .replace("圆圆", "")
            // V18.0 客厅远场中文常见同音词自动纠偏（大幅抬升 3 岁童声与老人远场识别命中率）
            .replace("海尼漫", "海尼曼").replace("海宁漫", "海尼曼").replace("海宁浪", "海尼曼").replace("海泥曼", "海尼曼")
            .replace("汇本馆", "绘本馆").replace("会本馆", "绘本馆").replace("费本管", "绘本馆").replace("副本馆", "绘本馆")
            .replace("回书屋", "回树屋").replace("回树木", "回树屋").replace("回书务", "回树屋")
            .replace("出泡泡", "戳泡泡").replace("触泡泡", "戳泡泡").replace("抽泡泡", "戳泡泡")
            .replace("牛金树", "牛津树").replace("牛筋树", "牛津树")
            .replace("魔比", "摩比").replace("某比", "摩比").replace("摸比", "摩比").replace("摩笔", "摩比")
            .replace("下一刻", "下一课").replace("下一侧", "下一课")
            .replace("开始上色", "开始上课").replace("开始上册", "开始上课").replace("开始上科", "开始上课")
            .replace("地一个", "第一个").replace("地二个", "第二个").replace("地三个", "第三个")
            .replace("闪闪卡", "闪卡").replace("三卡", "闪卡")
            .replace("魔耳朵", "磨耳朵").replace("摸耳朵", "磨耳朵")
            .replace("寻听", "熏听").replace("训听", "熏听").replace("轩听", "熏听").replace("声律起蒙", "声律启蒙")
            .replace("新听台", "熏听台").replace("星星台", "熏听台").replace("星听台", "熏听台")
            .replace("熏香台", "熏听台").replace("轩听台", "熏听台").replace("宣听台", "熏听台").replace("玄听台", "熏听台")
            .trim()
    }

    private fun containsAny(text: String, vararg keys: String): Boolean =
        keys.any { text.contains(it) }
}
