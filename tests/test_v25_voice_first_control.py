"""V25 voice-first full-duplex & zero-button control contract tests."""
from pathlib import Path
import re
import unittest

from services.pet_learning import intent, policy
try:
    from services.pet_learning import open_chat
except ImportError:  # minimal Python env without httpx
    open_chat = None

ROOT = Path(__file__).resolve().parents[1]
ACTION_RE = re.compile(r"^[A-Z_]{1,15}$")


class V25VoiceFirstTests(unittest.TestCase):
    def test_all_96_actions_match_wire_contract(self):
        self.assertEqual(len(intent.ACTIONS), 96)
        for action in intent.ACTIONS:
            self.assertRegex(action, ACTION_RE, f"invalid wire action: {action}")
        if open_chat is not None:
            self.assertEqual(tuple(open_chat.LLM_ACTIONS), policy.LLM_ACTIONS)
        self.assertEqual(set(policy.LLM_ACTIONS), set(intent.ACTIONS))
        self.assertNotIn("SLEEP_REQUEST", policy.DEFAULT_LLM_ACTIONS)

        cc = (ROOT / "firmware/components/kid_app/src/voice_command.cc").read_text(encoding="utf-8")
        table = cc[cc.index("kRequestActions[] = {"):]
        table = table[:table.index("};")]
        fw_actions = set(re.findall(r'"([A-Z_]+)"', table))
        self.assertEqual(fw_actions, set(intent.ACTIONS))

    def test_zero_button_spoken_phrases_and_aliases(self):
        cases = {
            "下一个": "UI_NEXT",
            "下一首": "UI_NEXT",
            "上一项": "UI_PREV",
            "上一个": "UI_PREV",
            "读中文": "UI_CONFIRM",
            "翻面": "UI_CONFIRM",
            "选它": "UI_CONFIRM",
            "打开这本": "UI_CONFIRM",
            "返回上一级": "UI_BACK",
            "返回上级": "UI_BACK",
            "再读一遍": "UI_REPEAT",
            "第一个": "PICK_ONE",
            "左边那个": "PICK_ONE",
            "第一哥": "PICK_ONE",
            "第一单元": "PICK_ONE",
            "第二个": "PICK_TWO",
            "中间那个": "PICK_TWO",
            "第三个": "PICK_THREE",
            "右边那个": "PICK_THREE",
            "第四个": "PICK_FOUR",
            "第四关": "PICK_FOUR",
            "第四哥": "PICK_FOUR",
            "第五个": "PICK_FIVE",
            "第五单元": "PICK_FIVE",
            "第六个": "PICK_SIX",
            "换一页": "PAGE_NEXT",
            "往后翻": "PAGE_NEXT",
            "往前翻": "PAGE_PREV",
            "开始测验": "START_QUIZ",
            "照顾团团": "OPEN_CARE",
            "给团团洗澡": "PET_BATH",
            "挠痒痒": "PET_TICKLE",
            "给团团换衣服": "PET_DRESS",
            "看贴纸": "OPEN_ALBUM",
            "成长日记": "OPEN_DIARY",
            "大点声": "VOL_UP",
            "大点生": "VOL_UP",
            "小点声": "VOL_DOWN",
            "不睡了": "CANCEL_SLEEP",
            "别说了": "STOP_TALK",
            "上思维课吧": "OPEN_THINKING",
            "开始测验吧": "START_QUIZ",
            "确认打开": "UI_CONFIRM",
            "换下一个": "UI_NEXT",
            "我要喂团团": "PET_FEED",
            "选第二个呀": "PICK_TWO",
            # V26 submenu direct launches & leading '团团' address stripping
            "今日推荐": "OPEN_TODAY",
            "动一动": "OPEN_MOVE",
            "听声音": "OPEN_SOUND",
            "听一听谁在叫": "PLAY_GUESS",
            "谁在叫": "PLAY_GUESS",
            "节奏乐队": "OPEN_RHYTHM",
            "学说话": "OPEN_PARROT",
            "吹蜡烛": "PLAY_CANDLE",
            "拍拍手": "PLAY_CLAP",
            "滚小球": "PLAY_BALL",
            "躲猫猫": "PLAY_PEEK",
            "走迷宫": "PLAY_MAZE",
            "木头人": "PLAY_STATUE",
            "拼一半": "COURSE_HALF",
            "团团拼一半吧": "COURSE_HALF",
            "排顺序": "COURSE_SEQ",
            "加减法": "COURSE_ADDSUB",
            "数一数": "COURSE_COUNT",
            "比多少": "COURSE_COMPARE",
            "找规律": "COURSE_PATTERN",
            "找形状": "COURSE_SHAPE",
            "找不同": "COURSE_DIFF",
            "翻翻乐": "COURSE_MEM",
            "动物": "ENG_ANIMALS",
            "水果": "ENG_FRUITS",
            "学水果英语": "ENG_FRUITS",
            "颜色": "ENG_COLORS",
            "数字": "ENG_NUMBERS",
            "食物": "ENG_FOOD",
            "交通": "ENG_VEHICLES",
            "身体": "ENG_BODY",
            "家庭": "ENG_FAMILY",
            "团团，下一个吧": "UI_NEXT",
            "团团选第四关": "PICK_FOUR",
            "开会": "OPEN_READER",
            "开会吧": "OPEN_READER",
            "我要开会吧": "OPEN_READER",
            "团团开会吧": "OPEN_READER",
            "看会本": "OPEN_READER",
            "思维克": "OPEN_THINKING",
            "拼一把": "COURSE_HALF",
        }
        for phrase, expected in cases.items():
            m = intent.match_fixed(phrase)
            self.assertIsNotNone(m, phrase)
            self.assertEqual(m.kind, "local_command", phrase)
            self.assertEqual(m.action, expected, phrase)
        dp = intent.match_fixed("团团，今天玩什么呀")
        self.assertIsNotNone(dp)
        self.assertEqual(dp.kind, "daily_plan")

    def test_firmware_and_guard_v25_wiring(self):
        p1 = (ROOT / "scripts/p1_integrate.py").read_text(encoding="utf-8")
        self.assertIn("context.voice_overlay = (selftest_voice_.load() == 0);", p1)
        self.assertIn("PET_CONTINUOUS_SILENCE_CLOSE", p1)
        self.assertIn("ExecuteVoiceUiAction(", p1)
        self.assertIn("AdjustVoiceVolume(", p1)
        self.assertIn(
            "if (pet_mode_.load() && !sleep_active_.load() && !GameActive() && !ParentMenuOpen() &&",
            p1,
        )
        self.assertIn("std::atomic<bool> display_ready_{false};", p1)
        self.assertIn("display_ready_.store(true);", p1)
        self.assertIn("if (!display_ready_.load() || !display_) return;", p1)
        self.assertIn("WaitForDisplayReady();", p1)
        self.assertNotIn("!sleep_flow_.Active() && !quiet_hours_.load() &&", p1)

        selftest = (ROOT / "scripts/p1_selftest_patch.py").read_text(encoding="utf-8")
        self.assertIn("PET_IMU_HANDS_FREE_WAKE", selftest)

        p4 = (ROOT / "scripts/p4_audio_queue_patch.py").read_text(encoding="utf-8")
        self.assertIn("PET_LOCAL_BARGE_IN_TRIGGER", p4)
        self.assertIn("BeginListeningWindow", p4)
        self.assertIn("#define MAX_PLAYBACK_TASKS_IN_QUEUE 8", p4)
        self.assertIn('"audio_output", 2048 * 2, this, 6, &audio_output_task_handle_, 1', p4)
        self.assertIn('"opus_codec", 2048 * 12, this, 5, &opus_codec_task_handle_', p4)

        guard = (ROOT / "integrations/xiaozhi_server/child_voice_guard.py").read_text(encoding="utf-8")
        self.assertIn('command.action in ("STOP_TALK", "SLEEP_REQUEST")', guard)


if __name__ == "__main__":
    unittest.main()
