"""FastAPI PetLearning MVP for a self-hosted XiaoZhi voice bridge.

Run only on loopback / behind an authenticated TLS reverse proxy.
Authentication is device-scoped, provisioned offline, and never managed by LLM.
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from . import chat_provider, commands, distribution
from .adaptive_plan import AdaptiveDailyPlanner
from .agent_brain import CrossTerminalAgent
from .ai_insights import AiInsightsService
from .book_pipeline import BookPipeline
from .canonical import CanonicalPetHub
from .db import connect
from .gemini_router import GeminiModelRouter
from .mailbox import MailboxStore
from .memory_store import DualMemoryStore
from .native_audio import NativeAudioPipeline
from .open_chat import OpenChat
from .progressive_studio import ProgressiveBookStudio
from .treasure_hunt import TreasureHuntEngine
from .config import Settings
from .auth import ParentAuth
from . import pairing
from .routers import device, voice, parent, vision, hub
from .quiz import QuizEngine
from .story_reader import StoryReader
from .story_studio import StoryStudio
from .store import PetStore
from . import ota, panel, profile, sync
from .voice import VoiceTurns


def _enable_voice_logging() -> None:
    """uvicorn only configures its own loggers: without this the root logger sits at
    WARNING and `voice_turn kind= reason= ms=` (INFO) never reaches the container log."""
    logger = logging.getLogger("pet_learning")
    if logger.level == logging.NOTSET:
        logger.setLevel(logging.INFO)
    if not logging.getLogger().handlers and not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)


def create_app(filename: str | Path | None = None, *, settings: Settings | None = None) -> FastAPI:
    _enable_voice_logging()
    settings = settings or Settings.load()
    settings.validate()
    database = filename or settings.database
    store = PetStore(database)
    quiz = QuizEngine(database)
    reader = StoryReader(database)
    app = FastAPI(
        title="xiaozhi-pet PetLearning MVP",
        version="0.2.0",
        docs_url=None if settings.production else "/docs",
        redoc_url=None if settings.production else "/redoc",
        openapi_url=None if settings.production else "/openapi.json",
        description="Authenticated pet replay receipts and reviewed local learning content.",
    )
    app.state.settings = settings
    app.state.parent_auth = ParentAuth(database, settings)
    app.state.pet_store = store
    app.state.quiz_engine = quiz
    app.state.story_reader = reader
    app.state.mailbox = MailboxStore(database, settings)
    app.state.voice_turns = VoiceTurns(store, database, settings, mailbox=app.state.mailbox)
    # S6: swappable provider (tests put a FakeChatProvider here); read on every turn.
    app.state.chat_provider = chat_provider.from_settings(settings)
    app.state.ai_insights = AiInsightsService(lambda: app.state.chat_provider, timezone=settings.timezone)
    app.state.canonical_hub = CanonicalPetHub(
        database,
        Path(database).resolve().parent / "gallery",
        timezone=settings.timezone,
    )
    app.state.book_pipeline = BookPipeline(
        database,
        Path(database).resolve().parent / "books",
        broker=app.state.canonical_hub.broker,
    )
    app.state.gemini_router = GeminiModelRouter(database, settings)
    app.state.memory_store = DualMemoryStore(
        database,
        lambda: app.state.gemini_router,
        timezone=settings.timezone,
    )
    app.state.agent_brain = CrossTerminalAgent(
        database,
        app.state.canonical_hub,
        app.state.book_pipeline,
        app.state.memory_store,
        lambda: app.state.gemini_router,
        progressive_studio_getter=lambda: getattr(app.state, "progressive_studio", None),
        timezone=settings.timezone,
    )
    app.state.progressive_studio = ProgressiveBookStudio(
        database,
        Path(database).resolve().parent / "books",
        app.state.book_pipeline,
        app.state.canonical_hub,
        app.state.memory_store,
        lambda: app.state.gemini_router,
        timezone=settings.timezone,
    )
    app.state.treasure_hunt = TreasureHuntEngine(
        app.state.canonical_hub,
        app.state.memory_store,
        lambda: app.state.gemini_router,
        lambda: app.state.chat_provider,
    )
    app.state.native_audio = NativeAudioPipeline(
        Path(database).resolve().parent / "tts_cache",
        app.state.canonical_hub,
        app.state.memory_store,
        lambda: app.state.gemini_router,
        agent_getter=lambda: getattr(app.state, "agent_brain", None),
    )
    app.state.adaptive_planner = AdaptiveDailyPlanner(
        Path(database).resolve().parent / "daily_plans",
        app.state.canonical_hub,
        app.state.book_pipeline,
        app.state.memory_store,
        lambda: app.state.gemini_router,
        timezone=settings.timezone,
    )
    if (
        str(database) != ":memory:"
        and os.environ.get("KID_PET_DISABLE_GUARDIAN") != "1"
        and "PYTEST_CURRENT_TEST" not in os.environ
    ):
        app.state.agent_brain.start_background_guardian(interval_s=60.0)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        if request.url.path.startswith("/v1/parent/"):
            # FastAPI's default errors echo invalid input, including credentials.
            return JSONResponse(status_code=422, content={"detail": "INVALID_PARENT_REQUEST"},
                                headers={"Cache-Control": "no-store"})
        return await request_validation_exception_handler(request, exc)

    # Developer-only interactive preview. Disabled by default and static:
    # no token, content approval, storage or parental admin endpoints.
    # Bind uvicorn to loopback and use a separate test device ID.
    def playground_file(name: str, media_type: str):
        if settings.production or os.environ.get("KID_PET_ENABLE_PLAYGROUND", str(int(settings.playground))) != "1":
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        file = Path(__file__).resolve().parent / "playground" / name
        response = FileResponse(file, media_type=media_type)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self' data:; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.get("/play", include_in_schema=False)
    def playground():
        return playground_file("index.html", "text/html; charset=utf-8")

    @app.get("/play/{asset}", include_in_schema=False)
    def playground_asset(asset: str):
        if asset not in {"play.js", "play.css"}:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return playground_file(asset, "text/javascript" if asset == "play.js" else "text/css")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(device.create_router(store, quiz, reader))
    app.include_router(voice.create_router(store, quiz, reader))
    app.include_router(vision.create_router(app))
    app.include_router(hub.create_router(app))
    app.include_router(parent.router)
    pairing.mount(app, database)
    app.include_router(sync.create_router(app, store))
    app.state.state_sync.project_hooks.append(
        lambda db, dev_id, memory, stickers, now: app.state.canonical_hub.absorb_legacy_snapshot(
            db, dev_id, memory, stickers, now
        )
    )
    app.include_router(distribution.create_router(app, database))

    def _enqueue_content_sync(device_id: str) -> None:
        now = int(app.state.content_catalog.clock())
        with connect(database) as db:
            db.execute("BEGIN IMMEDIATE")
            commands.supersede(db, device_id, "SYNC_CONTENT", now)
            commands.enqueue(db, device_id, "SYNC_CONTENT", {}, now, actor="parent")

    app.state.content_catalog.on_sync_needed(_enqueue_content_sync)
    app.state.story_studio = StoryStudio(
        database,
        app.state.content_catalog,
        app.state.content_distribution,
        lambda: app.state.chat_provider,
    )

    app.include_router(profile.create_router(app, database))
    app.include_router(ota.create_router(app, database))
    app.include_router(panel.create_router(app, database))
    chat_weather_device = threading.local()

    def open_chat_summary(device_id: str) -> dict:
        chat_weather_device.device_id = device_id
        return app.state.state_sync.summary(device_id)

    def open_chat_weather() -> str | None:
        device_id = getattr(chat_weather_device, "device_id", None)
        chat_weather_device.device_id = None
        if device_id:
            prefs = app.state.mailbox.get_prefs(device_id)
            return app.state.voice_turns.weather.cached_report(
                city=prefs["weather_city"],
                lat=prefs["weather_lat"],
                lon=prefs["weather_lon"],
            )
        return app.state.voice_turns.weather.cached_report()

    app.state.voice_turns.open_chat = OpenChat(
        database, settings, lambda: app.state.chat_provider,
        summary=open_chat_summary,
        weather_cached=open_chat_weather,
        canonical_hub=app.state.canonical_hub,
        memory_store=app.state.memory_store,
    )

    return app


# Run locally via python -m uvicorn services.pet_learning.api:app
# Device enrollment / content publication remain trusted local CLI actions.
app = create_app()
