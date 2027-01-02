import asyncio
from pathlib import Path

RAW_DIR = Path(r"C:\Users\bird\.gemini\antigravity\scratch\tuantuan-tv\app\src\main\res\raw")
RAW_DIR.mkdir(parents=True, exist_ok=True)

V3_LINES = {
    "v_hand_teach": "喵，看到小手啦！移到想选的卡片上，握拳就能打开哦！",
    "v_shelf_welcome": "欢迎来到圆圆的绘本馆，想看哪套书呀？",
    "v_game_ready_one": "圆圆站到画面中间，高举一只小手和团团打个招呼，我们就开始啦！",
    "v_game_ready_duo": "两位小玩家一起举起小手，报到完成我们就开始玩啦！",
    "v_player_locked": "找到小主角啦，我们开始玩吧！",
    "v_player_lost": "咦，团团找不到圆圆啦，快回到画面中间哦！",
    "v_game_halfway": "太厉害啦圆圆，已经完成一半了，继续加油！",
    "v_redlight_ready": "预备，一、二、三！",
    "v_redlight_wiggle": "哎呀小手晃了一下下，深呼吸，稳稳站住哦！",
    "v_pop_try_target": "再找一找团团点名的大泡泡吧！",
    "v_book_next_ep": "这集看完啦，团团帮圆圆接着看下一集哦！",
}


async def gen_one(key: str, text: str, sem: asyncio.Semaphore):
    import edge_tts
    out = RAW_DIR / f"{key}.mp3"
    async with sem:
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text, voice="zh-CN-XiaoyiNeural", rate="-5%", pitch="+4Hz")
                await comm.save(str(out))
                return True
            except Exception as e:
                if attempt == 2:
                    print(f"[WARN] Failed {key}: {e}")
                await asyncio.sleep(0.5)
    return False


async def main():
    sem = asyncio.Semaphore(5)
    res = await asyncio.gather(*(gen_one(k, v, sem) for k, v in V3_LINES.items()))
    print(f"Generated {sum(res)}/{len(V3_LINES)} V3.0 contextual voice clips!")


if __name__ == "__main__":
    asyncio.run(main())
