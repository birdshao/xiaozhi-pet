package com.family.tuantuantv.ui

/**
 * V21.0 全应用 15 屏场景化交互引导与语音提示知识库（纯 Kotlin，100% 单元测试）：
 * - 为每个页面精准匹配「此刻最顺口的 4 句语音口令」、「👶 宝宝怎么玩」、「👴👵 爷爷奶奶陪读锦囊」与遥控器兜底按键；
 * - 同时服务：顶部 GlobalVoiceHudBar 语境轻提示、识别未命中时的温柔引导、以及随时喊「怎么玩」呼出的双标签指南卡！
 */
data class ScreenGuideSpec(
    val screenKey: String,
    val screenTitle: String,
    val quickVoiceChips: List<String>,
    val toddlerCue: String,
    val elderTip: String,
    val remoteKeysHint: String,
    val idleNudge: String
)

object InteractionGuideCatalog {

    private val SPECS: Map<String, ScreenGuideSpec> = listOf(
        ScreenGuideSpec(
            screenKey = "TreehouseActivity",
            screenTitle = "🏠 团团树屋首页",
            quickVoiceChips = listOf("开始上课", "磨耳朵", "打开绘本馆", "学习计划"),
            toddlerCue = "对着电视大声说「开始上课」或「我要听儿歌」，团团马上带你出发！",
            elderTip = "无需找遥控器！人走到电视前自动唤醒豆包在线识别，离开 18 秒自动休眠省额度；喊「你好团团」0 成本随时可聊。",
            remoteKeysHint = "方向键切卡片 · 确认键打开 · 顶栏「玩法」随时看指南",
            idleNudge = "试试说「开始上课」「磨耳朵」或「打开海尼曼」"
        ),
        ScreenGuideSpec(
            screenKey = "AiCurriculumActivity",
            screenTitle = "✨ AI 今日成长课表",
            quickVoiceChips = listOf("开始上课", "第一个", "第二个", "回首页"),
            toddlerCue = "说「开始上课」跟着团团一课接一课通关，每完成一课都有小星星奖励！",
            elderTip = "右上角可一键切换「轻松 15 分 / 标准 25 分 / 畅学 35 分」；每张课卡里都写好了爷爷奶奶陪读小锦囊。",
            remoteKeysHint = "左右键挑课程 · 确认键单课启动 · 返回键回树屋",
            idleNudge = "试试说「开始上课」「第一个」或「回首页」"
        ),
        ScreenGuideSpec(
            screenKey = "BookShelfActivity",
            screenTitle = "📖 圆圆绘本馆（3岁精选）",
            quickVoiceChips = listOf("打开海尼曼", "第一个", "换一批", "回首页"),
            toddlerCue = "想看哪一套书直接喊名字，或者说「第一个 / 第二个」翻开它！",
            elderTip = "5~12 岁超龄与打印版已自动收纳进「未来成长库」；手机打开局域网管理台可随时全库搜书并置顶到第一行。",
            remoteKeysHint = "方向键选系列/绘本 · 确认键开读 · 返回键回上一级",
            idleNudge = "试试说「打开海尼曼」「第一个」或「换一批」"
        ),
        ScreenGuideSpec(
            screenKey = "BookReaderActivity",
            screenTitle = "📚 绘本与动画课堂",
            quickVoiceChips = listOf("下一页", "再读一遍", "暂停一下", "回书架"),
            toddlerCue = "看完绘本别急着走，团团还会出 1 个小问题，张嘴说一句就能摘智慧果！",
            elderTip = "领学模式下开课前 5 秒会展示陪读引导语，底部也有大字陪读字幕；离屏幕太近时 AI 护眼会自动温柔暂停。",
            remoteKeysHint = "左右键翻页 · 确认键暂停/继续 · 返回键回书架",
            idleNudge = "试试说「下一页」「暂停一下」或「回书架」"
        ),
        ScreenGuideSpec(
            screenKey = "AudioListenActivity",
            screenTitle = "🎧 护眼磨耳朵熏听台",
            quickVoiceChips = listOf("我要听儿歌", "听声律启蒙", "熄屏纯听", "下一首歌"),
            toddlerCue = "吃饭、玩积木或睡前都可以听！说「听儿歌」「听声律启蒙」或「下一首歌」随时换！",
            elderTip = "纯音轨播放零伤眼、不计入看剧时长；点右上角或说「熄屏纯听」可降低 85% 屏幕发光，支持 15/30/45 分定时哄睡。",
            remoteKeysHint = "底部 4 频道自由切换 · 任意键从熄屏唤醒 · 返回键回树屋",
            idleNudge = "试试说「下一首歌」「听声律启蒙」或「熄屏纯听」"
        ),
        ScreenGuideSpec(
            screenKey = "FlashcardActivity",
            screenTitle = "🃏 双语百科闪卡",
            quickVoiceChips = listOf("再读一遍", "第一个", "下一张", "回首页"),
            toddlerCue = "听团团读完中英文大声跟读一遍！听音找一找模式直接喊「第一个 / 第二个 / 第三个」或读出词名就行！",
            elderTip = "3 岁启蒙重在敢开口，不必纠结发音标准；鼓励宝宝边指图边跟团团大声念。",
            remoteKeysHint = "左右键切卡 · 确认键重读 · 返回键回首页",
            idleNudge = "试试说「第一个」「再读一遍」或「下一张」"
        ),
        ScreenGuideSpec(
            screenKey = "LogicMathActivity",
            screenTitle = "🔢 蒙氏数感与逻辑屋",
            quickVoiceChips = listOf("第一个", "第二个", "第三个", "回首页"),
            toddlerCue = "伸出小手指屏幕数一数，大声说出「第一个 / 第二个」或直接报数字答案！",
            elderTip = "答错零扣分，团团会温柔引导再数一次；建议等 3 秒留给宝宝独立观察思考的空间。",
            remoteKeysHint = "左右键选答案 · 确认键提交 · 返回键回首页",
            idleNudge = "试试说「第一个」「第二个」或直接说出数字"
        ),
        ScreenGuideSpec(
            screenKey = "SportHubActivity",
            screenTitle = "🤸 活力体感运动馆",
            quickVoiceChips = listOf("拍泡泡", "模仿秀", "木头人", "打开音乐"),
            toddlerCue = "站到离电视约 2 米的空地上，喊想玩的游戏名字就能全身动起来！",
            elderTip = "仅进入运动与音乐屋时才开启全身骨骼识别，支持 95cm 小朋友身高自适应，大人也可一起亲子双人玩。",
            remoteKeysHint = "左右键选游戏 · 确认键开玩 · 返回键回树屋",
            idleNudge = "试试说「拍泡泡」「模仿秀」或「木头人」"
        ),
        ScreenGuideSpec(
            screenKey = "PopGameActivity",
            screenTitle = "🫧 百科拍拍乐",
            quickVoiceChips = listOf("换水果", "换动物", "暂停一下", "回首页"),
            toddlerCue = "站到 2 米安全区，伸出双手拍破飘来的双语词卡泡泡，拍中金色泡泡有惊喜！",
            elderTip = "提醒宝宝保持约 2 米安全距离，拍中后大人可以顺口复读一下英文单词加深记忆。",
            remoteKeysHint = "挥手拍泡泡 · 说「暂停一下 / 回首页」随时退场",
            idleNudge = "举起双手拍泡泡 · 说「回首页」退出"
        ),
        ScreenGuideSpec(
            screenKey = "PoseMimicGameActivity",
            screenTitle = "🦒 动物模仿秀",
            quickVoiceChips = listOf("下一个", "暂停一下", "学习计划", "回首页"),
            toddlerCue = "跟着大屏幕和小猫团团一起伸长脖子学长颈鹿、张开手臂学小飞机！",
            elderTip = "大人在旁边一起夸张示范动作，3 岁宝宝模仿兴致会瞬间翻倍！",
            remoteKeysHint = "全身模仿动作 · 说「回首页」随时返回",
            idleNudge = "学屏幕里的动物动作 · 说「回首页」退出"
        ),
        ScreenGuideSpec(
            screenKey = "RedLightGameActivity",
            screenTitle = "🚦 123 木头人",
            quickVoiceChips = listOf("暂停一下", "学习计划", "回首页", "怎么玩"),
            toddlerCue = "绿灯亮了开心跑跳，红灯一亮马上定格像小雕塑一动不动！",
            elderTip = "这是 3 岁前额叶自控力的黄金游戏，红灯定格时可以和宝宝比比谁坚持得更稳！",
            remoteKeysHint = "绿灯动、红灯定 · 说「回首页」退出",
            idleNudge = "绿灯跑跳、红灯定格 · 说「回首页」退出"
        ),
        ScreenGuideSpec(
            screenKey = "RhythmBandActivity",
            screenTitle = "🎵 团团音乐节拍屋",
            quickVoiceChips = listOf("打开画板", "学习计划", "回首页", "怎么玩"),
            toddlerCue = "左右手隔空敲击发光乐器，怎么拍都是好听的五声音阶小旋律！",
            elderTip = "可以和宝宝一左一右轮流拍打不同乐器，一起打 1-2-3-4 拍子培养乐感。",
            remoteKeysHint = "挥手敲乐器 · 说「回首页」退出",
            idleNudge = "挥动小手敲乐器 · 说「回首页」退出"
        ),
        ScreenGuideSpec(
            screenKey = "MagicDrawActivity",
            screenTitle = "🎨 隔空彩虹魔法画板",
            quickVoiceChips = listOf("换颜色", "清空画板", "回首页", "怎么玩"),
            toddlerCue = "举起小手在空中挥动画出彩虹线条和星星，画完团团还会夸奖你的大作！",
            elderTip = "画作会自动保存到家庭成长相册，手机管理台可以随时下载珍藏。",
            remoteKeysHint = "挥手隔空作画 · 按钮清空/保存 · 返回键回树屋",
            idleNudge = "挥手画彩虹 · 说「回首页」退出"
        ),
        ScreenGuideSpec(
            screenKey = "CareActivity",
            screenTitle = "🐱 照顾小猫团团",
            quickVoiceChips = listOf("喂小鱼", "洗泡泡澡", "刷牙打卡", "回首页"),
            toddlerCue = "给团团喂小鱼、喝牛奶、搓泡泡澡，和团团一起打卡好习惯赢贴纸！",
            elderTip = "直接说食物名或「第一个 / 第二个」就能喂食，照顾小猫的过程能自然培养宝宝同理心与自理习惯。",
            remoteKeysHint = "左右键选食物/互动 · 确认键执行 · 返回键回树屋",
            idleNudge = "试试说「喂小鱼」「洗泡泡澡」或「刷牙打卡」"
        ),
        ScreenGuideSpec(
            screenKey = "BedtimeDiaryActivity",
            screenTitle = "🌙 今日成长晚安日记",
            quickVoiceChips = listOf("磨耳朵", "回首页", "学习计划", "怎么玩"),
            toddlerCue = "看看今天一共拿了多少颗小星星和智慧果，和团团挥挥手说晚安吧！",
            elderTip = "如果宝宝还想安静听会儿睡前故事或声律启蒙，直接说「磨耳朵」即可进入熄屏纯听模式。",
            remoteKeysHint = "确认键回树屋或休息 · 说「磨耳朵」听睡前音频",
            idleNudge = "试试说「磨耳朵」或「回首页」"
        )
    ).associateBy { it.screenKey }

    fun forScreen(screenName: String?): ScreenGuideSpec {
        val key = screenName?.trim().orEmpty()
        return SPECS[key] ?: SPECS["TreehouseActivity"]!!
    }

    fun allGlobalVoiceSections(): List<Pair<String, List<String>>> = listOf(
        "🎓 一键上课与课表" to listOf("开始上课", "学习计划", "下一课", "第一个 / 第二个"),
        "🎧 护眼磨耳朵熏听" to listOf("磨耳朵", "我要听儿歌", "听声律启蒙", "熄屏纯听 / 下一首歌"),
        "📖 绘本与互动游戏" to listOf("打开绘本馆", "打开海尼曼", "拍泡泡 / 模仿秀", "学数学 / 看闪卡"),
        "🐱 照顾团团与播控" to listOf("喂小鱼 / 洗泡泡澡", "你好团团，为什么…", "暂停一下 / 声音大点", "回首页 / 怎么玩")
    )
}
