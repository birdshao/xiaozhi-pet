import ipaddress
import json
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import Field

from ..models import EventBatch, QuizAnswer, StrictModel, VoiceQuery
from ..pairing import device_auth
from ..voice import PageContext
from ..intent import resolve


class ReaderContext(StrictModel):
    scene: Literal["HOME", "READER", "GAME"]
    page: int = Field(ge=1, le=1000)
    content_id: int | None = Field(default=None, ge=0, le=65535)
    revision: int | None = Field(default=None, ge=0, le=65535)
    header_crc: str | None = Field(default=None, pattern=r"^[0-9a-f]{8}$")
    # Pre-S4 bridge to the legacy `pages` table; S4 resolves content_id/revision instead.
    book_id: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]{2,63}$")


def create_router(store, quiz, reader):
    router = APIRouter()
    # Device-token routes; the shared device_auth dependency authenticates all of them.
    devices = APIRouter(dependencies=[Depends(device_auth)])

    @devices.post("/v1/devices/{device_id}/intent")
    def classify_intent(device_id: str, query: VoiceQuery,
                        authorization: str | None = Header(default=None)) -> dict:
        context = store.snapshot(device_id)
        learning_reply = quiz.intent(device_id, query.text, quiet=context["quiet"])
        if learning_reply is not None:
            return learning_reply
        # Preserve legacy STORY_OPEN/PAGE_NEXT PetStore behavior when an
        # existing device has already opened a book with Pet events.
        if context["mode"] == "STORY":
            legacy_reply = resolve(query.text, context, store.page)
            if legacy_reply["kind"] != "fallback":
                return legacy_reply
        story_reply = reader.intent(device_id, query.text, quiet=context["quiet"])
        if story_reply is not None:
            return story_reply
        return resolve(query.text, context, store.page)

    @devices.put("/v1/devices/{device_id}/context")
    def put_context(device_id: str, body: ReaderContext, request: Request) -> dict:
        request.app.state.voice_turns.contexts.put(device_id, PageContext(**body.model_dump()))
        return {"status": "ok", "expires_in": 120}

    def _require_voice_auth(request: Request, authorization: str | None):
        turns = request.app.state.voice_turns
        scheme, _, token = (authorization or "").partition(" ")
        if scheme != "Bearer" or not turns.authorized(token):
            raise HTTPException(status_code=401, detail="VOICE_AUTH_REQUIRED")
        # Internal-only allowlist: the public proxy must never carry this route (§3.3 N6).
        settings = request.app.state.settings
        peer = request.client.host if request.client else ""
        try:
            address = ipaddress.ip_address(peer)
        except ValueError:
            address = None
        if (address is None or str(address) == settings.trusted_proxy
                or not any(address in net for net in settings.voice_peer_networks())
                or any(name in request.headers for name in
                       ("x-forwarded-for", "forwarded", "x-real-ip"))):
            raise HTTPException(status_code=403, detail="VOICE_INTERNAL_ONLY")
        return turns

    # Voice-service route: authenticated by the separate voice token (the XiaoZhi server
    # holds no device token), so it deliberately does not use device_auth.
    @router.post("/v1/voice/{device_id}/turn")
    async def voice_turn(device_id: str, request: Request,
                         authorization: str | None = Header(default=None)) -> dict:
        turns = _require_voice_auth(request, authorization)
        body = await request.body()
        # Off the event loop: an open-chat turn waits up to 6 s for the model.
        result = await run_in_threadpool(turns.turn, device_id, body)
        content = json.dumps(result, ensure_ascii=False,
                             separators=(",", ":")).encode("utf-8")
        # The guard verifies this before speaking: a rogue host cannot make the pet talk.
        return Response(content, media_type="application/json", headers={
            "X-Voice-Signature": turns.sign(turns.turn_id_of(body), content),
            "Cache-Control": "no-store"})

    @router.post("/v1/voice/{device_id}/turn/stream")
    async def voice_turn_stream(device_id: str, request: Request,
                                authorization: str | None = Header(default=None)):
        turns = _require_voice_auth(request, authorization)
        body = await request.body()
        turn_id = turns.turn_id_of(body)

        def ndjson_stream():
            for item in turns.turn_stream(device_id, body):
                payload_bytes = json.dumps(
                    item, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
                sig = turns.sign(turn_id, payload_bytes)
                line = json.dumps(
                    {"payload": item, "sig": sig},
                    ensure_ascii=False, separators=(",", ":"),
                ) + "\n"
                yield line.encode("utf-8")

        return StreamingResponse(
            ndjson_stream(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    router.include_router(devices)
    return router
