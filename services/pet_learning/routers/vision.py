"""Multimodal vision endpoint compatible with XiaoZhi EspVideo::Explain (V26).

Accepts POST /v1/vision/explain with multipart/form-data (`question` + `file` JPEG),
authenticates using either an enrolled device bearer token or the shared voice token,
delegates to ``chat_provider.complete_vision(...)`` (Gemini Interactions API), and
always returns a child-safe Mandarin reply suitable for e-paper subtitle and TTS.

Uses stdlib ``email.parser.BytesParser`` so ``python-multipart`` is not required.
"""
from __future__ import annotations

import base64
from email import policy as email_policy
from email.parser import BytesParser
import hashlib
import hmac
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import chat_rules

log = logging.getLogger("pet_learning.vision")

MAX_IMAGE_BYTES = 512 * 1024
MAX_MULTIPART_BYTES = MAX_IMAGE_BYTES + 64 * 1024
DEFAULT_QUESTION = "请用哄3岁小朋友的温柔可爱语气告诉我照片里是什么，如果看到画画请具体夸一夸。"
SAFE_VISION_FALLBACK = "团团看到啦，真有意思！我们一起仔细看看它吧。"
VISION_SYSTEM = (
    "你是住在电子墨水屏里温柔可爱的小橘猫「团团」，正在陪3到6岁的小朋友看东西或看画作。"
    "用简单温暖的口语回复，最多两句话、不超过65个汉字，适合直接朗读和显示。"
    "绝不使用Markdown、列表、表情符号、网址或电话，也不询问孩子的姓名、住址或学校。"
)


