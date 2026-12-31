"""V22 Phase C: Cross-subject adaptive Daily Growth Plan ("今日成长计划").

Synthesizes a light, 3-year-old-friendly 3-step daily quest (~4 minutes total)
across Thinking Courses, English/Hanzi/Poetry flashcards, and bedtime storybooks
from synced device telemetry. Pure deterministic logic, zero I/O or external deps.
"""
from __future__ import annotations

from typing import Any

# Ordered by toddler accessibility: (domain_name, 3yo_starter_course, advanced_course)
_DOMAIN_COURSES: tuple[tuple[str, str, str], ...] = (
    ("数感计算", "数一数 / 比多少", "10以内加减法"),
    ("逻辑推理", "找不同类 / 分一分", "找规律 / 排顺序"),
    ("空间几何", "找形状 / 拼一半", "找影子 / 辨左右"),
    ("观察记忆", "动物妈妈找宝宝 / 翻翻牌", "大家来找茬 / 4x2记忆翻牌"),
    ("生活常识", "表情配对 / 认识天气", "认识时钟 / 安全小卫士"),
    ("扩展课程", "动物听音 / 看图数数", "积木高塔 / 好习惯小课堂"),
)


def build_daily_growth_plan(
    thinking: dict[str, Any] | None = None,
    english: dict[str, Any] | None = None,
    memory: dict[str, Any] | None = None,
    *,
    day_index: int = 0,
) -> dict[str, Any]:
    """Build a gentle 3-item daily plan tuned for 3yo toddlers (or 4-5yo advanced)."""
    th = thinking if isinstance(thinking, dict) else {}
    eng = english if isinstance(english, dict) else {}
    mem = memory if isinstance(memory, dict) else {}

    age_band = int(th.get("age_band", 0) or 0)
    is_toddler = age_band == 0
    domains = th.get("domains")
    if not isinstance(domains, list) or len(domains) < 6:
        domains = [0, 0, 0, 0, 0, 0]

    # Pick the domain with the fewest cleared levels (rotated gently by day_index on ties).
    best_idx = 0
    best_val = 10**9
    for offset in range(6):
        idx = (day_index + offset) % 6
        val = int(domains[idx] or 0)
        if val < best_val:
            best_val = val
            best_idx = idx

    dom_name, starter_course, adv_course = _DOMAIN_COURSES[best_idx]
    course_name = starter_course if is_toddler else adv_course
    q_desc = "5题/关，首关2选1" if is_toddler else "8题/关，进阶挑战"

    # Task 2: balance English review, Hanzi, and Poetry.
    review_due = int(eng.get("review_due", 0) or 0)
    hanzi_n = int(eng.get("hanzi_learned", 0) or 0)
    poetry_n = int(eng.get("poetry_learned", 0) or 0)
    if review_due > 0:
        card_task = {
            "slot": "词卡复习",
            "title": f"复习 {min(review_due, 5)} 张英语词卡",
            "detail": "按一下听英文，再按一下听中文，轻松巩固。",
            "voice_cmd": "你好团团，我要学英语",
            "minutes": 1,
        }
    elif hanzi_n <= poetry_n:
        card_task = {
            "slot": "象形识字",
            "title": "看 3 张象形识字卡",
            "detail": "先看图猜汉字，听团团读一读，不强迫背诵。",
            "voice_cmd": "你好团团，我要学象形识字",
            "minutes": 1,
        }
    else:
        card_task = {
            "slot": "古诗童谣",
            "title": "听 1 首古诗童谣",
            "detail": "跟着节奏轻轻哼唱，培养语感。",
            "voice_cmd": "你好团团，我要背古诗",
            "minutes": 1,
        }

    # Task 3: bedtime storybook reading.
    raw_today = mem.get("today")
    today = raw_today if isinstance(raw_today, dict) else {}
    books_today = int(today.get("books", 0) or 0)
    story_title = "已完成今日共读，睡前可再听 1 篇温柔故事" if books_today > 0 else "亲子共读 1 篇绘本故事"

    tasks = [
        {
            "slot": "思维启蒙",
            "title": f"{dom_name}：{course_name}",
            "detail": f"闯 1 小关（{q_desc}），完成后拿小星星。",
            "voice_cmd": "你好团团，我要上思维课",
            "minutes": 1 if is_toddler else 2,
        },
        card_task,
        {
            "slot": "睡前绘本",
            "title": story_title,
            "detail": "读完后可以和宝宝聊 1 个故事里的小问题。",
            "voice_cmd": "你好团团，给我讲个故事",
            "minutes": 2,
        },
    ]
    total_minutes = sum(int(t["minutes"]) for t in tasks)
    age_label = "3岁启蒙轻量计划" if is_toddler else "4-5岁进阶成长计划"
    voice_summary = f"今天可以先玩1关{dom_name}的思维课，再{card_task['title']}，睡前一起听绘本。"
    return {
        "age_band": age_band,
        "age_label": age_label,
        "total_minutes": total_minutes,
        "focus_domain": dom_name,
        "tasks": tasks,
        "voice_summary": voice_summary,
    }


def build_weekly_growth_digest(
    days: list[dict[str, Any]] | None = None,
    thinking: dict[str, Any] | None = None,
    english: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """V24: Synthesize a parent-friendly 7-day growth digest from daily summaries & progress."""
    recent = list(days[-7:]) if isinstance(days, list) else []
    active_days = 0
    total_books = 0
    total_games = 0
    total_cares = 0
    for row in recent:
        if not isinstance(row, dict):
            continue
        books = max(0, int(row.get("books", 0) or 0))
        games = max(0, int(row.get("games", 0) or 0))
        cares = max(0, int(row.get("feeds", 0) or 0)) + max(0, int(row.get("greetings", 0) or 0))
        total_books += books
        total_games += games
        total_cares += cares
        if books or games or cares:
            active_days += 1

    th = thinking if isinstance(thinking, dict) else {}
    eng = english if isinstance(english, dict) else {}
    levels_cleared = max(0, int(th.get("levels_cleared", 0) or 0))
    thinking_stars = max(0, int(th.get("total_stars", 0) or 0))
    eng_learned = max(0, int(eng.get("learned", 0) or 0))
    eng_mastered = max(0, int(eng.get("mastered", 0) or 0))

    if active_days >= 5:
        headline = f"近 7 天坚持陪伴 {active_days} 天，节奏很棒！"
    elif active_days >= 2:
        headline = f"近 7 天互动 {active_days} 天，每天 3 到 5 分钟最适合宝宝专注力。"
    else:
        headline = "本周刚开始陪伴，睡前一起听 1 篇绘本或玩 1 关思维课就很开心。"

    if total_books == 0:
        parent_tip = "建议今晚睡前直接对团团说「给我讲个故事」，开启亲子绘本共读。"
    elif levels_cleared == 0:
        parent_tip = "宝宝已习惯听故事，明天可以试试直接说「我想上思维课」，玩 5 题轻松启蒙关。"
    elif eng_learned < 10:
        parent_tip = "思维课与绘本进展很稳，日常可以每天翻 3 张英语或象形识字卡片。"
    else:
        parent_tip = "多领域互动非常均衡，多鼓励宝宝复述故事细节或自己选下一关。"

    return {
        "active_days": active_days,
        "total_books": total_books,
        "total_games": total_games,
        "total_cares": total_cares,
        "levels_cleared": levels_cleared,
        "thinking_stars": thinking_stars,
        "eng_learned": eng_learned,
        "eng_mastered": eng_mastered,
        "headline": headline,
        "parent_tip": parent_tip,
    }
