"""Parent web panel routes (/parent/*): server-rendered HTML over the existing services.

Business logic stays in the S1-S3 services (pairing, sync, profile, notes). This module only
adds the browser edge: form login (password + TOTP), the same cookie session the JSON API uses,
form CSRF, and HTML responses. Only firmware-supported actions are exposed: no content packs,
voice packs or parent-settings push. Open chat (S6) has its own tab: switch with risk text and
password + TOTP step-up, the model's allowed actions, and the breaker state.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from pathlib import Path
from types import SimpleNamespace
from typing import TypeVar
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response, StreamingResponse
from pydantic import ValidationError

from .. import commands
from ..auth import AuthError, CSRF_COOKIE, SESSION_COOKIE, SESSION_SECONDS
from ..content import ContentError
from ..db import connect
from ..pairing import DEVICE_RE, PAIRING_ID_RE, CODE_RE, PairingError
# Notes are reached only through profile.py (the isolation test pins who imports notes.py).
from ..open_chat import LLM_ACTIONS as LLM_ACTION_LABELS
from ..profile import InitBody, NotesError, PolicyBody, ProfileBody, ProfileError, Reauth, validate_notes
from ..routers.parent import check_origin, client_ip
from ..story_studio import StudioError
from ..sync import SyncError, TOMBSTONED, parse_english_json, parse_thinking_json  # noqa: F401
from . import render

STATIC = Path(__file__).resolve().parent / "static"
LOGIN_CSRF_COOKIE = "__Host-pet_login_csrf"
LOGIN_CSRF_SECONDS = 1800
MAX_FORM_BYTES = 8192
PAGE_SIZE = 50
MSG_ID_RE = re.compile(r"^[1-9][0-9]{0,11}$")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")

_DEFAULT_CITIES: dict[str, tuple[float, float]] = {
    "上海": (31.2304, 121.4737), "北京": (39.9042, 116.4074), "广州": (23.1291, 113.2644),
    "深圳": (22.5431, 114.0579), "杭州": (30.2741, 120.1551), "南京": (32.0603, 118.7969),
    "苏州": (31.2989, 120.5853), "成都": (30.5728, 104.0668), "重庆": (29.4316, 106.9123),
    "武汉": (30.5928, 114.3055), "西安": (34.3416, 108.9398), "天津": (39.3434, 117.3616),
    "长沙": (28.2282, 112.9388), "郑州": (34.7466, 113.6253), "青岛": (36.0671, 120.3826),
    "厦门": (24.4798, 118.0894), "宁波": (29.8683, 121.5440), "无锡": (31.4912, 120.3119),
    "合肥": (31.8206, 117.2272), "福州": (26.0745, 119.2965), "济南": (36.6512, 117.1201),
    "大连": (38.9140, 121.6147), "沈阳": (41.8057, 123.4315), "哈尔滨": (45.8038, 126.5349),
    "长春": (43.8171, 125.3235), "昆明": (24.8801, 102.8329), "南宁": (22.8170, 108.3665),
    "海口": (20.0440, 110.1999), "拉萨": (29.6500, 91.1000), "乌鲁木齐": (43.8256, 87.6168),
}
_DEFAULT_VOICES = (
    ("zh-CN-XiaoyiNeural", "小艺（温柔姐姐）"),
    ("zh-CN-YunxiaNeural", "云夏（可爱童声）"),
    ("zh-CN-XiaoxiaoNeural", "晓晓（清脆自然）"),
)
_DEFAULT_SENDERS = ("爸爸妈妈", "妈妈", "爸爸", "爷爷奶奶", "外公外婆")
_DEFAULT_HABIT_SPECS = (
    ("brush_morning", "早起刷牙"),
    ("brush_evening", "睡前刷牙"),
    ("story_bedtime", "睡前绘本"),
    ("english_daily", "每日学词"),
)


def _mailbox_constants():
    try:
        from .. import mailbox as mb_mod
        return mb_mod.CITIES, mb_mod.VOICES, mb_mod.SENDER_LABELS
    except ImportError:
        return _DEFAULT_CITIES, _DEFAULT_VOICES, _DEFAULT_SENDERS


def _habit_specs() -> tuple[tuple[str, str], ...]:
    try:
        from .. import mailbox as mb_mod
        specs = getattr(mb_mod, "HABIT_SPECS", None)
        if specs:
            return tuple((k, label) for k, label, _ in specs)
    except ImportError:
        pass
    return _DEFAULT_HABIT_SPECS

# Flash messages are chosen by key from this table, so a query string never reaches the page text.
FLASH = {
    "pairing_approved": ("配对码正确，设备将在 2 分钟内自动完成配对。", "ok"),
    "revoked": ("设备已撤销。", "ok"),
    "profile_init": ("档案已初始化。性格需要在设备上确认后才会生效。", "ok"),
    "profile_saved": ("已保存。若修改了性格，请在设备上确认。", "ok"),
    "temperament_resent": ("已重新向设备请求确认性格。", "ok"),
    "clear_requested": ("服务器上的记忆已删除，已请求设备清空，请在设备上确认。", "ok"),
    "resumed": ("已恢复同步。", "ok"),
    "notes_saved": ("备注已保存。", "ok"),
    "notes_deleted": ("备注已删除。", "ok"),
    "logged_out": ("已退出登录。", "ok"),
    "chat_enabled": ("开放问答已打开。", "ok"),
    "chat_disabled": ("开放问答已关闭。", "ok"),
    "chat_actions_saved": ("允许大模型执行的动作已保存。", "ok"),
    "chat_test_ok": ("AI 大脑连通测试成功，响应正常。", "ok"),
    "chat_test_fail": ("AI 大脑连通测试失败，请检查密钥、网络或反代地址。", "bad"),
    "chat_breaker_reset": ("已清除熔断计数，主引擎恢复尝试。", "ok"),
    "mail_sent": ("留言已发送，孩子说「听留言」时团团会读出来。", "ok"),
    "mail_deleted": ("留言已删除。", "ok"),
    "prefs_saved": ("天气城市与播报音色已保存。", "ok"),
    "habits_saved": ("日常习惯温柔提醒已保存。", "ok"),
    "studio_created": ("定制绘本已生成并加入书架同步队列，设备联网后会自动下载。", "ok"),
    "hub_launched": ("已向电视发送模块切换指令。", "ok"),
    "hub_handoff_sent": ("已把故事接力给床头墨水屏。", "ok"),
    "hub_policy_saved": ("电视护眼与学习策略已保存并实时推送。", "ok"),
    "hub_policy_extended": ("已为电视临时加时 10 分钟并实时推送。", "ok"),
    "hub_book_pushed": ("已通知 5.65 寸墨水屏拉取并打开该绘本。", "ok"),
    "hub_nl_applied": ("家长自然语言指令已解析并立即生效。", "ok"),
    "hub_nl_rolled_back": ("已撤销该条家长指令并恢复原策略。", "ok"),
    "hub_mem_added": ("已写入团团跨端长期记忆。", "ok"),
    "hub_mem_updated": ("记忆置顶状态已更新。", "ok"),
    "hub_mem_deleted": ("已删除该条记忆。", "ok"),
    "hub_mem_distilled": ("已触发近期互动记忆提炼。", "ok"),
    "hub_pbook_started": ("AI 插画有声绘本已启动后台生成，完成后会自动打包 KPB2 并同步。", "ok"),
    "hub_pbook_deleted": ("已删除该 AI 有声绘本。", "ok"),
    "hub_plan_refreshed": ("已重新生成今日 10 分钟自适应领学计划。", "ok"),
    "hub_remote_sent": ("已向客厅电视发送快捷遥控指令。", "ok"),
    "hub_treasure_sent": ("已向 5.65 寸墨水屏下发随身寻宝任务。", "ok"),
}
ERRORS = {
    "PAIRING_THROTTLED": "操作过于频繁，请稍后再试。",
    "PAIRING_INVALID": "配对已失效，请重新开始配对。",
    "PAIRING_CODE_INVALID": "配对码不正确，请重新输入。",
    "PAIRING_VOIDED": "输错次数过多，本次配对已作废，请重新开始。",
    "DEVICE_NOT_FOUND": "找不到这台设备。",
    "DEVICE_NOT_ACTIVE": "设备已撤销，不能再操作。",
    "PET_NAME_INVALID": "名字只能是 1–6 个汉字或 1–12 个英文字母。",
    "TEMPERAMENT_INVALID": "请选择有效的性格。",
    "ALREADY_INITIALIZED": "档案已经初始化。",
    "NOT_INITIALIZED": "请先初始化档案。",
    "PROFILE_REV_CONFLICT": "档案刚刚被修改过，请刷新页面后重试。",
    "NOTHING_TO_UPDATE": "没有需要保存的修改。",
    "CLEAR_PENDING": "上一次清空请求还在等待设备确认。",
    "NOTHING_TO_RESUME": "当前没有需要恢复的同步。",
    "NOTES_INVALID": "备注内容不合法（昵称最多 20 字，生日为 月-日，备注最多 500 字，不能含控制字符）。",
    "NOTES_KEY_MISSING": "未配置备注加密密钥，备注不可用。",
    "NOTES_UNREADABLE": "备注无法解密，请联系管理员。",
    "PARENT_REAUTH_FAILED": "密码或验证码不正确（验证码不能重复使用，请等待刷新）。",
    "PARENT_LOGIN_THROTTLED": "尝试次数过多，请 15 分钟后再试。",
    "PARENT_AUTH_REQUIRED": "用户名、密码或验证码不正确。",
    "CHAT_FORM_INVALID": "请勾选已阅读风险说明，并填写密码和 6 位验证码。",
    "OPEN_CHAT_UNAVAILABLE": "开放问答现在不能打开（没有配置智谱 GLM 密钥）。",
    "POLICY_REV_CONFLICT": "设置刚刚被修改过，请刷新页面后重试。",
    "LLM_ACTIONS_INVALID": "动作选择无效。",
    "PARENT_REAUTH_REQUIRED": "请重新输入密码和验证码。",
    "MAILBOX_UNAVAILABLE": "留言条功能暂不可用。",
    "MAIL_INVALID": "留言内容不能为空、不能超过 140 字，且不能包含电话、网址或不适宜儿童的内容。",
    "MAIL_NOT_FOUND": "找不到这条留言。",
    "PREFS_INVALID": "请选择有效的城市和播报音色。",
    "HABITS_INVALID": "提醒时间格式无效，请留空关闭或使用 HH:MM（如 07:30）。",
    "STUDIO_UNAVAILABLE": "定制绘本功能暂不可用。",
    "STUDIO_TOPIC_INVALID": "主题或字段不合法（主题 2 至 60 字、主角 1 至 10 字、寓意最多 40 字，且不能包含网址、电话、控制字符或不适宜儿童的内容）。",
    "STUDIO_ACK_REQUIRED": "请先勾选确认框，确认主题适合孩子后再生成并推送。",
    "STUDIO_OUTPUT_UNSAFE": "生成的故事未通过儿童安全检查，请换一个更温和的主题重试。",
    "STUDIO_CAPACITY_FULL": "定制绘本编号已满，请先清理旧绘本。",
    "HUB_FORM_INVALID": "参数无效，请检查输入范围（时长 5 至 120 分钟，时间格式 HH:MM）。",
}


_R = TypeVar("_R", bound=Response)


def _headers(response: _R) -> _R:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Not "no-referrer": browsers then send "Origin: null" on form POSTs, which check_origin must refuse.
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = CSP
    return response


def page(body: str, status: int = 200) -> HTMLResponse:
    return _headers(HTMLResponse(str(body), status_code=status))


def redirect(url: str, *, flash: str | None = None) -> Response:
    if flash:
        url += ("&" if "?" in url else "?") + "msg=" + flash
    return _headers(RedirectResponse(url, status_code=303))


def error_page(status: int, text: str, back: str = "/parent/devices") -> HTMLResponse:
    return page(render.message_page("出错了", text, back=back), status)


async def read_form(request: Request) -> dict[str, str]:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FORM_BYTES:
            raise HTTPException(413, "FORM_TOO_LARGE")
    if not body:  # no fields at all: the CSRF check then refuses it
        return {}
    if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HTTPException(415, "UNSUPPORTED_MEDIA_TYPE")
    try:
        parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=20)
    except (UnicodeDecodeError, ValueError):
        raise HTTPException(400, "BAD_FORM") from None
    return {k: v[-1] for k, v in parsed.items()}


def _login_csrf_field(request: Request, cookie: str) -> str:
    key = hashlib.sha256(b"panel-login-csrf-v1" + request.app.state.settings.totp_key.encode()).digest()
    return hmac.new(key, cookie.encode(), hashlib.sha256).hexdigest()


class Panel:
    def __init__(self, app, database) -> None:
        self.app = app
        self.database = database
        self.clock = time.time

    # -- session ---------------------------------------------------------

    def session(self, request: Request, fields: dict[str, str] | None = None):
        """Account id, or a redirect/error response. Writes (fields given) also need the CSRF field."""
        try:
            check_origin(request)
        except HTTPException:
            return error_page(403, "请求来源不被允许。")
        try:
            return request.app.state.parent_auth.session(
                request.cookies.get(SESSION_COOKIE),
                csrf=None if fields is None else fields.get("csrf", ""),
                csrf_cookie=request.cookies.get(CSRF_COOKIE), ip=client_ip(request))
        except AuthError as error:
            if error.status == 403:
                return error_page(403, "页面已过期或请求被拒绝，请刷新后重试。")
            return redirect("/parent/login")

    def csrf(self, request: Request) -> str:
        return request.cookies.get(CSRF_COOKIE, "")

    def tz(self) -> str:
        return self.app.state.settings.timezone

    def notice(self, request: Request):
        return FLASH.get(request.query_params.get("msg", ""))

    # -- data ------------------------------------------------------------

    def device(self, device_id: str) -> dict | None:
        if not DEVICE_RE.fullmatch(device_id):
            return None
        return next((d for d in self.app.state.pairing.list_devices() if d["device_id"] == device_id), None)

    def recent_commands(self, db, device_id: str, awaiting: list[int]) -> list[dict]:
        rows = db.execute("SELECT * FROM commands WHERE device_id=? ORDER BY seq DESC LIMIT 15",
                          (device_id,)).fetchall()
        return [commands.status(dict(r), awaiting) for r in rows]

    def state_row(self, db, device_id: str) -> dict | None:
        row = db.execute("SELECT * FROM device_state WHERE device_id=?", (device_id,)).fetchone()
        if row is None:
            return None
        state = dict(row)
        state["pet"] = json.loads(state["pet_json"])
        state["awaiting"] = json.loads(state["awaiting_json"])
        state["english"] = parse_english_json(state.get("english_json"))
        state["thinking"] = parse_thinking_json(state.get("thinking_json"))
        return state

    def overview_rows(self) -> list[dict]:
        now = int(self.clock())
        out = []
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            self.app.state.state_sync._expire(db, now)
            for device in self.app.state.pairing.list_devices():
                state = self.state_row(db, device["device_id"])
                profile = db.execute("SELECT pet_name FROM profiles WHERE device_id=?",
                                     (device["device_id"],)).fetchone()
                out.append({**device, "state": state, "pet_name": profile[0] if profile else None,
                            "awaiting": len(state["awaiting"]) if state else 0})
            db.commit()
        return out

    def detail(self, device: dict) -> dict:
        now = int(self.clock())
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            self.app.state.state_sync._expire(db, now, device["device_id"])
            state = self.state_row(db, device["device_id"])
            items = self.recent_commands(db, device["device_id"], state["awaiting"] if state else [])
            mem_row = db.execute("SELECT memory_json FROM memory_current WHERE device_id=?",
                                 (device["device_id"],)).fetchone()
            today = None
            growth = None
            if mem_row is not None:
                try:
                    m = json.loads(mem_row[0])
                    today = m.get("today")
                    growth = m.get("growth")
                except ValueError:
                    pass
            days_rows = db.execute(
                "SELECT day,feeds,greetings,books,games FROM daily_summaries "
                "WHERE device_id=? ORDER BY day DESC LIMIT 7",
                (device["device_id"],),
            ).fetchall()
            days = [dict(r) for r in reversed(days_rows)]
            db.commit()
        return {"device": device, "state": state, "commands": items, "today": today, "growth": growth, "days": days}

    def audit_rows(self, page_no: int) -> tuple[list[dict], bool]:
        with connect(self.database) as db:
            rows = db.execute("SELECT at,actor,action,target,result,ip FROM audit_log ORDER BY id DESC LIMIT ? OFFSET ?",
                              (PAGE_SIZE + 1, (page_no - 1) * PAGE_SIZE)).fetchall()
        return [dict(r) for r in rows[:PAGE_SIZE]], len(rows) > PAGE_SIZE

    def pairing_state(self, account_id: int, pairing_id: str) -> str | None:
        with connect(self.database) as db:
            row = db.execute("SELECT state, expires_at FROM pairing_codes WHERE pairing_id=? AND account_id=?",
                             (pairing_id, account_id)).fetchone()
        if row is None:
            return None
        if row["expires_at"] <= int(self.clock()) and row["state"] in {"open", "code_issued", "approved", "claimed"}:
            return "expired"
        return row["state"]


def service_error(error, back: str):
    status = getattr(error, "status", 400)
    return error_page(status if status in {400, 401, 403, 404, 409, 410, 422, 429, 503} else 400,
                      ERRORS.get(error.code, "操作失败。"), back)


def create_router(app, database) -> APIRouter:
    panel = Panel(app, database)
    app.state.parent_panel = panel
    router = APIRouter(prefix="/parent", include_in_schema=False)

    # -- static ----------------------------------------------------------

    @router.get("/static/{name}")
    def static(name: str):
        types = {
            "panel.css": "text/css; charset=utf-8",
            "panel.js": "text/javascript; charset=utf-8",
            "manifest.webmanifest": "application/manifest+json; charset=utf-8",
            "icon.svg": "image/svg+xml; charset=utf-8",
        }
        if name not in types:
            return _headers(Response("Not found", status_code=404))
        return _headers(Response((STATIC / name).read_bytes(), media_type=types[name]))

    # -- login -----------------------------------------------------------

    def login_response(request: Request, error: str | None = None, status: int = 200) -> Response:
        token = secrets.token_urlsafe(24)
        response = page(render.login_page(_login_csrf_field(request, token), error), status)
        response.set_cookie(LOGIN_CSRF_COOKIE, token, max_age=LOGIN_CSRF_SECONDS, secure=True, httponly=True,
                            samesite="strict", path="/")
        return response

    @router.get("/login")
    def login_form(request: Request):
        return login_response(request, "已退出登录。" if request.query_params.get("msg") == "logged_out" else None)

    @router.post("/login")
    async def login(request: Request):
        try:
            check_origin(request)
        except HTTPException:
            return error_page(403, "请求来源不被允许。", "/parent/login")
        fields = await read_form(request)
        cookie = request.cookies.get(LOGIN_CSRF_COOKIE, "")
        if not cookie or len(cookie) > 128 or not hmac.compare_digest(
                fields.get("csrf", "").encode(), _login_csrf_field(request, cookie).encode()):
            return login_response(request, "页面已过期，请重新输入。", 403)
        username, password, otp = fields.get("username", ""), fields.get("password", ""), fields.get("otp", "").strip()
        if not (3 <= len(username) <= 64 and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]+", username)
                and 1 <= len(password) <= 256 and re.fullmatch(r"[0-9]{6}|[0-9a-f]{32}", otp)):
            return login_response(request, ERRORS["PARENT_AUTH_REQUIRED"], 401)
        try:
            token, csrf = await run_in_threadpool(request.app.state.parent_auth.login, username, password, otp,
                                                  client_ip(request))
        except AuthError as error:
            return login_response(request, ERRORS.get(error.code, "登录失败。"), error.status)
        response = redirect("/parent/devices")
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True,
                            samesite="strict", path="/")
        response.set_cookie(CSRF_COOKIE, csrf, max_age=SESSION_SECONDS, secure=True, httponly=False,
                            samesite="strict", path="/")
        response.delete_cookie(LOGIN_CSRF_COOKIE, secure=True, httponly=True, samesite="strict", path="/")
        return response

    @router.post("/logout")
    async def logout(request: Request):
        fields = await read_form(request)
        try:
            check_origin(request)
            request.app.state.parent_auth.session(
                request.cookies.get(SESSION_COOKIE), csrf=fields.get("csrf", ""),
                csrf_cookie=request.cookies.get(CSRF_COOKIE), logout=True, ip=client_ip(request))
        except HTTPException:
            return error_page(403, "请求来源不被允许。", "/parent/login")
        except AuthError as error:
            if error.status == 403:
                return error_page(403, "页面已过期，请刷新后重试。")
            return redirect("/parent/login")
        response = redirect("/parent/login", flash="logged_out")
        for name in (SESSION_COOKIE, CSRF_COOKIE):
            response.delete_cookie(name, secure=True, httponly=name == SESSION_COOKIE, samesite="strict", path="/")
        return response

    @router.get("")
    @router.get("/")
    def index(request: Request):
        return redirect("/parent/devices")

    # -- helpers ---------------------------------------------------------

    def get_page(request: Request):
        account = panel.session(request)
        return account if isinstance(account, Response) else None

    async def write(request: Request):
        """(account, fields) or a response."""
        try:
            fields = await read_form(request)
        except HTTPException as error:
            return error_page(error.status_code, "表单无效。")
        account = panel.session(request, fields)
        return account if isinstance(account, Response) else (account, fields)

    def find(device_id: str):
        return panel.device(device_id)

    def not_found():
        return error_page(404, ERRORS["DEVICE_NOT_FOUND"])

    def get_mailbox(request: Request):
        return getattr(request.app.state, "mailbox", None)

    def unread_mail(request: Request, device_id: str) -> int:
        mb = get_mailbox(request)
        return int(mb.unread_count(device_id)) if mb is not None else 0

    def device_prefs(request: Request, device_id: str) -> dict:
        mb = get_mailbox(request)
        if mb is not None:
            return mb.get_prefs(device_id)
        _, voices, _ = _mailbox_constants()
        return {"weather_city": "上海", "weather_lat": 31.2304, "weather_lon": 121.4737,
                "tts_voice": voices[0][0]}

    def device_habits(request: Request, device_id: str) -> dict[str, str]:
        mb = get_mailbox(request)
        if mb is not None and hasattr(mb, "get_habits"):
            return mb.get_habits(device_id)
        return {k: "" for k, _ in _habit_specs()}

    # -- devices ---------------------------------------------------------

    @router.get("/devices")
    def devices(request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        rows = panel.overview_rows()
        body = render.device_list(rows, int(panel.clock()), panel.tz())
        return page(render.layout("设备", body, active="devices", csrf=panel.csrf(request),
                                  notice=panel.notice(request)))

    @router.get("/devices/{device_id}")
    def device_detail(device_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        device = find(device_id)
        if device is None:
            return not_found()
        csrf = panel.csrf(request)
        ota_store = getattr(request.app.state, "ota_store", None)
        latest_ota = ota_store.latest_release() if ota_store is not None else None
        detail = panel.detail(device)
        ai_insight = None
        bedtime_diary = None
        insights_svc = getattr(request.app.state, "ai_insights", None)
        if insights_svc is not None:
            from ..growth_plan import build_weekly_growth_digest
            st = detail.get("state") if isinstance(detail.get("state"), dict) else {}
            digest = build_weekly_growth_digest(days=detail.get("days"), thinking=st.get("thinking"), english=st.get("english"))
            ai_insight = insights_svc.get_weekly_insight(device_id, detail.get("days"), st, digest["parent_tip"], async_refresh=True)
            bedtime_diary = insights_svc.get_bedtime_diary(device_id, detail.get("days"), st, async_refresh=True)
        body = render.device_overview(
            detail, int(panel.clock()), panel.tz(), csrf,
            unread_mail=unread_mail(request, device_id),
            prefs=device_prefs(request, device_id),
            latest_ota=latest_ota,
            ai_insight=ai_insight,
            bedtime_diary=bedtime_diary,
        )
        return page(render.layout(f"设备 {device_id}", body, active="devices", csrf=csrf, notice=panel.notice(request)))

    @router.post("/devices/{device_id}/revoke")
    async def revoke(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        if find(device_id) is None:
            return not_found()
        try:
            request.app.state.pairing.revoke(got[0], device_id, client_ip(request))
        except PairingError as error:
            return service_error(error, f"/parent/devices/{device_id}")
        return redirect(f"/parent/devices/{device_id}", flash="revoked")

    # -- pairing ---------------------------------------------------------

    @router.get("/pairing")
    def pairing(request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        return page(render.layout("添加设备", render.pairing_start(panel.csrf(request)), active="pairing",
                                  csrf=panel.csrf(request)))

    @router.post("/pairings")
    async def pairing_create(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        try:
            result = request.app.state.pairing.create_pairing(got[0], client_ip(request))
        except PairingError as error:
            return service_error(error, "/parent/pairing")
        return redirect(f"/parent/pairings/{result['pairing_id']}")

    @router.get("/pairings/{pairing_id}")
    def pairing_status(pairing_id: str, request: Request):
        account = panel.session(request)
        if isinstance(account, Response):
            return account
        state = panel.pairing_state(account, pairing_id) if PAIRING_ID_RE.fullmatch(pairing_id) else None
        if state is None:
            return error_page(404, ERRORS["PAIRING_INVALID"], "/parent/pairing")
        csrf = panel.csrf(request)
        return page(render.layout("添加设备", render.pairing_wait(pairing_id, state, csrf), active="pairing",
                                  csrf=csrf, notice=panel.notice(request)))

    @router.post("/pairings/{pairing_id}/redeem")
    async def pairing_redeem(pairing_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        code = fields.get("code", "").strip()
        back = f"/parent/pairings/{pairing_id}"
        if not PAIRING_ID_RE.fullmatch(pairing_id):
            return error_page(404, ERRORS["PAIRING_INVALID"], "/parent/pairing")
        if not CODE_RE.fullmatch(code):
            return error_page(422, ERRORS["PAIRING_CODE_INVALID"], back)
        try:
            request.app.state.pairing.redeem(account, pairing_id, code, client_ip(request))
        except PairingError as error:
            return service_error(error, back)
        return redirect(back, flash="pairing_approved")

    # -- profile ---------------------------------------------------------

    @router.get("/devices/{device_id}/profile")
    def profile(device_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        device = find(device_id)
        if device is None:
            return not_found()
        try:
            view = request.app.state.profile_service.get_profile(device_id)
        except ProfileError as error:
            return service_error(error, "/parent/devices")
        csrf = panel.csrf(request)
        cities, voices, _ = _mailbox_constants()
        hspecs = _habit_specs()
        body = render.profile_page(
            device, view, panel.tz(), csrf,
            prefs=device_prefs(request, device_id),
            cities=cities.keys(),
            voices=voices,
            unread_mail=unread_mail(request, device_id),
            habits=device_habits(request, device_id),
            habit_specs=hspecs,
        )
        return page(render.layout("宠物档案", body, active="devices", csrf=csrf, notice=panel.notice(request)))

    @router.post("/devices/{device_id}/habits")
    async def habits_update(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        _, fields = got
        back = f"/parent/devices/{device_id}/profile"
        device = find(device_id)
        if device is None:
            return not_found()
        if device["status"] != "active":
            return error_page(409, ERRORS["DEVICE_NOT_ACTIVE"], back)
        mb = get_mailbox(request)
        if mb is None or not hasattr(mb, "set_habits"):
            return error_page(503, ERRORS["MAILBOX_UNAVAILABLE"], back)
        payload = {k: fields.get(k, "").strip() for k, _ in _habit_specs()}
        try:
            mb.set_habits(device_id, payload)
        except ValueError:
            return error_page(422, ERRORS["HABITS_INVALID"], back)
        return redirect(back, flash="habits_saved")

    @router.post("/devices/{device_id}/prefs")
    async def prefs_update(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        _, fields = got
        back = f"/parent/devices/{device_id}/profile"
        device = find(device_id)
        if device is None:
            return not_found()
        if device["status"] != "active":
            return error_page(409, ERRORS["DEVICE_NOT_ACTIVE"], back)
        mb = get_mailbox(request)
        if mb is None:
            return error_page(503, ERRORS["MAILBOX_UNAVAILABLE"], back)
        weather_city = fields.get("weather_city", "").strip()
        tts_voice = fields.get("tts_voice", "").strip()
        try:
            mb.set_prefs(device_id, weather_city=weather_city, tts_voice=tts_voice)
        except ValueError:
            return error_page(422, ERRORS["PREFS_INVALID"], back)
        return redirect(back, flash="prefs_saved")

    # -- mailbox ---------------------------------------------------------

    @router.get("/devices/{device_id}/mailbox")
    def mailbox_view(device_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        device = find(device_id)
        if device is None:
            return not_found()
        mb = get_mailbox(request)
        messages = mb.list_messages(device_id, limit=20) if mb is not None else []
        unread = int(mb.unread_count(device_id)) if mb is not None else 0
        _, _, senders = _mailbox_constants()
        csrf = panel.csrf(request)
        body = render.mailbox_page(device, messages, panel.tz(), csrf, senders, unread_mail=unread)
        return page(render.layout("留言条", body, active="devices", csrf=csrf, notice=panel.notice(request)))

    @router.post("/devices/{device_id}/mailbox")
    async def mailbox_send(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        _, fields = got
        back = f"/parent/devices/{device_id}/mailbox"
        device = find(device_id)
        if device is None:
            return not_found()
        if device["status"] != "active":
            return error_page(409, ERRORS["DEVICE_NOT_ACTIVE"], back)
        mb = get_mailbox(request)
        if mb is None:
            return error_page(503, ERRORS["MAILBOX_UNAVAILABLE"], back)
        sender = fields.get("sender", "").strip()
        text = fields.get("text", "").replace("\r\n", "\n").strip()
        try:
            mb.send(device_id, sender, text)
        except ValueError:
            return error_page(422, ERRORS["MAIL_INVALID"], back)
        return redirect(back, flash="mail_sent")

    @router.post("/devices/{device_id}/mailbox/{msg_id}/delete")
    async def mailbox_delete(device_id: str, msg_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        back = f"/parent/devices/{device_id}/mailbox"
        device = find(device_id)
        if device is None:
            return not_found()
        if not MSG_ID_RE.fullmatch(msg_id):
            return error_page(404, ERRORS["MAIL_NOT_FOUND"], back)
        mb = get_mailbox(request)
        if mb is None:
            return error_page(503, ERRORS["MAILBOX_UNAVAILABLE"], back)
        if not mb.delete(device_id, int(msg_id)):
            return error_page(404, ERRORS["MAIL_NOT_FOUND"], back)
        return redirect(back, flash="mail_deleted")

    # -- studio ----------------------------------------------------------

    @router.get("/devices/{device_id}/studio")
    def studio_view(device_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        device = find(device_id)
        if device is None:
            return not_found()
        studio = getattr(request.app.state, "story_studio", None)
        books = studio.list_device_books(device_id) if studio is not None else []
        provider = getattr(request.app.state, "chat_provider", None)
        provider_configured = bool(provider is not None and getattr(provider, "configured", False))
        csrf = panel.csrf(request)
        body = render.studio_page(
            device, books, panel.tz(), csrf,
            provider_configured=provider_configured,
            unread_mail=unread_mail(request, device_id),
        )
        return page(render.layout("定制绘本", body, active="devices", csrf=csrf, notice=panel.notice(request)))

    @router.post("/devices/{device_id}/studio")
    async def studio_create(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        back = f"/parent/devices/{device_id}/studio"
        device = find(device_id)
        if device is None:
            return not_found()
        if device["status"] != "active":
            return error_page(409, ERRORS["DEVICE_NOT_ACTIVE"], back)
        if fields.get("ack_review") != "1":
            return error_page(422, ERRORS["STUDIO_ACK_REQUIRED"], back)
        studio = getattr(request.app.state, "story_studio", None)
        if studio is None:
            return error_page(503, ERRORS["STUDIO_UNAVAILABLE"], back)
        topic = fields.get("topic", "")
        protagonist = fields.get("protagonist", "")
        moral = fields.get("moral", "")
        try:
            await run_in_threadpool(
                studio.create_and_push,
                device_id,
                topic,
                protagonist=protagonist,
                moral=moral,
                reviewer=f"parent:{account}",
                ip=client_ip(request),
            )
        except (StudioError, ContentError) as error:
            return service_error(error, back)
        return redirect(back, flash="studio_created")

    @router.post("/devices/{device_id}/profile/init")
    async def profile_init(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        back = f"/parent/devices/{device_id}/profile"
        if find(device_id) is None:
            return not_found()
        try:
            body = InitBody(pet_name=fields.get("pet_name", ""), temperament=fields.get("temperament", ""))
            request.app.state.profile_service.init(device_id, body, client_ip(request), f"parent:{account}")
        except ValidationError:
            return error_page(422, ERRORS["PET_NAME_INVALID"], back)
        except ProfileError as error:
            return service_error(error, back)
        return redirect(back, flash="profile_init")

    @router.post("/devices/{device_id}/profile")
    async def profile_update(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        back = f"/parent/devices/{device_id}/profile"
        if find(device_id) is None:
            return not_found()
        service = request.app.state.profile_service
        resend = fields.get("resend") == "1"
        try:
            current = service.get_profile(device_id)
            base_rev = int(fields.get("base_rev", ""))
            name, trait = fields.get("pet_name", ""), fields.get("temperament", "")
            if resend:  # explicit re-request of the wanted temperament, nothing else changes
                body = ProfileBody(base_rev=base_rev, temperament=current["temperament"])
            else:
                body = ProfileBody(
                    base_rev=base_rev,
                    pet_name=name if name != current["pet_name"] else None,
                    temperament=trait if trait != current["temperament"] else None)
            service.update_profile(device_id, body, client_ip(request), f"parent:{account}")
        except (ValueError, ValidationError):
            return error_page(422, ERRORS["PET_NAME_INVALID"], back)
        except ProfileError as error:
            return service_error(error, back)
        return redirect(back, flash="temperament_resent" if resend else "profile_saved")

    # -- memory ----------------------------------------------------------

    @router.get("/devices/{device_id}/memory")
    def memory(device_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        device = find(device_id)
        if device is None:
            return not_found()
        view = request.app.state.state_sync.memories(device_id)
        csrf = panel.csrf(request)
        body = render.memory_page(device, view, panel.tz(), csrf, unread_mail=unread_mail(request, device_id))
        return page(render.layout("记忆", body, active="devices", csrf=csrf, notice=panel.notice(request)))

    async def memory_action(device_id: str, request: Request, action: str, flash: str):
        got = await write(request)
        if isinstance(got, Response):
            return got
        back = f"/parent/devices/{device_id}/memory"
        device = find(device_id)
        if device is None:
            return not_found()
        if device["status"] != "active":
            return error_page(409, ERRORS["DEVICE_NOT_ACTIVE"], back)
        try:
            getattr(request.app.state.state_sync, action)(device_id, client_ip(request))
        except SyncError as error:
            return service_error(error, back)
        return redirect(back, flash=flash)

    @router.post("/devices/{device_id}/memory/clear")
    async def memory_clear(device_id: str, request: Request):
        return await memory_action(device_id, request, "clear", "clear_requested")

    @router.post("/devices/{device_id}/memory/resume")
    async def memory_resume(device_id: str, request: Request):
        return await memory_action(device_id, request, "resume", "resumed")

    # -- notes -----------------------------------------------------------

    def load_notes(request: Request, device_id: str):
        try:
            return request.app.state.profile_service.get_notes(device_id)
        except NotesError as error:
            if error.code == "NOTES_KEY_MISSING":
                return None
            raise

    @router.get("/devices/{device_id}/notes")
    def notes(device_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        device = find(device_id)
        if device is None:
            return not_found()
        try:
            data = load_notes(request, device_id)
        except NotesError as error:
            return service_error(error, f"/parent/devices/{device_id}")
        csrf = panel.csrf(request)
        body = render.notes_page(device, data, panel.tz(), csrf, unread_mail=unread_mail(request, device_id))
        return page(render.layout("家长备注", body, active="devices", csrf=csrf, notice=panel.notice(request)))

    @router.post("/devices/{device_id}/notes")
    async def notes_save(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        back = f"/parent/devices/{device_id}/notes"
        device = find(device_id)
        if device is None:
            return not_found()
        service = request.app.state.profile_service
        nickname = fields.get("nickname", "").strip() or None
        birthday = fields.get("birthday", "").strip() or None
        note = fields.get("note", "").replace("\r\n", "\n").strip() or None
        if nickname is None and birthday is None and note is None:
            return error_page(422, ERRORS["NOTES_INVALID"], back)

        def rerender(code: str, status: int):
            data = load_notes(request, device_id)
            values = {"nickname": nickname or "", "birthday": birthday or "", "note": note or ""}
            csrf = panel.csrf(request)
            return page(render.layout("家长备注", render.notes_page(device, data, panel.tz(), csrf, values,
                                                                   unread_mail=unread_mail(request, device_id)),
                                      active="devices", csrf=csrf, notice=(ERRORS.get(code, "操作失败。"), "bad")),
                        status)
        try:
            validate_notes(nickname, birthday, note)
            service.require_device(device_id)
            # The profile service reads only these three fields; the JSON API's step-up proof is not asked for here.
            body = SimpleNamespace(nickname=nickname, birthday=birthday, note=note)
            service.put_notes(device_id, body, client_ip(request), f"parent:{account}")
        except (NotesError, ProfileError) as error:
            return rerender(error.code, error.status)
        return redirect(back, flash="notes_saved")

    @router.post("/devices/{device_id}/notes/delete")
    async def notes_delete(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        back = f"/parent/devices/{device_id}/notes"
        device = find(device_id)
        if device is None:
            return not_found()
        service = request.app.state.profile_service
        try:
            service.require_device(device_id, write=False)
            service.delete_notes(device_id, client_ip(request), f"parent:{account}")
        except (NotesError, ProfileError) as error:
            return service_error(error, back)
        return redirect(back, flash="notes_deleted")

    # -- open chat (S6) ---------------------------------------------------

    @router.get("/devices/{device_id}/chat")
    def chat(device_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        device = find(device_id)
        if device is None:
            return not_found()
        try:
            view = request.app.state.profile_service.get_policy(device_id)
        except ProfileError as error:
            return service_error(error, "/parent/devices")
        csrf = panel.csrf(request)
        provider = getattr(request.app.state, "chat_provider", None)
        engine = None
        if provider is not None:
            status_fn = getattr(provider, "engine_status", None)
            if callable(status_fn):
                engine = status_fn()
            else:
                engine = {
                    "primary": "none",
                    "primary_model": "",
                    "vision_enabled": False,
                    "fallback": "glm" if getattr(provider, "configured", False) else "none",
                    "fallback_model": getattr(provider, "model", ""),
                    "breaker_open": False,
                    "breaker_remaining_s": 0,
                    "consecutive_failures": 0,
                }
        body = render.chat_page(device, view, LLM_ACTION_LABELS, panel.tz(), csrf,
                                unread_mail=unread_mail(request, device_id), engine=engine)
        return page(render.layout("开放问答", body, active="devices", csrf=csrf, notice=panel.notice(request)))

    async def chat_update(device_id: str, request: Request, make_body, flash: str):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        back = f"/parent/devices/{device_id}/chat"
        if find(device_id) is None:
            return not_found()
        try:
            body = make_body(int(fields.get("base_rev", "")), fields)
        except (ValueError, ValidationError):
            return error_page(422, ERRORS["CHAT_FORM_INVALID"], back)

        def reauth() -> None:
            # Called by the service only when the change needs it (turning chat on, adding actions).
            if body.reauth is None:
                raise ProfileError(403, "PARENT_REAUTH_REQUIRED")
            try:
                request.app.state.parent_auth.reauth(account, body.reauth.password, body.reauth.otp,
                                                     client_ip(request))
            except AuthError as error:
                raise ProfileError(error.status, error.code) from None
        try:
            await run_in_threadpool(request.app.state.profile_service.update_policy, device_id, body,
                                    client_ip(request), reauth, f"parent:{account}")
        except ProfileError as error:
            return service_error(error, back)
        return redirect(back, flash=flash)

    @router.post("/devices/{device_id}/chat/enable")
    async def chat_enable(device_id: str, request: Request):
        def body(rev, fields):
            if fields.get("ack") != "1":
                raise ValueError("risk not acknowledged")
            return PolicyBody(base_rev=rev, open_chat=True,
                              reauth=Reauth(password=fields.get("password", ""), otp=fields.get("otp", "").strip()))
        return await chat_update(device_id, request, body, "chat_enabled")

    @router.post("/devices/{device_id}/chat/disable")
    async def chat_disable(device_id: str, request: Request):
        return await chat_update(device_id, request, lambda rev, _: PolicyBody(base_rev=rev, open_chat=False),
                                 "chat_disabled")

    @router.post("/devices/{device_id}/chat/actions")
    async def chat_actions(device_id: str, request: Request):
        def body(rev, fields):
            unknown = {k for k in fields if k.startswith("act_")} - {f"act_{a}" for a in LLM_ACTION_LABELS}
            if unknown:
                raise ValueError("unknown action")
            proof = None
            if fields.get("password") or fields.get("otp"):  # only adding actions needs them
                proof = Reauth(password=fields.get("password", ""), otp=fields.get("otp", "").strip())
            return PolicyBody(base_rev=rev, llm_actions=[a for a in LLM_ACTION_LABELS if fields.get(f"act_{a}") == "1"],
                              reauth=proof)
        return await chat_update(device_id, request, body, "chat_actions_saved")

    @router.post("/devices/{device_id}/chat/test")
    async def chat_test(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        if find(device_id) is None:
            return not_found()
        back = f"/parent/devices/{device_id}/chat"
        provider = getattr(request.app.state, "chat_provider", None)
        test_fn = getattr(provider, "test_connection", None)
        if callable(test_fn):
            res = await run_in_threadpool(test_fn)
            return redirect(back, flash="chat_test_ok" if res.get("ok") else "chat_test_fail")
        return redirect(back, flash="chat_test_fail")

    @router.post("/devices/{device_id}/chat/reset-breaker")
    async def chat_reset_breaker(device_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        if find(device_id) is None:
            return not_found()
        provider = getattr(request.app.state, "chat_provider", None)
        reset_fn = getattr(provider, "reset_breaker", None)
        if callable(reset_fn):
            reset_fn()
        return redirect(f"/parent/devices/{device_id}/chat", flash="chat_breaker_reset")

    # -- unified hub (one pet, two screens) ------------------------------

    hub_launch_set = {act for act, _ in render.HUB_LAUNCH_ACTIONS}
    time_hhmm_re = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

    @router.get("/hub")
    def hub_overview(request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        hub = request.app.state.canonical_hub
        state = hub.get_state()
        policy = hub.get_tv_policy()
        gallery = hub.list_gallery(30)
        books_svc = getattr(request.app.state, "book_pipeline", None)
        books = books_svc.list_index(limit=20) if books_svc is not None else []
        mastery = hub.list_mastery(domain="english")
        provider = getattr(request.app.state, "chat_provider", None)
        status_fn = getattr(provider, "engine_status", None)
        engine = status_fn() if callable(status_fn) else {"configured": bool(getattr(provider, "configured", False)), "model": "未配置"}
        mem_svc = getattr(request.app.state, "memory_store", None)
        rt_svc = getattr(request.app.state, "gemini_router", None)
        ag_svc = getattr(request.app.state, "agent_brain", None)
        ps_svc = getattr(request.app.state, "progressive_studio", None)
        pl_svc = getattr(request.app.state, "adaptive_planner", None)
        memory_cards = mem_svc.list_cards(limit=40) if mem_svc is not None else []
        quota_rows = rt_svc.quota_snapshot() if rt_svc is not None else []
        nl_audits = ag_svc.list_parent_nl_audit(limit=10) if ag_svc is not None else []
        progressive_books = ps_svc.list_books(limit=12) if ps_svc is not None else []
        daily_plan = pl_svc.get_cached_or_schedule_plan() if pl_svc is not None else None
        csrf = panel.csrf(request)
        body = render.hub_page(
            state, policy, gallery, panel.tz(), csrf,
            books=books, mastery=mastery, engine=engine,
            memory_cards=memory_cards, quota_rows=quota_rows, nl_audits=nl_audits,
            progressive_books=progressive_books, daily_plan=daily_plan,
        )
        return page(render.layout("一体两端", body, active="hub", csrf=csrf, notice=panel.notice(request)))

    @router.post("/hub/daily-plan/refresh")
    async def hub_daily_plan_refresh(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        pl_svc = getattr(request.app.state, "adaptive_planner", None)
        if pl_svc is not None:
            await run_in_threadpool(pl_svc.get_or_build_plan, force_refresh=True)
        return redirect("/parent/hub", flash="hub_plan_refreshed")

    @router.post("/hub/progressive-book")
    async def hub_progressive_book_create(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        topic = (fields.get("topic") or "").strip()
        protagonist = (fields.get("protagonist") or "团团").strip() or "团团"
        try:
            page_count = int((fields.get("page_count") or "4").strip())
        except ValueError:
            page_count = 4
        auto_push = fields.get("auto_push_board") == "1"
        ps_svc = getattr(request.app.state, "progressive_studio", None)
        if ps_svc is None or len(topic) < 2:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        try:
            await run_in_threadpool(
                ps_svc.start_book,
                topic,
                protagonist=protagonist,
                page_count=page_count,
                source_terminal=f"parent:{account}",
                auto_push_board=auto_push,
            )
        except ValueError:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        return redirect("/parent/hub", flash="hub_pbook_started")

    @router.post("/hub/progressive-book/{book_id}/delete")
    async def hub_progressive_book_delete(book_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        ps_svc = getattr(request.app.state, "progressive_studio", None)
        if ps_svc is None:
            return error_page(503, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        ok = await run_in_threadpool(ps_svc.delete_book, book_id)
        if not ok:
            return error_page(404, "找不到这本 AI 有声绘本。", back="/parent/hub")
        return redirect("/parent/hub", flash="hub_pbook_deleted")

    @router.post("/hub/gallery/{item_id}/to-book")
    async def hub_gallery_to_book(item_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        hub = request.app.state.canonical_hub
        ps_svc = getattr(request.app.state, "progressive_studio", None)
        found = hub.get_gallery_file(item_id)
        if ps_svc is None or found is None:
            return error_page(404, "找不到这张作品。", back="/parent/hub")
        title = (fields.get("title") or "团团的小发现").strip()[:40] or "团团的小发现"
        try:
            await run_in_threadpool(
                ps_svc.start_book,
                title,
                protagonist="团团",
                ref_image_bytes=found[0].read_bytes(),
                ref_mime=found[1],
                source_terminal=f"parent:{account}",
                page_count=4,
                auto_push_board=True,
            )
        except ValueError:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        return redirect("/parent/hub", flash="hub_pbook_started")

    @router.post("/hub/nl")
    async def hub_nl_apply(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        _, fields = got
        inst = (fields.get("instruction") or "").strip()
        if not inst:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        ag_svc = getattr(request.app.state, "agent_brain", None)
        if ag_svc is None:
            return error_page(503, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        await run_in_threadpool(ag_svc.apply_parent_nl, inst)
        return redirect("/parent/hub", flash="hub_nl_applied")

    @router.post("/hub/nl/{audit_id}/rollback")
    async def hub_nl_rollback(audit_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        ag_svc = getattr(request.app.state, "agent_brain", None)
        if ag_svc is None:
            return error_page(503, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        res = await run_in_threadpool(ag_svc.rollback_parent_nl, audit_id)
        if res is None:
            return error_page(404, "找不到这条控场记录。", back="/parent/hub")
        return redirect("/parent/hub", flash="hub_nl_rolled_back")

    @router.post("/hub/memory/add")
    async def hub_memory_add(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        _, fields = got
        content = (fields.get("content") or "").strip()
        category = (fields.get("category") or "parent_note").strip()
        pinned = fields.get("pinned") == "1"
        mem_svc = getattr(request.app.state, "memory_store", None)
        if mem_svc is None or not content:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        try:
            await run_in_threadpool(mem_svc.add_card, category, content, pinned=pinned, source="parent")
        except ValueError:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        return redirect("/parent/hub", flash="hub_mem_added")

    @router.post("/hub/memory/{card_id}/pin")
    async def hub_memory_pin(card_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        mem_svc = getattr(request.app.state, "memory_store", None)
        if mem_svc is None or await run_in_threadpool(mem_svc.toggle_pin, card_id) is None:
            return error_page(404, "找不到这条记忆。", back="/parent/hub")
        return redirect("/parent/hub", flash="hub_mem_updated")

    @router.post("/hub/memory/{card_id}/delete")
    async def hub_memory_delete(card_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        mem_svc = getattr(request.app.state, "memory_store", None)
        if mem_svc is None:
            return error_page(503, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        await run_in_threadpool(mem_svc.delete_card, card_id)
        return redirect("/parent/hub", flash="hub_mem_deleted")

    @router.post("/hub/memory/distill")
    async def hub_memory_distill(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        mem_svc = getattr(request.app.state, "memory_store", None)
        hub = request.app.state.canonical_hub
        if mem_svc is not None:
            await run_in_threadpool(mem_svc.distill_recent_memories, hub.get_state())
        return redirect("/parent/hub", flash="hub_mem_distilled")

    @router.post("/hub/books/{book_id}/push")
    async def hub_book_push(book_id: str, request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        books_svc = getattr(request.app.state, "book_pipeline", None)
        if books_svc is None or books_svc.get_kpb2_file(book_id) is None:
            return error_page(404, "找不到这本共享绘本。", back="/parent/hub")
        title = (fields.get("title") or book_id).strip()[:40] or book_id
        hub = request.app.state.canonical_hub
        await run_in_threadpool(
            hub.dispatch_handoff,
            f"parent:{account}",
            "board_565",
            "book",
            {"book_id": book_id, "title": title, "page": 1},
        )
        return redirect("/parent/hub", flash="hub_book_pushed")

    @router.get("/hub/gallery/{item_id}/image")
    def hub_gallery_image(item_id: str, request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        hub = request.app.state.canonical_hub
        found = hub.get_gallery_file(item_id)
        if found is None:
            return error_page(404, "找不到这张作品。", back="/parent/hub")
        full, mime = found
        return _headers(FileResponse(full, media_type=mime))

    @router.post("/hub/launch")
    async def hub_launch(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        action = (fields.get("action") or "").strip()
        if action not in hub_launch_set:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        hub = request.app.state.canonical_hub
        await run_in_threadpool(
            hub.dispatch_handoff,
            f"parent:{account}",
            "tv-aris780d",
            "tv_launch",
            {"action": action},
        )
        return redirect("/parent/hub", flash="hub_launched")

    @router.post("/hub/handoff")
    async def hub_handoff(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        title = (fields.get("title") or "晚安故事时间").strip()[:40] or "晚安故事时间"
        hub = request.app.state.canonical_hub
        await run_in_threadpool(
            hub.dispatch_handoff,
            f"parent:{account}",
            "board_565",
            "bedtime",
            {"title": title},
        )
        return redirect("/parent/hub", flash="hub_handoff_sent")

    @router.post("/hub/remote")
    async def hub_remote(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        key = (fields.get("key") or "").strip().upper()
        hub = request.app.state.canonical_hub
        try:
            await run_in_threadpool(hub.dispatch_remote, f"parent:{account}", key, {})
        except ValueError:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        return redirect("/parent/hub", flash="hub_remote_sent")

    @router.post("/hub/board-treasure")
    async def hub_board_treasure(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        account, fields = got
        mode = (fields.get("mode") or "mixed").strip().lower()
        if mode not in {"mixed", "color", "animal", "daily"}:
            mode = "mixed"
        hub = request.app.state.canonical_hub
        await run_in_threadpool(
            hub.dispatch_handoff,
            f"parent:{account}",
            "board_565",
            "treasure_hunt",
            {"mode": mode},
        )
        return redirect("/parent/hub", flash="hub_treasure_sent")

    @router.get("/hub/live")
    async def hub_live_sse(request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        hub = request.app.state.canonical_hub
        queue, _ = hub.broker.subscribe(last_event_id=0)

        def _snap_json() -> str:
            st = hub.get_state()
            pres = st.get("presence") or {}
            return json.dumps(
                {
                    "revision": st.get("revision", 1),
                    "total_stars": st.get("total_stars", 0),
                    "books_finished": st.get("books_finished", 0),
                    "games_completed": st.get("games_completed", 0),
                    "eye_care_stars": st.get("eye_care_stars", 0),
                    "tv_foreground": bool(pres.get("tv_foreground")),
                    "wake_owner": pres.get("wake_owner", "board_565"),
                    "terminals": pres.get("terminals") or {},
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )

        async def _gen():
            try:
                yield f"event: snapshot\ndata: {_snap_json()}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        _, etype, _ = await asyncio.wait_for(queue.get(), timeout=20.0)
                        if etype in {"state.updated", "presence.update", "gallery.added", "policy.updated"}:
                            yield f"event: snapshot\ndata: {_snap_json()}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                hub.broker.unsubscribe(queue)

        return _headers(StreamingResponse(
            _gen(),
            media_type="text/event-stream",
            headers={"Connection": "keep-alive", "X-Accel-Buffering": "no"},
        ))

    @router.post("/hub/policy/extend")
    async def hub_policy_extend(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        hub = request.app.state.canonical_hub
        await run_in_threadpool(hub.update_tv_policy, {"add_extra_min": 10})
        return redirect("/parent/hub", flash="hub_policy_extended")

    @router.post("/hub/policy")
    async def hub_policy_update(request: Request):
        got = await write(request)
        if isinstance(got, Response):
            return got
        _, fields = got
        try:
            limit_min = int((fields.get("session_limit_min") or "").strip())
        except ValueError:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        if not (5 <= limit_min <= 120):
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        q_start = (fields.get("quiet_start") or "").strip()
        q_end = (fields.get("quiet_end") or "").strip()
        if not time_hhmm_re.fullmatch(q_start) or not time_hhmm_re.fullmatch(q_end):
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        focus = (fields.get("ai_focus_mode") or "balanced").strip()
        pace = (fields.get("daily_plan_pace") or "standard").strip()
        if focus not in {"balanced", "english", "sport", "habit", "math"}:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        if pace not in {"gentle", "standard", "challenge"}:
            return error_page(422, ERRORS["HUB_FORM_INVALID"], back="/parent/hub")
        hub = request.app.state.canonical_hub
        patch = {
            "session_limit_min": limit_min,
            "quiet_start": q_start,
            "quiet_end": q_end,
            "eye_care_enabled": fields.get("eye_care_enabled") == "1",
            "ai_focus_mode": focus,
            "daily_plan_pace": pace,
        }
        await run_in_threadpool(hub.update_tv_policy, patch)
        return redirect("/parent/hub", flash="hub_policy_saved")

    # -- audit -----------------------------------------------------------

    @router.get("/audit")
    def audit(request: Request):
        if (denied := get_page(request)) is not None:
            return denied
        try:
            page_no = min(max(int(request.query_params.get("page", "1")), 1), 10_000)
        except ValueError:
            page_no = 1
        rows, more = panel.audit_rows(page_no)
        return page(render.layout("审计日志", render.audit_page(rows, panel.tz(), page_no, more), active="audit",
                                  csrf=panel.csrf(request)))

    return router

