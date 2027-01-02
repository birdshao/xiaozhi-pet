package com.family.tuantuantv.ai

import com.family.tuantuantv.core.DayPhase
import com.family.tuantuantv.core.FoodItem
import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.core.Temperament
import com.family.tuantuantv.core.TuantuanState
import com.family.tuantuantv.library.BookItem
import java.time.LocalDate
import java.time.LocalTime

/**
 * V8.0 活体宠物人格、情节记忆与 3 岁童趣离线 AI 知识大脑：
 * - 100% 离线零延迟运转：即使断网也能精准回答 3 岁宝宝的「十万个为什么」、编专属小故事、做绘本亲子导读
 * - 结合团团亲密度、历史偏好食物、最近看过的绘本与多人同框视觉感知，让每句话都像活生生的小伙伴
 */
object AiPetBrain {

    fun affectionTitle(affection: Int): String = when {
        affection >= 75 -> "形影不离挚友"
        affection >= 45 -> "暖心好伙伴"
        affection >= 22 -> "亲密小玩伴"
        else -> "初见好朋友"
    }

    /** V33.1 清洗绘本展示名：去掉目录编号前缀（如 3--、01_）与集数噪声（如 70节_3.），保留干净易读的中英文书名 */
    fun sanitizeDisplayBookTitle(raw: String): String {
        var s = raw.trim()
        if (s.isEmpty()) return ""
        s = s.replace(Regex("^\\d+\\s*[-_.—]+\\s*"), "")
        s = s.replace(Regex("\\b\\d+\\s*[节讲集课期话]\\s*[-_.、]*\\s*\\d*\\.?\\s*"), " ")
        s = s.replace(Regex("_+"), " ")
        s = s.replace(Regex("\\s{2,}"), " ").trim()
        return s.ifBlank { raw.trim() }
    }

    /** 基于时间、亲密度、长期记忆与摄像头多人感知动态生成首页树屋问候 */
    fun buildDynamicGreeting(
        state: TuantuanState,
        multiPersonPresent: Boolean = false,
        time: LocalTime = LocalTime.now(),
        today: LocalDate = LocalDate.now()
    ): String {
        val name = state.childName
        val phase = RhythmEngine.dayPhaseOf(time)
        val fest = RhythmEngine.festivalNameOn(today, state.birthdayMonth, state.birthdayDay)
        if (fest != null) {
            return "喵呜～${fest}快乐呀，${name}！团团准备了今天的专属惊喜课程，一起拆开吧！"
        }
        if (multiPersonPresent && phase != DayPhase.NIGHT) {
            return "哇！团团看到有大人陪着${name}一起站在电视前啦，要不要玩一局双人拍拍乐或者一起读绘本呀？"
        }
        val timeHello = when (phase) {
            DayPhase.MORNING -> "早安呀，${name}！"
            DayPhase.DAY -> "嗨，${name}！"
            DayPhase.EVENING -> "傍晚好呀，${name}！"
            DayPhase.NIGHT -> "夜深啦，${name}～"
        }
        val todayLog = state.dailyLogs[today.toString()]
        if (todayLog != null && todayLog.booksRead.isNotEmpty() && phase != DayPhase.NIGHT) {
            val cleanTitle = sanitizeDisplayBookTitle(todayLog.booksRead.last())
            return "${timeHello}今天我们刚一起读了《$cleanTitle》，点「AI 今日课」看看下一节好玩什么吧！"
        }
        if (state.petAffection >= 45 && state.totalFeeds > 0 && phase != DayPhase.NIGHT) {
            val favFood = when (Temperament.fromCode(state.temperament)) {
                Temperament.CURIOUS -> FoodItem.APPLE.label
                Temperament.GENTLE -> FoodItem.MILK.label
                Temperament.LIVELY -> FoodItem.FISH.label
            }
            return "${timeHello}团团一直惦记着你喂的${favFood}呢！\n今天一起读绘本、做动物体操吧！"
        }
        return when (phase) {
            DayPhase.NIGHT -> "${timeHello}听完轻轻的晚安故事，团团陪你盖好小被子睡觉啦～"
            else -> "${timeHello}挥挥手唤出小猫爪，或者喊一声「你好团团，为什么下雨呀」都能跟我聊天哦！"
        }
    }

