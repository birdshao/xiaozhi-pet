"""V30.1 Unified Hub REST + SSE routes ("one pet, two screens").

Exposes canonical strong master state, idempotent event journal, unified Gemini
AI brain (shared session + cross-terminal episodes), unified gallery, mastery
sync, real-time SSE stream, presence/wake arbitration, remote control, and handoff.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from .. import chat_rules

log = logging.getLogger("pet_learning.hub")

BRAIN_FALLBACK = "喵～团团刚刚有点走神啦，你再跟我说一遍好不好？"
_FUZZY_ACTIONS = frozenset({
    "guided", "curriculum", "listen", "bookshelf", "flashcards", "math",
    "sporthub", "pop", "mimic", "redlight", "music", "draw", "care",
    "bedtime", "guide", "home", "book", "none",
})
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def _authorize(request: Request) -> str:
    """Validate Bearer token (voice_token or enrolled device token); return terminal_id hint."""
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="UNAUTHORIZED")
    token = auth[7:].strip()
    if not token or len(token) > 256:
        raise HTTPException(status_code=401, detail="UNAUTHORIZED")

    settings = request.app.state.settings
    expected = getattr(settings, "voice_token", "") or ""
    device_hdr = (
        request.headers.get("x-pet-device-id", "")
        or request.headers.get("device-id", "")
    ).strip()
    if expected and hmac.compare_digest(
        hashlib.sha256(token.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    ):
        return device_hdr or "trusted"

    store = getattr(request.app.state, "pet_store", None)
    if store is not None:
        if device_hdr and callable(getattr(store, "authenticated", None)):
            if store.authenticated(device_hdr, token):
                return device_hdr
        if callable(getattr(store, "authenticated_any", None)):
            if store.authenticated_any(token):
                return device_hdr or "device"
    raise HTTPException(status_code=401, detail="UNAUTHORIZED")


def _build_unified_brain_prompt(
    state: dict[str, Any],
    episodes_prompt: str,
    speaker_name: str,
    speaker_role: str,
    emotion: str,
) -> str:
    child = speaker_name or state.get("child_name") or "宝宝"
    role_hint = "正在陪宝宝一起玩" if speaker_role == "parent" else f"{child}小朋友正在跟你说话"
    emo_hint = f"对方语气听起来偏「{emotion}」。" if emotion else ""
    parts = [
        f"你是住在客厅大电视和随身电子墨水屏里的同一只小橘猫「团团」（性格：{state.get('temperament', 'gentle')}）。",
        f"现在{role_hint}。{emo_hint}",
        f"成长状态：读完{state.get('books_finished', 0)}本绘本、玩过{state.get('games_completed', 0)}次运动、累计{state.get('total_stars', 0)}颗星星、喂食{state.get('total_feeds', 0)}次。",
        "用温暖可爱的口语回答，最多两句话、不超过65个汉字，适合直接语音朗读。绝不使用Markdown、列表、表情符号、网址或电话，也不询问真实住址、学校或隐私。",
    ]
    if episodes_prompt:
        parts.append(episodes_prompt)
    return "\n".join(parts)


def create_router(app) -> APIRouter:
    router = APIRouter(tags=["hub"])

    def _hub():
        return app.state.canonical_hub

    def _books():
        return app.state.book_pipeline

    def _memory():
        return getattr(app.state, "memory_store", None)

    def _agent():
        return getattr(app.state, "agent_brain", None)

    def _router():
        return getattr(app.state, "gemini_router", None)

    def _pstudio():
        return getattr(app.state, "progressive_studio", None)

    def _treasure():
        return getattr(app.state, "treasure_hunt", None)

    def _native_audio():
        return getattr(app.state, "native_audio", None)

    def _planner():
        return getattr(app.state, "adaptive_planner", None)

    @router.get("/v1/pet/state")
    def pet_state(request: Request) -> JSONResponse:
        _authorize(request)
        return JSONResponse(_hub().get_state(), headers={"Cache-Control": "no-store"})

    @router.post("/v1/pet/events")
    async def pet_events(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        try:
            res = _hub().apply_event(
                terminal_id=str(body.get("terminal_id") or term),
                event_id=str(body.get("event_id") or ""),
                kind=str(body.get("kind") or ""),
                payload=body.get("payload") if isinstance(body.get("payload"), dict) else {},
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from None
        ev_kind = str(body.get("kind") or "").strip().upper()
        mem = _memory()
        if mem is not None and not res.get("duplicate") and ev_kind in {"BOOK_FINISH", "GAME_DONE"}:
            p = body.get("payload") if isinstance(body.get("payload"), dict) else {}
            ev_name = str(p.get("title") or p.get("name") or ev_kind)[:40]
            mem.record_episode_async(
                str(body.get("terminal_id") or term),
                ev_kind.lower(),
                f"完成了{ev_name}",
            )
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.post("/v1/brain/chat")
    async def brain_chat(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        text = str(body.get("question") or body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="EMPTY_QUESTION")
        blocked = chat_rules.check_input(text)
        if blocked:
            return JSONResponse({"ok": True, "reply": "我们换个更安全好玩的话题吧！", "source": "guard", "revision": _hub().get_state()["revision"]})

        state = _hub().get_state()
        provider: Any = getattr(app.state, "chat_provider", None)
        if provider is None or not getattr(provider, "configured", False):
            return JSONResponse({"ok": False, "reply": BRAIN_FALLBACK, "source": "unconfigured", "revision": state["revision"]})

        speaker_name = str(body.get("speaker_name") or state.get("child_name") or "宝宝")[:16]
        speaker_role = str(body.get("speaker_role") or "child")[:16]
        emotion = str(body.get("emotion") or "")[:16]
        src_term = str(body.get("terminal_id") or term)[:32]
        mem = _memory()
        mem_ctx = mem.format_prompt_context(text) if mem is not None else ""
        ep_ctx = _hub().recent_episodes_prompt(limit=6)
        combined_ctx = "\n".join(x for x in (mem_ctx, ep_ctx) if x)
        sys_prompt = _build_unified_brain_prompt(
            state,
            combined_ctx,
            speaker_name,
            speaker_role,
            emotion,
        )
        try:
            reply = await asyncio.to_thread(
                provider.complete,
                sys_prompt,
                text[:240],
                [],
                session_key="tuantuan-main",
            )
            cleaned, _ = chat_rules.check_output(reply.text or "", truncated=bool(getattr(reply, "truncated", False)))
            if cleaned:
                _hub().record_episode(src_term, "chat", f"问「{text[:24]}」→ 团团答「{cleaned[:36]}」")
                if mem is not None:
                    mem.record_episode_async(src_term, "chat", f"问「{text[:24]}」→ 团团答「{cleaned[:36]}」")
                return JSONResponse({
                    "ok": True,
                    "reply": cleaned,
                    "source": "ct108_gemini",
                    "revision": state["revision"],
                })
        except Exception as err:  # noqa: BLE001 - safe child-facing fallback
            log.warning("brain_chat error=%s", type(err).__name__)
        return JSONResponse({"ok": False, "reply": BRAIN_FALLBACK, "source": "fallback", "revision": state["revision"]})

    @router.post("/v1/brain/task")
    async def brain_task(request: Request) -> JSONResponse:
        _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        task_kind = str(body.get("task_kind") or "").strip().lower()
        if task_kind not in {"book_qa", "bedtime_diary", "post_lesson", "fuzzy_intent", "weekly_insight"}:
            raise HTTPException(status_code=422, detail="UNKNOWN_TASK_KIND")

        state = _hub().get_state()
        provider: Any = getattr(app.state, "chat_provider", None)
        if provider is None or not getattr(provider, "configured", False):
            return JSONResponse({"ok": False, "task_kind": task_kind, "source": "unconfigured"})

        ctx = body.get("context") if isinstance(body.get("context"), dict) else {}
        child = str(ctx.get("child_name") or state.get("child_name") or "宝宝")[:16]
        timeout_s = 4.2 if task_kind == "fuzzy_intent" else 14.0

        try:
            if task_kind == "book_qa":
                question = str(body.get("question") or "").strip()[:200]
                if not question:
                    raise HTTPException(status_code=400, detail="EMPTY_QUESTION")
                if chat_rules.check_input(question):
                    return JSONResponse({"ok": True, "task_kind": task_kind, "reply": "我们继续看这页绘本里的小秘密吧！", "source": "guard"})
                book_title = str(ctx.get("book_title") or "绘本")[:48]
                page_no = int(ctx.get("page") or 1)
                total_pg = int(ctx.get("total_pages") or 1)
                mem = _memory()
                mem_ctx = mem.format_prompt_context(f"{book_title} {question}") if mem is not None else ""
                sys_prompt = (
                    f"你是陪3岁{child}共读绘本《{book_title}》（第{page_no}/{total_pg}页）的小橘猫团团。"
                    "用温柔可爱的口语回答孩子的问题，最多两句话、不超过75个汉字，适合语音朗读。"
                    "绝不使用Markdown、列表、表情符号、网址或电话。"
                    + (f"\n{mem_ctx}" if mem_ctx else "")
                )
                img_b64 = str(body.get("image_b64") or "").strip()
                if "," in img_b64 and img_b64.startswith("data:"):
                    img_b64 = img_b64.split(",", 1)[1]
                mime_type = str(body.get("mime_type") or "image/jpeg").strip().lower()
                if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
                    mime_type = "image/jpeg"
                if img_b64 and len(img_b64) <= int(1.4 * 1024 * 1024) and callable(getattr(provider, "complete_vision", None)):
                    reply = await asyncio.wait_for(
                        asyncio.to_thread(provider.complete_vision, sys_prompt, question, img_b64, mime_type),
                        timeout=timeout_s,
                    )
                else:
                    reply = await asyncio.wait_for(
                        asyncio.to_thread(provider.complete, sys_prompt, question, [], session_key=None),
                        timeout=timeout_s,
                    )
                cleaned, _ = chat_rules.check_output(reply.text or "", truncated=bool(getattr(reply, "truncated", False)))
                if cleaned:
                    return JSONResponse({"ok": True, "task_kind": task_kind, "reply": cleaned, "source": "ct108_gemini"})

            elif task_kind == "bedtime_diary":
                mem = _memory()
                mem_ctx = mem.format_prompt_context("睡前日记 今天") if mem is not None else ""
                sys_prompt = (
                    f"你是住在客厅电视和随身墨水屏里的小橘猫团团。"
                    f"请为{child}写一段今晚的睡前成长小日记，温暖温柔、适合哄睡朗读，最多三句话、不超过110个汉字。"
                    "绝不使用Markdown、表情符号、网址或电话。"
                    + (f"\n{mem_ctx}" if mem_ctx else "")
                )
                usr = (
                    f"累计星星{state.get('total_stars', 0)}颗，读完绘本{state.get('books_finished', 0)}本，"
                    f"完成运动/游戏{state.get('games_completed', 0)}次，喂食{state.get('total_feeds', 0)}次。"
                    f"附加信息：{json.dumps(ctx, ensure_ascii=False)[:240]}"
                )
                reply = await asyncio.wait_for(
                    asyncio.to_thread(provider.complete, sys_prompt, usr, [], session_key=None),
                    timeout=timeout_s,
                )
                cleaned, _ = chat_rules.check_output(reply.text or "", truncated=bool(getattr(reply, "truncated", False)))
                if cleaned:
                    return JSONResponse({"ok": True, "task_kind": task_kind, "reply": cleaned, "source": "ct108_gemini"})

            elif task_kind == "post_lesson":
                book_title = str(ctx.get("book_title") or "绘本")[:48]
                heard = str(body.get("question") or "").strip()[:160]
                sys_prompt = (
                    f"你是小橘猫团团，刚刚和{child}一起读完《{book_title}》。"
                    "请针对孩子刚才说的话给予温柔具体的表扬和回应，1到2句话、不超过65个汉字，绝不使用Markdown、表情符号、网址或电话。"
                )
                reply = await asyncio.wait_for(
                    asyncio.to_thread(provider.complete, sys_prompt, heard or "我读完啦！", [], session_key=None),
                    timeout=timeout_s,
                )
                cleaned, _ = chat_rules.check_output(reply.text or "", truncated=bool(getattr(reply, "truncated", False)))
                if cleaned:
                    return JSONResponse({"ok": True, "task_kind": task_kind, "reply": cleaned, "source": "ct108_gemini"})

            elif task_kind == "fuzzy_intent":
                utterance = str(body.get("question") or "").strip()[:120]
                if not utterance:
                    raise HTTPException(status_code=400, detail="EMPTY_QUESTION")
                series_list = ctx.get("series") if isinstance(ctx.get("series"), list) else []
                series_hint = "、".join(str(x)[:20] for x in series_list[:15])
                sys_prompt = (
                    "你是儿童电视应用团团小屋的语音意图分类器。请根据孩子说的话，只输出严格JSON（不要任何解释或代码块）："
                    '{"action":"guided|curriculum|listen|bookshelf|flashcards|math|sporthub|pop|mimic|redlight|music|draw|care|bedtime|guide|home|book|none",'
                    '"channel":"songs|classics|english_books|stories|favorites|","query":"书名关键词"}。'
                    f"可选书系：{series_hint}。"
                )
                reply = await asyncio.wait_for(
                    asyncio.to_thread(provider.complete, sys_prompt, utterance, [], session_key=None),
                    timeout=timeout_s,
                )
                raw_txt = (reply.text or "").strip()
                m = _CODE_FENCE_RE.fullmatch(raw_txt)
                if m:
                    raw_txt = m.group(1).strip()
                parsed = json.loads(raw_txt)
                if isinstance(parsed, dict):
                    act = str(parsed.get("action") or "none").strip().lower()
                    if act in _FUZZY_ACTIONS:
                        out_json = {
                            "action": act,
                            "channel": str(parsed.get("channel") or "").strip()[:24],
                            "query": str(parsed.get("query") or "").strip()[:32],
                        }
                        return JSONResponse({"ok": True, "task_kind": task_kind, "json": out_json, "source": "ct108_gemini"})

            elif task_kind == "weekly_insight":
                mem = _memory()
                mem_ctx = mem.format_prompt_context("本周成长 兴趣 薄弱") if mem is not None else ""
                sys_prompt = (
                    "你是儿童早期学习助手团团。请根据家长提供的本周学习数据写一段温暖客观的简短周报，"
                    "2到3句话、不超过140个汉字，给出一条温柔的陪伴建议。绝不使用Markdown、表情符号、网址或电话。"
                    + (f"\n{mem_ctx}" if mem_ctx else "")
                )
                usr = (
                    f"孩子：{child}，星星{state.get('total_stars', 0)}，绘本{state.get('books_finished', 0)}本，"
                    f"游戏/运动{state.get('games_completed', 0)}次，护眼星{state.get('eye_care_stars', 0)}。"
                    f"雷达与掌握度：{json.dumps(ctx, ensure_ascii=False)[:320]}"
                )
                reply = await asyncio.wait_for(
                    asyncio.to_thread(provider.complete, sys_prompt, usr, [], session_key=None),
                    timeout=timeout_s,
                )
                cleaned, _ = chat_rules.check_output(reply.text or "", truncated=bool(getattr(reply, "truncated", False)))
                if cleaned:
                    return JSONResponse({"ok": True, "task_kind": task_kind, "reply": cleaned, "source": "ct108_gemini"})
        except HTTPException:
            raise
        except Exception as err:  # noqa: BLE001 - safe graceful fallback
            log.warning("brain_task kind=%s error=%s", task_kind, type(err).__name__)
        return JSONResponse({"ok": False, "task_kind": task_kind, "source": "fallback"})

    @router.get("/v1/gallery")
    def list_gallery(request: Request, limit: int = 30) -> JSONResponse:
        _authorize(request)
        return JSONResponse({"items": _hub().list_gallery(limit=limit)}, headers={"Cache-Control": "no-store"})

    @router.post("/v1/gallery")
    async def upload_gallery(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        img_b64 = str(body.get("image_b64") or "").strip()
        if "," in img_b64 and img_b64.startswith("data:"):
            img_b64 = img_b64.split(",", 1)[1]
        if not img_b64:
            raise HTTPException(status_code=422, detail="MISSING_IMAGE")
        try:
            img_bytes = base64.b64decode(img_b64, validate=True)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_IMAGE_B64") from None
        if not img_bytes or len(img_bytes) > int(1.5 * 1024 * 1024):
            raise HTTPException(status_code=422, detail="IMAGE_SIZE_INVALID")
        mime_type = str(body.get("mime_type") or "image/jpeg").strip().lower()
        if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
            mime_type = "image/jpeg"
        title = str(body.get("title") or "魔法彩虹画").strip()[:48] or "魔法彩虹画"
        src = str(body.get("source_terminal") or term).strip()[:32] or term
        fallback_comment = str(body.get("ai_comment") or "").strip()[:180]
        request_praise = bool(body.get("request_ai_praise", not fallback_comment))
        ai_comment = fallback_comment

        if request_praise:
            provider: Any = getattr(app.state, "chat_provider", None)
            if provider is not None and getattr(provider, "configured", False) and callable(getattr(provider, "complete_vision", None)):
                sys_prompt = (
                    "你是住在电视和墨水屏里的小橘猫团团。"
                    "请用温暖夸奖的口语点评3岁宝宝的画作，最多两句话、不超过55个汉字，"
                    "绝不使用Markdown、表情符号、网址或电话。"
                )
                usr_prompt = f"宝宝刚画了一幅《{title}》，请具体夸夸画面里的颜色或形状！"
                try:
                    reply = await asyncio.to_thread(
                        provider.complete_vision,
                        sys_prompt,
                        usr_prompt,
                        img_b64,
                        mime_type,
                    )
                    cleaned, _ = chat_rules.check_output(reply.text or "", truncated=bool(getattr(reply, "truncated", False)))
                    if cleaned:
                        ai_comment = cleaned
                except Exception as err:  # noqa: BLE001 - safe child fallback
                    log.warning("gallery_praise error=%s", type(err).__name__)
        if not ai_comment:
            ai_comment = "画得真有创意呀，团团好喜欢！"

        entry = await asyncio.to_thread(
            _hub().save_gallery_item,
            src,
            title,
            ai_comment,
            img_bytes,
            mime_type,
        )
        mem = _memory()
        if mem is not None:
            mem.record_episode_async(src, "gallery", f"画了或拍了「{title}」：{ai_comment[:40]}")
        return JSONResponse({"ok": True, **entry}, headers={"Cache-Control": "no-store"})

    @router.get("/v1/gallery/{item_id}/image")
    def gallery_image(request: Request, item_id: str):
        _authorize(request)
        found = _hub().get_gallery_file(item_id)
        if found is None:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        path, mime = found
        return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})

    @router.get("/v1/learning/mastery")
    def get_mastery(request: Request, domain: str | None = None, due_only: bool = False) -> JSONResponse:
        _authorize(request)
        return JSONResponse({"items": _hub().list_mastery(domain=domain, due_only=due_only)})

    @router.post("/v1/learning/mastery")
    async def post_mastery(request: Request) -> JSONResponse:
        _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        items = body.get("items") if isinstance(body, dict) else body
        if not isinstance(items, list):
            raise HTTPException(status_code=400, detail="INVALID_ITEMS")
        updated = _hub().upsert_mastery(items)
        return JSONResponse({"ok": True, "updated": updated})

    @router.post("/v1/hub/presence")
    async def post_presence(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        snap = _hub().update_presence(str(body.get("terminal_id") or term), body)
        return JSONResponse(snap, headers={"Cache-Control": "no-store"})

    @router.post("/v1/hub/mic-arbitrate")
    async def post_mic_arbitrate(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            body = {}
        b = body if isinstance(body, dict) else {}
        res = _hub().arbitrate_mic(
            str(b.get("terminal_id") or term),
            speech_energy=int(b.get("speech_energy") or 0),
        )
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.get("/v1/hub/health")
    def get_hub_health(request: Request) -> JSONResponse:
        _authorize(request)
        hub_inst = _hub()
        state = hub_inst.get_state()
        rt = _router()
        mem = _memory()
        books_svc = _books()
        provider = getattr(app.state, "chat_provider", None)
        status_fn = getattr(provider, "engine_status", None)
        engine = status_fn() if callable(status_fn) else {"configured": bool(getattr(provider, "configured", False))}
        return JSONResponse(
            {
                "ok": True,
                "presence": hub_inst.get_presence(),
                "policy": hub_inst.get_tv_policy(),
                "revision": state.get("revision", 1),
                "total_stars": state.get("total_stars", 0),
                "memory_cards": len(mem.list_cards(limit=50)) if mem is not None else 0,
                "books_ready": sum(
                    1 for b in (books_svc.list_index(limit=50) if books_svc is not None else [])
                    if b.get("kpb2_status") == "ready"
                ),
                "quota": rt.quota_snapshot() if rt is not None else [],
                "engine": engine,
            },
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/v1/hub/remote")
    async def post_remote(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        try:
            res = _hub().dispatch_remote(
                str(body.get("terminal_id") or term),
                str(body.get("key") or ""),
                body.get("payload") if isinstance(body.get("payload"), dict) else {},
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from None
        return JSONResponse(res)

    @router.post("/v1/hub/handoff")
    async def post_handoff(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        res = _hub().dispatch_handoff(
            str(body.get("from_terminal") or term),
            str(body.get("to_terminal") or "board_565"),
            str(body.get("kind") or "book"),
            body.get("payload") if isinstance(body.get("payload"), dict) else {},
        )
        return JSONResponse(res)

    @router.get("/v1/hub/policy")
    def get_policy(request: Request) -> JSONResponse:
        _authorize(request)
        return JSONResponse(_hub().get_tv_policy(), headers={"Cache-Control": "no-store"})

    @router.post("/v1/hub/policy")
    async def post_policy(request: Request) -> JSONResponse:
        _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        return JSONResponse(_hub().update_tv_policy(body), headers={"Cache-Control": "no-store"})

    @router.get("/v1/books/index")
    def books_index(request: Request, limit: int = 50, ready_only: bool = False) -> JSONResponse:
        _authorize(request)
        return JSONResponse(
            {"items": _books().list_index(limit=limit, ready_only=ready_only)},
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/v1/books/index")
    async def books_index_upsert(request: Request) -> JSONResponse:
        _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        items = body.get("items") if isinstance(body, dict) else body
        if not isinstance(items, list):
            raise HTTPException(status_code=400, detail="INVALID_ITEMS")
        updated = _books().upsert_index(items)
        return JSONResponse({"ok": True, "updated": updated}, headers={"Cache-Control": "no-store"})

    @router.post("/v1/books/build")
    async def books_build(request: Request) -> JSONResponse:
        term = _authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        pages = body.get("pages")
        if not isinstance(pages, list):
            raise HTTPException(status_code=422, detail="INVALID_PAGES")
        try:
            res = await asyncio.to_thread(
                _books().build_kpb2_from_pages,
                str(body.get("book_id") or ""),
                str(body.get("title") or ""),
                pages,
                category=str(body.get("category") or ""),
                sub_category=str(body.get("sub_category") or ""),
                media_type=str(body.get("media_type") or "PDF"),
                audio_mode=str(body.get("audio_mode") or "NONE"),
                last_page=int(body.get("last_page") or 0),
                page_timestamps=body.get("page_timestamps") if isinstance(body.get("page_timestamps"), dict) else None,
                terminal_id=str(body.get("terminal_id") or term),
                synthesize_tts=bool(body.get("synthesize_tts", True)),
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from None
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.put("/v1/books/{book_id}/kpb2")
    async def books_upload_kpb2(request: Request, book_id: str, title: str = "") -> JSONResponse:
        term = _authorize(request)
        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > 16 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="KPB2_TOO_LARGE")
            chunks.append(chunk)
        blob = b"".join(chunks)
        resolved_title = (title or request.headers.get("x-book-title", "")).strip()
        try:
            res = await asyncio.to_thread(
                _books().ingest_prebuilt_kpb2,
                book_id,
                resolved_title,
                blob,
                terminal_id=term,
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from None
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.get("/v1/books/{book_id}/kpb2")
    def books_download_kpb2(request: Request, book_id: str):
        _authorize(request)
        found = _books().get_kpb2_file(book_id)
        if found is None:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return FileResponse(
            found,
            media_type="application/octet-stream",
            headers={"Cache-Control": "no-store"},
        )

    # -- V31 Phase 1: Agent, dual-layer memory, quota & parent NL control ----

    @router.post("/v1/brain/agent")
    async def brain_agent(request: Request) -> JSONResponse:
        term = _authorize(request)
        ag = _agent()
        if ag is None:
            raise HTTPException(status_code=503, detail="AGENT_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        text = str(body.get("question") or body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="EMPTY_QUESTION")
        res = await asyncio.to_thread(
            ag.run_child_turn,
            str(body.get("terminal_id") or term)[:40],
            text,
            speaker_name=str(body.get("speaker_name") or "")[:16],
            emotion=str(body.get("emotion") or "")[:16],
        )
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.get("/v1/hub/memory")
    def hub_memory_list(request: Request) -> JSONResponse:
        _authorize(request)
        mem = _memory()
        rt = _router()
        cards = mem.list_cards(limit=40) if mem is not None else []
        quota = rt.quota_snapshot() if rt is not None else []
        return JSONResponse({"cards": cards, "quota": quota}, headers={"Cache-Control": "no-store"})

    @router.post("/v1/hub/memory/recall")
    async def hub_memory_recall(request: Request) -> JSONResponse:
        _authorize(request)
        mem = _memory()
        if mem is None:
            raise HTTPException(status_code=503, detail="MEMORY_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        query = str((body or {}).get("query") or "").strip() if isinstance(body, dict) else ""
        res = await asyncio.to_thread(mem.recall, query)
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.post("/v1/hub/memory/distill")
    async def hub_memory_distill(request: Request) -> JSONResponse:
        _authorize(request)
        mem = _memory()
        if mem is None:
            raise HTTPException(status_code=503, detail="MEMORY_UNAVAILABLE")
        saved = await asyncio.to_thread(mem.distill_recent_memories, _hub().get_state())
        return JSONResponse({"ok": True, "count": len(saved), "cards": saved}, headers={"Cache-Control": "no-store"})

    @router.post("/v1/hub/parent/nl")
    async def hub_parent_nl(request: Request) -> JSONResponse:
        _authorize(request)
        ag = _agent()
        if ag is None:
            raise HTTPException(status_code=503, detail="AGENT_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        inst = str(body.get("instruction") or "").strip()
        if not inst:
            raise HTTPException(status_code=400, detail="EMPTY_INSTRUCTION")
        res = await asyncio.to_thread(ag.apply_parent_nl, inst)
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.post("/v1/hub/parent/nl/{audit_id}/rollback")
    async def hub_parent_nl_rollback(audit_id: str, request: Request) -> JSONResponse:
        _authorize(request)
        ag = _agent()
        if ag is None:
            raise HTTPException(status_code=503, detail="AGENT_UNAVAILABLE")
        res = await asyncio.to_thread(ag.rollback_parent_nl, audit_id)
        if res is None:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.post("/v1/hub/autonomy/tick")
    async def hub_autonomy_tick(request: Request) -> JSONResponse:
        _authorize(request)
        ag = _agent()
        if ag is None:
            raise HTTPException(status_code=503, detail="AGENT_UNAVAILABLE")
        taken = await asyncio.to_thread(ag.evaluate_autonomy_tick)
        return JSONResponse({"ok": True, "actions": taken}, headers={"Cache-Control": "no-store"})

    # -- V31 Phase 2: Progressive AI books & camera treasure hunt -----------

    @router.post("/v1/books/progressive/create")
    async def progressive_book_create(request: Request) -> JSONResponse:
        term = _authorize(request)
        ps = _pstudio()
        if ps is None:
            raise HTTPException(status_code=503, detail="PROGRESSIVE_STUDIO_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")

        topic = str(body.get("topic") or "").strip()
        protagonist = str(body.get("protagonist") or "团团").strip() or "团团"
        page_count = int(body.get("page_count") or 6)
        auto_push = bool(body.get("auto_push_board", False))
        ref_bytes: bytes | None = None
        ref_mime = "image/jpeg"

        gal_id = str(body.get("gallery_id") or "").strip()
        if gal_id:
            found = _hub().get_gallery_file(gal_id)
            if found is not None:
                ref_bytes = found[0].read_bytes()
                ref_mime = found[1]
        if ref_bytes is None:
            b64 = str(body.get("ref_image_b64") or "").strip()
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            if b64:
                try:
                    raw = base64.b64decode(b64, validate=True)
                    if 0 < len(raw) <= 2 * 1024 * 1024:
                        ref_bytes = raw
                        m = str(body.get("ref_mime") or "image/jpeg").strip().lower()
                        if m in {"image/jpeg", "image/png", "image/webp"}:
                            ref_mime = m
                except ValueError:
                    raise HTTPException(status_code=400, detail="INVALID_REF_IMAGE") from None
        try:
            manifest = await asyncio.to_thread(
                ps.start_book,
                topic,
                protagonist=protagonist,
                ref_image_bytes=ref_bytes,
                ref_mime=ref_mime,
                source_terminal=str(body.get("terminal_id") or term)[:32],
                page_count=page_count,
                auto_push_board=auto_push,
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from None
        return JSONResponse(manifest, headers={"Cache-Control": "no-store"})

    @router.get("/v1/books/progressive")
    def progressive_book_list(request: Request, limit: int = 20) -> JSONResponse:
        _authorize(request)
        ps = _pstudio()
        items = ps.list_books(limit=limit) if ps is not None else []
        return JSONResponse({"items": items}, headers={"Cache-Control": "no-store"})

    @router.get("/v1/books/progressive/{book_id}")
    def progressive_book_get(book_id: str, request: Request) -> JSONResponse:
        _authorize(request)
        ps = _pstudio()
        if ps is None:
            raise HTTPException(status_code=503, detail="PROGRESSIVE_STUDIO_UNAVAILABLE")
        man = ps.get_manifest(book_id)
        if man is None:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return JSONResponse(man, headers={"Cache-Control": "no-store"})

    @router.get("/v1/books/progressive/{book_id}/page/{page_no}/image")
    def progressive_book_page_image(book_id: str, page_no: str, request: Request):
        _authorize(request)
        try:
            page_int = int(page_no)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_PAGE_NO") from None
        ps = _pstudio()
        found = ps.get_page_file(book_id, page_int, "image") if ps is not None else None
        if found is None:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return FileResponse(found[0], media_type=found[1], headers={"Cache-Control": "no-store"})

    @router.get("/v1/books/progressive/{book_id}/page/{page_no}/audio")
    def progressive_book_page_audio(book_id: str, page_no: str, request: Request):
        _authorize(request)
        try:
            page_int = int(page_no)
        except ValueError:
            raise HTTPException(status_code=422, detail="INVALID_PAGE_NO") from None
        ps = _pstudio()
        found = ps.get_page_file(book_id, page_int, "audio") if ps is not None else None
        if found is None:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return FileResponse(found[0], media_type=found[1], headers={"Cache-Control": "no-store"})

    @router.post("/v1/brain/treasure/start")
    async def treasure_start(request: Request) -> JSONResponse:
        term = _authorize(request)
        th = _treasure()
        if th is None:
            raise HTTPException(status_code=503, detail="TREASURE_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            body = {}
        b = body if isinstance(body, dict) else {}
        res = th.start_challenge(
            str(b.get("terminal_id") or term)[:40],
            mode=str(b.get("mode") or "mixed")[:16],
            child_name=str(b.get("child_name") or "")[:16],
            exclude_en=str(b.get("exclude_en") or "")[:24],
        )
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.post("/v1/brain/treasure/verify")
    async def treasure_verify(request: Request) -> JSONResponse:
        term = _authorize(request)
        th = _treasure()
        if th is None:
            raise HTTPException(status_code=503, detail="TREASURE_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        cid = str(body.get("challenge_id") or "").strip()
        img_b64 = str(body.get("image_b64") or "").strip()
        if "," in img_b64 and img_b64.startswith("data:"):
            img_b64 = img_b64.split(",", 1)[1]
        if not cid or not img_b64:
            raise HTTPException(status_code=400, detail="MISSING_CHALLENGE_OR_IMAGE")
        try:
            img_bytes = base64.b64decode(img_b64, validate=True)
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_IMAGE_B64") from None
        mime = str(body.get("mime_type") or "image/jpeg").strip().lower()
        if mime not in {"image/jpeg", "image/png", "image/webp"}:
            mime = "image/jpeg"
        try:
            res = await asyncio.to_thread(th.verify_photo, cid, img_bytes, mime, str(body.get("terminal_id") or term)[:40])
        except KeyError:
            raise HTTPException(status_code=404, detail="CHALLENGE_NOT_FOUND") from None
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from None
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    # -- V31 Phase 3: Native audio turn, cached expressive TTS & daily plan --

    @router.post("/v1/brain/audio/turn")
    async def brain_audio_turn(request: Request) -> JSONResponse:
        term = _authorize(request)
        na = _native_audio()
        if na is None:
            raise HTTPException(status_code=503, detail="NATIVE_AUDIO_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        b64 = str(body.get("audio_b64") or "").strip()
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        if not b64:
            raise HTTPException(status_code=400, detail="EMPTY_AUDIO")
        try:
            audio_bytes = base64.b64decode(b64, validate=True)
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_AUDIO_B64") from None
        mime = str(body.get("mime_type") or "audio/wav").strip().lower()
        if mime not in {"audio/wav", "audio/x-wav", "audio/mp3", "audio/mpeg", "audio/ogg", "audio/mp4"}:
            mime = "audio/wav"
        try:
            res = await asyncio.to_thread(
                na.understand_audio_turn,
                audio_bytes,
                mime,
                terminal_id=str(body.get("terminal_id") or term)[:40],
                scene=str(body.get("scene") or "Home")[:32],
                speaker_name=str(body.get("speaker_name") or "")[:16],
                expected_english=str(body.get("expected_english") or "")[:24],
                run_agent=bool(body.get("run_agent", False)),
            )
        except ValueError as err:
            raise HTTPException(status_code=422, detail=str(err)) from None
        return JSONResponse(res, headers={"Cache-Control": "no-store"})

    @router.post("/v1/brain/tts")
    async def brain_tts(request: Request) -> Response:
        _authorize(request)
        na = _native_audio()
        if na is None:
            raise HTTPException(status_code=503, detail="TTS_UNAVAILABLE")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="EMPTY_TEXT")
        out = await asyncio.to_thread(
            na.synthesize_expressive_wav,
            text,
            voice_name=str(body.get("voice_name") or "Aoede").strip(),
            style=str(body.get("style") or "warm").strip(),
        )
        if out is None:
            raise HTTPException(status_code=503, detail="TTS_FAILED")
        wav_bytes, src_tag = out
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={"X-Tts-Source": src_tag, "Cache-Control": "no-store"},
        )

    @router.get("/v1/learning/daily-plan")
    async def learning_daily_plan(request: Request) -> JSONResponse:
        _authorize(request)
        pl = _planner()
        if pl is None:
            raise HTTPException(status_code=503, detail="PLANNER_UNAVAILABLE")
        plan = await asyncio.to_thread(pl.get_or_build_plan, force_refresh=False)
        return JSONResponse(plan, headers={"Cache-Control": "no-store"})

    @router.post("/v1/learning/daily-plan/refresh")
    async def learning_daily_plan_refresh(request: Request) -> JSONResponse:
        _authorize(request)
        pl = _planner()
        if pl is None:
            raise HTTPException(status_code=503, detail="PLANNER_UNAVAILABLE")
        plan = await asyncio.to_thread(pl.get_or_build_plan, force_refresh=True)
        return JSONResponse(plan, headers={"Cache-Control": "no-store"})

    @router.get("/v1/hub/stream")
    async def hub_stream(request: Request):
        _authorize(request)
        raw_last = request.headers.get("last-event-id", "0").strip()
        try:
            last_id = max(0, int(raw_last))
        except ValueError:
            last_id = 0

        queue, replay = _hub().broker.subscribe(last_event_id=last_id)

        async def _gen():
            try:
                init_data = json.dumps(_hub().get_state(), ensure_ascii=False, separators=(",", ":"))
                yield f"event: hello\ndata: {init_data}\n\n"
                for eid, etype, payload in replay:
                    yield f"id: {eid}\nevent: {etype}\ndata: {payload}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        eid, etype, payload = await asyncio.wait_for(queue.get(), timeout=20.0)
                        yield f"id: {eid}\nevent: {etype}\ndata: {payload}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                _hub().broker.unsubscribe(queue)

        return StreamingResponse(
            _gen(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return router
