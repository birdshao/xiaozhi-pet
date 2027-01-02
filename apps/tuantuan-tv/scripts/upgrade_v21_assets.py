import asyncio
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

PROJ = Path(r"C:\Users\bird\.gemini\antigravity\scratch\tuantuan-tv")
ASSETS_DIR = PROJ / "app" / "src" / "main" / "assets"
ART_DIR = ASSETS_DIR / "art"
RAW_DIR = PROJ / "app" / "src" / "main" / "res" / "raw"
DRAWABLE_NODPI = PROJ / "app" / "src" / "main" / "res" / "drawable-nodpi"
DRAWABLE_DIR = PROJ / "app" / "src" / "main" / "res" / "drawable"
DRAWABLE_NODPI.mkdir(parents=True, exist_ok=True)

# 1. 重录温暖「圆圆」专属陪伴台词（覆盖旧版“宝宝”称呼）
PERSONALIZED_LINES = {
    "v_welcome": "呀，圆圆来找团团玩啦！喊一声你好团团，或者选一个图标一起玩吧！",
    "v_wake_reply": "我在呢！圆圆想听绘本、拍泡泡、还是喂团团呀？",
    "v_eyecare_close": "哎呀，离得太近啦！圆圆往后退两步，保护亮晶晶的小眼睛吧！",
    "v_eyecare_safe": "圆圆退后啦，真棒！送你一颗亮眼小星星，我们继续看吧！",
    "v_bedtime": "大电视要休息啦，团团盖上小花被子，回桌上的小墨水屏等你哦，圆圆晚安！",
    "v_book_finish": "这本绘本看完啦，圆圆真棒，送你一颗智慧果！",
    "v_feed_best": "哇，这是团团最爱吃的，谢谢圆圆，给你三颗大爱心！",
    "v_feed_good": "嗯，真香呀，团团好喜欢圆圆喂的美食！",
    "v_feed_nice": "谢谢圆圆喂团团，真好吃！",
    "v_praise_4": "哇，圆圆拍中啦！",
    "v_praise_5": "圆圆大功告成，奖励一颗亮闪闪的大星星！",
}


async def gen_voice(key: str, text: str, force: bool, sem: asyncio.Semaphore):
    import edge_tts
    out = RAW_DIR / f"{key}.mp3"
    if not force and out.exists() and out.stat().st_size > 1000:
        return False
    async with sem:
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text, voice="zh-CN-XiaoyiNeural", rate="-5%", pitch="+4Hz")
                await comm.save(str(out))
                return True
            except Exception as e:
                if attempt == 2:
                    print(f"[WARN] TTS failed for {key}: {e}")
                await asyncio.sleep(0.6)
    return False


async def generate_voices():
    sem = asyncio.Semaphore(6)
    tasks = []
    # 强制重录圆圆专属台词
    for k, txt in PERSONALIZED_LINES.items():
        tasks.append(gen_voice(k, txt, True, sem))

    # 补齐 cards_index.json 里所有 66 张百科卡的双语读音！
    cards = json.loads((ASSETS_DIR / "cards" / "cards_index.json").read_text(encoding="utf-8"))
    for c in cards:
        cid = c["id"]
        zh = c["zh"]
        en = c["en"]
        key = f"v_word_{cid}"
        line = f"数字{zh}，{en}！" if cid.startswith("num_") else f"{zh}，{en}！"
        tasks.append(gen_voice(key, line, False, sem))

    results = await asyncio.gather(*tasks)
    generated = sum(1 for r in results if r)
    total_raw = len(list(RAW_DIR.glob("v_*.mp3")))
    print(f"TTS upgrade complete: generated/updated {generated} files (total voice MP3s: {total_raw})")


def build_watercolor_launcher_and_banner():
    bg = Image.open(ART_DIR / "bg_treehouse_day.jpg").convert("RGBA")
    pet = Image.open(ART_DIR / "tuantuan_idle.png").convert("RGBA")

    # 1. 512x512 水彩应用图标（柔和圆角画幅 + 居中萌团团）
    bw, bh = bg.size
    crop_sq = bg.crop(((bw - bh) // 2, 0, (bw + bh) // 2, bh)).resize((512, 512), Image.LANCZOS)
    pet_sq = pet.resize((370, 370), Image.LANCZOS)
    crop_sq.paste(pet_sq, (71, 88), pet_sq)

    mask = Image.new("L", (512, 512), 0)
    ImageDraw.Draw(mask).rounded_rectangle([12, 12, 500, 500], radius=108, fill=255)
    icon_out = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    icon_out.paste(crop_sq, (0, 0), mask)
    # 细暖木描边
    ImageDraw.Draw(icon_out).rounded_rectangle([14, 14, 498, 498], radius=106, outline=(255, 250, 238, 220), width=10)
    icon_out.save(DRAWABLE_NODPI / "ic_launcher_tuantuan.png", "PNG", optimize=True)

    # 2. 640x360 华为智慧屏水彩横幅 Banner
    banner = bg.resize((640, 360), Image.LANCZOS)
    pet_b = pet.resize((250, 250), Image.LANCZOS)
    banner.paste(pet_b, (195, 70), pet_b)
    banner.convert("RGB").save(DRAWABLE_NODPI / "tv_banner_tuantuan.png", "PNG", optimize=True)

    # 删除旧版矢量 XML 避免与 PNG 同名资源冲突
    for old_xml in ("ic_launcher_tuantuan.xml", "tv_banner_tuantuan.xml"):
        p = DRAWABLE_DIR / old_xml
        if p.exists():
            p.unlink()
            print(f"Removed legacy vector drawable: {old_xml}")

    print("Saved watercolor ic_launcher_tuantuan.png & tv_banner_tuantuan.png")


if __name__ == "__main__":
    build_watercolor_launcher_and_banner()
    asyncio.run(generate_voices())
