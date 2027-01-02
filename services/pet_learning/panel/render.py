"""Server-side HTML for the parent panel. No template engine: every dynamic value goes through e().

`e()` escapes anything that is not already `Safe`; only this module builds `Safe` strings
(from literals and from escaped parts), so a stored value can never become markup.
"""
from __future__ import annotations

import html
from datetime import datetime
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ONLINE_SECONDS = 15 * 60


class Safe(str):
    """Markup that is already escaped."""
    __slots__ = ()


def e(value: Any) -> Safe:
    if isinstance(value, Safe):
        return value
    return Safe(html.escape("" if value is None else str(value), quote=True))


def join(parts: Iterable[Any]) -> Safe:
    return Safe("".join(e(p) for p in parts))


STATUS_LABELS = {
    "queued": ("等待设备获取", "wait"),
    "delivered": ("已下发，等待设备处理", "wait"),
    "awaiting_device_confirm": ("等待设备确认", "warn"),
    "applied": ("已生效", "ok"),
    "rejected": ("被拒绝", "bad"),
    "expired": ("已过期", "muted"),
}
KIND_LABELS = {
    "SET_TEMPERAMENT": "修改性格",
    "MEMORY_CLEAR": "清空记忆",
    "SET_PARENT_SETTINGS": "家长设置",
    "SELECT_VOICE_PACK": "声音包",
    "SYNC_CONTENT": "内容同步",
}
TEMPERAMENT_LABELS = {"curious": "好奇", "gentle": "温柔", "lively": "活泼"}
MODE_LABELS = {"IDLE": "空闲", "INTERACT": "互动中", "STORY": "讲故事", "LISTENING": "聆听中",
               "SPEAKING": "说话中", "QUIET": "安静"}
MOOD_LABELS = {"NEUTRAL": "平静", "HAPPY": "开心", "CURIOUS": "好奇", "THINKING": "思考", "SLEEPY": "困了"}
MILESTONE_LABELS = {"first_book": "读完第一本书", "five_books": "读完 5 本书", "ten_books": "读完 10 本书",
                    "first_game": "完成第一个游戏", "ten_games": "完成 10 个游戏",
                    "first_preference": "第一次选择喜好", "seven_days": "活跃满 7 天"}
STICKER_LABELS = {
    "first_book": "读完第 1 本绘本", "five_books": "读完 5 本绘本", "ten_books": "读完 10 本绘本",
    "first_game": "完成第 1 个游戏", "ten_games": "完成 10 个游戏", "first_like": "第 1 次表达喜好",
    "seven_days": "累计陪伴 7 天", "first_feed": "第 1 次喂团团", "ten_feeds": "累计喂食 10 次",
    "first_bath": "第 1 次洗泡泡澡", "first_brush": "第 1 次梳梳毛", "first_tickle": "第 1 次挠痒痒",
    "first_lull": "第 1 次哄团团睡觉", "habit_3": "好习惯连续 3 天", "habit_7": "好习惯连续 7 天",
    "habit_14": "好习惯连续 14 天", "birthday": "生日快乐纪念", "festival": "传统节日相伴",
    "care_star": "贴心小主人", "first_tooth": "第 1 次跟着刷牙", "tooth_7": "认真刷牙 7 次",
    "ten_stars": "集齐 10 颗星星", "category_stars": "全能闯关小达人", "series_done": "读完一整套故事",
    "explorer": "好奇小探索家",
}
KNOWN_BOOK_TITLES = {
    905: "团团机关互动书", 1001: "团团走哪条路", 1002: "团团和小星星", 1003: "团团睡觉啦",
    1011: "团团的雨天邮局", 1012: "轮到谁推小车", 1021: "团团的小菜园", 1022: "下雨天的音乐会",
    1023: "团团去买菜", 1024: "勇敢的小团团", 1025: "轮流玩更开心", 1026: "晚安小月亮",
}
CLEAR_LABELS = {"none": "无", "pending": "等待设备确认", "applied": "已清空", "rejected": "设备已拒绝",
                "expired": "已过期（设备未确认）"}
DEVICE_STATUS = {"active": "使用中", "revoked": "已撤销"}
STUDIO_STATE_LABELS = {
    "pending": ("等待下载", "wait"),
    "downloading": ("下载中", "wait"),
    "installed": ("已安装", "ok"),
    "failed": ("失败", "bad"),
}


