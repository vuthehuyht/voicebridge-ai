"""FastAPI Backend Application Entrypoint.

Configures application lifecycle, CORS, RFC 7807 exception handlers,
background workers, and registers REST API and WebSocket routes.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import close_redis_connection, get_redis
from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.health import router as health_router
from app.api.v1.plans import router as plans_router
from app.api.v1.rooms import router as rooms_router
from app.api.v1.share_links import router as share_links_router
from app.api.v1.subscriptions import router as subscriptions_router
from app.api.v1.users import router as users_router
from app.api.v1.wallets import router as wallets_router
from app.api.v1.webhooks import router as webhooks_router
from app.core.config import get_settings
from app.core.db import close_db_connections, get_session_factory
from app.core.exceptions import register_exception_handlers
from app.core.lifecycle import get_drain_coordinator
from app.core.logging_config import configure_logging
from app.integrations.appsync import close_appsync_client
from app.integrations.bedrock import close_bedrock_client, init_bedrock_client
from app.integrations.s3 import close_s3_client, init_s3_client
from app.integrations.stripe import close_stripe_client
from app.integrations.translate import close_translate_client, init_translate_client
from app.integrations.tts import close_tts_client, init_tts_client
from app.workers.credit_sweep_worker import CreditSweepWorker
from app.workers.metrics_reporter_worker import MetricsReporterWorker
from app.workers.speaker_offline_worker import SpeakerOfflineWorker
from app.workers.transcript_export_worker import TranscriptExportWorker
from app.ws.speaker_presence import start_speaker_status_watcher, stop_speaker_status_watcher
from app.ws.subtitle_bus import (
    start_subtitle_relay,
    stop_subtitle_relay,
    subtitle_bus_enabled,
)
from app.ws.subtitle_hub import get_subtitle_hub
from app.ws.v1.ingest import router as ws_ingest_router
from app.ws.v1.subscribe import router as ws_subscribe_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application lifespan startup, background workers, and teardown routines."""
    settings = get_settings()
    logger.info("Starting up %s in '%s' environment", settings.app_name, settings.env)

    worker_tasks: list[asyncio.Task[None]] = []
    drain_coordinator = get_drain_coordinator()
    try:
        if settings.env != "test":
            drain_coordinator.install_signal_handlers(
                asyncio.get_running_loop(),
                max_drain_seconds=(
                    settings.audio_ingest.drain_utterance_timeout_seconds
                    + settings.audio_ingest.handover_close_grace_seconds
                    + 5.0
                ),
            )
            await init_translate_client()
            await init_tts_client()
            await init_s3_client()
            await init_bedrock_client()
        if subtitle_bus_enabled(settings.env):
            # Fan subtitles out across ECS tasks; local/test runs keep the in-process hub.
            await start_subtitle_relay()
        if settings.env != "test":
            # Listener "speaker reconnecting" banner; works even when the ingest task crashed.
            await start_speaker_status_watcher(await get_redis(), get_subtitle_hub())
        if settings.env != "test" and settings.credit_sweep.enabled:
            redis_client = await get_redis()
            worker = CreditSweepWorker(
                session_factory=get_session_factory(),
                redis_client=redis_client,
            )
            worker_tasks.append(
                asyncio.create_task(worker.run_forever(), name="credit-sweep-worker")
            )
        if settings.env != "test" and settings.speaker_offline.enabled:
            offline_worker = SpeakerOfflineWorker(
                session_factory=get_session_factory(),
                redis_client=await get_redis(),
            )
            worker_tasks.append(
                asyncio.create_task(offline_worker.run_forever(), name="speaker-offline-worker")
            )
        if settings.env != "test" and settings.transcript_export.enabled:
            redis_client = await get_redis()
            export_worker = TranscriptExportWorker(
                session_factory=get_session_factory(),
                redis_client=redis_client,
            )
            worker_tasks.append(
                asyncio.create_task(export_worker.run_forever(), name="transcript-export-worker")
            )
        if settings.env != "test" and settings.metrics.enabled:
            metrics_worker = MetricsReporterWorker(
                session_factory=get_session_factory(),
                redis_client=await get_redis(),
            )
            worker_tasks.append(
                asyncio.create_task(metrics_worker.run_forever(), name="metrics-reporter-worker")
            )
        yield
    finally:
        drain_coordinator.restore_signal_handlers()
        for task in worker_tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        logger.info("Shutting down %s, disposing database and Redis pools...", settings.app_name)
        for teardown_name, teardown_fn in (
            ("speaker status watcher", stop_speaker_status_watcher),
            ("subtitle relay", stop_subtitle_relay),
            ("tts", close_tts_client),
            ("s3", close_s3_client),
            ("bedrock", close_bedrock_client),
            ("translate", close_translate_client),
            ("appsync", close_appsync_client),
            ("stripe", close_stripe_client),
            ("redis", close_redis_connection),
            ("database", close_db_connections),
        ):
            try:
                await teardown_fn()
            except Exception:
                logger.exception("Failed to dispose %s resources during shutdown", teardown_name)


def create_app() -> FastAPI:
    """Application factory for FastAPI instance."""
    settings = get_settings()
    configure_logging(settings.log_level)
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS Middleware
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register standardized RFC 7807 exception handlers
    register_exception_handlers(application)

    # API Routers
    application.include_router(health_router, prefix="/api/v1")
    application.include_router(admin_router, prefix="/api/v1")
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(users_router, prefix="/api/v1")
    application.include_router(plans_router, prefix="/api/v1")
    application.include_router(rooms_router, prefix="/api/v1")
    application.include_router(share_links_router, prefix="/api/v1")
    application.include_router(subscriptions_router, prefix="/api/v1")
    application.include_router(wallets_router, prefix="/api/v1")
    application.include_router(webhooks_router, prefix="/api/v1")

    # WebSocket Routers
    application.include_router(ws_ingest_router)
    application.include_router(ws_subscribe_router)

    return application


app = create_app()