    /** 绘本翻开前的 AI 悬念导读（1 句话勾起 3 岁宝宝好奇心） */
    fun bookOpeningHook(book: BookItem, childName: String): String {
        val text = "${book.displayTitle} ${book.category} ${book.subCategory}".lowercase()
        return when {
            text.contains("market") || text.contains("shop") || text.contains("超市") || text.contains("市场") ->
                "哇！跟着团团去逛热闹的小市场吧，猜猜里面藏着什么好吃的？"
            text.contains("bear") || text.contains("小熊") ->
                "小熊宝宝来找${childName}玩啦！看看今天小熊学会了什么新本领～"
            text.contains("cat") || text.contains("猫") ->
                "喵呜！故事里有团团的小猫亲戚哦，${childName}帮我一起找找它！"
            text.contains("dog") || text.contains("狗") ->
                "汪汪！一只活泼的小狗跑来啦，看看它要去哪里探险呢？"
            text.contains("dinosaur") || text.contains("恐龙") ->
                "嗷呜～大恐龙登场啦！看看它是大个子还是小小个子呀？"
            text.contains("tooth") || text.contains("刷牙") ->
                "张开嘴巴啊——我们一起来看看怎么把小牙齿刷得亮晶晶！"
            text.contains("sleep") || text.contains("晚安") || text.contains("睡") ->
                "月亮婆婆出来啦，我们轻声翻开《${book.displayTitle}》准备进入甜甜梦乡吧～"
            text.contains("car") || text.contains("bus") || text.contains("车") || text.contains("火车") ->
                "嘀嘀——小汽车出发啦！${childName}系好安全带，一起看看路上遇见谁！"
            text.contains("海尼曼") || text.contains("牛津") || text.contains("raz") || text.contains("english") ->
                "竖起小耳朵，跟着团团听听《${book.displayTitle}》里好听的英语节奏吧！"
            else ->
                "翻开《${book.displayTitle}》啦！${childName}仔细看画面里藏着什么好玩的小秘密哦～"
        }
    }

    /** 绘本读完后的 AI 亲子延伸提问（帮爷爷奶奶自然引导宝宝开口表达） */
    fun bookReflectionPrompt(book: BookItem, childName: String): String {
        val text = "${book.displayTitle} ${book.category}".lowercase()
        return when {
            text.contains("market") || text.contains("水果") || text.contains("吃") ->
                "团团小提问：${childName}，刚才故事里你最想尝一口哪样好吃的呀？"
            text.contains("animal") || text.contains("动物") || text.contains("bear") || text.contains("熊") || text.contains("猫") || text.contains("狗") ->
                "团团小提问：${childName}，刚才的小动物会怎么叫呢？学给团团听听吧！"
            text.contains("车") || text.contains("car") || text.contains("bus") || text.contains("飞机") ->
                "团团小提问：${childName}，你最想坐故事里的哪一辆车去兜风呀？"
            text.contains("刷牙") || text.contains("洗手") || text.contains("睡觉") ->
                "团团小提问：${childName}真棒！今晚我们也要像故事里一样乖乖做好习惯哦！"
            else ->
                "团团小提问：${childName}，刚才《${book.displayTitle}》里你最喜欢哪一页呀？指给团团看吧！"
        }
    }