def clock(epoch: int | None, tz: str) -> str:
    if not epoch:
        return "—"
    return datetime.fromtimestamp(epoch, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M:%S")


def ago(epoch: int | None, now: int) -> str:
    if not epoch:
        return "从未"
    delta = max(0, now - epoch)
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{delta // 60} 分钟前"
    if delta < 86400:
        return f"{delta // 3600} 小时前"
    return f"{delta // 86400} 天前"


def badge(label: str, kind: str) -> Safe:
    return Safe(f'<span class="badge {e(kind)}">{e(label)}</span>')


def status_badge(status: str) -> Safe:
    label, kind = STATUS_LABELS.get(status, (status, "muted"))
    return badge(label, kind)


NAV = (("devices", "/parent/devices", "设备"),
       ("hub", "/parent/hub", "一体两端"),
       ("pairing", "/parent/pairing", "添加设备"),
       ("audit", "/parent/audit", "审计日志"))

HUB_LAUNCH_ACTIONS = (
    ("OpenMagicDraw", "魔法画板"),
    ("OpenSportHub", "体感运动"),
    ("OpenBookShelf", "绘本馆"),
    ("OpenRhythmBand", "音乐节拍"),
    ("OpenLogicMath", "逻辑数感"),
    ("OpenFlashcards", "双语闪卡"),
    ("OpenTreasureHunt", "实物寻宝"),
    ("OpenCare", "照护小屋"),
)

HUB_FOCUS_OPTIONS = (
    ("balanced", "均衡成长"),
    ("english", "双语启蒙"),
    ("sport", "活力运动"),
    ("habit", "生活习惯"),
    ("math", "逻辑数感"),
)

HUB_PACE_OPTIONS = (
    ("gentle", "轻松陪伴"),
    ("standard", "日常标准"),
    ("challenge", "进阶挑战"),
)


def layout(title: str, body: Safe, *, active: str = "", csrf: str | None = None,
           notice: tuple[str, str] | None = None) -> Safe:
    nav = "".join(
        f'<a href="{e(href)}"{" class=on" if key == active else ""}>{e(label)}</a>' for key, href, label in NAV)
    logout = ""
    if csrf is not None:
        logout = (f'<form method="post" action="/parent/logout" class="logout">'
                  f'<input type="hidden" name="csrf" value="{e(csrf)}">'
                  f'<button type="submit" class="link">退出登录</button></form>')
    flash = ""
    if notice:
        flash = f'<div class="flash {e(notice[1])}" role="status">{e(notice[0])}</div>'
    return Safe(f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#e07a2e">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="robots" content="noindex,nofollow">
<title>{e(title)} - 团团家长控制台</title>
<link rel="manifest" href="/parent/static/manifest.webmanifest">
<link rel="icon" href="/parent/static/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/parent/static/icon.svg">
<link rel="stylesheet" href="/parent/static/panel.css">
<script src="/parent/static/panel.js" defer></script></head>
<body><div class="shell">
<aside class="side"><div class="brand">团团家长台</div><nav>{nav}</nav>{logout}</aside>
<main class="main"><h1>{e(title)}</h1>{flash}{body}</main></div></body></html>""")


def login_page(csrf_field: str, error: str | None = None) -> Safe:
    flash = f'<div class="flash bad" role="alert">{e(error)}</div>' if error else ""
    return Safe(f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>登录 · 宠物家长面板</title>
<link rel="stylesheet" href="/parent/static/panel.css"></head>
<body class="center"><main class="card login"><h1>家长登录</h1>{flash}
<form method="post" action="/parent/login" autocomplete="off">
<input type="hidden" name="csrf" value="{e(csrf_field)}">
<label>用户名<input name="username" required maxlength="64" autocomplete="username" autofocus></label>
<label>密码<input name="password" type="password" required maxlength="256" autocomplete="current-password"></label>
<label>动态验证码（6 位）或恢复码<input name="otp" required maxlength="32" inputmode="numeric" autocomplete="one-time-code"></label>
<button type="submit" class="primary">登录</button></form>
<p class="hint">家长账号由管理员在服务器上创建，这里不提供注册。</p></main></body></html>""")


def message_page(title: str, text: str, *, back: str = "/parent/devices") -> Safe:
    return layout(title, Safe(f'<div class="card"><p>{e(text)}</p><p><a href="{e(back)}">返回</a></p></div>'))


def hidden(csrf: str, **fields: Any) -> Safe:
    return Safe(f'<input type="hidden" name="csrf" value="{e(csrf)}">' + "".join(
        f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in fields.items()))


# -- devices -----------------------------------------------------------------

def device_tabs(device_id: str, active: str, *, unread_mail: int = 0) -> Safe:
    tabs = (("overview", "", "概览"), ("mailbox", "/mailbox", "留言条"), ("studio", "/studio", "定制绘本"),
            ("profile", "/profile", "宠物档案"), ("memory", "/memory", "记忆"), ("notes", "/notes", "家长备注"),
            ("chat", "/chat", "开放问答"))
    parts = []
    for key, path, label in tabs:
        pill = f'<span class="pill-count">{e(unread_mail)}</span>' if key == "mailbox" and unread_mail > 0 else ""
        parts.append(
            f'<a href="/parent/devices/{e(device_id)}{e(path)}"{" class=on" if key == active else ""}>'
            f'{e(label)}{pill}</a>')
    return Safe('<div class="tabs">' + "".join(parts) + "</div>")


def pet_summary(state: dict | None) -> Safe:
    if not state:
        return Safe('<span class="muted">设备还没有上传过状态</span>')
    pet = state["pet"]
    return join([MODE_LABELS.get(pet["mode"], pet["mode"]), " · ", MOOD_LABELS.get(pet["mood"], pet["mood"])])


def battery_text(state: dict | None) -> str:
    if not state:
        return "—"
    return f"{state['battery_pct']}%" + ("（充电中）" if state["charging"] else "")


def _extra_learning_parts(eng: dict) -> list[str]:
    parts: list[str] = []
    hanzi = eng.get("hanzi_learned")
    if type(hanzi) is int and hanzi > 0:
        parts.append(f"识字 {hanzi} 字")
    poetry = eng.get("poetry_learned")
    if type(poetry) is int and poetry > 0:
        parts.append(f"古诗 {poetry} 首")
    stars = eng.get("stars")
    if type(stars) is int and stars > 0:
        parts.append(f"星星 {stars} 颗")
    return parts


def english_summary(state: dict | None) -> Safe:
    eng = state.get("english") if state else None
    if not eng:
        return Safe('<span class="muted">尚未同步</span>')
    learned = int(eng.get("learned", 0) or 0)
    mastered = int(eng.get("mastered", 0) or 0)
    total = int(eng.get("total", 0) or 0)
    review_due = int(eng.get("review_due", 0) or 0)
    pct = min(100, round(learned * 100 / total)) if total > 0 else 0
    base = f'已学 {e(learned)} / {e(total)} 词（{e(pct)}%） | 已掌握 {e(mastered)} 词 | 待复习 {e(review_due)} 词'
    extras = _extra_learning_parts(eng)
    if extras:
        base += " | " + " | ".join(str(e(item)) for item in extras)
    return Safe(base)


def english_progress_card(english: dict | None) -> Safe:
    if not english:
        return Safe('<div class="card"><h2>英语学习进度</h2>'
                    '<p class="muted">设备尚未同步英语学习进度。</p></div>')
    learned = int(english.get("learned", 0) or 0)
    mastered = int(english.get("mastered", 0) or 0)
    total = int(english.get("total", 0) or 0)
    units_done = int(english.get("units_done", 0) or 0)
    review_due = int(english.get("review_due", 0) or 0)
    pct = min(100, round(learned * 100 / total)) if total > 0 else 0
    bar_max = total if total > 0 else 1
    bar_val = min(learned, bar_max) if total > 0 else 0
    review_words = english.get("review_words") or []
    chips = " ".join(str(badge(w, "wait")) for w in review_words) \
        or '<span class="muted">暂无待复习词</span>'
    return Safe(
        '<div class="card"><h2>英语学习进度</h2>'
        f'<p><progress value="{e(bar_val)}" max="{e(bar_max)}">{e(pct)}%</progress> '
        f'<strong>已学 {e(learned)} / {e(total)} 词</strong>（{e(pct)}%）</p>'
        f'<dl><dt>学习概况</dt><dd>已掌握 {e(mastered)} 词 | 已完成 {e(units_done)} 单元 | '
        f'待复习 {e(review_due)} 词</dd></dl>'
        f'<h3>今日待复习词</h3><p>{chips}</p></div>'
    )


_THINKING_DOMAINS = (
    ("数感计算", 23),
    ("逻辑推理", 27),
    ("空间几何", 26),
    ("观察记忆", 16),
    ("生活常识", 16),
    ("扩展课程", 18),
)


def daily_growth_plan_card(plan: dict | None) -> Safe:
    """V22 Phase C: 3-year-old friendly 3-step Daily Growth Plan card (CSP-safe)."""
    if not plan or not plan.get("tasks"):
        return Safe("")
    age_label = plan.get("age_label") or "今日成长计划"
    total_min = int(plan.get("total_minutes", 4) or 4)
    items = "".join(
        f'<li>{badge(t["slot"], "ok")} <strong>{e(t["title"])}</strong>'
        f'（约 {e(t["minutes"])} 分钟）<br>'
        f'<span class="muted">{e(t["detail"])} | 语音直达：「{e(t["voice_cmd"])}」</span></li>'
        for t in plan["tasks"]
    )
    return Safe(
        '<div class="card"><h2>今日成长计划</h2>'
        f'<p>{badge(age_label, "ok")} 总时长约 <strong>{e(total_min)} 分钟</strong>，轻松不累眼。</p>'
        f'<ul>{items}</ul></div>'
    )


def thinking_progress_card(thinking: dict | None) -> Safe:
    """V22 Phase B: Pure inline-SVG Thinking Courses mastery card (CSP-safe)."""
    if not thinking:
        return Safe('<div class="card"><h2>思维课闯关概览</h2>'
                    '<p class="muted">设备尚未同步思维课进度。</p></div>')
    cleared = int(thinking.get("levels_cleared", 0) or 0)
    stars = int(thinking.get("total_stars", 0) or 0)
    started = int(thinking.get("courses_started", 0) or 0)
    age_band = int(thinking.get("age_band", 0) or 0)
    age_label = "3岁启蒙模式（5题/关，首关2选1）" if age_band == 0 else "4-5岁进阶模式（8题/关）"
    domains = thinking.get("domains") or [0] * 6
    if not isinstance(domains, list) or len(domains) < 6:
        domains = [0] * 6
    rows_svg: list[str] = []
    for idx, (label, cap) in enumerate(_THINKING_DOMAINS):
        val = int(domains[idx] or 0)
        y = 14 + idx * 24
        pct = min(100, round(val * 100 / cap)) if cap > 0 else 0
        bar_w = max(0, min(180, round(180 * pct / 100)))
        rows_svg.append(
            f'<text x="0" y="{y + 11}" font-size="12" fill="#334155">{e(label)}</text>'
            f'<rect x="74" y="{y}" width="180" height="14" rx="4" fill="#e2e8f0"/>'
            f'<rect x="74" y="{y}" width="{bar_w}" height="14" rx="4" fill="#0f766e"/>'
            f'<text x="262" y="{y + 11}" font-size="12" fill="#475569">{e(val)}关</text>'
        )
    svg = (
        '<svg viewBox="0 0 320 162" width="100%" height="162" role="img" aria-label="思维课六大领域进度">'
        + "".join(rows_svg)
        + "</svg>"
    )
    return Safe(
        '<div class="card"><h2>思维课闯关概览</h2>'
        f'<p>{badge(age_label, "ok")} <strong>已通关 {e(cleared)} 关</strong> | '
        f'累计 {e(stars)} 颗星星 | 已探索 {e(started)} 门课</p>'
        f'{svg}</div>'
    )


def is_online(device: dict, now: int) -> bool:
    return device["status"] == "active" and bool(device["last_seen_at"]) and now - device["last_seen_at"] <= ONLINE_SECONDS


def device_list(rows: list[dict], now: int, tz: str) -> Safe:
    if not rows:
        return Safe('<div class="card"><p>还没有设备。</p><p><a class="btn primary" href="/parent/pairing">添加设备</a></p></div>')
    cards = []
    for r in rows:
        online = is_online(r, now)
        state = r["state"]
        awaiting = r["awaiting"]
        status = str(r['status'])
        cards.append(f"""<a class="card device" href="/parent/devices/{e(r['device_id'])}">
<div class="row"><strong>{e(r['pet_name'] or r['device_id'])}</strong>
{badge("在线", "ok") if online else badge("离线" if status == 'active' else DEVICE_STATUS.get(status, status), "muted")}</div>
<dl><dt>设备 ID</dt><dd>{e(r['device_id'])}</dd>
<dt>最近活跃</dt><dd>{e(ago(r['last_seen_at'], now))}</dd>
<dt>电量</dt><dd>{e(battery_text(state))}</dd>
<dt>宠物状态</dt><dd>{pet_summary(state)}</dd>
<dt>固件</dt><dd>{e(r['fw_version'] or (state or {}).get('fw_version') or '—')}</dd></dl>
{badge(f"{awaiting} 项等待设备确认", "warn") if awaiting else ""}</a>""")
    return Safe('<div class="grid">' + "".join(cards) + "</div>")


def command_table(items: list[dict], tz: str) -> Safe:
    if not items:
        return Safe('<p class="muted">暂无命令记录。</p>')
    body = "".join(
        f"<tr><td>{e(KIND_LABELS.get(c['kind'], c['kind']))}</td><td>{status_badge(c['status'])}</td>"
        f"<td>{e(clock(c['created_at'], tz))}</td><td>{e(clock(c['completed_at'], tz))}</td></tr>" for c in items)
    return Safe('<div class="scroll"><table><thead><tr><th>命令</th><th>回执状态</th><th>创建时间</th>'
                f'<th>完成时间</th></tr></thead><tbody>{body}</tbody></table></div>')


def growth_dashboard_card(device_id: str, d: dict, *, unread_mail: int = 0, prefs: dict | None = None) -> Safe:
    today = d.get("today")
    feeds = e(today.get("feeds", 0)) if isinstance(today, dict) else Safe("—")
    books = e(today.get("books", 0)) if isinstance(today, dict) else Safe("—")
    games = e(today.get("games", 0)) if isinstance(today, dict) else Safe("—")
    state = d.get("state")
    eng = state.get("english") if state else None
    if eng:
        learned = int(eng.get("learned", 0) or 0)
        mastered = int(eng.get("mastered", 0) or 0)
        total = int(eng.get("total", 0) or 0)
        pct = min(100, round(learned * 100 / total)) if total > 0 else 0
        bar_max = total if total > 0 else 1
        bar_val = min(learned, bar_max) if total > 0 else 0
        extra_parts = _extra_learning_parts(eng)
        extra_html = (
            '<div class="learning-extras">' + "".join(str(badge(p, "ok")) for p in extra_parts) + "</div>"
            if extra_parts else ""
        )
        eng_block = (
            f'<div class="dash-progress"><div class="row"><span>英语掌握进度</span>'
            f'<span>已学 {e(learned)} / {e(total)} 词（已掌握 {e(mastered)} 词，{e(pct)}%）</span></div>'
            f'<progress value="{e(bar_val)}" max="{e(bar_max)}">{e(pct)}%</progress>{extra_html}</div>')
    else:
        eng_block = '<p class="hint">英语学习进度尚未同步。</p>'
    city = (prefs or {}).get("weather_city") or "上海"
    return Safe(
        '<div class="card"><h2>成长概览</h2>'
        '<div class="kpi-grid">'
        f'<div class="kpi"><span class="kpi-val">{feeds}</span><span class="kpi-label">今日喂食</span></div>'
        f'<div class="kpi"><span class="kpi-val">{books}</span><span class="kpi-label">今日绘本</span></div>'
        f'<div class="kpi"><span class="kpi-val">{games}</span><span class="kpi-label">今日游戏</span></div>'
        f'<a class="kpi" href="/parent/devices/{e(device_id)}/mailbox">'
        f'<span class="kpi-val">{e(unread_mail)}</span><span class="kpi-label">未读留言</span></a>'
        '</div>'
        f'{eng_block}'
        f'<div class="dash-foot"><span>天气城市：{badge(city, "wait")}</span>'
        f'<a href="/parent/devices/{e(device_id)}/profile#prefs">修改城市与音色</a></div></div>'
    )


def ota_status_card(device: dict, state: dict | None, now: int, *,
                    latest_ota: dict | None = None) -> Safe:
    online = is_online(device, now)
    fw_ver = device.get("fw_version") or (state or {}).get("fw_version") or "—"
    if online:
        conn_badge = badge("在线", "ok")
    elif device.get("status") == "active":
        conn_badge = badge("离线", "muted")
    else:
        status = str(device.get("status", ""))
        conn_badge = badge(DEVICE_STATUS.get(status, status), "muted")
    latest_rows = ""
    if latest_ota:
        ver = str(latest_ota.get("version") or "—")
        size_kib = max(1, (int(latest_ota.get("size_bytes") or 0) + 1023) // 1024)
        short_sha = str(latest_ota.get("sha256") or "")[:12]
        min_bat = int(latest_ota.get("min_battery_pct") or 40)
        notes = str(latest_ota.get("notes") or "").strip()
        notes_row = f"<dt>发布说明</dt><dd>{e(notes)}</dd>" if notes else ""
        latest_rows = (
            f'<dt>最新安全版本</dt><dd><code class="ota-code">{e(ver)}</code>'
            f'（<code class="ota-code">{e(size_kib)} KiB</code>，'
            f'SHA-256 <code class="ota-code">{e(short_sha)}</code>，'
            f'最低电量 <code class="ota-code">{e(min_bat)}%</code>）</dd>'
            f"{notes_row}"
        )
    return Safe(
        '<div class="card"><h2>固件与安全升级 (OTA)</h2>'
        f'<dl><dt>当前上报固件</dt><dd><code class="ota-code">{e(fw_ver)}</code></dd>'
        f'<dt>连接状态</dt><dd>{conn_badge}</dd>'
        f'{latest_rows}'
        '<dt>目标应用槽</dt><dd><code class="ota-code">ota_1</code>（<code class="ota-code">0x410000</code>）</dd></dl>'
        '<ul class="ota-list">'
        '<li>仅更新 <code class="ota-code">ota_1</code> 应用分区（<code class="ota-code">0x410000</code>），不改写 bootloader 与分区表。</li>'
        '<li>自动保留 NVS 配对凭证、Wi-Fi 信息与宠物成长记录，升级后无需重新配对。</li>'
        '<li>TF 卡中的绘本、音频与本地文件保持原样，不会被覆盖或清空。</li>'
        '</ul></div>'
    )


def growth_trend_card(days: list[dict] | None) -> Safe:
    items = list(days)[-7:] if days else []
    if not items:
        return Safe(
            '<div class="card"><h2>成长趋势</h2>'
            '<p class="muted">暂无近 7 日成长记录，设备同步每日摘要后将自动展示趋势图。</p></div>'
        )
    series: list[tuple[str, int, int]] = []
    for row in items:
        day_no = row.get("day")
        label = clock(int(day_no) * 86400, "UTC")[5:10] if isinstance(day_no, int) and day_no > 0 else "—"
        care = max(0, int(row.get("feeds", 0) or 0) + int(row.get("greetings", 0) or 0))
        play = max(0, int(row.get("books", 0) or 0) + int(row.get("games", 0) or 0))
        series.append((label, care, play))
    max_val = max([1] + [max(c, p) for _, c, p in series])
    pad_left = 34
    plot_w = 510
    base_y = 148
    chart_h = 120
    top_y = base_y - chart_h
    mid_y = base_y - chart_h // 2
    svg_parts: list[str] = [
        f'<line class="trend-grid" x1="{pad_left}" y1="{top_y}" x2="{pad_left + plot_w}" y2="{top_y}"/>',
        f'<line class="trend-grid" x1="{pad_left}" y1="{mid_y}" x2="{pad_left + plot_w}" y2="{mid_y}"/>',
        f'<line class="trend-base" x1="{pad_left}" y1="{base_y}" x2="{pad_left + plot_w}" y2="{base_y}"/>',
        f'<text class="trend-axis" x="{pad_left - 6}" y="{top_y + 4}" text-anchor="end">{e(max_val)}</text>',
        f'<text class="trend-axis" x="{pad_left - 6}" y="{base_y + 4}" text-anchor="end">0</text>',
    ]
    if max_val >= 2:
        svg_parts.append(
            f'<text class="trend-axis" x="{pad_left - 6}" y="{mid_y + 4}" text-anchor="end">{e(max_val // 2)}</text>'
        )
    n = len(series)
    slot_w = plot_w / n
    bar_w = min(22, max(10, int(slot_w * 0.28)))
    bar_gap = 4
    for idx, (label, care, play) in enumerate(series):
        cx = pad_left + slot_w * (idx + 0.5)
        x_care = round(cx - bar_w - bar_gap / 2, 1)
        x_play = round(cx + bar_gap / 2, 1)
        h_care = max(2, round(care * chart_h / max_val)) if care > 0 else 0
        h_play = max(2, round(play * chart_h / max_val)) if play > 0 else 0
        if h_care > 0:
            y_care = base_y - h_care
            svg_parts.append(
                f'<rect class="trend-bar-care" x="{x_care}" y="{y_care}" width="{bar_w}" height="{h_care}" rx="3">'
                f'<title>{e(label)} 互动/照顾 {e(care)} 次</title></rect>'
            )
            svg_parts.append(
                f'<text class="trend-val" x="{round(x_care + bar_w / 2, 1)}" y="{y_care - 4}" '
                f'text-anchor="middle">{e(care)}</text>'
            )
        if h_play > 0:
            y_play = base_y - h_play
            svg_parts.append(
                f'<rect class="trend-bar-play" x="{x_play}" y="{y_play}" width="{bar_w}" height="{h_play}" rx="3">'
                f'<title>{e(label)} 阅读/游戏 {e(play)} 次</title></rect>'
            )
            svg_parts.append(
                f'<text class="trend-val" x="{round(x_play + bar_w / 2, 1)}" y="{y_play - 4}" '
                f'text-anchor="middle">{e(play)}</text>'
            )
        svg_parts.append(
            f'<text class="trend-label" x="{round(cx, 1)}" y="{base_y + 18}" text-anchor="middle">{e(label)}</text>'
        )
    svg = (
        '<svg class="trend-svg" viewBox="0 0 560 190" role="img" aria-label="近 7 日成长趋势图">'
        + "".join(svg_parts)
        + "</svg>"
    )
    legend = (
        '<div class="trend-legend">'
        '<span class="trend-legend-item"><span class="trend-swatch trend-swatch-care"></span>互动/照顾（喂食 + 问候）</span>'
        '<span class="trend-legend-item"><span class="trend-swatch trend-swatch-play"></span>阅读/游戏（绘本 + 游戏）</span>'
        "</div>"
    )
    return Safe(
        '<div class="card"><h2>成长趋势</h2>'
        '<p class="hint">近 7 日每日互动与阅读游戏柱状图（按设备同步的每日摘要统计）。</p>'
        f'{svg}{legend}</div>'
    )


def voice_duplex_card() -> Safe:
    return Safe(
        '<div class="card"><h2>语音交互与免唤醒直聊</h2>'
        '<dl>'
        '<dt>对话模式</dt><dd><span class="badge ok">全双工实时</span> 支持连续多轮对话与说话中直接开口插话打断</dd>'
        '<dt>免唤醒直聊</dt><dd><span class="badge ok">首页直聊</span> 首页清醒待机可直接开口说话，自动带预录补全首字（睡眠/安静时段/游戏绘本中自动静默）</dd>'
        '<dt>随时开关</dt><dd>直接对团团说「开启免唤醒」或「关闭免唤醒」，也可在设备家长菜单第 2 页切换「直接对话」</dd>'
        '<dt>常用直达口令</dt><dd>「我想上思维课」「我要学英语」「我想学识字」「我想背古诗」「给我讲个故事」</dd>'
        '</dl></div>'
    )


def weekly_growth_digest_card(days: list[dict] | None, state: dict | None, *,
                              ai_insight: dict | None = None,
                              bedtime_diary: dict | None = None) -> Safe:
    """V24/V26: Parent-friendly 7-day growth summary card with daily-cached Gemini insight & diary."""
    from ..growth_plan import build_weekly_growth_digest
    st = state if isinstance(state, dict) else {}
    digest = build_weekly_growth_digest(days=days, thinking=st.get("thinking"), english=st.get("english"))
    insight_html = ""
    if isinstance(ai_insight, dict) and ai_insight.get("text"):
        tag = badge("Gemini 点评", "ok") if ai_insight.get("source") == "gemini" else badge("本地建议", "muted")
        insight_html = f'<dt>AI 陪读顾问 {tag}</dt><dd>{e(ai_insight["text"])}</dd>'
    diary_html = ""
    if isinstance(bedtime_diary, dict) and bedtime_diary.get("text"):
        dtag = badge("Gemini 日记", "ok") if bedtime_diary.get("source") == "gemini" else badge("团团日记", "muted")
        diary_html = f'<dt>今晚晚安日记 {dtag}</dt><dd>{e(bedtime_diary["text"])}</dd>'
    return Safe(
        '<div class="card"><h2>本周成长小结</h2>'
        f'<p><strong>{e(digest["headline"])}</strong></p>'
        '<dl>'
        f'<dt>近 7 天活跃</dt><dd>{e(digest["active_days"])} 天（共读 {e(digest["total_books"])} 本 / 游戏 {e(digest["total_games"])} 次 / 互动照顾 {e(digest["total_cares"])} 次）</dd>'
        f'<dt>累计闯关与词卡</dt><dd>思维课通关 {e(digest["levels_cleared"])} 关（{e(digest["thinking_stars"])} 颗星）/ 英语已学 {e(digest["eng_learned"])} 词（掌握 {e(digest["eng_mastered"])} 词）</dd>'
        f'<dt>亲子陪伴建议</dt><dd>{e(digest["parent_tip"])}</dd>'
        f'{insight_html}{diary_html}'
        '</dl></div>'
    )


def device_overview(d: dict, now: int, tz: str, csrf: str, *,
                    unread_mail: int = 0, prefs: dict | None = None,
                    latest_ota: dict | None = None,
                    ai_insight: dict | None = None,
                    bedtime_diary: dict | None = None) -> Safe:
    device, state = d["device"], d["state"]
    online = is_online(device, now)
    revoke = ""
    if device["status"] == "active":
        revoke = (f'<form method="post" action="/parent/devices/{e(device["device_id"])}/revoke" '
                  f'data-confirm="撤销后设备将无法再连接服务器，且不能恢复，确定撤销吗？">{hidden(csrf)}'
                  f'<button class="danger" type="submit">撤销此设备</button></form>')
    snap = "—"
    pet = Safe('<span class="muted">尚无快照</span>')
    if state:
        snap = f"{clock(state['received_at'], tz)}（{ago(state['received_at'], now)}）"
        pet = pet_summary(state)
    return Safe(f"""{device_tabs(device['device_id'], 'overview', unread_mail=unread_mail)}
{growth_dashboard_card(device['device_id'], d, unread_mail=unread_mail, prefs=prefs)}
{weekly_growth_digest_card(d.get('days'), state, ai_insight=ai_insight, bedtime_diary=bedtime_diary)}
{growth_trend_card(d.get('days'))}
<div class="card"><h2>状态</h2><dl>
<dt>设备 ID</dt><dd>{e(device['device_id'])}</dd>
<dt>设备状态</dt><dd>{badge("在线", "ok") if online else badge(DEVICE_STATUS.get(str(device['status']), str(device['status'])) if device['status'] != 'active' else '离线', 'muted')}</dd>
<dt>最近活跃</dt><dd>{e(clock(device['last_seen_at'], tz))}（{e(ago(device['last_seen_at'], now))}）</dd>
<dt>配对时间</dt><dd>{e(clock(device['enrolled_at'], tz))}</dd>
<dt>最近快照</dt><dd>{e(snap)}</dd>
<dt>电量</dt><dd>{e(battery_text(state))}</dd>
<dt>宠物状态</dt><dd>{pet}</dd>
<dt>英语进度</dt><dd>{english_summary(state)}</dd>
<dt>固件版本</dt><dd>{e(device['fw_version'] or (state or {}).get('fw_version') or '—')}</dd></dl></div>
{ota_status_card(device, state, now, latest_ota=latest_ota)}
{voice_duplex_card()}
<div class="card"><h2>命令回执</h2>
<p class="hint">「修改性格」「清空记忆」需要在设备上由家长确认后才会生效。</p>{command_table(d['commands'], tz)}</div>
<div class="card">{revoke or '<p class="muted">此设备已撤销。</p>'}</div>""")


def pairing_start(csrf: str) -> Safe:
    return Safe(f"""<div class="card"><h2>添加设备</h2>
<ol><li>点击下方「开始配对」。</li>
<li>在 10 分钟内，让设备进入配对流程，设备屏幕会显示 6 位配对码。</li>
<li>在本页输入这 6 位码，设备随后自动完成配对。</li></ol>
<form method="post" action="/parent/pairings">{hidden(csrf)}<button class="primary" type="submit">开始配对</button></form></div>""")


PAIRING_STATES = {"open": "等待设备发起配对", "code_issued": "设备已显示配对码，请输入",
                  "approved": "已批准，等待设备完成", "claimed": "设备已领取，等待确认", "void": "已作废",
                  "expired": "已过期", "done": "已完成", "confirmed": "已完成"}


def pairing_wait(pairing_id: str, state: str | None, csrf: str) -> Safe:
    label = PAIRING_STATES.get(state or "", state or "未知")
    form = ""
    if state in {"open", "code_issued"}:
        form = (f'<form method="post" action="/parent/pairings/{e(pairing_id)}/redeem" autocomplete="off">'
                f'{hidden(csrf)}<label>设备上显示的 6 位配对码'
                f'<input name="code" required maxlength="6" minlength="6" pattern="[0-9]{{6}}" inputmode="numeric" '
                f'autocomplete="one-time-code" autofocus></label>'
                f'<button class="primary" type="submit">提交配对码</button></form>')
        if state == "open":
            form = '<p class="hint">设备尚未发起配对；发起后刷新本页。</p>' + form
    return Safe(f"""<div class="card"><h2>配对进行中</h2><p>当前状态：{badge(label, 'wait' if state in {'open', 'code_issued', 'approved', 'claimed'} else 'muted')}</p>
{form}<p><a href="/parent/pairings/{e(pairing_id)}">刷新状态</a> · <a href="/parent/devices">返回设备列表</a></p></div>""")


# -- profile -----------------------------------------------------------------

def command_line(cmd: dict | None, tz: str) -> Safe:
    if not cmd:
        return Safe("")
    return Safe(f'<p>最近一次「{e(KIND_LABELS.get(cmd["kind"], cmd["kind"]))}」：{status_badge(cmd["status"])}'
                f'（{e(clock(cmd["created_at"], tz))}）</p>')


def profile_page(device: dict, view: dict, tz: str, csrf: str, *,
                 prefs: dict | None = None, cities: Iterable[str] | None = None,
                 voices: Iterable[tuple[str, str]] | None = None, unread_mail: int = 0,
                 habits: dict[str, str] | None = None,
                 habit_specs: Iterable[tuple[str, str]] | None = None) -> Safe:
    device_id = device["device_id"]
    writable = device["status"] == "active"
    options = lambda current: "".join(  # noqa: E731
        f'<option value="{e(t)}"{" selected" if t == current else ""}>{e(TEMPERAMENT_LABELS.get(t, t))}</option>'
        for t in view["temperaments"])
    notice = Safe('<div class="flash warn">更改性格会向设备发出请求，必须由家长在设备上确认后才会生效；'
                  '确认之前设备仍使用原来的性格。</div>')
    cmd = view["commands"]["temperament"]
    if not writable:
        form = '<p class="muted">设备已撤销，不能再修改档案。</p>'
    elif not view["initialized"]:
        form = (f'<form method="post" action="/parent/devices/{e(device_id)}/profile/init">{hidden(csrf)}'
                f'<label>宠物名字（1–6 个汉字，或 1–12 个英文字母）<input name="pet_name" required maxlength="12"></label>'
                f'<label>性格<select name="temperament">{options("gentle")}</select></label>'
                f'<button class="primary" type="submit">初始化档案</button></form>')
    else:
        resend = ""
        if (view["temperament"] != view["temperament_confirmed"] and cmd
                and cmd["status"] in {"rejected", "expired"}):
            resend = ('<button type="submit" name="resend" value="1" formnovalidate>重新请求设备确认</button>')
        form = (f'<form method="post" action="/parent/devices/{e(device_id)}/profile">'
                f'{hidden(csrf, base_rev=view["rev"])}'
                f'<label>宠物名字<input name="pet_name" value="{e(view["pet_name"])}" required maxlength="12"></label>'
                f'<label>性格<select name="temperament">{options(view["temperament"])}</select></label>'
                f'<button class="primary" type="submit">保存</button>{resend}</form>')
    shown = lambda t: TEMPERAMENT_LABELS.get(t, t) if t else "—"  # noqa: E731
    prefs_card = ""
    if prefs is not None and cities is not None and voices is not None:
        cur_city = prefs.get("weather_city") or "上海"
        cur_voice = prefs.get("tts_voice") or ""
        city_opts = "".join(
            f'<option value="{e(c)}"{" selected" if c == cur_city else ""}>{e(c)}</option>'
            for c in cities)
        voice_opts = "".join(
            f'<option value="{e(vid)}"{" selected" if vid == cur_voice else ""}>{e(vlabel)}</option>'
            for vid, vlabel in voices)
        if writable:
            prefs_form = (
                f'<form method="post" action="/parent/devices/{e(device_id)}/prefs">{hidden(csrf)}'
                f'<label>天气城市<select name="weather_city">{city_opts}</select></label>'
                f'<label>播报音色<select name="tts_voice">{voice_opts}</select></label>'
                f'<button class="primary" type="submit">保存偏好</button></form>')
        else:
            prefs_form = '<p class="muted">设备已撤销，不能再修改偏好设置。</p>'
        prefs_card = (
            '<div class="card" id="prefs"><h2>城市天气与播报音色</h2>'
            '<p class="hint">天气查询和日常对话将使用这里选择的城市与播报音色，保存后立即生效。</p>'
            f'{prefs_form}</div>')
    habits_card = ""
    if habits is not None and habit_specs is not None:
        if writable:
            habit_inputs = "".join(
                f'<label>{e(hlabel)}'
                f'<input type="time" name="{e(hkey)}" value="{e(habits.get(hkey, ""))}"></label>'
                for hkey, hlabel in habit_specs
            )
            habits_form = (
                f'<form method="post" action="/parent/devices/{e(device_id)}/habits">{hidden(csrf)}'
                f'<div class="habit-grid">{habit_inputs}</div>'
                f'<button class="primary" type="submit">保存提醒</button></form>'
            )
        else:
            habits_form = '<p class="muted">设备已撤销，不能再修改日常习惯提醒。</p>'
        habits_card = (
            '<div class="card" id="habits"><h2>日常习惯温柔提醒</h2>'
            '<p class="hint">设定时间后，到点前后团团会在陪伴聊天时温柔提醒孩子；留空表示关闭对应提醒。</p>'
            f'{habits_form}</div>'
        )
    return Safe(f"""{device_tabs(device_id, 'profile', unread_mail=unread_mail)}{notice}
<div class="card"><h2>宠物档案</h2><dl>
<dt>名字</dt><dd>{e(view['pet_name'] or '—')}</dd>
<dt>想要的性格</dt><dd>{e(shown(view['temperament']))}</dd>
<dt>设备上已确认的性格</dt><dd>{e(shown(view['temperament_confirmed']))}</dd>
<dt>设备最近上报</dt><dd>{e(shown(view['device_temperament']))}</dd></dl>
{command_line(cmd, tz)}{form}</div>{prefs_card}{habits_card}""")


# -- studio ------------------------------------------------------------------

def studio_page(device: dict, books: list[dict], tz: str, csrf: str, *,
                provider_configured: bool, unread_mail: int = 0) -> Safe:
    device_id = device["device_id"]
    writable = device["status"] == "active"
    mode_hint = (
        "已连接云端故事生成模型，将结合您的主题创作 6 页童话绘本并自动制作配图与音乐盒音效。"
        if provider_configured
        else "当前未配置云端大模型，将使用内置温馨绘本模板生成 6 页定制故事并推送到团团书架。"
    )
    if writable:
        form = (
            f'<form method="post" action="/parent/devices/{e(device_id)}/studio">{hidden(csrf)}'
            '<label>绘本主题（2 至 60 字，必填）'
            '<input name="topic" required minlength="2" maxlength="60" '
            'placeholder="例如：团团学会自己收拾玩具"></label>'
            '<label>主角名字（1 至 10 字，默认团团）'
            '<input name="protagonist" maxlength="10" value="团团" placeholder="团团"></label>'
            '<label>引导小习惯或寓意（可选，最多 40 字）'
            '<input name="moral" maxlength="40" placeholder="例如：玩完玩具要送它们回家"></label>'
            '<label class="check studio-ack">'
            '<input type="checkbox" name="ack_review" value="1" required> '
            '我已确认主题适合孩子，生成后自动推送到团团书架</label>'
            '<button class="primary" type="submit">生成并推送绘本</button></form>'
        )
    else:
        form = '<p class="muted">设备已撤销，不能再生成或推送定制绘本。</p>'

    if books:
        rows = []
        for b in books:
            size_kib = max(1, (int(b.get("bytes", 0)) + 1023) // 1024)
            if b.get("wanted") == "remove":
                st_badge = badge("待移除", "muted")
            else:
                st_label, st_kind = STUDIO_STATE_LABELS.get(b.get("state", ""), (b.get("state", "未知"), "muted"))
                st_badge = badge(st_label, st_kind)
            rows.append(
                f"<tr><td>{e(b.get('title') or '未命名绘本')}</td>"
                f"<td>#{e(b.get('content_id'))}</td>"
                f"<td>{e(size_kib)} KiB</td>"
                f"<td>{st_badge}</td>"
                f"<td>{e(clock(b.get('created_at'), tz))}</td></tr>"
            )
        shelf = (
            '<div class="scroll"><table><thead><tr>'
            '<th>绘本标题</th><th>编号</th><th>大小</th><th>同步状态</th><th>创建时间</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
        )
    else:
        shelf = '<p class="muted">还没有推送过定制绘本。在上方输入一个主题，为孩子创作第一本专属故事吧。</p>'

    return Safe(
        f"{device_tabs(device_id, 'studio', unread_mail=unread_mail)}"
        '<div class="card"><h2>定制绘本工坊</h2>'
        f'<p class="hint">{e(mode_hint)}</p>{form}</div>'
        f'<div class="card"><h2>已推送的绘本</h2>{shelf}</div>'
    )


# -- mailbox -----------------------------------------------------------------

def mailbox_page(device: dict, messages: list[dict], tz: str, csrf: str, senders: Iterable[str], *,
                 unread_mail: int | None = None) -> Safe:
    device_id = device["device_id"]
    writable = device["status"] == "active"
    unread = unread_mail if unread_mail is not None else sum(1 for m in messages if not m.get("read_at"))
    sender_opts = "".join(f'<option value="{e(s)}">{e(s)}</option>' for s in senders)
    if writable:
        compose = (
            f'<form method="post" action="/parent/devices/{e(device_id)}/mailbox">{hidden(csrf)}'
            f'<label>留言人<select name="sender">{sender_opts}</select></label>'
            f'<label>留言内容（最多 140 字）'
            f'<textarea name="text" rows="3" maxlength="140" required '
            f'placeholder="例如：宝贝今天记得按时喝水，晚上回来给你讲故事！"></textarea></label>'
            f'<button class="primary" type="submit">发送留言</button></form>')
    else:
        compose = '<p class="muted">设备已撤销，不能再发送留言。</p>'
    if messages:
        cards = []
        for m in messages:
            is_read = bool(m.get("read_at"))
            item_cls = "mail-item mail-read" if is_read else "mail-item mail-unread"
            status = badge("已听", "ok") if is_read else badge("未读", "warn")
            read_info = f'<p class="hint">已听时间：{e(clock(m.get("read_at"), tz))}</p>' if is_read else ""
            delete_form = (
                f'<form method="post" action="/parent/devices/{e(device_id)}/mailbox/{e(m["id"])}/delete" '
                f'class="mail-actions" data-confirm="确定删除这条留言吗？">{hidden(csrf)}'
                f'<button type="submit" class="btn-sm danger">删除</button></form>')
            cards.append(
                f'<div class="{item_cls}">'
                f'<div class="mail-head"><div class="mail-meta"><strong>{e(m["sender"])}</strong>'
                f'{status}<span class="hint">{e(clock(m.get("created_at"), tz))}</span></div>{delete_form}</div>'
                f'<p class="mail-text">{e(m["text"])}</p>{read_info}</div>')
        history = '<div class="mail-list">' + "".join(cards) + "</div>"
    else:
        history = '<p class="muted">暂无留言。写下第一条暖心留言，团团会在孩子唤醒时提醒查看。</p>'
    return Safe(f"""{device_tabs(device_id, 'mailbox', unread_mail=unread)}
<div class="card"><h2>家长留言条</h2>
<p class="hint">发送后，团团屏幕会亮起「来信」提示；孩子对团团说「听留言」或「有留言吗」，团团就会读给孩子听。</p>
{compose}</div>
<div class="card"><h2>留言记录</h2>{history}</div>""")


# -- open chat (S6) -----------------------------------------------------------

CHAT_REASONS = {"parent": "家长关闭", "model_errors": "大模型 10 分钟内连续出错 3 次，已自动关闭",
                "output_blocked": "今天大模型的回答被本地规则拦下 5 次，已自动关闭"}
CHAT_UNAVAILABLE = {
    "provider_missing": "服务器上还没有配置大模型密钥（providers.env 里的 KID_PET_GEMINI_API_KEY 或 KID_PET_GLM_API_KEY），开关不可用。",
    "tts_audit": "小智服务端的播报出口审计还没完成，开放问答在代码里被禁用。",
}
CHAT_RISK = ("打开后，团团听不懂固定说法时，会把孩子的这句话发到已配置的大模型（Gemini 优先，失败自动回落智谱 GLM）生成回答。"
             "按家长的决定，这里不接内容审核服务，也不让第二个模型复查；只在本机检查长度、电话、地址、链接和敏感词，"
             "不通过就换成固定的话。模型仍可能答错、说出不合适的话。"
             "大模型可以请求板子做下面勾选的动作，板子照样按安静时段、低电量、睡觉和家长菜单的规则决定做不做；"
             "语音不会写记忆、不会加奖励，“喂团团”只打开选菜画面。"
             "大模型连续出错或一天被拦 5 次会自动关闭，需要您在这里重新打开。建议先在大人陪同下试用。")


def _engine_status_card(device_id: str, engine: dict | None, csrf: str, writable: bool) -> Safe:
    if not isinstance(engine, dict):
        return Safe("")
    prim = engine.get("primary") or "none"
    fb = engine.get("fallback") or "none"
    prim_label = f"Gemini ({engine.get('primary_model') or 'gemini-4-hydrogen'})" if prim == "gemini" else "未配置"
    fb_label = f"GLM ({engine.get('fallback_model') or 'glm-4.7-flash'})" if fb == "glm" else "未配置"
    vis_badge = badge("识物已启用", "ok") if engine.get("vision_enabled") else badge("未启用", "muted")
    if engine.get("breaker_open"):
        brk = badge(f"熔断冷却中 ({engine.get('breaker_remaining_s', 0)}s)", "bad")
    else:
        brk = badge("正常", "ok")
    controls = ""
    if writable:
        action = f"/parent/devices/{e(device_id)}/chat"
        controls = (
            f'<div class="row">'
            f'<form method="post" action="{action}/test">{hidden(csrf)}'
            f'<button type="submit">一键测试连通性</button></form>'
            f'<form method="post" action="{action}/reset-breaker">{hidden(csrf)}'
            f'<button type="submit">清除熔断计数</button></form>'
            f'</div>'
        )
    return Safe(
        '<div class="card"><h2>AI 大脑引擎状态</h2><dl>'
        f'<dt>主引擎</dt><dd>{e(prim_label)}</dd>'
        f'<dt>多模态识物</dt><dd>{vis_badge}</dd>'
        f'<dt>自动回落备用</dt><dd>{e(fb_label)}</dd>'
        f'<dt>熔断器</dt><dd>{brk}</dd>'
        f'<dt>连续错误数</dt><dd>{e(engine.get("consecutive_failures", 0))}</dd>'
        f'</dl>{controls}</div>'
    )


def chat_page(device: dict, view: dict, labels: dict[str, str], tz: str, csrf: str, *,
              unread_mail: int = 0, engine: dict | None = None) -> Safe:
    device_id = device["device_id"]
    writable = device["status"] == "active"
    on = view["open_chat"]
    state = badge("已打开", "ok") if on else badge("已关闭", "muted")
    reason = ""
    if not on and view.get("open_chat_disabled_reason"):
        reason_code = str(view["open_chat_disabled_reason"])
        label = CHAT_REASONS.get(reason_code, reason_code)
        kind = "bad" if reason_code != "parent" else "muted"
        reason = (f'<dt>关闭原因</dt><dd>{badge(label, kind)}</dd>'
                  f'<dt>关闭时间</dt><dd>{e(clock(view.get("open_chat_disabled_at"), tz))}</dd>')
    unavailable = view.get("open_chat_unavailable")
    action = f"/parent/devices/{e(device_id)}/chat"
    if not writable:
        switch = '<p class="muted">设备已撤销，不能再修改。</p>'
    elif on:
        switch = (f'<form method="post" action="{action}/disable">{hidden(csrf, base_rev=view["rev"])}'
                  f'<button type="submit">关闭开放问答</button></form>')
    else:
        grey = " disabled" if unavailable else ""
        why = f'<p class="flash warn">{e(CHAT_UNAVAILABLE.get(unavailable, unavailable))}</p>' if unavailable else ""
        switch = (f'{why}<form method="post" action="{action}/enable">{hidden(csrf, base_rev=view["rev"])}'
                  f'<fieldset{grey}><legend>打开前请重新验证</legend>'
                  f'<label><input type="checkbox" name="ack" value="1" required> 我已阅读上面的风险说明</label>'
                  f'<label>密码<input name="password" type="password" required maxlength="256" '
                  f'autocomplete="current-password"></label>'
                  f'<label>动态验证码（6 位）<input name="otp" required maxlength="6" inputmode="numeric" '
                  f'autocomplete="one-time-code"></label>'
                  f'<button class="primary" type="submit"{grey}>打开开放问答</button></fieldset></form>')
    chosen = set(view["llm_actions"])
    boxes = "".join(
        f'<label class="check"><input type="checkbox" name="act_{e(a)}" value="1"'
        f'{" checked" if a in chosen else ""}{"" if writable else " disabled"}> {e(text)}</label>'
        for a, text in labels.items())
    step_up = ('<fieldset><legend>新增动作时需要重新验证（只取消勾选可以不填）</legend>'
               '<label>密码<input name="password" type="password" maxlength="256" '
               'autocomplete="current-password"></label>'
               '<label>动态验证码（6 位）<input name="otp" maxlength="6" inputmode="numeric" '
               'autocomplete="one-time-code"></label></fieldset>')
    actions = (f'<form method="post" action="{action}/actions">{hidden(csrf, base_rev=view["rev"])}'
               f'{boxes}'
               + (step_up + '<button type="submit">保存动作</button>' if writable else "") + '</form>')
    return Safe(f"""{device_tabs(device_id, 'chat', unread_mail=unread_mail)}
{_engine_status_card(device_id, engine, csrf, writable)}
<div class="card"><h2>开放问答</h2><dl><dt>状态</dt><dd>{state}</dd>{reason}</dl>
<div class="flash warn">{e(CHAT_RISK)}</div>{switch}</div>
<div class="card"><h2>允许大模型执行的动作</h2>
<p class="muted">只有勾选的动作会交给大模型；默认不勾“睡觉”。板子仍按自己的规则决定是否执行。</p>{actions}</div>""")


# -- memory ------------------------------------------------------------------

def memory_page(device: dict, view: dict, tz: str, csrf: str, *, unread_mail: int = 0) -> Safe:
    device_id = device["device_id"]
    clear = view["memory_clear"]
    tomb = clear["state"] in {"pending", "rejected", "expired"}
    clear_state = str(clear["state"])
    state_line = f'清空状态：{badge(CLEAR_LABELS.get(clear_state, clear_state), "warn" if tomb else "muted")}'
    if tomb:
        state_line += ("（墓碑已启用：服务器暂不接收设备上传的记忆。）")
    if clear.get("command"):
        state_line += f' 回执：{status_badge(clear["command"]["status"])}'
    actions = ""
    if device["status"] == "active":
        if clear["state"] == "pending":
            actions = '<p class="muted">已向设备发出清空请求，请在设备上确认。</p>'
        else:
            actions = (f'<form method="post" action="/parent/devices/{e(device_id)}/memory/clear" '
                       f'data-confirm="服务器上的记忆和每日摘要会立即删除，并请求设备清空，确定吗？">{hidden(csrf)}'
                       f'<button class="danger" type="submit">清空记忆</button></form>')
        if clear.get("device_memory_not_cleared"):
            actions += (f'<form method="post" action="/parent/devices/{e(device_id)}/memory/resume">{hidden(csrf)}'
                        f'<p class="hint">设备没有清空记忆。恢复同步后，服务器会重新接收设备上的记忆。</p>'
                        f'<button type="submit">恢复同步</button></form>')
    warnings = "".join(f'<div class="flash warn">{e(w)}</div>' for w in view["warnings"])
    mem = view["memory"]
    if mem:
        likes = "".join(f"<li>{e(like['topic'] or '（未知）')}：{e(like['label'] or '（未知）')}</li>" for like in mem["likes"]) \
            or "<li class=muted>暂无</li>"
        books = "".join(
            f"<li>{e(b['title'] or KNOWN_BOOK_TITLES.get(b['content_id']) or ('书 #' + str(b['content_id'])))}</li>"
            for b in mem["recent_books"]) or "<li class=muted>暂无</li>"
        miles = "".join(f"<li>{e(MILESTONE_LABELS.get(m, m))}</li>" for m in mem["growth"]["milestones"]) \
            or "<li class=muted>暂无</li>"
        earned_stickers = mem.get("stickers") or []
        sticker_chips = " ".join(
            str(badge(STICKER_LABELS.get(s.get("name") or "", f"贴纸 #{s['id']}"), "ok"))
            for s in earned_stickers) or '<span class="muted">暂无点亮的贴纸</span>'
        g, t = mem["growth"], mem["today"]
        body = (f'<div class="card"><h2>记忆</h2><dl><dt>今日</dt><dd>喂食 {e(t["feeds"])} · 问候 {e(t["greetings"])} · '
                f'读书 {e(t["books"])} · 游戏 {e(t["games"])}</dd>'
                f'<dt>成长</dt><dd>读完 {e(g["books_finished"])} 本书 · 完成 {e(g["games_completed"])} 个游戏 · '
                f'活跃 {e(g["active_days"])} 天</dd></dl>'
                f'<h3>成长贴纸（{len(earned_stickers)} / {len(STICKER_LABELS)}）</h3><p>{sticker_chips}</p>'
                f'<h3>喜好</h3><ul>{likes}</ul><h3>最近读过</h3><ul>{books}</ul><h3>里程碑</h3><ul>{miles}</ul></div>')
    else:
        body = '<div class="card"><h2>记忆</h2><p class="muted">服务器上没有记忆。</p></div>'
    days = ""
    if view["days"]:
        rows = "".join(f"<tr><td>{e(clock(d['day'] * 86400, 'UTC')[:10])}</td><td>{e(d['feeds'])}</td>"
                       f"<td>{e(d['greetings'])}</td><td>{e(d['books'])}</td><td>{e(d['games'])}</td></tr>"
                       for d in view["days"])
        days = ('<div class="card"><h2>每日摘要</h2><div class="scroll"><table><thead><tr><th>日期</th><th>喂食</th>'
                f'<th>问候</th><th>读书</th><th>游戏</th></tr></thead><tbody>{rows}</tbody></table></div></div>')
    english_card = english_progress_card(view.get("english"))
    thinking_card = thinking_progress_card(view.get("thinking"))
    plan_card = ""
    if view.get("thinking") or view.get("english") or view.get("memory"):
        from ..growth_plan import build_daily_growth_plan
        plan = build_daily_growth_plan(view.get("thinking"), view.get("english"), view.get("memory"))
        plan_card = str(daily_growth_plan_card(plan))
    return Safe(f"""{device_tabs(device_id, 'memory', unread_mail=unread_mail)}{warnings}
<div class="card"><h2>清空记忆</h2><p class="hint">清空需要在设备上由家长确认后才会真正生效。</p>
<p>{state_line}</p>{actions}</div>{plan_card}{body}{thinking_card}{english_card}{days}""")


# -- notes -------------------------------------------------------------------

def notes_page(device: dict, notes: dict | None, tz: str, csrf: str, values: dict | None = None, *,
               unread_mail: int = 0) -> Safe:
    device_id = device["device_id"]
    if notes is None:
        return Safe(f'{device_tabs(device_id, "notes", unread_mail=unread_mail)}<div class="card"><p class="muted">'
                    "未配置备注加密密钥（KID_PET_NOTES_KEY），备注功能不可用。</p></div>")
    v = values or {"nickname": notes["nickname"] or "", "birthday": notes["birthday"] or "",
                   "note": notes["note"] or ""}
    form = ""
    if device["status"] == "active":
        form = (f'<form method="post" action="/parent/devices/{e(device_id)}/notes">{hidden(csrf)}'
                f'<label>孩子昵称（最多 20 字）<input name="nickname" maxlength="20" value="{e(v["nickname"])}"></label>'
                f'<label>生日（月-日，如 03-15，不含年份）<input name="birthday" maxlength="5" value="{e(v["birthday"])}"></label>'
                f'<label>备注（最多 500 字）<textarea name="note" rows="5" maxlength="500">{e(v["note"])}</textarea></label>'
                f'<button class="primary" type="submit">保存备注</button></form>')
    delete = ""
    if notes["exists"]:
        delete = (f'<form method="post" action="/parent/devices/{e(device_id)}/notes/delete" '
                  f'data-confirm="确定删除这份备注吗？">{hidden(csrf)}'
                  f'<button class="danger" type="submit">删除备注</button></form>')
    return Safe(f"""{device_tabs(device_id, 'notes', unread_mail=unread_mail)}
<div class="card"><h2>家长备注</h2>
<p class="hint">备注加密存储，只在家长面板里读写，不会同步给设备或语音服务。</p>
<p>最近更新：{e(clock(notes['updated_at'], tz))}</p>{form}</div>
<div class="card">{delete or '<p class="muted">尚无备注。</p>'}</div>""")


# -- audit -------------------------------------------------------------------

def audit_page(rows: list[dict], tz: str, page: int, more: bool) -> Safe:
    if not rows:
        return Safe('<div class="card"><p class="muted">暂无记录。</p></div>')
    body = "".join(
        f"<tr><td>{e(clock(r['at'], tz))}</td><td>{e(r['actor'])}</td><td>{e(r['action'])}</td>"
        f"<td>{e(r['target'])}</td><td>{e(r['result'])}</td><td>{e(r['ip'] or '—')}</td></tr>" for r in rows)
    pager = []
    if page > 1:
        pager.append(f'<a href="/parent/audit?page={page - 1}">上一页</a>')
    if more:
        pager.append(f'<a href="/parent/audit?page={page + 1}">下一页</a>')
    return Safe('<div class="card"><p class="hint">只读。仅记录操作类型，不含密码、令牌或备注内容。</p><div class="scroll"><table>'
                '<thead><tr><th>时间</th><th>操作者</th><th>操作</th><th>对象</th><th>结果</th><th>IP</th></tr></thead>'
                f'<tbody>{body}</tbody></table></div><p class="pager">{" · ".join(pager)}</p></div>')


# -- unified hub (one pet, two screens) --------------------------------------

def hub_page(
    state: dict,
    policy: dict,
    gallery: list[dict],
    tz: str,
    csrf: str,
    *,
    books: list[dict] | None = None,
    mastery: list[dict] | None = None,
    engine: dict | None = None,
    memory_cards: list[dict] | None = None,
    quota_rows: list[dict] | None = None,
    nl_audits: list[dict] | None = None,
    progressive_books: list[dict] | None = None,
    daily_plan: dict | None = None,
) -> Safe:
    presence = state.get("presence") or {}
    terminals = presence.get("terminals") or {}
    tv_fg = bool(presence.get("tv_foreground"))
    wake_badge = badge("电视优先", "wait") if tv_fg else badge("墨水屏优先", "ok")

    kpis = "".join(
        f'<div class="kpi"><span class="kpi-val" data-live-kpi="{e(kkey)}">{e(val)}</span><span class="kpi-label">{e(lbl)}</span></div>'
        for kkey, lbl, val in (
            ("total_stars", "累计星星", state.get("total_stars", 0)),
            ("books_finished", "读完绘本", state.get("books_finished", 0)),
            ("games_completed", "完成游戏", state.get("games_completed", 0)),
            ("eye_care_stars", "护眼星星", state.get("eye_care_stars", 0)),
        )
    )

    if terminals:
        term_rows = "".join(
            "<tr>"
            f"<td>{e(tid)}</td>"
            f"<td>{e(info.get('scene', 'Home'))}</td>"
            f"<td>{badge('前台', 'ok') if info.get('foreground') else badge('后台', 'muted')}</td>"
            f"<td>{badge('说话中', 'wait') if info.get('speaking') else badge('安静', 'muted')}</td>"
            f"<td>{e(info.get('page', 0))}</td>"
            "</tr>"
            for tid, info in sorted(terminals.items())
        )
        term_table = (
            '<div class="scroll"><table><thead><tr>'
            "<th>终端</th><th>当前场景</th><th>前后台</th><th>语音</th><th>页码</th>"
            f"</tr></thead><tbody>{term_rows}</tbody></table></div>"
        )
    else:
        term_table = '<p class="muted">暂无在线终端心跳（15 秒内上报的心跳会实时显示在这里）。</p>'

    launch_btns = "".join(
        f'<form method="post" action="/parent/hub/launch" class="inline-form">'
        f"{hidden(csrf, action=act)}"
        f'<button type="submit" class="btn-sm">{e(lbl)}</button></form>'
        for act, lbl in HUB_LAUNCH_ACTIONS
    )

    focus_cur = policy.get("ai_focus_mode", "balanced")
    focus_opts = "".join(
        f'<option value="{e(k)}"{" selected" if focus_cur == k else ""}>{e(lbl)}</option>'
        for k, lbl in HUB_FOCUS_OPTIONS
    )
    pace_cur = policy.get("daily_plan_pace", "standard")
    pace_opts = "".join(
        f'<option value="{e(k)}"{" selected" if pace_cur == k else ""}>{e(lbl)}</option>'
        for k, lbl in HUB_PACE_OPTIONS
    )
    eye_checked = " checked" if policy.get("eye_care_enabled", True) else ""
    limit_min = int(policy.get("session_limit_min", 20))
    used_min = int(policy.get("today_used_min", 0))
    extra_min = int(policy.get("extra_granted_min", 0))

    if gallery:
        cards = []
        for item in gallery:
            iid = str(item.get("item_id") or "")
            src = str(item.get("source_terminal") or "")
            if src == "board_inkpad":
                src_badge = badge("5.65寸涂鸦", "ok")
            elif src == "board_treasure":
                src_badge = badge("寻宝战利品", "warn")
            elif "draw" in src or "tv" in src:
                src_badge = badge("电视涂鸦", "wait")
            else:
                src_badge = badge("随身拍", "ok")
            title = str(item.get("title") or "团团的小发现")
            comment = str(item.get("ai_comment") or "")
            when = clock(item.get("created_at"), tz)
            comment_html = f'<p class="muted">{e(comment)}</p>' if comment else ""
            cards.append(
                f'<div class="gallery-card">'
                f'<img src="/parent/hub/gallery/{e(iid)}/image" alt="{e(title)}" loading="lazy">'
                f'<div class="gallery-meta"><div class="row">{src_badge}'
                f'<span class="hint">{e(when)}</span></div>'
                f'<div class="gallery-title">{e(title)}</div>{comment_html}'
                f'<form method="post" action="/parent/hub/gallery/{e(iid)}/to-book" class="inline-form">'
                f"{hidden(csrf, title=title)}"
                '<button type="submit" class="btn-sm">变成绘本</button></form></div></div>'
            )
        gallery_html = f'<div class="gallery-grid">{"".join(cards)}</div>'
    else:
        gallery_html = '<p class="muted">还没有作品，在电视魔法画板保存画作或用墨水屏随身拍后会自动汇总到这里。</p>'

    eng = engine or {}
    eng_model = str(eng.get("model") or eng.get("active") or "未配置")
    eng_ok = bool(eng.get("configured", False))
    eng_tripped = bool(eng.get("breaker_open", False))
    eng_badge = badge("运行正常", "ok") if (eng_ok and not eng_tripped) else (badge("熔断降级中", "warn") if eng_tripped else badge("离线兜底", "muted"))
    eng_card = (
        '<div class="card">'
        f'<div class="row"><h2>AI 统一大脑状态</h2><div>{eng_badge}</div></div>'
        f'<p>当前主引擎: <strong>{e(eng_model)}</strong> | 电视与墨水屏共用 CT 108 单一记忆会话（tuantuan-main）。</p>'
        "</div>"
    )

    book_list = books or []
    if book_list:
        book_rows = "".join(
            "<tr>"
            f"<td>{e(b.get('title') or b.get('book_id'))}</td>"
            f"<td>{e(b.get('page_count', 0))} 页</td>"
            f"<td>{badge('已就绪', 'ok') if b.get('kpb2_status') == 'ready' else badge(str(b.get('kpb2_status') or '待编译'), 'muted')}</td>"
            "<td>"
            + (
                f'<form method="post" action="/parent/hub/books/{e(b.get("book_id"))}/push" class="inline-form">'
                f"{hidden(csrf, title=str(b.get('title') or b.get('book_id')))}"
                '<button type="submit" class="btn-sm">推到墨水屏</button></form>'
                if b.get("kpb2_status") == "ready" else ""
            )
            + "</td></tr>"
            for b in book_list
        )
        books_html = (
            '<div class="scroll"><table><thead><tr>'
            "<th>绘本标题</th><th>页数</th><th>KPB2 状态</th><th>操作</th>"
            f"</tr></thead><tbody>{book_rows}</tbody></table></div>"
        )
    else:
        books_html = '<p class="muted">暂无共享绘本。在电视端翻开 PDF/图集绘本后会自动编译入库并出现在这里。</p>'

    mastery_list = mastery or []
    today_ymd = clock(state.get("updated_at") or 0, tz)[:10] if state.get("updated_at") else ""
    m_total = len(mastery_list)
    m_mastered = sum(1 for m in mastery_list if int(m.get("mastery_score") or 0) >= 75)
    m_due = sum(
        1 for m in mastery_list
        if int(m.get("mastery_score") or 0) < 75 and (not m.get("next_review_date") or (today_ymd and m.get("next_review_date") <= today_ymd))
    )
    weak_words = [m for m in sorted(mastery_list, key=lambda x: int(x.get("mastery_score") or 0)) if int(m.get("mastery_score") or 0) < 75][:8]
    weak_html = (
        "<p>" + " ".join(badge(f"{m.get('card_id')} ({int(m.get('mastery_score') or 0)}%)", "warn") for m in weak_words) + "</p>"
        if weak_words else '<p class="muted">暂无薄弱词卡，继续在电视闪卡里练习吧。</p>'
    )
    mastery_kpis = "".join(
        f'<div class="kpi"><span class="kpi-val">{e(val)}</span><span class="kpi-label">{e(lbl)}</span></div>'
        for lbl, val in (
            ("追踪词卡", m_total),
            ("已熟练", m_mastered),
            ("待复习", m_due),
            ("共享绘本", len(book_list)),
        )
    )

    mem_list = memory_cards or []
    if mem_list:
        mem_rows = "".join(
            "<tr>"
            f"<td>{badge(str(c.get('category_label') or c.get('category') or '备忘'), 'wait' if c.get('pinned') else 'muted')}</td>"
            f"<td>{e(c.get('content'))}</td>"
            f"<td>{e(c.get('source'))}</td>"
            "<td>"
            f'<form method="post" action="/parent/hub/memory/{e(c.get("id"))}/pin" class="inline-form">'
            f"{hidden(csrf)}"
            f'<button type="submit" class="btn-sm">{"取消置顶" if c.get("pinned") else "置顶"}</button></form> '
            f'<form method="post" action="/parent/hub/memory/{e(c.get("id"))}/delete" class="inline-form">'
            f"{hidden(csrf)}"
            '<button type="submit" class="btn-sm">删除</button></form>'
            "</td></tr>"
            for c in mem_list
        )
        mem_html = (
            '<div class="scroll"><table><thead><tr>'
            "<th>分类</th><th>记忆内容</th><th>来源</th><th>操作</th>"
            f"</tr></thead><tbody>{mem_rows}</tbody></table></div>"
        )
    else:
        mem_html = '<p class="muted">还没有沉淀长期记忆卡片，可手动新增或点击下方提炼近期互动。</p>'

    nl_list = nl_audits or []
    if nl_list:
        nl_rows = "".join(
            "<tr>"
            f"<td>{e(a.get('instruction'))}</td>"
            f"<td>{e(a.get('summary'))}</td>"
            f"<td>{badge('已撤销', 'muted') if a.get('rolled_back') else badge('已生效', 'ok')}</td>"
            "<td>"
            + (
                ""
                if a.get("rolled_back")
                else f'<form method="post" action="/parent/hub/nl/{e(a.get("id"))}/rollback" class="inline-form">'
                     f"{hidden(csrf)}<button type=\"submit\" class=\"btn-sm\">撤销</button></form>"
            )
            + "</td></tr>"
            for a in nl_list
        )
        nl_html = (
            '<div class="scroll"><table><thead><tr>'
            "<th>家长指令</th><th>执行摘要</th><th>状态</th><th>操作</th>"
            f"</tr></thead><tbody>{nl_rows}</tbody></table></div>"
        )
    else:
        nl_html = '<p class="muted">暂无自然语言控场记录。</p>'

    q_list = quota_rows or []
    if q_list:
        q_rows = "".join(
            "<tr>"
            f"<td>{e(q.get('label') or q.get('bucket'))}</td>"
            f"<td>{e(q.get('used', 0))} / {e(q.get('limit', 0))}</td>"
            f"<td>{badge('充足', 'ok') if int(q.get('remaining', 0)) > 0 else badge('已熔断兜底', 'warn')}</td>"
            "</tr>"
            for q in q_list
        )
        quota_html = (
            '<div class="scroll"><table><thead><tr>'
            "<th>能力通道</th><th>今日已用 / 上限</th><th>状态</th>"
            f"</tr></thead><tbody>{q_rows}</tbody></table></div>"
        )
    else:
        quota_html = '<p class="muted">配额记录暂未初始化。</p>'

    pb_list = progressive_books or []
    pb_generating = any(b.get("status") == "generating" for b in pb_list)
    if pb_list:
        pb_rows = "".join(
            "<tr>"
            f"<td>{e(b.get('title') or b.get('book_id'))}</td>"
            f"<td>{e(b.get('ready_pages', 0))} / {e(b.get('page_count', 0))} 页</td>"
            f"<td>{badge('已同步KPB2', 'ok') if b.get('kpb2_ready') else (badge('生成失败', 'bad') if b.get('status') == 'error' else badge('绘制配音中', 'wait'))}</td>"
            "<td>"
            + (
                f'<form method="post" action="/parent/hub/books/{e(b.get("book_id"))}/push" class="inline-form">'
                f"{hidden(csrf, title=str(b.get('title') or b.get('book_id')))}"
                '<button type="submit" class="btn-sm">推到墨水屏</button></form> '
                if b.get("kpb2_ready") else ""
            )
            + f'<form method="post" action="/parent/hub/progressive-book/{e(b.get("book_id"))}/delete" class="inline-form" data-confirm="确定删除这本 AI 有声绘本吗？">'
            f"{hidden(csrf)}"
            '<button type="submit" class="btn-sm">删除</button></form>'
            "</td></tr>"
            for b in pb_list
        )
        pb_html = (
            '<div class="scroll"><table><thead><tr>'
            "<th>AI 绘本标题</th><th>进度</th><th>状态</th><th>操作</th>"
            f"</tr></thead><tbody>{pb_rows}</tbody></table></div>"
        )
    else:
        pb_html = '<p class="muted">还没有 AI 插画有声绘本，可在下方输入主题或点击画廊照片的变成绘本一键创作。</p>'

    pb_card_attr = ' data-auto-refresh="6"' if pb_generating else ""
    pb_status_badge = badge("后台绘制中，页面每 6 秒自动刷新", "wait") if pb_generating else badge(f"{len(pb_list)} 本", "muted")
    nl_details = (
        f'<details class="sub-fold"><summary>查看近期控场记录（{len(nl_list)} 条）</summary>{nl_html}</details>'
        if nl_list else nl_html
    )

    if daily_plan and daily_plan.get("steps"):
        dp_steps = "".join(
            "<tr>"
            f"<td>{badge(str(s.get('slot') or '步骤'), 'ok')}</td>"
            f"<td><strong>{e(s.get('title'))}</strong><br><span class=\"muted\">{e(s.get('detail'))}</span></td>"
            f"<td>{e(s.get('minutes', 3))} 分钟</td>"
            "<td>"
            f'<form method="post" action="/parent/hub/launch" class="inline-form">'
            f"{hidden(csrf, action=str(s.get('tv_action') or 'OpenBookShelf'))}"
            '<button type="submit" class="btn-sm">在电视启动</button></form>'
            "</td></tr>"
            for s in daily_plan["steps"]
        )
        dp_src = badge("AI 定制", "ok") if daily_plan.get("source") == "neon" else badge("本地编排", "muted")
        dp_card = (
            '<div class="card">'
            '<div class="row"><h2>AI 自适应今日 10 分钟领学计划</h2>'
            f'<div>{dp_src} '
            '<form method="post" action="/parent/hub/daily-plan/refresh" class="inline-form">'
            f'{hidden(csrf)}<button type="submit" class="btn-sm">刷新今日计划</button></form></div></div>'
            f'<p><strong>{e(daily_plan.get("headline"))}</strong>（约 {e(daily_plan.get("total_minutes", 10))} 分钟）</p>'
            f'<p class="hint">陪伴建议：{e(daily_plan.get("parent_tip"))} | 睡前接力：{e(daily_plan.get("board_handoff_hint"))}</p>'
            '<div class="scroll"><table><thead><tr>'
            "<th>环节</th><th>内容</th><th>时长</th><th>联动</th>"
            f"</tr></thead><tbody>{dp_steps}</tbody></table></div></div>"
        )
    else:
        dp_card = ""

    remote_btns = "".join(
        f'<form method="post" action="/parent/hub/remote" class="inline-form">'
        f"{hidden(csrf, key=rkey)}"
        f'<button type="submit" class="btn-sm">{e(rlbl)}</button></form>'
        for rkey, rlbl in (
            ("BACK", "返回"),
            ("PREV", "上一页"),
            ("CONFIRM", "确定"),
            ("PAUSE", "暂停/继续"),
            ("NEXT", "下一页"),
            ("HOME", "回树屋"),
        )
    )
    nl_presets = "".join(
        f'<button type="button" class="chip-btn" data-nl-preset="{e(preset)}">{e(lbl)}</button>'
        for lbl, preset in (
            ("护眼20分钟", "单次限制20分钟，护眼优先"),
            ("20:30切墨水屏", "每晚20:30准时切墨水屏睡前故事"),
            ("重点练英语", "这周重点练英语单词，轻松一点"),
            ("立刻睡前故事", "现在立刻把睡前故事交给床头墨水屏，大电视休息"),
        )
    )

    return Safe(f"""
<div class="hub-console" data-hub-console="1" data-live-url="/parent/hub/live">
  <nav class="hub-tabbar" role="tablist" aria-label="控制台分页">
    <button type="button" class="hub-tab on" data-hub-tab="live" role="tab" aria-selected="true">实况</button>
    <button type="button" class="hub-tab" data-hub-tab="studio" role="tab" aria-selected="false">画廊绘本</button>
    <button type="button" class="hub-tab" data-hub-tab="growth" role="tab" aria-selected="false">成长记忆</button>
    <button type="button" class="hub-tab" data-hub-tab="control" role="tab" aria-selected="false">控场设置</button>
  </nav>

  <section class="hub-pane on" data-hub-pane="live">
    <div class="card hero-card">
      <div class="row">
        <h2>双端实时状态与唤醒仲裁</h2>
        <div class="live-badges">
          <span class="badge ok" data-live-status="1">实时待机</span>
          <span data-live-wake="1">{wake_badge}</span>
        </div>
      </div>
      <div class="kpi-grid">{kpis}</div>
      <p class="hint">统一档案版本: rev <span data-live-kpi="revision">{e(state.get('revision', 0))}</span> | 电视前台时由电视响应你好团团，墨水屏自动退让。</p>
      <div data-live-terms="1">{term_table}</div>
    </div>

    <div class="card">
      <h2>家长一句话控场（立即生效，支持撤销）</h2>
      <p class="hint">像发微信一样对团团下指令，自动解析策略与备忘并支持一键回滚。</p>
      <div class="chip-row">{nl_presets}</div>
      <form method="post" action="/parent/hub/nl" class="nl-chat-form">
        {hidden(csrf)}
        <label>输入自然语言育儿指令<input name="instruction" maxlength="300" data-nl-input="1" placeholder="例如：这周重点练刷牙，每晚20:30切墨水屏睡前故事"></label>
        <button type="submit" class="primary">立即生效</button>
      </form>
      {nl_details}
    </div>

    <details class="card fold" open>
      <summary><span class="fold-title">一键联动、手机遥控与跨端接力</span>{badge("电视 / 5.65寸", "ok")}</summary>
      <div class="fold-body">
        <h3>客厅电视快捷遥控</h3>
        <div class="hub-actions">{remote_btns}</div>
        <h3>电视模块直达</h3>
        <div class="hub-actions">{launch_btns}</div>
        <h3>双屏接力与随身寻宝</h3>
        <div class="hub-actions">
          <form method="post" action="/parent/hub/board-treasure" class="inline-form">
            {hidden(csrf, mode="mixed")}
            <button type="submit" class="primary">让 5.65 寸发起随身寻宝</button>
          </form>
        </div>
        <form method="post" action="/parent/hub/handoff">
          {hidden(csrf)}
          <label>接力标题（可选）<input name="title" maxlength="40" value="晚安故事时间"></label>
          <button type="submit" class="primary">交给墨水屏床头继续听</button>
        </form>
      </div>
    </details>
  </section>

  <section class="hub-pane" data-hub-pane="studio">
    <details class="card fold" open>
      <summary><span class="fold-title">双端统一画廊（电视画作与 5.65 寸随身拍）</span>{badge(f"{len(gallery)} 张", "ok" if gallery else "muted")}</summary>
      <div class="fold-body">
        {gallery_html}
      </div>
    </details>

    <div class="card"{pb_card_attr}>
      <div class="row"><h2>AI 插画有声绘本工坊（彩色 + 墨水屏）</h2><div>{pb_status_badge}</div></div>
      <p class="hint">自动编写简短剧本、绘制插画、情感配音并同步打包墨水屏 KPB2。</p>
      <form method="post" action="/parent/hub/progressive-book">
        {hidden(csrf)}
        <div class="hub-grid-2">
          <label>绘本主题<input name="topic" maxlength="80" placeholder="例如：小橘猫和会发光的恐龙蛋" required></label>
          <label>主角名字<input name="protagonist" maxlength="12" value="团团"></label>
          <label>页数（2 至 6 页）<input type="number" name="page_count" min="2" max="6" value="4"></label>
          <label>完成后自动推给墨水屏<span class="check"><input type="checkbox" name="auto_push_board" value="1" checked>自动推送</span></label>
        </div>
        <button type="submit" class="primary">开始创作双屏有声绘本</button>
      </form>
      {pb_html}
    </div>

    <details class="card fold">
      <summary><span class="fold-title">共享绘本书库与双语词卡进度</span>{badge(f"{len(book_list)} 本", "muted")}</summary>
      <div class="fold-body">
        <h3>共享绘本书库（点击直推 5.65 寸屏）</h3>
        {books_html}
        <h3>双语词卡掌握度摘要</h3>
        <div class="kpi-grid">{mastery_kpis}</div>
        {weak_html}
      </div>
    </details>
  </section>

  <section class="hub-pane" data-hub-pane="growth">
    {dp_card}
    <details class="card fold" open>
      <summary><span class="fold-title">团团记住的事（跨端双层记忆）</span>{badge(f"{len(mem_list)} 条", "wait" if mem_list else "muted")}</summary>
      <div class="fold-body">
        <div class="row">
          <span class="hint">置顶记忆会在电视和 5.65 寸墨水屏对话时优先注入。</span>
          <form method="post" action="/parent/hub/memory/distill" class="inline-form">
            {hidden(csrf)}
            <button type="submit" class="btn-sm">提炼近期记忆</button>
          </form>
        </div>
        <form method="post" action="/parent/hub/memory/add" class="mem-form">
          {hidden(csrf)}
          <div class="hub-grid-2">
            <label>分类<select name="category">
              <option value="parent_note">家长备忘</option>
              <option value="interest">兴趣偏好</option>
              <option value="habit">习惯养成</option>
              <option value="weakness">学习薄弱点</option>
              <option value="curiosity">好奇心问题</option>
              <option value="episode">近期小事</option>
            </select></label>
            <label>置顶提醒<span class="check"><input type="checkbox" name="pinned" value="1" checked>每次对话优先注入</span></label>
          </div>
          <label>新增记忆内容<input name="content" maxlength="120" placeholder="例如：周六要去动物园看大熊猫"></label>
          <button type="submit" class="primary">记住这条</button>
        </form>
        {mem_html}
      </div>
    </details>
  </section>

  <section class="hub-pane" data-hub-pane="control">
    <details class="card fold" open>
      <summary><span class="fold-title">电视护眼与时长管控</span>{badge(f"上限 {limit_min} 分钟", "wait")}</summary>
      <div class="fold-body">
        <div class="row">
          <p>今日已用 <strong>{e(used_min)}</strong> 分钟 | 单次上限 <strong>{e(limit_min)}</strong> 分钟 | 已额外加时 <strong>{e(extra_min)}</strong> 分钟</p>
          <form method="post" action="/parent/hub/policy/extend" class="inline-form">
            {hidden(csrf)}
            <button type="submit" class="btn-sm">+10 分钟</button>
          </form>
        </div>
        <form method="post" action="/parent/hub/policy">
          {hidden(csrf)}
          <div class="hub-grid-2">
            <label>单次观看上限（5 至 120 分钟）<input type="number" name="session_limit_min" min="5" max="120" value="{e(limit_min)}"></label>
            <label>今日护眼开关<span class="check"><input type="checkbox" name="eye_care_enabled" value="1"{eye_checked}>启用距离与时长护眼</span></label>
            <label>晚安安静开始（HH:MM）<input type="text" name="quiet_start" maxlength="5" value="{e(policy.get('quiet_start', '21:00'))}"></label>
            <label>晚安安静结束（HH:MM）<input type="text" name="quiet_end" maxlength="5" value="{e(policy.get('quiet_end', '07:00'))}"></label>
            <label>AI 领学侧重<select name="ai_focus_mode">{focus_opts}</select></label>
            <label>每日学习节奏<select name="daily_plan_pace">{pace_opts}</select></label>
          </div>
          <button type="submit" class="primary">保存护眼与策略</button>
        </form>
      </div>
    </details>

    <details class="card fold" open>
      <summary><span class="fold-title">AI 统一大脑状态与 Gemini 今日配额</span>{eng_badge}</summary>
      <div class="fold-body">
        <p>当前主引擎: <strong>{e(eng_model)}</strong> | 电视与 5.65 寸墨水屏共用 V32 统一 Agent 大脑与双层记忆。</p>
        <h3>Gemini 多模型日配额</h3>
        {quota_html}
        <p class="hint">设备列表与分机型 Wi-Fi OTA 管理可从顶部「设备」页进入对应硬件查看。</p>
      </div>
    </details>
  </section>
</div>""")
