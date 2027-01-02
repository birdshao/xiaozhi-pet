package com.family.tuantuantv

import com.family.tuantuantv.core.AppAction
import com.family.tuantuantv.core.FoodItem
import com.family.tuantuantv.library.BookAudioMode
import com.family.tuantuantv.library.BookMediaType
import com.family.tuantuantv.library.BookPairingRules
import com.family.tuantuantv.library.BookSourceType
import com.family.tuantuantv.library.EncyclopediaCard
import com.family.tuantuantv.library.FlashcardQuizEngine
import com.family.tuantuantv.library.NaturalOrderComparator
import com.family.tuantuantv.library.RawFileEntry
import com.family.tuantuantv.voice.VoiceIntentParser
import com.family.tuantuantv.voice.VoiceOrchestrator
import com.family.tuantuantv.voice.VoicePriority
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VoiceAndLibraryTest {

    @Test
    fun toddlerFuzzyVoiceCommandsAndBookMatching() {
        val books = listOf("01_小熊爱刷牙_有声版", "恐龙的世界", "好饿的毛毛虫")

        assertEquals(AppAction.NextPage, VoiceIntentParser.parse("你好团团下一夜", books, true))
        assertEquals(AppAction.GotoPage(5), VoiceIntentParser.parse("翻到第5页", books, true))
        assertEquals(AppAction.StartRedLightGame, VoiceIntentParser.parse("玩一二三木头人", books, false))
        assertEquals(AppAction.OpenCare(0, FoodItem.FISH), VoiceIntentParser.parse("团团喂小鱼", books, false))
        assertEquals(
            AppAction.OpenBookByQuery("01_小熊爱刷牙_有声版"),
            VoiceIntentParser.parse("我要看小熊刷牙", books, false)
        )
        val pop = VoiceIntentParser.parse("拍拍了水果", books, false)
        assertEquals(AppAction.StartPopGame(theme = "fruits"), pop)

        val openQ = VoiceIntentParser.parse("为什么天空是蓝色的", books, false)
        assertTrue(openQ is AppAction.OpenQuestion)
    }

    @Test
    fun naturalSortAndPerPageAudioPairing() {
        val names = listOf("10.jpg", "2.jpg", "1.jpg")
        assertEquals(listOf("1.jpg", "2.jpg", "10.jpg"), names.sortedWith(NaturalOrderComparator))

        val entries = listOf(
            RawFileEntry("10.jpg", "nas/b/10.jpg", false),
            RawFileEntry("2.jpg", "nas/b/2.jpg", false),
            RawFileEntry("1.jpg", "nas/b/1.jpg", false),
            RawFileEntry("1.mp3", "nas/b/1.mp3", false),
            RawFileEntry("2.mp3", "nas/b/2.mp3", false),
            RawFileEntry("10.mp3", "nas/b/10.mp3", false)
        )
        val parsed = BookPairingRules.parseDirectory("森林音乐会", "动物", BookSourceType.SMB, entries)
        assertEquals(1, parsed.size)
        val book = parsed.first()
        assertEquals(BookMediaType.IMAGE_FOLDER, book.mediaType)
        assertEquals(BookAudioMode.PER_PAGE, book.audioMode)
        assertEquals("nas/b/2.jpg", book.pages[1].imagePath)
        assertEquals("nas/b/2.mp3", book.pages[1].audioPath)
    }

    @Test
    fun pdfWithSameNameSingleTrackAudioPairing() {
        val entries = listOf(
            RawFileEntry("好饿的毛毛虫.pdf", "nas/好饿的毛毛虫.pdf", false),
            RawFileEntry("好饿的毛毛虫.mp3", "nas/好饿的毛毛虫.mp3", false)
        )
        val parsed = BookPairingRules.parseDirectory("绘本", "经典", BookSourceType.SMB, entries)
        assertEquals(1, parsed.size)
        assertEquals(BookMediaType.PDF, parsed[0].mediaType)
        assertEquals(BookAudioMode.SINGLE_TRACK, parsed[0].audioMode)
        assertEquals("nas/好饿的毛毛虫.mp3", parsed[0].singleAudioPath)
    }

    @Test
    fun v2CleanTitlesAndSubCategories() {
        assertEquals(
            "At The Market",
            BookPairingRules.cleanDisplayTitle("1--海尼曼 GK 第一阶 70节_1. At The Market")
        )
        assertEquals("Dad", BookPairingRules.cleanDisplayTitle("5. Dad"))
        assertEquals("Nests", BookPairingRules.cleanDisplayTitle("20、Nests"))
        assertEquals("Pond food", BookPairingRules.cleanDisplayTitle("31、Pond food"))
        assertEquals("123 木头人", BookPairingRules.cleanDisplayTitle("123 木头人"))
        assertEquals("Raz", BookPairingRules.cleanSeriesName("Raz(34.7Gb)"))
        assertEquals("牛津树精讲绘本", BookPairingRules.cleanSeriesName("牛津树精讲课程-三位老师"))

        val entries = listOf(RawFileEntry("01.pdf", "nas/海尼曼/GK/01.pdf", false))
        val parsed = BookPairingRules.parseDirectory("GK", "海尼曼全版本", BookSourceType.SMB, entries, subCategory = "GK")
        assertEquals("GK", parsed.first().subCategory)

        // V4.0 家长手册/目录智能过滤与新增语音指令
        assertTrue(BookPairingRules.isParentGuideTitle("海尼曼GK级家长手册"))
        assertTrue(BookPairingRules.isParentGuideTitle("牛津树点读包使用说明"))
        assertFalse(BookPairingRules.isParentGuideTitle("1. At The Market"))
        assertEquals(AppAction.NextPage, VoiceIntentParser.parse("团团出来下一集", emptyList(), true))
        assertEquals(AppAction.PrevPage, VoiceIntentParser.parse("上一集", emptyList(), true))
        assertEquals(AppAction.OpenBookShelf, VoiceIntentParser.parse("回书架", emptyList(), true))
        assertEquals(AppAction.VolumeDelta(+2), VoiceIntentParser.parse("声音大点", emptyList(), false))
        assertEquals(AppAction.StartPoseMimicGame, VoiceIntentParser.parse("玩动物模仿秀", emptyList(), false))
        assertEquals(AppAction.StartPoseMimicGame, VoiceIntentParser.parse("团团做体操", emptyList(), false))
    }

    @Test
    fun voiceOrchestratorPriorityCooldownAndOncePerSession() {
        var now = 1000L
        val played = mutableListOf<Int>()
        var finishCurrent: (() -> Unit)? = null

        val orch = VoiceOrchestrator(
            speakAction = { resId, onDone ->
                played.add(resId)
                finishCurrent = onDone
            },
            clockMs = { now }
        )

        // 1. 正在播报高优 INTERACTIVE 时，低优 AMBIENT_HINT 静默让位，绝不打断！
        assertTrue(orch.speak(101, VoicePriority.INTERACTIVE))
        assertFalse(orch.speak(201, VoicePriority.AMBIENT_HINT, cooldownKey = "hand_teach", oncePerSession = true))
        assertEquals(listOf(101), played)

        // 2. 最高优 URGENT（护眼提醒）立刻抢占正在播报的 INTERACTIVE
        assertTrue(orch.speak(999, VoicePriority.URGENT))
        assertEquals(listOf(101, 999), played)
        finishCurrent?.invoke()

        // 3. oncePerSession 教学锁：首次成功播报，同一会话内再次请求直接静默
        assertTrue(orch.speak(201, VoicePriority.AMBIENT_HINT, cooldownKey = "hand_teach", oncePerSession = true))
        finishCurrent?.invoke()
        assertFalse(orch.speak(201, VoicePriority.AMBIENT_HINT, cooldownKey = "hand_teach", oncePerSession = true))

        // 4. 同 key 冷却锁：4 秒冷却内不重复唠叨，超过 4 秒后恢复
        assertTrue(orch.speak(301, VoicePriority.GAME_CUE, cooldownKey = "wiggle", cooldownMs = 4000L))
        finishCurrent?.invoke()
        now += 2000L
        assertFalse(orch.speak(301, VoicePriority.GAME_CUE, cooldownKey = "wiggle", cooldownMs = 4000L))
        now += 2500L
        assertTrue(orch.speak(301, VoicePriority.GAME_CUE, cooldownKey = "wiggle", cooldownMs = 4000L))
    }

    @Test
    fun flashcardQuizEngineAndVoiceIntents() {
        val pool = listOf(
            EncyclopediaCard("cat", "animals", "小猫", "Cat"),
            EncyclopediaCard("dog", "animals", "小狗", "Dog"),
            EncyclopediaCard("duck", "animals", "小鸭", "Duck"),
            EncyclopediaCard("panda", "animals", "熊猫", "Panda")
        )
        val quiz = FlashcardQuizEngine(pool, kotlin.random.Random(42))
        var prevTargetId: String? = null
        repeat(8) {
            val round = quiz.nextRound()!!
            assertEquals(3, round.options.size)
            assertEquals(3, round.options.map { it.id }.toSet().size)
            assertTrue(round.options.any { it.id == round.target.id })
            if (prevTargetId != null) {
                assertTrue(round.target.id != prevTargetId)
            }
            prevTargetId = round.target.id

            val wrong = round.options.first { it.id != round.target.id }
            val scoreBefore = quiz.score
            assertFalse(quiz.checkAnswer(round, wrong))
            assertEquals(scoreBefore, quiz.score) // 零惩罚
            assertTrue(quiz.checkAnswer(round, round.target))
            assertEquals(scoreBefore + 1, quiz.score)
        }

        assertEquals(AppAction.OpenFlashcards(null, false), VoiceIntentParser.parse("看闪卡", emptyList(), false))
        assertEquals(AppAction.OpenFlashcards("animals", true), VoiceIntentParser.parse("听音找动物", emptyList(), false))
        assertEquals(AppAction.OpenFlashcards("fruits", false), VoiceIntentParser.parse("认卡片水果", emptyList(), false))
    }

    @Test
    fun skipsBaiduNetdiskDownloadingAndZeroBytePlaceholders() {
        val entries = listOf(
            RawFileEntry("01_downloading.pdf", "nas/01_downloading.pdf", false, 50_000L),
            RawFileEntry("01_downloading.pdf.baiduyun.p.downloading", "nas/01_downloading.pdf.baiduyun.p.downloading", false, 12_000L),
            RawFileEntry("02_empty_placeholder.mp4", "nas/02_empty_placeholder.mp4", false, 0L),
            RawFileEntry("03_ready_book.pdf", "nas/03_ready_book.pdf", false, 2_400_000L),
            RawFileEntry("03_ready_book.mp3", "nas/03_ready_book.mp3", false, 850_000L)
        )
        val parsed = BookPairingRules.parseDirectory("海尼曼GK", "海尼曼全版本", BookSourceType.SMB, entries)
        assertEquals(1, parsed.size)
        assertEquals("03_ready_book", parsed.first().title)
        assertEquals(BookAudioMode.SINGLE_TRACK, parsed.first().audioMode)
    }

    @Test
    fun v16RemoteFreeSelectIndexNavigateBackAndConversationalFallback() {
        assertEquals(AppAction.NavigateBack, VoiceIntentParser.parse("返回", emptyList(), false))
        assertEquals(AppAction.NavigateBack, VoiceIntentParser.parse("上一级", emptyList(), true))
        assertEquals(AppAction.GoTreehouse, VoiceIntentParser.parse("回首页", emptyList(), true))

        assertEquals(AppAction.SelectIndex(1), VoiceIntentParser.parse("第一个", emptyList(), false))
        assertEquals(AppAction.SelectIndex(2), VoiceIntentParser.parse("打开第2个", emptyList(), false))
        assertEquals(AppAction.SelectIndex(3), VoiceIntentParser.parse("看第三本", emptyList(), false))
        assertEquals(AppAction.SelectIndex(2), VoiceIntentParser.parse("二个", emptyList(), false))
        assertEquals(AppAction.SelectIndex(-1), VoiceIntentParser.parse("最后一个", emptyList(), false))
        assertTrue(VoiceIntentParser.parse("讲个小恐龙的故事", emptyList(), false) is AppAction.OpenQuestion)

        // V16.2 「打开绘本馆」必须直进书架，不被含“绘本”二字的单本书截胡
        assertEquals(
            AppAction.OpenBookShelf,
            VoiceIntentParser.parse("打开绘本馆", listOf("火火兔绘本故事合集", "小熊绘本"), false)
        )
        assertEquals(AppAction.OpenBookShelf, VoiceIntentParser.parse("打开副本馆", emptyList(), false))
        assertEquals(null, VoiceIntentParser.parse("确认打开", emptyList(), false))

        // 自然聊天兜底：无问号陈述句在首页 ASR（allowConversationalFallback=true）能自然接话，在纯指令模式返回 null
        assertEquals(null, VoiceIntentParser.parse("团团今天天气真好呀", emptyList(), false, allowConversationalFallback = false))
        val chatAct = VoiceIntentParser.parse("团团今天天气真好呀", emptyList(), false, allowConversationalFallback = true)
        assertTrue(chatAct is AppAction.OpenQuestion)
    }
}