    /**
     * 3 岁童趣离线 AI 知识库 + 专属小故事生成器（0ms 秒回，永不冷场）
     */
    fun answerOffline(question: String, state: TuantuanState): String {
        val q = question.trim()
        val name = state.childName

        // 1. 专属编故事
        if (q.contains("讲个故事") || q.contains("编个故事") || q.contains("小故事") || q.contains("讲故事")) {
            val stories = listOf(
                "从前有只小橘猫叫团团，和${name}一起去森林摘草莓。小松鼠送了他们两颗闪闪星星，他们手牵手开心地回家啦！",
                "下雨天，团团撑着荷叶小伞去找${name}玩。路上遇见爱唱歌的小青蛙，大家一起踩水坑，咕呱咕呱笑不停！",
                "晚上月亮船飘过来，团团邀请${name}坐上云朵秋千，数完一二三四五颗星星，就盖着暖被子甜甜睡着啦！"
            )
            val idx = (state.totalVoiceChats + state.totalStars) % stories.size
            return stories[idx]
        }

        // 2. 3 岁十万个为什么高频自然/生活问答库
        val qaPairs = listOf(
            listOf("天空", "天", "蓝") to "太阳公公的光里有七种彩虹颜色，蓝色光最爱在空中跳舞，所以天空看起来蓝蓝的真漂亮！",
            listOf("下雨", "雨水", "云") to "小水滴们抱在一起变成胖胖的云朵，太重抱不住啦，就啪嗒啪嗒跳下来给花草洗澡啦！",
            listOf("彩虹") to "雨刚停、太阳一出来，阳光穿过空气里的小水珠，就变出红橙黄绿蓝靛紫的魔法彩虹桥！",
            listOf("月亮", "跟着") to "月亮婆婆住在好远好远的高空里，不管${name}走到哪里，她都能温柔地照着你，好像在跟着散步呢！",
            listOf("太阳", "晚上", "去哪") to "晚上地球轻轻转了个身，太阳公公去地球另一边叫小朋友起床啦，明早又会回来找${name}！",
            listOf("星星", "眨眼") to "星星的光穿过流动的空气风，就像透过水波看小灯笼一样，一闪一闪在跟${name}眨眼睛呢！",
            listOf("恐龙") to "恐龙在好久好久以前生活在地球上，后来天气变得好冷，它们藏进博物馆和绘本里等着${name}认识它们！",
            listOf("刷牙", "牙齿") to "吃过饭后小糖果会藏在牙缝里开派对，刷牙小卫士可以把它们统统赶跑，保护${name}的白白小牙！",
            listOf("洗手") to "小手到处摸摸探险，会粘上看不见的小细菌，搓出香香泡泡冲一冲，肚子就不会闹脾气啦！",
            listOf("睡觉", "长高") to "宝宝睡着的时候，身体里的生长小精灵才会偷偷开工，帮${name}的骨骼拉长长、变聪明哦！",
            listOf("蔬菜", "胡萝卜", "挑食") to "胡萝卜和青菜里有超多维生素魔法，吃了能让${name}的眼睛亮晶晶、跑得比小兔子还快！",
            listOf("小猫", "猫", "喵") to "喵呜～小猫团团最爱吃香喷喷的小鱼、喝暖牛奶，还最喜欢听${name}讲故事、摸摸小脑袋！",
            listOf("小狗", "狗", "汪") to "小狗的鼻子超级灵敏，摇尾巴是在说「我好喜欢你呀」，它们是人类最忠诚的好朋友！",
            listOf("大象", "鼻子") to "大象的长鼻子就像自带一根万能吸管，既能摘树上的大苹果，还能吸水给自己冲凉洗澡呢！",
            listOf("长颈鹿", "脖子") to "长颈鹿长着长长的脖子，轻轻一抬头就能吃到大树顶上最新鲜嫩绿的小叶子！",
            listOf("鱼", "水里", "呼吸") to "小鱼脸上长着神奇的鳃，像小扇子一样把水里的氧气过滤出来呼吸，所以能在水里自由游泳！",
            listOf("飞机", "飞") to "飞机张开宽宽的大翅膀，发动机呼呼往前推，风托着翅膀就把飞机稳稳送上蓝天啦！",
            listOf("汽车", "跑") to "汽车肚子里有强壮的发动机转呀转，带动四个圆圆的大轮子，就能载着${name}去郊游啦！",
            listOf("打雷", "闪电") to "云朵宝宝们在天上碰碰肩发出隆隆大鼓声，别怕哦，我们在屋里很安全，团团陪着${name}！",
            listOf("冬天", "下雪", "雪") to "冬天高空冷冰冰的，云朵里的小水滴冻成六角形小雪花，像白色羽毛一样飘落下来！",
            listOf("名字", "你是谁", "叫什么") to "喵呜～我是住在智慧屏和墨水屏里的小猫团团，是${name}的${affectionTitle(state.petAffection)}呀！",
            listOf("几岁", "多大") to "团团和${name}一起慢慢长大，现在已经陪你攒了 ${state.totalStars} 颗闪亮小星星啦！"
        )

        for ((keywords, reply) in qaPairs) {
            if (keywords.any { kw -> q.contains(kw, ignoreCase = true) }) {
                return reply
            }
        }

        // 3. 温暖启发式兜底（绝不生硬说“我不知道”）
        return "哇，${name}问了一个超厉害的问题「${q.take(18)}」！团团把它记在好奇小本本里了，待会儿我们可以一起在绘本里找答案，或者让爸爸妈妈在手机后台给团团连上 AI 大脑哦！"
    }
}