def _authorize(request: Request) -> bool:
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        return False
    token = auth[7:].strip()
    if not token or len(token) > 256:
        return False
    settings = request.app.state.settings
    expected = getattr(settings, "voice_token", "") or ""
    if expected and hmac.compare_digest(
        hashlib.sha256(token.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    ):
        return True
    store = getattr(request.app.state, "pet_store", None)
    device_id = (request.headers.get("x-pet-device-id", "") or request.headers.get("device-id", "")).strip()
    if store is not None:
        auth_fn = getattr(store, "authenticated", None)
        if device_id and callable(auth_fn) and auth_fn(device_id, token):
            return True
        # EspVideo::Explain() sends hardware MAC in Device-Id rather than tt-... dev_id.
        auth_any = getattr(store, "authenticated_any", None)
        if callable(auth_any) and auth_any(token):
            return True
    return False


def _parse_multipart(content_type: str, body: bytes) -> tuple[str, bytes, str]:
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1", errors="replace")
    msg = BytesParser(policy=email_policy.default).parsebytes(header + body)
    if not msg.is_multipart():
        raise HTTPException(status_code=400, detail="MALFORMED_MULTIPART")
    question = ""
    image_bytes = b""
    mime_type = "image/jpeg"
    found_file = False
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        if payload is None:
            raw = part.get_payload()
            payload = raw.encode("utf-8", errors="ignore") if isinstance(raw, str) else b""
        if name == "question":
            question = payload.decode("utf-8", errors="ignore").strip()
        elif name == "file":
            found_file = True
            image_bytes = payload
            ct = (part.get_content_type() or "image/jpeg").split(";", 1)[0].strip().lower()
            mime_type = "image/jpeg" if ct == "image/jpg" else ct
    if not found_file:
        raise HTTPException(status_code=400, detail="MISSING_IMAGE")
    return question, image_bytes, mime_type


def create_router(app) -> APIRouter:
    router = APIRouter(tags=["vision"])

    @router.post("/v1/vision/explain")
    async def vision_explain(request: Request) -> JSONResponse:
        if not _authorize(request):
            raise HTTPException(status_code=401, detail="UNAUTHORIZED")
        content_type = request.headers.get("content-type", "")
        if "multipart/form-data" not in content_type.lower():
            raise HTTPException(status_code=400, detail="INVALID_CONTENT_TYPE")

        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_MULTIPART_BYTES:
                raise HTTPException(status_code=413, detail="INVALID_IMAGE_SIZE")
            chunks.append(chunk)
        body = b"".join(chunks)

        raw_question, image_bytes, mime_type = _parse_multipart(content_type, body)
        question = raw_question[:120] if raw_question else DEFAULT_QUESTION

        # V32: Portable 5.65-inch OV2640 Treasure Hunt bridge via [TREASURE:<challenge_id>]
        if raw_question.startswith("[TREASURE:") and "]" in raw_question:
            cid = raw_question[len("[TREASURE:"):raw_question.index("]")].strip()
            th = getattr(app.state, "treasure_hunt", None)
            if th is not None and cid:
                src_term = (
                    request.headers.get("x-pet-device-id", "")
                    or request.headers.get("device-id", "")
                    or "board_565"
                ).strip()
                try:
                    res = th.verify_photo(cid, image_bytes, mime_type, src_term)
                    reply_txt = str(res.get("praise_spoken") or res.get("reply") or SAFE_VISION_FALLBACK)
                    matched = bool(res.get("matched", False))
                    if matched:
                        hub = getattr(app.state, "canonical_hub", None)
                        if hub is not None:
                            try:
                                hub.save_gallery_item(
                                    source_terminal="board_treasure",
                                    title=f"寻宝成功：{res.get('detected_item') or res.get('target_cn') or '小宝藏'}"[:40],
                                    ai_comment=reply_txt,
                                    image_bytes=image_bytes,
                                    mime_type=mime_type,
                                )
                            except Exception:  # noqa: BLE001
                                pass
                    return JSONResponse({
                        "success": True,
                        "text": reply_txt,
                        "matched": matched,
                        "stars": int(res.get("stars_awarded") or 0),
                        "treasure": True,
                    })
                except KeyError:
                    return JSONResponse({"success": True, "text": "这个寻宝任务已经结束啦，再点寻宝开新一题吧！", "matched": False})
                except Exception as terr:  # noqa: BLE001
                    log.warning("vision treasure_verify error=%s", type(terr).__name__)
                    return JSONResponse({"success": True, "text": "团团没看清，靠近一点再拍一次吧！", "matched": False})

        if chat_rules.check_input(question):
            return JSONResponse({"success": True, "text": SAFE_VISION_FALLBACK})

        if not image_bytes:
            raise HTTPException(status_code=400, detail="INVALID_IMAGE_SIZE")
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="INVALID_IMAGE_SIZE")
        if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
            mime_type = "image/jpeg"

        provider: Any = getattr(app.state, "chat_provider", None)
        vision_fn = getattr(provider, "complete_vision", None)
        if provider is None or not getattr(provider, "configured", False) or not callable(vision_fn):
            return JSONResponse({"success": True, "text": SAFE_VISION_FALLBACK})

        b64 = base64.b64encode(image_bytes).decode("ascii")
        try:
            reply = vision_fn(VISION_SYSTEM, question, b64, mime_type=mime_type)
            if reply and reply.text:
                cleaned, why = chat_rules.check_output(reply.text, truncated=reply.truncated)
                if cleaned:
                    payload_out: dict[str, Any] = {"success": True, "text": cleaned}
                    hub = getattr(app.state, "canonical_hub", None)
                    if hub is not None:
                        try:
                            src_term = (
                                request.headers.get("x-pet-device-id", "")
                                or request.headers.get("device-id", "")
                                or "board_photo"
                            ).strip()
                            gal_title = (
                                "5.65寸宝宝涂鸦"
                                if src_term == "board_inkpad"
                                else (raw_question or "团团的小发现")[:40]
                            )
                            saved = hub.save_gallery_item(
                                source_terminal=src_term,
                                title=gal_title,
                                ai_comment=cleaned,
                                image_bytes=image_bytes,
                                mime_type=mime_type,
                            )
                            payload_out["gallery_id"] = saved["item_id"]
                            mem = getattr(request.app.state, "memory_store", None)
                            if mem is not None:
                                mem.record_episode_async(
                                    src_term,
                                    "vision",
                                    f"用墨水屏拍了「{(raw_question or '小发现')[:24]}」：{cleaned[:40]}",
                                )
                        except Exception as gerr:  # noqa: BLE001 - never fail vision reply on gallery save
                            log.warning("vision gallery save error=%s", type(gerr).__name__)
                    return JSONResponse(payload_out)
                log.info("vision output filtered rule=%s", why)
        except Exception as err:  # noqa: BLE001 - never expose internal provider error to child device
            log.warning("vision provider error=%s", type(err).__name__)
        return JSONResponse({"success": True, "text": SAFE_VISION_FALLBACK})

    return router
