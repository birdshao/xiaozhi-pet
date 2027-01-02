import asyncio
import json
import math
import os
import shutil
import struct
import wave
from pathlib import Path

PROJ = Path(r"C:\Users\bird\.gemini\antigravity\scratch\tuantuan-tv")
XIAOZHI_ART = Path(r"C:\Users\bird\dev\xiaozhi-pet\assets\english_art")
ASSETS_DIR = PROJ / "app" / "src" / "main" / "assets"
RAW_DIR = PROJ / "app" / "src" / "main" / "res" / "raw"
CARDS_DIR = ASSETS_DIR / "cards"

RAW_DIR.mkdir(parents=True, exist_ok=True)
CARDS_DIR.mkdir(parents=True, exist_ok=True)


def build_kws_keywords():
    tokens_path = ASSETS_DIR / "kws" / "tokens.txt"
    valid_tokens = set()
    for line in tokens_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if parts:
            valid_tokens.add(parts[0])

    # 严格按声母 + 带声调韵母拆分（每个 token 必须存在于 tokens.txt）
    entries = [
        ("n ǐ h ǎo t uán t uán", "你好团团"),
        ("t uán t uán t uán t uán", "团团团团"),
        ("x iǎo t uán t uán", "小团团"),
        ("x ià y ī y è", "下一页"),
        ("sh àng y ī y è", "上一页"),
        ("f ān y è", "翻页"),
        ("z àn t íng y ī x ià", "暂停一下"),
        ("j ì x ù b ō f àng", "继续播放"),
        ("h uí d ào sh ǒu y è", "回到首页"),
        ("h uí x iǎo w ū", "回小屋"),
        ("d ǎ k āi zh è g è", "打开这个"),
        ("t īng g ù sh ì", "听故事"),
        ("k àn h uì b ěn", "看绘本"),
        ("p āi p ào p ào", "拍泡泡"),
        ("m ù t óu r én", "木头人"),
        ("y ī q ǐ w án", "一起玩"),
        ("z ài j iǎng y ī b iàn", "再讲一遍"),
        ("h uàn y ī b ěn", "换一本"),
        ("w èi x iǎo y ú", "喂小鱼"),
        ("ch ī p íng g uǒ", "吃苹果"),
    ]

    valid_lines = []
    for phones, label in entries:
        toks = phones.split()
        missing = [t for t in toks if t not in valid_tokens]
        if missing:
            print(f"[WARN] Skipping keyword {label}, missing tokens: {missing}")
        else:
            valid_lines.append(f"{phones} @{label}")

    out = ASSETS_DIR / "kws" / "keywords.txt"
    out.write_text("\n".join(valid_lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(valid_lines)} verified KWS keywords to {out}")


def import_encyclopedia_cards():
    # 从 xiaozhi-pet 精选 3-5 岁高频写实百科插画
    selected = [
        # 动物主题 (animals)
        ("animals", "cat", "小猫", "Cat", "animals/cat.png"),
        ("animals", "dog", "小狗", "Dog", "animals/dog.png"),
        ("animals", "rabbit", "小兔", "Rabbit", "animals/rabbit.png"),
        ("animals", "panda", "熊猫", "Panda", "animals/panda.png"),
        ("animals", "bear", "小熊", "Bear", "animals/bear.png"),
        ("animals", "elephant", "大象", "Elephant", "animals/elephant.png"),
        ("animals", "lion", "狮子", "Lion", "animals/lion.png"),
        ("animals", "tiger", "老虎", "Tiger", "animals/tiger.png"),
        ("animals", "monkey", "猴子", "Monkey", "animals/monkey.png"),
        ("animals", "giraffe", "长颈鹿", "Giraffe", "animals/giraffe.png"),
        ("animals", "duck", "鸭子", "Duck", "animals/duck.png"),
        ("animals", "frog", "青蛙", "Frog", "animals/frog.png"),
        ("animals", "fish", "小鱼", "Fish", "animals/fish.png"),
        ("animals", "bird", "小鸟", "Bird", "animals/bird.png"),
        ("animals", "butterfly", "蝴蝶", "Butterfly", "animals/butterfly.png"),
        ("animals", "dinosaur", "恐龙", "Dinosaur", "animals/dinosaur.png"),
        ("animals", "penguin", "企鹅", "Penguin", "animals/penguin.png"),
        ("animals", "cow", "奶牛", "Cow", "animals/cow.png"),
        ("animals", "pig", "小猪", "Pig", "animals/pig.png"),
        ("animals", "sheep", "绵羊", "Sheep", "animals/sheep.png"),
        ("animals", "turtle", "乌龟", "Turtle", "animals/turtle.png"),
        ("animals", "dolphin", "海豚", "Dolphin", "animals/dolphin.png"),
        ("animals", "fox", "狐狸", "Fox", "animals/fox.png"),
        ("animals", "koala", "考拉", "Koala", "animals/koala.png"),
        # 水果蔬菜 (fruits)
        ("fruits", "apple", "苹果", "Apple", "v20/apple.png"),
        ("fruits", "banana", "香蕉", "Banana", "v20/banana.png"),
        ("fruits", "watermelon", "西瓜", "Watermelon", "v20/watermelon.png"),
        ("fruits", "strawberry", "草莓", "Strawberry", "v20/strawberry.png"),
        ("fruits", "grape", "葡萄", "Grape", "v20/grape.png"),
        ("fruits", "orange", "橙子", "Orange", "v20/orange.png"),
        ("fruits", "peach", "桃子", "Peach", "v20/peach.png"),
        ("fruits", "pear", "梨子", "Pear", "v20/pear.png"),
        ("fruits", "cherry", "樱桃", "Cherry", "v20/cherry.png"),
        ("fruits", "mango", "芒果", "Mango", "v20/mango.png"),
        ("fruits", "pineapple", "菠萝", "Pineapple", "v20/pineapple.png"),
        ("fruits", "carrot", "胡萝卜", "Carrot", "v20/carrot.png"),
        ("fruits", "tomato", "番茄", "Tomato", "v20/tomato.png"),
        ("fruits", "corn", "玉米", "Corn", "v20/corn.png"),
        # 交通工具 (vehicles)
        ("vehicles", "car", "小汽车", "Car", "v20/car.png"),
        ("vehicles", "bus", "公交车", "Bus", "v20/bus.png"),
        ("vehicles", "train", "小火车", "Train", "v20/train.png"),
        ("vehicles", "airplane", "飞机", "Airplane", "v20/airplane.png"),
        ("vehicles", "bicycle", "自行车", "Bicycle", "v20/bicycle.png"),
        ("vehicles", "ship", "大轮船", "Ship", "v20/ship.png"),
        ("vehicles", "fire_truck", "消防车", "Fire Truck", "v20/fire_truck.png"),
        ("vehicles", "police_car", "警车", "Police Car", "v20/police_car.png"),
        ("vehicles", "truck", "大卡车", "Truck", "v20/truck.png"),
        ("vehicles", "rocket", "小火箭", "Rocket", "v20/rocket.png"),
        ("vehicles", "helicopter", "直升机", "Helicopter", "v20/helicopter.png"),
        ("vehicles", "excavator", "挖掘机", "Excavator", "v20/excavator.png"),
    ]

    # 扫描 v20 和 animals 所有实际文件做模糊回退匹配
    all_pngs = {}
    if XIAOZHI_ART.exists():
        for p in XIAOZHI_ART.rglob("*.png"):
            all_pngs[p.stem.lower()] = p

    cards_meta = []
    for theme, cid, zh, en, rel in selected:
        src = XIAOZHI_ART / rel
        if not src.exists():
            src = all_pngs.get(cid.lower())
        img_asset = ""
        if src and src.exists():
            dst = CARDS_DIR / f"{cid}.png"
            shutil.copy2(src, dst)
            img_asset = f"cards/{cid}.png"
        cards_meta.append({
            "id": cid,
            "theme": theme,
            "zh": zh,
            "en": en,
            "imageAsset": img_asset
        })

    # 补充颜色和数字主题（代码矢量彩色大气球渲染）
    colors = [
        ("red", "红色", "Red", "#FF5252"),
        ("yellow", "黄色", "Yellow", "#FFB300"),
        ("blue", "蓝色", "Blue", "#29B6F6"),
        ("green", "绿色", "Green", "#66BB6A"),
        ("purple", "紫色", "Purple", "#AB47BC"),
        ("orange_c", "橙色", "Orange", "#FF7043"),
    ]
    for cid, zh, en, hex_color in colors:
        cards_meta.append({
            "id": cid, "theme": "colors", "zh": zh, "en": en,
            "imageAsset": "", "colorHex": hex_color
        })

    numbers = [
        ("num_1", "一", "One", "1"), ("num_2", "二", "Two", "2"),
        ("num_3", "三", "Three", "3"), ("num_4", "四", "Four", "4"),
        ("num_5", "五", "Five", "5"), ("num_6", "六", "Six", "6"),
        ("num_7", "七", "Seven", "7"), ("num_8", "八", "Eight", "8"),
        ("num_9", "九", "Nine", "9"), ("num_10", "十", "Ten", "10"),
    ]
    for cid, zh, en, digit in numbers:
        cards_meta.append({
            "id": cid, "theme": "numbers", "zh": zh, "en": en,
            "imageAsset": "", "badgeText": digit
        })

    (CARDS_DIR / "cards_index.json").write_text(
        json.dumps(cards_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    img_count = sum(1 for c in cards_meta if c["imageAsset"])
    print(f"Imported {len(cards_meta)} encyclopedia cards ({img_count} real illustrations copied)")


def synth_wav(path: Path, notes: list[tuple[float, float, float]], sr: int = 24000):
    """合成柔和木琴/水滴/欢呼物理音效 (freqHz, durationSec, volume)"""
    samples = []
    for freq, dur, vol in notes:
        n = int(sr * dur)
        for i in range(n):
            t = i / sr
            env = math.exp(-t * 8.0) * min(1.0, i / 120.0)
            val = (
                math.sin(2 * math.pi * freq * t) * 0.75
                + math.sin(2 * math.pi * freq * 2.0 * t) * 0.20
                + math.sin(2 * math.pi * freq * 3.0 * t) * 0.05
            )
            samples.append(max(-1.0, min(1.0, val * env * vol)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for s in samples:
            frames += struct.pack("<h", int(s * 30000))
        wf.writeframes(frames)


def generate_sfx():
    # 柔和木琴移动焦点音
    synth_wav(RAW_DIR / "sfx_marimba.wav", [(523.25, 0.14, 0.55)])
    # 气泡“啵”清脆弹出音
    synth_wav(RAW_DIR / "sfx_pop.wav", [(587.33, 0.07, 0.65), (880.0, 0.12, 0.70)])
    # 唤醒“叮咚”音
    synth_wav(RAW_DIR / "sfx_wake.wav", [(659.25, 0.12, 0.60), (987.77, 0.18, 0.65)])
    # 确认成功上行和弦
    synth_wav(RAW_DIR / "sfx_confirm.wav", [(523.25, 0.09, 0.55), (659.25, 0.09, 0.60), (783.99, 0.16, 0.65)])
    # 通关撒花礼花旋律
    synth_wav(RAW_DIR / "sfx_celebrate.wav", [
        (523.25, 0.11, 0.6), (659.25, 0.11, 0.6), (783.99, 0.11, 0.65), (1046.5, 0.28, 0.75)
    ])
    # 护眼温柔提醒双音
    synth_wav(RAW_DIR / "sfx_eyecare.wav", [(440.0, 0.16, 0.5), (392.0, 0.22, 0.5)])
    print("Generated 6 physical marimba/pop/celebrate WAV SFX files")


VOICE_LINES = {
    # 欢迎与唤醒
    "v_welcome": "呀，宝宝来找团团玩啦！挥挥小手，或者喊一声你好团团，就能一起玩哦！",
    "v_wake_reply": "我在呢！宝宝想做什么呀？",
    "v_raise_hand_listen": "团团竖起耳朵在听啦，请说吧！",
    # 首页四大泡泡
    "v_bubble_journey": "一起玩，今日小旅程！先听绘本，再动一动！",
    "v_bubble_books": "听故事，进入团团的绘本馆！",
    "v_bubble_sport": "动一动，拍泡泡和一二三木头人！",
    "v_bubble_care": "照顾团团，喂好吃的，看贴纸和换衣服！",
    # 护眼与暗光
    "v_eyecare_close": "哎呀呀，太近啦，团团看不清你啦！我们一起往后退两步，保护亮晶晶的小眼睛吧！",
    "v_eyecare_safe": "退后啦，真棒！送你一颗亮眼小星星，我们继续看吧！",
    "v_eyecare_dark": "房间有点暗哦，请开盏灯保护小眼睛吧！",
    # 晚安与防误退
    "v_bedtime": "大电视要休息啦，团团打个哈欠盖上小被子，这就跑回桌上的小墨水屏里等你哦，宝宝晚安！",
    "v_exit_confirm": "要离开团团小屋吗？再按一次返回就退出哦。",
    # 夸奖池
    "v_praise_1": "太棒啦！",
    "v_praise_2": "真厉害！",
    "v_praise_3": "好聪明呀！",
    "v_praise_4": "哇，拍中啦！",
    "v_praise_5": "大功告成，奖励一颗大星星！",
    # 绘本与导航
    "v_book_next": "翻下一页喽！",
    "v_book_prev": "回到上一页啦！",
    "v_book_finish": "这本绘本看完啦，送给宝宝一颗智慧果！",
    "v_book_empty": "书架上还没有绘本哦，请爸爸打开管理网页连接家里的绘本库吧！",
    # 照顾与喂食
    "v_feed_best": "哇，这是团团最爱吃的，谢谢宝宝，给你三颗大爱心！",
    "v_feed_good": "嗯，真香呀，团团好喜欢！",
    "v_feed_nice": "谢谢宝宝喂团团，真好吃！",
    "v_bath_done": "洗得香香的，泡泡真好玩！",
    "v_tickle_done": "哈哈哈，好痒呀，好开心！",
    "v_sticker_new": "哇，解锁了一枚闪亮的新贴纸！",
    # 123 木头人
    "v_redlight_intro": "我们来玩一二三木头人！绿灯亮起来就跟着蹦蹦跳，红灯一亮马上冻住不动哦！",
    "v_redlight_green": "绿灯亮啦，跳起来，动一动！",
    "v_redlight_red": "一二三，木头人，冻住不动！",
    "v_redlight_win": "哇，像小雕像一样稳稳的，太厉害啦！",
    # 拍拍乐引导
    "v_pop_intro": "伸出小手，把飘着的泡泡拍破吧！",
    "v_open_fallback": "这个问题好有趣呀，等爸爸妈妈回来我们一起查一查吧！",
    # 6 颜色词汇
    "v_word_red": "红色，Red！",
    "v_word_yellow": "黄色，Yellow！",
    "v_word_blue": "蓝色，Blue！",
    "v_word_green": "绿色，Green！",
    "v_word_purple": "紫色，Purple！",
    "v_word_orange_c": "橙色，Orange！",
    # 常用水果/动物词汇
    "v_word_apple": "苹果，Apple！",
    "v_word_banana": "香蕉，Banana！",
    "v_word_watermelon": "西瓜，Watermelon！",
    "v_word_strawberry": "草莓，Strawberry！",
    "v_word_grape": "葡萄，Grape！",
    "v_word_orange": "橙子，Orange！",
    "v_word_cat": "小猫，Cat！",
    "v_word_dog": "小狗，Dog！",
    "v_word_panda": "熊猫，Panda！",
    "v_word_elephant": "大象，Elephant！",
    "v_word_dinosaur": "恐龙，Dinosaur！",
    "v_word_lion": "狮子，Lion！",
}


async def generate_one_voice(key: str, text: str, sem: asyncio.Semaphore):
    import edge_tts
    out = RAW_DIR / f"{key}.mp3"
    if out.exists() and out.stat().st_size > 1000:
        return
    async with sem:
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text, voice="zh-CN-XiaoyiNeural", rate="-5%", pitch="+4Hz")
                await comm.save(str(out))
                return
            except Exception as e:
                if attempt == 2:
                    print(f"[WARN] TTS failed for {key}: {e}")
                await asyncio.sleep(0.5)


async def generate_all_voices():
    sem = asyncio.Semaphore(6)
    await asyncio.gather(*(generate_one_voice(k, v, sem) for k, v in VOICE_LINES.items()))
    ok = sum(1 for k in VOICE_LINES if (RAW_DIR / f"{k}.mp3").exists())
    print(f"Generated {ok}/{len(VOICE_LINES)} warm Chinese voice MP3 files")


if __name__ == "__main__":
    build_kws_keywords()
    import_encyclopedia_cards()
    generate_sfx()
    asyncio.run(generate_all_voices())
